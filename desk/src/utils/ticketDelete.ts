/**
 * Pure helpers for ticket deletion authorization, error extraction, and bulk feedback.
 * Nothing here imports Vue or frappe-ui so it can be exercised directly with `node --test`.
 */

export interface DeleteAuthFlags {
  isAdmin?: boolean | null;
  isManager?: boolean | null;
}

export interface BulkDeleteFailure {
  name: string;
  error?: string | null;
}

export interface BulkDeleteResult {
  deleted?: string[] | null;
  failed?: BulkDeleteFailure[] | null;
}

/**
 * Only System Manager (`isAdmin`) and Agent Manager (`isManager`) may delete tickets.
 * Regular Agent users must not see Delete Ticket actions.
 */
export function canDeleteTickets(auth: DeleteAuthFlags | null | undefined): boolean {
  return Boolean(auth?.isAdmin || auth?.isManager);
}

function stripTags(raw: string): string {
  return raw.replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").trim();
}

/**
 * Turn a Frappe/frappe-ui error rejection into a plain string suitable for `toast.error`.
 */
export function extractDeleteErrorMessage(err: unknown, fallback: string): string {
  if (typeof err === "string") {
    const clean = stripTags(err);
    return clean || fallback;
  }
  if (err && typeof err === "object") {
    const obj = err as {
      messages?: unknown;
      _server_messages?: unknown;
      message?: unknown;
      exc_type?: unknown;
    };
    if (Array.isArray(obj.messages)) {
      const first = obj.messages.find(
        (m): m is string => typeof m === "string" && stripTags(m).length > 0
      );
      if (first) return stripTags(first);
    }
    if (typeof obj._server_messages === "string" && obj._server_messages.trim()) {
      try {
        const parsed = JSON.parse(obj._server_messages);
        if (Array.isArray(parsed)) {
          for (const entry of parsed) {
            const inner = typeof entry === "string" ? JSON.parse(entry) : entry;
            if (inner && typeof inner.message === "string") {
              const clean = stripTags(inner.message);
              if (clean) return clean;
            }
          }
        }
      } catch {
        // Fall through to message/fallback.
      }
    }
    if (typeof obj.message === "string") {
      const clean = stripTags(obj.message);
      if (clean && clean !== "Error") return clean;
    }
  }
  return fallback;
}

export interface BulkDeleteToastPlan {
  successMessage: string | null;
  errorMessages: string[];
}

export function formatBulkDeleteFeedback(
  result: BulkDeleteResult | null | undefined,
  fallbackError = "Failed to delete ticket(s)."
): BulkDeleteToastPlan {
  const deleted = Array.isArray(result?.deleted) ? result!.deleted : [];
  const failed = Array.isArray(result?.failed) ? result!.failed : [];

  const successMessage =
    deleted.length > 0
      ? deleted.length === 1
        ? "1 ticket deleted successfully."
        : `${deleted.length} tickets deleted successfully.`
      : null;

  const errorMessages = failed.map((item) => {
    const reason = item.error ? stripTags(String(item.error)) : fallbackError;
    return item.name ? `Ticket #${item.name}: ${reason}` : reason;
  });

  if (!successMessage && errorMessages.length === 0) {
    return { successMessage: null, errorMessages: [fallbackError] };
  }

  return { successMessage, errorMessages };
}
