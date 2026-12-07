import { createSettingsOverviewStore } from "../stores/settings-overview.js";

// Register Alpine store when Alpine initializes
document.addEventListener("alpine:init", () => {
  const overviewStore = createSettingsOverviewStore();
  Alpine.store("settingsOverview", overviewStore);
});
