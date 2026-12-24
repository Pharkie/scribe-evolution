// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include <utils/json_helpers.h>
#include "mqtt_handler.h"
#include "remote_heading.h"
#include <utils/character_mapping.h>
#include "system_health.h"
#include <utils/time_utils.h>
#include <core/print_queue.h>
#include <web/validation.h>
#include "logging.h"
#include "config_utils.h"
#include "config_loader.h"
#include "printer_discovery.h"
#include "ManagerLock.h"
#include <content/memo_handler.h>
#include <esp_crt_bundle.h> // WiFiClientSecure's: arduino_esp_crt_bundle_attach
#include <WiFi.h>
#include <esp_task_wdt.h>
#include "worker.h"
#include "print_receipts.h"

struct MQTTTestContext
{
    enum Result { PENDING, CONNECTED, REFUSED, TRANSPORT_ERROR };
    std::atomic<int> result{PENDING};
    std::atomic<int> refuseCode{0};
    String uri;      // esp-mqtt copies these, but keep them alive for the
    String clientId; // whole client lifetime anyway
};

MQTTManager& MQTTManager::instance()
{
    static MQTTManager instance;
    return instance;
}

void MQTTManager::begin()
{
    if (initialized)
    {
        return;
    }

    mutex = xSemaphoreCreateMutex();
    if (mutex == nullptr)
    {
        LOG_ERROR("MQTT", "Failed to create MQTTManager mutex!");
        return;
    }

    initialized = true;
}

bool MQTTManager::isValidServerName(const String& server)
{
    if (server.length() == 0 || server.length() > (unsigned int)mqttMaxServerLength)
    {
        return false;
    }
    for (unsigned int i = 0; i < server.length(); i++)
    {
        char c = server.charAt(i);
        bool ok = (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
                  (c >= '0' && c <= '9') || c == '.' || c == '-';
        if (!ok)
        {
            return false;
        }
    }
    return true;
}

// The printer name is the owner (at most cfgMaxOwnerLength), plus the "-N" that
// mDNS adds after a clash. network.cpp looks for N = 2..9, so 2 more characters.
static const int mqttPrinterNameMaxLength = cfgMaxOwnerLength + 2;

String MQTTManager::buildLocalPrintTopic(bool logErrors)
{
    String name = getLocalPrinterName().c_str();

    if (name.length() == 0 || name.length() > (unsigned int)mqttPrinterNameMaxLength)
    {
        if (logErrors)
            LOG_ERROR("MQTT", "Printer name must be 1-%d characters (is %u): not subscribing to a print topic",
                  mqttPrinterNameMaxLength, name.length());
        return "";
    }
    for (unsigned int i = 0; i < name.length(); i++)
    {
        char c = name.charAt(i);
        if (c == '/' || c == '+' || c == '#' || c == ' ' || c < 32)
        {
            if (logErrors)
                LOG_ERROR("MQTT", "Printer name '%s' contains '/', '+', '#', a space or a control character: not subscribing to a print topic",
                      name.c_str());
            return "";
        }
    }

    String topic = MqttTopics::buildPrintTopic(name);
    if (topic.length() > (unsigned int)maxMqttTopicLength)
    {
        if (logErrors)
            LOG_ERROR("MQTT", "Print topic would be %u characters (max %d): not subscribing",
                  topic.length(), maxMqttTopicLength);
        return "";
    }
    return topic;
}

// Client lifecycle: the caller holds the mutex

bool MQTTManager::startClientInternal()
{
    if (client.load() != nullptr)
    {
        return true; // Already have the one client
    }

    const RuntimeConfig &config = getRuntimeConfig();

    if (!isValidServerName(config.mqttServer))
    {
        LOG_ERROR("MQTT", "MQTT server name is not a valid host name (1-%d characters of letters, digits, '.', '-'): not connecting",
                  mqttMaxServerLength);
        return false;
    }
    if (config.mqttPort < 1 || config.mqttPort > 65535)
    {
        LOG_ERROR("MQTT", "MQTT port %d is out of range: not connecting", config.mqttPort);
        return false;
    }

    size_t largestBlock = ESP.getMaxAllocHeap();
    if (largestBlock < mqttMinFreeBlockForTls)
    {
        LOG_WARNING("MQTT", "Largest free heap block %u bytes is below %u needed for TLS: will retry",
                    (unsigned)largestBlock, (unsigned)mqttMinFreeBlockForTls);
        return false;
    }

    // Always TLS: credentials never go out in clear text, whatever the port.
    brokerUri = "mqtts://" + config.mqttServer + ":" + String(config.mqttPort);
    brokerUsername = config.mqttUsername;
    brokerPassword = config.mqttPassword;

    String printerId = getPrinterId();
    clientId = "ScribePrinter-" + printerId;
    lwtTopic = MqttTopics::buildStatusTopic(printerId);
    lwtPayload = createOfflinePayload();

    esp_mqtt_client_config_t cfg = {};
    cfg.event_handle = eventHandler;
    cfg.user_context = this;
    cfg.uri = brokerUri.c_str();
    cfg.client_id = clientId.c_str();
    cfg.username = brokerUsername.c_str();
    cfg.password = brokerPassword.c_str();
    cfg.lwt_topic = lwtTopic.c_str();
    cfg.lwt_msg = lwtPayload.c_str();
    cfg.lwt_msg_len = lwtPayload.length();
    cfg.lwt_qos = 0;
    cfg.lwt_retain = 1;
    cfg.keepalive = mqttKeepAliveSeconds;
    // Verify the broker against the same CA bundle as HTTPS (src/certs), set once
    // by APIClient::begin() in setup(). Never call arduino_esp_crt_bundle_set()
    // again: it frees the index a handshake in progress is reading.
    cfg.crt_bundle_attach = arduino_esp_crt_bundle_attach;
    cfg.buffer_size = mqttBufferSize;
    cfg.out_buffer_size = mqttBufferSize;
    cfg.reconnect_timeout_ms = mqttAutoReconnectDelayMs;
    cfg.network_timeout_ms = mqttNetworkTimeoutMs;
    cfg.disable_auto_reconnect = false; // esp-mqtt reconnects this same client

    esp_mqtt_client_handle_t handle = esp_mqtt_client_init(&cfg);
    if (handle == nullptr)
    {
        LOG_ERROR("MQTT", "esp_mqtt_client_init failed");
        return false;
    }

    // Publish the handle before start so the first events are recognised
    connected = false;
    client = handle;

    esp_err_t err = esp_mqtt_client_start(handle);
    if (err != ESP_OK)
    {
        LOG_ERROR("MQTT", "esp_mqtt_client_start failed: %s", esp_err_to_name(err));
        client = nullptr;
        destroyClientAsync(handle, nullptr);
        return false;
    }

    LOG_NOTICE("MQTT", "MQTT client started: %s:%d (TLS) as %s",
               config.mqttServer.c_str(), config.mqttPort, clientId.c_str());
    return true;
}

void MQTTManager::detachClientInternal()
{
    esp_mqtt_client_handle_t handle = client.exchange(nullptr);
    connected = false;
    needSubscribe = false;
    needPublishStatus = false;
    subscribedPrintTopic = "";
    attemptedPrintTopic = "";

    if (handle != nullptr)
    {
        // Events from this handle are ignored from now on (it is no longer
        // `client`); stop + destroy run on their own task.
        destroyClientAsync(handle, nullptr);
    }
    if constexpr (mqttReceiptsEnabled)
    {
        PrintReceipts::reset(); // The old client's DISCONNECTED event is ignored
    }
}

void MQTTManager::subscribeInternal(esp_mqtt_client_handle_t handle)
{
    String printTopic = buildLocalPrintTopic();
    attemptedPrintTopic = printTopic;
    subscribedPrintTopic = "";
    bool printTopicOk = false;
    if (printTopic.length() > 0)
    {
        printTopicOk = esp_mqtt_client_subscribe(handle, printTopic.c_str(), 0) != -1;
        if (printTopicOk)
        {
            subscribedPrintTopic = printTopic;
        }
        else
        {
            LOG_ERROR("MQTT", "Failed to subscribe to %s", printTopic.c_str());
        }
    }

    if constexpr (mqttReceiptsEnabled)
    {
        PrintReceipts::subscribe(handle);
    }

    String statusSubscription = MqttTopics::buildStatusSubscription();
    bool statusOk = esp_mqtt_client_subscribe(handle, statusSubscription.c_str(), 0) != -1;
    if (!statusOk)
    {
        LOG_WARNING("MQTT", "Failed to subscribe to printer status topics");
    }

    if (printTopicOk && statusOk)
    {
        LOG_NOTICE("MQTT", "Subscribed to %s and printer discovery", subscribedPrintTopic.c_str());
    }
}

// The printer name follows the mDNS name in use, which can change after
// MQTT subscribed (another device took the name and IDF renamed us). Move the
// subscription to the topic built now; the mutex is held.
void MQTTManager::moveSubscriptionInternal(esp_mqtt_client_handle_t handle)
{
    String oldTopic = subscribedPrintTopic;
    String newTopic = buildLocalPrintTopic();
    attemptedPrintTopic = newTopic;

    if (oldTopic.length() > 0)
    {
        esp_mqtt_client_unsubscribe(handle, oldTopic.c_str());
        subscribedPrintTopic = "";
    }
    if (newTopic.length() > 0)
    {
        if (esp_mqtt_client_subscribe(handle, newTopic.c_str(), 0) != -1)
        {
            subscribedPrintTopic = newTopic;
        }
        else
        {
            LOG_ERROR("MQTT", "Failed to subscribe to %s", newTopic.c_str());
        }
    }
    LOG_NOTICE("MQTT", "Printer name changed: print topic moved from '%s' to '%s'",
               oldTopic.c_str(), subscribedPrintTopic.c_str());

    needPublishStatus = true; // The retained status carries the new name
}

// Teardown on its own task: esp_mqtt_client_stop() waits for the esp-mqtt
// task to finish (up to the network timeout, or the length of a callback),
// so it must not run on loop(), async_tcp, or the esp-mqtt task itself.

struct DestroyJob
{
    esp_mqtt_client_handle_t handle;
    MQTTTestContext *testContext;
};

void MQTTManager::destroyTask(void* arg)
{
    DestroyJob *job = static_cast<DestroyJob*>(arg);
    esp_mqtt_client_stop(job->handle);    // Returns an error if it never started; harmless
    esp_mqtt_client_destroy(job->handle); // Frees the task, buffers and TLS context
    delete job->testContext;
    delete job;
    teardownsInFlight--;
    vTaskDelete(nullptr);
}

std::atomic<int> MQTTManager::teardownsInFlight{0};

void MQTTManager::destroyClientAsync(esp_mqtt_client_handle_t handle, MQTTTestContext* testContext)
{
    DestroyJob *job = new DestroyJob{handle, testContext};
    teardownsInFlight++;
    if (xTaskCreate(destroyTask, "mqtt_destroy", 3072, job, 1, nullptr) != pdPASS)
    {
        // Leaking a whole client is worse than blocking once
        LOG_ERROR("MQTT", "Could not create teardown task; stopping MQTT client inline");
        esp_mqtt_client_stop(handle);
        esp_mqtt_client_destroy(handle);
        delete testContext;
        delete job;
        teardownsInFlight--;
    }
}

// esp-mqtt task side: never takes our mutex, never prints

esp_err_t MQTTManager::eventHandler(esp_mqtt_event_handle_t event)
{
    static_cast<MQTTManager*>(event->user_context)->onEvent(event);
    return ESP_OK;
}

void MQTTManager::onEvent(esp_mqtt_event_handle_t event)
{
    // One settings snapshot per event (memo placeholders, printer names)
    ConfigScope configScope;

    if (event->client != client.load())
    {
        return; // A detached client that is being torn down
    }

    switch (event->event_id)
    {
    case MQTT_EVENT_CONNECTED:
        LOG_NOTICE("MQTT", "Connected to MQTT broker");
        if constexpr (mqttReceiptsEnabled)
        {
            PrintReceipts::reset(); // Before the worker may publish and loop() subscribes
        }
        connected = true;
        needSubscribe = true;      // loop() subscribes (clean session: every connect)
        needPublishStatus = true;  // ...then publishes our online status
        break;

    case MQTT_EVENT_SUBSCRIBED:
        if constexpr (mqttReceiptsEnabled)
        {
            PrintReceipts::onSubscribed(event);
        }
        break;

    case MQTT_EVENT_DISCONNECTED:
        if constexpr (mqttReceiptsEnabled)
        {
            PrintReceipts::reset();
        }
        if (connected.exchange(false))
        {
            LOG_WARNING("MQTT", "Disconnected from MQTT broker; esp-mqtt will reconnect");
        }
        break;

    case MQTT_EVENT_ERROR:
        if (event->error_handle != nullptr)
        {
            if (event->error_handle->error_type == MQTT_ERROR_TYPE_CONNECTION_REFUSED)
            {
                LOG_ERROR("MQTT", "Broker refused the connection (code %d: check username and password)",
                          (int)event->error_handle->connect_return_code);
            }
            else
            {
                LOG_WARNING("MQTT", "MQTT transport error (esp-tls 0x%x, socket errno %d)",
                            event->error_handle->esp_tls_last_esp_err,
                            event->error_handle->esp_transport_sock_errno);
            }
        }
        break;

    case MQTT_EVENT_DATA:
    {
        // Large messages arrive as several DATA events; the topic is only on
        // the first. Reassemble up to the limit, drop anything bigger.
        if (event->current_data_offset == 0)
        {
            rxTopic = String(event->topic, event->topic_len);
            rxPayload = "";
            rxDiscard = event->total_data_len > mqttMaxInboundPayloadBytes;
            if constexpr (mqttReceiptsEnabled)
            {
                // Any device might publish here, so its topic is checked before it is logged
                if (!PrintReceipts::acceptsTopic(event->topic, event->topic_len, event->total_data_len))
                {
                    rxDiscard = true;
                    break;
                }
            }
            if (rxDiscard)
            {
                LOG_WARNING("MQTT", "Dropping %d-byte message on %s (limit %d bytes)",
                            event->total_data_len, rxTopic.c_str(), mqttMaxInboundPayloadBytes);
            }
            else if ((event->retain || event->dup) && !MqttTopics::isStatusTopic(rxTopic))
            {
                rxDiscard = true;
                LOG_WARNING("MQTT", "Ignoring retained or duplicate print delivery");
            }
            else if (!rxPayload.reserve(event->total_data_len))
            {
                LOG_ERROR("MQTT", "No memory for %d-byte message; dropping", event->total_data_len);
                rxDiscard = true;
            }
        }

        if (!rxDiscard)
        {
            rxPayload.concat(event->data, event->data_len);
        }

        bool complete = event->current_data_offset + event->data_len >= event->total_data_len;
        if (complete)
        {
            if (!rxDiscard)
            {
                onMessageComplete(rxTopic, rxPayload);
            }
            rxTopic = "";
            rxPayload = "";
            rxDiscard = false;
        }
        break;
    }

    default:
        break;
    }
}

bool MQTTManager::acceptInboundPrint()
{
    unsigned long now = millis();
    if (now - rateWindowStart >= ScribeTime::Minutes(1))
    {
        rateWindowStart = now;
        rateWindowCount = 0;
    }
    if (rateWindowCount >= mqttMaxInboundPrintsPerMinute)
    {
        return false;
    }
    rateWindowCount++;
    return true;
}

void MQTTManager::onMessageComplete(const String& topic, const String& payload)
{
    if (MqttTopics::isStatusTopic(topic))
    {
        onPrinterStatusMessage(topic, payload); // Own lock; quick, no printing
        return;
    }

    char publisher[9];
    ReceiptProtocol::Topic kind = ReceiptProtocol::Topic::Other;
    if constexpr (mqttReceiptsEnabled)
    {
        kind = ReceiptProtocol::parseTopic(topic.c_str(), topic.length(), getPrinterId().c_str(), publisher);
        if (kind == ReceiptProtocol::Topic::Receipt)
        {
            PrintReceipts::onReceipt(publisher, payload);
            return;
        }
    }

    if (!acceptInboundPrint())
    {
        LOG_WARNING("MQTT", "Inbound print limit (%d per minute) reached; message dropped",
                    mqttMaxInboundPrintsPerMinute);
        return;
    }

    if constexpr (mqttReceiptsEnabled)
    {
        if (kind == ReceiptProtocol::Topic::Job)
        {
            PrintReceipts::Job job{publisher, 0};
            queueInboundPrint(payload, &job);
            PrintReceipts::close(job); // A slip rejected on any path is reported as failed
            return;
        }
    }

    queueInboundPrint(payload, nullptr);
}

// Validates an inbound print message and puts it on the print queue. Runs on
// the esp-mqtt task: it never prints or waits, and takes none of our locks.
// job: for one that gets a receipt (docs/mqtt-receipts.md), else nullptr.
// The caller closes it.
void MQTTManager::queueInboundPrint(const String& payload, PrintReceipts::Job* job)
{
    JsonDocument doc;
    DeserializationError error = deserializeJson(doc, payload);
    if (error)
    {
        LOG_ERROR("MQTT", "Failed to parse MQTT JSON: %s", error.c_str());
        return;
    }
    if constexpr (mqttReceiptsEnabled)
    {
        if (job && !PrintReceipts::admit(*job, doc, payload))
        {
            return; // Logged. Nothing is queued twice.
        }
    }

    if (!doc["header"].is<const char*>() || !doc["body"].is<const char*>())
    {
        LOG_ERROR("MQTT", "MQTT JSON must contain string 'header' and 'body' fields");
        return;
    }

    String header = doc["header"].as<String>();
    String body = doc["body"].as<String>();
    // sender is optional (Home Assistant and scripts may leave it out)
    String senderName = doc["sender"].is<const char*>() ? doc["sender"].as<String>() : String("");

    // Out of memory leaves a copy short, and an empty body is allowed: the
    // heading would print alone, as if that were the whole message.
    const char* sender = doc["sender"].as<const char*>();
    if (header.length() < strlen(doc["header"].as<const char*>()) ||
        body.length() < strlen(doc["body"].as<const char*>()) ||
        (sender && senderName.length() < strlen(sender)))
    {
        LOG_ERROR("MQTT", "Out of memory copying a %u byte message: dropped (largest block %u)",
                  payload.length(), ESP.getMaxAllocHeap());
        return;
    }
    if constexpr (mqttReceiptsEnabled)
    {
        if (job)
        {
            senderName = printerNameFor(job->publisher);
        }
    }

    ValidationResult headerCheck = validateMessage(header, maxRemoteParameterLength);
    if (!headerCheck.isValid)
    {
        LOG_ERROR("MQTT", "Rejected MQTT message header: %s", headerCheck.errorMessage.c_str());
        return;
    }
    if (body.length() > 0)
    {
        ValidationResult bodyCheck = validateMessage(body, maxCharacters);
        if (!bodyCheck.isValid)
        {
            LOG_ERROR("MQTT", "Rejected MQTT message body: %s", bodyCheck.errorMessage.c_str());
            return;
        }
    }
    if (senderName.length() > (unsigned int)maxRemoteParameterLength)
    {
        LOG_ERROR("MQTT", "Rejected MQTT message: sender longer than %d characters", maxRemoteParameterLength);
        return;
    }

    if (header.startsWith("MEMO"))
    {
        String expanded = processMemoPlaceholders(body);
        if (!expanded)
        {
            LOG_ERROR("MQTT", "Out of memory expanding a %u byte memo: dropped (largest block %u)",
                      body.length(), ESP.getMaxAllocHeap());
            return;
        }
        body = std::move(expanded);
    }

    // The receiving board owns the attribution, including for third-party publishers.
    String printMessage = cleanString(header);
    String cleanSender = cleanString(senderName);
    if (!printMessage || !cleanSender)
    {
        LOG_ERROR("MQTT", "Out of memory cleaning a %u byte heading: dropped (largest block %u)",
                  header.length(), ESP.getMaxAllocHeap());
        return;
    }
    if (!RemoteHeading::format(printMessage, cleanSender) ||
        (body.length() && (!printMessage.concat("\n\n") || !printMessage.concat(body))))
    {
        LOG_ERROR("MQTT", "Could not assemble attributed remote slip");
        return;
    }

    if constexpr (mqttReceiptsEnabled)
    {
        if (job)
        {
            PrintReceipts::enqueue(*job, printMessage);
            return;
        }
    }

    if (!enqueuePrint(printMessage, PrintSource::MQTT))
    {
        // enqueuePrint logged the full queue
        LOG_WARNING("MQTT", "Inbound message dropped: local printer blocked or busy");
        return;
    }

    // Length only: messages can be private
    LOG_NOTICE("MQTT", "Queued message from MQTT (%u chars)", printMessage.length());
}

void MQTTManager::handleConnection()
{
    if (!initialized)
    {
        LOG_ERROR("MQTT", "MQTTManager not initialized - call begin() first!");
        return;
    }

    bool shouldPublish = false;
    {
        // Short wait: skip this pass rather than stall loop()
        ManagerLock lock(mutex, "MQTT", mqttLoopLockTimeoutMs);
        if (!lock.isLocked())
        {
            return;
        }

        // What the last settings save asked for (safe mode never posts one).
        // loop() opens its ConfigScope before this pass runs, so a save that
        // published its settings and posted after that would be applied
        // against the pass's old snapshot. So a request is applied only on a
        // pass after the one that first saw it, and only if no new post came
        // in between: that pass opened its scope after the post, hence after
        // the save published, and reads the new settings.
        int request = REQUEST_NONE;
        if (pendingRequest.load() != REQUEST_NONE)
        {
            uint32_t posts = postCount.load();
            if (requestSeen && posts == seenPostCount)
            {
                request = pendingRequest.exchange(REQUEST_NONE);
                requestSeen = false;
            }
            else
            {
                seenPostCount = posts;
                requestSeen = true;
            }
        }
        if (request == REQUEST_STOP || request == REQUEST_RESTART)
        {
            LOG_NOTICE("MQTT", "Stopping MQTT client (settings changed)");
            detachClientInternal();
            mqttState = MQTT_STATE_DISABLED;
            lastStartAttempt = 0;
        }
        if ((request == REQUEST_START || request == REQUEST_RESTART) && isEnabled() &&
            mqttState == MQTT_STATE_DISABLED)
        {
            LOG_NOTICE("MQTT", "Enabling MQTT client (settings changed)");
            mqttState = MQTT_STATE_ENABLED_DISCONNECTED;
            lastStartAttempt = 0; // Connect on this pass
        }

        switch (mqttState)
        {
        case MQTT_STATE_DISABLED:
            return;

        case MQTT_STATE_ENABLED_DISCONNECTED:
            if (WiFi.status() == WL_CONNECTED && teardownsInFlight == 0 &&
                (lastStartAttempt == 0 || millis() - lastStartAttempt > mqttReconnectIntervalMs))
            {
                lastStartAttempt = millis();
                if (startClientInternal())
                {
                    mqttState = MQTT_STATE_RUNNING;
                }
            }
            break;

        case MQTT_STATE_RUNNING:
        {
            esp_mqtt_client_handle_t handle = client.load();
            if (handle != nullptr && connected)
            {
                if (needSubscribe.exchange(false))
                {
                    subscribeInternal(handle);
                }
                else if (buildLocalPrintTopic(false) != attemptedPrintTopic)
                {
                    moveSubscriptionInternal(handle);
                }
            }
            break;
        }
        }

        shouldPublish = connected && needPublishStatus.exchange(false);
    }

    // The worker publishes (this pass has released the mutex); a full work
    // queue is logged and the next heartbeat publishes instead
    if (shouldPublish)
    {
        submitStatusJob();
    }
}

bool MQTTManager::publishMessage(const String& topic, const String& header, const String& body)
{
    if (!initialized)
    {
        LOG_ERROR("MQTT", "MQTTManager not initialized - call begin() first!");
        return false;
    }
    if (topic.length() == 0 || topic.length() > (unsigned int)maxMqttTopicLength)
    {
        LOG_ERROR("MQTT", "publishMQTTMessage: topic must be 1-%d characters", maxMqttTopicLength);
        return false;
    }
    if (topic.indexOf('+') != -1 || topic.indexOf('#') != -1)
    {
        LOG_ERROR("MQTT", "publishMQTTMessage: topic must not contain wildcards");
        return false;
    }
    if (header.length() == 0)
    {
        LOG_ERROR("MQTT", "publishMQTTMessage: header cannot be empty");
        return false;
    }

    JsonDocument payloadDoc;
    payloadDoc["header"] = header;
    payloadDoc["body"] = body;
    payloadDoc["timestamp"] = getFormattedDateTime();
    const RuntimeConfig &config = getRuntimeConfig();
    if (config.deviceOwner.length() > 0)
    {
        payloadDoc["sender"] = config.deviceOwner;
    }
    String payload;
    if (!serializeWhole(payloadDoc, payload))
    {
        LOG_ERROR("MQTT", "Out of memory building a %u byte message: not sent (largest block %u)",
                  header.length() + body.length(), ESP.getMaxAllocHeap());
        return false;
    }

    if (payload.length() > (unsigned int)mqttMaxInboundPayloadBytes)
    {
        LOG_ERROR("MQTT", "Message is %u bytes; receivers accept at most %d", payload.length(), mqttMaxInboundPayloadBytes);
        return false;
    }

    return publishRawMessage(topic, payload, false);
}

// Called only on the worker task (worker.cpp's deliver()): a publish can wait
// on the network while it holds the mutex
bool MQTTManager::publishRawMessage(const String& topic, const String& payload, bool retained)
{
    if (!initialized)
    {
        LOG_ERROR("MQTT", "MQTTManager not initialized - call begin() first!");
        return false;
    }
    if (topic.length() == 0 || payload.length() == 0)
    {
        LOG_ERROR("MQTT", "publish: topic and payload cannot be empty");
        return false;
    }
    if (!isEnabled())
    {
        LOG_WARNING("MQTT", "MQTT is disabled, cannot publish to topic: %s", topic.c_str());
        return false;
    }

    // Held across the publish so the handle cannot be detached and destroyed
    // under us. The esp-mqtt task never takes this mutex, so this cannot
    // deadlock. Only the worker publishes, so it may wait one network timeout.
    ManagerLock lock(mutex, "MQTT", mqttNetworkTimeoutMs);
    if (!lock.isLocked())
    {
        LOG_ERROR("MQTT", "publish to %s dropped: MQTT lock busy for %d ms", topic.c_str(), mqttNetworkTimeoutMs);
        return false;
    }

    esp_mqtt_client_handle_t handle = client.load();
    if (handle == nullptr || !connected)
    {
        LOG_WARNING("MQTT", "MQTT not connected, cannot publish to topic: %s", topic.c_str());
        return false;
    }

    int msgId = esp_mqtt_client_publish(handle, topic.c_str(), payload.c_str(), payload.length(), 0, retained ? 1 : 0);
    if (msgId == -1)
    {
        LOG_ERROR("MQTT", "Failed to publish to topic: %s", topic.c_str());
        return false;
    }

    return true;
}

bool MQTTManager::isEnabled()
{
    const RuntimeConfig &config = getRuntimeConfig();
    return config.mqttEnabled;
}

bool MQTTManager::startClient(bool immediate)
{
    if (isSafeMode())
    {
        LOG_WARNING("MQTT", "Safe mode: MQTT client not started");
        return true; // Not an error: safe mode never runs MQTT
    }
    if (!initialized)
    {
        LOG_ERROR("MQTT", "MQTTManager not initialized - call begin() first!");
        return false;
    }
    if (!isEnabled())
    {
        return true;
    }

    // Called from setup and the settings save (async_tcp): never wait long
    ManagerLock lock(mutex, "MQTT", mqttCallerLockTimeoutMs);
    if (!lock.isLocked())
    {
        LOG_ERROR("MQTT", "start refused: MQTT lock busy for %u ms", (unsigned)mqttCallerLockTimeoutMs);
        return false;
    }

    if (mqttState == MQTT_STATE_DISABLED)
    {
        LOG_NOTICE("MQTT", "Enabling MQTT client (immediate=%s)", immediate ? "true" : "false");
        mqttState = MQTT_STATE_ENABLED_DISCONNECTED;
        lastStartAttempt = immediate ? 0 : millis();
    }
    return true;
}

void MQTTManager::postRequest(Request request)
{
    if (isSafeMode())
    {
        LOG_WARNING("MQTT", "Safe mode: MQTT change ignored");
        return;
    }
    int pending = pendingRequest.load();
    int next;
    do
    {
        // Stop and restart decide the end state whatever came before; start
        // after a pending stop or restart is a restart (the old client, if
        // any, must go before the new settings apply)
        next = request;
        if (request == REQUEST_START && (pending == REQUEST_STOP || pending == REQUEST_RESTART))
        {
            next = REQUEST_RESTART;
        }
    } while (!pendingRequest.compare_exchange_weak(pending, next));
    postCount++;
}

void MQTTManager::requestStart() { postRequest(REQUEST_START); }
void MQTTManager::requestStop() { postRequest(REQUEST_STOP); }
void MQTTManager::requestRestart() { postRequest(REQUEST_RESTART); }

bool MQTTManager::isConnected()
{
    return initialized && client.load() != nullptr && connected;
}

// Connection test: a separate short-lived client; the production one is untouched

esp_err_t MQTTManager::testEventHandler(esp_mqtt_event_handle_t event)
{
    MQTTTestContext *ctx = static_cast<MQTTTestContext*>(event->user_context);
    switch (event->event_id)
    {
    case MQTT_EVENT_CONNECTED:
        ctx->result = MQTTTestContext::CONNECTED;
        break;
    case MQTT_EVENT_ERROR:
        if (event->error_handle != nullptr &&
            event->error_handle->error_type == MQTT_ERROR_TYPE_CONNECTION_REFUSED)
        {
            ctx->refuseCode = (int)event->error_handle->connect_return_code;
            ctx->result = MQTTTestContext::REFUSED;
        }
        else if (ctx->result == MQTTTestContext::PENDING)
        {
            ctx->result = MQTTTestContext::TRANSPORT_ERROR;
        }
        break;
    default:
        break;
    }
    return ESP_OK;
}

bool MQTTManager::testConnection(const MQTTTestCredentials& testCreds, String& errorMsg)
{
    if (!initialized)
    {
        errorMsg = "MQTTManager not initialized";
        return false;
    }
    if (!isValidServerName(testCreds.server))
    {
        errorMsg = "Server must be a host name of 1-" + String(mqttMaxServerLength) +
                   " letters, digits, dots or hyphens";
        return false;
    }
    if (testCreds.port < 1 || testCreds.port > 65535)
    {
        errorMsg = "Port must be between 1 and 65535";
        return false;
    }
    if (ESP.getMaxAllocHeap() < mqttMinFreeBlockForTls)
    {
        errorMsg = "Not enough free memory to open a test connection; try again shortly";
        return false;
    }

    bool expected = false;
    if (!testInProgress.compare_exchange_strong(expected, true))
    {
        errorMsg = "Another MQTT test is already running";
        return false;
    }

    LOG_NOTICE("MQTT", "TEST: Testing MQTT connection to %s:%d (TLS)", testCreds.server.c_str(), testCreds.port);

    MQTTTestContext *ctx = new MQTTTestContext();
    ctx->uri = "mqtts://" + testCreds.server + ":" + String(testCreds.port);
    ctx->clientId = "ScribeTest_" + String(random(0xffff), HEX);

    esp_mqtt_client_config_t cfg = {};
    cfg.event_handle = testEventHandler;
    cfg.user_context = ctx;
    cfg.uri = ctx->uri.c_str();
    cfg.client_id = ctx->clientId.c_str();
    cfg.username = testCreds.username.c_str(); // Copied by esp_mqtt_client_init
    cfg.password = testCreds.password.c_str();
    cfg.keepalive = 10;
    cfg.crt_bundle_attach = arduino_esp_crt_bundle_attach; // as in startClientInternal()
    cfg.buffer_size = mqttBufferSize;
    cfg.network_timeout_ms = mqttNetworkTimeoutMs;
    cfg.disable_auto_reconnect = true;

    esp_mqtt_client_handle_t handle = esp_mqtt_client_init(&cfg);
    if (handle == nullptr)
    {
        delete ctx;
        testInProgress = false;
        errorMsg = "Failed to create MQTT test client";
        return false;
    }
    if (esp_mqtt_client_start(handle) != ESP_OK)
    {
        destroyClientAsync(handle, ctx);
        testInProgress = false;
        errorMsg = "Failed to start MQTT test client";
        return false;
    }

    unsigned long testStart = millis();
    while (ctx->result == MQTTTestContext::PENDING && millis() - testStart < mqttTestTimeoutMs)
    {
        esp_task_wdt_reset();
        vTaskDelay(pdMS_TO_TICKS(100));
    }

    int result = ctx->result;
    int refuseCode = ctx->refuseCode;

    // Disconnects and frees the test client (and ctx) without blocking us
    destroyClientAsync(handle, ctx);
    testInProgress = false;

    switch (result)
    {
    case MQTTTestContext::CONNECTED:
        LOG_NOTICE("MQTT", "TEST: Connection successful");
        return true;
    case MQTTTestContext::REFUSED:
        errorMsg = "Broker refused the connection (code " + String(refuseCode) + "): check username and password";
        break;
    case MQTTTestContext::TRANSPORT_ERROR:
        errorMsg = "Could not reach the broker over TLS: check server and port";
        break;
    default:
        errorMsg = "No answer from the broker within " + String(mqttTestTimeoutMs / 1000) + " seconds";
        break;
    }
    LOG_WARNING("MQTT", "TEST: %s", errorMsg.c_str());
    return false;
}
