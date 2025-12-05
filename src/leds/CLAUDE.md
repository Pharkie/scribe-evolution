# LED Effects - CLAUDE.md

<system_context>
LED effects system with conditional compilation.
FastLED-based cycle management and effect registry.
Thread-safe singleton pattern with RAII mutex locking.
Multi-board support: ESP32-C3, ESP32-S3 (4MB/8MB variants).
**Platform-agnostic code**: Same codebase works on both single-core C3 and dual-core S3.
**Status LED**: Custom PCB uses WS2812 RGB LED with color-coded WiFi status; mini boards use simple digital output.
</system_context>

<critical_notes>

- Conditional compilation with #ifdef ENABLE_LEDS
- All LED GPIO pins must pass safety validation
- Effects use cycle-based timing for consistency
- Effect registry pattern allows extensibility
- **Thread-safe singleton**: Mutex created in begin(), NOT constructor (critical for initialization order)
- **Mutex required for S3 (dual-core)**: No-op overhead on C3 (single-core) but prevents race conditions on S3
- **FastLED RMT configuration REQUIRED**: See platformio.ini for board-specific settings
- **Watchdog feeding**: LED operations can be slow, esp_task_wdt_reset() before FastLED.show()
- **NO platform-specific workarounds**: Clean code with proper watchdog management instead of hacks
  </critical_notes>

<paved_path>
Available Effects:
ChaseSingle, ChaseMulti, Rainbow, Twinkle, Pulse, Matrix, KnightRider
</paved_path>

<adding_new_led_effects>

## Adding a New LED Effect - Complete Guide

This guide covers all files that need modification when adding a new LED effect.

### Overview: Files to Modify

| File                                    | Purpose                                        |
| --------------------------------------- | ---------------------------------------------- |
| `src/core/led_config.h`                 | Add config struct and defaults                 |
| `src/leds/effects/NewEffect.h`          | Effect class header (NEW)                      |
| `src/leds/effects/NewEffect.cpp`        | Effect implementation (NEW)                    |
| `src/core/led_config_loader.cpp`        | Config loading/saving                          |
| `src/leds/effects/EffectRegistry.h`     | Include new header                             |
| `src/leds/effects/EffectRegistry.cpp`   | Register effect                                |
| `src/web/api_led_handlers.cpp`          | **Map speed/intensity sliders to effect**      |
| `src/web-static/settings/leds.html`     | **Web UI dropdown + color template**           |
| `src/js-source/stores/settings-leds.js` | **JS: showColorControls + updateEffectParams** |

### Step 1: Add Config Struct (led_config.h)

Add defaults near other effect defaults:

```cpp
// New Effect Settings
static const int DEFAULT_NEW_EFFECT_SPEED = DEFAULT_LED_EFFECT_SPEED;    // 50
static const int DEFAULT_NEW_EFFECT_CYCLES = DEFAULT_LED_EFFECT_CYCLES;  // 3
static const char *DEFAULT_NEW_EFFECT_COLOR = "#87CEEB";                 // Default color
```

Add config struct:

```cpp
struct NewEffectConfig {
    int speed;
    String defaultColor;
    // Add other effect-specific params as needed
};
```

Add to `LedEffectsConfig`:

```cpp
struct LedEffectsConfig {
    // ... existing configs ...
    NewEffectConfig newEffect;  // ADD THIS
};
```

### Step 2: Create Effect Header (effects/NewEffect.h)

```cpp
#ifndef NEW_EFFECT_H
#define NEW_EFFECT_H

#include <config/config.h>

#if ENABLE_LEDS

#include "EffectBase.h"

class NewEffect : public EffectBase {
public:
    NewEffect(const NewEffectConfig &config);

    bool update(CRGB *leds, int ledCount, int &effectStep, int &effectDirection,
                float &effectPhase, CRGB color1, CRGB color2, CRGB color3,
                int &completedCycles) override;

    void reset() override;
    String getName() const override { return "new_effect"; }

private:
    NewEffectConfig config;
    float stepAccumulator = 0.0f;  // For frame-rate independent timing
    // Add effect-specific state variables

    void clearAllLEDs(CRGB *leds, int ledCount);
};

#endif // ENABLE_LEDS
#endif // NEW_EFFECT_H
```

### Step 3: Create Effect Implementation (effects/NewEffect.cpp)

```cpp
#include "NewEffect.h"

#if ENABLE_LEDS

#include <core/logging.h>
#include <config/config.h>
#include <core/led_config.h>

NewEffect::NewEffect(const NewEffectConfig &config)
    : config(config), stepAccumulator(0.0f)
{
    initTiming();  // CRITICAL: Initialize base class timing
}

bool NewEffect::update(CRGB *leds, int ledCount, int &effectStep, int &effectDirection,
                       float &effectPhase, CRGB color1, CRGB color2, CRGB color3,
                       int &completedCycles)
{
    // Frame-rate independent timing
    float deltaTime = calculateDeltaTime();

    clearAllLEDs(leds, ledCount);

    // Time-based animation using helper
    float cycleSeconds = speedToCycleSeconds(config.speed);
    float stepsPerSecond = (float)ledCount / cycleSeconds;
    float stepsThisFrame = stepsPerSecond * deltaTime;

    stepAccumulator += stepsThisFrame;
    while (stepAccumulator >= 1.0f) {
        effectStep++;
        stepAccumulator -= 1.0f;
    }

    // Your effect logic here - modify leds[] array
    for (int i = 0; i < ledCount; i++) {
        leds[i] = color1;  // Example
    }

    // Check cycle completion
    if (effectStep >= ledCount) {
        completedCycles++;
        effectStep = 0;
        stepAccumulator = 0.0f;
        LOG_VERBOSE("LEDS", "NewEffect completed cycle %d", completedCycles);
    }

    return true;  // Always return true (manager handles stopping)
}

void NewEffect::reset() {
    EffectBase::reset();
    stepAccumulator = 0.0f;
}

void NewEffect::clearAllLEDs(CRGB *leds, int ledCount) {
    for (int i = 0; i < ledCount; i++) {
        leds[i] = CRGB::Black;
    }
}

#endif // ENABLE_LEDS
```

### Step 4: Update Config Loader (led_config_loader.cpp)

**In `getDefaultLedEffectsConfig()`:**

```cpp
// New Effect defaults
config.newEffect.speed = DEFAULT_NEW_EFFECT_SPEED;
config.newEffect.defaultColor = String(DEFAULT_NEW_EFFECT_COLOR);
```

**In `loadLedEffectsFromJson()`:**

```cpp
// Load New Effect configuration
JsonObject newEffect = effects["newEffect"];
if (!newEffect.isNull()) {
    effectsConfig.newEffect.speed = newEffect["speed"] | effectsConfig.newEffect.speed;
    effectsConfig.newEffect.defaultColor = newEffect["defaultColor"] | effectsConfig.newEffect.defaultColor;
}
```

**In `saveLedEffectsToJson()`:**

```cpp
// New Effect
JsonObject newEffect = effects["newEffect"].to<JsonObject>();
newEffect["speed"] = effectsConfig.newEffect.speed;
newEffect["defaultColor"] = effectsConfig.newEffect.defaultColor;
```

### Step 5: Update Effect Registry

**In EffectRegistry.h:**

```cpp
#include "NewEffect.h"  // Add include
```

**In EffectRegistry.cpp:**

Add to effectNames array and increment count:

```cpp
const String EffectRegistry::effectNames[] = {
    "chase_single",
    "rainbow",
    // ... existing ...
    "new_effect"  // ADD
};

const int EffectRegistry::numEffects = 8;  // INCREMENT
```

Add to `createEffect()`:

```cpp
else if (lowerName.equals("new_effect")) {
    return new NewEffect(effectsConfig.newEffect);
}
```

Add to `getDefaultColorsHex()`:

```cpp
else if (lower.equals("new_effect")) {
    h1 = effectsConfig.newEffect.defaultColor;
}
```

### Step 6: Add API Handler Case (EASY TO FORGET!)

**In `src/web/api_led_handlers.cpp`:**

Add a case in the if/else chain around line 282-420 to map speed/intensity sliders to your effect's config:

```cpp
else if (effectName.equalsIgnoreCase("new_effect"))
{
    // Speed: 1-100 (effect-specific mapping)
    if (speedProvided)
        playgroundConfig.newEffect.speed = speed;

    // Intensity: 1-100 (effect-specific mapping, e.g., trail length, density, block width)
    if (intensityProvided)
        playgroundConfig.newEffect.intensity = intensity;
}
```

**Without this step, the speed/intensity sliders in the web UI will have no effect!**

### Step 7: Update Web Interface (EASY TO FORGET!)

**In `src/web-static/settings/leds.html`:**

Add to effect dropdown:

```html
<option value="new_effect">New Effect Name</option>
```

Add to color controls template (for single-color effects):

```html
<template
  x-if="effect === 'chase_single' || effect === 'matrix' || ... || effect === 'new_effect'"
></template>
```

Or for multi-color effects like `chase_multi`, add a new template section.

**In `src/js-source/stores/settings-leds.js`:**

Add to `showColorControls()`:

```javascript
showColorControls() {
  return (
    this.config.leds &&
    (this.effect === "chase_single" ||
      // ... existing effects ...
      this.effect === "new_effect")  // ADD THIS
  );
},
```

Add to `updateEffectParams()`:

```javascript
} else if (this.effect === "new_effect") {
  this.colors = ["#87CEEB"]; // Default color (match DEFAULT_NEW_EFFECT_COLOR)
}
```

### Step 8: Build and Test

```bash
npm run build                           # Rebuild frontend
pio run -e c3-4mb-dev                   # Build firmware
pio run --target upload -e c3-4mb-dev   # Upload firmware
pio run --target uploadfs -e c3-4mb-dev # Upload filesystem (for web UI)
```

### Key Implementation Patterns

**Frame-rate independent timing:**

```cpp
float deltaTime = calculateDeltaTime();  // Seconds since last frame
float cycleSeconds = speedToCycleSeconds(config.speed);  // speed 1-100 mapped to 5-1 seconds
```

**Cycle completion:**

- Increment `completedCycles` when a logical cycle finishes
- Manager stops effect when `completedCycles >= targetCycles`
- Manager handles final 3-second fade-out automatically

**Color scaling (for fading/intensity):**

```cpp
uint8_t scale = (uint8_t)(intensity * 255.0f);
CRGB ledColor = color1;
nscale8x3_video(ledColor.r, ledColor.g, ledColor.b, scale);
leds[i] = ledColor;
```

### Checklist

- [ ] `led_config.h`: Add defaults and config struct
- [ ] `led_config.h`: Add to LedEffectsConfig
- [ ] `effects/NewEffect.h`: Create header
- [ ] `effects/NewEffect.cpp`: Create implementation with `initTiming()` call
- [ ] `led_config_loader.cpp`: Add to defaults function
- [ ] `led_config_loader.cpp`: Add to load function
- [ ] `led_config_loader.cpp`: Add to save function
- [ ] `EffectRegistry.h`: Add include
- [ ] `EffectRegistry.cpp`: Add to effectNames array
- [ ] `EffectRegistry.cpp`: Increment numEffects
- [ ] `EffectRegistry.cpp`: Add createEffect case
- [ ] `EffectRegistry.cpp`: Add getDefaultColorsHex case
- [ ] `api_led_handlers.cpp`: Add effect case for speed/intensity mapping
- [ ] `leds.html`: Add to dropdown
- [ ] `leds.html`: Add to color controls template
- [ ] `settings-leds.js`: Add to showColorControls()
- [ ] `settings-leds.js`: Add to updateEffectParams() with default color
- [ ] `npm run build`: Rebuild frontend
- [ ] `pio run`: Verify compilation

</adding_new_led_effects>

<fatal_implications>

- Missing #ifdef guards = Compile errors when LEDs disabled
- Skip GPIO validation = Hardware damage
- Poor cycle timing = Jerky animations
- Memory leaks = System crashes
- Missing FastLED RMT flags = ESP32-C3 crashes on LED effect start
- Create mutex in constructor = Nullptr crashes on early access
  </fatal_implications>

<fastled_rmt_configuration>

## FastLED RMT Driver Configuration (CRITICAL for ESP32)

FastLED uses the ESP32's RMT (Remote Control) peripheral for WS2812B LED strips.
**REQUIRED** build flags in platformio.ini for ALL ESP32 variants:

```ini
-DFASTLED_RMT_MAX_CHANNELS=1      # Use 1 RMT channel (single LED strip)
-DFASTLED_RMT_BUILTIN_DRIVER=1    # Use stable ESP-IDF RMT driver
```

### Why These Flags Are Critical

**Without these flags:**

- ESP32-C3: Crashes with "Load access fault" when calling FastLED.show()
- ESP32-S3: May work but uses unstable custom RMT driver
- Random crashes during LED operations
- RMT channel conflicts with other peripherals

**RMT Channel Capabilities:**

- ESP32-C3: 4 RMT channels (RMT0-RMT3)
- ESP32-S3: 4 TX + 4 RX channels (8 total, but 4 usable for TX)

**MAX_CHANNELS=1 chosen because:**

- Scribe hardware uses single LED strip per board
- Prevents conflicts with other RMT users (IR remotes, etc.)
- Conservative, stable configuration
- Can be increased to 2-4 if multiple LED strips needed

**BUILTIN_DRIVER=1 chosen because:**

- Uses ESP-IDF's native RMT driver (better tested)
- More stable than FastLED's custom implementation
- Prevents memory access violations
- Required for ESP32-C3 stability

### Board Configuration Status

LED support by platform:

- ✅ **ESP32-C3**: ENABLED with RMT driver (ENABLE_LEDS=1) - Watchdog timeout fix applied
- ✅ **ESP32-S3** (all variants): ENABLED with RMT driver (ENABLE_LEDS=1)
  - esp32s3_base (lines 95-96): RMT configured
  - esp32s3_4mb_base (lines 118-119): RMT configured
  - esp32s3-8mb-custom-pcb: Inherits from esp32s3_base

### ESP32-C3 Historical Issue (RESOLVED)

**Previous Issue**: ESP32-C3 experienced watchdog timeouts due to accumulated debugging workarounds and missing watchdog resets.

**Root Cause**:

- Multiple FastLED.show() calls with delays
- Disabled mutex causing potential issues
- No watchdog reset before slow LED operations
- Accumulated debugging code from past investigation attempts

**Solution**:

- Removed all platform-specific workarounds and hacks
- Re-enabled proper mutex locking (required for S3, harmless on C3)
- Added esp_task_wdt_reset() before FastLED.show() in update()
- Clean, platform-agnostic codebase

**Key Principle**: One clean codebase for all platforms - proper watchdog feeding instead of conditional compilation hacks.
</fastled_rmt_configuration>

<thread_safe_architecture>

## LedEffects Thread-Safe Singleton

Follows the same pattern as all core singletons (LogManager, APIClient, etc.):

```cpp
// Singleton access
LedEffects& LedEffects::getInstance() {
    static LedEffects instance;  // Meyer's singleton
    return instance;
}

// Helper function for convenience
inline LedEffects& ledEffects() {
    return LedEffects::getInstance();
}

// Initialization (MUST be called in setup())
ledEffects().begin();

// Thread-safe operations
ledEffects().startEffectCycles("chase_single", 1, 0x0000FF);
ledEffects().update();  // Called in main loop
ledEffects().stopEffect();
```

**CRITICAL PATTERN**:

- Constructor: Initialize all members, set mutex=nullptr, initialized=false
- begin(): Create mutex HERE (ensures FreeRTOS is ready), call reinitializeInternal()
- All public methods: Check initialized flag, acquire mutex, call internal method
- Internal methods: Assume mutex already held by caller

**RAII Lock Guard (LedLock)**:

- Automatically acquires mutex on construction
- Automatically releases mutex on destruction
- Prevents mutex leaks from early returns or exceptions
- Used by all public methods

See src/core/CLAUDE.md for complete singleton pattern documentation.
</thread_safe_architecture>

<status_led_module>

## StatusLed Module (Custom PCB Only)

**Location**: `src/leds/StatusLed.h`, `src/leds/StatusLed.cpp`

The StatusLed module provides WS2812 RGB LED control for the custom PCB's status indicator. This is separate from the main LED strip and only compiles when `BOARD_ESP32S3_CUSTOM_PCB && ENABLE_LEDS`.

### Architecture

**Static Class Pattern**:

- All methods are static - no instance needed
- Separate `CRGB statusLed[1]` array from main LED strip
- Compile-time GPIO pin selection via switch statement (FastLED requirement)

**Usage in network.cpp**:

```cpp
#if defined(BOARD_ESP32S3_CUSTOM_PCB) && ENABLE_LEDS
    // Custom PCB: WS2812 RGB status LED
    #include "leds/StatusLed.h"

    void initializeStatusLED() {
        StatusLed::begin();
    }

    void updateStatusLED() {
        switch (currentWiFiMode) {
        case WIFI_MODE_CONNECTING:
            StatusLed::setBlink(CRGB::Orange, 250);  // Fast orange blink
            StatusLed::update();
            break;
        case WIFI_MODE_STA_CONNECTED:
            StatusLed::setSolid(CRGB::Green);        // Solid green
            break;
        case WIFI_MODE_AP_FALLBACK:
            StatusLed::setBlink(CRGB::Blue, 1000);   // Slow blue blink
            StatusLed::update();
            break;
        case WIFI_MODE_DISCONNECTED:
            StatusLed::off();                         // Off
            break;
        }
    }
#else
    // Mini boards: Simple digital output
    void initializeStatusLED() {
        pinMode(statusLEDPin, OUTPUT);
        digitalWrite(statusLEDPin, LOW);
    }

    void updateStatusLED() {
        // Simple on/off/blink logic with digitalWrite
    }
#endif
```

### API Reference

**Initialization**:

```cpp
StatusLed::begin();  // Initialize FastLED for status LED
```

**Solid Color**:

```cpp
StatusLed::setSolid(CRGB::Green);  // Set solid color, shows immediately
```

**Blinking**:

```cpp
StatusLed::setBlink(CRGB::Orange, 250);  // Set blink color and interval (ms)
StatusLed::update();                      // Must call in loop to handle timing
```

**Turn Off**:

```cpp
StatusLed::off();  // Turn LED off immediately
```

### Color Coding (WiFi Status)

- **Orange blink (250ms)**: Connecting to WiFi
- **Solid green**: Connected to WiFi
- **Blue blink (1000ms)**: AP mode (fallback)
- **Off**: Disconnected

### Key Design Points

1. **Separate from LED strip**: Uses independent `CRGB statusLed[1]` array
2. **100% brightness**: Maximum visibility for status indication
3. **Fast blink**: 250ms interval clearer than slow pulse
4. **Conditional compilation**: Zero overhead on mini boards
5. **Static methods**: No singleton needed, simpler than LedEffects

### FastLED Compile-Time GPIO Selection

FastLED requires compile-time GPIO pin selection via template parameters. StatusLed uses a switch statement to handle this:

```cpp
void StatusLed::begin() {
    switch (BOARD_STATUS_LED_PIN) {
        case 16: FastLED.addLeds<WS2812, 16, GRB>(statusLed, 1); break;
        // Add more cases if needed for other GPIO pins
        default: break;
    }
    FastLED.setBrightness(255);  // 100% brightness
}
```

This pattern allows runtime board configuration while satisfying FastLED's compile-time requirements.

</status_led_module>

<heap_memory_considerations>

## FastLED Memory Requirements and Heap Fragmentation

### Critical Discovery: Contiguous Memory Requirement

**FastLED's RMT buffer requires CONTIGUOUS heap memory**, not just total free heap.

#### Memory Calculation

- **96 bytes per LED** (24 bits RGB × 4 bytes per RMT bit)
- Examples:
  - 100 LEDs = 9,600 bytes (9.4KB) contiguous
  - 130 LEDs = 12,480 bytes (12.2KB) contiguous
  - 160 LEDs = 15,360 bytes (15KB) contiguous
  - 300 LEDs = 28,800 bytes (28.1KB) contiguous

#### Proper Heap Checking Pattern

**WRONG** (only checks total free):

```cpp
if (ESP.getFreeHeap() < neededBytes) {
    return false;  // Misleading! May have free heap but fragmented
}
```

**CORRECT** (checks largest contiguous block):

```cpp
size_t largestBlock = ESP.getMaxAllocHeap();
if (largestBlock < neededBytes) {
    LOG_ERROR("Heap too fragmented: %d bytes free, %d largest block, need %d",
              ESP.getFreeHeap(), largestBlock, neededBytes);
    return false;
}
```

#### Real-World Example

This pattern fixed a crash at 130 LEDs:

- Total free heap: 198KB (looked fine!)
- Largest contiguous block: ~11KB (too small for 12.5KB RMT buffer)
- FastLED allocation failed with heap corruption

After optimization (zero-copy config + response-first pattern):

- Total free heap: 170KB
- Largest contiguous block: 159KB
- 130+ LEDs work perfectly ✅

#### When to Use This Pattern

**Required for allocations >4KB:**

- FastLED RMT buffers
- DMA buffers
- Large arrays/structs
- Image buffers
- File buffers

**Not needed for:**

- Small objects (<1KB)
- Arduino String allocations
- JSON documents (ArduinoJson handles fragmentation internally)

#### Implementation Location

See [src/leds/LedEffects.cpp:159-192](../leds/LedEffects.cpp#L159-L192) for reference implementation.

</heap_memory_considerations>
