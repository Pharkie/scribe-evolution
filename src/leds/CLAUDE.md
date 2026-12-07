# LEDs: strip effects and the status LED

FastLED (pinned at 3.10.3) drives two WS2812 controllers: the strip
(`LedEffects`, data on GPIO 14, power through eFuse U4 on GPIO 10) and the
PCB's single status LED (`StatusLed`, GPIO 16, shows the WiFi state). LEDs
are always built.

- **Keep `-DFASTLED_RMT_MAX_CHANNELS=1 -DFASTLED_RMT_BUILTIN_DRIVER=1`** in
  platformio.ini. Without them FastLED uses its own, less stable RMT driver.
  Without `FASTLED_RMT_MAX_TICKS_FOR_GTX_SEM` in platformio.ini, a lost RMT
  interrupt hangs a show until the watchdog resets the board.
- **All output goes through `LedOutput`.** The RMT driver sends nothing until
  every registered controller has been shown, so `ledShowAll()` shows both,
  under one mutex: the status LED at 255, the strip at its own brightness
  under the power limit. No other file calls `FastLED.addLeds()`, `.show()`,
  `.setBrightness()` or `showLeds()`.
- **The strip is registered once per boot, for `ledCount` LEDs**, with
  LedOutput's `StripController`: FastLED's WS2812B on the same RMT driver,
  but with an RMT buffer of 96 bytes per LED (`ledRmtBytesPerLed`) where
  FastLED 3.10.3's own controller allocates 384. The buffer is one block,
  allocated at the first frame and never grown, so a new pin or count
  applies after a reboot (`reinitialize()` returns false); growing a
  registered strip would overrun it. Measured (7 Dec 2026): 113 KB when
  FastLED's controller was registered for 300 LEDs.
- **The strip pin is a runtime value** (`StripController`), checked by
  `isSafeGPIO()`; the status LED's is the compile-time
  `BOARD_STATUS_LED_PIN`.
- **Power limit.** Each strip frame's current is estimated (20 mA per colour
  channel at 255, 1 mA per LED idle) and its brightness lowered to stay under
  `ledStripMaxCurrentMa` (1.5 A), below the eFuse's ~1.8 A minimum limit and
  the 3 A buck's spare. The reasoning is in `system_constants.h`.
- **eFuse.** `begin()` keeps EN low until the strip is registered, and leaves
  it low if that fails. The TPS259230 latches off after an overload;
  `powerCycle()` re-arms it (EN low 100 ms).
- **Locking:** LED state locks (`LedEffects`, `StatusLed`) come before the
  output lock, never the other way. `LedEffects` creates its mutex in
  `begin()`, not the constructor. Public methods take it through
  `ManagerLock`; `...Internal` methods expect the caller to hold it. No lock
  across `delay()`. `ledShowAll()` resets the watchdog.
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
