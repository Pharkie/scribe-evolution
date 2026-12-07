import {
  loadConfiguration,
  saveConfiguration,
  triggerLedEffect,
  turnOffLeds,
  powerCycleLeds,
} from "../api/settings.js";

export function createSettingsLedsStore() {
  return {
    loaded: false,
    error: null,
    saving: false,
    initialized: false,
    // null until loaded; the page renders only after load (x-if)
    config: null,
    originalConfig: null,

    // Effects playground (not saved). Starts from the firmware's defaults
    // for the chosen effect (GET /api/config leds.effectDefaults).
    effect: "chase_single", // Must match the first option in the select
    speed: null,
    intensity: null,
    cycles: null,
    colors: null,
    testingEffect: false,
    // Test button state
    // Label state: 'started' | 'error' | null
    testStatus: null,
    // Visual pressed state (immediate)
    testPressed: false,
    // Fade-back flag (enables transition when returning to default)
    testFading: false,
    // Stop button state
    stopStatus: null, // 'stopped' | 'error' | null
    stopPressed: false,
    stopFading: false,
    // Power-cycle button state
    powerCycleStatus: null, // 'queued' | 'error' | null
    powerCyclePressed: false,
    powerCycleFading: false,

    // Color presets for swatch selection
    colorPresets: [
      "#0062ff", // Blue
      "#ff0000", // Red
      "#00ff00", // Green
      "#ff00ff", // Magenta
      "#ffff00", // Yellow
      "#00ffff", // Cyan
    ],

    get canSave() {
      return !this.saving && this.loaded && !this.error && this.hasChanges;
    },

    get hasChanges() {
      // Only check system settings that are actually saved (not playground effects)
      const currentSystemSettings = {
        count: this.config.leds.count,
        brightness: this.config.leds.brightness,
      };
      const originalSystemSettings = {
        count: this.originalConfig.leds.count,
        brightness: this.originalConfig.leds.brightness,
      };
      return (
        JSON.stringify(currentSystemSettings) !==
        JSON.stringify(originalSystemSettings)
      );
    },

    async loadConfiguration() {
      // Duplicate initialization guard (failsafe)
      if (this.initialized) {
        return;
      }
      this.initialized = true;

      this.loaded = false;
      this.error = null;
      try {
        const data = await loadConfiguration();

        this.config = {
          leds: {
            pin: data.leds.pin,
            count: data.leds.count,
            brightness: data.leds.brightness,
            effectDefaults: data.leds.effectDefaults,
          },
        };
        this.originalConfig = {
          leds: {
            count: data.leds.count,
            brightness: data.leds.brightness,
          },
        };

        this.updateEffectParams();

        this.loaded = true; // Mark as loaded AFTER data assignment
      } catch (error) {
        this.error = `Failed to load configuration: ${error.message}`;
      }
    },

    async saveConfiguration() {
      if (!this.canSave) {
        return;
      }

      this.saving = true;
      this.error = null;

      try {
        // Create partial config with ONLY LED system settings (exclude effect playground params)
        const partialConfig = {
          leds: {
            count: this.config.leds.count,
            brightness: this.config.leds.brightness,
          },
        };

        await saveConfiguration(partialConfig);

        // Success - update original config for system settings only (not playground effects)
        this.originalConfig.leds.count = this.config.leds.count;
        this.originalConfig.leds.brightness = this.config.leds.brightness;

        // Redirect to settings overview with success parameter (no timeout)
        window.location.href = "/settings/?saved=leds";
      } catch (error) {
        console.error("Error saving configuration:", error);
        this.error = error.message;
        this.showErrorMessage(this.error);
        this.saving = false;
      }
    },

    cancelConfiguration() {
      window.location.href = "/settings/";
    },

    showColorControls() {
      return (
        this.effect === "chase_single" ||
        this.effect === "chase_multi" ||
        this.effect === "matrix" ||
        this.effect === "twinkle" ||
        this.effect === "pulse" ||
        this.effect === "knight_rider"
      );
    },

    // Reset the playground to the firmware's defaults for the chosen effect.
    // An effect the firmware sends no defaults for is an error, not a guess.
    updateEffectParams() {
      const defaults = this.config.leds.effectDefaults[this.effect];
      if (!defaults) {
        throw new Error(`No firmware defaults for LED effect "${this.effect}"`);
      }
      this.speed = defaults.speed;
      this.intensity = defaults.intensity;
      this.cycles = defaults.cycles;
      this.colors = [...defaults.colors];
    },

    get testButtonLabel() {
      // Two end states: started or error; default label otherwise
      if (this.testStatus === "started") return "LED effect started";
      if (this.testStatus === "error") return "Error";
      return "Test LED Effect";
    },

    get stopButtonLabel() {
      if (this.stopStatus === "stopped") return "Stopped";
      if (this.stopStatus === "error") return "Error";
      return "Stop Test";
    },

    get powerCycleButtonLabel() {
      if (this.powerCycleStatus === "queued") return "Power-cycling";
      if (this.powerCycleStatus === "error") return "Error";
      return "Power-cycle LEDs";
    },

    async testLedEffect() {
      if (this.testingEffect) return;

      this.testingEffect = true;
      try {
        // Create effect parameters object (exclude system settings like brightness)
        let colors = this.colors;

        // Only send relevant colors based on C++ config requirements
        if (
          this.effect === "chase_single" ||
          this.effect === "matrix" ||
          this.effect === "twinkle" ||
          this.effect === "pulse"
        ) {
          // Single color effects
          colors = [colors[0]];
        } else if (this.effect === "chase_multi") {
          // Multi color effects need exactly 3 colors
          colors = colors.slice(0, 3);
        } else if (this.effect === "rainbow") {
          // Rainbow ignores explicit colors
          colors = [];
        }

        const effectParams = {
          effect: this.effect,
          speed: this.speed,
          intensity: this.intensity,
          cycles: this.cycles,
          colors: colors,
        };

        // Use triggerLedEffect from API
        await triggerLedEffect(effectParams);
        // Success: show pressed state immediately, then fade back
        const fadeMs = 2000;
        this.testStatus = "started"; // label on
        this.testFading = false;
        this.testPressed = true; // pressed style immediately
        setTimeout(() => {
          this.testPressed = false; // remove pressed
          this.testFading = true; // enable fade to default
        }, 0);
        setTimeout(() => {
          this.testFading = false; // fade done
          if (this.testStatus === "started") this.testStatus = null; // reset label
        }, fadeMs);
      } catch (error) {
        console.error("Failed to test LED effect:", error);
        this.showErrorMessage("Failed to test LED effect: " + error.message);
        // Error: show pressed error state immediately, then fade back
        const fadeMs = 2000;
        this.testStatus = "error";
        this.testFading = false;
        this.testPressed = true;
        setTimeout(() => {
          this.testPressed = false;
          this.testFading = true;
        }, 0);
        setTimeout(() => {
          this.testFading = false;
          if (this.testStatus === "error") this.testStatus = null;
        }, fadeMs);
      } finally {
        this.testingEffect = false;
      }
    },

    async turnOffLeds() {
      try {
        await turnOffLeds();
        const fadeMs = 2000;
        this.stopStatus = "stopped";
        this.stopFading = false;
        this.stopPressed = true;
        setTimeout(() => {
          this.stopPressed = false;
          this.stopFading = true;
        }, 0);
        setTimeout(() => {
          this.stopFading = false;
          if (this.stopStatus === "stopped") this.stopStatus = null;
        }, fadeMs);
      } catch (error) {
        console.error("Failed to turn off LEDs:", error);
        this.showErrorMessage("Failed to turn off LEDs: " + error.message);
        const fadeMs = 2000;
        this.stopStatus = "error";
        this.stopFading = false;
        this.stopPressed = true;
        setTimeout(() => {
          this.stopPressed = false;
          this.stopFading = true;
        }, 0);
        setTimeout(() => {
          this.stopFading = false;
          if (this.stopStatus === "error") this.stopStatus = null;
        }, fadeMs);
      }
    },

    async powerCycleLeds() {
      try {
        await powerCycleLeds();
        this.powerCycleStatus = "queued";
      } catch (error) {
        console.error("Failed to power-cycle LEDs:", error);
        this.showErrorMessage("Failed to power-cycle LEDs: " + error.message);
        this.powerCycleStatus = "error";
      }
      // Pressed state now, then fade back to the default label
      const fadeMs = 2000;
      const status = this.powerCycleStatus;
      this.powerCycleFading = false;
      this.powerCyclePressed = true;
      setTimeout(() => {
        this.powerCyclePressed = false;
        this.powerCycleFading = true;
      }, 0);
      setTimeout(() => {
        this.powerCycleFading = false;
        if (this.powerCycleStatus === status) this.powerCycleStatus = null;
      }, fadeMs);
    },

    showErrorMessage(message) {
      this.error = message;
    },
  };
}
