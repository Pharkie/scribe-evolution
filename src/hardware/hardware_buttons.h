// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef HARDWARE_BUTTONS_H
#define HARDWARE_BUTTONS_H

#include <config/config.h>
#include <core/logging.h>
#include <Arduino.h>

struct ButtonEvent {
    uint32_t sequence;
    uint32_t uptimeMs;
    uint8_t button;
    bool longPress;
};
struct ButtonEventHistory {
    ButtonEvent events[16];
    uint32_t sequence;
    uint8_t count;
    uint8_t next;
};
void readButtonEvents(ButtonEventHistory &snapshot);

// Button state tracking
struct ButtonState
{
    bool currentState;              // Current GPIO reading
    bool lastState;                 // Previous GPIO reading
    bool pressed;                   // Debounced press detected
    bool longPressTriggered;        // Long press action already triggered
    unsigned long lastDebounceTime; // Last time the output pin toggled
    unsigned long pressStartTime;   // When press started (for long press)
    unsigned long lastPressTime;    // Last successful press time (for rate limiting)
    unsigned int pressCount;        // Presses within current rate limit window
    unsigned long windowStartTime;  // Start of current rate limit window
};

// Global button state array - size matches numHardwareButtons from config.h
extern ButtonState buttonStates[];

/**
 * @brief Initialize hardware buttons
 * Sets up GPIO pins and initial state
 */
void initializeHardwareButtons();

void checkHardwareButtons();

/**
 * @brief Check if a button press should be rate limited
 */
bool isButtonRateLimited(int buttonIndex, unsigned long currentTime);

void handleButtonPress(int buttonIndex);
void handleButtonLongPress(int buttonIndex);

/**
 * @brief Trigger LED effect for button press (immediate, non-blocking)
 * @param buttonIndex Which button was pressed
 * @param isLongPress Whether this was a long press
 */
void triggerButtonLedEffect(int buttonIndex, bool isLongPress);

#endif
