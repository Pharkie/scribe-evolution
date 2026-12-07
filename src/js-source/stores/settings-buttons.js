import { loadConfiguration, saveConfiguration } from "../api/settings.js";

export function createSettingsButtonsStore() {
  return {
    loaded: false, // Simple loading flag (starts false)
    error: null,
    saving: false,
    initialized: false,
    config: {}, // Empty object (populated on load)
    originalConfig: {},
    validationErrors: {},

    get canSave() {
      return (
        !this.saving &&
        this.loaded &&
        !this.error &&
        this.hasChanges &&
        !this.hasValidationErrors
      );
    },

    get hasChanges() {
      return (
        JSON.stringify(this.config.buttons) !==
        JSON.stringify(this.originalConfig.buttons)
      );
    },

    get hasValidationErrors() {
      return (
        this.validationErrors && Object.keys(this.validationErrors).length > 0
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

        // The firmware sends every button field: taken as sent, no fallbacks
        this.config.buttons = JSON.parse(JSON.stringify(data.buttons));

        this.originalConfig = {
          buttons: JSON.parse(JSON.stringify(this.config.buttons)),
        };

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
        // What each button does; never its GPIO, which is fixed on the board
        const actionFields = ({
          shortAction,
          longAction,
          shortMqttTopic,
          longMqttTopic,
          shortLedEffect,
          longLedEffect,
        }) => ({
          shortAction,
          longAction,
          shortMqttTopic,
          longMqttTopic,
          shortLedEffect,
          longLedEffect,
        });
        const partialConfig = {
          buttons: {
            button1: actionFields(this.config.buttons.button1),
            button2: actionFields(this.config.buttons.button2),
            button3: actionFields(this.config.buttons.button3),
            button4: actionFields(this.config.buttons.button4),
          },
        };

        await saveConfiguration(partialConfig);

        // Success - update original config for buttons section only
        this.originalConfig.buttons = JSON.parse(
          JSON.stringify(this.config.buttons),
        );

        // Redirect immediately to settings overview with success parameter
        window.location.href = "/settings/?saved=buttons";
      } catch (error) {
        console.error("Error saving configuration:", error);
        this.error = error.message || "Failed to save configuration";
        this.showErrorMessage(this.error);
        this.saving = false;
      }
    },

    cancelConfiguration() {
      window.location.href = "/settings/";
    },

    isValidMqttTopic(topic) {
      if (!topic) return true; // Empty is valid (means local printing)
      if (topic.length > 65535) return false; // Too long
      if (topic.includes("#") || topic.includes("+")) return false; // No wildcards in publish topics
      if (topic.startsWith("$SYS")) return false; // Reserved prefix
      if (topic.includes("\0")) return false; // No null bytes
      if (topic.trim() !== topic) return false; // No leading/trailing whitespace
      return true;
    },

    validateMqttTopic(topic, buttonNum, pressType) {
      const isValid = this.isValidMqttTopic(topic);
      const errorKey = `mqtt-${buttonNum}-${pressType}`;

      if (!isValid && topic) {
        this.validationErrors = this.validationErrors || {};
        this.validationErrors[errorKey] = "Invalid MQTT topic format";
        return false;
      } else {
        if (this.validationErrors) {
          delete this.validationErrors[errorKey];
        }
        return true;
      }
    },

    showErrorMessage(message) {
      this.error = message;
    },
  };
}
