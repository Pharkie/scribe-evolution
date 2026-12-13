// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "api_config_handlers.h"
#include "api_handlers.h"
#include "config_field_registry.h"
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
#include <core/system_health.h>
#include <content/unbidden_ink.h>
#include <content/ai_provider_factory.h>
#include <hardware/hardware_buttons.h>
#include <leds/LedEffects.h>
#include <FastLED.h>
#include <ArduinoJson.h>
#include <LittleFS.h>
#include <Preferences.h>
#include <core/worker.h>
#include <config/system_constants.h>
#include <memory>

void handleConfigGet(AsyncWebServerRequest *request)
{
    if (isRateLimited())
    {
        JsonDocument errorResponse;
        errorResponse["error"] = getRateLimitReason();

        String errorString;
        serializeJson(errorResponse, errorString);
        request->send(429, "application/json", errorString);
        return;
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
    device["printTracking"] = true;
    device["memoRevisionChecks"] = true;
    device["printerId"] = getPrinterId();
    device["settingsRevision"] = config.settingsRevision;
    device["timezone"] = config.timezone;

    // Move maxCharacters from validation to device section
    device["maxCharacters"] = config.maxCharacters;

    // Add runtime device information
    device["firmwareVersion"] = getFirmwareVersion();
    device["chipModel"] = ESP.getChipModel();
    device["bootTime"] = getDeviceBootTime();
    device["mdns"] = String(getMdnsHostname().c_str()) + ".local";
    device["ipAddress"] = WiFi.localIP().toString();
    device["printerName"] = getLocalPrinterName().c_str();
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
    wifi["fallbackApMdns"] = String(getMdnsHostname().c_str()) + ".local";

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

    // The providers and models the firmware accepts (the same lists
    // AIProviderFactory::isModelSupported() checks), so the page offers only
    // what a save will take. "id" is the value of aiProvider.
    JsonArray providers = unbiddenInk["aiProviders"].to<JsonArray>();
    const AIProviderType providerTypes[] = {AIProviderType::OPENAI, AIProviderType::ANTHROPIC, AIProviderType::GOOGLE};
    for (AIProviderType type : providerTypes)
    {
        std::unique_ptr<AIProvider> provider(AIProviderFactory::createProvider(type));
        String id = provider->getName();
        id.toLowerCase();
        JsonObject entry = providers.add<JsonObject>();
        entry["id"] = id;
        entry["name"] = provider->getName();
        JsonArray models = entry["models"].to<JsonArray>();
        int count = 0;
        const char **names = provider->getSupportedModels(count);
        for (int i = 0; i < count; i++)
        {
            models.add(names[i]);
        }
    }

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

    // LEDs configuration - top-level section matching settings.html
    JsonObject leds = configDoc["leds"].to<JsonObject>();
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
    rainbow["colors"].to<JsonArray>(); // Rainbow uses no colours

    // Knight Rider defaults
    JsonObject knightRider = effectDefaults["knight_rider"].to<JsonObject>();
    knightRider["speed"] = 50;
    knightRider["intensity"] = 50;
    knightRider["cycles"] = DEFAULT_LED_EFFECT_CYCLES;
    JsonArray knightRiderColors = knightRider["colors"].to<JsonArray>();
    knightRiderColors.add(config.ledEffects.knightRider.defaultColor);

    // Every pin is hard-wired on this board: the pages show them as text and
    // POST refuses them
    configDoc["pinsFixed"] = true;
    device["statusLedPin"] = statusLEDPin;

    // Check if JSON document has overflowed before serialization
    if (configDoc.overflowed())
    {
        LOG_ERROR("WEB", "Config JSON document overflowed");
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

// A conditional save applies only to the snapshot the client reviewed.
static bool takeRevision(AsyncWebServerRequest *request, JsonObject jsonObj, String &expectedRevision)
{
    if (jsonObj["ifSettingsRevision"].is<JsonVariant>())
    {
        JsonString revision = jsonObj["ifSettingsRevision"].as<JsonString>();
        if (revision.isNull() || revision.size() != 16 || strlen(revision.c_str()) != 16)
        {
            sendErrorResponse(request, 400, "Invalid settings revision");
            return false;
        }
        expectedRevision = revision.c_str();
        jsonObj.remove("ifSettingsRevision");
    }
    return true;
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
    String expectedRevision;
    if (!takeRevision(request, jsonObj, expectedRevision)) return;
    dropEmptySecrets(jsonObj);
    String secretError = checkSecretsFollowTarget(jsonObj, currentConfig);
    if (secretError.length() > 0)
    {
        sendValidationError(request, ValidationResult(false, secretError));
        return;
    }

    // Validate on a private copy first: no side effects, and it tells the
    // time zone step what would be saved
    std::unique_ptr<RuntimeConfig> candidate(new RuntimeConfig(currentConfig));
    String errorMsg;
    if (!ConfigManager::applyJsonToConfig(*candidate, jsonObj, errorMsg))
    {
        sendValidationError(request, ValidationResult(false, errorMsg));
        return;
    }

    candidate.reset();

    // Save: a fresh copy of the current settings, changed, stored, then made
    // current. This request's ConfigScope moves to the new settings.
    int saveStatus = ConfigManager::instance().applyConfigChanges(
        jsonObj, errorMsg, expectedRevision.length() ? expectedRevision.c_str() : nullptr);
    if (saveStatus != 200)
    {
        sendErrorResponse(request, saveStatus, errorMsg);
        return;
    }
    const RuntimeConfig &newConfig = getRuntimeConfig();

    // A changed time zone is applied after the save. The registry already
    // refused an unknown name, so this finds its rule; it needs no network.
    if (currentTimezone != newConfig.timezone)
    {
        LOG_NOTICE("WEB", "Time zone changed from %s to %s",
                   currentTimezone.c_str(), newConfig.timezone.c_str());
        updateTimezone(newConfig.timezone);
    }

    // Check change states after the save (against the values captured before)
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


    // MQTT changes are requests: loop applies them on its next pass that gets
    // the MQTT lock, so a publish holding it cannot make a change get lost
    if (mqttStateChanged)
    {
        if (newConfig.mqttEnabled)
        {
            LOG_NOTICE("WEB", "MQTT enabled - requesting start");
            requestMQTTStart();
        }
        else
        {
            LOG_NOTICE("WEB", "MQTT disabled - requesting stop");
            requestMQTTStop();
        }
    }
    else if (mqttSettingsChanged)
    {
        // MQTT settings changed but was already enabled - restart cleanly
        LOG_NOTICE("WEB", "MQTT settings updated - requesting restart");
        requestMQTTRestart();
    }

    // Handle dynamic UnbiddenInk start/stop (startUnbiddenInk refuses in safe mode)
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
        LOG_NOTICE("WEB", "WiFi settings changed: restarting in 2 s to join '%s'", newConfig.wifiSSID.c_str());

        // Send response with restart flag
        JsonDocument response;
        response["restart"] = true;
        response["reason"] = "wifi_change";
        String jsonResponse;
        serializeJson(response, jsonResponse);
        request->send(200, "application/json", jsonResponse);

        // From its own task, so this handler returns and the response goes out;
        // the delay gives the page time to show its restart overlay
        scheduleRestart(wifiChangeRestartDelayMs, "wifi change");
        return;
    }

    // Saved from setup mode: restart to join the network
    if (isAPMode())
    {
        request->send(200);
        scheduleRestart(setupSavedRestartDelayMs, "settings saved in setup mode");
        return;
    }

    // Normal success response (no restart needed)
    request->send(200);

    // Safe mode never starts the strip: the settings apply after the restart
    if (isSafeMode())
    {
        LOG_NOTICE("WEB", "Safe mode: LED settings saved, strip not started");
        return;
    }

    // Reinitialize LED system with new configuration (refresh rate hardcoded to 60 Hz)
    // Heap check inside reinitialize() will catch insufficient memory
    if (!ledEffects().reinitialize(newConfig.ledPin, newConfig.ledCount, newConfig.ledBrightness,
                                    newConfig.ledEffects))
    {
        // Expected after a count or pin change: the strip's buffer only grows at boot
        LOG_WARNING("WEB", "LED settings saved, active after reboot (heap %u free)",
                    (unsigned int)ESP.getFreeHeap());
        return;
    }

    // Trigger green chase single effect as visual confirmation of successful save
    ledEffects().startEffectCycles("chase_single", 1, CRGB::Green);
}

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
        LOG_ERROR("WEB", "Memos JSON document overflowed");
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

    String expectedRevision;
    if (!takeRevision(request, memosDoc.as<JsonObject>(), expectedRevision)) return;

    // Validate every memo sent before saving any
    const char *memoNames[] = {"memo1", "memo2", "memo3", "memo4"};
    for (int i = 0; i < MEMO_COUNT; i++)
    {
        if (memosDoc[memoNames[i]].is<const char*>() && strlen(memosDoc[memoNames[i]].as<const char *>()) > MEMO_MAX_LENGTH)
        {
            sendErrorResponse(request, 400,
                              String("Memo ") + String(i + 1) + " exceeds maximum length of " + String(MEMO_MAX_LENGTH) + " characters");
            return;
        }
    }

    String errorMsg;
    int saveStatus = ConfigManager::instance().update(
        [&memosDoc, &memoNames](RuntimeConfig &config, String &) {
            for (int i = 0; i < MEMO_COUNT; i++)
            {
                if (memosDoc[memoNames[i]].is<const char*>())
                {
                    config.memos[i] = memosDoc[memoNames[i]].as<String>();
                }
            }
            return true;
        },
        errorMsg, expectedRevision.length() ? expectedRevision.c_str() : nullptr);
    if (saveStatus != 200)
    {
        sendErrorResponse(request, saveStatus, errorMsg);
        return;
    }

    request->send(200);
    LOG_NOTICE("WEB", "Memos saved");
}

void handleSetupPost(AsyncWebServerRequest *request)
{
    extern String getRequestBody(AsyncWebServerRequest * request);

    // Limited even in setup mode, where anyone on the setup network can post
    if (isRateLimitedInAnyMode())
    {
        sendRateLimitResponse(request);
        return;
    }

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
    JsonObject regWifi = registryDoc["wifi"].to<JsonObject>();
    regWifi["ssid"] = device["wifi"]["ssid"];
    regWifi["password"] = device["wifi"]["password"];

    // Validate on a private copy first (no side effects)
    JsonObject registryObj = registryDoc.as<JsonObject>();
    std::unique_ptr<RuntimeConfig> candidate(new RuntimeConfig(getRuntimeConfig()));
    String errorMsg;
    if (!ConfigManager::applyJsonToConfig(*candidate, registryObj, errorMsg))
    {
        sendValidationError(request, ValidationResult(false, errorMsg));
        return;
    }

    candidate.reset();

    int saveStatus = ConfigManager::instance().applyConfigChanges(registryObj, errorMsg);
    if (saveStatus != 200)
    {
        sendErrorResponse(request, saveStatus, errorMsg);
        return;
    }

    LOG_NOTICE("WEB", "Setup saved");

    // The registry refused an unknown name above; the rule is built in, so
    // this works in AP mode too
    if (currentTimezone != getRuntimeConfig().timezone)
    {
        updateTimezone(getRuntimeConfig().timezone);
    }

    request->send(200);

    // In setup mode, restart to join the new network once the response is out
    if (isAPMode())
    {
        scheduleRestart(setupSavedRestartDelayMs, "setup saved");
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

    if (!MQTTManager::isValidServerName(server) || port < 1 || port > 65535 || username.length() > cfgMaxMqttUserLength || password.length() > cfgMaxMqttPasswordLength)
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

    if (success)
    {
        request->send(200);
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

    // No token: test the key the device holds (it never leaves the device)
    String token;
    if (doc["token"].isNull())
    {
        token = getRuntimeConfig().chatgptApiToken;
        if (token.length() == 0)
        {
            sendValidationError(request, ValidationResult(false, "No OpenAI API key is saved"));
            return;
        }
    }
    else if (!doc["token"].is<const char *>())
    {
        sendValidationError(request, ValidationResult(false, "Field 'token' must be a string"));
        return;
    }
    else
    {
        token = doc["token"].as<String>();
    }
    token.trim();
    if (token.length() == 0)
    {
        sendValidationError(request, ValidationResult(false, "API token cannot be blank"));
        return;
    }
    if (token.length() > cfgMaxApiKeyLength)
    {
        sendValidationError(request, ValidationResult(false, "API token too long"));
        return;
    }
    if (!isValidApiKey(token))
    {
        sendValidationError(request, ValidationResult(false, "API token may contain only printable characters with no spaces"));
        return;
    }

    // The worker calls the models endpoint; the page polls GET /api/jobs/{id}
    uint32_t jobId = submitWebJob(WorkKind::AI_TEST, ContentActionType::UNKNOWN, token);
    if (jobId == 0)
    {
        sendErrorResponse(request, 503, "Busy: too many requests waiting, try again shortly");
        return;
    }
    request->send(202, "application/json", String("{\"job\":") + String(jobId) + "}");
}
