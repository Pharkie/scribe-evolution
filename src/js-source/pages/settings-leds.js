import { createSettingsLedsStore } from "../stores/settings-leds.js";

// Register the store with Alpine.js on initialization
document.addEventListener("alpine:init", () => {
  // Create and register LEDs settings store
  const ledsStore = createSettingsLedsStore();
  Alpine.store("settingsLeds", ledsStore);

  // No manual init() - let HTML handle initialization timing with x-init
});
