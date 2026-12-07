# LEDs: strip effects and the status LED

FastLED (pinned at 3.10.3) drives two WS2812 controllers: the strip
(`LedEffects`, data on GPIO 14) and the PCB's single status LED (`StatusLed`,
GPIO 16, shows the WiFi state). Everything here compiles only with
`ENABLE_LEDS`; `src/core/led_stub.cpp` stands in when it is off.

- **Keep `-DFASTLED_RMT_MAX_CHANNELS=1 -DFASTLED_RMT_BUILTIN_DRIVER=1`** in
  platformio.ini. Without them FastLED uses its own RMT driver, which crashed
  the ESP32-C3 in `FastLED.show()`.
- **The data pin is a template parameter.** `addLeds<WS2812B, pin, GRB>` needs
  a compile-time pin, hence the `FASTLED_INIT_CASE` switch over every usable
  GPIO. `addLeds` is called once per boot: changing the pin needs a reboot,
  and calling it twice corrupts memory.
- **The strip buffer is sized for `MAX_LEDS` (300), whatever the strip
  length.** `staticLEDs` is a static array and FastLED is registered for all
  300 LEDs, so the LED count can change without re-registering. The RMT
  buffer needs about 96 bytes per LED in one contiguous block;
  `reinitializeInternal()` checks the largest free block, not the total.
  Measured on the board (7 Dec 2026): `ledEffects().begin()` takes about
  113 KB of heap with a 30-LED strip.
- **Brightness is global in FastLED.** `StatusLed::begin()` sets 255, then
  `LedEffects` sets the configured brightness, which also dims the status LED.
- **Locking:** `LedEffects` creates its mutex in `begin()`, not the
  constructor. Public methods take it through `ManagerLock`; `...Internal`
  methods expect the caller to hold it. Reset the watchdog before every
  `FastLED.show()`.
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
