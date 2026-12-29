// SPDX-License-Identifier: CC-BY-NC-SA-4.0
import {
  createKey,
  loadAccess,
  requireKeys,
  revokeKey,
  saveGrants,
} from "../api/access.js";

const labels = {
  local: "Print on this printer",
  mqtt: "Send to other printers",
  "paper-check": "Check the paper",
  queue: "Read waiting and sent slips",
  memos: "Read and edit memos",
  content: "Fetch jokes, quotes and news",
  buttons: "Change what the buttons do",
  events: "Read button events",
  settings: "Change LED brightness",
  leds: "Play LED effects",
  access: "See and revoke keys",
};

// 128 random bits. Made here, so the printer never sends a key back.
function newKey() {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return (
    "scr_" +
    Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("")
  );
}

export function createAccessStore() {
  return {
    state: null, // GET /api/access, null until it answers
    error: "",
    busy: false,
    name: "",
    grants: ["local"],
    created: null, // {name, key}: shown until the owner puts it away
    editGrants: [],
    open: "", // one panel at a time: "new", "edit NAME" or "revoke NAME"

    get full() {
      return this.state.clients.length >= this.state.maxClients;
    },
    show(panel) {
      this.open = panel;
      this.error = "";
    },
    label(grant) {
      return labels[grant];
    },
    summary(grants) {
      return grants.length
        ? grants.map((grant) => labels[grant]).join(" · ")
        : "Read the printer’s status only";
    },
    ago(ms) {
      const minutes = Math.floor(ms / 60000);
      if (minutes < 1) return "just now";
      const relative = new Intl.RelativeTimeFormat("en-GB");
      if (minutes < 60) return relative.format(-minutes, "minute");
      const hours = Math.floor(minutes / 60);
      return hours < 48
        ? relative.format(-hours, "hour")
        : relative.format(-Math.floor(hours / 24), "day");
    },

    // Run one change, then show what the printer now holds
    async run(change) {
      this.busy = true;
      this.error = "";
      try {
        await change();
        this.state = await loadAccess();
      } catch (error) {
        this.error = error.message;
      }
      this.busy = false;
    },
    load() {
      return this.run(async () => {});
    },
    create() {
      const name = this.name.trim();
      const key = newKey();
      return this.run(async () => {
        await createKey(name, key, this.grants);
        this.created = { name, key };
        this.name = "";
        this.grants = ["local"];
        this.open = "";
      });
    },
    edit(client) {
      this.show("edit " + client.name);
      this.editGrants = [...client.grants];
    },
    save(name) {
      return this.run(async () => {
        await saveGrants(name, this.editGrants);
        this.open = "";
      });
    },
    revoke(name) {
      return this.run(async () => {
        await revokeKey(name);
        this.open = "";
        if (this.created?.name === name) this.created = null;
      });
    },
    setRequired(keysRequired) {
      return this.run(() => requireKeys(keysRequired));
    },
  };
}
