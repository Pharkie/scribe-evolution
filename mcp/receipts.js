// What each /api/print-status state means to an agent: what is known, whether
// paper may have come out and whether to send again. The states of a slip for
// another printer follow docs/mqtt-receipts.md, and `final` follows
// src/core/receipt_protocol.h. A state not listed here is refused.
const state = (final, known, paper, resend) => ({ final, known, paper, resend });
const onRequest = "Only if the user asks again. Never automatically.";

export const printStates = {
  queued: state(false, "The board has the request and has not finished it.",
    "Not yet known.", "No. Read the status again."),
  published: state(false, "Published to MQTT. No printer has answered.",
    "Possibly. Delivery is unconfirmed.",
    "No. Read once more after ten seconds: if it still says published, no receipt is coming."),
  sent: state(true, "The printer finished writing the slip to its print mechanism.",
    "Probably, but physical output is unknown.", onRequest),
  accepted: state(false, "The other printer has a place for the slip in its queue.",
    "Not yet, or not reported.", "No. It is queued."),
  held: state(false, "The other printer accepted the slip and is waiting until it can print.",
    "Not yet, or not reported. It prints when the printer recovers.", "No. No action is needed."),
  unconfirmed: state(false, "No reply from the other printer within ten seconds. A late receipt may still arrive.",
    "Possibly. The slip might still print.",
    "Do not resend automatically. Keep the request ID and check the paper with the user."),
  offline: state(true, "The other printer is offline. Nothing was sent or queued.",
    "No.", onRequest),
  full: state(true, "The other printer's queue was full. Nothing was queued.",
    "No.", onRequest),
  failed: state(true, "The attempt stopped, or the printer could not take the slip.",
    "Possibly, in part.", "Never automatically. Check the paper, then only if the user asks again."),
  conflict: state(true, "This request ID was already used for different text. The new request was rejected.",
    "Not from this request. The earlier one with this ID may have printed.", onRequest)
};

// The sent-slip list (GET /api/sent-slips) also holds slips not yet answered
export const slipStates = {
  ...printStates,
  pending: state(false, "Published to the other printer, which has not answered yet.",
    "Not yet known.", "No. Read the list again in ten seconds.")
};

export function describeSlip(slip) {
  // notSent: it never left this board, whatever the state's general answer says
  return { ...slip, ...slipStates[slip.state], ...(slip.notSent ? { paper: "No.", resend: onRequest } : {}) };
}
