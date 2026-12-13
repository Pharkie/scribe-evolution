// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#pragma once
#include <ArduinoJson.h>
#include <ESPAsyncWebServer.h>
#include <core/print_history.h>

// Returns false when the request was already answered (duplicate or refusal).
bool beginTrackedPrint(AsyncWebServerRequest *request, JsonDocument &doc,
                       const String &body, bool mqtt, int &slot);
void handlePrintStatus(AsyncWebServerRequest *request);
