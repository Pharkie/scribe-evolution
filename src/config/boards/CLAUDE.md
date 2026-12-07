# Board pin files

`board_pins.h` includes one header here, chosen by the build flag
(`-DBOARD_ESP32S3_CUSTOM_PCB` for the PCB envs). The header gives the pin
defaults (`BOARD_*` macros), `BOARD_NAME`, and the checks `isValidGPIO()`,
`isSafeGPIO()` and `getGPIODescription()`. The C3 and S3-mini headers belong
to the opt-in dev boards, which are being removed.

The PCB, RevA (`esp32s3_custom_pcb.h`), ESP32-S3-MINI-1-N8, 8 MB flash:

- Printer UART TX 43, RX 44, DTR 15; LED strip data 14; status LED
  (WS2812) 16; buttons 5, 6, 7, 8.
- eFuse enables: printer rail GPIO 9, LED strip rail GPIO 10, HIGH = on.
  Each is switched on by its own peripheral just before it starts
  (`PrinterManager::initialize()`, `LedEffects::begin()`), not in `setup()`.
- Pins to avoid: 0, 3, 45, 46 (strapping) and 19, 20 (USB). GPIO 22-25 do
  not exist on the S3 and 26-34 go to the module's flash, but
  `isValidGPIO()` accepts 0-48, so it does not catch them.
- **No PSRAM. Never define `BOARD_HAS_PSRAM`, not even as 0**: the Arduino
  core tests it with `#ifdef`.

These are defaults only. The pins in use are NVS settings, checked against
`isSafeGPIO()` when saved. `BOARD_NAME` is stored in NVS (`board_type`); if a
different board boots, every GPIO setting is reset to the new board's
defaults (`config_loader.cpp`).
