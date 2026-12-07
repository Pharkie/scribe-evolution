# Web API - CLAUDE.md

<system_context>
HTTP server and API handlers for ESP32 web interface.
Consistent JSON responses, validation, and rate limiting.
</system_context>

<critical_notes>

- Success: HTTP 200 + empty body (no JSON parsing required)
- Error: Non-200 status + JSON error message `{"error": "..."}`
- All inputs MUST be validated through validation.cpp / config_field_registry.cpp
- Rate limiting is per client IP (validation.cpp)
  </critical_notes>

<access_model>
No login, no sessions, no cookies, no CORS. Anyone on the home network may use
the device. The defence is a strict same-origin guard (`request_guard.cpp`), so a
web page on another site, or a DNS-rebinding page, cannot drive the device
through the owner's browser.

Every `/api/*` route is registered as
`server.on(path, method, [](r){ guardedHandler(r, handler); }, NULL, handleChunkedUpload)`.
Never register an `/api` route without `guardedHandler`. `guardedHandler` refuses:

1. 403 when the Host header is not the device's IP, `<mdns>.local` or `<mdns>`
   (DNS-rebinding defence). In AP setup mode the setup DNS answers every
   name with the AP address, so only that bare IP is accepted; static files
   and `/setup.html` are served only on it, and captive probes and every other
   host name get a redirect to the absolute `http://<AP IP>/setup.html`.
2. 403 when `Origin` is present and is not `http://<Host>`, or `Sec-Fetch-Site`
   is present and is not `same-origin`.
3. 403 when the `X-Scribe-Request: 1` header is missing. A cross-site page cannot
   add it without a CORS preflight, which the device never approves.
4. 413 when the body is over `maxJsonPayloadSize` (8 KB); `handleChunkedUpload`
   does not store such bodies.
5. 415 when a request with a body is not `Content-Type: application/json`.

Then it records the client IP for the rate limiter, runs the handler, and frees
any body the handler did not read.

- Anything that prints, changes state or spends AI credit is POST, never GET.
  `/api/content/{type}` is POST (parameters stay in the query string) and
  returns the generated JSON: a documented exception to "POST = empty body".
- Static files (STA mode) use `setFilter(isAllowedHost)`. The SSE stream
  `/mqtt-printers` uses `passiveRequestFilter` (Host + origin; EventSource cannot
  send headers) and accepts at most `maxSseClients` clients.
- Frontend: call the API only through `apiFetch()` in `src/js-source/api/http.js`,
  which adds the header. Never `fetch()` an `/api` URL directly.
- Non-browser clients (curl, Shortcuts) must send `X-Scribe-Request: 1` and
  address the device by IP or mDNS name.

Secrets (WiFi password, MQTT password, AI API keys, fallback AP password) are
never returned by any API. `GET /api/config` returns `passwordSet`,
`chatgptApiTokenSet`, `anthropicApiKeySet`, `googleApiKeySet` instead; the NVS
dump shows `(set)`. On `POST /api/config` an empty or absent secret means "keep
the stored one", except that a stored secret never follows a changed
destination: a request that changes `mqtt.server`, `mqtt.port` or
`mqtt.username` must carry `mqtt.password`, and one that changes `wifi.ssid`
must carry `wifi.password`, or it gets 400 `{error}`. To join an open network
send `"wifi": {"ssid": "...", "openNetwork": true}`, which clears the stored
WiFi password (the flag is not stored). `/api/test-mqtt` uses the stored
password only for the stored server, port and username. `/api/print-ap-details` prints the AP password on
paper instead of returning it.

String fields in `config_field_registry.cpp` each carry a `maxLength` equal to
what the NVS loader keeps, and a character rule where the value ends up in a
host name, topic, header or URL (owner, MQTT server, AI model, button topics,
and the three AI API keys, which must be printable ASCII with no spaces).
`/api/setup` validates through the same registry. `mqtt.server` goes through
`MQTTManager::isValidServerName()`, `device.owner` must match `[A-Za-z0-9-]{1,32}`,
and `unbiddenInk.aiProvider` / `aiModel` must be a provider and one of that
provider's models (checked in `ConfigManager::applyConfigChanges()` against
`AIProviderFactory::isModelSupported()`). A changed time zone is applied with
`updateTimezone()` before the config is saved (a failure rolls back and returns
502); in AP setup mode, where there is no internet, it is saved and
`maintainTimezone()` applies it from the main loop later.
</access_model>

<paved_path>
Response Pattern:

- POST success: `server.send(200);`
- POST error: `server.send(400, "application/json", "{\"error\":\"message\"}");`
- GET: Always return JSON with proper content-type

Handler Registration:

```cpp
void registerConfigHandlers(AsyncWebServer& server);
void registerLEDHandlers(AsyncWebServer& server);
```

</paved_path>

<patterns>
// Standard success response
void sendSuccess(AsyncWebServerRequest *request) {
    request->send(200);
}

// Standard error response  
void sendError(AsyncWebServerRequest \*request, int code, const String& message) {
String json = "{\"error\":\"" + message + "\"}";
request->send(code, "application/json", json);
}

// Validation pattern
if (!validateWiFiCredentials(ssid, password)) {
return sendError(request, 400, "Invalid WiFi credentials");
}

// Rate limiting check
if (!checkRateLimit(request->client()->remoteIP())) {
return sendError(request, 429, "Too many requests");
}

// JSON response for GET
DynamicJsonDocument doc(1024);
doc["status"] = "connected";
doc["ssid"] = currentSSID;
String response;
serializeJson(doc, response);
request->send(200, "application/json", response);
</patterns>

<common_tasks>
Adding new endpoint:

1. Create handler function with proper validation
2. Register in appropriate handler file
3. Test success and error cases
4. Verify rate limiting works
5. Check JSON buffer sizes

Testing MQTT Connections:

The `/api/test-mqtt` endpoint uses `MQTTManager::instance().testConnection()` to safely test credentials:

- Does NOT stop or touch the production MQTT client: the test uses its own separate, short-lived esp-mqtt client
- The server must pass `MQTTManager::isValidServerName()` (host name of 1-128 characters: letters, digits, '.', '-')
- Tests the credentials with a 5-second timeout and feeds the watchdog meanwhile
- Thread-safe via MQTTManager mutex
- Returns error message on failure for user feedback

Frontend UX Pattern:

- Button stays enabled after failure (allows retry)
- Error shown in helper text (yellow), not on button
- Button label: "Test Connection" / "Testing..." / "MQTT Connected"
- Fail-fast: test required before save when MQTT enabled
  </common_tasks>

<fatal_implications>

- Inconsistent responses = Frontend breaks randomly
- No validation = Security vulnerabilities
- Missing rate limiting = DoS attacks crash device
- Wrong buffer sizes = Memory corruption
  </fatal_implications>
