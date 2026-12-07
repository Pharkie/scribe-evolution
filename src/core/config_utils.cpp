/**
 * @file config_utils.cpp
 * @brief Implementation of configuration validation and utilities
 * @author Adam Knowles
 * @date 2025
 * @copyright Copyright (c) 2025 Adam Knowles. All rights reserved.
 * @license Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International
 *
 * This file is part of the Scribe ESP32-C3 Thermal Printer project.
 *
 * This work is licensed under the Creative Commons Attribution-NonCommercial-ShareAlike 4.0
 * International License. To view a copy of this license, visit
 * http://creativecommons.org/licenses/by-nc-sa/4.0/ or send a letter to
 * Creative Commons, PO Box 1866, Mountain View, CA 94042, USA.
 *
 * Commercial use is prohibited without explicit written permission from the author.
 * For commercial licensing inquiries, please contact Adam Knowles.
 *
 */

#include "config_utils.h"
#include <config/config.h>
#include "config_loader.h"
#include "logging.h"
#include <Arduino.h>

// This file contains implementations that cannot be inlined
// Most functions are inline in the header file

void validateConfig()
{
    // On failure it has logged why and loaded the compile-time defaults.
    // A board change is handled (and logged) inside it too.
    loadRuntimeConfig();

    ValidationResult result = validateDeviceConfig();

    if (!result.isValid)
    {
        LOG_ERROR("CONFIG", "Invalid configuration: %s", result.errorMessage.c_str());
    }

    // GPIO validation - check for conflicts between buttons, status LED, and LED strip
    const RuntimeConfig &config = getRuntimeConfig();
    int usedGpios[64]; // Support up to 64 GPIOs (ESP32-S3 has up to 48)
    int usedCount = 0;
    bool gpioConflict = false;

    // Add button GPIOs
    for (int i = 0; i < numHardwareButtons; i++)
    {
        usedGpios[usedCount++] = config.buttonGpios[i];
    }

    // Add status LED GPIO
    usedGpios[usedCount++] = statusLEDPin;

#if ENABLE_LEDS
    // Add LED strip GPIO from runtime config
    usedGpios[usedCount++] = config.ledPin;
#endif

    // Check for duplicate GPIOs
    for (int i = 0; i < usedCount && !gpioConflict; i++)
    {
        for (int j = i + 1; j < usedCount; j++)
        {
            if (usedGpios[i] == usedGpios[j])
            {
                LOG_ERROR("CONFIG", "GPIO %d is assigned twice: check the button and LED pin settings", usedGpios[i]);
                gpioConflict = true;
                break;
            }
        }
    }

    // Validate GPIO ranges (board-specific)
    for (int i = 0; i < usedCount && !gpioConflict; i++)
    {
        // Check if GPIO is valid for this board
        if (!isValidGPIO(usedGpios[i]))
        {
            LOG_ERROR("CONFIG", "GPIO %d does not exist on %s (0-%d)", usedGpios[i], BOARD_NAME, BOARD_MAX_GPIO);
            gpioConflict = true;
        }

        // Warn about unsafe GPIOs (strapping, USB, flash, etc.)
        if (!isSafeGPIO(usedGpios[i]))
        {
            LOG_WARNING("CONFIG", "GPIO %d is a pin to avoid (%s)", usedGpios[i], getGPIODescription(usedGpios[i]));
        }
    }
}

// One boot line with the pins in use, for reading a button or printer fault
void logGPIOUsageSummary()
{
    const RuntimeConfig &config = getRuntimeConfig();

    String buttonGpios = "";
    for (int i = 0; i < numHardwareButtons; i++)
    {
        if (i > 0) buttonGpios += ",";
        buttonGpios += String(config.buttonGpios[i]);
    }

#if ENABLE_LEDS
    LOG_NOTICE("CONFIG", "GPIO: buttons %s, status LED %d, LED strip %d, printer TX %d RX %d DTR %d",
               buttonGpios.c_str(), statusLEDPin, config.ledPin, config.printerTxPin, config.printerRxPin,
               config.printerDtrPin);
#else
    LOG_NOTICE("CONFIG", "GPIO: buttons %s, status LED %d, printer TX %d RX %d DTR %d", buttonGpios.c_str(),
               statusLEDPin, config.printerTxPin, config.printerRxPin, config.printerDtrPin);
#endif
}
