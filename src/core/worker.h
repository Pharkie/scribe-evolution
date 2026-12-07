// SPDX-License-Identifier: CC-BY-NC-SA-4.0
//
// The worker: one task (core 0, workerStackBytes) that runs every job that
// waits on the internet. It is the only task that generates online content
// and the only caller of APIClient, so no slow HTTPS call runs on loop
// (buttons, LEDs) or on async_tcp (the web server), both on the watchdog.
//
// Producers put a job on the work queue (workQueueDepth deep) and never wait:
// a full queue is refused at once and the caller reports it (503 on the web;
// a log line and a red flash for a button; Unbidden Ink reschedules).
//
// Each job runs inside its own ConfigScope and is delivered one way:
// - PRINT: the result goes on the print queue (enqueuePrint)
// - WEB_RESULT: the result goes into a web job slot, which the page polls
//   through GET /api/jobs/{id}
// MQTT_TOPIC and STATUS (MQTT publishes) arrive in round 2's P2b-2, TIMEZONE
// (the time zone lookup) in P2c: each is a new Delivery value and a case in
// worker.cpp's deliver().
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
    CONTENT, // executeContentAction(action, customData, sender)
    AI_TEST  // check an OpenAI API key (customData) against the models endpoint
};

// Where the result goes
enum class Delivery : uint8_t
{
    PRINT,     // the print queue, as printSource
    WEB_RESULT // the web job slot webJobId
    // MQTT_TOPIC, STATUS: P2b-2. TIMEZONE: P2c.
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
 * @brief Take a web job slot and queue the job. Never blocks.
 * @return the job id (never 0) for GET /api/jobs/{id}, or 0 when no slot is
 * free or the work queue is full (the slot is given back): answer 503
 */
uint32_t submitWebJob(WorkKind kind, ContentActionType action, const String &customData);

// A web job as GET /api/jobs/{id} reports it
enum class WebJobState : uint8_t
{
    PENDING, // waiting or running
    DONE,
    FAILED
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
 * webJobResultTtlMs ago (404)
 */
bool getWebJob(uint32_t id, WebJobView &out);

#endif // WORKER_H
