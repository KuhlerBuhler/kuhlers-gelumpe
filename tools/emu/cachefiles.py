# SPDX-License-Identifier: GPL-2.0-only
"""The cache files of both emulators: where they live, how a key is made, reading, writing and pruning.

The boot snapshots (bootcache.py here for the Electribe 2, tools/esx/emu/bootcache.py for the ESX-1) and the results
of the check tasks (taskcache.py) keep bytes in $GELUMPE_CACHE_DIR/<kind>/<key> (default ~/.cache/gelumpe) and, for
this process, in memory. A key is a hash of everything the bytes depend on (`digest`), the source of the model that
made them included (`model_files`, `files_hash`, `values_now`), so a change to the model makes the old files
unreachable. GELUMPE_CACHE=off turns the files and the memory off. A read marks its file as used, and `prune` deletes
the files nobody used for GELUMPE_CACHE_DAYS days (default 7, 0 keeps everything), whatever their kind and device.
Nothing here knows a device: that is in the modules that use it.
"""

import ast
import hashlib
import os
import sys
import tempfile
import time
from pathlib import Path

_memory = {}


def enabled():
    return os.environ.get("GELUMPE_CACHE", "").lower() != "off"


def cache_dir(*parts):
    base = os.environ.get("GELUMPE_CACHE_DIR") or Path.home() / ".cache" / "gelumpe"
    return Path(base).joinpath(*parts)


def _imports(path):
    """Names of the modules a source file imports, anywhere in it (also inside functions)."""
    names = set()
    for node in ast.walk(ast.parse(path.read_bytes(), str(path))):
        if isinstance(node, ast.Import):
            names.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            names.add(node.module)
            names.update(f"{node.module}.{a.name}" for a in node.names)
    return names


def model_files(names, module_file):
    """The source files of the modules `names` and of every module they import, directly or not, that
    `module_file(name)` finds (it gives a module's file, or None for one that is not part of the model)."""
    seen, todo = set(), [f for f in map(module_file, names) if f]
    while todo:
        f = todo.pop()
        if f in seen:
            continue
        seen.add(f)
        todo.extend(g for g in map(module_file, _imports(f)) if g and g not in seen)
    return frozenset(seen)


def files_hash(files, *extra):
    """Hash of the Python version, the strings `extra` (what else the model runs on, such as a library's version) and
    the files' names and contents."""
    h = hashlib.sha256()
    h.update(sys.version.split()[0].encode())
    for part in extra:
        h.update(part.encode())
    for f in sorted(files):
        h.update(f.name.encode())
        h.update(f.read_bytes())
    return h.hexdigest()


PLAIN = (int, float, str, bytes, bool, type(None), tuple, frozenset)
_in_model = {}


def _stable(value):
    """repr of a plain value, the same in every process: a frozenset by its members in order. Python iterates a set of
    strings in the order of their hashes, and those differ from process to process (PYTHONHASHSEED)."""
    if type(value) is frozenset:
        return f"frozenset({sorted(map(_stable, value))!r})"
    if type(value) is tuple:
        return f"({''.join(_stable(v) + ', ' for v in value)})"
    return repr(value)


def values_now(files, stable=False):
    """What the source does not show: the plain values of the modules loaded from `files` and the members of their
    classes as they are in this process. A case may set a module's constant or put another function on a class
    before it boots. With `stable` another process that loaded the same finds the same, whatever it loaded first and
    however its path names the folders: the modules by name, a frozenset by its members in order, without what only
    tells where and how a module was loaded (its `__file__`, `__cached__` and the other `__x__` names, and `__main__`,
    the second copy of a file run as a script, such as machine.py on the command line) and without a class's
    `__slotnames__` (which pickle puts on a class when it first pickles one of its objects); without it (the
    Electribe 2's bootcache.py) as `repr` gives them, as this process has them, in the order it loaded them."""
    show = _stable if stable else repr
    parts = []
    modules = list(sys.modules.items())
    if stable:
        modules = sorted(((name, m) for name, m in modules if name != "__main__"), key=lambda item: item[0])
    for _, module in modules:
        f = getattr(module, "__file__", None)
        if f and (f, files) not in _in_model:
            _in_model[(f, files)] = Path(f).resolve() in files
        if not f or not _in_model[(f, files)]:
            continue
        for k, v in sorted(vars(module).items()):
            if stable and k.startswith("__") and k.endswith("__"):
                continue
            if type(v) is bytes:
                parts.append((module.__name__, k, hashlib.sha256(v).digest()))
            elif type(v) in PLAIN:
                parts.append((module.__name__, k, show(v)))
            elif isinstance(v, type) and v.__module__ == module.__name__:
                for name, member in sorted(vars(v).items()):
                    if stable and name == "__slotnames__":
                        continue
                    parts.append((module.__name__, k, name, show(member) if type(member) in PLAIN else
                                  f"{getattr(member, '__module__', '')}.{getattr(member, '__qualname__', type(member).__name__)}"))
    return digest(*parts)


def digest(*parts):
    h = hashlib.sha256()
    for part in parts:
        data = part if isinstance(part, (bytes, bytearray, memoryview)) else repr(part).encode()
        h.update(len(data).to_bytes(8, "little"))
        h.update(data)
    return h.hexdigest()


def forget():
    """Drop what this process holds in memory; the files stay."""
    _memory.clear()


def read(kind, key):
    if not enabled():
        return None
    if (kind, key) in _memory:
        return _memory[(kind, key)]
    path = cache_dir(kind, key)
    try:
        data = path.read_bytes()
    except OSError:
        return None
    try:
        os.utime(path)          # used now: prune keeps it
    except OSError:
        pass
    _memory[(kind, key)] = data
    return data


PRUNED = ".pruned"


def prune(days=None, now=None):
    """Delete the cached files not written or read for `days` days (GELUMPE_CACHE_DAYS, default 7; 0 keeps them).
    Runs at most once a day; a file another process still uses was touched by it, so it stays. Returns the bytes freed."""
    if days is None:
        try:
            days = float(os.environ.get("GELUMPE_CACHE_DAYS", "7"))
        except ValueError:
            days = 7.0
    if not enabled() or days <= 0:
        return 0
    now = time.time() if now is None else now
    base = cache_dir()
    stamp = base / PRUNED
    try:
        if now - stamp.stat().st_mtime < 86400:
            return 0
    except OSError:
        pass
    cutoff = now - days * 86400
    freed = 0
    try:
        folders = [f for f in base.iterdir() if f.is_dir()]
    except OSError:
        return 0
    for folder in folders:
        try:
            entries = list(os.scandir(folder))
        except OSError:
            continue
        for e in entries:
            try:
                st = e.stat(follow_symlinks=False)
                if e.is_file(follow_symlinks=False) and st.st_mtime < cutoff:
                    os.unlink(e.path)
                    freed += st.st_size
            except OSError:
                pass            # gone already or not ours to delete
    try:
        stamp.touch()
        os.utime(stamp, (now, now))
    except OSError:
        pass
    return freed


def write(kind, key, data):
    """Store bytes; a file appears whole or not at all, so processes that run side by side cannot read a half one."""
    if not enabled():
        return
    _memory[(kind, key)] = data
    tmp = None
    try:
        folder = cache_dir(kind)
        folder.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=folder, prefix=".tmp-")
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, folder / key)
    except OSError:
        # A cache that cannot be written is no cache; the run goes on without it. On Windows the replace fails while
        # another process reads or replaces the same file (no _once lock there): then its temporary file goes as well.
        if tmp is not None:
            try:
                os.unlink(tmp)
            except OSError:
                pass


class _once:
    """While one process makes the file for `key`, the others that want it wait for it instead of making it too
    (workers that start the same boot at the same time). No lock where fcntl is missing or the folder cannot be written."""

    def __init__(self, kind, key):
        self.path = cache_dir(kind, key + ".lock")
        self.file = None

    def __enter__(self):
        if not enabled():
            return self
        try:
            import fcntl
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.file = open(self.path, "w")
            fcntl.flock(self.file, fcntl.LOCK_EX)
        except (ImportError, OSError):
            self.file = None
        return self

    def __exit__(self, *exc):
        if self.file is not None:
            self.file.close()
