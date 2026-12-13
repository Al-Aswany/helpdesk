import uuid

import frappe
from frappe.tests.utils import FrappeTestCase

from helpdesk.api.ticket import can_delete_ticket, delete_ticket, delete_tickets
from helpdesk.test_utils import make_ticket


def _ensure_user(email: str, roles: list[str], *, agent_active: int | None = None) -> str:
    frappe.set_user("Administrator")
    if not frappe.db.exists("User", email):
        user = frappe.get_doc(
            {
                "doctype": "User",
                "email": email,
                "first_name": email.split("@", 1)[0],
                "enabled": 1,
                "send_welcome_email": 0,
                "roles": [{"role": r} for r in roles],
            }
        )
        user.insert(ignore_permissions=True)
    else:
        user = frappe.get_doc("User", email)
        user.enabled = 1
        user.set("roles", [{"role": r} for r in roles])
        user.save(ignore_permissions=True)

    if agent_active is not None:
        if frappe.db.exists("HD Agent", email):
            frappe.db.set_value("HD Agent", email, "is_active", agent_active)
        else:
            frappe.get_doc(
                {
                    "doctype": "HD Agent",
                    "user": email,
                    "agent_name": email.split("@", 1)[0],
                    "is_active": agent_active,
                }
            ).insert(ignore_permissions=True)
    return email


class TestTicketDeletePermissions(FrappeTestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        suffix = uuid.uuid4().hex[:6]
        self.agent = _ensure_user(f"del-agent-{suffix}@example.com", ["Agent"], agent_active=1)
        self.agent_manager = _ensure_user(
            f"del-mgr-{suffix}@example.com", ["Agent", "Agent Manager"], agent_active=1
        )
        self.inactive_manager = _ensure_user(
            f"del-inact-mgr-{suffix}@example.com", ["Agent", "Agent Manager"], agent_active=0
        )
        self.system_manager = _ensure_user(
            f"del-sysmgr-{suffix}@example.com", ["System Manager"], agent_active=None
        )

    def tearDown(self):
        frappe.set_user("Administrator")

    def test_role_matrix_for_can_delete_ticket(self):
        self.assertTrue(can_delete_ticket("Administrator"))
        self.assertTrue(can_delete_ticket(self.system_manager))
        self.assertTrue(can_delete_ticket(self.agent_manager))
        self.assertFalse(can_delete_ticket(self.agent))
        self.assertFalse(can_delete_ticket(self.inactive_manager))
        self.assertFalse(can_delete_ticket("Guest"))

    def test_regular_agent_is_denied_single_and_bulk_delete(self):
        ticket = make_ticket(subject="Agent cannot delete")
        frappe.set_user(self.agent)
        with self.assertRaises(frappe.PermissionError):
            delete_ticket(ticket.name)
        with self.assertRaises(frappe.PermissionError):
            delete_tickets([ticket.name])
        frappe.set_user("Administrator")
        self.assertTrue(frappe.db.exists("HD Ticket", ticket.name))

    def test_agent_manager_can_delete_single_and_bulk(self):
        t1 = make_ticket(subject="Manager single delete")
        t2 = make_ticket(subject="Manager bulk delete 1")
        t3 = make_ticket(subject="Manager bulk delete 2")

        frappe.set_user(self.agent_manager)
        delete_ticket(t1.name)
        result = delete_tickets([t2.name, t3.name])

        self.assertEqual(result["deleted"], [t2.name, t3.name])
        self.assertEqual(result["failed"], [])
        frappe.set_user("Administrator")
        for name in (t1.name, t2.name, t3.name):
            self.assertFalse(frappe.db.exists("HD Ticket", name))

    def test_system_manager_can_delete_single_and_bulk(self):
        t1 = make_ticket(subject="SysMgr single delete")
        t2 = make_ticket(subject="SysMgr bulk delete")

        frappe.set_user(self.system_manager)
        delete_ticket(t1.name)
        result = delete_tickets([t2.name])

        self.assertEqual(result["deleted"], [t2.name])
        self.assertEqual(result["failed"], [])
        frappe.set_user("Administrator")
        self.assertFalse(frappe.db.exists("HD Ticket", t1.name))
        self.assertFalse(frappe.db.exists("HD Ticket", t2.name))
