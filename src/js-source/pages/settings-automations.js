// SPDX-License-Identifier: CC-BY-NC-SA-4.0
import { createAccessStore } from "../stores/settings-access.js";

const shellWord = (value) => "'" + value.replaceAll("'", "'\\''") + "'";

document.addEventListener("alpine:init", () => {
  const origin = window.location.origin;
  const printUrl = new URL("/api/print-local", origin).href;
  Alpine.store("access", createAccessStore());
  Alpine.store("automations", {
    printUrl,
    client: "",
    clients: {
      "claude-code": {
        name: "Claude Code",
        register: `claude mcp add --env "SCRIBE_PROFILE=$profile" --transport stdio --scope user scribe-evolution -- "$(node -p 'process.execPath')" "$PWD/mcp/server.js"`,
        next: "Start a new Claude Code session and use /mcp to check the connection.",
      },
      "claude-desktop": {
        name: "Claude Desktop",
        next: "In Settings → Developer → Edit Config, add the generated scribe-evolution entry under mcpServers. Keep your other entries. If the file is empty, paste the whole JSON output. Save, quit Claude Desktop fully and reopen it.",
      },
      codex: {
        name: "Codex",
        next: "Start a new Codex session. Use codex mcp get scribe-evolution in Terminal to check the registration.",
      },
      gemini: {
        name: "Gemini CLI",
        register: `gemini mcp add -e "SCRIBE_PROFILE=$profile" --transport stdio --scope user scribe-evolution "$(node -p 'process.execPath')" "$PWD/mcp/server.js"`,
        next: "Open a new Gemini CLI session and use /mcp to check the connection.",
      },
      other: {
        name: "Other MCP client",
        next: "Create a local stdio server using the command, args and env printed in the JSON. Keep any existing servers. Restart your client.",
      },
    },
    get profile() {
      return `"$HOME/.config/scribe-evolution/${this.client}/profile.json"`;
    },
    get setup() {
      const connect = "node mcp/setup.js connect " + shellWord(origin);
      const install = "npm ci --prefix mcp";
      if (this.client === "codex") return [install, 'SCRIBE_PROFILE="" ' + connect].join(" &&\n");
      const json = `node -e 'console.log(JSON.stringify({mcpServers:{"scribe-evolution":{command:process.execPath,args:[require("node:path").resolve("mcp/server.js")],env:{SCRIBE_PROFILE:process.argv[1]}}}},null,2))' "$profile"`;
      return [
        install,
        "profile=" + this.profile,
        'SCRIBE_PROFILE="$profile" ' + connect,
        this.clients[this.client].register || json,
      ].join(" &&\n");
    },
    get allowLocal() {
      const prefix = this.client === "codex" ? 'SCRIBE_PROFILE="" ' : "SCRIBE_PROFILE=" + this.profile + " ";
      return prefix + "node mcp/setup.js allow local";
    },
    get curl() {
      return [
        "curl --fail-with-body --request POST " + shellWord(printUrl),
        "  --header 'X-Scribe-Request: 1'",
        ...(Alpine.store("access").state?.keysRequired
          ? ["  --header 'X-Scribe-Key: YOUR_KEY'"]
          : []),
        "  --header 'Content-Type: application/json'",
        "  --data '{\"message\":\"Shopping list\\nMilk and bread\"}'",
      ].join(" \\\n");
    },
  });
});
