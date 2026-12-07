// SPDX-License-Identifier: CC-BY-NC-SA-4.0
//
// The one way LED data reaches the wire. FastLED 3.10.3's RMT driver (IDF 4.4,
// built-in driver, one RMT channel) sends nothing until every registered
// controller has been shown, then sends them all, and it counts in globals
// that two tasks must not touch at once. So both controllers (the status LED
// and the strip) are registered here, and every frame goes out through
// ledShowAll(), which shows both under one mutex: the status LED at full
// brightness, the strip at its own brightness under the power limit
// (ledStripMaxCurrentMa). No other code calls FastLED.addLeds(),
// FastLED.show() or FastLED.setBrightness().
//
// The pixel arrays belong to their owners (StatusLed, LedEffects), which
// write them under their own locks. A frame sent while the other owner is
// mid-write can carry a torn frame; the owner's own show follows and
// replaces it.

#ifndef LED_OUTPUT_H
#define LED_OUTPUT_H

#include <FastLED.h>

/**
 * Registers the status LED (one WS2812 on BOARD_STATUS_LED_PIN) and creates
 * the output lock. Call once, from setup(), before anything else here.
 * @return false if the lock could not be created or this ran twice
 */
bool ledOutputBeginStatus(CRGB *led);

/**
 * Registers the strip: count WS2812s on GPIO pin, data in leds. Once per
 * boot: FastLED sizes the strip's RMT buffer at its first frame
 * (count x ledRmtBytesPerLed, one block) and never grows it, so another pin
 * or count needs a reboot. The caller checks the heap first.
 * @return false for a pin with no case in the switch, or before
 *         ledOutputBeginStatus()
 */
bool ledOutputBeginStrip(int pin, CRGB *leds, int count);

/** Strip brightness (0-255) from the next frame; the status LED stays at 255. */
void ledOutputSetStripBrightness(uint8_t brightness);

/**
 * Sends every registered controller's current data.
 * @return false if another frame held the lock past ledOutputLockTimeoutMs
 *         (this frame is skipped)
 */
bool ledShowAll();

#endif // LED_OUTPUT_H
