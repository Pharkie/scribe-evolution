// SPDX-License-Identifier: CC-BY-NC-SA-4.0
// Run after npm run build. Local fixtures only, with no printer or client registration.
const { chromium } = require("playwright");
const fs = require("node:fs");
const os = require("node:os");
const nodePath = require("node:path");
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const { createHash } = require("node:crypto");
const { gunzipSync } = require("node:zlib");

const fixture = {
  leds: { pin: 14 },
  device: { owner: "Tester", timezone: "Europe/London", settingsRevision: 1 },
  mqtt: { enabled: false, port: 8883, username: "", passwordSet: false, server: "" },
  buttons: { count: 4, ...Object.fromEntries([1,2,3,4].map(n => ["button"+n, {
    gpio:n, shortAction:"none", longAction:"none"
  }])) },
};
async function main() {
  // A throwaway profile and no access to the macOS keychain
  const profile = fs.mkdtempSync(nodePath.join(os.tmpdir(), "scribe-settings-"));
  const browser = await chromium.launchPersistentContext(profile, {
    args: ["--use-mock-keychain", "--password-store=basic"],
  });
  try {
    const page = await browser.newPage();
    const errors = [];
    let configs = 0;
    let finishZones;
    const zones = new Promise(resolve => { finishZones = resolve; });
    page.on("pageerror", e => errors.push(e.message));
    await page.route("**/*", async route => {
      const req = route.request();
      assert.equal(req.method(), "GET");
      const path = new URL(req.url()).pathname;
      if (path === "/api/config") {
        configs++;
        return route.fulfill({ json:fixture });
      }
      if (path === "/api/access") return route.fulfill({ json:{ keysRequired:false, maxClients:8, grants:[], clients:[], withoutKey:[] } });
      if (path === "/resources/timezones.json") await zones;
      const file = "data" + path;
      const bytes = fs.existsSync(file+".gz") ? gunzipSync(fs.readFileSync(file+".gz")) : fs.readFileSync(file);
      if (/\.(js|css)$/.test(path)) {
        const digest = createHash("sha256").update(bytes).digest("hex").slice(0,20);
        assert.equal(path, "/assets/"+digest+path.slice(path.lastIndexOf(".")));
      }
      return route.fulfill({ contentType:({"html":"text/html","css":"text/css","js":"application/javascript","json":"application/json","woff2":"font/woff2"})[path.split(".").pop()] || "application/octet-stream", body:bytes });
    });
    for (const name of ["buttons","mqtt","device"]) {
      const before = configs;
      await page.goto("http://scribe.test/settings/"+name+".html");
      await (name === "mqtt" ? page.getByRole("heading",{name:"MQTT",level:2,exact:true}) : page.locator("form").first()).waitFor({state:"visible", timeout:3000});
      assert.equal(configs, before+1);
      if (name === "device") finishZones();
    }
    await page.goto("http://scribe.test/settings/automations.html");
    const names = ["Claude Code","Claude Desktop","Codex","Gemini CLI","Other MCP client"];
    for (const width of [320,390,1100]) {
      await page.setViewportSize({width,height:844});
      for (const [i,name] of names.entries()) {
        const choice = page.getByRole("button",{name,exact:true});
        await choice.click({timeout:3000});
        assert.equal(await choice.getAttribute("aria-pressed"),"true");
        const setup = await page.locator("#agent-setup").inputValue();
        assert.match(setup,/connect 'http:\/\/scribe.test'/);
        assert(!setup.includes("allow local"));
        assert(setup.includes(["claude mcp add","claude-desktop",'SCRIBE_PROFILE="" ',"gemini mcp add","/other/"][i]));
        execFileSync("bash",["-n"],{input:setup});
        if (i === 1 || i === 4) {
          const nodeLine = setup.split("\n").at(-1);
          const output = execFileSync("bash", ["-c", 'profile="/tmp/Example Path/profile.json"\n'+nodeLine]);
          const server = JSON.parse(output).mcpServers["scribe-evolution"];
          assert.equal(server.env.SCRIBE_PROFILE, "/tmp/Example Path/profile.json");
          assert.deepEqual(server.args, [process.cwd()+"/mcp/server.js"]);
        }
        const grant = await page.getByLabel("Allow local printing command").inputValue();
        assert(grant.includes("allow local"));
        if(i!==2) assert(grant.includes(setup.match(/profile=("[^"]+")/)[1]));
        assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
      }
    }
    assert.deepEqual(errors,[]);
    console.log("PASS content URLs, settings forms, deferred timezone data and five client guides at three widths");
  } finally {
    await browser.close();
    fs.rmSync(profile, { recursive: true, force: true });
  }
}
main().catch(error => { console.error(error); process.exitCode=1; });
