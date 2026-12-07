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
#include <core/logging.h>
#include <utils/json_helpers.h>
#include <LittleFS.h>

void handleNotFound(AsyncWebServerRequest *request)
{
    // Rate limited: every unknown URL costs a log line and a file read
    setRateLimitClient(request->client()->remoteIP());
    if (isRateLimited())
    {
        sendRateLimitResponse(request);
        return;
    }

    // Truncate and flatten the URL so a request cannot forge log lines
    String uri = request->url();
    if (uri.length() > (unsigned int)maxUriDisplayLength)
    {
        uri = uri.substring(0, maxUriDisplayLength) + "...";
    }
    uri.replace('\n', ' ');
    uri.replace('\r', ' ');
    LOG_WARNING("WEB", "404 %s %s", request->methodToString(), uri.c_str());

    if (request->url().startsWith("/api/"))
    {
        sendErrorResponse(request, 404, "Not found");
        return;
    }

    // NULL when the filesystem image has no 404.html (uploadfs not run)
    AsyncWebServerResponse *resp = request->beginResponse(LittleFS, "/404.html", "text/html");
    if (!resp)
    {
        request->send(404, "text/plain", "Not found");
        return;
    }
    resp->setCode(404);
    resp->addHeader("Cache-Control", "no-cache");
    request->send(resp);
}
