import { appendFileSync, existsSync, mkdirSync, readFileSync, renameSync, statSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { randomUUID } from "node:crypto";
import { z } from "zod";
import { keyPattern } from "./key.js";

export const permissions = ["local", "mqtt", "settings", "buttons", "events", "content", "leds", "memos", "paper-check", "queue", "access"];
export const defaultPath = resolve(process.env.SCRIBE_PROFILE || join(homedir(),
  process.platform === "darwin" ? "Library/Application Support" : ".config", "Scribe Evolution", "profile.json"));
const name = z.string().trim().min(1).max(80).regex(/^[^\p{C}]+$/u);
const profileSchema = z.strictObject({
  revision: z.string().uuid(), url: z.string().url(), printerId: z.string().regex(/^[a-f0-9]{1,8}$/),
  grants: z.array(z.enum(permissions)),
  key: z.string().regex(keyPattern).optional(),
  contacts: z.array(z.strictObject({ alias: name, name: z.string().regex(/^[a-zA-Z0-9-]+$/), printerId: name })),
  routine: z.strictObject({ button: z.number().int().min(1).max(4), press: z.enum(["short","long"]),
    file: z.string().min(1).max(4096), expires: z.number().int(), paused: z.boolean() }).nullable()
});
const storedProfileSchema = profileSchema.extend({
  grants: z.array(z.enum([...permissions, "paid"]))
});
export function loadProfile(path) {
  const profile = storedProfileSchema.parse(JSON.parse(readFileSync(path, "utf8")));
  return { ...profile, grants: profile.grants.filter(grant => grant !== "paid") };
}
export function saveProfile(path, data) {
  const next = profileSchema.parse({ ...data, revision: randomUUID() });
  mkdirSync(dirname(path), { recursive: true, mode: 0o700 });
  const temp = path + "." + next.revision;
  writeFileSync(temp, JSON.stringify(next) + "\n", { flag: "wx", mode: 0o600 });
  renameSync(temp, path);
  return next;
}

export function profileSession(path) {
  const profile = loadProfile(path);
  return {
    profile,
    current() {
      try { return loadProfile(path).revision === profile.revision; }
      catch { return false; }
    },
    record(tool, result) {
      const log = path + ".history";
      try {
        if (existsSync(log) && statSync(log).size >= 65536) renameSync(log, log + ".previous");
        appendFileSync(log, JSON.stringify({ time: new Date().toISOString(), tool, result }) + "\n", { mode: 0o600 });
      } catch {
        console.error("Scribe Evolution could not write the local action history.");
      }
    }
  };
}
