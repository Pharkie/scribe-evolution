# Rev A printer power investigation

## What happened on 16 December 2026

The rocker was on and the A4L stayed dark. The PCB was running
`0.2.3-495-g0234a51`, which deliberately leaves printer power off.
There is no evidence here that the printer failed. The flash image,
settings and printer wiring have not been changed by these diagnostics.

| Check | Result | What it establishes |
| --- | --- | --- |
| Live controller diagnostics | Power-on reset, safe mode off, queue empty, local printing locked | The controller started normally and declined to print. |
| USB-C only, DC absent, both printer leads fitted | DTR low at start and end, no edges in 30.007225 s | The USB trace worked. An unpowered printer cannot establish the meaning of DTR. |
| Controller after capture | Uptime advanced from 140 to 350 seconds. Lock still active. | No intervening controller reset observed. |
| Offline checks | C++ safety policy, locked and simulated sessions, DTR parser and 70 MCP tests passed | The software behaved as tested. No physical printer test took place. |

The power pins and the two outer data wires visually agree with the
[provisional mapping](../../docs/a4l-commissioning.md) if the rear label
is read left to right. There is no reason to move pins based on that
observation. It does not prove continuity. The printer's 5–9 V power
rating says nothing about its TX or DTR voltage.

## Power-only diagnostic

This is separate firmware for supervised bench use. It temporarily replaces
the application. It has no web server, printer UART, Wi-Fi or queue. No
normal application build includes it. The printer power switch starts off.
Only a fresh local USB challenge can request one four-second pulse per boot.
There is no automatic pulse at startup, on opening USB or after a reset.

Build from the repository root. The build first exercises the sketch against
a simulated switch, timer and USB session, including an expired or invalid
challenge, timer failure, disconnection, abort and replay.

```sh
HEAVY_WORK=scb-5l81 ~/.claude/bin/heavy scribe build pio run --project-conf scripts/rail-bench/bench.ini -j 2
```

### Before energising anything

- Unplug DC before flashing. Keep PRINTER DATA empty. Do not change plugs
  while powered. Retain the original app for restoration and verify the
  partition layout before replacing the app image.
- Use a dummy load for the first powered check. Confirm actual polarity,
  voltage and an independent cutoff. The previous failures remain unexplained.
  A four-second software deadline is a diagnostic window, not a safe head
  heating limit or a guarantee that a self-test will finish.
- Read the USB status with `STATUS` and a line feed at 115200 baud.
  Expect `OFF enable_pad=0 used=0 config_ok=1` on a normal fresh boot.
  Stop on an unexpected state. The 11 October 2025 PCB routes the enable
  signal to U10. The output after U10 and L2 has no ADC feedback. The log
  reports the sampled control pad, never a measured output voltage.

### Supervised bench sequence

1. The USB operator must be present. The USB protocol uses LF endings.
   `ARM POWER ONLY` returns a random challenge valid for ten seconds.
   Arming does not energise the output. Only an exact echo of the returned
   PULSE line during that window can start the timer and request power.
2. The timer is armed before the enable goes high. The loop also checks
   elapsed time. Incoming serial traffic during a pulse stops it. Use
   `OFF` to abort. Both mechanisms depend on the controller. Use the
   independent cutoff for any abnormality. Do not rely on closing a terminal
   to disconnect USB.
3. Check the off report and independent measurement. The session is spent
   even on timer failure. Never retry an unexplained failure or reconnect
   PRINTER DATA during the test.
4. After the electrical checks, a normal power-up observation on one unit
   is separate from a paper feed or a printed self-test. Do not hold the
   feed button at boot during the initial check. Do not attempt a printed
   self-test unless the procedure and power window are verified for that
   specific unit. No printer bytes are sent by this firmware.

Keep the spare disconnected. If paper stalls, the printer heats abnormally,
a reset occurs or the indicator shows a fault, cut power and stop. Before
any data connection, follow the [commissioning record](../../docs/a4l-commissioning.md)
for signal levels, shutdown checks and DTR measurements. Restore the locked
app with DC disconnected when bench work ends.

### Optional one-line build (scb-3vuv)

The default environment remains power-only. The separate `rev-a-one-line`
environment adds a supervised USB request for one fixed slip. Build with
`HEAVY_WORK=scb-3vuv ~/.claude/bin/heavy scribe build pio run --project-conf scripts/rail-bench/bench.ini -e rev-a-one-line -j 2`.
It has no web server or normal print queue. Flash only the application
partition after confirming the selected slot and saving its contents.

`STATUS` includes `ONE_LINE attempted=0` after startup. The existing power-only
request never selects a print. The separate `ARM ONE LINE` challenge requires
its matching PRINT response within ten seconds. Both requests share the
single use per boot and four-second cutoff. The print request allows a
200 ms window two seconds after power enable to submit "Hello Adam!" and
four line feeds at 9600 8N1. No printer queries, heat settings, or retries.
The two-second interval is an estimate. The USB report records an attempt
only. It cannot confirm voltage, paper motion or even receipt of the bytes.

The host test exercises both variants. It cannot verify the actual harness,
the printer's baud rate or TX/DTR voltages. Leaving RX and DTR as inputs
does not isolate the PCB from signals on the attached cable. See the
[commissioning record](../../docs/a4l-commissioning.md) for physical risks.
