import uuid
from unittest.mock import patch

import frappe
from frappe.email.receive import InboundMail

from helpdesk.api.contact import find_contacts, get_outbound_eligibility
from helpdesk.helpdesk.doctype.hd_ticket.api import get_ticket_contact, new
from helpdesk.test_utils import create_agent, create_contact, unique_email, unique_name


def phone_contact(number: str) -> str:
    return (
        frappe.get_doc(
            {
                "doctype": "Contact",
                "first_name": unique_name("Phone Caller"),
                "phone_nos": [{"phone": number, "is_primary_mobile_no": 1}],
            }
        )
        .insert(ignore_permissions=True)
        .name
    )


class TestAgentCreatesTicketForCustomer(frappe.tests.utils.FrappeTestCase):
    def setUp(self) -> None:
        frappe.set_user("Administrator")
        self.agent = create_agent(unique_email("new-ticket-agent")).name
        self.customer_email = unique_email("new-ticket-customer")
        self.contact = create_contact("New Ticket Customer", self.customer_email, user=False)[
            "contact"
        ]

    def tearDown(self) -> None:
        frappe.set_user("Administrator")

    def create(self, **doc):
        frappe.set_user(self.agent)
        return new({"subject": "Agent ticket", "description": "<p>Details</p>", **doc})

    def test_the_customer_is_the_requester(self) -> None:
        ticket = self.create(contact=self.contact)
        self.assertEqual(ticket.contact, self.contact)
        self.assertEqual(ticket.raised_by, self.customer_email)

    def test_a_phone_only_customer_is_shown_as_the_requester(self) -> None:
        contact = phone_contact("+971501110099")
        ticket = self.create(contact=contact)
        self.assertEqual(ticket.contact, contact)
        self.assertEqual(ticket.owner, self.agent)
        self.assertEqual(ticket.raised_by, self.agent)
        shown = get_ticket_contact(ticket.name)
        self.assertEqual(shown.name, contact)
        self.assertEqual(shown.mobile_no, "+971501110099")
        self.assertNotEqual(shown.email_id, self.agent)

    def test_a_ticket_without_a_customer_is_refused(self) -> None:
        with self.assertRaises(frappe.ValidationError):
            self.create()

    def test_a_missing_contact_is_refused(self) -> None:
        with self.assertRaises(frappe.DoesNotExistError):
            self.create(contact="no-such-contact")

    def test_a_portal_customer_still_raises_their_own_ticket(self) -> None:
        customer = create_contact("Portal Customer", unique_email("portal-customer"))
        frappe.set_user(customer["user"])
        ticket = new({"subject": "Portal ticket", "description": "<p>Help</p>"})
        self.assertEqual(ticket.raised_by, customer["user"])


class TestFindContacts(frappe.tests.utils.FrappeTestCase):
    def setUp(self) -> None:
        frappe.set_user("Administrator")
        self.agent = create_agent(unique_email("find-contacts-agent")).name

    def tearDown(self) -> None:
        frappe.set_user("Administrator")

    def test_a_phone_only_contact_is_found_by_its_digits(self) -> None:
        contact = phone_contact("+971501110098")
        frappe.set_user(self.agent)
        self.assertIn(contact, [row.name for row in find_contacts("50 111 0098")])

    def test_a_contact_is_found_by_email(self) -> None:
        email = unique_email("find-by-email")
        contact = create_contact("Find By Email", email, user=False)["contact"]
        frappe.set_user(self.agent)
        self.assertIn(contact, [row.name for row in find_contacts(email)])

    def test_a_channel_placeholder_address_is_not_shown(self) -> None:
        contact = create_contact(
            "Channel Customer", f"wa-{unique_name('x')}@wa.inchaa.invalid", user=False
        )["contact"]
        frappe.set_user(self.agent)
        row = next(row for row in find_contacts("Channel Customer") if row.name == contact)
        self.assertEqual(row.email_id, "")

    def test_customers_cannot_search_contacts(self) -> None:
        customer = create_contact("Portal Searcher", unique_email("portal-searcher"))
        frappe.set_user(customer["user"])
        with self.assertRaises(frappe.PermissionError):
            find_contacts("a")


class TestAgentOutboundChannelEmail(frappe.tests.utils.FrappeTestCase):
    def setUp(self) -> None:
        frappe.set_user("Administrator")
        self.agent = create_agent(unique_email("outbound-agent")).name
        self.other_agent = create_agent(unique_email("outbound-other-agent")).name
        self.customer_email = unique_email("outbound-customer")
        self.contact = create_contact(
            "Outbound Customer", self.customer_email, user=False
        )["contact"]

        self._prev_mute = getattr(frappe.flags, "mute_emails", None)
        self._prev_skip = frappe.db.get_single_value("HD Settings", "skip_email_workflow")
        self._prev_reply = frappe.db.get_single_value(
            "HD Settings", "enable_reply_email_via_agent"
        )
        self._prev_ack = frappe.db.get_single_value(
            "HD Settings", "send_acknowledgement_email"
        )
        self._prev_instant = frappe.db.get_single_value(
            "HD Settings", "instantly_send_email"
        )

    def tearDown(self) -> None:
        frappe.set_user("Administrator")
        frappe.flags.mute_emails = self._prev_mute
        frappe.db.set_single_value("HD Settings", "skip_email_workflow", self._prev_skip)
        frappe.db.set_single_value(
            "HD Settings", "enable_reply_email_via_agent", self._prev_reply
        )
        frappe.db.set_single_value(
            "HD Settings", "send_acknowledgement_email", self._prev_ack
        )
        frappe.db.set_single_value(
            "HD Settings", "instantly_send_email", self._prev_instant
        )

    def _ensure_support_email_account(self, outgoing: int = 1):
        prev_user = frappe.session.user
        frappe.set_user("Administrator")
        try:
            for name in frappe.get_all(
                "Email Account", filters={"email_id": "support@inchaa.com"}, pluck="name"
            ):
                frappe.delete_doc("Email Account", name, force=True)
            return frappe.get_doc(
                {
                    "doctype": "Email Account",
                    "email_account_name": unique_name("Support Outbound"),
                    "email_id": "support@inchaa.com",
                    "enable_outgoing": outgoing,
                    "enable_incoming": 1,
                    "append_to": "HD Ticket",
                    "smtp_server": "smtp.example.com",
                    "email_server": "imap.example.com",
                }
            ).insert(ignore_permissions=True)
        finally:
            frappe.set_user(prev_user)

    def _create_private_file(self, owner: str, *, is_private: int = 1, attached_to_name: str | None = None):
        prev = frappe.session.user
        frappe.set_user("Administrator")
        try:
            doc = frappe.get_doc(
                {
                    "doctype": "File",
                    "file_name": f"{unique_name('file')}.txt",
                    "content": f"hello-{unique_name('c')}".encode("utf-8"),
                    "is_private": is_private,
                }
            ).insert(ignore_permissions=True)
            updates = {"owner": owner}
            if attached_to_name:
                updates["attached_to_doctype"] = "HD Ticket"
                updates["attached_to_name"] = attached_to_name
            frappe.db.set_value("File", doc.name, updates, update_modified=False)
            doc.reload()
            return doc
        finally:
            frappe.set_user(prev)

    def test_non_agents_inactive_disabled_and_role_only_rejected(self) -> None:
        customer = create_contact("Portal User", unique_email("portal-only"))
        frappe.set_user(customer["user"])
        with self.assertRaises(frappe.PermissionError):
            get_outbound_eligibility(self.contact)
        with self.assertRaises(frappe.PermissionError):
            new(
                {"subject": "Nope", "description": "<p>Nope</p>", "contact": self.contact},
                channel="Email",
                request_id=str(uuid.uuid4()),
            )

        # Inactive HD Agent rejected
        inactive_email = unique_email("inactive-agent")
        create_agent(inactive_email)
        frappe.db.set_value("HD Agent", {"user": inactive_email}, "is_active", 0)
        frappe.set_user(inactive_email)
        with self.assertRaises(frappe.PermissionError):
            get_outbound_eligibility(self.contact)
        with self.assertRaises(frappe.PermissionError):
            new(
                {"subject": "Nope", "description": "<p>Nope</p>", "contact": self.contact},
                channel="Email",
                request_id=str(uuid.uuid4()),
            )

        # Role-only user (no HD Agent record) rejected
        role_only = frappe.get_doc(
            {
                "doctype": "User",
                "email": unique_email("role-only"),
                "first_name": "RoleOnly",
                "send_welcome_email": 0,
            }
        ).insert(ignore_permissions=True)
        role_only.add_roles("Agent")
        frappe.set_user(role_only.name)
        with self.assertRaises(frappe.PermissionError):
            get_outbound_eligibility(self.contact)
        with self.assertRaises(frappe.PermissionError):
            new(
                {"subject": "Nope", "description": "<p>Nope</p>", "contact": self.contact},
                channel="Email",
                request_id=str(uuid.uuid4()),
            )

        # Disabled User rejected even with active HD Agent
        disabled_email = unique_email("disabled-agent")
        create_agent(disabled_email)
        frappe.db.set_value("User", disabled_email, "enabled", 0)
        frappe.set_user(disabled_email)
        with self.assertRaises(frappe.PermissionError):
            get_outbound_eligibility(self.contact)

        # Administrator without active HD Agent rejected
        frappe.set_user("Administrator")
        if not frappe.db.exists("HD Agent", {"user": "Administrator"}):
            with self.assertRaises(frappe.PermissionError):
                get_outbound_eligibility(self.contact)

    def test_contact_read_denial_prevents_disclosure(self) -> None:
        frappe.set_user(self.agent)
        with patch("frappe.permissions.has_permission", return_value=False):
            with self.assertRaises(frappe.PermissionError):
                get_outbound_eligibility(self.contact)
            with self.assertRaises(frappe.PermissionError):
                new(
                    {"subject": "Denied", "description": "<p>Body</p>", "contact": self.contact},
                    channel="Email",
                    request_id=str(uuid.uuid4()),
                )

    def test_real_email_resolution_and_synthetic_domain_rejection(self) -> None:
        # Secondary real email alongside primary synthetic wa.inchaa.invalid
        tech = f"wa-{unique_name('t')}@wa.inchaa.invalid"
        real = unique_email("secondary-real")
        c_both = create_contact("Both", tech, user=False)["contact"]
        doc = frappe.get_doc("Contact", c_both)
        doc.append("email_ids", {"email_id": real, "is_primary": 0})
        doc.save(ignore_permissions=True)

        frappe.set_user(self.agent)
        elig = get_outbound_eligibility(c_both)
        self.assertTrue(elig["email"]["available"])
        self.assertEqual(elig["email"]["address"], real)

        # Reject all 4 *.inchaa.invalid domains + bare inchaa.invalid + malformed formats
        bad_candidates = [
            f"c-{unique_name('p')}@platform.inchaa.invalid",
            f"fb-{unique_name('f')}@fb.inchaa.invalid",
            f"ig-{unique_name('i')}@ig.inchaa.invalid",
            f"wa-{unique_name('w')}@wa.inchaa.invalid",
            "user@inchaa.invalid.",
            "Alice <alice@example.com>",
            "a@example.com,b@example.com",
            "bad\r@example.com",
        ]
        before = frappe.db.count("HD Ticket")
        for idx, candidate in enumerate(bad_candidates):
            frappe.set_user("Administrator")
            c_doc = frappe.get_doc(
                {
                    "doctype": "Contact",
                    "first_name": f"Bad {idx}",
                    "email_id": candidate,
                    "email_ids": [{"email_id": candidate, "is_primary": 1}],
                }
            )
            c_doc.flags.ignore_validate = True
            c_doc.db_insert()
            frappe.set_user(self.agent)
            res = get_outbound_eligibility(c_doc.name)
            self.assertFalse(res["email"]["available"], candidate)
            self.assertIsNone(res["email"]["address"], candidate)
            self.assertEqual(res["email"]["reason"], "no_real_email", candidate)
            with self.assertRaises(frappe.ValidationError):
                new(
                    {"subject": "Bad email", "description": "<p>Test</p>", "contact": c_doc.name},
                    channel="Email",
                    request_id=str(uuid.uuid4()),
                )
        self.assertEqual(frappe.db.count("HD Ticket"), before)

    def test_unmuted_email_queues_once_and_threads_inbound_reply(self) -> None:
        account = self._ensure_support_email_account(outgoing=1)
        frappe.flags.mute_emails = False
        frappe.db.set_single_value("HD Settings", "skip_email_workflow", 0)
        frappe.db.set_single_value("HD Settings", "enable_reply_email_via_agent", 1)
        frappe.db.set_single_value("HD Settings", "send_acknowledgement_email", 1)
        frappe.db.set_single_value("HD Settings", "instantly_send_email", 1)

        attachment = self._create_private_file(self.agent, is_private=1)
        before_tickets = frappe.db.count("HD Ticket")
        before_queue = frappe.db.count("Email Queue")

        frappe.set_user(self.agent)
        with patch("frappe.sendmail", wraps=frappe.sendmail) as spy_sendmail:
            result = new(
                {
                    "subject": "Outbound Email Subject",
                    "description": "<p>Hello customer</p>",
                    "contact": self.contact,
                },
                attachments=[{"name": attachment.name}],
                channel="Email",
                request_id=str(uuid.uuid4()),
            )

        self.assertEqual(result["outbound_state"], "Queued")
        self.assertEqual(frappe.db.count("HD Ticket"), before_tickets + 1)
        ticket = frappe.get_doc("HD Ticket", result["name"])
        self.assertEqual(ticket.via_customer_portal, 0)
        self.assertEqual(ticket.raised_by, self.customer_email)
        self.assertEqual(ticket.contact, self.contact)
        if frappe.get_meta("HD Ticket").has_field("inchaa_source_channel"):
            self.assertEqual(ticket.inchaa_source_channel, "Email")

        # Exactly 1 Sent Communication with message_id and exact subject (no Re:)
        comms = frappe.get_all(
            "Communication",
            filters={"reference_doctype": "HD Ticket", "reference_name": ticket.name},
            fields=["name", "sent_or_received", "subject", "message_id", "sender", "recipients"],
        )
        self.assertEqual(len(comms), 1)
        self.assertEqual(comms[0].sent_or_received, "Sent")
        self.assertEqual(comms[0].subject, "Outbound Email Subject")
        self.assertEqual(comms[0].sender, "support@inchaa.com")
        self.assertEqual(comms[0].recipients, self.customer_email)
        self.assertTrue(comms[0].message_id)

        # Delayed even when instantly_send_email=1, and zero acknowledgement emails
        self.assertEqual(spy_sendmail.call_count, 1)
        self.assertEqual(spy_sendmail.call_args.kwargs["delayed"], True)
        self.assertEqual(spy_sendmail.call_args.kwargs["now"], False)
        self.assertEqual(frappe.db.count("Email Queue"), before_queue + 1)

        # Inbound reply with In-Reply-To threads onto the same ticket
        frappe.set_user("Administrator")
        raw_reply = (
            f"From: {self.customer_email}\r\n"
            f"To: support@inchaa.com\r\n"
            f"Subject: Re: Outbound Email Subject\r\n"
            f"Message-ID: <reply-{uuid.uuid4()}@example.com>\r\n"
            f"In-Reply-To: <{comms[0].message_id}>\r\n"
            f"MIME-Version: 1.0\r\n"
            f"Content-Type: text/plain; charset=utf-8\r\n\r\n"
            f"Customer reply body\r\n"
        )
        inbound_comm = InboundMail(raw_reply, account).process()
        self.assertEqual(inbound_comm.reference_doctype, "HD Ticket")
        self.assertEqual(inbound_comm.reference_name, ticket.name)
        self.assertEqual(inbound_comm.in_reply_to, comms[0].name)

    def test_muted_email_creates_ticket_without_queue_rows(self) -> None:
        frappe.flags.mute_emails = True
        frappe.db.set_single_value("HD Settings", "send_acknowledgement_email", 1)
        before_tickets = frappe.db.count("HD Ticket")
        before_queue = frappe.db.count("Email Queue")

        frappe.set_user(self.agent)
        with patch("frappe.sendmail") as spy_sendmail:
            result = new(
                {
                    "subject": "Muted Email Ticket",
                    "description": "<p>Muted body</p>",
                    "contact": self.contact,
                },
                channel="Email",
                request_id=str(uuid.uuid4()),
            )
        self.assertEqual(result["outbound_state"], "Muted")
        self.assertEqual(frappe.db.count("HD Ticket"), before_tickets + 1)
        self.assertEqual(frappe.db.count("Email Queue"), before_queue)
        self.assertEqual(spy_sendmail.call_count, 0)
        self.assertEqual(
            frappe.db.count(
                "Communication",
                {"reference_doctype": "HD Ticket", "reference_name": result["name"]},
            ),
            0,
        )

    def test_prerequisites_and_ownership_failures_leave_zero_tickets(self) -> None:
        frappe.flags.mute_emails = False
        before = frappe.db.count("HD Ticket")

        # 1. Missing outgoing support@inchaa.com
        self._ensure_support_email_account(outgoing=0)
        frappe.db.set_single_value("HD Settings", "skip_email_workflow", 0)
        frappe.db.set_single_value("HD Settings", "enable_reply_email_via_agent", 1)
        frappe.set_user(self.agent)
        with self.assertRaises(frappe.ValidationError):
            new(
                {"subject": "No sender", "description": "<p>Test</p>", "contact": self.contact},
                channel="Email",
                request_id=str(uuid.uuid4()),
            )
        self.assertEqual(frappe.db.count("HD Ticket"), before)

        # 2. Disabled workflow
        self._ensure_support_email_account(outgoing=1)
        frappe.db.set_single_value("HD Settings", "skip_email_workflow", 1)
        with self.assertRaises(frappe.ValidationError):
            new(
                {"subject": "Skipped", "description": "<p>Test</p>", "contact": self.contact},
                channel="Email",
                request_id=str(uuid.uuid4()),
            )
        frappe.db.set_single_value("HD Settings", "skip_email_workflow", 0)
        self.assertEqual(frappe.db.count("HD Ticket"), before)

        # 3. Strict AND attachment ownership checks (foreign, public, already attached)
        foreign = self._create_private_file(self.other_agent, is_private=1)
        public_own = self._create_private_file(self.agent, is_private=0)
        already_attached = self._create_private_file(
            self.agent, is_private=1, attached_to_name="HD-EXISTING-1"
        )
        frappe.set_user(self.agent)
        with self.assertRaises(frappe.PermissionError):
            new(
                {"subject": "Foreign file", "description": "<p>Body</p>", "contact": self.contact},
                attachments=[{"name": foreign.name}],
                channel="Email",
                request_id=str(uuid.uuid4()),
            )
        with self.assertRaises(frappe.PermissionError):
            new(
                {"subject": "Public file", "description": "<p>Body</p>", "contact": self.contact},
                attachments=[{"name": public_own.name}],
                channel="Email",
                request_id=str(uuid.uuid4()),
            )
        with self.assertRaises(frappe.ValidationError):
            new(
                {"subject": "Attached file", "description": "<p>Body</p>", "contact": self.contact},
                attachments=[{"name": already_attached.name}],
                channel="Email",
                request_id=str(uuid.uuid4()),
            )

        # Foreign inline image rejected
        with self.assertRaises(frappe.PermissionError):
            new(
                {
                    "subject": "Foreign inline",
                    "description": f'<p>Look <img src="{foreign.file_url}"></p>',
                    "contact": self.contact,
                },
                channel="Email",
                request_id=str(uuid.uuid4()),
            )

        # 4. Protected doc fields rejected
        for field, value in (
            ("customer", "CUST-1"),
            ("owner", self.other_agent),
            ("status", "Closed"),
            ("inchaa_source_channel", "WhatsApp"),
        ):
            with self.assertRaises(frappe.ValidationError):
                new(
                    {
                        "subject": "Protected",
                        "description": "<p>Body</p>",
                        "contact": self.contact,
                        field: value,
                    },
                    channel="Email",
                    request_id=str(uuid.uuid4()),
                )

        # 5. Queue insertion failure rolls back savepoint with 0 orphan tickets
        with patch("frappe.sendmail", side_effect=RuntimeError("Queue failed")):
            with self.assertRaises(frappe.ValidationError):
                new(
                    {"subject": "Queue fail", "description": "<p>Body</p>", "contact": self.contact},
                    channel="Email",
                    request_id=str(uuid.uuid4()),
                )
        self.assertEqual(frappe.db.count("HD Ticket"), before)
