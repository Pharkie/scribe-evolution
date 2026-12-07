# src/core

Settings and NVS, WiFi and the setup AP, MQTT, locks, logging.

## Settings

- `RuntimeConfig` (`config_loader.h`) holds the NVS-backed settings and a
  few compile-time constants. Read it with `getRuntimeConfig()` (no lock).
  Change it only through ConfigManager (`saveNVSConfig`, `setRuntimeConfig`,
  `applyConfigChanges`), which takes its mutex.
- NVS namespaces: `scribe-app` for settings; `scribe-ap` for the setup AP
  password, made once per device by `network.cpp` and never returned by any
  API.
- An NVS key name is at most 15 characters. Keys are in `nvs_keys.h`, except
  the button keys built in a loop (`btn1_short_act` and so on).
- On load, a missing key is written with its default and an out-of-range
  number is replaced by its default; an over-long string is kept as stored.
  If the stored `board_type` is not this board, the GPIO keys reset to the
  board's defaults.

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
  exception: `MQTTManager::publishRawMessage` holds its mutex across the
  publish so the client cannot be destroyed under it; the esp-mqtt task never
  takes that mutex.
- `LOG_*` takes no application lock, so it is safe under a manager mutex,
  but never inside a critical section or spinlock: a log line allocates.
- Logging format and levels: see the root CLAUDE.md. Never print to
  `Serial` directly; LogManager's writer task does.

## MQTT

- One esp-mqtt client, owned by MQTTManager; esp-mqtt reconnects it. Stop
  and destroy run on a short-lived teardown task, never in the event handler
  or under the mutex.
- The broker is verified against the CA bundle (`crt_bundle_attach`), the
  same one HTTPS uses. Never call `arduino_esp_crt_bundle_set()` again: it
  frees the index a handshake may be reading.
- Inbound prints go through a 4-slot inbox to the `mqtt_print` task, so the
  event handler never prints or blocks.
- `testConnection` uses its own short-lived client; the running one is left
  alone.
