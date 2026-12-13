# Hardware: printer and buttons

Printer (CSN-A4L, UART1, 9600 baud, RevA):

- Two A4Ls failed on 8 December 2026. See docs/a4l-review.md and
  docs/a4l-commissioning.md. The cause is unresolved. Do not restore ESC 7,
  startup slips, recovery messages, automatic retries or background polling.
- Both firmware builds keep the printer eFuse off. PrinterSafety.h holds
  the unverified hardware profile. Never infer motion from a DTR label.
  GPIO15 is input only. Dev USB DTRTRACE captures edges passively.
- All local jobs pass through print_queue.cpp. The commissioning path
  requires a verified profile and USB confirmation for a single pending
  job. No backlog. Only PrinterSession accesses the powered driver.
  The first invalid or missing reply aborts. No status command follows
  a slip. No automated recovery or remote power cycle.
- The rotated head uses ESC @ and ESC { 1 per slip and reversed line order.
  LED activity is passive. A timer or status LED cannot protect a stuck head.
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
