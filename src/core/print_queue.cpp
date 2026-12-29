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
#include <Preferences.h>
#include <memory>
#include <mutex>
#include <core/nvs_keys.h>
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

static bool paired = false;  // Set once in setup, before starting any clients
static std::atomic<uint32_t> checkedAt{0};
// Never hold this lock during UART, logging, NVS, web or network I/O.
// Readers take a snapshot of immutable jobs and copy the text outside it.
static std::mutex queueLock;
using Slip = std::shared_ptr<const PrintJob>;
static Slip pairedJobs[pairedQueueDepth];
static unsigned head = 0;
static std::atomic<unsigned> depth{0};
static std::atomic<bool> paused{false};
static std::atomic<bool> checking{false};
static bool inFlight = false;
using PrinterFault = PrinterSafety::Fault;
static std::atomic<PrinterFault> lastFault{PrinterFault::None};
#ifndef RELEASE_BUILD
// Last polled UART outcome only. This diagnostic never initiates a query.
static std::atomic<int> lastReply{-3};
int lastPrinterReply() { return lastReply.load(); }
#endif

const char *printerFaultName()
{
    // A terminal stop takes precedence over any recoverable warning.
    if (phase.load() == Phase::Fault) return nullptr;
    switch (lastFault.load()) {
    case PrinterFault::TemperatureOrVoltage: return "temperatureOrVoltage";
    case PrinterFault::Unrecoverable: return "unrecoverable";
    case PrinterFault::Cutter: return "cutter";
    case PrinterFault::StatusUnavailable: return "statusUnavailable";
    default: return nullptr;
    }
}
bool printQueuePaused() { return paused.load(); }

int snapshotPrintQueue(WaitingSlip (&jobs)[pairedQueueDepth])
{
    Slip copy[pairedQueueDepth];
    unsigned count = 0;
    {
        std::lock_guard<std::mutex> guard(queueLock);
        for (unsigned i = inFlight ? 1 : 0; i < depth.load(); ++i)
            copy[count++] = pairedJobs[(head + i) % pairedQueueDepth];
    }
    for (unsigned i = 0; i < count; ++i) {
        jobs[i].source = printSourceName(copy[i]->source);
        if (copy[i]->source == PrintSource::AP_DETAILS) {
            jobs[i].text = "Private Wi-Fi setup slip";
            continue;
        }
        jobs[i].text = copy[i]->text;
        if (jobs[i].text.length() != copy[i]->text.length()) return -1;
    }
    return int(count);
}

bool paperCheckAvailable()
{
    return paired && !printerLeftOff() && !isSafeMode() &&
           phase.load() != Phase::Locked && phase.load() != Phase::Fault;
}
bool paperCheckRunning() { return checking.load(); }
uint32_t paperCheckedAtMs() { return checkedAt.load(); }

static const char queueFullReason[] = "Printer queue full";
bool isQueueFull(const char *blockReason) { return blockReason == queueFullReason; }

const char *printerBlockReason()
{
    if (!paired && !PrinterSafety::revA.verified()) return "Local printing locked pending A4L hardware verification";
    if (printerLeftOff() || isSafeMode()) return "Printer disabled by the boot safety guard";
    switch (phase.load())
    {
    case Phase::Available:
        if (paired && depth.load() >= pairedQueueDepth) return queueFullReason;
        return nullptr;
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
    case PrintSource::AP_DETAILS:
        return "setup";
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
    if (!PrinterSafety::revA.verified()) {
        Preferences settings;
        if (!settings.begin(NVS_BENCH_NAMESPACE, true)) return true;
        paired = settings.getBool(NVS_BENCH_STARTUP, false);
        settings.end();
        return true; // The paired task owns its own FIFO.
    }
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

#ifndef RELEASE_BUILD
static std::atomic<bool> status4{false};

bool requestStatus4()
{
    std::lock_guard<std::mutex> guard(queueLock);
    if (!paperCheckAvailable() || checking.load() || inFlight || depth.load()) return false;
    status4.store(true);
    checking.store(true);
    xTaskNotifyGive(printerTask);
    return true;
}
#endif

bool requestPaperCheck()
{
    std::lock_guard<std::mutex> guard(queueLock);
    if (!paperCheckAvailable() || checking.load() || inFlight) return false;
    checking.store(true);
    xTaskNotifyGive(printerTask);
    return true;
}

// One reading both refuses the slip and says why
static inline bool blocked(bool *queueFull)
{
    const char *reason = printerBlockReason();
    if constexpr (mqttReceiptsEnabled)
        if (queueFull) *queueFull = isQueueFull(reason);
    return reason != nullptr;
}

static bool submitSlip(const String &text, PrintSource source, int slot, bool *queueFull)
{
    if (text.isEmpty() || text.length() > maxSlipBytes || blocked(queueFull)) return false;
    auto job = std::make_shared<PrintJob>(PrintJob{getFormattedDateTime(), text, source, slot});
    if (job->text.length() != text.length())
    {
        LOG_ERROR("PRINTQ", "Out of memory copying a %u byte slip: not queued (largest block %u)",
                  text.length(), ESP.getMaxAllocHeap());
        return false;
    }
    std::lock_guard<std::mutex> guard(queueLock);
    if (blocked(queueFull)) return false;
    pairedJobs[(head + depth.load()) % pairedQueueDepth] = std::move(job);
    ++depth;
    xTaskNotifyGive(printerTask);
    return true;
}

bool enqueuePrint(const String &text, PrintSource source, int trackingSlot, bool *queueFull)
{
    if constexpr (mqttReceiptsEnabled)
        if (queueFull) *queueFull = false;
    if (paired) return submitSlip(text, source, trackingSlot, queueFull);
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

unsigned printQueueWaiting()
{
    if (!paired) return phase.load() == Phase::Pending ? 1u : 0u;
    std::lock_guard<std::mutex> guard(queueLock);
    return depth.load() - (inFlight ? 1u : 0u);
}

// Only the printer task reads or changes this interval. Delay starts
// after UART drain and precedes both fresh status checks.
static uint32_t spacingMs = 1000;

// The only friend with access to the powered UART. No retry or recovery slip.
class PrinterSession
{
public:
    static bool beginPaired() { return printerManager.beginPaired(); }

    static PaperState exchange(const Slip &job, const String &body, bool &attempted)
    {
        auto &p = printerManager;
        const bool watched = esp_task_wdt_add(NULL) == ESP_OK;
        PaperState result = PaperState::ERROR;
        bool awaitingReply = false;
        if (watched && !isSafeMode() && !printerLeftOff() && p.openExchange()) {
            auto fault = lastFault.load();
#ifndef RELEASE_BUILD
            if (!job && status4.exchange(false))
                result = p.readStatus4(fault);
            else
#endif
            {
                // Idle checks remain paper-only unless a fault needs rechecking.
                // A held job always passes a fresh preflight again before TX.
                if (job || fault != PrinterFault::None) {
                    const int error = p.readStatusByte(3);
#ifndef RELEASE_BUILD
                    lastReply.store(error);
#endif
                    fault = PrinterSafety::errorReply(error, fault);
                    // With USB power the unpowered printer can leave an invalid
                    // frame as well as no bytes. Never mask a latched device fault.
                    awaitingReply = fault == PrinterFault::StatusUnavailable;
                }
                if (fault == PrinterFault::None) {
                    const int paper = p.readStatusByte(4);
#ifndef RELEASE_BUILD
                    lastReply.store(paper);
#endif
                    result = PrinterSafety::paperReply(paper);
                    awaitingReply = result == PaperState::ERROR;
                }
            }
            lastFault.store(fault);
            if (result == PaperState::IN && job) {
                p.paper.store(uint32_t(result));
                activity.store(PrintActivity::Sending);
                attempted = true;
                const int lines = p.printWithHeader(job->timestamp, body);
                if (lines <= 0) result = PaperState::ERROR;
                // Only shorten a successful one-line message plus its timestamp.
                spacingMs = lines == 2 + PrinterSafety::feedLines ? 500 : 1000;
            }
        }
        if (!p.endExchange(result, attempted)) {
            result = PaperState::ERROR;
            awaitingReply = false;
        }
#ifndef RELEASE_BUILD
        if (status4.exchange(false)) Serial.printf("STATUS4 UART unavailable\n");
#endif
        const uint32_t now = millis();
        // Publish waiting before the paper error so neither LED flashes red for one frame.
        if (awaitingReply && !attempted && p.canCheckAgain()) activity.store(PrintActivity::WaitingForReply);
        else if (result == PaperState::ERROR) activity.store(PrintActivity::Failed);
        if (p.paperState() != result)
            p.paper.store((now & ~3u) | uint32_t(result));
        checkedAt.store(now);
        if (watched) esp_task_wdt_delete(NULL);
        if (result != PaperState::ERROR) activity.store(PrintActivity::Idle);
        return result;
    }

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

// Idle and paused queues probe without sending print data. Repeated bad
// replies back off. Only a fresh, valid reply can release a waiting slip.
static uint32_t paperCheckDelayMs = 0;
static uint32_t lastSend = 0;
static bool spacing = false;
static uint32_t pairedStep()
{
    Slip job;
    {
        std::lock_guard<std::mutex> guard(queueLock);
        if (phase.load() == Phase::Fault) return portMAX_DELAY;
        if (spacing) {
            uint32_t elapsed = millis() - lastSend;
            if (elapsed < spacingMs) return pdMS_TO_TICKS(spacingMs - elapsed);
            spacing = false;
        }
        if (!checking.load()) {
            if (depth.load() && !paused.load()) {
                job = pairedJobs[head];
                inFlight = true;
            } else {
                const uint32_t elapsed = millis() - checkedAt.load();
                if (elapsed < paperCheckDelayMs)
                    return pdMS_TO_TICKS(paperCheckDelayMs - elapsed);
                checking.store(true);
            }
        }
    }
    ConfigScope scope;
    bool attempted = false;
    // Normalize on the printer task, before arming the UART watchdog.
    // A malformed slip cannot disable the printer or discard other jobs.
    String body;
    if (job && !printerManager.prepareBody(job->text, body)) {
        finishTrackedPrint(job->trackingSlot, PrintHistory::Failed);
        std::lock_guard<std::mutex> guard(queueLock);
        pairedJobs[head].reset();
        head = (head + 1) % pairedQueueDepth;
        --depth;
        inFlight = false;
        return 0;
    }
    const bool previousCheckFailed = printerManager.paperState() == PaperState::ERROR;
    const PaperState result = PrinterSession::exchange(job, body, attempted);
    if (result == PaperState::ERROR && previousCheckFailed) {
        const uint32_t doubled = 2 * paperCheckDelayMs;
        paperCheckDelayMs = doubled < printerPaperCheckMaxBackoffMs
                         ? doubled : printerPaperCheckMaxBackoffMs;
    } else {
        paperCheckDelayMs = printerPaperCheckIntervalMs;
    }
    // Never replay a slip once transmission may have begun.
    const bool fatal = result == PaperState::ERROR &&
                       (attempted || !printerManager.canCheckAgain());
    {
        std::lock_guard<std::mutex> guard(queueLock);
        if (fatal) phase.store(Phase::Fault);
        paused.store(result != PaperState::IN);
        inFlight = false;
        checking.store(false);
        if (attempted) {
            lastSend = millis();
            spacing = true;
        }
        if (attempted || fatal) {
            do {
                if (!depth.load()) break;
                auto &front = pairedJobs[head];
                finishTrackedPrint(front->trackingSlot, result == PaperState::IN ?
                                   PrintHistory::Sent : PrintHistory::Failed);
                front.reset();
                head = (head + 1) % pairedQueueDepth;
                --depth;
            } while (fatal);
        }
    }
    return 0;
}

static void pairedTask(void *)
{
    if (!PrinterSession::beginPaired()) {
        phase.store(Phase::Fault);
        vTaskDelete(nullptr);
        return;
    }
    delay(printerPowerGuardMs);
    clearPrinterPowerMarkIfDue(printerManager.getPowerOnMs());
    phase.store(Phase::Available);
    for (;;) {
        const uint32_t wait = pairedStep();
        if (wait) ulTaskNotifyTake(pdTRUE, wait);
    }
}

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
    if ((!paired && !PrinterSafety::revA.verified()) || isSafeMode() || printerLeftOff())
    {
        LOG_WARNING("PRINTQ", "%s", printerBlockReason());
        return false;
    }
    if (printerTask != nullptr)
    {
        return true;
    }
    if (!paired && printQueue == nullptr)
    {
        LOG_ERROR("PRINTQ", "Printer task not started: print queue not created");
        return false;
    }
    // Core 1, with loop: printing must not wait behind TLS work on core 0
    if (xTaskCreatePinnedToCore(paired ? pairedTask : printerTaskMain, "printer", printerTaskStackBytes, nullptr,
                                printerTaskPriority, &printerTask, 1) != pdPASS)
    {
        LOG_ERROR("PRINTQ", "Failed to create the printer task (%u-byte stack)",
                  (unsigned)printerTaskStackBytes);
        printerTask = nullptr;
        return false;
    }
    if (!paired) phase.store(Phase::Available);
    return true;
}
