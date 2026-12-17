// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#pragma once
#include <stdint.h>
#include <initializer_list>

enum class PaperState : uint8_t { UNKNOWN, IN, OUT, ERROR };

namespace PrinterSafety
{
// No runtime override. Values require electrical and mechanical bench evidence.
// A buffer-ready signal alone does not qualify as completion.
constexpr int feedLines = 1;
// Both negative results block printing. Distinguish a completely silent
// receive window from a rejected exchange in development diagnostics.
constexpr int noReply = -2;

struct Profile
{
    bool railAndShutdownVerified;
    bool dtrTracksMotion;
    int readyLevel;
    uint32_t maxPoweredMs;
    constexpr bool verified() const
    {
        return railAndShutdownVerified && dtrTracksMotion &&
               (readyLevel == 0 || readyLevel == 1) &&
               maxPoweredMs > 0 && maxPoweredMs < 0x80000000u;
    }
};
constexpr Profile revA{false, false, -1, 0};

// Cashino p. 42, DLE EOT 3. Bit 6 cannot distinguish head temperature
// from voltage. Only a valid normal byte clears a previously observed fault.
enum class Fault : uint8_t { None, TemperatureOrVoltage, Unrecoverable, Cutter, StatusUnavailable };
inline Fault errorReply(int value, Fault previous = Fault::None)
{
    if (value == 0x12) return Fault::None;
    if (value >= 0 && value <= 255 && (value & 0x97) == 0x12) {
        if (value & 0x40) return Fault::TemperatureOrVoltage;
        if (value & 0x20) return Fault::Unrecoverable;
        if (value & 0x08) return Fault::Cutter;
    }
    return previous == Fault::None ? Fault::StatusUnavailable : previous;
}

// Observed on the paired unit. Neither value independently identifies
// lid position. An unexpected byte never qualifies as paper present.
inline PaperState paperReply(int byte)
{
    if (byte == 0x12) return PaperState::IN;
    if (byte == 0x72) return PaperState::OUT;
    return PaperState::ERROR;
}

// Cashino pp. 40–43. Accept only the exact idle bytes seen on this
// revision. A reply has no sequence number. Abort on the first ambiguity.
inline PaperState decode(int n, int byte)
{
    if (n < 1 || n > 4 || byte < 0 || byte > 255 || (byte & 0x93) != 0x12)
        return PaperState::ERROR;
    if (n == 2 && !(byte & 0x40) && (byte & 0x24)) return PaperState::OUT;
    if (n == 4 && (byte & 0x60) == 0x60) return PaperState::OUT;
    return byte == 0x12 ? PaperState::IN : PaperState::ERROR;
}

// Never poll after a print. A missing or ambiguous response ends the
// transaction instead of allowing a late byte to answer another question.
template<class Ask>
PaperState preflight(Ask ask)
{
    for (int n : {3, 2, 4, 1})
    {
        const auto result = decode(n, ask(n));
        if (result != PaperState::IN) return result;
    }
    return PaperState::IN;
}

// Future completion rule, conditional on a validated DTR profile. Require
// busy after TX drained, then a continuous ready interval. No timer-only pass.
struct Completion
{
    enum class Result { Waiting, Complete, Fault };
    bool busy = false;
    bool settling = false;
    uint32_t since = 0;
    Result result = Result::Waiting;
    Result sample(const Profile &profile, uint32_t elapsed, int level)
    {
        if (result != Result::Waiting) return result;
        if (!profile.verified() || elapsed >= profile.maxPoweredMs || (level != 0 && level != 1))
            return result = Result::Fault;
        if (level != profile.readyLevel)
        {
            busy = true;
            settling = false;
        }
        else if (busy)
        {
            if (!settling) { since = elapsed; settling = true; }
            if (elapsed - since >= 500) return result = Result::Complete;
        }
        return Result::Waiting;
    }
};
}
