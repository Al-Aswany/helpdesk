"""Deterministic phone number normalization for Contact records.

Strips formatting separators (spaces, hyphens, parentheses, dots) while
preserving a single leading ``+`` when present, so international numbers are
stored cleanly in E.164 format (e.g. ``+201000000001`` instead of
``+20-100 000-0001``).
"""

from __future__ import annotations

import re

import frappe

_PHONE_SEPARATOR_RE = re.compile(r"[\s().-]+")


def normalize_phone_number(value: str | None) -> str:
    """Normalize one phone string by removing separators and keeping one leading ``+``.

    Returns ``""`` for blank/``None`` inputs. Never mutates non-phone values.
    """
    if value is None:
        return ""
    raw = str(value).strip()
    if not raw:
        return ""
    has_plus = raw.startswith("+")
    cleaned = _PHONE_SEPARATOR_RE.sub("", raw)
    if has_plus:
        return "+" + cleaned.replace("+", "")
    return cleaned.replace("+", "")


def normalize_contact_phones(doc, method=None) -> None:
    """Normalize ``Contact.phone``, ``Contact.mobile_no``, and ``Contact Phone.phone`` in place.

    Does not touch ``email_ids``, synthetic ``*.inchaa.invalid`` addresses,
    ``user``, or ``links``.
    """
    for row in doc.get("phone_nos") or []:
        if row.get("phone") is not None:
            normalized = normalize_phone_number(row.phone)
            if row.phone != normalized:
                row.phone = normalized

    for field in ("phone", "mobile_no"):
        val = doc.get(field)
        if val is not None:
            normalized = normalize_phone_number(val)
            if val != normalized:
                doc.set(field, normalized)


def normalize_existing_contact_phones(*, commit: bool = False) -> dict[str, int]:
    """Idempotently normalize existing ``Contact`` and ``Contact Phone`` rows in place.

    Never merges duplicate Contacts and never triggers emails or permission errors.
    """
    updated_child_rows = 0
    updated_contacts = 0

    if frappe.db.table_exists("Contact Phone"):
        child_rows = frappe.db.sql(
            """
            SELECT name, phone
            FROM `tabContact Phone`
            WHERE phone IS NOT NULL AND phone != ''
              AND (
                phone LIKE '%-%'
                OR phone LIKE '% %'
                OR phone LIKE '%(%'
                OR phone LIKE '%)%'
                OR phone LIKE '%.%'
                OR phone LIKE '%\t%'
                OR phone LIKE '%\n%'
                OR phone LIKE '%\r%'
              )
            """,
            as_dict=True,
        )
        for row in child_rows:
            normalized = normalize_phone_number(row.phone)
            if normalized != row.phone:
                frappe.db.set_value(
                    "Contact Phone",
                    row.name,
                    "phone",
                    normalized,
                    update_modified=False,
                )
                updated_child_rows += 1

    if frappe.db.table_exists("Contact"):
        contact_rows = frappe.db.sql(
            """
            SELECT name, phone, mobile_no
            FROM `tabContact`
            WHERE (
                phone IS NOT NULL AND phone != ''
                AND (
                    phone LIKE '%-%'
                    OR phone LIKE '% %'
                    OR phone LIKE '%(%'
                    OR phone LIKE '%)%'
                    OR phone LIKE '%.%'
                    OR phone LIKE '%\t%'
                    OR phone LIKE '%\n%'
                    OR phone LIKE '%\r%'
                )
            ) OR (
                mobile_no IS NOT NULL AND mobile_no != ''
                AND (
                    mobile_no LIKE '%-%'
                    OR mobile_no LIKE '% %'
                    OR mobile_no LIKE '%(%'
                    OR mobile_no LIKE '%)%'
                    OR mobile_no LIKE '%.%'
                    OR mobile_no LIKE '%\t%'
                    OR mobile_no LIKE '%\n%'
                    OR mobile_no LIKE '%\r%'
                )
            )
            """,
            as_dict=True,
        )
        for row in contact_rows:
            updates = {}
            if row.phone:
                norm_phone = normalize_phone_number(row.phone)
                if norm_phone != row.phone:
                    updates["phone"] = norm_phone
            if row.mobile_no:
                norm_mobile = normalize_phone_number(row.mobile_no)
                if norm_mobile != row.mobile_no:
                    updates["mobile_no"] = norm_mobile
            if updates:
                frappe.db.set_value(
                    "Contact",
                    row.name,
                    updates,
                    update_modified=False,
                )
                updated_contacts += 1

    if commit:
        frappe.db.commit()

    return {
        "updated_contacts": updated_contacts,
        "updated_child_rows": updated_child_rows,
    }
