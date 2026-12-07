/**
 * @file api_config_handlers.cpp
 * @brief Configuration API endpoint handlers
 * @author Adam Knowles
 * @date 2025
 * @copyright Copyright (c) 2025 Adam Knowles. All rights reserved.
 * @license Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International
 */

#include "api_config_handlers.h"
#include "api_handlers.h" // For shared utilities
#include "validation.h"
#include <config/config.h>
#include <core/nvs_keys.h>
#include <core/config_loader.h>
#include <core/config_utils.h>
#include <core/led_config_loader.h>
#include <core/logging.h>
#include <core/printer_discovery.h>
#include <utils/time_utils.h>
#include <core/network.h>
#include <core/mqtt_handler.h>


#include <content/unbidden_ink.h>
#include <hardware/hardware_buttons.h>
#if ENABLE_LEDS
#include <leds/LedEffects.h>
#include <FastLED.h>
#endif
#include <ArduinoJson.h>
#include <LittleFS.h>
#include <Preferences.h>
#include <utils/api_client.h>
#include <config/system_constants.h>

#if ENABLE_LEDS
#include <leds/LedEffects.h>
// Note: ledEffects() is a singleton accessor function, not an extern object
#endif

// ========================================
// CONFIGURATION API HANDLERS
// ========================================

void handleConfigGet(AsyncWebServerRequest *request)
{
    if (isAPMode())
    {
        // DEBUG: handleConfigGet() called
    }

    // Check rate limiting
    if (isRateLimited())
    {
        if (isAPMode())
        {
            // DEBUG: handleConfigGet - rate limited
        }
        JsonDocument errorResponse;
        errorResponse["error"] = getRateLimitReason();

        String errorString;
        serializeJson(errorResponse, errorString);
        request->send(429, "application/json", errorString);
        return;
    }

    if (isAPMode())
    {
        // DEBUG: handleConfigGet - getting runtime config
    }

    // Get current runtime configuration (from NVS or defaults)
    const RuntimeConfig &config = getRuntimeConfig();

    // Feed watchdog to prevent timeout during JSON construction
    delay(1);

    // Create response with runtime configuration data
    JsonDocument configDoc;

    // Device configuration - main section matching settings.html
    JsonObject device = configDoc["device"].to<JsonObject>();
    device["owner"] = config.deviceOwner;
    device["timezone"] = config.timezone;

    // Move maxCharacters from validation to device section
    device["maxCharacters"] = config.maxCharacters;

    // Add runtime device information
    device["firmwareVersion"] = getFirmwareVersion();
    device["chipModel"] = ESP.getChipModel();
    device["bootTime"] = getDeviceBootTime();
    device["mdns"] = String(getMdnsHostname()) + ".local";
    device["ipAddress"] = WiFi.localIP().toString();
    device["printerName"] = getLocalPrinterName();
    device["mqttTopic"] = getLocalPrinterTopic();
    device["type"] = "local";

    // Hardware GPIO configuration
    device["printerTxPin"] = config.printerTxPin;
    device["printerRxPin"] = config.printerRxPin;
    device["printerDtrPin"] = config.printerDtrPin;

    // WiFi configuration - nested under device to match settings structure
    JsonObject wifi = device["wifi"].to<JsonObject>();

    // In AP mode, encourage fresh setup by showing generic placeholders
    if (isAPMode())
    {
        wifi["ssid"] = "AP_MODE";
    }
    else
    {
        wifi["ssid"] = config.wifiSSID;
    }
    // Secrets are never returned: only whether one is stored
    wifi["passwordSet"] = !isAPMode() && config.wifiPassword.length() > 0;

    // Fallback AP details for client use (the AP password is not returned)
    wifi["fallbackApSsid"] = fallbackAPSSID;
    // Always provide mDNS hostname as it's consistent and preferred
    wifi["fallbackApMdns"] = String(getMdnsHostname()) + ".local";

    // WiFi status information
    JsonObject wifiStatus = wifi["status"].to<JsonObject>();
    wifiStatus["connected"] = (WiFi.status() == WL_CONNECTED);
    wifiStatus["apStaMode"] = isAPMode(); // Indicate if device is in AP-STA setup mode
    wifiStatus["ipAddress"] = WiFi.localIP().toString();
    wifiStatus["macAddress"] = WiFi.macAddress();
    wifiStatus["gateway"] = WiFi.gatewayIP().toString();
    wifiStatus["dns"] = WiFi.dnsIP().toString();

    // Format signal strength
    int rssi = WiFi.RSSI();
    String signalStrength = String(rssi) + " dBm";
    if (rssi >= -50)
    {
        signalStrength += " (Strong)";
    }
    else if (rssi >= -60)
    {
        signalStrength += " (Good)";
    }
    else if (rssi >= -70)
    {
        signalStrength += " (Fair)";
    }
    else
    {
        signalStrength += " (Weak)";
    }
    wifiStatus["signalStrength"] = signalStrength;

    // Feed watchdog after WiFi processing
    delay(1);

    // MQTT configuration - top-level section matching settings.html
    JsonObject mqtt = configDoc["mqtt"].to<JsonObject>();
    mqtt["enabled"] = config.mqttEnabled;
    mqtt["server"] = config.mqttServer;
    mqtt["port"] = config.mqttPort;
    mqtt["username"] = config.mqttUsername;
    mqtt["passwordSet"] = config.mqttPassword.length() > 0;
    // Skip MQTT connection check in AP mode to avoid potential blocking
    mqtt["connected"] = (isAPMode() || !config.mqttEnabled) ? false : MQTTManager::instance().isConnected();

    // Unbidden Ink configuration - top-level section matching settings.html
    JsonObject unbiddenInk = configDoc["unbiddenInk"].to<JsonObject>();
    unbiddenInk["enabled"] = config.unbiddenInkEnabled;
    unbiddenInk["startHour"] = config.unbiddenInkStartHour;
    unbiddenInk["endHour"] = config.unbiddenInkEndHour;
    unbiddenInk["frequencyMinutes"] = config.unbiddenInkFrequencyMinutes;
    unbiddenInk["prompt"] = config.unbiddenInkPrompt;
    unbiddenInk["aiProvider"] = config.aiProvider;
    unbiddenInk["aiModel"] = config.aiModel;
    unbiddenInk["aiTemperature"] = config.aiTemperature;
    unbiddenInk["aiMaxTokens"] = config.aiMaxTokens;
    // Secrets are never returned: only whether one is stored
    unbiddenInk["chatgptApiTokenSet"] = config.chatgptApiToken.length() > 0;
    unbiddenInk["anthropicApiKeySet"] = config.anthropicApiKey.length() > 0;
    unbiddenInk["googleApiKeySet"] = config.googleApiKey.length() > 0;

    // Add prompt presets for quick selection
    JsonObject prompts = unbiddenInk["promptPresets"].to<JsonObject>();
    prompts["creative"] = unbiddenInkPromptCreative;
    prompts["wisdom"] = unbiddenInkPromptWisdom;
    prompts["humor"] = unbiddenInkPromptHumor;
    prompts["doctorwho"] = unbiddenInkPromptDoctorWho;

    // Add runtime status for Unbidden Ink
    if (config.unbiddenInkEnabled)
    {
        unsigned long nextTime = getNextUnbiddenInkTime();
        unsigned long currentTime = millis();
        bool inWorkingHours = isInWorkingHours();

        // Rollover-safe: the signed difference stays right when millis() wraps
        if (nextTime != 0 && (long)(nextTime - currentTime) > 0)
        {
            // Scheduled in the future
            unsigned long minutesUntil = (nextTime - currentTime) / (60 * 1000);
            if (minutesUntil == 0)
            {
                unbiddenInk["nextScheduled"] = "< 1 min";
            }
            else
            {
                unbiddenInk["nextScheduled"] = String(minutesUntil) + (minutesUntil == 1 ? " min" : " mins");
            }

            // Determine status based on working hours
            if (inWorkingHours)
            {
                unbiddenInk["status"] = "Active";
            }
            else
            {
                unbiddenInk["status"] = "Waiting for working hours";
            }
        }
        else if (nextTime == 0)
        {
            // Not yet scheduled (shouldn't happen in normal operation)
            unbiddenInk["nextScheduled"] = "-";
            unbiddenInk["status"] = inWorkingHours ? "Active" : "Waiting for working hours";
        }
        else
        {
            // Time has passed but not executed yet (edge case)
            unbiddenInk["nextScheduled"] = "-";
            unbiddenInk["status"] = inWorkingHours ? "Active" : "Waiting for working hours";
        }
    }
    else
    {
        unbiddenInk["nextScheduled"] = "-";
        unbiddenInk["status"] = "Disabled";
    }

    // Memos are now handled by separate /api/memos endpoint

    // Buttons configuration - top-level section matching settings.html
    JsonObject buttons = configDoc["buttons"].to<JsonObject>();

    // Hardware button status information
    buttons["count"] = numHardwareButtons;
    buttons["debounceTime"] = buttonDebounceMs;
    buttons["longPressTime"] = buttonLongPressMs;
    buttons["activeLow"] = buttonActiveLow;
    buttons["minInterval"] = buttonMinInterval;
    buttons["maxPerMinute"] = buttonMaxPerMinute;

    // Button action configuration
    for (int i = 0; i < numHardwareButtons; i++)
    {
        String buttonKey = "button" + String(i + 1);
        JsonObject button = buttons[buttonKey].to<JsonObject>();

        // Add GPIO pin information for each button
        button["gpio"] = config.buttonGpios[i];

        button["shortAction"] = config.buttonShortActions[i];
        button["shortMqttTopic"] = config.buttonShortMqttTopics[i];
        button["longAction"] = config.buttonLongActions[i];
        button["longMqttTopic"] = config.buttonLongMqttTopics[i];

        // Add LED effect configuration
        button["shortLedEffect"] = config.buttonShortLedEffects[i];
        button["longLedEffect"] = config.buttonLongLedEffects[i];
    }

#if ENABLE_LEDS
    // LEDs configuration - top-level section matching settings.html
    JsonObject leds = configDoc["leds"].to<JsonObject>();
    leds["enabled"] = true; // LED support is compiled in
    leds["pin"] = config.ledPin;
    leds["count"] = config.ledCount;
    leds["brightness"] = config.ledBrightness;
    // refreshRate removed - hardcoded to 60 Hz in firmware

    // Add effectDefaults structure for frontend LED playground (10-100 scale)
    JsonObject effectDefaults = leds["effectDefaults"].to<JsonObject>();

    // Chase Single defaults
    JsonObject chaseSingle = effectDefaults["chase_single"].to<JsonObject>();
    chaseSingle["speed"] = 50;
    chaseSingle["intensity"] = 50;
    chaseSingle["cycles"] = DEFAULT_LED_EFFECT_CYCLES;
    JsonArray chaseSingleColors = chaseSingle["colors"].to<JsonArray>();
    chaseSingleColors.add(config.ledEffects.chaseSingle.defaultColor);

    // Chase Multi defaults
    JsonObject chaseMulti = effectDefaults["chase_multi"].to<JsonObject>();
    chaseMulti["speed"] = 50;
    chaseMulti["intensity"] = 50;
    chaseMulti["cycles"] = DEFAULT_LED_EFFECT_CYCLES;
    JsonArray chaseMultiColors = chaseMulti["colors"].to<JsonArray>();
    chaseMultiColors.add(config.ledEffects.chaseMulti.color1);
    chaseMultiColors.add(config.ledEffects.chaseMulti.color2);
    chaseMultiColors.add(config.ledEffects.chaseMulti.color3);

    // Matrix defaults
    JsonObject matrix = effectDefaults["matrix"].to<JsonObject>();
    matrix["speed"] = 50;
    matrix["intensity"] = 50;
    matrix["cycles"] = DEFAULT_LED_EFFECT_CYCLES;
    JsonArray matrixColors = matrix["colors"].to<JsonArray>();
    matrixColors.add(config.ledEffects.matrix.defaultColor);

    // Twinkle defaults
    JsonObject twinkle = effectDefaults["twinkle"].to<JsonObject>();
    twinkle["speed"] = 50;
    twinkle["intensity"] = 50;
    twinkle["cycles"] = DEFAULT_LED_EFFECT_CYCLES;
    JsonArray twinkleColors = twinkle["colors"].to<JsonArray>();
    twinkleColors.add(config.ledEffects.twinkle.defaultColor);

    // Pulse defaults
    JsonObject pulse = effectDefaults["pulse"].to<JsonObject>();
    pulse["speed"] = 50;
    pulse["intensity"] = 50;
    pulse["cycles"] = DEFAULT_LED_EFFECT_CYCLES;
    JsonArray pulseColors = pulse["colors"].to<JsonArray>();
    pulseColors.add(config.ledEffects.pulse.defaultColor);

    // Rainbow defaults
    JsonObject rainbow = effectDefaults["rainbow"].to<JsonObject>();
    rainbow["speed"] = 50;
    rainbow["intensity"] = 50;
    rainbow["cycles"] = DEFAULT_LED_EFFECT_CYCLES;
    JsonArray rainbowColors = rainbow["colors"].to<JsonArray>();
    rainbowColors.add("#ff0000"); // Rainbow doesn't use colors but needs array
#else
    // LEDs disabled at compile time - provide minimal config to inform frontend
    JsonObject leds = configDoc["leds"].to<JsonObject>();
    leds["enabled"] = false; // LED support is NOT compiled in
#endif

    // GPIO information for frontend validation
    JsonObject gpio = configDoc["gpio"].to<JsonObject>();
    JsonArray availablePins = gpio["availablePins"].to<JsonArray>();
    JsonArray safePins = gpio["safePins"].to<JsonArray>();
    JsonObject pinDescriptions = gpio["pinDescriptions"].to<JsonObject>();

    // Add all GPIO information for current board
    for (int i = 0; i < BOARD_GPIO_MAP_SIZE; i++)
    {
        int pin = BOARD_GPIO_MAP[i].pin;
        availablePins.add(pin);
        pinDescriptions[String(pin)] = BOARD_GPIO_MAP[i].description;

        if (isSafeGPIO(pin))
        {
            safePins.add(pin);
        }
    }

    // Check if JSON document has overflowed before serialization
    if (configDoc.overflowed())
    {
        LOG_ERROR("CONFIG", "JSON document overflow detected!");
        sendErrorResponse(request, 500, "Configuration too large for buffer");
        return;
    }

    // Feed watchdog before JSON serialization
    delay(1);

    String configString;
    size_t jsonSize = serializeJson(configDoc, configString);

    if (jsonSize == 0)
    {
        LOG_ERROR("WEB", "Failed to serialize config JSON");
        JsonDocument errorDoc;
        errorDoc["error"] = "JSON serialization failed";
        String errorString;
        serializeJson(errorDoc, errorString);
        request->send(500, "application/json", errorString);
        return;
    }

    request->send(200, "application/json", configString);
}

#include "config_field_registry.h"

// Secret fields: GET never returns them, and POST treats an empty value as
// "keep the stored one", so removing it before validation leaves NVS alone
static void dropEmptySecrets(JsonObject root)
{
    static const char *const secretPaths[][2] = {
        {"wifi", "password"},
        {"mqtt", "password"},
        {"unbiddenInk", "chatgptApiToken"},
        {"unbiddenInk", "anthropicApiKey"},
        {"unbiddenInk", "googleApiKey"},
    };
    for (const auto &path : secretPaths)
    {
        if (!root[path[0]].is<JsonObject>())
        {
            continue;
        }
        JsonObject section = root[path[0]];
        if (section[path[1]].isNull() ||
            (section[path[1]].is<const char *>() && strlen(section[path[1]].as<const char *>()) == 0))
        {
            section.remove(path[1]);
        }
    }
}

// A stored secret must never follow a changed destination: a request that
// points MQTT at another server, port or username, or WiFi at another SSID,
// must carry the password for it. Otherwise any LAN client could send the
// stored password to a host it controls. Runs after dropEmptySecrets, so an
// empty password counts as missing.
//   wifi.openNetwork: true  joins a network with no password (clears the stored one)
// Returns an error message, or an empty String when the request may go on.
static String checkSecretsFollowTarget(JsonObject root, const RuntimeConfig &config)
{
    if (root["wifi"].is<JsonObject>())
    {
        JsonObject wifi = root["wifi"];
        if (!wifi["openNetwork"].isNull())
        {
            if (!wifi["openNetwork"].is<bool>())
            {
                return "wifi.openNetwork must be a boolean";
            }
            bool open = wifi["openNetwork"].as<bool>();
            wifi.remove("openNetwork");
            if (open)
            {
                if (!wifi["password"].isNull())
                {
                    return "Send either wifi.password or wifi.openNetwork, not both";
                }
                wifi["password"] = "";
            }
        }

        bool ssidChanged = !wifi["ssid"].isNull() &&
                           !(wifi["ssid"].is<const char *>() && config.wifiSSID == wifi["ssid"].as<const char *>());
        if (ssidChanged && wifi["password"].isNull() && config.wifiPassword.length() > 0)
        {
            return "Enter the WiFi password for the new network (or set wifi.openNetwork for an open one)";
        }
    }

    if (root["mqtt"].is<JsonObject>())
    {
        JsonObject mqtt = root["mqtt"];
        bool serverChanged = !mqtt["server"].isNull() &&
                             !(mqtt["server"].is<const char *>() && config.mqttServer == mqtt["server"].as<const char *>());
        bool portChanged = !mqtt["port"].isNull() &&
                           !(mqtt["port"].is<int>() && config.mqttPort == mqtt["port"].as<int>());
        bool usernameChanged = !mqtt["username"].isNull() &&
                               !(mqtt["username"].is<const char *>() && config.mqttUsername == mqtt["username"].as<const char *>());
        if ((serverChanged || portChanged || usernameChanged) && mqtt["password"].isNull() &&
            config.mqttPassword.length() > 0)
        {
            return "Enter the MQTT password again when the server, port or username changes";
        }
    }

    return String();
}

void handleConfigPost(AsyncWebServerRequest *request)
{
    if (isRateLimited())
    {
        sendRateLimitResponse(request);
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

    // Parse JSON to validate structure
    JsonDocument doc;

    DeserializationError error = deserializeJson(doc, body);
    if (error)
    {
        LOG_ERROR("WEB", "JSON deserialization failed: %s", error.c_str());
        LOG_ERROR("WEB", "JSON body length: %d", body.length());
        sendValidationError(request, ValidationResult(false, "Invalid JSON format: " + String(error.c_str())));
        return;
    }

    // Get reference to current configuration (read-only, no copy)
    const RuntimeConfig& currentConfig = getRuntimeConfig();

    // Capture current state values BEFORE mutation (for change detection)
    String currentTimezone = currentConfig.timezone;
    bool currentMqttEnabled = currentConfig.mqttEnabled;
    String currentMqttServer = currentConfig.mqttServer;
    int currentMqttPort = currentConfig.mqttPort;
    String currentMqttUsername = currentConfig.mqttUsername;
    String currentMqttPassword = currentConfig.mqttPassword;
    bool currentUnbiddenEnabled = currentConfig.unbiddenInkEnabled;
    int currentUnbiddenStartHour = currentConfig.unbiddenInkStartHour;
    int currentUnbiddenEndHour = currentConfig.unbiddenInkEndHour;
    int currentUnbiddenFrequency = currentConfig.unbiddenInkFrequencyMinutes;
    String currentUnbiddenPrompt = currentConfig.unbiddenInkPrompt;
    String currentChatgptToken = currentConfig.chatgptApiToken;
    String currentWifiSSID = currentConfig.wifiSSID;
    String currentWifiPassword = currentConfig.wifiPassword;

    // Secrets: an empty or absent value means "keep the stored one"
    JsonObject jsonObj = doc.as<JsonObject>();
    dropEmptySecrets(jsonObj);
    String secretError = checkSecretsFollowTarget(jsonObj, currentConfig);
    if (secretError.length() > 0)
    {
        sendValidationError(request, ValidationResult(false, secretError));
        return;
    }

    // Apply changes directly to g_runtimeConfig (zero-copy validation + mutation)
    // This validates and mutates in-place, rolling back on validation failure
    String errorMsg;
    if (!ConfigManager::instance().applyConfigChanges(jsonObj, errorMsg))
    {
        sendValidationError(request, ValidationResult(false, errorMsg));
        return;
    }

    // Get reference to updated config (after successful mutation)
    // NOTE: This is now a non-const reference so we can set LED effects below
    RuntimeConfig& newConfig = const_cast<RuntimeConfig&>(getRuntimeConfig());

#if ENABLE_LEDS
    // Set default LED effects configuration (not in JSON, always loaded from code)
    newConfig.ledEffects = getDefaultLedEffectsConfig();
#endif

    // Check change states after mutation (using captured pre-mutation values)
    bool mqttStateChanged = (currentMqttEnabled != newConfig.mqttEnabled);

    // Check if MQTT settings changed (only matters if MQTT is enabled)
    bool mqttSettingsChanged = false;
    if (doc["mqtt"].is<JsonObject>() && newConfig.mqttEnabled) {
        mqttSettingsChanged = (
            currentMqttServer != newConfig.mqttServer ||
            currentMqttPort != newConfig.mqttPort ||
            currentMqttUsername != newConfig.mqttUsername ||
            currentMqttPassword != newConfig.mqttPassword
        );
    }

    // Check UnbiddenInk state changes
    bool unbiddenStateChanged = (currentUnbiddenEnabled != newConfig.unbiddenInkEnabled);

    // Check if UnbiddenInk settings changed (only matters if UnbiddenInk is enabled)
    bool unbiddenSettingsChanged = false;
    if (doc["unbiddenInk"].is<JsonObject>() && newConfig.unbiddenInkEnabled) {
        unbiddenSettingsChanged = (
            currentUnbiddenStartHour != newConfig.unbiddenInkStartHour ||
            currentUnbiddenEndHour != newConfig.unbiddenInkEndHour ||
            currentUnbiddenFrequency != newConfig.unbiddenInkFrequencyMinutes ||
            currentUnbiddenPrompt != newConfig.unbiddenInkPrompt ||
            currentChatgptToken != newConfig.chatgptApiToken
        );
    }

    // Check if WiFi credentials changed
    bool wifiCredentialsChanged = false;
    if (doc["wifi"].is<JsonObject>())
    {
        JsonObject wifiObj = doc["wifi"];

        // Check if SSID changed
        if (wifiObj["ssid"].is<const char*>() &&
            newConfig.wifiSSID != currentWifiSSID)
        {
            wifiCredentialsChanged = true;
            LOG_NOTICE("WEB", "WiFi SSID changed from '%s' to '%s'",
                       currentWifiSSID.c_str(),
                       newConfig.wifiSSID.c_str());
        }

        // Check if password changed (only if provided)
        if (wifiObj["password"].is<const char*>() &&
            newConfig.wifiPassword != currentWifiPassword)
        {
            wifiCredentialsChanged = true;
            LOG_NOTICE("WEB", "WiFi password changed");
        }
    }

    // Apply a changed time zone BEFORE saving, so a zone that cannot be set is
    // refused and nothing half-applied is stored. In AP mode there is no internet
    // to look the zone up: it is saved and maintainTimezone() applies it later.
    if (currentTimezone != newConfig.timezone && !isAPMode())
    {
        LOG_NOTICE("WEB", "Timezone changed from %s to %s - updating immediately",
                   currentTimezone.c_str(), newConfig.timezone.c_str());
        if (!updateTimezone(newConfig.timezone))
        {
            LOG_WARNING("WEB", "Failed to update timezone to %s - rolling back", newConfig.timezone.c_str());
            loadRuntimeConfig(); // memory back to what NVS holds
            sendErrorResponse(request, 502, "Could not set the time zone (time zone lookup failed). Nothing was saved; try again.");
            return;
        }
    }

    // Save to NVS for persistence (config already mutated in-place by applyConfigChanges)
    if (!saveNVSConfig(newConfig))
    {
        LOG_ERROR("WEB", "Failed to save configuration to NVS");
        sendErrorResponse(request, 500, "Failed to save configuration");
        return;
    }

    // Handle dynamic MQTT start/stop
    if (mqttStateChanged)
    {
        if (newConfig.mqttEnabled)
        {
            LOG_NOTICE("WEB", "MQTT enabled - starting client");
            startMQTTClient(true);  // true = immediate connection
        }
        else
        {
            LOG_NOTICE("WEB", "MQTT disabled - stopping client");
            stopMQTTClient();
        }
    }
    else if (mqttSettingsChanged)
    {
        // MQTT settings changed but was already enabled - restart cleanly
        LOG_NOTICE("WEB", "MQTT settings updated - restarting client");
        stopMQTTClient();
        startMQTTClient(true);  // true = immediate reconnection
    }

    // Handle dynamic UnbiddenInk start/stop
    if (unbiddenStateChanged)
    {
        if (newConfig.unbiddenInkEnabled)
        {
            LOG_NOTICE("WEB", "UnbiddenInk enabled - starting scheduler");
            startUnbiddenInk(true);  // true = immediate scheduling for feedback
        }
        else
        {
            LOG_NOTICE("WEB", "UnbiddenInk disabled - stopping scheduler");
            stopUnbiddenInk();
        }
    }
    else if (unbiddenSettingsChanged)
    {
        // UnbiddenInk settings changed but was already enabled - restart cleanly
        LOG_NOTICE("WEB", "UnbiddenInk settings updated - restarting scheduler");
        restartUnbiddenInk();
    }

    // Handle WiFi credential changes requiring restart
    if (wifiCredentialsChanged && !isAPMode())
    {
        LOG_NOTICE("WEB", "WiFi credentials changed - device will restart to apply new settings");

        // Send response with restart flag
        JsonDocument response;
        response["restart"] = true;
        response["reason"] = "wifi_change";
        String jsonResponse;
        serializeJson(response, jsonResponse);
        request->send(200, "application/json", jsonResponse);

        // Schedule restart after response is sent
        delay(2000);  // Give frontend time to show overlay
        LOG_NOTICE("WEB", "Restarting to connect to new WiFi network: %s",
                   newConfig.wifiSSID.c_str());
        ESP.restart();
        return;
    }

    // Handle AP mode restart (existing logic)
    if (isAPMode())
    {
        LOG_NOTICE("WEB", "Device in AP-STA mode - rebooting to connect to new WiFi configuration");
        request->send(200);
        delay(1000);
        ESP.restart();
        return;
    }

    // Normal success response (no restart needed)
    request->send(200);

#if ENABLE_LEDS
    // Reinitialize LED system with new configuration (refresh rate hardcoded to 60 Hz)
    // Heap check inside reinitialize() will catch insufficient memory
    if (!ledEffects().reinitialize(newConfig.ledPin, newConfig.ledCount, newConfig.ledBrightness,
                                    newConfig.ledEffects))
    {
        LOG_ERROR("WEB", "Failed to reinitialize LED system - insufficient heap");
        LOG_ERROR("WEB", "LED configuration saved to NVS but not active until reboot");
        return;
    }

    // Trigger green chase single effect as visual confirmation of successful save
    ledEffects().startEffectCycles("chase_single", 1, CRGB::Green);
#endif
}

// ========================================
// MEMOS API ENDPOINTS
// ========================================

void handleMemosGet(AsyncWebServerRequest *request)
{
    // Create JSON response with all memos
    JsonDocument memosDoc;

    // Get memo values from centralized config system
    const RuntimeConfig &config = getRuntimeConfig();

    memosDoc["memo1"] = config.memos[0];
    memosDoc["memo2"] = config.memos[1];
    memosDoc["memo3"] = config.memos[2];
    memosDoc["memo4"] = config.memos[3];

    // Check for overflow
    if (memosDoc.overflowed())
    {
        LOG_ERROR("MEMOS", "Memos JSON document overflow detected!");
        sendErrorResponse(request, 500, "Memos too large for buffer");
        return;
    }

    // Serialize and send
    String memosString;
    size_t jsonSize = serializeJson(memosDoc, memosString);

    if (jsonSize == 0)
    {
        LOG_ERROR("WEB", "Failed to serialize memos JSON");
        sendErrorResponse(request, 500, "Failed to serialize memos");
        return;
    }

    request->send(200, "application/json", memosString);
}

void handleMemosPost(AsyncWebServerRequest *request)
{
    extern String getRequestBody(AsyncWebServerRequest * request);

    // Get request body
    String body = getRequestBody(request);
    if (body.length() == 0)
    {
        sendErrorResponse(request, 400, "No JSON body provided");
        return;
    }

    // Parse JSON
    JsonDocument memosDoc;
    DeserializationError error = deserializeJson(memosDoc, body);
    if (error)
    {
        LOG_ERROR("WEB", "Failed to parse memos JSON: %s", error.c_str());
        sendErrorResponse(request, 400, "Invalid JSON format");
        return;
    }

    // Get current config and update memo fields
    RuntimeConfig currentConfig = getRuntimeConfig();
    const char *memoNames[] = {"memo1", "memo2", "memo3", "memo4"};

    // Update each memo with validation
    for (int i = 0; i < 4; i++)
    {
        if (memosDoc[memoNames[i]].is<const char*>())
        {
            String memoContent = memosDoc[memoNames[i]].as<String>();

            // Validate memo length
            if (memoContent.length() > MEMO_MAX_LENGTH)
            {
                sendErrorResponse(request, 400,
                                  String("Memo ") + String(i + 1) + " exceeds maximum length of " + String(MEMO_MAX_LENGTH) + " characters");
                return;
            }

            currentConfig.memos[i] = memoContent;
        }
    }

    // Save updated config to NVS through centralized system
    if (!saveNVSConfig(currentConfig))
    {
        LOG_ERROR("WEB", "Failed to save memo configuration to NVS");
        sendErrorResponse(request, 500, "Failed to save memo configuration");
        return;
    }

    // Update runtime config
    setRuntimeConfig(currentConfig);

    request->send(200);
    LOG_NOTICE("WEB", "All memos saved successfully");
}

void handleSetupPost(AsyncWebServerRequest *request)
{
    extern String getRequestBody(AsyncWebServerRequest * request);

    // Get request body
    String body = getRequestBody(request);
    if (body.length() == 0)
    {
        LOG_ERROR("WEB", "Setup request body is empty");
        sendErrorResponse(request, 400, "Request body is empty");
        return;
    }

    // Parse JSON - minimal buffer since setup only has device config
    JsonDocument doc;

    DeserializationError error = deserializeJson(doc, body);
    if (error)
    {
        LOG_ERROR("WEB", "Setup JSON deserialization failed: %s", error.c_str());
        sendValidationError(request, ValidationResult(false, "Invalid JSON format: " + String(error.c_str())));
        return;
    }

    // Minimal validation - only require device section for setup
    if (!doc["device"].is<JsonObject>())
    {
        sendValidationError(request, ValidationResult(false, "Missing required section: device"));
        return;
    }

    String currentTimezone = getRuntimeConfig().timezone;

    // Required fields (password may be empty for an open network)
    JsonObject device = doc["device"];
    if (!device["owner"].is<const char*>() || !device["timezone"].is<const char*>())
    {
        sendValidationError(request, ValidationResult(false, "Missing required device configuration fields (owner, timezone)"));
        return;
    }
    if (!device["wifi"].is<JsonObject>() || !device["wifi"]["ssid"].is<const char*>() || !device["wifi"]["password"].is<const char*>())
    {
        sendValidationError(request, ValidationResult(false, "Missing required WiFi configuration (ssid, password)"));
        return;
    }

    // Reshape into the registry layout and validate it there, so setup accepts
    // exactly what POST /api/config accepts
    JsonDocument registryDoc;
    JsonObject regDevice = registryDoc["device"].to<JsonObject>();
    regDevice["owner"] = device["owner"];
    regDevice["timezone"] = device["timezone"];
    const char *pinFields[] = {"printerTxPin", "printerRxPin", "printerDtrPin"};
    for (const char *pinField : pinFields)
    {
        if (!device[pinField].isNull())
        {
            regDevice[pinField] = device[pinField];
        }
    }
    JsonObject regWifi = registryDoc["wifi"].to<JsonObject>();
    regWifi["ssid"] = device["wifi"]["ssid"];
    regWifi["password"] = device["wifi"]["password"];

    String errorMsg;
    if (!ConfigManager::instance().applyConfigChanges(registryDoc.as<JsonObject>(), errorMsg))
    {
        sendValidationError(request, ValidationResult(false, errorMsg));
        return;
    }

    const RuntimeConfig &newConfig = getRuntimeConfig();

    // Time zone first (setup normally runs in AP mode, where there is no internet
    // to look it up: then it is saved and maintainTimezone() applies it later)
    if (currentTimezone != newConfig.timezone && !isAPMode())
    {
        if (!updateTimezone(newConfig.timezone))
        {
            LOG_WARNING("WEB", "Setup: failed to update timezone to %s - rolling back", newConfig.timezone.c_str());
            loadRuntimeConfig();
            sendErrorResponse(request, 502, "Could not set the time zone (time zone lookup failed). Nothing was saved; try again.");
            return;
        }
    }

    // Save to NVS for persistence
    if (!saveNVSConfig(newConfig))
    {
        LOG_ERROR("WEB", "Failed to save setup configuration to NVS");
        sendErrorResponse(request, 500, "Failed to save configuration");
        return;
    }

    LOG_NOTICE("WEB", "Setup configuration saved successfully");

    request->send(200);

    // In AP-STA mode, reboot after short delay to connect to new WiFi
    if (isAPMode())
    {
        LOG_NOTICE("WEB", "Device in AP-STA mode - rebooting to connect to new WiFi configuration");
        // Use async callback instead of blocking delay
        static WiFiEventId_t eventId = WiFi.onEvent([](WiFiEvent_t event, WiFiEventInfo_t info)
                                                    { ESP.restart(); }, ARDUINO_EVENT_WIFI_AP_STOP);

        // Schedule restart in next loop iteration
        WiFi.mode(WIFI_STA); // This will trigger AP stop and restart
    }
}

void handleSetupGet(AsyncWebServerRequest *request)
{
    // Create minimal configuration document for setup - only what's needed for initial configuration
    JsonDocument setupDoc;

    // Device section with minimal defaults
    JsonObject device = setupDoc["device"].to<JsonObject>();
    device["owner"] = "";                 // Always blank in setup mode
    device["timezone"] = defaultTimezone; // Default from config.h

    // WiFi section with blanks for user input
    JsonObject wifi = device["wifi"].to<JsonObject>();
    wifi["ssid"] = "";
    wifi["password"] = "";

    // Optional printer settings with current runtime config defaults
    const RuntimeConfig &config = getRuntimeConfig();
    device["printerTxPin"] = config.printerTxPin;
    device["printerRxPin"] = config.printerRxPin;
    device["printerDtrPin"] = config.printerDtrPin;

    // Minimal GPIO info for the printer pin selector
    JsonObject gpio = setupDoc["gpio"].to<JsonObject>();
    JsonArray safePins = gpio["safePins"].to<JsonArray>();
    JsonObject pinDescriptions = gpio["pinDescriptions"].to<JsonObject>();

    // Only include safe pins for setup
    for (int i = 0; i < BOARD_GPIO_MAP_SIZE; i++)
    {
        int pin = BOARD_GPIO_MAP[i].pin;
        if (isSafeGPIO(pin))
        {
            safePins.add(pin);
            pinDescriptions[String(pin)] = BOARD_GPIO_MAP[i].description;
        }
    }

    String response;
    serializeJson(setupDoc, response);

    request->send(200, "application/json", response);
}

void handleTestMQTT(AsyncWebServerRequest *request)
{
    extern String getRequestBody(AsyncWebServerRequest * request);

    // Get request body
    String body = getRequestBody(request);
    if (body.length() == 0)
    {
        LOG_ERROR("WEB", "MQTT test request body is empty");
        sendErrorResponse(request, 400, "Request body is empty");
        return;
    }

    // Parse JSON - small buffer for test data
    JsonDocument doc;

    DeserializationError error = deserializeJson(doc, body);
    if (error)
    {
        LOG_ERROR("WEB", "MQTT test JSON deserialization failed: %s", error.c_str());
        sendValidationError(request, ValidationResult(false, "Invalid JSON format: " + String(error.c_str())));
        return;
    }

    // Extract test parameters
    if (!doc["server"].is<const char*>() || !doc["port"].is<int>() || !doc["username"].is<const char*>())
    {
        sendValidationError(request, ValidationResult(false, "Missing required MQTT test fields (server, port, username)"));
        return;
    }

    String server = doc["server"];
    int port = doc["port"];
    String username = doc["username"];
    String password = doc["password"] | "";

    if (!MQTTManager::isValidServerName(server) || port < 1 || port > 65535 || username.length() > 100 || password.length() > 100)
    {
        sendValidationError(request, ValidationResult(false, "Invalid MQTT test parameters"));
        return;
    }

    // No password in the request: use the stored one, but only to test the
    // stored broker and user, so it can never be sent to another server
    if (password.length() == 0)
    {
        const RuntimeConfig &config = getRuntimeConfig();
        if (!server.equalsIgnoreCase(config.mqttServer) || port != config.mqttPort || username != config.mqttUsername)
        {
            sendValidationError(request, ValidationResult(false, "Password required when testing a different server, port or username"));
            return;
        }
        password = config.mqttPassword;
    }

    // Build test credentials struct
    MQTTTestCredentials testCreds;
    testCreds.server = server;
    testCreds.port = port;
    testCreds.username = username;
    testCreds.password = password;

    // Use MQTTManager singleton to test connection
    // This is thread-safe and properly handles state save/restore
    String errorMsg;
    bool success = MQTTManager::instance().testConnection(testCreds, errorMsg);

    // Build response
    JsonDocument response;

    if (success)
    {
        response["success"] = true;
        response["message"] = "Successfully connected to MQTT broker";

        String responseStr;
        serializeJson(response, responseStr);

        request->send(200, "application/json", responseStr);
    }
    else
    {
        LOG_WARNING("WEB", "MQTT test connection failed: %s", errorMsg.c_str());
        sendErrorResponse(request, 400, errorMsg);
    }
}

void handleTestChatGPT(AsyncWebServerRequest *request)
{
    extern String getRequestBody(AsyncWebServerRequest * request);

    // Read body
    String body = getRequestBody(request);
    if (body.length() == 0)
    {
        sendErrorResponse(request, 400, "Request body is empty");
        return;
    }

    JsonDocument doc;
    DeserializationError err = deserializeJson(doc, body);
    if (err)
    {
        sendValidationError(request, ValidationResult(false, "Invalid JSON format: " + String(err.c_str())));
        return;
    }

    if (!doc["token"].is<const char *>())
    {
        sendValidationError(request, ValidationResult(false, "Missing required field 'token'"));
        return;
    }

    String token = doc["token"].as<String>();
    token.trim();
    if (token.length() == 0)
    {
        sendValidationError(request, ValidationResult(false, "API token cannot be blank"));
        return;
    }
    if (token.length() > 300)
    {
        sendValidationError(request, ValidationResult(false, "API token too long"));
        return;
    }
    if (!isValidApiKey(token))
    {
        sendValidationError(request, ValidationResult(false, "API token may contain only printable characters with no spaces"));
        return;
    }

    // Build bearer and call models endpoint
    String bearer = String("Bearer ") + token;
    String response = fetchFromAPIWithBearer(chatgptApiTestEndpoint, bearer, apiUserAgent, 6000);

    JsonDocument out;
    if (response.length() > 0)
    {
        out["success"] = true;
        String resp;
        serializeJson(out, resp);
        request->send(200, "application/json", resp);
    }
    else
    {
        sendErrorResponse(request, 502, "Invalid API key or network error");
    }
}
