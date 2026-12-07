// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef RETRY_UTILS_H
#define RETRY_UTILS_H

#include <functional>
#include <stdint.h>

/**
 * @brief Run an operation until it succeeds, with exponential backoff
 *
 * Up to maxAttempts tries, waiting baseDelayMs, then twice that, between
 * them. With a deadline, a further try starts only if it would end (backoff
 * plus attemptBoundMs, the longest one try can take) within deadlineMs of the
 * first try's start, so the whole call stays under the deadline. The waits
 * feed the watchdog only on a task subscribed to it.
 *
 * @param operation returns true on success
 * @param maxAttempts tries in all (-1: maxRetries)
 * @param baseDelayMs first wait (-1: baseDelayMs)
 * @param deadlineMs whole-call limit in ms (0: none)
 * @param attemptBoundMs longest one try can take (used with deadlineMs)
 * @return true if a try succeeded
 */
bool retryWithBackoff(std::function<bool()> operation,
                      int maxAttempts = -1,
                      int baseDelayMs = -1,
                      uint32_t deadlineMs = 0,
                      uint32_t attemptBoundMs = 0);

#endif // RETRY_UTILS_H