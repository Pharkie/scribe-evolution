// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef API_SYSTEM_HANDLERS_H
#define API_SYSTEM_HANDLERS_H

#include <Arduino.h>
#include <ESPAsyncWebServer.h>

// Discovery without loading the full settings document.
void handleCapabilities(AsyncWebServerRequest *request);

// GET /api/diagnostics: firmware version, chip, reset reason, restart culprit,
// safe mode, temperature, uptime, heap (free, minimum ever, largest block),
// task stack high-water marks, print queue, paper state, flash and filesystem use
void handleDiagnostics(AsyncWebServerRequest *request);

// GET /api/printer: {"paper": "in"|"out"|"error"|"unknown",
// "paperOutSinceMs": ms since boot | null, "waiting": jobs in the queue, held ones included}. Polled by the home page
// every paperPollIntervalMs; reads atomics only.
void handlePrintQueue(AsyncWebServerRequest *request);
void handlePrinterCheck(AsyncWebServerRequest *request);
void handlePrinterGet(AsyncWebServerRequest *request);

// POST /api/print-mqtt {topic, header, body}: publish to another printer
// (body may be empty, e.g. for POKE)
void handlePrintMQTT(AsyncWebServerRequest *request);
void handleSentSlips(AsyncWebServerRequest *request);
void handleSentSlipsSeen(AsyncWebServerRequest *request);

// GET /api/wifi-scan (throttled by handleWiFiScanThrottled): blocks ~2 s
void handleWiFiScan(AsyncWebServerRequest *request);

// POST /api/test-wifi {ssid, password}, AP setup mode: tries to join, then
// leaves; blocks up to 6.5 s
void handleTestWiFi(AsyncWebServerRequest *request);

// POST /api/print-ap-details: prints the fallback AP name and password.
// The AP password is never returned by any API; the device prints it instead.
void handlePrintAPDetails(AsyncWebServerRequest *request);

// Power cycling is refused, including when a fault is latched.
void handlePrinterPowerCycle(AsyncWebServerRequest *request);

#endif // API_SYSTEM_HANDLERS_H
