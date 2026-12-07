/**
 * @file api_memo_handlers.cpp
 * @brief Implementation of memo API endpoint handlers
 * @author Adam Knowles
 * @date 2025
 * @copyright Copyright (c) 2025 Adam Knowles. All rights reserved.
 * @license Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International
 */

#include "api_memo_handlers.h"
#include <content/memo_handler.h>
#include <content/content_handlers.h>
#include <core/nvs_keys.h>
#include <config/config.h>
#include <core/config_loader.h>
#include <core/shared_types.h>
#include <core/logging.h>
#include <utils/json_helpers.h>
#include <utils/time_utils.h>
#include "validation.h"
#include "web_server.h"
#include <Preferences.h>
#include <ArduinoJson.h>

// External message storage for printing
extern Message currentMessage;


void handleMemoGet(AsyncWebServerRequest *request)
{
    LOG_VERBOSE("WEB", "Memo GET requested from %s", request->client()->remoteIP().toString().c_str());

    // Get memo ID from path parameter
    String idParam = request->pathArg(0);
    int memoId = idParam.toInt();

    if (memoId < 1 || memoId > MEMO_COUNT)
    {
        sendErrorResponse(request, 400, "Invalid memo ID. Must be 1-4");
        return;
    }

    // Get memo content from centralized config system
    const RuntimeConfig &config = getRuntimeConfig();
    String memoContent = config.memos[memoId - 1];
    
    if (memoContent.isEmpty())
    {
        sendErrorResponse(request, 404, "Memo not found");
        return;
    }

    // Expand placeholders (this is the key change - now returns processed content)
    String expandedContent = processMemoPlaceholders(memoContent);

    // Use structured format like other content endpoints (joke, quiz, etc.)
    String actionName = "MEMO " + String(memoId);
    
    JsonDocument doc;
    doc["header"] = actionName;
    doc["body"] = expandedContent;

    String response;
    serializeJson(doc, response);
    request->send(200, "application/json", response);

    LOG_VERBOSE("WEB", "Memo %d retrieved: %s", memoId, expandedContent.c_str());
}
