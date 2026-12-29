// Local development board. No device connection, broker, credentials or disk writes.
import { createServer } from "node:http";
import { once } from "node:events";
import { randomBytes, randomUUID } from "node:crypto";
import { createInterface } from "node:readline";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { printStates } from "./receipts.js";
import { z } from "zod";
import { actions, effects } from "./settings.js";

const token = () => randomBytes(8).toString("hex");
const printerId = "abc1";
const remote = { printerId: "abc2", name: "studio", status: "online", paper: "in" };
const bindingPatch = z.strictObject({
  shortAction: actions.optional(), longAction: actions.optional(),
  shortLedEffect: effects.optional(), longLedEffect: effects.optional()
});
// What the simulated studio printer can report once receipts are acted out
const receiptStates = Object.keys(printStates).filter(state => !["queued", "published"].includes(state));
const settingsPatch = z.strictObject({
  ifSettingsRevision: z.string().optional(),
  leds: z.strictObject({ brightness: z.number().int().min(1).max(255) }).optional(),
  buttons: z.record(z.string().regex(/^button[1-4]$/), bindingPatch).optional()
}).refine(patch => patch.buttons || patch.leds);
const text = z.string().min(1).refine(value => Buffer.byteLength(value) <= 1000 && !value.includes("\0"));
const requestId = z.string().uuid().optional();
const localPrint = z.strictObject({ requestId, message: text });
const remotePrint = z.strictObject({ requestId, topic: z.literal("scribe-evolution/print/studio"),
  header: text, body: z.union([text, z.literal("")]) });

export async function startVirtualPrinter({ port = 0, onSlip = () => {} } = {}) {
  const slips = [];
  const receipts = new Map();
  const events = [];
  // null is today's firmware: a remote slip is only ever "published"
  let remoteState = null, remoteOffline = false;
  // The sent-slip list of receipt firmware, newest first; RAM, as on the board
  let sent = [], revision = 0;
  const receiptsOn = () => remoteState !== null;
  const clock = () => new Date().toTimeString().slice(0, 5);
  function actReceipt(state) {
    if (state !== null && !receiptStates.includes(state)) throw Error("Unknown receipt state");
    remoteState = state;
  }
  const device = { printerId, printerName: "desk", firmwareVersion: "virtual",
    printTracking: true, memoRevisionChecks: true, maxCharacters: 1000, paperCheck: true, printQueue: true };
  const buttons = {};
  for (let i = 1; i <= 4; i++) {
    buttons["button" + i] = {
      shortAction: "", longAction: i === 2 ? "AGENT_EVENT" : "",
      shortMqttTopic: "", longMqttTopic: "", shortLedEffect: "none", longLedEffect: "none"
    };
  }
  const memos = { memo1: "Example memo", memo2: "", memo3: "", memo4: "" };
  const config = { device, buttons, mqtt: { enabled: true, connected: true }, leds: { brightness: 64 } };
  let bootId, start, sequence, paperCheckedAtMs;
  const uptime = () => Math.floor(performance.now() - start);
  function reboot() {
    start = performance.now();
    bootId = token();
    sequence = 0;
    paperCheckedAtMs = null;
    events.length = 0;
    receipts.clear();
    sent = [];
    device.settingsRevision = token();
  }
  reboot();
  function press(button, press) {
    if (!Number.isInteger(button) || !["short", "long"].includes(press) ||
        buttons["button" + button]?.[press + "Action"] !== "AGENT_EVENT") return false;
    events.push({ sequence: ++sequence, uptimeMs: uptime(), button, press });
    if (events.length > 16) events.shift();
    return true;
  }

  const server = createServer(async (req, res) => {
    const json = (data, code = 200) => res.writeHead(code, {
      "Content-Type": "application/json", "Cache-Control": "no-store"
    }).end(JSON.stringify(data));
    const refuse = (code, error) => json({ error }, code);
    try {
      if (req.headers.host !== server.address()?.address + ":" + server.address()?.port ||
          req.headers.origin || req.headers["x-scribe-request"] !== "1")
        return refuse(403, "Use the loopback URL and X-Scribe-Request header");
      const { pathname, searchParams } = new URL(req.url, "http://127.0.0.1");
      if (req.method === "GET") {
        if (/^\/api\/memo\/[1-4]$/.test(pathname)) {
          const id = pathname.at(-1);
          const body = memos["memo" + id];
          return body ? json({ header: "MEMO " + id, body }) : refuse(404, "Memo not found");
        }
        switch (pathname) {
          case "/api/memos": return json(memos);
          case "/api/capabilities": {
            const { settingsRevision, ...identity } = device;
            return json({ device: { ...identity, settingsRevisionChecks: true, httpAccess: "trusted-lan" }, mqtt: config.mqtt });
          }
          case "/api/config": return json({ ...config, mqtt: { ...config.mqtt, receipts: receiptsOn() } });
          case "/api/sent-slips": return json(receiptsOn()
            ? { receipts: true, revision, slips: sent.map(({ changedAt, ...slip }) => slip) }
            : { receipts: false, revision: 0, slips: null });
          case "/api/printers": return json({ ourPrinterId: printerId, count: 1, discoveredPrinters: [remote] });
          case "/api/printer/queue": return json({ jobs: [] });
          case "/api/printer": return json({ paper: "in", paperOutSinceMs: null, leftOff: false, waiting: 0,
            printBlockedReason: null, checking: false, paperCheckedAtMs });
          case "/api/events": return json({ printerId, bootId, sequence, uptimeMs: uptime(), events });
          case "/api/print-status": {
            const id = searchParams.get("id");
            if (!z.string().uuid().safeParse(id).success) return refuse(400, "Expected a UUID id");
            const entry = receipts.get(id);
            return entry ? json({ state: entry.state }) : refuse(404, "Unknown or expired print request");
          }
        }
      }
      if (req.method !== "POST") return refuse(404, "Not found");
      if (req.headers["content-type"]?.split(";")[0] !== "application/json")
        return refuse(415, "Expected JSON");
      const chunks = [];
      let size = 0;
      for await (const chunk of req) {
        if ((size += chunk.length) > 8192) return refuse(413, "Request too large");
        chunks.push(chunk);
      }
      const raw = Buffer.concat(chunks).toString("utf8");
      const body = JSON.parse(raw);
      if (pathname === "/api/sent-slips/seen") {
        if (!receiptsOn()) return refuse(409, "Print receipts are off in this firmware");
        const { upTo } = z.strictObject({ upTo: z.number().int().nonnegative() }).parse(body);
        for (const slip of sent) if (slip.changedAt <= upTo) slip.seen = true;
        return res.end();
      }
      if (pathname === "/api/printer/check") {
        z.strictObject({}).parse(body);
        paperCheckedAtMs = uptime();
        return res.end();
      }
      if (pathname === "/api/memos") {
        const patch = z.record(z.string().regex(/^(?:memo[1-4]|ifSettingsRevision)$/),
          z.string().refine(s => Buffer.byteLength(s) <= 500)).parse(body);
        if (patch.ifSettingsRevision !== undefined && patch.ifSettingsRevision !== device.settingsRevision)
          return refuse(409, "Settings changed. Read them again before saving");
        delete patch.ifSettingsRevision;
        Object.assign(memos, patch);
        device.settingsRevision = token();
        return res.end();
      }
      if (pathname === "/api/config") {
        const patch = settingsPatch.parse(body);
        if (patch.ifSettingsRevision !== undefined && device.settingsRevision !== patch.ifSettingsRevision)
          return refuse(409, "Settings changed. Read them again before saving");
        if (patch.leds) Object.assign(config.leds, patch.leds);
        for (const [key, fields] of Object.entries(patch.buttons ?? {})) Object.assign(buttons[key], fields);
        device.settingsRevision = token();
        return res.end();
      }
      if (!["/api/print-local", "/api/print-mqtt"].includes(pathname)) return refuse(404, "Not found");
      const local = pathname === "/api/print-local";
      const job = (local ? localPrint : remotePrint).parse(body);
      const prior = receipts.get(job.requestId);
      if (prior) return prior.raw === raw && prior.pathname === pathname
        ? res.end() : refuse(409, "Request ID already used");
      // As the firmware with receipts on: refused after the duplicate check, and not recorded
      if (!local && remoteState !== null && job.header.length > 100)
        return refuse(400, "Heading too long for another printer: at most 100 characters");
      if (!local && remoteOffline)
        return refuse(503, "That printer is offline or cannot take slips. Nothing was sent");
      const state = local ? "sent" : remoteState ?? "published";
      if (job.requestId) {
        if (receipts.size === 16) receipts.delete(receipts.keys().next().value);
        receipts.set(job.requestId, { raw, pathname, state });
      }
      if (!local && receiptsOn()) {
        const words = job.header.startsWith("MESSAGE") ? job.body : job.header;
        const now = clock();
        sent.unshift({ id: job.requestId ?? randomUUID(), to: "studio", what: words.slice(0, 40), button: null,
          sentAt: now, endedAt: ["sent", "full", "failed", "conflict"].includes(state) ? now : null, state,
          waited: ["held", "unconfirmed"].includes(state), notSent: state === "offline", seen: false,
          changedAt: ++revision });
        sent.splice(16);
      }
      // Nothing was queued, so there is no slip to show
      if (["offline", "full", "conflict"].includes(state)) return res.end();
      const slip = { route: local ? "local" : "mqtt", recipient: local ? "desk" : "studio",
        requestId: job.requestId, message: local ? job.message : job.body, header: job.header };
      if (slips.length === 32) slips.shift();
      slips.push(slip);
      onSlip(slip);
      res.end();
    } catch {
      if (!res.headersSent) refuse(400, "Invalid virtual printer request");
    }
  });
  server.listen(port, "127.0.0.1");
  await once(server, "listening");
  return {
    url: "http://127.0.0.1:" + server.address().port, slips, press, reboot, actReceipt,
    setRemoteOffline: offline => { remoteOffline = offline; },
    close: () => new Promise(resolve => server.close(resolve))
  };
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  const board = await startVirtualPrinter({
    port: 7382,
    onSlip: slip => {
      const printable = value => value.replace(/[\x00-\x09\x0b-\x1f\x7f-\x9f]/g, "?");
      console.log("\n--- " + slip.recipient + " / " + slip.route + " ---");
      if (slip.header) console.log(printable(slip.header));
      console.log(printable(slip.message) + "\n--- end ---");
    }
  });
  console.log("Virtual Scribe Evolution at " + board.url);
  console.log("Type 2 long to emit a gesture, receipt held (or receipt off), offline, online, reboot or quit.");
  const input = createInterface({ input: process.stdin });
  input.on("line", line => {
    const match = /^([1-4]) (short|long)$/.exec(line.trim());
    if (line === "quit") input.close();
    else if (line === "reboot") { board.reboot(); console.log("Rebooted."); }
    else if (line === "offline" || line === "online") {
      board.setRemoteOffline(line === "offline");
      console.log("Studio is " + line + ".");
    } else if (line.startsWith("receipt ")) {
      const state = line.slice(8).trim();
      try {
        board.actReceipt(state === "off" ? null : state);
        console.log("Later studio slips report " + (state === "off" ? "published" : state) + ".");
      } catch {
        console.log("Use receipt off, or receipt then one of: " + receiptStates.join(", ") + ".");
      }
    }
    else if (match) console.log(board.press(Number(match[1]), match[2]) ? "Event recorded." : "No event binding.");
    else console.log("Use a button number and short or long, receipt, offline, online, reboot or quit.");
  });
  input.on("close", () => void board.close());
}
