// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "print_history.h"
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

// The printer task only publishes activity. The loop drives the LEDs.
static std::atomic<PrintActivity> activity{PrintActivity::Idle};
static std::atomic<uint32_t> activityEnd{0};

static void showPrintResult(bool sent, uint32_t end)
{
    activityEnd.store(end);
    activity.store(sent ? PrintActivity::Printing : PrintActivity::Failed);
}

PrintActivity printActivity()
{
    auto phase = activity.load();
    if ((phase == PrintActivity::Printing || phase == PrintActivity::Failed) &&
        int32_t(millis() - activityEnd.load()) >= 0)
    {
        if (activity.compare_exchange_strong(phase, PrintActivity::Idle))
            return PrintActivity::Idle;
    }
    return phase;
}

struct PrintJob
{
    bool powerCycle = false; // A printer power-cycle request, not a slip
    String timestamp; // Printed inverted at the top of the slip
    String text;
    PrintSource source;
    int trackingSlot;
};

static QueueHandle_t printQueue = nullptr;
static TaskHandle_t printerTask = nullptr;

// Printer task only: when the last byte of the last job left the UART, and
// how long that job may take to print
static bool jobSent = false;
static unsigned long lastSentMs = 0;
static unsigned long lastPrintMs = 0;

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

bool enqueuePrint(const String &text, PrintSource source, int trackingSlot)
{
    if (printerLeftOff())
    {
        LOG_ERROR("PRINTQ", "%s job dropped: printer left off after a restart at switch-on", printSourceName(source));
        return false;
    }
    if (printQueue == nullptr)
    {
        LOG_ERROR("PRINTQ", "%s job refused: print queue not created", printSourceName(source));
        return false;
    }

    PrintJob *job = new PrintJob{false, getFormattedDateTime(), text, source, trackingSlot};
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
    if (printerLeftOff())
    {
        LOG_ERROR("PRINTQ", "Power-cycle refused: printer left off after a restart at switch-on");
        return false;
    }
    if (printQueue == nullptr)
    {
        LOG_ERROR("PRINTQ", "Power-cycle refused: print queue not created");
        return false;
    }
    PrintJob *job = new PrintJob{true, String(), String(), PrintSource::WEB, 0};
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
// printerQuietBeforeAskMs (or the last job's print time, if longer) since the
// last byte of the last job. The caller is the printer task between jobs, so
// no job is being sent. Jobs held in the queue were not sent and do not count.
static bool quietEnoughToAsk()
{
    if (!printerManager.isReady() || millis() - printerManager.getPowerOnMs() < printerSettleMs)
    {
        return false;
    }
    unsigned long quietMs = lastPrintMs > printerQuietBeforeAskMs ? lastPrintMs : printerQuietBeforeAskMs;
    return !jobSent || millis() - lastSentMs >= quietMs;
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

static const char *holdName(PaperState state)
{
    return state == PaperState::OUT ? "paper out" : "printer error";
}

// Sends one slip, paced: its first byte goes only once the last job has had
// its estimated print time (printerLineMs a line, at least printerJobGapMs)
// since its last byte left the UART. Nothing goes out in a burst. Returns
// the ms it took to send.
static unsigned long sendPaced(const String &header, const String &text, int trackingSlot = 0)
{
    if (jobSent)
    {
        unsigned long since = millis() - lastSentMs;
        if (since < lastPrintMs)
        {
            vTaskDelay(pdMS_TO_TICKS(lastPrintMs - since));
        }
    }
    unsigned long start = millis();
    esp_task_wdt_add(NULL);
    activity.store(PrintActivity::Sending);
    int lines = printerManager.printWithHeader(header, text);
    esp_task_wdt_delete(NULL);
    finishTrackedPrint(trackingSlot, lines > 0 ? PrintHistory::Sent : PrintHistory::Failed);
    jobSent = true;
    lastSentMs = millis();
    unsigned long printMs = (unsigned long)lines * printerLineMs;
    lastPrintMs = printMs > printerJobGapMs ? printMs : printerJobGapMs;
    showPrintResult(lines > 0, lastSentMs + lastPrintMs);
    return lastSentMs - start;
}

// While the printer is out of paper or in error: print nothing (jobs wait in
// the queue in order) and keep asking while idle. Returns once two checks
// in a row find it ready (or silent, which never holds prints). If the
// paper was out, the back message is sent first, alone and paced; the held
// jobs then go one at a time, each paced, through the normal path.
static void waitWhileHeld()
{
    PaperState state = printerManager.paperState();
    PaperState lastHold = state;
    unsigned long heldSince = printerManager.paperOutSinceMs();
    bool paperWasOut = state == PaperState::OUT;
    LOG_WARNING("PRINTER", "%s, %u waiting: prints wait until it is ready", holdName(state),
                printQueueWaiting());
    while (paperStateHolds(state))
    {
        vTaskDelay(pdMS_TO_TICKS(printerIdleCheckMs));
        if (!quietEnoughToAsk())
        {
            continue;
        }
        state = askPrinter();
        if (paperStateHolds(state))
        {
            lastHold = state;
            paperWasOut = paperWasOut || state == PaperState::OUT;
        }
    }

    unsigned long heldS = ((uint32_t)millis() - heldSince) / 1000;
    if (state == PaperState::UNKNOWN)
    {
        LOG_WARNING("PRINTER", "status unknown after %lu s held (no reply), printing %u waiting",
                    heldS, printQueueWaiting());
        return;
    }
    if (!paperWasOut)
    {
        LOG_NOTICE("PRINTER", "ready after %lu s (%s), %u waiting", heldS, holdName(lastHold),
                   printQueueWaiting());
        return;
    }
    LOG_NOTICE("PRINTER", "paper back after %lu s, %u waiting", heldS, printQueueWaiting());
    ConfigScope configScope;
    unsigned long sendMs = sendPaced(getFormattedDateTime(), paperBackMessage);
    LOG_NOTICE("PRINTQ", "back message sent in %lu ms, next job after %lu ms", sendMs, lastPrintMs);
}

// The only task that writes to the printer. It is on the watchdog only while
// it prints a job or asks the printer, never while it waits for a job. It
// asks the printer only while idle (quietEnoughToAsk), never around a job,
// and paces every job (sendPaced).
static void printerTaskMain(void *)
{
    bool dtrProbed = false;

    for (;;)
    {
        // The power mark clears once the rail has been on printerPowerGuardMs
        // (a restart before then leaves the printer off next boot). Wake in
        // time for it rather than a whole idle check later.
        unsigned long guardLeftMs = clearPrinterPowerMarkIfDue(printerManager.getPowerOnMs());

        if (paperStateHolds(printerManager.paperState()))
        {
            waitWhileHeld();
        }

        PrintJob *job = nullptr;
        unsigned long waitMs = (guardLeftMs > 0 && guardLeftMs + 50 < printerIdleCheckMs) ? guardLeftMs + 50
                                                                                      : printerIdleCheckMs;
        if (xQueueReceive(printQueue, &job, pdMS_TO_TICKS(waitMs)) != pdTRUE)
        {
            // No job for printerIdleCheckMs: ask the printer, so the paper
            // going out is seen within a few seconds, but only once it has
            // been quiet long enough that it cannot still be printing. A
            // hold goes round to waitWhileHeld() at the top.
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
            finishTrackedPrint(job->trackingSlot, PrintHistory::Failed);
            showPrintResult(false, millis() + printerJobGapMs);
            LOG_ERROR("PRINTQ", "%s job dropped: printer not ready", printSourceName(job->source));
            delete job;
            continue;
        }

        int dtrStart = printerManager.dtrLevel();
        unsigned long sendMs = sendPaced(job->timestamp, job->text, job->trackingSlot);
        LOG_NOTICE("PRINTQ", "%s job sent in %lu ms, %u chars, next job after %lu ms, DTR %d at start, %d at end",
                   printSourceName(job->source), sendMs, job->text.length(), lastPrintMs, dtrStart,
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
