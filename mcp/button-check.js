import { resolve } from "node:path";
import { setTimeout as sleep } from "node:timers/promises";
import { pathToFileURL } from "node:url";
import { parseArgs } from "node:util";
import { z } from "zod";
import { boardAddress } from "./address.js";
import { boardHeaders } from "./key.js";
import { defaultPath, loadProfile } from "./profile.js";

const printerIdSchema = z.string().regex(/^[a-f0-9]{1,8}$/);
const buttonSchema = z.number().int().min(1).max(4);
const pressSchema = z.enum(["short", "long"]);
const counter = z.number().int().nonnegative();
const snapshotSchema = z.object({
  printerId: printerIdSchema, bootId: z.string().min(1).max(64),
  sequence: counter, uptimeMs: counter,
  events: z.array(z.object({
    sequence: counter, uptimeMs: counter, button: buttonSchema, press: pressSchema
  })).max(16)
});
const exampleSlip = "Scribe Evolution button check\n\nExample slip for a verified button event.";

export async function checkButton({ url, printerId, button, press, timeoutMs, key },
  { fetchBoard = fetch, resolveAddress = boardAddress, onReady = () => {}, pollMs = 500 } = {}) {
  const origin = new URL(url);
  if (!["http:", "https:"].includes(origin.protocol) || origin.href !== origin.origin + "/")
    throw Error("The saved profile must supply a board origin.");
  printerIdSchema.parse(printerId);
  buttonSchema.parse(button);
  pressSchema.parse(press);
  z.number().int().min(1).max(300_000).parse(timeoutMs);

  const deadline = AbortSignal.timeout(timeoutMs);
  const slips = [];
  let address;

  async function get(path) {
    deadline.throwIfAborted();
    const response = await fetchBoard(new URL("/api/" + path, address), {
      method: "GET", headers: boardHeaders(key),
      signal: AbortSignal.any([deadline, AbortSignal.timeout(5_000)]),
      cache: "no-store", redirect: "error"
    });
    if (response.status !== 200) {
      await response.body?.cancel();
      throw Error("The board could not provide " + path + " (HTTP " + response.status + ").");
    }
    const data = await response.json();
    deadline.throwIfAborted();
    return data;
  }

  async function verifyBinding() {
    const data = await get("config");
    if (data?.device?.printerId !== printerId) throw Error("The printer ID differs from the saved profile.");
    const binding = data.buttons?.["button" + button];
    if (binding?.[press + "Action"] !== "AGENT_EVENT" || (binding[press + "MqttConfigured"] ?? binding[press + "MqttTopic"] !== ""))
      throw Error("Set the selected gesture to Agent event and leave its MQTT topic blank.");
  }

  async function readEvents(previous) {
    const { success, data } = snapshotSchema.safeParse(await get("events"));
    if (!success) throw Error("The board returned an invalid button event snapshot.");
    if (data.printerId !== printerId) throw Error("The printer ID differs from the saved profile.");
    if (previous && (data.bootId !== previous.bootId ||
        data.uptimeMs < previous.uptimeMs || data.sequence < previous.sequence))
      throw Error("The board restarted or its counters regressed. Start the check again.");
    return data;
  }

  function matchingEvents(previous, current, baseline) {
    const fresh = current.events.filter(event => event.sequence > previous.sequence);
    if (fresh.length !== current.sequence - previous.sequence ||
        fresh.some((event, index) => event.sequence !== previous.sequence + index + 1))
      throw Error("Button event history has a gap or repeated sequence. Start the check again.");
    const matching = fresh.filter(event => event.uptimeMs >= baseline.uptimeMs &&
      event.uptimeMs <= current.uptimeMs && event.button === button && event.press === press);
    if (matching.length > 1)
      throw Error("More than one matching button event was recorded. Check the gesture and try again.");
    return matching;
  }

  try {
    address = await resolveAddress(origin);
    await verifyBinding();
    const baseline = await readEvents();
    let previous = baseline;
    onReady();
    while (true) {
      await sleep(pollMs, undefined, { signal: deadline });
      const current = await readEvents(previous);
      // Firmware samples uptime after copying the event history.
      const [event] = matchingEvents(previous, current, baseline);
      if (event) {
        await verifyBinding();
        const confirmed = await readEvents(current);
        const [repeat] = matchingEvents(current, confirmed, baseline);
        if (repeat)
          throw Error("More than one matching button event was recorded. Check the gesture and try again.");
        deadline.throwIfAborted();
        slips.push(exampleSlip);
        return { event, slips };
      }
      previous = current;
    }
  } catch (error) {
    if (deadline.aborted) throw Error("Timed out waiting for the button gesture. Start the check again to retry.");
    throw error;
  }
}

async function main() {
  const { values } = parseArgs({ options: {
    button: { type: "string" },
    press: { type: "string" },
    "timeout-seconds": { type: "string", default: "60" }
  } });
  if (!/^[1-4]$/.test(values.button ?? "") || !["short", "long"].includes(values.press) ||
      !/^[1-9][0-9]{0,2}$/.test(values["timeout-seconds"]) || Number(values["timeout-seconds"]) > 300)
    throw Error("Use --button 1–4 --press short|long [--timeout-seconds 1–300].");

  const { url, printerId, key } = loadProfile(defaultPath);
  const { event, slips } = await checkButton({
    url, printerId, key, button: Number(values.button), press: values.press,
    timeoutMs: Number(values["timeout-seconds"]) * 1000
  }, { onReady: () => console.log("Ready. Perform the selected gesture once.") });
  console.log("Verified button " + event.button + " " + event.press + " (event " + event.sequence + ").");
  console.log("Virtual slip (memory only)\n\n" + slips[0]);
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  main().catch(error => {
    console.error("Button check failed. " + error.message);
    process.exitCode = 1;
  });
}
