/**
 * Pure access helpers for the Helpdesk Call Logs sidebar/command-palette entry
 * and default Call Logs tab selection.
 *
 * Kept free of Vue/Pinia imports so Desk unit tests run directly via `node --test`.
 */

export interface CallLogsAccessInput {
  isCallingEnabled: boolean;
  isZiwoEnabled: boolean;
  isZiwoConnectorEnabled: boolean;
  ziwoCanViewAllCalls: boolean;
}

/**
 * Show the `Call Logs` navigation entry when:
 * - Standard calling (Twilio/Exotel) or a mapped ZIWO seat is enabled (`isCallingEnabled` / `isZiwoEnabled`), OR
 * - An enabled ZIWO connector exists and the signed-in user is a System Manager / active Agent Manager
 *   allowed to inspect all agents' call history (`ziwoCanViewAllCalls`), even without a ZIWO seat.
 *
 * Note: This does NOT enable the WebRTC softphone (`isZiwoEnabled` stays `false` without a seat).
 */
export function canViewCallLogsTab(input: CallLogsAccessInput): boolean {
  return Boolean(
    input.isCallingEnabled ||
      input.isZiwoEnabled ||
      (input.isZiwoConnectorEnabled && input.ziwoCanViewAllCalls)
  );
}

export interface AutoSelectZiwoViewInput {
  ziwoStatusLoaded: boolean;
  canUseZiwoView: boolean;
  isTwilioEnabled: boolean;
  isExotelEnabled: boolean;
  chosenView: "ziwo" | "standard" | null;
}

/**
 * On ZIWO-only sites (Twilio and Exotel off), automatically land unmapped
 * managers on the ZIWO Call Logs view once status loads, unless they already
 * picked a tab manually.
 */
export function shouldAutoSelectZiwoView(
  input: AutoSelectZiwoViewInput
): boolean {
  return Boolean(
    input.ziwoStatusLoaded &&
      input.canUseZiwoView &&
      !input.isTwilioEnabled &&
      !input.isExotelEnabled &&
      input.chosenView === null
  );
}
