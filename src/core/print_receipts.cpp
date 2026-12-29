// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include <utils/json_helpers.h>
#include "print_receipts.h"
#include "logging.h"
#include "mqtt_handler.h"
#include "print_queue.h"
#include "printer_discovery.h"
#include "worker.h"
#include <config/config.h>
#include <web/print_tracking.h>
#include <utils/time_utils.h>
#include <esp_system.h>
#include <mbedtls/sha256.h>

using namespace ReceiptProtocol;

namespace PrintReceipts {

static Ledger ledger;
static SendBook book;
static portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED;

// A job that carries a ledger slot uses negative tracking slots; positive
// ones belong to PrintHistory
static int ledgerSlot(int trackingSlot) { return -trackingSlot; }

static Subscriptions subscriptions;

void reset()
{
    portENTER_CRITICAL(&mux);
    subscriptions = Subscriptions();
    portEXIT_CRITICAL(&mux);
}

void subscribe(esp_mqtt_client_handle_t handle)
{
    const String self = getPrinterId();
    char topic[topicSize];
    makeTopic(topic, jobsKind, self.c_str(), anyPublisher);
    const int jobs = esp_mqtt_client_subscribe(handle, topic, 0);
    makeTopic(topic, receiptsKind, self.c_str(), anyPublisher);
    const int receipts = esp_mqtt_client_subscribe(handle, topic, 0);
    portENTER_CRITICAL(&mux);
    subscriptions.requested(jobs, receipts);
    portEXIT_CRITICAL(&mux);
}

void onSubscribed(const esp_mqtt_event_handle_t event)
{
    // One topic per request, so one return code
    const int code = event->data && event->data_len == 1 ? uint8_t(event->data[0]) : -1;
    portENTER_CRITICAL(&mux);
    const bool granted = subscriptions.answered(event->msg_id, code);
    portEXIT_CRITICAL(&mux);
    if (!granted) LOG_WARNING("RECEIPT", "Broker did not grant subscription %d (code %d)", event->msg_id, code);
}

bool ready()
{
    portENTER_CRITICAL(&mux);
    const bool granted = subscriptions.ready();
    portEXIT_CRITICAL(&mux);
    return granted;
}

static void timeOutSends()
{
    portENTER_CRITICAL(&mux);
    const int count = book.tick(millis());
    portEXIT_CRITICAL(&mux);
    if (count)
        LOG_WARNING("RECEIPT", "%d slip(s) unconfirmed after %u ms: may still print, not sent again", count,
                    (unsigned)replyTimeoutMs);
}

void service()
{
    portENTER_CRITICAL(&mux);
    const bool becameReady = subscriptions.becameReady();
    portEXIT_CRITICAL(&mux);
    if (becameReady)
    {
        LOG_NOTICE("RECEIPT", "Print receipts ready");
        submitStatusJob(); // Advertise them. If the work queue is full, the next heartbeat does
    }
    timeOutSends();

    const bool held = printQueuePaused();
    portENTER_CRITICAL(&mux);
    ledger.expire(millis());
    if (held) ledger.hold();
    const bool due = ledger.receiptDue();
    portEXIT_CRITICAL(&mux);

    static unsigned long lastAsked = 0;
    if (due && MQTTManager::instance().isConnected() && millis() - lastAsked >= receiptSubmitIntervalMs)
    {
        lastAsked = millis();
        submitReceiptsJob();
    }
}

bool acceptsTopic(const char *topic, int topicLength, int payloadLength)
{
    char publisher[9];
    const Topic kind = parseTopic(topic, topicLength, getPrinterId().c_str(), publisher);
    if (kind != Topic::Refused && (kind != Topic::Receipt || payloadLength <= maxReceiptBytes)) return true;
    LOG_WARNING("RECEIPT", "Ignoring %d bytes: %s", payloadLength,
                kind == Topic::Refused ? "not a topic of this printer" : "too long for a receipt");
    return false;
}

static Field field(JsonVariantConst value)
{
    const JsonString text = value.as<JsonString>();
    return {text.c_str(), text.size()};
}

bool admit(Job &job, const JsonDocument &doc, const String &payload)
{
    if (doc.size() != 5 || !validEnvelope(field(doc["id"]), field(doc["senderId"]), field(doc["receiverId"]),
                                          job.publisher, getPrinterId().c_str()))
    {
        LOG_ERROR("RECEIPT", "Rejected print job from %s: its fields or IDs are wrong", job.publisher);
        return false;
    }
    const char *id = doc["id"].as<const char *>();
    uint8_t digest[32];
    if (mbedtls_sha256_ret((const unsigned char *)payload.c_str(), payload.length(), digest, 0) != 0)
    {
        LOG_ERROR("RECEIPT", "Cannot fingerprint print job %s: dropped", id);
        return false;
    }
    portENTER_CRITICAL(&mux);
    const auto admission = ledger.admit(job.publisher, id, digest, millis());
    portEXIT_CRITICAL(&mux);
    if (admission.verdict == Ledger::Verdict::Reserved)
    {
        job.trackingSlot = -admission.slot;
        LOG_NOTICE("RECEIPT", "Print job %s from %s (%u bytes)", id, job.publisher, payload.length());
        return true;
    }
    LOG_WARNING("RECEIPT", "Print job %s from %s not queued: %s", id, job.publisher,
                admission.verdict == Ledger::Verdict::Known      ? "already known"
                : admission.verdict == Ledger::Verdict::Conflict ? "ID reused with other content"
                                                                 : "all receipt records in use");
    return false;
}

void enqueue(const Job &job, const String &slip)
{
    // The printer task may finish the slip before the next line
    bool full = false;
    const bool queued = enqueuePrint(slip, PrintSource::MQTT, job.trackingSlot, &full);
    const bool held = printQueuePaused();
    portENTER_CRITICAL(&mux);
    if (queued) ledger.admitted(ledgerSlot(job.trackingSlot), held);
    else ledger.refused(ledgerSlot(job.trackingSlot), full, millis());
    portEXIT_CRITICAL(&mux);
    LOG_NOTICE("RECEIPT", "Its slip was %s (%u chars)",
               queued ? "queued" : full ? "refused: queue full" : "refused: printer cannot take it", slip.length());
}

void close(const Job &job)
{
    portENTER_CRITICAL(&mux);
    const bool rejected = ledger.rejected(ledgerSlot(job.trackingSlot), millis());
    portEXIT_CRITICAL(&mux);
    if (rejected) LOG_WARNING("RECEIPT", "Print job from %s rejected: it will be told failed", job.publisher);
}

void finish(int trackingSlot, bool sent)
{
    portENTER_CRITICAL(&mux);
    ledger.finish(ledgerSlot(trackingSlot), sent, millis());
    portEXIT_CRITICAL(&mux);
}

void publishDue()
{
    const String self = getPrinterId();
    // A few per job: each publish can wait mqttNetworkTimeoutMs. service() asks again.
    for (int i = 0; i < receiptsPerJob; ++i)
    {
        Receipt receipt;
        portENTER_CRITICAL(&mux);
        const bool found = ledger.takeReceipt(receipt);
        portEXIT_CRITICAL(&mux);
        if (!found) return;

        JsonDocument doc;
        doc["id"] = receipt.id;
        doc["senderId"] = receipt.sender;
        doc["receiverId"] = self;
        doc["state"] = stateName(receipt.state);
        String payload;
        char topic[topicSize];
        makeTopic(topic, receiptsKind, receipt.sender, self.c_str());
        if (!serializeWhole(doc, payload) || !MQTTManager::instance().publishRawMessage(topic, payload))
        {
            portENTER_CRITICAL(&mux);
            ledger.notPublished(receipt);
            portEXIT_CRITICAL(&mux);
            LOG_WARNING("RECEIPT", "Receipt %s for %s not published: will try again", stateName(receipt.state),
                        receipt.id);
            return;
        }
        LOG_NOTICE("RECEIPT", "Told %s that %s is %s", receipt.sender, receipt.id, stateName(receipt.state));
    }
}

// Outside the lock: it takes the time zone's
static void readClock(char (&out)[clockSize])
{
    copyText(out, isTimeSynced() ? getMemoTime().c_str() : "");
}

// What the list says of a slip, gathered before the lock is taken
struct Note
{
    char what[slipWhatSize];
    char clock[clockSize];
    SlipNote slip;

    Note(const String &topic, const String &header, const String &body, uint8_t button)
    {
        describeSlip(what, header.c_str(), body.c_str());
        readClock(clock);
        const int slash = topic.lastIndexOf('/');
        slip = {topic.c_str() + slash + 1, what, button, clock};
    }
};

static void newId(int trackingSlot, char (&id)[37])
{
    if (trackedPrintId(trackingSlot, id)) return;
    uint8_t random[16];
    esp_fill_random(random, sizeof(random));
    formatUuid4(random, id);
}

static void refused(const char *id, const Note &note)
{
    portENTER_CRITICAL(&mux);
    book.refused(id, millis(), note.slip);
    portEXIT_CRITICAL(&mux);
}

void onReceipt(const char *publisher, const String &payload)
{
    JsonDocument doc;
    State state;
    if (deserializeJson(doc, payload) || doc.size() != 4 ||
        !validEnvelope(field(doc["id"]), field(doc["senderId"]), field(doc["receiverId"]), getPrinterId().c_str(),
                       publisher) ||
        !parseReceiptState(doc["state"].as<const char *>(), state))
    {
        LOG_WARNING("RECEIPT", "Ignoring a malformed receipt from %s (%u bytes)", publisher, payload.length());
        return;
    }
    const char *id = doc["id"].as<const char *>();
    char clock[clockSize];
    readClock(clock);
    portENTER_CRITICAL(&mux);
    const bool changed = book.receipt(id, publisher, state, clock);
    portEXIT_CRITICAL(&mux);
    if (changed) LOG_NOTICE("RECEIPT", "%s says %s is %s", publisher, id, stateName(state));
}

static bool begin(const char *id, const char *receiver, bool online, const Note &note)
{
    portENTER_CRITICAL(&mux);
    const bool started = book.begin(id, receiver, online, millis(), note.slip);
    portEXIT_CRITICAL(&mux);
    return started;
}

bool send(const String &topic, const String &header, const String &body, int trackingSlot, uint8_t button)
{
    char id[37];
    newId(trackingSlot, id);
    const Note note(topic, header, body, button);

    const Route route = remoteRouteFor(topic);
    const Route::Kind kind = route.kind(ready());
    if (kind == Route::Offline)
    {
        begin(id, "", false, note);
        LOG_WARNING("RECEIPT", "%s is offline: nothing sent", topic.c_str());
        return false;
    }
    if (route.refusesHeader(header.length(), maxRemoteParameterLength))
    {
        LOG_ERROR("RECEIPT", "Heading is over %d characters: not sent", maxRemoteParameterLength);
        refused(id, note);
        return false;
    }
    if (kind == Route::ByName)
    {
        // No receipt will come, so only a failure is worth listing
        const bool published = publishMQTTMessage(topic, header, body);
        if (!published) refused(id, note);
        return published;
    }

    JsonDocument doc;
    doc["id"] = id;
    const String self = getPrinterId();
    doc["senderId"] = self;
    doc["receiverId"] = route.receiver();
    doc["header"] = header;
    doc["body"] = body;
    String payload;
    if (!serializeWhole(doc, payload))
    {
        LOG_ERROR("RECEIPT", "No memory to send %s: not sent", id);
        refused(id, note);
        return false;
    }
    if (header.isEmpty() || payload.length() > (unsigned int)mqttMaxInboundPayloadBytes)
    {
        LOG_ERROR("RECEIPT", "Slip has no header or is over %d bytes (is %u): not sent", mqttMaxInboundPayloadBytes,
                  payload.length());
        refused(id, note);
        return false;
    }
    // Before the publish: the reply can come before it returns
    if (!begin(id, route.receiver(), true, note))
    {
        LOG_WARNING("RECEIPT", "%s not sent: ID used before, or %d slips await a reply", id, capacity);
        return false;
    }
    char jobTopic[topicSize];
    makeTopic(jobTopic, jobsKind, route.receiver(), self.c_str());
    if (MQTTManager::instance().publishRawMessage(jobTopic, payload)) return true;
    portENTER_CRITICAL(&mux);
    book.failed(id);
    portEXIT_CRITICAL(&mux);
    return false;
}

void notGenerated(const String &topic, const String &kind, uint8_t button)
{
    char id[37];
    newId(0, id);
    refused(id, Note(topic, kind, String(), button));
}

bool lookup(const char *id, State &out)
{
    timeOutSends();
    portENTER_CRITICAL(&mux);
    const bool found = book.lookup(id, out);
    portEXIT_CRITICAL(&mux);
    return found;
}

bool awaitingReceipt(const char *id)
{
    State state;
    return lookup(id, state) && state == State::Pending;
}

int sentSlips(SentSlip (&out)[capacity], uint64_t &revision)
{
    timeOutSends();
    portENTER_CRITICAL(&mux);
    const int count = book.list(out);
    revision = book.revision();
    portEXIT_CRITICAL(&mux);
    return count;
}

void markSlipsSeen(uint64_t upTo)
{
    portENTER_CRITICAL(&mux);
    book.markSeen(upTo);
    portEXIT_CRITICAL(&mux);
}

} // namespace PrintReceipts
