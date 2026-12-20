/**
 * Pure helpers for tickets that are answered outside email (see
 * `helpdesk.api.channel`). Nothing in this file imports Vue, frappe-ui or an
 * alias, so it can be exercised with `node --test` on its own.
 *
 * Text that reaches the UI from a customer, a provider error or the backend is
 * always rendered through interpolation. These helpers never produce HTML.
 */

export type OutboundState =
  | "Queued"
  | "Sending"
  | "Accepted"
  | "Sent"
  | "Delivered"
  | "Read"
  | "Blocked"
  | "Failed"
  | "Uncertain"
  | "Confirmed"
  | "Conflict"
  | "Superseded";

export interface OutboundRow {
  name: string;
  request_key: string | null;
  state: OutboundState | string;
  reason: string | null;
  error_summary: string | null;
  failure_code?: string | null;
  failure_title?: string | null;
  communication: string | null;
  body: string | null;
  requested_by: string | null;
  creation: string | null;
  queued_at: string | null;
  sending_started_at: string | null;
  accepted_at: string | null;
  completed_at: string | null;
  intent_kind?: string | null;
  attachment_name?: string | null;
  template_name?: string | null;
  template_language?: string | null;
}

export interface ChannelDescriptor {
  key: string;
  label: string;
  icon: string | null;
  status: "ready" | "unavailable";
  reason: string | null;
  contact: { name: string; identity: string };
  account: { label: string };
  reply: { enabled: boolean; max_length: number | null };
  window: { open: boolean; reason: string | null; seconds_left: number };
  capabilities: {
    text: boolean;
    media: boolean;
    templates: boolean;
    media_limits?: Record<"image" | "audio" | "video" | "document", number>;
    accept?: string[];
  };
  templates?: {
    name: string;
    language: string;
    label: string;
    body: string;
    parameter_count: number;
  }[];
  current_ticket: string | null;
  outbound: OutboundRow[];
}

export interface SendResult {
  ok: boolean;
  state: string;
  reason: string | null;
  outbox: string | null;
  error: string | null;
  communication: string | null;
  request_id: string | null;
  message: string | null;
}

export type ActivitiesState = "loading" | "loaded" | "error";

export type ReplyMode =
  | { mode: "email" }
  | { mode: "checking" }
  | {
      mode: "channel";
      descriptor: ChannelDescriptor;
      canSend: boolean;
      /** Why sending is off even though the composer is shown. */
      holdReason: string | null;
    }
  | {
      mode: "unavailable";
      descriptor: ChannelDescriptor | null;
      reason: string;
    };

/** ".invalid" can never receive mail (RFC 2606), so it marks a technical identity. */
export function isTechnicalIdentity(address: string | null | undefined) {
  return (
    typeof address === "string" &&
    address.trim().toLowerCase().endsWith(".invalid")
  );
}

/**
 * Decide how a ticket is answered.
 *
 * Fails closed: a ticket whose address is technical never gets the email
 * composer, whether the channel lookup is still loading, failed or found no
 * provider. A descriptor from the server always wins.
 */
export function resolveReplyChannel(input: {
  descriptor: ChannelDescriptor | null | undefined;
  raisedBy: string | null | undefined;
  activities: ActivitiesState;
}): ReplyMode {
  const { descriptor, raisedBy, activities } = input;
  if (descriptor) {
    if (descriptor.status === "ready") {
      const holdReason =
        descriptor.reply.enabled === false
          ? descriptor.reason || "not_permitted"
          : descriptor.window.open
          ? null
          : descriptor.window.reason || "template_required";
      return {
        mode: "channel",
        descriptor,
        canSend: descriptor.reply.enabled && descriptor.window.open,
        holdReason,
      };
    }
    return {
      mode: "unavailable",
      descriptor,
      reason: descriptor.reason || "lookup_failed",
    };
  }
  if (isTechnicalIdentity(raisedBy)) {
    if (activities === "loading") return { mode: "checking" };
    return {
      mode: "unavailable",
      descriptor: null,
      reason: activities === "error" ? "lookup_failed" : "no_provider",
    };
  }
  return { mode: "email" };
}

export const PENDING_STATES = ["Queued", "Sending"];

export function isPendingState(state: string | null | undefined) {
  return PENDING_STATES.includes(state || "");
}

export function hasPendingRows(rows: OutboundRow[] | null | undefined) {
  return Boolean(rows?.some((row) => isPendingState(row.state)));
}

/** Taken by the provider; a delivery receipt may still arrive. */
export const AWAITING_RECEIPT_STATES = ["Accepted", "Sent"];

export function hasAwaitingReceiptRows(
  rows: OutboundRow[] | null | undefined
) {
  return Boolean(
    rows?.some((row) => AWAITING_RECEIPT_STATES.includes(row.state || ""))
  );
}

/**
 * Whether a just-sent row should keep the existing receipt poll running.
 * Messenger stops at Delivered. WhatsApp may still advance from Delivered to
 * Seen, so that state stays open until the watch window ends. Instagram never
 * leaves Accepted.
 */
export function hasOpenReceiptWatch(
  rows: OutboundRow[] | null | undefined,
  channelKey?: string | null
) {
  if (!rows?.length) return false;
  return rows.some((row) => {
    const state = row.state || "";
    if (AWAITING_RECEIPT_STATES.includes(state)) return true;
    return channelKey === "whatsapp" && state === "Delivered";
  });
}

export function findRowByRequestKey(
  rows: OutboundRow[] | null | undefined,
  requestKey: string | null | undefined
) {
  if (!rows || !requestKey) return undefined;
  return rows.find((row) => row.request_key === requestKey);
}

export type Tone = "gray" | "blue" | "green" | "orange" | "red";

export interface OutboundView {
  state: string;
  label: string;
  tone: Tone;
  detail: string;
  /** Still moving through the queue. */
  pending: boolean;
  /** The text is kept on a row that was not sent. */
  kept: boolean;
}

/**
 * What the agent sees for one outbound row. "Accepted" means the provider took
 * the message and a delivery receipt may still arrive. "Delivered" and "Read"
 * are receipt states: the badge for "Read" says "Seen".
 */
export function outboundView(
  row: OutboundRow,
  providerLabel = "WhatsApp"
): OutboundView {
  switch (row.state) {
    case "Queued":
      return view(row, "Queued", "gray", "Waiting to be sent.", true, false);
    case "Sending":
      return view(
        row,
        "Sending",
        "gray",
        `Being handed to ${providerLabel}.`,
        true,
        false
      );
    case "Accepted":
      return view(
        row,
        "Accepted",
        "blue",
        `${providerLabel} accepted this message. Delivery is not confirmed yet.`,
        false,
        false
      );
    case "Sent":
      return view(
        row,
        "Sent",
        "blue",
        `${providerLabel} has sent this message. It is not confirmed as delivered.`,
        false,
        false
      );
    case "Delivered":
      return view(
        row,
        "Delivered",
        "green",
        providerLabel === "WhatsApp"
          ? "Delivered to the customer's phone."
          : "Delivered to the customer.",
        false,
        false
      );
    case "Read":
      return view(
        row,
        "Seen",
        "green",
        "Seen by the customer.",
        false,
        false
      );
    case "Blocked":
      return view(
        row,
        "Not sent",
        "orange",
        reasonCopy(row.reason, providerLabel).detail,
        false,
        true
      );
    case "Failed":
      return view(
        row,
        "Failed",
        "red",
        formatOutboundFailure(row, providerLabel),
        false,
        true
      );
    case "Uncertain":
      return view(
        row,
        "Uncertain",
        "orange",
        `We could not confirm whether ${providerLabel} received this. Check with the customer before sending it again. Sending it again may create a duplicate.`,
        false,
        true
      );
    case "Confirmed":
      return view(
        row,
        "Confirmed",
        "green",
        `${providerLabel} confirmed this reply.`,
        false,
        false
      );
    case "Conflict":
      return view(
        row,
        "Conflict",
        "orange",
        `${providerLabel} rejected this update because a newer or final status already exists.`,
        false,
        true
      );
    case "Superseded":
      return view(
        row,
        "Superseded",
        "gray",
        "A newer status update replaced this one before it was sent.",
        false,
        false
      );
    default:
      return view(
        row,
        String(row.state || "Unknown"),
        "gray",
        "",
        false,
        false
      );
  }
}

function view(
  row: OutboundRow,
  label: string,
  tone: Tone,
  detail: string,
  pending: boolean,
  kept: boolean
): OutboundView {
  return { state: String(row.state), label, tone, detail, pending, kept };
}

export interface ReasonCopy {
  title: string;
  detail: string;
}

/** English copy. Callers pass it through `__()`. The default label keeps WhatsApp wording. */
export function reasonCopy(
  reason: string | null | undefined,
  providerLabel = "WhatsApp"
): ReasonCopy {
  switch (reason) {
    case "template_required":
      return {
        title: "The reply window has closed",
        detail:
          "Free-form WhatsApp replies are closed. Send an approved template, or wait until the customer writes again.",
      };
    case "window_closed":
      return {
        title: "The reply window has closed",
        detail: `Free-form ${providerLabel} replies are closed until the customer writes again. This conversation uses the standard 24-hour window.`,
      };
    case "no_approved_template":
      return {
        title: "No approved template is available",
        detail:
          "The reply window has closed and this account has no approved text template to send.",
      };
    case "account_paused":
      return {
        title: `${providerLabel} replies are paused`,
        detail: `This ${providerLabel} account is paused, so nothing can be sent until it is resumed.`,
      };
    case "outbound_disabled":
      return {
        title: `${providerLabel} replies are turned off`,
        detail: `Outbound ${providerLabel} replies are switched off. An administrator can enable them when this account is ready.`,
      };
    case "processing_paused":
      return {
        title: `${providerLabel} processing is paused`,
        detail: `This ${providerLabel} account is paused, so a reply is not sent. Internal comments stay on the ticket.`,
      };
    case "account_not_enforced":
    case "no_connector":
    case "connector_missing":
      return {
        title: `${providerLabel} replies are not turned on`,
        detail: `This ${providerLabel} account is not ready to send replies yet. Ask an administrator to finish setting it up.`,
      };
    case "stale_thread_mapping":
      return {
        title: "This conversation continues in a newer ticket",
        detail:
          "The customer's newer messages are in another ticket, so replies from this one are turned off.",
      };
    case "not_permitted":
      return {
        title: `You cannot reply on ${providerLabel}`,
        detail:
          "Only active support agents with access to this ticket can reply. You can still add internal comments.",
      };
    case "provider_uncertain":
      return {
        title: `${providerLabel} has not confirmed this reply`,
        detail: `The reply was kept. It is not marked delivered or read, and it will not be sent again automatically.`,
      };
    case "provider_rejected":
    case "token_invalid":
      return {
        title: `${providerLabel} rejected the message`,
        detail: `${providerLabel} did not accept this message.`,
      };
    case "delivery_failed":
      return {
        title: `${providerLabel} could not deliver this message`,
        detail: `${providerLabel} could not deliver this message to the recipient.`,
      };
    case "unsupported_media":
    case "media_upload_failed":
      return {
        title: "This file cannot be sent",
        detail: `Only a small JPEG or PNG image can be sent on ${providerLabel}.`,
      };
    case "caption_window_closed":
      return {
        title: "The image was sent without the text",
        detail: `The 24-hour window closed before the accompanying text could be sent. The image was not sent again.`,
      };
    case "caption_provider_rejected":
    case "caption_processing_paused":
    case "caption_outbound_disabled":
      return {
        title: "The accompanying text was not sent",
        detail: `The image was kept. The text was not sent, and the image will not be sent again.`,
      };
    case "replies_unavailable":
      return {
        title: `${providerLabel} replies are not available`,
        detail: `Messages already on this ticket can be read. Replies are not available in this phase, and this conversation is not sent by email, Messenger, or WhatsApp. Internal comments stay on the ticket.`,
      };
    case "thread_missing":
    case "lookup_failed":
    case "no_provider":
      return {
        title: `${providerLabel} replies are unavailable`,
        detail: `The details of this ${providerLabel} conversation could not be loaded, so replies are turned off instead of emailing a placeholder address. Reload the page to try again.`,
      };
    default:
      return {
        title: "This message was not sent",
        detail: "It was kept so you can try again.",
      };
  }
}

export const WHATSAPP_FAILURE_CODES: Record<string, string> = {
  "130429": "WhatsApp account rate limit reached. Wait a moment and try again.",
  "131021":
    "Recipient phone number cannot be the same as the business WhatsApp number.",
  "131026":
    "Message undeliverable: recipient is not on WhatsApp, uses an unsupported number (such as a landline), or cannot receive messages right now.",
  "131031":
    "This WhatsApp Business Account is restricted or locked by Meta. Contact an administrator.",
  "131042":
    "Meta business payment or billing issue prevented delivery. Contact an administrator.",
  "131047":
    "The 24-hour customer reply window has expired. Send an approved WhatsApp template instead.",
  "131048":
    "WhatsApp spam rate limit reached. Contact an administrator before retrying.",
  "131049":
    "Meta did not deliver this message due to per-user marketing or engagement limits.",
  "131051": "Unsupported message or template format rejected by WhatsApp.",
  "131053": "Media attachment format or upload was rejected by WhatsApp.",
  "131056":
    "Too many messages were sent to this recipient in a short time. Wait a moment and try again.",
  "132000":
    "Template parameter count does not match the approved WhatsApp template.",
  "132001":
    "The WhatsApp template does not exist or is not approved for this language.",
  "132005":
    "The rendered WhatsApp template text exceeds the maximum allowed length.",
  "132012": "A WhatsApp template parameter has an invalid format.",
  "132015":
    "This WhatsApp template is paused by Meta and cannot be sent right now.",
};

function sanitizeFailureText(raw: string): string {
  return raw
    .replace(/https?:\/\/[^\s"'<>]+/gi, "[redacted-url]")
    .replace(/bearer\s+[A-Za-z0-9._~+/=-]+/gi, "Bearer [redacted]")
    .replace(/\bEAA[A-Za-z0-9]{16,}/g, "[redacted-token]")
    .replace(/\+?\d{8,}/g, "[redacted-number]")
    .replace(/\s+/g, " ")
    .trim();
}

/**
 * Clear, sanitized reason for a failed outbound message.
 * Maps known Meta WhatsApp Cloud API codes before falling back to sanitized
 * summary/title text and finally the generic reason copy.
 */
export function formatOutboundFailure(
  row: Pick<
    OutboundRow,
    "error_summary" | "failure_code" | "failure_title" | "reason"
  >,
  providerLabel = "WhatsApp"
): string {
  const code = (row.failure_code ?? "").trim();
  const summary = (row.error_summary ?? "").trim();
  const title = (row.failure_title ?? "").trim();

  if (code && WHATSAPP_FAILURE_CODES[code]) {
    return `${WHATSAPP_FAILURE_CODES[code]} (code ${code})`;
  }
  if (summary) {
    const clean = sanitizeFailureText(summary);
    if (code && !clean.toLowerCase().includes(`code ${code.toLowerCase()}`)) {
      return `${clean} (code ${code})`;
    }
    return clean;
  }
  if (title) {
    const clean = sanitizeFailureText(title);
    if (code && !clean.toLowerCase().includes(`code ${code.toLowerCase()}`)) {
      return `${clean} (code ${code})`;
    }
    return clean;
  }
  if (code) {
    return `${providerLabel} could not deliver this message (code ${code}).`;
  }
  return reasonCopy(row.reason, providerLabel).detail;
}

export type AttachmentChoice = "type" | "size" | "unconfigured";

/** Why a picked file cannot be staged, or null when it can. */
export function attachmentChoiceError(
  file: { type: string; size: number },
  accept: string[],
  limits: Partial<Record<"image" | "audio" | "video" | "document", number>>
): AttachmentChoice | null {
  const type = (file.type || "").toLowerCase();
  const allowed = accept.map((item) => item.toLowerCase());
  if (!type || !allowed.includes(type)) return "type";
  const kind = type.startsWith("image/")
    ? "image"
    : type.startsWith("audio/")
      ? "audio"
      : type.startsWith("video/")
        ? "video"
        : "document";
  const limit = limits[kind] || 0;
  if (!limit) return "unconfigured";
  if (file.size > limit) return "size";
  return null;
}

/** "5h 12m" style text for the time left in the reply window. */
export function formatWindowLeft(seconds: number) {
  const total = Math.max(0, Math.floor(seconds));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  if (hours > 0) return minutes ? `${hours}h ${minutes}m` : `${hours}h`;
  return `${Math.max(minutes, 1)}m`;
}

const NAMED_ENTITIES: Record<string, string> = {
  amp: "&",
  lt: "<",
  gt: ">",
  quot: '"',
  apos: "'",
  nbsp: " ",
};

function decodeEntities(text: string) {
  return text.replace(
    /&(#x[0-9a-f]+|#\d+|[a-z]+);/gi,
    (match, body: string) => {
      if (body[0] === "#") {
        const hex = body[1] === "x" || body[1] === "X";
        const code = parseInt(body.slice(hex ? 2 : 1), hex ? 16 : 10);
        if (!Number.isFinite(code) || code < 32 || code > 0x10ffff) {
          return code === 10 || code === 9 ? String.fromCodePoint(code) : "";
        }
        if (code >= 0xd800 && code <= 0xdfff) return "";
        return String.fromCodePoint(code);
      }
      return NAMED_ENTITIES[body.toLowerCase()] ?? match;
    }
  );
}

/**
 * Plain text from the escaped HTML the backend stores for a chat message.
 * Tags are removed first and entities decoded afterwards, so text such as
 * `&lt;script&gt;` ends up as visible characters. The result is only ever
 * rendered by interpolation, never as markup.
 */
export function htmlToPlainText(html: string | null | undefined) {
  if (!html) return "";
  const withBreaks = String(html)
    .replace(/<\s*br\s*\/?\s*>/gi, "\n")
    .replace(/<\/\s*(?:p|div|li|tr|h[1-6])\s*>/gi, "\n")
    .replace(/<[^>]*>/g, "");
  return decodeEntities(withBreaks)
    .replace(/\r\n?/g, "\n")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

export interface CommunicationRow {
  name: string;
  subject?: string;
  content?: string;
  creation: string;
  communication_date?: string | null;
  communication_medium?: string | null;
  sent_or_received?: string;
  recipients?: string;
  cc?: string;
  bcc?: string;
  delivery_status?: string;
  attachments?: unknown;
  user: { email?: string; name?: string };
}

export const CHAT_MEDIUM = "Chat";

/**
 * Turn communications plus unanswered outbound rows into timeline activities.
 *
 * Email communications keep their existing shape. Chat communications become
 * `chat` activities, carrying the outbound row that created them. Outbound rows
 * without a visible communication (queued, blocked, failed, uncertain, or
 * accepted but not loaded yet) get their own card, so a reply never vanishes
 * between the click and the native Communication.
 */
export function buildMessageActivities(
  communications: CommunicationRow[],
  descriptor: ChannelDescriptor | null | undefined
): Record<string, any>[] {
  const outbound = descriptor?.outbound ?? [];
  const byCommunication = new Map<string, OutboundRow>();
  for (const row of outbound) {
    if (row.communication) byCommunication.set(row.communication, row);
  }
  const channel = {
    key: descriptor?.key ?? "",
    label: descriptor?.label || "Chat",
    icon: descriptor?.icon ?? null,
  };
  const customer = descriptor?.contact?.name || "";
  const shown = new Set<string>();
  const activities: Record<string, any>[] = [];

  communications.forEach((communication, idx) => {
    const creation = communication.communication_date || communication.creation;
    if (communication.communication_medium === CHAT_MEDIUM) {
      shown.add(communication.name);
      const incoming = communication.sent_or_received !== "Sent";
      activities.push({
        type: "chat",
        key: `chat-${communication.name}`,
        name: communication.name,
        direction: incoming ? "incoming" : "outgoing",
        creation,
        content: htmlToPlainText(communication.content),
        channel,
        sender: incoming
          ? { name: "", full_name: customer }
          : {
              name: communication.user?.email ?? "",
              full_name: communication.user?.name ?? "",
            },
        outbound: byCommunication.get(communication.name) ?? null,
        attachments: communication.attachments ?? [],
      });
      return;
    }
    activities.push({
      subject: communication.subject,
      content: communication.content,
      sender: {
        name: communication.user?.email,
        full_name: communication.user?.name,
      },
      to: communication.recipients,
      type: "email",
      key: communication.creation,
      cc: communication.cc,
      bcc: communication.bcc,
      creation,
      attachments: communication.attachments,
      name: communication.name,
      deliveryStatus: communication.delivery_status,
      isFirstEmail: idx === 0,
    });
  });

  for (const row of outbound) {
    if (row.communication && shown.has(row.communication)) continue;
    activities.push({
      type: "chat",
      key: `outbound-${row.name}`,
      name: row.name,
      direction: "outgoing",
      creation: row.creation || row.queued_at || "",
      content: row.body || "",
      channel,
      sender: { name: row.requested_by ?? "", full_name: "" },
      outbound: row,
      attachments: [],
      attachmentName: row.attachment_name || "",
    });
  }
  return activities;
}

/** Label for the ticket's source in details panels and lists. */
export function sourceLabel(input: {
  descriptor: ChannelDescriptor | null | undefined;
  channelValue?: string | null;
  viaPortal?: boolean | number | string | null;
  portalLabel: string;
  emailLabel: string;
}) {
  if (input.descriptor?.label) return input.descriptor.label;
  if (input.channelValue) return input.channelValue;
  return input.viaPortal ? input.portalLabel : input.emailLabel;
}

/**
 * Storage key for one agent's draft on one ticket and channel. Encoded as a JSON
 * array, so no value can run into another and a different user never shares a key.
 */
export function replyStorageKey(user: string, channel: string, ticket: string) {
  return `helpdesk:channel-reply:${JSON.stringify([user, channel, ticket])}`;
}

const RTL_LANGUAGE_RE = /^(?:ar|he|fa|ur)(?:[_-]|$)/i;

/** True when a template language code uses right-to-left script (e.g. `ar`, `ar_AE`). */
export function isRtlTemplateLanguage(language: string | null | undefined): boolean {
  if (typeof language !== "string") return false;
  return RTL_LANGUAGE_RE.test(language.trim());
}

/**
 * Render a WhatsApp template body preview with `{{1}}`, `{{2}}`, ... substituted
 * by trimmed parameter values while keeping unfilled placeholders visible.
 */
export function renderChannelTemplatePreview(
  body: string | null | undefined,
  parameters: readonly (string | null | undefined)[] = []
): string {
  const source = typeof body === "string" ? body : "";
  if (!source) return "";
  const list = Array.isArray(parameters) ? parameters : [];
  return source.replace(/\{\{(\d+)\}\}/g, (match, numStr) => {
    const idx = Number(numStr) - 1;
    if (idx >= 0 && idx < list.length && typeof list[idx] === "string") {
      const clean = list[idx]!.trim().replace(/\s+/g, " ");
      if (clean) return clean;
    }
    return match;
  });
}

/**
 * True when all required positional template parameters are present and non-blank.
 * Unlike `[].slice(0, n).every(...)`, returns false when fewer than `count` values exist.
 */
export function areTemplateParametersComplete(
  parameterCount: number,
  parameters: readonly (string | null | undefined)[]
): boolean {
  const count = Number.isInteger(parameterCount) && parameterCount > 0 ? parameterCount : 0;
  if (count === 0) return true;
  if (!Array.isArray(parameters) || parameters.length < count) return false;
  for (let i = 0; i < count; i += 1) {
    const val = parameters[i];
    if (typeof val !== "string" || !val.trim()) return false;
  }
  return true;
}

export interface ChannelReplyViewState {
  showTemplateForm: boolean;
  showTemplateToggle: boolean;
  showFreeForm: boolean;
}

/**
 * Decide which composer surfaces are visible for a channel ticket:
 * - When the 24-hour reply window is open (`canSend === true`): show the
 *   free-form composer by default and hide the approved template form unless
 *   the agent explicitly toggles it on (offered only when templates exist).
 * - When the 24-hour reply window is closed (`canSend === false`): show the
 *   approved template form automatically when templates exist.
 */
export function resolveChannelReplyView(input: {
  canSend: boolean;
  templateCount: number;
  useTemplate: boolean;
}): ChannelReplyViewState {
  const hasTemplates = Number(input.templateCount) > 0;
  if (!input.canSend) {
    return {
      showTemplateForm: hasTemplates,
      showTemplateToggle: false,
      showFreeForm: false,
    };
  }
  const showTemplateForm = hasTemplates && Boolean(input.useTemplate);
  return {
    showTemplateForm,
    showTemplateToggle: hasTemplates,
    showFreeForm: !showTemplateForm,
  };
}

export interface TemplateSendFeedback {
  status: "success" | "error" | "info";
  title: string;
  detail: string;
  clearParameters: boolean;
  shouldRefresh: boolean;
}

/**
 * Map a `ReplyController.submitTemplate` outcome + notice snapshot to user-visible
 * feedback for the closed-window WhatsApp template composer.
 */
export function templateSendFeedback(input: {
  outcomeKind: string;
  notice?: {
    kind: string;
    reason?: string | null;
    message?: string | null;
    messages?: string[];
  } | null;
  providerLabel?: string;
}): TemplateSendFeedback {
  const provider = input.providerLabel || "WhatsApp";
  if (input.outcomeKind === "confirmed" || input.outcomeKind === "saved") {
    return {
      status: "success",
      title: "Template sent",
      detail: "The template message was queued for delivery.",
      clearParameters: true,
      shouldRefresh: true,
    };
  }
  if (input.outcomeKind === "rejected") {
    const detail =
      input.notice?.kind === "rejected" && input.notice.messages?.length
        ? input.notice.messages.join(" ")
        : "The template could not be sent. Review the parameters and try again.";
    return {
      status: "error",
      title: "Template could not be sent",
      detail,
      clearParameters: false,
      shouldRefresh: false,
    };
  }
  if (input.outcomeKind === "blocked") {
    const reason =
      input.notice?.kind === "blocked" ? input.notice.reason ?? null : null;
    const copy = reasonCopy(reason, provider);
    const known = reason && copy.title !== reasonCopy(null, provider).title;
    const detail =
      known || !input.notice?.message ? copy.detail : input.notice.message;
    return {
      status: "error",
      title: copy.title,
      detail,
      clearParameters: false,
      shouldRefresh: false,
    };
  }
  if (input.outcomeKind === "conflict" || input.outcomeKind === "needs_resolution") {
    return {
      status: "error",
      title: "A previous request is still pending",
      detail:
        "Check status or discard the unresolved request below before sending another template.",
      clearParameters: false,
      shouldRefresh: false,
    };
  }
  if (input.outcomeKind === "unconfirmed") {
    return {
      status: "info",
      title: "Could not confirm template delivery",
      detail:
        "It may already have been saved. Check status before retrying so it is not sent twice.",
      clearParameters: false,
      shouldRefresh: true,
    };
  }
  return {
    status: "error",
    title: "Template could not be sent",
    detail: "Select an approved template and fill in all required parameters.",
    clearParameters: false,
    shouldRefresh: false,
  };
}
