# SPDX-License-Identifier: GPL-2.0-only
"""Who reads and writes the RAM a patch of the ESX-1's OS could keep, by range and phase, as tools/emu/ramwatch.py and
tools/emu/highram_watch.py do for the Electribe 2.

A patch of the .BSS keeps its code and its state in RAM the OS never touches (docs/esx-patcher.md, "Speicherorte").
Unlike the Electribe 2's image the .BSS has no erased runs: what is free there is measured, here. The core marks every
byte of the watched window (WATCH: the OS image and all SDRAM behind it) that a data read takes and every instruction it
runs (sh3.Core.watch). Writes it does not mark: a write shows as a byte that changed between two looks, once with the
window as the bootloader left it and once poisoned (`--poison`: at the jump into the OS every byte of the ranges is
flipped), so a byte the OS writes differs in one run or the other. The SDRAM behind the image starts with zeros, as the
emulator makes it; `--canary` puts the Electribe 2's canary there instead (address XOR CANARY, as tools/device/canary.py
fills its RAM). DMA transfers are noted where the board moves them (Machine.dma_transfer). Every access counts for the
phase the run is in: the bootloader (power on to the jump into the OS), the OS's start (to its main loop) and the phases
of the run after it. Per phase the report also names the first byte behind the image that was read, run or written, and
the addresses of the bytes written in the OS's code and data.

The core marks bytes, not program counters. Which code reaches a range is read offline instead (`pointers`): the words
of the OS whose value lies in it and the pc-relative loads that take each of them.

    tools/emu/.venv/bin/python tools/esx/emu/ramwatch.py --fw-dir /path/to/firmware [--report out.json]
        [--only starts|run] [--poison [START:END ...]] [--canary]

`--only starts` runs the start ways: bootmap.scenarios from a new NAND and from one after "All Init", "All Init"
confirmed, and every way of bootmap.scenarios once more from the NAND after "All Init" with a card in the slot (`card`),
SysVerUp confirmed among them, for CARD_SECONDS so the bootloader's updates get done. `--only run` is one run from the
NAND after "All Init" with a card: play with MIDI notes and clock, pattern switch, the menus, card Save and Load, a MIDI
dump out and back in, sampling, WRITE. `--poison` without ranges flips the run of the image behind the kernel pool up to
the head. The run's card is new (fat12.py makes it, the OS writes it); the start ways' card is made at run time and kept
in memory only: USER.ESX as the OS writes it, and the own .BFS, .BSS and .BDS, which the bootloader's updates take. The
report holds no firmware bytes: counts, ranges, addresses, times in device time and digests.
"""

import argparse
import collections
import hashlib
import json
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.append(str(Path(__file__).resolve().parents[2] / "emu"))   # lifetime.py and parallel.py, shared with the E2

import bootmap  # noqa: E402
import fat12  # noqa: E402
import firmware  # noqa: E402
import lifetime  # noqa: E402
import machine as machine_mod  # noqa: E402
import parallel  # noqa: E402
import sh3  # noqa: E402
import ssfdc  # noqa: E402
from machine import Machine, hold, run_keys  # noqa: E402
from startmodes import HOLD_S  # noqa: E402

IMAGE, IMAGE_SIZE = bootmap.IMAGE, bootmap.IMAGE_SIZE
SDRAM_END = machine_mod.SDRAM + machine_mod.SDRAM_SIZE
WATCH = (IMAGE, SDRAM_END)            # the OS image and all SDRAM behind it
PAGE = 0x1000
GLOBAL_BLOCK = 0x0C2D0000             # the OS loads its global block here at every start (data/patch-ram-esx.mjs)
ALL_INIT = ("9,0+11,3@0", "@0.3", "9,2@0.5", "@0.8")   # WRITE + SOLO at power on, PLAY confirms (startmodes "All Init")
SYS_VER_UP = ("8,5+8,4@0", "@0.3", "9,2@0.5", "@0.8")  # the arrow keys at power on, PLAY confirms "SysVerUp Sure?"
CONFIRMED = {"All Init confirmed": ALL_INIT, "SysVerUp confirmed": SYS_VER_UP}
CARD_SECONDS = 8.0                    # device time of a way with the card: the bootloader's updates are done by then
CANARY = 0x5A5AA5A5                   # --canary: every word behind the image holds its address XOR this at power on
SPOTS = ("OS code and data",)         # the named ranges whose bytes written from the jump into the OS on are listed


def ranges(fw, profile):
    """The named ranges a patch could keep RAM in, [start, end) RAM addresses, from the OS's own code: the image behind
    the kernel pool up to the compensation word, the word, the head, and the SDRAM behind the image."""
    pool_end = firmware.os_ram(fw, profile)["pool"][1]
    image_end = profile.os_base + IMAGE_SIZE
    head = image_end - firmware.HEADER
    return [("behind the kernel pool", pool_end, head - 4), ("compensation word", head - 4, head),
            ("head", head, image_end), ("behind the image", image_end, SDRAM_END)]


def os_parts(fw, profile):
    """The OS's own parts of the image, [start, end): its code and data, its cleared RAM, its kernel's pool."""
    ram = firmware.os_ram(fw, profile)
    return [("OS code and data", profile.os_base, ram["bss"][0][0]), ("OS RAM, cleared", ram["bss"][0][0], ram["bss"][1][1]),
            ("kernel pool", *ram["pool"])]


def flip(m, spans):
    """Poisons the spans ([start, end) RAM addresses): every byte flipped, so whatever the OS writes there differs from
    what stood there in the plain run or in this one."""
    for lo, hi in spans:
        m.core.write(lo, bytes(b ^ 0xFF for b in m.core.read(lo, hi - lo)))


def page_runs(pages, gap=0):
    """Sorted page indices (address // PAGE) as [first address, end address) runs; pages up to `gap` apart are joined."""
    out = []
    for p in sorted(pages):
        if out and p - out[-1][1] <= gap + 1:
            out[-1][1] = p + 1
        else:
            out.append([p, p + 1])
    return [(a * PAGE, b * PAGE) for a, b in out]


def untouched(lo, hi, touched):
    """The parts of [lo, hi) no touched span ([start, end)) overlaps."""
    free = [(lo, hi)]
    for s, e in sorted(touched):
        free = [piece for a, b in free for piece in ((a, min(b, s)), (max(a, e), b)) if piece[0] < piece[1]]
    return free


def changed(new, old, a, b):
    """How many bytes of [a, b) differ between two equal-length byte strings, compared page by page."""
    n, x = 0, a
    while x < b:
        y = min(b, (x // PAGE + 1) * PAGE)
        if new[x:y] != old[x:y]:
            n += sum(p != q for p, q in zip(new[x:y], old[x:y]))
        x = y
    return n


def first_change(new, old, a, b):
    """The first index of [a, b) where two byte strings differ, or None."""
    x = int.from_bytes(new[a:b], "big") ^ int.from_bytes(old[a:b], "big")
    return None if not x else a + (8 * (b - a) - x.bit_length()) // 8


def canary(m, lo, hi):
    """Puts the canary into [lo, hi): every word its address XOR CANARY, big endian as the core reads it."""
    for at in range(lo, hi, 0x100000):
        end = min(hi, at + 0x100000)
        m.core.write(at, struct.pack(f">{(end - at) // 4}I", *(a ^ CANARY for a in range(at, end, 4))))


class Watch:
    """Marks reads and runs in [lo, hi) and notes the DMA transfers through it. take() says what happened since the last
    take: per page (PAGE bytes) and per named range ([(name, start, end)]) the bytes read, the bytes run and the bytes
    whose content changed (written), from `floor` on the first byte of each kind, and for the named ranges in `spots`
    the address of every byte written; set_phase() files that under the phase the run was in."""

    def __init__(self, m, named=(), lo=WATCH[0], hi=WATCH[1], floor=None, spots=()):
        self.m, self.lo, self.hi, self.named = m, lo, hi, list(named)
        self.floor, self.spots = floor, tuple(spots)
        self.ran, self.read = m.core.watch(lo, hi - lo)
        self._ran = self._read = bytes(hi - lo)
        self._content = m.core.read(lo, hi - lo)
        self.phase = "bootloader"
        # phase -> {"pages": {kind: {page address: n}}, "named": {name: {kind: n}}, "first": {kind: address},
        #           "spots": {name: [address]}}
        self.phases = collections.OrderedDict()
        self.dma = []                                # (phase, "read" or "written", start, end)
        move = m.chip.dma_move

        def dma_move(src, dst, unit, count, src_step, dst_step):
            for kind, base, step in (("read", src, src_step), ("written", dst, dst_step)):
                a = base & 0x1FFFFFFF
                b = a + (abs(step) * count if step else unit)
                if a < self.hi and self.lo < b:
                    self.dma.append((self.phase, kind, max(a, self.lo), min(b, self.hi)))
            return move(src, dst, unit, count, src_step, dst_step)
        m.chip.dma_move = dma_move

    def take(self):
        """{"pages": {"read", "ran", "written": {first address of a page: bytes}}, "named": {name: {kind: bytes}}, "first":
        {kind: address}, "spots": {name: [address]}} since the last take; pages where nothing happened, and kinds with
        nothing from `floor` on, are left out."""
        ran, read = bytes(self.ran), bytes(self.read)
        content = self.m.core.read(self.lo, self.hi - self.lo)
        pages = {"read": {}, "ran": {}, "written": {}}
        first = {}
        floor = None if self.floor is None else self.floor - self.lo
        for at in range(0, self.hi - self.lo, PAGE):
            end = at + PAGE
            for key, new, old in (("read", read, self._read), ("ran", ran, self._ran), ("written", content, self._content)):
                if new[at:end] == old[at:end]:
                    continue
                pages[key][self.lo + at] = (changed(new, old, at, end) if key == "written"
                                            else new.count(1, at, end) - old.count(1, at, end))
                if floor is not None and end > floor and key not in first:
                    i = first_change(new, old, max(at, floor), end)
                    if i is not None:
                        first[key] = self.lo + i
        named, spots = {}, {}
        for name, lo, hi in self.named:
            a, b = max(lo, self.lo) - self.lo, min(hi, self.hi) - self.lo
            named[name] = {"read": read.count(1, a, b) - self._read.count(1, a, b),
                           "ran": ran.count(1, a, b) - self._ran.count(1, a, b),
                           "written": changed(content, self._content, a, b)}
            if name in self.spots:
                spots[name] = [self.lo + i for at in range(a - a % PAGE, b, PAGE)
                               if content[max(a, at):min(b, at + PAGE)] != self._content[max(a, at):min(b, at + PAGE)]
                               for i in range(max(a, at), min(b, at + PAGE)) if content[i] != self._content[i]]
        self._ran, self._read, self._content = ran, read, content
        return {"pages": pages, "named": named, "first": first, "spots": spots}

    def set_phase(self, phase):
        """Files what happened since the last phase change under the current phase and starts `phase`."""
        got = self.take()
        row = self.phases.setdefault(self.phase, {"pages": {"read": {}, "ran": {}, "written": {}}, "named": {}, "first": {},
                                                  "spots": {}})
        for key, pages in got["pages"].items():
            for at, n in pages.items():
                row["pages"][key][at] = row["pages"][key].get(at, 0) + n
        for name, counts in got["named"].items():
            mine = row["named"].setdefault(name, {"read": 0, "ran": 0, "written": 0})
            for key, n in counts.items():
                mine[key] += n
        for key, at in got["first"].items():
            row["first"][key] = min(at, row["first"].get(key, at))
        for name, spots in got["spots"].items():
            row["spots"][name] = sorted(set(row["spots"].get(name, [])) | set(spots))
        self.phase = phase

    def masks(self):
        """The marks so far: (ran, read), bytes of 0 and 1 over [lo, hi)."""
        return bytes(self.ran), bytes(self.read)

    def stop(self):
        self.set_phase("end")
        self.m.core.watch()


def byte_runs(addresses):
    """Sorted addresses as [first, end) runs."""
    out = []
    for at in addresses:
        if out and at == out[-1][1]:
            out[-1][1] = at + 1
        else:
            out.append([at, at + 1])
    return out


def summary(watch, behind):
    """Per phase: per named range the bytes read, run and written and the DMA transfers through it, from `behind` (an
    address on a page) on the pages touched, as runs, and the first byte of each kind there (the watch's floor), and the
    bytes written in its `spots`, as runs. No firmware bytes."""
    out = []
    for phase, row in watch.phases.items():
        entry = {"phase": phase, "ranges": {}, "touched_behind": {}}
        for name, lo, hi in watch.named:
            entry["ranges"][name] = {**row["named"].get(name, {"read": 0, "ran": 0, "written": 0}),
                                     "dma": sum(1 for p, _, a, b in watch.dma if p == phase and a < hi and lo < b)}
        for key in ("read", "ran", "written"):
            pages = [at // PAGE for at in row["pages"][key] if at >= behind]
            entry["touched_behind"][key] = [[f"0x{a:08X}", f"0x{b:08X}"] for a, b in page_runs(pages)]
        entry["first_behind"] = {key: f"0x{row['first'][key]:08X}" if key in row["first"] else None
                                 for key in ("read", "ran", "written")}
        entry["written_at"] = {name: [[f"0x{a:08X}", f"0x{b:08X}"] for a, b in byte_runs(row["spots"].get(name, []))]
                               for name in watch.spots}
        entry["dma"] = [[kind, f"0x{a:08X}", f"0x{b:08X}"] for p, kind, a, b in watch.dma if p == phase][:20]
        out.append(entry)
    return out


def exact(watch, lo, hi):
    """Bytes of [lo, hi) read and run over the whole run (from the marks), the bytes written in its phases (a byte
    written in two phases counts twice) and the DMA transfers through it."""
    ran, read = watch.masks()
    a, b = lo - watch.lo, hi - watch.lo
    written = sum(row["named"].get(name, {}).get("written", 0) for row in watch.phases.values()
                  for name, x, y in watch.named if (x, y) == (lo, hi))
    return {"read": read.count(1, a, b), "ran": ran.count(1, a, b), "written": written,
            "dma": sum(1 for _, _, x, y in watch.dma if x < hi and lo < y)}


def pointers(payload, base, lo, hi):
    """The words of code and data `payload` (loaded at `base`) whose value lies in [lo, hi), offline: where each sits
    and the pc-relative loads (mov.l @(disp,PC),Rn) that take it, as RAM addresses."""
    loads = collections.defaultdict(list)
    for off in range(0, len(payload) - 1, 2):
        w = (payload[off] << 8) | payload[off + 1]
        if w & 0xF000 == 0xD000:
            pc = base + off
            loads[((pc + 4) & ~3) + 4 * (w & 0xFF)].append(pc)
    out = []
    for off in range(0, len(payload) - 3, 4):
        value = struct.unpack_from(">I", payload, off)[0]
        if lo <= value < hi:
            out.append({"at": base + off, "value": value, "loaded_by": loads.get(base + off, [])})
    return out


def digest(value):
    return hashlib.sha256(json.dumps(value).encode()).hexdigest()[:16]


def fingerprint(m, log_from=0, midi=()):
    """What the run did that a poisoned run has to do alike: no firmware bytes, digests of the display, of the program and
    erase commands to NAND and card (command and page, in order) and of MIDI out."""
    screens = [list(s) for s in m.screen_log[log_from:]]
    return {"booted_ms": m.boot_ms, "asserts": m.asserts, "screens": len(screens), "screen_log": digest(screens),
            "nand_writes": len(m.internal.log), "nand_log": digest(m.internal.log),
            "card_writes": len(m.card.log) if m.card else None, "card_log": digest(m.card.log) if m.card else None,
            "midi_out": len(midi), "midi_sha256": hashlib.sha256(b"".join(midi)).hexdigest()[:16],
            "lines": list(m.lcd.lines())}


class Run(Machine):
    """A machine that watches WATCH from power on (with `fill` the canary behind the image); at the jump into the OS it
    notes whether the image arrived as the file holds it, poisons `poison`, starts the phase "OS start" and from then on
    lists the bytes written in SPOTS; at the main loop the phase "after the main loop began"."""

    def __init__(self, fw, poison=(), fill=False, **kw):
        super().__init__(fw, **kw)
        named = ranges(fw, self.profile)
        if fill:
            canary(self, named[3][1], named[3][2])
        self.watch = Watch(self, named + os_parts(fw, self.profile), floor=named[3][1])
        self.poison = list(poison)
        self.os_entry = self.profile.value("os_entry")
        self.add_exit(self.os_entry)
        self.add_exit(self.profile.main_loop)
        self.entered = None
        self.image_as_file = None
        self.main = False

    def _drop(self, pc):
        self.exits.discard(pc)
        self._arm()

    def run_until(self, seconds, wall=None):
        """Machine.run_until, going on past the two exits (the core runs the instruction it stopped before)."""
        while True:
            stop = super().run_until(seconds, wall)
            pc = self.core.regs.pc
            if stop != sh3.STOP_EXIT or self.asserts or pc not in self.exits:
                return stop
            if pc == self.os_entry:
                self.entered = round(self.time_ns / 1e6, 1)
                lo, hi = firmware.os_ram(self.fw, self.profile)["pool"][1], self.profile.os_base + IMAGE_SIZE
                loaded = (self.fw.bss.payload + self.fw.bss.header)[lo - self.profile.os_base:hi - self.profile.os_base]
                self.image_as_file = self.core.read(lo, hi - lo) == loaded
                self.watch.set_phase("OS start")
                flip(self, self.poison)
                self.watch.take()                     # the poison is no write of the OS
                self.watch.spots = SPOTS              # nor is the bootloader's load of the image
                self._drop(pc)
            elif self.booted:                         # the main loop's code is the profile's (Machine._mark)
                self.main = True
                self.watch.set_phase("after the main loop began")
                self._drop(pc)


def nands(fw):
    """The NANDs the start ways and the run start from: a new one (None) and one after "All Init" confirmed, raw."""
    m = Machine(fw)
    run_keys(m, 5.2, [machine_mod.parse_keys(s) for s in ALL_INIT])
    return {"new": None, "all_init": bytes(m.internal.image.raw)}


def card(fw, nand_raw):
    """The start ways' card, raw, made at run time and kept in memory only: USER.ESX as the OS writes it (Save All, from
    `nand_raw`), and the own .BFS, .BSS and .BDS, which the bootloader's updates take by their extension."""
    m = Machine(fw, internal=ssfdc.Image.load(nand_raw), card=fat12.Card.new().image)
    while not m.booted and not m.asserts and m.time() < 3.0:
        m.run_until(min(m.time() + 0.01, 3.0))
    save_all(Script(m))
    made = fat12.Card(m.card.image)
    for kind, data in zip(("BFS", "BSS", "BDS"), fw.files()):
        made.add(f"SYSTEM.{kind}", data)
    return bytes(made.image.raw)


def start(fw, nand_raw, name, poison=(), card_raw=None, seconds=bootmap.SECONDS, fill=False):
    """One start way (bootmap.scenarios), or one confirmed at its "Sure?" (CONFIRMED; "All Init confirmed" from a new
    NAND): until the main loop or `seconds`. `card_raw` is a card in the slot."""
    slot = ssfdc.Image.load(card_raw) if card_raw else None
    if name in CONFIRMED:
        m = Run(fw, poison, fill, internal=ssfdc.Image.load(nand_raw) if nand_raw else None, card=slot)
        run_keys(m, 5.2, [machine_mod.parse_keys(s) for s in CONFIRMED[name]])
        while not m.main and not m.asserts and m.time() < max(6.0, seconds):
            m.run_until(min(m.time() + bootmap.SLICE_S, max(6.0, seconds)))
    else:
        opts = dict(dict(bootmap.scenarios())[name])
        nand = bootmap.nand_for(opts.pop("nand"), nand_raw, fw)
        m = Run(fw, poison, fill, internal=nand, card=slot, keys=opts.get("keys", ()),
                straps=opts.get("straps", machine_mod.STRAPS))
        hold_s = opts.get("hold_s", HOLD_S)
        while m.time() < seconds and not m.asserts and not m.main:
            if m.keys and m.time() >= hold_s:
                hold(m, ())
            until = min(m.time() + bootmap.SLICE_S, seconds)
            if m.keys:
                until = min(until, hold_s)
            m.run_until(until)
    m.watch.stop()
    return m


class Script:
    """The run after the start, with the phase names of the report."""

    def __init__(self, m):
        self.m = m
        self.midi = []
        self.log = []

    def phase(self, name):
        """Starts a phase (the machine is a Run); the log notes where the run stood when the last one ended."""
        self.midi += self.m.midi_out()
        self.log.append(self.state(self.m.watch.phase))
        self.m.watch.set_phase(name)

    def state(self, phase):
        m = self.m
        return {"phase": phase, "device_s": round(m.time(), 2), "nand_writes": len(m.internal.log),
                "card_writes": len(m.card.log) if m.card else None, "midi_out": len(self.midi), "lines": list(m.lcd.lines())}

    def press(self, key, hold_s=0.15, after=0.3):
        t = self.m.time()
        run_keys(self.m, hold_s + after, [(t, {key}), (t + hold_s, set())])

    def shifted(self, key):
        """SHIFT held, then `key`, as the SHIFT functions and the menus of the Global menu open."""
        t = self.m.time()
        run_keys(self.m, 0.7, [(t, {(0, 1)}), (t + 0.1, {(0, 1), key}), (t + 0.25, {(0, 1)}), (t + 0.35, set())])

    def dial(self, steps):
        run_keys(self.m, 0.5, [], dial=[(self.m.time(), steps)])

    def midi_in(self, data, after=0.2):
        run_keys(self.m, after, [], midi=[(self.m.time(), bytes.fromhex(data))])

    def knob(self, gc, value, after=0.3):
        run_keys(self.m, after, [], [(self.m.time(), gc, value)])

    def wait(self, seconds):
        run_keys(self.m, seconds, [])


PATTERN, GLOBAL, PLAY, STOP, WRITE, REC, SAMPLE, DOWN = (9, 5), (11, 4), (9, 2), (9, 3), (9, 0), (8, 2), (11, 5), (8, 4)
STEP15, STEP16 = (7, 5), (7, 4)


def save_all(s):
    """GLOBAL, SHIFT + 16 (CardMenu), Save, All: the OS writes USER.ESX on the card; then back to the pattern."""
    s.press(GLOBAL)
    s.shifted(STEP16)
    s.dial(1)
    s.press(STEP16)
    s.press(STEP16)
    s.press(STEP16, after=1.0)
    s.wait(2.0)
    s.press(PATTERN)


def script(s):
    """The phases of the run, in order (docs/messungen/2026-12-06-esx-ram-frei.md lists them)."""
    s.phase("idle on the main screen")
    s.wait(1.0)
    s.phase("play: parts, steps, PLAY, MIDI notes and controllers in, knobs, dial, Effect")
    s.press((0, 3))
    for step in ((0, 5), (2, 5), (4, 5), (6, 5), (1, 4), (3, 4)):
        s.press(step, after=0.1)
    s.press(PLAY)
    for data in ("902464", "802400", "B00764", "B04A20", "E00040", "992640", "892600"):
        s.midi_in(data)
    for gc, v in (((2, 3), 0x3FF), ((2, 3), 0), ((0, 0), 0x100), ((0, 3), 0x380), ((1, 2), 0x100), ((1, 2), 0x3FF)):
        s.knob(gc, v)
    s.dial(1)
    run_keys(s.m, 0.3, [], effect=[(s.m.time(), 3)])
    s.wait(1.0)
    s.phase("pattern switch while playing and stopped, Program Change in")
    s.dial(1)
    s.wait(1.0)
    s.midi_in("C005", after=1.0)
    s.press(STOP)
    s.dial(-1)
    s.midi_in("C001", after=0.5)
    s.phase("menus: KEYBOARD, PART EDIT, STEP EDIT, SONG, SAMPLE, SHIFT functions, Global pages, MIDIUtil")
    s.press((1, 1))
    for step in ((0, 5), (0, 4), (1, 5)):
        s.press(step, after=0.1)
    s.press((1, 1))
    s.press((9, 4))
    for _ in range(4):
        s.press(DOWN)
    s.dial(1)
    s.press((10, 5))
    s.press((0, 5))
    s.press((10, 4))
    s.press(PLAY)
    s.wait(1.0)
    s.press(STOP)
    s.press(SAMPLE)
    s.press(PATTERN)
    s.shifted((0, 5))
    s.dial(-1)
    s.press(PATTERN)
    s.press(GLOBAL)
    for i in range(14):
        s.press(DOWN)
        if i in (2, 5, 9):
            s.dial(1)
            s.dial(-1)
    s.shifted(STEP15)
    for _ in range(3):
        s.dial(1)
    s.press(PATTERN)
    s.phase("card: Save All (USER.ESX)")
    save_all(s)
    s.phase("card: Load All (USER.ESX)")
    s.press(GLOBAL)
    s.shifted(STEP16)
    s.press(STEP16)
    s.press(STEP16, after=1.0)
    s.press(STEP16, after=1.0)
    s.dial(1)
    s.press(STEP16, after=1.0)
    s.wait(5.0)
    s.press(PATTERN)
    s.phase("MIDI dump out (MIDIUtil, Dump, pattern bank B)")
    s.press(GLOBAL)
    s.shifted(STEP15)
    s.dial(4)
    s.press(STEP15)
    s.dial(1)
    s.press(STEP15)
    s.press(PLAY, after=1.5)
    sent = s.m.midi_out()
    s.midi += sent
    dump = b"".join(x for x in sent if x[:1] == b"\xf0")
    s.press(PATTERN)
    s.phase("MIDI dump in (the dump back, 3125 bytes per 0.1 s)")
    for i in range(0, len(dump), 3125):
        s.m.midi(dump[i:i + 3125])
        s.wait(0.1)
    s.wait(2.0)
    s.phase("sampling: SAMPLE, SHIFT + REC (mono, stereo), REC, PLAY, STOP")
    for stereo in (False, True):
        s.press(SAMPLE)
        s.shifted(REC)
        if stereo:
            s.dial(1)
        s.press(REC)
        s.press(PLAY)
        s.wait(2.0)
        s.press(STOP)
        s.wait(1.0)
        s.press(PATTERN)
    s.phase("WRITE, MIDI clock, start and stop in")
    s.press(WRITE)
    s.press(WRITE, after=1.0)
    for data in ("FA", "F8F8F8F8F8F8", "FC"):
        s.midi_in(data)
    s.wait(1.0)
    s.midi += s.m.midi_out()
    s.log.append(s.state(s.m.watch.phase))
    return {"dump_bytes": len(dump), "log": s.log}


def run(fw, nand_raw, poison=(), fill=False):
    """The run from `nand_raw` with a new card (fat12.py), its phases (script) and their watch."""
    m = Run(fw, poison, fill, internal=ssfdc.Image.load(nand_raw), card=fat12.Card.new().image)
    while not m.main and not m.asserts and m.time() < 3.0:
        m.run_until(min(m.time() + 0.01, 3.0))
    s = Script(m)
    log_from = len(m.screen_log)
    info = script(s) if m.main else {}
    s.midi += m.midi_out()
    m.watch.stop()
    return m, {**info, "fingerprint": fingerprint(m, log_from, s.midi), "card": [n for n, _ in fat12.Card(m.card.image).files()]}


def pointer_marks(fw, profile, watch, lo, hi):
    """The words of the OS that point into [lo, hi) (pointers), as counts per 64 KiB page of where they point: how many,
    how many a pc-relative load takes, how many ran as code and how many a data read took in this run. Their addresses
    are under "at"; their values are not given (firmware bytes)."""
    ran, read = watch.masks()
    out = {}
    end = firmware.os_ram(fw, profile)["bss"][0][0]       # the OS's code and data
    for w in pointers(fw.bss.payload[:end - profile.os_base], profile.os_base, lo, hi):
        at = w["at"] - watch.lo
        row = out.setdefault(f"0x{w['value'] & ~0xFFFF:08X}", {"words": 0, "loaded": 0, "ran": 0, "read": 0, "at": []})
        row["words"] += 1
        row["loaded"] += bool(w["loaded_by"])
        row["ran"] += any(ran[at:at + 4])
        row["read"] += any(read[at:at + 4])
        row["at"].append(f"0x{w['at']:08X}")
    return out


def report_of(m, fw, extra=None):
    """What a task gives back: the summary per phase, the exact counts of the named ranges, the image's state at the
    jump into the OS, the marks at the words of the OS that point behind the pool up to the global block."""
    named = ranges(fw, m.profile)
    return {
        "os_entry_ms": m.entered, "main_ms": m.boot_ms if m.main else None, "image_as_file": m.image_as_file,
        "phases": summary(m.watch, named[3][1]),
        "exact": {name: exact(m.watch, lo, hi) for name, lo, hi in named},
        "pointers": pointer_marks(fw, m.profile, m.watch, named[0][1], GLOBAL_BLOCK),
        "fingerprint": fingerprint(m) if extra is None else extra["fingerprint"],
        **({k: v for k, v in extra.items() if k != "fingerprint"} if extra else {}),
    }


def same_run(a, b):
    """Whether two results of one way did the same: the times of the jump into the OS and of the main loop, the
    fingerprint (display, NAND and card writes, MIDI out, asserts) and the run's log."""
    return all(a.get(k) == b.get(k) for k in ("os_entry_ms", "main_ms", "fingerprint", "log"))


def start_task(nand_kind, name, poison, with_card=False):
    """One start way in a worker (parallel.py); `with_card` puts the start ways' card in the slot for CARD_SECONDS."""
    shared = parallel.shared
    fw = firmware.Firmware.from_bytes(shared["bfs"], shared["bss"], shared["bds"])
    slot = shared["card"] if with_card else None
    m = start(fw, shared["nands"][nand_kind], name, [tuple(p) for p in poison], slot,
              CARD_SECONDS if with_card else bootmap.SECONDS, shared["fill"])
    extra = {"fingerprint": fingerprint(m), "card": [n for n, _ in fat12.Card(m.card.image).files()]} if with_card else None
    return report_of(m, fw, extra)


def run_task(poison):
    """The run in a worker (parallel.py)."""
    shared = parallel.shared
    fw = firmware.Firmware.from_bytes(shared["bfs"], shared["bss"], shared["bds"])
    m, extra = run(fw, shared["nands"]["all_init"], [tuple(p) for p in poison], shared["fill"])
    return report_of(m, fw, extra)


def span(text):
    a, b = text.split(":")
    return int(a, 0), int(b, 0)


def main():
    lifetime.exit_with_parent()      # ends with the test run that started this, also when that is killed
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--fw-dir", required=True, help="folder with the own .BFS, .BSS and .BDS files")
    p.add_argument("--only", choices=("starts", "run"), help="only the start ways or only the run")
    p.add_argument("--poison", nargs="*", type=span, metavar="START:END",
                   help="flip these ranges at the jump into the OS; without ranges the image behind the kernel pool")
    p.add_argument("--canary", action="store_true",
                   help="the SDRAM behind the image holds address XOR 0x5A5AA5A5 at power on, not zeros")
    p.add_argument("--report", type=Path, help="write the report as JSON (holds no firmware bytes)")
    p.add_argument("--against", type=Path, metavar="REPORT",
                   help="an earlier report (without --poison): say per way whether this run did the same")
    a = p.parse_args()
    try:
        fw = firmware.Firmware.find(a.fw_dir)
        profile = firmware.identify(fw)
        named = ranges(fw, profile)
        poison = [] if a.poison is None else a.poison or [(named[0][1], named[2][1])]
        made = nands(fw)
        tasks = []
        slot = None
        if a.only != "run":
            tasks += [("ramwatch", "start_task", (kind, name, poison)) for kind, raw in made.items()
                      for name in bootmap.scenario_names(raw)]
            tasks.append(("ramwatch", "start_task", ("new", "All Init confirmed", poison)))
            slot = card(fw, made["all_init"])
            tasks += [("ramwatch", "start_task", ("all_init", name, poison, True))
                      for name in bootmap.scenario_names(made["all_init"]) + ["SysVerUp confirmed"]]
        if a.only != "starts":
            tasks.append(("ramwatch", "run_task", (poison,)))
        out = parallel.run_tasks(tasks, {**dict(zip(("bfs", "bss", "bds"), fw.files())), "nands": made, "card": slot,
                                         "fill": a.canary})
    except Exception as error:
        print(f"Emulation failed: {error}", file=sys.stderr)
        return 1
    results = {}
    other = json.loads(a.against.read_text())["results"] if a.against else {}
    for (_, fn, args), r in zip(tasks, out):
        key = "run" if fn == "run_task" else f"card:{args[1]}" if args[3:] else f"{args[0]}:{args[1]}"
        results[key] = r
        exact_ = {k: [v["read"], v["ran"], v["dma"]] for k, v in r["exact"].items()}
        same = "" if key not in other else f" same={same_run(r, other[key])}"
        print(f"{key:36} entry={r['os_entry_ms']} main={r['main_ms']} as_file={r['image_as_file']} read/ran/dma={json.dumps(exact_)}{same}")
    report = {"schema": 1, "firmware_sha256": fw.bss.sha256, "core": sh3.core_id(),
              "ranges": [[n, f"0x{lo:08X}", f"0x{hi:08X}"] for n, lo, hi in named],
              "poison": [[f"0x{lo:08X}", f"0x{hi:08X}"] for lo, hi in poison], "canary": a.canary, "results": results}
    if a.report:
        a.report.write_text(json.dumps(report, indent=1))
    return 1 if any(r["fingerprint"]["asserts"] for r in results.values()) else 0


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    sys.exit(main())
