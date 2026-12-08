# Hardware: printer and buttons

Printer (CSN-A4L class, 9600 baud on UART1, `printer.cpp`):

- Pins are fixed in `src/config/boards/esp32s3_custom_pcb.h`, not
  settings: TX 43, RX 44, DTR 15.
- RX is read only by a paper status PROBE, to be replaced once the owner's
  test shows which query works. After the first settle wait, and at the end
  of every job, the printer task empties RX and sends `ESC v 0`
  (1B 76 00), `GS r 1` (1D 72 01) and `DLE EOT 4` (10 04 04) one at a time,
  waiting up to `printerStatusReplyMs` for a byte after each, and logs
  `PRINTER: status ESC v (job end) -> 0x12 in 15 ms` or `-> no reply`. The
  last raw reply of each is in the `printerStatus` object of
  `/api/diagnostics`. Nothing acts on it yet: no page, LED or print hold.
- Every print is a job on the print queue (`src/core/print_queue.*`,
  `printQueueDepth` deep): call `enqueuePrint(text, source)`, which never
  waits; a full queue returns false and the caller reports it (503 on the
  web, a log line on MQTT and buttons). One printer task (core 1, priority
  2) prints the jobs in order and is the only code that writes to the
  UART; it is on the watchdog only while it prints a job. Before its first
  byte of every job it waits until `printerSettleMs` have passed since the
  eFuse came on (`getPowerOnMs()`), so the first job after a power-cycle
  waits too.
- The printer is mounted upside down. `configureInternal()` sends ESC @, the
  heating settings, then ESC { 1 (180 degree rotation) at the start of
  every print job (about 350 ms), because the printer forgets them whenever
  its power comes on after the ESP32's: USB first and the rocker later, or
  after its eFuse trips. Rotation also reverses the line
  order, so `printWrappedInternal()` prints lines last to first and the
  header after the body.
- The printer's power rail has an eFuse, switched on (GPIO 9 HIGH) in
  `initialize()` just before the UART starts, which stops boot gibberish.
  If the mutex or the UART fails, it goes back LOW and `isReady()` stays
  false: the printer task drops jobs with an error line.
  The eFuse is believed to be the latch-off kind: after a fault only a power
  cycle (or a full reboot) brings the printer back. `powerCycle()` (eFuse
  LOW for `printerPowerCycleOffMs`, then HIGH) does it: it is a job on the
  print queue (`enqueuePowerCycle()`, `POST /api/printer/power-cycle`, the
  button on the diagnostics page), run by the printer task, never on
  async_tcp. `setup()` drives GPIO 9, 10, 14 and 16 LOW first of all. In safe
  mode the eFuse stays LOW until the first print job switches it on.
- DTR (GPIO 15) is an input with pull-up and no flow control
  (`printerDtrFlowControl = false`). On CSN printers it is probably the
  printer's busy output. At boot `setup()` reads it with pull-up and
  pull-down before the printer is powered, and the printer task does so again
  after the first settle wait; both are logged (`DTR` tag): equal readings
  mean the printer drives the line, readings that follow the pull mean it
  floats. Each print job logs the level at its start and end. Don't build
  flow control until the owner has read those lines.
- `PrinterManager` methods take its mutex through `ManagerLock`; the
  `...Internal` methods expect the caller to hold it.

Buttons (`hardware_buttons.cpp`): four, active low, polled from `loop()`,
in setup mode too. Memos, riddle, poke and the character test are built
from what is on the device, so they print with WiFi off; actions that need
the internet are refused with a log line while it is down.
A short press acts on release, a long press (2 s) acts while held. Each
press, release and long press logs one `BUTTONS` NOTICE line, numbered 1-4
as on the settings page. Rate limits are in `system_constants.h`.
