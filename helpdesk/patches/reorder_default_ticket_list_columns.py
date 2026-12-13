import json

import frappe

from helpdesk.helpdesk.doctype.hd_ticket.hd_ticket import HDTicket

LEGACY_DEFAULT_KEYS = [
    "name",
    "subject",
    "status",
    "response_by",
    "resolution_by",
    "_assign",
    "customer",
    "priority",
    "ticket_type",
    "agent_group",
    "contact",
    "feedback_rating",
    "creation",
]

STANDARD_TICKET_VIEWS = (
    "STD-VIEW-SLA-ALERTS",
    "STD-VIEW-RECENTLY-ASSIGNED-TICKETS",
    "STD-VIEW-PENDING-TICKETS",
)


def _column_keys(columns) -> list[str]:
    if not isinstance(columns, list):
        return []
    return [col.get("key") for col in columns if isinstance(col, dict) and col.get("key")]


def _reordered_columns(columns: list[dict]) -> list[dict]:
    """Reorder columns matching the legacy default layout to the new first-six order."""
    default_order = [col["key"] for col in HDTicket.default_list_data()["columns"]]
    by_key = {col.get("key"): col for col in columns if isinstance(col, dict) and col.get("key")}
    ordered = [by_key[key] for key in default_order if key in by_key]
    for col in columns:
        key = col.get("key") if isinstance(col, dict) else None
        if key and key not in default_order:
            ordered.append(col)
    return ordered


def execute():
    """Idempotently reorder default & standard HD Ticket list views to:
    ID -> Subject -> Customer -> Contact -> Status -> Assigned To -> remaining.

    User-created custom views (is_default=0, is_standard=0) and customized
    default views (whose column list differs from the legacy default) are left
    untouched.
    """
    if not frappe.db.table_exists("HD View"):
        return

    candidates = frappe.get_all(
        "HD View",
        filters={"dt": "HD Ticket"},
        fields=["name", "is_default", "is_standard", "columns"],
    )
    for view in candidates:
        is_target_standard = view.name in STANDARD_TICKET_VIEWS and bool(view.is_standard)
        is_target_default = bool(view.is_default)
        if not (is_target_standard or is_target_default):
            continue
        columns = frappe.parse_json(view.columns) if view.columns else []
        if not isinstance(columns, list) or not columns:
            continue
        if _column_keys(columns) != LEGACY_DEFAULT_KEYS:
            continue
        updated = _reordered_columns(columns)
        frappe.db.set_value(
            "HD View",
            view.name,
            "columns",
            json.dumps(updated, separators=(",", ":")),
            update_modified=False,
        )
