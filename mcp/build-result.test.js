import test from "node:test";
import assert from "node:assert/strict";
import { runBuildResult } from "./build-result.js";

const input = { project: "Scribe Evolution", runId: "ci/job-42/1", result: "passed" };
const expectedText = "BUILD PASSED\nProject: Scribe Evolution\nRun: ci/job-42/1";
const send = { ...input, send: true, printerId: "abcd1234" };
const tracked = { device: { printerId: "abcd1234", printTracking: true, maxCharacters: 1000 } };

function setup() {
  const calls = [];
  const state = { config: tracked, status: [404, { error: "Unknown or expired print request" }], post: 200 };
  const deps = {
    url: "http://scribe-demo.local",
    wait: async ms => calls.push(ms),
    fetchBoard: async (url, request) => {
      assert.equal(url.origin, "http://scribe-demo.local");
      assert.equal(request.headers["X-Scribe-Request"], "1");
      assert.equal(request.redirect, "error");
      calls.push([request.method, url.pathname + url.search,
        request.body === undefined ? undefined : JSON.parse(request.body)]);
      if (url.pathname === "/api/capabilities") {
        return state.legacy
          ? Response.json({ error: "Not found" }, { status: 404 })
          : Response.json(state.config);
      }
      if (url.pathname === "/api/config") return Response.json(state.config);
      if (url.pathname === "/api/print-status") {
        state.onStatus?.();
        return Response.json(state.status[1], { status: state.status[0] });
      }
      assert.equal(url.pathname, "/api/print-local");
      if (state.post instanceof Error) throw state.post;
      return new Response(null, { status: state.post });
    }
  };
  return { calls, state, deps };
}

test("default preview uses exact explicit fields and never talks to a board", async () => {
  const { calls, deps } = setup();
  assert.deepEqual(await runBuildResult(input, deps), { state: "preview", message: expectedText });
  for (const fields of [
    { project: "Injected\nline" }, { project: "\u001b@reset" }, { project: "î".repeat(100) },
    { runId: "" }, { runId: "CI\nrun" }, { result: "success" }
  ]) await assert.rejects(runBuildResult({ ...input, ...fields }, deps));
  assert.deepEqual(calls, []);
});

test("verified tracked sends reuse a deterministic run ID without waiting between unmetered reads", async () => {
  const { calls, state, deps } = setup();
  const result = await runBuildResult(send, deps);
  assert.equal(result.state, "queued");
  assert.equal(result.deliveryConfirmed, false);
  assert.equal(result.existing, false);
  assert.match(result.requestId, /^[a-f0-9]{8}-[a-f0-9]{4}-8[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/);
  assert.deepEqual(calls, [
    ["GET", "/api/capabilities", undefined],
    ["GET", "/api/print-status?id=" + result.requestId, undefined],
    ["POST", "/api/print-local", { message: expectedText, requestId: result.requestId }]
  ]);
  state.status = [200, { state: "sent" }];
  calls.length = 0;
  const duplicate = await runBuildResult({ ...send, result: "failed" }, deps);
  assert.deepEqual(duplicate, { state: "sent", requestId: result.requestId, existing: true, deliveryConfirmed: false });
  assert.equal(calls.some(call => call[0] === "POST"), false);
});

test("legacy sends keep the required spacing around the metered config read", async () => {
  const { calls, state, deps } = setup();
  let time = 0;
  state.legacy = true;
  state.onStatus = () => { time += 30; };

  const result = await runBuildResult(send, { ...deps, now: () => time });

  assert.deepEqual(calls, [
    ["GET", "/api/capabilities", undefined], 120,
    ["GET", "/api/config", undefined],
    ["GET", "/api/print-status?id=" + result.requestId, undefined], 90,
    ["POST", "/api/print-local", { message: expectedText, requestId: result.requestId }]
  ]);
});

test("missing opt-in details, wrong board and missing tracking all prevent sends", async () => {
  const { calls, state, deps } = setup();
  await assert.rejects(runBuildResult({ ...send, printerId: undefined }, deps), /expected --printer-id/);
  await assert.rejects(runBuildResult(send, { ...deps, url: "http://scribe-demo.local/path" }), /printer origin/);
  assert.deepEqual(calls, []);
  await assert.rejects(runBuildResult({ ...send, printerId: "a1b2" }, deps), /board ID differs/);
  state.config = { device: { ...tracked.device, printTracking: false } };
  await assert.rejects(runBuildResult(send, deps), /advertise print tracking/);
  state.config = { device: { ...tracked.device, maxCharacters: 1 } };
  await assert.rejects(runBuildResult(send, deps), /message limit/);
  state.config = tracked;
  state.status = [404, { error: "Not Found" }];
  await assert.rejects(runBuildResult(send, deps), /verify print tracking/);
  assert.equal(calls.some(call => call[0] === "POST"), false);
});

test("an uncertain network outcome returns its receipt ID after a single write attempt", async () => {
  const { calls, state, deps } = setup();
  state.post = Error("private transport detail");
  await assert.rejects(runBuildResult(send, deps), error => {
    const posts = calls.filter(call => call[0] === "POST");
    assert.equal(posts.length, 1);
    assert.match(error.message, /outcome unknown/);
    assert.ok(error.message.includes(posts[0][2].requestId));
    assert.doesNotMatch(error.message, /private transport detail/);
    return true;
  });
});
