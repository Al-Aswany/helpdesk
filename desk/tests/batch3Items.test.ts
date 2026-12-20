import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import {
  canViewCallLogsTab,
  shouldAutoSelectZiwoView,
} from "../src/utils/callLogsAccess.ts";
import {
  compareFollowUpTickets,
  followUpTicketRoute,
  formatFollowUpContactLabel,
  formatFollowUpTabLabel,
  isTicketAwaitingAgentReply,
} from "../src/utils/followUpTickets.ts";

const read = (path: string) =>
  readFileSync(new URL(`../src/${path}`, import.meta.url), "utf8");

test("Item 6: Call Logs sidebar visibility allows admins/managers without ZIWO seat while blocking unauthorized users", () => {
  // Mapped ZIWO agent
  assert.equal(
    canViewCallLogsTab({
      isCallingEnabled: true,
      isZiwoEnabled: true,
      isZiwoConnectorEnabled: true,
      ziwoCanViewAllCalls: false,
    }),
    true
  );

  // Admin / Agent Manager WITHOUT a ZIWO agent seat
  assert.equal(
    canViewCallLogsTab({
      isCallingEnabled: false,
      isZiwoEnabled: false,
      isZiwoConnectorEnabled: true,
      ziwoCanViewAllCalls: true,
    }),
    true
  );

  // Regular agent without ZIWO seat and without Twilio/Exotel
  assert.equal(
    canViewCallLogsTab({
      isCallingEnabled: false,
      isZiwoEnabled: false,
      isZiwoConnectorEnabled: true,
      ziwoCanViewAllCalls: false,
    }),
    false
  );

  // Manager when ZIWO connector is disabled and no Twilio/Exotel
  assert.equal(
    canViewCallLogsTab({
      isCallingEnabled: false,
      isZiwoEnabled: false,
      isZiwoConnectorEnabled: false,
      ziwoCanViewAllCalls: true,
    }),
    false
  );

  // Standard telephony (Twilio/Exotel) without ZIWO
  assert.equal(
    canViewCallLogsTab({
      isCallingEnabled: true,
      isZiwoEnabled: false,
      isZiwoConnectorEnabled: false,
      ziwoCanViewAllCalls: false,
    }),
    true
  );
});

test("Item 6: Call Logs auto-selects ZIWO view for unmapped admins only on ZIWO-only sites", () => {
  assert.equal(
    shouldAutoSelectZiwoView({
      ziwoStatusLoaded: true,
      canUseZiwoView: true,
      isTwilioEnabled: false,
      isExotelEnabled: false,
      chosenView: null,
    }),
    true
  );
  // Do not override manual switch back to Standard
  assert.equal(
    shouldAutoSelectZiwoView({
      ziwoStatusLoaded: true,
      canUseZiwoView: true,
      isTwilioEnabled: false,
      isExotelEnabled: false,
      chosenView: "standard",
    }),
    false
  );
  // Do not jump before status loads or when Twilio/Exotel are active
  assert.equal(
    shouldAutoSelectZiwoView({
      ziwoStatusLoaded: false,
      canUseZiwoView: true,
      isTwilioEnabled: false,
      isExotelEnabled: false,
      chosenView: null,
    }),
    false
  );
  assert.equal(
    shouldAutoSelectZiwoView({
      ziwoStatusLoaded: true,
      canUseZiwoView: true,
      isTwilioEnabled: true,
      isExotelEnabled: false,
      chosenView: null,
    }),
    false
  );
});

test("Item 6: Sidebar and palette use canViewCallLogs while ZiwoCallUI softphone stays gated on isZiwoEnabled", () => {
  const sidebar = read("components/layouts/AppSidebar.vue");
  const commands = read("components/command-palette/commands.ts");
  const telephonyStore = read("stores/telephony.ts");
  const softphone = read("components/telephony/ZiwoCallUI.vue");

  assert.match(sidebar, /canViewCallLogs\.value \|\| item\.to !== "CallLogs"/);
  assert.match(commands, /canViewCallLogs \|\| option\.to !== "CallLogs"/);
  assert.match(telephonyStore, /canViewCallLogs\(state\)/);
  // Softphone iframe and controls must never mount for unmapped admins
  assert.equal(softphone.includes("canViewCallLogs"), false);
  assert.equal(softphone.includes("ziwoCanViewAllCalls"), false);
  assert.match(softphone, /v-if="isZiwoEnabled && hostPageUrl"/);
});

test("Item 7: Follow-up pending ticket helpers distinguish awaiting-reply tickets, sort deterministically, and mask synthetic emails", () => {
  assert.equal(
    isTicketAwaitingAgentReply({ status: "Open", status_category: "Open" }),
    true
  );
  assert.equal(
    isTicketAwaitingAgentReply({ status: "Awaiting Agent Reply", status_category: "Open" }),
    true
  );
  assert.equal(
    isTicketAwaitingAgentReply({ status: "Awaiting Agent Reply", status_category: "" }),
    true
  );
  assert.equal(
    isTicketAwaitingAgentReply({ status: "Awaiting Customer Reply", status_category: "Paused" }),
    false
  );
  assert.equal(
    isTicketAwaitingAgentReply({ status: "Open", status_category: "" }),
    true
  );

  // Synthetic identity masking
  assert.equal(
    formatFollowUpContactLabel({
      contact_label: "Mona Haddad",
      contact: "wa_971501234567@wa.inchaa.invalid",
    }),
    "Mona Haddad"
  );
  for (const synth of [
    "wa_123@wa.inchaa.invalid",
    "ig_123@ig.inchaa.invalid",
    "fb_123@fb.inchaa.invalid",
    "c_123@platform.inchaa.invalid",
  ]) {
    assert.equal(
      formatFollowUpContactLabel({ contact_label: synth, contact: synth }),
      ""
    );
  }
  assert.equal(formatFollowUpContactLabel({ contact: "Tariq Ali" }), "Tariq Ali");

  // Tab label formatting & route target
  assert.equal(formatFollowUpTabLabel("My tickets", 4), "My tickets (4)");
  assert.equal(formatFollowUpTabLabel("My tickets", 0), "My tickets (0)");
  assert.equal(formatFollowUpTabLabel("My tickets", undefined), "My tickets");
  assert.deepEqual(followUpTicketRoute("42"), {
    name: "TicketAgent",
    params: { ticketId: "42" },
  });

  // Deterministic triage ordering: Open + SLA due earliest -> Awaiting Agent Reply by modified desc -> Awaiting Customer Reply by modified desc
  const rows = [
    {
      name: "10",
      status: "Awaiting Customer Reply",
      status_category: "Paused",
      modified: "2026-12-13 15:00:00",
    },
    {
      name: "11",
      status: "Awaiting Agent Reply",
      status_category: "Open",
      first_responded_on: "2026-12-13 10:00:00",
      modified: "2026-12-13 14:00:00",
    },
    {
      name: "12",
      status: "Open",
      status_category: "Open",
      first_responded_on: null,
      response_by: "2026-12-13 13:00:00",
      modified: "2026-12-13 12:00:00",
    },
    {
      name: "13",
      status: "Open",
      status_category: "Open",
      first_responded_on: null,
      response_by: "2026-12-13 11:00:00",
      modified: "2026-12-13 11:30:00",
    },
    {
      name: "14",
      status: "Awaiting Customer Reply",
      status_category: "Paused",
      modified: "2026-12-13 16:00:00",
    },
  ];
  const sorted = [...rows].sort(compareFollowUpTickets).map((r) => r.name);
  assert.deepEqual(sorted, ["13", "12", "11", "14", "10"]);

  const followUpPage = read("pages/follow-up/FollowUp.vue");
  assert.match(followUpPage, /value:\s*"my_tickets"/);
  assert.match(followUpPage, /data-testid="follow-up-my-tickets"/);
  assert.match(followUpPage, /data-testid="follow-up-needs-reply"/);
  assert.match(followUpPage, /data-testid="follow-up-error"/);
  assert.match(followUpPage, /__\('Retry'\)/);
});
