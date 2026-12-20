"""Targeted tests for Batch 3 Item 7: Follow-up pending tickets assigned to the logged-in agent."""

import frappe
from frappe.desk.form.assign_to import add as assign_ticket
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_to_date, now_datetime

from helpdesk.api.follow_up import get_my_pending_tickets, get_queue
from helpdesk.test_utils import create_agent, create_contact, make_ticket, unique_email


class TestBatch3FollowUpMyPendingTickets(FrappeTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.token = frappe.generate_hash(length=8)
        self.agent = create_agent(unique_email(f"b3-fu-agent-{self.token}")).name
        self.other_agent = create_agent(unique_email(f"b3-fu-other-{self.token}")).name
        self.portal = create_contact("B3Portal", unique_email(f"b3-fu-portal-{self.token}"))

    def _assign(self, ticket_name: str, user: str) -> None:
        assign_ticket(
            {
                "doctype": "HD Ticket",
                "name": ticket_name,
                "assign_to": [user],
            }
        )

    def test_returns_all_non_final_assigned_tickets_in_triage_order_and_excludes_final_and_others(
        self,
    ) -> None:
        now = now_datetime()

        # 1. Open ticket with unfulfilled SLA due sooner -> MUST be #1
        t_open_urgent = make_ticket(subject=f"{self.token} open urgent")
        self._assign(t_open_urgent.name, self.agent)
        frappe.db.set_value(
            "HD Ticket",
            t_open_urgent.name,
            {
                "status": "Open",
                "first_responded_on": None,
                "response_by": add_to_date(now, hours=1),
                "modified": add_to_date(now, minutes=-30),
            },
            update_modified=False,
        )

        # 2. Awaiting Agent Reply ticket (customer replied after first response) -> MUST be #2 (above Awaiting Customer Reply)
        t_open_replied_customer = make_ticket(
            subject=f"{self.token} customer replied"
        )
        self._assign(t_open_replied_customer.name, self.agent)
        frappe.db.set_value(
            "HD Ticket",
            t_open_replied_customer.name,
            {
                "status": "Awaiting Agent Reply",
                "first_responded_on": add_to_date(now, hours=-2),
                "modified": add_to_date(now, minutes=-5),
            },
            update_modified=False,
        )

        # 3. Awaiting Customer Reply (Paused) ticket assigned to me -> MUST be included (Item 7 rule: ALL non-resolved/closed)
        t_replied = make_ticket(subject=f"{self.token} replied waiting")
        self._assign(t_replied.name, self.agent)
        frappe.db.set_value(
            "HD Ticket",
            t_replied.name,
            {
                "status": "Awaiting Customer Reply",
                "modified": add_to_date(now, minutes=-1),
            },
            update_modified=False,
        )

        # 4. Resolved & Closed tickets assigned to me -> MUST be excluded
        t_resolved = make_ticket(subject=f"{self.token} resolved")
        self._assign(t_resolved.name, self.agent)
        frappe.db.set_value("HD Ticket", t_resolved.name, "status", "Resolved", update_modified=False)

        t_closed = make_ticket(subject=f"{self.token} closed")
        self._assign(t_closed.name, self.agent)
        frappe.db.set_value("HD Ticket", t_closed.name, "status", "Closed", update_modified=False)

        # 5. Open ticket assigned ONLY to another agent -> MUST be excluded
        t_other = make_ticket(subject=f"{self.token} other agent")
        self._assign(t_other.name, self.other_agent)

        # 6. Unassigned Open ticket -> MUST be excluded from my_tickets
        t_unassigned = make_ticket(subject=f"{self.token} unassigned")

        with self.set_user(self.agent):
            res = get_queue(view="my_tickets")
            alias_res = get_my_pending_tickets()

        names = [row["name"] for row in res["rows"]]
        self.assertEqual(names, [row["name"] for row in alias_res["rows"]])

        # Exact expected membership and triage order
        self.assertEqual(
            names,
            [t_open_urgent.name, t_open_replied_customer.name, t_replied.name],
        )
        self.assertNotIn(t_resolved.name, names)
        self.assertNotIn(t_closed.name, names)
        self.assertNotIn(t_other.name, names)
        self.assertNotIn(t_unassigned.name, names)

        # Status categories clearly distinguish Open vs Paused (Awaiting Customer Reply)
        by_name = {row["name"]: row for row in res["rows"]}
        self.assertEqual(by_name[t_open_urgent.name]["status_category"], "Open")
        self.assertEqual(by_name[t_open_replied_customer.name]["status_category"], "Open")
        self.assertEqual(by_name[t_replied.name]["status_category"], "Paused")

        # Counts reflect exact pending ticket count for this agent
        self.assertEqual(res["counts"]["my_tickets"], 3)

    def test_masks_synthetic_contact_emails_and_strips_raised_by(self) -> None:
        wa_email = f"wa_{self.token}@wa.inchaa.invalid"
        wa_contact = frappe.get_doc(
            {
                "doctype": "Contact",
                "first_name": "Kareem",
                "last_name": "Nasser",
                "email_ids": [{"email_id": wa_email, "is_primary": 1}],
            }
        ).insert(ignore_permissions=True)
        t_wa = make_ticket(
            subject=f"{self.token} wa follow-up",
            raised_by=wa_email,
            contact=wa_contact.name,
        )
        self._assign(t_wa.name, self.agent)

        ig_email = f"ig_{self.token}@ig.inchaa.invalid"
        t_ig_blank = make_ticket(
            subject=f"{self.token} ig blank contact",
            raised_by=ig_email,
        )
        frappe.db.set_value("HD Ticket", t_ig_blank.name, "contact", None)
        self._assign(t_ig_blank.name, self.agent)

        with self.set_user(self.agent):
            res = get_queue(view="my_tickets")

        by_name = {row["name"]: row for row in res["rows"]}
        self.assertEqual(by_name[t_wa.name]["contact_label"], "Kareem Nasser")
        self.assertEqual(by_name[t_ig_blank.name]["contact_label"], "")
        for row in (by_name[t_wa.name], by_name[t_ig_blank.name]):
            self.assertNotIn("raised_by", row)
            self.assertNotIn(".inchaa.invalid", row.get("contact_label") or "")

    def test_rejects_guest_and_portal_users(self) -> None:
        for user in ("Guest", self.portal["user"]):
            with self.set_user(user):
                with self.assertRaises(frappe.PermissionError):
                    get_queue(view="my_tickets")
                with self.assertRaises(frappe.PermissionError):
                    get_my_pending_tickets()
