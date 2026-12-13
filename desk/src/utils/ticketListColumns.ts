const SYNTHETIC_CONTACT_DOMAINS = new Set([
  "platform.inchaa.invalid",
  "fb.inchaa.invalid",
  "ig.inchaa.invalid",
  "wa.inchaa.invalid",
]);

const SYNTHETIC_DOMAIN_RE = /(?:wa|ig|fb|platform)\.inchaa\.invalid\b/i;

/**
 * First six default Tickets list columns (followed by the remaining standard
 * columns in their existing relative order).
 */
export const DEFAULT_TICKET_LIST_FIRST_SIX_KEYS = [
  "name",
  "subject",
  "customer",
  "contact",
  "status",
  "_assign",
] as const;

export const DEFAULT_TICKET_LIST_COLUMN_KEYS = [
  ...DEFAULT_TICKET_LIST_FIRST_SIX_KEYS,
  "response_by",
  "resolution_by",
  "priority",
  "ticket_type",
  "agent_group",
  "feedback_rating",
  "creation",
] as const;

export function containsSyntheticContactIdentity(
  value: string | null | undefined
): boolean {
  if (typeof value !== "string") return false;
  const trimmed = value.trim().toLowerCase();
  if (!trimmed) return false;
  const at = trimmed.indexOf("@");
  if (at > 0 && at === trimmed.lastIndexOf("@")) {
    const domain = trimmed.slice(at + 1).replace(/\.$/, "");
    if (SYNTHETIC_CONTACT_DOMAINS.has(domain)) return true;
  }
  return SYNTHETIC_DOMAIN_RE.test(trimmed);
}

/**
 * Render a clean, human-readable contact label for the Tickets list `Contact`
 * column without ever leaking synthetic `*.inchaa.invalid` identities.
 */
export function formatTicketContactLabel(
  contactLabel: string | null | undefined,
  rawContact: string | null | undefined
): string {
  for (const candidate of [contactLabel, rawContact]) {
    if (typeof candidate !== "string") continue;
    const clean = candidate.trim();
    if (!clean) continue;
    if (containsSyntheticContactIdentity(clean)) continue;
    return clean;
  }
  return "";
}
