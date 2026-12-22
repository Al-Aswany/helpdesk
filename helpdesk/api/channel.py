"""Optional bridge for tickets that are not answered by email.

An installed app can own a non-email conversation channel by registering a
provider in its ``hooks.py``::

    helpdesk_ticket_channel_providers = {"whatsapp": "my_app.channels.whatsapp"}

The provider module implements two functions:

``get_ticket_channel(ticket) -> dict | None``
    ``None`` when the ticket does not belong to this channel. Otherwise a
    descriptor (see ``clean_descriptor`` for the accepted keys).
``send_ticket_reply(ticket, message, request_id) -> dict``
    Queue one public reply. Idempotency, permissions, routing and delivery are
    the provider's job. Helpdesk never learns the recipient or the credentials.

Only the key is visible to the browser. The module path comes from ``hooks.py``,
so a request cannot select a callable. Without a provider every ticket behaves
exactly as before.
"""

import re

import frappe
from frappe import _

HOOK = "helpdesk_ticket_channel_providers"
CHANNEL_FIELD_HOOK = "helpdesk_ticket_channel_field"
KEY_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
FIELD_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
STATUSES = ("ready", "unavailable")
# ".invalid" is reserved (RFC 2606): an address under it can never receive mail.
TECHNICAL_SUFFIX = ".invalid"

_TEXT_LIMIT = 140
_OUTBOUND_LIMIT = 200
_OUTBOUND_FIELDS = (
    "name",
    "request_key",
    "state",
    "reason",
    "error_summary",
    "communication",
    "body",
    "requested_by",
    "creation",
    "queued_at",
    "sending_started_at",
    "accepted_at",
    "completed_at",
    "intent_kind",
    "attachment_name",
    "template_name",
    "template_language",
)
_RESULT_FIELDS = (
    "ok",
    "state",
    "reason",
    "outbox",
    "error",
    "communication",
    "request_id",
    "message",
)


def is_technical_identity(address: str | None) -> bool:
    """True for an address that exists only to satisfy ticket validation."""
    return bool(address) and str(address).strip().lower().endswith(TECHNICAL_SUFFIX)


# Contacts created for a messaging channel. The address is stored for identity
# and deduplication. It is not a mailbox, so the Contacts UI hides it. Match
# these RFC 2606 ".stratos.invalid" domains only: a local part such as "wa-"
# or "c-" on any other domain is a real customer address.
SYNTHETIC_CONTACT_DOMAINS = frozenset(
    {
        "portal.stratos.invalid",
        "fb.stratos.invalid",
        "ig.stratos.invalid",
        "wa.stratos.invalid",
    }
)
_STRATOS_SUBDOMAIN_PATTERN = re.compile(
    r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.stratos\.invalid$"
)


def _bare_email(address: str | None) -> str:
    text = str(address or "").strip().lower()
    if "<" in text and text.endswith(">"):
        text = text.rsplit("<", 1)[-1].rstrip(">").strip()
    return text


def is_synthetic_contact_email(address: str | None) -> bool:
    """True when the address is one of the verified non-routable identity domains."""
    email = _bare_email(address)
    if email.count("@") != 1:
        return False
    domain = email.rsplit("@", 1)[1].rstrip(".")
    return domain in SYNTHETIC_CONTACT_DOMAINS or bool(
        _STRATOS_SUBDOMAIN_PATTERN.fullmatch(domain)
    )


def customer_facing_email(primary: str | None, others: list[str] | None = None) -> str:
    """The mailbox an agent should see. A technical identity is left blank."""
    candidates: list[str] = []
    if primary:
        candidates.append(str(primary).strip())
    for item in others or []:
        text = str(item or "").strip()
        if text and text not in candidates:
            candidates.append(text)
    for address in candidates:
        if address and not is_synthetic_contact_email(address):
            return address
    return ""


def registered_providers() -> dict[str, str]:
    """``{key: module path}`` from hooks. Malformed entries are ignored."""
    declared = frappe.get_hooks(HOOK) or {}
    if not isinstance(declared, dict):
        return {}
    providers = {}
    for key, value in declared.items():
        if isinstance(value, list | tuple):
            value = value[-1] if value else None
        if (
            isinstance(key, str)
            and KEY_PATTERN.match(key)
            and isinstance(value, str)
            and value
        ):
            providers[key] = value
    return providers


def ticket_channel_field() -> str | None:
    """Optional HD Ticket field whose value names the owning channel.

    The integration app owns the field and its migration. Helpdesk only uses
    the configured field as a fail-closed routing hint and as lightweight list
    presentation metadata.
    """
    declared = frappe.get_hooks(CHANNEL_FIELD_HOOK) or []
    if isinstance(declared, str):
        value = declared
    elif isinstance(declared, list | tuple):
        value = declared[-1] if declared else None
    else:
        value = None
    return value if isinstance(value, str) and FIELD_PATTERN.fullmatch(value) else None


def load_provider(key: str):
    """The provider module for a registered key, or ``None``."""
    path = registered_providers().get(key or "")
    if not path:
        return None
    try:
        module = frappe.get_module(path)
    except ImportError:
        frappe.log_error(
            title="Ticket channel provider cannot be imported",
            message=f"provider={key}\n{frappe.get_traceback()}",
        )
        return None
    if not callable(getattr(module, "get_ticket_channel", None)) or not callable(
        getattr(module, "send_ticket_reply", None)
    ):
        return None
    return module


def provider_presentation(key: str, provider=None) -> dict:
    """Safe label/icon metadata for a registered provider."""
    provider = provider or load_provider(key)
    label = _text(getattr(provider, "LABEL", None)) or key.replace("_", " ").title()
    icon = _slug(getattr(provider, "ICON", None)) or key
    return {"key": key, "label": label, "icon": icon}


def channel_presentation(value: str | None) -> dict | None:
    """Resolve a persisted channel value to one registered provider."""
    text = _text(value).strip()
    if not text:
        return None
    providers = registered_providers()
    normalized = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    if normalized in providers:
        return provider_presentation(normalized)
    for key in sorted(providers):
        presentation = provider_presentation(key)
        if presentation["label"].casefold() == text.casefold():
            return presentation
    return None


def ticket_channel_presentation(ticket: str) -> dict | None:
    """Persisted channel presentation for a ticket, without recipient data."""
    fieldname = ticket_channel_field()
    if not fieldname or not frappe.get_meta("HD Ticket").has_field(fieldname):
        return None
    return channel_presentation(frappe.db.get_value("HD Ticket", ticket, fieldname))


def unavailable_descriptor(key: str, reason: str, provider=None) -> dict:
    presentation = provider_presentation(key, provider)
    return clean_descriptor(
        key,
        {
            "label": presentation["label"],
            "icon": presentation["icon"],
            "status": "unavailable",
            "reason": reason,
        },
    )


def get_ticket_channel(ticket: str) -> dict | None:
    """The descriptor of the channel that owns ``ticket``, or ``None`` for email.

    The caller has already checked read permission. A provider that raises is
    logged and does not break the ticket page. A ticket with a technical address
    that no provider could describe gets an explicit unavailable descriptor, so
    the client never offers an email reply to an address that cannot receive it.
    """
    hint = ticket_channel_presentation(ticket)
    failed = []
    for key in sorted(registered_providers()):
        provider = None
        try:
            provider = load_provider(key)
            if not provider:
                failed.append((key, None))
                continue
            raw = provider.get_ticket_channel(ticket)
            if raw is None:
                continue
            if hint and key != hint["key"]:
                frappe.log_error(
                    title="Ticket channel provider claimed a different route",
                    message=f"provider={key} ticket={ticket} expected={hint['key']}",
                )
                continue
            raw = {**provider_presentation(key, provider), **raw}
            return clean_descriptor(key, raw)
        except Exception:
            failed.append((key, provider))
            frappe.log_error(
                title="Ticket channel provider failed",
                message=f"provider={key} ticket={ticket}\n{frappe.get_traceback()}",
            )
    if hint:
        provider = next((module for key, module in failed if key == hint["key"]), None)
        return unavailable_descriptor(hint["key"], "lookup_failed", provider)
    if failed and is_technical_identity(
        frappe.db.get_value("HD Ticket", ticket, "raised_by")
    ):
        key, provider = failed[0]
        return unavailable_descriptor(key, "lookup_failed", provider)
    return None


def clean_descriptor(key: str, raw: dict) -> dict:
    """Keep only the documented keys, with bounded text and plain types.

    Descriptor keys: ``label``, ``icon``, ``status`` (ready or unavailable),
    ``reason``, ``contact`` (name, identity), ``account`` (label), ``reply``
    (enabled, max_length), ``window`` (open, reason, seconds_left), ``capabilities``
    (text, media, templates), ``current_ticket`` and ``outbound`` (rows).
    """
    if not isinstance(raw, dict):
        raise TypeError("a channel descriptor must be a dict")
    status = raw.get("status") if raw.get("status") in STATUSES else "unavailable"
    contact = _dict(raw.get("contact"))
    account = _dict(raw.get("account"))
    reply = _dict(raw.get("reply"))
    window = _dict(raw.get("window"))
    capabilities = _dict(raw.get("capabilities"))
    return {
        "key": key,
        "label": _text(raw.get("label")),
        "icon": _slug(raw.get("icon")),
        "status": status,
        "reason": _slug(raw.get("reason")),
        "contact": {
            "name": _text(contact.get("name")),
            "identity": _text(contact.get("identity")),
        },
        "account": {"label": _text(account.get("label"))},
        "reply": {
            "enabled": bool(reply.get("enabled")) and status == "ready",
            "max_length": _int(reply.get("max_length")),
        },
        "window": {
            "open": bool(window.get("open")),
            "reason": _slug(window.get("reason")),
            "seconds_left": _int(window.get("seconds_left")) or 0,
        },
        "capabilities": {
            "text": bool(capabilities.get("text")),
            "media": bool(capabilities.get("media")),
            "templates": bool(capabilities.get("templates")),
            "media_limits": _media_limits(capabilities.get("media_limits")),
            "accept": _accept(capabilities.get("accept")),
        },
        "templates": _templates(raw.get("templates")),
        "current_ticket": _text(raw.get("current_ticket")) or None,
        "outbound": _outbound(raw.get("outbound")),
    }


def _templates(rows) -> list[dict]:
    if not isinstance(rows, list | tuple):
        return []
    cleaned = []
    for row in list(rows)[:50]:
        if not isinstance(row, dict):
            continue
        try:
            count = int(row.get("parameter_count") or 0)
        except (TypeError, ValueError):
            count = 0
        cleaned.append(
            {
                "name": _text(row.get("name"), 80),
                "language": _text(row.get("language"), 16),
                "label": _text(row.get("label"), 120),
                "body": _text(row.get("body"), 500),
                "parameter_count": count if count >= 0 else 0,
            }
        )
    return cleaned


def _outbound(rows) -> list[dict]:
    if not isinstance(rows, list | tuple):
        return []
    cleaned = []
    for row in list(rows)[-_OUTBOUND_LIMIT:]:
        if not isinstance(row, dict):
            continue
        item = {}
        for field in _OUTBOUND_FIELDS:
            value = row.get(field)
            item[field] = None if value is None else str(value)
        cleaned.append(item)
    return cleaned


def _accept(value) -> list[str]:
    if not isinstance(value, list | tuple):
        return []
    cleaned = []
    for item in list(value)[:12]:
        text = _text(item, 80).lower()
        if re.fullmatch(r"[a-z0-9.+-]+/[a-z0-9.+-]+", text):
            cleaned.append(text)
    return cleaned


def _dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def _media_limits(value) -> dict[str, int]:
    source = _dict(value)
    cleaned = {}
    for kind in ("image", "audio", "video", "document"):
        try:
            amount = int(source.get(kind) or 0)
        except (TypeError, ValueError):
            amount = 0
        cleaned[kind] = min(max(amount, 0), 100 * 1024 * 1024)
    return cleaned


def _text(value, limit: int = _TEXT_LIMIT) -> str:
    return "" if value is None else str(value)[:limit]


def _slug(value) -> str | None:
    text = _text(value, 40)
    return text if re.fullmatch(r"[a-z][a-z0-9_]*", text) else None


def _int(value) -> int | None:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


@frappe.whitelist()
def get_channel(ticket: str, channel: str) -> dict | None:
    """Current descriptor for one registered channel. Never sends anything."""
    frappe.has_permission("HD Ticket", "read", ticket, throw=True)
    if not frappe.db.exists("HD Ticket", ticket):
        frappe.throw(_("Ticket not found"), frappe.DoesNotExistError)
    descriptor = get_ticket_channel(ticket)
    if descriptor and descriptor["key"] != channel:
        return None
    return descriptor


@frappe.whitelist(methods=["POST"])
def send_channel_reply(
    ticket: str,
    channel: str,
    message: str,
    request_id: str,
    file: str | None = None,
    template: str | None = None,
    language: str | None = None,
    parameters=None,
    wait_for_customer: int = 0,
) -> dict:
    """Hand one public reply to the ticket's channel provider.

    A file or a template is optional. Text-only calls keep the original
    behaviour. The provider checks the file, the template and the recipient.
    """
    frappe.has_permission("HD Ticket", "write", ticket, throw=True)
    if not frappe.db.exists("HD Ticket", ticket):
        frappe.throw(_("Ticket not found"), frappe.DoesNotExistError)
    descriptor = get_ticket_channel(ticket)
    if not descriptor:
        frappe.throw(
            _("This ticket does not have a conversation reply channel."),
            frappe.ValidationError,
        )
    if descriptor["key"] != channel:
        frappe.throw(
            _("This reply channel does not match the ticket conversation."),
            frappe.ValidationError,
        )
    provider = load_provider(descriptor["key"])
    if not provider:
        frappe.throw(
            _("This conversation channel is not available."), frappe.ValidationError
        )
    waiting = frappe.utils.cint(wait_for_customer)
    ticket_doc = frappe.get_doc("HD Ticket", ticket)
    if waiting:
        ticket_doc.arm_customer_wait()
    else:
        ticket_doc.clear_customer_wait()
    if file and template:
        frappe.throw(_("Send either a file or a template."), frappe.ValidationError)
    if file:
        sender = getattr(provider, "send_ticket_media", None)
        if not callable(sender):
            frappe.throw(_("This channel cannot send files."), frappe.ValidationError)
        result = sender(ticket=ticket, file=file, request_id=request_id, message=message or "")
    elif template:
        sender = getattr(provider, "send_ticket_template", None)
        if not callable(sender):
            frappe.throw(_("This channel cannot send templates."), frappe.ValidationError)
        result = sender(
            ticket=ticket,
            template=template,
            language=language or "",
            request_id=request_id,
            parameters=parameters,
        )
    else:
        result = provider.send_ticket_reply(
            ticket=ticket, message=message, request_id=request_id
        )
    if not isinstance(result, dict):
        frappe.throw(_("The reply was not saved."), frappe.ValidationError)
    if result.get("state") in {"Failed", "Blocked", "Conflict"}:
        frappe.get_doc("HD Ticket", ticket).clear_customer_wait()
    return {field: result.get(field) for field in _RESULT_FIELDS}
