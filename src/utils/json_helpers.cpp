// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "json_helpers.h"
#include <config/config.h>
#include <web/validation.h>

void sendErrorResponse(AsyncWebServerRequest* request, int httpCode, const String &errorMessage)
{
    JsonDocument response;
    response["error"] = errorMessage;

    String responseString;
    serializeJson(response, responseString);
    request->send(httpCode, "application/json", responseString);
}

bool serializeWhole(const JsonDocument &doc, String &out)
{
    serializeJson(doc, out);
    return !doc.overflowed() && out.length() == measureJson(doc);
}

bool copiedWhole(JsonVariantConst source, const String &copy)
{
    const char *text = source.as<const char *>();
    return copy && copy.length() == (text ? strlen(text) : measureJson(source));
}

void sendRateLimitResponse(AsyncWebServerRequest* request)
{
    sendErrorResponse(request, 429, getRateLimitReason());
}

