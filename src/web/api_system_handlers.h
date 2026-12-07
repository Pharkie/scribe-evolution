// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef API_SYSTEM_HANDLERS_H
#define API_SYSTEM_HANDLERS_H

#include <Arduino.h>
#include <ESPAsyncWebServer.h>

// GET /api/diagnostics: firmware version, chip, reset reason, temperature,
// uptime, heap (free, largest block), flash and filesystem use
void handleDiagnostics(AsyncWebServerRequest *request);

// POST /api/print-mqtt {topic, header, body}: publish to another printer
// (body may be empty, e.g. for POKE)
void handlePrintMQTT(AsyncWebServerRequest *request);

// GET /api/wifi-scan (throttled by handleWiFiScanThrottled): blocks ~2 s
void handleWiFiScan(AsyncWebServerRequest *request);

// POST /api/test-wifi {ssid, password}, AP setup mode: tries to join, then
// leaves; blocks up to 6.5 s
void handleTestWiFi(AsyncWebServerRequest *request);

// POST /api/print-ap-details: prints the fallback AP name and password.
// The AP password is never returned by any API; the device prints it instead.
void handlePrintAPDetails(AsyncWebServerRequest *request);

#endif // API_SYSTEM_HANDLERS_H
