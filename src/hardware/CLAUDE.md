# Hardware: printer and buttons

Printer (CSN-A4L, UART1, 9600 baud, RevA):

- Read [the commissioning record](../../docs/a4l-commissioning.md) and
  [the incident review](../../docs/a4l-review.md). Two heads failed on
  8 December 2026. The cause remains unknown. Never restore ESC 7, startup
  slips, paper-back messages, or automatic retries of sent jobs.
- On 17 December the owner approved local printing, including unattended
  jobs, on the tested board and printer. Preserve the board's saved
  `scribe-bench/auto` opt-in, safe mode and restart guard. It cannot detect
  a swapped printer. Keep other units disconnected pending commissioning.
- Serialise all local requests in `print_queue.cpp` through PrinterSession.
  `POST /api/print-local` needs no supervision flag, USB challenge or PCB
  button confirmation. The RAM FIFO holds up to eight jobs including the
  active one. Accept jobs while paper is out. Drain one at a time in
  arrival order. Feed one blank line after every slip. Wait 500 ms after
  UART drain for a one-line body plus timestamp, otherwise 1000 ms.
  Then run both fresh checks. If MQTT is
  enabled, drop retained and duplicate print packets. No automatic
  post-slip queries or remote power cycle.
- Start monitoring after the startup guard. Check every five seconds while
  idle. On missing or invalid replies, hold unsent jobs and back off through
  5, 10, 20 and 30 seconds. Resume after both checks pass. Never retry a job once
  transmission starts. On a fatal fault, fail all remaining jobs.
- Check error status (DLE EOT 3) before each job and while a fault is held.
  Only 0x12 clears it. Stop before paper or print data on any other reply.
  Healthy idle checks use DLE EOT 4 alone. Check paper again per job.
  GET reads cached state only. Accept only `0x12` (paper detected)
  or `0x72` (unavailable). Only `0x12` allows print data. Stop on stale,
  missing, late, extra or invalid bytes. Both DLE EOT 2 and 4 returned
  `0x12` with the lid slightly open. Keep lid position unknown.
- The rotated head uses ESC @ and ESC { 1 per slip and reversed line order.
  LED activity is passive. A status LED cannot protect a stalled head.
- GPIO15 is input only. Dev USB DTRTRACE captures edges passively.
  DTR, a UART drain, the transmission watchdog and LEDs cannot establish
  physical completion. Keep the DTR timing study separate from local
  jobs. Report transmission separately from observed paper output.
- Run offline scripts/tests/printer_session.py, scripts/tests/dtr_report.py
  and the C++ test scripts/tests/printer_safety.cpp. The historical
  a4l_incident.py intentionally replays the old unsafe behaviour.

Buttons (`hardware_buttons.cpp`): four, active low, polled from `loop()`,
in setup mode too. Memos, riddle, poke and the character test are built
from what is on the device, so generation works with WiFi off; actions that need
the internet are refused with a log line while it is down.
A short press acts on release, a long press (2 s) acts while held. Each
press, release and long press logs one `BUTTONS` NOTICE line, numbered 1-4
as on the settings page. Rate limits are in `system_constants.h`.
