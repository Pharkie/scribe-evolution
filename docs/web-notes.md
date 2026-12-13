# Web notes

Background for `src/web/CLAUDE.md`. The rules stay there; this is the
detail behind them.

## Request guard

- `<mdns>` is the name in use: if another device on the network has the same
  name, IDF renames this one to `<name>-2` and so on, and
  `getRegisteredMdnsHostname()` reads that back.
- In AP setup mode the setup DNS answers every name with the AP address, so
  only that bare IP is accepted. Captive probes and every other host name get
  a redirect to the absolute `http://<AP IP>/setup.html`.
- The rate limit is off in AP setup mode because captive-portal probes would
  trip it. `POST /api/setup` is the exception: anyone in range of the setup
  network can reach it.
- Static files (STA mode) use `setFilter(isAllowedHost)`. The home page polls
  `GET /api/printers` every `printerPollIntervalMs` (15 s, only when MQTT is
  enabled, plus once at start) and `GET /api/printer` every
  `paperPollIntervalMs` (5 s, always: nothing else the page polls is that
  frequent or that small).

## GET /api/printer

- `paper`: `out` also covers an open lid (the printer never reports its
  cover); `error` covers error bits and offline. `paperOutSinceMs` is when
  the printer stopped being ready, null unless prints are held. `waiting`
  counts the queue, held jobs included.
- The page shows "Out of paper. Prints wait until a new roll is in." or
  "Printer error. Prints wait until it clears." with the waiting count, and
  each printer card "Out of paper" or "Printer error". While this printer
  waits, the Scribe button reads "Queue" (still enabled), and after a print
  "Waiting to print" instead of the confetti. The store calls it from
  `pollPaper()`.
- `/api/diagnostics` carries `paper` and `paperOutSinceMs`; the MQTT status
  message carries `paper`, published at once when it changes. `/api/printers`
  passes each discovered printer's `paper` on (null from older firmware;
  older firmware may send `lidOpen`, which the page does not show).
- `leftOff`: the home page shows "Printer left off. The board restarted the
  moment it switched the printer on. Check the printer's wiring, then restart
  Scribe Evolution." and disables the Scribe button while this printer is
  selected.

## Other endpoints

- Settings → Automations shows the local print URL and setup instructions.
  The automation device prepares the text and sends `POST /api/print-local`
  with `X-Scribe-Request: 1` and a JSON body such as `{"message":"Hello"}`.
  An empty 200 means the job entered the printer queue.
- `POST /api/config`: the strip is reinitialised after the reply. It may need
  a reboot after a count or pin change, which is logged and is not an error.
- `POST /api/test-wifi` (AP setup mode too) answers 429 `{"error"}` when the
  rate limit trips (`isRateLimitedInAnyMode()`) or a test ended less than
  `testWifiMinIntervalMs` (10 s) ago; 409 while one runs.
- `POST /api/print-mqtt`: a publish that fails after the 200 is logged.
- A settings save that changes MQTT posts a request
  (`requestMQTTStart/Stop/Restart`) that loop applies on its next pass that
  gets the MQTT lock (`src/core/CLAUDE.md`). It never waits for that lock.
- Pins: `GET /api/config` returns the printer, button, LED strip and
  `device.statusLedPin` pins in use.
