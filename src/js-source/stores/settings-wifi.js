import {
  loadConfiguration,
  saveConfiguration,
  scanWiFiNetworks,
  printFallbackAPDetails,
} from "../api/settings.js";
import {
  createWiFiState,
  performWiFiScan,
  getEffectiveSSID,
  validateWiFiConfig,
} from "../device-config-utils/wifi-utils.js";

export function createSettingsWifiStore() {
  return {
    loaded: false, // true after the first load, success or failure
    error: null, // the load failed: replaces the page
    actionError: null, // a save failed: shown beside the Save button
    printError: null, // printing the fallback AP details failed
    saving: false,
    initialized: false, // Failsafe guard to prevent multiple inits
    apPrintStatus: "normal", // 'normal', 'scribing'
    showRestartOverlay: false, // Show fullscreen restart overlay

    // Computed property to check if save should be enabled
    get canSave() {
      // Don't allow save while not loaded, saving, or with errors
      if (!this.loaded || this.saving || this.error) {
        return false;
      }

      const selectedSSID = getEffectiveSSID(this.wifiScan);
      const hasValidSSID = selectedSSID && selectedSSID.trim() !== "";

      // Must have valid SSID
      let formValid = false;
      if (this.wifiScan.mode === "scan") {
        formValid = hasValidSSID && this.wifiScan.selectedNetwork;
      } else if (this.wifiScan.mode === "manual") {
        formValid = hasValidSSID;
      }

      if (!formValid) return false;

      // If password was modified, it must not be blank
      if (
        !this.openNetwork &&
        this.passwordsModified.wifiPassword &&
        (!this.config.device.wifi.password ||
          this.config.device.wifi.password.trim() === "")
      ) {
        return false;
      }

      // Must have changes to save
      return this.hasChanges();
    },

    // Configuration data: null until loaded
    config: null,

    // Join an open network: sends openNetwork and never a password
    openNetwork: false,

    // Password modification tracking for secure handling
    passwordsModified: {
      wifiPassword: false,
    },
    originalMaskedValues: {
      wifiPassword: "",
    },

    // WiFi network scanning state using shared utilities
    wifiScan: createWiFiState(),

    // Validation state
    validation: {
      errors: {},
    },

    // Computed properties for complex UI states
    get apPrintButtonText() {
      return this.apPrintStatus === "scribing"
        ? "Scribing"
        : "Scribe WiFi Fallback AP";
    },

    get saveButtonText() {
      return this.saving ? "Saving..." : "Save";
    },

    // Load data from server
    async loadConfiguration() {
      // Duplicate initialization guard (failsafe)
      if (this.initialized) {
        return;
      }
      this.initialized = true;

      try {
        // Load configuration from API
        const serverConfig = await loadConfiguration();

        // Direct assignment to config object
        this.config = serverConfig;

        // Initialize WiFi scanning state
        this.initializeWiFiState();

        // Initialize password tracking
        this.initializePasswordTracking();
      } catch (error) {
        console.error("WiFi: Failed to load configuration:", error);
        this.error = error.message;
      } finally {
        this.loaded = true;
      }
    },

    // Initialize password tracking
    initializePasswordTracking() {
      // Store original masked values for comparison
      this.originalMaskedValues.wifiPassword = "";
    },

    // Clear password field on focus (standard UX pattern)
    clearWifiPasswordFieldOnFocus() {
      if (this.config.device.wifi.password) {
        this.config.device.wifi.password = "";
        this.passwordsModified.wifiPassword = true;
      }
    },

    // Track password modifications (called from templates)
    trackWifiPasswordChange(newValue) {
      const hasChanged = newValue !== this.originalMaskedValues.wifiPassword;
      this.passwordsModified.wifiPassword = hasChanged;
    },

    // Initialize WiFi state - simplified
    initializeWiFiState() {
      const currentSSID = this.config.device.wifi.ssid;
      // Replace existing state with fresh state initialized with current SSID
      this.wifiScan = createWiFiState(currentSSID);
    },

    // WiFi scanning using shared utility
    async scanWiFiNetworks() {
      await performWiFiScan(this.wifiScan, scanWiFiNetworks);
    },

    // Update SSID based on current mode and selection using shared utility
    updateSSID() {
      // Only update if config is loaded
      if (!this.config?.device?.wifi) return;

      const selectedSSID = getEffectiveSSID(this.wifiScan);
      this.config.device.wifi.ssid = selectedSSID;

      // Clear validation errors when SSID changes
      if (this.validation.errors["wifi.ssid"] && selectedSSID) {
        delete this.validation.errors["wifi.ssid"];
      }
    },

    // Validate password field specifically (called from UI)
    validatePassword(value) {
      // Only validate if password was modified (to avoid showing error on pre-filled masked passwords)
      if (
        this.passwordsModified.wifiPassword &&
        (!value || value.trim() === "")
      ) {
        this.validation.errors["wifi.password"] = "Password cannot be blank";
      } else {
        // Clear the error if it was previously set
        if (this.validation.errors["wifi.password"]) {
          delete this.validation.errors["wifi.password"];
        }
      }
    },

    // Validate current configuration using shared utility
    validateConfiguration() {
      const wifiValidation = validateWiFiConfig(
        this.wifiScan,
        this.openNetwork ? null : this.passwordsModified,
        this.config.device.wifi.password,
      );

      this.validation.errors = { ...wifiValidation.errors };

      if (this.openNetwork) {
        return Object.keys(this.validation.errors).length === 0;
      }

      // The device never reuses the stored password for a different network
      if (
        getEffectiveSSID(this.wifiScan) !== this.wifiScan.currentSSID &&
        this.config.device.wifi.passwordSet &&
        !this.passwordsModified.wifiPassword &&
        !this.validation.errors["wifi.password"]
      ) {
        this.validation.errors["wifi.password"] =
          "Enter the password for the new network";
      }

      return Object.keys(this.validation.errors).length === 0;
    },

    // Check if configuration has meaningful changes using shared utility
    hasChanges() {
      const selectedSSID = getEffectiveSSID(this.wifiScan);
      const currentSSID = this.wifiScan.currentSSID;

      // SSID changed
      if (selectedSSID !== currentSSID) {
        return true;
      }

      if (this.openNetwork) {
        return true;
      }

      // Password modified
      if (this.passwordsModified.wifiPassword) {
        return true;
      }

      return false;
    },

    // Save WiFi configuration via API
    async saveConfiguration() {
      // Ensure SSID is up to date
      this.updateSSID();

      this.actionError = null;

      // Validate before saving
      if (!this.validateConfiguration()) {
        this.actionError = "Please fix the errors before saving";
        return;
      }

      this.saving = true;
      try {
        // Create partial WiFi config for server submission - flat structure
        const partialConfig = {
          wifi: {
            ssid: this.config.device.wifi.ssid,
          },
        };

        if (this.openNetwork) {
          // Open network: never send a password with openNetwork
          partialConfig.wifi.openNetwork = true;
        } else if (this.passwordsModified.wifiPassword) {
          // Only include password if it was modified by user (not masked)
          partialConfig.wifi.password = this.config.device.wifi.password;
        }

        const response = await saveConfiguration(partialConfig);

        // Check if response indicates restart is required
        if (response && response.restart) {
          this.showRestartOverlay = true;
          // Don't redirect - let the overlay show
          return;
        }

        // Normal save (no restart) - redirect to settings with success parameter
        window.location.href = "/settings/?saved=wifi";
      } catch (error) {
        console.error("WiFi: Failed to save configuration:", error);
        this.actionError = error.message;
        this.saving = false; // Only reset on error
      }
    },

    // Cancel configuration changes
    cancelConfiguration() {
      // Navigate back to settings
      window.location.href = "/settings/";
    },

    // Print AP details to thermal printer
    async printAPDetails() {
      this.printError = null;
      try {
        // Set scribing state
        this.apPrintStatus = "scribing";

        // The device prints the AP name and password itself (the password
        // is never returned by the API)
        await printFallbackAPDetails();

        // Show "Scribing" for 2 seconds then revert to normal
        setTimeout(() => {
          this.apPrintStatus = "normal";
        }, 2000);
      } catch (error) {
        console.error("WiFi: Failed to print AP details:", error);
        this.apPrintStatus = "normal";
        this.printError = error.message;
      }
    },
  };
}
