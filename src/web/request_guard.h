/**
 * @file request_guard.h
 * @brief Same-origin request guard for the Scribe Evolution web server
 *
 * Access model: no login. Anyone on the home network may use the device.
 * The guard stops a web page on another site, or a DNS-rebinding page, from
 * driving the device through the owner's browser. See src/web/CLAUDE.md.
 */

#ifndef REQUEST_GUARD_H
#define REQUEST_GUARD_H

#include <Arduino.h>
#include <ESPAsyncWebServer.h>
#include <functional>

/**
 * @brief Host header names this device (DNS-rebinding defence)
 *
 * STA mode: the device IP, "<mdns>.local" or "<mdns>" (any port suffix ignored).
 * AP mode: only the AP's own IP. The setup DNS server answers every name
 * with that IP, so any other Host could be a rebinding page; captive-portal
 * probes for other names are redirected to http://<AP IP>/setup.html instead.
 */
bool isAllowedHost(AsyncWebServerRequest *request);

/**
 * @brief Browser origin checks: Origin (when present) must equal http://<Host>,
 * and Sec-Fetch-Site (when present) must be "same-origin".
 */
bool isSameOriginRequest(AsyncWebServerRequest *request);

/**
 * @brief Filter for the SSE stream (Host + origin checks only;
 * EventSource cannot send custom headers).
 */
bool passiveRequestFilter(AsyncWebServerRequest *request);

/**
 * @brief Run an /api handler only if the request passes every guard check
 *
 * Checks, in order: Host, Origin/Sec-Fetch-Site, the X-Scribe-Request header,
 * body size, and Content-Type: application/json for any request with a body.
 * Also records the client IP for the per-client rate limiter and frees any
 * request body the handler did not consume.
 */
void guardedHandler(AsyncWebServerRequest *request,
                    std::function<void(AsyncWebServerRequest *)> handler);

/**
 * @brief Free a stored request body (safe to call when none is stored)
 */
void releaseRequestBody(AsyncWebServerRequest *request);

#endif // REQUEST_GUARD_H
