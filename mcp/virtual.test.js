import test from "node:test";
import assert from "node:assert/strict";
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StdioClientTransport } from "@modelcontextprotocol/sdk/client/stdio.js";
import { createListener } from "./listener.js";
import { startVirtualPrinter } from "./virtual.js";

async function setup(t, allow) {
  const board = await startVirtualPrinter();
  const client = new Client({ name: "scribe-evolution-integration-test", version: "1" });
  t.after(async () => {
    try {
      await client.close();
    } finally {
      await board.close();
    }
  });
  await client.connect(new StdioClientTransport({
    command: process.execPath,
    args: [import.meta.dirname + "/server.js"],
    env: {
      SCRIBE_URL: board.url,
      SCRIBE_ALLOW: allow,
      SCRIBE_CONTACTS: JSON.stringify([{ alias: "Andy", name: "studio", printerId: "abc2" }])
    }
  }));
  const call = (name, args) => client.callTool({ name, arguments: args });
  const success = async (name, args) => {
    const result = await call(name, args);
    assert.equal(Boolean(result.isError), false, result.content[0]?.text);
    return result.structuredContent;
  };
  return { board, call, success };
}

test("virtual printer supports local and Andy MQTT previews, sends and tracked receipts", async t => {
  const { board, call, success } = await setup(t, "local,mqtt");
  const inventory = await success("list_printers", {});
  assert.equal(inventory.local.printerId, "abc1");
  assert.equal(inventory.online.find(printer => printer.printerId === "abc2")?.name, "studio");

  const jobs = [
    { route: "local", message: "Tea\nBread", recipient: "desk", tool: "print_local", state: "sent", id: "abc1" },
    { route: "mqtt", message: "What are we doing for our holidays?", recipient: "studio", tool: "send_message", state: "published", id: "abc2" }
  ];
  const requestIds = [];
  for (const [index, job] of jobs.entries()) {
    const args = { route: job.route, message: job.message };
    if (job.route === "mqtt") args.recipient = "Andy";
    const preview = await success("preview_print", args);
    assert.equal(preview.message, job.message);
    assert.equal(preview.target.printerId, job.id);
    assert.equal(preview.tracking, true);
    assert.equal(board.slips.length, index);

    const queued = await success(job.tool, { previewId: preview.previewId });
    assert.equal(queued.state, "queued");
    assert.equal(queued.deliveryConfirmed, false);
    assert.equal(queued.requestId, preview.previewId);
    const { requestId } = queued;
    requestIds.push(requestId);
    const status = await success("get_print_status", { requestId });
    assert.deepEqual(status, { requestId, state: job.state, deliveryConfirmed: false });
    const { route, message, recipient, requestId: receivedId } = board.slips[index];
    assert.deepEqual({ route, message, recipient, requestId: receivedId }, {
      route: job.route, message: job.message, recipient: job.recipient, requestId
    });
  }

  await board.reboot();
  for (const requestId of requestIds) {
    const result = await call("get_print_status", { requestId });
    assert.equal(result.isError, true);
    assert.match(result.content[0].text, /404|unknown/i);
  }
});

test("virtual gestures baseline, print a local briefing once, and clear after reboot", async t => {
  const { board, call, success } = await setup(t, "events");
  const request = (path, payload) => fetch(new URL("/api/" + path, board.url), {
    method: payload === undefined ? "GET" : "POST",
    headers: { "X-Scribe-Request": "1", "Content-Type": "application/json" },
    signal: AbortSignal.timeout(4_000),
    body: payload === undefined ? undefined : JSON.stringify(payload)
  });
  const briefing = "Agenda\nForecast\nTasks";
  const tick = createListener({
    printerId: "abc1", button: 2, press: "long",
    expiresAt: Date.now() + 30_000, cooldownMs: 2_000
  }, {
    poll: async () => {
      const response = await request("events");
      assert.equal(response.status, 200);
      return response.json();
    },
    print: async payload => {
      const response = await request("print-local", payload);
      assert.equal(response.status, 200);
      assert.equal(await response.text(), "");
    },
    isPaused: async () => false,
    readBriefing: async () => briefing
  });

  assert.equal(board.press(2, "long"), true);
  const initial = await success("read_button_events", {});
  assert.equal(initial.printerId, "abc1");
  assert.equal(initial.events.length, 1);
  assert.equal(await tick(), "baseline");
  assert.deepEqual(board.slips, []);

  assert.equal(board.press(2, "long"), true);
  const pressed = await success("read_button_events", {});
  assert.equal(pressed.bootId, initial.bootId);
  assert.equal(pressed.sequence, initial.sequence + 1);
  const latest = pressed.events.at(-1);
  assert.deepEqual({ sequence: latest.sequence, button: latest.button, press: latest.press },
    { sequence: pressed.sequence, button: 2, press: "long" });
  assert.equal(await tick(), "queued");
  assert.equal(await tick(), "idle");
  assert.equal(board.slips.length, 1);
  const { requestId, route, message, recipient } = board.slips[0];
  assert.deepEqual({ route, message, recipient }, { route: "local", message: briefing, recipient: "desk" });
  assert.equal((await success("get_print_status", { requestId })).state, "sent");

  await board.reboot();
  const rebooted = await success("read_button_events", {});
  assert.notEqual(rebooted.bootId, pressed.bootId);
  assert.deepEqual(rebooted.events, []);
  assert.equal(await tick(), "baseline");
  assert.equal((await call("get_print_status", { requestId })).isError, true);
});

test("binding changes persist across reboot and can be undone", async t => {
  const { board, success } = await setup(t, "settings,events");
  const before = await success("read_settings", {});
  assert.equal(board.press(1, "short"), false);
  const preview = await success("preview_settings", {
    binding: { button: 1, press: "short", action: "AGENT_EVENT" }
  });
  const { undoId } = await success("apply_settings", { previewId: preview.previewId });
  board.reboot();
  assert.equal(board.press(1, "short"), true);
  assert.equal((await success("read_button_events", {})).sequence, 1);
  await success("undo_settings", { undoId });
  assert.equal(board.press(1, "short"), false);
  assert.deepEqual(await success("read_settings", {}), before);
});

test("replaying the same HTTP print is harmless and changing the payload conflicts", async t => {
  const board = await startVirtualPrinter();
  t.after(() => board.close());
  const post = message => fetch(board.url + "/api/print-local", {
    method: "POST", headers: { "Content-Type": "application/json", "X-Scribe-Request": "1" },
    body: JSON.stringify({ requestId: "10000000-0000-4000-8000-000000000001", message })
  });
  assert.equal((await post("First")).status, 200);
  assert.equal((await post("First")).status, 200);
  assert.equal((await post("Second")).status, 409);
  assert.equal(board.slips.length, 1);
  assert.equal(board.slips[0].message, "First");
});
