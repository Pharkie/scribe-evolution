// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "system_health.h"
#include "logging.h"
#include <config/config.h>
#include <esp_attr.h>
#include <esp_system.h>
#include <esp_timer.h>
#include <atomic>
#include <Preferences.h>

// Kept in RTC memory through every reset but a power cut. Garbage after
// power-on, so it is trusted only when the magic and checksum agree.
struct HealthRecord
{
    uint32_t magic;
    uint32_t quickCrashes;    // Crashes in a row, each under bootLoopWindowMs after its boot
    uint32_t survivedWindow;  // 1 once this boot has run bootLoopWindowMs
    char culprit[32];         // Why the last boot restarted, if it said
    uint32_t checksum;
};

static const uint32_t healthRecordMagic = 0x5C1BE001;
static const char *const restartTaskName = "restart";
static const UBaseType_t restartTaskPriority = 5;

RTC_NOINIT_ATTR static HealthRecord rtcHealth;
static portMUX_TYPE rtcHealthMux = portMUX_INITIALIZER_UNLOCKED;

static esp_reset_reason_t bootResetReason = ESP_RST_UNKNOWN;
static char bootCulprit[sizeof(rtcHealth.culprit)] = "";
static bool safeMode = false;

static std::atomic<bool> restartPending{false};
static char restartReason[sizeof(rtcHealth.culprit)] = "";
static uint32_t restartDelayMs = 0;

static uint32_t recordChecksum(const HealthRecord &record)
{
    const uint8_t *bytes = reinterpret_cast<const uint8_t *>(&record);
    uint32_t sum = 0x811C9DC5; // FNV-1a over everything before the checksum
    for (size_t i = 0; i < offsetof(HealthRecord, checksum); i++)
    {
        sum = (sum ^ bytes[i]) * 16777619u;
    }
    return sum;
}

// Caller holds rtcHealthMux
static void sealRecord()
{
    rtcHealth.checksum = recordChecksum(rtcHealth);
}

// Resets that mean something went wrong. Power-on, software restarts, deep
// sleep and the reset pin (flashing) are not counted.
static bool isCrashReset(esp_reset_reason_t reason)
{
    switch (reason)
    {
    case ESP_RST_PANIC:
    case ESP_RST_INT_WDT:
    case ESP_RST_TASK_WDT:
    case ESP_RST_WDT:
    case ESP_RST_BROWNOUT:
        return true;
    default:
        return false;
    }
}

const char *getResetReasonName()
{
    switch (esp_reset_reason())
    {
    case ESP_RST_POWERON:
        return "power-on";
    case ESP_RST_EXT:
        return "external pin";
    case ESP_RST_SW:
        return "software restart";
    case ESP_RST_PANIC:
        return "panic";
    case ESP_RST_INT_WDT:
        return "interrupt watchdog";
    case ESP_RST_TASK_WDT:
        return "task watchdog";
    case ESP_RST_WDT:
        return "other watchdog";
    case ESP_RST_DEEPSLEEP:
        return "deep sleep";
    case ESP_RST_BROWNOUT:
        return "brownout";
    case ESP_RST_SDIO:
        return "SDIO";
    default:
        return "unknown";
    }
}

const char *getRestartCulprit()
{
    return bootCulprit;
}

bool isSafeMode()
{
    return safeMode;
}

void recordRestartCulprit(const char *culprit)
{
    portENTER_CRITICAL(&rtcHealthMux);
    strlcpy(rtcHealth.culprit, culprit, sizeof(rtcHealth.culprit));
    sealRecord();
    portEXIT_CRITICAL(&rtcHealthMux);
}

// esp_timer callbacks: no logging here (small stack, and a log line allocates)
static void onBootWindowPassed(void *)
{
    portENTER_CRITICAL(&rtcHealthMux);
    rtcHealth.survivedWindow = 1;
    sealRecord();
    portEXIT_CRITICAL(&rtcHealthMux);
}

static void onSafeModeExit(void *)
{
    scheduleRestart(0, "safe mode: 10 clean minutes");
}

static void startOneShotTimer(esp_timer_cb_t callback, const char *name, uint64_t afterMs)
{
    esp_timer_create_args_t args = {};
    args.callback = callback;
    args.name = name;
    esp_timer_handle_t timer = nullptr;
    if (esp_timer_create(&args, &timer) != ESP_OK || esp_timer_start_once(timer, afterMs * 1000ULL) != ESP_OK)
    {
        LOG_ERROR("HEALTH", "Could not start the %s timer", name);
    }
}

static uint32_t bootQuickCrashes = 0;

// The printer power guard: one NVS flag, kept through a power-on reset
// (which clears the RTC record above)
static const char *const guardNamespace = "scribe-health";
static const char *const guardKey = "pwrOn";
static std::atomic<bool> printerMarkPending{false}; // The flag is set in NVS and not yet cleared
static bool leftOff = false;
static bool staleMarkCleared = false; // Flag found set after another kind of reset
static bool guardNvsFailed = false;

static bool writeGuardFlag(bool value)
{
    Preferences prefs;
    if (!prefs.begin(guardNamespace, false))
    {
        return false;
    }
    size_t written = prefs.putUChar(guardKey, value ? 1 : 0); // Commits
    prefs.end();
    return written == sizeof(uint8_t);
}

bool printerLeftOff()
{
    return leftOff;
}

bool markPrinterPowerOn()
{
    if (!writeGuardFlag(true))
    {
        LOG_ERROR("HEALTH", "Printer power mark not written to NVS: printer left off");
        return false;
    }
    printerMarkPending.store(true, std::memory_order_release);
    return true;
}

unsigned long clearPrinterPowerMarkIfDue(unsigned long powerOnMs)
{
    if (!printerMarkPending.load(std::memory_order_acquire))
    {
        return 0;
    }
    unsigned long onFor = millis() - powerOnMs;
    if (onFor < printerPowerGuardMs)
    {
        return printerPowerGuardMs - onFor;
    }
    if (!writeGuardFlag(false))
    {
        LOG_ERROR("HEALTH", "Printer power mark not cleared in NVS: the next restart will leave the printer off");
    }
    printerMarkPending.store(false, std::memory_order_release);
    return 0;
}

void systemHealthBegin()
{
    // Logs nothing: this runs in the first lines of setup(), before the log
    // queue exists. systemHealthReport() says what was found.
    bootResetReason = esp_reset_reason();

    portENTER_CRITICAL(&rtcHealthMux);
    bool recordValid = bootResetReason != ESP_RST_POWERON && rtcHealth.magic == healthRecordMagic &&
                       rtcHealth.checksum == recordChecksum(rtcHealth);
    if (!recordValid)
    {
        memset(&rtcHealth, 0, sizeof(rtcHealth));
        rtcHealth.magic = healthRecordMagic;
    }
    rtcHealth.culprit[sizeof(rtcHealth.culprit) - 1] = '\0';
    strlcpy(bootCulprit, rtcHealth.culprit, sizeof(bootCulprit));
    rtcHealth.culprit[0] = '\0';

    if (isCrashReset(bootResetReason) && !rtcHealth.survivedWindow)
    {
        rtcHealth.quickCrashes++;
    }
    else
    {
        rtcHealth.quickCrashes = 0;
    }
    rtcHealth.survivedWindow = 0;
    bootQuickCrashes = rtcHealth.quickCrashes;
    sealRecord();
    portEXIT_CRITICAL(&rtcHealthMux);

    safeMode = bootQuickCrashes >= (uint32_t)bootLoopResetLimit;

    // Did the last boot restart within printerPowerGuardMs of switching the printer on?
    Preferences prefs;
    if (!prefs.begin(guardNamespace, false))
    {
        guardNvsFailed = true;
        return;
    }
    if (prefs.getUChar(guardKey, 0) != 0)
    {
        leftOff = bootResetReason == ESP_RST_POWERON || bootResetReason == ESP_RST_BROWNOUT;
        staleMarkCleared = !leftOff;
        prefs.putUChar(guardKey, 0); // Clear at once: the next restart tries the printer again
    }
    prefs.end();
}

void systemHealthReport()
{
    if (bootCulprit[0] != '\0')
    {
        LOG_WARNING("HEALTH", "Previous boot restarted for: %s", bootCulprit);
    }
    if (bootQuickCrashes > 0)
    {
        LOG_WARNING("HEALTH", "%s, crash %u of %d in a row within %lu s of boot", getResetReasonName(),
                    (unsigned)bootQuickCrashes, bootLoopResetLimit, bootLoopWindowMs / 1000);
    }
    if (guardNvsFailed)
    {
        LOG_ERROR("HEALTH", "Printer power guard: NVS namespace %s not opened, no restart check made", guardNamespace);
    }
    if (leftOff)
    {
        LOG_ERROR("PRINTER", "left off: the board restarted within %lu ms of switching it on (reset: %s); "
                  "check its wiring, then restart",
                  printerPowerGuardMs, getResetReasonName());
    }
    if (staleMarkCleared)
    {
        LOG_NOTICE("PRINTER", "Power mark found set after a %s: cleared, printer starts normally",
                   getResetReasonName());
    }
    if (safeMode)
    {
        LOG_ERROR("HEALTH", "Safe mode: leaving it with a restart in %lu min", safeModeExitMs / 60000);
        startOneShotTimer(onSafeModeExit, "safe_mode_exit", safeModeExitMs);
    }

    startOneShotTimer(onBootWindowPassed, "boot_window", bootLoopWindowMs);
}

void prepareForRestart()
{
    // Board constants, not src/leds: this must work whatever state the LED code is in
    pinMode(BOARD_EFUSE_PRINTER_PIN, OUTPUT);
    digitalWrite(BOARD_EFUSE_PRINTER_PIN, LOW);
    pinMode(BOARD_EFUSE_LED_PIN, OUTPUT);
    digitalWrite(BOARD_EFUSE_LED_PIN, LOW);
    vTaskDelay(pdMS_TO_TICKS(restartPrepareMs));
}

static void restartTask(void *)
{
    LOG_WARNING("HEALTH", "Restarting in %u ms: %s", (unsigned)restartDelayMs, restartReason);
    vTaskDelay(pdMS_TO_TICKS(restartDelayMs));
    prepareForRestart();
    esp_restart();
}

void scheduleRestart(uint32_t delayMs, const char *reason)
{
    if (restartPending.exchange(true))
    {
        return; // One is already on its way
    }
    strlcpy(restartReason, reason, sizeof(restartReason));
    restartDelayMs = delayMs;
    recordRestartCulprit(reason);

    if (xTaskCreate(restartTask, restartTaskName, restartTaskStackBytes, nullptr, restartTaskPriority, nullptr) !=
        pdPASS)
    {
        // No memory for the task: restart from here, rails off first
        prepareForRestart();
        esp_restart();
    }
}
