# CSN-A4L review, 13 December 2026

**Keep replacements disconnected.** The changes after the [8 December
incidents](hardware.md#two-printers-burnt-out-on-8-december-2026) reduce
exposure. The cause is unresolved. No printer was used for this review.

[Cashino’s A4L manual, pp. 40–43](https://empere.in/wp-content/uploads/2023/02/CSN-A4L-User-Manual.pdf#page=40)
lists DLE EOT 1–4 as real-time status requests. They do not set heat.
The error byte’s bit 6 can mean head temperature **or voltage**. It cannot
establish which came first. Check the exact replacement revision with Cashino.

## What the firmware does

At 862c791, normal boot queues an automatic setup or ready slip. UART
initialisation and a two-second delay are sufficient to send it. DTR is
logged only. The printer task serialises writes. It no longer sends ESC 7
heat settings or retries a slip. It spaces jobs by at least four seconds
after the last byte, longer for more than ten lines. It only queries on
idle timeouts at least 30 seconds after transmission, longer for long jobs.
These times are estimates. They cannot detect stopped paper or a controller
still processing a previous job. A reload still triggers an automatic
welcome slip and releases held jobs. No fresh check separates those slips.

## Offline reproduction

Run `python3 scripts/tests/a4l_incident.py` from the repo root. This replays
the reviewed Git revision with a simulated clock, four-line jobs and
injected status bytes. It exercises the real queue loop and decoder.
It cannot reproduce UART timing, supply transients, thermal behaviour
or mechanics. The results describe hazards, not acceptance criteria.

| Input | Observed |
| --- | --- |
| Six queued jobs at 3 seconds | Sent at 3, 7, 11, 15, 19 and 23 seconds, zero status requests |
| Two paper-out readings then two silent checks | OUT becomes UNKNOWN, which permits output |
| Only the first status byte replies twice | Classified as ready |
| Temperature/voltage bit while ready | First report still leaves ready, second holds |
| Two all-zero replies after that fault | Invalid fixed bits accepted as ready |

## Before connecting a replacement

1. Keep printer power and data disconnected during development. Verify
   boot, reset and reload traffic on a dummy serial receiver. Include
   late, absent, corrupt and conflicting replies and continuous jobs.
2. Require an explicit first-print action for commissioning. Stop on the
   first fault, reject incomplete or malformed reports, and latch the hold
   through silence. Require operator clearance after a fault or reload.
   Eliminate the automatic recovery slip and automatic backlog release.
3. Obtain Cashino’s confirmation of the exact unit’s supply, interface,
   busy signal and recovery requirements. Establish a verified way to
   gate each job without polling during printing. A timer alone is insufficient.
4. Have the rail and independent shutdown protection checked under a
   representative dummy load, including startup and simultaneous LED load.
   Verify a stalled controller cannot leave the head energised indefinitely.
   Review those results before authorising any live test.

The LED indications use cached state and estimates only. They provide
no thermal protection. An agent or web preview only changes LEDs.
