// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "api_access_handlers.h"
#include "http_access.h"
#include <web/print_tracking.h>
#include "api_system_handlers.h"
#include <core/worker.h>
#include "api_handlers.h"
#include "validation.h"
#include "web_server.h"
#include <config/config.h>
#include <core/config_loader.h>
#include <core/config_utils.h>
#include <core/logging.h>
#include <core/network.h>
#include <core/mqtt_handler.h>
#include <core/print_receipts.h>
#include <core/printer_discovery.h>
#include <utils/json_helpers.h>
#include <memory>
#include <new>
#include <ArduinoJson.h>
#include <LittleFS.h>
#include <WiFi.h>
#include <esp_task_wdt.h>
#include <esp_ota_ops.h>
#include <freertos/FreeRTOS.h>
#include <freertos/semphr.h>
#include <core/shared_types.h>
#include <utils/time_utils.h>
#include <core/print_queue.h>
#ifndef RELEASE_BUILD
#include <leds/LedOutput.h>
#endif
#include <hardware/printer.h>
#include <core/system_health.h>
#include <freertos/task.h>

// The printer state as the API shows it: "paper" ("in", "out", "error",
// "unknown") and "paperOutSinceMs" (millis() when it stopped being ready,
// null unless it holds prints)
static void addPaperState(JsonDocument &doc)
{
    doc["paused"] = printQueuePaused();
    doc["printerFault"] = printerFaultName();
    doc["checking"] = paperCheckRunning();
    const uint32_t checked = paperCheckedAtMs();
    if (checked) doc["paperCheckedAtMs"] = checked;
    else doc["paperCheckedAtMs"] = nullptr;
    doc["paperCheck"] = paperCheckAvailable() && HttpAccess::selected != HttpAccess::Mode::ReadOnly &&
                        currentCaller().may(HttpAccess::PaperCheck);
    const char *reason = printerBlockReason();
    doc["leftOff"] = reason != nullptr;
    doc["printBlockedReason"] = reason;
    PaperState state = printerManager.paperState();
    doc["paper"] = PrinterManager::paperStateName(state);
    if (paperStateHolds(state))
    {
        doc["paperOutSinceMs"] = printerManager.paperOutSinceMs();
    }
    else
    {
        doc["paperOutSinceMs"] = nullptr;
    }
}

static bool serializeWaitingSlips(String &response)
{
    WaitingSlip jobs[pairedQueueDepth];
    const int count = snapshotPrintQueue(jobs);
    if (count < 0) return false;
    JsonDocument doc;
    JsonArray list = doc["jobs"].to<JsonArray>();
    for (int i = 0; i < count; ++i) {
        JsonObject job = list.add<JsonObject>();
        job["source"] = jobs[i].source;
        job["text"] = jobs[i].text;
    }
    if (doc.overflowed()) return false;
    const size_t bytes = measureJson(doc);
    return response.reserve(bytes) && serializeJson(doc, response) == bytes &&
           response.length() == bytes;
}

void handlePrintQueue(AsyncWebServerRequest *request)
{
    String response;
    if (!serializeWaitingSlips(response))
        return sendErrorResponse(request, 503, "Queue snapshot unavailable");
    auto *reply = request->beginResponse(200, "application/json", response);
    reply->addHeader("Cache-Control", "no-store");
    request->send(reply);
}

void handlePrinterCheck(AsyncWebServerRequest *request)
{
    if (isRateLimitedInAnyMode()) return sendRateLimitResponse(request);
    if (!paperCheckAvailable()) return sendErrorResponse(request, 503, "Paper check unavailable");
    if (!requestPaperCheck()) return sendErrorResponse(request, 409, "Printer busy");
    request->send(200);
}

void handlePrinterGet(AsyncWebServerRequest *request)
{
    JsonDocument doc;
    addPaperState(doc);
    doc["waiting"] = printQueueWaiting();
#ifndef RELEASE_BUILD
    doc["stripSignal"] = liveStripSignal();
    doc["bootRainbows"] = bootRainbowsStarted();
    doc["recoveryRainbows"] = recoveryRainbowsStarted();
    const int reply = lastPrinterReply();
    if (reply >= 0) doc["lastStatusByte"] = reply;
    else doc["lastStatusByte"] = nullptr;
    doc["lastStatusRead"] = reply == -3 ? "none" : reply == PrinterSafety::noReply ?
                             "silent" : reply < 0 ? "rejected" : "byte";
#endif
    String response;
    serializeJson(doc, response);
    request->send(200, "application/json", response);
}

void handleCapabilities(AsyncWebServerRequest *request)
{
    const RuntimeConfig &config = getRuntimeConfig();
    const RequestCaller &caller = currentCaller();
    const bool trusted = HttpAccess::selected == HttpAccess::Mode::TrustedLan;
    JsonDocument doc;
    JsonObject device = doc["device"].to<JsonObject>();
    device["printerId"] = getPrinterId();
    device["printerName"] = getLocalPrinterName().c_str();
    device["firmwareVersion"] = getFirmwareVersion();
    device["maxCharacters"] = config.maxCharacters;
    device["printQueue"] = trusted && caller.may(HttpAccess::Queue);
    device["printTracking"] = true;
    device["paperCheck"] = paperCheckAvailable() && HttpAccess::selected != HttpAccess::Mode::ReadOnly &&
                        currentCaller().may(HttpAccess::PaperCheck);
    // A restricted build's name wins: it limits a key further
    device["httpAccess"] = trusted && caller.keyed ? "access-key" : HttpAccess::name(HttpAccess::selected);
    device["settingsRevisionChecks"] = trusted && (caller.may(HttpAccess::Settings) || caller.may(HttpAccess::Buttons));
    device["memoRevisionChecks"] = trusted && caller.may(HttpAccess::Memos);
    if (caller.keyed)
    {
        JsonArray grants = device["keyGrants"].to<JsonArray>();
        for (const HttpAccess::GrantName &grant : HttpAccess::grantNames)
        {
            if (caller.may(static_cast<HttpAccess::Grant>(grant.bit))) grants.add(grant.name);
        }
    }
    JsonObject mqtt = doc["mqtt"].to<JsonObject>();
    mqtt["enabled"] = config.mqttEnabled;
    mqtt["connected"] = config.mqttEnabled && MQTTManager::instance().isConnected();
    String response;
    serializeJson(doc, response);
    request->send(200, "application/json", response);
}

void handleDiagnostics(AsyncWebServerRequest *request)
{
    // Get flash storage information
    size_t totalBytes = 0;
    size_t usedBytes = 0;
    totalBytes = LittleFS.totalBytes();
    usedBytes = LittleFS.usedBytes();

    JsonDocument doc;

    JsonObject microcontroller = doc["microcontroller"].to<JsonObject>();

    // Hardware information
    doc["firmwareVersion"] = getFirmwareVersion();
    addPaperState(doc);

    microcontroller["chipModel"] = ESP.getChipModel();
    microcontroller["chipRevision"] = ESP.getChipRevision();
    microcontroller["cpuFrequencyMhz"] = ESP.getCpuFreqMHz();
    microcontroller["sdkVersion"] = ESP.getSdkVersion();

    // Why this boot happened, and what the last boot said when it restarted
    microcontroller["resetReason"] = getResetReasonName();
    microcontroller["restartCulprit"] = getRestartCulprit();
    microcontroller["safeMode"] = isSafeMode();
    microcontroller["unscopedConfigReads"] = getUnscopedConfigReads();
    microcontroller["printQueueWaiting"] = printQueueWaiting();

    // The worker's content stock: each type's age in ms, null when empty
    JsonObject contentStock = microcontroller["contentStockAgeMs"].to<JsonObject>();
    for (int i = 0; i < contentStockTypes; i++)
    {
        ContentActionType action;
        uint32_t ageMs = 0;
        bool full = contentStockAge(i, action, ageMs);
        String name = actionTypeToString(action);
        name.toLowerCase();
        if (full)
        {
            contentStock[name] = ageMs;
        }
        else
        {
            contentStock[name] = nullptr;
        }
    }

    // Stack high-water marks: the least free stack, in bytes, each task has
    // ever had (a small number is a task close to overflowing)
    JsonObject stacks = microcontroller["stackHighWater"].to<JsonObject>();
    const char *taskNames[] = {"loopTask", "async_tcp", "printer", "worker", "LogWriter"};
    for (const char *name : taskNames)
    {
        TaskHandle_t task = xTaskGetHandle(name);
        if (task == nullptr)
        {
            stacks[name] = nullptr; // Not running (e.g. no printer task yet)
        }
        else
        {
            stacks[name] = (uint32_t)uxTaskGetStackHighWaterMark(task);
        }
    }

    // Internal temperature sensor; null when the reading is implausible
    float temp = temperatureRead();
    if (isfinite(temp) && temp > -100 && temp < 200)
    {
        microcontroller["temperature"] = temp;
    }
    else
    {
        microcontroller["temperature"] = nullptr;
        LOG_WARNING("WEB", "Temperature sensor read %.1f C, reported as null", temp);
    }

    // System status
    microcontroller["uptimeMs"] = millis();

    // Memory information
    JsonObject memory = microcontroller["memory"].to<JsonObject>();
    memory["freeHeap"] = ESP.getFreeHeap();
    memory["minFreeHeap"] = ESP.getMinFreeHeap();
    memory["totalHeap"] = ESP.getHeapSize();
    memory["usedHeap"] = ESP.getHeapSize() - ESP.getFreeHeap();

    // Heap fragmentation monitoring (critical for WiFiClientSecure SSL operations)
    size_t largestBlock = heap_caps_get_largest_free_block(MALLOC_CAP_8BIT);
    memory["largestFreeBlock"] = largestBlock;
    memory["heapFragmented"] = (largestBlock < 40960);  // Warn if <40KB (SSL threshold)

    // Fragmentation risk assessment
    if (largestBlock < 40960) {
        memory["fragmentationRisk"] = "critical";  // SSL operations may fail
    } else if (largestBlock < 51200) {
        memory["fragmentationRisk"] = "high";      // Close to SSL threshold
    } else if (largestBlock < 102400) {
        memory["fragmentationRisk"] = "medium";    // Moderate fragmentation
    } else {
        memory["fragmentationRisk"] = "low";       // Healthy heap
    }

    // Flash storage breakdown
    JsonObject flash = microcontroller["flash"].to<JsonObject>();

    uint32_t totalFlashSize = ESP.getFlashChipSize();
    flash["totalChipSize"] = totalFlashSize;

    // App partition (firmware)
    JsonObject appPartition = flash["appPartition"].to<JsonObject>();
    uint32_t appUsed = ESP.getSketchSize();

    // Get accurate partition size using ESP-IDF APIs
    const esp_partition_t *running_partition = esp_ota_get_running_partition();
    uint32_t appTotal = 0;
    if (running_partition)
    {
        appTotal = running_partition->size;
    }
    else
    {
        // Fallback to Arduino API if ESP-IDF fails
        appTotal = ESP.getSketchSize() + ESP.getFreeSketchSpace();
    }

    uint32_t appFree = appTotal - appUsed;

    appPartition["used"] = appUsed;
    appPartition["free"] = appFree;
    appPartition["total"] = appTotal;
    appPartition["percentOfTotalFlash"] = (appTotal * 100) / totalFlashSize;

    // File system (LittleFS)
    JsonObject filesystem = flash["filesystem"].to<JsonObject>();
    filesystem["used"] = usedBytes;
    filesystem["free"] = totalBytes - usedBytes;
    filesystem["total"] = totalBytes;
    filesystem["percentOfTotalFlash"] = (totalBytes * 100) / totalFlashSize;

    // Serialize and send
    String response;
    serializeJson(doc, response);
    request->send(200, "application/json", response);
}

void handlePrintMQTT(AsyncWebServerRequest *request)
{
    if (isRateLimited())
    {
        sendRateLimitResponse(request);
        return;
    }

    if (!isMQTTEnabled())
    {
        sendErrorResponse(request, 503, "MQTT is disabled");
        return;
    }
    
    if (!MQTTManager::instance().isConnected())
    {
        sendErrorResponse(request, 503, "MQTT client not connected");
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

    // Validate JSON structure - only support structured format (header+body)
    const char *requiredFields[] = {"topic", "header", "body"};
    ValidationResult jsonValidation = validateJSON(body, requiredFields, 3);
    if (!jsonValidation.isValid)
    {
        sendValidationError(request, jsonValidation);
        return;
    }

    // Parse the JSON (we know it's valid now)
    JsonDocument doc;
    if (deserializeJson(doc, body))
    {
        // It parsed once above, so only memory can be short
        LOG_ERROR("WEB", "Out of memory reading a %u byte request (largest block %u)", body.length(),
                  ESP.getMaxAllocHeap());
        sendErrorResponse(request, 500, "Out of memory: not sent");
        return;
    }

    String topic = doc["topic"].as<String>();
    
    // Validate MQTT topic
    ValidationResult topicValidation = validateMQTTTopic(topic);
    if (!topicValidation.isValid)
    {
        sendValidationError(request, topicValidation);
        return;
    }

    if (currentCaller().keyed && !isOneRemotePrinter(topic))
    {
        sendErrorResponse(request, 403, "This access key can send only to one online printer with its own name");
        return;
    }

    String header = doc["header"].as<String>();
    String bodyContent = doc["body"].as<String>();
    if (!copiedWhole(doc["topic"], topic) || !copiedWhole(doc["header"], header) ||
        !copiedWhole(doc["body"], bodyContent))
    {
        LOG_ERROR("WEB", "Out of memory copying a %u byte request (largest block %u)", body.length(),
                  ESP.getMaxAllocHeap());
        sendErrorResponse(request, 500, "Out of memory: not sent");
        return;
    }

    // Validate header (always required)
    ValidationResult headerValidation = validateMessage(header);
    if (!headerValidation.isValid) {
        sendValidationError(request, headerValidation);
        return;
    }

    // Validate body ONLY if not empty (body is optional, e.g., for POKE action)
    if (bodyContent.length() > 0) {
        ValidationResult bodyValidation = validateMessage(bodyContent);
        if (!bodyValidation.isValid) {
            sendValidationError(request, bodyValidation);
            return;
        }
    }
    
    // The worker publishes: async_tcp never waits on the broker. 200 means
    // queued; a publish that then fails is logged by the worker.
    int trackingSlot;
    if (!beginTrackedPrint(request, doc, body, true, trackingSlot)) return;
    if constexpr (mqttReceiptsEnabled)
    {
        // After the duplicate check: a repeat of a slip already sent is not "nothing sent"
        const ReceiptProtocol::Route route = remoteRouteFor(topic);
        if (route.refusesHeader(header.length(), maxRemoteParameterLength))
        {
            finishTrackedPrint(trackingSlot, PrintHistory::Unknown);
            sendErrorResponse(request, 400, "Heading too long for another printer: at most " +
                                                String(maxRemoteParameterLength) + " characters");
            return;
        }
        if (route.kind(PrintReceipts::ready()) == ReceiptProtocol::Route::Offline)
        {
            finishTrackedPrint(trackingSlot, PrintHistory::Unknown);
            sendErrorResponse(request, 503, "That printer is offline or cannot take slips. Nothing was sent");
            return;
        }
    }
    if (!submitPublishJob(topic, header, bodyContent, trackingSlot))
    {
        finishTrackedPrint(trackingSlot, PrintHistory::Unknown);
        sendErrorResponse(request, 503, "Busy: too many jobs waiting, try again shortly");
        return;
    }
    LOG_NOTICE("WEB", "MQTT message to %s queued for the worker", topic.c_str());
    request->send(200);
}

// GET /api/sent-slips: {"receipts", "revision", "slips"}, newest first. slips is
// null in firmware without print receipts.
void handleSentSlips(AsyncWebServerRequest *request)
{
    if constexpr (!mqttReceiptsEnabled)
    {
        request->send(200, "application/json", "{\"receipts\":false,\"revision\":0,\"slips\":null}");
    }
    else
    {
        // Too large for the async_tcp stack
        struct Slips { ReceiptProtocol::SentSlip entry[ReceiptProtocol::capacity]; };
        std::unique_ptr<Slips> slips(new (std::nothrow) Slips);
        if (!slips)
        {
            sendErrorResponse(request, 500, "Out of memory: sent slips not read");
            return;
        }
        uint32_t revision = 0;
        const int count = PrintReceipts::sentSlips(slips->entry, revision);
        JsonDocument doc;
        doc["receipts"] = true;
        doc["revision"] = revision;
        JsonArray list = doc["slips"].to<JsonArray>();
        const auto text = [](JsonObject item, const char *key, const char *value) {
            if (*value) item[key] = value;
            else item[key] = nullptr;
        };
        for (int i = 0; i < count; ++i)
        {
            const ReceiptProtocol::SentSlip &slip = slips->entry[i];
            JsonObject item = list.add<JsonObject>();
            item["id"] = slip.id;
            text(item, "to", slip.to);
            text(item, "what", slip.what);
            if (slip.button) item["button"] = slip.button;
            else item["button"] = nullptr;
            text(item, "sentAt", slip.sentAt);
            text(item, "endedAt", slip.endedAt);
            item["state"] = ReceiptProtocol::stateName(slip.state);
            item["waited"] = slip.waited;
            item["notSent"] = slip.notSent;
            item["seen"] = slip.seen;
        }
        String response;
        if (doc.overflowed() || !serializeWhole(doc, response))
        {
            sendErrorResponse(request, 500, "Out of memory: sent slips not read");
            return;
        }
        request->send(200, "application/json", response);
    }
}

// POST /api/sent-slips/seen {"upTo": revision}: the list was shown as far as that
void handleSentSlipsSeen(AsyncWebServerRequest *request)
{
    if constexpr (!mqttReceiptsEnabled)
    {
        sendErrorResponse(request, 409, "Print receipts are off in this firmware");
    }
    else
    {
        extern String getRequestBody(AsyncWebServerRequest * request);
        const String body = getRequestBody(request);
        JsonDocument doc;
        if (deserializeJson(doc, body) || !doc["upTo"].is<uint32_t>())
        {
            sendErrorResponse(request, 400, "Expected {\"upTo\": revision}");
            return;
        }
        PrintReceipts::markSlipsSeen(doc["upTo"].as<uint32_t>());
        request->send(200);
    }
}

void handleWiFiScan(AsyncWebServerRequest *request)
{
    // Only allow GET method
    if (request->method() != HTTP_GET)
    {
        sendErrorResponse(request, 405, "Method not allowed");
        return;
    }

    // Feed watchdog before scan (scan can take ~1-2s with tuned params)
    esp_task_wdt_reset();
    
    // Tuned synchronous scan to reduce disruption in AP-STA mode:
    // - passive=true (less active probing)
    // - max_ms_per_chan=120 to keep scan quick across channels
    int networkCount = WiFi.scanNetworks(false, false, true, 120);
    
    // Feed watchdog after scan completes
    esp_task_wdt_reset();

    if (networkCount == WIFI_SCAN_FAILED)
    {
        LOG_ERROR("WEB", "WiFi scan failed");
        sendErrorResponse(request, 500, "WiFi scan failed");
        return;
    }

    if (networkCount == 0)
    {
        LOG_WARNING("WEB", "No networks found");
    }

    // Create JSON response with scanned networks
    JsonDocument doc;
    doc["count"] = networkCount;

    JsonArray networks = doc["networks"].to<JsonArray>();

    for (int i = 0; i < networkCount; i++)
    {
        JsonObject network = networks.add<JsonObject>();
        network["ssid"] = WiFi.SSID(i);
        network["rssi"] = WiFi.RSSI(i);
        network["channel"] = WiFi.channel(i);
        network["secure"] = (WiFi.encryptionType(i) != WIFI_AUTH_OPEN);

        // Convert encryption type to readable string
        String encType = "Unknown";
        switch (WiFi.encryptionType(i))
        {
        case WIFI_AUTH_OPEN:
            encType = "Open";
            break;
        case WIFI_AUTH_WEP:
            encType = "WEP";
            break;
        case WIFI_AUTH_WPA_PSK:
            encType = "WPA";
            break;
        case WIFI_AUTH_WPA2_PSK:
            encType = "WPA2";
            break;
        case WIFI_AUTH_WPA_WPA2_PSK:
            encType = "WPA/WPA2";
            break;
        case WIFI_AUTH_WPA2_ENTERPRISE:
            encType = "WPA2 Enterprise";
            break;
        case WIFI_AUTH_WPA3_PSK:
            encType = "WPA3";
            break;
        default:
            encType = "Unknown";
            break;
        }
        network["encryption"] = encType;
    }

    // Convert signal strength to descriptive labels for UI display
    for (int i = 0; i < networkCount; i++)
    {
        JsonObject network = networks[i];
        int rssi = network["rssi"];

        // Convert RSSI to descriptive strength labels
        String signalStrength;
        if (rssi >= -50)
        {
            signalStrength = "Strong";
        }
        else if (rssi >= -60)
        {
            signalStrength = "Good";
        }
        else if (rssi >= -70)
        {
            signalStrength = "Fair";
        }
        else
        {
            signalStrength = "Weak";
        }

        network["signalStrength"] = signalStrength;
    }

    String response;
    serializeJson(doc, response);

    request->send(200, "application/json", response);

    // Clean up scan results to free memory
    WiFi.scanDelete();
}

static SemaphoreHandle_t wifiTestMutex = nullptr;
static volatile int lastStaDisconnectReason = 0; // from WiFi event, if available

void handleTestWiFi(AsyncWebServerRequest *request)
{
    if (request->method() != HTTP_POST)
    {
        sendErrorResponse(request, 405, "Method not allowed");
        return;
    }

    // Anyone in range of the setup network can reach this, so the rate limit
    // applies in AP mode too, and a test must not start within
    // testWifiMinIntervalMs of the last one ending
    if (isRateLimitedInAnyMode())
    {
        sendRateLimitResponse(request);
        return;
    }
    static unsigned long lastTestEndedMs = 0; // 0: none yet
    if (lastTestEndedMs != 0 && (millis() - lastTestEndedMs) < testWifiMinIntervalMs)
    {
        sendErrorResponse(request, 429, "Wi-Fi test run too recently - try again in a few seconds");
        return;
    }

    // Lazily init mutex
    if (wifiTestMutex == nullptr)
    {
        wifiTestMutex = xSemaphoreCreateMutex();
    }

    // Try to take the mutex without waiting
    if (wifiTestMutex && xSemaphoreTake(wifiTestMutex, 0) != pdTRUE)
    {
        sendErrorResponse(request, 409, "Test already running");
        return;
    }

    // Ensure we release the mutex on all paths
    auto releaseMutex = [&]() {
        if (wifiTestMutex)
        {
            xSemaphoreGive(wifiTestMutex);
        }
    };

    // Parse JSON body
    extern String getRequestBody(AsyncWebServerRequest * request);
    String body = getRequestBody(request);
    if (body.length() == 0)
    {
        releaseMutex();
        sendErrorResponse(request, 422, "No JSON body provided");
        return;
    }

    JsonDocument doc;
    DeserializationError err = deserializeJson(doc, body);
    if (err)
    {
        releaseMutex();
        sendErrorResponse(request, 422, "Invalid JSON payload");
        return;
    }

    String ssid = doc["ssid"].as<String>();
    String password = doc["password"].as<String>();
    if (ssid.length() == 0)
    {
        releaseMutex();
        sendErrorResponse(request, 422, "Invalid payload: ssid is required");
        return;
    }

    // The same limit the settings accept
    if (password.length() > (unsigned int)cfgMaxWifiPasswordLength)
    {
        releaseMutex();
        sendErrorResponse(request, 422, "Invalid payload: password too long");
        return;
    }

    // Install temporary WiFi event handler to classify failures
    lastStaDisconnectReason = 0;
    WiFiEventId_t evtId = WiFi.onEvent([](WiFiEvent_t event, WiFiEventInfo_t info)
                                       {
                                           if (event == ARDUINO_EVENT_WIFI_STA_DISCONNECTED)
                                           {
                                               lastStaDisconnectReason = info.wifi_sta_disconnected.reason;
                                           }
                                       });

    // Ensure STA test runs while AP stays up (AP_STA expected in AP fallback)
    // Begin connection attempt
    WiFi.begin(ssid.c_str(), password.c_str());

    const unsigned long maxDurationMs = 6500; // keep below watchdog
    const unsigned long start = millis();

    while ((millis() - start) < maxDurationMs && WiFi.status() != WL_CONNECTED)
    {
        esp_task_wdt_reset();
        delay(75);
        yield();
    }

    bool connected = (WiFi.status() == WL_CONNECTED);
    int rssi = 0;
    if (connected)
    {
        rssi = WiFi.RSSI();
        // Disconnect STA only; preserve AP
        WiFi.disconnect();
    }
    else
    {
        // If still not connected, also disconnect to reset state
        WiFi.disconnect();
    }

    // Remove event handler
    WiFi.removeEvent(evtId);
    lastTestEndedMs = millis() | 1; // never 0, which means no test yet

    if (connected)
    {
        LOG_NOTICE("WEB", "WiFi test: joined '%s' at %d dBm", ssid.c_str(), rssi);
        releaseMutex();
        request->send(200);
        return;
    }

    // Classify error: timeout vs. event reasons
    const char *message = "Association timeout";
    int statusCode = 408;
    if (lastStaDisconnectReason != 0)
    {
        // Map a few common reasons
        switch (lastStaDisconnectReason)
        {
        case 201: // WIFI_REASON_NO_AP_FOUND
            message = "No AP found";
            statusCode = 400;
            break;
        case 202: // WIFI_REASON_AUTH_FAIL (common value; may vary by core)
        case 15:  // WIFI_REASON_4WAY_HANDSHAKE_TIMEOUT
            message = "Authentication failed";
            statusCode = 400;
            break;
        default:
            message = "Network error";
            statusCode = 400;
            break;
        }
    }

    LOG_WARNING("WEB", "WiFi test: '%s' failed: %s (reason %d)", ssid.c_str(), message,
                (int)lastStaDisconnectReason);
    releaseMutex();
    sendErrorResponse(request, statusCode, message);
}

void handlePrintAPDetails(AsyncWebServerRequest *request)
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

    // concat() reports a failed append; a chain of + can drop text silently
    String content;
    if (!(content.concat("WiFi Fallback AP\n\nNetwork: ") && content.concat(fallbackAPSSID) &&
          content.concat("\nPassword: ") && content.concat(fallbackAPPassword) &&
          content.concat("\n\nConnect to this network if device WiFi fails.\n\n"
                         "Device will be available at:\nhttp://192.168.4.1\n\n"
                         "This memo printed from Settings - WiFi")))
    {
        LOG_ERROR("WEB", "Out of memory building the setup slip at %u bytes (largest block %u)",
                  content.length(), ESP.getMaxAllocHeap());
        sendErrorResponse(request, 500, "Out of memory: not printed");
        return;
    }

    if (!enqueuePrint(content, PrintSource::AP_DETAILS))
    {
        sendErrorResponse(request, 503, "Local printing unavailable. Check printer status");
        return;
    }
    request->send(200);
}

void handlePrinterPowerCycle(AsyncWebServerRequest *request)
{
    sendErrorResponse(request, 409, "Remote printer power cycling disabled for A4L safety");
}
