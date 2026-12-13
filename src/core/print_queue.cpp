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
PrintActivity printActivity() { return activity.load(); }

struct PrintJob
{
    String timestamp; // Printed inverted at the top of the slip
    String text;
    PrintSource source;
    int trackingSlot;
};

static QueueHandle_t printQueue = nullptr;
static TaskHandle_t printerTask = nullptr;

enum class Phase : uint8_t { Locked, Available, Pending, Running, Finished, Fault };
static std::atomic<Phase> phase{Phase::Locked};
static std::atomic<uint32_t> challenge{0};
static std::atomic<bool> approved{false};

const char *printerBlockReason()
{
    if (!PrinterSafety::revA.verified()) return "Local printing locked pending A4L hardware verification";
    if (printerLeftOff() || isSafeMode()) return "Printer disabled by the boot safety guard";
    switch (phase.load())
    {
    case Phase::Available: return nullptr;
    case Phase::Pending: return "One job awaits local USB confirmation";
    case Phase::Running: return "Printer session in progress";
    case Phase::Finished: return "Commissioning session finished. Printer power off";
    case Phase::Fault: return "Printer safety stop. Inspect before any further test";
    default: return "Printer unavailable";
    }
}

void confirmPrinterJob(const char *line)
{
    const uint32_t id = challenge.load();
    if (!id || phase.load() != Phase::Pending) return;
    char expected[24];
    snprintf(expected, sizeof(expected), "CONFIRM %08lX", (unsigned long)id);
    if (strcmp(expected, line) == 0) approved.store(true);
}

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
    }
    return "unknown";
}

bool printQueueBegin()
{
    if (!PrinterSafety::revA.verified()) return true; // No queue allocation during lockout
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
    Phase expected = Phase::Available;
    if (printerBlockReason() || text.isEmpty() ||
        !phase.compare_exchange_strong(expected, Phase::Pending))
    {
        LOG_WARNING("PRINTQ", "%s refused by printer safety gate", printSourceName(source));
        return false;
    }
    PrintJob *job = new PrintJob{getFormattedDateTime(), text, source, trackingSlot};
    if (job->text.length() != text.length() || xQueueSend(printQueue, &job, 0) != pdTRUE)
    {
        delete job;
        phase.store(Phase::Fault);
        return false;
    }
    return true;
}

unsigned printQueueWaiting() { return phase.load() == Phase::Pending ? 1u : 0u; }

// The only friend with access to the powered UART. No retry or recovery slip.
class PrinterSession
{
public:
    static PaperState run(const PrintJob &job)
    {
        auto &p = printerManager;
        if (!PrinterSafety::revA.verified() || !approved.exchange(false) ||
            phase.load() != Phase::Running || printerLeftOff() || isSafeMode())
            return PaperState::ERROR;
        p.initialize();
        if (!p.isReady()) return PaperState::ERROR;
        delay(printerSettleMs);
        if (!p.isReady()) return PaperState::ERROR;
        const auto state = p.queryStatus();
        if (state != PaperState::IN) return state;
        p.paper.store(uint32_t(state));
        activity.store(PrintActivity::Sending);
        if (p.printWithHeader(job.timestamp, job.text) <= 0) return PaperState::ERROR;
        activity.store(PrintActivity::Printing);
        PrinterSafety::Completion completion;
        using Result = PrinterSafety::Completion::Result;
        while (p.isReady() && !p.uart->available())
        {
            const auto r = completion.sample(PrinterSafety::revA, millis() - p.getPowerOnMs(),
                                             digitalRead(BOARD_PRINTER_DTR_PIN));
            if (r == Result::Complete && p.isReady()) return PaperState::IN;
            if (r == Result::Fault) break;
            esp_task_wdt_reset();
            delay(1);
        }
        return PaperState::ERROR;
    }

    static void finish(PaperState state)
    {
        printerManager.powerOffInternal();
        const bool ok = state == PaperState::IN;
        printerManager.paper.store(ok ? uint32_t(PaperState::UNKNOWN) :
                                   (uint32_t(millis()) & ~3u) | uint32_t(state));
        activity.store(ok || state == PaperState::OUT ? PrintActivity::Idle : PrintActivity::Failed);
        phase.store(ok ? Phase::Finished : Phase::Fault);
        clearPrinterPowerMarkIfDue(printerManager.getPowerOnMs());
    }
};

static void printerTaskMain(void *)
{
    PrintJob *job = nullptr;
    if (xQueueReceive(printQueue, &job, portMAX_DELAY) == pdTRUE && job)
    {
        const uint32_t start = millis();
        const uint32_t id = esp_random() | 1u;
        challenge.store(id);
        Serial.printf("A4L %s %u bytes. For this job only, within 30 s: CONFIRM %08lX\n",
                      printSourceName(job->source), (unsigned)job->text.length(), (unsigned long)id);
        while (!approved.load() && millis() - start < printerApprovalMs) delay(10);
        challenge.store(0);
        phase.store(Phase::Running);
        PaperState result = PaperState::ERROR;
        if (approved.load() && millis() - start < printerApprovalMs && esp_task_wdt_add(NULL) == ESP_OK)
        {
            ConfigScope configScope;
            result = PrinterSession::run(*job);
            PrinterSession::finish(result);
            esp_task_wdt_delete(NULL);
        }
        else PrinterSession::finish(result);
        finishTrackedPrint(job->trackingSlot, result == PaperState::IN ? PrintHistory::Sent : PrintHistory::Failed);
        delete job;
    }
    vTaskDelete(nullptr);
}

bool startPrinterTask()
{
    if (!PrinterSafety::revA.verified() || isSafeMode() || printerLeftOff())
    {
        LOG_WARNING("PRINTQ", "%s", printerBlockReason());
        return false;
    }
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
    phase.store(Phase::Available);
    return true;
}
