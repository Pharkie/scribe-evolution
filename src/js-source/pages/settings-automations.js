// SPDX-License-Identifier: CC-BY-NC-SA-4.0
const shellWord = (value) => "'" + value.replaceAll("'", "'\\''") + "'";

document.addEventListener("alpine:init", () => {
  const origin = window.location.origin;
  const printUrl = new URL("/api/print-local", origin).href;
  Alpine.store("automations", {
    printUrl,
    codexSetup: [
      "npm ci --prefix mcp",
      "node mcp/setup.js connect " + shellWord(origin),
    ].join("\n"),
    curl: [
      "curl --fail-with-body --request POST " + shellWord(printUrl),
      "  --header 'X-Scribe-Request: 1'",
      "  --header 'Content-Type: application/json'",
      "  --data '{\"message\":\"Shopping list\\nMilk and bread\"}'",
    ].join(" \\\n"),
  });
});
