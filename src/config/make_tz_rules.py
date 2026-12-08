#!/usr/bin/env python3
"""Build src/config/tz_rules.h, the time zone rules built into the firmware.

Usage: python3 src/config/make_tz_rules.py [--zoneinfo DIR]
Default DIR is /usr/share/zoneinfo. Run it by hand when the tz database
changes (the page's timezones.json, or a new tzdata release), then commit
the output. It is not part of the build. Uses only the Python standard library.

Names: every `id` and every entry of `aliases` in
src/web-static/resources/timezones.json, so the page and the firmware offer
the same names.

Rules: the last line (the TZif footer) of each name's file in DIR, a POSIX TZ
string such as `GMT0BST,M3.5.0/1,M10.5.0`. That string alone gives every
year's clock changes. A name with no file, or a file with no footer, stops the
script: nothing is skipped.

ezTime's parser is not a full POSIX one, so each rule is checked, and where
needed rewritten, before it is written:
  - It reads a DST offset field (`<+11>-11`) as the *shift* from standard
    time, so a DST that is not one hour ahead is written as a shift:
    Australia/Lord_Howe `<+1030>-10:30<+11>-11,...` becomes
    `<+1030>-10:30<+11>0:30,...`. A one hour shift is left out, as in POSIX.
  - It keeps transition hours in an unsigned byte, so a negative hour
    (America/Nuuk `M3.5.0/-1`) cannot be read. APPROXIMATIONS below lists
    the only rules replaced by the nearest form it can read, and why.
  - It has no `Jn` or `n` dates and no zone with a DST name but no dates.
    The script stops on those.
Every written rule is then evaluated with a port of ezTime's parser and
compared with Python's own zoneinfo over the two years after the file's last
listed transition (2040 and 2041 at least, so both sides use the footer),
every 30 minutes. A rule that
differs and is not in APPROXIMATIONS stops the script.

Output: tz_rules.h with the tz version (the DIR's +VERSION file), the
distinct rules, and a name-sorted table of {name, rule index}.
"""
import argparse
import datetime
import json
import os
import re
import struct
import sys
import zoneinfo

HERE = os.path.dirname(os.path.abspath(__file__))
JSON_PATH = os.path.join(HERE, "..", "web-static", "resources", "timezones.json")
OUT_PATH = os.path.join(HERE, "tz_rules.h")

# Rules ezTime cannot read, replaced by the nearest it can. Key: the footer.
# Value: (replacement, what differs).
APPROXIMATIONS = {
    "<-02>2<-01>,M3.5.0/-1,M10.5.0/0": (
        "<-02>2<-01>,M3.5.0/0,M10.5.0/0",
        "Greenland starts DST on the Saturday 23:00 before the last Sunday of "
        "March. ezTime has no negative hour, so DST starts at Sunday 00:00: "
        "clocks are one hour late for one hour a year.",
    ),
}

NAME = r"(?:[A-Za-z]{3,}|<[A-Za-z0-9+-]+>)"
OFFSET = r"[+-]?\d{1,2}(?::\d{2}(?::\d{2})?)?"
DATE = r"M\d{1,2}\.[1-5]\.[0-6]"
TIME = r"/[+-]?\d{1,3}(?::\d{2}(?::\d{2})?)?"
RULE_RE = re.compile(
    r"^(?P<std>%s)(?P<stdoff>%s)"
    r"(?:(?P<dst>%s)(?P<dstoff>%s)?"
    r",(?P<sd>%s)(?P<st>%s)?,(?P<ed>%s)(?P<et>%s)?)?$"
    % (NAME, OFFSET, NAME, OFFSET, DATE, TIME, DATE, TIME)
)


def hms_seconds(text):
    """'-10:30' -> -37800 (sign applies to the whole value)."""
    sign = -1 if text.startswith("-") else 1
    parts = [int(p) for p in text.lstrip("+-").split(":")]
    parts += [0] * (3 - len(parts))
    return sign * (parts[0] * 3600 + parts[1] * 60 + parts[2])


def to_eztime(rule):
    """The rule in ezTime's dialect, or an error for a form it cannot read."""
    m = RULE_RE.match(rule)
    if not m:
        raise ValueError("form not handled (Jn/n dates, DST without dates, or odd syntax): " + rule)
    if m.group("dst") is None:
        return rule
    std = hms_seconds(m.group("stdoff"))  # POSIX: seconds west of UTC
    dst = hms_seconds(m.group("dstoff")) if m.group("dstoff") else std - 3600
    shift = std - dst
    out = m.group("std") + m.group("stdoff") + m.group("dst")
    if shift != 3600:
        sign = "-" if shift < 0 else ""
        h, rest = divmod(abs(shift), 3600)
        mi = rest // 60
        if rest % 60:
            raise ValueError("DST shift with seconds: " + rule)
        if shift < 0 and h == 0:
            raise ValueError("negative DST shift under an hour: " + rule)
        out += sign + str(h) + (":%02d" % mi if mi else "")
    out += "," + m.group("sd") + (m.group("st") or "") + "," + m.group("ed") + (m.group("et") or "")
    # Times: ezTime reads whole hours and minutes only, in an unsigned byte
    for t in (m.group("st"), m.group("et")):
        if t:
            if t.startswith("/-") or t.startswith("/+"):
                raise ValueError("signed transition hour: " + rule)
            if t.count(":") > 1:
                raise ValueError("transition time with seconds: " + rule)
    return out


# --- A port of ezTime's Timezone::tzTime (ezTime.cpp), to check each rule ---

def c_atoi(s):
    m = re.match(r"\s*([+-]?\d+)", s)
    return int(m.group(1)) if m else 0


def u8(v):
    return v & 0xFF


def eztime_parse(posix):
    offset_hr = 0
    offset_min = 0
    dst_shift_hr = 1
    dst_shift_min = 0
    start_month = start_week = start_dow = start_time_min = 0
    start_time_hr = 2
    end_month = end_week = end_dow = end_time_min = 0
    end_time_hr = 2
    state = "STD_NAME"
    ignore_nums = False
    n = len(posix)
    pos = 0
    while pos < n:
        c = posix[pos]
        rest = posix[pos:]
        isdig = c.isdigit()
        if c and state == "STD_NAME":
            if c == "<":
                ignore_nums = True
            if c == ">":
                ignore_nums = False
            if not ignore_nums and (isdig or c in "-+"):
                state = "OFFSET_HR"
        if c and state == "OFFSET_HR":
            if c == "+":
                pass
            elif c == ":":
                state = "OFFSET_MIN"
                c = ""
            elif c != "-" and not isdig:
                state = "DST_NAME"
            else:
                if not offset_hr:
                    offset_hr = c_atoi(rest)
        if c and state == "OFFSET_MIN":
            if not isdig:
                state = "DST_NAME"
                ignore_nums = False
            else:
                if not offset_min:
                    offset_min = c_atoi(rest)
        if c and state == "DST_NAME":
            if c == "<":
                ignore_nums = True
            if c == ">":
                ignore_nums = False
            if c == ",":
                state = "START_MONTH"
                c = ""
            elif not ignore_nums and (c == "-" or isdig):
                state = "DST_SHIFT_HR"
        if c and state == "DST_SHIFT_HR":
            if c == ":":
                state = "DST_SHIFT_MIN"
                c = ""
            elif c == ",":
                state = "START_MONTH"
                c = ""
            elif dst_shift_hr == 1:
                dst_shift_hr = c_atoi(rest)
        if c and state == "DST_SHIFT_MIN":
            if c == ",":
                state = "START_MONTH"
                c = ""
            elif not dst_shift_min:
                dst_shift_min = c_atoi(rest)
        if c and state == "START_MONTH":
            if c == ".":
                state = "START_WEEK"
                c = ""
            elif c != "M" and not start_month:
                start_month = c_atoi(rest)
        if c and state == "START_WEEK":
            if c == ".":
                state = "START_DOW"
                c = ""
            else:
                start_week = ord(c) - 48
        if c and state == "START_DOW":
            if c == "/":
                state = "START_TIME_HR"
                c = ""
            elif c == ",":
                state = "END_MONTH"
                c = ""
            else:
                start_dow = ord(c) - 48
        if c and state == "START_TIME_HR":
            if c == ":":
                state = "START_TIME_MIN"
                c = ""
            elif c == ",":
                state = "END_MONTH"
                c = ""
            elif start_time_hr == 2:
                start_time_hr = u8(c_atoi(rest))
        if c and state == "START_TIME_MIN":
            if c == ",":
                state = "END_MONTH"
                c = ""
            elif not start_time_min:
                start_time_min = u8(c_atoi(rest))
        if c and state == "END_MONTH":
            if c == ".":
                state = "END_WEEK"
                c = ""
            elif c != "M" and not end_month:
                end_month = c_atoi(rest)
        if c and state == "END_WEEK":
            if c == ".":
                state = "END_DOW"
                c = ""
            else:
                end_week = ord(c) - 48
        if c and state == "END_DOW":
            if c == "/":
                state = "END_TIME_HR"
                c = ""
            else:
                end_dow = ord(c) - 48
        if c and state == "END_TIME_HR":
            if c == ":":
                state = "END_TIME_MIN"
                c = ""
            elif end_time_hr == 2:
                end_time_hr = u8(c_atoi(rest))
        if c and state == "END_TIME_MIN":
            if not end_time_min:
                end_time_min = u8(c_atoi(rest))
        pos += 1
    std_offset = offset_hr * 60 - offset_min if offset_hr < 0 else offset_hr * 60 + offset_min
    return dict(std=std_offset, shift_hr=dst_shift_hr, shift_min=dst_shift_min,
                sm=start_month, sw=start_week, sd=start_dow, sh=start_time_hr, smin=start_time_min,
                em=end_month, ew=end_week, ed=end_dow, eh=end_time_hr, emin=end_time_min)


def ordinal_time(hour, minute, ordinal, wday, month, year):
    """makeOrdinalTime: seconds since 1970 of the wall time, as if UTC."""
    m = month
    w = ordinal
    if w == 5:
        ordinal = 0
        w = 0
    if w == 0:
        m += 1
        if m > 12:
            m = 1
            year += 1
        w = 1
    first = datetime.datetime(year, m, 1, tzinfo=datetime.timezone.utc)
    t = int(first.timestamp()) + hour * 3600 + minute * 60
    weekday = (first.weekday() + 1) % 7 + 1  # ezTime: Sunday = 1
    t += ((wday - weekday + 7) % 7 + (w - 1) * 7) * 86400
    if ordinal == 0:
        t -= 7 * 86400
    return t


def eztime_offsets(p, years):
    """A function UTC seconds -> offset in minutes (west positive), as ezTime gives."""
    std = p["std"]
    dst = std - p["shift_hr"] * 60 - p["shift_min"]
    if not p["sm"]:
        return lambda t: std
    cache = {}

    def at(t):
        year = datetime.datetime.fromtimestamp(t, datetime.timezone.utc).year
        if year not in cache:
            s = ordinal_time(p["sh"], p["smin"], p["sw"], p["sd"] + 1, p["sm"], year) + std * 60
            e = ordinal_time(p["eh"], p["emin"], p["ew"], p["ed"] + 1, p["em"], year) + dst * 60
            cache[year] = (s, e)
        s, e = cache[year]
        is_dst = (s <= t < e) if e > s else not (e <= t < s)
        return dst if is_dst else std
    return at


def last_transition_year(data):
    """Year of the last listed transition in a TZif v2+ file (1970 if none)."""
    def counts(off):
        return struct.unpack(">6l", data[off + 20:off + 44])
    isutc, isstd, leap, timecnt, typecnt, charcnt = counts(0)
    v1 = 44 + timecnt * 5 + typecnt * 6 + charcnt + leap * 8 + isstd + isutc
    if data[4:5] == b"\0" or data[v1:v1 + 4] != b"TZif":
        raise ValueError("TZif version 1 file: no 64-bit data")
    isutc, isstd, leap, timecnt, typecnt, charcnt = counts(v1)
    if timecnt == 0:
        return 1970
    last = struct.unpack(">q", data[v1 + 44 + (timecnt - 1) * 8:v1 + 44 + timecnt * 8])[0]
    return datetime.datetime.fromtimestamp(last, datetime.timezone.utc).year


def check_rule(rule, zone_file, first=None):
    """Instants where ezTime's reading of `rule` differs from zoneinfo's.
    Two years after the file's last listed transition, where both use the footer."""
    with open(zone_file, "rb") as fh:
        data = fh.read()
    if first is None:
        first = max(2040, last_transition_year(data) + 1)
    at = eztime_offsets(eztime_parse(rule), (first, first + 1))
    zi = zoneinfo.ZoneInfo.from_file(open(zone_file, "rb"))
    start = int(datetime.datetime(first, 1, 1, tzinfo=datetime.timezone.utc).timestamp())
    end = int(datetime.datetime(first + 2, 1, 1, tzinfo=datetime.timezone.utc).timestamp())
    bad = []
    for t in range(start, end, 1800):
        d = datetime.datetime.fromtimestamp(t, zi)
        real = -int(d.utcoffset().total_seconds()) // 60
        if at(t) != real:
            bad.append(t)
    return bad


def footer(path):
    with open(path, "rb") as fh:
        data = fh.read()
    if data[:4] != b"TZif":
        raise ValueError("not a TZif file: " + path)
    if not data.endswith(b"\n"):
        raise ValueError("no footer: " + path)
    line = data[:-1].rsplit(b"\n", 1)[-1].decode("ascii")
    if not line:
        raise ValueError("empty footer: " + path)
    return line


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--zoneinfo", default="/usr/share/zoneinfo")
    args = ap.parse_args()

    version = open(os.path.join(args.zoneinfo, "+VERSION")).read().strip()
    with open(JSON_PATH, encoding="utf-8") as fh:
        zones = json.load(fh)["zones"]
    names = set()
    for z in zones:
        names.add(z["id"])
        names.update(z.get("aliases", []))

    by_name = {}
    errors = []
    for name in sorted(names):
        path = os.path.join(args.zoneinfo, name)
        try:
            by_name[name] = (footer(path), path)
        except (OSError, ValueError) as err:
            errors.append("%s: %s" % (name, err))
    if errors:
        sys.exit("Stopped, %d names have no usable footer:\n  %s" % (len(errors), "\n  ".join(errors)))

    # Rewrite for ezTime, once per distinct footer
    footers = sorted({f for f, _ in by_name.values()})
    written = {}
    for f in footers:
        if f in APPROXIMATIONS:
            written[f] = APPROXIMATIONS[f][0]
        else:
            try:
                written[f] = to_eztime(f)
            except ValueError as err:
                errors.append(str(err))
    if errors:
        sys.exit("Stopped, ezTime cannot read:\n  " + "\n  ".join(errors))

    # Compare ezTime's reading with zoneinfo, one zone per footer
    sample = {}
    for name, (f, path) in by_name.items():
        sample.setdefault(f, (name, path))
    approximated = {}
    for f in footers:
        name, path = sample[f]
        bad = check_rule(written[f], path)
        if bad and f not in APPROXIMATIONS:
            errors.append("%s (%s): ezTime reads %s wrongly at %d of the sampled instants"
                          % (name, f, written[f], len(bad)))
        elif f in APPROXIMATIONS:
            approximated[f] = (name, len(bad))
    if errors:
        sys.exit("Stopped:\n  " + "\n  ".join(errors))

    # Zones whose file lists transitions past this year: the footer is only the
    # rule after the last of them, so the rule may be wrong in the years between
    this_year = datetime.date.today().year
    early = {}
    for name, (f, path) in by_name.items():
        with open(path, "rb") as fh:
            if last_transition_year(fh.read()) > this_year:
                n = len(check_rule(written[f], path, this_year))
                if n:
                    early[name] = n

    rules = sorted(set(written.values()))
    index = {r: i for i, r in enumerate(rules)}
    rows = sorted(by_name)

    out = []
    out.append("// SPDX-License-Identifier: CC-BY-NC-SA-4.0")
    out.append("// Generated by src/config/make_tz_rules.py from the tz database; do not edit.")
    out.append("// Every time zone name the page offers and the POSIX rule that gives its")
    out.append("// clock changes, in ezTime's dialect. Include from time_utils.cpp only.")
    out.append("#ifndef TZ_RULES_H")
    out.append("#define TZ_RULES_H")
    out.append("")
    out.append("#include <stddef.h>")
    out.append("#include <stdint.h>")
    out.append("")
    out.append('static const char tzDatabaseVersion[] = "%s";' % version)
    for f, (name, n) in sorted(approximated.items()):
        out.append("// Approximated for ezTime, %s (%d half-hours differ over the two checked years): %s -> %s" % (
            name, n, f, APPROXIMATIONS[f][0]))
        out.append("//   " + APPROXIMATIONS[f][1])
    if early:
        out.append("// Differs from the tz files in %d-%d, where they list transitions the rule does not hold:" % (this_year, this_year + 1))
        out.append("//   " + ", ".join(sorted(early)))
    out.append("")
    out.append("// %d distinct rules" % len(rules))
    out.append("static const char *const tzRuleTable[] = {")
    for r in rules:
        out.append('    "%s",' % r)
    out.append("};")
    out.append("")
    out.append("struct TzRuleEntry")
    out.append("{")
    out.append("    const char *name;")
    out.append("    uint16_t rule; // index into tzRuleTable")
    out.append("};")
    out.append("")
    out.append("// %d names, sorted by strcmp" % len(rows))
    out.append("static const TzRuleEntry tzZoneTable[] = {")
    for name in rows:
        out.append('    {"%s", %d},' % (name, index[written[by_name[name][0]]]))
    out.append("};")
    out.append("static const size_t tzZoneCount = sizeof(tzZoneTable) / sizeof(tzZoneTable[0]);")
    out.append("")
    out.append("#endif // TZ_RULES_H")
    with open(OUT_PATH, "w", encoding="utf-8") as fh:
        fh.write("\n".join(out) + "\n")
    flash = sum(len(n) + 1 + 8 for n in rows) + sum(len(r) + 1 + 4 for r in rules)
    print("tz %s: %d names, %d distinct rules, about %d bytes of flash -> %s"
          % (version, len(rows), len(rules), flash, OUT_PATH))
    if early:
        print("WARNING: the rule differs from the tz files in %d-%d for: %s"
              % (this_year, this_year + 1, ", ".join("%s (%d)" % kv for kv in sorted(early.items()))))
    for f, (name, n) in sorted(approximated.items()):
        print("approximated: %s (%s), %d of the sampled instants differ" % (name, f, n))


main()
