/**
 * @file KnightRider.h
 * @brief Knight Rider scanning LED effect
 * @author Adam Knowles
 * @date 2025
 * @copyright Copyright (c) 2025 Adam Knowles. All rights reserved.
 * @license Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International
 */

#ifndef KNIGHT_RIDER_H
#define KNIGHT_RIDER_H

#include <config/config.h>

#if ENABLE_LEDS

#include "EffectBase.h"

/**
 * @brief Knight Rider scanning effect with glowing block
 *
 * Timing behavior (LED-count independent):
 * - speed=100: 1 second per cycle (fast scan)
 * - speed=1: 5 seconds per cycle (slow scan)
 * - Linear interpolation between endpoints
 *
 * Parameters semantics:
 * - speed (1..100): scan rate (higher = faster, 100->1sec, 1->5sec per cycle)
 * - cycles: number of complete round trips (one cycle = right->left->right)
 *
 * Visual characteristics:
 * - Block width: ~33% of strip length (ledCount / 3)
 * - Intensity profile: quadratic falloff from center (smooth edges)
 * - Smooth bounce at edges (instant direction reversal)
 */
class KnightRider : public EffectBase
{
public:
    /**
     * @brief Constructor
     * @param config Configuration for the knight rider effect
     */
    KnightRider(const KnightRiderConfig &config);

    /**
     * @brief Update the knight rider effect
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
    String getName() const override { return "knight_rider"; }

private:
    KnightRiderConfig config;

    float position = 0.0f;         // Current center position of the block (fractional LED index)
    int direction = 1;             // +1 (scanning forward/left) or -1 (scanning back/right)
    float stepAccumulator = 0.0f;  // Fractional step accumulator for smooth speed
    bool returningScan = false;    // True when on the return sweep (right-bound)

    void clearAllLEDs(CRGB *leds, int ledCount);
};

#endif // ENABLE_LEDS
#endif // KNIGHT_RIDER_H
