"""Isolated DB tests for the generic Helpdesk ticket-channel bridge."""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from helpdesk.api import channel
from helpdesk.test_utils import create_agent, make_ticket, unique_email


class TestChannelBridge(FrappeTestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        self.agent = create_agent(unique_email("channel-bridge-agent")).name

    def tearDown(self):
        frappe.set_user("Administrator")

    def test_synthetic_email_detection_uses_stratos_invalid_domains(self):
        for address in (
            "wa-123@wa.stratos.invalid",
            "fb-123@fb.stratos.invalid",
            "ig-123@ig.stratos.invalid",
            "c-123@portal.stratos.invalid",
            "WA-123@WA.STRATOS.INVALID",
        ):
            self.assertTrue(channel.is_synthetic_contact_email(address), address)
            self.assertTrue(channel.is_technical_identity(address), address)
            self.assertEqual(channel.customer_facing_email(address), "")

        self.assertFalse(channel.is_synthetic_contact_email("person@notstratos.invalid"))
        self.assertFalse(
            channel.is_synthetic_contact_email("person@wa.stratos.invalid.example.com")
        )
        self.assertEqual(
            channel.customer_facing_email("wa-123@wa.stratos.invalid", ["real@example.com"]),
            "real@example.com",
        )

    def test_registered_provider_and_channel_field_hooks_are_discovered(self):
        providers = channel.registered_providers()
        self.assertIn("whatsapp", providers)
        self.assertEqual(
            providers["whatsapp"], "stratos_omnichannel.channels.whatsapp.channel"
        )
        self.assertEqual(channel.ticket_channel_field(), "stratos_source_channel")

        loaded = channel.load_provider("whatsapp")
        self.assertIsNotNone(loaded)
        self.assertTrue(callable(loaded.get_ticket_channel))
        self.assertTrue(callable(loaded.send_ticket_reply))

    def test_email_ticket_has_no_channel_and_guest_is_denied(self):
        ticket = make_ticket(subject="Email channel test", raised_by="customer@example.com")
        frappe.set_user(self.agent)
        self.assertIsNone(channel.get_ticket_channel(ticket.name))
        self.assertIsNone(channel.get_channel(ticket.name, "whatsapp"))

        frappe.set_user("Guest")
        with self.assertRaises(frappe.PermissionError):
            channel.get_channel(ticket.name, "whatsapp")
        with self.assertRaises(frappe.PermissionError):
            channel.send_channel_reply(ticket.name, "whatsapp", "hi", "req-guest-1")

    def test_clean_descriptor_bounds_and_sanitizes_fields(self):
        cleaned = channel.clean_descriptor(
            "whatsapp",
            {
                "label": "WhatsApp",
                "icon": "whatsapp",
                "status": "ready",
                "contact": {"name": "Nadia", "identity": "+15550001234"},
                "account": {"label": "Support Line"},
                "reply": {"enabled": True, "max_length": 4096},
                "window": {"open": True, "seconds_left": 3600},
                "capabilities": {"text": True, "media": True, "templates": True},
                "outbound": [
                    {
                        "name": "OB-1",
                        "request_key": "req-1",
                        "state": "Read",
                        "body": "Hello",
                        "provider_message_id": "wamid.secret.strip",
                    }
                ],
            },
        )
        self.assertEqual(cleaned["key"], "whatsapp")
        self.assertEqual(cleaned["status"], "ready")
        self.assertTrue(cleaned["reply"]["enabled"])
        self.assertEqual(cleaned["outbound"][0]["state"], "Read")
        self.assertNotIn("provider_message_id", cleaned["outbound"][0])

    def test_provider_failure_on_technical_ticket_returns_explicit_unavailable(self):
        ticket = make_ticket(
            subject="Technical ticket fallback",
            raised_by="wa-fallback@wa.stratos.invalid",
        )
        frappe.set_user(self.agent)
        with (
            patch.object(channel.frappe, "log_error"),
            patch.object(channel, "load_provider", return_value=None),
        ):
            descriptor = channel.get_ticket_channel(ticket.name)
        self.assertIsNotNone(descriptor)
        self.assertEqual(descriptor["status"], "unavailable")
        self.assertEqual(descriptor["reason"], "lookup_failed")
        self.assertFalse(descriptor["reply"]["enabled"])
