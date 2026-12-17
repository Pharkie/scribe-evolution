# CSN-A4L review, 13 December 2026

This historical review led to a hold on replacements. The changes after the [8 December
incidents](hardware.md#two-printers-burnt-out-on-8-december-2026) reduce
exposure. The cause is unresolved. No printer was used for this review.

[Cashino’s A4L manual, pp. 40–43](https://empere.in/wp-content/uploads/2023/02/CSN-A4L-User-Manual.pdf#page=40)
lists DLE EOT 1–4 as real-time status requests. They do not set heat.
The error byte’s bit 6 can mean head temperature **or voltage**. It cannot
establish which came first. Check the exact replacement revision with Cashino.

## Historical behaviour before the commissioning hold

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

## Decision on 17 December 2026

The owner approved local printing, including unattended jobs, on one
tested RevA pairing. Its J8 slip printed at 9600 baud. Its sensor can report paper
coverage, including with the lid slightly open. These observations do
not explain the earlier failures or establish a completion signal.
The [commissioning record](a4l-commissioning.md) describes that pairing,
the checks before each print and the hold on unverified units. The owner
and electrical engineer confirmed the nominal 9 V RevA design.

The LED indications use cached state and estimates only. They provide
no thermal protection. An agent or web preview only changes LEDs.

## DTR observations on the paired unit, 17 December

With PCB USB connected and printer DC off, the app reported a communication
error. After DC and rocker power returned, automatic checks reported paper
present over HTTP and MCP. The queue was empty before each test.
The paired board sent two individual web API jobs at 9600 baud. The owner
confirmed clear physical output, the correct orientation and inverse header
on the short slip, and a complete 12-line slip with a normal stop. The
printer kept its own heat and density settings.

| Capture | TX start (ms) | UART drained (ms) | TX duration (ms) | DTR transitions |
| --- | ---: | ---: | ---: | ---: |
| [Hello Adam!](../scripts/tests/fixtures/a4l/short.txt) | 374.342 | 720.473 | 346.131 | 0 |
| [12 lines](../scripts/tests/fixtures/a4l/long.txt) | 244.670 | 834.872 | 590.202 | 0 |

The times are relative to the start of each separate capture. GPIO15 read
low at the start, at both UART markers and at the end of each 30-second
capture. The interrupt recorder logged no edges or overflow. There was no
independent timestamp for paper motion. DTR could not distinguish printing
from idle in either test. Buffer saturation and jam behaviour remain unknown.

Keep the one-second minimum gap after UART drain and the fresh paper check
for every queued job. Neither proves motion has stopped. To inspect the
captures, run `python3 scripts/dtr_report.py scripts/tests/fixtures/a4l/short.txt`
and repeat with `long.txt`.
