import { apiFetch, errorMessage, pollJob } from "./http.js";

/**
 * Load configuration from server API
 * @returns {Promise<Object>} Configuration object from server
 */
export async function loadConfiguration() {
  const response = await apiFetch("/api/config");
  if (!response.ok) {
    throw new Error(await errorMessage(response));
  }
  return response.json();
}

const printReceiptPollIntervalMs = 500;
const printReceiptTimeoutMs = 12000;
function unknownPrintOutcome(requestId) {
  return new Error(`Print status unknown. The slip may still print. Receipt ID ${requestId}.`);
}

function newPrintRequestId() {
  // getRandomValues is available on the device's HTTP origin.
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
  return [
    hex.slice(0, 8),
    hex.slice(8, 12),
    hex.slice(12, 16),
    hex.slice(16, 20),
    hex.slice(20),
  ].join("-");
}

async function postLocalPrint(payload, signal) {
  let response;
  try {
    response = await apiFetch("/api/print-local", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal,
    });
  } catch (error) {
    if (payload.requestId) throw unknownPrintOutcome(payload.requestId);
    throw error;
  }
  if (!response.ok) {
    throw new Error(await errorMessage(response));
  }
}

async function fetchPrintReceipt(requestId, signal) {
  try {
    const response = await apiFetch("/api/print-status?id=" + requestId, {
      cache: "no-store",
      signal,
    });
    if (response.ok) return await response.json();
  } catch (error) {
    console.error("Failed to read the print receipt:", error);
  }
  throw unknownPrintOutcome(requestId);
}

async function waitForPrintReceipt(requestId, signal) {
  for (;;) {
    const receipt = await fetchPrintReceipt(requestId, signal);
    if (receipt.state === "sent") return;
    if (receipt.state === "failed") {
      const reason = receipt.error || "The printer could not send the slip.";
      throw new Error(`${reason} Check the printer before sending a new slip.`);
    }
    if (receipt.state !== "queued") throw unknownPrintOutcome(requestId);
    await new Promise((resolve) => setTimeout(resolve, printReceiptPollIntervalMs));
  }
}

/**
 * Print locally. A tracked send waits for the device to report it sent.
 * @param {string} content - Content to print
 * @param {boolean} tracked - Whether to wait for a print receipt
 * @param {Function} [onAccepted] - Called once the printer accepts the request
 * @throws {Error} if the device refuses the print or the receipt is unavailable
 */
export async function printLocalContent(content, tracked, onAccepted) {
  if (!tracked) {
    await postLocalPrint({ message: content });
    onAccepted?.();
    return;
  }

  const requestId = newPrintRequestId();
  const request = new AbortController();
  const timeout = setTimeout(() => request.abort(), printReceiptTimeoutMs);
  try {
    await postLocalPrint({ message: content, requestId }, request.signal);
    onAccepted?.();
    await waitForPrintReceipt(requestId, request.signal);
  } finally {
    clearTimeout(timeout);
  }
}

/**
 * Print content via MQTT to remote printer: 200 with an empty body on success
 * @param {string} header - Content header (e.g., "JOKE", "RIDDLE")
 * @param {string} body - Content body
 * @param {string} topic - MQTT topic for the target printer
 * @throws {Error} with the device's message when the print is refused
 */
export async function printMQTT(header, body, topic) {
  const response = await apiFetch("/api/print-mqtt", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ header, body, topic }),
  });
  if (!response.ok) {
    throw new Error(await errorMessage(response));
  }
}

// Longer than the board's ten seconds for a receipt, plus its work queue
const remoteReceiptTimeoutMs = 15000;
const refusedRemoteStates = new Map([
  ["offline", "That printer is offline. Nothing was sent."],
  ["full", "That printer's queue was full. Nothing was printed."],
  ["failed", "The slip was not printed. Check the other printer before sending a new one."],
  ["conflict", "That printer already had a different slip with this number. Nothing new was queued."],
]);

/**
 * printMQTT() for firmware with print receipts: send with a request ID and wait
 * for the other printer's answer. Call onAccepted when the draft may be cleared:
 * not for a slip refused at once, which keeps it.
 * @returns {Promise<string>} "published" (no receipt to come), "accepted",
 *   "held", "sent" or "unconfirmed"
 * @throws {Error} when the slip was refused, or its outcome cannot be read
 */
export async function sendTrackedMQTT(header, body, topic, onAccepted) {
  const requestId = newPrintRequestId();
  const response = await apiFetch("/api/print-mqtt", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ header, body, topic, requestId }),
  });
  if (!response.ok) {
    throw new Error(await errorMessage(response));
  }

  const deadline = performance.now() + remoteReceiptTimeoutMs;
  // Only for a request that hangs: the deadline ends the polling first
  const signal = AbortSignal.timeout(remoteReceiptTimeoutMs + 2000);
  let receipt;
  try {
    for (;;) {
      receipt = await fetchPrintReceipt(requestId, signal);
      if (receipt.state !== "queued" && !receipt.awaitingReceipt) break;
      if (performance.now() > deadline) {
        receipt = { state: "unconfirmed" };
        break;
      }
      await new Promise((resolve) => setTimeout(resolve, printReceiptPollIntervalMs));
    }
  } catch (error) {
    onAccepted?.(); // The board took it: it may still print
    throw error;
  }
  const refusal = refusedRemoteStates.get(receipt.state);
  if (refusal) throw new Error(refusal);
  onAccepted?.();
  return receipt.state;
}

/**
 * The slips sent to other printers, and what is known of each
 * @returns {Promise<{receipts: boolean, revision: number, slips: Object[]|null}>}
 */
export async function loadSentSlips() {
  const response = await apiFetch("/api/sent-slips", { cache: "no-store" });
  if (!response.ok) {
    throw new Error(await errorMessage(response));
  }
  return response.json();
}

/**
 * Tell the board the list was shown as far as this revision
 * @param {number} upTo - revision of the list shown
 */
export async function markSentSlipsSeen(upTo) {
  const response = await apiFetch("/api/sent-slips/seen", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ upTo }),
  });
  if (!response.ok) {
    throw new Error(await errorMessage(response));
  }
}

/**
 * Execute a quick action via API: a worker job on the device
 * @param {string} action - Action name (e.g., 'joke', 'riddle', 'quote', 'quiz')
 * @returns {Promise<{header: string, body: string}>} the generated content
 */
export function executeQuickAction(action) {
  return pollJob(`/api/content/${action}`);
}

/**
 * Generate formatted user message content with MESSAGE header
 * @param {string} message - User's message text
 * @param {string} target - Target printer (local-direct or MQTT topic)
 * @returns {Promise<{header: string, body: string}>} the generated content
 */
export function generateUserMessage(message, target) {
  const params = new URLSearchParams({ message });
  if (target !== "local-direct") {
    params.set("target", target);
  }
  return pollJob(`/api/content/user-message?${params}`);
}

/**
 * Load memos from server API
 * @returns {Promise<{memo1: string, memo2: string, memo3: string, memo4: string}>}
 */
export async function loadMemos() {
  const response = await apiFetch("/api/memos");
  if (!response.ok) {
    throw new Error(await errorMessage(response));
  }
  return response.json();
}
