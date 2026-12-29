// SPDX-License-Identifier: CC-BY-NC-SA-4.0
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const os = require("node:os");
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

// Chromium with a throwaway profile and no access to the macOS keychain
async function withBrowser(run) {
  const profile = await fs.mkdtemp(path.join(os.tmpdir(), "scribe-homepage-"));
  const context = await chromium.launchPersistentContext(profile, {
    args: ["--use-mock-keychain", "--password-store=basic"], reducedMotion: "reduce",
  });
  try {
    await run(context);
  } finally {
    await context.close();
    await fs.rm(profile, { recursive: true, force: true });
  }
}

async function builtFile(route, p) {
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
}

async function shoot(page, name) {
  if (!process.env.SCRIBE_SHOTS) return;
  await fs.mkdir(process.env.SCRIBE_SHOTS, { recursive: true });
  await page.screenshot({ path: path.join(process.env.SCRIBE_SHOTS, name + ".png"), animations: "disabled" });
}

async function warningAndQueue(browser) {
    let state = {
      paper: "out", paperCheck: true, leftOff: false, checking: false,
      printBlockedReason: null, waiting: 2, paused: true,
    };
    let checkPosts = 0;
    let printPosts = 0;
    let noRemote = true;
    let remoteState = { paper: "out" };
    let queueReads = 0;
    const page = await browser.newPage();
    await page.setViewportSize({ width: 390, height: 844 });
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
      return builtFile(route, p);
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
    await page.close();
}

// Sent slips, as GET /api/sent-slips lists them, newest first
const slip = (id, state, what, to, extra = {}) => ({
  id: String(id), to, what, button: null, sentAt: "19:05", endedAt: null, state,
  waited: false, notSent: false, seen: false, ...extra,
});
const everyState = [
  slip(10, "pending", "Are you coming down?", "Study", { sentAt: "19:14" }),
  slip(9, "unconfirmed", "Joke", "Study", { button: 2, waited: true }),
  slip(8, "accepted", "Memo 1", "Kitchen", { sentAt: "19:02" }),
  slip(7, "held", "Bins go out tonight", "Kitchen", { sentAt: "19:00", waited: true }),
  slip(6, "sent", "Tea’s ready in ten minutes", "Kitchen",
    { sentAt: "18:42", endedAt: "18:55", waited: true }),
  slip(5, "failed", "Quote", "Study", { button: 1, sentAt: "18:40" }),
  slip(4, "full", "Riddle", "Kitchen", { sentAt: "18:31" }),
  slip(3, "offline", "News", "Study", { button: 4, sentAt: "18:20", notSent: true }),
  slip(2, "conflict", "Quiz", "Kitchen", { sentAt: "18:11" }),
  slip(1, "sent", "Poke", "Study", { sentAt: "18:02", endedAt: "18:02" }),
];

async function sentSlips(browser) {
  let receipts = false;
  let slips = [];
  let revision = 1;
  let waiting = 0;
  let outcome;
  const seenPosts = [];
  const prints = [];
  const asked = [];
  const errors = [];
  const page = await browser.newPage();
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  await page.route("**/*", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.hostname !== "scribe.test") return route.fulfill({ status: 200, body: "" });
    const p = url.pathname;
    if (p.startsWith("/api/")) asked.push(p);
    if (p === "/api/config") {
      return route.fulfill({ json: { ...fixture, mqtt: { enabled: true, ...(receipts && { receipts: true }) } } });
    }
    if (p === "/api/printers") {
      const discoveredPrinters = ["Kitchen", "Study"].map((name) => ({ printerId: name, name, paper: "in" }));
      return route.fulfill({ json: { discoveredPrinters, count: 2, ourPrinterId: "board" } });
    }
    if (p === "/api/printer") {
      return route.fulfill({ json: { paper: "in", paperCheck: true, leftOff: false, waiting, paused: false } });
    }
    if (p === "/api/sent-slips") return route.fulfill({ json: { receipts: true, revision, slips } });
    if (p === "/api/sent-slips/seen") {
      seenPosts.push(request.postDataJSON());
      slips = slips.map((s) => ({ ...s, seen: true }));
      return route.fulfill({ status: 200, body: "" });
    }
    if (p === "/api/content/user-message") return route.fulfill({ status: 202, json: { job: 1 } });
    if (p === "/api/jobs/1") return route.fulfill({ json: { state: "done", header: "MESSAGE", body: "Hello" } });
    if (p === "/api/print-mqtt") {
      prints.push(request.postDataJSON());
      return route.fulfill({ status: 200, body: "" });
    }
    if (p === "/api/print-status") return route.fulfill({ json: outcome.shift() });
    if (p.startsWith("/api/")) return route.fulfill({ status: 404 });
    return builtFile(route, p);
  });
  page.setDefaultTimeout(8000);
  await page.emulateMedia({ colorScheme: "light" });
  await page.setViewportSize({ width: 1100, height: 800 });
  const composer = page.locator("#message-textarea");
  const dialog = page.locator("dialog[open]");
  const pill = (text) => page.getByRole("button", { name: text, exact: true });
  const anyPill = page.getByRole("button", { name: /sent slips? / });
  const refresh = () => page.evaluate(() => window.Alpine.store("index").refreshSentSlips());
  const send = async () => {
    await page.getByRole("radio", { name: "Study", exact: true }).click();
    await composer.fill("Hello");
    await composer.press("Enter");
    await page.waitForFunction(() => !window.Alpine.store("index").submitting);
  };

  // Receipts off: today's page. No pill, no request, no request ID, no error
  slips = everyState;
  await page.goto("http://scribe.test/");
  await send();
  await page.waitForTimeout(5500); // Longer than a poll
  assert.equal(await anyPill.count(), 0);
  assert.equal(await composer.inputValue(), "");
  assert.equal(prints.at(-1).requestId, undefined);
  assert.ok(!asked.some((p) => p === "/api/print-status" || p.startsWith("/api/sent-slips")));
  assert.deepEqual(errors, []);

  // Receipts on. A slip that printed at once never raises the pill
  receipts = true;
  slips = [everyState.at(-1)];
  await page.reload();
  await page.waitForFunction(() => window.Alpine.store("index").sentSlips !== null);
  assert.equal(await anyPill.count(), 0);

  slips = [everyState[1]];
  await refresh();
  await pill("1 sent slip unconfirmed").waitFor();
  await page.waitForTimeout(400);
  await shoot(page, "1-pill");

  // Each worst state words the pill
  for (const [list, words] of [
    [[everyState[1], everyState[6]], "1 sent slip failed"],
    [[everyState[7]], "1 sent slip not sent"],
    [[everyState[3], everyState[4]], "1 sent slip waiting to print"],
    [[everyState[4]], "1 sent slip printed after a wait"],
  ]) {
    slips = list;
    await refresh();
    await pill(words).waitFor();
  }

  // The list: every state in words. Opening marks them seen; held keeps the pill
  slips = everyState;
  revision = 7;
  await refresh();
  await page.setViewportSize({ width: 1000, height: 1400 });
  await pill("4 sent slips failed").click().catch(async () => pill("3 sent slips failed").click());
  await dialog.getByRole("list", { name: "Sent slips" }).waitFor();
  const text = await dialog.innerText();
  for (const expected of [
    "Waiting for a reply.",
    "Unconfirmed. It may still print, so don’t send it again.",
    "In the queue at Kitchen, not printed yet.",
    "Waiting to print at Kitchen.",
    "Printed at 18:55, after a wait.",
    "Failed at Study. Part of it may have printed.",
    "Not printed: the queue at Kitchen was full.",
    "Not sent: Study was offline.",
    "Rejected: Kitchen already had a different slip with this number.",
    "Printed.",
    "To Study · Button 2 · 19:05",
    "To Kitchen · Web · 18:42",
  ]) assert.ok(text.includes(expected), expected);
  await pill("1 sent slip waiting to print").waitFor();
  assert.deepEqual(seenPosts, [{ upTo: 7 }]);
  await shoot(page, "2-list");
  await dialog.getByRole("button", { name: "Close", exact: true }).click();
  await dialog.waitFor({ state: "detached" });

  // Once it prints and has been seen, the pill goes
  slips = everyState.map((s) => ({ ...s, state: s.state === "held" ? "sent" : s.state, seen: true }));
  await refresh();
  await anyPill.waitFor({ state: "hidden" });

  // Beside the waiting count
  waiting = 2;
  slips = [everyState[1]];
  await page.setViewportSize({ width: 1100, height: 800 });
  await page.evaluate(() => window.Alpine.store("index").refreshPrinterState());
  await refresh();
  await pill("2 waiting").waitFor();
  await pill("1 sent slip unconfirmed").waitFor();
  await page.waitForTimeout(400);
  await shoot(page, "3-both-pills");

  await page.emulateMedia({ colorScheme: "dark" });
  await page.setViewportSize({ width: 360, height: 760 });
  slips = [everyState[5]];
  await refresh();
  await pill("1 sent slip failed").waitFor();
  await page.waitForTimeout(400);
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  await shoot(page, "4-phone-dark");

  // A refusal keeps the draft; an unconfirmed slip clears it, quietly; held clears it
  const state = () => page.evaluate(() => window.Alpine.store("index").actionError);
  slips = [];
  outcome = [{ state: "queued" }, { state: "published", awaitingReceipt: true }, { state: "full" }];
  await send();
  assert.equal(await composer.inputValue(), "Hello");
  assert.match(await state(), /queue was full/);
  assert.match(prints.at(-1).requestId, /^[0-9a-f-]{36}$/);
  errors.length = 0; // The refusal is logged
  outcome = [{ state: "unconfirmed" }];
  await send();
  assert.equal(await composer.inputValue(), "");
  assert.equal(await state(), null);
  assert.equal(await page.evaluate(() => window.Alpine.store("index").sentFlash), false);
  outcome = [{ state: "held" }];
  await send();
  assert.equal(await composer.inputValue(), "");
  assert.equal(await state(), null);
  outcome = [{ state: "published" }]; // An older printer: no receipt will come
  await send();
  assert.equal(await composer.inputValue(), "");
  assert.deepEqual(errors, []);
  console.log("PASS sent slips: quiet with receipts off, pill, list, seen, and draft handling");
  await page.close();
}

async function main() {
  await withBrowser(async (browser) => {
    await warningAndQueue(browser);
    await sentSlips(browser);
  });
}
main().catch(error => { console.error(error); process.exitCode = 1; });
