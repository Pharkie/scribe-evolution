# Scribe Evolution

A WiFi thermal printer: ESP32-S3 firmware (C++, PlatformIO, Arduino core
2.0.17 on ESP-IDF 4.4) serving its own web interface (Alpine.js 3, Tailwind
CSS 4, esbuild). Write "Scribe Evolution", never just "Scribe"; UI
instructions say "Select", not "Click".

The only target is the owner's custom PCB, RevA: ESP32-S3-MINI-1-N8, 8 MB
flash, no PSRAM. Envs: `s3-pcb-dev` (debug) and `s3-pcb-prod` (release).

## Build and upload

```bash
npm install                    # once
pio run                        # s3-pcb-dev only
pio run -e s3-pcb-prod         # release
npm run build                  # web pages only: src/{web-static,js-source,css-source} -> data/
pio run -e s3-pcb-dev -t upload && pio run -e s3-pcb-dev -t uploadfs
```

A full CAD build or the prod firmware build goes to GitHub Actions: `scripts/ci-build enclosure|firmware [--download DIR]`; the local queue is for `--only` part builds and dev firmware. A change to test pieces, joints or labels also needs a local `RUN_SIZE=medium enclosure/py enclosure/model.py --only test` (CI skips stage 23).

`enclosure/py` (every enclosure build) and every `pio run` (`-t upload` and
`-t uploadfs` too) queue themselves through `~/.claude/bin/queue scribe build`,
waiting their turn, when run bare: don't wrap them. For pio,
`scripts/pio/queue.py` holds one place for the whole command, however many
envs, and builds with the queue's core share (`QUEUE_CORES`) unless `-j` is given. A wrapped call is fine: the inner one sees `HEAVY_RUN` and takes no
second place.

Every build, `upload` and `uploadfs` runs `npm run build` first (skipped when
the web sources are unchanged). Firmware and web pages are separate flash
images: an HTML, JS or CSS change reaches the board only with `uploadfs`, and
is checked there, on the real board.

**The owner flashes the board and opens the serial port**, unless he asks you
to. Unit tests (`pio test -e s3-pcb-test`) run on a board, by hand, only when
asked; don't build test envs. A USB port goes in the git-ignored
`platformio_override.ini`.

## Printer commissioning

Follow the [bench handover guide](docs/commissioning-handover.md) before
requesting wiring changes or flashing a diagnostic. Match the image to
the requested result, carry forward approvals and confirmed connections,
and give the next action after each check or interruption.

## Rules the code won't tell you

- **Never open `src/config/device_config.h`** or any `device_config.h*` but
  the example: it may hold the owner's real credentials. Read
  `device_config.h.example`. No change may need a new value in his copy.
- **Never edit `data/`**: `npm run build` generates it.
- **Never hardcode a GPIO pin outside the board header.** Every pin is fixed
  in `src/config/boards/esp32s3_custom_pcb.h` (included by `config.h`), not a
  setting; `BOARD_FIXED_PINS` is checked by a `static_assert` at build time.
- **Never define `BOARD_HAS_PSRAM` on a no-PSRAM board, not even as 0.** The
  Arduino core tests it with `#ifdef`, so `=0` turns PSRAM on.
- **Keep `-DFASTLED_RMT_MAX_CHANNELS=1 -DFASTLED_RMT_BUILTIN_DRIVER=1`** in
  platformio.ini: without them FastLED uses its own, less stable RMT driver.
  FastLED is pinned at 3.10.3 because 3.10.10 does not compile here.
- **App partitions start on a 0x10000 boundary** (0x10000, 0x20000,
  0x310000), or the bootloader rejects them. A new partition table needs a
  full flash erase.
- **Never `thread_local`.** IDF copies the whole thread-local segment onto
  every task's stack, the 1 KB IPC tasks' included, so a few hundred bytes
  panic at boot (ipc1 stack canary). The build fails if it is not 0 bytes.
- **Fail fast.** No fallback values, no defensive empty arrays, no "just in
  case" defaults. Missing data is an error, or `null`.

## Web API

- Every POST answers **200 with an empty body**, or **non-200 with JSON
  `{"error": "..."}`**; the client reads the body only on failure. Two
  exceptions: `POST /api/content/{type}` answers
  **202 `{"job": id}`** (503 when busy), and the page polls
  `GET /api/jobs/{id}` with `pollJob()` until `{"state":"done","header","body"}`
  or `{"state":"failed","error"}`; `POST /api/config` returns
  `{"restart": true, "reason": "wifi_change"}` when the WiFi network changed.
- Online content and every HTTPS call run only on the worker task
  (`src/core/worker.h`), never in a handler or on loop (one exception until
  round 2's P2b-2: a button that sends to MQTT).
- No login. Every `/api` route goes through `guardedHandler` (same-origin
  checks, `X-Scribe-Request: 1`, JSON bodies), and the frontend calls the API
  only through `apiFetch()` (`src/js-source/api/http.js`). See
  `src/web/CLAUDE.md`.
- To read a running board:
  `curl -H 'X-Scribe-Request: 1' http://scribe-<name>.local/api/diagnostics`
  (firmware version, heap, largest free block, uptime, flash) and
  `/api/config` (settings; secrets show only as set or not).

## Frontend

Use Alpine's own reactivity: a store per page, getters for derived values,
`$watch` or `x-effect` when something must react. Never write your own cache,
watcher, event bus or invalidation. While data loads, leave it `null` and gate
the template with `x-if`.

## Firmware

- Settings are about 60 NVS keys (`src/core/nvs_keys.h`, exposed by
  `src/web/config_field_registry.cpp`), held with compile-time constants in
  one `RuntimeConfig`. `default` prefix (`defaultMqttServer`): an NVS key's
  first-boot value, from `device_config.h`. No prefix: a compile-time
  constant (`src/config/system_constants.h`).
- Logging, config, MQTT, the HTTP client and LEDs are mutex-guarded
  singletons (`ManagerLock`), started in `setup()` before any task uses them.
- Content generators return the body; `executeContentAction`
  (`src/utils/content_actions.cpp`) adds the header. Web (a finished job): `{header, body}`.
  MQTT: `{header, body, sender}`. Printed: header, blank line, body.

## Logging

One line per event, in ESP-IDF's shape (level letter, ms since boot, tag):

```text
E (12345) MQTT: connect failed: not authorised
```

- `LOG_ERROR`, `LOG_WARNING`, `LOG_NOTICE` (`E`, `W`, `I`), each
  `(tag, format, ...)`. Dev builds print NOTICE and up, release builds
  WARNING and up (`APP_LOG_LEVEL` in platformio.ini).
- Use them, not `Serial.print`. No `\n`, emoji or banners; never a password
  or key. Give the numbers an agent needs: ms, HTTP status, bytes, heap.
- A log line allocates, so never log inside a critical section.

## Folder notes

Read the folder's note before editing there:

- `src/web/CLAUDE.md`: access model, request guard, API contract
- `src/core/CLAUDE.md`: config and NVS, adding a setting, locks
- `src/leds/CLAUDE.md`: LED effects and FastLED
- `src/config/boards/CLAUDE.md`: PCB pins, eFuses, reserved pins
- `src/hardware/CLAUDE.md`: printer UART, rotation, eFuse latch

## Commits

Commit each working step, one change per commit, saying why. The repo is
public: never commit a secret, a real network name, or the name of anyone in
the owner's house.
