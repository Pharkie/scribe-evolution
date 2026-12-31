// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "print_history.h"
#include "worker.h"
#include <config/config.h>
#include <core/config_loader.h>
#include <core/logging.h>
#include <core/ManagerLock.h>
#include <core/system_health.h>
#include <core/mqtt_handler.h>
#include <core/network.h>
#include <core/printer_discovery.h>
#include <core/print_receipts.h>
#include <core/system_health.h>
#include <leds/LedEffects.h>
#include <utils/time_utils.h>
#include <WiFi.h>
#include <esp_timer.h>
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>
#include <freertos/semphr.h>
#include <freertos/task.h>
#include <atomic>

struct WorkJob
{
    WorkKind kind;
    ContentActionType action;
    String customData;
    Delivery delivery;
    PrintSource printSource; // PRINT
    uint32_t webJobId;       // WEB_RESULT
    String topic;            // MQTT_TOPIC
    String header;           // PUBLISH
    int trackingSlot = 0;
    uint8_t button = 0; // MQTT_TOPIC: which button asked, 0 for the web page and the API
};

// A web job slot. FREE, or a job from POST until webJobResultTtlMs after it ends.
enum class SlotState : uint8_t
{
    FREE,
    PENDING,
    RUNNING,
    DONE,
    FAILED
};

struct WebJobSlot
{
    uint32_t id;
    uint32_t owner; // Access key tag of who asked, 0 for none
    SlotState state;
    String header;
    String body;
    String error;
    unsigned long doneAt;
};

static QueueHandle_t workQueue = nullptr;
static TaskHandle_t workerTask = nullptr;
static esp_timer_handle_t supervisionTimer = nullptr;

// Web job slots, under jobsMutex. The mutex is held only to read or copy a
// slot, never across work. Lock order: after the settings writer mutex,
// before the print queue.
static SemaphoreHandle_t jobsMutex = nullptr;
static WebJobSlot slots[webJobSlots];
static uint32_t nextWebJobId = 1;
static const uint32_t jobsLockTimeoutMs = 100; // loop and async_tcp never wait longer

// Supervision: when the running job started (0 = idle) and what it is
static std::atomic<uint32_t> jobStartedMs{0};
static std::atomic<uint8_t> jobKind{0};
static std::atomic<uint8_t> jobAction{0};

// True while a STATUS job waits or runs: at most one at a time
static std::atomic<bool> statusJobQueued{false};
static std::atomic<bool> receiptsJobQueued{false}; // The same for RECEIPTS

// The content stock: one finished result for each online type.
// Owned by the worker task alone: only workerTaskMain and what it calls read
// or write these entries, so they need no lock. Other tasks see only
// stockPublishedAt, an atomic copy of each fetchedAt for /api/diagnostics.
struct StockEntry
{
    ContentActionType action;
    bool full;
    String header;
    String body;
    unsigned long fetchedAt; // when full
    unsigned long failedAt;  // last failed refill; 0 = none since the last success
};

static StockEntry stock[contentStockTypes] = {
    {ContentActionType::JOKE, false, String(), String(), 0, 0},
    {ContentActionType::QUOTE, false, String(), String(), 0, 0},
    {ContentActionType::QUIZ, false, String(), String(), 0, 0},
    {ContentActionType::NEWS, false, String(), String(), 0, 0},
};
static std::atomic<uint32_t> stockPublishedAt[contentStockTypes]; // 0 = empty, else fetchedAt | 1

static bool isTerminal(SlotState s) { return s == SlotState::DONE || s == SlotState::FAILED; }

// A finished slot past its time is as good as free. Call under jobsMutex.
static bool isExpired(const WebJobSlot &slot, unsigned long now)
{
    return isTerminal(slot.state) && (now - slot.doneAt) >= webJobResultTtlMs;
}

static void freeSlot(WebJobSlot &slot)
{
    slot.id = 0;
    slot.state = SlotState::FREE;
    slot.header = String();
    slot.body = String();
    slot.error = String();
    slot.doneAt = 0;
}

// The slot holding id, or nullptr. Call under jobsMutex.
static WebJobSlot *findSlot(uint32_t id)
{
    for (WebJobSlot &slot : slots)
    {
        if (slot.state != SlotState::FREE && slot.id == id)
        {
            return &slot;
        }
    }
    return nullptr;
}

static String kindName(WorkKind kind, ContentActionType action)
{
    switch (kind)
    {
    case WorkKind::PUBLISH:
        return "publish";
    case WorkKind::STATUS:
        return "status";
    case WorkKind::LED_POWER_CYCLE:
        return "led-power-cycle";
    case WorkKind::CONTENT:
        break;
    }
    String name = actionTypeToString(action);
    name.toLowerCase();
    name.replace(' ', '-');
    return name;
}

// The result of one job, before delivery
struct JobResult
{
    bool success;
    String header;
    String body;
    String error;
    long stockAgeMs; // -1 = fetched for this job, else served from stock fetched this long ago
};

static StockEntry *findStock(ContentActionType action)
{
    for (StockEntry &entry : stock)
    {
        if (entry.action == action)
        {
            return &entry;
        }
    }
    return nullptr;
}

static void emptyStock(StockEntry &entry)
{
    entry.full = false;
    entry.header = String();
    entry.body = String();
    stockPublishedAt[&entry - stock].store(0);
}

// Stocked news older than newsStockMaxAgeMs is no longer news
static bool isStale(const StockEntry &entry, unsigned long now)
{
    return entry.action == ContentActionType::NEWS && (now - entry.fetchedAt) >= newsStockMaxAgeMs;
}

static JobResult runJob(WorkJob &job)
{
    if (job.kind == WorkKind::PUBLISH)
    {
        return {true, std::move(job.header), std::move(job.customData), String(), -1};
    }
    if (job.kind == WorkKind::STATUS)
    {
        return {true, String(), String(), String(), -1};
    }
    if (job.kind == WorkKind::LED_POWER_CYCLE)
    {
        // Logs why on failure; the strip is not started in safe mode
        if (!ledEffects().powerCycle())
        {
            return {false, String(), String(), "LED strip power-cycle failed", -1};
        }
        return {true, String(), String(), String(), -1};
    }

    // A stocked result is delivered at once, with no fetch
    StockEntry *entry = findStock(job.action);
    if (entry != nullptr && entry->full)
    {
        unsigned long now = millis();
        if (isStale(*entry, now))
        {
            emptyStock(*entry); // Fetched fresh below; the next idle refill restocks it
        }
        else
        {
            JobResult taken{true, std::move(entry->header), std::move(entry->body), String(),
                            (long)(now - entry->fetchedAt)};
            emptyStock(*entry);
            return taken;
        }
    }

    ContentActionResult result = executeContentAction(job.action, job.customData);
    if (!result.success)
    {
        return {false, String(), String(), result.errorMessage, -1};
    }
    return {true, std::move(result.header), std::move(result.body), String(), -1};
}

// Where the result goes
static void deliver(const WorkJob &job, JobResult &result)
{
    switch (job.delivery)
    {
    case Delivery::PRINT:
    {
        if (!result.success)
        {
            LOG_ERROR("WORKER", "%s for %s not printed: %s", kindName(job.kind, job.action).c_str(),
                      printSourceName(job.printSource), result.error.c_str());
            return;
        }
        // Moved, not copied: a copy that found no memory would be empty
        ContentActionResult content;
        content.success = true;
        content.header = std::move(result.header);
        content.body = std::move(result.body);
        // A slip not queued is already logged, with why
        queueContentForPrinting(content, job.printSource);
        return;
    }
    case Delivery::WEB_RESULT:
    {
        ManagerLock lock(jobsMutex, "JOBS", jobsLockTimeoutMs);
        if (!lock.isLocked())
        {
            // Never seen in practice: the page's poll then ends in 404 after the TTL
            LOG_ERROR("WORKER", "web job %u: result lost, jobs lock busy", (unsigned)job.webJobId);
            return;
        }
        WebJobSlot *slot = findSlot(job.webJobId);
        if (slot == nullptr)
        {
            return; // Evicted while it ran: nobody is polling for it
        }
        slot->state = result.success ? SlotState::DONE : SlotState::FAILED;
        slot->header = std::move(result.header);
        slot->body = std::move(result.body);
        slot->error = std::move(result.error);
        slot->doneAt = millis();
        return;
    }
    case Delivery::MQTT_TOPIC:
    {
        if (!result.success)
        {
            finishTrackedPrint(job.trackingSlot, PrintHistory::Failed);
            LOG_ERROR("WORKER", "%s for %s not sent: %s", kindName(job.kind, job.action).c_str(),
                      job.topic.c_str(), result.error.c_str());
            if constexpr (mqttReceiptsEnabled)
            {
                // The page saw its own failure; a button's has no other sign
                if (job.button)
                    PrintReceipts::notGenerated(job.topic, actionTypeToString(job.action), job.button);
            }
            return;
        }
        // The worker is the only task that publishes; publishMessage logs why it fails
        bool published;
        if constexpr (mqttReceiptsEnabled)
        {
            published = PrintReceipts::send(job.topic, result.header, result.body, job.trackingSlot, job.button);
        }
        else
        {
            published = publishMQTTMessage(job.topic, result.header, result.body);
        }
        finishTrackedPrint(job.trackingSlot, published ? PrintHistory::Published : PrintHistory::Failed);
        if (published)
        {
            LOG_NOTICE("WORKER", "%s sent over MQTT to %s", kindName(job.kind, job.action).c_str(),
                       job.topic.c_str());
        }
        else
        {
            LOG_ERROR("WORKER", "%s not sent over MQTT to %s", kindName(job.kind, job.action).c_str(),
                      job.topic.c_str());
        }
        return;
    }
    case Delivery::STATUS:
        // Cleared first: a heartbeat during the publish queues the next one
        statusJobQueued.store(false);
        publishPrinterStatus();
        return;
    case Delivery::RECEIPTS:
        if constexpr (mqttReceiptsEnabled)
        {
            receiptsJobQueued.store(false);
            PrintReceipts::publishDue();
        }
        return;
    case Delivery::NONE:
        if (!result.success)
        {
            LOG_ERROR("WORKER", "%s failed: %s", kindName(job.kind, job.action).c_str(), result.error.c_str());
        }
        return;
    }
}

static void markRunning(uint32_t webJobId)
{
    ManagerLock lock(jobsMutex, "JOBS", jobsLockTimeoutMs);
    if (!lock.isLocked())
    {
        return; // Still reported as pending, which is what running looks like
    }
    WebJobSlot *slot = findSlot(webJobId);
    if (slot != nullptr && slot->state == SlotState::PENDING)
    {
        slot->state = SlotState::RUNNING;
    }
}

static void superviseStart(WorkKind kind, ContentActionType action)
{
    jobKind.store((uint8_t)kind);
    jobAction.store((uint8_t)action);
    jobStartedMs.store(millis() | 1); // never 0, which means idle
}

static void runAndDeliver(WorkJob *job)
{
    {
        // One settings snapshot for the whole job
        ConfigScope configScope;
        superviseStart(job->kind, job->action);

        if (job->delivery == Delivery::WEB_RESULT)
        {
            markRunning(job->webJobId);
        }

        unsigned long start = millis();
        JobResult result = runJob(*job);
        char from[40] = "";
        if (result.stockAgeMs >= 0)
        {
            snprintf(from, sizeof(from), " from stock (fetched %ld s ago)", result.stockAgeMs / 1000);
        }
        LOG_NOTICE("WORKER", "%s %s%s in %lu ms, %u-char body, heap %uK free, %uK largest",
                   kindName(job->kind, job->action).c_str(), result.success ? "done" : "failed", from,
                   millis() - start, result.body.length(), (unsigned)(ESP.getFreeHeap() / 1024),
                   (unsigned)(heap_caps_get_largest_free_block(MALLOC_CAP_8BIT) / 1024));
        deliver(*job, result);

        jobStartedMs.store(0);
    }
    delete job;
}

// The stock entry the idle worker should fetch next, or nullptr: none is
// empty or stale, or a refill cannot work now (no WiFi, no clock for TLS,
// safe mode), or each empty one failed less than contentStockRetryMs ago
static StockEntry *nextRefill()
{
    if (isSafeMode() || isAPMode() || WiFi.status() != WL_CONNECTED || !isTimeSynced())
    {
        return nullptr;
    }
    unsigned long now = millis();
    for (StockEntry &entry : stock)
    {
        if (entry.full && !isStale(entry, now))
        {
            continue;
        }
        if (entry.failedAt != 0 && (now - entry.failedAt) < contentStockRetryMs)
        {
            continue;
        }
        return &entry;
    }
    return nullptr;
}

// Fetch one type into the stock, through the same path and bounds as a job
static void refill(StockEntry &entry)
{
    ConfigScope configScope;
    emptyStock(entry); // Stale news goes before its replacement is fetched
    superviseStart(WorkKind::CONTENT, entry.action);
    String name = kindName(WorkKind::CONTENT, entry.action);

    unsigned long start = millis();
    ContentActionResult result = executeContentAction(entry.action);
    unsigned long now = millis();
    if (result.success)
    {
        entry.full = true;
        entry.header = std::move(result.header);
        entry.body = std::move(result.body);
        entry.fetchedAt = now;
        entry.failedAt = 0;
        stockPublishedAt[&entry - stock].store(now | 1);
        LOG_NOTICE("WORKER", "stocked %s in %lu ms, %u-char body, heap %uK free, %uK largest", name.c_str(),
                   now - start, entry.body.length(), (unsigned)(ESP.getFreeHeap() / 1024),
                   (unsigned)(heap_caps_get_largest_free_block(MALLOC_CAP_8BIT) / 1024));
    }
    else
    {
        entry.failedAt = now | 1;
        LOG_WARNING("WORKER", "stocking %s failed in %lu ms: %s; next try in %lu s", name.c_str(), now - start,
                    result.errorMessage.c_str(), contentStockRetryMs / 1000);
    }
    jobStartedMs.store(0);
}

// Never on the watchdog: supervision covers it instead (a TLS handshake can
// block longer than the 8 s TWDT).
// Three states: a job from the queue (always first); a refill, only when the
// queue was empty, one type at a time with the queue checked again before the
// next, so a job waits behind at most one refill; idle, waiting on the queue
// for up to workerIdleCheckMs before looking for a refill again.
static void workerTaskMain(void *)
{
    for (;;)
    {
        StockEntry *due = nextRefill();
        TickType_t wait = due != nullptr ? 0 : pdMS_TO_TICKS(workerIdleCheckMs);
        WorkJob *job = nullptr;
        if (xQueueReceive(workQueue, &job, wait) == pdTRUE)
        {
            if (job != nullptr)
            {
                runAndDeliver(job);
            }
            continue;
        }
        if (due != nullptr)
        {
            refill(*due);
        }
    }
}

// esp_timer task: a job older than workerJobHardLimitMs is a hang
static void supervisionCheck(void *)
{
    uint32_t started = jobStartedMs.load();
    if (started == 0)
    {
        return;
    }
    uint32_t age = (uint32_t)millis() - started;
    if (age < workerJobHardLimitMs)
    {
        return;
    }
    static bool fired = false;
    if (fired)
    {
        return;
    }
    fired = true;
    char culprit[32];
    snprintf(culprit, sizeof(culprit), "worker:%s",
             kindName((WorkKind)jobKind.load(), (ContentActionType)jobAction.load()).c_str());
    LOG_ERROR("WORKER", "%s job running %u ms, limit %lu ms: restarting", culprit, (unsigned)age,
              workerJobHardLimitMs);
    scheduleRestart(0, culprit);
}

bool workerBegin()
{
    if (workerTask != nullptr)
    {
        return true;
    }
    jobsMutex = xSemaphoreCreateMutex();
    workQueue = xQueueCreate(workQueueDepth, sizeof(WorkJob *));
    if (jobsMutex == nullptr || workQueue == nullptr)
    {
        LOG_ERROR("WORKER", "Failed to create the work queue (%d jobs) or the jobs lock", workQueueDepth);
        return false;
    }
    for (WebJobSlot &slot : slots)
    {
        freeSlot(slot);
    }

    if (xTaskCreatePinnedToCore(workerTaskMain, "worker", workerStackBytes, nullptr, workerPriority,
                                &workerTask, workerCore) != pdPASS)
    {
        LOG_ERROR("WORKER", "Failed to create the worker task (%u-byte stack)", (unsigned)workerStackBytes);
        workerTask = nullptr;
        return false;
    }

    esp_timer_create_args_t timerArgs = {};
    timerArgs.callback = supervisionCheck;
    timerArgs.name = "worker_watch";
    if (esp_timer_create(&timerArgs, &supervisionTimer) != ESP_OK ||
        esp_timer_start_periodic(supervisionTimer, (uint64_t)workerCheckIntervalMs * 1000ULL) != ESP_OK)
    {
        LOG_ERROR("WORKER", "Failed to start the worker supervision timer");
        return false;
    }
    return true;
}

TaskHandle_t workerTaskHandle()
{
    return workerTask;
}

// False, with the job deleted, if a text it was given could not be copied
static bool copiedInto(WorkJob *job, const String &topic, const String &header, const String &customData)
{
    if (job->topic.length() == topic.length() && job->header.length() == header.length() &&
        job->customData.length() == customData.length())
    {
        return true;
    }
    LOG_ERROR("WORKER", "job refused: out of memory copying a %u byte slip (largest block %u)",
              header.length() + customData.length(), ESP.getMaxAllocHeap());
    delete job;
    return false;
}

static bool enqueueWork(WorkJob *job)
{
    if (workQueue == nullptr)
    {
        LOG_ERROR("WORKER", "%s refused: worker not started", kindName(job->kind, job->action).c_str());
        delete job;
        return false;
    }
    if (xQueueSend(workQueue, &job, 0) != pdTRUE)
    {
        LOG_WARNING("WORKER", "%s refused: work queue full (%d jobs waiting)",
                    kindName(job->kind, job->action).c_str(), workQueueDepth);
        delete job;
        return false;
    }
    return true;
}

bool submitPrintJob(ContentActionType action, PrintSource source, const String &customData)
{
    if (printerBlockReason())
    {
        // Nothing is generated for a printer that is off
        LOG_ERROR("WORKER", "%s job dropped: printer safety gate closed", printSourceName(source));
        return false;
    }
    WorkJob *job = new WorkJob{WorkKind::CONTENT, action, customData, Delivery::PRINT, source, 0, String(), String()};
    return enqueueWork(job);
}

bool submitMqttJob(ContentActionType action, const String &topic, uint8_t button)
{
    WorkJob *job = new WorkJob{WorkKind::CONTENT, action, String(), Delivery::MQTT_TOPIC, PrintSource::BUTTON, 0,
                               topic, String()};
    if (job) job->button = button;
    return copiedInto(job, topic, String(), String()) && enqueueWork(job);
}

bool submitPublishJob(const String &topic, const String &header, const String &body, int trackingSlot)
{
    WorkJob *job = new WorkJob{WorkKind::PUBLISH, ContentActionType::USER_MESSAGE, body, Delivery::MQTT_TOPIC,
                               PrintSource::WEB, 0, topic, header, trackingSlot};
    return copiedInto(job, topic, header, body) && enqueueWork(job);
}

bool submitStatusJob()
{
    if (statusJobQueued.exchange(true))
    {
        return true; // One already waits; it will publish the current status
    }
    WorkJob *job = new WorkJob{WorkKind::STATUS, ContentActionType::UNKNOWN, String(), Delivery::STATUS,
                               PrintSource::WEB, 0, String(), String()};
    if (!enqueueWork(job))
    {
        statusJobQueued.store(false);
        return false;
    }
    return true;
}

bool submitReceiptsJob()
{
    if (receiptsJobQueued.exchange(true))
    {
        return true;
    }
    WorkJob *job = new WorkJob{WorkKind::STATUS, ContentActionType::UNKNOWN, String(), Delivery::RECEIPTS,
                               PrintSource::MQTT, 0, String(), String()};
    if (!enqueueWork(job))
    {
        receiptsJobQueued.store(false);
        return false;
    }
    return true;
}

bool submitLedPowerCycleJob()
{
    WorkJob *job = new WorkJob{WorkKind::LED_POWER_CYCLE, ContentActionType::UNKNOWN, String(), Delivery::NONE,
                               PrintSource::WEB, 0, String(), String()};
    return enqueueWork(job);
}

uint32_t submitWebJob(ContentActionType action, const String &customData, uint32_t owner)
{
    if (jobsMutex == nullptr)
    {
        LOG_ERROR("WORKER", "web job refused: worker not started");
        return 0;
    }

    uint32_t id = 0;
    {
        ManagerLock lock(jobsMutex, "JOBS", jobsLockTimeoutMs);
        if (!lock.isLocked())
        {
            return 0;
        }
        unsigned long now = millis();

        // A free or expired slot; else evict the oldest finished one. Never a
        // pending or running one.
        WebJobSlot *chosen = nullptr;
        for (WebJobSlot &slot : slots)
        {
            if (slot.state == SlotState::FREE || isExpired(slot, now))
            {
                chosen = &slot;
                break;
            }
            if (isTerminal(slot.state) && (chosen == nullptr || slot.doneAt < chosen->doneAt))
            {
                chosen = &slot;
            }
        }
        if (chosen == nullptr)
        {
            LOG_WARNING("WORKER", "web job refused: all %d slots pending or running", webJobSlots);
            return 0;
        }
        freeSlot(*chosen);
        id = nextWebJobId++;
        if (nextWebJobId == 0)
        {
            nextWebJobId = 1; // 0 means refused
        }
        chosen->id = id;
        chosen->owner = owner;
        chosen->state = SlotState::PENDING;
    }

    WorkJob *job = new WorkJob{WorkKind::CONTENT, action, customData, Delivery::WEB_RESULT, PrintSource::WEB, id, String(), String()};
    if (!copiedInto(job, String(), String(), customData) || !enqueueWork(job))
    {
        // Give the slot back
        ManagerLock lock(jobsMutex, "JOBS", jobsLockTimeoutMs);
        if (lock.isLocked())
        {
            WebJobSlot *slot = findSlot(id);
            if (slot != nullptr)
            {
                freeSlot(*slot);
            }
        }
        return 0;
    }
    return id;
}

bool getWebJob(uint32_t id, uint32_t reader, WebJobView &out)
{
    if (jobsMutex == nullptr || id == 0)
    {
        return false;
    }
    ManagerLock lock(jobsMutex, "JOBS", jobsLockTimeoutMs);
    if (!lock.isLocked())
    {
        // The worker is writing a result: report pending, the page asks again
        out.state = WebJobState::PENDING;
        return true;
    }
    WebJobSlot *slot = findSlot(id);
    if (slot == nullptr || (reader != 0 && slot->owner != reader))
    {
        return false;
    }
    if (isExpired(*slot, millis()))
    {
        freeSlot(*slot);
        return false;
    }
    switch (slot->state)
    {
    case SlotState::DONE:
        out.state = WebJobState::DONE;
        out.header = slot->header;
        out.body = slot->body;
        if (out.header.length() != slot->header.length() || out.body.length() != slot->body.length())
        {
            out.state = WebJobState::OUT_OF_MEMORY;
        }
        break;
    case SlotState::FAILED:
        out.state = WebJobState::FAILED;
        out.error = slot->error;
        if (out.error.length() != slot->error.length())
        {
            out.state = WebJobState::OUT_OF_MEMORY;
        }
        break;
    default:
        out.state = WebJobState::PENDING;
        break;
    }
    return true;
}

bool contentStockAge(int i, ContentActionType &action, uint32_t &ageMs)
{
    action = stock[i].action; // Fixed at build time: safe to read from any task
    uint32_t at = stockPublishedAt[i].load();
    if (at == 0)
    {
        return false;
    }
    int32_t age = (int32_t)((uint32_t)millis() - at); // at is fetchedAt | 1: can be 1 ms ahead
    ageMs = age < 0 ? 0 : (uint32_t)age;
    return true;
}
