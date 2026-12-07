// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef COLOR_UTILS_H
#define COLOR_UTILS_H

#include <config/config.h>

#if ENABLE_LEDS

#include <Arduino.h>
#include <FastLED.h>

/**
 * @brief Convert hex color string to CRGB
 * @param hexColor Hex color string (e.g., "#FF0000" or "FF0000")
 * @return CRGB color object
 */
CRGB hexToRgb(const String &hexColor);

#endif // ENABLE_LEDS
#endif // COLOR_UTILS_H
