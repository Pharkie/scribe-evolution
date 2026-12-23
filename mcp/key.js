// The board access key a client sends, if it has one (see permissions.md).
export const keyPattern = /^scr_[0-9a-f]{32}$/;

export function checkKey(key) {
  if (!keyPattern.test(key)) throw Error("Expected an access key of scr_ and 32 hex digits.");
  return key;
}

// SCRIBE_KEY for programs set up by environment variables. Unset means no key.
export function keyFromEnv(env) {
  return env.SCRIBE_KEY ? checkKey(env.SCRIBE_KEY) : undefined;
}

export function boardHeaders(key) {
  return { "X-Scribe-Request": "1", "Content-Type": "application/json", ...(key ? { "X-Scribe-Key": key } : {}) };
}
