// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef LED_CONFIG_LOADER_H
#define LED_CONFIG_LOADER_H

#include "led_config.h"

#ifdef ENABLE_LEDS

#include <ArduinoJson.h>

/**
 * @brief Initialize default LED effects configuration
 * @return LedEffectsConfig with default values from led_config.h
 */
LedEffectsConfig getDefaultLedEffectsConfig();

#endif // ENABLE_LEDS
#endif // LED_CONFIG_LOADER_H
