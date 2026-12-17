import assert from "node:assert/strict";
import test from "node:test";
import { checkButton } from "./button-check.js";
import { startVirtualPrinter } from "./virtual.js";

const input = {
  url: "http://127.0.0.1:7382", printerId: "abc1", button: 2, press: "long", timeoutMs: 1000
};
const event = { sequence: 1, button: 2, press: "long", uptimeMs: 20 };

function setup() {
  const config = {
    device: { printerId: "abc1" }, buttons: { button2: { longAction: "AGENT_EVENT", longMqttTopic: "" } }
  };
  const board = { printerId: "abc1", bootId: "one", sequence: 0, uptimeMs: 10, events: [] };
  const requests = [];
  const deps = {
    pollMs: 1,
    fetchBoard: async (url, options) => {
      assert.equal(url.origin, input.url);
      assert.equal(options.method, "GET");
      assert.equal(options.headers["X-Scribe-Request"], "1");
      assert.equal(options.redirect, "error");
      requests.push(url.pathname);
      if (url.pathname === "/api/config") return Response.json(config);
      assert.equal(url.pathname, "/api/events");
      return Response.json(board);
    }
  };
  return { board, config, requests, deps };
}

test("a virtual button runs through the HTTP check and produces exactly one local sample slip", async t => {
  const board = await startVirtualPrinter({ onSlip: () => assert.fail("Device-side print requested") });
  t.after(() => board.close());
  assert.equal(board.press(2, "long"), true);
  const methods = [];
  const result = await checkButton({ ...input, url: board.url }, {
    pollMs: 1,
    fetchBoard: (url, options) => {
      methods.push(options.method);
      return fetch(url, options);
    },
    onReady() {
      assert.equal(board.press(2, "long"), true);
    }
  });
  assert.equal(result.event.sequence, 2);
  assert.equal(result.slips.length, 1);
  assert.match(result.slips[0], /Example slip/);
  assert.ok(methods.length >= 5);
  assert.ok(methods.every(method => method === "GET"));
  assert.deepEqual(board.slips, []);
});

test("old events and newly arriving gestures on other buttons time out", async () => {
  const { board, deps, requests } = setup();
  Object.assign(board, { sequence: 1, uptimeMs: 25, events: [event] });
  await assert.rejects(checkButton({ ...input, timeoutMs: 100 }, {
    ...deps,
    onReady() {
      Object.assign(board, {
        sequence: 3, uptimeMs: 35, events: [
          event,
          { ...event, sequence: 2, uptimeMs: 30, button: 1 },
          { ...event, sequence: 3, uptimeMs: 31, press: "short" }
        ]
      });
    }
  }), /Timed out/);
  assert.ok(requests.filter(path => path === "/api/events").length > 1);
});

test("check refuses the wrong printer, action or nonempty MQTT topic before prompting", async () => {
  const { config, deps, requests } = setup();
  const options = { ...deps, onReady: () => assert.fail("Prompted with invalid binding") };
  await assert.rejects(checkButton({ ...input, printerId: "abc2" }, options), /printer ID differs/);
  config.buttons.button2.longAction = "MEMO1";
  await assert.rejects(checkButton(input, options), /Agent event/);
  config.buttons.button2.longAction = "AGENT_EVENT";
  config.buttons.button2.longMqttTopic = "example/topic";
  await assert.rejects(checkButton(input, options), /MQTT topic blank/);
  assert.deepEqual(requests, Array(3).fill("/api/config"));
});

test("a new boot rejects an otherwise matching gesture", async () => {
  const { board, deps } = setup();
  await assert.rejects(checkButton(input, {
    ...deps,
    onReady() {
      Object.assign(board, { bootId: "two", sequence: 1, uptimeMs: 25, events: [event] });
    }
  }), /board restarted/);
});

test("reboot during the final binding recheck fails closed", async () => {
  const { board, deps, requests } = setup();
  await assert.rejects(checkButton(input, {
    ...deps,
    async fetchBoard(url, options) {
      if (requests.length === 3) board.bootId = "two";
      return deps.fetchBoard(url, options);
    },
    onReady() {
      Object.assign(board, { sequence: 1, uptimeMs: 25, events: [event] });
    }
  }), /board restarted/);
});

test("an event overlapping the preceding snapshot still qualifies after the baseline", async () => {
  const { board, deps, requests } = setup();
  const result = await checkButton(input, {
    ...deps,
    async fetchBoard(url, options) {
      if (requests.length === 2) board.uptimeMs = 21;
      if (requests.length === 3)
        Object.assign(board, { sequence: 1, uptimeMs: 25, events: [event] });
      return deps.fetchBoard(url, options);
    }
  });
  assert.deepEqual(result.event, event);
  assert.equal(result.slips.length, 1);
});

test("two matching events for a single prompted gesture fail verification", async () => {
  const { board, deps } = setup();
  await assert.rejects(checkButton(input, {
    ...deps,
    onReady() {
      Object.assign(board, { sequence: 2, uptimeMs: 25, events: [
        event, { ...event, sequence: 2, uptimeMs: 23 }
      ] });
    }
  }), /More than one matching button event/);
});

test("a second matching event arriving during the final binding recheck fails verification", async () => {
  const { board, deps, requests } = setup();
  await assert.rejects(checkButton(input, {
    ...deps,
    async fetchBoard(url, options) {
      if (requests.length === 4)
        Object.assign(board, { sequence: 2, uptimeMs: 30, events: [
          event, { ...event, sequence: 2, uptimeMs: 28 }
        ] });
      return deps.fetchBoard(url, options);
    },
    onReady() {
      Object.assign(board, { sequence: 1, uptimeMs: 25, events: [event] });
    }
  }), /More than one matching button event/);
});

test("an event history gap prevents verifying the number of matching events", async () => {
  const { board, deps } = setup();
  await assert.rejects(checkButton(input, {
    ...deps,
    onReady() {
      Object.assign(board, { sequence: 2, uptimeMs: 25, events: [{ ...event, sequence: 2 }] });
    }
  }), /event history has a gap/);
});
