import { createSettingsMemosStore } from "../stores/settings-memos.js";

// Register the store with Alpine.js on initialization
document.addEventListener("alpine:init", () => {
  // Create and register memos settings store
  const memosStore = createSettingsMemosStore();
  Alpine.store("settingsMemos", memosStore);

  // No manual init() - let HTML handle initialization timing with x-init
});
