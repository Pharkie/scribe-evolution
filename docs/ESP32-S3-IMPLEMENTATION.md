# ESP32-S3 Implementation Guide

This document describes the ESP32-S3 variants support implementation for Scribe Evolution.

## Overview

Scribe Evolution supports two ESP32-S3 configurations:

### ESP32-S3R8 SuperMini (4MB Flash + 2MB PSRAM)

- **4MB flash**
- **2MB PSRAM** - Enabled for expanded memory capacity (~2.5MB total RAM)
- **Dual-core Xtensa LX7 @ 240MHz**
- **USB CDC** - Native USB support for programming and serial output
- **No OTA support** (4MB flash is too constrained for dual partitions)
- **Use case**: Development boards with PSRAM chip

### ESP32-S3 Custom PCB (8MB Flash, no PSRAM)

- **8MB flash** (double the 4MB variant)
- **No PSRAM** - Cost-optimized design (~512KB internal RAM only)
- **OTA support** via dual app partitions
- **eFuse protection circuits** for printer and LED power
- **Dual-core Xtensa LX7 @ 240MHz**
- **USB CDC** support
- **Use case**: Production custom PCB with eFuse protection

## Partition Layout

The PCB (8MB flash) uses `partitions_8mb_ota.csv`:

```
Offset     Size      Name      Type       Purpose
0x9000     32KB      nvs       data/nvs   Configuration storage
0x11000    8KB       otadata   data/ota   OTA boot selector
0x20000    2.5MB     app0      app/ota_0  Firmware
0x2A0000   2.5MB     app1      app/ota_1  Second slot (unused: no OTA code yet)
0x520000   2.9MB     littlefs  data/spiffs  Web assets and files
```

The 4MB S3 mini uses `partitions_4mb_no_ota.csv` (app at `0x20000`, 1.94MB; filesystem at `0x210000`, 1.94MB). The CSV files in the project root are the source of truth.

### Important Alignment Requirements

**App partitions must be 64KB (0x10000) aligned.** With a 32KB NVS and the OTA data partition in front, the first aligned address is `0x20000`, so that is where the app starts (not `0x10000`).

## Build Environments

### Production Build

```bash
pio run -e s3-pcb-prod      # the custom PCB
pio run -e s3-4mb-prod      # the 4MB S3 mini
```

- Optimized size (`-Os`)
- FastLED support enabled
- Debug level: minimal
- Target: deployment to hardware

### Development Build

```bash
pio run -e s3-4mb-dev
```

- Debug symbols (`-g3 -ggdb`)
- FastLED support enabled
- Debug level: verbose (5)
- Exception decoder enabled
- Target: development and debugging

## npm Scripts

```bash
npm run firmware:s3           # Build production firmware
npm run firmware              # Build all targets (including S3)
```

## Flash Commands

### Complete Flash (First Time)

```bash
esptool --port /dev/cu.usbmodem1101 erase-flash
esptool --port /dev/cu.usbmodem1101 --baud 921600 write-flash 0x0 scribe-esp32s3-mini-prod-complete.bin
```

### Firmware Only Update

```bash
pio run -e s3-4mb-prod --target upload
```

### Filesystem Only Update

```bash
pio run -e s3-4mb-prod --target uploadfs
```

## Memory Usage

Typical production build:

- **RAM**: ~58KB / 327KB (17.7%)
- **Flash**: ~1.5MB / 2.5MB (59.1%)

The S3 has significantly more RAM than the C3 (327KB vs 400KB), providing headroom for future features.

## Key Differences from ESP32-C3

| Feature           | ESP32-C3   | ESP32-S3 Mini       |
| ----------------- | ---------- | ------------------- |
| Flash Size        | 4MB        | 8MB                 |
| OTA Support       | No         | Table only, no code |
| App Partition     | 1.94MB     | 2.5MB (x2 for OTA)  |
| Filesystem        | ~1.94MB    | ~2.9MB              |
| Bootloader Offset | 0x0000     | 0x0000              |
| App Alignment     | Flexible   | 64KB required       |
| Upload Speed      | 460800     | 921600              |
| Cores             | 1 (RISC-V) | 2 (Xtensa LX7)      |
| RAM               | 400KB      | 327KB               |

## OTA Support (Future)

The partition table is OTA-ready but OTA firmware update code is not yet implemented. When needed:

1. Implement OTA update handler in firmware
2. Add OTA endpoint to web interface
3. Test dual-partition boot selection
4. Add rollback protection

The infrastructure is in place - only the application code is needed.

## GPIO Compatibility

All default GPIO assignments work identically:

- **Printer TX**: GPIO21 (default, configurable)
- **LED Strip**: Configurable via config.h
- **Buttons**: Configurable via config.h

No hardware or wiring changes needed when switching from ESP32-C3 to ESP32-S3.

## Troubleshooting

### Build Errors

**"Partition factory invalid: Offset not aligned"**

- Ensure app partitions start at 0x10000-aligned addresses
- Check `partitions_8mb_ota.csv` has factory at 0x10000

**Upload failures**

- Use data-capable USB cable (not charge-only)
- Try lower baud rate: `--baud 115200`
- Reset device before upload

### Runtime Issues

**Device not booting after flash**

- Verify correct partition table was used
- Check bootloader offset is 0x0000
- Erase flash and reflash completely

**OTA partition errors (when OTA is implemented)**

- Check otadata partition is valid
- Verify both app partitions have same size
- Ensure rollback protection is configured

## Files Modified for S3 Support

- `platformio.ini` - Added esp32s3_base, esp32s3-mini-prod, esp32s3-mini-dev
- `partitions_8mb_ota.csv` - Created S3-specific partition table
- `scripts/bin/build_firmware_release.py` - Added S3 chip detection
- `package.json` - Added firmware:esp32s3 script
- `docs/hardware.md` - Added S3 to supported devices
- `docs/build-instructions.md` - Added S3 build instructions
- `docs/quick-start.md` - Added S3 firmware option

## Verification

Successful build output should show:

```
RAM:   [==        ]  17.7% (used 58068 bytes from 327680 bytes)
Flash: [======    ]  59.1% (used 1549717 bytes from 2621440 bytes)
Building .pio/build/esp32s3-mini-prod/firmware.bin
esptool.py v4.5.1
Creating esp32s3 image...
Successfully created esp32s3 image.
========================= [SUCCESS] Took XX.XX seconds =========================
```

## Next Steps for Developers

1. **Test on actual ESP32-S3 hardware** - Verify GPIO compatibility
2. **Implement OTA updates** - Add web interface and update handler
3. **Performance testing** - Measure any improvements from dual-core
4. **Power consumption** - Compare against ESP32-C3
5. **LED effects** - Test FastLED performance on S3

## Notes

- No PSRAM variant chosen to keep costs down
- OTA partitions reduce available app space but enable wireless updates
- 3MB filesystem is sufficient for current web assets (~200KB compressed)
- Dual-core architecture available but not required for current functionality
- Same power requirements as ESP32-C3 (5V 2.4A+ for printer)
