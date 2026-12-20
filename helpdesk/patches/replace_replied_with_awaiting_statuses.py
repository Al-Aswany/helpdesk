"""Replace legacy 'Replied' status with 'Awaiting Agent Reply' and 'Awaiting Customer Reply'.

Idempotent migration safe to run during ``bench migrate`` or directly:
1. Creates ``Awaiting Agent Reply`` (Open, Orange, order 2) and
   ``Awaiting Customer Reply`` (Paused, Blue, order 3) if missing, and aligns
   ordering for the 5 standard statuses.
2. Migrates any ``HD Ticket`` currently in ``status = "Replied"`` based on its
   latest public ``Communication`` (``communication_type = "Communication"``):
   - ``sent_or_received == "Received"`` -> ``Awaiting Agent Reply`` (``Open``)
   - otherwise -> ``Awaiting Customer Reply`` (``Paused``)
   Writes directly via ``frappe.db.set_value(..., update_modified=False)`` so no
   emails or notifications fire.
3. Updates ``HD Settings``, ``HD Service Level Agreement``, and ``HD View``
   references from ``"Replied"`` to the new statuses.
4. Deletes the legacy ``Replied`` ``HD Ticket Status`` only when zero tickets
   still reference ``"Replied"``.
"""

from __future__ import annotations

import json

import frappe


STATUS_SPECS = (
    {
        "label_agent": "Open",
        "category": "Open",
        "color": "Red",
        "order": 1,
        "enabled": 1,
    },
    {
        "label_agent": "Awaiting Agent Reply",
        "category": "Open",
        "color": "Orange",
        "order": 2,
        "enabled": 1,
        "different_view": 1,
        "label_customer": "Awaiting Support Reply",
    },
    {
        "label_agent": "Awaiting Customer Reply",
        "category": "Paused",
        "color": "Blue",
        "order": 3,
        "enabled": 1,
        "different_view": 1,
        "label_customer": "Awaiting Your Reply",
    },
    {
        "label_agent": "Resolved",
        "category": "Resolved",
        "color": "Green",
        "order": 4,
        "enabled": 1,
    },
    {
        "label_agent": "Closed",
        "category": "Resolved",
        "color": "Gray",
        "order": 5,
        "enabled": 1,
    },
)


def _replace_replied_in_json(obj):
    if isinstance(obj, str):
        return "Awaiting Customer Reply" if obj == "Replied" else obj
    if isinstance(obj, list):
        return [_replace_replied_in_json(item) for item in obj]
    if isinstance(obj, dict):
        return {k: _replace_replied_in_json(v) for k, v in obj.items()}
    return obj


def _ensure_statuses() -> None:
    for spec in STATUS_SPECS:
        name = spec["label_agent"]
        if not frappe.db.exists("HD Ticket Status", name):
            frappe.get_doc({"doctype": "HD Ticket Status", **spec}).insert(
                ignore_permissions=True
            )
            continue
        updates = {}
        current = frappe.db.get_value(
            "HD Ticket Status",
            name,
            ["category", "color", "order", "enabled", "different_view", "label_customer"],
            as_dict=True,
        )
        if not current:
            continue
        if current.order != spec["order"]:
            updates["order"] = spec["order"]
        if name in ("Awaiting Agent Reply", "Awaiting Customer Reply"):
            for key in ("category", "color", "enabled", "different_view", "label_customer"):
                if current.get(key) != spec.get(key):
                    updates[key] = spec.get(key)
        if updates:
            frappe.db.set_value(
                "HD Ticket Status", name, updates, update_modified=False
            )


def _migrate_replied_tickets() -> dict[str, int]:
    tickets = frappe.get_all(
        "HD Ticket",
        filters={"status": "Replied"},
        pluck="name",
    )
    migrated = {"awaiting_agent": 0, "awaiting_customer": 0}
    for ticket_name in tickets:
        latest = frappe.db.get_value(
            "Communication",
            {
                "reference_doctype": "HD Ticket",
                "reference_name": ticket_name,
                "communication_type": "Communication",
            },
            "sent_or_received",
            order_by="creation desc, name desc",
        )
        if latest == "Received":
            target_status = "Awaiting Agent Reply"
            target_category = "Open"
            migrated["awaiting_agent"] += 1
        else:
            target_status = "Awaiting Customer Reply"
            target_category = "Paused"
            migrated["awaiting_customer"] += 1
        frappe.db.set_value(
            "HD Ticket",
            ticket_name,
            {"status": target_status, "status_category": target_category},
            update_modified=False,
        )
    return migrated


def _update_settings_and_references() -> None:
    current = frappe.db.get_singles_dict("HD Settings")
    if current.get("default_ticket_status") == "Replied":
        frappe.db.set_single_value("HD Settings", "default_ticket_status", "Open")

    frappe.db.set_single_value("HD Settings", "auto_update_status", 1)
    frappe.db.set_single_value(
        "HD Settings", "update_status_to", "Awaiting Customer Reply"
    )
    frappe.db.set_single_value(
        "HD Settings", "ticket_reopen_status", "Awaiting Agent Reply"
    )

    if current.get("auto_close_status") == "Replied":
        frappe.db.set_single_value(
            "HD Settings", "auto_close_status", "Awaiting Customer Reply"
        )
    if current.get("send_email_feedback_on_status") == "Replied":
        frappe.db.set_single_value(
            "HD Settings", "send_email_feedback_on_status", "Awaiting Customer Reply"
        )

    for sla in frappe.get_all(
        "HD Service Level Agreement",
        fields=["name", "default_ticket_status", "ticket_reopen_status"],
    ):
        updates = {}
        if sla.default_ticket_status == "Replied":
            updates["default_ticket_status"] = "Open"
        if sla.ticket_reopen_status == "Replied":
            updates["ticket_reopen_status"] = "Awaiting Agent Reply"
        if updates:
            frappe.db.set_value(
                "HD Service Level Agreement",
                sla.name,
                updates,
                update_modified=False,
            )

    for view in frappe.get_all(
        "HD View",
        filters={"dt": "HD Ticket", "filters": ["like", "%Replied%"]},
        fields=["name", "filters"],
    ):
        raw = view.filters
        if not raw:
            continue
        try:
            parsed = json.loads(raw)
        except Exception:
            continue
        updated = _replace_replied_in_json(parsed)
        serialized = json.dumps(updated)
        if serialized != raw:
            frappe.db.set_value(
                "HD View", view.name, "filters", serialized, update_modified=False
            )


def _delete_legacy_replied_status() -> bool:
    if not frappe.db.exists("HD Ticket Status", "Replied"):
        return False
    if frappe.db.count("HD Ticket", {"status": "Replied"}) > 0:
        return False
    frappe.delete_doc(
        "HD Ticket Status", "Replied", ignore_permissions=True, force=True
    )
    return True


def migrate_replied_ticket_statuses() -> dict:
    """Ensure the new awaiting statuses exist, migrate Replied references, and remove legacy Replied."""
    if not frappe.db.table_exists("HD Ticket Status"):
        return {"skipped": True}
    _ensure_statuses()
    migrated = _migrate_replied_tickets()
    _update_settings_and_references()
    deleted_replied = _delete_legacy_replied_status()
    frappe.clear_cache(doctype="HD Ticket Status")
    frappe.clear_cache(doctype="HD Settings")
    return {
        "migrated": migrated,
        "deleted_replied": deleted_replied,
    }


def execute():
    migrate_replied_ticket_statuses()
