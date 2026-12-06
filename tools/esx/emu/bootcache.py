# SPDX-License-Identifier: GPL-2.0-only
"""Start the ESX-1 firmware once, start from the snapshot every time after, as the Electribe 2's tools/emu/bootcache.py.

A start costs 3.7 s of CPU to 2.5 s of device time with a new NAND (the Recovery and the main screen) and 3.4 s to 0.8 s
from the NAND All Init left, a restore 0.2 s, and the tests and machine.py start the same firmware with the same NAND
and the same held keys again and again. `booted`
runs the start once per (firmware, internal NAND, card, held keys, device time) and keeps `Machine.snapshot()` of it,
in memory for this process and in a file for the next one. A machine made from a snapshot goes on bit for bit as the
one that was started (test_snapshot.py compares the SDRAM, the CPU, the NAND, the card and the model's state).

`power_on` does the same for any machine that has not run yet, a card in the slot included: the first such run of one
kind is kept, every later one starts from it. `cached_result` keeps the whole result of a check (check.py) where the
task cache is off, in the app's frozen service, as on the Electribe 2.

The files live in $GELUMPE_CACHE_DIR/boot, /power-on and /result (default ~/.cache/gelumpe), next to the Electribe
2's, and are read, written and pruned by the same code (cachefiles.py). The kinds are the same: a key hashes the ESX-1's
model (this module, its machine.py and what they import, the SH-3 core by its source, `model_hash`; frozen, where no
source is there to read, the stamp of the build, `source_hash`; the service, frozen in the app or not, keeps no starts,
only the results of its checks), which no key of the Electribe 2 holds, so the keys of the two never meet, and `prune`
goes by age alone, whatever the kind. The files hold the firmware's RAM and pages of the NAND with the OS on it, so
they belong to the user's machine like the firmware itself: never in the repository, never shared. GELUMPE_CACHE=off
turns the files and the memory off. check.py prunes the folder at most once a day (GELUMPE_CACHE_DAYS), as the
Electribe 2's does.
"""

import hashlib
import json
import pickle
import sys
import types
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2] / "emu"))   # cachefiles.py, shared with the Electribe 2

import cachefiles  # noqa: E402
from cachefiles import _memory, _once, cache_dir, digest, enabled, prune, read, write  # noqa: E402,F401
import machine as emu  # noqa: E402
import sh3  # noqa: E402
import ssfdc  # noqa: E402

HERE = Path(__file__).resolve().parent
STAMP = "source-hash.txt"
# Modules that belong to the process, not to the model: lifetime.py keeps the pid of the process that started this one.
PROCESS = frozenset(("lifetime",))
_source = None


def source_hash(*folders):
    """Hash of the source of the ESX-1's emulator, its Python modules and the SH-3 core's sh3.c (and of the Python
    modules of the given sibling folders of tools/esx, "patch" for the assembler), as the Electribe 2's
    tools/emu/bootcache.py source_hash: build-sidecar.mjs stamps it into the app's frozen service's bundle, where no
    source is there to read (the service loads this module with check.py, for cached_result)."""
    global _source
    if getattr(sys, "frozen", False):
        # Frozen (the app's sidecar), the modules sit in PyInstaller's archive and HERE holds no .py file:
        # build-sidecar.mjs stamps the hash of the source of tools/esx/emu and tools/esx/patch into the bundle.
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
    """The file of a module the ESX-1's tools load from this repository (tools/esx/emu, the assembler in tools/esx/patch
    on the path the tests set, what they share in tools/emu), or None for any other module and for PROCESS."""
    if name in PROCESS:
        return None
    parts = name.split(".")
    for folder in (HERE / Path(*parts[:-1]), HERE.parent / "patch" / Path(*parts[:-1]), HERE.parents[1] / "emu" / Path(*parts[:-1])):
        for f in (folder / f"{parts[-1]}.py", folder / parts[-1] / "__init__.py"):
            if f.is_file():
                return f.resolve()
    return None


_models = {}


def model_hash(*modules):
    """Hash of the source of the given modules and of every module of this repository they import, directly or
    not, and of the SH-3 core (sh3.core_id, its C source): what a machine of a class from them does. A case module that
    only drives the machine is not part of it, so a new case does not make the kept starts unreachable. Frozen (the
    app's sidecar) no source file is there to read: the stamp of the build (source_hash) stands for them."""
    if modules not in _models:
        if getattr(sys, "frozen", False):
            seen = frozenset()
            _models[modules] = cachefiles.files_hash(seen, sh3.core_id(), source_hash("patch")), seen
        else:
            seen = cachefiles.model_files(("bootcache", "machine", *modules), _module_file)
            _models[modules] = cachefiles.files_hash(seen, sh3.core_id()), seen
    return _models[modules][0]


def model_now(*modules):
    """What the source does not show: the plain values of the model's modules and the members of their classes as
    they are in this process. A case may set a constant of machine.py or put another function on a class first. They
    count in a form every process that loaded the same model finds again (cachefiles.values_now with `stable`):
    whatever it loaded first, however its path names the folders, and machine.py on the command line as well as in a
    test. The core is loaded first: until then sh3._lib is None, which tells what the process did, not the model."""
    model_hash(*modules)
    sh3.load()
    return cachefiles.values_now(_models[modules][1], stable=True)


def _boot_key(fw, nand, keys, seconds, card, cls, observer, global_defaults):
    """The key of a start, or None when it cannot be kept: a card from a folder of the host (cardstore.py)."""
    if card is not None and type(card) is not ssfdc.Image:
        return None
    model = (cls.__module__, *([observer.__module__] if observer else []))
    return digest("boot-v1", model_hash(*model), model_now(*model), cls.__module__, cls.__qualname__,
                  observer and observer.__qualname__, *emu.firmware_shas(fw),
                  hashlib.sha256(nand.raw).hexdigest() if nand is not None else "made", global_defaults,
                  hashlib.sha256(card.raw).hexdigest() if card is not None else "none", sorted(keys), repr(float(seconds)))


def booted(fw, nand=None, keys=(), seconds=5.0, card=None, cls=None, observer=None, global_defaults=True):
    """(machine, observer) after `seconds` of device time from power-on with the keys `keys` (scan row, column) held.

    `nand` and `card` are the images of the internal NAND (made from the firmware without one, with the global
    defaults as `global_defaults` says) and of a card in the slot; they become the machine's, as with Machine, and a
    start from a snapshot changes them as the start did. A card from a folder of the host boots for real every time.
    `cls` is the Machine class (default machine.Machine). `observer(machine)`, if given, makes an object that watches
    the machine from power-on, for example by wrapping a method; it is made before the start and again after a
    restore, and its attributes (picklable) are kept with the snapshot and put back, so it has seen what a real start
    would have shown it."""
    cls = cls or emu.Machine
    key = _boot_key(fw, nand, keys, seconds, card, cls, observer, global_defaults)
    blob = read("boot", key) if key is not None else None
    if blob is None:
        if key is None:
            return _boot(key, fw, nand, keys, seconds, card, cls, observer, global_defaults)
        with _once("boot", key):
            blob = read("boot", key)          # another process may have made it while this one waited
            if blob is None:
                return _boot(key, fw, nand, keys, seconds, card, cls, observer, global_defaults)
    snap, kept = pickle.loads(blob)
    m = cls.from_snapshot(snap, fw, nand, card=card, keys=keys, global_defaults=global_defaults)
    obj = observer(m) if observer else None
    if obj is not None:
        obj.__dict__.update(kept)
    return m, obj


def _boot(key, fw, nand, keys, seconds, card, cls, observer, global_defaults):
    m = cls(fw, internal=nand, card=card, keys=keys, global_defaults=global_defaults)
    obj = observer(m) if observer else None
    base = bytes(card.raw) if card is not None and key is not None else None
    m.run_until(seconds)
    if key is not None and enabled() and not m.asserts:
        kept = dict(obj.__dict__) if obj is not None else {}
        write("boot", key, pickle.dumps((m.snapshot(card_base=base), kept), pickle.HIGHEST_PROTOCOL))
    return m, obj


def _power_on_key(m, how):
    """The key of a run of `m` from power-on, or None when it cannot be kept: `m` has run already, something put
    between the bus and the model or onto the machine watches it (a restore would skip what it sees), or its card is
    not an image in memory."""
    if not enabled() or m.cycles() or not m.own_bus():
        return None
    if any(isinstance(v, (types.FunctionType, types.MethodType)) for k, v in m.__dict__.items() if k not in emu.SNAP_SKIP):
        return None
    card = m.card
    if card is not None and not emu.card_in_memory(card):
        return None
    model = pickle.dumps(m.parts(), pickle.HIGHEST_PROTOCOL)
    cls = type(m)
    return digest("power-on-v1", model_hash(cls.__module__), model_now(cls.__module__), cls.__module__, cls.__qualname__, how,
                  *emu.firmware_shas(m.fw), repr(m.profile), sorted(m.exits), bytes(m.core.regs), model, _ram(m),
                  hashlib.sha256(bytes(m.flash)).digest(),
                  hashlib.sha256(m.internal.image.raw).digest(), hashlib.sha256(card.image.raw).digest() if card is not None else b"")


def _ram(m):
    """What the SDRAM holds before the first run. Mostly zeros: then that stands for it, found by comparing, which is
    quicker than hashing 32 MiB. SDRAM that someone wrote to before the run is hashed whole."""
    sdram = memoryview(m.sdram).cast("B")
    for chunk in range(0, emu.SDRAM_SIZE, emu.SNAP_CHUNK):
        if bytes(sdram[chunk:chunk + emu.SNAP_CHUNK]) != emu.ZERO_CHUNK:
            return hashlib.sha256(sdram).digest()
    return b"zero"


def power_on(m, seconds):
    """Run `m`, a machine that has not run yet, `seconds` of device time: the same as `m.run_until(seconds)`. When a
    machine in the same state, with the same NAND and card, ran that before, `m` is put into the state it ended in
    instead (Machine.restore, the NAND and the card included); the machine, its NAND and its card stay the objects the
    caller holds."""
    def run():
        m.run_until(m.time() + seconds)
    key = _power_on_key(m, repr(float(seconds)))
    if key is None:
        run()
        return
    blob = read("power-on", key)
    if blob is None:
        with _once("power-on", key):
            blob = read("power-on", key)          # another process may have made it while this one waited
            if blob is None:
                card = m.card
                base = bytes(card.image.raw) if card is not None else None
                run()
                if not m.asserts:
                    write("power-on", key, m.snapshot(card_base=base))
                return
    m.restore(blob)


def cached_result(kind, parts, compute):
    """compute() -> a JSON-able result (a check that came to its end, whether it passed or not), for the inputs `parts`
    (bytes or reprs), as the Electribe 2's tools/emu/bootcache.py cached_result. It is kept per inputs and the ESX-1's
    emulator source (source_hash), so the same files give the same answer without starting again; a run that raises is
    not kept. GELUMPE_CACHE=off runs everything."""
    key = digest("result-v1", kind, source_hash("patch"), *parts)
    hit = read("result", key)
    if hit is not None:
        return json.loads(hit)
    result = compute()
    write("result", key, json.dumps(result, ensure_ascii=False).encode())
    return result
