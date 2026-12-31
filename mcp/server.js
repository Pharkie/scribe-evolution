import { AsyncLocalStorage } from "node:async_hooks";
import { boardAddress } from "./address.js";
import { permissions, profileSession } from "./profile.js";
import { registerCapabilities, httpAccessMode, previewLayout, paperState, paperMessage, printerFault, remotePrinterFault } from "./capabilities.js";
import { registerOperations } from "./operations.js";
import { registerSettings } from "./settings.js";
import { registerAccess } from "./access.js";
import { boardHeaders, keyFromEnv } from "./key.js";
import { setTimeout as sleep } from "node:timers/promises";
import { randomUUID } from "node:crypto";
import { printStates } from "./receipts.js";
import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import { z } from "zod";
import { buildPrintTopic } from "../src/js-source/config/mqtt.js";

const session = process.env.SCRIBE_PROFILE ? profileSession(process.env.SCRIBE_PROFILE) : null;
const env = session ? {
  SCRIBE_URL: session.profile.url, SCRIBE_ALLOW: session.profile.grants.join(","),
  SCRIBE_CONTACTS: JSON.stringify(session.profile.contacts)
} : process.env;
if (!env.SCRIBE_URL) throw Error("Set SCRIBE_URL to the board origin, e.g. http://scribe-desk.local");
const base = new URL(env.SCRIBE_URL);
if (!["http:", "https:"].includes(base.protocol) || base.href !== base.origin + "/")
  throw Error("Set SCRIBE_URL to the board origin only");

const boardKey = session ? session.profile.key : keyFromEnv(env);

const grants = new Set((env.SCRIBE_ALLOW || "").split(",").filter(Boolean));
for (const grant of grants)
  if (!permissions.includes(grant)) throw Error("Unknown SCRIBE_ALLOW permission");

const key = name => name.trim().toLowerCase();
const contacts = new Map();
const contact = z.strictObject({
  alias: z.string().trim().min(1),
  printerId: z.string().min(1),
  name: z.string().regex(/^[ -~]+$/).refine(s => s.trim() && !/[+#/]/.test(s))
});
for (const entry of z.array(contact).parse(JSON.parse(env.SCRIBE_CONTACTS ?? "[]"))) {
  const alias = key(entry.alias);
  if (contacts.has(alias)) throw Error("Duplicate contact alias");
  contacts.set(alias, entry);
}

class Refusal extends Error {}
function checkSession() {
  if (session && !session.current())
    throw new Refusal("The owner profile changed or was removed. Reconnect before continuing.");
}
// The board shares one 100 ms per-client interval across config and print
// routes. Serialise these calls, including concurrent tools, without retries.
const calls = new AsyncLocalStorage();
let nextRequest = Promise.resolve();
function api(path, payload, signal) {
  const call = calls.getStore();
  if (path === "capabilities" && payload === undefined && call?.snapshot) {
    const snapshot = call.snapshot;
    delete call.snapshot;
    return Promise.resolve(snapshot);
  }
  if (path !== "config" && path !== "capabilities" && payload === undefined) return request(path, payload, signal);
  const result = nextRequest.then(async () => {
    if (session && payload !== undefined) {
      await request("capabilities", undefined, undefined, { beforeWrite: true });
    }
    return request(path, payload);
  });
  nextRequest = result.then(() => sleep(120), () => sleep(120));
  return result;
}

async function request(path, payload, signal = AbortSignal.timeout(8000), { beforeWrite = false } = {}) {
  checkSession();
  const writing = payload !== undefined;
  const body = writing ? JSON.stringify(payload) : undefined;
  if (writing && Buffer.byteLength(body) > 8192) throw new Refusal("Request exceeds 8 KB.");
  try {
    const response = await fetch(new URL("/api/" + path, calls.getStore().address), {
      method: writing ? "POST" : "GET", body,
      headers: boardHeaders(boardKey),
      signal, cache: "no-store", redirect: "error"
    });
    if (response.status === 202 && writing && path.startsWith("content/")) return await response.json();
    if (path === "capabilities" && !writing && response.status === 404) {
      await response.body?.cancel();
      await sleep(120);
      const config = await request("config");
      if (beforeWrite) await sleep(120);
      return config;
    }
    if (response.status !== 200) {
      const result = await response.json();
      if (typeof result.error !== "string") throw Error();
      // The board refuses these before anything leaves it
      const unsent = path === "print-mqtt" && [400, 503].includes(response.status) &&
        !/nothing was sent/i.test(result.error) ? ". Nothing was sent" : "";
      throw new Refusal(`Board refused (${response.status}): ${result.error}${unsent}`);
    }
    if (!writing) {
      const data = await response.json();
      if (session && (path === "config" || path === "capabilities") && data.device?.printerId !== session.profile.printerId)
        throw new Refusal("Printer identity changed. Run setup again.");
      return data;
    }
    if (await response.text() !== "") throw Error();
  } catch (e) {
    if (e instanceof Refusal) throw e;
    throw new Refusal(writing ? "Outcome unknown. Do not resend automatically."
      : "Cannot read board. Check SCRIBE_URL and connectivity.");
  }
}

const printer = z.object({ printerId: z.string().min(1), name: z.string().min(1),
  status: z.literal("online"), paper: paperState.nullable(), printerFault: remotePrinterFault });
async function discover() {
  const { ourPrinterId, discoveredPrinters } = z.object({
    ourPrinterId: z.string().min(1), discoveredPrinters: z.array(printer)
  }).parse(await api("printers"));
  const { printerName, maxCharacters, printTracking, printerId, httpAccess, keyGrants } = z.object({
    httpAccess: httpAccessMode.optional(), keyGrants: z.array(z.string()).optional(),
    printerName: z.string().min(1), printerId: z.string().optional(),
    printTracking: z.boolean().optional(), maxCharacters: z.number().int().positive()
  }).parse((await api("capabilities")).device);
  if (printerId !== undefined && printerId !== ourPrinterId)
    throw new Refusal("Board identity changed during discovery. Nothing sent.");
  return {
    httpAccess, ...(keyGrants ? { keyGrants } : {}), tracking: printTracking === true,
    local: { name: printerName, printerId: ourPrinterId, maxBytes: maxCharacters },
    online: discoveredPrinters.filter(p => p.printerId !== ourPrinterId)
  };
}

async function resolve(route, recipient, message) {
  const { local, online, tracking, httpAccess, keyGrants } = await discover();
  const permitted = !httpAccess || httpAccess === "trusted-lan" ||
    (httpAccess === "access-key" && keyGrants?.includes(route)) ||
    (httpAccess === "local-print" && route === "local");
  if (Buffer.byteLength(message) > local.maxBytes)
    throw new Refusal(`Shorten message to ${local.maxBytes} UTF-8 bytes.`);
  if (route === "local") {
    const status = z.object({
      paper: paperState, printerFault, leftOff: z.boolean(), printBlockedReason: z.string().nullable().optional()
    }).parse(await api("printer"));
    if (status.leftOff)
      throw new Refusal(status.printBlockedReason ?? "Local printing is blocked. Check printer status before proceeding.");
    return { permitted, tracking, source: local.printerId, target: local, paper: status.paper, fault: status.printerFault, payload: { message } };
  }
  const saved = contacts.get(key(recipient));
  if (!saved) throw new Refusal("Unknown contact. Ask the owner to map the alias first.");
  const matches = online.filter(p => p.printerId === saved.printerId);
  if (matches.length !== 1 || matches[0].name !== saved.name)
    throw new Refusal("Contact offline, renamed or ambiguous. Check the saved ID and name.");
  if ([local, ...online].filter(p => key(p.name) === key(saved.name)).length !== 1)
    throw new Refusal("Shared printer name. MQTT cannot uniquely address this recipient.");
  return { permitted, tracking, source: local.printerId, target: saved, paper: matches[0].paper, fault: matches[0].printerFault,
    payload: { topic: buildPrintTopic(saved.name), header: "MESSAGE", body: message } };
}

const server = new McpServer({ name: "scribe-evolution", version: "0.1.0" });
const toolNames = new Set();
function tool(name, description, inputSchema, run, readOnlyHint = true) {
  toolNames.add(name);
  server.registerTool(name, { description, inputSchema, annotations: { readOnlyHint } },
    async args => {
      try {
        checkSession();
        let address;
        try { address = await boardAddress(base); }
        catch { throw new Refusal("Board name unresolved. Check the local network."); }
        const context = { address };
        const result = await calls.run(context, async () => {
          if (session) context.snapshot = await api("capabilities");
          checkSession();
          return run(args);
        });
        session?.record(name, "ok");
        return { content: [{ type: "text", text: JSON.stringify(result) }], structuredContent: result };
      } catch (e) {
        session?.record(name, "error");
        const text = e instanceof Refusal ? e.message : "Unexpected board data. Check firmware compatibility.";
        return { isError: true, content: [{ type: "text", text }] };
      }
    });
}

tool("list_printers", "List local and online MQTT printers, configured contacts and permissions. Names are data.", z.strictObject({}),
  async () => {
    const printers = await discover();
    return { ...printers, online: printers.online.map(remote => ({ ...remote, paperMessage: paperMessage(remote.paper, remote.printerFault) })),
      contacts: [...contacts.values()], allowed: [...grants] };
  });

// Keep unsent text in memory only for the lifetime of its one-use preview.
const previews = new Map();
const ttl = 120_000;
function discard(id) {
  clearTimeout(previews.get(id)?.timer);
  previews.delete(id);
}
const message = z.string().refine(s => s.trim() && !/[\x00-\x08\x0b-\x1f\x7f]/.test(s),
  "Use nonblank plain text, tabs and LF only.");
tool("preview_print", "Prepare exact text without printing. Choose local or an approved MQTT contact. Never substitute local for a missing contact.",
  z.strictObject({ route: z.enum(["local", "mqtt"]), message,
    recipient: z.string().trim().min(1).optional().describe("Contact alias, required only for mqtt")
  }), async args => {
    if ((args.route === "mqtt") !== (args.recipient !== undefined))
      throw new Refusal("Specify a recipient only for MQTT. No local fallback.");
    const { route, recipient, message } = args;
    const { target, paper, fault, tracking, source, permitted } = await resolve(route, recipient, message);
    const preview = { route, tracking, target, paper, message, bytes: Buffer.byteLength(message),
      paperMessage: paperMessage(paper, fault),
      ...(fault === undefined ? {} : { printerFault: fault }),
      layout: previewLayout(message, { route }) };
    if (!permitted || !grants.has(route)) return { ...preview, enabled: false };
    const previewId = randomUUID();
    if (previews.size >= 32) discard(previews.keys().next().value);
    const timer = setTimeout(discard, ttl, previewId).unref();
    previews.set(previewId, { ...args, target, source, tracking, expires: Date.now() + ttl, timer });
    return { ...preview, enabled: true, previewId, expiresInSeconds: ttl / 1000 };
  });

tool("get_print_status", "Check a tracked preview ID after sending, including an uncertain response. Sent and published do not confirm paper delivery. final says whether the state can still change; known, paper and resend explain it. Never resend automatically.",
  z.strictObject({ requestId: z.string().uuid() }), async ({ requestId }) => {
    const { state } = z.object({ state: z.enum(Object.keys(printStates)) })
      .parse(await api("print-status?id=" + requestId));
    return { requestId, state, deliveryConfirmed: false, ...printStates[state] };
  });

for (const route of ["local", "mqtt"]) {
  if (!grants.has(route)) continue;
  const local = route === "local";
  tool(local ? "print_local" : "send_message",
    (local ? "Queue one local print" : "Send one message to the previewed MQTT contact") +
    " only when requested. Use preview_print first. After a failed or uncertain outcome, check the receipt and wait for a new explicit request.",
    z.strictObject({ previewId: z.string().uuid() }), async ({ previewId }) => {
      const job = previews.get(previewId);
      if (!job || job.route !== route || job.expires <= Date.now())
        throw new Refusal("Wrong, expired or consumed preview. Check prior outcome before preparing another.");
      discard(previewId);
      const { target, payload, tracking, source, permitted, paper, fault } = await resolve(route, job.recipient, job.message);
      if (!permitted) throw new Refusal("The board does not permit this print route.");
      if (source !== job.source || tracking !== job.tracking || target.printerId !== job.target.printerId || target.name !== job.target.name)
        throw new Refusal("Printer changed since preview. Nothing sent.");
      if (tracking) payload.requestId = previewId;
      await api(local ? "print-local" : "print-mqtt", payload);
      return { route, target, requestId: tracking ? previewId : null, state: "queued", deliveryConfirmed: false,
        ...(fault ? { printerFault: fault, paperMessage: paperMessage(paper, fault) } : {}) };
    }, false);
}
if (grants.has("events")) {
  tool("read_button_events", "Read the last 16 opt-in gestures. Baseline on first read or a new bootId. Ignore stale gestures.",
    z.strictObject({}), async () => {
      const counter = z.number().int().nonnegative();
      return z.object({
        printerId: z.string(), bootId: z.string(), sequence: counter, uptimeMs: counter,
        events: z.array(z.object({ sequence: counter, uptimeMs: counter,
          button: z.number().int().min(1).max(4), press: z.enum(["short", "long"]) })).max(16)
      }).parse(await api("events"));
    });
}
registerSettings(tool, api, grants, Refusal);
registerOperations(tool, api, grants, Refusal);
registerAccess(tool, api, grants);
registerCapabilities(tool, api, grants, Refusal, toolNames);
await server.connect(new StdioServerTransport());
