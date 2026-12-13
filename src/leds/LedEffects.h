// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef LED_EFFECTS_NEW_H
#define LED_EFFECTS_NEW_H

#include <config/config.h>

#include <Arduino.h>
#include <FastLED.h>
#include "LedRegions.h"
#include <freertos/FreeRTOS.h>
#include <freertos/semphr.h>
#include <core/ManagerLock.h>

// Forward declarations
class EffectBase;
class EffectRegistry;

/**
 * @brief Thread-safe LED effects manager using modular effect system
 *
 * Thread-safe for multi-core ESP32-S3 operation using RAII locking:
 * - Public methods acquire mutex using ManagerLock (RAII)
 * - Internal methods assume mutex is already held by caller
 * - Prevents concurrent access from Core 0 (main loop) and Core 1 (web handlers)
 * - The pixel array and effects are not thread-safe; this wrapper protects them
 */
class LedEffects
{
public:
    /**
     * @brief Get singleton instance
     * @return Reference to the singleton LedEffects instance
     */
    static LedEffects& getInstance();

    /**
     * @brief Register the strip (sized to the configured LED count), switch
     * its eFuse on and clear it. Must be called in setup() before using any
     * effects, after StatusLed::begin(). On failure the eFuse stays off.
     * @return true if initialization successful, false otherwise
     */
    bool begin();

    /**
     * @brief Reinitialize LED strip with new configuration
     * Used when LED settings are changed at runtime. Brightness and effect
     * settings apply at once; a new pin or LED count applies after a reboot
     * (LedOutput never grows the strip's RMT buffer), and returns false.
     * @param pin GPIO pin for LED strip data
     * @param count Number of LEDs in the strip
     * @param brightness LED brightness (0-255)
     * @param effectsConfig Autonomous configuration for all effects
     * @return true if reinitialization successful, false otherwise
     * @note Refresh rate is hardcoded to 60 Hz (see DEFAULT_LED_REFRESH_RATE in led_config.h)
     */
    bool reinitialize(int pin, int count, int brightness,
                      const LedEffectsConfig &effectsConfig);

    /**
     * @brief Update the current effect - call this in the main loop
     * This method is non-blocking and handles timing internally
     */
    void update();

    /**
     * @brief Start a new LED effect (cycle-based)
     * @param effectName Name of the effect (case-insensitive)
     * @param cycles Number of cycles/sequences to run (0 = infinite)
     * @param color1 Primary color for the effect (default: blue)
     * @param color2 Secondary color for the effect (default: black/off)
     * @param color3 Tertiary color for the effect (default: black/off)
     * @return true if effect started successfully, false if unknown effect
     */
    bool startEffectCycles(const String &effectName, int cycles = 0,
                           CRGB color1 = CRGB::Blue, CRGB color2 = CRGB::Black, CRGB color3 = CRGB::Black,
                           LedRegions::Region region = LedRegions::Region::All,
                           const LedRegions::Map *preview = nullptr);

    /**
     * @brief Start a new LED effect using autonomous default colors from configuration
     * @param effectName Name of the effect (case-insensitive)
     * @param cycles Number of cycles/sequences to run (0 = infinite)
     * @return true if effect started successfully, false if unknown effect
     */
    bool startEffectCyclesAuto(const String &effectName, int cycles,
                               LedRegions::Region region = LedRegions::Region::All);

    /**
     * @brief Stop the current effect and turn off all LEDs
     */
    void stopEffect();

    /**
     * @brief Check if an effect is currently running
     * @return true if an effect is active, false otherwise
     */
    int activeCount() const { return ledCount; }
    bool isEffectRunning() const;

    /**
     * @brief Temporarily update effect configuration for playground use
     * @param newConfig New effects configuration to use
     */
    void updateEffectConfig(const LedEffectsConfig &newConfig);

    /**
     * @brief Switch the strip's 5 V off and on again (eFuse EN low for
     * ledEfuseOffMs), which also clears a latched TPS259230 after an
     * overload. Stops the running effect. Blocks for about 120 ms, so call
     * it from loop or a worker task, not from a web handler.
     * @return false if the LEDs were busy or never started
     */
    bool powerCycle();

private:
    // Private constructor for singleton pattern
    LedEffects();

    // Private destructor
    ~LedEffects();

    // Prevent copying
    LedEffects(const LedEffects&) = delete;
    LedEffects& operator=(const LedEffects&) = delete;

    // Thread synchronization
    SemaphoreHandle_t mutex;
    bool initialized;

    // The strip's pixels; null until the strip is registered (once per boot)
    CRGB *leds;

    // Runtime LED configuration
    int ledCount;
    int ledPin;
    int ledBrightness;
    unsigned long ledUpdateInterval;

    // Effect state variables
    LedRegions::Map activeMap;
    LedRegions::Range effectRange{0, 0};
    bool effectActive;
    String currentEffectName;
    unsigned long lastUpdate;

    // Cycle tracking
    int targetCycles;    // Number of cycles to complete
    int completedCycles; // Number of cycles completed so far

    // Effect parameters
    CRGB effectColor1;
    CRGB effectColor2;
    CRGB effectColor3;

    // Effect-specific state variables (passed to effects)
    int effectStep;
    int effectDirection;
    float effectPhase;

    // Modular effect system
    EffectBase *currentEffect;
    EffectRegistry *effectRegistry;

    // True while powerCycle() has the strip's power off; no effect may start
    bool powerCycling;

    // Internal methods - MUST be called with mutex already held
    bool reinitializeInternal(int pin, int count, int brightness,
                              const LedEffectsConfig &effectsConfig);
    void stopEffectInternal();
};

// Shorthand for LedEffects::getInstance()
inline LedEffects& ledEffects() {
    return LedEffects::getInstance();
}

#endif // LED_EFFECTS_NEW_H
