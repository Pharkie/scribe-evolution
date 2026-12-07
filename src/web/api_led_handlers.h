// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef API_LED_HANDLERS_H
#define API_LED_HANDLERS_H

#include <Arduino.h>
#include <ESPAsyncWebServer.h>

// POST /api/leds/test {effect, speed 1-100, intensity 1-100, cycles (0 =
// continuous), colors ["#rrggbb", ...]}: runs an effect without saving it
void handleLedEffect(AsyncWebServerRequest *request);

// POST /api/leds/off: stops the running effect
void handleLedOff(AsyncWebServerRequest *request);

// POST /api/leds/power-cycle: queues a strip power-cycle (eFuse off ~100 ms,
// re-arms a latched eFuse) on the worker. 200 queued, 503 work queue full,
// 409 in safe mode (the strip is not started)
void handleLedPowerCycle(AsyncWebServerRequest *request);

#endif // API_LED_HANDLERS_H
