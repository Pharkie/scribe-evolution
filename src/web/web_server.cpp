/**
 * @file web_server.cpp
 * @brief Core web server setup and routing for Scribe ESP32-C3 Thermal Printer
 * @author Adam Knowles
 * @date 2025
 * @copyright Copyright (c) 2025 Adam Knowles. All rights reserved.
 * @license Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International
 *
 * This file is part of the Scribe ESP32-C3 Thermal Printer project.
 *
 * This work is licensed under the Creative Commons Attribution-NonCommercial-ShareAlike 4.0
 * International License. To view a copy of this license, visit
 * http://creativecommons.org/licenses/by-nc-sa/4.0/ or send a letter to
 * Creative Commons, PO Box 1866, Mountain View, CA 94042, USA.
 *
 * Commercial use is prohibited without explicit written permission from the author.
 * For commercial licensing inquiries, please contact Adam Knowles.
 *
 */

#include "web_server.h"
#include "web_handlers.h"
#include "api_handlers.h"
#include "api_system_handlers.h"
#include "api_config_handlers.h"
#include "api_memo_handlers.h"
#if ENABLE_LEDS
#include "api_led_handlers.h"
#endif
#include "validation.h"
#include "request_guard.h"
#include <utils/json_helpers.h>
#include <content/content_handlers.h>
#include <config/config.h>
#include <core/logging.h>
#include <core/network.h>
#include <core/printer_discovery.h>
#include <vector>
#include <ESPAsyncWebServer.h>
#include <LittleFS.h>

// Global variables
extern AsyncWebServer server;

// SSE event source for real-time updates
AsyncEventSource sseEvents("/mqtt-printers");

// Global message storage for printing
Message currentMessage = {"", "", false};

// Mutex to protect concurrent access to currentMessage between cores
SemaphoreHandle_t currentMessageMutex = nullptr;

// ========================================
// CAPTIVE PORTAL HANDLER FOR AP MODE
// ========================================

// Absolute URL, so the setup page always loads from the AP's own address:
// that is the only Host the /api guard accepts in AP mode
static String setupPageUrl()
{
    return String("http://") + WiFi.softAPIP().toString() + "/setup.html";
}

void handleCaptivePortal(AsyncWebServerRequest *request)
{
    // In AP mode, anything reaching onNotFound should redirect to setup
    request->redirect(setupPageUrl());
}

// Helper functions for POST body handling using request's built-in storage
void storeRequestBody(AsyncWebServerRequest *request, const String &body)
{
    // Use the request's built-in _tempObject to store the body
    // This automatically cleans up when the request is destroyed
    request->_tempObject = new String(body);
}

String getRequestBody(AsyncWebServerRequest *request)
{
    if (request->_tempObject)
    {
        String *bodyPtr = static_cast<String *>(request->_tempObject);
        String body = *bodyPtr;
        delete bodyPtr; // Clean up the allocated memory
        request->_tempObject = nullptr;
        return body;
    }
    return "";
}

// Helper function for chunked upload handling (DRY principle)
// Bodies over maxJsonPayloadSize are not stored; guardedHandler answers 413.
void handleChunkedUpload(AsyncWebServerRequest *request, uint8_t *data, size_t len, size_t index, size_t total)
{
    if (total > (size_t)maxJsonPayloadSize)
    {
        return;
    }

    String *bodyPtr = static_cast<String *>(request->_tempObject);
    if (index == 0)
    {
        // First chunk - create new string
        if (bodyPtr)
            delete bodyPtr;
        bodyPtr = new String();
        request->_tempObject = bodyPtr;
        bodyPtr->reserve(total); // Reserve space for entire body (bounded above)
        // If the client drops before the handler runs, the library would
        // free() this String and leak its buffer: delete it here instead.
        // Runs before the request is destroyed; a no-op once already freed.
        request->onDisconnect([request]()
                              { releaseRequestBody(request); });
    }

    if (!bodyPtr)
    {
        return;
    }

    // Append this chunk
    bodyPtr->concat(reinterpret_cast<const char *>(data), len);
}

static void setupStaticFileServing(bool isAP)
{
    if (isAP)
    {
        // AP mode - serve files for captive portal, only on the AP's own
        // address; other host names fall through to the setup redirect
        server.serveStatic("/", LittleFS, "/")
            .setDefaultFile("setup.html")
            .setCacheControl("no-cache")
            .setFilter(isAllowedHost);
    }
    else
    {
        // STA mode - static files only for requests addressed to this device
        // (a DNS-rebinding page gets 404 instead of the UI). no-store: file
        // names carry no version and the library's ETag is only the file
        // size, so any caching can keep an old page after an uploadfs.
        server.serveStatic("/", LittleFS, "/")
            .setDefaultFile("index.html")
            .setCacheControl("no-store")
            .setFilter(isAllowedHost);
    }
}

void setupWebServerRoutes(int maxChars)
{
    setMaxCharacters(maxChars);
    bool isAP = isAPMode();

    LOG_NOTICE("WEB", "Setting up %s mode routes", isAP ? "AP (captive portal)" : "STA (full web interface)");

    if (isAP)
    {
        setupAPModeRoutes();
    }
    else
    {
        setupSTAModeRoutes();
    }
}

void setupAPModeRoutes()
{
    // Setup page - main captive portal entry point
    // (other host names fall through to the absolute redirect in onNotFound)
    server.on("/setup.html", HTTP_GET, [](AsyncWebServerRequest *request)
              { request->send(LittleFS, "/setup.html", "text/html"); })
        .setFilter(isAllowedHost);

    // Setup API endpoints
    server.on("/api/setup", HTTP_GET, [](AsyncWebServerRequest *request)
              { guardedHandler(request, handleSetupGet); });
    server.on("/api/setup", HTTP_POST, [](AsyncWebServerRequest *request)
              { guardedHandler(request, handleSetupPost); }, NULL, handleChunkedUpload);
    server.on("/api/wifi-scan", HTTP_GET, [](AsyncWebServerRequest *request)
              { guardedHandler(request, handleWiFiScanThrottled); });
    server.on("/api/test-wifi", HTTP_POST, [](AsyncWebServerRequest *request)
              { guardedHandler(request, handleTestWiFi); }, NULL, handleChunkedUpload);

    // Captive portal detection - redirect to setup
    const char *captiveUrls[] = {"/hotspot-detect.html", "/generate_204", "/connectivity-check.html", "/ncsi.txt"};
    for (const char *url : captiveUrls)
    {
        server.on(url, HTTP_GET, [](AsyncWebServerRequest *request)
                  { request->redirect(setupPageUrl()); });
    }

    // Block diagnostics and settings pages in AP mode. The library treats a
    // path as a regex only when it starts with ^ and ends with $.
    server.on("^\\/diagnostics(?:\\/.*)?$", HTTP_GET, [](AsyncWebServerRequest *request)
              { request->redirect(setupPageUrl()); });
    server.on("^\\/settings(?:\\/.*)?$", HTTP_GET, [](AsyncWebServerRequest *request)
              { request->redirect(setupPageUrl()); });

    // Static files with captive portal defaults
    setupStaticFileServing(true);

    // Catch-all redirects to setup
    server.onNotFound(handleCaptivePortal);
}

void setupSTAModeRoutes()
{
    // SSE for real-time updates
    sseEvents.onConnect([](AsyncEventSourceClient *client)
                        {
        String printerData = getDiscoveredPrintersJson();
        client->send(printerData.c_str(), "printer-update", millis()); });
    // Client cap, then Host and origin checks (EventSource cannot send the
    // custom header). The cap is enforced here, before the client object
    // exists: closing a client from onConnect frees it while the library's
    // constructor is still using it. A refused request falls through to 404.
    sseEvents.setFilter([](AsyncWebServerRequest *request)
                        { return sseEvents.count() < (size_t)maxSseClients &&
                                 passiveRequestFilter(request); });
    server.addHandler(&sseEvents);

    // Connectivity check endpoints (return success, not redirects)
    server.on("/generate_204", HTTP_GET, [](AsyncWebServerRequest *request)
              { request->send(204); });
    server.on("/hotspot-detect.html", HTTP_GET, [](AsyncWebServerRequest *request)
              { request->send(200, "text/html", "<html><body>OK</body></html>"); });
    server.on("/connectivity-check.html", HTTP_GET, [](AsyncWebServerRequest *request)
              { request->send(200, "text/html", "<html><body>OK</body></html>"); });
    server.on("/ncsi.txt", HTTP_GET, [](AsyncWebServerRequest *request)
              { request->send(200, "text/plain", "Microsoft NCSI"); });

    setupAPIRoutes();
    setupStaticAssets();

    // 404 handler
    server.onNotFound(handleNotFound);
}

void setupAPIRoutes()
{
    // Every /api route goes through guardedHandler (see request_guard.h)

    // Print endpoint
    server.on("/api/print-local", HTTP_POST, [](AsyncWebServerRequest *request) {
        guardedHandler(request, handlePrintLocal);
    }, NULL, handleChunkedUpload);
    server.on("/api/print-ap-details", HTTP_POST, [](AsyncWebServerRequest *request) {
        guardedHandler(request, handlePrintAPDetails);
    }, NULL, handleChunkedUpload);

    // Content generation - POST because it calls external APIs and can spend AI credit.
    // Parameters stay in the query string (target, message, prompt).
    server.on("^\\/api\\/content\\/(riddle|joke|quote|quiz|news|poke|unbidden-ink|user-message)$", HTTP_POST, [](AsyncWebServerRequest *request) {
        guardedHandler(request, handleContentGuarded);
    });

    // Memo endpoints (regex for path parameters)
    server.on("^\\/api\\/memo\\/([1-4])$", HTTP_GET, [](AsyncWebServerRequest *request) {
        guardedHandler(request, handleMemoGet);
    });
    server.on("/api/memos", HTTP_GET, [](AsyncWebServerRequest *request) {
        guardedHandler(request, handleMemosGet);
    });
    server.on("/api/memos", HTTP_POST, [](AsyncWebServerRequest *request) {
        guardedHandler(request, handleMemosPost);
    }, NULL, handleChunkedUpload);

    // System endpoints
    server.on("/api/diagnostics", HTTP_GET, [](AsyncWebServerRequest *request) {
        guardedHandler(request, handleDiagnostics);
    });
    server.on("/api/config", HTTP_GET, [](AsyncWebServerRequest *request) {
        guardedHandler(request, handleConfigGet);
    });
    server.on("/api/config", HTTP_POST, [](AsyncWebServerRequest *request) {
        guardedHandler(request, handleConfigPost);
    }, NULL, handleChunkedUpload);
    server.on("/api/wifi-scan", HTTP_GET, [](AsyncWebServerRequest *request) {
        guardedHandler(request, handleWiFiScanThrottled);
    });

    // MQTT endpoints
    server.on("/api/print-mqtt", HTTP_POST, [](AsyncWebServerRequest *request) {
        guardedHandler(request, handlePrintMQTT);
    }, NULL, handleChunkedUpload);
    server.on("/api/test-mqtt", HTTP_POST, [](AsyncWebServerRequest *request) {
        guardedHandler(request, handleTestMQTT);
    }, NULL, handleChunkedUpload);

    // ChatGPT test endpoint
    server.on("/api/test-chatgpt", HTTP_POST, [](AsyncWebServerRequest *request) {
        guardedHandler(request, handleTestChatGPT);
    }, NULL, handleChunkedUpload);


#if ENABLE_LEDS
    server.on("/api/leds/test", HTTP_POST, [](AsyncWebServerRequest *request) {
        guardedHandler(request, handleLedEffect);
    }, NULL, handleChunkedUpload);
    server.on("/api/leds/off", HTTP_POST, [](AsyncWebServerRequest *request) {
        guardedHandler(request, handleLedOff);
    }, NULL, handleChunkedUpload);
#endif
}

// Content generation with the checks the content handler leaves out:
// rate limit (it calls external APIs) and the prompt length cap
void handleContentGuarded(AsyncWebServerRequest *request)
{
    if (isRateLimited())
    {
        sendRateLimitResponse(request);
        return;
    }
    if (request->hasParam("prompt") &&
        request->getParam("prompt")->value().length() > (size_t)maxPromptCharacters)
    {
        sendErrorResponse(request, 400, String("prompt exceeds maximum length of ") + String(maxPromptCharacters) + " characters");
        return;
    }
    handleContent(request);
}

// WiFi scans block the web server task for ~2s, so space them out
void handleWiFiScanThrottled(AsyncWebServerRequest *request)
{
    static unsigned long lastScanTime = 0;
    static bool scannedOnce = false;
    unsigned long now = millis();
    if (scannedOnce && (now - lastScanTime) < wifiScanMinIntervalMs)
    {
        sendErrorResponse(request, 429, "WiFi scan already run recently - try again in a few seconds");
        return;
    }
    scannedOnce = true;
    lastScanTime = now;
    handleWiFiScan(request);
}

void setupStaticAssets()
{
    // Font: explicitly disable gzip fallback (no .woff2.gz present / immutable)
    server.serveStatic("/fonts/outfit-variable.woff2", LittleFS, "/fonts/outfit-variable.woff2")
        .setCacheControl("max-age=31536000");

    // All other static files (including favicons with better 1-year caching)
    setupStaticFileServing(false);
}

// Simple, robust real-time updates via smart polling
static String lastPrinterListHash = "";

// Helper function to get printer JSON data for SSE
String getDiscoveredPrintersJson()
{
    JsonDocument doc;
    JsonArray printersArray = doc["discoveredPrinters"].to<JsonArray>();

    std::vector<DiscoveredPrinter> discovered = getDiscoveredPrinters();
    for (const auto &printer : discovered)
    {
        if (printer.status == "online")
        {
            JsonObject printerObj = printersArray.add<JsonObject>();
            printerObj["printerId"] = printer.printerId;
            printerObj["name"] = printer.name;
            printerObj["firmwareVersion"] = printer.firmwareVersion;
            printerObj["chipModel"] = printer.chipModel;
            printerObj["mdns"] = printer.mdns;
            printerObj["ipAddress"] = printer.ipAddress;
            printerObj["status"] = printer.status;
            printerObj["lastPowerOn"] = printer.lastPowerOn;
            printerObj["timezone"] = printer.timezone;
        }
    }

    doc["count"] = printersArray.size();
    doc["ourPrinterId"] = getPrinterId();

    String response;
    serializeJson(doc, response);
    return response;
}

// Removed handlePrinterUpdates (unused)

// ========================================
// SSE (Server-Sent Events) Functions
// ========================================

void sendPrinterUpdate()
{
    if (sseEvents.count() > 0) // Only send if there are connected clients
    {
        String printerData = getDiscoveredPrintersJson();
        sseEvents.send(printerData.c_str(), "printer-update", millis());
        LOG_VERBOSE("WEB", "Sent SSE printer update to %d clients", sseEvents.count());
    }
}

void sendSystemStatus(const String &status, const String &message)
{
    if (sseEvents.count() > 0)
    {
        JsonDocument doc;
        doc["status"] = status;
        doc["message"] = message;
        doc["timestamp"] = millis();

        String statusData;
        serializeJson(doc, statusData);
        sseEvents.send(statusData.c_str(), "system-status", millis());
        LOG_VERBOSE("WEB", "Sent SSE system status: %s", status.c_str());
    }
}
