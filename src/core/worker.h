// SPDX-License-Identifier: CC-BY-NC-SA-4.0
//
// The worker: one task (core 0, workerStackBytes) that runs every job that
// waits on the internet. It is the only task that generates online content
// and the only caller of APIClient, so no slow HTTPS call runs on loop
// (buttons, LEDs) or on async_tcp (the web server), both on the watchdog.
//
// Producers put a job on the work queue (workQueueDepth deep) and never wait:
// a full queue is refused at once and the caller reports it (503 on the web;
// a log line and a red flash for a button).
//
// Each job runs inside its own ConfigScope and is delivered one way:
// - PRINT: the result goes on the print queue (enqueuePrint)
// - WEB_RESULT: the result goes into a web job slot, which the page polls
//   through GET /api/jobs/{id}
// - MQTT_TOPIC: the result is published to an MQTT topic (a button bound to
//   a topic, POST /api/print-mqtt)
// - STATUS: this printer's retained status is published (heartbeat, connect)
// - NONE: nothing to deliver (the LED strip power-cycle)
// The worker is the only task that publishes over MQTT.
//
// The content stock: the worker keeps one finished result of each online
// type (joke, quote, quiz, news). A CONTENT job of a stocked type
// takes it and is delivered at once with no fetch; news only if fetched less
// than newsStockMaxAgeMs ago. When the work queue is empty, with WiFi up, the
// clock synced and not in safe mode, the worker refills one empty type at a
// time, checking the queue between refills, so a job waits behind at most
// the one refill already running. A failed refill is tried again after
// contentStockRetryMs.
//
// Supervision: the worker publishes when its job started and what it is. An
// esp_timer looks every workerCheckIntervalMs; a job older than
// workerJobHardLimitMs is a hang, and the device restarts with the culprit
// "worker:<kind>".

#ifndef WORKER_H
#define WORKER_H

#include <Arduino.h>
#include <core/print_queue.h>
#include <utils/content_actions.h>

// What the worker does
enum class WorkKind : uint8_t
{
    CONTENT,        // executeContentAction(action, customData)
    PUBLISH,        // content already given (header, customData as body): nothing to generate
    STATUS,         // nothing to generate: deliver() builds and publishes the status or the receipts due
    LED_POWER_CYCLE // ledEffects().powerCycle(); no result
};

// Where the result goes
enum class Delivery : uint8_t
{
    PRINT,      // the print queue, as printSource
    WEB_RESULT, // the web job slot webJobId
    MQTT_TOPIC, // publishMessage(topic, header, body)
    STATUS,     // publishPrinterStatus()
    RECEIPTS,   // PrintReceipts::publishDue()
    NONE        // the job's own work is all there is
};

/**
 * @brief Create the work queue, the web job slots' lock, the worker task and
 * its supervision timer. Call once in setup(), after APIClient::begin() and
 * before the web server starts. Runs in safe mode too: web content still works.
 */
bool workerBegin();

/**
 * @brief The worker task, or nullptr before workerBegin(). APIClient refuses
 * any call made from another task.
 */
TaskHandle_t workerTaskHandle();

/**
 * @brief Queue content to be generated and printed. Never blocks.
 * @return false (logged) when the work queue is full or was never created
 */
bool submitPrintJob(ContentActionType action, PrintSource source, const String &customData = "");

/**
 * @brief Generate content and publish it to an MQTT topic (a button bound to
 * a topic). button: 1 to 4. Never blocks.
 * @return false (logged) when the work queue is full
 */
bool submitMqttJob(ContentActionType action, const String &topic, uint8_t button);

/**
 * @brief Publish content already given to an MQTT topic (POST /api/print-mqtt).
 * Never blocks.
 * @return false (logged) when the work queue is full: answer 503
 */
bool submitPublishJob(const String &topic, const String &header, const String &body, int trackingSlot = 0);

/**
 * @brief Publish this printer's status. At most one waits at a time: a call
 * while one is queued does nothing. Never blocks.
 * @return false (logged) when the work queue is full; the next heartbeat tries again
 */
bool submitStatusJob();

/**
 * @brief Publish the print receipts that are due (mqttReceiptsEnabled only).
 * At most one waits at a time. Never blocks.
 * @return false (logged) when the work queue is full; the next loop pass asks again
 */
bool submitReceiptsJob();

/**
 * @brief Power-cycle the LED strip on the worker (it waits ~100 ms with the
 * strip's eFuse off). Never blocks.
 * @return false (logged) when the work queue is full: answer 503
 */
bool submitLedPowerCycleJob();

/**
 * @brief Take a web job slot and queue the job. Never blocks.
 * @return the job id (never 0) for GET /api/jobs/{id}, or 0 when no slot is
 * free or the work queue is full (the slot is given back): answer 503
 * @param owner the access key's tag, 0 when the caller has none
 */
uint32_t submitWebJob(ContentActionType action, const String &customData, uint32_t owner);

// A web job as GET /api/jobs/{id} reports it
enum class WebJobState : uint8_t
{
    PENDING, // waiting or running
    DONE,
    FAILED,
    OUT_OF_MEMORY // the result is held but could not be copied out
};

struct WebJobView
{
    WebJobState state;
    String header; // DONE
    String body;   // DONE
    String error;  // FAILED
};

/**
 * @brief Copy a web job's state and result
 * @return false when the id is unknown, or the job ended more than
 * webJobResultTtlMs ago (404), or an access key (reader, its tag) asks for a
 * job it did not start. A reader of 0 sees every job.
 */
bool getWebJob(uint32_t id, uint32_t reader, WebJobView &out);

// The types the worker keeps in stock
static const int contentStockTypes = 4;

/**
 * @brief For /api/diagnostics: the i-th stocked type (0 to contentStockTypes - 1)
 * and how long ago its stocked result was fetched. Any task may call it: it
 * reads only a published timestamp, never the stock itself.
 * @return false when that type's stock is empty (action is still set)
 */
bool contentStockAge(int i, ContentActionType &action, uint32_t &ageMs);

#endif // WORKER_H
