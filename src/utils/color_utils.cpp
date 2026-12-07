/**
 * @file color_utils.cpp
 * @brief Implementation of color utilities for LED effects
 * @author Adam Knowles
 * @date 2025
 * @copyright Copyright (c) 2025 Adam Knowles. All rights reserved.
 * @license Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International
 */

#include "color_utils.h"

#if ENABLE_LEDS

#include <core/logging.h>

CRGB hexToRgb(const String &hexColor)
{
    String cleanHex = hexColor;

    // Remove # if present
    if (cleanHex.startsWith("#"))
    {
        cleanHex = cleanHex.substring(1);
    }

    // Validate length
    if (cleanHex.length() != 6)
    {
        LOG_WARNING("COLOR", "Invalid hex color length: %s, using white", hexColor.c_str());
        return CRGB::White;
    }

    // Parse hex components
    long hexValue = strtol(cleanHex.c_str(), NULL, 16);

    int r = (hexValue >> 16) & 0xFF;
    int g = (hexValue >> 8) & 0xFF;
    int b = hexValue & 0xFF;

    LOG_VERBOSE("COLOR", "Parsed hex %s -> RGB(%d,%d,%d)", hexColor.c_str(), r, g, b);

    return CRGB(r, g, b);
}

String rgbToHex(const CRGB &color)
{
    char hexBuffer[8];
    snprintf(hexBuffer, sizeof(hexBuffer), "#%02X%02X%02X", color.r, color.g, color.b);
    return String(hexBuffer);
}

#endif // ENABLE_LEDS
