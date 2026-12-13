import {
  loadConfiguration,
  saveConfiguration,
  triggerLedEffect,
  turnOffLeds,
  powerCycleLeds,
} from "../api/settings.js";

export function createSettingsLedsStore() {
  return {
    loaded: false, // true after the first load, success or failure
    error: null, // the load failed: replaces the page
    actionError: null, // a save failed: shown beside the Save button
    testError: null, // a test, stop or power-cycle failed: shown beside those buttons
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

    target: "all",
    parts: null,
    automatic: true,
    previewStatus: null,
    labels: {
      A: ["Button A · 1", "#ff2080"], B: ["Button B · 2", "#00e5c6"],
      C: ["Button C · 3", "#8020ff"], D: ["Button D · 4", "#ffab80"],
      S: ["Stem", "#00ffff"], H: ["Head", "#b000ff"],
    },

    loadMap(map) {
      this.automatic = map === "auto";
      const rows = this.automatic ? this.config.leds.estimate :
        map.split(",").map((s) => ({ id: s[0], end: Number(s.slice(1)) }));
      this.parts = rows.map(({ id, end }) => ({ id, last: end - 1 }));
      this.previewStatus = null;
    },

    get countChanged() {
      return this.config.leds.count !== this.originalConfig.leds.count;
    },

    first(i) {
      return i ? this.parts[i - 1].last + 1 : 0;
    },

    get mapValue() {
      if (this.automatic || this.countChanged) return "auto";
      return this.parts.map((p) => p.id + (p.last + 1)).join(",");
    },

    get mapError() {
      if (this.countChanged || this.automatic) return null;
      const count = this.config.leds.count;
      for (let i = 0; i < this.parts.length; ++i) {
        const end = this.parts[i].last;
        if (!Number.isInteger(end) || end < this.first(i) || end > count - (6 - i))
          return "Use increasing LED numbers. Leave at least one LED for each section.";
      }
      return null;
    },

    get previewBlocked() {
      return this.countChanged || this.mapError !== null ||
        this.config.leds.activeCount !== this.config.leds.count;
    },

    swapButton(index, id) {
      const other = this.parts.find((p) => p.id === id);
      other.id = this.parts[index].id;
      this.parts[index].id = id;
      this.automatic = false;
      this.previewStatus = null;
    },

    signals: [
      ["A", "A · Hot pink"], ["B", "B · Turquoise"], ["C", "C · Violet"], ["D", "D · Soft peach"],
      ["printing", "Printing · Green"], ["paper", "Paper out · Amber"], ["fault", "Fault · Red"],
    ],

    async previewSignal([id, label]) {
      if (this.previewBlocked || this.testingEffect) return;
      this.testingEffect = true;
      this.previewStatus = null;
      try {
        const params = id.length === 1 ? { effect: "journey", region: id } : { effect: id };
        await triggerLedEffect({ ...params, map: this.mapValue });
        this.previewStatus = label + " preview started";
      } catch (error) {
        this.previewStatus = error.message;
      } finally {
        this.testingEffect = false;
      }
    },

    async previewPart(part) {
      if (this.previewBlocked || this.testingEffect) return;
      this.testingEffect = true;
      this.previewStatus = null;
      try {
        const [label, colour] = this.labels[part.id];
        await triggerLedEffect({ effect: "pulse", region: part.id, map: this.mapValue,
          colors: [colour], speed: 50, intensity: 100, cycles: 1 });
        this.previewStatus = label + " pulse started";
      } catch (error) {
        this.previewStatus = error.message;
      } finally {
        this.testingEffect = false;
      }
    },

    get canSave() {
      return !this.saving && this.loaded && !this.error && !this.mapError && this.hasChanges;
    },

    get hasChanges() {
      // Only check system settings that are actually saved (not playground effects)
      const currentSystemSettings = {
        count: this.config.leds.count,
        map: this.mapValue,
        brightness: this.config.leds.brightness,
      };
      const originalSystemSettings = {
        count: this.originalConfig.leds.count,
        map: this.originalConfig.leds.map,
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

      try {
        const data = await loadConfiguration();

        this.config = {
          leds: {
            pin: data.leds.pin,
            activeCount: data.leds.activeCount,
            estimate: data.leds.estimate,
            count: data.leds.count,
            map: data.leds.map,
            brightness: data.leds.brightness,
            effectDefaults: data.leds.effectDefaults,
          },
        };
        this.originalConfig = {
          leds: {
            count: data.leds.count,
            map: data.leds.map,
            brightness: data.leds.brightness,
          },
        };

        this.loadMap(data.leds.map);
        this.updateEffectParams();
      } catch (error) {
        this.error = `Failed to load configuration: ${error.message}`;
      } finally {
        this.loaded = true;
      }
    },

    async saveConfiguration() {
      if (!this.canSave) {
        return;
      }

      this.saving = true;
      this.actionError = null;

      try {
        // Create partial config with ONLY LED system settings (exclude effect playground params)
        const partialConfig = {
          leds: {
            count: this.config.leds.count,
            map: this.mapValue,
            brightness: this.config.leds.brightness,
          },
        };

        await saveConfiguration(partialConfig);

        // Redirect to settings overview with success parameter (no timeout)
        window.location.href = "/settings/?saved=leds";
      } catch (error) {
        console.error("Error saving configuration:", error);
        this.actionError = error.message;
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
      if (this.testingEffect || this.previewBlocked) return;

      this.testingEffect = true;
      this.testError = null;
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
          region: this.target,
          map: this.mapValue,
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
        this.testError = error.message;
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
      this.testError = null;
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
        this.testError = error.message;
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
      this.testError = null;
      try {
        await powerCycleLeds();
        this.powerCycleStatus = "queued";
      } catch (error) {
        console.error("Failed to power-cycle LEDs:", error);
        this.testError = error.message;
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
  };
}
