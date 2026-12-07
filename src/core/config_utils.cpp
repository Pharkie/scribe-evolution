// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "config_utils.h"
#include <config/config.h>
#include "config_loader.h"
#include "logging.h"
#include <Arduino.h>

// This file contains implementations that cannot be inlined
// Most functions are inline in the header file

void validateConfig()
{
    // On failure it has logged why and loaded the compile-time defaults
    loadRuntimeConfig();

    ValidationResult result = validateDeviceConfig();

    if (!result.isValid)
    {
        LOG_ERROR("CONFIG", "Invalid configuration: %s", result.errorMessage.c_str());
    }

    // Pins need no check here: they are the board's, checked at compile time
    // (boardFixedPinsAreSound() in the board header)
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

    LOG_NOTICE("CONFIG", "GPIO: buttons %s, status LED %d, LED strip %d, printer TX %d RX %d DTR %d",
               buttonGpios.c_str(), statusLEDPin, config.ledPin, config.printerTxPin, config.printerRxPin,
               config.printerDtrPin);
}
