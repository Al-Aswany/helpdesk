"""Comprehensive tests for Item 1 (Awaiting statuses) and Item 4 (E.164 phone normalization)."""

from __future__ import annotations

import frappe
from frappe.desk.form.assign_to import add as assign_ticket
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_to_date, now_datetime

from helpdesk.api.contact import create_contact, edit_contact
from helpdesk.api.follow_up import get_queue
from helpdesk.patches.replace_replied_with_awaiting_statuses import (
    migrate_replied_ticket_statuses,
)
from helpdesk.phone_utils import (
    normalize_existing_contact_phones,
    normalize_phone_number,
)
from helpdesk.test_utils import create_agent, make_ticket, unique_email


def _insert_comm(
    ticket: str,
    *,
    direction: str,
    medium: str = "Email",
    sender: str = "sender@example.com",
    content: str = "<p>hello</p>",
):
    doc = frappe.get_doc(
        {
            "doctype": "Communication",
            "communication_type": "Communication",
            "communication_medium": medium,
            "sent_or_received": direction,
            "subject": "Re: test",
            "sender": sender,
            "content": content,
            "status": "Linked",
            "reference_doctype": "HD Ticket",
            "reference_name": ticket,
        }
    )
    doc.insert(ignore_permissions=True)
    return doc


class TestItem1AwaitingStatuses(FrappeTestCase):
    def setUp(self) -> None:
        super().setUp()
        frappe.set_user("Administrator")
        self.token = frappe.generate_hash(length=8)
        self.prev_settings = frappe.db.get_value(
            "HD Settings",
            "HD Settings",
            [
                "auto_update_status",
                "update_status_to",
                "ticket_reopen_status",
                "enable_reply_email_via_agent",
                "enable_reply_email_to_agent",
            ],
            as_dict=True,
        )
        frappe.db.set_single_value("HD Settings", "auto_update_status", 1)
        frappe.db.set_single_value(
            "HD Settings", "update_status_to", "Awaiting Customer Reply"
        )
        frappe.db.set_single_value(
            "HD Settings", "ticket_reopen_status", "Awaiting Agent Reply"
        )
        frappe.db.set_single_value("HD Settings", "enable_reply_email_via_agent", 0)
        frappe.db.set_single_value("HD Settings", "enable_reply_email_to_agent", 0)

    def tearDown(self) -> None:
        frappe.set_user("Administrator")
        for key, value in (self.prev_settings or {}).items():
            frappe.db.set_single_value("HD Settings", key, value)
        super().tearDown()

    def test_status_catalog_and_settings_defaults(self) -> None:
        rows = {
            row.name: row
            for row in frappe.get_all(
                "HD Ticket Status",
                fields=["name", "category", "color", "order", "label_agent", "label_customer"],
            )
        }
        self.assertIn("Awaiting Agent Reply", rows)
        self.assertIn("Awaiting Customer Reply", rows)
        self.assertNotIn("Replied", rows)
        self.assertEqual(rows["Open"].category, "Open")
        self.assertEqual(rows["Open"].color, "Red")
        self.assertEqual(rows["Open"].order, 1)
        self.assertEqual(rows["Awaiting Agent Reply"].category, "Open")
        self.assertEqual(rows["Awaiting Agent Reply"].color, "Orange")
        self.assertEqual(rows["Awaiting Agent Reply"].order, 2)
        self.assertEqual(rows["Awaiting Customer Reply"].category, "Paused")
        self.assertEqual(rows["Awaiting Customer Reply"].color, "Blue")
        self.assertEqual(rows["Awaiting Customer Reply"].order, 3)
        self.assertEqual(rows["Resolved"].category, "Resolved")
        self.assertEqual(rows["Resolved"].order, 4)
        self.assertEqual(rows["Closed"].category, "Resolved")
        self.assertEqual(rows["Closed"].order, 5)

    def test_email_chat_portal_transitions_and_internal_comment_isolation(self) -> None:
        # 1. Brand-new ticket starts as Open
        ticket = make_ticket(subject=f"{self.token} lifecycle")
        self.assertEqual(ticket.status, "Open")
        self.assertEqual(ticket.status_category, "Open")

        # 2. Internal comment never changes status or first_responded_on
        ticket.new_comment("<p>Internal agent note</p>")
        ticket.reload()
        self.assertEqual(ticket.status, "Open")
        self.assertIsNone(ticket.first_responded_on)

        # 3. Agent public Email reply moves Open -> Awaiting Customer Reply (Paused SLA)
        ticket.reply_via_agent(message="<p>We are checking</p>", to="customer@example.com")
        ticket.reload()
        self.assertEqual(ticket.status, "Awaiting Customer Reply")
        self.assertEqual(ticket.status_category, "Paused")
        if ticket.sla:
            self.assertEqual(ticket.agreement_status, "Paused")

        # 4. Inbound Email customer reply moves Awaiting Customer Reply -> Awaiting Agent Reply (Open SLA)
        _insert_comm(
            ticket.name,
            direction="Received",
            medium="Email",
            sender="customer@example.com",
            content="<p>Here are the details</p>",
        )
        ticket.reload()
        self.assertEqual(ticket.status, "Awaiting Agent Reply")
        self.assertEqual(ticket.status_category, "Open")
        if ticket.sla:
            self.assertNotEqual(ticket.agreement_status, "Paused")

        # 5. Agent Chat outbound reply moves Awaiting Agent Reply -> Awaiting Customer Reply
        _insert_comm(
            ticket.name,
            direction="Sent",
            medium="Chat",
            sender="agent@example.com",
            content="<p>Got it, please confirm</p>",
        )
        ticket.reload()
        self.assertEqual(ticket.status, "Awaiting Customer Reply")
        self.assertEqual(ticket.status_category, "Paused")

        # 6. Portal customer reply moves Awaiting Customer Reply -> Awaiting Agent Reply & cancels armed wait
        ticket.arm_customer_wait()
        ticket.create_communication_via_contact("<p>Confirmed on portal</p>", new_ticket=False)
        ticket.reload()
        self.assertEqual(ticket.status, "Awaiting Agent Reply")
        self.assertEqual(ticket.status_category, "Open")
        self.assertFalse(ticket.inchaa_wait_for_customer)

        # 7. After clearing the superseded wait, agent Chat reply moves -> Awaiting Customer Reply,
        #    and inbound Chat customer reply moves -> Awaiting Agent Reply
        ticket.clear_customer_wait()
        _insert_comm(
            ticket.name,
            direction="Sent",
            medium="Chat",
            sender="agent@example.com",
            content="<p>Anything else?</p>",
        )
        ticket.reload()
        self.assertEqual(ticket.status, "Awaiting Customer Reply")
        _insert_comm(
            ticket.name,
            direction="Received",
            medium="Chat",
            sender="customer@example.com",
            content="<p>One more question</p>",
        )
        ticket.reload()
        self.assertEqual(ticket.status, "Awaiting Agent Reply")
        self.assertEqual(ticket.status_category, "Open")

    def test_follow_up_prioritizes_open_and_awaiting_agent_over_awaiting_customer(self) -> None:
        agent = create_agent(unique_email(f"b4-fu-{self.token}")).name
        now = now_datetime()

        t_open = make_ticket(subject=f"{self.token} brand new")
        t_await_agent = make_ticket(subject=f"{self.token} customer replied")
        t_await_cust = make_ticket(subject=f"{self.token} agent replied")

        for t in (t_open, t_await_agent, t_await_cust):
            assign_ticket({"doctype": "HD Ticket", "name": t.name, "assign_to": [agent]})

        frappe.db.set_value(
            "HD Ticket",
            t_open.name,
            {
                "status": "Open",
                "status_category": "Open",
                "first_responded_on": None,
                "response_by": add_to_date(now, hours=1),
                "modified": add_to_date(now, minutes=-20),
            },
            update_modified=False,
        )
        frappe.db.set_value(
            "HD Ticket",
            t_await_agent.name,
            {
                "status": "Awaiting Agent Reply",
                "status_category": "Open",
                "first_responded_on": add_to_date(now, hours=-2),
                "modified": add_to_date(now, minutes=-10),
            },
            update_modified=False,
        )
        frappe.db.set_value(
            "HD Ticket",
            t_await_cust.name,
            {
                "status": "Awaiting Customer Reply",
                "status_category": "Paused",
                "first_responded_on": add_to_date(now, hours=-1),
                "modified": add_to_date(now, minutes=-1),
            },
            update_modified=False,
        )

        with self.set_user(agent):
            res = get_queue(view="my_tickets")

        names = [row["name"] for row in res["rows"]]
        self.assertEqual(names, [t_open.name, t_await_agent.name, t_await_cust.name])
        by_name = {row["name"]: row for row in res["rows"]}
        self.assertEqual(by_name[t_open.name]["status_category"], "Open")
        self.assertEqual(by_name[t_await_agent.name]["status_category"], "Open")
        self.assertEqual(by_name[t_await_cust.name]["status_category"], "Paused")

    def test_legacy_replied_migration_direction_and_idempotency(self) -> None:
        # Temporarily re-create legacy 'Replied' status and two tickets in it
        if not frappe.db.exists("HD Ticket Status", "Replied"):
            frappe.get_doc(
                {
                    "doctype": "HD Ticket Status",
                    "label_agent": "Replied",
                    "category": "Paused",
                    "color": "Blue",
                    "enabled": 1,
                    "order": 99,
                }
            ).insert(ignore_permissions=True)

        t_sent = make_ticket(subject=f"{self.token} legacy sent")
        _insert_comm(t_sent.name, direction="Sent", medium="Chat", content="<p>agent</p>")
        frappe.db.set_value(
            "HD Ticket",
            t_sent.name,
            {"status": "Replied", "status_category": "Paused"},
            update_modified=False,
        )

        t_recv = make_ticket(subject=f"{self.token} legacy received")
        _insert_comm(t_recv.name, direction="Sent", medium="Chat", content="<p>agent</p>")
        _insert_comm(t_recv.name, direction="Received", medium="Chat", content="<p>customer</p>")
        frappe.db.set_value(
            "HD Ticket",
            t_recv.name,
            {"status": "Replied", "status_category": "Paused"},
            update_modified=False,
        )

        first_run = migrate_replied_ticket_statuses()
        self.assertEqual(first_run["migrated"]["awaiting_customer"], 1)
        self.assertEqual(first_run["migrated"]["awaiting_agent"], 1)
        self.assertTrue(first_run["deleted_replied"])

        t_sent.reload()
        t_recv.reload()
        self.assertEqual(t_sent.status, "Awaiting Customer Reply")
        self.assertEqual(t_sent.status_category, "Paused")
        self.assertEqual(t_recv.status, "Awaiting Agent Reply")
        self.assertEqual(t_recv.status_category, "Open")
        self.assertFalse(frappe.db.exists("HD Ticket Status", "Replied"))

        # Second run is a clean idempotent no-op
        second_run = migrate_replied_ticket_statuses()
        self.assertEqual(second_run["migrated"]["awaiting_customer"], 0)
        self.assertEqual(second_run["migrated"]["awaiting_agent"], 0)
        self.assertFalse(second_run["deleted_replied"])


class TestItem4PhoneNormalization(FrappeTestCase):
    def setUp(self) -> None:
        super().setUp()
        frappe.set_user("Administrator")
        self.token = frappe.generate_hash(length=8)

    def test_helper_normalizes_formatted_values_and_handles_blanks(self) -> None:
        self.assertEqual(normalize_phone_number("+20-100 000-0001"), "+201000000001")
        self.assertEqual(normalize_phone_number("+971 (50) 000.0001"), "+971500000001")
        self.assertEqual(normalize_phone_number("  ++971-50 000 0002 "), "+971500000002")
        self.assertEqual(normalize_phone_number("050-000-0003"), "0500000003")
        self.assertEqual(normalize_phone_number(""), "")
        self.assertEqual(normalize_phone_number("   "), "")
        self.assertEqual(normalize_phone_number(None), "")

    def test_contact_save_and_api_store_clean_e164_without_touching_synthetic_email(self) -> None:
        synth_email = f"wa_{self.token}@wa.inchaa.invalid"
        contact = frappe.get_doc(
            {
                "doctype": "Contact",
                "first_name": f"NormTest-{self.token}",
                "email_ids": [{"email_id": synth_email, "is_primary": 1}],
                "phone_nos": [
                    {
                        "phone": "+20-100 000-0001",
                        "is_primary_phone": 1,
                        "is_primary_mobile_no": 1,
                    },
                    {
                        "phone": "+971 (50) 000.0002",
                        "is_primary_phone": 0,
                        "is_primary_mobile_no": 0,
                    },
                ],
            }
        ).insert(ignore_permissions=True)

        contact.reload()
        self.assertEqual(contact.phone, "+201000000001")
        self.assertEqual(contact.mobile_no, "+201000000001")
        self.assertEqual(
            [row.phone for row in contact.phone_nos],
            ["+201000000001", "+971500000002"],
        )
        # Synthetic email is completely preserved
        self.assertEqual(contact.email_id, synth_email)
        self.assertEqual([row.email_id for row in contact.email_ids], [synth_email])

        # Helpdesk create_contact + edit_contact normalize formatted numbers cleanly
        created_name = create_contact(
            {
                "first_name": f"ApiCreate-{self.token}",
                "email": unique_email(f"b4-api-{self.token}"),
                "phone": "+971-50 000-0009",
            }
        )
        created = frappe.get_doc("Contact", created_name)
        self.assertEqual(created.phone, "+971500000009")
        self.assertEqual(created.mobile_no, "+971500000009")
        self.assertEqual(created.phone_nos[0].phone, "+971500000009")

        edit_contact(
            created_name,
            {
                "phone_nos": [
                    {"phone": "+20 (100) 000.0008", "is_primary": True},
                ]
            },
        )
        created.reload()
        self.assertEqual(created.phone, "+201000000008")
        self.assertEqual(created.mobile_no, "+201000000008")
        self.assertEqual(created.phone_nos[0].phone, "+201000000008")

    def test_existing_records_patch_normalizes_in_place_without_merging_duplicates(self) -> None:
        synth_a = f"wa_a_{self.token}@wa.inchaa.invalid"
        synth_b = f"wa_b_{self.token}@wa.inchaa.invalid"
        c1 = frappe.get_doc(
            {
                "doctype": "Contact",
                "first_name": f"DupA-{self.token}",
                "email_ids": [{"email_id": synth_a, "is_primary": 1}],
                "phone_nos": [
                    {"phone": "+971500000077", "is_primary_phone": 1, "is_primary_mobile_no": 1}
                ],
            }
        ).insert(ignore_permissions=True)
        c2 = frappe.get_doc(
            {
                "doctype": "Contact",
                "first_name": f"DupB-{self.token}",
                "email_ids": [{"email_id": synth_b, "is_primary": 1}],
                "phone_nos": [
                    {"phone": "+971500000077", "is_primary_phone": 1, "is_primary_mobile_no": 1}
                ],
            }
        ).insert(ignore_permissions=True)

        # Simulate legacy dashed values directly in SQL (bypassing before_validate)
        frappe.db.set_value(
            "Contact",
            c1.name,
            {"phone": "+971-50 000-0077", "mobile_no": "+971-50 000-0077"},
            update_modified=False,
        )
        frappe.db.set_value(
            "Contact Phone",
            c1.phone_nos[0].name,
            "phone",
            "+971-50 000-0077",
            update_modified=False,
        )
        frappe.db.set_value(
            "Contact",
            c2.name,
            {"phone": "+971 (50) 000.0077", "mobile_no": "+971 (50) 000.0077"},
            update_modified=False,
        )
        frappe.db.set_value(
            "Contact Phone",
            c2.phone_nos[0].name,
            "phone",
            "+971 (50) 000.0077",
            update_modified=False,
        )

        stats = normalize_existing_contact_phones()
        self.assertGreaterEqual(stats["updated_contacts"], 2)
        self.assertGreaterEqual(stats["updated_child_rows"], 2)

        # Both duplicate Contacts still exist (NEVER merged) with clean E.164 and untouched synthetic emails
        self.assertTrue(frappe.db.exists("Contact", c1.name))
        self.assertTrue(frappe.db.exists("Contact", c2.name))
        c1.reload()
        c2.reload()
        self.assertEqual(c1.phone, "+971500000077")
        self.assertEqual(c1.mobile_no, "+971500000077")
        self.assertEqual(c1.phone_nos[0].phone, "+971500000077")
        self.assertEqual(c1.email_id, synth_a)
        self.assertEqual(c2.phone, "+971500000077")
        self.assertEqual(c2.mobile_no, "+971500000077")
        self.assertEqual(c2.phone_nos[0].phone, "+971500000077")
        self.assertEqual(c2.email_id, synth_b)

        # Re-running is an idempotent no-op
        repeat = normalize_existing_contact_phones()
        self.assertEqual(repeat["updated_contacts"], 0)
        self.assertEqual(repeat["updated_child_rows"], 0)
