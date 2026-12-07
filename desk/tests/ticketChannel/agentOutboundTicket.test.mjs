import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import {
  EMAIL_REASON_MESSAGES,
  WHATSAPP_REASON_MESSAGES,
  buildAgentOutboundPayload,
  evaluateEligibility,
  findTemplateByKey,
  isIndeterminateSubmitError,
  isUuid,
  renderTemplatePreview,
  templateKey,
  validateTemplateParameters,
} from "../../src/utils/agentOutboundTicket.mjs";

const SAMPLE_UUID = "11111111-2222-4333-8444-555555555555";

const EN_TEMPLATE = {
  name: "welcome_msg",
  language: "en_US",
  body: "Hello {{1}}, order {{2}} for {{1}} is ready.",
  parameter_count: 2,
};

const AR_TEMPLATE = {
  name: "welcome_msg",
  language: "ar",
  body: "مرحبا {{1}}",
  parameter_count: 1,
};

const ZERO_PARAM_TEMPLATE = {
  name: "ping_notice",
  language: "en_US",
  body: "We tried reaching you on WhatsApp.",
  parameter_count: 0,
};

test("evaluateEligibility handles unselected, loading, stale, and unavailable states", () => {
  assert.equal(evaluateEligibility().ready, false);
  assert.equal(
    evaluateEligibility({ contact: "C-1", loading: true, requestToken: 1, activeToken: 1 }).ready,
    false
  );
  const stale = evaluateEligibility({
    contact: "C-1",
    loading: false,
    data: { email: { available: true }, whatsapp: { available: true } },
    requestToken: 1,
    activeToken: 2,
  });
  assert.equal(stale.ready, false);
  assert.equal(stale.stale, true);

  const unavailable = evaluateEligibility({
    contact: "C-1",
    loading: false,
    data: {
      email: { available: false, address: null, reason: "no_real_email" },
      whatsapp: {
        available: false,
        phone: "+971501234567",
        account: "Inchaa Support",
        window_open: false,
        existing_open_ticket: null,
        templates: [],
        reason: "account_paused",
      },
    },
    requestToken: 3,
    activeToken: 3,
  });
  assert.equal(unavailable.ready, true);
  assert.equal(unavailable.email.available, false);
  assert.equal(unavailable.email.message, EMAIL_REASON_MESSAGES.no_real_email);
  assert.equal(unavailable.whatsapp.available, false);
  assert.equal(unavailable.whatsapp.message, WHATSAPP_REASON_MESSAGES.account_paused);
});

test("validateTemplateParameters enforces count, type, non-empty, length, and 0-param templates", () => {
  assert.equal(validateTemplateParameters(ZERO_PARAM_TEMPLATE, []).valid, true);
  assert.equal(validateTemplateParameters(ZERO_PARAM_TEMPLATE, ["extra"]).valid, false);
  assert.equal(validateTemplateParameters(EN_TEMPLATE, ["Alice"]).valid, false);
  assert.equal(validateTemplateParameters(EN_TEMPLATE, ["Alice", 123]).valid, false);
  assert.equal(validateTemplateParameters(EN_TEMPLATE, ["   ", "ORD-1"]).valid, false);
  assert.equal(
    validateTemplateParameters(EN_TEMPLATE, ["x".repeat(1025), "ORD-1"]).valid,
    false
  );

  const ok = validateTemplateParameters(EN_TEMPLATE, ["  Alice   Smith ", " #42  "]);
  assert.equal(ok.valid, true);
  assert.deepEqual(ok.normalized, ["Alice Smith", "#42"]);
});

test("renderTemplatePreview normalizes whitespace, repeats {{k}}, and keeps unfilled placeholders", () => {
  assert.equal(
    renderTemplatePreview(EN_TEMPLATE.body, ["  Alice   Smith  ", ""]),
    "Hello Alice Smith, order {{2}} for Alice Smith is ready."
  );
  assert.equal(
    renderTemplatePreview(EN_TEMPLATE.body, ["Alice", "ORD-9"]),
    "Hello Alice, order ORD-9 for Alice is ready."
  );
  assert.equal(
    renderTemplatePreview(ZERO_PARAM_TEMPLATE.body, []),
    "We tried reaching you on WhatsApp."
  );
});

test("same-name multi-language templates are uniquely keyed", () => {
  const catalog = [EN_TEMPLATE, AR_TEMPLATE];
  assert.notEqual(templateKey(EN_TEMPLATE), templateKey(AR_TEMPLATE));
  assert.deepEqual(findTemplateByKey(catalog, templateKey(AR_TEMPLATE)), AR_TEMPLATE);
  assert.deepEqual(findTemplateByKey(catalog, templateKey(EN_TEMPLATE)), EN_TEMPLATE);
});

test("buildAgentOutboundPayload enforces Email, open WhatsApp text, closed-window template gate, and empty catalog", () => {
  const openEligibility = evaluateEligibility({
    contact: "C-1",
    requestToken: 1,
    activeToken: 1,
    data: {
      email: { available: true, address: "cust@example.com", reason: null },
      whatsapp: {
        available: true,
        phone: "+971501234567",
        account: "Inchaa Support",
        window_open: true,
        existing_open_ticket: null,
        templates: [EN_TEMPLATE, AR_TEMPLATE, ZERO_PARAM_TEMPLATE],
        reason: null,
      },
    },
  });

  // Email drops customer from formFields and keeps attachments
  const emailPayload = buildAgentOutboundPayload({
    isAgent: true,
    contact: "C-1",
    channel: "Email",
    subject: "  Help request  ",
    description: "<p>Hello</p>",
    formFields: { priority: "High", customer: "ACME" },
    attachments: [{ name: "FILE-1" }],
    eligibility: openEligibility,
    requestId: SAMPLE_UUID,
  });
  assert.equal(emailPayload.channel, "Email");
  assert.equal(emailPayload.request_id, SAMPLE_UUID);
  assert.equal(emailPayload.doc.customer, undefined);
  assert.equal(emailPayload.doc.priority, "High");
  assert.deepEqual(emailPayload.attachments, [{ name: "FILE-1" }]);

  // Open WhatsApp allows free text
  const waTextPayload = buildAgentOutboundPayload({
    isAgent: true,
    contact: "C-1",
    channel: "WhatsApp",
    subject: "WhatsApp check-in",
    description: "<p>Line 1</p><p>Line 2</p>",
    eligibility: openEligibility,
    whatsappMode: "text",
    requestId: SAMPLE_UUID,
  });
  assert.equal(waTextPayload.channel, "WhatsApp");
  assert.equal(waTextPayload.template, undefined);
  assert.deepEqual(waTextPayload.attachments, []);

  // WhatsApp rejects attachments and inline media
  assert.throws(
    () =>
      buildAgentOutboundPayload({
        isAgent: true,
        contact: "C-1",
        channel: "WhatsApp",
        subject: "WA",
        description: "<p>Hi</p>",
        attachments: [{ name: "FILE-1" }],
        eligibility: openEligibility,
        requestId: SAMPLE_UUID,
      }),
    /Attachments are not supported/
  );
  assert.throws(
    () =>
      buildAgentOutboundPayload({
        isAgent: true,
        contact: "C-1",
        channel: "WhatsApp",
        subject: "WA",
        description: '<p>Hi <img src="/private/files/a.png"></p>',
        eligibility: openEligibility,
        requestId: SAMPLE_UUID,
      }),
    /Inline images/
  );

  // Closed window forces template even if whatsappMode="text"
  const closedEligibility = evaluateEligibility({
    contact: "C-1",
    requestToken: 1,
    activeToken: 1,
    data: {
      email: { available: false, address: null, reason: "no_real_email" },
      whatsapp: {
        available: true,
        phone: "+971501234567",
        account: "Inchaa Support",
        window_open: false,
        existing_open_ticket: null,
        templates: [EN_TEMPLATE, ZERO_PARAM_TEMPLATE],
        reason: null,
      },
    },
  });
  assert.throws(
    () =>
      buildAgentOutboundPayload({
        isAgent: true,
        contact: "C-1",
        channel: "WhatsApp",
        subject: "Closed WA",
        description: "<p>Cannot send free text</p>",
        eligibility: closedEligibility,
        whatsappMode: "text",
        whatsappTemplate: null,
        requestId: SAMPLE_UUID,
      }),
    /Select an approved WhatsApp template/
  );

  const closedTemplatePayload = buildAgentOutboundPayload({
    isAgent: true,
    contact: "C-1",
    channel: "WhatsApp",
    subject: "Closed WA template",
    description: "",
    eligibility: closedEligibility,
    whatsappMode: "template",
    whatsappTemplate: ZERO_PARAM_TEMPLATE,
    whatsappParameters: [],
    requestId: SAMPLE_UUID,
  });
  assert.equal(closedTemplatePayload.template, "ping_notice");
  assert.equal(closedTemplatePayload.language, "en_US");
  assert.deepEqual(closedTemplatePayload.parameters, []);

  // Empty catalog outside 24h window blocks WhatsApp
  const emptyCatalogEligibility = evaluateEligibility({
    contact: "C-1",
    requestToken: 1,
    activeToken: 1,
    data: {
      email: { available: true, address: "a@b.com", reason: null },
      whatsapp: {
        available: false,
        phone: "+971501234567",
        account: "Inchaa Support",
        window_open: false,
        existing_open_ticket: null,
        templates: [],
        reason: "no_approved_templates",
      },
    },
  });
  assert.equal(emptyCatalogEligibility.whatsapp.available, false);
  assert.throws(() =>
    buildAgentOutboundPayload({
      isAgent: true,
      contact: "C-1",
      channel: "WhatsApp",
      subject: "Blocked",
      description: "",
      eligibility: emptyCatalogEligibility,
      requestId: SAMPLE_UUID,
    })
  );
});

test("portal payload parity and UUID/error classification", () => {
  const portal = buildAgentOutboundPayload({
    isAgent: false,
    subject: "  Portal Help  ",
    description: "<p>Need help</p>",
    template: "Default",
    formFields: { customer: "CUST-1", priority: "Medium" },
    attachments: [{ name: "F-1" }],
    origin: { from: "ticket-list" },
  });
  assert.deepEqual(portal, {
    doc: {
      subject: "Portal Help",
      description: "<p>Need help</p>",
      template: "Default",
      customer: "CUST-1",
      priority: "Medium",
    },
    attachments: [{ name: "F-1" }],
    origin: { from: "ticket-list" },
  });
  assert.equal("channel" in portal, false);
  assert.equal("request_id" in portal, false);

  assert.equal(isUuid(SAMPLE_UUID), true);
  assert.equal(isUuid("not-a-uuid"), false);

  assert.equal(isIndeterminateSubmitError(new Error("Network error")), true);
  assert.equal(isIndeterminateSubmitError({ status: 408 }), true);
  assert.equal(isIndeterminateSubmitError({ status: 502 }), true);
  assert.equal(isIndeterminateSubmitError({ status: 417 }), false);
  assert.equal(isIndeterminateSubmitError({ status: 403 }), false);
});

test("NewTicketForm.vue remains free of Desk imports", () => {
  const newTicketForm = readFileSync(
    new URL("../../../studio/helpdesk/components/ticket/NewTicketForm.vue", import.meta.url),
    "utf8"
  );
  assert.doesNotMatch(newTicketForm, /from\s+["']@\//);
  assert.doesNotMatch(newTicketForm, /desk\/src/);
});
test("TicketChannelPicker uses GET for get_outbound_eligibility and NewTicketForm disables submit when blocked", () => {
  const picker = readFileSync(
    new URL("../../src/components/ticket/TicketChannelPicker.vue", import.meta.url),
    "utf8"
  );
  assert.match(picker, /frappeRequest/);
  assert.match(
    picker,
    /url:\s*["']helpdesk\.api\.contact\.get_outbound_eligibility["'][\s\S]*method:\s*["']GET["']/
  );
  assert.doesNotMatch(
    picker,
    /call\(\s*["']helpdesk\.api\.contact\.get_outbound_eligibility["']/
  );

  const form = readFileSync(
    new URL("../../../studio/helpdesk/components/ticket/NewTicketForm.vue", import.meta.url),
    "utf8"
  );
  assert.match(form, /:disabled="submitDisabled"/);
  assert.match(form, /props\.isAgent\s*&&\s*props\.outbound\s*&&\s*!props\.outbound\.canSubmit/);
});
