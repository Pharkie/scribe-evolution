// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef MQTT_HANDLER_H
#define MQTT_HANDLER_H

#include <Arduino.h>
#include <freertos/FreeRTOS.h>
#include <freertos/semphr.h>
#include <freertos/queue.h>
#include <mqtt_client.h>
#include <esp_idf_version.h>
#include <atomic>
#include <ArduinoJson.h>
#include <config/config.h>

#if ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 0, 0)
#error "mqtt_handler uses the IDF 4.4 esp-mqtt config layout (Arduino core 2.0.x)"
#endif

/**
 * @struct MQTTTestCredentials
 * @brief Test credentials for MQTT connection testing
 */
struct MQTTTestCredentials {
    String server;
    int port;
    String username;
    String password;
};

struct MQTTTestContext; // Private to mqtt_handler.cpp

/**
 * @class MQTTManager
 * @brief Thread-safe singleton that owns the one esp-mqtt client
 *
 * Lifecycle:
 * - startClient() marks MQTT wanted; loop() (handleConnection) creates ONE
 *   esp-mqtt client when WiFi is up. esp-mqtt then reconnects by itself after
 *   broker or WiFi drops, so no client is ever created per reconnect.
 * - A stop request (settings save) detaches the client at once (its events are ignored from
 *   then on) and hands it to a short-lived task that calls
 *   esp_mqtt_client_stop() + esp_mqtt_client_destroy(), so no caller blocks.
 * - testConnection() uses its own short-lived client and never touches the
 *   production one.
 *
 * Threads:
 * - The esp-mqtt task runs the event handler. It never takes this manager's
 *   mutex while it could block, and never prints: an inbound print message
 *   is checked (rate limit, JSON, lengths) and put on the print queue
 *   (src/core/print_queue.h) without waiting; a full queue drops it.
 * - The mutex guards the handle, state and owned strings; it is never held
 *   across a print or a wait.
 */
class MQTTManager
{
public:
    static MQTTManager& instance();

    /** Create the mutex. Call once in setup(). */
    void begin();

    /** Drive the state machine (create the client when due). Call from loop(). */
    void handleConnection();

    /** Publish a print message {header, body, sender, timestamp} to topic. */
    bool publishMessage(const String& topic, const String& header, const String& body);

    /** Publish a raw payload (discovery/status). */
    bool publishRawMessage(const String& topic, const String& payload, bool retained = false);

    bool isEnabled();

    /**
     * Mark MQTT wanted (boot only; a settings save uses requestStart()).
     * @param immediate connect on next loop pass
     * @return false (logged) if the lock stayed busy for mqttCallerLockTimeoutMs
     */
    bool startClient(bool immediate = true);

    /**
     * Settings-save requests. Each records what the save wants and returns at
     * once; handleConnection() applies it on loop's next pass that gets the
     * lock, with the settings current then. A request made while another is
     * pending combines: stop replaces anything before it, restart replaces
     * anything, and start after a pending stop becomes a restart (the later
     * request decides the end state, and a restart reaches it from any state).
     * Safe mode starts nothing: all three do nothing there.
     */
    void requestStart();   // MQTT was switched on
    void requestStop();    // MQTT was switched off
    void requestRestart(); // Broker settings changed while on: stop, then start

    bool isConnected();

    /**
     * Try the given credentials on a separate, short-lived client.
     * Blocks the caller for up to mqttTestTimeoutMs. Production MQTT is untouched.
     */
    bool testConnection(const MQTTTestCredentials& testCreds, String& errorMsg);

    /**
     * Check a broker host name: 1..mqttMaxServerLength chars of [A-Za-z0-9.-].
     * Fail fast: nothing longer or stranger ever reaches esp-mqtt.
     */
    static bool isValidServerName(const String& server);

    /**
     * Build this printer's inbox topic from its name. Returns "" (and logs) if
     * the name is empty, too long, or holds '/', '+', '#' or a space, so the
     * printer never subscribes to a wildcard or a truncated topic.
     * @param logErrors false for the per-pass check that the topic still matches
     */
    static String buildLocalPrintTopic(bool logErrors = true);

private:
    MQTTManager() = default;
    ~MQTTManager() = default;
    MQTTManager(const MQTTManager&) = delete;
    MQTTManager& operator=(const MQTTManager&) = delete;

    enum MQTTState {
        MQTT_STATE_DISABLED,             // Not wanted; no client
        MQTT_STATE_ENABLED_DISCONNECTED, // Wanted; no client yet (created by loop when due)
        MQTT_STATE_RUNNING               // Client exists; esp-mqtt connects/reconnects itself
    };

    // Internal helpers (mutex held by caller)
    bool startClientInternal();
    void detachClientInternal();
    void subscribeInternal(esp_mqtt_client_handle_t handle);
    void moveSubscriptionInternal(esp_mqtt_client_handle_t handle);

    // esp-mqtt task side
    static esp_err_t eventHandler(esp_mqtt_event_handle_t event);
    void onEvent(esp_mqtt_event_handle_t event);
    void onMessageComplete(const String& topic, const String& payload);
    bool acceptInboundPrint();

    void queueInboundPrint(const String& payload);
    void queueReceiptedPrint(const String& payload);

    // Teardown of any client handle on its own task (never blocks the caller)
    static void destroyClientAsync(esp_mqtt_client_handle_t handle, MQTTTestContext* testContext);
    static esp_err_t testEventHandler(esp_mqtt_event_handle_t event);
    static void destroyTask(void* arg);
    static std::atomic<int> teardownsInFlight; // A new production client waits until old ones are gone

    SemaphoreHandle_t mutex = nullptr;
    bool initialized = false;

    // The one production client (nullptr when none)
    std::atomic<esp_mqtt_client_handle_t> client{nullptr};
    std::atomic<bool> connected{false};
    std::atomic<bool> needPublishStatus{false};
    std::atomic<bool> needSubscribe{false};

    // What the last settings save asked for; handleConnection() applies it
    enum Request { REQUEST_NONE = 0, REQUEST_START, REQUEST_STOP, REQUEST_RESTART };
    std::atomic<int> pendingRequest{REQUEST_NONE};
    std::atomic<uint32_t> postCount{0};  // Bumped by every post, after pendingRequest is set
    uint32_t seenPostCount = 0;          // postCount when a pass first saw the pending request; mutex held
    bool requestSeen = false;            // A pass has seen the pending request and let it wait; mutex held
    void postRequest(Request request);

    MQTTState mqttState = MQTT_STATE_DISABLED;
    unsigned long lastStartAttempt = 0;

    // Owned copies of everything esp-mqtt is given (no pointers to temporaries)
    String brokerUri;
    String clientId;
    String brokerUsername;
    String brokerPassword;
    String lwtTopic;
    String lwtPayload;
    String subscribedPrintTopic;  // Print topic subscribed now ("" if none); only touched with mutex held
    String attemptedPrintTopic;   // Topic built at the last subscribe attempt, even if refused ("" if invalid); mutex held

    // Inbound fragment reassembly (esp-mqtt task only)
    String rxTopic;
    String rxPayload;
    bool rxDiscard = false;

    // Inbound print rate limit (esp-mqtt task only)
    unsigned long rateWindowStart = 0;
    int rateWindowCount = 0;

    std::atomic<bool> testInProgress{false};
};

// Free-function wrappers for the singleton

/**
 * @brief Handle MQTT connection state machine
 * Wrapper for MQTTManager::instance().handleConnection()
 */
inline void handleMQTTConnection() {
    MQTTManager::instance().handleConnection();
}

/**
 * @brief Publish MQTT message
 * Wrapper for MQTTManager::instance().publishMessage()
 */
inline bool publishMQTTMessage(const String& topic, const String& header, const String& body) {
    return MQTTManager::instance().publishMessage(topic, header, body);
}

/**
 * @brief Check if MQTT is enabled in config
 * Wrapper for MQTTManager::instance().isEnabled()
 */
inline bool isMQTTEnabled() {
    return MQTTManager::instance().isEnabled();
}

/**
 * @brief Start MQTT client
 * Wrapper for MQTTManager::instance().startClient()
 */
inline bool startMQTTClient(bool immediate = true) {
    return MQTTManager::instance().startClient(immediate);
}

/** Wrappers for the settings-save requests (see MQTTManager::requestStart) */
inline void requestMQTTStart() { MQTTManager::instance().requestStart(); }
inline void requestMQTTStop() { MQTTManager::instance().requestStop(); }
inline void requestMQTTRestart() { MQTTManager::instance().requestRestart(); }

#endif // MQTT_HANDLER_H
