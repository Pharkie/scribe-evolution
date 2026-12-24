// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef JSON_HELPERS_H
#define JSON_HELPERS_H

#include <ArduinoJson.h>
#include <ESPAsyncWebServer.h>

void sendErrorResponse(AsyncWebServerRequest* request, int httpCode, const String &errorMessage);
void sendRateLimitResponse(AsyncWebServerRequest* request);

// Memory running out leaves an Arduino String or a JsonDocument short without
// an error. These say whether that happened.
// Serialises doc into out. False if anything was lost from either.
bool serializeWhole(const JsonDocument &doc, String &out);
// True if copy (made with .as<String>()) holds the whole of source
bool copiedWhole(JsonVariantConst source, const String &copy);

#endif
