// The access keys other apps and scripts use (GET /api/access and its POSTs)
import { apiFetch, errorMessage } from "./http.js";

async function post(path, body) {
  const response = await apiFetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    throw new Error(await errorMessage(response));
  }
}

/** @returns {Promise<Object>} keysRequired, maxClients, grants, clients, withoutKey */
export async function loadAccess() {
  const response = await apiFetch("/api/access");
  if (!response.ok) {
    throw new Error(await errorMessage(response));
  }
  return response.json();
}

export const createKey = (name, key, grants) =>
  post("/api/access/create", { name, key, grants });
export const saveGrants = (name, grants) =>
  post("/api/access/grants", { name, grants });
export const revokeKey = (name) => post("/api/access/revoke", { name });
export const requireKeys = (keysRequired) =>
  post("/api/config", { access: { keysRequired } });
