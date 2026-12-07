import { createDiagnosticsOverviewStore } from "../stores/diagnostics-overview.js";

document.addEventListener("alpine:init", () => {
  Alpine.store("diagnosticsOverview", createDiagnosticsOverviewStore());
});
