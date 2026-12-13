# Core notes

Background for `src/core/CLAUDE.md`. The rules stay there; this is the
detail behind them.

## Worker

- Every attempt is bounded (connect, TLS handshake, read; `api*` and `ai*`
  constants) and no attempt starts that could end past `apiRequestDeadlineMs`.
- The body read is bounded too. APIClient reads it itself (`readBody`),
  because HTTPClient's read has no timeout. A stall of the read timeout, or
  the attempt passing its bound, fails the attempt.
- MQTT publishes on the worker: a button bound to a topic (one job:
  generate, then publish), `/api/print-mqtt`, and this printer's status
  (heartbeat and connect; at most one STATUS job waits at a time).
- Producers never wait: `submitPrintJob()` (buttons, Unbidden Ink) and
  `submitWebJob()` (web) return false or 0 on a full queue.
- Memos, riddle, poke and the character test read only the device and may
  also run on loop, for a button that prints here.
- A new delivery (such as an MQTT publish) is a `Delivery` value and a case
  in `deliver()`; results reach the print queue or a web job slot under
  `jobsMutex`, held only to copy Strings.

## Content stock

The worker keeps one finished result (header and body) of each online type
that costs nothing to fetch: JOKE, QUOTE, QUIZ, NEWS. Never UNBIDDEN_INK or
anything that spends the owner's AI credit.

- The stock is owned by the worker task alone (no lock). Other tasks see only
  an atomic copy of each fetch time, through `contentStockAge()`, which
  `/api/diagnostics` shows as `contentStockAgeMs` (null = empty).
- A CONTENT job of a stocked type (web, button, MQTT topic) takes the stock
  and is delivered at once with no fetch (the done line says "from stock").
  Stocked news older than `newsStockMaxAgeMs` (15 min) is dropped and
  fetched fresh.
- The loop has three states: a job from the queue first; a refill, only when
  the queue is empty, one type at a time through `executeContentAction` with
  the normal bounds and supervisor, the queue checked again before the next;
  idle, blocked in `xQueueReceive` for up to `workerIdleCheckMs`. So a job
  waits behind at most one refill.
- Refills run only with WiFi up (not AP mode), the clock synced and not in
  safe mode. A failed one logs once and that type is tried again after
  `contentStockRetryMs` (5 min).

## Time zone

- `tz_rules.h` holds the name of each zone the page offers (every `id` and
  alias in `src/web-static/resources/timezones.json`) and its POSIX rule,
  such as `GMT0BST,M3.5.0/1,M10.5.0`, which gives every year's clock changes
  offline. `updateTimezone(name)` binary-searches the table (exact match).
- Regenerating: `python3 src/config/make_tz_rules.py` (`--zoneinfo DIR`,
  default `/usr/share/zoneinfo`). The script reads each name's TZif footer,
  stops on a name with no file or footer, rewrites rules into ezTime's
  dialect (it reads a DST offset field as the shift from standard time, has
  no negative transition hours, no `Jn` dates) and checks every rule against
  Python's zoneinfo with a port of ezTime's parser.
- One rule it cannot express is approximated, and listed in the header and
  the script's output: America/Nuuk starts DST at Sunday 00:00 instead of
  Saturday 23:00, so clocks are one hour late for one hour a year. The tz
  version is `tzDatabaseVersion`.
- NTP is ezTime's own (`setupTime()`); it makes its own `WiFiUDP`.

## Settings

- `ConfigManager::update()` takes the writer mutex, copies the current slot
  into a free one, runs the mutator on the copy, saves the changed keys,
  then makes the copy current and moves the caller's scope to it.
- A slot can be reused after two more saves and `configSlotReuseGraceMs`.
- `loop()` opens one scope per pass, which covers the buttons.

## MQTT

- The broker is verified against the same CA bundle HTTPS uses.
- The status payload carries `resetReason` and `restartCulprit`, named as in
  `/api/diagnostics`; receivers read only the fields they know.
- The print topic is at most `cfgMaxOwnerLength + 2` long (the longest `-9`
  suffix). When the topic built now differs from the one last subscribed,
  `handleConnection()` unsubscribes the old, subscribes the new, logs one
  line and queues a STATUS job.
- Requests (`requestStart`, `requestStop`, `requestRestart`) combine: stop or
  restart replaces what was pending, and start after a pending stop or
  restart becomes a restart.
- Lock timeouts: loop `mqttLoopLockTimeoutMs` (skips the pass); `startClient`
  at boot `mqttCallerLockTimeoutMs` (returns false).
