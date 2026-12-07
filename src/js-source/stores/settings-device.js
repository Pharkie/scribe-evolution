import { loadConfiguration, saveConfiguration } from "../api/settings.js";
import {
  createTimezoneState,
  loadTimezones,
  getTimezoneDisplayName,
  getTimezoneOffset,
  filterTimezones,
  createTimezonePickerUI,
} from "../device-config-utils/timezone-utils.js";

export function createSettingsDeviceStore() {
  return {
    // Error helper: set inline reactive error state
    showErrorMessage(message) {
      this.error = message;
    },

    // Core state management
    loaded: false,
    config: {},
    error: null,
    saving: false,
    initialized: false,

    // Original configuration for change detection
    originalConfig: null,

    // Validation state
    validation: {
      errors: {},
    },

    // Timezone picker UI state
    searchQuery: "",

    // Load configuration data from server
    async loadConfiguration() {
      // Prevent duplicate initialization
      if (this.initialized) {
        return;
      }
      this.initialized = true;

      this.loaded = false;
      try {
        // Load configuration from API
        const serverConfig = await loadConfiguration();

        // Store original config for change detection
        this.originalConfig = JSON.parse(JSON.stringify(serverConfig));

        // Store all data in this.config
        this.config = serverConfig;

        // Preload timezone data for proper display formatting
        if (this.config.device?.timezone) {
          await this.loadTimezones();
        }
      } catch (error) {
        console.error(
          "Alpine Device Store: Failed to load configuration:",
          error,
        );
        this.error = error.message;
      } finally {
        this.loaded = true;
      }
    },

    // Validate device owner field specifically (called from UI)
    validateDeviceOwner(value) {
      if (!value || value.trim() === "") {
        this.validation.errors["device.owner"] = "Device owner cannot be blank";
      } else if (!/^[A-Za-z0-9-]{1,32}$/.test(value)) {
        this.validation.errors["device.owner"] =
          "Use 1 to 32 letters, digits or hyphens only";
      } else {
        // Clear the error if it was previously set
        if (this.validation.errors["device.owner"]) {
          delete this.validation.errors["device.owner"];
        }
      }
    },

    // Validate timezone field specifically (called from UI)
    validateTimezone(value) {
      if (!value || value.trim() === "") {
        this.validation.errors["device.timezone"] = "Timezone cannot be blank";
      } else {
        // Clear the error if it was previously set
        if (this.validation.errors["device.timezone"]) {
          delete this.validation.errors["device.timezone"];
        }
      }
    },

    // TIMEZONE PICKER FUNCTIONALITY
    timezonePicker: createTimezoneState(),

    // Computed property for filtered timezones
    get filteredTimezones() {
      return filterTimezones(this.timezonePicker.timezones, this.searchQuery);
    },

    // Load timezone data from API
    async loadTimezones() {
      await loadTimezones(this.timezonePicker);
    },

    // Include shared timezone UI methods
    ...createTimezonePickerUI(),

    // Get display name for a timezone ID (for dropdown)
    getTimezoneDisplayName(timezoneId) {
      return getTimezoneDisplayName(timezoneId, this.timezonePicker.timezones);
    },

    // Get display name for selected timezone (without offset)
    getSelectedTimezoneDisplayName(timezoneId) {
      const timezone = this.getSelectedTimezone(timezoneId);
      return timezone ? timezone.displayName : "";
    },

    // Get offset display for selected timezone
    getSelectedTimezoneOffset(timezoneId) {
      const offset = getTimezoneOffset(
        timezoneId,
        this.timezonePicker.timezones,
      );
      return offset ? `(${offset})` : "";
    },

    // Helper to find selected timezone
    getSelectedTimezone(timezoneId) {
      return timezoneId
        ? this.timezonePicker.timezones.find((tz) => tz.id === timezoneId)
        : null;
    },

    // Check if configuration has meaningful changes
    hasChanges() {
      if (!this.originalConfig) {
        return false; // Can't determine changes without original config
      }

      const original = this.originalConfig;

      // Check device owner changes
      if (this.config.device.owner !== (original.device?.owner || "")) {
        return true;
      }

      // Check device timezone changes
      if (this.config.device.timezone !== (original.device?.timezone || "")) {
        return true;
      }

      return false;
    },

    // Pins are fixed on the board: shown as text, never sent
    get pinRows() {
      const { device, buttons, leds } = this.config;
      return [
        { label: "Printer TX", pin: device.printerTxPin },
        { label: "Printer RX", pin: device.printerRxPin },
        { label: "Printer DTR", pin: device.printerDtrPin },
        { label: "Status LED", pin: device.statusLedPin },
        { label: "LED strip", pin: leds.pin },
        { label: "Button 1", pin: buttons.button1.gpio },
        { label: "Button 2", pin: buttons.button2.gpio },
        { label: "Button 3", pin: buttons.button3.gpio },
        { label: "Button 4", pin: buttons.button4.gpio },
      ];
    },

    // Computed property to check if save should be enabled
    get canSave() {
      // Don't allow save while loading, saving, or with errors
      if (this.loading || this.saving || this.error) {
        return false;
      }

      // Required fields must not be blank
      if (!/^[A-Za-z0-9-]{1,32}$/.test(this.config.device.owner)) {
        return false;
      }

      if (
        !this.config.device.timezone ||
        this.config.device.timezone.trim() === ""
      ) {
        return false;
      }

      // Must have changes to save
      return this.hasChanges();
    },

    // Save device configuration via API
    async saveConfiguration() {
      this.saving = true;
      try {
        // Owner and time zone only: the pins are fixed on the board
        const partialConfig = {
          device: {
            owner: this.config.device.owner,
            timezone: this.config.device.timezone,
          },
        };

        await saveConfiguration(partialConfig);

        // Redirect immediately with success parameter
        window.location.href = "/settings/?saved=device";
      } catch (error) {
        console.error(
          "Alpine Device Store: Failed to save configuration:",
          error,
        );
        this.showErrorMessage(
          "Failed to save device settings: " + error.message,
        );
        this.saving = false; // Only reset on error
      }
    },

    // Cancel configuration changes
    cancelConfiguration() {
      // Navigate back to settings
      window.location.href = "/settings/";
    },
  };
}
