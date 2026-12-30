# Scripts Overview

## Structure

- `scripts/bin`: entry points you run directly.
- `scripts/pio`: PlatformIO extra scripts (imported by PlatformIO, not run directly).
- `scripts/lib`: utilities imported by other scripts.
- `scripts/templates`: templates used by the release script.

## The web build's first step

- `clean-data.js`: run first by `npm run build` and `npm run dev`. Stops with
  "Run `npm install`" when a package in `package.json` is missing, then empties
  `data/`.

## Entry points (`scripts/bin`)

- `build_firmware_release.py`: release pipeline (`npm run firmware`). Copies the
  project to a temporary folder, writes a cleaned `device_config.h` there, builds
  the `[release]` envs from `platformio.ini`, and writes `firmware/<env>/` with
  a single merged image flashed at `0x0`. Your working tree and your real
  `device_config.h` are never touched. `--dry-run` prints the merged layout read
  from the partition table; `--env a,b` picks other envs.
- `generate_config_example.py`: `npm run config:example`. Rewrites the tracked
  `src/config/device_config.h.example` from your `device_config.h`, replacing
  every string value with a `YOUR_*` placeholder. Run by hand, never by a build.
- `optimize_filesystem.py`: clears `data/`, copies `src/web-static/` into it and
  gzips what the device can serve compressed. Run by `npm run build`.
- `printer_discovery_sim.py`: pretends to be other printers on your MQTT broker,
  so you can see printer discovery with only one board. Credentials come from
  `scripts/.mqtt_secrets` (copy `.mqtt_secrets.example`) or the command line.

## PlatformIO extra scripts (`scripts/pio`)

- `ensure_device_config.py`: pre-build. Copies `device_config.h.example` to
  `device_config.h` when the latter is missing (a fresh clone). Never touches an
  existing file or a tracked one.
- `build_frontend.py`: pre-action on the firmware and filesystem targets. Runs
  `npm run build` once, and skips it when the frontend inputs are unchanged.
- `queue.py` / `queue_holder.py`: pre-script. A bare `pio run` that builds or
  uploads waits for one place in the machine queue and holds it until
  pio ends. With `-t monitor` in the same command the place goes back when the
  build or upload ends, so the serial monitor never holds one. It sets
  `RUN_KEY` and `RUN_SIZE` for the queue from `scripts/queue_history.py`.
- `build_upload_monitor.py`: custom target `build_upload_monitor`: upload
  filesystem, upload firmware, start the serial monitor. Stops on the first
  failure.

## Utilities (`scripts/lib`)

- `config_cleaner.py`: the single place that turns a config into a safe one.
  Every string declaration (`const char *`, `char[]`, `String`, `#define`) gets
  a `YOUR_*` placeholder unless its name is on the short allow-list
  (`defaultTimezone`). A second net aborts if anything key-like survives.
  `python3 scripts/lib/config_cleaner.py check FILE` exits 1 when FILE holds a
  real value.

## Recommended flows

- Development: `pio run` (builds `s3-pcb-dev`), then `-t upload` and `-t uploadfs`.
- Release: `npm run firmware`.
- Before committing a change to `device_config.h.example`: `npm run config:check`.
