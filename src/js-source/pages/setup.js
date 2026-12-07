import { createSetupStore } from "../stores/setup.js";

// Register the store with Alpine.js on initialization
document.addEventListener("alpine:init", () => {
  // Create and register setup store
  const setupStore = createSetupStore();
  Alpine.store("setup", setupStore);

  // No Alpine.data wrapper - use direct store access
});
