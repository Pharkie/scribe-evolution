// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "print_queue.h"
#include <config/config.h>
#include <core/config_loader.h>
#include <core/logging.h>
#include <hardware/printer.h>
#include <utils/time_utils.h>
#include <core/system_health.h>
#include <esp_task_wdt.h>
#include <atomic>
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>
#include <freertos/task.h>

struct PrintJob
{
    bool powerCycle = false; // A printer power-cycle request, not a slip
    String timestamp; // Printed inverted at the top of the slip
    String text;
    PrintSource source;
    bool reprinted = false; // Printed once already and found the printer not ready after it
};

static QueueHandle_t printQueue = nullptr;
static TaskHandle_t printerTask = nullptr;

// The job held at the head while the paper is out. Printer task only; the
// flag lets other tasks count it.
static PrintJob *heldJob = nullptr;
static std::atomic<bool> jobHeld{false};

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
    unsigned queued = printQueue == nullptr ? 0 : (unsigned)uxQueueMessagesWaiting(printQueue);
    return queued + (jobHeld.load(std::memory_order_acquire) ? 1 : 0);
}

static void holdJob(PrintJob *job)
{
    heldJob = job;
    jobHeld.store(true, std::memory_order_release);
}

static PrintJob *takeHeldJob()
{
    PrintJob *job = heldJob;
    heldJob = nullptr;
    jobHeld.store(false, std::memory_order_release);
    return job;
}

// Asks the printer for its state, on the watchdog (each of the three
// queries waits up to printerStatusReplyMs)
static PaperState askPrinter()
{
    esp_task_wdt_add(NULL);
    PaperState state = printerManager.queryStatus();
    esp_task_wdt_delete(NULL);
    return state;
}

static const char *holdName(PaperState state)
{
    switch (state)
    {
    case PaperState::OUT:
        return "paper out";
    case PaperState::LID_OPEN:
        return "lid open";
    case PaperState::ERROR:
        return "printer error";
    default:
        return "not ready";
    }
}

static void logHeld(PaperState state, const char *extra)
{
    LOG_WARNING("PRINTER", "%s, %u held%s", holdName(state), printQueueWaiting(), extra);
}

// While prints are held (paper out, lid open or offline): ask every
// paperCheckMs, print nothing. Returns once the printer has been ready (or
// silent, which never holds prints) for printerReadySettleMs over two checks
// or more, so a roll dropped in before the lid is closed does not print into
// an open lid.
static void waitUntilReady()
{
    unsigned long heldSince = printerManager.paperOutSinceMs();
    bool paperWasOut = printerManager.paperState() == PaperState::OUT;
    PaperState state = printerManager.paperState();
    PaperState lastHold = state;
    unsigned long readySince = 0;
    int readyChecks = 0;
    for (;;)
    {
        vTaskDelay(pdMS_TO_TICKS(paperCheckMs));
        state = askPrinter();
        if (paperStateHolds(state))
        {
            if (state != lastHold)
            {
                logHeld(state, "");
                lastHold = state;
            }
            paperWasOut = paperWasOut || state == PaperState::OUT;
            readyChecks = 0;
            continue;
        }
        if (readyChecks == 0)
        {
            readySince = millis();
        }
        readyChecks++;
        if (readyChecks >= 2 && millis() - readySince >= printerReadySettleMs)
        {
            break;
        }
    }

    unsigned long heldS = ((uint32_t)millis() - heldSince) / 1000;
    if (state == PaperState::UNKNOWN)
    {
        LOG_WARNING("PRINTER", "status unknown after %lu s held (no reply), printing %u held",
                    heldS, printQueueWaiting());
        return;
    }
    if (!paperWasOut)
    {
        LOG_NOTICE("PRINTER", "ready after %lu s (%s), %u held", heldS, holdName(lastHold),
                   printQueueWaiting());
        return;
    }
    LOG_NOTICE("PRINTER", "paper back after %lu s, %u held", heldS, printQueueWaiting());

    // The back message first, through the normal print path, then the held jobs
    ConfigScope configScope;
    esp_task_wdt_add(NULL);
    printerManager.printWithHeader(getFormattedDateTime(), paperBackMessage);
    esp_task_wdt_delete(NULL);
}

// The only task that writes to the printer. It is on the watchdog only while
// it prints a job or asks the printer, never while it waits for a job.
static void printerTaskMain(void *)
{
    bool dtrProbed = false;

    for (;;)
    {
        if (paperStateHolds(printerManager.paperState()))
        {
            waitUntilReady();
        }

        // The held job first (in order: it was the head of the queue)
        PrintJob *job = takeHeldJob();
        if (job == nullptr && xQueueReceive(printQueue, &job, pdMS_TO_TICKS(printerIdleCheckMs)) != pdTRUE)
        {
            // No job for printerIdleCheckMs: ask the printer, so the lid or
            // the paper is seen within a few seconds, printing or not. Not
            // asked while unpowered (safe mode) or in its settle time.
            if (printerManager.isReady() &&
                millis() - printerManager.getPowerOnMs() >= printerSettleMs)
            {
                bool wasHolding = paperStateHolds(printerManager.paperState());
                PaperState idle = askPrinter();
                if (!wasHolding && paperStateHolds(idle))
                {
                    logHeld(idle, " (seen while idle)");
                }
                // A hold goes round to waitUntilReady() at the top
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

        // Before every job: not ready (paper out, lid open, offline) holds it
        // at the head of the queue
        PaperState before = askPrinter();
        if (paperStateHolds(before))
        {
            holdJob(job);
            logHeld(before, "");
            continue;
        }

        unsigned long start = millis();
        int dtrStart = printerManager.dtrLevel();
        esp_task_wdt_add(NULL);
        printerManager.printWithHeader(job->timestamp, job->text);
        esp_task_wdt_delete(NULL);
        LOG_NOTICE("PRINTQ", "%s job printed in %lu ms, %u chars, DTR %d at start, %d at end",
                   printSourceName(job->source), millis() - start, job->text.length(), dtrStart,
                   printerManager.dtrLevel());

        // After every job, the same test: paper that ran out probably ran out
        // part way through this one, and a lid that is open now was probably
        // open for it, so it prints again once the printer is ready. Only
        // once per job: a jam that no sensor sees must not heat the same
        // spot job after job.
        PaperState after = askPrinter();
        if (paperStateHolds(after))
        {
            if (!job->reprinted)
            {
                job->reprinted = true;
                holdJob(job);
                logHeld(after, " (the job just printed prints again)");
                continue;
            }
            logHeld(after, " (the job just printed was a reprint: not printed again)");
        }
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
