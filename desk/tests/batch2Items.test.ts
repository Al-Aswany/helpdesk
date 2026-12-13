import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { defaultNewContactState } from "../src/utils/contactDefaults.ts";
import {
  DEFAULT_TICKET_LIST_COLUMN_KEYS,
  DEFAULT_TICKET_LIST_FIRST_SIX_KEYS,
  formatTicketContactLabel,
} from "../src/utils/ticketListColumns.ts";

test("Item 8: Create Contact defaults Invite as User to unchecked (false)", () => {
  const first = defaultNewContactState();
  assert.equal(first.invite, false);
  assert.equal(first.firstName, "");
  assert.equal(first.email, "");

  // Mutating one modal session must not leak into subsequent opens
  first.invite = true;
  const reopened = defaultNewContactState();
  assert.equal(reopened.invite, false);

  const composable = readFileSync(
    new URL("../src/composables/contact.ts", import.meta.url),
    "utf8"
  );
  assert.match(composable, /defaultNewContactState\(/);
  assert.doesNotMatch(composable, /invite:\s*true/);
  assert.doesNotMatch(composable, /state\.invite\s*=\s*true/);
});

test("Item 1: Default Tickets list columns start with ID, Subject, Customer, Contact, Status, Assigned To", () => {
  assert.deepEqual(
    [...DEFAULT_TICKET_LIST_FIRST_SIX_KEYS],
    ["name", "subject", "customer", "contact", "status", "_assign"]
  );
  assert.deepEqual([...DEFAULT_TICKET_LIST_COLUMN_KEYS], [
    "name",
    "subject",
    "customer",
    "contact",
    "status",
    "_assign",
    "response_by",
    "resolution_by",
    "priority",
    "ticket_type",
    "agent_group",
    "feedback_rating",
    "creation",
  ]);
});

test("Item 1: Contact column label hides all synthetic *.inchaa.invalid identities", () => {
  assert.equal(
    formatTicketContactLabel("Nadia Salem", "wa_971500000001@wa.inchaa.invalid"),
    "Nadia Salem"
  );
  for (const synthetic of [
    "wa_971500000001@wa.inchaa.invalid",
    "ig_12345@ig.inchaa.invalid",
    "fb_12345@fb.inchaa.invalid",
    "c_12345@platform.inchaa.invalid",
    "wa_971500000001@wa.inchaa.invalid-1",
  ]) {
    assert.equal(formatTicketContactLabel(synthetic, synthetic), "");
    assert.equal(formatTicketContactLabel("", synthetic), "");
  }
  assert.equal(formatTicketContactLabel("", "Jane Doe"), "Jane Doe");
  assert.equal(formatTicketContactLabel("", ""), "");

  const ticketsPage = readFileSync(
    new URL("../src/pages/ticket/Tickets.vue", import.meta.url),
    "utf8"
  );
  assert.match(ticketsPage, /formatTicketContactLabel\(/);
});

test("Item 9: ChannelReplyEditor renders non-clipped template dropdown, live preview, and feedback", () => {
  const editor = readFileSync(
    new URL("../src/components/channel/ChannelReplyEditor.vue", import.meta.url),
    "utf8"
  );
  assert.match(editor, /data-testid="channel-template-select"/);
  assert.match(editor, /min-h-9/);
  assert.match(editor, /data-testid="channel-template-preview"/);
  assert.match(editor, /renderChannelTemplatePreview\(/);
  assert.match(editor, /isRtlTemplateLanguage\(/);
  assert.match(editor, /toast\.success\(/);
  assert.match(editor, /toast\.error\(/);
  assert.match(editor, /channel\.refresh\(\)/);
});
