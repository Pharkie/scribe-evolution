// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef API_ACCESS_HANDLERS_H
#define API_ACCESS_HANDLERS_H

#include <Arduino.h>
#include <ArduinoJson.h>
#include <ESPAsyncWebServer.h>
#include "http_access.h"

/**
 * @brief Who is making the request guardedHandler is running
 *
 * Set by guardedHandler, read by handlers. Web requests run one at a time on
 * the async_tcp task, so one static copy is enough; no other task reads it.
 */
struct RequestCaller
{
    bool page = false;   // One of the board's own pages, by its own word
    bool keyed = false;  // Sent a valid access key
    uint16_t grants = 0; // The key's grants
    uint32_t tag = 0;    // AccessClient::tag(), 0 without a key

    // A caller without a key has every grant the build allows
    bool may(HttpAccess::Grant grant) const { return !keyed || (grants & grant) != 0; }

    // Everything GET routes can show: not for a key, nor for a restricted build
    bool seesAll() const { return !keyed && HttpAccess::selected == HttpAccess::Mode::TrustedLan; }
};
const RequestCaller &currentCaller();

/**
 * @brief Decide one request (HttpAccess::decide) and set currentCaller()
 *
 * Call inside a ConfigScope: it reads the clients and the switch from that
 * snapshot, so a revoked key fails from the next request on.
 */
HttpAccess::Verdict identifyCaller(AsyncWebServerRequest *request);

/**
 * @brief Refuse what a key may not do in a settings change
 *
 * A key may change LED brightness ("settings"), or the action and effect of a
 * press with no MQTT destination ("buttons"), against the revision it read.
 * Sends the error and returns false when the change is refused.
 */
bool checkClientSettings(AsyncWebServerRequest *request, JsonObject changes, const String &expectedRevision);

/** @brief GET /api/config for a key: revision, brightness and bindings, no topics */
void sendClientConfig(AsyncWebServerRequest *request);

/** @brief True when `topic` prints on exactly one other online printer */
bool isOneRemotePrinter(const String &topic);

void handleAccessGet(AsyncWebServerRequest *request);
void handleAccessCreate(AsyncWebServerRequest *request);
void handleAccessGrants(AsyncWebServerRequest *request);
void handleAccessRevoke(AsyncWebServerRequest *request);

#endif // API_ACCESS_HANDLERS_H
