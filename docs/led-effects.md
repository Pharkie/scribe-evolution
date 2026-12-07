# LED Effects

Scribe Evolution can drive a WS2812B (NeoPixel) LED strip. The LEDs play an
effect when the printer starts, when you press a button, and whenever you test
one from the web interface. The strip is optional.

## Setting up the strip

- **Pin**: Settings → Device. Only pins that are safe on your board are offered.
- **Count** (1-300) and **brightness**: Settings → LEDs.

The pin, count and brightness are saved and survive a restart.

## Effects

| Effect | What it does |
| --- | --- |
| `chase_single` | One dot runs along the strip (also the start-up effect) |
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
