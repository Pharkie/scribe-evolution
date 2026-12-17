# LEDs: strip effects and the status LED

Two WS2812 outputs: the strip (`LedEffects`, data on GPIO 14, power through
eFuse U4 on GPIO 10) and the PCB's single status LED (`StatusLed`, GPIO 16,
shows the WiFi state). LEDs are always built.

Status LED states, set every loop pass by `updateStatusLED()`
(`src/core/network.cpp`), first match wins: magenta blink 500 ms safe mode;
solid blue for a silent UART window while waiting for a reply,
**red blink 300 ms out of paper (or the lid open), printer error,
or the printer left off after a restart at switch-on**
(`printerLeftOff() || paperStateHolds(printerManager.paperState())`); then the
WiFi state: blue blink 250 ms connecting, green heartbeat connected, orange
blink 1 s AP mode, off disconnected. Purple blink and white solid are set
once in `setup()` while booting. Paper out wins over WiFi because it is the
one state the owner must act on at the printer; when the paper is back the
next pass shows the WiFi state again, so the two never fight.

- **`LedOutput` drives both through ESP-IDF 4.4's RMT driver**
  (`driver/rmt.h`), not FastLED's: status LED on RMT channel 0, strip on
  channel 1 with three memory blocks. Each frame is encoded into RMT items
  (FastLED's WS2812B timings, 250/625/375 ns), sent with `rmt_write_items()`
  and waited for with `rmt_wait_tx_done()`, then 300 us low so the LEDs
  latch. The driver is installed without the IRAM flag and with no callback:
  none of our code runs in an interrupt. A channel stuck for
  `ledRmtDoneTimeoutMs` is logged and its driver reinstalled.
- **FastLED (pinned at 3.10.3) is for `CRGB` and colour maths only.** Never
  call `FastLED.addLeds()`, `.show()`, `.setBrightness()` or `showLeds()`, and
  never add a FastLED controller: FastLED's RMT driver calls the task-only
  `xSemaphoreGive()` from its interrupt, the likely cause of a panic in
  about one boot in four (stack canary on `ipc1`, 7 Dec 2026). The
  `FASTLED_RMT_*` flags in platformio.ini stay until the owner decides;
  nothing uses them now.
- **All output goes through `ledShowAll()`**: both frames under one mutex,
  the status LED at 255, the strip at its own brightness under the power
  limit.
- **The strip is set up once per boot, for `ledCount` LEDs.** Its RMT buffer
  (96 bytes per LED, `ledRmtBytesPerLed`) is one block allocated by
  `ledOutputBeginStrip()` and never grown, so a new pin or count applies
  after a reboot (`reinitialize()` returns false). FastLED's own controller
  allocated 384 bytes per LED (113 KB measured for 300 LEDs).
- **The strip pin is a runtime value**, checked by `isSafeGPIO()`; the status
  LED's is the compile-time `BOARD_STATUS_LED_PIN`.
- **Power limit.** Each strip frame's current is estimated (20 mA per colour
  channel at 255, 1 mA per LED idle) and its brightness lowered to stay under
  `ledStripMaxCurrentMa` (1.5 A), below the eFuse's ~1.8 A minimum limit and
  the 3 A buck's spare. The reasoning is in `system_constants.h`.
- **eFuse.** `begin()` keeps EN low until the strip is registered, and leaves
  it low if that fails. The TPS259230 latches off after an overload;
  `powerCycle()` re-arms it (EN low 100 ms). The web runs it through
  `POST /api/leds/power-cycle`, a worker job, never on async_tcp.
- **Locking:** LED state locks (`LedEffects`, `StatusLed`) come before the
  output lock, never the other way. `LedEffects` creates its mutex in
  `begin()`, not the constructor. Public methods take it through
  `ManagerLock`; `...Internal` methods expect the caller to hold it. No lock
  across `delay()`. `ledShowAll()` holds the output lock until both frames
  are on the wire (~5 ms at 160 LEDs).
- **Effects** are time-based (`calculateDeltaTime()`), called at 60 Hz;
  `update()` returns true only when it drew a new frame, and only those are
  sent.
- Per-effect settings are compile-time defaults only; nothing is saved.

Adding an effect touches:

1. `src/core/led_config.h`: its config struct, its defaults, and a field in
   `LedEffectsConfig`
2. `src/leds/effects/NewEffect.{h,cpp}`: a subclass of `EffectBase`; call
   `initTiming()` in the constructor and count `completedCycles` (the
   manager stops the effect when the target is reached)
3. `src/core/led_config_loader.cpp`: defaults in `getDefaultLedEffectsConfig()`
4. `src/leds/effects/EffectRegistry.h`: include the header
5. `src/leds/effects/EffectRegistry.cpp`: `effectNames`, `numEffects`,
   `createEffect()` and `getDefaultColorsHex()`
6. `src/web/api_led_handlers.cpp`: map the speed and intensity sliders, or
   they do nothing
7. `src/web-static/settings/leds.html`: the dropdown entry and the colour
   template
8. `src/js-source/stores/settings-leds.js`: `showColorControls()` and
   `updateEffectParams()` (default colour)

### Physical regions (scb-6194)

Use `ledEffects().startEffectCyclesAuto("pulse", 1, LedRegions::Region::Head)`
to play one cycle on the head. The same optional argument on
`startEffectCycles` follows the three colours. Existing callers target All.
There is still one animation at a time. Its local LED zero is the beginning
of the chosen region. Buttons targets the whole ring.

The provisional 124-pixel layout starts at USB-C. With zero-based indices,
button 2 is 0–7, button 1 is 8–18, button 4 is 19–30, button 3 is 31–40,
Stem is 41–55 and Head is 56–123. These come from the key seams and modelled
strip lengths at 6.25 mm pitch. Confirm the start end, counts and order on
the assembled unit. Set the final inclusive LED for each section in Settings → LEDs. Swap button labels to match wiring.
Shorter strips use scaled boundaries. The configured count stays unchanged.

Debounced holds use hot pink, turquoise, violet and soft peach for buttons
1–4. LedFeedback.h draws the press trail and live printer signals in the
output snapshot before current limiting. Only the loop drives feedback.
The printer task publishes activity and never waits for the strip.
Keep previews separate from button actions and printer I/O. The status
pixel has its own output. Run the standalone test in scripts/tests/led_regions.cpp.

GET /api/config returns leds.map (auto or a saved map), leds.estimate
(the automatic layout in wire order with exclusive ends) and leds.activeCount.
For a 160-pixel strip, B10,A25,D40,C53,S72,H160 means B covers 0–9 and A
covers 10–24. One NVS string stores the calibrated map. A count change
without a matching map restores auto. POST /api/leds/test accepts region
(A/B/C/D/S/H/buttons/all) and an optional temporary map for previews. Region
length drives the effect's local indices. A test never invokes a button
action. Physical holds always use the saved map.
