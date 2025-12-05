/**
 * @file KnightRider.cpp
 * @brief Implementation of Knight Rider scanning LED effect
 * @author Adam Knowles
 * @date 2025
 * @copyright Copyright (c) 2025 Adam Knowles. All rights reserved.
 * @license Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International
 */

#include "KnightRider.h"

#if ENABLE_LEDS

#include <core/logging.h>
#include <config/config.h>
#include <core/led_config.h>

KnightRider::KnightRider(const KnightRiderConfig &config)
    : config(config), position(0.0f), direction(1), stepAccumulator(0.0f), returningScan(false)
{
    initTiming(); // Initialize base class timing
}

bool KnightRider::update(CRGB *leds, int ledCount, int &effectStep, int &effectDirection,
                         float &effectPhase, CRGB color1, CRGB color2, CRGB color3,
                         int &completedCycles)
{
    // Calculate delta time for frame-rate independence
    float deltaTime = calculateDeltaTime();

    clearAllLEDs(leds, ledCount);

    // Calculate block dimensions
    // Block width is ~33% of strip (ledCount / 3), half-width for falloff calculation
    float halfWidth = max(1.0f, (float)ledCount / 6.0f);

    // Time-based movement: speed=100->1sec, speed=1->5sec per full cycle (round trip)
    // A full cycle = 2 * ledCount steps (right->left->right)
    float cycleSeconds = speedToCycleSeconds(config.speed);
    float totalSteps = (float)(ledCount - 1) * 2.0f; // Round trip distance
    float stepsPerSecond = totalSteps / cycleSeconds;
    float stepsThisFrame = stepsPerSecond * deltaTime;

    // Accumulate movement
    stepAccumulator += stepsThisFrame;
    while (stepAccumulator >= 1.0f)
    {
        position += (float)direction;
        stepAccumulator -= 1.0f;

        // Check boundaries and handle bouncing
        if (direction == 1 && position >= (float)(ledCount - 1))
        {
            // Reached left edge - bounce back
            position = (float)(ledCount - 1);
            direction = -1;
            returningScan = true;
        }
        else if (direction == -1 && position <= 0.0f)
        {
            // Returned to right edge - cycle complete
            position = 0.0f;
            direction = 1;
            returningScan = false;
            completedCycles++;
            stepAccumulator = 0.0f;
            LOG_VERBOSE("LEDS", "Knight Rider completed cycle %d", completedCycles);
        }
    }

    // Render the glowing block with quadratic intensity falloff
    for (int i = 0; i < ledCount; i++)
    {
        float distance = fabs((float)i - position);

        // Quadratic falloff: intensity = max(0, 1 - (distance/halfWidth)^2)
        // This gives a smooth bell curve without expensive exp() calls
        float normalizedDist = distance / halfWidth;
        float intensity = 1.0f - (normalizedDist * normalizedDist);

        if (intensity > 0.0f)
        {
            // Scale intensity to 0-255 range and apply to color
            uint8_t scale = (uint8_t)(intensity * 255.0f);
            CRGB ledColor = color1;
            nscale8x3_video(ledColor.r, ledColor.g, ledColor.b, scale);
            leds[i] = ledColor;
        }
    }

    return true; // Continue running (manager decides when to stop)
}

void KnightRider::reset()
{
    EffectBase::reset();
    position = 0.0f;
    direction = 1;
    stepAccumulator = 0.0f;
    returningScan = false;
}

void KnightRider::clearAllLEDs(CRGB *leds, int ledCount)
{
    for (int i = 0; i < ledCount; i++)
    {
        leds[i] = CRGB::Black;
    }
}

#endif // ENABLE_LEDS
