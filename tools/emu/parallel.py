# SPDX-License-Identifier: GPL-2.0-only
"""Independent emulator runs side by side.

The checks boot the firmware many times with different flash images and held keys, and
each boot is one thread of work. `run_tasks` hands such runs to a pool of worker processes
(Unicorn is not shared between them: each worker builds its own machines) and returns the
results in the order of the tasks. What every task needs and nobody changes, the firmware
and the flash, goes to each worker once as `shared`.

A task is (module, function, args): the function is looked up by name in the worker and
called with `args`; it finds `parallel.shared` there. GELUMPE_JOBS sets the number of
workers (default: one less than the cores, so the machine stays usable; 2 while the 1-minute load average is above the core count, 1 above twice
that); 1 runs everything in this process, in order. The Android app can start no processes: there the workers are
interpreters of this one, each with a lock of its own. A worker ends with the process that started the pool
(lifetime.py), also when that one is killed.

With `cache`, a task whose inputs and used files are unchanged is not run again (taskcache.py); each task that does run
then gets a process of its own, so the list of what it used holds only what it used. While a task runs, the clock that
dates the files of a card image (fat32.clock) stands at one fixed time: the same case builds the same card on every run,
which a boot snapshot with a card in the slot needs (bootcache.py).
"""

import contextlib
import importlib
import math
import multiprocessing
import os
import pickle
import sys
import threading
import time
import traceback
from concurrent.futures import BrokenExecutor, ProcessPoolExecutor, as_completed
from pathlib import Path

import check_stop
import lifetime
import fat32
import taskcache

shared = {}
CARD_CLOCK = 1767225600.0           # 2026-01-01 00:00 UTC, the date on every file of a card a case builds


def default_jobs():
    """All cores but one, and fewer while the machine is already busy: other test runs and other tools start
    pools of their own, and a pool per run on top of that only makes every run slower."""
    cores = os.cpu_count() or 1
    jobs = max(1, cores - 1)
    try:
        load = os.getloadavg()[0]
    except (AttributeError, OSError):
        return jobs
    if load > 2 * cores:
        return 1
    if load > cores:
        return min(jobs, 2)
    return jobs


def workers(tasks):
    """How many processes `tasks` tasks get."""
    # GELUMPE_JOBS wins. The frozen service (the app's sidecar) calls multiprocessing.freeze_support() first thing
    # (server.py), so its spawned workers start; if they do not, run_tasks falls back to one process.
    wanted = int(os.environ.get("GELUMPE_JOBS") or 0) or default_jobs()
    return max(1, min(wanted, tasks))


_worker = False

# Runs in each new interpreter, which knows neither this process's sys.path nor its modules.
INTERPRETER_START = """
import sys
sys.path[:] = path
import check_stop, parallel
check_stop.attach(stop)
parallel._init(data, None, track)
"""


def _pool(n, data, keep):
    if os.environ.get("GELUMPE_EMBEDDED") == "1":
        try:
            from concurrent.futures import InterpreterPoolExecutor     # Python 3.14
        except ImportError as error:
            raise NotImplementedError("no interpreters") from error
        return InterpreterPoolExecutor(n, initializer=exec, initargs=(INTERPRETER_START, {
            "path": sys.path, "stop": check_stop.address(), "data": data, "track": keep}))
    # spawn: the workers start clean, with no Unicorn state of this process copied into them. A worker per task
    # while results are kept, so that what a task used is all its process loaded (Python 3.11 and newer).
    fresh = {"max_tasks_per_child": 1} if keep and sys.version_info >= (3, 11) else {}
    return ProcessPoolExecutor(n, mp_context=multiprocessing.get_context("spawn"), initializer=_init,
                               initargs=(data, os.getpid(), keep), **fresh)


def _init(data, owner, track=False):
    global shared, _worker
    _worker = True
    if track:
        taskcache.watch()
    shared = data
    # A worker whose pool owner was killed would finish its task and then wait for work that never comes.
    # The owner is passed in: a worker that starts after that has no parent left to ask.
    if owner:
        lifetime.exit_with_parent(owner)


# Tasks that return check.py entries: a list of them, or (boot_case_task) one. An exception inside such a case must not take the
# whole check down (the app shows only "Emulator konnte nicht starten"): it becomes a failed entry that says what went wrong.
ENTRY_LISTS = {"cases_task", "switch_cases_task", "settings_cases_task", "look_cases_task"}
ENTRY_ONE = {"boot_case_task"}


def crashed(module, name, args, error):
    frame = traceback.extract_tb(error.__traceback__)[-1]
    where = f"{Path(frame.filename).name}:{frame.lineno}"
    group = f" {args[0]}" if args else ""
    return {"id": f"{module.removesuffix('_cases')}:crashed", "ok": False,
            "detail": f"the cases of {module}{group} stopped with {type(error).__name__}: {error} (at {where}); the others ran"}


def _picklable(error):
    try:
        pickle.loads(pickle.dumps(error))
        return True
    except Exception:
        return False


def _run(module, name, args):
    """(result, finished): finished is False when an exception became a failed entry."""
    clock, here = fat32.clock, threading.get_ident()
    # Only for the thread of the task: a service that runs the check itself dates the files of the user's card with this clock too.
    fat32.clock = lambda: CARD_CLOCK if threading.get_ident() == here else clock()
    try:
        return getattr(importlib.import_module(module), name)(*args), True
    except Exception as error:
        if name in ENTRY_LISTS:
            return [crashed(module, name, args, error)], False
        if name in ENTRY_ONE:
            return crashed(module, name, args, error), False
        if _worker and not _picklable(error):
            # Unicorn's UcError cannot be rebuilt from a pickle: the pool would only report a broken process
            raise RuntimeError(f"{type(error).__name__}: {error}") from error
        raise
    finally:
        fat32.clock = clock


def _call(module, name, args):
    return _run(module, name, args)[0]


def _tracked(module, name, args):
    """(result, what the process used, seconds) for taskcache.py; None for a task that stopped with an exception."""
    start = time.perf_counter()
    result, finished = _run(module, name, args)
    return result, taskcache.used() if finished else None, time.perf_counter() - start


def _timed(module, name, args):
    start = time.perf_counter()
    return _call(module, name, args), time.perf_counter() - start


@contextlib.contextmanager
def _without_main(on):
    """spawn starts each worker by running the script that started this process again (check.py imports every case
    module), and the worker would list all of them as used. While `on`, the script is hidden from spawn: a worker
    loads only what its task imports. The tasks name their functions by module, so the workers do not need it."""
    main = sys.modules.get("__main__")
    hidden = {}
    if on and main is not None:
        for name in ("__file__", "__spec__"):
            if getattr(main, name, None) is not None:
                hidden[name] = getattr(main, name)
        if "__file__" in hidden:
            del main.__file__
        if "__spec__" in hidden:
            main.__spec__ = None
    try:
        yield
    finally:
        if main is not None:
            vars(main).update(hidden)


def kept(tasks, data, cache):
    """Indices of the tasks whose result run_tasks would take from the task cache instead of running them."""
    if cache is None or not taskcache.enabled():
        return []
    base = taskcache.inputs(cache, data)
    return [i for i, task in enumerate(tasks) if taskcache.lookup(taskcache.key(base, task))[0]]


def run_tasks(tasks, data, jobs=None, on_done=None, cache=None, on_queue=None, on_metrics=None):
    """Results of [(module, function name, args)] in task order. `on_done(index, result)` is called in the order the tasks finish. Exceptions of a task are raised here, except in the cases of the patches (ENTRY_LISTS), which become a failed entry.

    `cache` (a name for the kind of run) keeps each finished result with the files its task used (taskcache.py) and
    takes a kept one instead of running the task again; the tasks that run start longest first, by the time they took
    last, and `on_queue(indices)` hears that order."""
    global shared
    keep = cache is not None and taskcache.enabled()
    out = [None] * len(tasks)
    todo = list(range(len(tasks)))
    if keep:
        base = taskcache.inputs(cache, data)
        keys = [taskcache.key(base, t) for t in tasks]
        todo = []
        for i, k in enumerate(keys):
            hit, result = taskcache.lookup(k)
            if hit:
                out[i] = result
                if on_done:
                    on_done(i, result)
                if on_metrics:
                    on_metrics({"kind": "task", "task": tasks[i], "cached": True, "seconds": 0})
            else:
                todo.append(i)
        took = taskcache.durations()
        todo.sort(key=lambda i: -took.get(repr(tasks[i]), math.inf))     # never seen counts as long
        if on_queue:
            on_queue(todo)
        seconds = {}

    def finish(i, value):
        if keep:
            value, deps, seconds[repr(tasks[i])] = value
            taskcache.store(keys[i], deps, value)
            elapsed = seconds[repr(tasks[i])]
        elif on_metrics:
            value, elapsed = value
        out[i] = value
        if on_done:
            on_done(i, value)
        if on_metrics:
            on_metrics({"kind": "task", "task": tasks[i], "cached": False, "seconds": elapsed})

    run = _tracked if keep else _timed if on_metrics else _call
    n = workers(len(todo)) if jobs is None else max(1, min(jobs, len(todo)))
    if on_metrics:
        on_metrics({"kind": "pool", "cpus": os.cpu_count() or 1, "workers": n if todo else 0,
                    "tasks": len(tasks), "cache_hits": len(tasks) - len(todo)})
    if n == 1 or not todo:
        before, shared = shared, data
        if keep:
            taskcache.watch()
        try:
            for i in todo:
                finish(i, run(*tasks[i]))
            return out
        finally:
            shared = before
            if keep:
                taskcache.note_durations(seconds)
    try:
        with _without_main(keep), _pool(n, data, keep) as pool:
            futures = {pool.submit(run, *tasks[i]): i for i in todo}
            try:
                for f in as_completed(futures):
                    finish(futures[f], f.result())
            except BaseException:
                pool.shutdown(wait=False, cancel_futures=True)       # a cancelled check does not wait for the tasks not begun
                check_stop.check()
                raise
            finally:
                if keep:
                    taskcache.note_durations(seconds)
            return out
    except (BrokenExecutor, NotImplementedError) as error:
        # Workers that cannot start (a frozen build without worker support) end the pool at once, and a platform without
        # semaphores has no pool at all: do it in this process.
        rest = [i for i in todo if out[i] is None]
        print(f"Prüfung ohne Helfer: {type(error).__name__}: {error}", file=sys.stderr, flush=True)
        left = run_tasks([tasks[i] for i in rest], data, 1, on_done and (lambda j, value: on_done(rest[j], value)), cache, on_metrics=on_metrics)
        for i, value in zip(rest, left):
            out[i] = value
        return out
