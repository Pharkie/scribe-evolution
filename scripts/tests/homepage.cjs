// SPDX-License-Identifier: CC-BY-NC-SA-4.0
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");
const zlib = require("node:zlib");
const { chromium } = require("playwright");

const fixture = {
  device: {
    wifi: {
      ssid: "Sample", password: "", fallbackApSsid: "Sample Setup",
      status: { apStaMode: false, dns: "192.0.2.1", gateway: "192.0.2.1", ipAddress: "192.0.2.2",
        macAddress: "02:00:00:00:00:01", signalStrength: -44 },
    },
    printerName: "Test",
    maxCharacters: 280,
  },
  mqtt: { enabled: true },
  pinsFixed: true,
};
const types = {
  ".html": "text/html",
  ".js": "text/javascript",
  ".css": "text/css",
  ".svg": "image/svg+xml",
  ".woff2": "font/woff2",
};

async function main() {
  const browser = await chromium.launch();
  try {
    let state = {
      paper: "out", paperCheck: true, leftOff: false, checking: false,
      printBlockedReason: null, waiting: 2, paused: true,
    };
    let checkPosts = 0;
    let printPosts = 0;
    let noRemote = true;
    let remoteState = { paper: "out" };
    let queueReads = 0;
    const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
    const pageErrors = [];
    page.on("pageerror", (e) => pageErrors.push(e.message));
    await page.route("**/*", async (route) => {
      const request = route.request();
      const url = new URL(request.url());
      if (url.hostname !== "scribe.test") return route.fulfill({ status: 200, body: "" });
      const p = url.pathname;
      if (p.startsWith("/api/")) assert.equal(request.headers()["x-scribe-request"], "1");
      if (p === "/api/config") return route.fulfill({ json: fixture });
      if (p === "/api/printers") {
        const discoveredPrinters = noRemote ? [] : [{ printerId: "r", name: "Remote", ...remoteState }];
        return route.fulfill({ json: { discoveredPrinters, count: discoveredPrinters.length, ourPrinterId: "board" } });
      }
      if (p === "/api/print-local") printPosts++;
      if (p === "/api/printer/check") {
        checkPosts++;
        return route.fulfill({ status: 405 });
      }
      if (p === "/api/printer") return route.fulfill({ json: state });
      if (p === "/api/printer/queue") {
        assert.ok(state.waiting > 0);
        queueReads++;
        return route.fulfill({
          json: { jobs: [{ source: "Web", text: "First slip" }, { source: "MQTT", text: "<b>Second slip</b>" }] },
        });
      }
      if (p.startsWith("/api/")) return route.fulfill({ status: 404 });
      const name = p.endsWith("/") ? p + "index.html" : p;
      const file = path.join(process.cwd(), "data", name);
      const contentType = types[path.extname(name)];
      try {
        return await route.fulfill({ body: await fs.readFile(file), contentType });
      } catch (e) {
        if (e.code !== "ENOENT") throw e;
      }
      try {
        return await route.fulfill({ body: zlib.gunzipSync(await fs.readFile(file + ".gz")), contentType });
      } catch (e) {
        if (e.code === "ENOENT") return route.fulfill({ status: 404 });
        throw e;
      }
    });
    page.setDefaultTimeout(8000);
    await page.goto("http://scribe.test/");
    const warning = page.getByRole("button", { name: "Paper out or lid open", exact: true });
    const waiting = page.getByRole("button", { name: "2 waiting", exact: true });
    const dialog = page.locator("dialog[open]");
    const composer = page.locator("#message-textarea");
    const shot = async (name) => {
      if (!process.env.SCRIBE_SHOTS) return;
      await fs.mkdir(process.env.SCRIBE_SHOTS, { recursive: true });
      await page.screenshot({
        path: path.join(process.env.SCRIBE_SHOTS, name + ".png"),
        animations: "disabled",
      });
    };
    await waiting.waitFor();
    await warning.waitFor();
    await page.waitForTimeout(400);
    const original = await composer.boundingBox();
    assert.equal(queueReads, 0);
    assert.equal(await page.getByRole("button", { name: "Check paper", exact: true }).count(), 0);
    await shot("closed");
    await warning.click();
    await dialog.waitFor();
    assert.deepEqual(await composer.boundingBox(), original);
    assert.equal(queueReads, 0);
    assert.match(await dialog.innerText(), /Check the paper roll/);
    await shot("warning");
    await page.keyboard.press("Escape");
    await dialog.waitFor({ state: "detached" });
    await waiting.click();
    await dialog.getByText("<b>Second slip</b>", { exact: true }).waitFor();
    assert.equal(await dialog.locator("b").count(), 0);
    assert.equal(queueReads, 1);
    assert.deepEqual(await composer.boundingBox(), original);
    await shot("open");
    await dialog.getByRole("button", { name: "Close", exact: true }).click();
    await dialog.waitFor({ state: "detached" });
    assert.deepEqual(await composer.boundingBox(), original);
    state = { ...state, paper: "in", waiting: 0, paused: false };
    await page.evaluate(() => window.Alpine.store("index").refreshPrinterState());
    await waiting.waitFor({ state: "hidden" });
    await warning.waitFor({ state: "hidden" });
    assert.equal(await page.getByText("Paper detected", { exact: true }).count(), 0);
    assert.equal(checkPosts, 0);

    noRemote = false;
    await page.setViewportSize({ width: 1100, height: 720 });
    await page.reload();
    const remote = page.getByRole("radio", { name: "Remote", exact: true });
    await remote.waitFor();
    assert.equal(await remote.getByText("Paper out or lid open", { exact: true }).count(), 0);
    await warning.waitFor();
    await page.waitForTimeout(400);
    await shot("remote");
    await warning.click();
    await dialog.waitFor();
    assert.match(await dialog.innerText(), /Ask its owner/);
    assert.equal(queueReads, 1);
    await page.keyboard.press("Escape");
    await dialog.waitFor({ state: "detached" });
    await page.emulateMedia({ colorScheme: "dark" });
    await page.setViewportSize({ width: 360, height: 760 });
    state = { ...state, waiting: 2, paper: "out" };
    noRemote = true;
    await page.reload();
    await waiting.waitFor();
    await page.waitForTimeout(400);
    await shot("dark");
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
    await waiting.click();
    await dialog.waitFor();
    state = { ...state, waiting: 0, paper: "in" };
    await page.evaluate(() => window.Alpine.store("index").refreshPrinterState());
    await dialog.waitFor({ state: "detached" });
    await waiting.waitFor({ state: "hidden" });
    for (const [printerFault, title] of [
      ["temperatureOrVoltage", "Printer temperature or voltage warning"],
      ["unrecoverable", "Printer fault"],
      ["cutter", "Printer cutter fault"],
      ["statusUnavailable", "Printer status unavailable"]
    ]) {
      state = { ...state, paper: "error", paused: true, waiting: 2, printerFault };
      await page.evaluate(() => window.Alpine.store("index").refreshPrinterState());
      const fault = page.getByRole("button", { name: title, exact: true });
      await fault.click();
      await dialog.getByText("Waiting prints are paused.", { exact: false }).waitFor();
      assert.match(await dialog.innerText(), /recheck automatically/);
      await page.keyboard.press("Escape");
      await dialog.waitFor({ state: "detached" });
    }
    const lastFault = page.getByRole("button", { name: "Printer status unavailable", exact: true });
    state = { ...state, paper: "in", waiting: 0, paused: false, printerFault: null };
    await page.evaluate(() => window.Alpine.store("index").refreshPrinterState());
    await lastFault.waitFor({ state: "hidden" });
    await waiting.waitFor({ state: "hidden" });
    noRemote = false;
    remoteState = { paper: "error", printerFault: "cutter" };
    await page.evaluate(() => window.Alpine.store("index").pollPrinters());
    await page.getByRole("button", { name: "Printer cutter fault", exact: true }).click();
    assert.match(await dialog.innerText(), /Ask its owner/);
    await page.keyboard.press("Escape");
    await dialog.waitFor({ state: "detached" });
    assert.equal(checkPosts, 0);
    assert.equal(printPosts, 0);
    assert.deepEqual(pageErrors, []);
    console.log("PASS warning and waiting overlays, quiet ready state, stable layout, and on-demand queue");
  } finally {
    await browser.close();
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
