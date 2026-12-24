import test from "node:test";
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { once } from "node:events";
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StdioClientTransport } from "@modelcontextprotocol/sdk/client/stdio.js";

const friend = { name: "Studio", printerId: "abcd", status: "online", paper: "in" };
const remote = { route: "mqtt", recipient: "Andy", message: "What are we doing for our holidays?" };
const local = { route: "local", message: "Milk\nBread" };

async function setup(t, allow = "local,mqtt") {
  const board = { online: [friend], posts: [], id: "1234" };
  const http = createServer(async (req, res) => {
    assert.equal(req.headers["x-scribe-request"], "1");
    if (req.url === "/api/config" || req.method === "POST") {
      const now = performance.now();
      if (now - board.lastLimitedRequest < 100)
        return res.writeHead(429).end(JSON.stringify({ error: "Minimum request interval" }));
      board.lastLimitedRequest = now;
    }
    if (req.method === "POST") {
      let body = "";
      for await (const chunk of req) body += chunk;
      board.posts.push([req.url, JSON.parse(body)]);
      if (board.disconnect) return res.destroy();
      if (board.tooLong) return res.writeHead(400).end(JSON.stringify({ error: "Heading too long for another printer: at most 100 characters" }));
      if (board.busy) return res.writeHead(503).end(JSON.stringify({ error: "Busy" }));
      if (req.url === "/api/printer/check") board.checkPending = true;
      return res.end();
    }
    if (req.url.startsWith("/api/print-status?id=")) {
      assert.ok(board.posts.some(([, payload]) => payload.requestId === req.url.split("=")[1]));
      return res.end(JSON.stringify({ state: board.receiptState ?? "sent" }));
    }
    if (req.url === "/api/capabilities") {
      if (board.legacy) return res.writeHead(404).end(JSON.stringify({ error: "Not found" }));
      if (board.denied) return res.writeHead(403).end(JSON.stringify({ error: "Disabled" }));
      return res.end(JSON.stringify({ device: { printerName: "Desk", maxCharacters: 1000,
        printTracking: board.tracking, paperCheck: board.paperCheck, printQueue: board.printQueue,
        httpAccess: board.mode ?? "trusted-lan" } }));
    }
    if (req.url === "/api/config") board.configReads = (board.configReads ?? 0) + 1;
    if (req.url === "/api/printer/queue") {
      board.queueReads = (board.queueReads ?? 0) + 1;
      return res.end(JSON.stringify({ jobs: [{ source: "web", text: "Private slip" }] }));
    }
    if (req.url === "/api/printer" && board.checkPending) {
      board.checkReads = (board.checkReads ?? 0) + 1;
      const checking = board.checkReads === 1;
      const paper = checking ? "unknown" : board.checkedPaper ?? "out";
      return res.end(JSON.stringify({ paper, leftOff: false, waiting: 0,
        paperOutSinceMs: paper === "out" ? 200 : null, checking, paperCheckedAtMs: checking ? null : 200 }));
    }
    const data = {
      "/api/events": { printerId: board.id, bootId: "aa", sequence: 1, uptimeMs: 300,
        events: [{ sequence: 1, button: 2, press: "long", uptimeMs: 200 }] },
      "/api/printers": { ourPrinterId: board.id, discoveredPrinters: board.online },
      "/api/config": { device: { printerName: "Desk", maxCharacters: 1000, printTracking: board.tracking, owner: "private" } },
      "/api/printer": board.printer ?? { paper: "in", leftOff: false, paperOutSinceMs: null, waiting: 1 }
    };
    res.end(JSON.stringify(data[req.url]));
  });
  http.listen(0, "127.0.0.1");
  await once(http, "listening");
  t.after(() => http.close());
  const client = new Client({ name: "test", version: "1" });
  await client.connect(new StdioClientTransport({
    command: process.execPath, args: [import.meta.dirname + "/server.js"],
    env: { SCRIBE_URL: "http://127.0.0.1:" + http.address().port, SCRIBE_ALLOW: allow,
      SCRIBE_CONTACTS: JSON.stringify([{ alias: "Andy", name: "Studio", printerId: "abcd" }]) }
  }));
  t.after(() => client.close());
  const call = (name, args) => client.callTool({ name, arguments: args });
  const prepare = async args => {
    const result = await call("preview_print", args);
    assert.equal(result.structuredContent?.message, args.message, result.content[0].text);
    return { previewId: result.structuredContent.previewId };
  };
  return { board, client, call, prepare };
}

test("default discovery and preview have no write tool or private config", async t => {
  const { client, call, board } = await setup(t, "");
  const { tools } = await client.listTools();
  assert.deepEqual(tools.map(tool => tool.name).sort(), ["get_capabilities", "get_print_status", "get_status", "list_printers", "preview_print"]);
  assert.ok(tools.find(tool => tool.name === "preview_print").inputSchema.properties.route);
  const result = await call("list_printers", {});
  assert.equal(result.structuredContent.online[0].name, "Studio");
  assert.ok(!JSON.stringify(result).includes("private"));
  const preview = (await call("preview_print", local)).structuredContent;
  assert.equal(preview.enabled, false);
  assert.equal(preview.paperMessage, "Paper detected. Lid closure is unconfirmed.");
  assert.deepEqual(board.posts, []);
});

test("local and remote previews report known faults and remain read-only", async t => {
  const { call, board } = await setup(t);
  board.printer = { paper: "error", printerFault: "temperatureOrVoltage",
    paperOutSinceMs: null, leftOff: false, paused: true, waiting: 2 };
  board.online = [{ ...friend, paper: "error", printerFault: "cutter" }];
  let preview = (await call("preview_print", local)).structuredContent;
  assert.equal(preview.printerFault, "temperatureOrVoltage");
  assert.match(preview.paperMessage, /rechecks automatically/);
  preview = (await call("preview_print", remote)).structuredContent;
  assert.equal(preview.printerFault, "cutter");
  assert.match(preview.paperMessage, /Printer cutter fault/);
  const discovered = (await call("list_printers", {})).structuredContent;
  assert.equal(discovered.online[0].printerFault, "cutter");
  board.online[0].printerFault = "unknownPeerCode";
  preview = (await call("preview_print", remote)).structuredContent;
  assert.equal(preview.printerFault, undefined);
  assert.equal(preview.paperMessage, "Printer check failed.");
  assert.deepEqual(board.posts, []);
});

test("a new fault between preview and submission is reported with acceptance", async t => {
  const { call, prepare, board } = await setup(t);
  const slip = await prepare(local);
  board.printer = { paper: "error", printerFault: "temperatureOrVoltage", leftOff: false };
  const { structuredContent: result } = await call("print_local", slip);
  assert.equal(result.state, "queued");
  assert.equal(result.printerFault, "temperatureOrVoltage");
  assert.match(result.paperMessage, /paused/);
  assert.equal(board.posts.length, 1);
});

test("exact local and MQTT text, one queue entry per preview", async t => {
  const { call, prepare, board } = await setup(t);
  const slip = await prepare(local);
  assert.equal((await call("send_message", slip)).isError, true);
  const results = await Promise.all([call("print_local", slip), call("print_local", slip)]);
  assert.equal(results.filter(r => r.isError).length, 1);
  const job = await prepare(remote);
  const result = await call("send_message", job);
  assert.equal(result.structuredContent.state, "queued");
  assert.equal(result.structuredContent.deliveryConfirmed, false);
  assert.deepEqual(board.posts, [
    ["/api/print-local", { message: local.message }],
    ["/api/print-mqtt", { header: "MESSAGE", body: remote.message, topic: "scribe-evolution/print/Studio" }]
  ]);
});

test("fail closed for ambiguous, unknown, offline or changed destinations and invalid text", async t => {
  const { call, prepare, board } = await setup(t);
  for (const args of [{ ...remote, recipient: "Unknown" }, { ...local, recipient: "Andy" },
    { ...local, message: "é".repeat(501) }, { ...local, message: "\x1b@" }])
    assert.equal((await call("preview_print", args)).isError, true);
  const slip = await prepare(local);
  board.id = "changed";
  assert.equal((await call("print_local", slip)).isError, true);
  for (const online of [[], [{ ...friend, name: "Renamed" }], [{ ...friend, printerId: "new" }],
    [friend, { ...friend, printerId: "other" }]]) {
    board.online = [friend];
    const job = await prepare(remote);
    board.online = online;
    assert.equal((await call("send_message", job)).isError, true);
  }
  assert.deepEqual(board.posts, []);
});

test("busy and uncertain outcomes never trigger automatic retries", async t => {
  const { call, prepare, board } = await setup(t);
  board.busy = true;
  assert.match((await call("print_local", await prepare(local))).content[0].text, /503/);
  board.disconnect = true;
  const job = await prepare(remote);
  assert.match((await call("send_message", job)).content[0].text, /unknown/);
  assert.equal((await call("send_message", job)).isError, true);
  assert.equal(board.posts.length, 2);
});

test("a local-only grant never exposes MQTT sending, even for a saved contact", async t => {
  const { client, call, board } = await setup(t, "local");
  const names = (await client.listTools()).tools.map(tool => tool.name);
  assert.ok(names.includes("print_local"));
  assert.ok(!names.includes("send_message"));
  const preview = (await call("preview_print", remote)).structuredContent;
  assert.equal(preview.enabled, false);
  assert.equal(preview.previewId, undefined);
  assert.deepEqual(board.posts, []);
});

test("track a lost response by the original preview ID, without resending", async t => {
  const { call, prepare, board } = await setup(t);
  board.tracking = true;
  board.disconnect = true;
  const job = await prepare(local);
  assert.equal((await call("print_local", job)).isError, true);
  const status = await call("get_print_status", { requestId: job.previewId });
  assert.equal(status.structuredContent.state, "sent");
  assert.equal(status.structuredContent.deliveryConfirmed, false);
  assert.equal(board.posts.length, 1);
});

test("settings permission alone cannot send anything", async t => {
  const { client } = await setup(t, "settings");
  const names = (await client.listTools()).tools.map(tool => tool.name);
  assert.ok(names.includes("apply_settings"));
  assert.ok(!names.includes("print_local") && !names.includes("send_message"));
});

test("an events-only client reads gestures without a write grant", async t => {
  const { call, client, board } = await setup(t, "events");
  const { tools } = await client.listTools();
  assert.ok(tools.every(tool => tool.annotations.readOnlyHint));
  const result = await call("read_button_events", {});
  assert.equal(result.structuredContent.events[0].press, "long");
  assert.deepEqual(board.posts, []);
});

test("discovery and preview avoid settings and only legacy 404 permits a fallback", async t => {
  const { board, call } = await setup(t);
  board.mode = "read-only";
  const preview = await call("preview_print", local);
  assert.equal(preview.structuredContent.enabled, false);
  assert.equal(board.configReads, undefined);
  board.denied = true;
  assert.equal((await call("list_printers", {})).isError, true);
  assert.equal(board.configReads, undefined);
  board.legacy = true;
  assert.equal((await call("list_printers", {})).structuredContent.local.name, "Desk");
  assert.equal(board.configReads, 1);
});

test("a changed board policy invalidates a previously allowed send", async t => {
  const { board, prepare, call } = await setup(t);
  const job = await prepare(remote);
  board.mode = "local-print";
  assert.equal((await call("send_message", job)).isError, true);
  assert.equal((await call("preview_print", local)).structuredContent.enabled, true);
  assert.deepEqual(board.posts, []);
});

test("a safety stop invalidates a local preview without blocking remote delivery", async t => {
  const { board, call, prepare } = await setup(t);
  const slip = await prepare(local);
  board.printer = { paper: "unknown", leftOff: true };
  assert.equal((await call("print_local", slip)).isError, true);
  assert.equal((await call("preview_print", local)).isError, true);
  assert.deepEqual(board.posts, []);
  await prepare(remote);
});

test("one explicit check queues only a sensor read and waits for cached status", async t => {
  const { board, client, call } = await setup(t, "paper-check");
  const { tools } = await client.listTools();
  assert.equal(tools.find(tool => tool.name === "check_printer").annotations.readOnlyHint, false);
  assert.equal(tools.some(tool => tool.name === "print_local"), false);
  assert.equal((await call("check_printer", {})).isError, true);
  assert.equal((await call("check_printer", { confirm: true })).isError, true);
  board.paperCheck = true;
  board.mode = "read-only";
  assert.equal((await call("check_printer", { confirm: true })).isError, true);
  assert.deepEqual(board.posts, []);

  board.mode = "local-print";
  const caps = (await call("get_capabilities", {})).structuredContent;
  assert.equal(caps.paperCheck, true);
  assert.equal((await call("check_printer", {})).isError, true);
  assert.deepEqual(board.posts, []);
  const result = (await call("check_printer", { confirm: true })).structuredContent;
  assert.equal(result.checking, false);
  assert.equal(result.paperCheckedAtMs, 200);
  assert.equal(result.paperMessage, "Paper out or lid open. Check the paper roll and close the lid.");
  assert.equal(board.checkReads, 2);
  assert.deepEqual(board.posts, [["/api/printer/check", {}]]);
});

test("a refused or uncertain check is never retried", async t => {
  const { board, call } = await setup(t, "paper-check");
  board.paperCheck = true;
  board.busy = true;
  assert.match((await call("check_printer", { confirm: true })).content[0].text, /503/);
  board.disconnect = true;
  assert.match((await call("check_printer", { confirm: true })).content[0].text, /unknown/);
  assert.equal(board.checkReads, undefined);
  assert.deepEqual(board.posts, [["/api/printer/check", {}], ["/api/printer/check", {}]]);
});

test("a failed local print remains failed after a paper check", async t => {
  const { board, call, prepare } = await setup(t, "local,paper-check");
  board.tracking = true;
  board.paperCheck = true;
  board.checkedPaper = "in";
  const slip = await prepare(local);
  const print = (await call("print_local", slip)).structuredContent;
  assert.equal(print.state, "queued");
  board.receiptState = "failed";
  const receipt = (await call("get_print_status", { requestId: print.requestId })).structuredContent;
  assert.equal(receipt.state, "failed");
  assert.equal((await call("check_printer", { confirm: true })).structuredContent.paper, "in");
  assert.equal((await call("get_print_status", { requestId: print.requestId })).structuredContent.state, "failed");
  assert.equal((await call("print_local", slip)).isError, true);
  assert.deepEqual(board.posts, [
    ["/api/print-local", { message: local.message, requestId: print.requestId }],
    ["/api/printer/check", {}]
  ]);
});

test("queue contents require their own grant and a trusted-LAN board", async t => {
  const { board, client, call } = await setup(t, "queue");
  assert.equal((await client.listTools()).tools.find(tool => tool.name === "list_print_queue").annotations.readOnlyHint, true);
  assert.equal((await call("list_print_queue", {})).isError, true);
  board.printQueue = true;
  board.mode = "local-print";
  assert.equal((await call("list_print_queue", {})).isError, true);
  board.mode = "trusted-lan";
  const status = (await call("get_status", {})).structuredContent;
  assert.equal(status.local.waiting, 1);
  assert.ok(!JSON.stringify(status).includes("Private slip"));
  assert.equal(board.queueReads, undefined);
  const result = (await call("list_print_queue", {})).structuredContent;
  assert.deepEqual(result, { jobs: [{ source: "web", text: "Private slip" }] });
  assert.equal(board.queueReads, 1);
  assert.deepEqual(board.posts, []);
});

test("a state the bridge does not know stays an error", async t => {
  const { call, prepare, board } = await setup(t);
  board.tracking = true;
  const job = await prepare(remote);
  await call("send_message", job);
  for (const state of ["pending", "delivered", "toString"]) {
    board.receiptState = state;
    const result = await call("get_print_status", { requestId: job.previewId });
    assert.equal(result.isError, true);
    assert.match(result.content[0].text, /Unexpected board data/);
  }
});

test("a board's 400 for an MQTT slip says nothing was sent", async t => {
  const { call, prepare, board } = await setup(t);
  const job = await prepare(remote);
  board.tooLong = true;
  const result = await call("send_message", job);
  assert.equal(result.isError, true);
  assert.equal(result.content[0].text,
    "Board refused (400): Heading too long for another printer: at most 100 characters. Nothing was sent");
});
