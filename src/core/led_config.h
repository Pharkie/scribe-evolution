// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef LED_CONFIG_H
#define LED_CONFIG_H

#include <config/config.h>

#ifdef ENABLE_LEDS

#include <Arduino.h>

// LED Hardware Configuration - Runtime Configurable Defaults
static const int DEFAULT_LED_PIN = BOARD_LED_STRIP_PIN;                                  // GPIO pin for LED strip data (board-specific)
static const int DEFAULT_LED_COUNT = 30;                                                  // Number of LEDs in the strip
static const int DEFAULT_LED_BRIGHTNESS = 100;                                            // Default brightness (0-255, 64 = 25% to save power)
static const int DEFAULT_LED_REFRESH_RATE = 60;                                           // Refresh rate in Hz

// Effect defaults. Speed and intensity use a 1-100 scale where:
// - 50 = ideal setting most people want
// - 25 = 50% slower/weaker than ideal
// - 100 = 200% faster/stronger than ideal (double)
static const int DEFAULT_LED_EFFECT_SPEED = 50;     // Universal speed default (1-100 scale)
static const int DEFAULT_LED_EFFECT_INTENSITY = 50; // Universal intensity default (1-100 scale)
static const int DEFAULT_LED_EFFECT_CYCLES = 3;     // Default number of cycles to run

// Per-effect defaults (rainbow has none)
static const char *DEFAULT_CHASE_SINGLE_COLOR = "#0062ff"; // Blue
static const int DEFAULT_CHASE_MULTI_COLOR_SPACING = 3;
static const char *DEFAULT_CHASE_MULTI_COLOR1 = "#ff0000"; // Red
static const char *DEFAULT_CHASE_MULTI_COLOR2 = "#00ff00"; // Green
static const char *DEFAULT_CHASE_MULTI_COLOR3 = "#0000ff"; // Blue
static const char *DEFAULT_MATRIX_COLOR = "#00ff00";       // Green
static const char *DEFAULT_TWINKLE_COLOR = "#ffff00";      // Yellow
static const char *DEFAULT_PULSE_COLOR = "#800080";        // Purple
static const int DEFAULT_KNIGHT_RIDER_SPEED = DEFAULT_LED_EFFECT_SPEED;
static const int DEFAULT_KNIGHT_RIDER_INTENSITY = DEFAULT_LED_EFFECT_INTENSITY; // Block width
static const char *DEFAULT_KNIGHT_RIDER_COLOR = "#87CEEB"; // Light blue

struct ChaseSingleConfig
{
    int speed;
    int trailLength;
    int trailFade;
    String defaultColor;
};

struct ChaseMultiConfig
{
    int speed;
    int trailLength;
    int trailFade;
    int colorSpacing;
    String color1;
    String color2;
    String color3;
};

struct MatrixConfig
{
    int speed;
    int drops;
    int backgroundFade;
    int trailFade;
    int brightnessFade;
    String defaultColor;
};

struct TwinkleConfig
{
    int density;
    int fadeSpeed;
    int maxBrightness;
    String defaultColor;
};

struct PulseConfig
{
    int speed;
    int maxBrightness;
    float waveFrequency;
    String defaultColor;
};

struct RainbowConfig
{
    float speed;
    int saturation;
    int brightness;
    float hueStep;
};

struct KnightRiderConfig
{
    int speed;
    int intensity;  // Block width (1-100, 50=medium width)
    String defaultColor;
};

// Master LED Effects Configuration
struct LedEffectsConfig
{
    ChaseSingleConfig chaseSingle;
    ChaseMultiConfig chaseMulti;
    MatrixConfig matrix;
    TwinkleConfig twinkle;
    PulseConfig pulse;
    RainbowConfig rainbow;
    KnightRiderConfig knightRider;
};

#endif // ENABLE_LEDS
#endif // LED_CONFIG_H
