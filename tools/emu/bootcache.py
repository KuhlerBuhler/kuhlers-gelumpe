# SPDX-License-Identifier: GPL-2.0-only
"""Boot the firmware once, start from the snapshot every time after.

A boot to the main screen costs about two seconds of CPU, and the checks (check.py,
mfx_cases.py, splash_cases.py, the tests) boot the same firmware with the same flash and
the same held keys again and again. `booted` runs the boot once per (firmware, flash,
held keys, device time) and keeps `Machine.snapshot()` of it, in memory for this process and
in a file for the next one. A machine made from a snapshot goes on bit for bit as the one
that was booted (test_snapshot.py compares the whole RAM, the CPU and the model's state).

`power_on` does the same for any machine that has not run yet, a card in the slot included: the cases
build a device, put a card in, set what they need and run it (splash_cases.Dev.run). The first such run of
one kind is kept, every later one starts from it.

The files live in $GELUMPE_CACHE_DIR/boot and /power-on (default ~/.cache/gelumpe). They hold the
firmware's RAM, so they belong to the user's machine like the firmware itself: never in the
repository, never shared. A file is named by a hash of everything it depends on, including the
source of the model (the machine's module and what it imports, `model_hash`; not the cases), so a
change to the model makes the old files unreachable. GELUMPE_CACHE=off turns the files and the memory off.
A read marks its file as used, and `prune` (check.py, at most once a day) deletes the files nobody used for
GELUMPE_CACHE_DAYS days (default 7, 0 keeps everything): without it the unreachable files piled up to 30 GB.
The files themselves (where they live, reading, writing, pruning, the keys) are cachefiles.py, which the ESX-1's
tools/esx/emu/bootcache.py shares; this module keeps their names. Its _memory is the dict cachefiles reads and
writes: a test empties that one (mock.patch.dict), another dict put here would not be seen.
"""

import hashlib
import json
import pickle
import sys
import types
from importlib.metadata import version
from pathlib import Path
import cachefiles
from cachefiles import (PLAIN, PRUNED, _imports, _in_model, _memory, _once, cache_dir, digest,  # noqa: F401
                        enabled, prune, read, write)
import machine as emu

HERE = Path(__file__).resolve().parent
STAMP = "source-hash.txt"
_source = None


def source_hash(*folders):
    """Hash of the Python and C source of the emulator (and of the given sibling folders of tools/): a change
    to the model makes every file derived from it unreachable."""
    global _source
    if getattr(sys, "frozen", False):
        # Frozen (the app's sidecar), the modules sit in PyInstaller's archive and HERE holds no .py file:
        # build-sidecar.mjs stamps the hash of the source of tools/emu and tools/patch into the bundle.
        if _source is None:
            _source = (None, (HERE / STAMP).read_text().strip())
        return _source[1]
    names = [HERE] + [HERE.parent / f for f in folders]
    key = tuple(map(str, names))
    if _source is None or _source[0] != key:
        h = hashlib.sha256()
        h.update(sys.version.split()[0].encode())
        for folder in names:
            for path in sorted([*folder.glob("*.py"), *folder.glob("*.c")]):
                h.update(path.name.encode())
                h.update(path.read_bytes())
        _source = (key, h.hexdigest())
    return _source[1]


def _module_file(name):
    """The file of a module of this repository (tools/emu/x, tools/patch/x on the path the cases set, tools.patch.y),
    or None for any other module."""
    parts = name.split(".")
    for folder in (HERE / Path(*parts[:-1]), HERE.parent / "patch" / Path(*parts[:-1]), HERE.parent.parent / Path(*parts[:-1])):
        for f in (folder / f"{parts[-1]}.py", folder / parts[-1] / "__init__.py"):
            if f.is_file():
                return f.resolve()
    return None


_models = {}


def model_hash(*modules):
    """Hash of the source of the given modules and of every module of this repository they import, directly or
    not: what a machine of a class from them does. A case module that only drives the machine is not part of it,
    so a new case does not make the kept boots unreachable."""
    if modules not in _models:
        seen = cachefiles.model_files(("bootcache", "machine", *modules), _module_file)
        build = [source_hash("patch")] if getattr(sys, "frozen", False) else []     # no module has a file there
        _models[modules] = cachefiles.files_hash(seen, repr(_unicorn_version()), *build), seen
    return _models[modules][0]


def model_now(*modules):
    """What the source does not show: the plain values of the model's modules and the members of their classes as
    they are in this process. A case may set machine.SLICE or put another function on a class before it boots."""
    model_hash(*modules)
    return cachefiles.values_now(_models[modules][1])


def forget():
    """Drop what this process holds in memory; the files stay."""
    _memory.clear()


def _unicorn_version():
    try:
        return version("unicorn")
    except Exception:
        return None


def booted(payload, flash=None, held=0, seconds=5.0, cls=None, observer=None, hold_power=False):
    """(machine, observer) after `seconds` of device time from power-on with the buttons `held` pressed
    (and the power button, with `hold_power`).

    `cls` is the Machine class (default machine.Machine). `observer(machine)`, if given, makes an object that
    watches the machine from power-on, for example by wrapping a method; it is made before the boot and
    again after a restore, and its attributes (picklable) are kept with the snapshot and put back, so it has seen
    what a real boot would have shown it."""
    cls = cls or emu.Machine
    flash_part = hashlib.sha256(flash).hexdigest() if flash else "blank"
    model = (cls.__module__, *([observer.__module__] if observer else []))
    key = digest("boot-v2", model_hash(*model), model_now(*model), cls.__module__, cls.__qualname__, observer and observer.__qualname__,
                 hashlib.sha256(payload).hexdigest(), flash_part, held, hold_power, repr(float(seconds)))
    blob = read("boot", key)
    if blob is None:
        with _once("boot", key):
            blob = read("boot", key)          # another process may have made it while this one waited
            if blob is None:
                return _boot(key, payload, flash, held, seconds, cls, observer, hold_power)
    snap, kept = pickle.loads(blob)
    m = cls.from_snapshot(snap, payload, flash)
    obj = observer(m) if observer else None
    if obj is not None:
        obj.__dict__.update(kept)
    return m, obj


def _boot(key, payload, flash, held, seconds, cls, observer, hold_power):
    m = cls(payload, flash)
    obj = observer(m) if observer else None
    m.held = held
    if hold_power:
        m.inputs[emu.pin(7, 15)] = 0
    m.run_until(seconds)
    m.finish_boot()                     # Korg's own build may still be loading its user data (Machine.loading)
    if enabled() and not m.asserts and m.mmc.card is None:
        kept = dict(obj.__dict__) if obj is not None else {}
        write("boot", key, pickle.dumps((m.snapshot(), kept), pickle.HIGHEST_PROTOCOL))
    return m, obj


def _power_on_key(m, how):
    """The key of a run of `m` from power-on, or None when it cannot be kept: `m` has run already, a hook or a wrapped
    method watches it (a restore would skip what they see), or its card is not an image in memory."""
    if not enabled() or m.time_ns or m.insns or m.uc._callbacks:
        return None
    if any(isinstance(v, (types.FunctionType, types.MethodType)) for k, v in m.__dict__.items() if k not in emu.SNAP_SKIP):
        return None
    card = m.mmc.card
    if card is not None and not emu.card_in_memory(card):
        return None
    image = card.medium.data if card is not None else None
    if card is not None:
        card.medium.data = b""
    try:
        state = {k: v for k, v in m.model_state().items() if k not in emu.SNAP_SKIP and k != "flash"}
        state["flash"] = {k: v for k, v in m.flash.__dict__.items() if k != "mem"}
        model = pickle.dumps(state, pickle.HIGHEST_PROTOCOL)
    finally:
        if card is not None:
            card.medium.data = image
    cls = type(m)
    # The registers one by one: the saved context of the library holds pointers of this process
    A = m.A
    regs = [m.uc.reg_read(r) for r in [A.UC_ARM_REG_R0 + i for i in range(13)] + [A.UC_ARM_REG_SP, A.UC_ARM_REG_LR, A.UC_ARM_REG_PC,
                                                                                  A.UC_ARM_REG_CPSR, A.UC_ARM_REG_SPSR]]
    return digest("power-on-v1", model_hash(cls.__module__), model_now(cls.__module__), cls.__module__, cls.__qualname__, how, tuple(m.uc.ctl_get_exits()),
                  regs, model, _ram(m), hashlib.sha256(m.flash.mem).digest(),
                  hashlib.sha256(image).digest() if image is not None else b"")


def _ram(m):
    """What the RAM holds before the first run. Mostly just what the machine was made with (the payload at 0xC0000000,
    which page 0 shows too, zeros elsewhere): then the payload's hash stands for it, found by comparing, which is quicker
    than hashing 128 MiB. RAM that someone wrote to before the run is hashed whole."""
    image = bytes(m.uc.mem_read(0xC0000000, m.image_size))
    plain = hashlib.sha256(image).digest() == m.image_sha
    for base, size in emu.SNAP_REGIONS:
        start = m.image_size if base == 0xC0000000 else 0
        for chunk in range(start, size, emu.SNAP_CHUNK):
            if not plain:
                break
            n = min(emu.SNAP_CHUNK, size - chunk)
            plain = m.uc.mem_read(base + chunk, n) == emu.ZERO_CHUNK[:n]
    if plain:
        return b"payload " + m.image_sha
    ram = hashlib.sha256()
    for base, size in emu.SNAP_REGIONS:
        for chunk in range(0, size, emu.SNAP_CHUNK):
            ram.update(m.uc.mem_read(base + chunk, min(emu.SNAP_CHUNK, size - chunk)))
    return ram.digest()


def power_on(m, seconds):
    """Run `m`, a machine that has not run yet, `seconds` of device time past the loading screens of Korg's builds
    (Machine.finish_boot): the same as `m.finish_boot(); m.run_until(seconds)`. When a machine in the same state, with
    the same card, ran that before, `m` is put into the state it ended in instead (Machine.restore, the card included);
    the machine, its flash and its card stay the objects the caller holds."""
    def run():
        m.finish_boot()
        m.run_until(m.time_ns / 1e9 + seconds)
    # A snapshot holds no DSP model state: a machine with the model (dsp_model.py) or a DSP backend attached boots for real.
    key = None if (getattr(m, "dsp_model", None) is not None or getattr(m, "dsp_backend", None) is not None) else _power_on_key(m, repr(float(seconds)))
    if key is None:
        return run()
    blob = read("power-on", key)
    if blob is None:
        with _once("power-on", key):
            blob = read("power-on", key)          # another process may have made it while this one waited
            if blob is None:
                card = m.mmc.card
                base = bytes(card.medium.data) if card is not None else None
                run()
                if not m.asserts:
                    write("power-on", key, m.snapshot(card_base=base))
                return
    m.restore(blob)


def cached_result(kind, parts, compute):
    """compute() -> a JSON-able result (a check that came to its end, whether it passed or not), for the
    inputs `parts` (bytes or reprs). It is kept per inputs and emulator source, so the same files give the
    same answer without booting again; a run that raises is not kept. GELUMPE_CACHE=off runs everything."""
    key = digest("result-v1", kind, source_hash("patch"), *parts)
    hit = read("result", key)
    if hit is not None:
        return json.loads(hit)
    result = compute()
    write("result", key, json.dumps(result, ensure_ascii=False).encode())
    return result
