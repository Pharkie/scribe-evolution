// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#pragma once
// USB diagnostics only. No printer power, pull changes or serial queries.
#ifndef RELEASE_BUILD
void startDtrTrace();
void pollDtrTrace();
void markDtrTrace(const char *event);
#else
inline void markDtrTrace(const char *) {}
#endif
