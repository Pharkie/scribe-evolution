import { randomUUID } from "node:crypto";
import { isDeepStrictEqual } from "node:util";
import { z } from "zod";

export const actions = z.enum([
  "", "JOKE", "RIDDLE", "QUOTE", "QUIZ", "NEWS", "CHARACTER_TEST", "POKE",
  "MEMO1", "MEMO2", "MEMO3", "MEMO4", "AGENT_EVENT"
]);
export const effects = z.enum(["chase_single", "chase_multi", "rainbow", "twinkle", "pulse", "matrix", "none"]);
const brightness = z.number().int().min(1).max(255);
const button = z.union([z.literal(1), z.literal(2), z.literal(3), z.literal(4)]);
const press = z.enum(["short", "long"]);
// A board answers an access key with whether a topic is set, never the topic
const rawBinding = z.union([
  z.object({
    shortAction: z.string(), shortLedEffect: z.string(), shortMqttTopic: z.string(),
    longAction: z.string(), longLedEffect: z.string(), longMqttTopic: z.string()
  }),
  z.object({
    shortAction: z.string(), shortLedEffect: z.string(), shortMqttConfigured: z.boolean(),
    longAction: z.string(), longLedEffect: z.string(), longMqttConfigured: z.boolean()
  })
]);
const config = z.object({
  device: z.object({
    printerId: z.string().regex(/^[a-f0-9]{1,8}$/),
    settingsRevision: z.string().regex(/^[a-f0-9]{16}$/).optional()
  }),
  buttons: z.object({ button1: rawBinding, button2: rawBinding, button3: rawBinding, button4: rawBinding }),
  leds: z.object({ brightness })
});
const bindingEdit = z.strictObject({
  button,
  press,
  action: actions.optional().describe("Use an empty string to disable printing."),
  effect: effects.optional()
});
const previewInput = z.strictObject({ binding: bindingEdit.optional(), brightness: brightness.optional() });
const ttl = 120_000;
const undoTtl = 600_000;

function bindingView(raw, press) {
  const action = raw[press + "Action"];
  return {
    action: actions.safeParse(action).data ?? null,
    effect: effects.safeParse(raw[press + "LedEffect"]).data ?? null,
    mqttConfigured: raw[press + "MqttConfigured"] ?? raw[press + "MqttTopic"] !== ""
  };
}

function readValue(settings, selector) {
  if (!selector.binding) return settings.leds.brightness;
  const { button, press } = selector.binding;
  return bindingView(settings.buttons["button" + button], press);
}

function payloadFor(selector, before, after, revision) {
  if (!selector.binding) return { ifSettingsRevision: revision, leds: { brightness: after } };

  const { button, press } = selector.binding;
  const bindingFields = {};
  if (before.action !== after.action) bindingFields[press + "Action"] = after.action;
  if (before.effect !== after.effect) bindingFields[press + "LedEffect"] = after.effect;
  return { ifSettingsRevision: revision, buttons: { ["button" + button]: bindingFields } };
}

export function registerSettings(tool, api, grants, Refusal) {
  if (!grants.has("buttons") && !grants.has("settings")) return;

  function checkGrant(binding) {
    const grant = binding ? "buttons" : "settings";
    if (!grants.has(grant)) throw new Refusal(`This change requires the ${grant} grant.`);
  }

  const pending = new Map();
  function discard(id) {
    clearTimeout(pending.get(id)?.timer);
    pending.delete(id);
  }

  function issue(kind, change, lifetime, expectedRevision) {
    if (pending.size >= 32) discard(pending.keys().next().value);
    const id = randomUUID();
    const timer = setTimeout(discard, lifetime, id).unref();
    pending.set(id, { kind, change, expectedRevision, expires: Date.now() + lifetime, timer });
    return id;
  }

  async function readSettings() {
    return config.parse(await api("config"));
  }

  function requireRevision(settings) {
    if (!settings.device.settingsRevision)
      throw new Refusal("This firmware does not provide settings revision checks. Update the board firmware.");
  }

  async function execute(id, kind) {
    const entry = pending.get(id);
    if (!entry || entry.kind !== kind || entry.expires <= Date.now())
      throw new Refusal("Wrong, expired or consumed settings ID.");
    discard(id);

    const { printerId, selector, before, after } = entry.change;
    checkGrant(selector.binding);
    const settings = await readSettings();
    requireRevision(settings);
    if (settings.device.printerId !== printerId)
      throw new Refusal("The printer changed. No settings were written.");
    if ((entry.expectedRevision !== undefined && settings.device.settingsRevision !== entry.expectedRevision) ||
      !isDeepStrictEqual(readValue(settings, selector), before))
      throw new Refusal("The settings changed. Read the current settings and review the change again.");

    await api("config", payloadFor(selector, before, after, settings.device.settingsRevision));
    return entry.change;
  }

  tool("read_settings", "Read the local printer ID, LED brightness and all eight button bindings. MQTT destinations are redacted.",
    z.strictObject({}), async () => {
      const settings = await readSettings();
      const bindings = Object.entries(settings.buttons).flatMap(([name, raw]) =>
        press.options.map(press => ({ button: Number(name.at(-1)), press, ...bindingView(raw, press) })));
      return { printerId: settings.device.printerId, brightness: settings.leds.brightness, bindings };
    });

  tool("preview_settings", "Prepare exact before and after values. Button bindings require the buttons grant. LED brightness requires the settings grant. No settings are saved.",
    previewInput, async ({ binding, brightness }) => {
      if ((binding === undefined) === (brightness === undefined))
        throw new Refusal("Specify one button binding or LED brightness.");
      checkGrant(binding);
      if (binding && binding.action === undefined && binding.effect === undefined)
        throw new Refusal("Specify a button action or LED effect.");
      const settings = await readSettings();
      requireRevision(settings);
      const selector = binding ? { binding: { button: binding.button, press: binding.press } } : { leds: "brightness" };
      const before = readValue(settings, selector);
      let after = brightness;
      if (binding) {
        if (before.mqttConfigured)
          throw new Refusal("This binding has an MQTT destination. Use the device settings page to edit it.");
        if (!actions.safeParse(before.action).success || before.effect === null)
          throw new Refusal("This binding cannot be safely restored. Use the device settings page to edit it.");
        after = { ...before, action: binding.action ?? before.action, effect: binding.effect ?? before.effect };
      }
      if (isDeepStrictEqual(before, after)) throw new Refusal("The requested settings already match.");

      const change = { printerId: settings.device.printerId, selector, before, after };
      const previewId = issue("apply", change, ttl, settings.device.settingsRevision);
      return { ...change, previewId, expiresInSeconds: ttl / 1000 };
    });

  tool("apply_settings", "Save one reviewed settings preview when requested. Use preview_settings first. Never automatically retry an uncertain write.",
    z.strictObject({ previewId: z.string().uuid() }), async ({ previewId }) => {
      const change = await execute(previewId, "apply");
      const reverse = { ...change, before: change.after, after: change.before };
      return { ...change, state: "applied", undoId: issue("undo", reverse, undoTtl),
        undoExpiresInSeconds: undoTtl / 1000 };
    }, false);

  tool("undo_settings", "Restore the before values from one successful settings apply when requested.",
    z.strictObject({ undoId: z.string().uuid() }), async ({ undoId }) =>
      ({ ...await execute(undoId, "undo"), state: "undone" }), false);
}
