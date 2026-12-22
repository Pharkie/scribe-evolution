import { boardAddress } from "./address.js";
import { boardHeaders, keyFromEnv } from "./key.js";
import { defaultPath, profileSession } from "./profile.js";
import { createHash } from "node:crypto";
import { generateBriefing, sourceFromEnv, validBriefing } from "./briefing.js";
import { lstat } from "node:fs/promises";
import { isAbsolute, resolve } from "node:path";
import { setTimeout as sleep } from "node:timers/promises";
import { pathToFileURL } from "node:url";
import { z } from "zod";

const pollMs = 2_000;
const freshMs = 5_000;
const integer = z.number().int().nonnegative();
const button = z.number().int().min(1).max(4);
const press = z.enum(["short", "long"]);
const printerId = z.string().regex(/^[a-f0-9]{1,8}$/);
const batch = z.object({
  printerId, bootId: z.string().min(1).max(64), sequence: integer, uptimeMs: integer,
  events: z.array(z.object({ sequence: integer, button, press, uptimeMs: integer })).max(16)
});

function requestId(board, event) {
  const bytes = createHash("sha256")
    .update(JSON.stringify(["scribe-evolution/briefing", board.printerId, board.bootId, event.sequence]))
    .digest().subarray(0, 16);
  bytes[6] = (bytes[6] & 0x0f) | 0x80; // RFC 9562 custom UUID
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = bytes.toString("hex");
  return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join("-");
}

export function createListener(config, { poll, print, isPaused, readBriefing, now = Date.now }) {
  let baseline = null;
  let lastAttempt = -Infinity;

  return async function tick() {
    if (now() >= config.expiresAt) return "expired";
    let board;
    try {
      board = batch.parse(await poll());
    } catch {
      baseline = null;
      return "offline";
    }
    if (board.printerId !== config.printerId) {
      baseline = null;
      return "wrong-board";
    }

    const previous = baseline;
    if (previous?.bootId === board.bootId && board.sequence < previous.sequence) return "backlog";
    baseline = board;
    if (!previous || previous.bootId !== board.bootId || board.uptimeMs < previous.uptimeMs) return "baseline";
    if (board.sequence === previous.sequence) return "idle";
    if (board.sequence !== previous.sequence + 1) return "backlog";

    const latest = board.events.filter(event => event.sequence === board.sequence);
    if (latest.length !== 1) return "missing-event";
    const [event] = latest;
    const age = board.uptimeMs - event.uptimeMs;
    if (age < 0 || age > freshMs) return "stale";
    if (event.button !== config.button || event.press !== config.press) return "other-button";
    if (now() - lastAttempt < config.cooldownMs) return "cooldown";

    let message;
    try {
      if (await isPaused()) return "paused";
      // Bound on-demand work even when the provider returns invalid output.
      if (config.source?.kind === "shortcut") lastAttempt = now();
      message = await readBriefing();
      if (!validBriefing(message)) return "invalid-briefing";
      if (await isPaused()) return "paused";
    } catch {
      return "unavailable-briefing";
    }
    if (now() >= config.expiresAt) return "expired";

    // Generation can take seconds. Recheck the board before sending any text.
    if (config.source?.kind === "shortcut" || config.source?.kind === "json") {
      let current;
      try {
        current = batch.parse(await poll());
      } catch {
        baseline = null;
        return "offline";
      }
      if (current.printerId !== board.printerId || current.bootId !== board.bootId ||
          current.sequence < board.sequence || current.uptimeMs < board.uptimeMs) {
        baseline = null;
        return "board-changed";
      }
      baseline = current;
      if (now() >= config.expiresAt) return "expired";
      if (await isPaused()) return "paused";
    }
    lastAttempt = now();
    try {
      await print({ message, requestId: requestId(board, event) });
      return "queued";
    } catch {
      return "print-failed";
    }
  };
}

function readConfig(env) {
  if (env.SCRIBE_LISTENER_ENABLE !== "1") throw Error("Set SCRIBE_LISTENER_ENABLE=1 to opt in.");
  const origin = new URL(env.SCRIBE_URL);
  if (!["http:", "https:"].includes(origin.protocol) || origin.href !== origin.origin + "/")
    throw Error("SCRIBE_URL must be the board origin.");
  const expiresAt = Date.parse(env.SCRIBE_LISTENER_UNTIL);
  if (!Number.isFinite(expiresAt) || expiresAt <= Date.now())
    throw Error("Set SCRIBE_LISTENER_UNTIL to a future date and time.");
  const source = sourceFromEnv(env);
  const pausePath = env.SCRIBE_LISTENER_PAUSE_FILE;
  if (!pausePath || !isAbsolute(pausePath)) throw Error("Use an absolute pause file path.");
  return {
    origin, expiresAt, source, pausePath, key: keyFromEnv(env),
    printerId: printerId.parse(env.SCRIBE_LISTENER_PRINTER_ID),
    button: button.parse(Number(env.SCRIBE_LISTENER_BUTTON)),
    press: press.parse(env.SCRIBE_LISTENER_PRESS),
    routine: z.string().regex(/^[a-zA-Z0-9_-]{1,40}$/).parse(env.SCRIBE_LISTENER_ROUTINE),
    cooldownMs: (env.SCRIBE_LISTENER_COOLDOWN_SECONDS === undefined ? 60 :
      z.number().int().min(2).max(3600).parse(Number(env.SCRIBE_LISTENER_COOLDOWN_SECONDS))) * 1000
  };
}

async function isPaused(path) {
  try {
    await lstat(path);
    return true;
  } catch (error) {
    if (error.code === "ENOENT") return false;
    throw error;
  }
}

export async function request(origin, path, payload, key) {
  const writing = payload !== undefined;
  const response = await fetch(new URL("/api/" + path, origin), {
    method: writing ? "POST" : "GET",
    headers: boardHeaders(key),
    signal: AbortSignal.timeout(pollMs),
    cache: "no-store",
    redirect: "error",
    body: writing ? JSON.stringify(payload) : undefined
  });
  if (response.status !== 200) {
    await response.body?.cancel();
    throw Error("Board request failed.");
  }
  if (!writing) return response.json();
  if (await response.text() !== "") throw Error("Unexpected print response.");
}

async function main() {
  if (process.argv.length === 3 && process.argv[2] === "--preview") {
    const message = await generateBriefing(sourceFromEnv(process.env));
    if (!validBriefing(message)) throw Error("Invalid briefing.");
    console.log(message);
    return;
  }
  const managed = process.argv.length === 3 && process.argv[2] === "--profile";
  if (!managed && process.argv.length !== 2) throw Error("Use --preview, --profile or no arguments.");
  const session = managed ? profileSession(defaultPath) : null;
  const profile = session?.profile;
  const routine = profile?.routine;
  if (managed && (!routine || routine.paused || routine.expires <= Date.now() ||
      !profile.grants.includes("events") || !profile.grants.includes("local")))
    throw Error("No active routine with events and local permissions.");
  const config = managed ? {
    origin: new URL(profile.url), key: profile.key, printerId: profile.printerId, button: routine.button,
    press: routine.press, routine: "briefing", source: { kind: "text", value: routine.file },
    expiresAt: routine.expires, cooldownMs: 60_000
  } : readConfig(process.env);
  let currentAddress;
  const tick = createListener(config, {
    poll: async () => {
      currentAddress = await boardAddress(config.origin);
      return request(currentAddress, "events", undefined, config.key);
    },
    print: async payload => {
      if (session && !session.current()) throw Error("The profile has changed.");
      try {
        await request(currentAddress, "print-local", payload, config.key);
        session?.record("routine_print", "queued");
      } catch (error) {
        session?.record("routine_print", "error");
        throw error;
      }
    },
    readBriefing: () => generateBriefing(config.source),
    isPaused: () => session ? !session.current() : isPaused(config.pausePath)
  });
  console.log("Listening for " + config.routine + " on printer " + config.printerId + ".");
  let previous;
  while (Date.now() < config.expiresAt && (!session || session.current())) {
    const status = await tick();
    if (status === "queued" || status === "print-failed" ||
      (status !== previous && ["offline", "board-changed", "wrong-board", "paused", "invalid-briefing", "unavailable-briefing"].includes(status))) {
      console.log(config.routine + " " + status);
    }
    previous = status;
    const remaining = config.expiresAt - Date.now();
    if (remaining > 0) await sleep(Math.min(pollMs, remaining));
  }
  console.log("Listener ended after expiry or a profile change.");
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  main().catch(() => {
    console.error("Briefing unavailable. Check source, permissions, listener settings and expiry.");
    process.exitCode = 1;
  });
}
