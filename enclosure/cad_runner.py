"""Scribe Evolution enclosure — runner."""
from __future__ import annotations

import time
from cad_cache import checked
from cad_checks import led_bend_fail, socket_checks
from cad_groups import check_groups, travel_checks


_CHECK_TIMES = {"last": 0.0, "rows": []}


def tick(label):
    """Charge the seconds since the last tick (or the start of checks()) to label (scb-rywx).
    Shapes are cached on first use, so the first check to need one pays for building it."""
    now = time.time()
    _CHECK_TIMES["rows"].append((now - _CHECK_TIMES["last"], label))
    print(f"   check time: {now - _CHECK_TIMES['last']:7.1f} s  {label}", flush=True)
    _CHECK_TIMES["last"] = time.time()


def timed(label, fn):
    """fn(), its seconds charged to label."""
    t0 = time.time()
    r = fn()
    now = time.time()
    _CHECK_TIMES["rows"].append((now - t0, label))
    print(f"   check time: {now - t0:7.1f} s  {label}", flush=True)
    _CHECK_TIMES["last"] = now
    return r


def _row(label, seconds):
    """A check group's line, its seconds measured by whoever ran it."""
    _CHECK_TIMES["rows"].append((seconds, label))
    print(f"   check time: {seconds:7.1f} s  {label}", flush=True)
    _CHECK_TIMES["last"] = time.time()


def checks(fast=False, reuse=False):
    """Every one fails the build. Returns (fails, notes). Prints each check's seconds and, at
    the end, the ten slowest (scb-rywx)."""
    from check_pool import cores, occ_threads
    occ_threads(cores())
    _CHECK_TIMES["rows"].clear()
    _CHECK_TIMES["last"] = t0 = time.time()
    r = _checks(fast, reuse)
    # after the checks, the print files' slicechecks run beside this process: half each
    occ_threads(cores() - cores() // 2)
    rows = sorted(_CHECK_TIMES["rows"], reverse=True)
    print(f"   checks phase: {time.time() - t0:.1f} s; the ten slowest:")
    for s_, label in rows[:10]:
        print(f"     {s_:7.1f} s  {label}")
    return r


def _checks(fast=False, reuse=False):
    fails, notes = [], []
    if led_bend_fail():
        return [led_bend_fail()], notes
    travel_note = []
    from check_pool import pooled, workers       # worker processes (scb-mzoe)
    groups = list(check_groups(fast))
    if workers() > 1:
        results = pooled(groups, reuse, _row)
    else:
        results = ((g, *timed(g.__name__, lambda: checked(g, reuse))) for g in groups)
    for group, f, n in results:
        fails.extend(f)
        # Keep the travel summary after the three detailed cap checks.
        if group is travel_checks:
            n, travel_note = n[:-1], n[-1:]
        notes.extend(n)
        if group is socket_checks:
            notes.extend(travel_note)
    return fails, notes
