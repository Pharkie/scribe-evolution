import { createSettingsUnbiddenInkStore } from "../stores/settings-unbidden-ink.js";

// Register the store with Alpine.js on initialization
document.addEventListener("alpine:init", () => {
  // Create and register Unbidden Ink settings store
  const unbiddenInkStore = createSettingsUnbiddenInkStore();
  Alpine.store("settingsUnbiddenInk", unbiddenInkStore);

  // No manual init() - let HTML handle initialization timing with x-init
});
