# Build Instructions

How to build and flash Scribe Evolution from source. The product is the custom
PCB (ESP32-S3-MINI-1-N8, 8 MB flash, no PSRAM). Its environments are
`s3-pcb-dev` and `s3-pcb-prod`. The other boards still have environments but
are opt-in.

## Overview

Two build steps, both run for you by PlatformIO:

1. **Frontend** (`npm run build`): Tailwind CSS, esbuild JavaScript, then gzip,
   all written to `data/`.
2. **Firmware and filesystem**: PlatformIO compiles the C++ and builds the
   LittleFS image from `data/`.

The firmware and the filesystem are separate flash images. A change to HTML,
CSS or JavaScript needs the filesystem uploaded (`uploadfs`), not only the
firmware.

## Prerequisites

- Node.js 24 (see `.nvmrc`)
- PlatformIO (`pip install platformio`, or the VS Code extension)
- Python 3.7 or later

```bash
npm install
```

## Configuration

```bash
cp src/config/device_config.h.example src/config/device_config.h
```

Edit `device_config.h` with your WiFi, MQTT and API settings. The file is
git-ignored. If it is missing, the first build copies the example for you, with
placeholder values.

Builds never rewrite the tracked `device_config.h.example`. To update the
template after adding a setting, run `npm run config:example`: it replaces
every string value in your `device_config.h` with a `YOUR_*` placeholder and
stops if anything that looks like a secret is left. Review the diff before you
commit. `npm run config:check` tells you whether the example holds any real
value.

## Building

A bare `pio run` builds only `s3-pcb-dev`.

```bash
pio run                       # s3-pcb-dev (debug)
pio run -e s3-pcb-prod        # PCB release build

pio run -e c3-4mb-prod        # opt-in: ESP32-C3, 4 MB
pio run -e s3-4mb-prod        # opt-in: ESP32-S3 mini with PSRAM, 4 MB
```

The frontend is built once per build, by a pre-action on the firmware and the
filesystem image. If nothing under `src/css-source`, `src/js-source` or
`src/web-static` changed, the npm step is skipped.

### Environments

| Env                          | Board                                           | Flash | Partition table             |
| ---------------------------- | ----------------------------------------------- | ----- | --------------------------- |
| `s3-pcb-dev`, `s3-pcb-prod`  | Custom PCB RevA (ESP32-S3-MINI-1-N8)            | 8 MB  | `partitions_8mb_ota.csv`    |
| `s3-4mb-dev`, `s3-4mb-prod`  | ESP32-S3 mini with 2 MB PSRAM                   | 4 MB  | `partitions_4mb_no_ota.csv` |
| `c3-4mb-dev`, `c3-4mb-prod`  | ESP32-C3 mini (LEDs off: FastLED crashes there) | 4 MB  | `partitions_4mb_no_ota.csv` |
| `s3-pcb-test`, `c3-4mb-test` | Unit tests                                      |       |                             |
| `c3-mqtt-poc`                | MQTT proof of concept probe                     |       |                             |

The partition tables put the app at `0x20000`, the filesystem partition is
named `littlefs`.

## Uploading

Plug the board in by USB. Upload the firmware and the filesystem:

```bash
pio run -e s3-pcb-dev -t upload
pio run -e s3-pcb-dev -t uploadfs
```

`pio run -e s3-pcb-dev -t build_upload_monitor` does both and then opens the
serial monitor.

### Your USB port

PlatformIO finds the port by itself. If you need to fix it (two boards plugged
in, say), put it in `platformio_override.ini` in the project root. The file is
git-ignored, so your port never lands in the repo:

```ini
[env:s3-pcb-dev]
upload_port = /dev/cu.usbmodem1101
monitor_port = /dev/cu.usbmodem1101
```

## Frontend only

```bash
npm run build    # minified CSS and JS, gzip
npm run dev      # unminified
```

Sources: `src/web-static/` (HTML, images), `src/js-source/` (Alpine.js and
page code), `src/css-source/` (Tailwind input). Output goes to `data/`, which is
generated and git-ignored: never edit it.

## Release binary

```bash
npm run firmware                      # the [release] envs in platformio.ini
python3 scripts/bin/build_firmware_release.py --env c3-4mb-prod
python3 scripts/bin/build_firmware_release.py --dry-run
```

The script builds in a temporary copy of the project with every string value in
`device_config.h` replaced by a placeholder, so your working tree and your real
`device_config.h` are never touched. It writes `firmware/<env>/` with
`scribe-<env>-complete.bin`, a single image flashed at `0x0`.

`--dry-run` prints the layout of the merged image, read from the env's
partition table. For the PCB:

| Offset     | Contents                                                          |
| ---------- | ----------------------------------------------------------------- |
| `0x0`      | bootloader                                                        |
| `0x8000`   | partition table                                                   |
| `0x11000`  | `boot_app0.bin` (the OTA data partition, from the 8 MB OTA table) |
| `0x20000`  | app (`app0`)                                                      |
| `0x520000` | LittleFS image                                                    |

## Tests

```bash
./run_tests.sh              # s3-pcb-test, needs a board on USB
./run_tests.sh c3-4mb-test
```

See [testing.md](testing.md). Tests are not part of routine builds.

## Troubleshooting

- **Unknown environment**: use one of the names in the table above.
- **Blank page after upload**: you uploaded the firmware but not the
  filesystem. Run `uploadfs`.
- **`Offset not aligned` when building**: an app partition must start on a
  `0x10000` boundary.
- **Changed a partition table**: erase the flash first
  (`pio run -e s3-pcb-dev -t erase`), or the board keeps the old table.
