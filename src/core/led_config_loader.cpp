/**
 * @file led_config_loader.cpp
 * @brief Implementation of LED configuration loading and management
 * @author Adam Knowles
 * @date 2025
 * @copyright Copyright (c) 2025 Adam Knowles. All rights reserved.
 * @license Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International
 */

#include "led_config_loader.h"

#ifdef ENABLE_LEDS

#include "logging.h"

LedEffectsConfig getDefaultLedEffectsConfig()
{
    LedEffectsConfig config;

    // Time-based defaults (speed=100→1sec, speed=1→5sec per cycle)
    // For smooth animation we want ~1-2 pixels per frame at typical 18 FPS

    // Chase Single defaults
    config.chaseSingle.speed = 30;  // 4.1 seconds per cycle (smooth at 30-200 LEDs)
    config.chaseSingle.trailLength = 15;  // Reasonable trail for 50 intensity
    config.chaseSingle.trailFade = 15;  // Fixed fade amount
    config.chaseSingle.defaultColor = String(DEFAULT_CHASE_SINGLE_COLOR);

    // Chase Multi defaults
    config.chaseMulti.speed = 25;  // 4.4 seconds per cycle (slightly slower for multiple colors)
    config.chaseMulti.trailLength = 15;  // Reasonable trail for 50 intensity
    config.chaseMulti.trailFade = 20;  // Fixed fade amount
    config.chaseMulti.colorSpacing = DEFAULT_CHASE_MULTI_COLOR_SPACING;
    config.chaseMulti.color1 = String(DEFAULT_CHASE_MULTI_COLOR1);
    config.chaseMulti.color2 = String(DEFAULT_CHASE_MULTI_COLOR2);
    config.chaseMulti.color3 = String(DEFAULT_CHASE_MULTI_COLOR3);

    // Matrix defaults (time-based update interval from speed)
    config.matrix.speed = 50;  // Medium speed (0.055s update interval, smooth drops)
    config.matrix.drops = 10;  // Reasonable drops for 50 intensity
    config.matrix.backgroundFade = 64;  // Fixed background fade
    config.matrix.trailFade = 32;  // Fixed trail fade
    config.matrix.brightnessFade = 40;  // Fixed brightness fade
    config.matrix.defaultColor = String(DEFAULT_MATRIX_COLOR);

    // Twinkle defaults (mapped from standard 50 speed/intensity)
    config.twinkle.density = 10;  // Reasonable twinkles for 50 intensity
    config.twinkle.fadeSpeed = 3;  // Reasonable fade speed for 50 speed
    config.twinkle.maxBrightness = 255;  // Fixed max brightness
    config.twinkle.defaultColor = String(DEFAULT_TWINKLE_COLOR);

    // Pulse defaults (mapped from standard 50 speed/intensity)
    config.pulse.speed = 5;  // Reasonable frame delay for 50 speed
    config.pulse.maxBrightness = 255;  // Fixed max brightness
    config.pulse.waveFrequency = 0.05f;  // Fixed wave frequency
    config.pulse.defaultColor = String(DEFAULT_PULSE_COLOR);

    // Rainbow defaults (mapped from standard 50 speed/intensity)
    config.rainbow.speed = 2.5f;  // Reasonable wave speed for 50 speed
    config.rainbow.saturation = 255;  // Fixed saturation
    config.rainbow.brightness = 255;  // Fixed brightness
    config.rainbow.hueStep = 2.0f;  // Reasonable wave length for 50 intensity

    // Knight Rider defaults
    config.knightRider.speed = DEFAULT_KNIGHT_RIDER_SPEED;
    config.knightRider.intensity = DEFAULT_KNIGHT_RIDER_INTENSITY;
    config.knightRider.defaultColor = String(DEFAULT_KNIGHT_RIDER_COLOR);

    return config;
}

#endif // ENABLE_LEDS
