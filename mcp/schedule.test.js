import test from "node:test";
import assert from "node:assert/strict";
import { interval, runSchedule } from "./schedule.js";
import { startVirtualPrinter } from "./virtual.js";

const hour = 3600000;

async function fixture(t) {
  const board = await startVirtualPrinter();
  t.after(() => board.close());
  let clock = 0;
  const history = [];
  const session = {
    profile: { url: board.url, printerId: "abc1", grants: ["local"] },
    current: () => true, record: (...event) => history.push(event)
  };
  const options = {
    session, mode: "six-hour", now: () => clock, wait: async ms => { clock += ms; },
    report: () => {}, until: 13 * hour, generate: async () => "Slip at " + clock / hour
  };
  return { board, history, session, options };
}

test("random delays include both endpoints and draw afresh after each slip", async t => {
  const { board, options } = await fixture(t);
  const draws = [120, 240, 120];
  await runSchedule({ ...options, mode: "random", until: 8 * hour, draw: (low, high) => {
    assert.deepEqual([low, high], [120, 241]);
    return draws.shift();
  } });
  assert.deepEqual(board.slips.map(s => s.message), ["Slip at 2", "Slip at 6"]);
  assert.throws(() => interval("unknown"));
});

test("six-hour host run sends only finished local text and records no content", async t => {
  const { board, history, options } = await fixture(t);
  await runSchedule(options);
  assert.deepEqual(board.slips.map(s => [s.route, s.message]), [["local", "Slip at 6"], ["local", "Slip at 12"]]);
  assert.notEqual(board.slips[0].requestId, board.slips[1].requestId);
  assert.deepEqual(history, Array(2).fill(["scheduled_print", "queued"]));
});

test("wrong board, absent grant and revocation during generation prevent sending", async t => {
  const { board, session, options } = await fixture(t);
  session.profile.grants = [];
  await assert.rejects(runSchedule(options), /disabled/);
  session.profile.grants.push("local");
  session.profile.printerId = "def2";
  await assert.rejects(runSchedule(options), /identity/);
  session.profile.printerId = "abc1";
  await runSchedule({ ...options, generate: async () => { session.current = () => false; return "cancel"; } });
  assert.equal(board.slips.length, 0);
});

test("a sleeping host skips missed slots and never catches up with a burst", async t => {
  const { board, options } = await fixture(t);
  let wake = 0;
  await runSchedule({ ...options, now: () => wake, wait: async () => { wake += 7 * hour; } });
  assert.equal(board.slips.length, 0);
});

test("invalid generated text never reaches the printer", async t => {
  const { board, options } = await fixture(t);
  await assert.rejects(runSchedule({ ...options, generate: async () => "x".repeat(1001) }), /Invalid slip/);
  assert.equal(board.slips.length, 0);
});
