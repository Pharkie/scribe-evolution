import { loadConfiguration, saveConfiguration } from "../api/settings.js";
import { pollJob } from "../api/http.js";

export function createSettingsUnbiddenInkStore() {
  return {
    loaded: false, // set in a finally after the first load
    saving: false,
    error: null, // the load failed
    actionError: null, // the last save failed
    initialized: false,

    // The device's Unbidden Ink settings, as stored. null until loaded.
    config: null,
    // The providers and models the firmware accepts (from GET /api/config)
    providers: null,

    originalValues: null,
    apiTokenModified: false,
    // Track connection test state for button label logic
    chatgptTested: false,
    chatgptTestSuccess: false,
    // Why a test of the saved key failed (not a validation error: the saved
    // key is not being changed, so it must not block saving other settings)
    chatgptTestError: null,

    // Validation state
    validation: {
      errors: {},
    },

    get availableModels() {
      return this.providers.find(
        (provider) => provider.id === this.config.unbiddenInk.aiProvider,
      ).models;
    },

    // True when the saved model is not in the provider's list: the user must choose
    get modelNeedsChoice() {
      return !this.availableModels.includes(this.config.unbiddenInk.aiModel);
    },

    async loadConfiguration() {
      // Duplicate initialization guard (failsafe)
      if (this.initialized) {
        return;
      }
      this.initialized = true;

      try {
        const config = await loadConfiguration();
        const ink = config.unbiddenInk;

        this.providers = ink.aiProviders;
        this.config = {
          unbiddenInk: {
            enabled: ink.enabled,
            // The device never returns keys, only whether each is stored.
            // A blank key on save keeps the stored one.
            chatgptApiToken: "",
            anthropicApiKey: "",
            googleApiKey: "",
            chatgptApiTokenSet: ink.chatgptApiTokenSet,
            anthropicApiKeySet: ink.anthropicApiKeySet,
            googleApiKeySet: ink.googleApiKeySet,
            aiProvider: ink.aiProvider,
            aiModel: ink.aiModel,
            aiTemperature: ink.aiTemperature,
            aiMaxTokens: ink.aiMaxTokens,
            startHour: ink.startHour,
            endHour: ink.endHour,
            frequencyMinutes: ink.frequencyMinutes,
            prompt: ink.prompt,
            promptPresets: ink.promptPresets,
            status: ink.status,
            nextScheduled: ink.nextScheduled,
          },
        };

        // The stored values, to send only what the user changes
        this.originalValues = {};
        for (const field of this.settingFields) {
          this.originalValues[field] = this.config.unbiddenInk[field];
        }
      } catch (error) {
        console.error("Failed to load configuration:", error);
        this.error = error.message;
      } finally {
        this.loaded = true;
      }
    },

    // The settings saved as stored fields (the keys are handled apart)
    settingFields: [
      "enabled",
      "aiProvider",
      "aiModel",
      "aiTemperature",
      "aiMaxTokens",
      "startHour",
      "endHour",
      "frequencyMinutes",
      "prompt",
    ],

    // The settings the user changed since the load. A new provider is sent
    // with its model: the device checks them together.
    get changedSettings() {
      const changed = {};
      for (const field of this.settingFields) {
        if (this.config.unbiddenInk[field] !== this.originalValues[field]) {
          changed[field] = this.config.unbiddenInk[field];
        }
      }
      if ("aiProvider" in changed || "aiModel" in changed) {
        changed.aiProvider = this.config.unbiddenInk.aiProvider;
        changed.aiModel = this.config.unbiddenInk.aiModel;
      }
      return changed;
    },

    // The AI keys the user typed (a blank key keeps the stored one)
    get typedKeys() {
      const typed = {};
      for (const field of [
        "chatgptApiToken",
        "anthropicApiKey",
        "googleApiKey",
      ]) {
        if (this.config.unbiddenInk[field] !== "") {
          typed[field] = this.config.unbiddenInk[field];
        }
      }
      return typed;
    },

    async saveConfiguration() {
      this.saving = true;
      this.actionError = null;

      try {
        await saveConfiguration({
          unbiddenInk: { ...this.changedSettings, ...this.typedKeys },
        });

        // Redirect immediately with success parameter
        window.location.href = "/settings/?saved=unbiddenInk";
      } catch (error) {
        console.error("Failed to save configuration:", error);
        this.actionError = error.message;
        this.saving = false; // Only reset on error
      }
    },

    cancelConfiguration() {
      window.location.href = "/settings/";
    },

    get canSave() {
      // Must have no validation errors
      const hasValidationErrors =
        Object.keys(this.validation.errors).length > 0;

      // If a key changed and it's still marked as modified,
      // require a successful test (which clears apiTokenModified) before allowing save.
      const blockedByTokenTest =
        Object.keys(this.typedKeys).length > 0 && this.apiTokenModified;

      return (
        this.hasUnsavedChanges &&
        !hasValidationErrors &&
        !blockedByTokenTest &&
        !this.modelNeedsChoice &&
        !this.saving
      );
    },

    // Clear API token field on focus (standard UX pattern)
    clearChatgptTokenFieldOnFocus() {
      if (this.config.unbiddenInk.chatgptApiToken) {
        this.config.unbiddenInk.chatgptApiToken = "";
        this.apiTokenModified = true;
        // Invalidate previous test result when user starts editing
        this.chatgptTested = false;
        this.chatgptTestSuccess = false;
        this.chatgptTestError = null;
      }
    },

    // True when the field holds a new key; else a test uses the saved one
    get chatgptTokenTyped() {
      return this.config.unbiddenInk.chatgptApiToken.trim() !== "";
    },

    // A typed key can be tested until its test ends (then edit it again);
    // the saved key can be tested whenever one is saved
    get canTestChatgpt() {
      if (this.chatgptTesting || !this.config.unbiddenInk.enabled) {
        return false;
      }
      if (this.chatgptTokenTyped) {
        return this.apiTokenModified;
      }
      return this.config.unbiddenInk.chatgptApiTokenSet;
    },

    // Token Tracking
    trackChatgptTokenChange(newValue) {
      const hasChanged = newValue !== "";
      this.apiTokenModified = hasChanged;
      this.validateChatgptToken(newValue);
      // Any change to the token invalidates prior test status
      if (hasChanged) {
        this.chatgptTested = false;
        this.chatgptTestSuccess = false;
        this.chatgptTestError = null;
      }
    },

    chatgptTesting: false,
    async testChatgptConnection() {
      if (!this.canTestChatgpt) return;
      if (!this.chatgptTokenTyped) {
        await this.testSavedChatgptKey();
        return;
      }
      const token = this.config.unbiddenInk.chatgptApiToken;

      this.chatgptTesting = true;
      try {
        // A worker job on the device: the button shows "Testing…" until it
        // is done (the key works) or failed (the device says why)
        await pollJob("/api/test-chatgpt", {
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ token }),
        });
        if (this.validation.errors["unbiddenInk.chatgptApiToken"]) {
          delete this.validation.errors["unbiddenInk.chatgptApiToken"];
        }
        this.apiTokenModified = false;
        this.chatgptTested = true;
        this.chatgptTestSuccess = true;
      } catch (e) {
        this.validation.errors["unbiddenInk.chatgptApiToken"] = e.message;
        this.apiTokenModified = false; // lock button until user edits again
        this.chatgptTested = true;
        this.chatgptTestSuccess = false;
      } finally {
        this.chatgptTesting = false;
      }
    },

    // No token in the body: the device tests the key it holds
    async testSavedChatgptKey() {
      this.chatgptTesting = true;
      this.chatgptTestError = null;
      try {
        await pollJob("/api/test-chatgpt", {
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({}),
        });
        this.chatgptTested = true;
        this.chatgptTestSuccess = true;
      } catch (e) {
        this.chatgptTestError = e.message;
        this.chatgptTested = true;
        this.chatgptTestSuccess = false;
      } finally {
        this.chatgptTesting = false;
      }
    },

    validateChatgptToken(value) {
      if (
        this.config.unbiddenInk.enabled &&
        !this.config.unbiddenInk.chatgptApiTokenSet &&
        (!value || value.trim() === "")
      ) {
        this.validation.errors["unbiddenInk.chatgptApiToken"] =
          "API Token cannot be blank when Unbidden Ink is enabled";
      } else {
        if (this.validation.errors["unbiddenInk.chatgptApiToken"]) {
          delete this.validation.errors["unbiddenInk.chatgptApiToken"];
        }
      }
    },

    // Validate all fields when enabled state changes
    validateAll() {
      this.validateChatgptToken(this.config.unbiddenInk.chatgptApiToken);
    },

    get timeRangeDisplay() {
      const start = this.config.unbiddenInk.startHour;
      const end = this.config.unbiddenInk.endHour;

      if (start === 0 && (end === 0 || end === 24)) {
        return "All Day";
      }
      return `${this.formatHour(start)} - ${this.formatHour(end)}`;
    },

    get timeRangeStyle() {
      const start = this.config.unbiddenInk.startHour;
      const end = this.config.unbiddenInk.endHour;

      if (start === 0 && (end === 0 || end === 24)) {
        return { left: "0%", width: "100%" };
      }

      const startPercent = (start / 24) * 100;
      const endPercent = (end / 24) * 100;

      return {
        left: `${Math.min(startPercent, endPercent)}%`,
        width: `${Math.abs(endPercent - startPercent)}%`,
      };
    },

    // Handle collision-aware start hour changes
    handleStartHourChange(event) {
      const newValue = parseInt(event.target.value);
      const currentEnd = this.config.unbiddenInk.endHour;

      // Prevent start from reaching or exceeding end
      if (newValue >= currentEnd) {
        event.target.value = this.config.unbiddenInk.startHour;
        return;
      }

      this.config.unbiddenInk.startHour = newValue;
    },

    // Handle collision-aware end hour changes
    handleEndHourChange(event) {
      const newValue = parseInt(event.target.value);
      const currentStart = this.config.unbiddenInk.startHour;

      // Prevent end from reaching or going below start
      if (newValue <= currentStart) {
        event.target.value = this.config.unbiddenInk.endHour;
        return;
      }

      this.config.unbiddenInk.endHour = newValue;
    },

    formatHour(hour) {
      if (hour === 0) return "00:00";
      if (hour === 24) return "24:00";
      return hour.toString().padStart(2, "0") + ":00";
    },

    formatHour12(hour) {
      if (hour === 0 || hour === 24) return "12 am";
      if (hour === 12) return "12 pm";
      if (hour < 12) return `${hour} am`;
      return `${hour - 12} pm`;
    },

    get frequencyOptions() {
      return [15, 30, 60, 120, 240, 360, 480]; // minutes
    },

    get frequencyLabels() {
      return this.frequencyOptions.map((minutes) => {
        if (minutes < 60) {
          return `${minutes}min`;
        } else {
          const hours = minutes / 60;
          return `${hours}hr`;
        }
      });
    },

    // The slider's position: the stored frequency's place in the options
    // (-1 when the device holds a value the slider has no stop for)
    get frequencySliderValue() {
      return this.frequencyOptions.indexOf(
        this.config.unbiddenInk.frequencyMinutes,
      );
    },

    // False when the stored frequency (15-480 min is accepted) has no stop:
    // the page then says so and shows the stored value, not a made-up stop
    get frequencyHasStop() {
      return this.frequencySliderValue !== -1;
    },

    set frequencySliderValue(index) {
      this.config.unbiddenInk.frequencyMinutes = this.frequencyOptions[index];
    },

    get frequencyDisplay() {
      const minutes = this.config.unbiddenInk.frequencyMinutes;
      const hours = Math.floor(minutes / 60);
      const mins = minutes % 60;
      const start = this.config.unbiddenInk.startHour;
      const end = this.config.unbiddenInk.endHour;

      let timeText = "";
      if (start === 0 && (end === 0 || end === 24)) {
        timeText = "all day long";
      } else {
        const startAmPm = this.formatHour12(start);
        const endAmPm = this.formatHour12(end);
        timeText = `from ${startAmPm} to ${endAmPm}`;
      }

      if (hours > 0 && mins > 0) {
        return `Every ${hours}h ${mins}m ${timeText}`;
      } else if (hours > 0) {
        return `Every ${hours}h ${timeText}`;
      } else {
        return `Every ${mins}m ${timeText}`;
      }
    },

    setQuickPrompt(type) {
      const preset = this.config.unbiddenInk.promptPresets[type];
      if (preset) {
        this.config.unbiddenInk.prompt = preset;
      }
    },

    isPromptActive(type) {
      return (
        this.config.unbiddenInk.prompt.trim() ===
        this.config.unbiddenInk.promptPresets[type].trim()
      );
    },

    // True when something the user can change differs from what is stored
    get hasUnsavedChanges() {
      return (
        Object.keys(this.changedSettings).length > 0 ||
        Object.keys(this.typedKeys).length > 0
      );
    },

    // What saving will do. Shown only while there are unsaved changes; once
    // saved, the badge below shows the device's own status and next time.
    get statusMessage() {
      const { enabled, startHour, endHour } = this.config.unbiddenInk;
      if (!enabled) {
        return "";
      }
      const hours = `${this.formatHour(startHour)}-${this.formatHour(endHour)}`;
      if (!this.originalValues.enabled) {
        return `Save to start Unbidden Ink. Scribe Evolution prints the first one within 1-2 minutes if it is inside working hours (${hours}), otherwise when they begin, then follows the rhythm you set.`;
      }
      return "Save to restart the schedule with these settings. Scribe Evolution then shows when the next one is due.";
    },

    // The device's status and next print time, as GET /api/config sent them
    get statusBadge() {
      const { status, nextScheduled, startHour, endHour } =
        this.config.unbiddenInk;

      // The device has no next time yet ("-") while Active: say so, rather
      // than falling through to "Disabled"
      if (status === "Active") {
        return {
          icon: "🟢",
          text:
            nextScheduled === "-"
              ? "Active: next time not set yet"
              : `Active: Next in ${nextScheduled}`,
          class:
            "bg-green-50 dark:bg-green-900/20 border-green-200 dark:border-green-800 text-green-800 dark:text-green-200",
        };
      } else if (status === "Waiting for working hours") {
        return {
          icon: "🟡",
          text: `Waiting for working hours (${this.formatHour(startHour)}-${this.formatHour(endHour)})`,
          class:
            "bg-yellow-50 dark:bg-yellow-900/20 border-yellow-200 dark:border-yellow-800 text-yellow-800 dark:text-yellow-200",
        };
      } else {
        return {
          icon: "⚪",
          text: "Disabled",
          class:
            "bg-gray-50 dark:bg-gray-900/20 border-gray-200 dark:border-gray-800 text-gray-800 dark:text-gray-200",
        };
      }
    },
  };
}
