"""Idempotent patch to normalize existing Contact phone numbers without dashes/spaces."""

from helpdesk.phone_utils import normalize_existing_contact_phones


def execute():
    normalize_existing_contact_phones()
