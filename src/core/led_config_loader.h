/**
 * @file led_config_loader.h
 * @brief LED configuration loading and management
 * @author Adam Knowles
 * @date 2025
 * @copyright Copyright (c) 2025 Adam Knowles. All rights reserved.
 * @license Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International
 */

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
