import assert from "node:assert/strict";
import { once } from "node:events";
import { createServer } from "node:http";
import { mkdtemp, readFile, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { Readable } from "node:stream";
import test from "node:test";
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StdioClientTransport } from "@modelcontextprotocol/sdk/client/stdio.js";
import { runBuildResult } from "./build-result.js";
import { request } from "./listener.js";
import { loadProfile, permissions } from "./profile.js";
import { setup } from "./setup.js";
import { boardGrants, keyRoutes, startVirtualPrinter, tableEntries } from "./virtual.js";

const key = letter => "scr_" + letter.repeat(32);

async function fixture(t) {
  const board = await startVirtualPrinter();
  const root = await mkdtemp(join(tmpdir(), "scribe-access-"));
  const profile = join(root, "profile.json");
  t.after(async () => {
    await board.close();
    await rm(root, { recursive: true, force: true });
  });
  // headers: {} is a script with no key, page() is the board's own page
  async function send(path, payload, headers = {}) {
    const response = await fetch(board.url + "/api/" + path, {
      method: payload === undefined ? "GET" : "POST", body: payload && JSON.stringify(payload),
      headers: { "X-Scribe-Request": "1", "Content-Type": "application/json", ...headers }
    });
    const text = await response.text();
    return { status: response.status, body: text && JSON.parse(text) };
  }
  const page = (path, payload) => send(path, payload, { "X-Scribe-Client": "page" });
  const as = who => (path, payload) => send(path, payload, { "X-Scribe-Key": who });
  async function create(name, secret, grants) {
    assert.equal((await page("access/create", { name, key: secret, grants })).status, 200);
  }
  async function connect(env) {
    const client = new Client({ name: "access-test", version: "1" });
    await client.connect(new StdioClientTransport({
      command: process.execPath, args: [join(import.meta.dirname, "server.js")], env
    }));
    t.after(() => client.close());
    return (name, args = {}) => client.callTool({ name, arguments: args });
  }
  return { board, profile, send, page, as, create, connect };
}

test("the board and the MCP server name the same grants", () => {
  assert.deepEqual([...boardGrants].sort(), [...permissions].sort());
  assert.ok(keyRoutes.length > 20);
  // No grant opens a route that creates keys or widens grants
  assert.deepEqual(keyRoutes.filter(({ path }) => path.startsWith("/api/access")).map(({ method, path }) => method + " " + path),
    ["GET /api/access", "POST /api/access/revoke"]);
});

test("a firmware table line with a comment is read, and an unreadable one is an error", () => {
  const read = line => tableEntries(`constexpr Name names[] = {\n    // a note\n${line}\n};\n`, "names", '(\\w+), "([a-z]+)"');
  assert.deepEqual(read('    {Memos, "memos"}, // why'), [["Memos", "memos"]]);
  assert.throws(() => read('    {Memos, "memos"}'), /Could not read this line of names/);
});

test("sent slips open to the queue grant, and only the page marks them seen", async t => {
  const { board, send, page, as, create } = await fixture(t);
  board.actReceipt("held");
  await create("Reader", key("a"), ["queue"]);
  await create("Printer", key("b"), permissions.filter(grant => grant !== "queue"));
  await page("config", { access: { keysRequired: true } });
  const seen = { upTo: 0 };
  assert.equal((await as(key("a"))("sent-slips")).status, 200);
  assert.equal((await as(key("b"))("sent-slips")).status, 403);
  for (const who of [key("a"), key("b")]) assert.equal((await as(who)("sent-slips/seen", seen)).status, 403);
  assert.equal((await send("sent-slips")).status, 401);
  assert.equal((await send("sent-slips/seen", seen)).status, 401);
  assert.equal((await page("sent-slips")).body.receipts, true);
  assert.equal((await page("sent-slips/seen", seen)).status, 200);
});

test("off by default: callers without a key see no change", async t => {
  const { send, page } = await fixture(t);
  assert.equal((await page("access")).body.keysRequired, false);
  assert.equal((await send("print-local", { message: "Milk" })).status, 200);
  const { device } = (await send("capabilities")).body;
  assert.equal(device.httpAccess, "trusted-lan");
  assert.equal(device.keyGrants, undefined);
  assert.ok((await send("config")).body.buttons.button1.shortMqttTopic === "");
});

test("a key is held to its grants, switch on or off, and fails once revoked", async t => {
  const { board, page, as, create } = await fixture(t);
  await create("Shortcuts", key("a"), ["local"]);
  const call = as(key("a"));
  for (const keysRequired of [false, true]) {
    assert.equal((await page("config", { access: { keysRequired } })).status, 200);
    assert.equal((await call("print-local", { message: "Milk" })).status, 200);
    for (const [path, payload] of [["memos"], ["config"], ["printer/queue"], ["access"], ["print-mqtt", {}],
      ["config", { access: { keysRequired: false } }], ["access/grants", { name: "Shortcuts", grants: permissions }],
      ["access/create", { name: "Two", key: key("b"), grants: permissions }]])
      assert.equal((await call(path, payload)).status, 403, path);
  }
  assert.equal(board.slips.length, 2);
  assert.equal((await page("access/revoke", { name: "Shortcuts" })).status, 200);
  assert.equal((await call("print-local", { message: "Milk" })).status, 401);
  assert.equal((await call("capabilities")).status, 401);
  assert.equal(board.slips.length, 2);
});

test("a key's settings changes are limited to its grant and to bindings without MQTT", async t => {
  const { page, as, create } = await fixture(t);
  await create("Lights", key("a"), ["settings"]);
  await create("Buttons", key("b"), ["buttons"]);
  const revision = async () => (await page("config")).body.device.settingsRevision;
  assert.equal((await as(key("a"))("config", { leds: { brightness: 9 } })).status, 400);
  assert.equal((await as(key("a"))("config", { ifSettingsRevision: await revision(), leds: { brightness: 9 } })).status, 200);
  const button = { button1: { shortAction: "JOKE" } };
  assert.equal((await as(key("a"))("config", { ifSettingsRevision: await revision(), buttons: button })).status, 403);
  assert.equal((await as(key("b"))("config", { ifSettingsRevision: await revision(), buttons: button })).status, 200);
  assert.equal((await as(key("b"))("config", { ifSettingsRevision: await revision(), access: { keysRequired: false } })).status, 403);
  const view = (await as(key("b"))("config")).body;
  assert.equal(view.buttons.button1.shortMqttConfigured, false);
  assert.ok(!JSON.stringify(view).includes("MqttTopic") && !view.mqtt && !view.access);
});

test("required keys refuse scripts, and the page always gets back in", async t => {
  const { send, page } = await fixture(t);
  // Only something that says it is the page can turn the switch on
  assert.equal((await send("config", { access: { keysRequired: true } })).status, 403);
  assert.equal((await page("config", { access: { keysRequired: true } })).status, 200);
  for (const path of ["capabilities", "printer", "config"]) assert.equal((await send(path)).status, 401);
  assert.equal((await send("print-local", { message: "Milk" })).status, 401);
  assert.equal((await send("config", { access: { keysRequired: false } })).status, 401);
  assert.equal((await page("access")).body.withoutKey[0].path, "/api/config");
  assert.equal((await page("config", { access: { keysRequired: false } })).status, 200);
  assert.equal((await send("capabilities")).status, 200);
});

test("no answer ever carries a key", async t => {
  const { page, create } = await fixture(t);
  await create("Shortcuts", key("a"), ["local"]);
  for (const path of ["access", "config", "capabilities"])
    assert.ok(!JSON.stringify((await page(path)).body).includes("a".repeat(8)), path);
});

test("connect stores a key from standard input and MCP works on a board that requires one", async t => {
  const { board, profile, page, create, connect } = await fixture(t);
  process.env.SCRIBE_PROFILE = profile; // Leaves the Codex registration alone
  t.after(() => delete process.env.SCRIBE_PROFILE);
  await create("Claude", key("c"), ["local", "settings", "access"]);
  await page("config", { access: { keysRequired: true } });
  await assert.rejects(setup(["connect", board.url], profile), /requires an access key/);
  await assert.rejects(setup(["connect", board.url, "--key"], profile, Readable.from([key("d")])), /does not know/);
  await setup(["connect", board.url, "--key"], profile, Readable.from([key("c") + "\n"]));
  assert.equal(loadProfile(profile).key, key("c"));

  const shown = [];
  const log = t.mock.method(console, "log", line => shown.push(line));
  await setup(["show"], profile);
  log.mock.restore();
  assert.match(shown.join(), /"accessKeySaved": true/);
  assert.ok(!shown.join().includes(key("c")));

  await setup(["allow", "local", "settings", "mqtt", "access", "queue"], profile);
  await setup(["connect", board.url], profile); // Keeps the key
  const call = await connect({ SCRIBE_PROFILE: profile });
  const capabilities = (await call("get_capabilities")).structuredContent;
  assert.equal(capabilities.httpAccess, "access-key");
  assert.deepEqual(capabilities.boardKeyGrants, ["local", "settings", "access"]);

  const preview = (await call("preview_print", { route: "local", message: "Milk" })).structuredContent;
  assert.equal(preview.enabled, true);
  assert.equal((await call("print_local", { previewId: preview.previewId })).structuredContent.state, "queued");
  assert.equal(board.slips.length, 1);

  const change = (await call("preview_settings", { brightness: 20 })).structuredContent;
  assert.equal((await call("apply_settings", { previewId: change.previewId })).structuredContent.state, "applied");
  // The profile offers the sent slips; the key has no queue grant, so the board refuses
  assert.match((await call("list_sent_slips")).content[0].text, /403/);
  // The profile allows buttons to nobody here, and the board's key would not either
  assert.equal((await call("list_access_keys")).structuredContent.clients[0].name, "Claude");
  assert.equal((await call("revoke_access_key", { name: "Claude", confirm: true })).structuredContent.state, "revoked");
  assert.match((await call("get_status")).content[0].text, /401/);
  assert.ok(!(await readFile(profile + ".history", "utf8")).includes(key("c")));

  await setup(["forget-key"], profile);
  assert.equal(loadProfile(profile).key, undefined);
});

test("a saved key never follows the board's printer ID to another address", async t => {
  const { board, profile, create } = await fixture(t);
  process.env.SCRIBE_PROFILE = profile;
  t.after(() => delete process.env.SCRIBE_PROFILE);
  await create("Claude", key("c"), ["local"]);
  await setup(["connect", board.url, "--key"], profile, Readable.from([key("c")]));
  const before = await readFile(profile, "utf8");
  const { printerId } = loadProfile(profile);

  // Anyone on the network can read the printer ID and repeat it
  const seen = [];
  const impostor = createServer((req, res) => {
    seen.push(req.headers["x-scribe-key"]);
    res.setHeader("Content-Type", "application/json");
    res.end(JSON.stringify(req.url === "/api/capabilities" ? { device: { printerId, printerName: "Desk", firmwareVersion: "1" } } :
      { ourPrinterId: printerId, discoveredPrinters: [] }));
  }).listen(0, "127.0.0.1");
  await once(impostor, "listening");
  t.after(() => impostor.close());
  const url = "http://127.0.0.1:" + impostor.address().port;

  await assert.rejects(setup(["connect", url], profile), /not sent.*unchanged/);
  await setup(["find", url], profile);
  assert.deepEqual(seen, [undefined, undefined, undefined, undefined]);
  assert.equal(await readFile(profile, "utf8"), before);

  // Given again, it is the owner's choice. Without a key, the address can move
  await setup(["connect", url, "--key"], profile, Readable.from([key("c")]));
  assert.equal(loadProfile(profile).url, url);
  assert.deepEqual(seen.slice(4), [key("c"), key("c")]);
  await setup(["forget-key"], profile);
  await setup(["connect", board.url], profile);
  assert.equal(loadProfile(profile).url, board.url);
  assert.equal(loadProfile(profile).key, undefined);
});

test("the board refuses a tool the profile allows but the key does not", async t => {
  const { board, create, connect } = await fixture(t);
  await create("Reader", key("e"), ["local"]);
  const call = await connect({ SCRIBE_URL: board.url, SCRIBE_KEY: key("e"), SCRIBE_ALLOW: "local,mqtt,memos,access",
    SCRIBE_CONTACTS: JSON.stringify([{ alias: "Andy", name: "studio", printerId: "abc2" }]) });
  assert.match((await call("read_memos")).content[0].text, /403/);
  assert.match((await call("list_access_keys")).content[0].text, /403/);
  assert.equal((await call("preview_print", { route: "mqtt", recipient: "Andy", message: "Hi" })).structuredContent.enabled, false);
  assert.equal((await call("preview_print", { route: "local", message: "Hi" })).structuredContent.enabled, true);
});

test("the listener and build-result senders carry their key", async t => {
  const { board, page, create } = await fixture(t);
  await create("Builds", key("f"), ["local", "events"]);
  await page("config", { access: { keysRequired: true } });
  await assert.rejects(request(board.url, "events"));
  assert.equal((await request(board.url, "events", undefined, key("f"))).printerId, "abc1");
  const job = { project: "Example", runId: "1", result: "passed", send: true, printerId: "abc1" };
  await assert.rejects(runBuildResult(job, { url: board.url }));
  assert.equal((await runBuildResult(job, { url: board.url, key: key("f") })).state, "queued");
});
