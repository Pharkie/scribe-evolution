// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef JSON_HELPERS_H
#define JSON_HELPERS_H

#include <ArduinoJson.h>
#include <ESPAsyncWebServer.h>

void sendErrorResponse(AsyncWebServerRequest* request, int httpCode, const String &errorMessage);
void sendRateLimitResponse(AsyncWebServerRequest* request);

#endif
