import test from "node:test";
import assert from "node:assert/strict";
import { createListener } from "./listener.js";

function setup() {
  const state = {
    clock: 1_000, printerId: "db42", bootId: "one", sequence: 0, uptimeMs: 1_000, events: [],
    paused: false, text: "Agenda\nWeather", posts: [], fail: false, offline: false
  };
  const config = { printerId: "db42", button: 1, press: "long", expiresAt: 50_000, cooldownMs: 5_000 };
  const create = () => createListener(config, {
    now: () => state.clock,
    isPaused: async () => state.paused,
    readBriefing: async () => state.text,
    poll: async () => {
      if (state.offline) throw Error();
      return structuredClone(state);
    },
    print: async payload => {
      state.posts.push(payload);
      if (state.fail) throw Error();
    }
  });
  const emit = (fields = {}) => {
    state.clock += 2_000;
    state.uptimeMs += 2_000;
    state.events.push({ sequence: ++state.sequence, button: 1, press: "long", uptimeMs: state.uptimeMs, ...fields });
  };
  return { state, config, create, tick: create(), emit };
}

test("baseline ignores existing presses and one matching event queues one exact local briefing", async () => {
  const { state, tick, emit } = setup();
  emit();
  assert.equal(await tick(), "baseline");
  emit({ press: "short" });
  assert.equal(await tick(), "other-button");
  emit();
  assert.equal(await tick(), "queued");
  assert.equal(await tick(), "idle");
  assert.equal(state.posts.length, 1);
  assert.equal(state.posts[0].message, state.text);
  assert.match(state.posts[0].requestId, /^[a-f0-9]{8}-[a-f0-9]{4}-8[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/);
});

test("expired, paused and invalid briefings cannot cause a print", async () => {
  const { state, config, tick, emit } = setup();
  await tick();
  state.paused = true;
  emit();
  assert.equal(await tick(), "paused");
  state.paused = false;
  assert.equal(await tick(), "idle");
  for (const text of ["", "é".repeat(501), "\u001b@"]) {
    emit();
    state.text = text;
    assert.equal(await tick(), "invalid-briefing");
  }
  emit();
  state.text = "First";
  state.clock = config.expiresAt;
  assert.equal(await tick(), "expired");
  assert.deepEqual(state.posts, []);
});

test("drops backlog, stale events, wrong boards and reboot or reconnect batches", async () => {
  const { state, tick, emit } = setup();
  await tick();
  emit();
  emit();
  assert.equal(await tick(), "backlog");
  assert.equal(await tick(), "idle");
  emit({ uptimeMs: 0 });
  assert.equal(await tick(), "stale");
  emit();
  state.offline = true;
  assert.equal(await tick(), "offline");
  state.offline = false;
  assert.equal(await tick(), "baseline");
  state.printerId = "a000";
  emit();
  assert.equal(await tick(), "wrong-board");
  state.printerId = "db42";
  assert.equal(await tick(), "baseline");
  state.bootId = "two";
  state.sequence = 0;
  state.events = [];
  emit();
  assert.equal(await tick(), "baseline");
  assert.deepEqual(state.posts, []);
  emit();
  assert.equal(await tick(), "queued");
});

test("fails once, avoids a cooldown burst and derives the same ID from the same event", async () => {
  const { state, create, tick, emit } = setup();
  const otherTick = create();
  await tick();
  await otherTick();
  emit();
  state.fail = true;
  assert.equal(await tick(), "print-failed");
  assert.equal(await tick(), "idle");
  assert.equal(await otherTick(), "print-failed");
  assert.equal(state.posts[0].requestId, state.posts[1].requestId);
  emit();
  assert.equal(await tick(), "cooldown");
  state.fail = false;
  state.clock += 5_000;
  emit();
  assert.equal(await tick(), "queued");
  assert.notEqual(state.posts[0].requestId, state.posts[2].requestId);
});
