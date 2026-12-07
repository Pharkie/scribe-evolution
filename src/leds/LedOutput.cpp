// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "LedOutput.h"

#include <config/config.h>
#include <core/logging.h>
#include <core/ManagerLock.h>
#include <esp_task_wdt.h>

static SemaphoreHandle_t outputMutex = nullptr;
static CLEDController *statusController = nullptr;
static CLEDController *stripController = nullptr;

// Written by LedEffects, read once per frame here; a byte store is atomic
static volatile uint8_t stripBrightness = 0;

bool ledOutputBeginStatus(CRGB *led)
{
    if (outputMutex != nullptr)
    {
        LOG_ERROR("LEDS", "status LED registered twice (a code bug)");
        return false;
    }

    outputMutex = xSemaphoreCreateMutex();
    if (outputMutex == nullptr)
    {
        LOG_ERROR("LEDS", "LED output lock not created: no LED output");
        return false;
    }

    ManagerLock lock(outputMutex, "LEDS", ledOutputLockTimeoutMs);
    statusController = &FastLED.addLeds<WS2812B, BOARD_STATUS_LED_PIN, GRB>(led, 1);
    // FastLED.show() turns dithering off below 100 fps; showLeds() does not
    statusController->setDither(DISABLE_DITHER);
    return true;
}

bool ledOutputBeginStrip(int pin, CRGB *leds, int count)
{
    if (outputMutex == nullptr)
    {
        LOG_ERROR("LEDS", "strip registered before the status LED (a code bug)");
        return false;
    }

    ManagerLock lock(outputMutex, "LEDS", ledOutputLockTimeoutMs);
    if (!lock.isLocked())
    {
        LOG_ERROR("LEDS", "LED output busy for %lu ms: strip not registered", ledOutputLockTimeoutMs);
        return false;
    }

    if (stripController != nullptr)
    {
        LOG_ERROR("LEDS", "strip registered twice (a code bug)");
        return false;
    }

    // addLeds needs the pin at compile time: one case per GPIO the strip may use
#define STRIP_CASE(p) \
    case p: stripController = &FastLED.addLeds<WS2812B, p, GRB>(leds, count); break;

    switch (pin)
    {
        STRIP_CASE(0)
        STRIP_CASE(1)
        STRIP_CASE(2)
        STRIP_CASE(3)
        STRIP_CASE(4)
        STRIP_CASE(5)
        STRIP_CASE(6)
        STRIP_CASE(7)
        STRIP_CASE(8)
        STRIP_CASE(9)
        STRIP_CASE(10)
        STRIP_CASE(11)
        STRIP_CASE(12)
        STRIP_CASE(13)
        STRIP_CASE(14)
        STRIP_CASE(15)
        STRIP_CASE(16)
        STRIP_CASE(17)
        STRIP_CASE(18)
        STRIP_CASE(20)
        STRIP_CASE(21)
        STRIP_CASE(33)
        STRIP_CASE(34)
        STRIP_CASE(35)
        STRIP_CASE(36)
        STRIP_CASE(37)
        STRIP_CASE(38)
        STRIP_CASE(39)
        STRIP_CASE(40)
        STRIP_CASE(41)
        STRIP_CASE(42)
        STRIP_CASE(43)
        STRIP_CASE(44)
        STRIP_CASE(47)
        STRIP_CASE(48)
    default:
        LOG_ERROR("LEDS", "GPIO %d has no case in the strip switch (a code bug)", pin);
        return false;
    }

#undef STRIP_CASE

    stripController->setDither(DISABLE_DITHER);
    return true;
}

void ledOutputSetStripBrightness(uint8_t brightness)
{
    stripBrightness = brightness;
}

bool ledShowAll()
{
    if (outputMutex == nullptr)
    {
        LOG_ERROR("LEDS", "LED shown before ledOutputBeginStatus() (a code bug)");
        return false;
    }

    ManagerLock lock(outputMutex, "LEDS", ledOutputLockTimeoutMs);
    if (!lock.isLocked())
    {
        return false;
    }

    // A frame waits for the RMT: about 5 ms at 160 LEDs, longer if its
    // interrupt is lost (FASTLED_RMT_MAX_TICKS_FOR_GTX_SEM)
    esp_task_wdt_reset();

    // The driver sends once every registered controller has been shown,
    // so each frame shows both, in a fixed order
    if (statusController != nullptr)
    {
        statusController->showLeds(255);
    }
    if (stripController != nullptr)
    {
        stripController->showLeds(stripBrightness);
    }
    return true;
}
