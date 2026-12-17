import test from "node:test";
import assert from "node:assert/strict";
import { previewLayout, registerCapabilities } from "./capabilities.js";

class Refusal extends Error {}

function setup() {
  const board = {
    config: {
      device: {
        printerId: "abcd1234", printerName: "Desk", firmwareVersion: "1.2.3",
        maxCharacters: 1000, printTracking: true, memoRevisionChecks: true,
        settingsRevision: "0000000000000001", owner: "private owner"
      },
      mqtt: { enabled: true, connected: false, username: "private username" }
    },
    printer: { paper: "out", paperOutSinceMs: 400, leftOff: true, waiting: 3, paused: true, checking: false,
      paperCheckedAtMs: 850, printBlockedReason: "Local printing is blocked." },
    printers: {
      ourPrinterId: "abcd1234",
      discoveredPrinters: [
        { printerId: "abcd1234", name: "Desk", status: "online", paper: "out" },
        { printerId: "abcd2345", name: "Studio", status: "online", paper: null, mdns: "private host" }
      ]
    }
  };
  const registry = new Map();
  const names = new Set(["preview_print"]);
  const reads = [];
  registerCapabilities((name, _description, schema, run, readOnly = true) => {
    names.add(name);
    registry.set(name, { schema, run, readOnly });
  }, async (path, ...args) => {
    assert.deepEqual(args, []);
    reads.push(path);
    return structuredClone(board[path === "capabilities" ? "config" : path]);
  }, new Set(["mqtt", "local"]), Refusal, names);
  function call(name, args = {}) {
    const { schema, run } = registry.get(name);
    return run(schema.parse(args));
  }
  return { board, registry, call, reads };
}

test("capabilities expose the board's byte limit, feature support and live tool names", async () => {
  const { call, registry, reads } = setup();
  assert.equal(registry.get("get_capabilities").readOnly, true);
  assert.throws(() => call("get_capabilities", { extra: true }));
  assert.deepEqual(await call("get_capabilities"), {
    printer: { printerId: "abcd1234", name: "Desk", firmwareVersion: "1.2.3" },
    print: { maxBytes: 1000, columns: 32, tracking: true },
    httpAccess: "legacy", paperCheck: false, printQueue: false, settingsRevisionChecks: true,
    memoRevisionChecks: true,
    grants: ["local", "mqtt"],
    tools: ["get_capabilities", "get_status", "preview_print"]
  });
  assert.deepEqual(reads, ["capabilities"]);
});

test("legacy capabilities use discovery identity and report absent feature flags", async () => {
  const { board, call, reads } = setup();
  board.config.device = { printerName: "Desk", maxCharacters: 640 };
  const result = await call("get_capabilities");
  assert.deepEqual(result.printer, { printerId: "abcd1234", name: "Desk", firmwareVersion: null });
  assert.deepEqual(result.print, { maxBytes: 640, columns: 32, tracking: false });
  assert.equal(result.settingsRevisionChecks, false);
  assert.equal(result.memoRevisionChecks, false);
  assert.deepEqual(reads, ["capabilities", "printers"]);
});

test("status reports paper, queue, power guard, MQTT and only approved online fields", async () => {
  const { call, registry, reads } = setup();
  assert.equal(registry.get("get_status").readOnly, true);
  assert.deepEqual(await call("get_status"), {
    local: { printerId: "abcd1234", name: "Desk", firmwareVersion: "1.2.3",
      paper: "out", paperOutSinceMs: 400, leftOff: true, waiting: 3, paused: true, checking: false,
      paperCheckedAtMs: 850, printBlockedReason: "Local printing is blocked.",
      paperMessage: "Paper out or lid open. Check the paper roll and close the lid." },
    mqtt: { enabled: true, connected: false },
    online: [{ printerId: "abcd2345", name: "Studio", status: "online", paper: null,
      paperMessage: "Paper status unavailable." }]
  });
  assert.deepEqual(reads, ["capabilities", "printer", "printers"]);
});

test("status handles absent MQTT telemetry and rejects mismatched identity and malformed readings", async () => {
  const { board, call } = setup();
  delete board.config.mqtt;
  assert.equal((await call("get_status")).mqtt, null);

  board.printers.ourPrinterId = "changed";
  await assert.rejects(call("get_status"), /Board identity changed/);
  board.printers.ourPrinterId = board.config.device.printerId;

  board.printer.waiting = -1;
  await assert.rejects(call("get_status"), { name: "ZodError" });
});

test("cached status distinguishes detected paper, unknown and check failure", async () => {
  const { board, call } = setup();
  board.printer = { paper: "in", paperOutSinceMs: null, leftOff: false, waiting: 0 };
  for (const [paper, message] of [
    ["in", "Paper detected. Lid closure is unconfirmed."],
    ["unknown", "Paper status unknown."],
    ["error", "Printer check failed."]
  ]) {
    board.printer.paper = paper;
    const { local } = await call("get_status");
    assert.equal(local.paper, paper);
    assert.equal(local.paperMessage, message);
    assert.equal(local.checking, undefined);
  }
});

test("status explains each local fault and discards unknown fault codes from peers", async () => {
  const { board, call } = setup();
  board.printer = { paper: "error", paperOutSinceMs: null, leftOff: false, paused: true, waiting: 4 };
  for (const [printerFault, description] of [
    ["temperatureOrVoltage", "Printer temperature or voltage warning."],
    ["unrecoverable", "Printer fault."],
    ["cutter", "Printer cutter fault."],
    ["statusUnavailable", "Printer status unavailable."]
  ]) {
    board.printer.printerFault = printerFault;
    const { local } = await call("get_status");
    assert.equal(local.printerFault, printerFault);
    assert.equal(local.paused, true);
    assert.equal(local.waiting, 4);
    assert(local.paperMessage.startsWith(description));
    assert.match(local.paperMessage, /rechecks automatically/);
  }

  Object.assign(board.printers.discoveredPrinters[1], { paper: "error", printerFault: "cutter" });
  let { online } = await call("get_status");
  assert.equal(online[0].printerFault, "cutter");
  assert.match(online[0].paperMessage, /Printer cutter fault/);

  board.printers.discoveredPrinters[1].printerFault = "unknownPeerCode";
  ({ online } = await call("get_status"));
  assert.equal(online[0].printerFault, undefined);
  assert.equal(online[0].paperMessage, "Printer check failed.");
});

test("layout uses firmware substitutions and collapses only consecutive unmapped characters", () => {
  const message = "  “Café” £5 ☕️❤ 🦄🛸 \t\x01OK";
  const cleanedText = '  "Cafe" GBP5 coffee<3   \t OK';
  const layout = previewLayout(message);
  assert.equal(layout.cleanedText, cleanedText);
  assert.equal(layout.cleanedBytes, Buffer.byteLength(cleanedText));
  assert.equal(layout.altered, true);
  assert.deepEqual(layout.lines, [cleanedText]);
});

test("layout wraps at the last space or the column limit and preserves explicit blank lines", () => {
  const message = "x".repeat(30) + "   end\n\n" + "y".repeat(33) + "\n";
  const result = previewLayout(message);
  assert.deepEqual(result.lines, ["x".repeat(30) + "  ", "end", "", "y".repeat(32), "y"]);
  assert.equal(result.altered, false);
  assert.equal(result.estimatedHeaderLines, 1);
  assert.equal(result.feedLines, 1);
  assert.equal(result.estimatedTotalLines, 7);
  assert.equal(result.estimatedPaperMm, 28);
  assert.equal(result.paperEstimateIsMinimum, false);
  assert.deepEqual(previewLayout("z".repeat(32) + " next").lines, ["z".repeat(32), "next"]);
  assert.deepEqual(previewLayout("z".repeat(32) + "  ").lines, ["z".repeat(32)]);
  assert.deepEqual(previewLayout("\n\n").lines, ["", ""]);
});

test("MQTT paper estimate includes heading, separator and sender wrapping when known", () => {
  const minimum = previewLayout("Message", { route: "mqtt" });
  assert.equal(minimum.estimatedHeaderLines, 3);
  assert.equal(minimum.estimatedTotalLines, 5);
  assert.equal(minimum.estimatedPaperMm, 20);
  assert.equal(minimum.paperEstimateIsMinimum, true);

  const known = previewLayout("Message", { route: "mqtt", sender: "x".repeat(33) });
  assert.equal(known.estimatedHeaderLines, 5);
  assert.equal(known.estimatedTotalLines, 7);
  assert.equal(known.paperEstimateIsMinimum, false);
});

test("remote attribution survives a blank or unprintable owner", () => {
  const fallback = "MESSAGE from remote [unidentified]";
  for (const sender of ["", "  ", "\r\n\t", "\u200b"]) {
    const layout = previewLayout("Thanks!", { route: "mqtt", sender });
    assert.equal(layout.remoteHeading, fallback);
    assert.equal(layout.estimatedHeaderLines, 4);
  }
  assert.equal(previewLayout("Thanks!", { route: "mqtt" }).unnamedRemoteHeading, fallback);
  assert.equal(previewLayout("Thanks!", { route: "mqtt", sender: " Andy\n" }).remoteHeading, "MESSAGE from Andy");
  assert.equal(previewLayout("Thanks!").remoteHeading, undefined);
});
