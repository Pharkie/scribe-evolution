// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef API_MEMO_HANDLERS_H
#define API_MEMO_HANDLERS_H

#include <ESPAsyncWebServer.h>
#include <config/config.h>

// GET /api/memo/{1-4}: {header, body} with placeholders expanded, ready to print
void handleMemoGet(AsyncWebServerRequest *request);

#endif // API_MEMO_HANDLERS_H
