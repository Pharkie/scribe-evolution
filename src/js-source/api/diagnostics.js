// API calls for the diagnostics page

import { apiFetch, errorMessage } from "./http.js";

// GET /api/diagnostics: heap, flash, uptime, reset reason
export async function loadDiagnostics() {
  const response = await apiFetch("/api/diagnostics");
  if (!response.ok) {
    throw new Error(await errorMessage(response));
  }
  return response.json();
}

// GET /api/config: firmware version, WiFi and MQTT state
export async function loadConfiguration() {
  const response = await apiFetch("/api/config");
  if (!response.ok) {
    throw new Error(await errorMessage(response));
  }
  return response.json();
}

// POST /api/printer/power-cycle: queued behind any prints; success is 200
// with an empty body
export async function powerCyclePrinter() {
  const response = await apiFetch("/api/printer/power-cycle", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: "{}",
  });
  if (!response.ok) {
    throw new Error(await errorMessage(response));
  }
}

// POST /api/print-local: success is 200 with an empty body
export async function printLocalContent(content) {
  const response = await apiFetch("/api/print-local", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message: content }),
  });
  if (!response.ok) {
    throw new Error(await errorMessage(response));
  }
}
