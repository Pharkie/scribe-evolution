import test from "node:test";
import assert from "node:assert/strict";
import { registerSettings } from "./settings.js";

class Refusal extends Error {}

function setup(allow = ["settings"]) {
  const board = {
    device: {
      printerId: "db42", settingsRevision: "0000000000000001",
      owner: "private owner", wifi: { password: "private WiFi password" }
    },
    leds: { brightness: 40, pin: 5 },
    mqtt: { server: "private hostname", password: "private broker password" },
    unbiddenInk: { chatgptApiToken: "private API token", prompt: "private prompt" },
    buttons: Object.fromEntries([1, 2, 3, 4].map(number => ["button" + number, {
      gpio: number, shortAction: "JOKE", longAction: "", shortLedEffect: "pulse", longLedEffect: "none",
      shortMqttTopic: "", longMqttTopic: ""
    }]))
  };
  const posts = [];
  const registry = new Map();
  const hooks = {};
  let revision = 1;
  const api = async (path, payload) => {
    assert.equal(path, "config");
    if (payload === undefined) return structuredClone(board);

    posts.push(payload);
    hooks.beforePost?.();
    if (payload.ifSettingsRevision !== board.device.settingsRevision)
      throw new Refusal("Board refused (409): Settings revision changed");
    if (payload.leds) Object.assign(board.leds, payload.leds);
    for (const [button, changes] of Object.entries(payload.buttons ?? {})) Object.assign(board.buttons[button], changes);
    board.device.settingsRevision = (++revision).toString(16).padStart(16, "0");
  };
  registerSettings((name, description, schema, run, readOnly = true) =>
    registry.set(name, { schema, run, readOnly }), api, new Set(allow), Refusal);
  const call = async (name, args) => {
    const { schema, run } = registry.get(name);
    return run(schema.parse(args));
  };
  return { registry, board, posts, hooks, call };
}

test("settings require their own grant and expose only redacted binding data", async () => {
  assert.equal(setup(["local", "mqtt"]).registry.size, 0);
  const { board, call, posts, registry } = setup();
  assert.equal(registry.get("apply_settings").readOnly, false);
  assert.equal(registry.get("undo_settings").readOnly, false);
  board.buttons.button3.longMqttTopic = "private topic";
  board.buttons.button3.longAction = "UNBIDDEN_INK";
  const result = await call("read_settings", {});
  assert.deepEqual(Object.keys(result), ["printerId", "brightness", "bindings"]);
  assert.deepEqual(result.bindings.map(({ button, press }) => [button, press]),
    [1, 2, 3, 4].flatMap(button => [[button, "short"], [button, "long"]]));
  assert.deepEqual(result.bindings[5], {
    button: 3, press: "long", action: "UNBIDDEN_INK", effect: "none", mqttConfigured: true
  });
  assert.doesNotMatch(JSON.stringify(result), /private|gpio|settingsRevision/);
  assert.deepEqual(posts, []);
});

test("preview shows exact changes, then one compare-and-save and one undo restore the binding", async () => {
  const { board, call, posts } = setup();
  const preview = await call("preview_settings", { binding: { button: 1, press: "short", action: "MEMO2", effect: "twinkle" } });
  assert.deepEqual(preview.before, { action: "JOKE", effect: "pulse", mqttConfigured: false });
  assert.deepEqual(preview.after, { action: "MEMO2", effect: "twinkle", mqttConfigured: false });
  assert.deepEqual(posts, []);
  const attempts = await Promise.allSettled([
    call("apply_settings", { previewId: preview.previewId }),
    call("apply_settings", { previewId: preview.previewId })
  ]);
  assert.equal(attempts.filter(r => r.status === "fulfilled").length, 1);
  const { undoId } = attempts.find(r => r.status === "fulfilled").value;

  await call("undo_settings", { undoId });
  await assert.rejects(call("undo_settings", { undoId }), /consumed/);
  assert.deepEqual(posts, [
    { ifSettingsRevision: "0000000000000001", buttons: { button1: { shortAction: "MEMO2", shortLedEffect: "twinkle" } } },
    { ifSettingsRevision: "0000000000000002", buttons: { button1: { shortAction: "JOKE", shortLedEffect: "pulse" } } }
  ]);
  assert.equal(board.buttons.button1.shortAction, "JOKE");
  assert.equal(board.buttons.button1.shortLedEffect, "pulse");
});

test("only allowlisted fields and reversible local bindings may be previewed", async () => {
  const { board, call, posts } = setup();
  const binding = { button: 3, press: "long" };
  for (const args of [
    { binding: { ...binding, action: "UNBIDDEN_INK" } },
    { binding: { ...binding, effect: "none", mqttTopic: "remote" } },
    { binding: { ...binding, effect: "Remote command" } },
    { binding },
    { brightness: 0 },
    { brightness: 256 },
    { brightness: 127.5 },
    { brightness: 40 },
    { brightness: 70, binding: { ...binding, action: "POKE" } },
    { mqtt: { enabled: true } }
  ]) await assert.rejects(call("preview_settings", args));
  board.buttons.button3.longMqttTopic = "private topic";
  await assert.rejects(call("preview_settings", { binding: { ...binding, action: "POKE" } }), /MQTT destination/);
  board.buttons.button3.longMqttTopic = "";
  board.buttons.button3.longAction = "UNBIDDEN_INK";
  await assert.rejects(call("preview_settings", { binding: { ...binding, action: "POKE" } }), /safely restored/);
  assert.deepEqual(posts, []);
});

test("rejects changed device or values, including an MQTT topic added after preview", async () => {
  const { board, call, posts } = setup();
  const previewBrightness = () => call("preview_settings", { brightness: 200 });
  let { previewId } = await previewBrightness();
  const startId = board.device.printerId;
  board.device.printerId = "aa12";
  await assert.rejects(call("apply_settings", { previewId }), /printer changed/);
  board.device.printerId = startId;
  ({ previewId } = await previewBrightness());
  board.leds.brightness = 10;
  await assert.rejects(call("apply_settings", { previewId }), /settings changed/);
  ({ previewId } = await call("preview_settings", { binding: { button: 1, press: "short", effect: "matrix" } }));
  board.buttons.button1.shortMqttTopic = "appeared after preview";
  await assert.rejects(call("apply_settings", { previewId }), /settings changed/);
  ({ previewId } = await previewBrightness());
  board.device.settingsRevision = "0000000000000002";
  await assert.rejects(call("apply_settings", { previewId }), /settings changed/);
  assert.deepEqual(posts, []);
});

test("brightness changes are conditional at save time and undo cannot overwrite a later edit", async () => {
  const { board, call, posts, hooks } = setup();
  const preview = () => call("preview_settings", { brightness: 200 });
  const first = await preview();
  assert.equal(first.before, 40);
  assert.equal(first.after, 200);
  hooks.beforePost = () => { board.device.settingsRevision = "0000000000000002"; };
  await assert.rejects(call("apply_settings", { previewId: first.previewId }), /409/);
  await assert.rejects(call("apply_settings", { previewId: first.previewId }), /consumed/);
  assert.equal(board.leds.brightness, 40);
  delete hooks.beforePost;

  const next = await preview();
  const { undoId } = await call("apply_settings", { previewId: next.previewId });
  assert.deepEqual(posts[1], { ifSettingsRevision: "0000000000000002", leds: { brightness: 200 } });
  board.leds.brightness = 10;
  await assert.rejects(call("undo_settings", { undoId }), /settings changed/);
  assert.equal(posts.length, 2);
});

test("writes require firmware revision support", async () => {
  const { board, call, posts } = setup();
  const { previewId } = await call("preview_settings", { brightness: 200 });
  delete board.device.settingsRevision;
  await assert.rejects(call("apply_settings", { previewId }), /revision checks/);
  await assert.rejects(call("preview_settings", { brightness: 150 }), /revision checks/);
  assert.deepEqual(posts, []);
});
