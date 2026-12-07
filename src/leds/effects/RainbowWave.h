// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef RAINBOW_WAVE_H
#define RAINBOW_WAVE_H

#include "EffectBase.h"

#if ENABLE_LEDS

/**
 * @brief Rainbow wave effect that cycles through the color spectrum
 * Creates a moving rainbow pattern across the LED strip
 *
 * Parameters semantics:
 * - speed (1..100): phase increment per frame (larger = faster).
 * - intensity (1..100): hue step (wave density) mapping; higher = shorter waves.
 * - cycles: one cycle = 0..255 hue traversal; includes 1s fade-in at start, ~1s fade-out near end.
 */
class RainbowWave : public EffectBase
{
public:
    /**
     * @brief Constructor
     * @param config Configuration for the rainbow effect
     */
    RainbowWave(const RainbowConfig &config);

    /**
     * @brief Update the rainbow wave effect
     */
    bool update(CRGB *leds, int ledCount, int &effectStep, int &effectDirection,
                float &effectPhase, CRGB color1, CRGB color2, CRGB color3,
                int &completedCycles) override;

    /**
     * @brief Reset effect state
     */
    void reset() override;

    /**
     * @brief Get effect name
     */
    String getName() const override { return "rainbow"; }

    /**
     * @brief Get effect name
     */

private:
    RainbowConfig config; // Store the autonomous configuration
    unsigned long startMillis = 0; // For fade-in timing

    /**
     * @brief Convert hue to RGB color (color wheel function)
     * @param wheelPos Position on the color wheel (0-255)
     * @return CRGB color
     */
    CRGB wheel(byte wheelPos);
};

#endif // ENABLE_LEDS
#endif // RAINBOW_WAVE_H
