# Hardware: printer and buttons

Printer (CSN-A4L class, 9600 baud on UART1, `printer.cpp`):

- Pins are fixed in `src/config/boards/esp32s3_custom_pcb.h`, not
  settings: TX 43, RX 44, DTR 15.
- **Ready.** RX is read only for the printer's state: `queryStatus()`
  empties RX and sends four standard ESC/POS real-time queries, waiting up
  to `printerStatusReplyMs` (200 ms) for one byte after each. The printer
  answers in 1-2 ms, even mid-job; 0x12 is "all fine" for each.
  `DLE EOT 1` (10 04 01): bit 3 (0x08) offline. `DLE EOT 2` (10 04 02):
  bit 2 (0x04) cover open, bit 5 (0x20) stopped for paper end, bit 6 (0x40)
  error. `DLE EOT 3` (10 04 03): bit 3 (0x08) auto-cutter error, bit 5
  (0x20) unrecoverable error, bit 6 (0x40) auto-recoverable error such as
  head temperature. `DLE EOT 4` (10 04 04): `(reply & 0x60) == 0x60` paper end (board
  test, 8 Dec 2026: 0x12 with paper, 0x72 with the roll out). Ready = paper
  in AND online with the lid closed AND no error. States: IN (ready), OUT
  (paper end), LID_OPEN (lid open or offline), ERROR (any EOT 3 bit above,
  or EOT 2 bit 6), UNKNOWN (never asked, or no reply to any of the four,
  logged once per silence). A single query with no reply
  counts as fine: a printer that stops answering never holds prints. Every
  state change logs the raw replies, `PRINTER: status 1=0x12 2=0x16
  3=0x12 4=0x12 -> lid open` (`--` for no reply), so a board test can confirm the
  bits. The paper sensor sees a roll as soon as it is dropped in, before the
  lid is closed: printing on paper alone lost the back message and two held
  jobs into an open lid (board test, 8 Dec 2026). `ESC v 0` never answers on
  this printer. **No sensor sees a paper jam**: the paper sensor still
  reads paper, so a jam is caught only if it raises an error bit (a hot
  head should set EOT 3 bit 6). After a jam on 8 Dec 2026 six jobs heated
  one spot and burnt out the printer: it fed but printed blank, its own
  self-test too, even on a bench 5 V supply. A jam can destroy one of
  these printers (`docs/hardware.md`). The state is one atomic
  (`PaperState` in the low three bits,
  `millis()` it stopped being ready in the rest), read by any task without
  the lock: the status LED, `/api/printer`, `/api/diagnostics`, the MQTT
  status (`paper`: `in`, `out`, `lidOpen`, `error`, `unknown`).
- **When it asks:** the printer task asks before every job and after every
  job (a few ms each), and while idle every `printerIdleCheckMs` (2 s) once
  the printer is powered and `printerSettleMs` has passed since power-on
  (not in safe mode before the first job). So the lid opening or the paper
  going out is seen within about 2 s with nothing printing, and the status
  LED, `/api/printer` and the MQTT status follow (they all read the one
  atomic). The first time an idle check finds a hold it logs `W PRINTER: lid
  open, 0 held (seen while idle)`; the task then holds as below, and paper
  out then in while idle prints the back message alone. A job that arrives
  during a check waits for it: a few ms, at worst four `printerStatusReplyMs`
  waits (0.8 s) if the printer has stopped answering.
- **Hold:** not ready before a job (OUT, LID_OPEN or ERROR), the job is held at the
  head and the rest wait in the queue in order (`enqueuePrint` still accepts
  until the queue is full). While held the task asks every `paperCheckMs`
  (2 s) and prints nothing, power-cycle jobs included. Not ready after a
  job: the paper probably ran out part way, or the lid was open for it, so
  it is held and prints again; if the roll ran out just after it finished,
  that is one duplicate slip. **At most one reprint per job**
  (`PrintJob::reprinted`): a reprint that again finds the printer not ready
  is logged ("was a reprint: not printed again") and dropped, so a jam no
  bit reports cannot heat the same spot job after job. The jobs behind it
  are still held until the printer is ready.
- **Settle:** after a hold the task prints only once ready has held for
  `printerReadySettleMs` (3 s) over two checks or more (about 4 s at 2 s a
  check), so a roll dropped in and the lid closed a few seconds later is
  covered.
- **Back:** if the paper was out during the hold, it prints
  `paperBackMessage` (timestamp header, "Scribe Evolution is back. Thanks
  for the new paper.") through `printWithHeader`, then the held jobs; after
  a lid or error hold, just the held jobs. A hold that ends in no reply prints
  the held jobs without it. Log lines: `W PRINTER: paper out, N held` or
  `lid open, N held` or `printer error, N held`, then `I PRINTER: paper
  back after N s, N held` or `ready after N s (lid open), N held` (N held counts the queue and the held job).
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
- Heating (`ESC 7`, `heatingDots`, `heatingTime`, `heatingInterval` in
  `system_constants.h`) is 7 80 250: the printer's default dots and heat
  time, with a long rest between heats. The old 10 150 (88 dots for 1.5 ms)
  burnt out the first printer when a jam held the paper still for six jobs
  (8 Dec 2026). Don't raise them to darken prints without testing on paper.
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
