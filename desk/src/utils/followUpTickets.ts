/**
 * Pure helpers for the Follow-up page's "My tickets" tab.
 *
 * Kept free of Vue/frappe-ui imports so Desk unit tests can exercise them
 * directly under `node --test`.
 */

const SYNTHETIC_DOMAIN_RE = /(?:wa|ig|fb|platform)\.inchaa\.invalid\b/i;

export interface FollowUpTicketLike {
  name: string;
  subject?: string | null;
  status?: string | null;
  status_category?: string | null;
  contact?: string | null;
  contact_label?: string | null;
  first_responded_on?: string | null;
  response_by?: string | null;
  modified?: string | null;
}

/**
 * True when the ticket is open / customer-replied and awaiting an agent response
 * (as opposed to `Awaiting Customer Reply` / `Paused`).
 */
export function isTicketAwaitingAgentReply(
  row: Pick<FollowUpTicketLike, "status" | "status_category">
): boolean {
  const category = (row.status_category || "").trim();
  if (category) return category === "Open";
  const status = (row.status || "").trim();
  return status === "Open" || status === "Awaiting Agent Reply";
}

/**
 * Return a clean contact label for Follow-up tables, never leaking synthetic
 * `*.inchaa.invalid` identities.
 */
export function formatFollowUpContactLabel(
  row: Pick<FollowUpTicketLike, "contact_label" | "contact">
): string {
  for (const candidate of [row.contact_label, row.contact]) {
    if (typeof candidate !== "string") continue;
    const clean = candidate.trim();
    if (!clean) continue;
    if (SYNTHETIC_DOMAIN_RE.test(clean)) continue;
    return clean;
  }
  return "";
}

/** Format a Follow-up tab label with an optional live count badge. */
export function formatFollowUpTabLabel(
  label: string,
  count?: number | null
): string {
  if (typeof count === "number" && Number.isFinite(count) && count >= 0) {
    return `${label} (${count})`;
  }
  return label;
}

/** Route target for opening a ticket from the Follow-up queue. */
export function followUpTicketRoute(ticketId: string) {
  return { name: "TicketAgent", params: { ticketId } };
}

/**
 * Client-side mirror of the server's deterministic triage ordering:
 * 1. Open / Awaiting Agent Reply before Awaiting Customer Reply / Paused.
 * 2. Among Open tickets, unfulfilled First Response SLA due earliest first.
 * 3. Most recently modified first, then ticket ID descending.
 */
export function compareFollowUpTickets(
  a: FollowUpTicketLike,
  b: FollowUpTicketLike
): number {
  const aOpen = isTicketAwaitingAgentReply(a) ? 0 : 1;
  const bOpen = isTicketAwaitingAgentReply(b) ? 0 : 1;
  if (aOpen !== bOpen) return aOpen - bOpen;

  if (aOpen === 0) {
    const aNeedsSla = !a.first_responded_on && Boolean(a.response_by) ? 0 : 1;
    const bNeedsSla = !b.first_responded_on && Boolean(b.response_by) ? 0 : 1;
    if (aNeedsSla !== bNeedsSla) return aNeedsSla - bNeedsSla;
    if (aNeedsSla === 0 && a.response_by && b.response_by) {
      const cmp = a.response_by.localeCompare(b.response_by);
      if (cmp !== 0) return cmp;
    }
  }

  const modCmp = (b.modified || "").localeCompare(a.modified || "");
  if (modCmp !== 0) return modCmp;
  return (b.name || "").localeCompare(a.name || "");
}
