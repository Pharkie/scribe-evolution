/**
 * @file web_handlers.cpp
 * @brief Implementation of basic web request handlers
 * @author Adam Knowles
 * @date 2025
 * @copyright Copyright (c) 2025 Adam Knowles. All rights reserved.
 * @license Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International
 */

#include "web_handlers.h"
#include "validation.h"
#include <config/config.h>
#include <core/config_utils.h>
#include <core/logging.h>
#include <utils/api_client.h>
#include <ESPAsyncWebServer.h>
#include <LittleFS.h>
#include <ArduinoJson.h>

// External declarations
extern AsyncWebServer server;

// ========================================
// STATIC FILE HANDLERS
// ========================================

void handleNotFound(AsyncWebServerRequest *request)
{
    // Rate limit 404 requests to prevent abuse
    setRateLimitClient(request->client()->remoteIP());
    if (isRateLimited())
    {
        request->send(429, "text/plain", getRateLimitReason());
        return;
    }

    String uri = request->url();
    String method = (request->method() == HTTP_GET) ? "GET" : "POST";

    // Validate URI to prevent log injection
    if (uri.length() > maxUriDisplayLength)
    {
        uri = uri.substring(0, maxUriDisplayLength) + "...";
    }

    // Remove any potential log injection characters
    uri.replace('\n', ' ');
    uri.replace('\r', ' ');

    // Build comprehensive 404 error message for logging
    String errorDetails = "=== 404 Error === | Method: " + method + " | URI: " + uri + " | Args: " + String(request->args());

    // Limit argument logging to prevent log flooding
    int maxArgs = min((int)request->args(), 5);
    for (int i = 0; i < maxArgs; i++)
    {
        String argName = request->argName(i);
        String argValue = request->arg(i);

        // Sanitize and truncate arguments
        if (argName.length() > 50)
            argName = argName.substring(0, 50) + "...";
        if (argValue.length() > 100)
            argValue = argValue.substring(0, 100) + "...";
        argName.replace('\n', ' ');
        argName.replace('\r', ' ');
        argValue.replace('\n', ' ');
        argValue.replace('\r', ' ');

        errorDetails += " | " + argName + ": " + argValue;
    }
    errorDetails += " | ================";

    LOG_WARNING("WEB", "%s", errorDetails.c_str());

    // Serve static 404 page with correct status and headers - let AsyncWebServer handle compression
    if (LittleFS.exists("/404.html") || LittleFS.exists("/404.html.gz"))
    {
        AsyncWebServerResponse *resp = request->beginResponse(LittleFS, "/404.html", "text/html");
        resp->setCode(404);
        resp->addHeader("Cache-Control", "no-cache");
        request->send(resp);
        return;
    }
    if (LittleFS.exists("/404.html"))
    {
        AsyncWebServerResponse *resp = request->beginResponse(LittleFS, "/404.html", "text/html");
        resp->setCode(404);
        resp->addHeader("Cache-Control", "no-cache");
        request->send(resp);
        return;
    }
    // Fallback plain response
    request->send(404, "text/plain", "404 Not Found");
}

// ========================================
// UTILITY FUNCTIONS
// ========================================
