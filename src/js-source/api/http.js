// Every /api request goes through apiFetch(): the device's same-origin guard
// refuses a request without the X-Scribe-Request header. There is no login
// and no session (see src/web/CLAUDE.md). X-Scribe-Client says the request is
// from one of the board's own pages, which need no access key.

/**
 * fetch() with the X-Scribe-Request and X-Scribe-Client headers added
 * @param {string} url - API URL
 * @param {RequestInit} options - fetch options
 * @returns {Promise<Response>}
 */
export function apiFetch(url, options = {}) {
  return fetch(url, {
    ...options,
    headers: {
      ...(options.headers || {}),
      "X-Scribe-Request": "1",
      "X-Scribe-Client": "page",
    },
  });
}

// GET /api/jobs/{id} is not rate-limited on the device, so the page can ask
// often: a result is shown at most this long after the worker finishes it
const jobPollIntervalMs = 250;
// The content POST and the subsequent print POST share the board's limiter.
const printRequestIntervalMs = 100;

/**
 * The message of a JSON error body ({"error": "..."})
 * @param {Response} response - a failed response
 * @returns {Promise<string>}
 */
export async function errorMessage(response) {
  const data = await response.json();
  return data.error;
}

/**
 * Start a worker job (a POST answered 202 {"job": id}) and wait for it.
 * The device generates content on its worker task; this
 * polls GET /api/jobs/{id} until the job is done or failed. The caller shows
 * that it is generating while the promise is pending.
 * @param {string} url - POST URL (/api/content/{type})
 * @param {RequestInit} options - fetch options; the method is always POST
 * @returns {Promise<{header: string, body: string}>} the finished job
 * @throws {Error} with the device's message when the job is refused, fails or expires
 */
export async function pollJob(url, options = {}) {
  const start = await apiFetch(url, { ...options, method: "POST" });
  if (start.status !== 202) {
    throw new Error(await errorMessage(start));
  }
  const nextPrintTime = performance.now() + printRequestIntervalMs;
  const { job } = await start.json();

  for (;;) {
    const response = await apiFetch(`/api/jobs/${job}`);
    if (!response.ok) {
      throw new Error(await errorMessage(response));
    }
    const result = await response.json();
    if (result.state === "done") {
      const remaining = Math.ceil(nextPrintTime - performance.now());
      if (remaining > 0) {
        await new Promise((resolve) => setTimeout(resolve, remaining));
      }
      return { header: result.header, body: result.body };
    }
    if (result.state === "failed") {
      throw new Error(result.error);
    }
    await new Promise((resolve) => setTimeout(resolve, jobPollIntervalMs));
  }
}
