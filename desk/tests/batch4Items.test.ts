import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import countries from "../src/components/frappe-ui/PhoneControl/countries.json" with { type: "json" };
import {
  cleanIsd,
  formatPhoneModel,
  parsePhoneModel,
  sanitizePhoneValue,
} from "../src/components/frappe-ui/PhoneControl/phoneFormat.ts";
import { resolveChannelReplyView } from "../src/composables/ticketChannel/logic.ts";

const read = (path: string) =>
  readFileSync(new URL(`../src/${path}`, import.meta.url), "utf8");

test("Item 2: Open-window WhatsApp defaults to free-form composer with optional template toggle; closed-window shows template automatically", () => {
  // Open 24h window with approved templates: free-form by default, toggle available
  assert.deepEqual(
    resolveChannelReplyView({
      canSend: true,
      templateCount: 2,
      useTemplate: false,
    }),
    {
      showTemplateForm: false,
      showTemplateToggle: true,
      showFreeForm: true,
    }
  );

  // Open 24h window after agent explicitly clicks "Use approved template"
  assert.deepEqual(
    resolveChannelReplyView({
      canSend: true,
      templateCount: 2,
      useTemplate: true,
    }),
    {
      showTemplateForm: true,
      showTemplateToggle: true,
      showFreeForm: false,
    }
  );

  // Open 24h window with zero approved templates: free-form only, no toggle
  assert.deepEqual(
    resolveChannelReplyView({
      canSend: true,
      templateCount: 0,
      useTemplate: true,
    }),
    {
      showTemplateForm: false,
      showTemplateToggle: false,
      showFreeForm: true,
    }
  );

  // Closed 24h window with approved templates: template form automatically shown
  assert.deepEqual(
    resolveChannelReplyView({
      canSend: false,
      templateCount: 2,
      useTemplate: false,
    }),
    {
      showTemplateForm: true,
      showTemplateToggle: false,
      showFreeForm: false,
    }
  );

  // Closed 24h window with zero approved templates: amber banner only
  assert.deepEqual(
    resolveChannelReplyView({
      canSend: false,
      templateCount: 0,
      useTemplate: false,
    }),
    {
      showTemplateForm: false,
      showTemplateToggle: false,
      showFreeForm: false,
    }
  );
});

test("Item 2: ChannelReplyEditor and parent ticket layout keep scrollability, height-capped preview, pinned actions, and toggle reset on ticket switch", () => {
  const editor = read("components/channel/ChannelReplyEditor.vue");
  const ticketAgent = read("pages/ticket/TicketAgent.vue");
  const activityPanel = read("components/ticket-agent/TicketActivityPanel.vue");

  // Scrollable channel reply section with pinned footer and capped preview
  assert.match(editor, /max-h-\[60vh\]/);
  assert.match(editor, /data-testid="channel-reply-body"/);
  assert.match(editor, /overflow-y-auto/);
  assert.match(editor, /max-h-44 overflow-y-auto/);
  assert.match(editor, /data-testid="channel-reply-actions"/);
  assert.match(editor, /shrink-0/);

  // Window-aware default & optional toggle
  assert.match(editor, /resolveChannelReplyView\(/);
  assert.match(editor, /data-testid="channel-template-toggle"/);
  assert.match(editor, /Use approved template/);
  assert.match(editor, /Back to free-form reply/);

  // Switching tickets, template success, and discard reset useTemplate to false
  const resetMatches = editor.match(/useTemplate\.value\s*=\s*false/g) || [];
  assert.ok(
    resetMatches.length >= 3,
    `Expected at least 3 useTemplate resets (ticket switch, send success, discard), found ${resetMatches.length}`
  );

  // Parent layout uses flex-1 min-h-0 instead of overflowing h-full below TicketHeader
  assert.match(ticketAgent, /flex flex-1 min-h-0 flex-col overflow-hidden/);
  assert.match(ticketAgent, /flex flex-1 min-h-0 overflow-hidden/);
  assert.doesNotMatch(ticketAgent, /class="h-full flex overflow-hidden"/);
  assert.match(activityPanel, /flex min-h-0 flex-1 flex-col overflow-hidden/);
});

test("Item 4: PhoneControl helpers emit clean E.164 without dashes/spaces and parse both legacy dashed and clean values", () => {
  // Combining country code + local number emits no dash and no space
  assert.equal(formatPhoneModel("+20", "1000000001"), "+201000000001");
  assert.equal(formatPhoneModel("+20", "100-000 0001"), "+201000000001");
  assert.equal(formatPhoneModel("+971", "(50) 000.0001"), "+971500000001");
  assert.equal(formatPhoneModel("+ 345", "555-0100"), "+3455550100");
  assert.equal(formatPhoneModel("+20", ""), "");
  assert.equal(formatPhoneModel("+20", "   "), "");

  // Pasting a full +CC... number never doubles the ISD prefix
  assert.equal(formatPhoneModel("+20", "+201000000001"), "+201000000001");
  assert.equal(formatPhoneModel("+20", "+971-50 000-0001"), "+971500000001");

  // Sanitizing separators and ISD
  assert.equal(sanitizePhoneValue("+20-100 (000) 0001"), "+201000000001");
  assert.equal(cleanIsd("+ 345"), "+345");

  // Parsing legacy dashed stored values
  assert.deepEqual(parsePhoneModel("+20-1000000001", countries), {
    country: "Egypt",
    localNumber: "1000000001",
  });
  assert.deepEqual(parsePhoneModel("+971-50 000-0001", countries), {
    country: "United Arab Emirates",
    localNumber: "500000001",
  });

  // Parsing clean E.164 stored values (including longest-prefix match)
  assert.deepEqual(parsePhoneModel("+201000000001", countries), {
    country: "Egypt",
    localNumber: "1000000001",
  });
  assert.deepEqual(parsePhoneModel("+971500000001", countries), {
    country: "United Arab Emirates",
    localNumber: "500000001",
  });
  assert.deepEqual(parsePhoneModel("+12425550100", countries), {
    country: "Bahamas",
    localNumber: "5550100",
  });

  // PhoneControl.vue delegates to formatPhoneModel/parsePhoneModel and never emits "+ISD-"
  const phoneControl = read("components/frappe-ui/PhoneControl/PhoneControl.vue");
  assert.match(phoneControl, /formatPhoneModel\(/);
  assert.match(phoneControl, /parsePhoneModel\(/);
  assert.doesNotMatch(phoneControl, /\$\{isd\.value\}-/);
});
