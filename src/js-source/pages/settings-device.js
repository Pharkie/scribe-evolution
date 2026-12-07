import { createSettingsDeviceStore } from "../stores/settings-device.js";

// Register the store with Alpine.js on initialization
document.addEventListener("alpine:init", () => {
  // Create and register device settings store
  const deviceStore = createSettingsDeviceStore();
  Alpine.store("settingsDevice", deviceStore);

  // No manual init() - let HTML handle initialization timing with x-init
});
