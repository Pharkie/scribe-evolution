# src/core

Settings and NVS, WiFi and the setup AP, MQTT, locks, logging.

## Settings

- `RuntimeConfig` (`config_loader.h`) holds the NVS-backed settings and a
  few compile-time constants, in three slots. One is current.
- Read with `getRuntimeConfig()`: never blocks. Inside a `ConfigScope` it
  returns the slot that was current when the scope opened, for the whole
  scope; outside one it returns the current slot and counts an unscoped
  read (`getUnscopedConfigReads()`). Open one scope per unit of work
  (`guardedHandler` does, for every `/api` request); scopes nest. Don't
  hold an unscoped reference across slow work: after two more saves and
  `configSlotReuseGraceMs` its slot can be reused. `loop()` opens one
  scope per pass (and `setup()` one for all of boot), which covers the
  buttons; the worker, the printer task and the esp-mqtt task each open
  one per job or event. `getUnscopedConfigReads()` stays 0: a new task
  that reads settings opens its own scope.
- The pin is a fixed table of {task, slot, depth} in `config_loader.cpp`,
  not `thread_local`; a full table aborts. Device names
  (`getLocalPrinterName()` and friends) return a `NameBuf` by value.
- Change settings only through `ConfigManager::update(mutator, errorMsg)`
  (or `applyConfigChanges(json)` / `saveNVSConfig(config)`, which wrap it).
  It takes the writer mutex (only writers do; `configWriterLockTimeoutMs`),
  copies the current slot into a free one, runs the mutator on the copy,
  saves the changed keys, then makes the copy current and moves the
  caller's scope to it. It returns an HTTP status: 400 refused, 503 busy
  (another save, or no free slot), 500 NVS failed (old values written
  back). Never write a slot any other way.
- `ConfigManager::applyJsonToConfig()` validates a JSON change on any copy
  without side effects: handlers try it first, then save. A slow step
  is queued on the worker after the save.
- String limits are the `cfgMax*` block in `system_constants.h`; the
  registry and the loader use only those names.
- NVS namespaces: `scribe-app` for settings; `scribe-ap` for the setup AP
  password, made once per device by `network.cpp` and never returned by any
  API.
- An NVS key name is at most 15 characters. Keys are in `nvs_keys.h`, except
  the button keys built in a loop (`btn1_short_act` and so on).
- On load, a missing key is written with its default and an out-of-range
  number is replaced by its default; an over-long string is kept as stored.
- Pins are not settings: the loader puts the board's pins in every slot
  and removes pin keys older firmware stored (`NVS_LEGACY_PIN_KEYS`).

## Restarts and safe mode

Restart only with `scheduleRestart(delayMs, reason)` (`system_health.h`):
never `ESP.restart()` or `delay()` then restart in a handler. A 4 KB task
waits, drives the eFuse enables (GPIO 9, 10) LOW for `restartPrepareMs`
and restarts; the reason is kept in RTC memory and logged at the next
boot. Three crashes in a row, each under `bootLoopWindowMs` after its
boot, start safe mode (`isSafeMode()`): magenta status LED, a normal
restart after `safeModeExitMs`.

## The worker

`worker.{h,cpp}`: one task (core 0, priority 1, `workerStackBytes`) fed by a
queue of jobs (`workQueueDepth`). **Online content and every APIClient call
run only on the worker**, never on loop or async_tcp (both are on the 8 s
watchdog; a TLS handshake or an AI reply can take longer). Online content is
JOKE, QUOTE, QUIZ, NEWS, UNBIDDEN_INK and the AI key test; memos, riddle,
poke and the character test read only the device and may also run on loop
for a button that prints here. APIClient refuses (LOG_ERROR naming the task,
returns "") a call from any task but the worker (`workerTaskHandle()`).
Every attempt is bounded (connect, TLS handshake, read; `api*` and `ai*`
constants) and no attempt starts that could end past
`apiRequestDeadlineMs`. The body read is bounded too: APIClient reads it
itself (`readBody`), since HTTPClient's has no timeout; a stall of the read
timeout, or the attempt passing its bound, fails the attempt. **Every MQTT publish also runs on the worker**: a
button bound to a topic (one job: generate, then publish),
`/api/print-mqtt`, and this printer's status (heartbeat and connect; at
most one STATUS job waits at a time). Producers never wait: `submitPrintJob()` (buttons, Unbidden
Ink) and `submitWebJob()` (web, see `src/web/CLAUDE.md`) return false or 0
on a full queue. Each job runs in its own `ConfigScope`. Its result is
delivered to the print queue or a web job slot (`jobsMutex`, held only to
copy Strings); a new delivery (such as an MQTT publish) is a `Delivery`
value and a case in `deliver()`. The worker is not on the watchdog: a timer
restarts the device when a job passes `workerJobHardLimitMs`, culprit
`worker:<kind>`.

**The content stock.** The worker keeps one finished result (header and
body) of each online type that costs nothing to fetch: JOKE, QUOTE, QUIZ,
NEWS. Never UNBIDDEN_INK or anything that spends the owner's AI credit. The
stock is owned by the worker task alone (no lock); other tasks see only an
atomic copy of each fetch time, through `contentStockAge()`, which
`/api/diagnostics` shows as `contentStockAgeMs` (null = empty). A CONTENT
job of a stocked type (web, button, MQTT topic) takes it and is delivered at
once with no fetch (the done line says "from stock"); stocked news older
than `newsStockMaxAgeMs` (15 min) is dropped and fetched fresh. The loop has
three states: a job from the queue first; a refill, only when the queue is
empty, one type at a time through `executeContentAction` with the normal
bounds and supervisor, the queue checked again before the next; idle,
blocked in `xQueueReceive` for up to `workerIdleCheckMs`. So a job waits
behind at most one refill. Refills run only with WiFi up (not AP mode), the
clock synced and not in safe mode; a failed one logs once and that type is
tried again after `contentStockRetryMs` (5 min).

## Time zone

`src/utils/time_utils.cpp`. **Every call on ezTime's `localTZ` is inside the
small helpers at the top of that file, under `tzMutex`** (100 ms bound; the
lock is held only around the ezTime call and nothing logs inside it). Check
with `grep -n "localTZ\." src`: only the helpers match. Loop, async_tcp, the
printer task, the esp-mqtt task and the worker read the time through
`getFormattedDateTime()`, `getMemoTime()`, `getLocalHour()` and the others.

Every zone's rule is built into the firmware, with no online lookup:
`src/config/tz_rules.h` holds the name of each zone the page offers (every
`id` and alias in `src/web-static/resources/timezones.json`) and its POSIX
rule, such as `GMT0BST,M3.5.0/1,M10.5.0`, which gives every year's clock
changes offline. `updateTimezone(name)` binary-searches the table (exact
match) and applies the rule with `setPosix()` under `tzMutex`; an empty or
unknown name returns false and changes nothing. `isKnownTimezone()` is what
the settings field validator calls, so a save with an unknown zone is a 400
before anything is stored. There is no fallback: boot applies the configured
zone in `setup()` (`applyConfiguredTimezone()`, before WiFi and NTP) and, if
it is empty or unknown, logs an error and runs on UTC.

`tz_rules.h` is generated, never edited: when the tz database changes (a
new tzdata release, or a changed `timezones.json`), run
`python3 src/config/make_tz_rules.py` (`--zoneinfo DIR`, default
`/usr/share/zoneinfo`) and commit the output. The script reads each name's
TZif footer, stops on a name with no file or footer, rewrites rules into
ezTime's dialect (it reads a DST offset field as the shift from standard
time, has no negative transition hours, no `Jn` dates) and checks every rule
against Python's zoneinfo with a port of ezTime's parser. One rule it cannot
express is approximated, and listed in the header and the script's output:
America/Nuuk starts DST at Sunday 00:00 instead of Saturday 23:00, so clocks
are one hour late for one hour a year. The tz version is `tzDatabaseVersion`.

NTP is ezTime's own (`setupTime()`); it needs no network lock: it makes its
own `WiFiUDP`.

## Adding a setting

1. First-boot value `default<Name>` in `src/config/system_constants.h`.
   `device_config.h` holds only the defaults already in its example (WiFi,
   MQTT, API keys, owner, time zone, Unbidden Ink); a new value there
   breaks the owner's private copy.
2. Key in `nvs_keys.h`.
3. Field in `RuntimeConfig`.
4. `config_loader.cpp`: `loadNVSConfigInternal` (with its range),
   `loadDefaultConfigInternal`, `saveNVSConfigInternal`.
5. `src/web/config_field_registry.cpp` (path, validation, range) and the
   GET `/api/config` output in `src/web/api_config_handlers.cpp`.
6. The settings store and page in `src/js-source` and `src/web-static`.

A compile-time constant goes in `system_constants.h` with no `default`
prefix, and is read from there; it needs no NVS key or registry entry.

## Locks

- Each manager (ConfigManager, MQTTManager, APIClient, LedEffects,
  PrinterManager) creates its FreeRTOS mutex in `begin()` or
  `initialize()`, not in the constructor (static init runs before the
  scheduler), and takes it through `ManagerLock`.
- Holding a manager's mutex, don't call another manager, wait on the
  network or `delay()`. Copy what you need, release, then act. The one
  exception: `MQTTManager::publishRawMessage`, called only on the worker,
  holds its mutex across the publish (waiting at most `mqttNetworkTimeoutMs`
  for it) so the client cannot be destroyed under it; the esp-mqtt task
  never takes that mutex. Every other MQTT lock take is bounded: loop
  `mqttLoopLockTimeoutMs` (skips the pass), `startClient` at boot
  `mqttCallerLockTimeoutMs` (returns false).
- `LOG_*` takes no application lock, so it is safe under a manager mutex,
  but never inside a critical section or spinlock: a log line allocates.
- The settings writer mutex comes first in the lock order: a mutator may
  not take another manager's lock. The settings spinlock is a leaf.
- Logging format and levels: see the root CLAUDE.md. Never print to
  `Serial` directly; LogManager's writer task does.

## MQTT

- One esp-mqtt client, owned by MQTTManager; esp-mqtt reconnects it. Stop
  and destroy run on a short-lived teardown task, never in the event handler
  or under the mutex.
- The broker is verified against the CA bundle (`crt_bundle_attach`), the
  same one HTTPS uses. Never call `arduino_esp_crt_bundle_set()` again: it
  frees the index a handshake may be reading.
- The event handler checks an inbound print (rate limit, JSON, lengths) and
  puts it on the print queue with `enqueuePrint()`, which never waits; it
  never prints or blocks.
- `testConnection` uses its own short-lived client; the running one is left
  alone.
- Publishes run only on the worker (`publishRawMessage`'s one caller chain
  is `deliver()` in `worker.cpp`); loop and async_tcp queue a job instead.
- The status payload carries `resetReason` and `restartCulprit`, named as
  in `/api/diagnostics`; receivers read only the fields they know.
- A settings save never starts or stops the client itself: it posts one
  request (`requestStart`, `requestStop`, `requestRestart`, an atomic) and
  answers 200. `handleConnection()` applies it on loop's next pass that gets
  the lock, so a publish holding the lock cannot lose it. Requests combine:
  stop or restart replaces what was pending, and start after a pending stop
  or restart becomes a restart. Safe mode starts nothing. Boot's own
  `startClient()` in `setup()` is unchanged.
- The print topic follows the mDNS name in use (`getLocalPrinterName()`,
  at most `cfgMaxOwnerLength + 2`: the longest `-9` suffix). When the topic
  built now differs from the one last subscribed, `handleConnection()`
  unsubscribes the old, subscribes the new, logs one line and queues a
  STATUS job. Both topics are kept under the MQTT mutex.
