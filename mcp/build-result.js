import { createHash } from "node:crypto";
import { resolve } from "node:path";
import { setTimeout as sleep } from "node:timers/promises";
import { pathToFileURL } from "node:url";
import { parseArgs } from "node:util";
import { z } from "zod";
import { boardHeaders, keyFromEnv } from "./key.js";

const legacyRequestIntervalMs = 120;
const projectName = z.string().min(1).refine(name =>
  name === name.trim() && Buffer.byteLength(name) <= 100 && !/[\p{C}\p{Zl}\p{Zp}]/u.test(name));
const runIdentifier = z.string().regex(/^[A-Za-z0-9._:/@-]{1,100}$/);
const outcome = z.enum(["passed", "failed"]);
const boardId = z.string().regex(/^[a-f0-9]{1,8}$/);
const boardConfig = z.object({ device: z.object({
  printerId: boardId, printTracking: z.literal(true), maxCharacters: z.number().int().positive()
}) });
const printStatus = z.object({ state: z.enum(["queued", "sent", "published", "failed"]) });

function runRequestId(printerId, project, runId) {
  const bytes = createHash("sha256").update(JSON.stringify([
    "scribe-evolution/build-result", printerId, project, runId
  ])).digest().subarray(0, 16);
  bytes[6] = (bytes[6] & 0x0f) | 0x80;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = bytes.toString("hex");
  return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join("-");
}

export async function runBuildResult({ project, runId, result, send, printerId },
  { url, key, fetchBoard = fetch, wait = sleep, now = () => performance.now() } = {}) {
  if (!projectName.safeParse(project).success) throw Error("--project requires a short printable project name.");
  if (!runIdentifier.safeParse(runId).success) throw Error("--run-id requires a short stable build run ID.");
  if (!outcome.safeParse(result).success) throw Error("--result requires passed or failed.");
  const message = "BUILD " + result.toUpperCase() + "\nProject: " + project + "\nRun: " + runId;
  if (send !== true) return { state: "preview", message };
  if (!boardId.safeParse(printerId).success) throw Error("--send requires the expected --printer-id.");

  let origin;
  try {
    origin = new URL(url);
  } catch {
    throw Error("--send requires SCRIBE_URL set to the printer origin.");
  }
  if (!["http:", "https:"].includes(origin.protocol) || origin.href !== origin.origin + "/")
    throw Error("SCRIBE_URL must be the printer origin.");

  const request = (path, payload) => fetchBoard(new URL("/api/" + path, origin), {
    method: payload === undefined ? "GET" : "POST",
    body: payload === undefined ? undefined : JSON.stringify(payload),
    headers: boardHeaders(key),
    signal: AbortSignal.timeout(8_000),
    redirect: "error",
    cache: "no-store"
  });
  const getJson = async path => {
    try {
      const response = await request(path);
      return { status: response.status, body: await response.json() };
    } catch {
      throw Error("Could not verify the printer. No print request was made.");
    }
  };

  let config = await getJson("capabilities");
  let nextPrintTime = 0;
  if (config.status === 404) {
    // The legacy not-found handler and config read share the print limiter.
    await wait(legacyRequestIntervalMs);
    config = await getJson("config");
    nextPrintTime = now() + legacyRequestIntervalMs;
  }
  if (config.body?.device?.httpAccess === "read-only")
    throw Error("This board is read-only. No print request was made.");
  const parsed = boardConfig.safeParse(config.body);
  if (config.status !== 200 || !parsed.success)
    throw Error("The board must advertise print tracking and a printer ID. No print request was made.");
  if (parsed.data.device.printerId !== printerId)
    throw Error("The board ID differs from --printer-id. No print request was made.");
  if (Buffer.byteLength(message) > parsed.data.device.maxCharacters)
    throw Error("The build result exceeds the printer's message limit. No print request was made.");

  const requestId = runRequestId(printerId, project, runId);
  const tracked = await getJson("print-status?id=" + requestId);
  if (tracked.status === 200) {
    const prior = printStatus.safeParse(tracked.body);
    if (!prior.success) throw Error("Unexpected tracking status. No print request was made.");
    return { state: prior.data.state, requestId, existing: true, deliveryConfirmed: false };
  }
  if (tracked.status !== 404 || tracked.body?.error !== "Unknown or expired print request")
    throw Error("Could not verify print tracking. No print request was made.");

  const remaining = Math.ceil(nextPrintTime - now());
  if (remaining > 0) await wait(remaining);
  let response;
  try {
    response = await request("print-local", { message, requestId });
    if (response.status === 200 && await response.text() !== "") throw Error();
  } catch {
    throw Error("Print outcome unknown. Check tracking for " + requestId + " before taking further action.");
  }
  if (response.status !== 200) {
    await response.body?.cancel().catch(() => {});
    throw Error("The printer returned HTTP " + response.status + ". Check tracking for " + requestId + ".");
  }
  return { state: "queued", requestId, existing: false, deliveryConfirmed: false };
}

async function main() {
  const { values } = parseArgs({ options: {
    project: { type: "string" }, "run-id": { type: "string" }, result: { type: "string" },
    "printer-id": { type: "string" }, send: { type: "boolean" }
  } });
  const result = await runBuildResult({
    project: values.project, runId: values["run-id"], result: values.result,
    printerId: values["printer-id"], send: values.send
  }, { url: process.env.SCRIBE_URL, key: keyFromEnv(process.env) });
  console.log(JSON.stringify(result));
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  main().catch(error => {
    console.error(error.message);
    process.exitCode = 1;
  });
}
