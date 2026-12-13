// Run the same listener and build helper against an in-memory board. No I/O to a device.
import { composeBriefing } from "./briefing.js";
import { createListener } from "./listener.js";
import { runBuildResult } from "./build-result.js";

const now = new Date(2026, 11, 14, 8, 15);
const board = { printerId: "da42", bootId: "demo", sequence: 0, uptimeMs: 10000, events: [] };
const jobs = new Map();
function enqueue({ message, requestId }) {
  if (jobs.has(requestId)) throw Error("Duplicate print request.");
  jobs.set(requestId, message);
  console.log("\n" + message);
}

const tick = createListener({
  printerId: board.printerId, button: 2, press: "long", source: { kind: "json" },
  cooldownMs: 60000, expiresAt: now.getTime() + 60000
}, {
  poll: async () => board, print: enqueue, isPaused: async () => false, now: () => now.getTime(),
  readBriefing: () => composeBriefing({
    updatedAt: now.toISOString(), weather: "8 C, rain after lunch",
    calendar: [
      { start: new Date(2026, 11, 14, 9, 30).toISOString(), title: "Design review" },
      { start: new Date(2026, 11, 14, 11).toISOString(), title: "Project catch-up" }
    ],
    tasks: [{ title: "Book train tickets", done: false }, { title: "Send revised drawings", done: false }]
  }, now)
});

console.log("Simulated long press on button 2");
await tick();
board.events.push({ button: 2, press: "long", sequence: ++board.sequence, uptimeMs: board.uptimeMs });
if (await tick() !== "queued" || await tick() !== "idle") throw Error("Gesture failed.");

console.log("\nSimulated build completion");
const run = { send: true, project: "Scribe Evolution", runId: "demo-42", result: "passed", printerId: board.printerId };
const deps = {
  url: "http://demo.invalid",
  fetchBoard: async (url, options) => {
    if (url.pathname === "/api/capabilities") return Response.json({
      device: { printerId: board.printerId, printTracking: true, maxCharacters: 1000 }
    });
    if (url.pathname === "/api/print-status") return jobs.has(url.searchParams.get("id"))
      ? Response.json({ state: "queued" })
      : Response.json({ error: "Unknown or expired print request" }, { status: 404 });
    if (url.pathname !== "/api/print-local") throw Error("Unexpected route.");
    enqueue(JSON.parse(options.body));
    return new Response(null);
  }
};
await runBuildResult(run, deps);
const repeat = await runBuildResult(run, deps);
if (!repeat.existing || jobs.size !== 2) throw Error("Expected two slips.");
console.log("\nTwo simulated slips. Repeated events produced no extra copies.");
