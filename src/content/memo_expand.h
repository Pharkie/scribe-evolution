// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#ifndef MEMO_EXPAND_H
#define MEMO_EXPAND_H

// Appends memo to out (empty on entry) with each [placeholder] replaced by
// expand(placeholder), left to right; expanded text is not read again. False
// if memory ran out, and out is then incomplete. Arduino's String reports that
// only through concat() and "!string": `+` and operator= can silently drop
// text. A template so that scripts/tests/memo_expand.cpp can run it.
template <typename Text, typename Expand>
bool expandMemo(const Text &memo, Text &out, Expand expand)
{
    if (!memo)
    {
        return false;
    }
    unsigned int done = 0;
    int start = 0;
    while ((start = memo.indexOf('[', done)) != -1)
    {
        const int end = memo.indexOf(']', start);
        if (end == -1)
        {
            break; // No closing bracket
        }
        const Text placeholder = memo.substring(start, end + 1);
        if (!placeholder)
        {
            return false;
        }
        const Text value = expand(placeholder);
        if (!value || !out.concat(memo.c_str() + done, start - done) || !out.concat(value))
        {
            return false;
        }
        done = end + 1;
    }
    return out.concat(memo.c_str() + done, memo.length() - done);
}

#endif // MEMO_EXPAND_H
