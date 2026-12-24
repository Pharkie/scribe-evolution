// SPDX-License-Identifier: CC-BY-NC-SA-4.0
//
// The decisions of docs/mqtt-receipts.md: IDs, the receiver's ledger and the
// sender's book. Fixed RAM, no Arduino, no clock and no transport, so
// scripts/tests/mqtt_receipts.cpp runs this file on the host. The caller
// serialises access, and reads the clock inside its lock: a time older than
// a record's own would look 49 days old.
#pragma once
#include <initializer_list>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

namespace ReceiptProtocol {

constexpr int version = 1;
constexpr int capacity = 16;
constexpr uint32_t retentionMs = 60000;
constexpr uint32_t replyTimeoutMs = 10000;

enum class State : uint8_t {
    Pending, // Sender: published, no reply yet. Receiver: place reserved, not queued yet.
    Offline,
    Unconfirmed,
    Accepted,
    Held,
    Full,
    Sent,
    Failed,
    Conflict
};

inline const char *stateName(State state)
{
    static const char *const names[] = {"pending", "offline", "unconfirmed", "accepted", "held",
                                        "full", "sent", "failed", "conflict"};
    return names[uint8_t(state)];
}

// Only what a receiver may say. The other states are the sender's own.
inline bool parseReceiptState(const char *text, State &out)
{
    if (!text) return false;
    for (State state : {State::Accepted, State::Held, State::Full, State::Sent, State::Failed, State::Conflict}) {
        if (strcmp(text, stateName(state)) == 0) {
            out = state;
            return true;
        }
    }
    return false;
}

inline bool isTerminal(State state)
{
    return state == State::Full || state == State::Sent || state == State::Failed || state == State::Conflict;
}

// Any UUID, as /api/print-mqtt takes. Compared byte for byte, never folded.
inline bool validRequestId(const char *id, size_t length)
{
    if (!id || length != 36) return false;
    for (int i = 0; i < 36; ++i) {
        const char c = id[i];
        const bool dash = i == 8 || i == 13 || i == 18 || i == 23;
        const bool hex = (c >= '0' && c <= '9') || (c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F');
        if (dash ? c != '-' : !hex) return false;
    }
    return true;
}

// As getPrinterId() makes them: 32 bits in lower-case hex, no leading zeros.
inline bool validDeviceId(const char *id, size_t length)
{
    if (!id || length < 1 || length > 8 || (id[0] == '0' && length > 1)) return false;
    for (size_t i = 0; i < length; ++i)
        if (!((id[i] >= '0' && id[i] <= '9') || (id[i] >= 'a' && id[i] <= 'f'))) return false;
    return true;
}

// Topics: <root>jobs/<receiver>/<sender> and <root>receipts/<sender>/<receiver>.
// The last level is always the publisher's own ID, so a broker's topic rules
// can hold each device to its identity. A device subscribes to its own level.
constexpr char topicRoot[] = "scribe-evolution/v1/"; // MqttTopics::NAMESPACE, version 1
constexpr char jobsKind[] = "jobs/";
constexpr char receiptsKind[] = "receipts/";
constexpr char anyPublisher[] = "+"; // To subscribe
constexpr size_t topicSize = sizeof(topicRoot) + sizeof(receiptsKind) + 2 * 8; // Both NULs: the slash and the end

inline void makeTopic(char (&out)[topicSize], const char *kind, const char *addressee, const char *publisher)
{
    snprintf(out, sizeof(out), "%s%s%s/%s", topicRoot, kind, addressee, publisher);
}

enum class Topic : uint8_t {
    Other,   // Not part of this protocol
    Job,     // For this device
    Receipt, // For this device
    Refused  // Under the root, but not exactly one of the two
};

// publisher is written only for Job and Receipt
inline Topic parseTopic(const char *topic, size_t length, const char *self, char (&publisher)[9])
{
    const auto take = [&](const char *text) {
        const size_t size = strlen(text);
        if (length < size || memcmp(topic, text, size) != 0) return false;
        topic += size;
        length -= size;
        return true;
    };
    if (!take(topicRoot)) return Topic::Other;
    const Topic kind = take(jobsKind) ? Topic::Job : take(receiptsKind) ? Topic::Receipt : Topic::Refused;
    if (kind == Topic::Refused || !take(self) || !take("/") || !validDeviceId(topic, length)) return Topic::Refused;
    memcpy(publisher, topic, length);
    publisher[length] = '\0';
    return kind;
}

// A string as JSON gives it: not trusted to be there, or to end at its first NUL
struct Field {
    const char *text;
    size_t length;
    bool is(const char *expected) const
    {
        return text && length == strlen(expected) && memcmp(text, expected, length) == 0;
    }
};

// The IDs in a message must be the ones its topic proves
inline bool validEnvelope(Field id, Field sender, Field receiver, const char *topicSender, const char *topicReceiver)
{
    return validRequestId(id.text, id.length) && sender.is(topicSender) && receiver.is(topicReceiver);
}

// What discovery says. A full queue alone is not offline: the receiver answers full.
inline bool reportsOffline(bool blocked, bool onlyQueueFull) { return blocked && !onlyQueueFull; }

// A retained print is a replay, and DUP marks a possible one.
inline bool freshPacket(bool retained, bool duplicate) { return !retained && !duplicate; }

// A UUIDv4 for an action that brought no ID of its own
inline void formatUuid4(const uint8_t (&random)[16], char (&out)[37])
{
    static const char hex[] = "0123456789abcdef";
    int at = 0;
    for (int i = 0; i < 16; ++i) {
        uint8_t byte = random[i];
        if (i == 6) byte = (byte & 0x0f) | 0x40;
        if (i == 8) byte = (byte & 0x3f) | 0x80;
        if (i == 4 || i == 6 || i == 8 || i == 10) out[at++] = '-';
        out[at++] = hex[byte >> 4];
        out[at++] = hex[byte & 0x0f];
    }
    out[at] = '\0';
}

struct Receipt {
    char sender[9];
    char id[37];
    State state;
};

// The receiver's records, keyed by sender and ID. A job that may still print
// pins its record. Slots count from 1.
class Ledger {
public:
    enum class Verdict : uint8_t { Reserved, Known, Conflict, Dropped };
    struct Admission {
        Verdict verdict;
        int slot; // Reserved only
    };

    // IDs already validated. Only Reserved allows the caller to enqueue, once,
    // and it must then call admitted() or refused().
    Admission admit(const char *sender, const char *id, const uint8_t (&digest)[32], uint32_t now)
    {
        expire(now);
        Record *free = nullptr;
        for (Record &record : records) {
            if (!record.used) {
                if (!free) free = &record;
                continue;
            }
            if (strcmp(record.receipt.id, id) != 0 || strcmp(record.receipt.sender, sender) != 0) continue;
            if (memcmp(record.digest, digest, sizeof(digest)) != 0) {
                record.conflictDue = true;
                return {Verdict::Conflict, 0};
            }
            record.due = true;
            return {Verdict::Known, 0};
        }
        if (!free) free = longestOverdue(now);
        if (!free) return {Verdict::Dropped, 0};
        *free = Record();
        strcpy(free->receipt.sender, sender);
        strcpy(free->receipt.id, id);
        memcpy(free->digest, digest, sizeof(digest));
        free->used = true;
        return {Verdict::Reserved, int(free - records) + 1};
    }

    // The job is in the print queue. It may already have finished.
    void admitted(int slot, bool held)
    {
        if (Record *record = at(slot))
            if (record->receipt.state == State::Pending) set(*record, held ? State::Held : State::Accepted);
    }

    // The print queue took nothing: it was full, or it could not take this slip
    void refused(int slot, bool full, uint32_t now) { end(slot, full ? State::Full : State::Failed, now); }

    // The slip never reached the print queue. True when that is news: a job
    // that was queued, refused or already finished keeps its state.
    bool rejected(int slot, uint32_t now)
    {
        const Record *record = at(slot);
        if (!record || record->receipt.state != State::Pending) return false;
        end(slot, State::Failed, now);
        return true;
    }

    void finish(int slot, bool sent, uint32_t now) { end(slot, sent ? State::Sent : State::Failed, now); }

    // The printer is waiting. One way: a held job next reports sent or failed.
    void hold()
    {
        for (Record &record : records)
            if (record.used && record.receipt.state == State::Accepted) set(record, State::Held);
    }

    // A result still to be told is kept, through an outage of any length
    void expire(uint32_t now)
    {
        for (Record &record : records)
            if (overdue(record, now) && !record.due && !record.conflictDue) record.used = false;
    }

    bool receiptDue() const
    {
        for (const Record &record : records)
            if (record.used && (record.due || record.conflictDue)) return true;
        return false;
    }

    // Takes one receipt to publish. It is offered once: one lost on the way is not repeated.
    bool takeReceipt(Receipt &out)
    {
        for (Record &record : records) {
            if (!record.used || !(record.due || record.conflictDue)) continue;
            out = record.receipt;
            if (record.due) {
                record.due = false;
            } else {
                record.conflictDue = false;
                out.state = State::Conflict;
            }
            return true;
        }
        return false;
    }

    // That receipt never left this device. Offer it again, with the state of that moment.
    void notPublished(const Receipt &receipt)
    {
        for (Record &record : records) {
            if (!record.used || strcmp(record.receipt.id, receipt.id) != 0 ||
                strcmp(record.receipt.sender, receipt.sender) != 0)
                continue;
            // A record is never in conflict itself: the request that clashed was
            (receipt.state == State::Conflict ? record.conflictDue : record.due) = true;
        }
    }

private:
    struct Record {
        Receipt receipt;
        uint8_t digest[32];
        uint32_t endedAt;
        bool used;
        bool due;
        bool conflictDue;
    };

    static bool overdue(const Record &record, uint32_t now)
    {
        return record.used && isTerminal(record.receipt.state) && now - record.endedAt >= retentionMs;
    }
    // Untold results must not stop new slips: the oldest gives up its place
    Record *longestOverdue(uint32_t now)
    {
        Record *oldest = nullptr;
        for (Record &record : records)
            if (overdue(record, now) && (!oldest || now - record.endedAt > now - oldest->endedAt)) oldest = &record;
        return oldest;
    }
    Record *at(int slot)
    {
        return slot > 0 && slot <= capacity && records[slot - 1].used ? &records[slot - 1] : nullptr;
    }
    static void set(Record &record, State state)
    {
        record.receipt.state = state;
        record.due = true;
    }
    void end(int slot, State state, uint32_t now)
    {
        Record *record = at(slot);
        if (!record || isTerminal(record->receipt.state)) return;
        set(*record, state);
        record->endedAt = now;
    }

    Record records[capacity] = {};
};

// What a matching receipt does to the state shown. An older state never
// follows a terminal one, and a late acceptance never clears a hold.
inline State afterReceipt(State current, State receipt)
{
    if (isTerminal(current) || current == State::Offline) return current;
    if (isTerminal(receipt) || receipt == State::Held) return receipt;
    if (receipt == State::Accepted && (current == State::Pending || current == State::Unconfirmed)) return receipt;
    return current;
}

// The sender's side: what is known of each slip sent. It never sends.
class SendBook {
public:
    // Call before publishing. False: do not publish. The ID was used already,
    // or every record still waits for its first reply.
    bool begin(const char *id, const char *receiver, bool online, uint32_t now)
    {
        Entry *chosen = nullptr;
        for (Entry &entry : entries) {
            if (entry.used && strcmp(entry.id, id) == 0) return false;
            if (entry.used && entry.state == State::Pending) continue;
            if (!chosen || rank(entry) < rank(*chosen) ||
                (rank(entry) == rank(*chosen) && entry.order < chosen->order))
                chosen = &entry;
        }
        if (!chosen) return false;
        strcpy(chosen->id, id);
        strcpy(chosen->receiver, receiver);
        chosen->state = online ? State::Pending : State::Offline;
        chosen->sentAt = now;
        chosen->order = ++sequence;
        chosen->used = true;
        return online;
    }

    // The publish failed here, so there is nothing to confirm
    void abandon(const char *id)
    {
        Entry *entry = find(id);
        if (entry && (entry->state == State::Pending || entry->state == State::Unconfirmed)) entry->used = false;
    }

    // Returns true when the state shown changed
    bool receipt(const char *id, const char *receiver, State state)
    {
        Entry *entry = find(id);
        if (!entry || strcmp(entry->receiver, receiver) != 0) return false;
        const State next = afterReceipt(entry->state, state);
        const bool changed = next != entry->state;
        entry->state = next;
        return changed;
    }

    // Returns how many just became unconfirmed
    int tick(uint32_t now)
    {
        int count = 0;
        for (Entry &entry : entries) {
            if (!entry.used || entry.state != State::Pending || now - entry.sentAt < replyTimeoutMs) continue;
            entry.state = State::Unconfirmed;
            ++count;
        }
        return count;
    }

    bool lookup(const char *id, State &out) const
    {
        for (const Entry &entry : entries) {
            if (!entry.used || strcmp(entry.id, id) != 0) continue;
            out = entry.state;
            return true;
        }
        return false;
    }

private:
    struct Entry {
        char id[37];
        char receiver[9];
        State state;
        bool used;
        uint32_t sentAt;
        uint64_t order;
    };

    // Reuse a free record first, then a settled one, then one still open
    static int rank(const Entry &entry)
    {
        if (!entry.used) return 0;
        return isTerminal(entry.state) || entry.state == State::Offline ? 1 : 2;
    }
    Entry *find(const char *id)
    {
        for (Entry &entry : entries)
            if (entry.used && strcmp(entry.id, id) == 0) return &entry;
        return nullptr;
    }

    Entry entries[capacity] = {};
    uint64_t sequence = 0;
};

// Which way to a print topic, from the printers discovery knows by that name.
// Add each of them, then choose.
class Route {
public:
    enum Kind : uint8_t {
        ByName,       // Unknown, older or sharing its name: the print topic, no receipt
        WithReceipts, // One online printer that sends receipts: by its ID
        Offline       // Every printer known by that name is offline
    };

    void add(const char *id, size_t length, bool online, int receiptVersion)
    {
        known = true;
        if (!online) return;
        ++onlineCount;
        receipts = receiptVersion == version && validDeviceId(id, length);
        if (receipts) memcpy(device, id, length + 1);
    }
    // subscribed: this printer can hear a receipt
    Kind kind(bool subscribed) const
    {
        if (known && !onlineCount) return Offline;
        // A shared name still reaches every printer that uses it
        return subscribed && onlineCount == 1 && receipts ? WithReceipts : ByName;
    }
    const char *receiver() const { return device; } // WithReceipts only
    // A printer rejects a longer header. A name nobody advertised might not be a printer's.
    bool refusesHeader(size_t length, size_t limit) const { return known && length > limit; }

private:
    char device[9] = {};
    int onlineCount = 0;
    bool known = false;
    bool receipts = false;
};

// The printers heard on the status topics, kept for routing. One that is
// offline or silent stays known, so that a slip for it is refused, not lost.
class Peers {
public:
    static constexpr int capacity = 10;
    static constexpr size_t textSize = 65;

    // name: nullptr when the message had none. Call only for a valid status message.
    void heard(const char *id, const char *name, bool online, int receiptVersion, uint32_t now, uint32_t expiryMs)
    {
        Peer *peer = find(id);
        if (peer && !online) { // Its name here can be older than the one we know
            peer->online = false;
            peer->heardAt = now;
            return;
        }
        if (!peer) {
            if (!name) return; // No way to route to it
            peer = place(online, now, expiryMs);
            if (!peer) return;
            *peer = Peer();
            copy(peer->id, id);
            peer->used = true;
        }
        if (name) copy(peer->name, name);
        peer->online = online;
        peer->receiptVersion = receiptVersion;
        peer->heardAt = now;
    }

    // Its retained status was cleared. One still online says so again.
    void forget(const char *id)
    {
        Peer *peer = find(id);
        if (peer && !peer->online) peer->used = false;
    }

    // Silent for too long is offline
    void expire(uint32_t now, uint32_t expiryMs)
    {
        for (Peer &peer : peers)
            if (now - peer.heardAt > expiryMs) peer.online = false;
    }

    Route route(const char *name) const
    {
        Route route;
        for (const Peer &peer : peers)
            if (peer.used && strcmp(peer.name, name) == 0)
                route.add(peer.id, strlen(peer.id), peer.online, peer.receiptVersion);
        return route;
    }

    // "" for an unknown ID
    const char *nameOf(const char *id) const
    {
        for (const Peer &peer : peers)
            if (peer.used && strcmp(peer.id, id) == 0) return peer.name;
        return "";
    }

private:
    struct Peer {
        char id[textSize];
        char name[textSize];
        int receiptVersion;
        uint32_t heardAt;
        bool online;
        bool used;
    };

    Peer *find(const char *id)
    {
        for (Peer &peer : peers)
            if (peer.used && strcmp(peer.id, id) == 0) return &peer;
        return nullptr;
    }
    // A free place, or for a printer that is online the place of one that is
    // not: offline first, the longest unheard of them
    Peer *place(bool online, uint32_t now, uint32_t expiryMs)
    {
        Peer *worst = nullptr;
        for (Peer &peer : peers) {
            if (!peer.used) return &peer;
            if (!worst || (worst->online && !peer.online) ||
                (worst->online == peer.online && now - peer.heardAt > now - worst->heardAt))
                worst = &peer;
        }
        return online && (!worst->online || now - worst->heardAt > expiryMs) ? worst : nullptr;
    }
    static void copy(char (&out)[textSize], const char *text)
    {
        const size_t length = strlen(text) < textSize ? strlen(text) : textSize - 1;
        memcpy(out, text, length);
        out[length] = '\0';
    }

    Peer peers[capacity] = {};
};

// Whether the broker granted both subscriptions of this session. Its answer
// can come before the caller learns the request's number, so every grant is
// kept until the two are known.
class Subscriptions {
public:
    void requested(int jobs, int receipts)
    {
        jobsRequest = jobs;
        receiptsRequest = receipts;
    }
    // code: the broker's return code, 0 to 2 for the QoS it granted, 0x80 for a refusal
    bool answered(int request, int code)
    {
        if (code < 0 || code > 2) return false;
        log[count++ % 8] = request;
        return true;
    }
    bool ready()
    {
        granted = granted || (has(jobsRequest) && has(receiptsRequest));
        return granted;
    }
    // True once in each session: time to advertise receipts
    bool becameReady()
    {
        if (announced || !ready()) return false;
        announced = true;
        return true;
    }

private:
    bool has(int request) const
    {
        if (request <= 0) return false; // Not asked, or the client refused
        for (int entry : log)
            if (entry == request) return true;
        return false;
    }
    int jobsRequest = 0;
    int receiptsRequest = 0;
    int log[8] = {};
    unsigned count = 0;
    bool granted = false;
    bool announced = false;
};

} // namespace ReceiptProtocol
