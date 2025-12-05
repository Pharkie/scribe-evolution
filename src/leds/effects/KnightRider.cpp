/**
 * @file KnightRider.cpp
 * @brief Implementation of Knight Rider scanning LED effect with spring easing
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
    : config(config), sweepProgress(0.0f), sweepDirection(1)
{
    initTiming(); // Initialize base class timing
}

float KnightRider::easeInOutSine(float t)
{
    // ease-in-out-sine: breathing motion (slow at edges, fast in middle)
    // t=0: slow start (like beginning inhale)
    // t=0.5: fastest (middle of sweep)
    // t=1: slow end (like completing exhale)
    return -(cos(PI * t) - 1.0f) / 2.0f;
}

bool KnightRider::update(CRGB *leds, int ledCount, int &effectStep, int &effectDirection,
                         float &effectPhase, CRGB color1, CRGB color2, CRGB color3,
                         int &completedCycles)
{
    // Calculate delta time for frame-rate independence
    float deltaTime = calculateDeltaTime();

    clearAllLEDs(leds, ledCount);

    // Calculate sweep timing
    // One full cycle = 2 sweeps (right->left + left->right)
    float cycleSeconds = speedToCycleSeconds(config.speed);
    float sweepSeconds = cycleSeconds / 2.0f;  // Each sweep is half a cycle
    float progressPerSecond = 1.0f / sweepSeconds;

    // Advance progress (linear in time - easing applied when mapping to position)
    sweepProgress += progressPerSecond * deltaTime;

    // Check sweep completion
    if (sweepProgress >= 1.0f)
    {
        sweepProgress = 0.0f;
        sweepDirection *= -1;  // Reverse direction

        if (sweepDirection == 1)
        {
            // Completed full cycle (back at starting position)
            completedCycles++;
            LOG_VERBOSE("LEDS", "Knight Rider completed cycle %d", completedCycles);
        }
    }

    // Apply easing to get smooth position (sine never overshoots, no clamping needed)
    float easedProgress = easeInOutSine(sweepProgress);

    // Map eased progress to LED position based on sweep direction
    float position;
    if (sweepDirection == 1)
    {
        // First sweep: right to left (position 0 -> ledCount-1)
        position = easedProgress * (float)(ledCount - 1);
    }
    else
    {
        // Return sweep: left to right (position ledCount-1 -> 0)
        position = (1.0f - easedProgress) * (float)(ledCount - 1);
    }

    // Calculate dynamic block width with edge compression
    // Intensity 1-100 maps to block width: narrow (ledCount/12) to wide (ledCount/3)
    float minHalfWidth = max(1.0f, (float)ledCount / 12.0f);
    float maxHalfWidth = max(2.0f, (float)ledCount / 3.0f);
    float widthFactor = (float)(config.intensity - 1) / 99.0f;  // 0-1
    float baseHalfWidth = minHalfWidth + widthFactor * (maxHalfWidth - minHalfWidth);

    // Compression: full width at center, 50% at edges
    float centerPos = (float)(ledCount - 1) / 2.0f;
    float distFromCenter = fabs(position - centerPos);
    float maxDist = centerPos;
    float edgeProximity = (maxDist > 0.0f) ? (distFromCenter / maxDist) : 0.0f;
    float compressionFactor = 1.0f - 0.5f * edgeProximity;  // 1.0 at center, 0.5 at edges

    float dynamicHalfWidth = baseHalfWidth * compressionFactor;

    // Render the glowing block with quadratic intensity falloff
    for (int i = 0; i < ledCount; i++)
    {
        float distance = fabs((float)i - position);

        // Quadratic falloff using dynamic width
        float normalizedDist = distance / dynamicHalfWidth;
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
    sweepProgress = 0.0f;
    sweepDirection = 1;
}

void KnightRider::clearAllLEDs(CRGB *leds, int ledCount)
{
    for (int i = 0; i < ledCount; i++)
    {
        leds[i] = CRGB::Black;
    }
}

#endif // ENABLE_LEDS
