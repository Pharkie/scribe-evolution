# Hardware: printer and buttons

Printer (CSN-A4L class, 9600 baud on UART1, `printer.cpp`):

- Pins are fixed in `src/config/boards/esp32s3_custom_pcb.h`, not
  settings: TX 43, RX 44, DTR 15.
- **Paper.** RX is read only for the paper state: `queryPaper()` empties
  RX, sends `DLE EOT 4` (10 04 04) and waits up to `printerStatusReplyMs`
  (200 ms) for one byte. The printer answers in 1-2 ms, even mid-job: 0x12
  with paper, 0x72 with the roll out; `(reply & 0x60) == 0x60` is out (board
  test, 8 Dec 2026). No reply is UNKNOWN, logged once per silence, and
  treated as paper in: a printer that stops answering never holds prints.
  `ESC v 0` never answers on this printer and `GS r 1` adds nothing.
  The state is one atomic (`PaperState` UNKNOWN/IN/OUT in the low two bits,
  `millis()` it went out in the rest), read by any task without the lock:
  the status LED, `/api/printer`, `/api/diagnostics`, the MQTT status.
- **When it asks:** the printer task asks before every job and after every
  job (a few ms each). Paper going out while idle is seen at the next job.
- **Hold:** out before a job, the job is held at the head and the rest wait
  in the queue in order (`enqueuePrint` still accepts until the queue is
  full). While out the task asks every `paperCheckMs` (2 s) and prints
  nothing, power-cycle jobs included. Out after a job: the job probably ran
  out part way, so it is held and prints again; if the roll ran out just
  after it finished, that is one duplicate slip.
- **Back:** out to in prints `paperBackMessage` (timestamp header, "Scribe
  Evolution is back. Thanks for the new paper.") through `printWithHeader`,
  then the held jobs. Out to no reply prints the held jobs without it.
  Log lines: `W PRINTER: paper out, N held` and `I PRINTER: paper back
  after N s, N held` (N held counts the queue and the held job).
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
