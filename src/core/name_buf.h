// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef NAME_BUF_H
#define NAME_BUF_H

#include <config/system_constants.h>

// A device name returned by value: a fixed char array, no heap, and no
// thread_local (see the thread_local rule in the root CLAUDE.md). Hold the
// NameBuf itself, not the pointer from c_str(), or the pointer dangles.
struct NameBuf
{
    char text[stringBufferSize];
    const char *c_str() const { return text; }
    bool empty() const { return text[0] == '\0'; }
};

#endif
