# LED Effects

Scribe Evolution can drive a WS2812B (NeoPixel) LED strip. The LEDs play an
effect when the printer starts, when you press a button, and whenever you test
one from the web interface. The strip is optional.

A normal boot plays one rainbow across the strip. With USB keeping the
board running, the rocker does not restart the software. A missing or invalid status
reply shows blue while waiting for another check. Confirmed faults stay red. A return to ready plays one
rainbow unless another effect is already running. A silent connection can
also mean a disconnected printer. Jobs stay held until both checks pass.

In development builds, GET /api/printer reports the last polled status
byte in decimal, or a silent or rejected read. The strip signal describes
live feedback. Boot and recovery counters count welcome animations accepted
by the effect manager since restart. They cannot confirm visible light.

## Live feedback

Press A (hot pink), B (turquoise), C (violet) or D (soft peach). The key
lights immediately, its colour travels up the stem and the head glows
briefly. The trip takes 1.1 seconds. Held keys stay lit. The latest press
takes over the trail. The assigned button action still runs as configured.

| Signal | Meaning |
| --- | --- |
| Soft blue head pulse | Waiting for a printer reply. The PCB indicator is solid blue. |
| Green head pulse | Sending a slip or awaiting completion. Available as a preview during commissioning. |
| Amber head pulse | Reported paper out, which can also mean an open lid. Cancels the trail. |
| Slow red pulse across the strip | Reported printer error, printer left off by the startup guard, or a failed send. Overrides other effects. |

These signals use existing reports. They cannot detect a jam or guarantee
that the printer is safe. A missing reply stops commissioning.
See the [A4L review](a4l-review.md). Safe mode leaves the strip off.

Use **Settings → LEDs → Preview live feedback** to try the seven signals
with your edited ranges. A preview never fires a button action, prints,
queries the printer or saves edits. Real feedback takes priority. Status
previews last 3.2 seconds. The underlying effect continues.

With the MCP `leds` grant call `led_signal` with `{"signal":"D"}` or
`{"signal":"printing"}`. HTTP clients can POST `{"effect":"journey","region":"D"}`
or `{"effect":"printing"}` to `/api/leds/test`. Other status names are
`paper` and `fault`. Stopping effects also stops previews. Live signals remain active.

## Setting up the strip

- **Pin**: Settings → Device. Only pins that are safe on your board are offered.
- **Count** (1-300) and **brightness**: Settings → LEDs.

The pin, count and brightness are saved and survive a restart.

## Effects

| Effect | What it does |
| --- | --- |
| `chase_single` | One dot runs along the strip |
| `chase_multi` | Three coloured dots chase each other |
| `rainbow` | A rainbow wave moves along the strip |
| `pulse` | The whole strip fades in and out |
| `matrix` | Drops fall along the strip with fading trails |
| `twinkle` | Random stars light up and fade |
| `knight_rider` | A glowing block scans back and forth |

Effects run in **cycles**: one cycle is one complete pattern (one pass of a
chase, one wave of the rainbow, one pulse). The strip turns off when the cycles
are done.

## Trying effects: the Effect Playground

Settings → LEDs has a playground. Choose an effect, then set:

- **Speed** (1-100) and **intensity** (1-100)
- **Cycles** (1-10)
- **Colour**, or three colours for `chase_multi`

Select **Test Effect** to run it, or **Turn Off LEDs** to stop. Playground
values are not saved: each effect's fine settings go back to their defaults
when the printer restarts.

## Effects on buttons

Settings → Buttons lets you give each button's short press and long press an
LED effect, or "No Effect". A press plays one cycle of it.

## From other tools

The web interface uses two endpoints, which you can call too (send the
`X-Scribe-Request: 1` header and address the printer by its IP or `.local`
name):

- `POST /api/leds/test` with JSON such as `{"effect": "rainbow", "speed": 50, "cycles": 2}`
- `POST /api/leds/off`

## Power

Each LED draws up to 60 mA at full white. A long strip at high brightness needs
its own 5 V supply rather than the printer's.
