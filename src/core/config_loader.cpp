// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "config_loader.h"
#include <content/ai_provider_factory.h>
#include <config/config.h>
#include "nvs_keys.h"
#include "logging.h"
#include "ManagerLock.h"
#include <Preferences.h>
#include <nvs_flash.h>
#include <esp_err.h>
#include <atomic>
#include <web/config_field_registry.h>

#include "led_config_loader.h"

// NVS configuration constants
static const char *NVS_NAMESPACE = "scribe-app";

// Settings slots (see ConfigScope in config_loader.h). g_slotMux guards the
// pin counts, retiredAt and g_current; never log or allocate inside it.
static const int configSlotCount = 3;
static RuntimeConfig g_slots[configSlotCount];
static uint8_t g_slotPins[configSlotCount] = {};
static uint32_t g_slotRetiredAt[configSlotCount] = {}; // millis() when it stopped being current; 0 = never current
static int g_current = 0;
static portMUX_TYPE g_slotMux = portMUX_INITIALIZER_UNLOCKED;
static std::atomic<uint32_t> g_unscopedReads{0};

// Each task's pin: the slot it reads and how many scopes it has open. A fixed
// table keyed by task handle, not thread_local: ESP-IDF copies the whole
// thread-local segment onto every task's stack, the 1 KB IPC tasks' included
// (see the thread_local rule in the root CLAUDE.md). An entry is free while
// depth is 0. Tasks that open a ConfigScope: the async web server task
// (guardedHandler), loopTask (setup, then each loop pass), the worker (each
// job), the printer task (each job) and the esp-mqtt task (each event); the
// rest is margin. A full table is a programming error: abort.
struct ConfigPin
{
    TaskHandle_t task;
    int8_t slot;
    uint16_t depth;
};
static const int configPinTableSize = 8;
static ConfigPin g_pins[configPinTableSize] = {};

// This task's open entry, or nullptr. Only the owning task writes its entry's
// task field while depth > 0, so another task's read cannot match by mistake.
static ConfigPin *findOwnPin(TaskHandle_t me)
{
    for (int i = 0; i < configPinTableSize; i++)
    {
        if (g_pins[i].depth > 0 && g_pins[i].task == me)
        {
            return &g_pins[i];
        }
    }
    return nullptr;
}

static_assert(sizeof(RuntimeConfig) * configSlotCount < 6144, "Three settings slots must stay under 6 KB of static RAM");

bool g_configLoaded = false;

static void fillDefaultConfig(RuntimeConfig &config);

ConfigScope::ConfigScope()
{
    TaskHandle_t me = xTaskGetCurrentTaskHandle();
    bool full = false;
    portENTER_CRITICAL(&g_slotMux);
    ConfigPin *pin = findOwnPin(me);
    if (pin != nullptr)
    {
        pin->depth++; // An outer scope already pins a slot
    }
    else
    {
        for (int i = 0; i < configPinTableSize && pin == nullptr; i++)
        {
            if (g_pins[i].depth == 0)
            {
                pin = &g_pins[i];
            }
        }
        if (pin == nullptr)
        {
            full = true;
        }
        else
        {
            pin->task = me;
            pin->slot = g_current;
            pin->depth = 1;
            g_slotPins[g_current]++;
        }
    }
    portEXIT_CRITICAL(&g_slotMux);
    if (full)
    {
        LOG_ERROR("CONFIG", "All %d settings pin entries are in use: raise configPinTableSize", configPinTableSize);
        abort();
    }
}

ConfigScope::~ConfigScope()
{
    TaskHandle_t me = xTaskGetCurrentTaskHandle();
    portENTER_CRITICAL(&g_slotMux);
    ConfigPin *pin = findOwnPin(me);
    if (pin != nullptr && --pin->depth == 0)
    {
        g_slotPins[pin->slot]--;
        pin->task = nullptr;
    }
    portEXIT_CRITICAL(&g_slotMux);
}

// Singleton instance (Meyer's singleton - thread-safe in C++11+)
ConfigManager& ConfigManager::instance() {
    static ConfigManager instance;
    return instance;
}

// Constructor
ConfigManager::ConfigManager() {
    // Mutex created in begin()
}

// Initialize (must be called in setup)
void ConfigManager::begin() {
    if (initialized) {
        return;
    }

    writerMutex = xSemaphoreCreateMutex();
    if (writerMutex == nullptr) {
        LOG_ERROR("CONFIG", "Failed to create the settings writer mutex");
        return;
    }

    LOG_NOTICE("CONFIG", "Settings: %d slots of %u bytes", configSlotCount, (unsigned)sizeof(RuntimeConfig));
    initialized = true;
}

// A slot no task pins, not current, and out of use for configSlotReuseGraceMs
// (an unscoped reader may still hold a reference to it). Writer mutex held.
int ConfigManager::takeFreeSlot()
{
    uint32_t now = millis();
    int found = -1;
    portENTER_CRITICAL(&g_slotMux);
    for (int i = 0; i < configSlotCount; i++)
    {
        if (i != g_current && g_slotPins[i] == 0 &&
            (g_slotRetiredAt[i] == 0 || now - g_slotRetiredAt[i] >= configSlotReuseGraceMs))
        {
            found = i;
            break;
        }
    }
    portEXIT_CRITICAL(&g_slotMux);
    return found;
}

// Make `slot` current. A caller inside a ConfigScope moves its pin with it,
// so it reads what it just saved. Writer mutex held.
void ConfigManager::publishSlot(int slot)
{
    snprintf(g_slots[slot].settingsRevision, sizeof(g_slots[slot].settingsRevision),
             "%08x%08x", (unsigned)esp_random(), (unsigned)esp_random());
    uint32_t now = millis();
    portENTER_CRITICAL(&g_slotMux);
    g_slotRetiredAt[g_current] = now == 0 ? 1 : now;
    g_slotRetiredAt[slot] = 0;
    g_current = slot;
    ConfigPin *pin = findOwnPin(xTaskGetCurrentTaskHandle());
    if (pin != nullptr)
    {
        g_slotPins[pin->slot]--;
        pin->slot = slot;
        g_slotPins[slot]++;
    }
    portEXIT_CRITICAL(&g_slotMux);
    g_configLoaded = true;
}

// Every pin on RevA is hard-wired: the config carries the board's pins so
// readers need not know that, but they are never loaded from or saved to NVS
static void applyBoardPins(RuntimeConfig &config)
{
    config.printerTxPin = BOARD_PRINTER_TX_PIN;
    config.printerRxPin = BOARD_PRINTER_RX_PIN;
    config.printerDtrPin = BOARD_PRINTER_DTR_PIN;
    for (int i = 0; i < numHardwareButtons; i++)
    {
        config.buttonGpios[i] = BOARD_BUTTON_PINS[i];
    }
    config.ledPin = BOARD_LED_STRIP_PIN;
}

// Helper function to validate and get string from NVS with fallback - saves default if missing
String getNVSString(Preferences &prefs, const char *key, const String &defaultValue, int maxLength)
{
    if (!prefs.isKey(key))
    {
        LOG_NOTICE("CONFIG", "NVS key '%s' missing - saving default value", key);
        prefs.putString(key, defaultValue);
        return defaultValue;
    }
    String result = prefs.getString(key, defaultValue);

    // The web API enforces the length limits when a value is saved. A longer value here
    // was stored by other means; keep it as the owner set it (never swap in a default)
    if (result.length() > maxLength)
    {
        LOG_WARNING("CONFIG", "NVS key '%s' value is longer than the usual limit (%u > %d) - keeping it", key, result.length(), maxLength);
    }

    // An empty stored value is a valid choice (the owner cleared the setting)
    return result;
} // Helper function to validate and get int from NVS with fallback - saves default if missing
int getNVSInt(Preferences &prefs, const char *key, int defaultValue, int minVal = INT_MIN, int maxVal = INT_MAX)
{
    if (!prefs.isKey(key))
    {
        LOG_NOTICE("CONFIG", "NVS key '%s' missing - saving default value: %d", key, defaultValue);
        prefs.putInt(key, defaultValue);
        return defaultValue;
    }

    int value = prefs.getInt(key, defaultValue);
    if (value < minVal || value > maxVal)
    {
        LOG_WARNING("CONFIG", "Invalid NVS value for %s: %d, using and saving default: %d", key, value, defaultValue);
        prefs.putInt(key, defaultValue);
        return defaultValue;
    }
    return value;
}

// Helper function to validate and get bool from NVS with fallback - saves default if missing
bool getNVSBool(Preferences &prefs, const char *key, bool defaultValue)
{
    if (!prefs.isKey(key))
    {
        LOG_NOTICE("CONFIG", "NVS key '%s' missing - saving default value: %s", key, defaultValue ? "true" : "false");
        prefs.putBool(key, defaultValue);
        return defaultValue;
    }
    return prefs.getBool(key, defaultValue);
}

// Helper function to validate and get float from NVS with fallback - saves default if missing
float getNVSFloat(Preferences &prefs, const char *key, float defaultValue, float minVal, float maxVal)
{
    if (!prefs.isKey(key))
    {
        LOG_NOTICE("CONFIG", "NVS key '%s' missing - saving default value: %.2f", key, defaultValue);
        prefs.putFloat(key, defaultValue);
        return defaultValue;
    }
    float value = prefs.getFloat(key, defaultValue);
    if (!(value >= minVal && value <= maxVal)) // also catches NaN
    {
        LOG_WARNING("CONFIG", "Invalid NVS value for %s: %.2f, using and saving default: %.2f", key, value, defaultValue);
        prefs.putFloat(key, defaultValue);
        return defaultValue;
    }
    return value;
}

// Public method: loadRuntimeConfig (thread-safe)
bool ConfigManager::loadRuntimeConfig()
{
    if (!initialized) {
        LOG_ERROR("CONFIG", "ConfigManager not initialized - call begin() first!");
        return false;
    }

    ManagerLock lock(writerMutex, "CONFIG", configWriterLockTimeoutMs);
    if (!lock.isLocked()) {
        LOG_ERROR("CONFIG", "Settings writer lock busy: settings not loaded");
        return false;
    }

    int slot = takeFreeSlot();
    if (slot < 0) {
        LOG_ERROR("CONFIG", "No free settings slot: settings not loaded");
        return false;
    }

    // Load configuration from NVS (with auto-initialization of missing keys)
    bool success = true;
    if (!loadNVSConfigInternal(g_slots[slot]))
    {
        LOG_ERROR("CONFIG", "Failed to load from NVS, using defaults");
        success = false;
        fillDefaultConfig(g_slots[slot]);
    }
    publishSlot(slot);
    LOG_NOTICE("CONFIG", "Settings loaded from %s", success ? "NVS" : "defaults");
    return success;
}

// Internal helper: loadNVSConfigInternal (writer mutex already held)
bool ConfigManager::loadNVSConfigInternal(RuntimeConfig &config)
{
    Preferences prefs;

    // Open in write mode since our helper functions need to save defaults for missing keys
    if (!prefs.begin(NVS_NAMESPACE, false))
    {
        LOG_ERROR("CONFIG", "Failed to open NVS namespace: %s", NVS_NAMESPACE);
        return false;
    }

    // Pins are the board's (fixed on RevA): pin keys an older firmware stored
    // are removed, never read
    for (const char *legacyKey : NVS_LEGACY_PIN_KEYS)
    {
        if (prefs.isKey(legacyKey))
        {
            prefs.remove(legacyKey);
        }
    }

    // Load device configuration
    config.deviceOwner = getNVSString(prefs, NVS_DEVICE_OWNER, defaultDeviceOwner, cfgMaxOwnerLength);
    config.timezone = getNVSString(prefs, NVS_DEVICE_TIMEZONE, defaultTimezone, cfgMaxTimezoneLength);

    applyBoardPins(config);

    // Load WiFi configuration
    config.wifiSSID = getNVSString(prefs, NVS_WIFI_SSID, defaultWifiSSID, cfgMaxSsidLength);
    config.wifiPassword = getNVSString(prefs, NVS_WIFI_PASSWORD, defaultWifiPassword, cfgMaxWifiPasswordLength);
    config.wifiConnectTimeoutMs = wifiConnectTimeoutMs; // Runtime-only constant from system_constants.h

    // Load MQTT configuration (write default if missing)
    config.mqttEnabled = getNVSBool(prefs, NVS_MQTT_ENABLED, defaultMqttEnabled);
    config.mqttServer = getNVSString(prefs, NVS_MQTT_SERVER, defaultMqttServer, mqttMaxServerLength);
    config.mqttPort = getNVSInt(prefs, NVS_MQTT_PORT, defaultMqttPort, 1, 65535);
    config.mqttUsername = getNVSString(prefs, NVS_MQTT_USERNAME, defaultMqttUsername, cfgMaxMqttUserLength);
    config.mqttPassword = getNVSString(prefs, NVS_MQTT_PASSWORD, defaultMqttPassword, cfgMaxMqttPasswordLength);

    // Load API configuration (non-user configurable APIs remain as constants)
    config.jokeAPI = jokeAPI;
    config.quoteAPI = quoteAPI;
    config.triviaAPI = triviaAPI;
    config.newsAPI = newsAPI;
    config.chatgptApiToken = getNVSString(prefs, NVS_CHATGPT_TOKEN, defaultChatgptApiToken, cfgMaxApiKeyLength);
    config.anthropicApiKey = getNVSString(prefs, NVS_ANTHROPIC_KEY, defaultAnthropicApiKey, cfgMaxApiKeyLength);
    config.googleApiKey = getNVSString(prefs, NVS_GOOGLE_KEY, defaultGoogleApiKey, cfgMaxApiKeyLength);
    config.aiProvider = getNVSString(prefs, NVS_AI_PROVIDER, defaultAiProvider, cfgMaxAiProviderLength);
    config.aiModel = getNVSString(prefs, NVS_AI_MODEL, defaultAiModel, cfgMaxAiModelLength);
    config.aiTemperature = getNVSFloat(prefs, NVS_AI_TEMPERATURE, defaultAiTemperature, 0.0f, 2.0f);
    config.aiMaxTokens = getNVSInt(prefs, NVS_AI_MAX_TOKENS, defaultAiMaxTokens, 50, 500);
    config.chatgptApiEndpoint = chatgptApiEndpoint;
    config.anthropicApiEndpoint = anthropicApiEndpoint;
    config.googleApiEndpoint = googleApiEndpoint;

    // Load validation configuration (hardcoded from config.h)
    config.maxCharacters = maxCharacters;

    // Load Unbidden Ink settings
    config.unbiddenInkEnabled = getNVSBool(prefs, NVS_UNBIDDEN_ENABLED, defaultEnableUnbiddenInk);
    config.unbiddenInkStartHour = getNVSInt(prefs, NVS_UNBIDDEN_START_HOUR, defaultUnbiddenInkStartHour, 0, 24);
    config.unbiddenInkEndHour = getNVSInt(prefs, NVS_UNBIDDEN_END_HOUR, defaultUnbiddenInkEndHour, 0, 24);
    config.unbiddenInkFrequencyMinutes = getNVSInt(prefs, NVS_UNBIDDEN_FREQUENCY, defaultUnbiddenInkFrequencyMinutes, minUnbiddenInkFrequencyMinutes, maxUnbiddenInkFrequencyMinutes);
    config.unbiddenInkPrompt = getNVSString(prefs, NVS_UNBIDDEN_PROMPT, defaultUnbiddenInkPrompt, maxPromptCharacters);

    // Load button configuration (4 buttons, 6 fields each = 24 keys)
    for (int i = 0; i < 4; i++)
    {
        String buttonPrefix = "btn" + String(i + 1) + "_";

        // Load button actions from NVS (use defaults if missing)
        config.buttonShortActions[i] = getNVSString(prefs, (buttonPrefix + "short_act").c_str(), defaultButtonActions[i].shortAction, cfgMaxButtonActionLength);
        config.buttonLongActions[i] = getNVSString(prefs, (buttonPrefix + "long_act").c_str(), defaultButtonActions[i].longAction, cfgMaxButtonActionLength);

        // Load MQTT topics and LED effects
        config.buttonShortMqttTopics[i] = getNVSString(prefs, (buttonPrefix + "short_mq").c_str(), defaultButtonActions[i].shortMqttTopic, maxMqttTopicLength);
        config.buttonLongMqttTopics[i] = getNVSString(prefs, (buttonPrefix + "long_mq").c_str(), defaultButtonActions[i].longMqttTopic, maxMqttTopicLength);

        // LED effects, with defaults from defaultButtonActions
        config.buttonShortLedEffects[i] = getNVSString(prefs, (buttonPrefix + "short_led").c_str(), defaultButtonActions[i].shortLedEffect, cfgMaxLedEffectLength);
        config.buttonLongLedEffects[i] = getNVSString(prefs, (buttonPrefix + "long_led").c_str(), defaultButtonActions[i].longLedEffect, cfgMaxLedEffectLength);
    }

    // Load LED configuration (board-aware GPIO limits)
    config.ledCount = getNVSInt(prefs, NVS_LED_COUNT, DEFAULT_LED_COUNT, 1, 300);
    config.ledBrightness = getNVSInt(prefs, NVS_LED_BRIGHTNESS, DEFAULT_LED_BRIGHTNESS, 0, 255);
    // ledRefreshRate removed - hardcoded to 60 Hz in LedEffects

    // Load LED effects configuration (this will need custom handling if complex)
    config.ledEffects = getDefaultLedEffectsConfig();

    // Load memo configuration (4 memo slots)
    config.memos[0] = getNVSString(prefs, NVS_MEMO_1, defaultMemo1, MEMO_MAX_LENGTH);
    config.memos[1] = getNVSString(prefs, NVS_MEMO_2, defaultMemo2, MEMO_MAX_LENGTH);
    config.memos[2] = getNVSString(prefs, NVS_MEMO_3, defaultMemo3, MEMO_MAX_LENGTH);
    config.memos[3] = getNVSString(prefs, NVS_MEMO_4, defaultMemo4, MEMO_MAX_LENGTH);

    prefs.end();
    return true;
}

// The compile-time defaults, for a slot no reader can see yet
static void fillDefaultConfig(RuntimeConfig &config)
{
    // Load device defaults
    config.deviceOwner = defaultDeviceOwner;
    config.timezone = defaultTimezone;

    // Pins are the board's
    applyBoardPins(config);

    // Load WiFi defaults (empty by default, must be configured)
    config.wifiSSID = defaultWifiSSID;
    config.wifiPassword = defaultWifiPassword;
    config.wifiConnectTimeoutMs = wifiConnectTimeoutMs;

    // Load defaults from config.h constants
    config.mqttEnabled = defaultMqttEnabled;
    config.mqttServer = defaultMqttServer;
    config.mqttPort = defaultMqttPort;
    config.mqttUsername = defaultMqttUsername;
    config.mqttPassword = defaultMqttPassword;

    config.jokeAPI = jokeAPI;
    config.quoteAPI = quoteAPI;
    config.triviaAPI = triviaAPI;
    config.newsAPI = newsAPI;
    config.chatgptApiToken = defaultChatgptApiToken;
    config.anthropicApiKey = defaultAnthropicApiKey;
    config.googleApiKey = defaultGoogleApiKey;
    config.aiProvider = defaultAiProvider;
    config.aiModel = defaultAiModel;
    config.aiTemperature = defaultAiTemperature;
    config.aiMaxTokens = defaultAiMaxTokens;
    config.chatgptApiEndpoint = chatgptApiEndpoint;
    config.anthropicApiEndpoint = anthropicApiEndpoint;
    config.googleApiEndpoint = googleApiEndpoint;

    config.maxCharacters = maxCharacters;

    config.unbiddenInkEnabled = defaultEnableUnbiddenInk;
    config.unbiddenInkStartHour = defaultUnbiddenInkStartHour;
    config.unbiddenInkEndHour = defaultUnbiddenInkEndHour;
    config.unbiddenInkFrequencyMinutes = defaultUnbiddenInkFrequencyMinutes;
    config.unbiddenInkPrompt = defaultUnbiddenInkPrompt;

    // Load default button configuration
    for (int i = 0; i < 4; i++)
    {
        config.buttonShortActions[i] = defaultButtonActions[i].shortAction;
        config.buttonShortMqttTopics[i] = defaultButtonActions[i].shortMqttTopic;
        config.buttonLongActions[i] = defaultButtonActions[i].longAction;
        config.buttonLongMqttTopics[i] = defaultButtonActions[i].longMqttTopic;

        // LED effects from defaultButtonActions
        config.buttonShortLedEffects[i] = defaultButtonActions[i].shortLedEffect;
        config.buttonLongLedEffects[i] = defaultButtonActions[i].longLedEffect;
    }

    // Load default LED configuration
    config.ledCount = DEFAULT_LED_COUNT;
    config.ledBrightness = DEFAULT_LED_BRIGHTNESS;
    // ledRefreshRate removed - hardcoded to 60 Hz in LedEffects
    config.ledEffects = getDefaultLedEffectsConfig();
}

// Before the first load only (setup, one task): defaults into the current slot
void ConfigManager::loadDefaultConfigInternal()
{
    fillDefaultConfig(g_slots[g_current]);
    g_configLoaded = true;
    LOG_NOTICE("CONFIG", "Using default configuration from config.h");
}

// Internal helper: saveNVSConfigInternal (writer mutex already held)
// Optimized to only write changed values to reduce NVS wear and fragmentation
bool ConfigManager::saveNVSConfigInternal(const RuntimeConfig &config)
{
    Preferences prefs;
    if (!prefs.begin(NVS_NAMESPACE, false))
    { // read-write
        LOG_ERROR("CONFIG", "Failed to open NVS namespace for writing: %s", NVS_NAMESPACE);
        return false;
    }

    int keysWritten = 0;
    int keysFailed = 0;

    // Helper macro to write only if value changed
    #define WRITE_IF_CHANGED_STRING(key, newValue) \
        do { \
            String currentValue = prefs.getString(key, ""); \
            if (currentValue != newValue) { \
                size_t written = prefs.putString(key, newValue); \
                if (written == 0) { \
                    LOG_ERROR("CONFIG", "Failed to write '%s' to NVS (storage may be full)", key); \
                    keysFailed++; \
                } else { \
                    keysWritten++; \
                } \
            } \
        } while(0)

    #define WRITE_IF_CHANGED_INT(key, newValue) \
        do { \
            int currentValue = prefs.getInt(key, -999999); \
            if (currentValue != newValue) { \
                size_t written = prefs.putInt(key, newValue); \
                if (written == 0) { \
                    LOG_ERROR("CONFIG", "Failed to write '%s' to NVS (storage may be full)", key); \
                    keysFailed++; \
                } else { \
                    keysWritten++; \
                } \
            } \
        } while(0)

    #define WRITE_IF_CHANGED_BOOL(key, newValue) \
        do { \
            bool currentValue = prefs.getBool(key, !newValue); \
            if (currentValue != newValue) { \
                size_t written = prefs.putBool(key, newValue); \
                if (written == 0) { \
                    LOG_ERROR("CONFIG", "Failed to write '%s' to NVS (storage may be full)", key); \
                    keysFailed++; \
                } else { \
                    keysWritten++; \
                } \
            } \
        } while(0)

    #define WRITE_IF_CHANGED_FLOAT(key, newValue) \
        do { \
            float currentValue = prefs.getFloat(key, -999999.0f); \
            if (currentValue != newValue) { \
                size_t written = prefs.putFloat(key, newValue); \
                if (written == 0) { \
                    LOG_ERROR("CONFIG", "Failed to write '%s' to NVS (storage may be full)", key); \
                    keysFailed++; \
                } else { \
                    keysWritten++; \
                } \
            } \
        } while(0)

    // Save device configuration (only if changed)
    WRITE_IF_CHANGED_STRING(NVS_DEVICE_OWNER, config.deviceOwner);
    WRITE_IF_CHANGED_STRING(NVS_DEVICE_TIMEZONE, config.timezone);


    // Save WiFi configuration (only if changed)
    WRITE_IF_CHANGED_STRING(NVS_WIFI_SSID, config.wifiSSID);
    WRITE_IF_CHANGED_STRING(NVS_WIFI_PASSWORD, config.wifiPassword);
    // Note: wifiConnectTimeoutMs is NOT saved - it's a runtime-only constant

    // Save MQTT configuration (only if changed)
    WRITE_IF_CHANGED_BOOL(NVS_MQTT_ENABLED, config.mqttEnabled);
    WRITE_IF_CHANGED_STRING(NVS_MQTT_SERVER, config.mqttServer);
    WRITE_IF_CHANGED_INT(NVS_MQTT_PORT, config.mqttPort);
    WRITE_IF_CHANGED_STRING(NVS_MQTT_USERNAME, config.mqttUsername);
    WRITE_IF_CHANGED_STRING(NVS_MQTT_PASSWORD, config.mqttPassword);

    // Save AI provider API tokens (other APIs are constants) (only if changed)
    WRITE_IF_CHANGED_STRING(NVS_CHATGPT_TOKEN, config.chatgptApiToken);
    WRITE_IF_CHANGED_STRING(NVS_ANTHROPIC_KEY, config.anthropicApiKey);
    WRITE_IF_CHANGED_STRING(NVS_GOOGLE_KEY, config.googleApiKey);
    WRITE_IF_CHANGED_STRING(NVS_AI_PROVIDER, config.aiProvider);
    WRITE_IF_CHANGED_STRING(NVS_AI_MODEL, config.aiModel);
    WRITE_IF_CHANGED_FLOAT(NVS_AI_TEMPERATURE, config.aiTemperature);
    WRITE_IF_CHANGED_INT(NVS_AI_MAX_TOKENS, config.aiMaxTokens);

    // Save Unbidden Ink configuration (only if changed)
    WRITE_IF_CHANGED_BOOL(NVS_UNBIDDEN_ENABLED, config.unbiddenInkEnabled);
    WRITE_IF_CHANGED_INT(NVS_UNBIDDEN_START_HOUR, config.unbiddenInkStartHour);
    WRITE_IF_CHANGED_INT(NVS_UNBIDDEN_END_HOUR, config.unbiddenInkEndHour);
    WRITE_IF_CHANGED_INT(NVS_UNBIDDEN_FREQUENCY, config.unbiddenInkFrequencyMinutes);
    WRITE_IF_CHANGED_STRING(NVS_UNBIDDEN_PROMPT, config.unbiddenInkPrompt);

    // Save button configuration (only if changed)
    for (int i = 0; i < 4; i++)
    {
        String buttonPrefix = "btn" + String(i + 1) + "_";
        WRITE_IF_CHANGED_STRING((buttonPrefix + "short_act").c_str(), config.buttonShortActions[i]);
        WRITE_IF_CHANGED_STRING((buttonPrefix + "short_mq").c_str(), config.buttonShortMqttTopics[i]);
        WRITE_IF_CHANGED_STRING((buttonPrefix + "long_act").c_str(), config.buttonLongActions[i]);
        WRITE_IF_CHANGED_STRING((buttonPrefix + "long_mq").c_str(), config.buttonLongMqttTopics[i]);

        // Save LED effect configuration (only if changed)
        WRITE_IF_CHANGED_STRING((buttonPrefix + "short_led").c_str(), config.buttonShortLedEffects[i]);
        WRITE_IF_CHANGED_STRING((buttonPrefix + "long_led").c_str(), config.buttonLongLedEffects[i]);
    }

    // Save LED configuration (only if changed)
    WRITE_IF_CHANGED_INT(NVS_LED_COUNT, config.ledCount);
    WRITE_IF_CHANGED_INT(NVS_LED_BRIGHTNESS, config.ledBrightness);
    // ledRefreshRate removed - hardcoded to 60 Hz in LedEffects

    // Per-effect LED settings are not persisted: they are compile-time defaults
    // from led_config.h (getDefaultLedEffectsConfig()), reset on every load.

    // Save memo configuration (4 memo slots) (only if changed)
    WRITE_IF_CHANGED_STRING(NVS_MEMO_1, config.memos[0]);
    WRITE_IF_CHANGED_STRING(NVS_MEMO_2, config.memos[1]);
    WRITE_IF_CHANGED_STRING(NVS_MEMO_3, config.memos[2]);
    WRITE_IF_CHANGED_STRING(NVS_MEMO_4, config.memos[3]);

    #undef WRITE_IF_CHANGED_STRING
    #undef WRITE_IF_CHANGED_INT
    #undef WRITE_IF_CHANGED_BOOL

    prefs.end();

    // Report results
    if (keysFailed > 0) {
        LOG_ERROR("CONFIG", "Configuration save FAILED: %d keys failed to write (NVS storage may be full)", keysFailed);
        return false;
    }

    if (keysWritten > 0) {
        LOG_NOTICE("CONFIG", "Configuration saved to NVS (%d keys updated)", keysWritten);
    }

    return true;
}
int ConfigManager::update(const ConfigMutator &mutator, String &errorMsg, const char *expectedRevision)
{
    if (!initialized) {
        errorMsg = "Settings are not ready yet";
        return 503;
    }

    // Only writers take this lock; readers never wait on it
    ManagerLock lock(writerMutex, "CONFIG", configWriterLockTimeoutMs);
    if (!lock.isLocked()) {
        errorMsg = "Settings are busy, try again";
        return 503;
    }

    // Compare under the same writer lock as the mutation, against the live
    // slot, even if the caller pinned an earlier snapshot.
    if (expectedRevision && strcmp(expectedRevision, g_slots[g_current].settingsRevision) != 0) {
        errorMsg = "Settings changed. Read them again before saving";
        return 409;
    }

    int slot = takeFreeSlot();
    if (slot < 0) {
        LOG_WARNING("CONFIG", "No free settings slot: every other slot is pinned or was current under %lu ms ago",
                    configSlotReuseGraceMs);
        errorMsg = "Settings are busy, try again";
        return 503;
    }

    // The current slot is never written, so copying it needs no lock; the
    // target is not current and no task pins it, so nobody reads it
    const RuntimeConfig &current = g_slots[g_current];
    g_slots[slot] = current;
    if (!mutator(g_slots[slot], errorMsg)) {
        return 400;
    }

    if (!saveNVSConfigInternal(g_slots[slot])) {
        // Some keys may be written: put the old values back so NVS matches
        // the settings still in use
        bool restored = saveNVSConfigInternal(current);
        LOG_ERROR("CONFIG", "Saving settings failed; previous settings %s", restored ? "restored" : "NOT restored");
        errorMsg = restored ? "Saving failed; previous settings restored" : "Saving failed; settings in NVS may be mixed";
        return 500;
    }

    publishSlot(slot);
    return 200;
}

bool ConfigManager::applyJsonToConfig(RuntimeConfig &config, JsonObject jsonObj, String &errorMsg)
{
    // processJsonObject uses offsetof into RuntimeConfig for each registry field
    if (!processJsonObject("", jsonObj, config, errorMsg)) {
        return false;
    }

    for (int i = 0; i < numHardwareButtons; ++i) {
        if ((config.buttonShortActions[i] == "AGENT_EVENT" && !config.buttonShortMqttTopics[i].isEmpty()) ||
            (config.buttonLongActions[i] == "AGENT_EVENT" && !config.buttonLongMqttTopics[i].isEmpty())) {
            errorMsg = "Clear the MQTT topic for an agent event";
            return false;
        }
    }

    // The model must belong to the provider. Checked only when the request set
    // one of them, so an old stored value cannot block unrelated saves.
    JsonObjectConst unbidden = jsonObj["unbiddenInk"];
    if (!unbidden.isNull() && (!unbidden["aiProvider"].isNull() || !unbidden["aiModel"].isNull())) {
        AIProviderType providerType = AIProviderFactory::parseProviderType(config.aiProvider);
        if (!AIProviderFactory::isModelSupported(providerType, config.aiModel)) {
            errorMsg = "unbiddenInk.aiModel '" + config.aiModel + "' is not available for provider '" + config.aiProvider + "'";
            return false;
        }
    }

    // Never stored or sent: always the compile-time values
    config.ledEffects = getDefaultLedEffectsConfig();
    config.jokeAPI = jokeAPI;
    config.quoteAPI = quoteAPI;
    config.triviaAPI = triviaAPI;
    config.newsAPI = newsAPI;
    config.chatgptApiEndpoint = chatgptApiEndpoint;
    config.wifiConnectTimeoutMs = wifiConnectTimeoutMs;
    config.maxCharacters = maxCharacters;
    return true;
}

int ConfigManager::applyConfigChanges(JsonObject jsonObj, String &errorMsg, const char *expectedRevision)
{
    int status = update([jsonObj](RuntimeConfig &config, String &err) { return applyJsonToConfig(config, jsonObj, err); },
                        errorMsg, expectedRevision);
    if (status != 200) {
        LOG_WARNING("CONFIG", "Settings not saved (%d): %s", status, errorMsg.c_str());
    }
    return status;
}


// Public method: initializeConfigSystem
bool ConfigManager::initializeConfigSystem()
{
    // Initialize NVS-based configuration system
    return loadRuntimeConfig();
}

// Public method: initializeNVSConfig
bool ConfigManager::initializeNVSConfig()
{
    // Initialize NVS partition
    esp_err_t err = nvs_flash_init();
    if (err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND)
    {
        // NVS partition was truncated or has different version, erase it and reinitialize
        ESP_ERROR_CHECK(nvs_flash_erase());
        err = nvs_flash_init();
    }

    if (err != ESP_OK)
    {
        LOG_ERROR("CONFIG", "Failed to initialize NVS: %s", esp_err_to_name(err));
        return false;
    }

    LOG_NOTICE("CONFIG", "NVS initialized successfully");
    return true;
}

// Reads: never block, never fail

const RuntimeConfig &getRuntimeConfig()
{
    if (!g_configLoaded)
    {
        // Only in setup(), before the first load
        loadDefaultConfig();
    }
    // Lock-free: only this task writes its own entry
    const ConfigPin *pin = findOwnPin(xTaskGetCurrentTaskHandle());
    if (pin != nullptr)
    {
        return g_slots[pin->slot];
    }
    g_unscopedReads.fetch_add(1, std::memory_order_relaxed);
    portENTER_CRITICAL(&g_slotMux);
    int slot = g_current;
    portEXIT_CRITICAL(&g_slotMux);
    return g_slots[slot];
}

uint32_t getUnscopedConfigReads()
{
    return g_unscopedReads.load(std::memory_order_relaxed);
}

void loadDefaultConfig()
{
    // Call internal version directly (this is only called during initialization before mutex exists)
    ConfigManager::instance().loadDefaultConfigInternal();
}
