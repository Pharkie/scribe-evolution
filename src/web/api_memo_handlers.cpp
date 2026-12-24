// SPDX-License-Identifier: CC-BY-NC-SA-4.0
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


void handleMemoGet(AsyncWebServerRequest *request)
{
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
    if (memoContent.length() != config.memos[memoId - 1].length())
    {
        LOG_ERROR("WEB", "Out of memory copying a %u byte memo (largest block %u)",
                  config.memos[memoId - 1].length(), ESP.getMaxAllocHeap());
        sendErrorResponse(request, 500, "Out of memory reading the memo");
        return;
    }
    
    if (memoContent.isEmpty())
    {
        sendErrorResponse(request, 404, "Memo not found");
        return;
    }

    // Expand placeholders (this is the key change - now returns processed content)
    String expandedContent = processMemoPlaceholders(memoContent);
    if (!expandedContent)
    {
        LOG_ERROR("WEB", "Out of memory expanding a %u byte memo (largest block %u)",
                  memoContent.length(), ESP.getMaxAllocHeap());
        sendErrorResponse(request, 500, "Out of memory expanding the memo");
        return;
    }

    // Use structured format like other content endpoints (joke, quiz, etc.)
    String actionName = "MEMO " + String(memoId);
    
    JsonDocument doc;
    doc["header"] = actionName;
    doc["body"] = expandedContent;

    String response;
    if (!serializeWhole(doc, response))
    {
        LOG_ERROR("WEB", "Out of memory answering with a %u byte memo (largest block %u)",
                  expandedContent.length(), ESP.getMaxAllocHeap());
        sendErrorResponse(request, 500, "Out of memory reading the memo");
        return;
    }
    request->send(200, "application/json", response);
}
