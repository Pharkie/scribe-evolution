// SPDX-License-Identifier: CC-BY-NC-SA-4.0
//
// The one way LED data reaches the wire. The status LED and the strip each
// have an RMT channel, driven through ESP-IDF 4.4's own RMT driver: the frame
// is encoded into RMT items here, sent with rmt_write_items(), and waited for
// from the calling task. No code of ours runs in an interrupt. FastLED is
// used for CRGB and colour maths only: no FastLED.addLeds(), FastLED.show()
// or FastLED.setBrightness() anywhere (its RMT driver called a task-only
// FreeRTOS function from its interrupt and crashed the board at boot).
//
// Every frame goes out through ledShowAll(), which sends both under one
// mutex: the status LED at full brightness, the strip at its own brightness
// under the power limit (ledStripMaxCurrentMa).
//
// The pixel arrays belong to their owners (StatusLed, LedEffects), which
// write them under their own locks. A frame sent while the other owner is
// mid-write can carry a torn frame; the owner's own show follows and
// replaces it.

#ifndef LED_OUTPUT_H
#define LED_OUTPUT_H

#include <FastLED.h>
#include "LedFeedback.h"

/**
 * Creates the output lock and starts the status LED (one WS2812 on
 * BOARD_STATUS_LED_PIN, RMT channel 0). Call once, from setup(), before
 * anything else here.
 * @return false if this ran twice, or the lock or the RMT channel could not
 *         be set up (the status LED then stays dark; the strip can still start)
 */
bool ledOutputBeginStatus(CRGB *led);

/**
 * Starts the strip: count WS2812s on GPIO pin, data in leds, on RMT channel
 * 1. Once per boot: the strip's RMT buffer (count x ledRmtBytesPerLed, one
 * block) is allocated here and never grows, so another pin or count needs a
 * reboot. The caller checks the pin (isSafeGPIO) and the heap.
 * @return false if run twice, before ledOutputBeginStatus(), or if the buffer
 *         or the RMT channel could not be set up
 */
bool ledOutputBeginStrip(int pin, CRGB *leds, int count);

/** Strip brightness (0-255) from the next frame; the status LED stays at 255. */
bool ledOutputConfigureStrip(uint8_t brightness, const LedRegions::Map &map);

/**
 * Sends the status LED's and the strip's current data, and returns when both
 * frames are on the wire (~5 ms at 160 LEDs). A channel stuck for
 * ledRmtDoneTimeoutMs is logged and restarted.
 * @return false if another frame held the lock past ledOutputLockTimeoutMs
 *         (this frame is skipped)
 */
bool ledShowAll();

#ifndef RELEASE_BUILD
const char *liveStripSignal();
uint32_t recoveryRainbowsStarted();
uint32_t bootRainbowsStarted();
#endif
// Debounced physical state, bit zero for button 1. Called from the loop.
void ledOutputHeldButtons(uint8_t mask);

// Automatic feedback is composited over effects before power limiting.
void ledOutputTick(LedFeedback::State live);
bool ledPreviewSignal(const LedRegions::Map &map, int button, LedFeedback::State state);
void ledCancelPreview();

#endif // LED_OUTPUT_H
