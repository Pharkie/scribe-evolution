// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "retry_utils.h"
#include <core/logging.h>
#include <config/system_constants.h>
#include <esp_task_wdt.h>
#include <Arduino.h>

bool retryWithBackoff(std::function<bool()> operation, int maxAttemptsParam, int baseDelayMsParam,
                      uint32_t deadlineMs, uint32_t attemptBoundMs)
{
    // Use system constants if not specified (-1 sentinel value)
    int effectiveMaxAttempts = (maxAttemptsParam == -1) ? ::maxRetries : maxAttemptsParam;
    int effectiveBaseDelayMs = (baseDelayMsParam == -1) ? ::baseDelayMs : baseDelayMsParam;

    // loop and async_tcp are on the watchdog; the worker is not
    bool onWatchdog = esp_task_wdt_status(nullptr) == ESP_OK;

    unsigned long start = millis();
    int delayMs = effectiveBaseDelayMs;
    for (int attempt = 0; attempt < effectiveMaxAttempts; attempt++)
    {
        if (attempt > 0)
        {
            uint32_t elapsed = millis() - start;
            if (deadlineMs > 0 && elapsed + (uint32_t)delayMs + attemptBoundMs > deadlineMs)
            {
                LOG_WARNING("RETRY", "Stopped after %d attempts in %u ms: another could end past the %u ms deadline",
                            attempt, (unsigned)elapsed, (unsigned)deadlineMs);
                return false;
            }
            if (onWatchdog)
            {
                esp_task_wdt_reset();
            }
            delay(delayMs);
            delayMs *= 2; // Exponential backoff
        }

        if (operation())
        {
            if (attempt > 0)
            {
                LOG_NOTICE("RETRY", "Operation succeeded after %d retries", attempt);
            }
            return true;
        }
    }

    LOG_WARNING("RETRY", "Operation failed after %d attempts in %lu ms", effectiveMaxAttempts, millis() - start);
    return false;
}