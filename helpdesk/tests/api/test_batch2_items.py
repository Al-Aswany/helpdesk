"""Targeted tests for Batch 2 items #1 (Tickets list column order & Contact privacy) and #8 (Create Contact)."""

import json

import frappe
from frappe.tests.utils import FrappeTestCase

from helpdesk.api.contact import create_contact as api_create_contact
from helpdesk.api.doc import get_list_data
from helpdesk.helpdesk.doctype.hd_ticket.hd_ticket import HDTicket
from helpdesk.patches.reorder_default_ticket_list_columns import (
    LEGACY_DEFAULT_KEYS,
    execute as run_reorder_patch,
)
from helpdesk.test_utils import (
    create_agent,
    delete_default_views,
    make_default_view,
    make_ticket,
    unique_email,
)


class TestBatch2TicketsListAndContact(FrappeTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.token = frappe.generate_hash(length=8)
        cls.agent = create_agent(unique_email("batch2-list-agent")).name

    def test_default_tickets_list_column_order(self) -> None:
        """Item 1: First six columns are ID, Subject, Customer, Contact, Status, Assigned To,
        followed by the remaining columns in their existing relative order."""
        expected_keys = [
            "name",
            "subject",
            "customer",
            "contact",
            "status",
            "_assign",
            "response_by",
            "resolution_by",
            "priority",
            "ticket_type",
            "agent_group",
            "feedback_rating",
            "creation",
        ]
        expected_labels = [
            "ID",
            "Subject",
            "Customer",
            "Contact",
            "Status",
            "Assigned To",
        ]

        code_cols = HDTicket.default_list_data()["columns"]
        self.assertEqual([c["key"] for c in code_cols], expected_keys)
        self.assertEqual([c["label"] for c in code_cols[:6]], expected_labels)

        delete_default_views(self.agent)
        with self.set_user(self.agent):
            result = get_list_data("HD Ticket", is_default=True, page_length=1)
        self.assertEqual([c["key"] for c in result["columns"]], expected_keys)
        self.assertEqual([c["label"] for c in result["columns"][:6]], expected_labels)

    def test_tickets_list_contact_column_never_leaks_synthetic_emails(self) -> None:
        """Item 1: Contact column label shows clean name and never exposes *.inchaa.invalid."""
        # 1. Contact with clean full_name and synthetic WhatsApp primary email
        wa_email = f"wa_{self.token}@wa.inchaa.invalid"
        wa_contact = frappe.get_doc(
            {
                "doctype": "Contact",
                "first_name": "Layla",
                "last_name": "Mansour",
                "email_ids": [{"email_id": wa_email, "is_primary": 1}],
            }
        ).insert(ignore_permissions=True)
        t_named = make_ticket(
            subject=f"{self.token} wa named",
            raised_by=wa_email,
            contact=wa_contact.name,
        )

        # 2. Ticket with blank contact and synthetic Instagram raised_by
        ig_email = f"ig_{self.token}@ig.inchaa.invalid"
        t_blank_synthetic = make_ticket(
            subject=f"{self.token} ig synthetic",
            raised_by=ig_email,
        )
        frappe.db.set_value("HD Ticket", t_blank_synthetic.name, "contact", None)

        # 3. Contact whose first_name itself was accidentally set to a synthetic platform email
        plat_email = f"c_{self.token}@platform.inchaa.invalid"
        plat_contact = frappe.get_doc(
            {
                "doctype": "Contact",
                "first_name": plat_email,
                "email_ids": [{"email_id": plat_email, "is_primary": 1}],
            }
        ).insert(ignore_permissions=True)
        t_synth_name = make_ticket(
            subject=f"{self.token} plat synth",
            raised_by=plat_email,
            contact=plat_contact.name,
        )

        with self.set_user(self.agent):
            result = get_list_data(
                "HD Ticket",
                filters=[
                    ["name", "in", [t_named.name, t_blank_synthetic.name, t_synth_name.name]]
                ],
                is_default=True,
                page_length=10,
            )

        by_name = {row.name: row for row in result["data"]}
        self.assertEqual(by_name[t_named.name]["_contact_label"], "Layla Mansour")
        self.assertEqual(by_name[t_blank_synthetic.name]["_contact_label"], "")
        self.assertEqual(by_name[t_synth_name.name]["_contact_label"], "")
        for row in by_name.values():
            self.assertNotIn(".inchaa.invalid", row.get("_contact_label") or "")

    def test_reorder_patch_updates_legacy_default_and_preserves_custom_views(self) -> None:
        """Item 1: Patch updates legacy default views idempotently and never touches custom views."""
        cols_by_key = {c["key"]: c for c in HDTicket.default_list_data()["columns"]}
        legacy_cols = [cols_by_key[k] for k in LEGACY_DEFAULT_KEYS]

        # User's saved default view with legacy order -> should be reordered
        make_default_view(self.agent, columns=legacy_cols)
        default_view_name = frappe.db.get_value(
            "HD View", {"user": self.agent, "dt": "HD Ticket", "is_default": 1}, "name"
        )

        # User's custom (non-default, non-standard) view -> must NOT be modified
        custom_cols = [cols_by_key["name"], cols_by_key["status"], cols_by_key["subject"]]
        custom_view = frappe.get_doc(
            {
                "doctype": "HD View",
                "dt": "HD Ticket",
                "label": f"Custom {self.token}",
                "user": self.agent,
                "is_default": 0,
                "is_standard": 0,
                "columns": json.dumps(custom_cols),
            }
        ).insert(ignore_permissions=True)
        self.addCleanup(frappe.delete_doc, "HD View", custom_view.name, ignore_missing=True)

        run_reorder_patch()
        # Idempotent second run
        run_reorder_patch()

        updated_default = frappe.parse_json(
            frappe.db.get_value("HD View", default_view_name, "columns")
        )
        self.assertEqual(
            [c["key"] for c in updated_default[:6]],
            ["name", "subject", "customer", "contact", "status", "_assign"],
        )

        untouched_custom = frappe.parse_json(
            frappe.db.get_value("HD View", custom_view.name, "columns")
        )
        self.assertEqual(
            [c["key"] for c in untouched_custom],
            ["name", "status", "subject"],
        )

    def test_create_contact_without_invite_creates_no_user_or_invitation(self) -> None:
        """Item 8: Creating a contact with invite=False creates Contact only; invite=True queues User Invitation."""
        email_no_invite = unique_email("batch2-no-invite")
        email_with_invite = unique_email("batch2-with-invite")

        with self.set_user(self.agent):
            name_plain = api_create_contact(
                {
                    "first_name": "Plain",
                    "last_name": "Contact",
                    "email": email_no_invite,
                },
                invite=False,
            )

        self.assertTrue(frappe.db.exists("Contact", name_plain))
        self.assertFalse(frappe.db.exists("User", email_no_invite))
        self.assertFalse(
            frappe.db.exists("User Invitation", {"email": email_no_invite, "app_name": "helpdesk"})
        )

        # Explicitly passing invite=True preserves existing invitation behavior
        with self.set_user("Administrator"):
            name_invited = api_create_contact(
                {
                    "first_name": "Invited",
                    "last_name": "Contact",
                    "email": email_with_invite,
                },
                invite=True,
            )
        self.assertTrue(frappe.db.exists("Contact", name_invited))
        self.assertTrue(
            frappe.db.exists("User Invitation", {"email": email_with_invite, "app_name": "helpdesk"})
        )
