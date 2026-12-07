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
  without side effects: handlers try it first, then do slow steps (time
  zone lookup) without a lock, then save.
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
`apiRequestDeadlineMs`. **Every MQTT publish also runs on the worker**: a
button bound to a topic (one job: generate, then publish),
`/api/print-mqtt`, and this printer's status (heartbeat and connect; at
most one STATUS job waits at a time). Producers never wait: `submitPrintJob()` (buttons, Unbidden
Ink) and `submitWebJob()` (web, see `src/web/CLAUDE.md`) return false or 0
on a full queue. Each job runs in its own `ConfigScope`. Its result is
delivered to the print queue or a web job slot (`jobsMutex`, held only to
copy Strings); a new delivery (MQTT publish, time zone) is a `Delivery`
value and a case in `deliver()`. The worker is not on the watchdog: a timer
restarts the device when a job passes `workerJobHardLimitMs`, culprit
`worker:<kind>`.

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
  `mqttLoopLockTimeoutMs` (skips the pass), start and stop
  `mqttCallerLockTimeoutMs` (return false; the settings save answers 503).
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
