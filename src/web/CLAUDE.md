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
   (DNS-rebinding defence). `<mdns>` is the name in use: if another device
   on the network has the same name, IDF renames this one to `<name>-2` and
   so on, and `getRegisteredMdnsHostname()` reads that back. In AP setup mode the setup DNS answers every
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

Then it records the client IP for the rate limiter, opens a `ConfigScope`
(the whole request reads one settings snapshot; see `src/core/CLAUDE.md`),
runs the handler, and frees any body the handler did not read. The rate
limit itself (per client IP, `validation.cpp`) applies only where a handler
calls `isRateLimited()`: printing, content, MQTT send, `/api/config` and the
404 handler. It is off in AP setup mode, where captive-portal probes would
trip it, except on `POST /api/setup`, which calls `isRateLimitedInAnyMode()`:
anyone in range of the setup network can reach it.

- Static files (STA mode) use `setFilter(isAllowedHost)`. There is no
  server-sent event stream: the home page polls `GET /api/printers` every
  `printerPollIntervalMs` (15 s) and `GET /api/printer` every
  `paperPollIntervalMs` (5 s), guarded GETs like any other.
- Frontend: call the API only through `apiFetch()` in `src/js-source/api/http.js`,
  which adds the header. Never `fetch()` an `/api` URL directly.
- Non-browser clients (curl, Shortcuts) must send `X-Scribe-Request: 1` and
  address the device by IP or mDNS name.

## API contract

- Anything that prints, changes state or spends AI credit is POST, never GET.
- A POST answers 200 with an empty body, or non-200 with `{"error": "..."}`
  (`sendErrorResponse`, `sendValidationError`). GETs answer JSON.
- Two exceptions, both read by the frontend:
  - Worker jobs. `POST /api/content/{type}` (parameters in the query string)
    and `POST /api/test-chatgpt` answer **202 `{"job": id}`**, or 503 when
    all `webJobSlots` slots are pending or running or the work queue is
    full. Nothing is generated on async_tcp: the worker runs the job
    (`src/core/worker.h`). `GET /api/jobs/{id}` answers 200
    `{"state":"pending"}`, `{"state":"done","header","body"}` (body may be
    `""`) or `{"state":"failed","error"}`, and 404 for an unknown id or one
    that ended more than `webJobResultTtlMs` ago. A new job evicts the
    oldest finished one, never a pending one. The pages call these only
    through `pollJob()` (`src/js-source/api/http.js`), which polls every
    250 ms (`/api/jobs/{id}` is not rate-limited). `POST /api/test-chatgpt`
    takes `{"token": "..."}` to test a new OpenAI key, or `{}` to test the
    stored one (400 when none is stored); the key never leaves the device.
  - `POST /api/config` answers `{"restart": true, "reason": "wifi_change"}`
    when the WiFi network changed, so the settings page can show its
    restart overlay before the device restarts.

  Don't add more.
- `GET /api/printer` answers 200 `{"paper": "in"|"out"|"error"|"unknown",
  "paperOutSinceMs": ms since boot | null, "waiting": n}` from atomics (no
  lock). The state comes from the printer task's idle questions only
  (`src/hardware/CLAUDE.md`): `out` also covers an open lid (the printer
  never reports its cover), `error` covers error bits and offline;
  `paperOutSinceMs` is when it stopped being ready, null unless prints are
  held; `waiting` counts the queue, held jobs included. Nothing is refused
  for it: prints sent while it is out or in error wait in the queue (a full
  queue is still a 503). The page shows "Out of paper. Prints wait until a
  new roll is in." or "Printer error. Prints wait until it clears." with
  the waiting count, and each printer card "Out of paper" or "Printer
  error". While this printer waits, the Scribe button reads "Queue"
  (still enabled), and after a print "Waiting to print" instead of the
  confetti. The home page store (`pollPaper()`) calls it at start and every
  `paperPollIntervalMs` (5 s), always: nothing else the page polls is that
  frequent or that small. `/api/diagnostics` carries `paper` and
  `paperOutSinceMs` too, and the MQTT status message `paper`, published at
  once when it changes; `/api/printers` passes each discovered printer's
  `paper` on (null from older firmware; older firmware may send
  `lidOpen`, which the page does not show).
- `GET /api/printer` and `/api/diagnostics` also carry `"leftOff": bool`: true
  when the last boot restarted within `printerPowerGuardMs` of switching the
  printer on, so this boot left it off (`src/hardware/CLAUDE.md`). Then
  `POST /api/print-local`, `/api/print-ap-details` and
  `/api/printer/power-cycle` answer 503 `{"error": "Printer left off: the
  board restarted when it switched it on. Check its wiring, then restart
  Scribe Evolution."}` before any job starts. The home page shows "Printer
  left off. The board restarted the moment it switched the printer on. Check
  the printer's wiring, then restart Scribe Evolution." and disables the
  Scribe button while this printer is selected.
- `GET /api/config` sends Unbidden Ink's stored `aiProvider`, `aiModel`,
  `aiTemperature` and `aiMaxTokens`, a boolean per AI key (`chatgptApiTokenSet`,
  `anthropicApiKeySet`, `googleApiKeySet`), the device's own `status` and
  `nextScheduled`, and `aiProviders`: `[{"id": "openai", "name": "OpenAI",
  "models": [...]}, ...]`, built from the provider classes
  (`getSupportedModels()`), the same lists a save is checked against. The
  page builds its provider and model menus from it and holds no list of its
  own; it shows the stored values and sends only the settings the user
  changed (a new provider always with its model).
- `POST /api/leds/test`, `/api/leds/off` and `/api/test-mqtt` answer 200 with
  an empty body, or non-200 `{"error"}`. `POST /api/config` answers 200 once
  the settings are saved; the strip is then reinitialised after the reply
  (it may need a reboot after a count or pin change, which is logged and is
  not an error), so a strip refusing the new settings never fails the save.
  A wrong OpenAI key is not a status code: `/api/test-chatgpt` answers 202
  and the job ends `{"state":"failed","error"}`.
- `GET /api/printers` answers 200 `{"discoveredPrinters": [...], "count",
  "ourPrinterId"}`: the online printers heard over MQTT, empty when MQTT is
  off. The home page store (`pollPrinters()`) calls it once at start and then
  every 15 s, only when MQTT is enabled.
- `POST /api/test-wifi` (AP setup mode too) answers 429 `{"error"}` when the
  rate limit trips (`isRateLimitedInAnyMode()`) or a test ended less than
  `testWifiMinIntervalMs` (10 s) ago; 409 while one runs.
- A handler never waits on the internet or the broker: anything that calls
  APIClient or publishes over MQTT is a worker job. `POST /api/print-mqtt`
  answers 200 once the publish is queued (a publish that then fails is
  logged), 503 when the work queue is full.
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
it. `POST /api/printer/power-cycle` queues a printer eFuse off/on on the
print queue (200 empty body, 503 when the queue is full).
`POST /api/leds/power-cycle` queues an LED strip eFuse off/on on the worker
(200 empty body, 503 when the work queue is full, 409 in safe mode).

Pins are fixed on RevA. `GET /api/config` returns `"pinsFixed": true` and the
pins in use (printer, buttons, LED strip, `device.statusLedPin`), which the
settings pages show as text; any pin field in a `POST /api/config` gets 400
"Pins are fixed on this board". `/api/setup` neither returns nor takes pins.

String fields in `config_field_registry.cpp` each carry a `maxLength` (the
`cfgMax*` constants, the same ones the NVS loader uses), and a character rule where the value ends up in a
host name, topic, header or URL (owner, MQTT server, AI model, button topics,
and the three AI API keys, which must be printable ASCII with no spaces).
`/api/setup` validates through the same registry. `mqtt.server` goes through
`MQTTManager::isValidServerName()`, `device.owner` must match `[A-Za-z0-9-]{1,32}`,
and `unbiddenInk.aiProvider` / `aiModel` must be a provider and one of that
provider's models (checked in `ConfigManager::applyJsonToConfig()` against
`AIProviderFactory::isModelSupported()`). The handler validates the whole
change on a copy first, so a 400 changes nothing. The time zone is one of
the names built into the firmware (`src/config/tz_rules.h`): the field
validator refuses an empty or unknown one with 400 `{"error": "Unknown time
zone: <name>"}` and nothing is saved. A changed zone is applied right after the
save (`updateTimezone()`), in setup mode too: it needs no network.
