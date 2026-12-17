# A4L commissioning record

13 December 2026 · RevA · scb-kc0y

## Supervised CSN-A4L test on 17 December 2026

For this unit the owner reports 3.3 V signalling and prior PCB designer
bench testing and accepts the residual risk of a supervised J8 test.
The [hardware notes](hardware.md) record the limits of that evidence.
The standalone self-test passed. Direct USB returned 12, 72, 12 (hex)
with paper loaded, removed and restored. One USB slip printed successfully.
The owner also confirmed a single line printed through J8 from the ESP32
at 9600 baud. The diagnostic reported its enable low after the four-second
window. UART replies, DTR and motion remain unverified. The normal application
lock stays in place. The earlier replacement-batch hold below still applies
to other units.

## Original hold for unverified units

**Keep replacement printers disconnected from the board.** Older images
may print on startup. The [incident review](a4l-review.md) covers the two
failures. Neither the cause nor a reliable end-of-print signal is known.

## Replacement batch received 16 December 2026

The photographed unit is marked CSN-A4L, 5–9 V, TTL + USB. Both clear
brackets and both leads arrived fitted. Keep the free ends disconnected.
The label disagrees with [Cashino page 8](https://empere.in/wp-content/uploads/2023/02/CSN-A4L-User-Manual.pdf#page=8).
Do not wire from the generic manual, the CAD drawing or insulation colours.

| Reference | Pin designations in increasing numerical order |
| --- | --- |
| Replacement label, power | GND, NC, VH |
| Manual, power | VH, NC, GND |
| Replacement label, serial | NC, TXD, RXD, DTR, GND |
| Manual, serial | VH, TXD, RXD, DTR, GND |
| PRINTER PWR (J9), Rev A PCB | Printer_VDDOUT, GND |
| PRINTER DATA (J8), Rev A PCB | GND, GPIO15, UART0_TX, UART0_RX, NC |

With the components facing up and the USB-C and DC ports nearest you,
PRINTER PWR (J9) has ground on the left and printer positive on the right.
Leave both PRINTER PWR and PRINTER DATA empty for controller-only checks.

These are separate numbering systems. The table does not establish the
physical socket orientation or how the supplied cables connect them. The
discrepancy does not explain the earlier failures.

### Controller check and bench handover

On 16 December 2026 with USB-C to the PCB only, no DC input and both
printer sockets empty, the live controller reported `leftOff=true`,
`waiting=0`, `paper=unknown` and "Local printing locked pending A4L hardware
verification". No printer was powered or queried. This confirms software
state only. Keep the other units out of the test.

1. **No power, harnesses loose at both ends.** Photograph the keyed faces.
   Record continuity for every conductor, unused contacts and any shorts.
   Check that PRINTER PWR ground reaches printer ground, positive reaches
   VH and the middle printer contact is unused. Confirm the exact revision
   with Cashino before accepting the pinout. Do not repin by wire colour.
   Check PRINTER DATA ground, crossed TX/RX, DTR and the unused contact.
2. **PCB only, dummy load and receiver.** Record PRINTER PWR and PRINTER
   DATA through startup, reset and controller loss as described below.
   Verify the independent power cutoff. Do not attach the printer.
3. **One printer on an isolated bench, no PCB.** After review, confirm the
   exact TX and DTR levels with appropriate instruments. Capture normal
   behaviour as below. Stop before coupling it to the PCB for review.

Record evidence in scb-5l81. Keep scb-b1qf blocked pending clearance.

## Current builds

Both builds keep the printer eFuse disabled. The app leaves the data pins
as inputs. This cannot guarantee pin behaviour before the application
starts. No startup or setup slip, background queries, paper-back message,
remote power cycle or queued recovery. The USB setup banner remains
available. The home page and `GET /api/printer` show why local admission is
closed. Local submissions fail with 503, remote power cycling with 409.
The local printer advertises offline over MQTT. Sending to other printers,
button events, content generation and LED previews remain available.

The owner and electrical engineer have verified the intended nominal 9 V
supply for the 5–9 V TTL model. No voltage change is proposed. In the RevA
11Oct25 production files J9 follows U7, U10 and L2. J8 pin 2 and TP16
share GPIO15. The UART data lines are also on TP15 (board TX) and TP14
(board RX). Confirm against the actual assembly. Never assume a unit
marked TTL has 3.3 V compatible outputs. The [prior QR204](hardware.md)
had RS232 levels. Check both TX and DTR before any board connection.

## What to measure

[Cashino, pp. 7–8 and 40–43](https://empere.in/wp-content/uploads/2023/02/CSN-A4L-User-Manual.pdf#page=8)
identifies DTR and the status commands. It offers no guarantee that a
DTR edge denotes the last movement of paper. A printer can have room
for more data while the mechanism is still busy.

1. With the printer disconnected, verify rail enable, UART and reset
   behaviour on a dummy receiver and load. Include startup, reset during
   a session and loss of the controller. Verify a shutdown independent of
   firmware. A current limiter or software timer alone cannot establish
   that a stationary head is safe. Ask Cashino for DTR levels, polarity,
   buffer behaviour, fault behaviour and the supported cutoff procedure
   for the precise hardware and firmware revision.
2. Use an isolated, appropriately rated analyser for initial observations
   of one unit. Record idle and normal self-test or feed behaviour before
   considering host-generated jobs. No status queries are required. Keep
   the other units disconnected. Test loss of replies, stalls, a busy line
   and paper replacement with simulation only. Do not recreate the incident.
3. After electrical and independent shutdown checks pass, review the
   fixture before a supervised single short plain-text slip using a
   known-good source. Capture TX, DTR and independent motion evidence on
   one time base, such as a paper motion sensor on the same analyser.
   Stop for unexpected heating, a stationary energised head, reset, feed
   anomaly or inconsistent signal. Disconnect power and investigate.
   Never resend a missing slip automatically.
4. Only after a clean result, compare isolated short and longer slips,
   with idle time between runs. Record the model, firmware, job size,
   edge polarities, last TX byte, last paper motion, measurement uncertainty
   and any faults. Repeat across sessions. No burst or deliberate jam.
5. If ready returns before motion stops, stays constant or depends on
   payload length, it cannot certify completion. Use it for flow control
   only if the manufacturer confirms that meaning. Consider an independent
   motion sensor. Do not shorten pacing on the basis of a maximum speed.

## Passive capture

The development USB command `DTRTRACE` records 30 seconds of input changes
without enabling the printer or sending any bytes. Use a compatible
isolated signal or simulator. A floating disconnected pin is meaningless.
A capture contains at most 256 records including markers. It can miss
short pulses. Cross-check against the analyser. It does not measure voltage.
Save one capture per file, excluding unrelated logs and the setup banner.

Each record is `DTR,microseconds,level,event` from capture start. The first
and last events are `start` and `end`, followed by `DTRTRACE complete`.
Use `edge` for transitions. The locked board cannot produce a real TX
marker. An external capture can include `tx_start` and `tx_end` at the
first and last bytes. The guarded driver also marks them around transmission
when enabled in a future validated build. Software flush timing is approximate.

Run `python3 scripts/dtr_report.py capture.log --paper-stop-us 300000`
with the observed stop time relative to the same origin. Omit that option
if there is no synchronised observation. A negative value in
`ms_from_paper_stop` means the event preceded the physical stop. Reject
overflow, lost edges and partial logs. The report never enables printing.

## Offline policy and release criteria

The dormant commissioning path in `src/core/print_queue.cpp` admits one
job per boot, expires its job-specific local USB approval after 30 seconds
and rejects all followers. The first invalid response ends preflight.
No print-time polling, retry or automatic fault recovery. A software
power deadline supplements independent protection. Its value and the
ready level are deliberately unset in `src/hardware/PrinterSafety.h`.
No USB, HTTP, MQTT or settings override can unlock the current builds.

The simulator requires busy after the UART drains followed by 500 ms
of stable ready. A stuck line times out. That interval is a candidate
for future queue pacing only. It does not unlock a second job. Review
all measurements and the independent cutoff before implementing normal
queue operation. Do not use a real printer as a fault injector.

Run from the repository root without hardware.

```sh
c++ -std=c++11 scripts/tests/printer_safety.cpp -o /tmp/printer-safety
/tmp/printer-safety
python3 scripts/tests/printer_session.py
python3 scripts/tests/dtr_report.py
npm --prefix mcp test
```

The host tests replace the hardware profile only inside a temporary
simulation. They do not prove physical timing, heat protection, DTR
semantics or the electrical state of a connected board.
