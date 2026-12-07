// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "LedOutput.h"

#include <config/config.h>
#include <core/logging.h>
#include <core/ManagerLock.h>
#include <esp_task_wdt.h>
#include <platforms/esp/32/rmt_4/idf4_rmt_impl.h>

static_assert(ledStripMaxCurrentMa > 300 * ledIdleCurrentMa,
              "the strip's idle draw alone would exceed its current limit");

static SemaphoreHandle_t outputMutex = nullptr;
static CLEDController *statusController = nullptr;
static CLEDController *stripController = nullptr;

// Written by LedEffects, read once per frame here; a byte store is atomic
static volatile uint8_t stripBrightness = 0;

// Power-limit log state, touched only under outputMutex
static bool powerLimited = false;
static unsigned long lastPowerLimitLogMs = 0;
static bool powerLimitLogged = false;

// The highest brightness, at most `requested`, that keeps the strip's
// estimated draw under ledStripMaxCurrentMa: ledChannelFullCurrentMa per
// colour channel at 255, scaled by the pixel value and the brightness, plus
// ledIdleCurrentMa for every LED, lit or not. Runs under outputMutex.
static uint8_t powerLimitedBrightness(const CRGB *leds, int count, uint8_t requested)
{
    uint32_t channelSum = 0;
    for (int i = 0; i < count; i++)
    {
        channelSum += leds[i].r + leds[i].g + leds[i].b;
    }

    // At most 300 x 765 x 20 x 255 = 1.17e9, inside 32 bits
    const uint32_t litMa = channelSum * ledChannelFullCurrentMa * requested / (255UL * 255UL);
    const uint32_t budgetMa = ledStripMaxCurrentMa - count * ledIdleCurrentMa;

    if (litMa <= budgetMa)
    {
        powerLimited = false;
        return requested;
    }

    // Current scales with brightness, so scale brightness by budget / estimate
    const uint8_t limited = (uint8_t)((uint32_t)requested * budgetMa / litMa);

    const unsigned long now = millis();
    if (!powerLimited && (!powerLimitLogged || now - lastPowerLimitLogMs >= ledPowerLimitLogIntervalMs))
    {
        LOG_NOTICE("LEDS", "power limit: strip brightness %u -> %u (%lu mA estimated at %u, limit %d mA)",
                   requested, limited, (unsigned long)(litMa + count * ledIdleCurrentMa), requested,
                   ledStripMaxCurrentMa);
        lastPowerLimitLogMs = now;
        powerLimitLogged = true;
    }
    powerLimited = true;
    return limited;
}

// WS2812B's bit timings (CPU cycles) as FastLED's own controller has them
struct Ws2812Timings
{
    int t1, t2, t3;
};
template <int P, int T1, int T2, int T3, EOrder O, int X, bool F, int W>
constexpr Ws2812Timings timingsOf(const ClocklessController<P, T1, T2, T3, O, X, F, W> *)
{
    return {T1, T2, T3};
}
static constexpr Ws2812Timings ws2812Timings =
    timingsOf(static_cast<const WS2812B<BOARD_STATUS_LED_PIN, GRB> *>(nullptr));

// The strip's controller. It sends frames exactly as FastLED's WS2812B does
// on the built-in RMT driver (ClocklessController and RmtController::
// loadAllPixelsToRmtSymbolData in 3.10.3), with one change: FastLED's
// initPulseBuffer() allocates 4 times the pulse items it fills (384 bytes per
// LED instead of 96), but only on its first call. So the first call here asks
// for a quarter of the frame plus one byte's worth, which leaves at least 32
// zero items after the frame: the end marker the stock buffer also relies on.
// The frame never grows after registration (LedEffects reboots for that).
// The pin is a runtime value, checked by isSafeGPIO() before registration.
class StripController : public CPixelLEDController<GRB>
{
public:
    explicit StripController(int pin)
        : mRmt(pin, ws2812Timings.t1, ws2812Timings.t2, ws2812Timings.t3,
               FASTLED_RMT_MAX_CHANNELS, FASTLED_RMT_BUILTIN_DRIVER)
    {
    }

    void init() override {}
    uint16_t getMaxRefreshRate() const override { return 400; }

protected:
    void showPixels(PixelController<GRB> &pixels) override
    {
        PixelIterator it = pixels.as_iterator(this->getRgbw());
        const int frameBytes = it.size() * 3;
        if (!mBufferSized)
        {
            mRmt.initPulseBuffer(frameBytes / 4 + 1);
            mBufferSized = true;
        }
        mRmt.initPulseBuffer(frameBytes); // allocated already: only rewinds
        while (it.has(1))
        {
            uint8_t r, g, b;
            it.loadAndScaleRGB(&r, &g, &b);
            mRmt.ingest(r);
            mRmt.ingest(g);
            mRmt.ingest(b);
            it.advanceData();
            it.stepDithering();
        }
        mRmt.showPixels();
    }

private:
    ESP32RMTController mRmt;
    bool mBufferSized = false;
};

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

    stripController = &FastLED.addLeds(new StripController(pin), leds, count);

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
        stripController->showLeds(
            powerLimitedBrightness(stripController->leds(), stripController->size(), stripBrightness));
    }
    return true;
}
