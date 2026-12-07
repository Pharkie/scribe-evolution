// SPDX-License-Identifier: CC-BY-NC-SA-4.0
//
// Restarts, reset reasons and safe mode.
//
// Every deliberate restart goes through scheduleRestart(): a short-lived task
// waits, switches both eFuse rails off (prepareForRestart) and restarts, so no
// web handler blocks in delay() and the printer is unpowered while the ROM
// banner goes out on its UART pins.
//
// A record in RTC memory (kept through every reset but a power cut) counts
// crashes that come less than bootLoopWindowMs after the boot before. At
// bootLoopResetLimit the device boots in safe mode, blinks the status LED
// magenta, and leaves it by a normal restart after safeModeExitMs.

#ifndef SYSTEM_HEALTH_H
#define SYSTEM_HEALTH_H

#include <Arduino.h>

/**
 * @brief Read the reset reason and the RTC record and count a crash loop.
 * Logs nothing and takes no lock: call it in the first lines of setup(),
 * before Serial.begin(), so isSafeMode() is known before anything else.
 */
void systemHealthBegin();

/**
 * @brief Log what systemHealthBegin() found and start the boot-window and
 * safe-mode timers. Call once in setup(), after LogManager::begin().
 */
void systemHealthReport();

/**
 * @brief Why this boot happened, e.g. "panic" or "software restart"
 */
const char *getResetReasonName();

/**
 * @brief The reason the previous boot gave when it restarted or gave up
 * (e.g. "wifi change", "worker:news"), or "" if it gave none
 */
const char *getRestartCulprit();

/**
 * @brief Keep a reason in RTC memory for the next boot to report
 */
void recordRestartCulprit(const char *culprit);

/**
 * @brief True when this boot follows bootLoopResetLimit quick crashes
 */
bool isSafeMode();

/**
 * @brief Restart after delayMs from a task of its own, with the eFuses off.
 * Returns at once; a second call while one is pending is ignored. If the task
 * cannot be created, the eFuses go off and the device restarts here.
 */
void scheduleRestart(uint32_t delayMs, const char *reason);

/**
 * @brief Drive the printer and LED strip eFuse enables LOW and wait
 * restartPrepareMs for the rails to fall. Called just before esp_restart().
 */
void prepareForRestart();

#endif // SYSTEM_HEALTH_H
