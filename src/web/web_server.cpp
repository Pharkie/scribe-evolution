// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "api_access_handlers.h"
#include "http_access.h"
#include <web/print_tracking.h>
#include "web_server.h"
#include <hardware/hardware_buttons.h>
#include "web_handlers.h"
#include "api_handlers.h"
#include "api_system_handlers.h"
#include "api_config_handlers.h"
#include "api_memo_handlers.h"
#include "api_led_handlers.h"
#include "validation.h"
#include "request_guard.h"
#include <utils/json_helpers.h>
#include <content/content_handlers.h>
#include <config/config.h>
#include <core/logging.h>
#include <core/network.h>
#include <core/printer_discovery.h>
#include <core/worker.h>
#include <vector>
#include <ESPAsyncWebServer.h>
#include <LittleFS.h>

// Global variables
extern AsyncWebServer server;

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

String getRequestBody(AsyncWebServerRequest *request)
{
    if (request->_tempObject)
    {
        String *bodyPtr = static_cast<String *>(request->_tempObject);
        String body = *bodyPtr;
        // A chunk or this copy that found no memory would leave text out. The
        // handlers refuse an empty body.
        if (body.length() != request->contentLength())
        {
            LOG_ERROR("WEB", "Out of memory holding a %u byte request (largest block %u)",
                      (unsigned)request->contentLength(), ESP.getMaxAllocHeap());
            body = "";
        }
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

// Images that are never gzipped. The library counts how many of the last
// eight files it served were .gz and, on a mostly-gz site, tries "<file>.gz"
// first. For these files that open fails and the Arduino core logs it as
// "E ... favicon.ico.gz does not exist". A handler of its own never sees a
// .gz, so it opens the real file at once. A page that is really missing
// still goes through the general handler below.
static void setupUncompressedFileServing(const char *cacheControl)
{
    static const char *const uncompressedFiles[] = {
        "/favicon.ico", "/favicon-96x96.png", "/apple-touch-icon.png",
        "/web-app-manifest-192x192.png", "/web-app-manifest-512x512.png"};
    for (const char *file : uncompressedFiles)
    {
        server.serveStatic(file, LittleFS, file)
            .setCacheControl(cacheControl)
            .setFilter(isAllowedHost);
    }
}

static void setupStaticFileServing(bool isAP)
{
    setupUncompressedFileServing(isAP ? "no-cache" : "no-store");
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

static void handleButtonEvents(AsyncWebServerRequest *request)
{
    static const uint32_t bootNonce = esp_random();
    ButtonEventHistory snapshot;
    readButtonEvents(snapshot);
    JsonDocument doc;
    doc["printerId"] = getPrinterId();
    doc["bootId"] = String(bootNonce, HEX);
    doc["sequence"] = snapshot.sequence;
    doc["uptimeMs"] = millis();
    JsonArray events = doc["events"].to<JsonArray>();
    for (int i = 0; i < snapshot.count; ++i) {
        const ButtonEvent &event = snapshot.events[(snapshot.next + 16 - snapshot.count + i) % 16];
        JsonObject item = events.add<JsonObject>();
        item["sequence"] = event.sequence;
        item["button"] = event.button;
        item["press"] = event.longPress ? "long" : "short";
        item["uptimeMs"] = event.uptimeMs;
    }
    String response;
    serializeJson(doc, response);
    request->send(200, "application/json", response);
}

void setupAPIRoutes()
{
    server.on("/api/capabilities", HTTP_GET, [](AsyncWebServerRequest *request) {
        guardedHandler(request, handleCapabilities);
    }, NULL, handleChunkedUpload);
    server.on("/api/events", HTTP_GET, [](AsyncWebServerRequest *request) {
        guardedHandler(request, handleButtonEvents);
    }, NULL, handleChunkedUpload);
    // Every /api route goes through guardedHandler (see request_guard.h)

    server.on("/api/print-status", HTTP_GET, [](AsyncWebServerRequest *request) {
        guardedHandler(request, handlePrintStatus);
    }, NULL, handleChunkedUpload);

    // Print endpoint
    server.on("/api/print-local", HTTP_POST, [](AsyncWebServerRequest *request) {
        guardedHandler(request, handlePrintLocal);
    }, NULL, handleChunkedUpload);
    server.on("/api/printer/queue", HTTP_GET, [](AsyncWebServerRequest *request) {
        guardedHandler(request, handlePrintQueue);
    });
    server.on("/api/printer/check", HTTP_POST, [](AsyncWebServerRequest *request) {
        guardedHandler(request, handlePrinterCheck);
    }, NULL, handleChunkedUpload);
    server.on("/api/printer/power-cycle", HTTP_POST, [](AsyncWebServerRequest *request) {
        guardedHandler(request, handlePrinterPowerCycle);
    }, NULL, handleChunkedUpload);
    server.on("/api/print-ap-details", HTTP_POST, [](AsyncWebServerRequest *request) {
        guardedHandler(request, handlePrintAPDetails);
    }, NULL, handleChunkedUpload);

    // Content generation - POST because it can call external APIs.
    // Parameters stay in the query string (target, message).
    server.on("^\\/api\\/content\\/(riddle|joke|quote|quiz|news|poke|user-message)$", HTTP_POST, [](AsyncWebServerRequest *request) {
        guardedHandler(request, handleContentGuarded);
    });
    // A content job's state, polled by the page after the 202
    server.on("^\\/api\\/jobs\\/([0-9]{1,10})$", HTTP_GET, [](AsyncWebServerRequest *request) {
        guardedHandler(request, handleJobGet);
    });

    // This printer's paper state, polled by the home page every paperPollIntervalMs
    server.on("/api/printer", HTTP_GET, [](AsyncWebServerRequest *request) {
        guardedHandler(request, handlePrinterGet);
    });

    // The discovered printers, polled by the home page every printerPollIntervalMs
    server.on("/api/printers", HTTP_GET, [](AsyncWebServerRequest *request) {
        guardedHandler(request, handlePrintersGet);
    });
    // The longer path first: a route also takes the paths under it
    server.on("/api/sent-slips/seen", HTTP_POST, [](AsyncWebServerRequest *request) {
        guardedHandler(request, handleSentSlipsSeen);
    }, NULL, handleChunkedUpload);
    server.on("/api/sent-slips", HTTP_GET, [](AsyncWebServerRequest *request) {
        guardedHandler(request, handleSentSlips);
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

    // Access keys. The library also matches "<path>/...", so these come first
    server.on("/api/access/create", HTTP_POST, [](AsyncWebServerRequest *request) {
        guardedHandler(request, handleAccessCreate);
    }, NULL, handleChunkedUpload);
    server.on("/api/access/grants", HTTP_POST, [](AsyncWebServerRequest *request) {
        guardedHandler(request, handleAccessGrants);
    }, NULL, handleChunkedUpload);
    server.on("/api/access/revoke", HTTP_POST, [](AsyncWebServerRequest *request) {
        guardedHandler(request, handleAccessRevoke);
    }, NULL, handleChunkedUpload);
    server.on("/api/access", HTTP_GET, [](AsyncWebServerRequest *request) {
        guardedHandler(request, handleAccessGet);
    });

    // MQTT endpoints
    server.on("/api/print-mqtt", HTTP_POST, [](AsyncWebServerRequest *request) {
        guardedHandler(request, handlePrintMQTT);
    }, NULL, handleChunkedUpload);
    server.on("/api/test-mqtt", HTTP_POST, [](AsyncWebServerRequest *request) {
        guardedHandler(request, handleTestMQTT);
    }, NULL, handleChunkedUpload);

    server.on("/api/leds/test", HTTP_POST, [](AsyncWebServerRequest *request) {
        guardedHandler(request, handleLedEffect);
    }, NULL, handleChunkedUpload);
    server.on("/api/leds/off", HTTP_POST, [](AsyncWebServerRequest *request) {
        guardedHandler(request, handleLedOff);
    }, NULL, handleChunkedUpload);
    server.on("/api/leds/power-cycle", HTTP_POST, [](AsyncWebServerRequest *request) {
        guardedHandler(request, handleLedPowerCycle);
    }, NULL, handleChunkedUpload);
}

// Rate-limit content generation before it can call external APIs.
void handleContentGuarded(AsyncWebServerRequest *request)
{
    if (isRateLimited())
    {
        sendRateLimitResponse(request);
        return;
    }
    handleContent(request);
}

// GET /api/jobs/{id}: 200 {"state":"pending"}, {"state":"done","header","body"}
// or {"state":"failed","error"}; 404 when unknown or expired
void handleJobGet(AsyncWebServerRequest *request)
{
    uint32_t id = (uint32_t)strtoul(request->pathArg(0).c_str(), nullptr, 10);
    WebJobView job;
    if (!getWebJob(id, currentCaller().tag, job))
    {
        sendErrorResponse(request, 404, "Job not found or expired");
        return;
    }
    JsonDocument doc;
    bool whole = true;
    switch (job.state)
    {
    case WebJobState::PENDING:
        doc["state"] = "pending";
        break;
    case WebJobState::DONE:
        doc["state"] = "done";
        doc["header"] = job.header;
        doc["body"] = job.body;
        break;
    case WebJobState::FAILED:
        doc["state"] = "failed";
        doc["error"] = job.error;
        break;
    case WebJobState::OUT_OF_MEMORY:
        whole = false;
        break;
    }
    String response;
    if (!whole || !serializeWhole(doc, response))
    {
        LOG_ERROR("WEB", "Out of memory answering for job %u (%u byte body, largest block %u)",
                  (unsigned)id, job.body.length(), ESP.getMaxAllocHeap());
        sendErrorResponse(request, 500, "Out of memory reading the result");
        return;
    }
    request->send(200, "application/json", response);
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
    server.rewrite("/settings/automations", "/settings/automations.html");

    // Font: explicitly disable gzip fallback (no .woff2.gz present / immutable)
    server.serveStatic("/fonts/nunito-variable.woff2", LittleFS, "/fonts/nunito-variable.woff2")
        .setCacheControl("max-age=31536000");

    // Only generated, content-addressed scripts and styles live here.
    // HTML stays fresh so a filesystem update selects the new URLs.
    server.serveStatic("/assets/", LittleFS, "/assets/")
        .setCacheControl("public, max-age=31536000, immutable")
        .setFilter(isAllowedHost);

    // Keep unversioned files out of the browser cache.
    setupStaticFileServing(false);
}

// The discovered printers as JSON, for GET /api/printers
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
            printerObj["status"] = printer.status;
            if (currentCaller().seesAll())
            {
                printerObj["firmwareVersion"] = printer.firmwareVersion;
                printerObj["chipModel"] = printer.chipModel;
                printerObj["mdns"] = printer.mdns;
                printerObj["ipAddress"] = printer.ipAddress;
                printerObj["lastPowerOn"] = printer.lastPowerOn;
                printerObj["timezone"] = printer.timezone;
            }
            // "in", "out", "error" or "unknown" ("lidOpen" from older firmware); null from a printer too old to send it
            if (printer.printerFault.length()) printerObj["printerFault"] = printer.printerFault;
            if (printer.paper.length() > 0)
            {
                printerObj["paper"] = printer.paper;
            }
            else
            {
                printerObj["paper"] = nullptr;
            }
        }
    }

    doc["count"] = printersArray.size();
    doc["ourPrinterId"] = getPrinterId();

    String response;
    serializeJson(doc, response);
    return response;
}

// GET /api/printers: {"discoveredPrinters": [...online printers], "count", "ourPrinterId"}
void handlePrintersGet(AsyncWebServerRequest *request)
{
    request->send(200, "application/json", getDiscoveredPrintersJson());
}
