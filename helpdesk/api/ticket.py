import frappe
from frappe import _

from helpdesk.utils import agent_only, is_admin


@frappe.whitelist()
@agent_only
def bulk_reply(ticket_ids: list, message: str, attachments: list | None = None):
    """Send the same agent reply by email to each of the given tickets.
    Goes to each ticket's raised_by, attachments (File names) copied onto every
    ticket. Checks write access on all tickets first; a failed send is logged, not
    raised. Agents only."""

    if not ticket_ids:
        return

    # dedupe but keep the order the agent picked. set() orders by hash, which varies
    # per process, and duplicates would attach the same file to a ticket twice
    ticket_ids = list(dict.fromkeys(ticket_ids))

    # Check every ticket before writing anything, so one ticket the agent cannot
    # reply to does not leave the rest of the batch half done
    tickets = []
    for ticket_id in ticket_ids:
        frappe.has_permission("HD Ticket", "write", doc=ticket_id, throw=True)
        tickets.append(frappe.get_doc("HD Ticket", ticket_id))

    link_attachments_to_tickets(attachments, ticket_ids)

    for doc in tickets:
        try:
            doc.reply_via_agent(
                message, to=doc.raised_by, attachments=attachments or []
            )
        except Exception as e:
            frappe.log_error(
                title=f"Bulk reply failed for ticket {doc.name}",
                message=str(e),
            )


def link_attachments_to_tickets(attachments: list | None, ticket_ids: list):
    if not attachments:
        return
    if not ticket_ids:
        return

    # only one attachment is created, but does not refer to any doctype/docname until now. Link it to all the tickets in context.
    # Done because, FileUploader only handles for one file, and cant upload to multiple doctypes/docnames at the same time.
    for a in attachments:
        file_doc = frappe.get_doc("File", a)
        file_doc.attached_to_doctype = "HD Ticket"
        file_doc.attached_to_name = ticket_ids[0]
        file_doc.save()

    for ticket_id in ticket_ids[1:]:
        for a in attachments:
            file_doc = frappe.get_doc("File", a)
            new_file_doc = frappe.copy_doc(file_doc)
            new_file_doc.attached_to_name = ticket_id
            new_file_doc.save()


def assign_ticket_to_agent(ticket_id, agent_id=None):
    if not ticket_id:
        return

    ticket_doc = frappe.get_doc("HD Ticket", ticket_id)

    if not agent_id:
        # assign to self
        agent_id = frappe.session.user

    if not frappe.db.exists("HD Agent", agent_id):
        frappe.throw(_("Tickets can only be assigned to agents"))

    ticket_doc.assign_agent(agent_id)
    return ticket_doc


def can_delete_ticket(user: str | None = None) -> bool:
    """Only Administrator, System Manager, and active Agent Manager may delete tickets."""
    user = user or frappe.session.user
    if not user or user == "Guest":
        return False
    if is_admin(user):
        return True
    roles = set(frappe.get_roles(user))
    if "System Manager" in roles:
        return True
    if "Agent Manager" in roles:
        if frappe.db.get_value("HD Agent", user, "is_active") == 0:
            return False
        return True
    return False


def _assert_can_delete_ticket(name: str) -> None:
    if not can_delete_ticket():
        frappe.throw(
            msg=_("Only System Managers and Agent Managers can delete tickets."),
            title=_("Not Allowed"),
            exc=frappe.PermissionError,
        )
    if not name or not frappe.db.exists("HD Ticket", name):
        frappe.throw(_("Ticket {0} not found.").format(name), frappe.DoesNotExistError)
    roles = set(frappe.get_roles(frappe.session.user))
    if not is_admin() and "System Manager" not in roles:
        frappe.has_permission("HD Ticket", "delete", doc=name, throw=True)


@frappe.whitelist()
def delete_ticket(name: str):
    """Delete a ticket cleanly. System Manager and Agent Manager only."""
    _assert_can_delete_ticket(name)
    frappe.delete_doc("HD Ticket", name, force=True, ignore_permissions=True)


@frappe.whitelist()
def delete_tickets(names: list[str] | str) -> dict:
    """Bulk-delete tickets cleanly. System Manager and Agent Manager only."""
    if not can_delete_ticket():
        frappe.throw(
            msg=_("Only System Managers and Agent Managers can delete tickets."),
            title=_("Not Allowed"),
            exc=frappe.PermissionError,
        )
    parsed = frappe.parse_json(names) if isinstance(names, str) else names
    if not isinstance(parsed, list):
        frappe.throw(_("Ticket list must be a list of ticket IDs."), frappe.ValidationError)

    unique_names = list(dict.fromkeys(str(item).strip() for item in parsed if str(item or "").strip()))
    deleted: list[str] = []
    failed: list[dict[str, str]] = []

    for idx, ticket_name in enumerate(unique_names):
        savepoint = f"delete_ticket_{idx}"
        frappe.db.savepoint(savepoint)
        try:
            _assert_can_delete_ticket(ticket_name)
            frappe.delete_doc("HD Ticket", ticket_name, force=True, ignore_permissions=True)
            frappe.db.release_savepoint(savepoint)
            deleted.append(ticket_name)
        except Exception as exc:
            frappe.db.rollback(save_point=savepoint)
            message = str(exc) or _("Failed to delete ticket.")
            failed.append({"name": ticket_name, "error": message})

    return {"deleted": deleted, "failed": failed}
