import { createSettingsButtonsStore } from "../stores/settings-buttons.js";

// Register the store with Alpine.js on initialization
document.addEventListener("alpine:init", () => {
  // Create and register buttons settings store
  const buttonsStore = createSettingsButtonsStore();
  Alpine.store("settingsButtons", buttonsStore);

  // No manual init() - let HTML handle initialization timing with x-init
});
