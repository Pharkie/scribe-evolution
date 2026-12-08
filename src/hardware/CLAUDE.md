# Hardware: printer and buttons

Printer (CSN-A4L class, 9600 baud on UART1, `printer.cpp`):

- Pins are fixed in `src/config/boards/esp32s3_custom_pcb.h`, not
  settings: TX 43, RX 44, DTR 15.
- **The rule (8 Dec 2026): nothing goes to the printer while it may still
  be printing, except the next job's own bytes, and nothing goes out in a
  burst.** Two printers burnt out that day the same way: when the paper
  came back the firmware sent the back message and two held jobs within
  1.3 s, with DLE EOT questions before and after each job while the
  printer was still printing. The first line printed, then the head heated
  without the paper moving and was destroyed (blank self-test, even on a
  bench supply). About 10 s later the second printer reported head
  overheating (DLE EOT 3 bit 6), too late. It was not a jam. Which
  ingredient breaks the printer's controller is not known: questions
  mid-print, jobs back to back after a reload, or ESC 7. So all three go.
  What ran safely for minutes in the second incident stays: asking while
  idle. See `docs/hardware.md`.
- **Removed, and why:** the status questions before and after every job
  (sent mid-print); the reprint of a job found not ready after it (it
  needed the after-job question); ESC 7 heat settings (`heatingDots`,
  `heatingTime`, `heatingInterval`), which are not in the CSN-A4L manual
  (ManualsLib 3035820), so the printer now heats as its self-test does;
  the LID_OPEN state (DLE EOT 2 bit 2 was never set in the board test:
  with the lid open the printer reads paper out); the ready settle
  (`printerReadySettleMs`) and `paperCheckMs`.
- **Status questions, idle only:** `queryStatus()` sends DLE EOT 1, 2, 3
  and 4 (manual pp. 39-42), each after emptying RX, waiting up to
  `printerStatusReplyMs` (200 ms) for one byte; 0x12 is "all fine". The
  printer task asks only when its queue wait times out
  (`printerIdleCheckMs`, 2 s), the printer is powered, `printerSettleMs`
  has passed since power-on, and `printerQuietBeforeAskMs` (30 s), or the
  last job's estimated print time if longer, has passed since the last
  byte of the last job left the UART (`quietEnoughToAsk()`). Held jobs
  were not sent and do not count, so questions go on while jobs wait.
  Bits: EOT 4 `(reply & 0x60) == 0x60` paper end (0x12 with paper, 0x72
  with the roll out or the lid open); EOT 2 bit 5 paper end, bit 6 error;
  EOT 3 bit 3 cutter, bit 5 unrecoverable, bit 6 auto-recoverable (head
  temperature); EOT 1 bit 3 offline. States: OUT (paper end), ERROR (any
  error bit, or offline), IN, UNKNOWN (never asked, or no reply to any of
  the four; logged once per silence, never holds). **A reading becomes the
  state only when the reading before it agreed**, so a roll being swapped
  does not flash "Printer error" for one check. Each change logs one line
  with the raw replies: `I PRINTER: status 1=0x12 2=0x12 3=0x12 4=0x72 ->
  paper out` (`--` for no reply). The state is one atomic (`PaperState` in
  the low two bits, `millis()` it stopped being ready in the rest), read
  without the lock by the status LED, `/api/printer`, `/api/diagnostics`
  and the MQTT status (`paper`: `in`, `out`, `error`, `unknown`).
- **Pacing, every job:** `printWithHeader()` returns once the last byte
  has left the UART (`uart->flush()`), with the lines it sent (body,
  header, two feeds). The next job's first byte, the back message
  included, goes only once that job has had its estimated print time:
  `printerLineMs` (400 ms) a line, at least `printerJobGapMs` (4 s)
  (`sendPaced()`). 400 ms a line is about 10 mm/s at 4 mm a line, against
  the manual's 90 mm/s maximum: double the first estimate (200 ms, 2 s)
  until a print is timed on the board. A full `maxCharacters` (1000)
  message is about 35 lines with header and feeds: 14 s, inside the 30 s
  quiet time.
- **Hold:** while the state is OUT or ERROR the task takes no job: they
  wait in the queue in order (`enqueuePrint` accepts until the queue is
  full), power-cycle jobs included, and the idle questions go on. One
  line when it starts: `W PRINTER: paper out, N waiting: prints wait until
  it is ready`. When two checks find it ready: if the paper was out, `I
  PRINTER: paper back after N s, N waiting`, then `paperBackMessage`
  ("Scribe Evolution is back. Thanks for the new paper.") alone, paced,
  then the waiting jobs one at a time, each paced. After an error only:
  `ready after N s (printer error), N waiting` and the jobs. No reply
  while held prints the jobs with a warning. Unbidden Ink skips its AI
  call while the state holds (`UNBIDDENINK: skipped: out of paper, no AI
  call`). Paper that runs out during a job is seen at the first idle
  question after it; that job is not printed again.
- **No sensor sees a paper jam**: the paper sensor still reads paper, so
  a jam shows only if it raises an error bit.
- Every print is a job on the print queue (`src/core/print_queue.*`,
  `printQueueDepth` deep): call `enqueuePrint(text, source)`, which never
  waits; a full queue returns false and the caller reports it (503 on the
  web, a log line on MQTT and buttons). One printer task (core 1, priority
  2) prints the jobs in order and is the only code that writes to the
  UART; it is on the watchdog only while it prints a job or asks. Before
  its first byte of every job it waits until `printerSettleMs` have passed
  since the eFuse came on (`getPowerOnMs()`), so the first job after a
  power-cycle waits too.
- The printer is mounted upside down. `configureInternal()` sends ESC @
  then ESC { 1 (180 degree rotation) at the start of every print job
  (about 300 ms), because the printer forgets the rotation whenever its
  power comes on after the ESP32's: USB first and the rocker later, or
  after its eFuse trips. ESC @ is in the manual (p. 48); ESC { was not
  found on its rotation page (p. 15 has only ESC V, 90 degrees), but this
  printer obeys it. Rotation also reverses the line order, so
  `printWrappedInternal()` prints lines last to first and the header after
  the body. No heat command is sent.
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
- **Power guard.** If the board restarts within `printerPowerGuardMs` (3 s)
  of switching the printer on, the next boot leaves the printer off. Just
  before every place the eFuse goes HIGH (`initialize()`, `powerCycle()`;
  the safe-mode first job runs `initialize()`) `markPrinterPowerOn()` writes
  and commits a flag to NVS (namespace `scribe-health`, key `pwrOn`: not a
  setting, so not in `nvs_keys.h` or the registry; NVS because the RTC
  health record does not survive a power-on reset). The printer task clears
  it once the rail has been on 3 s (`clearPrinterPowerMarkIfDue()`, never in
  a critical section). At boot `systemHealthBegin()` reads it: set after a
  power-on or brownout reset means `printerLeftOff()` is true for this boot
  (no eFuse, no UART, no startup slip, one ERROR line `PRINTER: left off:
  ...`); set after any other reset is only cleared (NOTICE). The flag is
  cleared at once, so the next restart tries again. While left off,
  `enqueuePrint`, `enqueuePowerCycle` and `submitPrintJob` refuse with a log
  line naming the source (MQTT, buttons, Unbidden Ink, which also skips
  before its AI call), the web print routes answer 503, `/api/printer` and
  `/api/diagnostics` carry `"leftOff": true`, and the status LED blinks red.
  Two NVS writes per normal boot (mark, clear), two more per power-cycle.
  Edge case: a power cut (rocker, USB unplugged) within 3 s of switch-on
  also leaves the printer off for one boot; a restart fixes it.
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
