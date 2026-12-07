// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef LED_CONFIG_LOADER_H
#define LED_CONFIG_LOADER_H

#include "led_config.h"

#include <ArduinoJson.h>

/**
 * @brief Initialize default LED effects configuration
 * @return LedEffectsConfig with default values from led_config.h
 */
LedEffectsConfig getDefaultLedEffectsConfig();

#endif // LED_CONFIG_LOADER_H
