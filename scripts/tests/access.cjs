// SPDX-License-Identifier: CC-BY-NC-SA-4.0
// The access keys card on the Automations page against the virtual board: the
// pages come from data/, every /api call reaches mcp/virtual.js. No printer.
// Run after npm run build. SCRIBE_SHOTS=DIR saves screenshots.
const { chromium } = require("playwright");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const assert = require("node:assert/strict");
const { gunzipSync } = require("node:zlib");

const types = { html: "text/html", css: "text/css", js: "application/javascript", svg: "image/svg+xml", woff2: "font/woff2" };
const shots = process.env.SCRIBE_SHOTS;

async function main() {
  const { startVirtualPrinter } = await import("../../mcp/virtual.js");
  // A throwaway profile, so the run leaves the Mac's keychain alone
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), "scribe-access-"));
  const browser = await chromium.launchPersistentContext(profile, {
    args: ["--use-mock-keychain", "--password-store=basic"],
  });
  const board = await startVirtualPrinter();
  const script = (route, payload, key) => fetch(board.url + "/api/" + route, {
    method: payload ? "POST" : "GET", body: payload && JSON.stringify(payload),
    headers: { "X-Scribe-Request": "1", "Content-Type": "application/json", ...(key ? { "X-Scribe-Key": key } : {}) },
  });
  try {
    for (const [device, viewport] of [["desktop", { width: 1280, height: 900 }], ["phone", { width: 375, height: 812 }]]) {
      const page = await browser.newPage();
      await page.setViewportSize(viewport);
      const errors = [];
      page.on("pageerror", (error) => errors.push(error.message));
      await page.route("**/*", async (route) => {
        const request = route.request();
        const { pathname } = new URL(request.url());
        if (pathname.startsWith("/api/")) {
          const headers = request.headers();
          const answer = await fetch(board.url + pathname, {
            method: request.method(), body: request.postData() ?? undefined,
            headers: Object.fromEntries(Object.entries(headers).filter(([name]) => name.startsWith("x-scribe") || name === "content-type")),
          });
          return route.fulfill({ status: answer.status, contentType: "application/json", body: await answer.text() });
        }
        const file = "data" + pathname;
        const body = fs.existsSync(file + ".gz") ? gunzipSync(fs.readFileSync(file + ".gz")) : fs.readFileSync(file);
        return route.fulfill({ contentType: types[pathname.split(".").pop()] || "application/octet-stream", body });
      });
      const card = page.getByRole("region", { name: "Access keys" });
      const shot = async (name) => {
        if (shots) await card.screenshot({ path: path.join(shots, `${device}-${name}.png`) });
      };
      let damaged = true; // A record the board can't read, shown once
      await page.route("**/api/access", async (route) => {
        if (!damaged) return route.fallback();
        damaged = false;
        const body = await (await fetch(board.url + "/api/access", {
          headers: { "X-Scribe-Request": "1", "X-Scribe-Client": "page" } })).json();
        body.clients.push({ name: "Damaged key 3", damaged: true, grants: [], usedMsAgo: null });
        return route.fulfill({ json: body });
      });
      await script("print-local", { message: "Before keys" }); // An app not moved over yet
      await page.goto("http://scribe.test/settings/automations.html");
      await card.getByText("Still calling without a key").waitFor();
      await card.getByText("can’t read its record of this key").waitFor();
      assert.equal(await card.getByRole("button", { name: "Change Damaged key 3" }).count(), 0);
      assert.equal(await card.getByRole("button", { name: "Revoke Damaged key 3" }).count(), 1);
      await shot("0-damaged");
      await page.reload();
      await card.getByText("Still calling without a key").waitFor();
      await shot("1-empty");

      await card.getByRole("button", { name: "New key" }).click();
      await card.getByLabel("New key for").fill("Shortcuts");
      await card.getByRole("button", { name: "Create key" }).click();
      const key = await card.getByLabel("Key for Shortcuts").inputValue();
      assert.match(key, /^scr_[0-9a-f]{32}$/);
      assert.equal((await script("print-local", { message: "Milk" }, key)).status, 200);
      assert.equal((await script("memos", undefined, key)).status, 403);
      await shot("2-created");
      await card.getByRole("button", { name: "I’ve copied it" }).click();
      assert.equal(await page.getByText(key).count(), 0);

      // The same name again: the board's own message, and the form is kept
      await card.getByRole("button", { name: "New key" }).click();
      await card.getByLabel("New key for").fill("shortcuts");
      await card.getByRole("button", { name: "Create key" }).click();
      await card.getByRole("alert").getByText("already exists").waitFor();
      assert.equal(await card.getByLabel("New key for").inputValue(), "shortcuts");

      await card.getByRole("button", { name: "Change Shortcuts" }).click();
      const mine = card.getByRole("group", { name: "Shortcuts may" });
      await mine.getByLabel("Read and edit memos").check();
      await mine.getByLabel("Print on this printer").uncheck();
      await shot("3-change");
      await card.getByRole("button", { name: "Save" }).click();
      await mine.waitFor({ state: "detached" });
      assert.equal((await script("memos", undefined, key)).status, 200);
      assert.equal((await script("print-local", { message: "Milk" }, key)).status, 403);

      // Required: a script without a key is refused, the page still gets in
      const required = card.getByLabel("Refuse apps and scripts without a key");
      await required.click();
      await card.getByText("Recent requests without a key").waitFor();
      assert.equal(await required.isChecked(), true);
      assert.equal((await script("capabilities")).status, 401);
      assert.match(await page.locator("#curl-command").inputValue(), /X-Scribe-Key: YOUR_KEY/);
      await shot("4-required");
      await page.reload();
      await card.getByText("Shortcuts", { exact: true }).waitFor();

      await card.getByRole("button", { name: "Revoke Shortcuts" }).click();
      await shot("5-revoke");
      await card.getByRole("button", { name: "Revoke key" }).click();
      await card.getByRole("button", { name: "Revoke Shortcuts" }).waitFor({ state: "detached" });
      assert.equal((await script("memos", undefined, key)).status, 401);

      await required.click();
      await card.getByText("Still calling without a key").waitFor();
      assert.equal((await script("capabilities")).status, 200);
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      // Every grant the board offers has words on the page
      assert.equal(await card.locator("label span:empty").count(), 0);
      assert.deepEqual(errors, []);
      await page.close();
    }
    console.log("PASS create, use, change, require, revoke and recover at two widths");
  } finally {
    await browser.close();
    await board.close();
    fs.rmSync(profile, { recursive: true, force: true });
  }
}
main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
