import assert from "node:assert/strict";
import { test } from "node:test";
import {
  canDeleteTickets,
  extractDeleteErrorMessage,
  formatBulkDeleteFeedback,
} from "../src/utils/ticketDelete.ts";

test("only System Manager and Agent Manager can see Delete Ticket actions", () => {
  assert.equal(canDeleteTickets({ isAdmin: false, isManager: false }), false);
  assert.equal(canDeleteTickets({ isAdmin: true, isManager: false }), true);
  assert.equal(canDeleteTickets({ isAdmin: false, isManager: true }), true);
  assert.equal(canDeleteTickets({ isAdmin: true, isManager: true }), true);
  assert.equal(canDeleteTickets(null), false);
  assert.equal(canDeleteTickets(undefined), false);
});

test("extractDeleteErrorMessage turns Frappe error shapes into plain text", () => {
  assert.equal(
    extractDeleteErrorMessage(
      { messages: ["<b>Not permitted</b> to delete."] },
      "fallback"
    ),
    "Not permitted to delete."
  );
  assert.equal(
    extractDeleteErrorMessage(
      {
        _server_messages: JSON.stringify([
          JSON.stringify({ message: "Only managers may delete" }),
        ]),
      },
      "fallback"
    ),
    "Only managers may delete"
  );
  assert.equal(
    extractDeleteErrorMessage(new Error("Network error"), "fallback"),
    "Network error"
  );
  assert.equal(extractDeleteErrorMessage(new Error(), "fallback"), "fallback");
  assert.equal(extractDeleteErrorMessage(null, "fallback"), "fallback");
});

test("formatBulkDeleteFeedback reports full success, partial success, and failures", () => {
  assert.deepEqual(
    formatBulkDeleteFeedback({ deleted: ["101"], failed: [] }),
    {
      successMessage: "1 ticket deleted successfully.",
      errorMessages: [],
    }
  );
  assert.deepEqual(
    formatBulkDeleteFeedback({
      deleted: ["101", "102"],
      failed: [{ name: "103", error: "Permission denied" }],
    }),
    {
      successMessage: "2 tickets deleted successfully.",
      errorMessages: ["Ticket #103: Permission denied"],
    }
  );
  assert.deepEqual(
    formatBulkDeleteFeedback({ deleted: [], failed: [] }, "Unable to delete"),
    {
      successMessage: null,
      errorMessages: ["Unable to delete"],
    }
  );
});
