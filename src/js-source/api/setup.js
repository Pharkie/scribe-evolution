/**
 * Setup API - ES6 module for setup.html page (AP mode initial configuration)
 *
 * This is a simplified version of the settings API focused only on initial device setup
 */

import { apiFetch } from "./http.js";

/**
 * The device's message for a failed call: the "error" of its JSON body
 * @param {Response} response - a non-200 response
 * @returns {Promise<string>}
 */
async function errorMessage(response) {
  const data = await response.json();
  return data.error;
}

/**
 * Load initial setup configuration from server
 * Uses the dedicated /api/setup endpoint that returns minimal config for AP mode
 * @returns {Promise<Object>} Minimal configuration for setup
 */
export async function loadConfiguration() {
  const response = await apiFetch("/api/setup", {
    method: "GET",
  });

  if (!response.ok) {
    throw new Error(await errorMessage(response));
  }

  const config = await response.json();
  return config;
}

/**
 * Save setup configuration using the minimal validation endpoint
 * @param {Object} config - Configuration object with device settings
 * @returns {Promise<void>}
 */
export async function saveConfiguration(config) {
  const response = await apiFetch("/api/setup", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(config),
  });

  if (!response.ok) {
    throw new Error(await errorMessage(response));
  }
}

/**
 * Scan for available WiFi networks (reuse from main settings API)
 * @returns {Promise<Array>} Array of WiFi network objects
 */
export async function scanWiFiNetworks() {
  // Use AbortController for longer timeout (WiFi scan can take 5-10 seconds)
  const controller = new AbortController();
  const timeoutId = setTimeout(
    () => controller.abort(new Error("WiFi scan timed out")),
    20000,
  );

  const response = await apiFetch("/api/wifi-scan", {
    method: "GET",
    signal: controller.signal,
  });

  clearTimeout(timeoutId);

  if (!response.ok) {
    throw new Error(await errorMessage(response));
  }

  const result = await response.json();
  return result.networks;
}

/**
 * Test WiFi credentials without persisting them. Success is the status
 * alone; only an error carries a body ({error}).
 * @param {string} ssid
 * @param {string} password
 * @returns {Promise<{success:boolean,message?:string}>}
 */
export async function testWiFiConnection(ssid, password) {
  const controller = new AbortController();
  const timeoutId = setTimeout(
    () => controller.abort(new Error("WiFi test timed out")),
    20000,
  );

  const response = await apiFetch("/api/test-wifi", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ssid, password }),
    signal: controller.signal,
  });

  clearTimeout(timeoutId);

  if (!response.ok) {
    return { success: false, message: await errorMessage(response) };
  }

  return { success: true };
}
