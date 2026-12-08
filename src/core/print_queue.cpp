// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "print_queue.h"
#include <config/config.h>
#include <core/config_loader.h>
#include <core/logging.h>
#include <hardware/printer.h>
#include <utils/time_utils.h>
#include <core/system_health.h>
#include <esp_task_wdt.h>
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>
#include <freertos/task.h>

struct PrintJob
{
    bool powerCycle = false; // A printer power-cycle request, not a slip
    String timestamp; // Printed inverted at the top of the slip
    String text;
    PrintSource source;
};

static QueueHandle_t printQueue = nullptr;
static TaskHandle_t printerTask = nullptr;

// Printer task only: when the last byte of the last job left the UART
static bool jobSent = false;
static unsigned long lastSentMs = 0;

const char *printSourceName(PrintSource source)
{
    switch (source)
    {
    case PrintSource::WEB:
        return "web";
    case PrintSource::CONTENT:
        return "content";
    case PrintSource::BUTTON:
        return "button";
    case PrintSource::MQTT:
        return "MQTT";
    case PrintSource::STARTUP:
        return "startup";
    }
    return "unknown";
}

bool printQueueBegin()
{
    if (printQueue != nullptr)
    {
        return true;
    }
    printQueue = xQueueCreate(printQueueDepth, sizeof(PrintJob *));
    if (printQueue == nullptr)
    {
        LOG_ERROR("PRINTQ", "Failed to create the print queue (%d jobs)", printQueueDepth);
        return false;
    }
    return true;
}

bool enqueuePrint(const String &text, PrintSource source)
{
    if (printQueue == nullptr)
    {
        LOG_ERROR("PRINTQ", "%s job refused: print queue not created", printSourceName(source));
        return false;
    }

    PrintJob *job = new PrintJob{false, getFormattedDateTime(), text, source};
    if (xQueueSend(printQueue, &job, 0) != pdTRUE)
    {
        delete job;
        LOG_WARNING("PRINTQ", "%s job refused: queue full (%d jobs waiting)",
                    printSourceName(source), printQueueDepth);
        return false;
    }
    LOG_NOTICE("PRINTQ", "%s job queued, %u chars, %u waiting",
               printSourceName(source), text.length(), (unsigned)uxQueueMessagesWaiting(printQueue));
    return true;
}

bool enqueuePowerCycle()
{
    if (printQueue == nullptr)
    {
        LOG_ERROR("PRINTQ", "Power-cycle refused: print queue not created");
        return false;
    }
    PrintJob *job = new PrintJob{true, String(), String(), PrintSource::WEB};
    if (xQueueSend(printQueue, &job, 0) != pdTRUE)
    {
        delete job;
        LOG_WARNING("PRINTQ", "Power-cycle refused: queue full (%d jobs waiting)", printQueueDepth);
        return false;
    }
    LOG_NOTICE("PRINTQ", "Power-cycle queued, %u waiting", (unsigned)uxQueueMessagesWaiting(printQueue));
    return true;
}

unsigned printQueueWaiting()
{
    return printQueue == nullptr ? 0 : (unsigned)uxQueueMessagesWaiting(printQueue);
}

// A status question goes out only while the printer cannot still be
// printing: powered, past its settle time after power-on, and
// printerQuietBeforeAskMs since the last byte of the last job (no job is
// being sent: the caller is the printer task between jobs)
static bool quietEnoughToAsk()
{
    if (!printerManager.isReady() || millis() - printerManager.getPowerOnMs() < printerSettleMs)
    {
        return false;
    }
    return !jobSent || millis() - lastSentMs >= printerQuietBeforeAskMs;
}

// Asks the printer for its state, on the watchdog (each of the four
// queries waits up to printerStatusReplyMs)
static PaperState askPrinter()
{
    esp_task_wdt_add(NULL);
    PaperState state = printerManager.queryStatus();
    esp_task_wdt_delete(NULL);
    return state;
}

// The only task that writes to the printer. It is on the watchdog only while
// it prints a job or asks the printer, never while it waits for a job. It
// asks the printer only while idle (quietEnoughToAsk), never around a job.
static void printerTaskMain(void *)
{
    bool dtrProbed = false;

    for (;;)
    {
        PrintJob *job = nullptr;
        if (xQueueReceive(printQueue, &job, pdMS_TO_TICKS(printerIdleCheckMs)) != pdTRUE)
        {
            // No job for printerIdleCheckMs: ask the printer, so the paper
            // going out is seen within a few seconds, but only once it has
            // been quiet long enough that it cannot still be printing
            if (quietEnoughToAsk())
            {
                askPrinter();
            }
            continue;
        }
        if (job == nullptr)
        {
            continue;
        }

        // One settings snapshot per job (initialize() reads them)
        ConfigScope configScope;

        // Safe mode leaves the printer unpowered until the first job asks for it
        if (!printerManager.isReady() && isSafeMode() && !job->powerCycle)
        {
            LOG_NOTICE("PRINTQ", "Safe mode: switching the printer on for the first job");
            printerManager.initialize();
        }

        // The printer needs time after its power comes on before it reads
        // bytes; a reset sent earlier is lost and the slip prints the wrong
        // way up. Checked before every job, so the first job after a
        // power-cycle waits too.
        unsigned long sincePowerOn = millis() - printerManager.getPowerOnMs();
        if (printerManager.isReady() && sincePowerOn < printerSettleMs)
        {
            vTaskDelay(pdMS_TO_TICKS(printerSettleMs - sincePowerOn));
        }

        if (!dtrProbed && printerManager.isReady())
        {
            printerManager.probeDtrAfterPower();
            dtrProbed = true;
        }

        if (job->powerCycle)
        {
            esp_task_wdt_add(NULL);
            printerManager.powerCycle();
            esp_task_wdt_delete(NULL);
            delete job;
            continue;
        }

        if (!printerManager.isReady())
        {
            LOG_ERROR("PRINTQ", "%s job dropped: printer not ready", printSourceName(job->source));
            delete job;
            continue;
        }

        unsigned long start = millis();
        int dtrStart = printerManager.dtrLevel();
        esp_task_wdt_add(NULL);
        printerManager.printWithHeader(job->timestamp, job->text);
        esp_task_wdt_delete(NULL);
        jobSent = true;
        lastSentMs = millis();
        LOG_NOTICE("PRINTQ", "%s job printed in %lu ms, %u chars, DTR %d at start, %d at end",
                   printSourceName(job->source), millis() - start, job->text.length(), dtrStart,
                   printerManager.dtrLevel());

        delete job;
    }
}

bool startPrinterTask()
{
    if (printerTask != nullptr)
    {
        return true;
    }
    if (printQueue == nullptr)
    {
        LOG_ERROR("PRINTQ", "Printer task not started: print queue not created");
        return false;
    }
    // Core 1, with loop: printing must not wait behind TLS work on core 0
    if (xTaskCreatePinnedToCore(printerTaskMain, "printer", printerTaskStackBytes, nullptr,
                                printerTaskPriority, &printerTask, 1) != pdPASS)
    {
        LOG_ERROR("PRINTQ", "Failed to create the printer task (%u-byte stack)",
                  (unsigned)printerTaskStackBytes);
        printerTask = nullptr;
        return false;
    }
    return true;
}
