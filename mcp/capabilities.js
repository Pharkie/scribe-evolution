import { readFileSync } from "node:fs";
import { z } from "zod";

const mappingSource = readFileSync(new URL("../src/utils/character_mapping.cpp", import.meta.url), "utf8");
const printerSource = readFileSync(new URL("../src/hardware/printer.h", import.meta.url), "utf8");
const columns = Number(printerSource.match(/\bmaxCharsPerLine\s*=\s*(\d+)\s*;/)?.[1]);
if (!Number.isSafeInteger(columns) || columns < 1) throw Error("Could not read the firmware's print width.");

// Read the ordered firmware replacements so preview and firmware share one table.
// C++ hex escapes here are UTF-8 octets. Its other string escapes use JSON notation.
function decodeLiteral(literal) {
  return JSON.parse(literal.replace(/(?:\\x[\da-f]{2})+/gi, bytes =>
    JSON.stringify(Buffer.from(bytes.replace(/\\x/gi, ""), "hex").toString("utf8")).slice(1, -1)));
}
const replacementCalls = [...mappingSource.matchAll(/\binput\.replace\(/g)];
const replacements = [...mappingSource.matchAll(
  /\binput\.replace\(("(?:\\.|[^"\\])*"),\s*("(?:\\.|[^"\\])*")\);/g
)].map(([, from, to]) => [decodeLiteral(from), decodeLiteral(to)]);
if (replacements.length === 0 || replacements.length !== replacementCalls.length)
  throw Error("Could not read the firmware's character replacements.");

const paperMmPerLine = 4;
const feedLines = 2;

function cleanString(message) {
  let clean = message;
  for (const [from, to] of replacements) clean = clean.replaceAll(from, () => to);
  return clean.replace(/[^\x20-\x7e\t\n\r]+/g, " ");
}

function wrap(clean) {
  if (!clean.length) return [];
  const inputLines = clean.split("\n");
  if (clean.endsWith("\n")) inputLines.pop();
  const lines = [];
  for (const line of inputLines) {
    let start = 0;
    while (line.length - start > columns) {
      const limit = start + columns;
      const space = line.lastIndexOf(" ", limit);
      const end = space > start ? space : limit;
      lines.push(line.slice(start, end));
      start = end;
      while (line[start] === " ") start++;
    }
    if (start < line.length || line.length === 0) lines.push(line.slice(start));
  }
  return lines;
}

export function previewLayout(message, { route = "local", sender } = {}) {
  const cleanedText = cleanString(message);
  const lines = wrap(cleanedText);
  // Jobs carry a one-line timestamp. MQTT receivers prepend their own message
  // heading to the body, with a blank line between it and the text.
  const mqttHeading = route === "mqtt" ? wrap(cleanString(sender ? "MESSAGE from " + sender : "MESSAGE")).length + 1 : 0;
  const estimatedHeaderLines = 1 + mqttHeading;
  const estimatedTotalLines = lines.length + estimatedHeaderLines + feedLines;
  return {
    columns, cleanedText, lines,
    altered: cleanedText !== message,
    cleanedBytes: Buffer.byteLength(cleanedText),
    estimatedHeaderLines, feedLines, estimatedTotalLines,
    estimatedPaperMm: estimatedTotalLines * paperMmPerLine,
    paperEstimateIsMinimum: route === "mqtt" && sender === undefined
  };
}

const deviceSchema = z.object({
  printerId: z.string().min(1).optional(),
  printerName: z.string().min(1),
  firmwareVersion: z.string().min(1).optional(),
  maxCharacters: z.number().int().positive(),
  printTracking: z.boolean().optional(),
  httpAccess: z.enum(["trusted-lan", "read-only", "local-print"]).optional(),
  settingsRevisionChecks: z.boolean().optional(),
  settingsRevision: z.string().min(1).optional(),
  memoRevisionChecks: z.boolean().optional()
});
const mqttSchema = z.object({ enabled: z.boolean(), connected: z.boolean() });
const configSchema = z.object({ device: deviceSchema, mqtt: mqttSchema.optional() });
const paper = z.enum(["in", "out", "error", "unknown", "lidOpen"]);
const printerState = z.object({
  paper,
  paperOutSinceMs: z.number().int().nonnegative().nullable(),
  leftOff: z.boolean(),
  waiting: z.number().int().nonnegative()
});
const printerList = z.object({
  ourPrinterId: z.string().min(1),
  discoveredPrinters: z.array(z.object({
    printerId: z.string().min(1), name: z.string().min(1), paper: paper.nullable(),
    status: z.literal("online")
  }))
});

function printerView(device, discovered, Refusal) {
  if (device.printerId && discovered && device.printerId !== discovered.ourPrinterId)
    throw new Refusal("Board identity changed while reading status.");
  return { printerId: device.printerId ?? discovered.ourPrinterId, name: device.printerName,
    firmwareVersion: device.firmwareVersion ?? null };
}

export function registerCapabilities(tool, api, grants, Refusal, toolNames) {
  tool("get_capabilities", "Report firmware support, byte limits and the tools and grants available in this MCP session.",
    z.strictObject({}), async () => {
      const device = deviceSchema.parse((await api("capabilities")).device);
      const discovered = device.printerId ? undefined : printerList.parse(await api("printers"));
      return {
        printer: printerView(device, discovered, Refusal),
        print: { maxBytes: device.maxCharacters, columns, tracking: device.printTracking === true },
        httpAccess: device.httpAccess ?? "legacy",
        settingsRevisionChecks: device.settingsRevisionChecks ?? (device.settingsRevision !== undefined),
        memoRevisionChecks: device.memoRevisionChecks === true,
        grants: [...grants].sort(),
        tools: [...toolNames].sort()
      };
    });

  tool("get_status", "Read the local printer's paper, power guard, queue and MQTT connection, plus discovered online printers.",
    z.strictObject({}), async () => {
      const [rawConfig, rawPrinter, rawDiscovered] = await Promise.all([
        api("capabilities"), api("printer"), api("printers")
      ]);
      const { device, mqtt } = configSchema.parse(rawConfig);
      const status = printerState.parse(rawPrinter);
      const discovered = printerList.parse(rawDiscovered);
      const printer = printerView(device, discovered, Refusal);
      return {
        local: { ...printer, ...status },
        mqtt: mqtt ?? null,
        online: discovered.discoveredPrinters.filter(remote => remote.printerId !== printer.printerId)
      };
    });
}
