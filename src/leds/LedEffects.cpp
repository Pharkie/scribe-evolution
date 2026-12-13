// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#include "LedEffects.h"

#include <core/logging.h>
#include <core/LogManager.h>
#include <config/config.h>
#include <core/config_loader.h>
#include "effects/EffectRegistry.h"
#include "LedOutput.h"
#include <utils/color_utils.h>
#include <utils/heap_utils.h>

// The strip's pixels. LedOutput is set up for the configured count only
// (its RMT buffer, ledRmtBytesPerLed each, is the cost that matters); the
// array is sized for the most the settings allow.
#define MAX_LEDS 300
static CRGB staticLEDs[MAX_LEDS];

LedEffects& LedEffects::getInstance()
{
    static LedEffects instance;
    return instance;
}

LedEffects::LedEffects() : mutex(nullptr),
                           initialized(false),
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
                           powerCycling(false)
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

    // Strip power stays off until the strip is registered (R6 holds EN low
    // through reset; from here the firmware drives it)
    pinMode(BOARD_EFUSE_LED_PIN, OUTPUT);
    digitalWrite(BOARD_EFUSE_LED_PIN, LOW);

    const unsigned freeBeforeK = ESP.getFreeHeap() / 1024;
    const unsigned largestBeforeK = ESP.getMaxAllocHeap() / 1024;
    const RuntimeConfig &config = getRuntimeConfig();

    {
        ManagerLock lock(mutex, "LEDS", 2000);
        if (!lock.isLocked())
        {
            LOG_ERROR("LEDS", "Failed to acquire LED mutex in begin()");
            return false;
        }

        if (!reinitializeInternal(config.ledPin, config.ledCount, config.ledBrightness,
                                  config.ledEffects))
        {
            LOG_ERROR("LEDS", "strip not started: LED eFuse left off");
            return false;
        }
    }

    // Power the strip, let the rail settle, then clear whatever the LEDs
    // latched at power-up.
    digitalWrite(BOARD_EFUSE_LED_PIN, HIGH);
    delay(ledEfuseSettleMs);
    {
        ManagerLock lock(mutex, "LEDS", 2000);
        if (!lock.isLocked())
        {
            LOG_ERROR("LEDS", "Failed to acquire LED mutex in begin()");
            return false;
        }
        fill_solid(leds, ledCount, CRGB::Black);
        if (!ledShowAll())
        {
            LOG_WARNING("LEDS", "first strip frame skipped: LED output busy");
        }
    }

    LOG_NOTICE("LEDS", "strip ready: %d LEDs on GPIO %d, heap %uK free (%uK before), %uK largest (%uK before)",
               ledCount, ledPin, (unsigned)(ESP.getFreeHeap() / 1024), freeBeforeK,
               (unsigned)(ESP.getMaxAllocHeap() / 1024), largestBeforeK);
    return true;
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

    // Only begin() registers the strip, since only it switches the strip's
    // power on (with a wait no lock may span)
    if (leds == nullptr)
    {
        LOG_WARNING("LEDS", "strip did not start at boot: LED settings apply after a reboot");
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

    if (leds != nullptr)
    {
        // Registered already: LedOutput sized the RMT buffer for this pin
        // and count and never grows it
        if (pin != ledPin || count != ledCount)
        {
            LOG_WARNING("LEDS", "strip change to %d LEDs on GPIO %d applies after a reboot (now %d on GPIO %d)",
                        count, pin, ledCount, ledPin);
            return false;
        }
    }
    else
    {
        // The RMT buffer is one block, allocated by ledOutputBeginStrip()
        const size_t rmtBufferBytes = (size_t)count * ledRmtBytesPerLed;
        const size_t safetyMargin = 10240; // 10KB for effects + HTTP

        if (!checkContiguousHeap(rmtBufferBytes, safetyMargin, "LEDS", "strip RMT buffer"))
        {
            return false;
        }

        if (!ledOutputBeginStrip(pin, staticLEDs, count))
        {
            return false;
        }

        leds = staticLEDs;
        ledPin = pin;
        ledCount = count;
    }

    if (!activeMap.parse(getRuntimeConfig().ledMap.c_str(), count)) return false;
    ledBrightness = brightness;
    ledUpdateInterval = 1000 / DEFAULT_LED_REFRESH_RATE; // Convert Hz to milliseconds
    if (!ledOutputConfigureStrip(ledBrightness, activeMap)) return false;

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

    unsigned long now = millis();

    // Check if it's time to update
    if (now - lastUpdate < ledUpdateInterval)
    {
        return;
    }

    lastUpdate = now;

    // Update the current effect
    bool frameChanged = currentEffect->update(leds + effectRange.first, effectRange.count, effectStep, effectDirection,
                                              effectPhase, effectColor1, effectColor2, effectColor3,
                                              completedCycles);

    // Check if cycle-based effect is complete (when target cycles > 0)
    if (targetCycles > 0 && completedCycles >= targetCycles)
    {
        LOG_NOTICE("LEDS", "effect %s done after %d cycles", currentEffectName.c_str(), completedCycles);
        stopEffectInternal();
        return;
    }

    // An effect that drew nothing new sends nothing; a frame skipped
    // because the output was busy is replaced by the next one drawn
    if (frameChanged)
    {
        ledShowAll();
    }
}

bool LedEffects::startEffectCycles(const String &effectName, int cycles,
                                   CRGB color1, CRGB color2, CRGB color3, LedRegions::Region region,
                                   const LedRegions::Map *preview)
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

    if (powerCycling)
    {
        LOG_WARNING("LEDS", "effect %s not started: strip power is cycling", effectName.c_str());
        return false;
    }

    if (preview && preview->count != ledCount) return false;
    const auto target = (preview ? *preview : activeMap).get(region);
    if (target.count == 0) return false;

    // Stop current effect (internal - mutex already held)
    stopEffectInternal();

    // Create new effect
    currentEffect = effectRegistry->createEffect(effectName);
    if (!currentEffect)
    {
        return false;
    }

    // Initialize effect if needed
    effectRange = target;
    currentEffect->initialize(effectRange.count);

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
               effectName.c_str(), cycles, effectRange.count, ledPin);

    return true;
}

bool LedEffects::startEffectCyclesAuto(const String &effectName, int cycles, LedRegions::Region region)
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
    return startEffectCycles(effectName, cycles, c1, c2, c3, region);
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
    if (leds != nullptr)
    {
        fill_solid(leds, ledCount, CRGB::Black);
        if (!ledShowAll())
        {
            LOG_WARNING("LEDS", "strip not cleared: LED output busy for %lu ms", ledOutputLockTimeoutMs);
        }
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

bool LedEffects::powerCycle()
{
    if (!initialized || leds == nullptr)
    {
        LOG_ERROR("LEDS", "strip power cycle asked for before the strip started");
        return false;
    }

    {
        ManagerLock lock(mutex, "LEDS", 1000);
        if (!lock.isLocked())
        {
            LOG_ERROR("LEDS", "Failed to acquire LED mutex in powerCycle()");
            return false;
        }
        stopEffectInternal();
        powerCycling = true;
    }

    // No lock across the waits. EN low also clears a latched TPS259230
    // (TI SLVSCV0B: toggle EN/UVLO from high to low).
    digitalWrite(BOARD_EFUSE_LED_PIN, LOW);
    delay(ledEfuseOffMs);
    digitalWrite(BOARD_EFUSE_LED_PIN, HIGH);
    delay(ledEfuseSettleMs);

    ManagerLock lock(mutex, "LEDS", 1000);
    if (!lock.isLocked())
    {
        LOG_ERROR("LEDS", "Failed to acquire LED mutex in powerCycle(): effects stay blocked");
        return false;
    }
    // A freshly powered strip shows whatever it latched: clear it
    fill_solid(leds, ledCount, CRGB::Black);
    ledShowAll();
    powerCycling = false;

    LOG_NOTICE("LEDS", "strip power cycled: eFuse off %lu ms", ledEfuseOffMs);
    return true;
}
