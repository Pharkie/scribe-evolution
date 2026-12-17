// SPDX-License-Identifier: CC-BY-NC-SA-4.0
// c++ -std=c++11 scripts/tests/printer_safety.cpp -o /tmp/guard && /tmp/guard
#include "../../src/hardware/PrinterSafety.h"
#include <cassert>
using namespace PrinterSafety;
using Result = Completion::Result;
int main()
{
    static_assert(!revA.verified(), "RevA requires review before live use");
    for (int value = -1; value <= 256; ++value)
        assert(paperReply(value) == (value == 0x12 ? PaperState::IN :
                                      value == 0x72 ? PaperState::OUT : PaperState::ERROR));
    for (int n = 1; n <= 4; n++)
    {
        for (int b = -1; b <= 256; b++)
        {
            int calls = 0;
            bool stopped = false;
            auto result = preflight([&](int q) {
                assert(!stopped);
                ++calls;
                stopped = q == n && b != 0x12;
                return q == n ? b : 0x12;
            });
            assert((result == PaperState::IN) == (b == 0x12));
            if (!stopped) assert(calls == 4);
        }
    }
    for (int b = -1; b <= 256; ++b) {
        assert((errorReply(b) == Fault::None) == (b == 0x12));
        assert((errorReply(b, Fault::TemperatureOrVoltage) == Fault::None) == (b == 0x12));
    }
    assert(errorReply(0x52) == Fault::TemperatureOrVoltage);
    assert(errorReply(0x72) == Fault::TemperatureOrVoltage);
    assert(errorReply(0x32) == Fault::Unrecoverable);
    assert(errorReply(0x1a) == Fault::Cutter);
    assert(errorReply(0x16) == Fault::StatusUnavailable);
    assert(errorReply(-1, Fault::TemperatureOrVoltage) == Fault::TemperatureOrVoltage);
    assert(decode(3,0x52)==PaperState::ERROR);
    assert(decode(4,0x72)==PaperState::OUT);
    assert(decode(2,0x16)==PaperState::OUT);
    assert(decode(2,0x76)==PaperState::ERROR);
    assert(decode(1,0x1a)==PaperState::ERROR);
    for (int ready : {0,1})
    {
        const Profile fake{true,true,ready,10000};
        Completion idle, busy, signal, invalid, unverified;
        assert(unverified.sample(revA,1,ready)==Result::Fault);
        assert(invalid.sample(fake,1,-1)==Result::Fault);
        assert(invalid.sample(fake,2,ready)==Result::Fault);
        for (int ms=0;ms<10000;ms++)
        {
            assert(idle.sample(fake,ms,ready)==Result::Waiting);
            assert(busy.sample(fake,ms,!ready)==Result::Waiting);
        }
        assert(idle.sample(fake,10000,ready)==Result::Fault);
        assert(busy.sample(fake,10000,ready)==Result::Fault);
        assert(signal.sample(fake,0,!ready)==Result::Waiting);
        assert(signal.sample(fake,10,ready)==Result::Waiting);
        assert(signal.sample(fake,509,ready)==Result::Waiting);
        assert(signal.sample(fake,510,!ready)==Result::Waiting);
        assert(signal.sample(fake,530,ready)==Result::Waiting);
        assert(signal.sample(fake,1029,ready)==Result::Waiting);
        assert(signal.sample(fake,1030,ready)==Result::Complete);
    }
}
