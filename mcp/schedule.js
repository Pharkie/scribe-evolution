import { randomInt, randomUUID } from "node:crypto";
import { resolve } from "node:path";
import { setTimeout as sleep } from "node:timers/promises";
import { pathToFileURL } from "node:url";
import { boardAddress } from "./address.js";
import { generateBriefing, sourceFromEnv, validBriefing } from "./briefing.js";
import { previewLayout } from "./capabilities.js";
import { request } from "./listener.js";
import { defaultPath, profileSession } from "./profile.js";

const minute = 60000;

export function interval(mode, draw = randomInt) {
  if (mode === "random") return draw(120, 241) * minute;
  if (mode === "six-hour") return 360 * minute;
  throw Error("Choose random or six-hour.");
}

export async function runSchedule({ mode, session, generate, until,
  now = Date.now, wait = sleep, report = console.log, draw = randomInt }) {
  const { profile } = session;
  if (!profile.grants.includes("local")) throw Error("Local printing is disabled.");
  const active = () => now() < until && session.current();
  const origin = new URL(profile.url);
  if (origin.href !== origin.origin + "/" || !["http:", "https:"].includes(origin.protocol))
    throw Error("Invalid printer origin.");
  while (active()) {
    const due = now() + interval(mode, draw);
    if (due >= until) break;
    report("Next attempt " + new Date(due).toLocaleString());
    while (active() && now() < due) await wait(Math.min(minute, due - now()));
    if (!active()) break;
    if (now() - due > minute) {
      report("Missed slot skipped.");
      continue;
    }
    const address = await boardAddress(origin);
    async function check() {
      const { device } = await request(address, "capabilities", undefined, profile.key);
      if (device.printerId !== profile.printerId ||
          !(["local-print", "trusted-lan"].includes(device.httpAccess) ||
            (device.httpAccess === "access-key" && device.keyGrants?.includes("local"))))
        throw Error("Printer identity or access changed.");
      return device;
    }
    await check();
    if (!active()) break;
    const message = await generate();
    if (!validBriefing(message) || !previewLayout(message).cleanedText.trim())
      throw Error("Invalid slip.");
    if (!active()) break;
    const device = await check();
    if (!(Buffer.byteLength(message) <= device.maxCharacters)) throw Error("Slip too long.");
    if (!active()) break;
    const requestId = randomUUID();
    try {
      await request(address, "print-local", { message, requestId }, profile.key);
    } catch {
      session.record("scheduled_print", "error");
      throw Error("Queue status unknown for " + requestId + ". Stopped without retry.");
    }
    session.record("scheduled_print", "queued");
    report("Queued " + requestId);
  }
}

async function main(args) {
  const source = sourceFromEnv(process.env);
  const generate = () => generateBriefing(source);
  if (args.length === 1 && args[0] === "--preview") {
    const message = await generate();
    if (!validBriefing(message) || !previewLayout(message).cleanedText.trim()) throw Error("Invalid slip.");
    console.log(previewLayout(message).lines.join("\n"));
    return;
  }
  const [flag, mode, hours] = args;
  if (args.length !== 3 || flag !== "--run" || !/^(?:[1-9]|1[0-9]|2[0-4])$/.test(hours))
    throw Error("Use --preview or --run random|six-hour HOURS (1 to 24).");
  if (Number(hours) * 60 <= (mode === "six-hour" ? 360 : 240))
    throw Error("Allow more than one full interval before expiry.");
  await runSchedule({ mode, session: profileSession(defaultPath), generate,
    until: Date.now() + Number(hours) * 60 * minute });
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href)
  main(process.argv.slice(2)).catch(error => {
    console.error(error.message.startsWith("Queue status unknown") ? error.message :
      "Schedule stopped. Check the source, printer, local permission and arguments in schedule.md.");
    process.exitCode = 1;
  });
