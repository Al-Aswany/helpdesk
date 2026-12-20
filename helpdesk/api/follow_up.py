import re
from uuid import UUID

import frappe
from frappe import _
from frappe.query_builder import Case, CustomFunction, Order
from frappe.query_builder.functions import Coalesce, Count
from frappe.utils import cint, get_datetime, get_system_timezone, now_datetime

from helpdesk.api.channel import channel_presentation, ticket_channel_field
from helpdesk.api.doc import _enrich_ticket_contact_labels, _is_synthetic_contact_text
from helpdesk.utils import agent_only, is_agent, is_agent_manager

CALLBACK = "HD Callback"
TICKET = "HD Ticket"
PAGE_SIZE = 25
OUTCOMES = ("Reached", "No answer", "Cancelled")
CALLBACK_FIELDS = (
    "name",
    "phone",
    "ticket",
    "contact",
    "assigned_agent",
    "due_at",
    "summary",
    "source_reference",
    "outcome",
    "result_note",
    "modified",
    "completed_at",
)


@frappe.whitelist(methods=["GET"])
@agent_only
def get_my_pending_tickets(start: int = 0) -> dict:
    """All non-resolved/non-closed tickets assigned to the logged-in agent."""
    return get_queue(view="my_tickets", start=start)


@frappe.whitelist(methods=["GET"])
@agent_only
def get_queue(view: str = "pending", start: int = 0) -> dict:
    user = frappe.session.user
    manager = is_agent_manager(user)
    start = max(0, cint(start))
    if view == "unassigned":
        rows = _unassigned_tickets(start)
    elif view == "my_tickets":
        rows = _my_pending_tickets(user, start)
    elif view in ("pending", "completed"):
        query = _callback_query(user, manager, completed=(view == "completed"))
        if view == "pending":
            query = query.orderby(frappe.qb.DocType(CALLBACK).due_at)
        else:
            query = query.orderby(
                frappe.qb.DocType(CALLBACK).completed_at, order=Order.desc
            )
        rows = (
            query.orderby(frappe.qb.DocType(CALLBACK).name)
            .offset(start)
            .limit(PAGE_SIZE + 1)
            .run(as_dict=True)
        )
        _attach_contact_labels(rows[:PAGE_SIZE])
    else:
        frappe.throw(_("Unknown follow-up view."))

    return {
        "rows": rows[:PAGE_SIZE],
        "has_more": len(rows) > PAGE_SIZE,
        "page_size": PAGE_SIZE,
        "site_timezone": get_system_timezone(),
        "now": now_datetime(),
        "can_manage": manager,
        "current_user": user,
        "counts": _queue_counts(user, manager),
    }


def _callback_query(user: str, manager: bool, *, completed: bool, count_only: bool = False):
    callback = frappe.qb.DocType(CALLBACK)
    has_ticket = callback.ticket.notnull() & (callback.ticket != "")
    is_unassigned = callback.assigned_agent.isnull() | (callback.assigned_agent == "")
    visible_ticket = frappe.qb.get_query(
        TICKET, fields=["name"], ignore_permissions=False
    )
    query = frappe.qb.from_(callback)
    if count_only:
        query = query.select(Count(callback.name).as_("total"))
    else:
        query = query.select(*(callback[field] for field in CALLBACK_FIELDS))
    query = query.where(~has_ticket | callback.ticket.isin(visible_ticket))
    if not manager:
        query = query.where(
            (callback.assigned_agent == user) | (is_unassigned & has_ticket)
        )
    if completed:
        query = query.where(callback.completed_at.notnull())
    else:
        query = query.where(callback.completed_at.isnull())
    return query


def _final_ticket_statuses():
    status = frappe.qb.DocType("HD Ticket Status")
    return (
        frappe.qb.from_(status)
        .select(status.name)
        .where(
            status.category.isin(("Resolved", "Closed"))
            | status.name.isin(("Resolved", "Closed"))
        )
    )


def _open_ticket_statuses():
    status = frappe.qb.DocType("HD Ticket Status")
    return (
        frappe.qb.from_(status)
        .select(status.name)
        .where((status.category == "Open") | (status.name == "Open"))
    )


def _my_pending_tickets_condition(user: str):
    ticket = frappe.qb.DocType(TICKET)
    todo = frappe.qb.DocType("ToDo")
    locate = CustomFunction("LOCATE", ["needle", "haystack"])
    assigned_to_me = (
        frappe.qb.from_(todo)
        .select(todo.reference_name)
        .where(
            (todo.reference_type == TICKET)
            & (todo.status == "Open")
            & (todo.allocated_to == user)
            & todo.reference_name.notnull()
        )
    )
    in_assign_json = locate(f'"{user}"', Coalesce(ticket._assign, "")) > 0
    return (
        (ticket.is_merged == 0)
        & ticket.status.notin(_final_ticket_statuses())
        & ticket.status.notin(("Resolved", "Closed"))
        & (ticket.name.isin(assigned_to_me) | in_assign_json)
    )


def _my_pending_tickets(user: str, start: int) -> list:
    """All non-resolved/non-closed tickets assigned to ``user``.

    Deterministic triage sort order:
    1. Open / Awaiting Agent Reply tickets (status_category == "Open") before Paused / Awaiting Customer Reply tickets.
    2. Among Open tickets, unfulfilled First Response SLA tickets first, earliest ``response_by`` first.
    3. Most recently modified first (``modified DESC``), then ``name DESC``.
    """
    ticket = frappe.qb.DocType(TICKET)
    open_statuses = _open_ticket_statuses()
    fields = [
        "name",
        "subject",
        "customer",
        "contact",
        "raised_by",
        "status",
        "priority",
        "agent_group",
        "creation",
        "modified",
        "response_by",
        "first_responded_on",
        "resolution_by",
        "agreement_status",
    ]
    channel_fieldname = ticket_channel_field()
    if (
        channel_fieldname
        and frappe.get_meta(TICKET).has_field(channel_fieldname)
        and channel_fieldname not in fields
    ):
        fields.append(channel_fieldname)

    is_open = ticket.status.isin(open_statuses)
    needs_first_response = (
        is_open & ticket.first_responded_on.isnull() & ticket.response_by.notnull()
    )
    actionable_rank = Case().when(is_open, 0).else_(1)
    sla_rank = Case().when(needs_first_response, 0).else_(1)
    sla_due = Case().when(needs_first_response, ticket.response_by).else_(None)

    rows = (
        frappe.qb.get_query(
            TICKET,
            fields=fields,
            ignore_permissions=False,
        )
        .where(_my_pending_tickets_condition(user))
        .orderby(actionable_rank, order=Order.asc)
        .orderby(sla_rank, order=Order.asc)
        .orderby(sla_due, order=Order.asc)
        .orderby(ticket.modified, order=Order.desc)
        .orderby(ticket.name, order=Order.desc)
        .offset(start)
        .limit(PAGE_SIZE + 1)
        .run(as_dict=True)
    )

    page_rows = rows[:PAGE_SIZE]
    if page_rows:
        status_categories = dict(
            frappe.get_all(
                "HD Ticket Status",
                fields=["name", "category"],
                as_list=True,
            )
        )
        _enrich_ticket_contact_labels(page_rows, strip_raised_by=True)
        for row in page_rows:
            row["contact_label"] = row.pop("_contact_label", "")
            row["status_category"] = status_categories.get(row.get("status"), "")
            if channel_fieldname:
                row["_ticket_channel"] = channel_presentation(
                    row.get(channel_fieldname)
                )
    return rows


def _unassigned_tickets_condition():
    ticket = frappe.qb.DocType(TICKET)
    status = frappe.qb.DocType("HD Ticket Status")
    todo = frappe.qb.DocType("ToDo")
    unresolved = (
        frappe.qb.from_(status)
        .select(status.name)
        .where(status.category.isin(("Open", "Paused")))
    )
    assigned = (
        frappe.qb.from_(todo)
        .select(todo.reference_name)
        .where(
            (todo.reference_type == TICKET)
            & (todo.status == "Open")
            & todo.reference_name.notnull()
            & todo.allocated_to.notnull()
            & (todo.allocated_to != "")
        )
    )
    return (
        ticket.status.isin(unresolved)
        & (ticket.is_merged == 0)
        & ticket.name.notin(assigned)
    )


def _queue_counts(user: str, manager: bool) -> dict[str, int]:
    ticket = frappe.qb.DocType(TICKET)
    pending_row = _callback_query(user, manager, completed=False, count_only=True).run(
        as_dict=True
    )
    my_tickets_row = (
        frappe.qb.get_query(
            TICKET,
            fields=[Count(ticket.name).as_("total")],
            ignore_permissions=False,
        )
        .where(_my_pending_tickets_condition(user))
        .run(as_dict=True)
    )
    unassigned_row = (
        frappe.qb.get_query(
            TICKET,
            fields=[Count(ticket.name).as_("total")],
            ignore_permissions=False,
        )
        .where(_unassigned_tickets_condition())
        .run(as_dict=True)
    )
    return {
        "pending": int((pending_row[0].total if pending_row else 0) or 0),
        "my_tickets": int((my_tickets_row[0].total if my_tickets_row else 0) or 0),
        "unassigned": int((unassigned_row[0].total if unassigned_row else 0) or 0),
    }


def _unassigned_tickets(start: int) -> list:
    ticket = frappe.qb.DocType(TICKET)
    return (
        frappe.qb.get_query(
            TICKET,
            fields=[
                "name",
                "subject",
                "status",
                "priority",
                "agent_group",
                "creation",
                "response_by",
                "first_responded_on",
            ],
            ignore_permissions=False,
        )
        .where(_unassigned_tickets_condition())
        .orderby(ticket.creation, ticket.name)
        .offset(start)
        .limit(PAGE_SIZE + 1)
        .run(as_dict=True)
    )


@frappe.whitelist(methods=["GET"])
@agent_only
def get_callback_agents() -> list:
    if not is_agent_manager():
        frappe.throw(
            _("Only a manager can assign callbacks to other agents."),
            frappe.PermissionError,
        )
    agent = frappe.qb.DocType("HD Agent")
    user = frappe.qb.DocType("User")
    return (
        frappe.qb.from_(agent)
        .join(user)
        .on(user.name == agent.user)
        .select(user.name, agent.agent_name.as_("label"))
        .where((agent.is_active == 1) & (user.enabled == 1))
        .orderby(agent.agent_name, user.name)
        .run(as_dict=True)
    )


@frappe.whitelist(methods=["POST"])
@agent_only
def create_callback(
    request_id: str,
    phone: str,
    due_at: str,
    summary: str,
    ticket: str = "",
    assigned_agent: str | None = None,
    source_reference: str = "",
    contact: str = "",
) -> str:
    user = frappe.session.user
    try:
        request_uuid = UUID(request_id)
    except ValueError:
        frappe.throw(_("Invalid callback request ID."))
    if request_uuid.version != 4:
        frappe.throw(_("Invalid callback request ID."))
    name = request_uuid.hex
    if frappe.db.exists(CALLBACK, {"name": name, "owner": user}):
        return name

    due_at = _future_due_at(due_at)
    phone = _phone(phone)
    summary = _text(summary, required=True)
    contact = _contact(contact, user)
    ticket = ticket.strip()
    assigned_agent = user if assigned_agent is None else assigned_agent.strip()
    source_reference = source_reference.strip().lower() or None
    if source_reference and (
        len(source_reference) > 140 or any(char.isspace() for char in source_reference)
    ):
        frappe.throw(_("Enter a single ZIWO call reference of up to 140 characters."))
    if source_reference:
        existing = frappe.db.get_value(CALLBACK, {"source_reference": source_reference}, "name")
        if existing and existing != name:
            frappe.throw(_("A callback already exists for this ZIWO call reference."))
    if assigned_agent != user and not is_agent_manager(user):
        frappe.throw(
            _("Only a manager can assign callbacks to other agents."),
            frappe.PermissionError,
        )
    if ticket:
        _check_ticket(ticket, user)
    if assigned_agent:
        _check_assignee(assigned_agent, ticket)
    if contact:
        existing = frappe.db.get_value(CALLBACK, {"open_contact": contact}, "name")
        if existing and existing != name:
            return schedule_contact_callback(
                contact=contact,
                phone=phone,
                due_at=due_at,
                summary=summary,
                assigned_agent=assigned_agent or user,
            )
    callback = frappe.get_doc(
        {
            "doctype": CALLBACK,
            "phone": phone,
            "due_at": due_at,
            "summary": summary,
            "ticket": ticket or None,
            "contact": contact or None,
            "assigned_agent": assigned_agent or None,
            "source_reference": source_reference,
        }
    )
    frappe.db.savepoint("create_hd_callback")
    try:
        callback.insert(ignore_permissions=True, set_name=name)
    except (frappe.DuplicateEntryError, frappe.UniqueValidationError):
        frappe.db.rollback(save_point="create_hd_callback")
        if frappe.db.get_value(
            CALLBACK, {"name": name, "owner": user}, "name", for_update=True
        ):
            return name
        if source_reference:
            frappe.throw(_("A callback already exists for this ZIWO call reference."))
        if contact and frappe.db.get_value(CALLBACK, {"open_contact": contact}, "name"):
            return schedule_contact_callback(
                contact=contact,
                phone=phone,
                due_at=due_at,
                summary=summary,
                assigned_agent=assigned_agent or user,
            )
        raise
    _refresh_outreach(callback.contact)
    return callback.name


@frappe.whitelist(methods=["POST"])
@agent_only
def update_callback(
    name: str,
    action: str,
    modified: str,
    assigned_agent: str = "",
    due_at: str = "",
    outcome: str = "",
    note: str = "",
) -> None:
    user = frappe.session.user
    manager = is_agent_manager(user)
    callback = _locked_callback(name)
    if (
        action == "claim"
        and callback.assigned_agent
        and callback.assigned_agent != user
    ):
        frappe.throw(_("This callback already has an assigned agent."))
    if not manager and callback.assigned_agent != user:
        if action != "claim" or callback.assigned_agent or not callback.ticket:
            frappe.throw(_("You cannot update this callback."), frappe.PermissionError)
    if callback.ticket:
        _check_ticket(callback.ticket, user)
    if (
        not modified
        or get_datetime(modified) != get_datetime(callback.modified)
        or callback.completed_at
    ):
        frappe.throw(_("This callback changed. Refresh the queue and try again."))

    if action == "claim":
        if callback.assigned_agent:
            frappe.throw(_("This callback already has an assigned agent."))
        _check_assignee(user, callback.ticket)
        callback.assigned_agent = user
    elif action == "assign" and manager:
        if assigned_agent:
            _check_assignee(assigned_agent, callback.ticket)
        callback.assigned_agent = assigned_agent or None
    elif action in ("reschedule", "complete") and callback.assigned_agent:
        callback.result_note = _text(note)
        if action == "reschedule":
            callback.due_at = _future_due_at(due_at)
        else:
            if outcome not in OUTCOMES:
                frappe.throw(_("Select a callback outcome."))
            callback.outcome = outcome
            callback.completed_at = now_datetime()
            callback.completed_by = user
    else:
        frappe.throw(
            _("You cannot perform this callback action."), frappe.PermissionError
        )
    callback.save(ignore_permissions=True)
    _refresh_outreach(callback.contact)


def schedule_contact_callback(
    *,
    contact: str,
    phone: str,
    due_at: str,
    summary: str,
    assigned_agent: str,
) -> str:
    """Create or move the one open callback for a Contact. A second call does not add a row."""
    contact = _contact(contact, frappe.session.user)
    if not contact:
        frappe.throw(_("Contact not found."), frappe.DoesNotExistError)
    due_at = _future_due_at(due_at)
    phone = _phone(phone)
    summary = _text(summary, required=True)
    _check_assignee(assigned_agent, None)
    existing = frappe.db.get_value(CALLBACK, {"open_contact": contact}, "name")
    if existing:
        callback = _lock_callback_row(existing)
        if not callback.completed_at:
            callback.due_at = due_at
            callback.summary = summary
            callback.phone = phone
            callback.assigned_agent = assigned_agent
            callback.contact = contact
            callback.save(ignore_permissions=True)
            _refresh_outreach(contact)
            return callback.name
    callback = frappe.get_doc(
        {
            "doctype": CALLBACK,
            "phone": phone,
            "due_at": due_at,
            "summary": summary,
            "contact": contact,
            "assigned_agent": assigned_agent,
        }
    )
    frappe.db.savepoint("schedule_contact_callback")
    try:
        callback.insert(ignore_permissions=True)
    except (frappe.DuplicateEntryError, frappe.UniqueValidationError):
        frappe.db.rollback(save_point="schedule_contact_callback")
        existing = frappe.db.get_value(CALLBACK, {"open_contact": contact}, "name")
        if not existing:
            raise
        callback = _lock_callback_row(existing)
        callback.due_at = due_at
        callback.summary = summary
        callback.phone = phone
        callback.assigned_agent = assigned_agent
        callback.contact = contact
        callback.save(ignore_permissions=True)
    _refresh_outreach(contact)
    return callback.name


def close_callback(*, name: str, outcome: str, note: str, user: str) -> str:
    """Complete a callback without the queue's modified check. A second close changes nothing."""
    if outcome not in OUTCOMES:
        frappe.throw(_("Select a callback outcome."))
    callback = _lock_callback_row(name)
    if callback.completed_at:
        return callback.name
    if callback.contact:
        if not frappe.has_permission("Contact", "read", doc=callback.contact, user=user):
            frappe.throw(_("You cannot update this callback."), frappe.PermissionError)
    elif not is_agent_manager(user) and callback.assigned_agent != user:
        frappe.throw(_("You cannot update this callback."), frappe.PermissionError)
    callback.result_note = _text(note)
    callback.outcome = outcome
    callback.completed_at = now_datetime()
    callback.completed_by = user
    callback.save(ignore_permissions=True)
    _refresh_outreach(callback.contact)
    return callback.name


def _lock_callback_row(name: str):
    try:
        return frappe.get_doc(CALLBACK, name, for_update=True)
    except frappe.QueryDeadlockError:
        return frappe.get_doc(CALLBACK, name, for_update=True)


def _locked_callback(name: str):
    """Lock the callback against the latest committed row.

    Permission checks earlier in the request open a snapshot. A second claim
    then hits MariaDB's "record has changed" error instead of seeing the
    winner. Outside tests, drop that read-only snapshot first. A test runs in
    one transaction, so rolling it back would discard the callback it just
    created.
    """
    if not frappe.flags.in_test:
        frappe.db.rollback()
    try:
        return frappe.get_doc(CALLBACK, name, for_update=True)
    except frappe.QueryDeadlockError:
        frappe.db.rollback()
        return frappe.get_doc(CALLBACK, name, for_update=True)


def _check_ticket(ticket: str, user: str) -> None:
    if not frappe.has_permission(TICKET, ptype="read", doc=ticket, user=user):
        frappe.throw(_("You cannot access this ticket."), frappe.PermissionError)


def _check_assignee(user: str, ticket: str | None) -> None:
    if not is_agent(user) or not frappe.db.get_value("User", user, "enabled"):
        frappe.throw(_("Select an active Helpdesk agent."))
    if ticket:
        _check_ticket(ticket, user)


def _future_due_at(value: str):
    try:
        due_at = get_datetime(value) if value else None
    except (ValueError, TypeError, OverflowError):
        due_at = None
    if not due_at or due_at.tzinfo or due_at <= now_datetime():
        frappe.throw(_("Choose a future callback time in the site time zone."))
    return due_at


def _text(value: str, required: bool = False) -> str:
    value = value.strip()
    if required and not value:
        frappe.throw(_("Enter a reason for the callback."))
    if len(value) > 1000:
        frappe.throw(_("Enter up to 1,000 characters."))
    return value


def _phone(phone: str) -> str:
    phone = re.sub(r"[\s().-]", "", phone or "")
    if not re.fullmatch(r"\+[1-9][0-9]{1,14}", phone):
        frappe.throw(_("Enter a phone number with its international country code."))
    return phone


def _contact(contact: str, user: str) -> str:
    contact = (contact or "").strip()
    if not contact:
        return ""
    if not frappe.db.exists("Contact", contact):
        frappe.throw(_("Contact not found."), frappe.DoesNotExistError)
    if not frappe.has_permission("Contact", "read", doc=contact, user=user):
        frappe.throw(_("You cannot access this contact."), frappe.PermissionError)
    return contact


def _attach_contact_labels(rows: list) -> None:
    names = sorted({row.get("contact") for row in rows if row.get("contact")})
    if not names or not frappe.has_permission("Contact", "read"):
        return
    labels = {}
    for row in frappe.get_list(
        "Contact",
        filters={"name": ["in", names]},
        fields=["name", "full_name"],
        limit=len(names),
    ):
        candidate = (row.full_name or "").strip()
        if candidate and not _is_synthetic_contact_text(candidate):
            labels[row.name] = candidate
        elif not _is_synthetic_contact_text(row.name):
            labels[row.name] = row.name
        else:
            labels[row.name] = ""
    for row in rows:
        if row.get("contact"):
            fallback = "" if _is_synthetic_contact_text(row.contact) else row.contact
            row["contact_label"] = labels.get(row.contact, fallback)


def _refresh_outreach(contact: str | None) -> None:
    if not contact:
        return
    try:
        from inchaa_custmization.integrations.ziwo.outreach import refresh_contact_summary
    except ImportError:
        return
    refresh_contact_summary(contact)
