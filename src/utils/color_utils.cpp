// SPDX-License-Identifier: CC-BY-NC-SA-4.0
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

    return CRGB(r, g, b);
}

#endif // ENABLE_LEDS
