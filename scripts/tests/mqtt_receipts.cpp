// Host test of src/core/receipt_protocol.h, the firmware's receipt decisions:
// c++ -std=c++11 scripts/tests/mqtt_receipts.cpp -o /tmp/receipts && /tmp/receipts
// With --replay it reads commands and prints states, so that
// scripts/tests/mqtt_receipts.py can compare it with the reference model.
#include "../../src/core/receipt_protocol.h"
#undef NDEBUG
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <deque>
#include <iostream>
#include <string>

using namespace ReceiptProtocol;
using Verdict = Ledger::Verdict;

static const char *const sender = "a1b2c3";
static const char *const receiver = "d4e5f6";

static std::string uuid(int n)
{
    char id[37];
    snprintf(id, sizeof(id), "00000000-0000-4000-8000-%012d", n);
    return id;
}

// The receiver as the firmware wires it: a ledger and the eight-slot queue
struct Receiver {
    Ledger ledger;
    std::deque<int> queue;
    int enqueued = 0;

    Verdict receive(const std::string &id, uint8_t content, uint32_t now, bool held = false, const char *from = sender)
    {
        const uint8_t digest[32] = {content};
        const auto admission = ledger.admit(from, id.c_str(), digest, now);
        if (admission.verdict != Verdict::Reserved) return admission.verdict;
        if (queue.size() < 8) {
            queue.push_back(admission.slot);
            ++enqueued;
            ledger.admitted(admission.slot, held);
        } else {
            ledger.refused(admission.slot, true, now);
        }
        return admission.verdict;
    }
    void finish(bool sent, uint32_t now)
    {
        ledger.finish(queue.front(), sent, now);
        queue.pop_front();
    }
    // The one receipt due, or "none"
    std::string say()
    {
        Receipt receipt;
        if (!ledger.takeReceipt(receipt)) return "none";
        const std::string text = stateName(receipt.state);
        assert(!ledger.takeReceipt(receipt));
        assert(!ledger.receiptDue());
        return text;
    }
    void drain()
    {
        Receipt receipt;
        while (ledger.takeReceipt(receipt)) {}
    }
};

static State shown(const SendBook &book, const std::string &id)
{
    State state;
    assert(book.lookup(id.c_str(), state));
    return state;
}

static void ids()
{
    const std::string id = uuid(1);
    assert(validRequestId(id.c_str(), 36));
    assert(validRequestId("ABCDEF00-0000-8000-8000-00000000000f", 36));
    assert(!validRequestId(nullptr, 36));
    assert(!validRequestId(id.c_str(), 35));
    assert(!validRequestId((id + "0").c_str(), 37));
    assert(!validRequestId("00000000-0000-4000-8000-00000000000g", 36));
    assert(!validRequestId("000000000000-4000-8000-0000-00000000", 36));
    assert(validDeviceId("0", 1) && validDeviceId("a1b2c3d4", 8));
    for (const char *bad : {"", "0a", "A1", "a1b2c3d4e", "a/b", "+", "#", "a b"}) assert(!validDeviceId(bad, strlen(bad)));
    assert(!validDeviceId(nullptr, 1));
    assert(!validDeviceId("a\0b", 3)); // an escaped NUL in the JSON

    State state;
    for (const char *good : {"accepted", "held", "full", "sent", "failed", "conflict"}) {
        assert(parseReceiptState(good, state) && strcmp(stateName(state), good) == 0);
    }
    for (const char *bad : {"", "pending", "offline", "unconfirmed", "Sent"}) assert(!parseReceiptState(bad, state));
    assert(!parseReceiptState(nullptr, state));

    uint8_t random[16];
    memset(random, 0xff, sizeof(random));
    char made[37];
    formatUuid4(random, made);
    assert(strcmp(made, "ffffffff-ffff-4fff-bfff-ffffffffffff") == 0);
    assert(validRequestId(made, strlen(made)));
}

static Topic parse(const std::string &topic, std::string &publisher)
{
    char out[9] = "unset";
    const Topic kind = parseTopic(topic.data(), topic.size(), receiver, out);
    publisher = out;
    return kind;
}

static void topics()
{
    char topic[topicSize];
    std::string publisher;
    makeTopic(topic, jobsKind, receiver, sender);
    assert(strcmp(topic, "scribe-evolution/v1/jobs/d4e5f6/a1b2c3") == 0);
    assert(parse(topic, publisher) == Topic::Job && publisher == sender);
    makeTopic(topic, receiptsKind, receiver, sender);
    assert(strcmp(topic, "scribe-evolution/v1/receipts/d4e5f6/a1b2c3") == 0);
    assert(parse(topic, publisher) == Topic::Receipt && publisher == sender);
    makeTopic(topic, jobsKind, receiver, anyPublisher);
    assert(strcmp(topic, "scribe-evolution/v1/jobs/d4e5f6/+") == 0);
    makeTopic(topic, receiptsKind, "ffffffff", "eeeeeeee"); // the longest fits
    assert(strcmp(topic, "scribe-evolution/v1/receipts/ffffffff/eeeeeeee") == 0);
    assert(strlen(topic) + 1 == topicSize);

    // Another device's, a level too few or too many, and a publisher that is no ID
    const std::string root = topicRoot;
    for (const std::string &tail : {std::string("jobs/beef/a1b2c3"), std::string("receipts/a1b2c3/d4e5f6"),
                                    std::string("jobs/d4e5f6"), std::string("jobs/d4e5f6/"),
                                    std::string("jobs/d4e5f6a1b2c3"), std::string("jobs/d4e5f67/a1b2c3"),
                                    std::string("jobs/d4e5f6/a1b2c3/"), std::string("jobs/d4e5f6/a1b2c3/x"),
                                    std::string("jobs//d4e5f6/a1b2c3"), std::string("jobs/d4e5f6/a1b2c3d4e"),
                                    std::string("jobs/d4e5f6/A1"), std::string("jobs/d4e5f6/+"),
                                    std::string("jobs/d4e5f6/a\nb"), std::string("jobs/d4e5f6/a\0b", 15),
                                    std::string("other/d4e5f6/a1b2c3"), std::string("d4e5f6/a1b2c3"),
                                    std::string("jobs"), std::string()}) {
        assert(parse(root + tail, publisher) == Topic::Refused);
        assert(publisher == "unset");
    }
    for (const char *other : {"", "scribe-evolution/print/desk", "scribe-evolution/status/a1b2c3",
                              "scribe-evolution/v1", "scribe-evolution/v2/jobs/d4e5f6/a1b2c3"})
        assert(parse(other, publisher) == Topic::Other);
    char out[9];
    makeTopic(topic, jobsKind, receiver, "beef"); // the same topic, on the device it is not for
    assert(parseTopic(topic, strlen(topic), sender, out) == Topic::Refused);
    assert(parseTopic(nullptr, 0, receiver, out) == Topic::Other);
}

static Field field(const std::string &text) { return {text.data(), text.size()}; }

static void envelopes()
{
    const std::string id = uuid(1), from = sender, to = receiver, longer = from + "0", other = "beef", empty;
    assert(validEnvelope(field(id), field(from), field(to), sender, receiver));
    // The body names another sender or receiver than the topic
    for (const std::string &bad : {other, longer, empty, to}) assert(!validEnvelope(field(id), field(bad), field(to), sender, receiver));
    for (const std::string &bad : {other, longer, empty, from}) assert(!validEnvelope(field(id), field(from), field(bad), sender, receiver));
    assert(!validEnvelope(field(other), field(from), field(to), sender, receiver));
    // Fields that are missing or not strings
    const Field none = {nullptr, 0};
    assert(!validEnvelope(none, field(from), field(to), sender, receiver));
    assert(!validEnvelope(field(id), none, field(to), sender, receiver));
    assert(!validEnvelope(field(id), field(from), none, sender, receiver));
    assert(!validEnvelope(field(id), field(std::string("a1b2c3\0", 7)), field(to), sender, receiver));
}

static void discoveryStatus()
{
    assert(!reportsOffline(false, false));
    assert(!reportsOffline(true, true)); // a full queue answers full
    assert(reportsOffline(true, false));
}

static void packets()
{
    assert(freshPacket(false, false));
    assert(!freshPacket(true, false) && !freshPacket(false, true) && !freshPacket(true, true));
}

static void receiverStates()
{
    Receiver r;
    assert(r.say() == "none");
    assert(r.receive(uuid(1), 1, 0) == Verdict::Reserved);
    assert(r.say() == "accepted");
    // The same bytes repeat the known receipt and never print again
    assert(r.receive(uuid(1), 1, 5) == Verdict::Known);
    assert(r.say() == "accepted" && r.enqueued == 1);
    // Different bytes are refused, and leave the first request alone
    assert(r.receive(uuid(1), 2, 6) == Verdict::Conflict);
    assert(r.say() == "conflict" && r.enqueued == 1);
    // Another sender may use the same ID
    assert(r.receive(uuid(1), 2, 7, false, "beef") == Verdict::Reserved);
    r.drain();
    r.ledger.hold();
    assert(r.ledger.receiptDue());
    r.drain();
    r.ledger.hold(); // still held: nothing new to say
    assert(!r.ledger.receiptDue());
    r.finish(true, 8);
    assert(r.say() == "sent");
    r.finish(false, 9);
    assert(r.say() == "failed");
    assert(r.receive(uuid(1), 2, 10, false, "beef") == Verdict::Known);
    assert(r.say() == "failed" && r.enqueued == 2);
    // Out of paper on arrival
    r.receive(uuid(2), 1, 11, true);
    assert(r.say() == "held");
}

static void finishBeforeAdmitted()
{
    // The printer task can finish a slip before the MQTT task reports it queued
    Ledger ledger;
    const uint8_t digest[32] = {};
    const int slot = ledger.admit(sender, uuid(1).c_str(), digest, 0).slot;
    assert(!ledger.receiptDue());
    ledger.finish(slot, true, 1);
    ledger.admitted(slot, false);
    Receipt receipt;
    assert(ledger.takeReceipt(receipt) && receipt.state == State::Sent);
    assert(strcmp(receipt.sender, sender) == 0 && uuid(1) == receipt.id);
    assert(!ledger.takeReceipt(receipt));
    ledger.finish(slot, false, 2); // a finished slip keeps its result
    ledger.finish(0, true, 2);
    ledger.finish(capacity + 1, true, 2);
    assert(!ledger.receiptDue());
}

static void refusals()
{
    Ledger ledger;
    const uint8_t digest[32] = {};
    Receipt receipt;
    ledger.refused(ledger.admit(sender, uuid(1).c_str(), digest, 0).slot, true, 0);
    assert(ledger.takeReceipt(receipt) && receipt.state == State::Full);
    // Out of memory, a safety stop or a slip too long: nothing to do with room
    ledger.refused(ledger.admit(sender, uuid(2).c_str(), digest, 0).slot, false, 0);
    assert(ledger.takeReceipt(receipt) && receipt.state == State::Failed);
}

static void receiptNotPublished()
{
    Receiver r;
    Receipt receipt;
    r.receive(uuid(1), 1, 0);
    assert(r.ledger.takeReceipt(receipt) && receipt.state == State::Accepted);
    r.ledger.notPublished(receipt);
    assert(r.say() == "accepted" && r.enqueued == 1);
    // The slip printed meanwhile, so the state then is what it says
    r.ledger.notPublished(receipt);
    r.finish(true, 1);
    assert(r.say() == "sent");
    // A conflict stays one
    r.receive(uuid(1), 2, 2);
    assert(r.ledger.takeReceipt(receipt) && receipt.state == State::Conflict);
    r.ledger.notPublished(receipt);
    assert(r.say() == "conflict");
    // Another sender's record, or one that has expired, is left alone
    strcpy(receipt.sender, "beef");
    r.ledger.notPublished(receipt);
    assert(!r.ledger.receiptDue());
    strcpy(receipt.sender, sender);
    r.ledger.expire(60001);
    r.ledger.notPublished(receipt);
    assert(!r.ledger.receiptDue());
}

static void queueFull()
{
    Receiver r;
    for (int i = 0; i < 8; ++i) r.receive(uuid(i), 1, 0);
    r.drain();
    r.receive(uuid(8), 1, 0);
    assert(r.say() == "full" && r.enqueued == 8);
    r.finish(true, 1); // room again, but the refused slip stays refused
    r.drain();
    assert(r.receive(uuid(8), 1, 2) == Verdict::Known);
    assert(r.say() == "full" && r.enqueued == 8);
}

static void ledgerFull()
{
    Receiver r;
    for (int i = 0; i < 16; ++i) assert(r.receive(uuid(i), 1, 0) == Verdict::Reserved);
    r.drain();
    // Protected: eight active, eight refused less than 60 s ago
    assert(r.receive(uuid(16), 1, 59999) == Verdict::Dropped);
    assert(!r.ledger.receiptDue() && r.enqueued == 8);
    assert(r.receive(uuid(16), 1, 60000) == Verdict::Reserved);
}

static void allPinned()
{
    // Sixteen jobs that may still print. No age frees one.
    Ledger ledger;
    const uint8_t digest[32] = {};
    int first = 0;
    for (int i = 0; i < 16; ++i) {
        const auto admission = ledger.admit(sender, uuid(i).c_str(), digest, 0);
        assert(admission.verdict == Verdict::Reserved);
        if (i % 3) ledger.admitted(admission.slot, i % 3 == 2);
        if (!i) first = admission.slot;
    }
    for (uint32_t now : {60000u, 3600000u, 0x80000000u, 0xffffffffu})
        assert(ledger.admit(sender, uuid(99).c_str(), digest, now).verdict == Verdict::Dropped);
    ledger.finish(first, true, 5);
    assert(ledger.admit(sender, uuid(99).c_str(), digest, 60004).verdict == Verdict::Dropped);
    // Age alone does not free a record whose result is still to be told
    ledger.expire(60005);
    Receipt receipt;
    assert(ledger.takeReceipt(receipt) && uuid(0) == receipt.id && receipt.state == State::Sent);
    ledger.notPublished(receipt);
    // but a new slip may have its place, and takes no other
    assert(ledger.admit(sender, uuid(99).c_str(), digest, 60005).verdict == Verdict::Reserved);
    assert(ledger.admit(sender, uuid(98).c_str(), digest, 0xffffffffu).verdict == Verdict::Dropped);
}

static void outage()
{
    // The network is away for far longer than a record is kept
    for (uint32_t start : {0u, 0xffffffffu - 1000u, 0xffffffffu - 600000u}) {
        Receiver r;
        Receipt receipt;
        r.receive(uuid(1), 1, start);
        r.drain();
        r.finish(true, start + 1000);
        for (uint32_t ms = 1000; ms <= 3600000; ms += 7000) r.ledger.expire(start + ms);
        const uint32_t back = start + 3600000;
        assert(r.receive(uuid(1), 1, back) == Verdict::Known && r.enqueued == 1); // and no second print
        assert(r.say() == "sent");
        r.ledger.expire(back); // told, so it may go
        assert(r.receive(uuid(1), 1, back) == Verdict::Reserved);

        // A conflict is told too
        Receiver c;
        c.receive(uuid(1), 1, start);
        c.finish(true, start);
        c.drain();
        c.receive(uuid(1), 2, start + 1);
        c.ledger.expire(start + 60000);
        assert(c.say() == "conflict");

        // Sixteen untold results do not stop printing: the oldest gives way
        Receiver full;
        for (int i = 0; i < 16; ++i) {
            full.receive(uuid(i), 1, start);
            full.finish(true, start + 1000 + (i == 5 ? 0 : 10 + i));
        }
        assert(full.receive(uuid(20), 1, start + 60999) == Verdict::Dropped);
        assert(full.receive(uuid(20), 1, start + 70000) == Verdict::Reserved && full.enqueued == 17);
        full.finish(true, start + 70001);
        int told = 0;
        while (full.ledger.takeReceipt(receipt)) {
            assert(uuid(5) != receipt.id && receipt.state == State::Sent);
            ++told;
        }
        assert(told == 16);
    }
}

static void rejected()
{
    // A heading too long, or a memo that grew: admitted, never queued
    Ledger ledger;
    const uint8_t digest[32] = {};
    Receipt receipt;
    const int slot = ledger.admit(sender, uuid(1).c_str(), digest, 0).slot;
    assert(ledger.rejected(slot, 1) && !ledger.rejected(slot, 1));
    assert(ledger.takeReceipt(receipt) && receipt.state == State::Failed);
    assert(ledger.admit(sender, uuid(1).c_str(), digest, 2).verdict == Verdict::Known);
    // One that was queued keeps its state: closing it changes nothing
    const int queued = ledger.admit(sender, uuid(2).c_str(), digest, 0).slot;
    ledger.admitted(queued, false);
    assert(!ledger.rejected(queued, 1));
    ledger.finish(queued, true, 2);
    assert(!ledger.rejected(queued, 3) && !ledger.rejected(0, 3));
    while (ledger.takeReceipt(receipt)) {}
    assert(receipt.state == State::Sent);
}

static void knownPrinters()
{
    const uint32_t expiry = 300000;
    // Heard first as offline, as after this printer's own restart
    Peers peers;
    assert(peers.route("desk").kind(true) == Route::ByName);
    peers.heard("d4e5f6", "desk", false, 0, 0, expiry);
    assert(peers.route("desk").kind(true) == Route::Offline);
    peers.heard("d4e5f6", "desk", true, 1, 1, expiry);
    assert(peers.route("desk").kind(true) == Route::WithReceipts);
    assert(strcmp(peers.route("desk").receiver(), "d4e5f6") == 0);
    assert(strcmp(peers.nameOf("d4e5f6"), "desk") == 0 && !*peers.nameOf("beef"));
    // Silent: offline after the limit, and for good, across the clock's wrap
    peers.expire(1 + expiry, expiry);
    assert(peers.route("desk").kind(true) == Route::WithReceipts);
    peers.expire(2 + expiry, expiry);
    assert(peers.route("desk").kind(true) == Route::Offline);
    peers.expire(5, expiry);
    assert(peers.route("desk").kind(true) == Route::Offline);
    // The offline message is written at connect, so its name can be the old one
    peers.heard("d4e5f6", "study", true, 1, 10, expiry);
    peers.heard("d4e5f6", "desk", false, 0, 11, expiry);
    assert(peers.route("study").kind(true) == Route::Offline && peers.route("desk").kind(true) == Route::ByName);
    // Cleared while offline: forgotten. While online: kept.
    peers.forget("d4e5f6");
    assert(peers.route("study").kind(true) == Route::ByName);
    peers.heard("d4e5f6", "study", true, 1, 12, expiry);
    peers.forget("d4e5f6");
    assert(peers.route("study").kind(true) == Route::WithReceipts);
    // No name: nothing to route by, but a known name stays
    peers.heard("beef", nullptr, true, 1, 13, expiry);
    assert(!*peers.nameOf("beef"));
    peers.heard("d4e5f6", nullptr, true, 1, 13, expiry);
    assert(strcmp(peers.nameOf("d4e5f6"), "study") == 0);
    // Two of one name, and text longer than is kept
    peers.heard("cafe", "study", true, 1, 14, expiry);
    assert(peers.route("study").kind(true) == Route::ByName);
    const std::string text(200, 'x');
    peers.heard("f00d", text.c_str(), true, 1, 15, expiry);
    assert(strlen(peers.nameOf("f00d")) == Peers::textSize - 1);
}

static void crowdedPeers()
{
    const uint32_t expiry = 300000;
    const auto id = [](int n) { return std::to_string(n + 1); };
    const auto known = [&](const Peers &peers, int n) { return *peers.nameOf(id(n).c_str()) != '\0'; };
    Peers peers;
    for (int i = 0; i < Peers::capacity; ++i) peers.heard(id(i).c_str(), "p", true, 1, i, expiry);
    peers.heard(id(20).c_str(), "p", true, 1, 100, expiry);
    assert(!known(peers, 20)); // all are online
    peers.heard(id(7).c_str(), "p", false, 0, 200, expiry);
    peers.heard(id(4).c_str(), "p", false, 0, 201, expiry);
    peers.heard(id(21).c_str(), "p", false, 0, 202, expiry);
    assert(!known(peers, 21)); // an offline one takes nobody's place
    // Offline first, though every online one was heard longer ago
    peers.heard(id(22).c_str(), "p", true, 1, 203, expiry);
    assert(known(peers, 22) && !known(peers, 7) && known(peers, 4) && known(peers, 0));
    peers.heard(id(23).c_str(), "p", true, 1, 204, expiry);
    assert(known(peers, 23) && !known(peers, 4));
    // then the longest unheard, once it is stale
    peers.heard(id(24).c_str(), "p", true, 1, expiry, expiry);
    assert(!known(peers, 24));
    peers.heard(id(24).c_str(), "p", true, 1, expiry + 1, expiry);
    assert(known(peers, 24) && !known(peers, 0) && known(peers, 1));
}

static void headings()
{
    Route unknown, printer;
    printer.add("d4e5f6", 6, true, 1);
    assert(!printer.refusesHeader(100, 100) && printer.refusesHeader(101, 100));
    assert(!unknown.refusesHeader(101, 100)); // perhaps not a printer at all
}

static void expiryAndWrap()
{
    for (uint32_t end : {1000u, 0xffffffffu - 30000u, 0xffffffffu}) {
        Receiver r;
        r.receive(uuid(1), 1, end - 10);
        r.finish(true, end);
        assert(r.say() == "sent");
        assert(r.receive(uuid(1), 1, end) == Verdict::Known); // before the clock wraps
        assert(r.receive(uuid(1), 1, end + 59999) == Verdict::Known);
        assert(r.say() == "sent" && r.enqueued == 1);
        // Expiry ends the guarantee: the same bytes are a new slip
        assert(r.receive(uuid(1), 1, end + 60000) == Verdict::Reserved && r.enqueued == 2);

        SendBook book;
        assert(book.begin(uuid(1).c_str(), receiver, true, end));
        assert(book.tick(end) == 0);
        assert(book.tick(end + 9999) == 0 && shown(book, uuid(1)) == State::Pending);
        assert(book.tick(end + 10000) == 1 && shown(book, uuid(1)) == State::Unconfirmed);
        assert(book.tick(end + 10001) == 0);
    }
}

static void receiverRestart()
{
    SendBook book;
    book.begin(uuid(1).c_str(), receiver, true, 0);
    Receiver before;
    before.receive(uuid(1), 1, 0);
    assert(before.say() == "accepted");
    book.receipt(uuid(1).c_str(), receiver, State::Accepted);
    // Its queue and ledger were in RAM. It says nothing about the lost slip,
    // and the sender keeps the last state it was told.
    Receiver after;
    assert(after.say() == "none" && after.enqueued == 0);
    book.tick(3600000);
    assert(shown(book, uuid(1)) == State::Accepted);
    assert(!book.begin(uuid(1).c_str(), receiver, true, 3600000)); // and never sends it again
}

static void senderStates()
{
    const State receipts[] = {State::Accepted, State::Held, State::Full, State::Sent, State::Failed, State::Conflict};
    for (State settled : {State::Full, State::Sent, State::Failed, State::Conflict, State::Offline})
        for (State receipt : receipts) assert(afterReceipt(settled, receipt) == settled);
    for (State open : {State::Pending, State::Unconfirmed, State::Accepted, State::Held}) {
        for (State receipt : receipts) {
            const State expected = open == State::Held && receipt == State::Accepted ? State::Held : receipt;
            assert(afterReceipt(open, receipt) == expected);
        }
    }

    SendBook book;
    const std::string id = uuid(1);
    State state;
    assert(!book.lookup(id.c_str(), state));
    assert(!book.receipt(id.c_str(), receiver, State::Sent)); // never asked for
    assert(book.begin(id.c_str(), receiver, true, 0));
    assert(!book.receipt(id.c_str(), "beef", State::Sent));       // wrong receiver
    assert(!book.receipt(uuid(2).c_str(), receiver, State::Sent)); // wrong ID
    assert(shown(book, id) == State::Pending);
    book.tick(10000);
    assert(book.receipt(id.c_str(), receiver, State::Held)); // late, and out of order
    assert(!book.receipt(id.c_str(), receiver, State::Accepted));
    assert(shown(book, id) == State::Held);
    assert(book.receipt(id.c_str(), receiver, State::Sent));
    assert(!book.receipt(id.c_str(), receiver, State::Failed));
    assert(book.tick(99999) == 0 && shown(book, id) == State::Sent);

    // Offline: refused, recorded, and no receipt changes it
    assert(!book.begin(uuid(3).c_str(), receiver, false, 0));
    assert(!book.receipt(uuid(3).c_str(), receiver, State::Sent));
    assert(book.tick(99999) == 0 && shown(book, uuid(3)) == State::Offline);
}

static void senderMemory()
{
    SendBook book;
    State state;
    for (int i = 0; i < 16; ++i) assert(book.begin(uuid(i).c_str(), receiver, true, 0));
    assert(!book.begin(uuid(16).c_str(), receiver, true, 0)); // all still waiting
    book.receipt(uuid(0).c_str(), receiver, State::Accepted);
    book.receipt(uuid(5).c_str(), receiver, State::Sent);
    assert(book.begin(uuid(16).c_str(), receiver, true, 0)); // a settled one goes first
    assert(!book.lookup(uuid(5).c_str(), state) && shown(book, uuid(0)) == State::Accepted);
    assert(book.begin(uuid(17).c_str(), receiver, true, 0)); // then the oldest open one
    assert(!book.lookup(uuid(0).c_str(), state));

    book.failed(uuid(16).c_str()); // its publish failed: kept, so that the list can say so
    assert(shown(book, uuid(16)) == State::Failed);
    book.receipt(uuid(17).c_str(), receiver, State::Accepted);
    book.failed(uuid(17).c_str()); // a reply proves that it went
    assert(shown(book, uuid(17)) == State::Accepted);
}

static const SlipNote note = {"Study", "Joke", 2, "19:05"};

static SentSlip newest(const SendBook &book)
{
    SentSlip slips[capacity];
    assert(book.list(slips) > 0);
    return slips[0];
}

static void sentSlips()
{
    SendBook book;
    SentSlip slips[capacity];
    assert(book.list(slips) == 0);
    assert(!book.begin(uuid(1).c_str(), "", false, 0, note)); // offline: not to be published
    SentSlip slip = newest(book);
    assert(slip.state == State::Offline && slip.notSent && !slip.seen);
    assert(strcmp(slip.to, "Study") == 0 && strcmp(slip.what, "Joke") == 0 && slip.button == 2);
    assert(strcmp(slip.sentAt, "19:05") == 0 && !*slip.endedAt);

    // Held, then printed: the time it printed, and that it had to wait
    assert(book.begin(uuid(2).c_str(), receiver, true, 0, note));
    assert(book.receipt(uuid(2).c_str(), receiver, State::Held, "19:06"));
    assert(newest(book).waited && !*newest(book).endedAt);
    book.markSeen(book.revision());
    assert(newest(book).seen);
    assert(book.receipt(uuid(2).c_str(), receiver, State::Sent, "19:20"));
    slip = newest(book);
    assert(slip.state == State::Sent && slip.waited && !slip.seen && strcmp(slip.endedAt, "19:20") == 0);

    // Unconfirmed, then printed after all
    assert(book.begin(uuid(3).c_str(), receiver, true, 0, note));
    assert(book.tick(replyTimeoutMs) == 1 && newest(book).state == State::Unconfirmed);
    const uint64_t shownAt = book.revision();
    assert(book.receipt(uuid(3).c_str(), receiver, State::Sent, "19:21"));
    book.markSeen(shownAt); // the list was drawn before that reply
    assert(newest(book).waited && !newest(book).seen);
    book.markSeen(book.revision());
    assert(newest(book).seen);

    // At once: nothing waited
    assert(book.begin(uuid(4).c_str(), receiver, true, 0, note));
    assert(book.receipt(uuid(4).c_str(), receiver, State::Sent, "19:22") && !newest(book).waited);

    // Never published
    book.refused(uuid(5).c_str(), 0, note);
    assert(newest(book).state == State::Failed && newest(book).notSent);

    // 16 records, newest first, and the oldest with nothing left to tell goes
    book.markSeen(book.revision());
    for (int i = 6; i <= capacity + 1; ++i) assert(book.begin(uuid(i).c_str(), receiver, true, 0, note));
    assert(book.list(slips) == capacity);
    assert(uuid(capacity + 1) == slips[0].id);
    State state;
    assert(!book.lookup(uuid(1).c_str(), state) && book.lookup(uuid(2).c_str(), state));
    for (int i = 1; i < capacity; ++i) assert(slips[i].id != uuid(1));
}

static void descriptions()
{
    char what[slipWhatSize];
    describeSlip(what, "JOKE", "Why did the chicken");
    assert(strcmp(what, "Joke") == 0);
    describeSlip(what, "MEMO 1", "x");
    assert(strcmp(what, "Memo 1") == 0);
    describeSlip(what, "MEMO1", "x");
    assert(strcmp(what, "Memo 1") == 0);
    describeSlip(what, "CHARACTER TEST", "x");
    assert(strcmp(what, "Character test") == 0);
    describeSlip(what, "Bin day", "x"); // an agent's own heading is left alone
    assert(strcmp(what, "Bin day") == 0);
    describeSlip(what, "MESSAGE from Kitchen", "  Tea's ready\n\nin ten minutes  ");
    assert(strcmp(what, "Tea's ready in ten minutes") == 0);
    describeSlip(what, "MESSAGE", "");
    assert(strcmp(what, "Message") == 0);
    // Cut at a character boundary: 30 two-byte characters do not fit
    std::string long_;
    for (int i = 0; i < 30; ++i) long_ += "\xc3\xa9";
    describeSlip(what, "MESSAGE", long_.c_str());
    assert(strlen(what) < slipWhatSize && strcmp(what + strlen(what) - 3, "\xe2\x80\xa6") == 0);
    assert((strlen(what) - 3) % 2 == 0);
    char to[slipNameSize];
    copyText(to, "Study");
    assert(strcmp(to, "Study") == 0);
}

static void routes()
{
    Route unknown;
    assert(unknown.kind(true) == Route::ByName);

    Route current;
    current.add("a1b2c3", 6, true, 1);
    assert(current.kind(true) == Route::WithReceipts && strcmp(current.receiver(), "a1b2c3") == 0);
    assert(current.kind(false) == Route::ByName); // no way to hear the receipt
    current.add("beef", 4, false, 1); // an old, offline printer with the same name
    assert(current.kind(true) == Route::WithReceipts && strcmp(current.receiver(), "a1b2c3") == 0);
    current.add("cafe", 4, true, 1); // a shared name
    assert(current.kind(true) == Route::ByName);

    Route older, newer, invalid;
    older.add("a1b2c3", 6, true, 0);
    newer.add("a1b2c3", 6, true, 2);
    invalid.add("a1b2c3d4e5", 10, true, 1);
    for (const Route &route : {older, newer, invalid}) assert(route.kind(true) == Route::ByName);

    Route offline;
    offline.add("a1b2c3", 6, false, 1);
    offline.add("a name far too long for an ID", 29, false, 0);
    assert(offline.kind(true) == Route::Offline && offline.kind(false) == Route::Offline);
}

static void subscriptions()
{
    Subscriptions both;
    assert(!both.ready());
    assert(both.answered(7, 0)); // before the request's number is known
    both.requested(7, 9);
    assert(!both.ready() && !both.becameReady());
    assert(both.answered(9, 0));
    assert(both.ready());
    assert(both.becameReady() && !both.becameReady()); // advertised once
    for (int i = 20; i < 40; ++i) both.answered(i, 0); // later requests don't undo it
    assert(both.ready());
    both = Subscriptions(); // a new session starts again
    assert(!both.ready());
    both.requested(1, 2);
    both.answered(1, 0);
    both.answered(2, 0);
    assert(both.becameReady()); // and is advertised again

    Subscriptions refused;
    refused.requested(7, 9);
    refused.answered(7, 0);
    assert(!refused.answered(9, 0x80) && !refused.answered(9, -1));
    assert(!refused.ready());

    Subscriptions failed;
    failed.requested(-1, -1);
    failed.answered(-1, 0);
    assert(!failed.ready());
}

// "recv <n> <content> <held> <retained> <dup> <ms>", "finish <sent> <ms>",
// "send <online>", "tick <ms>", "receipt <own id> <right receiver> <state>"
static int replay()
{
    Receiver r;
    SendBook book;
    int sends = 0;
    std::string id, command;
    while (std::cin >> command) {
        if (command == "recv") {
            int n, content, held, retained, duplicate;
            uint32_t now;
            std::cin >> n >> content >> held >> retained >> duplicate >> now;
            if (freshPacket(retained, duplicate)) r.receive(uuid(n), uint8_t(content), now, held);
            std::cout << r.say() << " " << r.queue.size() << "\n";
        } else if (command == "finish") {
            int sent;
            uint32_t now;
            std::cin >> sent >> now;
            r.finish(sent, now);
            std::cout << r.say() << " " << r.queue.size() << "\n";
        } else if (command == "send") {
            int online;
            std::cin >> online;
            id = uuid(++sends);
            std::cout << book.begin(id.c_str(), receiver, online, 0) << "\n";
        } else if (command == "tick") {
            uint32_t now;
            std::cin >> now;
            book.tick(now);
            std::cout << stateName(shown(book, id)) << "\n";
        } else if (command == "receipt") {
            int own, right;
            std::string text;
            std::cin >> own >> right >> text;
            State state;
            if (!parseReceiptState(text.c_str(), state)) return 2;
            book.receipt(own ? id.c_str() : uuid(0).c_str(), right ? receiver : "beef", state);
            std::cout << stateName(shown(book, id)) << "\n";
        } else {
            return 2;
        }
    }
    return 0;
}

int main(int argc, char **argv)
{
    if (argc == 2 && strcmp(argv[1], "--replay") == 0) return replay();
    ids();
    topics();
    envelopes();
    discoveryStatus();
    packets();
    receiverStates();
    finishBeforeAdmitted();
    refusals();
    receiptNotPublished();
    queueFull();
    ledgerFull();
    allPinned();
    outage();
    rejected();
    expiryAndWrap();
    receiverRestart();
    senderStates();
    senderMemory();
    sentSlips();
    descriptions();
    routes();
    headings();
    knownPrinters();
    crowdedPeers();
    subscriptions();
    puts("mqtt receipts: ok");
}
