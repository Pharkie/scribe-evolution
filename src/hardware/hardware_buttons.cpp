// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "hardware_buttons.h"
#include <web/web_server.h>
#include "printer.h"
#include <content/content_handlers.h>
#include <utils/content_actions.h>
#include <config/config.h>
#include <core/config_loader.h>
#include <core/shared_types.h>
#include <core/network.h>
#include <core/mqtt_handler.h>
#include <utils/time_utils.h>
#include <ArduinoJson.h>
#include <esp_task_wdt.h>
#include <WiFi.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <freertos/semphr.h>

#if ENABLE_LEDS
#include <leds/LedEffects.h>
#endif

// External declarations
extern Message currentMessage;
extern SemaphoreHandle_t currentMessageMutex;

// Thread-safe action tracking with mutex protection
static volatile bool buttonActionRunning = false;
static SemaphoreHandle_t buttonActionMutex = nullptr;

// Action timeout configuration
static const int BUTTON_ACTION_TIMEOUT_MS = 3000; // 3s timeout for content generation

// Forward declarations
bool executeButtonActionDirect(const char *actionType, bool shouldSetPrintFlag = true);
bool handleButtonActionSync(int buttonIndex, bool isLongPress);

// Button state array - dynamically sized based on numHardwareButtons from config.h
ButtonState buttonStates[sizeof(defaultButtonActions) / sizeof(defaultButtonActions[0])];

void initializeHardwareButtons()
{
    // Initialize mutex for thread-safe button action handling
    if (buttonActionMutex == nullptr)
    {
        buttonActionMutex = xSemaphoreCreateMutex();
        if (buttonActionMutex == nullptr)
        {
            LOG_ERROR("BUTTONS", "Failed to create button action mutex");
        }
    }

    // Get runtime configuration ONCE after GPIO setup
    const RuntimeConfig &config = getRuntimeConfig();

    // GPIO safety validation before initialization
    for (int i = 0; i < numHardwareButtons; i++)
    {
        int gpio = config.buttonGpios[i];

        // Validate GPIO using centralized board configuration
        if (!isValidGPIO(gpio))
        {
            LOG_ERROR("BUTTONS", "button %d: GPIO %d does not exist on %s", i + 1, gpio, BOARD_NAME);
            continue;
        }

        if (!isSafeGPIO(gpio))
        {
            LOG_WARNING("BUTTONS", "button %d: GPIO %d: %s", i + 1, gpio, getGPIODescription(gpio));
        }
        if (gpio == 18 || gpio == 19)
        {
            LOG_ERROR("BUTTONS", "button %d: GPIO %d is a USB pin", i + 1, gpio);
            continue;
        }
    }

    // Initialize GPIO pins with error handling
    for (int i = 0; i < numHardwareButtons; i++)
    {
        int gpio = config.buttonGpios[i];

        // Skip invalid GPIOs identified above - use board-specific validation
        if (!isValidGPIO(gpio))
        {
            // Leave the button inactive (the loop above logged why)
            buttonStates[i].currentState = buttonActiveLow ? HIGH : LOW;
            buttonStates[i].lastState = buttonStates[i].currentState;
            buttonStates[i].pressed = false;
            buttonStates[i].longPressTriggered = false;
            buttonStates[i].lastDebounceTime = 0;
            buttonStates[i].pressStartTime = 0;
            buttonStates[i].lastPressTime = 0;
            buttonStates[i].pressCount = 0;
            buttonStates[i].windowStartTime = 0;
            continue;
        }

        pinMode(gpio, buttonActiveLow ? INPUT_PULLUP : INPUT_PULLDOWN);

        // Small delay for GPIO stabilization
        delay(10);

        // Initialize button state with safe reading
        buttonStates[i].currentState = digitalRead(gpio);
        buttonStates[i].lastState = buttonStates[i].currentState;
        buttonStates[i].pressed = false;
        buttonStates[i].longPressTriggered = false;
        buttonStates[i].lastDebounceTime = 0;
        buttonStates[i].pressStartTime = 0;
        buttonStates[i].lastPressTime = 0;
        buttonStates[i].pressCount = 0;
        buttonStates[i].windowStartTime = 0;

        // Feed watchdog after each button to prevent timeout
        esp_task_wdt_reset();
    }

    LOG_NOTICE("BUTTONS", "%d buttons ready", numHardwareButtons);
}

void checkHardwareButtons()
{
    unsigned long currentTime = millis();

    // Feed watchdog at start of button check
    esp_task_wdt_reset();

    // Get runtime configuration ONCE to avoid repeated calls
    const RuntimeConfig &config = getRuntimeConfig();

    for (int i = 0; i < numHardwareButtons; i++)
    {
        int gpio = config.buttonGpios[i];

        // Skip buttons with invalid GPIOs (board-specific safety check)
        if (!isValidGPIO(gpio))
        {
            // Skip this button entirely - GPIO not valid for this board
            continue;
        }

        // Safe GPIO reading with bounds checking
        bool reading = digitalRead(gpio);

        // Check if state changed (for debouncing)
        if (reading != buttonStates[i].lastState)
        {
            buttonStates[i].lastDebounceTime = currentTime;
        }

        // If enough time has passed since last change, update current state
        if ((currentTime - buttonStates[i].lastDebounceTime) > buttonDebounceMs)
        {
            // If state has changed from last stable state
            if (reading != buttonStates[i].currentState)
            {
                buttonStates[i].currentState = reading;

                // Detect press (depends on buttonActiveLow setting)
                bool isPressed = buttonActiveLow ? (reading == LOW) : (reading == HIGH);

                if (isPressed && !buttonStates[i].pressed)
                {
                    // Button pressed
                    buttonStates[i].pressed = true;
                    buttonStates[i].longPressTriggered = false;
                    buttonStates[i].pressStartTime = currentTime;

                    LOG_NOTICE("BUTTONS", "button %d pressed (GPIO %d)", i + 1, gpio);
                }
                else if (!isPressed && buttonStates[i].pressed)
                {
                    // Button released
                    buttonStates[i].pressed = false;
                    unsigned long pressDuration = currentTime - buttonStates[i].pressStartTime;

                    // A short press acts on release, unless the long press already acted
                    if (!buttonStates[i].longPressTriggered && pressDuration < buttonLongPressMs)
                    {
                        LOG_NOTICE("BUTTONS", "button %d released after %lu ms: short press -> %s",
                                   i + 1, pressDuration, config.buttonShortActions[i].c_str());
                        handleButtonPress(i);
                    }
                    else
                    {
                        LOG_NOTICE("BUTTONS", "button %d released after %lu ms", i + 1, pressDuration);
                    }
                }
            }
        }

        // Check for long press while button is held down
        if (buttonStates[i].pressed && !buttonStates[i].longPressTriggered)
        {
            unsigned long pressDuration = currentTime - buttonStates[i].pressStartTime;
            if (pressDuration >= buttonLongPressMs)
            {
                buttonStates[i].longPressTriggered = true;
                LOG_NOTICE("BUTTONS", "button %d long press after %lu ms -> %s",
                           i + 1, pressDuration, config.buttonLongActions[i].c_str());
                handleButtonLongPress(i);
            }
        }

        buttonStates[i].lastState = reading;
    }

    // Feed watchdog at end of button check
    esp_task_wdt_reset();
}

// Rate limiting check for hardware buttons
bool isButtonRateLimited(int buttonIndex, unsigned long currentTime)
{
    ButtonState &state = buttonStates[buttonIndex];

    // Check minimum interval since last press
    if ((currentTime - state.lastPressTime) < buttonMinInterval)
    {
        LOG_WARNING("BUTTONS", "button %d rate limited: last press %lu ms ago, minimum %lu ms",
                    buttonIndex + 1, currentTime - state.lastPressTime, buttonMinInterval);
        return true;
    }

    // Reset window if it's been too long since window started
    if ((currentTime - state.windowStartTime) >= buttonRateLimitWindow)
    {
        state.windowStartTime = currentTime;
        state.pressCount = 0;
    }

    // Check if we've exceeded max presses per window
    if (state.pressCount >= buttonMaxPerMinute)
    {
        LOG_WARNING("BUTTONS", "button %d rate limited: %u presses in this %lu ms window, maximum %lu",
                    buttonIndex + 1, state.pressCount, buttonRateLimitWindow, buttonMaxPerMinute);
        return true;
    }

    // Update rate limiting state
    state.lastPressTime = currentTime;
    state.pressCount++;
    return false;
}

void triggerButtonLedEffect(int buttonIndex, bool isLongPress)
{
#if ENABLE_LEDS
    // Get runtime configuration to access configured LED effects (avoid repeated calls)
    const RuntimeConfig &config = getRuntimeConfig();

    String effectName;
    if (isLongPress)
    {
        effectName = config.buttonLongLedEffects[buttonIndex];
    }
    else
    {
        effectName = config.buttonShortLedEffects[buttonIndex];
    }

    if (effectName == "none" || effectName.length() == 0)
    {
        return;
    }

    // One cycle of the configured effect, with its default settings
    if (!ledEffects().startEffectCyclesAuto(effectName, 1))
    {
        LOG_WARNING("BUTTONS", "button %d: LED effect '%s' did not start",
                    buttonIndex + 1, effectName.c_str());
    }
#endif
}

void handleButtonPress(int buttonIndex)
{
    if (buttonIndex < 0 || buttonIndex >= numHardwareButtons)
    {
        LOG_ERROR("BUTTONS", "Invalid button index: %d", buttonIndex);
        return;
    }

    // Feed watchdog at start of button handling
    esp_task_wdt_reset();

    // Check rate limiting
    unsigned long currentTime = millis();
    if (isButtonRateLimited(buttonIndex, currentTime))
    {
        return; // isButtonRateLimited logged why
    }

    // Execute action synchronously with mutex protection
    // If another action is running, this button press is ignored
    bool started = handleButtonActionSync(buttonIndex, false);

    if (!started)
    {
        LOG_WARNING("BUTTONS", "button %d short press ignored: another action is running", buttonIndex + 1);
    }

    // Feed watchdog after quick, non-blocking button handling
    esp_task_wdt_reset();
}

void handleButtonLongPress(int buttonIndex)
{
    if (buttonIndex < 0 || buttonIndex >= numHardwareButtons)
    {
        LOG_ERROR("BUTTONS", "Invalid button index: %d", buttonIndex);
        return;
    }

    // Feed watchdog at start of button handling
    esp_task_wdt_reset();

    // Check rate limiting
    unsigned long currentTime = millis();
    if (isButtonRateLimited(buttonIndex, currentTime))
    {
        return; // isButtonRateLimited logged why
    }

    // Execute action synchronously with mutex protection
    // If another action is running, this button press is ignored
    bool started = handleButtonActionSync(buttonIndex, true);

    if (!started)
    {
        LOG_WARNING("BUTTONS", "button %d long press ignored: another action is running", buttonIndex + 1);
    }

    // Feed watchdog after quick, non-blocking button handling
    esp_task_wdt_reset();
}

/**
 * @brief Handle button action synchronously with mutex protection
 * @return true if action was executed, false if rejected (action already running)
 */
bool handleButtonActionSync(int buttonIndex, bool isLongPress)
{
    // Thread-safe check if another action is running
    if (buttonActionMutex == nullptr ||
        xSemaphoreTake(buttonActionMutex, 0) != pdTRUE)
    {
        return false;
    }

    // Critical section: check and set running flag atomically
    if (buttonActionRunning)
    {
        xSemaphoreGive(buttonActionMutex);
        return false;
    }

    // Set flag while holding mutex
    buttonActionRunning = true;
    xSemaphoreGive(buttonActionMutex);

    // Validate button index
    if (buttonIndex < 0 || buttonIndex >= numHardwareButtons)
    {
        // Reset flag on error
        if (xSemaphoreTake(buttonActionMutex, pdMS_TO_TICKS(10)) == pdTRUE)
        {
            buttonActionRunning = false;
            xSemaphoreGive(buttonActionMutex);
        }
        LOG_ERROR("BUTTONS", "Invalid button index: %d", buttonIndex);
        return false;
    }

    // Get configuration for this button
    const RuntimeConfig &config = getRuntimeConfig();

    String actionType, mqttTopic;
    if (isLongPress)
    {
        actionType = config.buttonLongActions[buttonIndex];
        mqttTopic = config.buttonLongMqttTopics[buttonIndex];
    }
    else
    {
        actionType = config.buttonShortActions[buttonIndex];
        mqttTopic = config.buttonShortMqttTopics[buttonIndex];
    }

    // Trigger LED effect immediately (non-blocking)
    triggerButtonLedEffect(buttonIndex, isLongPress);

    // Execute action based on MQTT configuration
    if (mqttTopic.length() > 0)
    {
        // MQTT path: generate content and send via MQTT only
        if (actionType.length() > 0)
        {
            bool success = executeButtonActionDirect(actionType.c_str(), false);

            if (success)
            {
                // Parse message content into header and body
                String message = currentMessage.message;
                int separatorPos = message.indexOf("\n\n");

                String header, body;
                if (separatorPos != -1) {
                    header = message.substring(0, separatorPos);
                    body = message.substring(separatorPos + 2);
                } else {
                    header = actionType.c_str();
                    body = message;
                }

                bool mqttSuccess = publishMQTTMessage(mqttTopic, header, body);

                if (mqttSuccess) {
                    LOG_NOTICE("BUTTONS", "button %d: %s sent over MQTT to %s",
                               buttonIndex + 1, actionType.c_str(), mqttTopic.c_str());
                } else {
                    LOG_ERROR("BUTTONS", "button %d: %s not sent over MQTT to %s",
                              buttonIndex + 1, actionType.c_str(), mqttTopic.c_str());
                }
            }
            // On failure executeButtonActionDirect logged why
        }
    }
    else
    {
        // Local printing path: no MQTT topic set, print directly
        if (actionType.length() > 0)
        {
            bool success = executeButtonActionDirect(actionType.c_str());

            if (success)
            {
                LOG_NOTICE("BUTTONS", "button %d: %s queued to print", buttonIndex + 1, actionType.c_str());
            }
        }
    }

    // Reset running flag
    if (buttonActionMutex != nullptr &&
        xSemaphoreTake(buttonActionMutex, pdMS_TO_TICKS(100)) == pdTRUE)
    {
        buttonActionRunning = false;
        xSemaphoreGive(buttonActionMutex);
    }

    return true;
}

/**
 * @brief Direct execution of button actions without HTTP layer
 */
bool executeButtonActionDirect(const char *actionType, bool shouldSetPrintFlag)
{
    if (!actionType || strlen(actionType) == 0)
    {
        LOG_ERROR("BUTTONS", "Invalid action type: null or empty");
        return false;
    }

    // Skip internet-dependent actions when WiFi is not connected
    if (isAPMode() || WiFi.status() != WL_CONNECTED)
    {
        LOG_WARNING("BUTTONS", "%s skipped: WiFi not connected (status %d)", actionType, (int)WiFi.status());
        return false;
    }

    String actionString = String(actionType);

    // Convert action type string to ContentActionType enum using utility function
    ContentActionType contentAction = stringToActionType(actionString);

    // Get sender information for content generation
    const RuntimeConfig &config = getRuntimeConfig();
    String senderName = (shouldSetPrintFlag == false && config.deviceOwner.length() > 0) ?
                        config.deviceOwner : "";

    // Execute content action directly with button-specific timeout
    ContentActionResult result = executeContentActionWithTimeout(
        contentAction, "", senderName, BUTTON_ACTION_TIMEOUT_MS);

    if (result.success && result.header.length() > 0 && result.body.length() > 0)
    {
        // Format content for local printing (header + body)
        String formattedContent = result.header + "\n\n" + result.body;

        // Set currentMessage content and timestamp (protected by mutex for multi-core safety)
        if (xSemaphoreTake(currentMessageMutex, pdMS_TO_TICKS(100)) == pdTRUE)
        {
            currentMessage.message = formattedContent;
            currentMessage.timestamp = getFormattedDateTime();
            currentMessage.shouldPrintLocally = shouldSetPrintFlag;
            xSemaphoreGive(currentMessageMutex);
            return true;
        }
        else
        {
            LOG_ERROR("BUTTONS", "%s: currentMessage lock not free after 100 ms", actionType);
            return false;
        }
    }
    else
    {
        LOG_ERROR("BUTTONS", "%s: no content generated", actionType);
        return false;
    }
}
