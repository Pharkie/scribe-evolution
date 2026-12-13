import test from "node:test";
import assert from "node:assert/strict";
import { mkdtemp, rm, writeFile, stat } from "node:fs/promises";
import { join } from "node:path";
import { tmpdir } from "node:os";
import { composeBriefing, generateBriefing, sourceFromEnv, validBriefing } from "./briefing.js";
import { createListener } from "./listener.js";

const at = (hour, day = 4) => new Date(2026, 5, day, hour).toISOString();
const sample = {
  updatedAt: at(9), weather: "Rain expected at noon",
  calendar: [
    { start: at(12), title: "Lunch" }, { start: at(10), title: "Review" },
    { start: at(8), title: "Earlier" }, { start: at(9, 5), title: "Tomorrow" }
  ],
  tasks: [{ title: "Finished", done: true }, { title: "Book tickets", done: false }]
};

test("fresh briefing orders today's remaining meetings and removes completed tasks", () => {
  const result = composeBriefing(sample, new Date(at(9)));
  assert.match(result, /Rain expected at noon\n\nComing up\n10:00 Review\n12:00 Lunch\n\nTo do\n\[ \] Book tickets$/);
  assert.doesNotMatch(result, /Earlier|Tomorrow|Finished/);
  assert.throws(() => composeBriefing(sample, new Date(at(11))));
  assert.throws(() => composeBriefing(sample, new Date(at(8))));
  assert.throws(() => composeBriefing({ ...sample, weather: "Bad\x1b" }, new Date(at(9))));
});

test("long multibyte input still fits a single slip", () => {
  const title = "旅".repeat(150);
  const result = composeBriefing({ ...sample, weather: title,
    calendar: Array(4).fill({ start: at(10), title }),
    tasks: Array(4).fill({ title, done: false })
  }, new Date(at(9)));
  assert.ok(validBriefing(result));
  assert.equal(result.split("10:00").length, 4);
  assert.equal(result.split("[ ]").length, 4);
});

test("the source is reread for each request and has no stale text fallback", async t => {
  const dir = await mkdtemp(join(tmpdir(), "briefing-test-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const path = join(dir, "today.json");
  const source = sourceFromEnv({ SCRIBE_LISTENER_SOURCES: path });
  for (const weather of ["Clear", "Thunder"]) {
    await writeFile(path, JSON.stringify({ ...sample, updatedAt: new Date().toISOString(), weather }));
    assert.ok((await generateBriefing(source)).includes(weather));
  }
  await writeFile(path, "broken");
  await assert.rejects(generateBriefing(source));
  await writeFile(path, "Hello");
  assert.equal(await generateBriefing(sourceFromEnv({ SCRIBE_LISTENER_BRIEFING: path })), "Hello");
});

test("only one configured source can run and a Shortcut needs separate approval", () => {
  const env = { SCRIBE_LISTENER_SHORTCUT: "Morning slip" };
  assert.throws(() => sourceFromEnv(env));
  env.SCRIBE_ALLOW_SHORTCUT = "1";
  assert.throws(() => sourceFromEnv({ ...env, SCRIBE_LISTENER_BRIEFING: "/tmp/other" }));
  assert.throws(() => sourceFromEnv({ ...env, SCRIBE_LISTENER_SHORTCUT: "--help" }));
  assert.throws(() => sourceFromEnv({ SCRIBE_LISTENER_SOURCES: "relative" }));
  assert.throws(() => sourceFromEnv({ SCRIBE_LISTENER_SOURCES: "/tmp/a", SCRIBE_LISTENER_PAUSE_FILE: "/tmp/a" }));
  assert.equal(sourceFromEnv(env).value, "Morning slip");
});

test("Shortcut gets only trusted arguments, returns plain text and leaves no file", async () => {
  const source = { kind: "shortcut", value: "Morning slip" };
  let output;
  const result = await generateBriefing(source, async (exe, args, options) => {
    assert.equal(exe, "/usr/bin/shortcuts");
    output = args[3];
    assert.deepEqual(args, ["run", source.value, "--output-path", output, "--output-type", "public.plain-text"]);
    assert.equal(options.timeout, 30_000);
    await writeFile(output, "Bring an umbrella.\r\n");
  });
  assert.equal(result, "Bring an umbrella.\n");
  await assert.rejects(stat(output), { code: "ENOENT" });
  await assert.rejects(generateBriefing(source, async (_, args) => {
    output = args[3];
    await writeFile(output, "a".repeat(1001));
  }));
  await assert.rejects(stat(output), { code: "ENOENT" });
});

test("a real listener tick calls only the approved routine and checks identity after generation", async () => {
  const board = { printerId: "abc", bootId: "one", sequence: 0, events: [], uptimeMs: 500 };
  const config = { printerId: "abc", source: { kind: "shortcut" }, expiresAt: 60000,
    button: 2, press: "long", cooldownMs: 5000 };
  let clock = 1000;
  let calls = 0;
  const posts = [];
  const tick = createListener(config, {
    now: () => clock, poll: async () => board, isPaused: async () => false,
    readBriefing: async (...args) => {
      assert.deepEqual(args, []);
      if (++calls === 2) board.bootId = "two";
      return "Current briefing " + calls;
    },
    print: async payload => posts.push(payload)
  });
  function press() {
    board.events = [{ button: 2, press: "long", sequence: ++board.sequence,
      uptimeMs: 500, command: "untrusted" }];
  }
  assert.equal(await tick(), "baseline");
  press();
  assert.equal(await tick(), "queued");
  assert.equal(posts[0].message, "Current briefing 1");
  press();
  assert.equal(await tick(), "cooldown");
  clock += 6000;
  press();
  assert.equal(await tick(), "board-changed");
  assert.equal(posts.length, 1);
  assert.equal(calls, 2);
});
