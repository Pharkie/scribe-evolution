import { execFile } from "node:child_process";
import { constants } from "node:fs";
import { mkdtemp, open, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { isAbsolute, join, resolve } from "node:path";
import { promisify } from "node:util";
import { z } from "zod";

const runFile = promisify(execFile);
const maxBytes = 1000;
const text = z.string().trim().min(1).max(160).regex(/^[^\x00-\x1f\x7f\uFFFD]+$/);
const timestamp = z.string().datetime({ offset: true });
const snapshot = z.strictObject({
  updatedAt: timestamp,
  weather: text,
  calendar: z.array(z.strictObject({ start: timestamp, title: text })).max(100),
  tasks: z.array(z.strictObject({ title: text, done: z.boolean() })).max(100)
});

export function validBriefing(value) {
  return typeof value === "string" && Buffer.byteLength(value) <= maxBytes &&
    value.trim().length > 0 && !/[\x00-\x08\x0b-\x1f\x7f\uFFFD]/.test(value);
}

function clip(value, limit) {
  if (Buffer.byteLength(value) <= limit) return value;
  let out = "";
  for (const character of value) {
    if (Buffer.byteLength(out + character) > limit - 3) break;
    out += character;
  }
  return out.trimEnd() + "...";
}

// Use the host's local day. Never include event notes, attendees or meeting URLs.
export function composeBriefing(data, now = new Date()) {
  const { updatedAt, weather, calendar, tasks } = snapshot.parse(data);
  const age = now.getTime() - Date.parse(updatedAt);
  if (age < 0 || age > 60 * 60 * 1000) throw Error("Refresh the briefing data.");
  const end = new Date(now);
  end.setHours(24, 0, 0, 0);
  const upcoming = calendar.filter(e => Date.parse(e.start) >= now && Date.parse(e.start) < end)
    .sort((a, b) => Date.parse(a.start) - Date.parse(b.start)).slice(0, 3);
  const outstanding = tasks.filter(t => !t.done).slice(0, 3);
  const time = date => date.toTimeString().slice(0, 5);
  return [
    now.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "short" }) + " " + time(now),
    clip(weather, 120), "", "Coming up",
    ...upcoming.map(e => time(new Date(e.start)) + " " + clip(e.title, 110)),
    ...(!upcoming.length ? ["No more meetings today"] : []),
    "", "To do", ...outstanding.map(t => "[ ] " + clip(t.title, 110)),
    ...(!outstanding.length ? ["No outstanding tasks"] : [])
  ].join("\n");
}

async function readText(path, limit) {
  const file = await open(path, constants.O_RDONLY | constants.O_NONBLOCK | constants.O_NOFOLLOW);
  try {
    const stat = await file.stat();
    if (!stat.isFile() || stat.size > limit) throw Error("Invalid briefing file.");
    const data = Buffer.alloc(limit + 1);
    const { bytesRead } = await file.read(data);
    if (bytesRead !== stat.size) throw Error("Briefing changed during the read.");
    return new TextDecoder("utf-8", { fatal: true }).decode(data.subarray(0, bytesRead));
  } finally {
    await file.close();
  }
}

export function sourceFromEnv(env) {
  const sources = [
    ["text", env.SCRIBE_LISTENER_BRIEFING],
    ["json", env.SCRIBE_LISTENER_SOURCES],
    ["shortcut", env.SCRIBE_LISTENER_SHORTCUT]
  ].filter(([, value]) => value !== undefined);
  if (sources.length !== 1) throw Error("Choose exactly one briefing source.");
  const [[kind, value]] = sources;
  if (kind === "shortcut") {
    if (env.SCRIBE_ALLOW_SHORTCUT !== "1" || !/^[\p{L}\p{N}][\p{L}\p{N} ._-]{0,79}$/u.test(value))
      throw Error("Approve a named Shortcut with SCRIBE_ALLOW_SHORTCUT=1.");
  } else if (!isAbsolute(value) ||
    (env.SCRIBE_LISTENER_PAUSE_FILE && resolve(value) === resolve(env.SCRIBE_LISTENER_PAUSE_FILE))) {
    throw Error("Use an absolute briefing path distinct from the pause file.");
  }
  return { kind, value };
}

export async function generateBriefing(source, run = runFile) {
  if (source.kind === "text") return readText(source.value, maxBytes);
  if (source.kind === "json") return composeBriefing(JSON.parse(await readText(source.value, 128 * 1024)));
  if (source.kind !== "shortcut") throw Error("Unknown source.");
  const directory = await mkdtemp(join(tmpdir(), "scribe-briefing-"));
  const output = join(directory, "slip.txt");
  try {
    // No shell, event parameters, clipboard or caller-provided output path.
    const child = run("/usr/bin/shortcuts", [
      "run", source.value, "--output-path", output, "--output-type", "public.plain-text"
    ], { timeout: 30_000, killSignal: "SIGKILL", maxBuffer: 4096 });
    child.child?.stdin?.end();
    await child;
    return (await readText(output, maxBytes)).replace(/\r\n/g, "\n");
  } finally {
    await rm(directory, { recursive: true, force: true });
  }
}
