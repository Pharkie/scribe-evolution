/**
 * @file color_utils.h
 * @brief Color utilities for LED effects
 * @author Adam Knowles
 * @date 2025
 * @copyright Copyright (c) 2025 Adam Knowles. All rights reserved.
 * @license Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International
 */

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

/**
 * @brief Convert CRGB to hex string
 * @param color CRGB color object
 * @return Hex color string (e.g., "#FF0000")
 */
String rgbToHex(const CRGB &color);

#endif // ENABLE_LEDS
#endif // COLOR_UTILS_H
