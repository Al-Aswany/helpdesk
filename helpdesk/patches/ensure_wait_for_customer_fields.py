from helpdesk.patches.add_wait_for_customer import execute as ensure_fields


def execute():
	"""Ensure wait_for_customer and wait_requested_on custom fields exist on HD Ticket."""
	ensure_fields()
