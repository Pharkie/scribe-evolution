import { execFileSync } from "node:child_process";
import { existsSync } from "node:fs";
import test from "node:test";
import assert from "node:assert/strict";
import { mkdtemp, readFile, rm, stat, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StdioClientTransport } from "@modelcontextprotocol/sdk/client/stdio.js";
import { parseServices, identify, setup } from "./setup.js";
import { loadProfile, saveProfile } from "./profile.js";
import { startVirtualPrinter } from "./virtual.js";

async function fixture(t, grants = []) {
  const board = await startVirtualPrinter();
  const root = await mkdtemp(join(tmpdir(), "scribe-owner-"));
  const path = join(root, "profile.json");
  t.after(async () => {
    await board.close();
    await rm(root, { recursive: true, force: true });
  });
  const { printerId } = await identify(board.url);
  saveProfile(path, { url: board.url, printerId, grants, contacts: [], routine: null });
  async function connect() {
    const client = new Client({ name: "owner-test", version: "1" });
    await client.connect(new StdioClientTransport({ command: process.execPath,
      args: [join(import.meta.dirname, "server.js")], env: { SCRIBE_PROFILE: path, SCRIBE_ALLOW: "local" } }));
    t.after(() => client.close());
    return (name, args = {}) => client.callTool({ name, arguments: args });
  }
  return { board, path, connect };
}

test("Bonjour discovery ignores unrelated services and duplicates", () => {
  assert.deepEqual(parseServices("1 Add 2 local. _http._tcp. scribe-desk\n2 Add 4 local. _http._tcp. Scribe-Desk\n3 Add 5 local. _http._tcp. Music"), ["http://scribe-desk.local"]);
});

test("managed setup binds a real MCP session to its board and fails closed on revocation", async t => {
  const { board, path, connect } = await fixture(t);
  const start = await connect();
  const capabilities = (await start("get_capabilities")).structuredContent;
  assert.deepEqual(capabilities.grants, []);
  assert.equal(capabilities.tools.includes("print_local"), false);
  assert.equal((await start("get_status")).structuredContent.local.name, "desk");
  await setup(["allow", "local"], path);
  assert.equal((await start("get_status")).isError, true);
  const write = await connect();
  const preview = await write("preview_print", { route: "local", message: "never log this" });
  assert.equal(preview.structuredContent.enabled, true);
  await setup(["revoke", "local"], path);
  assert.equal((await write("print_local", { previewId: preview.structuredContent.previewId })).isError, true);
  assert.equal(board.slips.length, 0);
  const log = await readFile(path + ".history", "utf8");
  assert.ok(!log.includes("never log this") && !log.includes(preview.structuredContent.previewId));
  assert.match(log, /print_local/);
  assert.equal((await stat(path)).mode & 0o077, 0);
  saveProfile(path, { ...loadProfile(path), printerId: "0abc" });
  const wrong = await connect();
  assert.match((await wrong("get_status")).content[0].text, /identity/);
});

test("legacy profiles ignore the retired paid grant and retain other permissions", async t => {
  const { path, connect } = await fixture(t, ["content"]);
  const legacy = { ...loadProfile(path), grants: ["paid", "content"] };
  await writeFile(path, JSON.stringify(legacy));

  assert.deepEqual(loadProfile(path).grants, ["content"]);
  const call = await connect();
  const capabilities = (await call("get_capabilities")).structuredContent;
  assert.deepEqual(capabilities.grants, ["content"]);
  assert.ok(capabilities.tools.includes("generate_content"));
  assert.ok(!capabilities.tools.includes("generate_unbidden_ink"));
  await assert.rejects(setup(["allow", "paid"], path));
  await setup(["allow", "local"], path);
  assert.deepEqual(JSON.parse(await readFile(path, "utf8")).grants, ["content", "local"]);
});

test("contact aliases and expiring routines need no JSON editing", async t => {
  const { path } = await fixture(t);
  await assert.rejects(setup(["contact", "Andy", "wrong"], path));
  await setup(["contact", "Andy", "abc2"], path);
  assert.equal(loadProfile(path).contacts[0].name, "studio");
  await setup(["forget", "andy"], path);
  assert.deepEqual(loadProfile(path).contacts, []);
  await setup(["routine", "2", "long", "sample.txt", "1"], path);
  assert.equal(loadProfile(path).routine.paused, true);
  await setup(["resume"], path);
  assert.equal(loadProfile(path).routine.paused, false);
  await setup(["pause"], path);
  assert.equal(loadProfile(path).routine.paused, true);
  await setup(["remove-routine"], path);
  assert.equal(loadProfile(path).routine, null);
});

test("virtual memo editing checks revisions before saving and shows expanded output", async t => {
  const { connect } = await fixture(t, ["memos"]);
  const call = await connect();
  const next = await call("preview_memo_edit", { memo: 1, template: "Example" });
  const result = await call("apply_memo_edit", { previewId: next.structuredContent.previewId });
  assert.equal(result.structuredContent.state, "saved");
  assert.equal((await call("read_memo", { memo: 1 })).structuredContent.body, "Example");
});

test("a clean Codex home can register the same owner profile twice without replacing it", async t => {
  const { path } = await fixture(t);
  const home = await mkdtemp(join(tmpdir(), "scribe-codex-"));
  t.after(() => rm(home, { recursive: true, force: true }));
  if (!process.env.PATH.split(":").some(dir => existsSync(join(dir, "codex"))))
    return t.skip("Codex CLI unavailable");
  const env = { ...process.env, CODEX_HOME: home, SCRIBE_PROFILE: path };
  const launch = () => execFileSync(process.execPath, [join(import.meta.dirname, "setup.js"), "register"],
    { env, encoding: "utf8" });
  assert.match(launch(), /Registered/);
  assert.match(launch(), /Verified existing/);
  const saved = JSON.parse(execFileSync("codex", ["mcp", "get", "scribe-evolution", "--json"], { env }));
  assert.equal(saved.transport.env.SCRIBE_PROFILE, path);
});
