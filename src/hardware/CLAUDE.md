# Hardware: printer and buttons

Printer (CSN-A4L class, 9600 baud on UART1, `printer.cpp`):

- Pins are fixed in `src/config/boards/esp32s3_custom_pcb.h`, not
  settings: TX 43, RX 44, DTR 15. RX is set up but never read.
- Every print is a job on the print queue (`src/core/print_queue.*`,
  `printQueueDepth` deep): call `enqueuePrint(text, source)`, which never
  waits; a full queue returns false and the caller reports it (503 on the
  web, a log line on MQTT and buttons). One printer task (core 1, priority
  2) prints the jobs in order and is the only code that writes to the
  UART; it is on the watchdog only while it prints a job. Before its first
  byte it waits `printerSettleMs` after the eFuse came on
  (`getPowerOnMs()`).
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
  cycle (or a full reboot) brings the printer back. Nothing re-arms it yet.
- DTR is driven as an output, HIGH. On CSN printers DTR is probably the
  printer's busy output, so this may fight it and does no flow control. Open
  question; don't build on it.
- `PrinterManager` methods take its mutex through `ManagerLock`; the
  `...Internal` methods expect the caller to hold it.

Buttons (`hardware_buttons.cpp`): four, active low, polled from `loop()`,
in setup mode too. Memos, riddle, poke and the character test are built
from what is on the device, so they print with WiFi off; actions that need
the internet are refused with a log line while it is down.
A short press acts on release, a long press (2 s) acts while held. Each
press, release and long press logs one `BUTTONS` NOTICE line, numbered 1-4
as on the settings page. Rate limits are in `system_constants.h`.
