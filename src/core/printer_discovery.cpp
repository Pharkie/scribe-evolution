#include "printer_discovery.h"
#include "mqtt_handler.h"
#include "config_utils.h"
#include "config_loader.h"
#include "logging.h"
#include "ManagerLock.h"
#include <config/config.h>
#include <utils/time_utils.h>
#include <web/web_server.h>
#include <WiFi.h>
#include <esp_chip_info.h>
#include <esp_task_wdt.h>
#include <atomic>

// Written by the esp-mqtt task, read by async_tcp and loop(): always under
// discoveryMutex(). Capped at maxOtherPrinters; stale entries expire.
static std::vector<DiscoveredPrinter> discoveredPrinters;
static std::atomic<bool> printerListChanged{false};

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
    doc["name"] = getLocalPrinterName();
    doc["chipModel"] = ESP.getChipModel();
    doc["status"] = "offline";

    String payload;
    serializeJson(doc, payload);
    return payload;
}

void setupPrinterDiscovery()
{
    LOG_VERBOSE("MQTT", "Printer discovery system initialized");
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
    doc["name"] = getLocalPrinterName();
    doc["firmwareVersion"] = getFirmwareVersion();
    doc["chipModel"] = ESP.getChipModel();
    doc["mdns"] = String(getMdnsHostname()) + ".local";
    doc["ipAddress"] = WiFi.localIP().toString();
    doc["status"] = "online";
    doc["lastPowerOn"] = getDeviceBootTime();
    doc["timezone"] = getRuntimeConfig().timezone; // The zone the owner set, not the build default

    String payload;
    serializeJson(doc, payload);

    bool published = MQTTManager::instance().publishRawMessage(statusTopic, payload, true);

    // Feed watchdog after potentially blocking MQTT publish operation
    esp_task_wdt_reset();

    if (published)
    {
        LOG_VERBOSE("MQTT", "Published printer status to %s (%d chars, retained)", statusTopic.c_str(), payload.length());
    }
    else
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
        LOG_VERBOSE("MQTT", "Empty status payload for printer %s - ignoring", printerId.c_str());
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
    unsigned long now = millis();

    ManagerLock lock(discoveryMutex(), "DISCOVERY");
    if (!lock.isLocked())
    {
        LOG_ERROR("MQTT", "Failed to acquire discovery mutex");
        return;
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
            }
            printer.lastSeen = now;
            printerListChanged = true;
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
    newPrinter.lastSeen = now;
    discoveredPrinters.push_back(newPrinter);
    printerListChanged = true;

    LOG_VERBOSE("MQTT", "Discovered new printer %s", printerId.c_str());
}

// Forget printers not heard from for discoveredPrinterExpiryHeartbeats heartbeats
static void expireStalePrinters()
{
    unsigned long now = millis();
    ManagerLock lock(discoveryMutex(), "DISCOVERY");
    if (!lock.isLocked())
    {
        return;
    }
    for (auto it = discoveredPrinters.begin(); it != discoveredPrinters.end();)
    {
        if (now - it->lastSeen > discoveredPrinterExpiryMs)
        {
            LOG_VERBOSE("MQTT", "Forgetting printer %s (not heard from)", it->printerId.c_str());
            it = discoveredPrinters.erase(it);
            printerListChanged = true;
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

    if (currentTime - lastStatusPublish > printerDiscoveryHeartbeatIntervalMs)
    {
        publishPrinterStatus();
        expireStalePrinters();
        lastStatusPublish = currentTime;
    }

    // Tell web clients from loop(), not from the esp-mqtt task, and outside
    // the discovery lock (sendPrinterUpdate() reads the list again)
    if (printerListChanged.exchange(false))
    {
        sendPrinterUpdate();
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
