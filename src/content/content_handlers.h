// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef CONTENT_HANDLERS_H
#define CONTENT_HANDLERS_H

#include <Arduino.h>
#include <ESPAsyncWebServer.h>
#include <core/shared_types.h>
#include <web/api_memo_handlers.h>  // For MEMO_COUNT definition

// External variable reference
extern Message currentMessage;

/**
 * @brief Handle riddle content generation request
 */
void handleRiddle(AsyncWebServerRequest* request);

/**
 * @brief Handle joke content generation request
 */
void handleJoke(AsyncWebServerRequest* request);

/**
 * @brief Handle quote content generation request
 */
void handleQuote(AsyncWebServerRequest* request);

/**
 * @brief Handle quiz content generation request
 */
void handleQuiz(AsyncWebServerRequest* request);

/**
 * @brief Handle poke content generation request
 */
void handlePoke(AsyncWebServerRequest* request);

/**
 * @brief Handle news content generation request
 */
void handleNews(AsyncWebServerRequest* request);

/**
 * @brief Handle Unbidden Ink content generation request
 */
void handleUnbiddenInk(AsyncWebServerRequest* request);

/**
 * @brief Generate and queue Unbidden Ink content for internal calls (no request)
 * @return true if content was generated and queued successfully
 */
bool generateAndQueueUnbiddenInk();

/**
 * @brief Generate memo content without queuing
 * @param memoId The memo ID (1-4) to generate content for
 * @return The expanded memo content or empty string if failed
 */
String generateMemoContent(int memoId);

/**
 * @brief Handle user message content generation (adds MESSAGE prefix)
 */
void handleUserMessage(AsyncWebServerRequest* request);

/**
 * @brief Unified content generation handler (handles all content types via path parameter)
 * @details Replaces individual handlers: riddle, joke, quote, quiz, news, poke, unbidden-ink, user-message
 * Route: /api/content/:type where type = riddle|joke|quote|quiz|news|poke|unbidden-ink|user-message
 */
void handleContent(AsyncWebServerRequest* request);

/**
 * @brief Handle local content printing (generic handler for any pre-formatted content)
 * @details Endpoint for printing content locally only. For MQTT operations, use /api/print-mqtt.
 *          Content should already have action headers (MESSAGE, JOKE, etc.)
 */
void handlePrintLocal(AsyncWebServerRequest* request);

#endif // CONTENT_HANDLERS_H
