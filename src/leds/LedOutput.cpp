// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "LedOutput.h"
#include "LedRegions.h"


#include <config/config.h>
#include <core/logging.h>
#include <core/ManagerLock.h>
#include <driver/rmt.h>
#include <esp_heap_caps.h>

static_assert(ledStripMaxCurrentMa > 300 * ledIdleCurrentMa,
              "the strip's idle draw alone would exceed its current limit");

// WS2812B bit timings as FastLED 3.10.3's WS2812B sent them, which the board
// ran on (FASTLED_WS2812_T1/T2/T3): a 0 is high T1, then low T2 + T3; a 1 is
// high T1 + T2, then low T3. 1.25 us a bit, GRB order, most significant bit
// first.
static constexpr uint32_t ws2812T1Ns = 250;
static constexpr uint32_t ws2812T2Ns = 625;
static constexpr uint32_t ws2812T3Ns = 375;
// Low after each frame, before the next may start: a WS2812B latches after
// 50 us low, newer parts after 280 us
static constexpr uint32_t ws2812ResetNs = 300000;
static constexpr int bitsPerLed = 24;

static_assert(sizeof(rmt_item32_t) * bitsPerLed == ledRmtBytesPerLed,
              "ledRmtBytesPerLed must match the strip's RMT buffer");

// 80 MHz APB / 2: a 25 ns tick (the ticks are computed from the channel's
// actual clock at install)
static constexpr uint8_t rmtClockDivider = 2;

// The S3 has four RMT TX channels of 48 items each. The status LED's frame
// (24 bits, the reset, the driver's end marker) fits one block; the strip's
// channel takes the other three, so the driver refills it every 72 items
// (90 us of data) from its interrupt.
static constexpr rmt_channel_t statusRmtChannel = RMT_CHANNEL_0;
static constexpr rmt_channel_t stripRmtChannel = RMT_CHANNEL_1;
static constexpr uint8_t stripRmtMemBlocks = 3;

// One LED output: an RMT channel, its pixels and its item buffer
struct LedChannel
{
    rmt_channel_t channel = RMT_CHANNEL_0;
    uint8_t memBlocks = 1;
    gpio_num_t pin = GPIO_NUM_NC;
    const CRGB *leds = nullptr;
    int count = 0;
    rmt_item32_t *items = nullptr; // count x 24 bits, then the reset
    rmt_item32_t zero = {};        // Bit and reset items, in this channel's ticks
    rmt_item32_t one = {};
    rmt_item32_t reset = {};
    bool ready = false; // Driver installed
};

static SemaphoreHandle_t outputMutex = nullptr;
static LedChannel statusOutput;
static LedChannel stripOutput;
static rmt_item32_t statusItems[bitsPerLed + 1];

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

// Ticks of a counter at hz in ns nanoseconds, rounded
static uint32_t nsToTicks(uint32_t hz, uint32_t ns)
{
    return (uint32_t)(((uint64_t)hz * ns + 500000000ULL) / 1000000000ULL);
}

static rmt_item32_t rmtItem(uint32_t level0, uint32_t ticks0, uint32_t level1, uint32_t ticks1)
{
    rmt_item32_t item = {};
    item.level0 = level0;
    item.duration0 = ticks0;
    item.level1 = level1;
    item.duration1 = ticks1;
    return item;
}

// Configures the channel and installs the IDF driver: its own interrupt
// handler, not in IRAM, with no callback of ours. Frames wait for it from the
// calling task. Logs and returns false on any failure.
static bool installChannel(LedChannel &out)
{
    rmt_config_t config = {};
    config.rmt_mode = RMT_MODE_TX;
    config.channel = out.channel;
    config.gpio_num = out.pin;
    config.clk_div = rmtClockDivider;
    config.mem_block_num = out.memBlocks;
    config.flags = 0;
    config.tx_config.loop_en = false;
    config.tx_config.carrier_en = false;
    config.tx_config.idle_level = RMT_IDLE_LEVEL_LOW;
    config.tx_config.idle_output_en = true;

    esp_err_t err = rmt_config(&config);
    if (err != ESP_OK)
    {
        LOG_ERROR("LEDS", "RMT channel %d on GPIO %d not configured: %s", out.channel, out.pin,
                  esp_err_to_name(err));
        return false;
    }

    err = rmt_driver_install(out.channel, 0, 0);
    if (err != ESP_OK)
    {
        LOG_ERROR("LEDS", "RMT driver not installed on channel %d (GPIO %d): %s", out.channel, out.pin,
                  esp_err_to_name(err));
        return false;
    }

    uint32_t hz = 0;
    err = rmt_get_counter_clock(out.channel, &hz);
    const uint32_t t1 = nsToTicks(hz, ws2812T1Ns);
    const uint32_t t2 = nsToTicks(hz, ws2812T2Ns);
    const uint32_t t3 = nsToTicks(hz, ws2812T3Ns);
    const uint32_t resetHalf = nsToTicks(hz, ws2812ResetNs / 2);
    // An item's durations are 15 bits, and a zero duration ends the frame
    if (err != ESP_OK || t1 == 0 || t3 == 0 || resetHalf > 0x7FFF)
    {
        LOG_ERROR("LEDS", "RMT channel %d counts at %lu Hz: WS2812 timings do not fit", out.channel,
                  (unsigned long)hz);
        rmt_driver_uninstall(out.channel);
        return false;
    }

    out.zero = rmtItem(1, t1, 0, t2 + t3);
    out.one = rmtItem(1, t1 + t2, 0, t3);
    out.reset = rmtItem(0, resetHalf, 0, resetHalf);
    out.ready = true;
    return true;
}

// Writes the frame into the channel's items: each colour scaled by
// brightness, then the reset
static void encodeFrame(LedChannel &out, uint8_t brightness)
{
    rmt_item32_t *item = out.items;
    for (int i = 0; i < out.count; i++)
    {
        const uint8_t grb[3] = {scale8(out.leds[i].g, brightness), scale8(out.leds[i].r, brightness),
                                scale8(out.leds[i].b, brightness)};
        for (uint8_t value : grb)
        {
            for (uint8_t mask = 0x80; mask != 0; mask >>= 1)
            {
                *item++ = (value & mask) ? out.one : out.zero;
            }
        }
    }
    *item = out.reset;
}

// Starts sending the channel's items; the driver reads them until the frame
// is done, so they stay untouched until finishFrame()
static bool startFrame(LedChannel &out)
{
    const esp_err_t err = rmt_write_items(out.channel, out.items, out.count * bitsPerLed + 1, false);
    if (err != ESP_OK)
    {
        LOG_ERROR("LEDS", "RMT channel %d (GPIO %d) frame not sent: %s", out.channel, out.pin,
                  esp_err_to_name(err));
        return false;
    }
    return true;
}

// Waits for the frame to finish. A frame still going after
// ledRmtDoneTimeoutMs means the channel is stuck: stop it and reinstall its
// driver, so the next frame starts clean (the driver's next write would
// otherwise wait for this one forever).
static void finishFrame(LedChannel &out)
{
    const esp_err_t err = rmt_wait_tx_done(out.channel, pdMS_TO_TICKS(ledRmtDoneTimeoutMs));
    if (err == ESP_OK)
    {
        return;
    }

    LOG_ERROR("LEDS", "RMT channel %d (GPIO %d) frame not done after %lu ms (%s): restarting the channel",
              out.channel, out.pin, ledRmtDoneTimeoutMs, esp_err_to_name(err));
    rmt_tx_stop(out.channel);
    rmt_driver_uninstall(out.channel);
    out.ready = false;
    installChannel(out);
}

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
    statusOutput.channel = statusRmtChannel;
    statusOutput.memBlocks = 1;
    statusOutput.pin = (gpio_num_t)BOARD_STATUS_LED_PIN;
    statusOutput.leds = led;
    statusOutput.count = 1;
    statusOutput.items = statusItems;
    return installChannel(statusOutput);
}

bool ledOutputBeginStrip(int pin, CRGB *leds, int count)
{
    if (count < 1 || count > 300) return false;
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

    if (stripOutput.items != nullptr)
    {
        LOG_ERROR("LEDS", "strip registered twice (a code bug)");
        return false;
    }

    // One block for the whole frame, never grown
    const size_t bytes = ((size_t)count * bitsPerLed + 1) * sizeof(rmt_item32_t);
    rmt_item32_t *items = (rmt_item32_t *)heap_caps_malloc(bytes, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    if (items == nullptr)
    {
        LOG_ERROR("LEDS", "strip RMT buffer not allocated: %u bytes, largest free block %u", (unsigned)bytes,
                  (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT));
        return false;
    }

    stripOutput.channel = stripRmtChannel;
    stripOutput.memBlocks = stripRmtMemBlocks;
    stripOutput.pin = (gpio_num_t)pin;
    stripOutput.leds = leds;
    stripOutput.count = count;
    stripOutput.items = items;
    if (!installChannel(stripOutput))
    {
        heap_caps_free(items);
        stripOutput.items = nullptr;
        return false;
    }
    return true;
}

static LedRegions::Map outputMap;
static LedFeedback::Animation feedback;
static bool feedbackDirty = false;
static void showLocked();

bool ledOutputConfigureStrip(uint8_t brightness, const LedRegions::Map &map)
{
    ManagerLock lock(outputMutex, "LEDS", ledOutputLockTimeoutMs);
    if (!lock.isLocked() || map.count != stripOutput.count) return false;
    stripBrightness = brightness;
    feedback.cancelPreview();
    feedbackDirty = true;
    outputMap = map;
    return true;
}

// Both the physical scan and tick run on the main loop only.
static uint8_t heldButtons = 0;

void ledOutputHeldButtons(uint8_t mask)
{
    heldButtons = mask;
}

void ledOutputTick(LedFeedback::State live)
{
    if (!outputMutex) return;
    ManagerLock lock(outputMutex, "LEDS", ledOutputLockTimeoutMs);
    if (!lock.isLocked() || !stripOutput.ready) return;
    if (feedback.tick(millis(), heldButtons, live) || feedbackDirty)
    {
        feedbackDirty = false;
        showLocked();
    }
}

bool ledPreviewSignal(const LedRegions::Map &map, int button, LedFeedback::State state)
{
    if (!outputMutex) return false;
    ManagerLock lock(outputMutex, "LEDS", ledOutputLockTimeoutMs);
    if (!lock.isLocked() || !stripOutput.ready || map.count != stripOutput.count ||
        feedback.held || (!feedback.preview && feedback.state != LedFeedback::State::Idle))
        return false;
    feedback.startPreview(map, button, state, millis());
    feedbackDirty = true;
    return true;
}

void ledCancelPreview()
{
    if (!outputMutex) return;
    ManagerLock lock(outputMutex, "LEDS", ledOutputLockTimeoutMs);
    if (lock.isLocked() && feedback.preview)
    {
        feedback.cancelPreview();
        feedbackDirty = true;
    }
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

    showLocked();
    return true;
}

static void showLocked()
{
    // Both frames go out at once; the lock is held until both are done,
    // because the driver reads the item buffers while it sends
    bool statusSending = false;
    if (statusOutput.ready)
    {
        encodeFrame(statusOutput, 255);
        statusSending = startFrame(statusOutput);
    }

    bool stripSending = false;
    if (stripOutput.ready)
    {
        // Compose under the output lock. Budget and encode the same snapshot,
        // leaving the animation buffer and the separate status pixel intact.
        static CRGB frame[300];
        LedChannel composed = stripOutput;
        for (int i = 0; i < composed.count; ++i) frame[i] = stripOutput.leds[i];
        feedback.render(frame, outputMap, millis());
        composed.leds = frame;
        encodeFrame(composed, powerLimitedBrightness(frame, composed.count, stripBrightness));
        stripSending = startFrame(stripOutput);
    }

    if (statusSending)
    {
        finishFrame(statusOutput);
    }
    if (stripSending)
    {
        finishFrame(stripOutput);
    }
}
