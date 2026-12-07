/**
 * @file config.h
 * @brief Main configuration file for Scribe Evolution Thermal Printer
 * @author Adam Knowles
 * @date 2025
 * @copyright Copyright (c) 2025 Adam Knowles. All rights reserved.
 * @license Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International
 *
 * This file orchestrates all configuration by including device-specific settings,
 * system constants, and board-specific GPIO mappings. It serves as the single
 * entry point for all configuration needs throughout the codebase.
 *
 */

#ifndef CONFIG_H
#define CONFIG_H

// ============================================================================
// FIRMWARE VERSION: FIRMWARE_VERSION comes from git at build time, in the
// generated firmware_version.h (scripts/pio/firmware_version.py)
// ============================================================================
#define BUILD_DATE __DATE__
#define BUILD_TIME __TIME__

// ============================================================================
// CONFIGURATION INCLUDES
// ============================================================================

// Device-specific configuration (WiFi, MQTT, API keys, personal settings)
#include "device_config.h"

// The PCB's default pins and GPIO checks (isValidGPIO, isSafeGPIO,
// getGPIODescription). Must come before system_constants.h, which uses them.
#include "boards/esp32s3_custom_pcb.h"

// System constants and hardware settings (uses the BOARD_* macros above)
#include "system_constants.h"

// LED strip settings and effect defaults (FastLED)
#include <core/led_config.h>

#endif