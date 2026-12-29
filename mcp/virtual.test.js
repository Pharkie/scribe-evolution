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
    assert.deepEqual({ requestId: status.requestId, state: status.state, deliveryConfirmed: status.deliveryConfirmed },
      { requestId, state: job.state, deliveryConfirmed: false });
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

// state, final, slips the studio printer shows, what resend must say, what paper must say
const receiptCases = [
  ["accepted", false, 1, /^No\b/, /Not yet/],
  ["held", false, 1, /No action is needed/, /Not yet/],
  ["sent", true, 1, /Only if the user asks/, /unknown/],
  ["unconfirmed", false, 1, /Do not resend automatically/, /might still print/],
  ["failed", true, 1, /^Never automatically/, /Possibly/],
  ["offline", true, 0, /Never automatically/, /^No\./],
  ["full", true, 0, /Never automatically/, /^No\./],
  ["conflict", true, 0, /Never automatically/, /Not from this request/]
];
for (const [state, final, printed, resend, paper] of receiptCases) {
  test("a slip for another printer can report " + state, async t => {
    const { board, success } = await setup(t, "mqtt");
    board.actReceipt(state);
    const { previewId } = await success("preview_print", { route: "mqtt", recipient: "Andy", message: "Tea" });
    await success("send_message", { previewId });
    const status = await success("get_print_status", { requestId: previewId });
    assert.equal(status.state, state);
    assert.equal(status.final, final);
    assert.equal(status.deliveryConfirmed, false);
    assert.ok(status.known);
    assert.match(status.resend, resend);
    assert.match(status.paper, paper);
    assert.equal(board.slips.length, printed);
  });
}

test("an offline printer and an over-long heading are refused with nothing sent", async t => {
  const { board, call, success } = await setup(t, "mqtt");
  const { previewId } = await success("preview_print", { route: "mqtt", recipient: "Andy", message: "Tea" });
  board.setRemoteOffline(true);
  const refused = await call("send_message", { previewId });
  assert.equal(refused.isError, true);
  assert.match(refused.content[0].text, /503.*offline.*Nothing was sent/);
  assert.equal((await call("get_print_status", { requestId: previewId })).isError, true);

  board.setRemoteOffline(false);
  board.actReceipt("accepted");
  const response = await fetch(board.url + "/api/print-mqtt", {
    method: "POST", headers: { "Content-Type": "application/json", "X-Scribe-Request": "1" },
    body: JSON.stringify({ topic: "scribe-evolution/print/studio", header: "x".repeat(101), body: "" })
  });
  assert.equal(response.status, 400);
  assert.match((await response.json()).error, /Heading too long/);
  assert.deepEqual(board.slips, []);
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
  const { board, success } = await setup(t, "buttons,events");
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

test("sent slips read as the page lists them, with the queue grant only", async t => {
  const { board, success } = await setup(t, "mqtt,queue");
  assert.deepEqual(await success("list_sent_slips", {}), { receipts: false, slips: null });
  board.actReceipt("held");
  const { previewId } = await success("preview_print", { route: "mqtt", recipient: "Andy", message: "Tea is ready" });
  await success("send_message", { previewId });
  const { receipts, slips } = await success("list_sent_slips", {});
  assert.equal(receipts, true);
  assert.equal(slips.length, 1);
  assert.equal(slips[0].id, previewId);
  assert.equal(slips[0].what, "Tea is ready");
  assert.equal(slips[0].to, "studio");
  assert.equal(slips[0].button, null);
  assert.equal(slips[0].state, "held");
  assert.equal(slips[0].waited, true);
  assert.match(slips[0].resend, /No action is needed/);

  // The page marks them seen, only as far as it showed them
  const headers = { "Content-Type": "application/json", "X-Scribe-Request": "1" };
  const list = async () => (await fetch(board.url + "/api/sent-slips", { headers })).json();
  const { revision } = await list();
  await fetch(board.url + "/api/sent-slips/seen", { method: "POST", headers, body: JSON.stringify({ upTo: revision }) });
  assert.equal((await list()).slips[0].seen, true);
});

test("a slip never sent says that nothing printed", async t => {
  const { board, success } = await setup(t, "mqtt,queue");
  board.actReceipt("offline");
  const { previewId } = await success("preview_print", { route: "mqtt", recipient: "Andy", message: "Tea" });
  await success("send_message", { previewId });
  const [slip] = (await success("list_sent_slips", {})).slips;
  assert.equal(slip.notSent, true);
  assert.equal(slip.paper, "No.");
});

test("sent slips are not offered without the queue grant", async t => {
  const { call } = await setup(t, "mqtt");
  const result = await call("list_sent_slips", {}).catch(error => ({ isError: true, error }));
  assert.equal(result.isError, true);
});
