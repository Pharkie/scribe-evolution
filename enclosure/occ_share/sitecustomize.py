"""Keeps OCC's thread pool to this run's share of the cores (scb-bz4f). enclosure/py decides
the share, puts it in PYTHON_CPU_COUNT (so os.cpu_count() reads it) and puts this folder on
PYTHONPATH, so every Python it starts runs this before any geometry. OCC's pool, which its
booleans and meshing share, ignores OMP_NUM_THREADS and takes every core unless re-made.
(Its "default threads to launch" does not cap meshing; Init does.) On CI no share is set and
nothing happens. Not in the enclosure folder itself: it is no part of a cache key or of the
assembly guide's source fingerprint.
"""
import os

SHARE = int(os.environ.get("PYTHON_CPU_COUNT") or 0)


def occ_threads(n):
    from nanocct.OSD import OSD_ThreadPool
    OSD_ThreadPool.DefaultPool_s().Init(n)


def beside_slicechecks():
    """For the export phase: cad_exports.py runs os.cpu_count() // 2 slicechecks beside this
    process, so this process's pool takes the rest."""
    if SHARE:
        occ_threads(max(1, SHARE - SHARE // 2))


if SHARE:
    occ_threads(SHARE)
