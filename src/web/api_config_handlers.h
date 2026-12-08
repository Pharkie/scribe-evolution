// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef API_CONFIG_HANDLERS_H
#define API_CONFIG_HANDLERS_H

#include <Arduino.h>
#include <ESPAsyncWebServer.h>

// GET /api/config: settings plus runtime status. Secrets only as *Set flags.
void handleConfigGet(AsyncWebServerRequest *request);

// POST /api/config: any subset of the sections GET returns, validated through
// config_field_registry, saved to NVS. A changed WiFi network answers
// {restart: true} and restarts; AP setup mode restarts after any save.
void handleConfigPost(AsyncWebServerRequest *request);

// GET /api/setup (AP mode): blank owner and WiFi, printer pins, safe GPIOs
void handleSetupGet(AsyncWebServerRequest *request);

// POST /api/setup {device: {owner, timezone, wifi: {ssid, password}, printer
// pins}}: validated as POST /api/config would, then restarts out of AP mode
void handleSetupPost(AsyncWebServerRequest *request);

// GET and POST /api/memos {memo1..memo4}: the raw memo texts
void handleMemosGet(AsyncWebServerRequest *request);
void handleMemosPost(AsyncWebServerRequest *request);

// POST /api/test-mqtt {server, port, username, password?}: test connection,
// nothing saved. No password uses the stored one, for the stored broker only.
void handleTestMQTT(AsyncWebServerRequest *request);

// POST /api/test-chatgpt {token} or {}: 202 {"job": id}; the worker calls the
// OpenAI models endpoint with the token given, or with the stored key when
// there is no token (done = the key works, failed = it does not)
void handleTestChatGPT(AsyncWebServerRequest *request);

#endif // API_CONFIG_HANDLERS_H
