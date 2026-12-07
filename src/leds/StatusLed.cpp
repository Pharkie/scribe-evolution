// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "StatusLed.h"
#include "config/config.h"
#include "core/logging.h"
#include "LedOutput.h"

// Static member initialization
CRGB StatusLed::led[1];
CRGB StatusLed::currentColor = CRGB::Black;
uint16_t StatusLed::blinkInterval = 0;
unsigned long StatusLed::lastBlink = 0;
bool StatusLed::blinkState = false;
bool StatusLed::isBlinking = false;

// Heartbeat state tracking
bool StatusLed::isHeartbeat = false;
uint16_t StatusLed::heartbeatPeriod = 0;
uint16_t StatusLed::heartbeatDuration = 0;
unsigned long StatusLed::lastHeartbeat = 0;
bool StatusLed::heartbeatState = false;

// Thread safety
SemaphoreHandle_t StatusLed::mutex = nullptr;

void StatusLed::begin()
{
    // Create mutex for thread safety (critical for dual-core ESP32-S3)
    // Must be created in begin(), NOT in static initialization (initialization order issue)
    if (mutex == nullptr)
    {
        mutex = xSemaphoreCreateMutex();
        if (mutex == nullptr)
        {
            LOG_ERROR("STATUS_LED", "Failed to create mutex");
            return;
        }
    }

    // Creates the LED output lock and starts the status LED's RMT channel;
    // the status LED always shows at full brightness, whatever the strip's
    if (!ledOutputBeginStatus(led))
    {
        return;
    }

    // Initialize to off
    led[0] = CRGB::Black;
    ledShowAll();
}

void StatusLed::setSolid(CRGB color, const char* reason)
{
    // Thread-safe access (critical for dual-core ESP32-S3)
    if (mutex != nullptr && xSemaphoreTake(mutex, pdMS_TO_TICKS(100)) == pdTRUE)
    {
        // Skip if already in this exact state
        if (!isBlinking && !isHeartbeat && currentColor == color)
        {
            xSemaphoreGive(mutex);
            return;
        }

        // Set new state
        isBlinking = false;
        isHeartbeat = false;
        currentColor = color;
        led[0] = color;
        ledShowAll();

        xSemaphoreGive(mutex);
    }
}

void StatusLed::setBlink(CRGB color, uint16_t intervalMs, const char* reason)
{
    // Thread-safe access (critical for dual-core ESP32-S3)
    if (mutex != nullptr && xSemaphoreTake(mutex, pdMS_TO_TICKS(100)) == pdTRUE)
    {
        // Skip if already in this exact state, so the blink phase is kept
        if (isBlinking && !isHeartbeat && currentColor == color && blinkInterval == intervalMs)
        {
            xSemaphoreGive(mutex);
            return;
        }

        // Set new state
        currentColor = color;
        blinkInterval = intervalMs;
        isBlinking = true;
        isHeartbeat = false;
        // Don't update immediately - let update() handle timing

        xSemaphoreGive(mutex);
    }
}

void StatusLed::off(const char* reason)
{
    // Thread-safe access (critical for dual-core ESP32-S3)
    if (mutex != nullptr && xSemaphoreTake(mutex, pdMS_TO_TICKS(100)) == pdTRUE)
    {
        // Skip if already off
        if (!isBlinking && !isHeartbeat && currentColor == CRGB::Black)
        {
            xSemaphoreGive(mutex);
            return;
        }

        // Set new state
        isBlinking = false;
        isHeartbeat = false;
        currentColor = CRGB::Black;
        led[0] = CRGB::Black;
        ledShowAll();

        xSemaphoreGive(mutex);
    }
}

void StatusLed::setHeartbeat(CRGB color, uint16_t flashDurationMs, uint16_t periodMs, const char* reason)
{
    // Thread-safe access (critical for dual-core ESP32-S3)
    if (mutex != nullptr && xSemaphoreTake(mutex, pdMS_TO_TICKS(100)) == pdTRUE)
    {
        // Skip if already in this exact heartbeat state, so the phase is kept
        if (isHeartbeat && currentColor == color && heartbeatDuration == flashDurationMs && heartbeatPeriod == periodMs)
        {
            xSemaphoreGive(mutex);
            return;
        }

        // Set new heartbeat state
        isBlinking = false;
        isHeartbeat = true;
        currentColor = color;
        heartbeatDuration = flashDurationMs;
        heartbeatPeriod = periodMs;
        lastHeartbeat = millis();
        heartbeatState = false; // Start with LED off
        led[0] = CRGB::Black;
        ledShowAll();

        xSemaphoreGive(mutex);
    }
}

void StatusLed::update()
{
    // Thread-safe access (critical for dual-core ESP32-S3)
    if (mutex != nullptr && xSemaphoreTake(mutex, pdMS_TO_TICKS(10)) == pdTRUE)
    {
        unsigned long now = millis();

        // Handle blinking mode
        if (isBlinking)
        {
            if (now - lastBlink >= blinkInterval)
            {
                blinkState = !blinkState;
                led[0] = blinkState ? currentColor : CRGB::Black;
                ledShowAll();
                lastBlink = now;
            }
            xSemaphoreGive(mutex);
            return;
        }

        // Handle heartbeat mode
        if (isHeartbeat)
        {
            if (heartbeatState)
            {
                // LED is currently on - check if flash duration has elapsed
                if (now - lastHeartbeat >= heartbeatDuration)
                {
                    // Turn LED off
                    heartbeatState = false;
                    led[0] = CRGB::Black;
                    ledShowAll();
                }
            }
            else
            {
                // LED is currently off - check if period has elapsed
                if (now - lastHeartbeat >= heartbeatPeriod)
                {
                    // Start new flash
                    heartbeatState = true;
                    led[0] = currentColor;
                    ledShowAll();
                    lastHeartbeat = now;
                }
            }
        }

        xSemaphoreGive(mutex);
    }
}

