import { boardAddress } from "./address.js";
import { boardHeaders, checkKey } from "./key.js";
import { text as readAll } from "node:stream/consumers";
import { execFileSync, spawn } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { once } from "node:events";
import { defaultPath, loadProfile, saveProfile, permissions } from "./profile.js";

export function parseServices(output) {
  return [...new Set(output.split("\n").filter(line => /\bAdd\b/.test(line))
    .map(line => line.trim().match(/\s(scribe-[a-z0-9-]+)$/i)?.[1]?.toLowerCase())
    .filter(Boolean))].map(name => "http://" + name + ".local");
}

async function browse() {
  if (process.platform !== "darwin") throw Error("Specify the board URL after connect on this platform.");
  const browser = spawn("/usr/bin/dns-sd", ["-B", "_http._tcp", "local"], { stdio: ["ignore", "pipe", "ignore"] });
  let output = "";
  browser.stdout.on("data", data => { output += data; });
  const timeout = setTimeout(() => browser.kill(), 4000);
  try { await once(browser, "close"); } finally { clearTimeout(timeout); }
  return parseServices(output);
}

async function get(url, path, key) {
  const response = await fetch(new URL("/api/" + path, url), {
    headers: boardHeaders(key), signal: AbortSignal.timeout(9000), redirect: "error"
  });
  if (path === "capabilities" && response.status === 404) {
    await response.body?.cancel();
    await new Promise(resolve => setTimeout(resolve, 120));
    return get(url, "config", key);
  }
  if (response.status === 401) throw Error(key ? "Board does not know this access key. It may have been revoked." :
    "Board requires an access key. Create one on its Automations page and use connect with --key.");
  if (!response.ok) throw Error("Board refused " + path + " (" + response.status + ").");
  return response.json();
}

export async function identify(url, key) {
  const base = new URL(url);
  if (!["http:", "https:"].includes(base.protocol) || base.href !== base.origin + "/")
    throw Error("Supply a board origin only.");
  const address = await boardAddress(base);
  const { device } = await get(address, "capabilities", key);
  const { ourPrinterId, discoveredPrinters } = await get(address, "printers", key);
  if (!device?.printerId || device.printerId !== ourPrinterId || !device.firmwareVersion ||
      !device.printerName || !Array.isArray(discoveredPrinters))
    throw Error("Could not verify a compatible Scribe Evolution board.");
  return { url: base.origin, printerId: ourPrinterId, name: device.printerName,
    version: device.firmwareVersion, online: discoveredPrinters.filter(p => p.status === "online" &&
      p.printerId !== ourPrinterId).map(({ name, printerId }) => ({ name, printerId })) };
}

function register(path) {
  const name = "scribe-evolution";
  const args = ["--env", "SCRIBE_PROFILE=" + path, "--", process.execPath, join(import.meta.dirname, "server.js")];
  const codex = (...argv) => execFileSync("codex", ["mcp", ...argv], { encoding: "utf8", stdio: ["ignore", "pipe", "pipe"] });
  const entries = JSON.parse(codex("list", "--json"));
  const existing = entries.some(entry => entry.name === name);
  if (!existing) codex("add", name, ...args);
  const saved = JSON.parse(codex("get", name, "--json"));
  if (saved.name !== name || !saved.enabled || saved.transport?.args?.[0] !== args.at(-1) ||
      saved.transport?.env?.SCRIBE_PROFILE !== path)
    throw Error("An incompatible Codex registration exists. Inspect it before replacing it.");
  if (existing) return console.log("Verified existing Codex registration.");
  console.log("Registered scribe-evolution. Start a new Codex session and ask what your printer can do.");
}

export async function setup(argv, path = defaultPath, input = process.stdin) {
  const [command = "find", ...rest] = argv;
  // The key comes from standard input, never an argument, so it stays out of
  // the process list and shell history.
  const withKey = command === "connect" && rest.includes("--key");
  const args = withKey ? rest.filter(arg => arg !== "--key") : rest;
  if (command === "find" || command === "connect") {
    if (withKey && args.length !== 1) throw Error("Pass the board URL with --key.");
    const saved = command === "connect" && existsSync(path) ? loadProfile(path) : undefined;
    const newKey = withKey ? checkKey((await readAll(input)).trim()) : undefined;
    const urls = args.length ? args : await browse();
    // A saved key goes only to the board address it was saved for
    const keyFor = url => newKey ?? (saved?.url === new URL(url).origin ? saved.key : undefined);
    const found = await Promise.allSettled(urls.map(url => identify(url, keyFor(url))));
    const boards = found.filter(r => r.status === "fulfilled").map(r => r.value);
    if (!boards.length) {
      if (args.length === 1) throw found[0].reason;
      throw Error("No compatible board found. Try connect with the board URL.");
    }
    for (const board of boards) console.log(JSON.stringify(board));
    if (command === "find") return;
    if (boards.length !== 1) throw Error("Choose one board by passing its URL to connect.");
    const { url, printerId } = boards[0];
    if (saved) {
      if (saved.printerId !== printerId) throw Error("Profile belongs to another board. Choose another SCRIBE_PROFILE path.");
      // Anyone can claim a printer ID, so it does not prove this address is the board the key is for
      if (saved.url !== url && saved.key && !newKey)
        throw Error("Your access key was saved for " + saved.url + ", so it was not sent to " + url +
          " and the profile is unchanged. If this is your board, use connect with --key and the key again. To use it without a key, run forget-key first.");
      if (saved.url !== url || newKey) saveProfile(path, { ...saved, url, ...(newKey ? { key: newKey } : {}) });
      console.log("Verified existing profile. Permissions preserved.");
    } else {
      saveProfile(path, { url, printerId, grants: [], contacts: [], routine: null, ...(newKey ? { key: newKey } : {}) });
      console.log("Created read-only profile.");
    }
    if (!process.env.SCRIBE_PROFILE) register(path);
    return;
  }
  const profile = loadProfile(path);
  if (command === "register") return register(path);
  if (command === "show") {
    const { key, ...shown } = profile;
    return console.log(JSON.stringify({ ...shown, accessKeySaved: key !== undefined }, null, 2));
  }
  if (command === "history") {
    const log = path + ".history";
    return console.log(existsSync(log) ? readFileSync(log, "utf8").trim() : "No recorded calls.");
  }
  if (command === "allow" || command === "revoke") {
    if (!args.length || !args.every(a => permissions.includes(a)))
      throw Error("Choose permissions from " + permissions.join(", "));
    profile.grants = command === "allow" ? [...new Set([...profile.grants, ...args])] :
      profile.grants.filter(g => !args.includes(g));
  } else if (command === "contact" || command === "forget") {
    const [alias, id] = args;
    if (!alias || alias.trim() !== alias) throw Error("Enter a contact alias.");
    profile.contacts = profile.contacts.filter(c => c.alias.toLowerCase() !== alias.toLowerCase());
    if (command === "contact") {
      const board = await identify(profile.url, profile.key);
      const matches = board.online.filter(p => p.printerId === id);
      if (board.printerId !== profile.printerId || matches.length !== 1 ||
          [board, ...board.online].filter(p => p.name.toLowerCase() === matches[0].name.toLowerCase()).length !== 1)
        throw Error("Choose a uniquely named online printer by its exact ID.");
      profile.contacts.push({ alias, ...matches[0] });
    }
  } else if (command === "routine") {
    const [button, press, file, hours] = args;
    if (!file || !Number.isInteger(Number(hours)) || Number(hours) < 1 || Number(hours) > 24)
      throw Error("Use routine BUTTON short|long FILE HOURS (1 to 24).");
    profile.routine = { button: Number(button), press, file: resolve(file),
      expires: Date.now() + Number(hours) * 3600000, paused: true };
  } else if (command === "forget-key") delete profile.key;
  else if (command === "remove-routine") profile.routine = null;
  else if ((command === "pause" || command === "resume") && profile.routine)
    profile.routine.paused = command === "pause";
  else throw Error("Use find, connect, register, show, history, allow, revoke, contact, forget, forget-key, routine, pause, resume or remove-routine.");
  saveProfile(path, profile);
  console.log("Profile updated. Restart active MCP sessions and listeners to use it.");
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  setup(process.argv.slice(2)).catch(error => {
    console.error(error.stderr ? "Codex CLI registration failed. Check codex mcp list." : error.message);
    process.exitCode = 1;
  });
}
