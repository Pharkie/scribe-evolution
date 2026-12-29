// SPDX-License-Identifier: CC-BY-NC-SA-4.0
//
// Print receipts between two printers (docs/mqtt-receipts.md), joined to the
// broker, the print queue and the worker. The decisions are in
// receipt_protocol.h. Callers reach this only behind mqttReceiptsEnabled.
//
// One spinlock guards both the ledger and the book. It is a leaf: nothing is
// logged, allocated or published inside it, so the printer task may take it
// while it holds its queue lock.
#pragma once
#include <Arduino.h>
#include <ArduinoJson.h>
#include <mqtt_client.h>
#include <core/receipt_protocol.h>

namespace PrintReceipts {

// Broker session. Ready once the broker granted both subscriptions; only then
// does discovery advertise receipts, or this printer ask for one.
void reset();                                        // esp-mqtt task: connected or disconnected. loop: client dropped
void subscribe(esp_mqtt_client_handle_t handle);     // loop, under the MQTT mutex
void onSubscribed(const esp_mqtt_event_handle_t event); // esp-mqtt task
bool ready();

// loop: time out sends, mark waiting slips held, ask the worker to send what is due
void service();

// esp-mqtt task, at a message's first part. False (logged): drop it. True for
// topics that are not this protocol's.
bool acceptsTopic(const char *topic, int topicLength, int payloadLength);

// Receiver (esp-mqtt task): admit, enqueue, then always close
struct Job
{
    const char *publisher; // The device ID its topic proves
    int trackingSlot;      // 0 until admitted
};
// False (logged) when nothing may be queued: invalid, seen before, or no record free
bool admit(Job &job, const JsonDocument &doc, const String &payload);
void enqueue(const Job &job, const String &slip);
// Reports an admitted job that never reached enqueue() as failed
void close(const Job &job);
// From finishTrackedPrint(), on the printer task and under its queue lock
void finish(int trackingSlot, bool sent);
// Worker: publish the receipts that are due
void publishDue();

// Sender
void onReceipt(const char *publisher, const String &payload); // esp-mqtt task
// Worker: send with an ID to a printer that answers, by name to one that does
// not, and not at all to one known to be offline. Never sends twice.
bool send(const String &topic, const String &header, const String &body, int trackingSlot);
bool lookup(const char *id, ReceiptProtocol::State &out);

} // namespace PrintReceipts
