"""The geometry check groups in worker processes, for a local build (scb-mzoe).

With more than one worker, cad_runner asks pooled() for each group's (fails, notes) in
check_groups' order; with one (SCRIBE_CHECK_WORKERS=1, or a small machine) it runs them
itself, as it always did. Each worker is a fresh `python check_pool.py` (spawned, not forked: a fork after OCC's
threads have started is unsafe on macOS) that takes one group at a time, loads shapes from
the shape cache and runs cad_cache.checked(). A group's output is held until every group
before it has printed, so the log reads as a serial run's.

Which groups are independent is ci_shard.SHARDS, the CI's split: a group missing from it
stops the build here too. The shards' lists start with their slowest groups, so taking one
from each in turn starts the long ones first.

Not named cad_*: it is neither geometry (the guide's fingerprint) nor part of any cache key.
"""
from __future__ import annotations

import contextlib
import fcntl
import io
import json
import os
import selectors
import signal
import subprocess
import sys
import tempfile
import time
import traceback
from functools import wraps
from itertools import zip_longest
from pathlib import Path

ENV = "SCRIBE_CHECK_WORKERS"
MOST = 6
GB_EACH = 4


def cores():
    """The cores this run may use, workers times kernel threads. enclosure/py decides the number
    (SCRIBE_CORES, the queue's QUEUE_CORES, ...) and hands it to os.cpu_count()."""
    return os.cpu_count()


def workers():
    gb = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") // 2**30
    asked = os.environ.get(ENV)
    if asked is None:
        return min(MOST, cores(), max(1, gb // GB_EACH))
    if not asked.isdigit() or int(asked) < 1:
        raise SystemExit(f"{ENV} must be a whole number of 1 or more, not {asked!r}")
    return min(int(asked), cores())


def occ_threads(n):
    """OCC's thread pool, which its booleans and meshing share, at n threads. (The pool's
    "default threads to launch" leaves meshing on every core; re-making it does not.)"""
    from nanocct.OSD import OSD_ThreadPool
    OSD_ThreadPool.DefaultPool_s().Init(n)


class _Miss(Exception):
    pass


def _reused(group):
    """checked()'s own answer for a group whose pass it holds, else None."""
    from cad_cache import checked

    def probe():
        raise _Miss
    probe.__name__ = group.__name__         # all cache_key reads of a function
    try:
        return checked(probe, True)
    except _Miss:
        return None


def _start_order(names):
    from cad_groups import check_groups
    from ci_shard import SHARDS, _check_shards
    _check_shards([g.__name__ for g in check_groups(False)])
    order = [n for row in zip_longest(*SHARDS.values()) for n in row if n in names]
    return order + [n for n in names if n not in order]      # --fast's own arrow check


class _Worker:
    def __init__(self, threads):
        self.proc = subprocess.Popen([sys.executable, str(Path(__file__)), str(threads)],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.name = None
        self.buffer = b""

    def give(self, name, reuse, folder):
        self.name = name
        self.log = folder / f"{name}.log"
        try:
            self.proc.stdin.write((json.dumps([name, reuse, str(self.log)]) + "\n").encode())
            self.proc.stdin.flush()
        except BrokenPipeError:
            pass                        # it died: reading its pipe says so


def _guard(pids):
    """A shell that kills the workers if this process dies without stopping them (SIGKILL). Outside
    them, because a worker's own thread can't run while an OCC call holds its interpreter."""
    return subprocess.Popen(["/bin/sh", "-c", 'while kill -0 "$0" 2>/dev/null; do sleep 1; done; kill -9 "$@" 2>/dev/null',
                             str(os.getpid()), *map(str, pids)], stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _text(path):
    return path.read_text(errors="replace") if path.exists() else ""


def pooled(groups, reuse, record):
    """Yield (group, fails, notes) in the order of groups, calling record(name, seconds) for each."""
    names = [g.__name__ for g in groups]
    order = _start_order(names)
    done = {}                           # name: (output, seconds, fails, notes)
    if reuse:
        for group in groups:
            t0, said = time.time(), io.StringIO()
            with contextlib.redirect_stdout(said):
                hit = _reused(group)
            if hit is not None:
                done[group.__name__] = (said.getvalue(), time.time() - t0, *hit)
    todo = [n for n in order if n not in done]
    count = min(workers(), len(todo))
    if count <= 1:                      # nothing to share out: no process to start
        from cad_cache import checked
        for group in groups:
            name = group.__name__
            if name in done:
                said, secs, fails, notes = done[name]
                print(said, end="")
            else:
                t0 = time.time()
                fails, notes = checked(group, False)
                secs = time.time() - t0
            record(name, secs)
            yield group, fails, notes
        return

    threads = max(1, cores() // count)
    print(f"   checks in {count} worker processes, {threads} thread(s) each ({ENV}=1 for serial)", flush=True)

    def _stop(signum, frame):
        raise SystemExit(128 + signum)

    pool, shown, guard = [], 0, None
    before = {s: signal.signal(s, _stop) for s in (signal.SIGTERM, signal.SIGHUP)}
    try:
        with tempfile.TemporaryDirectory(prefix="scribe-checks-") as tmp, selectors.DefaultSelector() as sel:
            folder = Path(tmp)
            for _ in range(count):
                worker = _Worker(threads)
                pool.append(worker)
                sel.register(worker.proc.stdout, selectors.EVENT_READ, worker)
                worker.give(todo.pop(0), False, folder)
            guard = _guard([w.proc.pid for w in pool])
            while True:
                while shown < len(groups) and names[shown] in done:
                    said, secs, fails, notes = done[names[shown]]
                    print(said, end="", flush=True)
                    record(names[shown], secs)
                    if fails:
                        print(f"check group {names[shown]} reported {len(fails)} failure(s)",
                              file=sys.stderr, flush=True)
                    yield groups[shown], fails, notes
                    shown += 1
                if shown == len(groups):
                    break
                for key, _ in sel.select():
                    worker = key.data
                    chunk = os.read(key.fd, 1 << 20)
                    if not chunk:
                        code = worker.proc.wait()
                        print(_text(worker.log) if worker.name else "", end="", flush=True)
                        raise SystemExit(f"CHECKS STOPPED: the worker running {worker.name or 'no group'} "
                                         f"died (exit status {code})")
                    worker.buffer += chunk
                    if not worker.buffer.endswith(b"\n"):
                        continue
                    reply, worker.buffer = json.loads(worker.buffer), b""
                    if "error" in reply:
                        print(_text(worker.log), end="", flush=True)
                        raise SystemExit(f"CHECKS STOPPED: {worker.name} raised:\n{reply['error']}")
                    done[worker.name] = (_text(worker.log), reply["seconds"], reply["fails"], reply["notes"])
                    worker.name = None
                    if todo:
                        worker.give(todo.pop(0), False, folder)
                    else:
                        sel.unregister(worker.proc.stdout)
                        worker.proc.stdin.close()
    finally:
        if guard:
            guard.kill()                # first: once the workers are reaped their ids are free
            guard.wait()
        for worker in pool:
            if worker.proc.poll() is None:
                if worker.name is None and worker.proc.stdin.closed:
                    try:
                        worker.proc.wait(timeout=10)
                        continue
                    except subprocess.TimeoutExpired:
                        pass
                worker.proc.kill()
            worker.proc.wait()
        for s, handler in before.items():
            signal.signal(s, handler)


# ---------------------------------------------------------------- the worker's side
def _one_builder(kind, name, build):
    """build() holding a lock over this shape, so that on a cold cache one worker builds it
    and the rest wait and load it. Shapes depend on each other without cycles, so no two
    workers can each hold what the other wants."""
    from cad_common import SHAPES
    SHAPES.mkdir(parents=True, exist_ok=True)
    with open(SHAPES / f".lock-{kind}-{name}", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return build()


def _lock_shapes():
    """Wrap both shape caches. Before any CAD module imports them by name."""
    import cad_cache
    import cad_common
    plain_fresh, plain_cached = cad_cache.fresh_shape, cad_common.cached

    def fresh_shape(fn):
        inner, held = plain_fresh(fn), []

        @wraps(fn)
        def fresh(*args, **kwargs):
            if held:
                return inner(*args, **kwargs)
            held.append(True)
            try:
                return _one_builder("zip", fn.__name__, lambda: inner(*args, **kwargs))
            finally:
                held.clear()
        return fresh

    cad_cache.fresh_shape = fresh_shape
    cad_common.cached = lambda name, fn: _one_builder("brep", name, lambda: plain_cached(name, fn))


def _work(threads):
    replies = os.fdopen(os.dup(1), "w")     # fds 1 and 2 go to each group's log
    occ_threads(threads)
    _lock_shapes()
    import cad_groups
    from cad_cache import checked
    for line in sys.stdin:
        name, reuse, log = json.loads(line)
        with open(log, "wb") as out:
            os.dup2(out.fileno(), 1)
            os.dup2(out.fileno(), 2)
        sys.stdout.reconfigure(line_buffering=True)
        t0 = time.time()
        try:
            fails, notes = checked(getattr(cad_groups, name), reuse)
            reply = {"seconds": time.time() - t0, "fails": fails, "notes": notes}
        except BaseException:
            reply = {"error": traceback.format_exc()}
        sys.stdout.flush()
        sys.stderr.flush()
        replies.write(json.dumps(reply) + "\n")
        replies.flush()


if __name__ == "__main__":
    _work(int(sys.argv[1]))
