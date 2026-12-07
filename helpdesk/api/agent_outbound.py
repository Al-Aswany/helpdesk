"""Shared auth, Contact validation, and channel dispatch helpers for agent outbound tickets."""

from __future__ import annotations

import re
import uuid

import frappe
from bs4 import BeautifulSoup
from frappe import _
from frappe.utils import cint, validate_email_address
from frappe.utils.html_utils import sanitize_html

OUTBOUND_PROVIDER_HOOK = "helpdesk_agent_outbound_provider"
_REQUEST_ID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


def require_active_support_agent() -> str:
    """Ensure the session user is an enabled, active Helpdesk agent or manager."""
    user = frappe.session.user
    if not user or user == "Guest":
        frappe.throw(
            _("Only an active support agent can perform this action."),
            frappe.PermissionError,
        )
    if not cint(frappe.db.get_value("User", user, "enabled")):
        frappe.throw(
            _("Your user account is disabled."),
            frappe.PermissionError,
        )
    roles = set(frappe.get_roles(user))
    if "Agent" not in roles and "Agent Manager" not in roles:
        frappe.throw(
            _("Only an active support agent can perform this action."),
            frappe.PermissionError,
        )
    active = frappe.db.get_value("HD Agent", {"user": user}, "is_active")
    if not cint(active):
        frappe.throw(
            _("Only an active support agent can perform this action."),
            frappe.PermissionError,
        )
    return user


def load_readable_contact(contact: str | None):
    """Validate and return a Contact document the current agent may read."""
    if not isinstance(contact, str) or not contact.strip():
        frappe.throw(_("Choose the customer this ticket is for."), frappe.ValidationError)
    name = contact.strip()
    if not frappe.db.exists("Contact", name):
        frappe.throw(_("Contact not found."), frappe.DoesNotExistError)
    if not frappe.has_permission("Contact", "read", doc=name, throw=True):
        frappe.throw(
            _("You do not have permission to access this Contact."),
            frappe.PermissionError,
        )
    return frappe.get_doc("Contact", name)


def resolve_real_email(contact_doc) -> str | None:
    """Return the first real bare ``local@domain`` email on ``contact_doc``, or ``None``."""
    candidates: list[str] = []
    if getattr(contact_doc, "email_id", None):
        candidates.append(contact_doc.email_id)
    for row in sorted(
        list(getattr(contact_doc, "email_ids", None) or []),
        key=lambda item: cint(getattr(item, "idx", 0)),
    ):
        if getattr(row, "email_id", None):
            candidates.append(row.email_id)

    for raw in candidates:
        if not isinstance(raw, str):
            continue
        candidate = raw.strip()
        if not candidate or "\r" in candidate or "\n" in candidate:
            continue
        if any(ch in candidate for ch in "<>,;") or any(ch.isspace() for ch in candidate):
            continue
        if candidate.count("@") != 1:
            continue
        validated = validate_email_address(candidate, throw=False)
        if not validated or validated.lower() != candidate.lower():
            continue
        domain = candidate.rsplit("@", 1)[1].rstrip(".").lower()
        if domain == "inchaa.invalid" or domain.endswith(".inchaa.invalid"):
            continue
        return candidate
    return None


def load_whatsapp_provider():
    """Load the configured WhatsApp agent-outbound provider module from hooks, if installed."""
    declared = frappe.get_hooks(OUTBOUND_PROVIDER_HOOK)
    if isinstance(declared, (list, tuple)):
        path = declared[-1] if declared else None
    elif isinstance(declared, str):
        path = declared
    else:
        path = None
    if not isinstance(path, str) or not path.strip():
        return None
    try:
        return frappe.get_module(path.strip())
    except ImportError:
        frappe.log_error(
            title="Agent outbound provider cannot be imported",
            message=f"provider={path}\n{frappe.get_traceback()}",
        )
        return None


def validate_request_id(value: str | None) -> str:
    """Validate and canonicalize a UUIDv4/UUID string."""
    raw = value.strip() if isinstance(value, str) else ""
    if not _REQUEST_ID_RE.fullmatch(raw):
        frappe.throw(_("request_id must be a valid UUID."), frappe.ValidationError)
    return str(uuid.UUID(raw))


def sanitize_agent_description(description: str | None) -> str:
    """Sanitize ticket description HTML and strip any caller-supplied ``embed`` attributes."""
    if not description:
        return ""
    if not isinstance(description, str):
        frappe.throw(_("Description must be text."), frappe.ValidationError)
    cleaned = sanitize_html(description, linkify=False)
    soup = BeautifulSoup(cleaned or "", "html.parser")
    for tag in soup.find_all(True):
        if "embed" in tag.attrs:
            del tag.attrs["embed"]
    return str(soup)


def is_html_content_empty(html: str | None) -> bool:
    """True when sanitized HTML has no visible text and no img/video tags."""
    if not html or not isinstance(html, str):
        return True
    soup = BeautifulSoup(html, "html.parser")
    if soup.find(["img", "video"]):
        return False
    return not soup.get_text().strip()


def has_inline_media(html: str | None) -> bool:
    """True when HTML contains ``<img>`` or ``<video>`` tags."""
    if not html or not isinstance(html, str):
        return False
    soup = BeautifulSoup(html, "html.parser")
    return bool(soup.find(["img", "video"]))


def _check_file_ownership(file_row) -> None:
    """Enforce strict AND: private AND owned by session user AND unattached."""
    if cint(file_row.is_private) != 1 or file_row.owner != frappe.session.user:
        frappe.throw(
            _("You can only attach your own private uploads."),
            frappe.PermissionError,
        )
    if file_row.attached_to_name or file_row.attached_to_doctype:
        frappe.throw(
            _("This file is already attached to another document."),
            frappe.ValidationError,
        )


def validate_owned_attachments_and_inline(attachments: list, description: str) -> list[str]:
    """Validate attachment Files and inline site media URLs under strict ownership rules."""
    from helpdesk.helpdesk.doctype.hd_ticket.hd_ticket import get_site_file_url

    if attachments is None:
        attachments = []
    if not isinstance(attachments, list) or not all(
        isinstance(item, dict) and isinstance(item.get("name"), str) and item.get("name").strip()
        for item in attachments
    ):
        frappe.throw(
            _("Attachments must be files uploaded with the ticket."),
            frappe.ValidationError,
        )

    unique_names: list[str] = []
    seen: set[str] = set()
    for item in attachments:
        name = item["name"].strip()
        if name not in seen:
            seen.add(name)
            unique_names.append(name)

    for file_name in unique_names:
        file_row = frappe.db.get_value(
            "File",
            file_name,
            ["name", "is_private", "owner", "attached_to_doctype", "attached_to_name"],
            as_dict=True,
        )
        if not file_row:
            frappe.throw(_("Attachment file not found."), frappe.ValidationError)
        _check_file_ownership(file_row)

    soup = BeautifulSoup(description or "", "html.parser")
    inline_urls: list[str] = []
    seen_urls: set[str] = set()
    for tag in soup.find_all(True):
        if "embed" in tag.attrs:
            del tag.attrs["embed"]
    for tag in soup.find_all(["img", "video"]):
        site_url = get_site_file_url(tag.get("src"))
        if site_url and site_url not in seen_urls:
            seen_urls.add(site_url)
            inline_urls.append(site_url)

    for site_url in inline_urls:
        matches = frappe.get_all(
            "File",
            filters={"file_url": site_url},
            fields=["name", "is_private", "owner", "attached_to_doctype", "attached_to_name"],
            limit=20,
        )
        if not matches:
            frappe.throw(_("Inline media file not found."), frappe.ValidationError)
        owned_private = [
            row
            for row in matches
            if cint(row.is_private) == 1 and row.owner == frappe.session.user
        ]
        if not owned_private:
            frappe.throw(
                _("You can only embed your own private uploads."),
                frappe.PermissionError,
            )
        unattached = [
            row
            for row in owned_private
            if not row.attached_to_name and not row.attached_to_doctype
        ]
        if not unattached:
            frappe.throw(
                _("Inline media file is already attached to another document."),
                frappe.ValidationError,
            )

    return unique_names
