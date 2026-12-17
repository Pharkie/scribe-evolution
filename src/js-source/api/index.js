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

/**
 * Print content locally via API: 200 with an empty body on success
 * @param {string} content - Content to print
 * @param {boolean} supervised - The user is sending one supervised slip
 * @throws {Error} with the device's message when the print is refused
 */
export async function printLocalContent(content, supervised) {
  const payload = { message: content };
  if (supervised) payload.supervised = true;
  const response = await apiFetch("/api/print-local", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await errorMessage(response));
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
