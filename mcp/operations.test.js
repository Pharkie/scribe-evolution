import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { registerOperations } from "./operations.js";

class Refusal extends Error {}

function setup(grants, respond) {
  const registry = new Map();
  const calls = [];
  registerOperations((name, description, schema, run, readOnly = true) => {
    registry.set(name, { schema, run, readOnly });
  }, async (path, payload) => {
    calls.push([path, payload]);
    return respond(path, payload);
  }, new Set(grants), Refusal);
  async function call(name, args = {}) {
    const { schema, run } = registry.get(name);
    return run(schema.parse(args));
  }
  return { registry, calls, call };
}

test("every firmware API route has documented MCP coverage or an owner exception", () => {
  const firmware = readFileSync(new URL("../src/web/web_server.cpp", import.meta.url), "utf8");
  const registered = new Set();
  for (const [, literal, method] of firmware.matchAll(
    /\bserver\.on\s*\(\s*("(?:\\.|[^"\\])*")\s*,\s*HTTP_(\w+)/g
  )) {
    const path = JSON.parse(literal).replaceAll("\\/", "/");
    if (!/^\^?\/api\//.test(path)) continue;
    const content = path.match(/^\^\/api\/content\/\(([\w|-]+)\)\$$/);
    if (content) {
      for (const type of content[1].split("|")) registered.add(method + " /api/content/" + type);
    } else if (path === "^/api/jobs/([0-9]{1,10})$") {
      registered.add(method + " /api/jobs/{id}");
    } else if (path === "^/api/memo/([1-4])$") {
      registered.add(method + " /api/memo/{1-4}");
    } else {
      registered.add(method + " " + path);
    }
  }

  const checklist = readFileSync(new URL("./operations.md", import.meta.url), "utf8");
  const documented = [...checklist.matchAll(/^\| `([A-Z]+ \/api\/[^\s`]+)` \| \S.* \|$/gm)]
    .map(([, route]) => route);
  assert.equal(new Set(documented).size, documented.length, "Duplicate checklist entries");
  assert.deepEqual([...registered].sort(), documented.sort());
});

test("operations register only under their grants", () => {
  for (const [grants, names] of [
    [[], []],
    [["paid"], []],
    [["memos"], ["read_memos", "read_memo", "preview_memo_edit", "apply_memo_edit"]],
    [["content"], ["generate_content"]],
    [["content", "paid"], ["generate_content"]],
    [["leds"], ["led_feedback", "led_signal", "leds_off"]]
  ]) {
    const { registry } = setup(grants);
    assert.deepEqual([...registry.keys()], names);
    for (const [name, { readOnly }] of registry)
      assert.equal(readOnly, /^(read_|preview_)/.test(name));
  }
});

function memoBoard() {
  const template = { memo1: "Original {time}", memo2: "Keep", memo3: "", memo4: "" };
  const device = { printerId: "printer-1", settingsRevision: "boot-1", memoRevisionChecks: true };
  const mock = setup(["memos"], (path, payload) => {
    if (path === "config") return { device: { ...device } };
    if (path === "memo/1") return { header: "MEMO 1", body: "Original 12:30" };
    assert.equal(path, "memos");
    if (payload === undefined) return { ...template };
    assert.equal(payload.ifSettingsRevision, device.settingsRevision);
    assert.deepEqual(Object.keys(payload), ["ifSettingsRevision", "memo1"]);
    template.memo1 = payload.memo1;
    device.settingsRevision = "boot-2";
  });
  return { ...mock, template, device };
}

test("memo reads distinguish templates from expanded text and a preview clears only one memo", async () => {
  const { call, calls, template } = memoBoard();
  assert.deepEqual(await call("read_memos"), template);
  assert.deepEqual(await call("read_memo", { memo: 1 }), { header: "MEMO 1", body: "Original 12:30" });
  const preview = await call("preview_memo_edit", { memo: 1, template: "" });
  assert.equal(preview.before, "Original {time}");
  assert.equal(preview.after, "");
  assert.equal(preview.printerId, "printer-1");
  assert.equal(preview.expiresInSeconds, 120);
  assert.equal(calls.filter(([, payload]) => payload !== undefined).length, 0);

  const args = { previewId: preview.previewId };
  const [first, second] = await Promise.allSettled([
    call("apply_memo_edit", args), call("apply_memo_edit", args)
  ]);
  assert.deepEqual(first.value, { state: "saved", printerId: "printer-1", memo: 1, template: "" });
  assert.match(second.reason.message, /consumed/);
  assert.deepEqual(template, { memo1: "", memo2: "Keep", memo3: "", memo4: "" });
  assert.deepEqual(calls.filter(([, payload]) => payload !== undefined), [
    ["memos", { ifSettingsRevision: "boot-1", memo1: "" }]
  ]);
});

test("memo saves reject stale previews, legacy firmware and invalid UTF-8 byte lengths", async () => {
  const { call, calls, device } = memoBoard();
  const preview = await call("preview_memo_edit", { memo: 1, template: "Changed" });
  device.settingsRevision = "boot-2";
  const args = { previewId: preview.previewId };
  await assert.rejects(call("apply_memo_edit", args), /settings changed/);
  await assert.rejects(call("apply_memo_edit", args), /consumed/);
  device.memoRevisionChecks = false;
  await assert.rejects(call("preview_memo_edit", { memo: 1, template: "Changed" }), /conditional memo saves/);
  const callCount = calls.length;
  await assert.rejects(call("preview_memo_edit", { memo: 1, template: "é".repeat(251) }));
  await assert.rejects(call("preview_memo_edit", { memo: 1, template: "NUL\0" }));
  await assert.rejects(call("read_memo", { memo: 5 }));
  assert.equal(calls.length, callCount);
  assert.equal(calls.filter(([, payload]) => payload !== undefined).length, 0);
});

test("generation returns text and supports only the documented generation inputs", async () => {
  const { call, calls } = setup(["content"], path => {
    if (path.startsWith("content/")) return { job: 3 };
    assert.equal(path, "jobs/3");
    return { state: "done", header: "TITLE", body: "Text for review" };
  });
  const types = ["riddle", "joke", "quote", "quiz", "news", "poke"];
  for (const type of types) {
    assert.deepEqual(await call("generate_content", { type }), { type, header: "TITLE", body: "Text for review" });
  }
  await assert.rejects(call("generate_content", { type: "user-message" }));
  await assert.rejects(call("generate_content", { type: "unbidden-ink" }));
  await assert.rejects(call("generate_content", { type: "joke", target: "local" }));
  assert.deepEqual(calls, types.flatMap(type => [
    ["content/" + type, {}], ["jobs/3", undefined]
  ]));
});

test("polls a pending content job and submits it only once if it fails", async () => {
  let polls = 0;
  const { call, calls } = setup(["content"], path => {
    if (path === "content/joke") return { job: 3 };
    if (++polls === 1) return { state: "pending" };
    return { state: "failed", error: "Provider rejected the request" };
  });
  await assert.rejects(call("generate_content", { type: "joke" }), /could not generate joke content \(job 3\)/);
  assert.deepEqual(calls, [["content/joke", {}], ["jobs/3", undefined], ["jobs/3", undefined]]);
});

test("LED signals preview only, without button or print requests", async () => {
  const { call, calls } = setup(["leds"], () => {});
  for (const signal of ["A", "B", "C", "D", "printing", "paper", "fault"]) {
    assert.deepEqual(await call("led_signal", { signal }), { state: "started", signal });
    assert.deepEqual(calls.pop(), ["leds/test", signal.length === 1 ? { effect: "journey", region: signal } : { effect: signal }]);
  }
  await assert.rejects(call("led_signal", { signal: "invalid" }));
  await assert.rejects(call("led_signal", { signal: "A", cycles: 0 }));
  assert.deepEqual(calls, []);
});

test("LED tools permit only a one-cycle preset and an explicit stop", async () => {
  const { call, calls } = setup(["leds"], () => {});
  await assert.rejects(call("led_feedback", { effect: "custom" }));
  await assert.rejects(call("led_feedback", { effect: "pulse", region: "outside" }));
  assert.deepEqual(await call("led_feedback", { effect: "pulse", region: "S" }),
    { state: "started", effect: "pulse", region: "S", cycles: 1 });
  assert.deepEqual(calls.pop(), ["leds/test", { effect: "pulse", cycles: 1, region: "S" }]);
  await assert.rejects(call("led_feedback", { effect: "pulse", cycles: 0 }));
  assert.deepEqual(await call("led_feedback", { effect: "knight_rider" }),
    { state: "started", effect: "knight_rider", cycles: 1 });
  assert.deepEqual(await call("leds_off"), { state: "off" });
  assert.deepEqual(calls, [["leds/test", { effect: "knight_rider", cycles: 1 }], ["leds/off", {}]]);
});

test("a lost job poll reports the accepted job without retrying generation", async () => {
  const { call, calls } = setup(["content"], path => {
    if (path === "content/joke") return { job: 3 };
    throw new Refusal("Cannot read board. Nothing sent.");
  });
  await assert.rejects(call("generate_content", { type: "joke" }), /job 3.*may still complete/);
  assert.deepEqual(calls, [["content/joke", {}], ["jobs/3", undefined]]);
});
