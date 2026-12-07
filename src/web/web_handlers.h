// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef WEB_HANDLERS_H
#define WEB_HANDLERS_H

#include <Arduino.h>
#include <ESPAsyncWebServer.h>

// STA mode 404: JSON {"error"} for /api/*, the static /404.html otherwise
void handleNotFound(AsyncWebServerRequest *request);

#endif // WEB_HANDLERS_H
