/**
 * Pure helpers for agent outbound ticket channel selection (`Email` | `WhatsApp`).
 *
 * Zero Vue, frappe-ui, DOM, or alias imports so it runs directly under `node --test`.
 */

export const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export const WHATSAPP_TEXT_LIMIT = 4096;
export const TEMPLATE_PARAM_LIMIT = 1024;
export const SUBJECT_MAX_LENGTH = 140;

export const EMAIL_REASON_MESSAGES = Object.freeze({
  no_real_email: "This contact does not have a valid email address.",
});

export const WHATSAPP_REASON_MESSAGES = Object.freeze({
  invalid_phone:
    "This contact does not have a valid international phone number (with country code, e.g. +971501234567).",
  account_unavailable:
    "WhatsApp sending is currently unavailable because no configured WhatsApp account is ready.",
  account_ambiguous:
    "Multiple outgoing WhatsApp accounts exist without a single default outgoing account.",
  account_paused:
    "This WhatsApp connector is currently paused, so outbound WhatsApp messages are disabled.",
  account_not_enforced:
    "This WhatsApp connector is not set to Enforced mode.",
  account_inactive:
    "The configured WhatsApp account is inactive.",
  route_invalid:
    "This WhatsApp phone route is already bound to a different contact or invalid ticket state.",
  existing_open_ticket:
    "An open WhatsApp ticket already exists for this customer.",
  no_approved_templates:
    "This customer is outside the 24-hour Meta reply window and no approved WhatsApp templates are available.",
});

export function isUuid(value) {
  return typeof value === "string" && UUID_PATTERN.test(value.trim());
}

/**
 * True when an error represents an indeterminate network/timeout/5xx failure
 * rather than a confirmed 4xx validation or permission rejection.
 */
export function isIndeterminateSubmitError(error) {
  const status = error && typeof error === "object" ? error.status : undefined;
  if (typeof status !== "number") return true;
  if (status === 408) return true;
  return status >= 500;
}

export function templateKey(tpl) {
  if (!tpl || typeof tpl !== "object") return "";
  return `${tpl.name || ""}|${tpl.language || ""}`;
}

export function findTemplateByKey(templates, key) {
  if (!Array.isArray(templates) || !key) return null;
  return templates.find((tpl) => templateKey(tpl) === key) || null;
}

export function normalizeParameterValue(value) {
  if (typeof value !== "string") return "";
  return value.trim().replace(/\s+/g, " ");
}

/**
 * Validate template parameter array against an approved template descriptor.
 */
export function validateTemplateParameters(template, parameters) {
  if (
    !template ||
    typeof template !== "object" ||
    typeof template.name !== "string" ||
    !template.name ||
    typeof template.language !== "string" ||
    !template.language
  ) {
    return {
      valid: false,
      normalized: [],
      error: "Select an approved WhatsApp template.",
    };
  }

  const expectedCount = Number.isInteger(template.parameter_count)
    ? template.parameter_count
    : Number(template.parameter_count || 0);
  if (!Number.isInteger(expectedCount) || expectedCount < 0) {
    return {
      valid: false,
      normalized: [],
      error: "Template parameter specification is invalid.",
    };
  }

  if (!Array.isArray(parameters)) {
    return {
      valid: false,
      normalized: [],
      error: `This template requires ${expectedCount} parameters.`,
    };
  }

  if (parameters.length !== expectedCount) {
    return {
      valid: false,
      normalized: [],
      error: `This template requires ${expectedCount} parameters.`,
    };
  }

  const normalized = [];
  for (let i = 0; i < parameters.length; i += 1) {
    const raw = parameters[i];
    if (typeof raw !== "string") {
      return {
        valid: false,
        normalized: [],
        error: `Parameter ${i + 1} must be text.`,
      };
    }
    if (raw.length > TEMPLATE_PARAM_LIMIT) {
      return {
        valid: false,
        normalized: [],
        error: `Parameter ${i + 1} exceeds ${TEMPLATE_PARAM_LIMIT} characters.`,
      };
    }
    const clean = normalizeParameterValue(raw);
    if (!clean) {
      return {
        valid: false,
        normalized: [],
        error: `Parameter ${i + 1} is required.`,
      };
    }
    normalized.push(clean);
  }

  return { valid: true, normalized, error: null };
}

/**
 * Render plain-text template preview, normalizing whitespace per parameter while
 * keeping any unfilled `{{k}}` placeholders visible.
 */
export function renderTemplatePreview(body, parameters = []) {
  const source = typeof body === "string" ? body : "";
  const list = Array.isArray(parameters) ? parameters : [];
  return source.replace(/\{\{(\d+)\}\}/g, (match, numStr) => {
    const idx = Number(numStr) - 1;
    if (idx >= 0 && idx < list.length && typeof list[idx] === "string") {
      const clean = normalizeParameterValue(list[idx]);
      if (clean) return clean;
    }
    return match;
  });
}

export function hasInlineMedia(html) {
  return typeof html === "string" && /<\s*(?:img|video)\b/i.test(html);
}

export function stripHtmlToText(html) {
  if (typeof html !== "string") return "";
  let text = html
    .replace(/\r\n/g, "\n")
    .replace(/\r/g, "\n")
    .replace(/<\s*br\s*\/?\s*>|<\/\s*(?:p|div|li|tr|h[1-6])\s*>/gi, "\n")
    .replace(/<\s*(?:p|div|li|tr|h[1-6])\b[^>]*>/gi, "\n")
    .replace(/<[^>]*>/g, "")
    .replace(/&nbsp;/gi, " ")
    .replace(/&amp;/gi, "&")
    .replace(/&lt;/gi, "<")
    .replace(/&gt;/gi, ">")
    .replace(/&quot;/gi, '"')
    .replace(/&#39;/gi, "'");
  const lines = text.split("\n").map((line) => line.trim().replace(/\s+/g, " "));
  while (lines.length && !lines[0]) lines.shift();
  while (lines.length && !lines[lines.length - 1]) lines.pop();
  return lines.join("\n").trim();
}

/**
 * Evaluate contact outbound eligibility while guarding against loading/stale responses.
 */
export function evaluateEligibility(input = {}) {
  const {
    contact = "",
    loading = false,
    error = null,
    data = null,
    requestToken = 0,
    activeToken = 0,
  } = input;

  const emptyEmail = {
    available: false,
    address: null,
    reason: null,
    message: null,
  };
  const emptyWa = {
    available: false,
    phone: null,
    account: null,
    windowOpen: false,
    existingOpenTicket: null,
    templates: [],
    reason: null,
    requiresTemplate: false,
    message: null,
  };

  const stale = Boolean(requestToken !== activeToken);
  if (!contact || loading || error || stale || !data || typeof data !== "object") {
    return {
      ready: false,
      stale,
      email: emptyEmail,
      whatsapp: emptyWa,
    };
  }

  const rawEmail = data.email || {};
  const emailAvailable = Boolean(rawEmail.available);
  const emailReason = rawEmail.reason || (emailAvailable ? null : "no_real_email");

  const rawWa = data.whatsapp || {};
  const waAvailable = Boolean(rawWa.available);
  const waReason = rawWa.reason || (waAvailable ? null : "account_unavailable");
  const waWindowOpen = Boolean(rawWa.window_open);
  const waTemplates = Array.isArray(rawWa.templates) ? rawWa.templates : [];

  return {
    ready: true,
    stale: false,
    email: {
      available: emailAvailable,
      address: rawEmail.address || null,
      reason: emailReason,
      message: emailAvailable
        ? null
        : EMAIL_REASON_MESSAGES[emailReason] || "Email is unavailable for this contact.",
    },
    whatsapp: {
      available: waAvailable,
      phone: rawWa.phone || null,
      account: rawWa.account || null,
      windowOpen: waWindowOpen,
      existingOpenTicket: rawWa.existing_open_ticket || null,
      templates: waTemplates,
      reason: waReason,
      requiresTemplate: waAvailable && !waWindowOpen,
      message: waAvailable
        ? null
        : WHATSAPP_REASON_MESSAGES[waReason] || "WhatsApp is unavailable for this contact.",
    },
  };
}

/**
 * Validate and construct the `helpdesk.helpdesk.doctype.hd_ticket.api.new` payload.
 * Throws an Error with a user-facing message on validation failure.
 */
export function buildAgentOutboundPayload(input = {}) {
  const {
    isAgent = false,
    portalMode = false,
    contact = "",
    channel = "",
    subject = "",
    description = "",
    template = "Default",
    formFields = {},
    attachments = [],
    origin = undefined,
    eligibility = null,
    whatsappMode = "text",
    whatsappTemplate = null,
    whatsappParameters = [],
    requestId = "",
  } = input;

  const trimmedSubject = typeof subject === "string" ? subject.trim() : "";

  // Customer portal path (or non-channel fallback): 100% parity with Pass 1.
  if (!isAgent || portalMode) {
    return {
      doc: {
        subject: trimmedSubject,
        description: description || "",
        template: template || "Default",
        ...(isAgent && contact ? { contact } : {}),
        ...(formFields && typeof formFields === "object" ? formFields : {}),
      },
      attachments: Array.isArray(attachments) ? attachments : [],
      origin,
    };
  }

  if (!contact || typeof contact !== "string" || !contact.trim()) {
    throw new Error("Choose the customer this ticket is for.");
  }
  if (channel !== "Email" && channel !== "WhatsApp") {
    throw new Error("Choose an outbound channel (Email or WhatsApp).");
  }
  if (!eligibility || !eligibility.ready || eligibility.stale) {
    throw new Error("Wait for channel eligibility checks to complete.");
  }
  if (!isUuid(requestId)) {
    throw new Error("A valid request id is required.");
  }
  if (
    !trimmedSubject ||
    trimmedSubject.length > SUBJECT_MAX_LENGTH ||
    trimmedSubject.includes("\r") ||
    trimmedSubject.includes("\n")
  ) {
    throw new Error("Subject must be single-line and at most 140 characters.");
  }

  const cleanFormFields = {};
  if (formFields && typeof formFields === "object") {
    for (const [key, value] of Object.entries(formFields)) {
      if (key === "customer") continue;
      cleanFormFields[key] = value;
    }
  }

  const baseDoc = {
    subject: trimmedSubject,
    description: description || "",
    template: template || "Default",
    contact: contact.trim(),
    ...cleanFormFields,
  };

  if (channel === "Email") {
    if (!eligibility.email?.available) {
      throw new Error(
        eligibility.email?.message || EMAIL_REASON_MESSAGES.no_real_email
      );
    }
    const textOnly = stripHtmlToText(description || "");
    if (!textOnly && !hasInlineMedia(description || "")) {
      throw new Error("Description is required.");
    }
    return {
      doc: baseDoc,
      attachments: Array.isArray(attachments) ? attachments : [],
      channel: "Email",
      request_id: requestId.trim(),
    };
  }

  // WhatsApp channel
  if (!eligibility.whatsapp?.available) {
    throw new Error(
      eligibility.whatsapp?.message || WHATSAPP_REASON_MESSAGES.account_unavailable
    );
  }
  if (Array.isArray(attachments) && attachments.length > 0) {
    throw new Error("Attachments are not supported when creating a WhatsApp ticket.");
  }
  if (hasInlineMedia(description || "")) {
    throw new Error(
      "Inline images and videos are not supported when creating a WhatsApp ticket."
    );
  }

  const usingTemplate =
    !eligibility.whatsapp.windowOpen || whatsappMode === "template";

  if (usingTemplate) {
    const matchedTemplate = findTemplateByKey(
      eligibility.whatsapp.templates,
      templateKey(whatsappTemplate)
    );
    if (!matchedTemplate) {
      throw new Error("Select an approved WhatsApp template.");
    }
    const check = validateTemplateParameters(matchedTemplate, whatsappParameters);
    if (!check.valid) {
      throw new Error(check.error || "Invalid WhatsApp template parameters.");
    }
    return {
      doc: baseDoc,
      attachments: [],
      channel: "WhatsApp",
      request_id: requestId.trim(),
      template: matchedTemplate.name,
      language: matchedTemplate.language,
      parameters: check.normalized,
    };
  }

  const plainText = stripHtmlToText(description || "");
  if (!plainText) {
    throw new Error("Description is required for an open-window WhatsApp message.");
  }
  if (plainText.length > WHATSAPP_TEXT_LIMIT) {
    throw new Error(
      `WhatsApp message exceeds ${WHATSAPP_TEXT_LIMIT} characters.`
    );
  }

  return {
    doc: baseDoc,
    attachments: [],
    channel: "WhatsApp",
    request_id: requestId.trim(),
  };
}
