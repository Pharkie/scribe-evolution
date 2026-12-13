// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef CONFIG_LOADER_H
#define CONFIG_LOADER_H

#include <Arduino.h>
#include <ArduinoJson.h>
#include <Preferences.h>
#include <config/config.h>
#include <freertos/FreeRTOS.h>
#include <freertos/semphr.h>
#include <functional>

/**
 * @brief Runtime configuration structure combining NVS-backed and compile-time settings
 *
 * This struct intentionally contains TWO types of configuration:
 *
 * 1. NVS-BACKED SETTINGS (User-Configurable via Web Interface)
 *    - Saved to ESP32 Non-Volatile Storage across reboots
 *    - Exposed in config_field_registry.cpp for web API access
 *    - Initial values from device_config.h, runtime values from NVS
 *    - about 60 NVS keys in total (see nvs_keys.h for complete list)
 *
 * 2. RUNTIME-ONLY CONSTANTS (Compile-Time Configuration)
 *    - Always loaded from system_constants.h at runtime
 *    - NEVER saved to or loaded from NVS
 *    - NOT exposed in web configuration interface
 *    - Examples: API endpoints, timeouts, buffer sizes, validation limits
 *
 * This design provides a single source of truth for all configuration while
 * maintaining clear separation between user-configurable and system constants.
 */
struct RuntimeConfig
{
    // Opaque per-publication token. Never persisted or derived from secrets.
    char settingsRevision[17] = {};
    // NVS-backed settings (the owner sets them in the web UI)

    // Device Configuration (web: device.*)
    String deviceOwner;              // Web: device.owner
    String timezone;                 // Web: device.timezone (IANA format)

    // Hardware GPIO Configuration (web: device.*)
    int printerTxPin;                // Web: device.printerTxPin
    int printerRxPin;                // Web: device.printerRxPin (bidirectional comms, -1 if disabled)
    int printerDtrPin;               // Web: device.printerDtrPin (hardware flow control, -1 if disabled)
    int buttonGpios[4];              // Web: buttons.button{1-4}.gpio

    // WiFi Configuration (web: wifi.*)
    String wifiSSID;                 // Web: wifi.ssid
    String wifiPassword;             // Web: wifi.password

    // MQTT Configuration (web: mqtt.*)
    bool mqttEnabled;                // Web: mqtt.enabled
    String mqttServer;               // Web: mqtt.server
    int mqttPort;                    // Web: mqtt.port
    String mqttUsername;             // Web: mqtt.username
    String mqttPassword;             // Web: mqtt.password

    // API Configuration (web: unbiddenInk.*)
    String chatgptApiToken;          // Web: unbiddenInk.chatgptApiToken (OpenAI API key)
    String anthropicApiKey;          // Web: unbiddenInk.anthropicApiKey
    String googleApiKey;             // Web: unbiddenInk.googleApiKey
    String aiProvider;               // Web: unbiddenInk.aiProvider (openai/anthropic/google)
    String aiModel;                  // Web: unbiddenInk.aiModel (provider-specific model name)
    float aiTemperature;             // Web: unbiddenInk.aiTemperature (0.0-2.0)
    int aiMaxTokens;                 // Web: unbiddenInk.aiMaxTokens (50-500)

    // Unbidden Ink Configuration (web: unbiddenInk.*)
    bool unbiddenInkEnabled;         // Web: unbiddenInk.enabled
    int unbiddenInkStartHour;        // Web: unbiddenInk.startHour (0-24)
    int unbiddenInkEndHour;          // Web: unbiddenInk.endHour (0-24)
    int unbiddenInkFrequencyMinutes; // Web: unbiddenInk.frequencyMinutes (15-480)
    String unbiddenInkPrompt;        // Web: unbiddenInk.prompt

    // Button Configuration (web: buttons.button{1-4}.*)
    String buttonShortActions[4];    // Web: buttons.button{1-4}.shortAction
    String buttonLongActions[4];     // Web: buttons.button{1-4}.longAction
    String buttonShortMqttTopics[4]; // Web: buttons.button{1-4}.shortMqttTopic
    String buttonLongMqttTopics[4];  // Web: buttons.button{1-4}.longMqttTopic
    String buttonShortLedEffects[4]; // Web: buttons.button{1-4}.shortLedEffect
    String buttonLongLedEffects[4];  // Web: buttons.button{1-4}.longLedEffect

    // Memo Configuration (NOT in web registry - use /api/print-memo endpoint)
    String memos[4];                 // Memo content for slots 1-4

    // LED Configuration (web: leds.*)
    int ledPin;                      // Web: leds.pin
    int ledCount;                    // Web: leds.count (1-300)
    int ledBrightness;               // Web: leds.brightness (0-255)
    // ledRefreshRate removed - hardcoded to 60 Hz (see DEFAULT_LED_REFRESH_RATE in led_config.h)
    LedEffectsConfig ledEffects;     // Per-effect autonomous configuration

    // Compile-time constants (not in NVS or the web config)

    // WiFi Constants (from system_constants.h)
    unsigned long wifiConnectTimeoutMs; // Compile-time constant (15 seconds)

    // API Endpoints (from system_constants.h)
    String jokeAPI;                  // Fixed: https://icanhazdadjoke.com/
    String quoteAPI;                 // Fixed: https://zenquotes.io/api/random
    String triviaAPI;                // Fixed: https://the-trivia-api.com/...
    String newsAPI;                  // Fixed: https://feeds.bbci.co.uk/news/rss.xml
    String chatgptApiEndpoint;       // Fixed: https://api.openai.com/v1/chat/completions
    String anthropicApiEndpoint;     // Fixed: https://api.anthropic.com/v1/messages
    String googleApiEndpoint;        // Fixed: https://generativelanguage.googleapis.com/v1beta/models/

    // Validation Configuration (from system_constants.h)
    int maxCharacters;               // Maximum characters for text input
};

/**
 * @brief Pins the current settings for this task while it exists
 *
 * Settings live in three slots. Readers use the current one; a save fills a
 * free slot and then makes it current, so a reader never sees a half-written
 * settings struct. A scope pins the slot that was current when it opened,
 * for the whole unit of work (a web request, a job), so every read in it sees
 * the same settings. Scopes nest; the outermost one pins. Cheap: a spinlock
 * for a few instructions, never a wait.
 */
class ConfigScope
{
public:
    ConfigScope();
    ~ConfigScope();
    ConfigScope(const ConfigScope &) = delete;
    ConfigScope &operator=(const ConfigScope &) = delete;
};

/**
 * @brief Changes a settings slot; returns false with a message to refuse.
 * Runs under the writer mutex on a private copy of the current settings.
 */
using ConfigMutator = std::function<bool(RuntimeConfig &config, String &errorMsg)>;

/**
 * @class ConfigManager
 * @brief Owns the settings slots and NVS
 *
 * Reads: getRuntimeConfig(), inside a ConfigScope where possible.
 * Writes: update() (and the wrappers below), one writer at a time under a
 * writer mutex that only writers take, bounded by configWriterLockTimeoutMs.
 *
 * Usage:
 *   ConfigManager::instance().begin();  // Call once in setup()
 *   int status = ConfigManager::instance().update(mutator, errorMsg);
 *   const RuntimeConfig& config = getRuntimeConfig();
 */
class ConfigManager
{
public:
    static ConfigManager& instance();

    /**
     * @brief Create the writer mutex. Call once in setup() before any load or save
     */
    void begin();

    /**
     * @brief Load the settings from NVS into a free slot and make it current
     * If NVS cannot be opened, the compile-time defaults are used instead.
     * @return true if loaded from NVS; false if it fell back to the compile-time defaults (callers must treat that as a failure)
     */
    bool loadRuntimeConfig();

    /**
     * @brief Change the settings: copy the current slot into a free one, run
     * the mutator on the copy, save the changed keys to NVS, then make the
     * copy current. The calling task's ConfigScope (if any) moves to the new
     * slot, so the caller reads its own change straight after.
     * @return An HTTP status: 200 saved; 400 the mutator refused (errorMsg
     * says why); 503 another save holds the lock or no slot is free ("busy");
     * 500 NVS refused the write (the old values are written back)
     */
    int update(const ConfigMutator &mutator, String &errorMsg, const char *expectedRevision = nullptr);

    /**
     * @brief Apply a JSON settings object (POST /api/config layout) to a
     * config: every field through the registry, then the provider/model
     * check, then the values that are never stored. No side effects outside
     * `config`, so a handler can try it on a copy first.
     */
    static bool applyJsonToConfig(RuntimeConfig &config, JsonObject jsonObj, String &errorMsg);

    /**
     * @brief update() with applyJsonToConfig(): validate and save JSON changes
     * @return HTTP status, as update()
     */
    int applyConfigChanges(JsonObject jsonObj, String &errorMsg, const char *expectedRevision = nullptr);

    /**
     * @brief Initialize NVS configuration system
     * @return true if initialization successful
     */
    bool initializeConfigSystem();

    /**
     * @brief Initialize NVS with default values from config.h
     * Called on first boot or when schema version changes
     * @return true if NVS was initialized successfully
     */
    bool initializeNVSConfig();

    /**
     * @brief Load default configuration from config.h constants (internal use)
     * Public only for getRuntimeConfig() first-call initialization
     */
    void loadDefaultConfigInternal();

private:
    ConfigManager();
    ~ConfigManager() = default;
    ConfigManager(const ConfigManager&) = delete;
    ConfigManager& operator=(const ConfigManager&) = delete;

    // Internal helpers (writer mutex already held by caller)
    bool loadNVSConfigInternal(RuntimeConfig &config);
    bool saveNVSConfigInternal(const RuntimeConfig &config);
    int takeFreeSlot();                 // -1 if none
    void publishSlot(int slot);         // make current; move the caller's pin

    SemaphoreHandle_t writerMutex = nullptr;
    bool initialized = false;
};

// Free-function wrappers for the singleton

/**
 * @brief Load configuration from NVS storage
 * Wrapper for ConfigManager::instance().loadRuntimeConfig()
 */
inline bool loadRuntimeConfig() {
    return ConfigManager::instance().loadRuntimeConfig();
}

/**
 * @brief Replace every setting with `config` and save it (through update())
 * @return true if saved
 */
inline bool saveNVSConfig(const RuntimeConfig &config) {
    String errorMsg;
    return ConfigManager::instance().update(
               [&config](RuntimeConfig &slot, String &) {
                   slot = config;
                   return true;
               },
               errorMsg) == 200;
}

/**
 * @brief Initialize NVS configuration system
 * Wrapper for ConfigManager::instance().initializeConfigSystem()
 */
inline bool initializeConfigSystem() {
    return ConfigManager::instance().initializeConfigSystem();
}

/**
 * @brief Initialize NVS with default values from config.h
 * Wrapper for ConfigManager::instance().initializeNVSConfig()
 */
inline bool initializeNVSConfig() {
    return ConfigManager::instance().initializeNVSConfig();
}

/**
 * @brief The settings: this task's pinned slot inside a ConfigScope, else the
 * current slot (counted as an unscoped read). Never blocks.
 *
 * Outside a scope the reference stays good until the second save after this
 * one plus configSlotReuseGraceMs; don't hold it across slow work.
 */
const RuntimeConfig &getRuntimeConfig();

/**
 * @brief Reads made outside any ConfigScope since boot (should reach 0 once
 * every task's work runs in a scope)
 */
uint32_t getUnscopedConfigReads();

/**
 * @brief Load default configuration from config.h constants
 * Internal use only - called during initialization
 */
void loadDefaultConfig();

#include "led_config.h"
#include "led_config_loader.h"

/**
 * @brief Global flag indicating if config has been loaded
 */
extern bool g_configLoaded;

#endif // CONFIG_LOADER_H
