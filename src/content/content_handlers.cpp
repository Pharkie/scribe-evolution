// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include <web/print_tracking.h>
#include "content_handlers.h"
#include "memo_handler.h"
#include <web/validation.h>
#include <web/web_server.h>
#include <web/api_access_handlers.h>
#include <config/config.h>
#include <core/config_loader.h>
#include <core/config_utils.h>
#include <core/nvs_keys.h>
#include <core/logging.h>
#include <utils/time_utils.h>
#include <utils/json_helpers.h>
#include <utils/content_actions.h>
#include <core/print_queue.h>
#include <core/system_health.h>
#include <core/worker.h>
#include "content_generators.h"
#include <ESPAsyncWebServer.h>
#include <LittleFS.h>
#include <ArduinoJson.h>

extern String getFormattedDateTime();

// Content type enumeration for unified handler
enum ContentType
{
    RIDDLE,
    JOKE,
    QUOTE,
    QUIZ,
    POKE,
    USER_MESSAGE,
    NEWS,
    MEMO
};

// Answers 202 {"job": id} for GET /api/jobs/{id}, or 503 when no job slot or
// no room on the work queue
static void startContentJob(AsyncWebServerRequest *request, ContentActionType actionType,
                            const String &customData, const char *typeName)
{
    uint32_t jobId = submitWebJob(actionType, customData, currentCaller().tag);
    if (jobId == 0)
    {
        sendErrorResponse(request, 503, "Busy: too many requests waiting, try again shortly");
        return;
    }
    request->send(202, "application/json", String("{\"job\":") + String(jobId) + "}");
    LOG_NOTICE("WEB", "%s queued as job %u", typeName, (unsigned)jobId);
}

/**
 * @brief Unified content generation handler using shared business logic
 * @param contentType The type of content to generate
 */
void handleContentGeneration(AsyncWebServerRequest *request, ContentType contentType)
{
    // Convert ContentType to ContentActionType
    ContentActionType actionType;
    const char *typeName;
    switch (contentType)
    {
    case RIDDLE:
        actionType = ContentActionType::RIDDLE;
        typeName = "riddle";
        break;
    case JOKE:
        actionType = ContentActionType::JOKE;
        typeName = "joke";
        break;
    case QUOTE:
        actionType = ContentActionType::QUOTE;
        typeName = "quote";
        break;
    case QUIZ:
        actionType = ContentActionType::QUIZ;
        typeName = "quiz";
        break;
    case POKE:
        actionType = ContentActionType::POKE;
        typeName = "poke";
        break;
    case USER_MESSAGE:
        actionType = ContentActionType::USER_MESSAGE;
        typeName = "user message";
        break;
    case NEWS:
        actionType = ContentActionType::NEWS;
        typeName = "news";
        break;
    default:
        sendValidationError(request, ValidationResult(false, "Unknown content type"));
        return;
    }

    String customData = "";

    // Handle user message custom data from query parameter
    if (contentType == USER_MESSAGE)
    {
        if (!request->hasParam("message"))
        {
            sendValidationError(request, ValidationResult(false, "Missing required query parameter 'message'"));
            return;
        }

        customData = request->getParam("message")->value();
        const size_t length = request->getParam("message")->value().length();
        if (customData.length() != length)
        {
            LOG_ERROR("WEB", "Out of memory copying a %u byte message (largest block %u)",
                      (unsigned)length, ESP.getMaxAllocHeap());
            sendErrorResponse(request, 500, "Out of memory: not queued");
            return;
        }

        // Validate message content
        ValidationResult messageValidation = validateMessage(customData);
        if (!messageValidation.isValid)
        {
            LOG_WARNING("WEB", "User message validation failed: %s", messageValidation.errorMessage.c_str());
            sendValidationError(request, messageValidation);
            return;
        }
    }

    // Generated on the worker, never here on async_tcp: the page polls the job
    startContentJob(request, actionType, customData, typeName);
}

// Individual handler functions (simple wrappers)
void handleRiddle(AsyncWebServerRequest *request) { handleContentGeneration(request, RIDDLE); }
void handleJoke(AsyncWebServerRequest *request) { handleContentGeneration(request, JOKE); }
void handleQuote(AsyncWebServerRequest *request) { handleContentGeneration(request, QUOTE); }
void handleQuiz(AsyncWebServerRequest *request) { handleContentGeneration(request, QUIZ); }
void handlePoke(AsyncWebServerRequest *request) { handleContentGeneration(request, POKE); }
void handleNews(AsyncWebServerRequest *request) { handleContentGeneration(request, NEWS); }
void handleUserMessage(AsyncWebServerRequest *request) { handleContentGeneration(request, USER_MESSAGE); }

// Unified content handler - extracts type from path parameter
void handleContent(AsyncWebServerRequest *request)
{
    // Extract content type from path (e.g., /api/content/joke -> "joke")
    String path = request->url();
    int lastSlashIndex = path.lastIndexOf('/');
    if (lastSlashIndex == -1)
    {
        request->send(400, "application/json", "{\"error\":\"Invalid content type path\"}");
        return;
    }

    String contentType = path.substring(lastSlashIndex + 1);
    contentType.trim();
    contentType.toLowerCase();

    // Route to appropriate handler based on content type
    if (contentType == "riddle")
    {
        handleRiddle(request);
    }
    else if (contentType == "joke")
    {
        handleJoke(request);
    }
    else if (contentType == "quote")
    {
        handleQuote(request);
    }
    else if (contentType == "quiz")
    {
        handleQuiz(request);
    }
    else if (contentType == "news")
    {
        handleNews(request);
    }
    else if (contentType == "poke")
    {
        handlePoke(request);
    }
    else if (contentType == "user-message")
    {
        handleUserMessage(request);
    }
    else
    {
        request->send(400, "application/json", "{\"error\":\"Unknown content type: " + contentType + "\"}");
    }
}

void handlePrintLocal(AsyncWebServerRequest *request)
{
    if (isRateLimited())
    {
        sendRateLimitResponse(request);
        return;
    }

    if (const char *reason = printerBlockReason())
    {
        sendErrorResponse(request, 503, reason);
        return;
    }

    // Get and validate JSON body
    extern String getRequestBody(AsyncWebServerRequest * request);
    String body = getRequestBody(request);
    if (body.length() == 0)
    {
        sendValidationError(request, ValidationResult(false, "No JSON body provided"));
        return;
    }

    // Parse JSON (ArduinoJson v7 manages memory automatically)
    JsonDocument doc;
    DeserializationError error = deserializeJson(doc, body);
    if (error)
    {
        sendValidationError(request, ValidationResult(false, "Invalid JSON format: " + String(error.c_str())));
        return;
    }

    // Validate required message field
    if (!doc["message"].is<JsonVariant>())
    {
        sendValidationError(request, ValidationResult(false, "Missing required field 'message' in JSON"));
        return;
    }

    String message = doc["message"].as<String>();
    if (!copiedWhole(doc["message"], message))
    {
        LOG_ERROR("WEB", "Out of memory copying the message of a %u byte request (largest block %u)",
                  body.length(), ESP.getMaxAllocHeap());
        sendErrorResponse(request, 500, "Out of memory: not printed");
        return;
    }

    // Validate message content
    ValidationResult messageValidation = validateMessage(message);
    if (!messageValidation.isValid)
    {
        LOG_WARNING("WEB", "Message validation failed: %s", messageValidation.errorMessage.c_str());
        sendValidationError(request, messageValidation);
        return;
    }

    int trackingSlot;
    if (!beginTrackedPrint(request, doc, body, false, trackingSlot)) return;
    if (!enqueuePrint(message, PrintSource::WEB, trackingSlot))
    {
        finishTrackedPrint(trackingSlot, PrintHistory::Unknown);
        sendErrorResponse(request, 503, "Local printing unavailable. Check printer status");
        return;
    }
    request->send(200);
}

String generateMemoContent(int memoId)
{
    if (memoId < 1 || memoId > MEMO_COUNT)
    {
        LOG_ERROR("CONTENT", "Invalid memo ID: %d", memoId);
        return "";
    }

    // Get memo content from centralized config system
    const RuntimeConfig &config = getRuntimeConfig();
    String memoContent = config.memos[memoId - 1];
    if (memoContent.length() != config.memos[memoId - 1].length())
    {
        LOG_ERROR("CONTENT", "Out of memory copying a %u byte memo (largest block %u)",
                  config.memos[memoId - 1].length(), ESP.getMaxAllocHeap());
        return "";
    }

    if (memoContent.isEmpty())
    {
        LOG_ERROR("CONTENT", "Memo %d is empty", memoId);
        return "";
    }

    // Return raw template - placeholders will be expanded at print time
    return memoContent;
}
