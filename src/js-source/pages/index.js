import { createIndexStore } from "../stores/index.js";

// Register the store with Alpine.js on initialization
document.addEventListener("alpine:init", () => {
  // Create and register index store
  const indexStore = createIndexStore();
  Alpine.store("index", indexStore);
});
