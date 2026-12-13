# Board pins

`config.h` includes the one board header, `esp32s3_custom_pcb.h`. It gives
the pins (`BOARD_*` macros, `BOARD_BUTTON_PINS`), `BOARD_NAME`, and the
checks `isValidGPIO()`, `isSafeGPIO()` and `getGPIODescription()`. The
dev-board headers (ESP32-C3, ESP32-S3 mini) were removed after release
v0.2.3.

The PCB, RevA (`esp32s3_custom_pcb.h`), ESP32-S3-MINI-1-N8, 8 MB flash:

- Printer UART TX 43, RX 44, DTR 15; LED strip data 14; status LED
  (WS2812) 16; buttons 1-4 on GPIO 8, 7, 6, 5 (J6, J5, J4, J3: front-left, back-left, back-right, front-right, facing the printer).
- eFuse enables: printer rail GPIO 9, LED strip rail GPIO 10, HIGH = on.
  Each is switched on by its own peripheral just before it starts
  (`PrinterManager::initialize()`, `LedEffects::begin()`), not in `setup()`,
  and driven LOW before every planned restart (`prepareForRestart()`).
- `isValidGPIO()` accepts only the pins the module breaks out, 0-21 and
  35-48: GPIO 22-25 do not exist on the S3 and 26-34 go to the module's
  flash.
- `BOARD_GPIO_MAP` marks each pin it lists: AVOID for strapping (0, 3, 45,
  46) and USB (19, 20); RESERVED for pins wired to one fixed function (9, 10,
  15, 16, 43, 44). `isSafeGPIO()` is true only for a valid pin that is
  neither. The button and LED strip pins stay SAFE because their drivers
  refuse any pin that is not.
- **No PSRAM. Never define `BOARD_HAS_PSRAM`, not even as 0**: the Arduino
  core tests it with `#ifdef`.

Pins are not settings. Every pin is wired on the board, so the loader puts
these constants in `RuntimeConfig`, removes pin keys and `board_type` that
older firmware stored in NVS, and the settings API refuses any pin change.
`BOARD_FIXED_PINS` lists every pin in use; a `static_assert` stops the build
if one is not on the module, is a strapping or USB pin, or is used twice. A
new board revision changes this header, and the build checks it.
