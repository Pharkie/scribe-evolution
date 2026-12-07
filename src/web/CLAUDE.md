# Web server and API

## Access model

No login, no sessions, no cookies, no CORS. Anyone on the home network may use
the device. The defence is a strict same-origin guard (`request_guard.cpp`), so a
web page on another site, or a DNS-rebinding page, cannot drive the device
through the owner's browser.

## Request guard

Every `/api/*` route is registered in `web_server.cpp` as
`server.on(path, method, [](r){ guardedHandler(r, handler); }, NULL, handleChunkedUpload)`.
Never register an `/api` route without `guardedHandler`. It refuses:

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
any body the handler did not read. The rate limit itself (per client IP,
`validation.cpp`) applies only where a handler calls `isRateLimited()`:
printing, content, MQTT send, `/api/config` and the 404 handler. It is off in
AP setup mode.

- Static files (STA mode) use `setFilter(isAllowedHost)`. The SSE stream
  `/mqtt-printers` uses `passiveRequestFilter` (Host + origin; EventSource cannot
  send headers) and accepts at most `maxSseClients` clients.
- Frontend: call the API only through `apiFetch()` in `src/js-source/api/http.js`,
  which adds the header. Never `fetch()` an `/api` URL directly.
- Non-browser clients (curl, Shortcuts) must send `X-Scribe-Request: 1` and
  address the device by IP or mDNS name.

## API contract

- Anything that prints, changes state or spends AI credit is POST, never GET.
- A POST answers 200 with an empty body, or non-200 with `{"error": "..."}`
  (`sendErrorResponse`, `sendValidationError`). GETs answer JSON.
- Exceptions: `POST /api/content/{type}` (parameters in the query string)
  returns `{header, body}`. Three more still send a body the frontend reads,
  until it stops reading them: `POST /api/config` answers
  `{restart: true, reason: "wifi_change"}` before it restarts onto a new
  network, `/api/test-wifi` answers `{success, rssi}`, and `/api/test-chatgpt`
  answers `{success}`. Don't add more.
- An unknown `/api` URL gets 404 `{"error": "Not found"}`; any other unknown
  URL gets `/404.html`. In AP setup mode every unknown URL redirects to setup.
- Validate every input: settings through `config_field_registry.cpp`, other
  bodies through `validation.cpp`.

## Secrets and settings

Secrets (WiFi password, MQTT password, AI API keys, fallback AP password) are
never returned by any API. `GET /api/config` returns `passwordSet`,
`chatgptApiTokenSet`, `anthropicApiKeySet`, `googleApiKeySet` instead. On
`POST /api/config` an empty or absent secret means "keep the stored one",
except that a stored secret never follows a changed
destination: a request that changes `mqtt.server`, `mqtt.port` or
`mqtt.username` must carry `mqtt.password`, and one that changes `wifi.ssid`
must carry `wifi.password`, or it gets 400 `{error}`. To join an open network
send `"wifi": {"ssid": "...", "openNetwork": true}`, which clears the stored
WiFi password (the flag is not stored). `/api/test-mqtt` uses the stored
password only for the stored server, port and username.
`/api/print-ap-details` prints the AP password on paper instead of returning
it.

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
