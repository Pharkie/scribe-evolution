// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "LedEffects.h"

#if ENABLE_LEDS

#include <core/logging.h>
#include <core/LogManager.h>
#include <config/config.h>
#include <core/config_loader.h>
#include "effects/EffectRegistry.h"
#include <utils/color_utils.h>
#include <utils/heap_utils.h>
#include <esp_task_wdt.h>

// The strip buffer. FastLED is registered for all MAX_LEDS once, at the first
// begin(), so a later change of LED count needs no new registration.
#define MAX_LEDS 300
CRGB staticLEDs[MAX_LEDS];

LedEffects& LedEffects::getInstance()
{
    static LedEffects instance;
    return instance;
}

LedEffects::LedEffects() : mutex(nullptr),
                           leds(nullptr),
                           ledCount(0),
                           ledPin(0),
                           ledBrightness(0),
                           ledUpdateInterval(0),
                           effectActive(false),
                           currentEffectName(""),
                           lastUpdate(0),
                           targetCycles(1),
                           completedCycles(0),
                           effectColor1(CRGB::Blue),
                           effectColor2(CRGB::Black),
                           effectColor3(CRGB::Black),
                           effectStep(0),
                           effectDirection(1),
                           effectPhase(0.0f),
                           currentEffect(nullptr),
                           effectRegistry(nullptr),
                           fastledInitialized(false),
                           fastledInitPin(-1),
                           initialized(false)
{
    // The mutex is created in begin(), once FreeRTOS is running
}

LedEffects::~LedEffects()
{
    if (currentEffect)
    {
        delete currentEffect;
        currentEffect = nullptr;
    }

    if (effectRegistry)
    {
        delete effectRegistry;
        effectRegistry = nullptr;
    }

    if (mutex != nullptr)
    {
        vSemaphoreDelete(mutex);
        mutex = nullptr;
    }
}

bool LedEffects::begin()
{
    if (initialized)
    {
        return true;
    }

    // Create LED mutex for multi-core protection (must be done in begin(), not constructor)
    mutex = xSemaphoreCreateMutex();
    if (mutex == nullptr)
    {
        LOG_ERROR("LEDS", "Failed to create LED mutex");
        return false;
    }

    initialized = true;

    ManagerLock lock(mutex, "LEDS", 2000);
    if (!lock.isLocked())
    {
        LOG_ERROR("LEDS", "Failed to acquire LED mutex in begin()");
        return false;
    }

    // Load configuration
    const RuntimeConfig &config = getRuntimeConfig();

    // Enable LED eFuse if present (custom PCB only)
#if BOARD_HAS_EFUSES
    pinMode(BOARD_EFUSE_LED_PIN, OUTPUT);
    digitalWrite(BOARD_EFUSE_LED_PIN, HIGH);
#endif

    // The refresh rate is fixed at DEFAULT_LED_REFRESH_RATE (60 Hz)
    return reinitializeInternal(config.ledPin, config.ledCount, config.ledBrightness,
                                config.ledEffects);
}

bool LedEffects::reinitialize(int pin, int count, int brightness,
                              const LedEffectsConfig &effectsConfig)
{
    if (!initialized)
    {
        LOG_ERROR("LEDS", "LedEffects used before begin()");
        return false;
    }

    ManagerLock lock(mutex, "LEDS", 2000);
    if (!lock.isLocked())
    {
        LOG_ERROR("LEDS", "Failed to acquire LED mutex in reinitialize()");
        return false;
    }

    return reinitializeInternal(pin, count, brightness, effectsConfig);
}

bool LedEffects::reinitializeInternal(int pin, int count, int brightness,
                                      const LedEffectsConfig &effectsConfig)
{
    // IMPORTANT: Mutex must already be held by caller!

    // Stop current effect (internal version - mutex already held)
    stopEffectInternal();

    // Validate parameters
    if (count <= 0 || pin < 0)
    {
        LOG_ERROR("LEDS", "Invalid LED configuration: count=%d, pin=%d", count, pin);
        return false;
    }

    if (count > MAX_LEDS)
    {
        LOG_ERROR("LEDS", "LED count %d exceeds maximum %d", count, MAX_LEDS);
        return false;
    }

    // Validate GPIO pin using configuration system
    if (!isSafeGPIO(pin))
    {
        LOG_ERROR("LEDS", "GPIO %d cannot be used for LEDs: %s", pin, getGPIODescription(pin));
        return false;
    }

    // Check if pin changed - FastLED doesn't support changing pins without restart
    if (fastledInitialized && fastledInitPin != pin)
    {
        LOG_ERROR("LEDS", "Cannot change LED pin from %d to %d without reboot", fastledInitPin, pin);
        return false;
    }

    // Store configuration
    ledPin = pin;
    ledCount = count;
    ledBrightness = brightness;
    ledUpdateInterval = 1000 / DEFAULT_LED_REFRESH_RATE; // Convert Hz to milliseconds

    // Use static LED array (avoids ESP32-C3 RMT crash with heap allocation)
    leds = staticLEDs;  // Point to static global array

    // Only initialize FastLED ONCE per pin - calling addLeds multiple times corrupts memory!
    if (!fastledInitialized)
    {
        // Check heap availability BEFORE FastLED allocation
        // FastLED RMT buffer: 96 bytes per LED (24 bits RGB × 4 bytes per RMT bit)
        // Always allocate for MAX_LEDS to avoid reallocation issues
        const size_t fastledBufferSize = MAX_LEDS * 96;
        const size_t safetyMargin = 10240; // 10KB for effects + HTTP

        if (!checkContiguousHeap(fastledBufferSize, safetyMargin, "LEDS", "FastLED init"))
        {
            LOG_ERROR("LEDS", "Maximum LEDs with current fragmentation: %u", ESP.getMaxAllocHeap() / 96);
            return false;
        }

        // FastLED requires GPIO pin as compile-time template parameter
        // Initialize with MAX_LEDS to allow dynamic count changes without reallocation
        #define FASTLED_INIT_CASE(pin) \
            case pin: FastLED.addLeds<WS2812B, pin, GRB>(leds, MAX_LEDS); break;

        switch (ledPin)
        {
        // Common GPIO pins (0-10, 20-21) - available on all ESP32 boards
        FASTLED_INIT_CASE(0)
        FASTLED_INIT_CASE(1)
        FASTLED_INIT_CASE(2)
        FASTLED_INIT_CASE(3)
        FASTLED_INIT_CASE(4)
        FASTLED_INIT_CASE(5)
        FASTLED_INIT_CASE(6)
        FASTLED_INIT_CASE(7)
        FASTLED_INIT_CASE(8)
        FASTLED_INIT_CASE(9)
        FASTLED_INIT_CASE(10)
        FASTLED_INIT_CASE(20)
        FASTLED_INIT_CASE(21)

        // ESP32-S3 additional GPIO pins - only compile for boards with GPIO > 21
        #if BOARD_MAX_GPIO > 21
        FASTLED_INIT_CASE(11)
        FASTLED_INIT_CASE(12)
        FASTLED_INIT_CASE(13)
        FASTLED_INIT_CASE(14)
        FASTLED_INIT_CASE(15)
        FASTLED_INIT_CASE(16)
        FASTLED_INIT_CASE(17)
        FASTLED_INIT_CASE(18)
        FASTLED_INIT_CASE(33)
        FASTLED_INIT_CASE(34)
        FASTLED_INIT_CASE(35)
        FASTLED_INIT_CASE(36)
        FASTLED_INIT_CASE(37)
        FASTLED_INIT_CASE(38)
        FASTLED_INIT_CASE(39)
        FASTLED_INIT_CASE(40)
        FASTLED_INIT_CASE(41)
        FASTLED_INIT_CASE(42)
        FASTLED_INIT_CASE(43)
        FASTLED_INIT_CASE(44)
        FASTLED_INIT_CASE(47)
        FASTLED_INIT_CASE(48)
        #endif

        default:
            LOG_ERROR("LEDS", "GPIO %d not implemented in FastLED switch (this is a code bug)", ledPin);
            return false;
        }

        #undef FASTLED_INIT_CASE

        fastledInitialized = true;
        fastledInitPin = ledPin;
    }

    // Update brightness and clear LEDs
    FastLED.setBrightness(ledBrightness);

    // Clear entire buffer (MAX_LEDS) to ensure no stale data
    fill_solid(leds, MAX_LEDS, CRGB::Black);

    // Feed watchdog before potentially slow FastLED.show() operation
    esp_task_wdt_reset();
    FastLED.show();

    // Create or update effect registry
    if (effectRegistry)
    {
        effectRegistry->updateConfig(effectsConfig);
    }
    else
    {
        effectRegistry = new EffectRegistry(effectsConfig);
    }

    return true;
}

void LedEffects::update()
{
    if (!initialized)
    {
        // Not initialized yet - silently return (this is called every loop iteration)
        return;
    }

    // Try to acquire LED mutex (non-blocking to prevent loop delays)
    ManagerLock lock(mutex, "LEDS", 100);
    if (!lock.isLocked())
    {
        return;
    }

    // Validate effect state before proceeding
    if (!effectActive || !currentEffect || !leds)
    {
        return;
    }

    // Validate LED count
    if (ledCount <= 0 || ledCount > 300)
    {
        LOG_ERROR("LEDS", "ledCount %d out of range, effect stopped", ledCount);
        stopEffectInternal();
        return;
    }

    unsigned long now = millis();

    // Check if it's time to update
    if (now - lastUpdate < ledUpdateInterval)
    {
        return;
    }

    lastUpdate = now;

    // Update the current effect
    bool shouldContinue = currentEffect->update(leds, ledCount, effectStep, effectDirection,
                                                effectPhase, effectColor1, effectColor2, effectColor3,
                                                completedCycles);

    // Check if cycle-based effect is complete (when target cycles > 0)
    if (targetCycles > 0 && completedCycles >= targetCycles)
    {
        LOG_NOTICE("LEDS", "effect %s done after %d cycles", currentEffectName.c_str(), completedCycles);
        stopEffectInternal();
        return;
    }

    // Feed watchdog before potentially slow FastLED.show() operation
    esp_task_wdt_reset();

    // Show the updated LEDs
    FastLED.show();
}

bool LedEffects::startEffectCycles(const String &effectName, int cycles,
                                   CRGB color1, CRGB color2, CRGB color3)
{
    if (!initialized)
    {
        LOG_ERROR("LEDS", "LedEffects used before begin()");
        return false;
    }

    ManagerLock lock(mutex, "LEDS", 1000);
    if (!lock.isLocked())
    {
        LOG_ERROR("LEDS", "Failed to acquire LED mutex in startEffectCycles()");
        return false;
    }

    if (!effectRegistry || !effectRegistry->isValidEffect(effectName))
    {
        LOG_WARNING("LEDS", "Unknown effect name: %s", effectName.c_str());
        return false;
    }

    // Stop current effect (internal - mutex already held)
    stopEffectInternal();

    // Create new effect
    currentEffect = effectRegistry->createEffect(effectName);
    if (!currentEffect)
    {
        return false;
    }

    // Initialize effect if needed
    currentEffect->initialize(ledCount);

    // Set effect parameters
    currentEffectName = effectName;
    effectColor1 = color1;
    effectColor2 = color2;
    effectColor3 = color3;
    effectActive = true;
    targetCycles = cycles;
    completedCycles = 0;

    // Reset effect state
    effectStep = 0;
    effectDirection = 1;
    effectPhase = 0.0f;

    LOG_NOTICE("LEDS", "effect %s started: %d cycles, %d LEDs on GPIO %d",
               effectName.c_str(), cycles, ledCount, ledPin);

    return true;
}

bool LedEffects::startEffectCyclesAuto(const String &effectName, int cycles)
{
    if (!initialized)
    {
        LOG_ERROR("LEDS", "LedEffects used before begin()");
        return false;
    }

    // Get colors from registry first (no lock needed for read-only operation)
    String h1, h2, h3;
    {
        ManagerLock lock(mutex, "LEDS", 1000);
        if (!lock.isLocked())
        {
            LOG_ERROR("LEDS", "Failed to acquire LED mutex in startEffectCyclesAuto()");
            return false;
        }

        // Use autonomous per-effect default colors from registry
        if (!effectRegistry)
        {
            LOG_WARNING("LEDS", "Effect registry not initialized");
            return false;
        }

        effectRegistry->getDefaultColorsHex(effectName, h1, h2, h3);
    } // Lock released here

    // Convert to CRGB (fallbacks if strings are empty)
    CRGB c1 = CRGB::Blue;
    CRGB c2 = CRGB::Black;
    CRGB c3 = CRGB::Black;

    // Convert only when hex provided; otherwise keep sensible defaults
    if (h1.length() > 0)
    {
        c1 = hexToRgb(h1);
    }
    if (h2.length() > 0)
    {
        c2 = hexToRgb(h2);
    }
    if (h3.length() > 0)
    {
        c3 = hexToRgb(h3);
    }

    // startEffectCycles will acquire its own lock
    return startEffectCycles(effectName, cycles, c1, c2, c3);
}

void LedEffects::stopEffect()
{
    if (!initialized)
    {
        LOG_ERROR("LEDS", "LedEffects used before begin()");
        return;
    }

    ManagerLock lock(mutex, "LEDS", 1000);
    if (!lock.isLocked())
    {
        LOG_ERROR("LEDS", "Failed to acquire LED mutex in stopEffect()");
        return;
    }

    stopEffectInternal();
}

void LedEffects::stopEffectInternal()
{
    // IMPORTANT: Mutex must already be held by caller!

    if (currentEffect)
    {
        delete currentEffect;
        currentEffect = nullptr;
    }

    effectActive = false;
    currentEffectName = "";

    // Clear all LEDs
    if (leds && ledCount > 0)
    {
        fill_solid(leds, ledCount, CRGB::Black);

        // Feed watchdog before potentially slow FastLED.show() operation
        esp_task_wdt_reset();
        FastLED.show();
    }
}

bool LedEffects::isEffectRunning() const
{
    if (!initialized)
    {
        return false;
    }

    // Const method can't acquire mutex in typical pattern, but for simple bool read it's atomic enough
    // On ESP32, aligned 32-bit reads are atomic
    return effectActive;
}

void LedEffects::updateEffectConfig(const LedEffectsConfig &newConfig)
{
    if (!initialized)
    {
        LOG_ERROR("LEDS", "LedEffects used before begin()");
        return;
    }

    ManagerLock lock(mutex, "LEDS", 1000);
    if (!lock.isLocked())
    {
        LOG_ERROR("LEDS", "Failed to acquire LED mutex in updateEffectConfig()");
        return;
    }

    if (effectRegistry)
    {
        effectRegistry->updateConfig(newConfig);
    }
}

#endif // ENABLE_LEDS
