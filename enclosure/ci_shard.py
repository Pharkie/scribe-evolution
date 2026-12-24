"""Split the full CI build's geometry checks across jobs (scb-3amo). Opt-in, CI only:
model_ci.py applies this when SCRIBE_CI_MODE is set; a bare model.py or model_ci.py
run is unchanged.

  SCRIBE_CI_MODE=shard:NAME  run only the check groups SHARDS[NAME] lists, write each group's
                             result to $SCRIBE_CI_RESULTS/<group>.json, print the usual
                             per-check lines, then stop (no notes, no exports)
  SCRIBE_CI_MODE=merge       run no group: read every group's result from $SCRIBE_CI_RESULTS,
                             print the per-check lines again, and go on as a serial build does
                             (notes, CHECK FAILED lines, print files, GLBs)

A group with no result, a result no group owns, or a group in no shard (or two) stops the
build. The groups are shared out by their measured seconds (run 50452550993: shards of 466, 587, 417 and 349 s, then check_led moved from 2 to 4);
when a new group is added to cad_groups.check_groups, add it to a shard here.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import cad_runner
from cad_cache import checked
from cad_common import SHAPES
from cad_checks import led_bend_fail
from cad_groups import check_groups, socket_checks, travel_checks

SHARDS = {
    "1": ["check_corbels", "head_checks", "check_ballast", "tip_check"],
    "2": ["check_switch_turn", "cap_gap_gate", "travel_checks", "cap_flat_ceilings",
          "stack_checks", "cap_pocket_checks"],
    "3": ["below_plate_checks", "check_plate_back", "check_ring", "check_leads", "stem_clearance_checks",
          "seam_checks", "board_pin_checks", "stem_overlap_checks", "socket_checks", "board_export_checks"],
    "4": ["check_base_snap", "check_plate_hook", "check_led", "board_hold_checks", "insertion_checks", "check_arrows",
          "stab_checks", "drop_checks", "check_stem_joint", "check_stem_halves"],
}


def _results_dir():
    folder = os.environ.get("SCRIBE_CI_RESULTS")
    if not folder:
        raise SystemExit("ci_shard: SCRIBE_CI_RESULTS is not set")
    return Path(folder)


def _check_shards(names):
    owned = [g for groups in SHARDS.values() for g in groups]
    dup = sorted({g for g in owned if owned.count(g) > 1})
    missing = [n for n in names if n not in owned]
    extra = [g for g in owned if g not in names]
    if dup or missing or extra:
        raise SystemExit(f"ci_shard: SHARDS and cad_groups.check_groups disagree: in two shards {dup}, "
                         f"in no shard {missing}, not a group {extra}")


def _report(rows):
    rows = sorted(rows, reverse=True)
    print(f"   checks phase: {sum(s for s, _ in rows):.1f} s; the ten slowest:")
    for s_, label in rows[:10]:
        print(f"     {s_:7.1f} s  {label}")


def _shard(name, fast):
    if name not in SHARDS:
        raise SystemExit(f"ci_shard: no shard {name!r}; they are {sorted(SHARDS)}")
    groups = list(check_groups(fast))
    _check_shards([g.__name__ for g in groups])
    folder = _results_dir()
    folder.mkdir(parents=True, exist_ok=True)
    if not led_bend_fail():
        rows = []
        for group in groups:
            if group.__name__ not in SHARDS[name]:
                continue
            t0 = time.time()
            fails, notes = checked(group, False)
            secs = time.time() - t0
            rows.append((secs, group.__name__))
            print(f"   check time: {secs:7.1f} s  {group.__name__}", flush=True)
            path = folder / f"{group.__name__}.json"
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"group": group.__name__, "shard": name, "seconds": secs,
                                       "fails": fails, "notes": notes}))
            tmp.replace(path)
        _report(rows)
    # the merge job reports failures, so a shard that found some still ends cleanly
    sys.stdout.flush()
    raise SystemExit(0)


def _merge(fast):
    if led_bend_fail():
        return [led_bend_fail()], []
    groups = list(check_groups(fast))
    names = [g.__name__ for g in groups]
    _check_shards(names)
    folder = _results_dir()
    stray = sorted(p.stem for p in folder.glob("*.json") if p.stem not in names)
    if stray:
        raise SystemExit(f"ci_shard: results for no check group: {stray}")
    fails, notes, travel_note, rows = [], [], [], []
    for group in groups:
        path = folder / f"{group.__name__}.json"
        if not path.exists():
            raise SystemExit(f"ci_shard: no result for {group.__name__}: its shard did not finish")
        rec = json.loads(path.read_text())
        if rec["group"] != group.__name__:
            raise SystemExit(f"ci_shard: {path} holds the result of {rec['group']}")
        print(f"   check time: {rec['seconds']:7.1f} s  {group.__name__}", flush=True)
        rows.append((rec["seconds"], group.__name__))
        fails.extend(rec["fails"])
        if rec["fails"]:
            # a serial run removes a failed group's pass; the shard that ran it did, but the
            # build job's own restored cache may still hold one
            for stale in (SHAPES.parent / "enclosure-checks").glob(f"{group.__name__}-*.json"):
                stale.unlink()
        n = rec["notes"]
        if group is travel_checks:
            n, travel_note = n[:-1], n[-1:]
        notes.extend(n)
        if group is socket_checks:
            notes.extend(travel_note)
    _report(rows)
    return fails, notes


def apply(mode):
    """Replace cad_runner.checks, before model.py is run and imports it."""
    if mode == "merge":
        cad_runner.checks = lambda fast=False, reuse=False: _merge(fast)
    elif mode.startswith("shard:"):
        cad_runner.checks = lambda fast=False, reuse=False: _shard(mode[6:], fast)
    else:
        raise SystemExit(f"ci_shard: SCRIBE_CI_MODE must be merge or shard:NAME, not {mode!r}")
