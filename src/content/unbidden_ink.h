// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef UNBIDDEN_INK_H
#define UNBIDDEN_INK_H

#include <Arduino.h>

// Unbidden Ink: AI-written messages printed at random times within working
// hours. The preset prompts are in system_constants.h; the provider is the
// one chosen in the AI settings (content_generators.cpp).

// A copy of the Unbidden Ink settings, taken from RuntimeConfig when started
struct UnbiddenInkSettings
{
    bool enabled;
    String prompt;
    int startHour;
    int endHour;
    int frequencyMinutes;
};

/**
 * @brief Initialize the Unbidden Ink system and schedule first message
 * Should be called during system setup after WiFi and time sync
 */
void initializeUnbiddenInk();

/**
 * @brief Check if Unbidden Ink message should be sent
 * Should be called regularly from main loop when WiFi is connected
 */
void checkUnbiddenInk();

/**
 * @brief Check if current time is within configured working hours
 * @return true if within working hours and Unbidden Ink is enabled
 */
bool isInWorkingHours();

/**
 * @brief Schedule the next Unbidden Ink message at random time within frequency window
 * Called automatically after each message is sent
 */
void scheduleNextUnbiddenInk();

/**
 * @brief The current Unbidden Ink prompt, read live from RuntimeConfig
 */
String getUnbiddenInkPrompt();

/**
 * @brief Copy the Unbidden Ink settings from RuntimeConfig
 */
void loadUnbiddenInkSettings();

/**
 * @brief Get next scheduled Unbidden Ink message time
 * @return Next message time in milliseconds since boot
 */
unsigned long getNextUnbiddenInkTime();

/**
 * @brief Start Unbidden Ink with current config settings
 * @param immediate If true, schedule first message soon for immediate feedback
 */
void startUnbiddenInk(bool immediate = true);

/**
 * @brief Stop Unbidden Ink and clear any scheduled messages
 */
void stopUnbiddenInk();

/**
 * @brief Restart Unbidden Ink with updated settings
 * Stops current instance and starts fresh with new config
 */
void restartUnbiddenInk();

#endif // UNBIDDEN_INK_H
