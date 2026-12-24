// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "printer_discovery.h"
#include "mqtt_handler.h"
#include "config_utils.h"
#include "config_loader.h"
#include "logging.h"
#include "ManagerLock.h"
#include <config/config.h>
#include <firmware_version.h>
#include <utils/time_utils.h>
#include <web/web_server.h>
#include <WiFi.h>
#include <esp_chip_info.h>
#include <core/worker.h>
#include <core/print_receipts.h>
#include <core/system_health.h>
#include <hardware/printer.h>
#include <core/print_queue.h>

// Written by the esp-mqtt task, read by async_tcp and loop(): always under
// discoveryMutex(). Capped at maxOtherPrinters; stale entries expire.
static std::vector<DiscoveredPrinter> discoveredPrinters;

static SemaphoreHandle_t discoveryMutex()
{
    // Function-local static: created on first use, after the scheduler runs
    static SemaphoreHandle_t m = xSemaphoreCreateMutex();
    return m;
}

static const unsigned long discoveredPrinterExpiryMs =
    printerDiscoveryHeartbeatIntervalMs * discoveredPrinterExpiryHeartbeats;

// Copy a string field from a status message, capped in length
static String boundedField(JsonVariantConst value, const String &fallback)
{
    if (!value.is<const char *>())
    {
        return fallback;
    }
    String s = value.as<String>();
    if (s.length() > (unsigned int)discoveredPrinterFieldMaxLength)
    {
        s = s.substring(0, discoveredPrinterFieldMaxLength);
    }
    return s;
}

// What routing knows of the same printers, with mqttReceiptsEnabled. Under
// discoveryMutex() too, and so is the clock it is given. Kept apart from the list above, which the pages show.
static ReceiptProtocol::Peers peers;
static_assert(ReceiptProtocol::Peers::capacity == maxOtherPrinters &&
                  ReceiptProtocol::Peers::textSize == discoveredPrinterFieldMaxLength + 1,
              "routing must know every printer the pages show");

String getPrinterId()
{
    uint64_t chipid = ESP.getEfuseMac();
    return String((uint32_t)(chipid >> 16), HEX);
}

String getFirmwareVersion()
{
    return FIRMWARE_VERSION;
}

String createOfflinePayload()
{
    // Create simple offline status payload (just name, chipModel and status)
    JsonDocument doc;
    doc["name"] = getLocalPrinterName().c_str();
    doc["chipModel"] = ESP.getChipModel();
    doc["status"] = "offline";

    String payload;
    serializeJson(doc, payload);
    return payload;
}

static bool reportsOffline()
{
    const char *reason = printerBlockReason();
    if constexpr (mqttReceiptsEnabled)
    {
        return ReceiptProtocol::reportsOffline(reason != nullptr, isQueueFull(reason));
    }
    return reason != nullptr;
}

void publishPrinterStatus()
{
    if (!MQTTManager::instance().isConnected())
    {
        LOG_WARNING("MQTT", "MQTT not connected, cannot publish status");
        return;
    }

    String printerId = getPrinterId();
    String statusTopic = MqttTopics::buildStatusTopic(printerId);

    JsonDocument doc;
    doc["printerId"] = printerId;
    doc["name"] = getLocalPrinterName().c_str();
    doc["firmwareVersion"] = getFirmwareVersion();
    doc["chipModel"] = ESP.getChipModel();
    doc["mdns"] = String(getMdnsHostname().c_str()) + ".local";
    doc["ipAddress"] = WiFi.localIP().toString();
    doc["status"] = reportsOffline() ? "offline" : "online";
    doc["lastPowerOn"] = getDeviceBootTime();
    doc["timezone"] = getRuntimeConfig().timezone; // The zone the owner set, not the build default
    doc["paper"] = PrinterManager::paperStateName(printerManager.paperState());
    doc["printerFault"] = printerFaultName();
    // Why this printer last restarted, as /api/diagnostics names them;
    // receivers read only the fields they know and ignore these
    doc["resetReason"] = getResetReasonName();
    doc["restartCulprit"] = getRestartCulprit();

    if constexpr (mqttReceiptsEnabled)
    {
        if (PrintReceipts::ready())
        {
            doc["receiptVersion"] = ReceiptProtocol::version;
        }
    }

    String payload;
    serializeJson(doc, payload);

    bool published = MQTTManager::instance().publishRawMessage(statusTopic, payload, true);

    if (!published)
    {
        LOG_ERROR("MQTT", "Failed to publish status to %s", statusTopic.c_str());
    }
}

void onPrinterStatusMessage(const String &topic, const String &payload)
{
    String printerId = topic.substring(topic.lastIndexOf('/') + 1);

    if (printerId.length() == 0 || printerId.length() > (unsigned int)discoveredPrinterFieldMaxLength)
    {
        LOG_WARNING("MQTT", "Ignoring status message with an empty or over-long printer id");
        return;
    }

    if (payload.length() == 0)
    {
        // Empty retained payload: someone cleared that printer's status
        if constexpr (mqttReceiptsEnabled)
        {
            ManagerLock lock(discoveryMutex(), "DISCOVERY");
            peers.forget(printerId.c_str());
        }
        return;
    }

    JsonDocument doc;
    DeserializationError error = deserializeJson(doc, payload);
    if (error)
    {
        LOG_WARNING("MQTT", "Failed to parse printer status JSON: %s", error.c_str());
        return;
    }

    String status = doc["status"] | "unknown";

    ManagerLock lock(discoveryMutex(), "DISCOVERY");
    if (!lock.isLocked())
    {
        LOG_ERROR("MQTT", "Failed to acquire discovery mutex");
        return;
    }
    // Read under the lock, as in expireStalePrinters()
    const unsigned long now = millis();

    if constexpr (mqttReceiptsEnabled)
    {
        const String name = boundedField(doc["name"], "");
        peers.heard(printerId.c_str(), name.length() ? name.c_str() : nullptr, status != "offline",
                    doc["receiptVersion"].as<int>(), now, discoveredPrinterExpiryMs);
    }

    for (auto &printer : discoveredPrinters)
    {
        if (printer.printerId == printerId)
        {
            if (status == "offline")
            {
                printer.status = "offline";
            }
            else
            {
                printer.name = boundedField(doc["name"], printer.name);
                printer.firmwareVersion = boundedField(doc["firmwareVersion"], printer.firmwareVersion);
                printer.chipModel = boundedField(doc["chipModel"], printer.chipModel);
                printer.mdns = boundedField(doc["mdns"], printer.mdns);
                printer.ipAddress = boundedField(doc["ipAddress"], printer.ipAddress);
                printer.status = "online";
                printer.lastPowerOn = boundedField(doc["lastPowerOn"], printer.lastPowerOn);
                printer.timezone = boundedField(doc["timezone"], printer.timezone);
                printer.paper = boundedField(doc["paper"], "");
                printer.printerFault = boundedField(doc["printerFault"], "");
            }
            printer.lastSeen = now;
            return;
        }
    }

    if (status == "offline")
    {
        return; // Never add a printer we have only heard is offline
    }

    if (discoveredPrinters.size() >= (size_t)maxOtherPrinters)
    {
        // Full: make room by dropping the longest-unheard entry if it is offline or stale
        auto oldest = discoveredPrinters.begin();
        for (auto it = discoveredPrinters.begin(); it != discoveredPrinters.end(); ++it)
        {
            if (now - it->lastSeen > now - oldest->lastSeen)
            {
                oldest = it;
            }
        }
        bool evictable = oldest->status == "offline" || now - oldest->lastSeen > discoveredPrinterExpiryMs;
        if (!evictable)
        {
            LOG_WARNING("MQTT", "Discovered-printer list full (%d); ignoring printer %s",
                        maxOtherPrinters, printerId.c_str());
            return;
        }
        discoveredPrinters.erase(oldest);
    }

    DiscoveredPrinter newPrinter;
    newPrinter.printerId = printerId;
    newPrinter.name = boundedField(doc["name"], "Unknown");
    newPrinter.firmwareVersion = boundedField(doc["firmwareVersion"], "Unknown");
    newPrinter.chipModel = boundedField(doc["chipModel"], "Unknown");
    newPrinter.mdns = boundedField(doc["mdns"], "");
    newPrinter.ipAddress = boundedField(doc["ipAddress"], "");
    newPrinter.status = "online";
    newPrinter.lastPowerOn = boundedField(doc["lastPowerOn"], "");
    newPrinter.timezone = boundedField(doc["timezone"], "");
    newPrinter.paper = boundedField(doc["paper"], "");
    newPrinter.printerFault = boundedField(doc["printerFault"], "");
    newPrinter.lastSeen = now;
    discoveredPrinters.push_back(newPrinter);

    LOG_NOTICE("MQTT", "Found printer %s (%s)", newPrinter.name.c_str(), printerId.c_str());
}

// Forget printers not heard from for discoveredPrinterExpiryHeartbeats heartbeats
static void expireStalePrinters()
{
    ManagerLock lock(discoveryMutex(), "DISCOVERY");
    if (!lock.isLocked())
    {
        return;
    }
    // Read under the lock: a lastSeen stored while this waited would be later
    // than an earlier reading, and the unsigned age would wrap
    const unsigned long now = millis();
    if constexpr (mqttReceiptsEnabled)
    {
        peers.expire(now, discoveredPrinterExpiryMs);
    }
    for (auto it = discoveredPrinters.begin(); it != discoveredPrinters.end();)
    {
        if (now - it->lastSeen > discoveredPrinterExpiryMs)
        {
            LOG_NOTICE("MQTT", "Lost printer %s (%s): no status for %lu s", it->name.c_str(),
                       it->printerId.c_str(), discoveredPrinterExpiryMs / 1000);
            it = discoveredPrinters.erase(it);
        }
        else
        {
            ++it;
        }
    }
}

void handlePrinterDiscovery()
{
    // Periodic heartbeat publishing - keeps printer visible to others
    unsigned long currentTime = millis();
    static unsigned long lastStatusPublish = 0;

    // A change of paper state is published at once, so other printers'
    // lists show it; while not connected, the status published on connect
    // carries it
    static PaperState lastPaper = PaperState::UNKNOWN;
    PaperState paper = printerManager.paperState();
    static bool lastBlocked = true;
    const bool blocked = reportsOffline();
    static const char *lastFault = nullptr;
    const char *fault = printerFaultName(); // Stable string literals or nullptr.
    if (paper != lastPaper || blocked != lastBlocked || fault != lastFault)
    {
        lastFault = fault;
        lastPaper = paper;
        lastBlocked = blocked;
        if (MQTTManager::instance().isConnected())
        {
            submitStatusJob();
        }
    }

    if (currentTime - lastStatusPublish > printerDiscoveryHeartbeatIntervalMs)
    {
        // The worker publishes; a full work queue is logged and the next
        // heartbeat tries again
        submitStatusJob();
        expireStalePrinters();
        lastStatusPublish = currentTime;
    }
}

std::vector<DiscoveredPrinter> getDiscoveredPrinters()
{
    ManagerLock lock(discoveryMutex(), "DISCOVERY");
    if (!lock.isLocked())
    {
        LOG_ERROR("MQTT", "Failed to acquire discovery mutex");
        return {};
    }
    return discoveredPrinters; // Copy made under the lock
}

ReceiptProtocol::Route remoteRouteFor(const String &printTopic)
{
    const String prefix = MqttTopics::buildPrintTopic("");
    if (!printTopic.startsWith(prefix))
    {
        return ReceiptProtocol::Route();
    }
    ManagerLock lock(discoveryMutex(), "DISCOVERY");
    return peers.route(printTopic.c_str() + prefix.length());
}

String printerNameFor(const char *printerId)
{
    ManagerLock lock(discoveryMutex(), "DISCOVERY");
    return peers.nameOf(printerId);
}
