// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef API_LED_HANDLERS_H
#define API_LED_HANDLERS_H

#include <Arduino.h>
#include <ESPAsyncWebServer.h>

#ifdef ENABLE_LEDS

// POST /api/leds/test {effect, speed 1-100, intensity 1-100, cycles (0 =
// continuous), colors ["#rrggbb", ...]}: runs an effect without saving it
void handleLedEffect(AsyncWebServerRequest *request);

// POST /api/leds/off: stops the running effect
void handleLedOff(AsyncWebServerRequest *request);

#endif // ENABLE_LEDS

#endif // API_LED_HANDLERS_H
