// Every /api request goes through apiFetch(): the device's same-origin guard
// refuses a request without the X-Scribe-Request header. There is no login
// and no session (see src/web/CLAUDE.md).

/**
 * fetch() with the X-Scribe-Request header added
 * @param {string} url - API URL
 * @param {RequestInit} options - fetch options
 * @returns {Promise<Response>}
 */
export function apiFetch(url, options = {}) {
  return fetch(url, {
    ...options,
    headers: { ...(options.headers || {}), "X-Scribe-Request": "1" },
  });
}
