// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "hardware_buttons.h"
#include <content/content_handlers.h>
#include <utils/content_actions.h>
#include <core/worker.h>
#include <core/system_health.h>
#include <config/config.h>
#include <core/config_loader.h>
#include <core/shared_types.h>
#include <core/network.h>
#include <core/mqtt_handler.h>
#include <core/print_receipts.h>
#include <utils/time_utils.h>
#include <ArduinoJson.h>
#include <esp_task_wdt.h>
#include <WiFi.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <freertos/semphr.h>

#include <leds/LedEffects.h>
#include <leds/LedOutput.h>

// No allocation, I/O or network work while recording a gesture.
static ButtonEventHistory history = {};
static portMUX_TYPE eventMux = portMUX_INITIALIZER_UNLOCKED;

static void recordButtonEvent(int buttonIndex, bool longPress)
{
    const uint32_t now = millis();
    portENTER_CRITICAL(&eventMux);
    history.events[history.next] = {++history.sequence, now, (uint8_t)(buttonIndex + 1), longPress};
    history.next = (history.next + 1) % 16;
    if (history.count < 16) ++history.count;
    portEXIT_CRITICAL(&eventMux);
}

void readButtonEvents(ButtonEventHistory &snapshot)
{
    portENTER_CRITICAL(&eventMux);
    snapshot = history;
    portEXIT_CRITICAL(&eventMux);
}

// Thread-safe action tracking with mutex protection
static volatile bool buttonActionRunning = false;
static SemaphoreHandle_t buttonActionMutex = nullptr;

// Action timeout configuration

// Forward declarations
static void sendButtonActionOverMqtt(int buttonIndex, const String &actionType, const String &topic);
static void queueLocalButtonAction(int buttonIndex, const String &actionType);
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
        pinMode(gpio, buttonActiveLow ? INPUT_PULLUP : INPUT_PULLDOWN);
    }

    // All pull resistors can settle together before the first sample.
    delay(10);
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
    uint8_t held = 0;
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

        if (buttonStates[i].pressed) held |= 1u << i;
        buttonStates[i].lastState = reading;
    }
    ledOutputHeldButtons(held);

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

    if (actionType == "AGENT_EVENT")
    {
        if (mqttTopic.isEmpty()) recordButtonEvent(buttonIndex, isLongPress);
    }
    else if (actionType.length() > 0)
    {
        if (mqttTopic.length() > 0)
        {
            sendButtonActionOverMqtt(buttonIndex, actionType, mqttTopic);
        }
        else
        {
            queueLocalButtonAction(buttonIndex, actionType);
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

// Actions built from what is on the device: they work offline and in setup mode
static bool isOfflineAction(ContentActionType action)
{
    switch (action)
    {
    case ContentActionType::MEMO1:
    case ContentActionType::MEMO2:
    case ContentActionType::MEMO3:
    case ContentActionType::MEMO4:
    case ContentActionType::RIDDLE:
    case ContentActionType::POKE:
    case ContentActionType::CHARACTER_TEST:
        return true;
    default:
        return false;
    }
}

/**
 * @brief A button that prints here. Offline actions (memos, riddle, poke,
 * character test) are built on loop and go straight to the print queue, so
 * they never wait behind the worker. Online actions are a worker job: loop
 * never waits on the internet. A full work queue flashes the strip red.
 */
static void queueLocalButtonAction(int buttonIndex, const String &actionType)
{
    ContentActionType contentAction = stringToActionType(actionType);
    if (contentAction == ContentActionType::UNKNOWN)
    {
        LOG_ERROR("BUTTONS", "Unknown action '%s'", actionType.c_str());
        return;
    }

    if (isOfflineAction(contentAction))
    {
        ContentActionResult result = executeContentAction(contentAction);
        if (!result.success)
        {
            LOG_ERROR("BUTTONS", "%s: no content generated: %s", actionType.c_str(), result.errorMessage.c_str());
            return;
        }
        if (queueContentForPrinting(result, PrintSource::BUTTON))
        {
            LOG_NOTICE("BUTTONS", "button %d: %s queued to print", buttonIndex + 1, actionType.c_str());
        }
        else
        {
            // The error itself, full queue or no memory, is already logged
            LOG_WARNING("BUTTONS", "button %d: %s not printed", buttonIndex + 1, actionType.c_str());
        }
        return;
    }

    if (isAPMode() || WiFi.status() != WL_CONNECTED)
    {
        LOG_WARNING("BUTTONS", "%s skipped: WiFi not connected (status %d)", actionType.c_str(), (int)WiFi.status());
        return;
    }

    if (submitPrintJob(contentAction, PrintSource::BUTTON))
    {
        LOG_NOTICE("BUTTONS", "button %d: %s queued for the worker", buttonIndex + 1, actionType.c_str());
        return;
    }

    // submitPrintJob logged why; show it on the strip (not started in safe mode)
    LOG_WARNING("BUTTONS", "button %d: %s refused: work queue full", buttonIndex + 1, actionType.c_str());
    if (!isSafeMode())
    {
        ledEffects().startEffectCycles("pulse", 1, CRGB::Red);
    }
}

/**
 * @brief A button bound to an MQTT topic: one worker job generates the
 * content (offline actions too) and publishes it, so loop never waits on the
 * internet or the broker. A full work queue flashes the strip red. With
 * receipts on, a press dropped here is listed with the sent slips as not sent.
 * Loop may call PrintReceipts::notGenerated: besides two short spinlocks, its
 * only wait is for the time zone mutex (100 ms at most), held just for ezTime's
 * arithmetic, never across NTP.
 */
static void sendButtonActionOverMqtt(int buttonIndex, const String &actionType, const String &topic)
{
    ContentActionType contentAction = stringToActionType(actionType);
    if (contentAction == ContentActionType::UNKNOWN)
    {
        LOG_ERROR("BUTTONS", "Unknown action '%s'", actionType.c_str());
        return;
    }

    if (isAPMode() || WiFi.status() != WL_CONNECTED)
    {
        LOG_WARNING("BUTTONS", "%s to %s skipped: WiFi not connected (status %d)", actionType.c_str(),
                    topic.c_str(), (int)WiFi.status());
        if constexpr (mqttReceiptsEnabled)
        {
            PrintReceipts::notGenerated(topic, actionTypeToString(contentAction), buttonIndex + 1);
        }
        return;
    }

    if (submitMqttJob(contentAction, topic, buttonIndex + 1))
    {
        LOG_NOTICE("BUTTONS", "button %d: %s for %s queued for the worker", buttonIndex + 1, actionType.c_str(),
                   topic.c_str());
        return;
    }

    // submitMqttJob logged why; show it on the strip (not started in safe mode)
    LOG_WARNING("BUTTONS", "button %d: %s for %s refused: work queue full", buttonIndex + 1, actionType.c_str(),
                topic.c_str());
    if constexpr (mqttReceiptsEnabled)
    {
        PrintReceipts::notGenerated(topic, actionTypeToString(contentAction), buttonIndex + 1);
    }
    if (!isSafeMode())
    {
        ledEffects().startEffectCycles("pulse", 1, CRGB::Red);
    }
}
