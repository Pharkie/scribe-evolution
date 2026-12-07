// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef WEB_SERVER_H
#define WEB_SERVER_H

#include <ESPAsyncWebServer.h>
#include <LittleFS.h>
#include <ArduinoJson.h>
#include <freertos/FreeRTOS.h>
#include <freertos/semphr.h>

extern AsyncEventSource sseEvents;

// Registers the AP (captive portal) or STA routes, by the current WiFi mode
void setupWebServerRoutes(int maxChars);

// The POST body handleChunkedUpload stored, or "" if none. Frees it: call once.
String getRequestBody(AsyncWebServerRequest *request);

/**
 * @brief Setup AP mode routes (captive portal)
 */
void setupAPModeRoutes();

/**
 * @brief Setup STA mode routes (full web interface)
 */
void setupSTAModeRoutes();

/**
 * @brief Setup API endpoints for STA mode
 */
void setupAPIRoutes();

/**
 * @brief Setup static assets (favicons, etc.)
 */
void setupStaticAssets();

/**
 * @brief Get JSON data for discovered printers (includes self via MQTT)
 * @return JSON string containing discovered printers
 */
String getDiscoveredPrintersJson();

/**
 * @brief Handle captive portal redirects in AP mode
 */
void handleCaptivePortal(AsyncWebServerRequest *request);

// Body callback for every /api POST: collects the body into _tempObject,
// up to maxJsonPayloadSize (larger bodies are dropped; guardedHandler answers 413)
void handleChunkedUpload(AsyncWebServerRequest *request, uint8_t *data, size_t len, size_t index, size_t total);

/**
 * @brief /api/content/{type} with rate limit and prompt length cap
 */
void handleContentGuarded(AsyncWebServerRequest *request);

// GET /api/jobs/{id}: a web job's state and result (src/core/worker.h)
void handleJobGet(AsyncWebServerRequest *request);

/**
 * @brief /api/wifi-scan, refusing scans closer together than wifiScanMinIntervalMs
 */
void handleWiFiScanThrottled(AsyncWebServerRequest *request);

// Pushes the discovered-printer list to /mqtt-printers SSE clients
void sendPrinterUpdate();

#endif // WEB_SERVER_H
