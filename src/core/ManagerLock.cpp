/**
 * @file ManagerLock.cpp
 * @brief Implementation of RAII lock guard for thread-safe managers
 * @author Adam Knowles
 * @date 2025
 * @copyright Copyright (c) 2025 Adam Knowles. All rights reserved.
 * @license Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International
 */

#include "ManagerLock.h"
#include "LogManager.h"

ManagerLock::ManagerLock(SemaphoreHandle_t m, const char* name, uint32_t timeoutMs)
    : mutex(m), locked(false), managerName(name)
{
    if (mutex != nullptr)
    {
        // Attempt to acquire mutex with specified timeout
        // portMAX_DELAY means "block forever": pass it through as ticks.
        // pdMS_TO_TICKS(portMAX_DELAY) would overflow to about 71 minutes.
        // Other values are converted in 64 bits so they cannot overflow.
        TickType_t ticks = (timeoutMs == portMAX_DELAY)
                               ? portMAX_DELAY
                               : (TickType_t)(((uint64_t)timeoutMs * configTICK_RATE_HZ) / 1000ULL);
        locked = (xSemaphoreTake(mutex, ticks) == pdTRUE);

        // NOTE: Logging removed here to avoid cross-manager mutex acquisition
        // which can cause delays on ESP32-C3 (especially during LED operations).
        // Timeout errors should be logged by the calling manager if needed.
    }
}

ManagerLock::~ManagerLock()
{
    // Release mutex if we successfully acquired it
    if (mutex != nullptr && locked)
    {
        xSemaphoreGive(mutex);
    }
}
