# RevA CSN-A4L commissioning record

## Local printing on the tested pairing

On 17 December 2026 the owner approved local printing, including unattended
jobs, on the RevA board and CSN-A4L tested together with the supplied leads
(scb-3vuv). This replaces the earlier blanket lock for this pairing only.
Keep the other units disconnected. Check which image is installed before
applying power. Older images may print at startup, locked images refuse
local jobs and the standalone bench diagnostic has no web interface.

1. **Prepare the printer.** Load paper, check that the tail runs freely
   and latch the lid. The sensor can detect paper with the lid slightly
   open. It cannot confirm that the mechanism is ready.
2. **Submit a job.** Local web, MCP and automated clients can use
   `POST /api/print-local` without a supervision flag, USB challenge or
   button press. The eight-slot queue lives in RAM and accepts jobs while
   paper is out, up to its limit. Jobs run automatically in arrival order.
   If MQTT is already enabled, the printer also accepts fresh messages.
   It drops print packets flagged as retained or duplicate.
3. **Expect printing to resume when you reload.** After the startup guard,
   the app checks every five seconds while idle. A positive paper reading
   releases unsent jobs one at a time. Read `GET /api/printer` for cached
   status or use `POST /api/printer/check` to request a fresh reading.
4. **If the printer does not reply before printing,** unsent jobs stay pending
   and the app rechecks at longer intervals, up to 30 seconds. Once a job
   starts transmitting, a failure ends that attempt without a retry.
5. **Interpret the result.** Acceptance means the app queued the request.
   A sent result means the bytes left the controller. Neither confirms
   physical output. Never replay a missing or uncertain job automatically.
   If a slip is missing, investigate before sending another. Disconnect
   power if the printer stalls, heats unexpectedly or resets.

The opt-in is the board's saved `scribe-bench/auto` startup preference.
It belongs to the board and cannot identify a replacement mechanism.
With the preference on and the boot guards clear, the printer can receive
power as soon as DC is available through the rocker. The enable signal
cannot measure the output voltage. Powering up sends no slip or query.
Safe mode and the restart guard take precedence over the preference.

The app sends one `10 04 04` per paper check and makes a fresh check
before every job. Only an exact `0x12` permits print data. An exact
`0x72` indicates paper unavailable. Reject stale, extra, late or unexpected
bytes. Never retry a job whose transmission has started. No ESC 7 heat
settings, idle or post-slip polling, paper-back slip or remote power cycle.

Allow at least one second from the last UART byte of the previous slip
before the next job's fresh check. This minimum gap is a pacing choice.
Unattended use carries residual risk. Neither paper sensing nor the
transmission watchdog detects every jam or protects against overheating.
Physical completion is unknown.

## Bench evidence from 17 December 2026

The owner reported 3.3 V signalling and earlier testing by the PCB designer.
Individual TX and DTR voltage readings remain unavailable. See the
[hardware notes](hardware.md) for the scope of this decision.

The standalone self-test printed. Direct printer USB returned `12`, `72`,
`12` with paper loaded, removed and restored, and a USB slip printed.
The owner then saw a plain-text line printed from the ESP32 over PRINTER
DATA (J8) at 9600 baud, 8N1. The timed diagnostic reported its enable low
after its four-second window. The status comparison below used continuous
power and separate manual J8 requests. All bytes are hexadecimal.

| Physical condition | DLE EOT 4 (`10 04 04`) | DLE EOT 2 (`10 04 02`) |
| --- | --- | --- |
| Paper loaded, lid closed | 12 | 12 |
| Paper loaded, lid fully open | 72 | 72 |
| Paper absent, lid closed | 72 | 72 |
| Paper absent, lid open | 72 | 72 |
| Paper loaded, lid slightly open | 12 | 12 |

Both requests returned in 11 ms in these comparisons. With power unchanged
the reading recovered to `12` after reloading. The cover bit stayed clear
even with the lid open. The readings track paper coverage at the sensor.
Report lid position as unknown. Neither request establishes readiness,
end of motion or a safe interval between jobs.

## Other units and unverified pairings

Keep both leads disconnected until the pairing has been reviewed. The
[incident review](a4l-review.md) covers the two failures on 8 December.
The cause of the heating remains unresolved.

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

### Earlier controller check and checks for a new pairing

On 16 December 2026 with USB-C to the PCB only, no DC input and both
printer sockets empty, the live controller reported `leftOff=true`,
`waiting=0`, `paper=unknown` and "Local printing locked pending A4L hardware
verification". No printer was powered or queried. This confirms software
state in the locked image only. For a new pairing, follow these steps.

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

### RevA power and data references

The owner and electrical engineer have verified the intended nominal 9 V
supply for the 5–9 V TTL model. No voltage change is proposed. In the RevA
11Oct25 production files J9 follows U7, U10 and L2. J8 pin 2 and TP16
share GPIO15. The UART data lines are also on TP15 (board TX) and TP14
(board RX). Confirm against the actual assembly. Never assume a unit
marked TTL has 3.3 V compatible outputs. The [prior QR204](hardware.md)
had RS232 levels. Check both TX and DTR before connecting a new unit.

## Separate research on DTR and queue timing

The paired firmware does not use DTR to decide when a slip has finished.
The following measurements belong to the deferred scb-b1qf investigation
into whether DTR could ever confirm actual motion. No such measurement
establishes the current one-second minimum gap.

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
Use `edge` for transitions. An external capture can include `tx_start`
and `tx_end` at the first and last bytes. Treat software flush timing
as approximate.

Run `python3 scripts/dtr_report.py capture.log --paper-stop-us 300000`
with the observed stop time relative to the same origin. Omit that option
if there is no synchronised observation. A negative value in
`ms_from_paper_stop` means the event preceded the physical stop. Reject
overflow, lost edges and partial logs. The report never enables printing.

## Offline checks

The earlier locked design (scb-kc0y) simulated one job per boot, a
30-second USB approval window and a candidate DTR rule of busy after
transmission followed by 500 ms of stable ready. These were simulation
conditions. No measured completion signal or independent cutoff has
been established. Keep fault injection in simulation.

Run from the repository root without hardware.

```sh
c++ -std=c++11 scripts/tests/printer_safety.cpp -o /tmp/printer-safety
/tmp/printer-safety
python3 scripts/tests/printer_session.py
python3 scripts/tests/dtr_report.py
npm --prefix mcp test
```

Host tests cannot prove physical timing, heat protection, DTR semantics
or the electrical state of a connected board.

### Raw status on the paired ESP32

Use PCB USB-C for diagnostics. Leave PRINTER DATA connected. The development
application accepts `STATUS4` followed by a newline at 115200 baud with an
empty, idle queue. The printer task sends DLE EOT 1, 2, 3 and 4 over UART
at 9600 baud, in order, without sending a slip. Each line reports TX and RX
in hexadecimal. The elapsed time to the first byte is in milliseconds.
A missing, late or multiple reply stops the sequence. A busy refusal sends
nothing. The release build has no such command.

Interpret the four bytes separately using Cashino pp. 41–43. Bit 6 in
reply 3 flags temperature or voltage. A clear bit only describes that
instant. The fourth reply supplies the normal paper reading. This manual
diagnostic does not add queries to printing or change the print policy.
