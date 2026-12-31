# Web server and API

Background and what the pages show: `docs/web-notes.md`.

## Access model

No login, no sessions, no cookies, no CORS. Anyone on the home network may use
the device. The defence is a strict same-origin guard (`request_guard.cpp`)
against other sites and DNS-rebinding pages.

A client may carry an access key (`X-Scribe-Key`), which holds it to its
grants. `access.keysRequired` (off by default) also refuses callers without
one. The board's pages (`X-Scribe-Client: page`, sent by `apiFetch`) never
need a key: that header is public, so keys limit the clients that use them and
are no wall against a hostile one. Limits and reasons: `mcp/permissions.md`.

## Request guard

Every `/api/*` route is registered in `web_server.cpp` as
`server.on(path, method, [](r){ guardedHandler(r, handler); }, NULL, handleChunkedUpload)`.
Never register an `/api` route without `guardedHandler`. It refuses:

1. 403 when the Host header is not the device's IP, `<mdns>.local` or `<mdns>`
   (DNS-rebinding defence). `<mdns>` is the name in use (`getRegisteredMdnsHostname()`; IDF may rename it `<name>-2`). In AP setup mode only the bare AP IP is accepted; static files
   and `/setup.html` are served only on it, and every other host name gets a
   redirect to the absolute `http://<AP IP>/setup.html`.
2. 403 when `Origin` is present and is not `http://<Host>`, or `Sec-Fetch-Site`
   is present and is not `same-origin`.
3. 403 when the `X-Scribe-Request: 1` header is missing. A cross-site page cannot
   add it without a CORS preflight, which the device never approves.
4. 413 when the body is over `maxJsonPayloadSize` (8 KB); `handleChunkedUpload`
   does not store such bodies.
5. 415 when a request with a body is not `Content-Type: application/json`.
6. 403 for a route outside the build's HTTP limits (`HttpAccess::permits`).

Then it records the client IP for the rate limiter, opens a `ConfigScope`
(the whole request reads one settings snapshot; see `src/core/CLAUDE.md`) and
asks `HttpAccess::decide()`: 401 for an unknown, revoked or missing key, 403
for a key without the grant (`scripts/tests/access_enforcement.py` runs this
code on the computer). A new route is closed to every key until it is in
`clientRoutes` (`http_access.h`); a handler that shows or changes more than one
grant covers checks `currentCaller()` itself. `/api/access*` is for the page,
or a key with `access` (list and revoke only). Then it runs the handler, and frees any body the handler did not read. The rate
limit (per client IP, `validation.cpp`) applies only where a handler calls
`isRateLimited()`: printing, content, MQTT send, `/api/config` and the 404
handler. It is off in AP setup mode (captive-portal probes would trip it)
except on `POST /api/setup`, which calls `isRateLimitedInAnyMode()`.

- Static files (STA mode) use `setFilter(isAllowedHost)`. There is no
  server-sent event stream: the home page polls `GET /api/printers` every
  `printerPollIntervalMs` (15 s) and `GET /api/printer`, guarded GETs.
- Frontend: call the API only through `apiFetch()` in `src/js-source/api/http.js`,
  which adds the header. Never `fetch()` an `/api` URL directly.
- Non-browser clients (curl, Shortcuts) must send `X-Scribe-Request: 1` and
  address the device by IP or mDNS name.

## API contract

- Anything that prints or changes state uses POST.
- A POST answers 200 with an empty body, or non-200 with `{"error": "..."}`
  (`sendErrorResponse`, `sendValidationError`). GETs answer JSON.
- Two exceptions, both read by the frontend:
  - Worker jobs. `POST /api/content/{type}` (parameters in the query string)
    answers **202 `{"job": id}`**, or 503 when
    all `webJobSlots` slots are pending or running or the work queue is
    full. Nothing is generated on async_tcp: the worker runs the job
    (`src/core/worker.h`). `GET /api/jobs/{id}` answers 200
    `{"state":"pending"}`, `{"state":"done","header","body"}` (body may be
    `""`) or `{"state":"failed","error"}`, and 404 for an unknown id or one
    that ended more than `webJobResultTtlMs` ago. A new job evicts the
    oldest finished one, never a pending one. The pages call these only
    through `pollJob()` (`src/js-source/api/http.js`, polls every 250 ms;
    `/api/jobs/{id}` is not rate-limited).
  - `POST /api/config` answers `{"restart": true, "reason": "wifi_change"}`
    when the WiFi network changed, so the settings page can show its
    restart overlay before the device restarts.

  Don't add more.
- `POST /api/print-local` takes `{"message": "Text to print"}` and answers
  200 with an empty body once queued. Settings → Automations documents this
  handoff for Apple Shortcuts and external schedulers.
- `GET /api/printer` and diagnostics report cached paper state,
  printerFault, paperOutSinceMs, leftOff and printBlockedReason. GET /api/printer adds
  waiting, paperCheck, checking, paused and paperCheckedAtMs. On the paired
  unit, up to eight jobs (including the active one) fit in RAM. The printer
  task checks the sensor automatically while idle, backs off if it receives
  no valid reply, and checks again before every print. Waiting jobs resume
  when errors clear and paper is detected. GET never probes. POST /api/printer/check still
  requests an immediate check for API clients. The homepage shows problems
  under the affected printer and fetches slip details when the waiting
  count is opened. GET /api/printer/queue is trusted-LAN only. Mask Wi-Fi
  setup credentials.
  Local print and AP slip return 503 while blocked or full.
- `POST /api/leds/test`, `/api/leds/off` and `/api/test-mqtt` answer 200 with
  an empty body, or non-200 `{"error"}`. `POST /api/config` answers 200 once
  the settings are saved; the strip is reinitialised after the reply, so a
  strip refusing the new settings never fails the save.
- `GET /api/printers` answers 200 `{"discoveredPrinters": [...], "count",
  "ourPrinterId"}`: the online printers heard over MQTT, empty when MQTT is
  off. The home page calls it (`pollPrinters()`) only when MQTT is enabled.
- `POST /api/test-wifi` (AP setup mode too) answers 429 `{"error"}` when the
  rate limit trips (`isRateLimitedInAnyMode()`) or a test ended less than
  `testWifiMinIntervalMs` (10 s) ago; 409 while one runs.
- A handler never waits on the internet or the broker: anything that calls
  APIClient or publishes over MQTT is a worker job. `POST /api/print-mqtt`
  answers 200 once the publish is queued, 503 when the work queue is full.
- A settings save that changes MQTT answers 200 like any other: it posts a
  request (`requestMQTTStart/Stop/Restart`) that loop applies on its next
  pass that gets the MQTT lock (`src/core/CLAUDE.md`). It never waits for
  the MQTT lock.
- A settings save (`POST /api/config`, `/api/setup`, `/api/memos`) can also
  answer 503 when another save holds the settings or no slot is free (try
  again), and 500 when NVS refused the write (the previous values are
  written back and stay in use).
- Never restart in a handler: answer, then `scheduleRestart()`
  (`src/core/CLAUDE.md`).
- An unknown `/api` URL gets 404 `{"error": "Not found"}`; any other unknown
  URL gets `/404.html`. In AP setup mode every unknown URL redirects to setup.
- Validate every input: settings through `config_field_registry.cpp`, other
  bodies through `validation.cpp`.

## Secrets and settings

Access keys: the page makes the key and posts it, so no answer carries one.
The board keeps the name, grants and SHA-256 in the settings slots and NVS
(`src/core/access_client.h`), changed only through `/api/access/*`, never
`/api/config`. Never log a key or a body that holds one.

Secrets (WiFi password, MQTT password, fallback AP password) are
never returned by any API. `GET /api/config` returns `wifi.passwordSet` and
`mqtt.passwordSet` instead. On
`POST /api/config` an empty or absent secret means "keep the stored one",
except that a stored secret never follows a changed
destination: a request that changes `mqtt.server`, `mqtt.port` or
`mqtt.username` must carry `mqtt.password`, and one that changes `wifi.ssid`
must carry `wifi.password`, or it gets 400 `{error}`. To join an open network
send `"wifi": {"ssid": "...", "openNetwork": true}`, which clears the stored
WiFi password (the flag is not stored). `/api/test-mqtt` uses the stored
password only for the stored server, port and username.
`/api/print-ap-details` never returns the password.
`POST /api/printer/power-cycle` is disabled (409).
`POST /api/leds/power-cycle` queues an LED strip eFuse off/on on the worker
(200 empty body, 503 when the work queue is full, 409 in safe mode).

Pins are fixed on RevA. `GET /api/config` returns `"pinsFixed": true` and the
pins in use, which the settings pages show as text; any pin field in a `POST /api/config` gets 400
"Pins are fixed on this board". `/api/setup` neither returns nor takes pins.

Settings are sent as nested objects. A key that is empty or holds a `.` or a
NUL (`"mqtt.server": ...`) gets 400: paths are built only by `joinPath()`, in
`eachSetting()`, which also names the settings an access key is checked for, so
the secret rules above, which read the nested shape, see every setting.

String fields in `config_field_registry.cpp` each carry a `maxLength` (the
`cfgMax*` constants the NVS loader uses) and, where the value ends up in a
host name, topic, header or URL (owner, MQTT server, button topics), a
character rule.
`/api/setup` validates through the same registry. `mqtt.server` goes through
`MQTTManager::isValidServerName()`, and `device.owner` must match
`[A-Za-z0-9-]{1,32}`. The handler validates the whole
change on a copy first, so a 400 changes nothing. The time zone must be one
of the names in `src/config/tz_rules.h`: an empty or unknown one is 400
`{"error": "Unknown time zone: <name>"}`. A changed zone is applied right
after the save (`updateTimezone()`), in setup mode too.

## Homepage verification

Run `~/.claude/bin/queue scribe verify npm run verify:homepage` from the
repository root, with HEAVY_WORK set to the bead. This builds web assets
and exercises the printer cards in Playwright Chromium with mocked APIs.
It uses the local or globally installed Playwright package. Set SCRIBE_SHOTS
to a directory for screenshots. CI runs it, `scripts/tests/settings.cjs` and
`scripts/tests/access.cjs` on every pull request (`.github/workflows/mcp.yml`, job `browser`). Keep firmware and filesystem packaging
separate so the queue can measure the same short web check across changes.
