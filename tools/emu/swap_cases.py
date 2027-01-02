# SPDX-License-Identifier: GPL-2.0-only
"""Emulator checks for the sample swap (tools/patch/sample_swap.py, docs/messungen/2026-10-26-sample-swap-bau.md).

check.py runs `cases` on every patched copy that carries the swap's hooks. The cases boot the copy with an own
e2sSample.all (sampleset.py, a formula, no Korg data) and own patterns: the live pattern and the bank blocks get their
part samples while the loader starts. Most cases lower the swap's DSP budget (the word at `ss_cap`) in their own copy of
the firmware, so a set larger than the budget is a few hundred kilobytes and loads in seconds of device time; one case
runs with the real budget and a file larger than the DSP's user bank.

    tools/emu/.venv/bin/python tools/emu/swap_cases.py cases --patched NEW.VSB [--flash dump.bin]
"""

import argparse
import hashlib
import json
import re
import struct
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(getattr(sys, "_MEIPASS", "") or Path(__file__).resolve().parents[2])
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "patch"))
sys.path.insert(0, str(Path(__file__).parent))

import unicorn  # noqa: E402

import cardstore  # noqa: E402
import fat32  # noqa: E402
import firmware  # noqa: E402
import load_bar  # noqa: E402
import sample_seek_cases  # noqa: E402
import sample_swap as spec  # noqa: E402
from tools.patch.script_hooks import DRAWN_WAVE_AT  # noqa: E402
import sampleset  # noqa: E402
from machine import DSP_DATA, Machine, load_flash, STOCK_BOOT_LIMIT_S  # noqa: E402
from sdcard import MemoryMedium, SDCard  # noqa: E402
from splash_cases import SWITCH_SCREEN, TICK as SCREEN_TICK, Dev  # noqa: E402
import parallel  # noqa: E402
from data_utility import goto_du_function, native_state  # noqa: E402
# The case modules that import this one are imported inside the functions that use them: at the top they would be an import cycle.

IMAGE, HEADER = 0xC0000000, 0x100
NAMES, PLAYBACK, META = 0xC047B080, 0xC0362EE8, 0xC036AD88
CURSOR, DSP_MIN = 0xC00F9C80, 0x365EC0
WORK_BUFFER = 0xC0D3A940
PATPTR, BANK = 0xC033E6A4, 0xC08B2940
PLAYER_PTR, PSEL_PTR = 0xC034029C, 0xC03487E8
SET_NUMBER = 0xC0081F50
KEYS = {"rec": 0x00, "stop": 0x01, "play": 0x02, "menu": 0x09, "shift": 0x0A, "right": 0x0C, "exit": 0x0D}
CHAIN_TO, CHAIN_REPEAT = 0x3B00, 0x3B02         # in a pattern block: chain target plus one (u16), repeats (u8)
FRAMES = 40000                                   # 80000 bytes of 16-bit mono
# Title hashes of DATA UTILITY pages as the BLECH theme draws them (the same in both red builds; highram_watch.py --pages).
PAGES = {"export all pattern": "868ce04c3c50", "import all pattern": "dff1e7b7b71d", "import sample": "c08b8629e2ee",
         "export all sample": "2234a72878e5"}
_cards = {}


def has_hooks(payload):
    """True when the giver of the work buffer branches into the swap's code."""
    word = struct.unpack_from("<I", payload, 0xC00369F0 - IMAGE)[0]
    if word >> 24 != 0xEA:
        return False
    off = (word & 0xFFFFFF) | (0xFF000000 if word & 0x800000 else 0)
    return spec.CODE1 <= 0xC00369F0 + 8 + (off << 2) < spec.CODE1_END


def symbols(payload):
    return spec.build_code(firmware.identify(bytes(payload)).screens)[1]


def with_cap(payload, cap):
    data = bytearray(payload)
    if cap is not None:
        struct.pack_into("<I", data, symbols(payload)["ss_cap"] - IMAGE, cap)
    return bytes(data)


def card(payload, samples, extra=None):
    key = (json.dumps(samples, sort_keys=True), json.dumps(extra or {}, sort_keys=True))
    if key not in _cards:
        image = fat32.format_image(64 * 1024 * 1024)
        volume = fat32.Volume(image)
        volume.write(f"KORG/{cardstore.card_folder(bytes(payload))}/Sample/e2sSample.all",
                     sampleset.build({int(k): tuple(v) for k, v in samples.items()}))
        for path, data in (extra or {}).items():
            volume.write(path, bytes.fromhex(data))
        volume.close()
        _cards[key] = bytes(image)
    return SDCard(MemoryMedium(bytearray(_cards[key])))


def wav_pcm(slot, frames, kind="pcm16"):
    """The 16-bit audio the DSP should hold for a sample of sampleset.wav."""
    wave = sampleset.wav(slot, "x", frames, kind=kind)
    at = wave.index(b"data")
    size = struct.unpack_from("<I", wave, at + 4)[0]
    data = wave[at + 8:at + 8 + size]
    if kind == "pcm24":
        return b"".join(data[i + 1:i + 3] for i in range(0, len(data), 3))
    return data


def has_load_bar(payload):
    """True when the frame function's flush branches into the loading animation's code (tools/patch/load_bar.py)."""
    word = struct.unpack_from("<I", payload, load_bar.FLUSH - IMAGE)[0]
    off = (word & 0xFFFFFF) | (0xFF000000 if word & 0x800000 else 0)
    target = (load_bar.FLUSH + 8 + (off << 2)) & 0xFFFFFFFF
    return word >> 24 == 0xEA and (load_bar.CODE_AT <= target < load_bar.CODE_END or load_bar.BAR_CODE <= target < load_bar.BAR_CODE_END)


class Box:
    """A booted copy with our samples and patterns. `live` are the part samples of the pattern in RAM at start,
    `bank` {pattern: part samples} the bank blocks."""

    def __init__(self, payload, flash, samples, live, bank=None, cap=None, held=0, record_dsp=False, extra=None,
                 before_boot=None, dsp_backend=None, boot_limit_s=STOCK_BOOT_LIMIT_S):
        self.payload = with_cap(payload, cap)
        self.m = Machine(self.payload, flash, dsp_backend=dsp_backend)
        self.m.insert_card(card(payload, samples, extra))
        self.sym = symbols(payload)
        self.dsp = {}
        self.parses = 0
        self.metadata_parses = 0
        if record_dsp:
            original = self.m.write

            def write(address, value):
                x = self.m.dsp_xfer
                if address == DSP_DATA and x and x[0] == 0xAB and x[2] > 0 and DSP_MIN <= x[1] < 0x1C65EC0:
                    self.dsp[x[1]] = value & 0xFFFF
                return original(address, value)
            self.m.write = write
        bank = dict(bank or {})
        bank.setdefault(0, live)

        def patterns(uc, *_):
            live_at = self.u32(PATPTR) + 4
            self.set_parts(live_at, live)
            for n, parts in bank.items():
                self.set_parts(BANK + n * 0x4000, parts)
        self.m.uc.hook_add(unicorn.UC_HOOK_CODE, patterns, begin=0xC00364F0, end=0xC00364F0)
        def parsed(*_):
            self.parses += 1
            self.metadata_parses += int(self.state('PREP') == 1)
        self.m.uc.hook_add(unicorn.UC_HOOK_CODE, parsed,
                           begin=spec.FIRMWARE["PARSER"], end=spec.FIRMWARE["PARSER"])
        if before_boot is not None:
            before_boot(self)
        self.dev = Dev(self.payload, flash, held=held, machine=self.m)
        self.dev.run(1.0)
        if not self.until(lambda: self.m.screen() == 1, max(0, boot_limit_s - self.now())):
            raise RuntimeError("the native sample loader did not reach the main screen")
        ready = []
        tick = self.dev.a(SCREEN_TICK)
        hook = self.m.uc.hook_add(unicorn.UC_HOOK_CODE, lambda *_: ready.append(True), begin=tick, end=tick)
        self.m.uc.ctl_flush_tb()
        try:
            if not self.until(lambda: bool(ready), max(0, boot_limit_s - self.now())):
                raise RuntimeError("the main screen did not start drawing after the sample load")
        finally:
            self.m.uc.hook_del(hook)
            self.m.uc.ctl_flush_tb()
        if has_load_bar(self.payload):    # the loading animation takes no input while it plays (load_bar.lb_input): wait as a user does
            self.until(lambda: self.u32(load_bar.STATE) != 1, load_bar.HOLD_MS / 1000 + 1)

    def u32(self, addr):
        return struct.unpack("<I", bytes(self.m.uc.mem_read(addr, 4)))[0]

    def u16(self, addr):
        return struct.unpack("<H", bytes(self.m.uc.mem_read(addr, 2)))[0]

    def set_parts(self, block, parts):
        for p in range(16):
            self.m.uc.mem_write(block + 0x808 + 0x330 * p, struct.pack("<H", parts[p] if p < len(parts) else 0xFFFF))

    def chain(self, target, repeats):
        """Pattern 0, live and in the bank, chains to `target` after `repeats` rounds; CHAIN MODE on."""
        for block in (self.u32(PATPTR) + 4, BANK):
            self.m.uc.mem_write(block + CHAIN_TO, struct.pack("<HB", target + 1, repeats))
        for glob in (0xC06A2A94, 0xC08A2940):
            if bytes(self.m.uc.mem_read(glob, 4)) == b"GLST":
                self.m.uc.mem_write(glob + 31, bytes([1]))

    def state(self, name):
        return self.u32(spec.STATE + spec.OFF[name])

    def meta_index(self, slot):
        k = self.u16(NAMES + slot * 32 + 30) - 50
        a = self.u16(0xC035738C + k * 32 + 16)
        b = self.u16(0xC035F06C + a * 16 + 8)
        return self.u16(0xC0350644 + b * 8 + 2)

    def resident(self, slot):
        return self.m.uc.mem_read(META + self.meta_index(slot) * 0x45C + 11, 1)[0] == 1

    def residents(self, slots=range(500, 999)):
        return [s for s in slots if self.resident(s)]

    def extent(self, slot):
        i = self.meta_index(slot)
        return self.u32(META + i * 0x45C), self.u32(META + i * 0x45C + 4)

    def cached(self, slot):
        entry = spec.DIR + slot * 16
        return self.u32(entry) != 0 and self.u32(entry + 12) == self.state("GEN")

    def dsp_bytes(self, base, length):
        if self.m.dsp_backend is not None:
            return self.m.dsp_backend.backend.read(base, length)
        return b"".join(struct.pack("<H", self.dsp.get(base + i, 0)) for i in range(0, length, 2))

    def running(self):
        return self.u32(self.u32(PLAYER_PTR) + 0x318)

    def key(self, name, wait=0.3):
        self.dev.press(KEYS[name], wait)

    def run(self, seconds):
        self.dev.run(seconds)

    def choose(self, number):
        self.dev.call(SET_NUMBER, self.u32(PSEL_PTR), number, 1)

    def until(self, test, limit, step=0.05):
        end = self.m.time_ns / 1e9 + limit
        while self.m.time_ns / 1e9 < end and not self.m.asserts:
            if test():
                return True
            self.run(step)
        return test()

    def now(self):
        return self.m.time_ns / 1e9

    def watch_switches(self, slots):
        """Every time the running number changes at a sequence end or a chain step: (time, number, all `slots` in the DSP)."""
        seen = []

        def store(uc, *_):
            number = uc.reg_read(self.m.A.UC_ARM_REG_R5 if uc.reg_read(self.m.A.UC_ARM_REG_PC) == 0xC0079ACC else self.m.A.UC_ARM_REG_R0)
            seen.append((round(self.now(), 2), number, all(self.resident(s) for s in slots.get(number, ()))))
        for at in (0xC0079ACC, 0xC0079A74):
            self.m.uc.hook_add(unicorn.UC_HOOK_CODE, store, begin=at, end=at)
        self.m.uc.ctl_flush_tb()
        return seen

    def tap(self, name, wait=0.4, hold=0.1):
        self.m.press(KEYS[name], True)
        self.run(hold)
        self.m.press(KEYS[name], False)
        self.run(wait)

    def text(self):
        fb = self.dev.fb()
        px = lambda x, y: (fb[(y // 8) * 128 + x] >> (y % 8)) & 1
        return ["".join(" ▀▄█"[px(x, y) + 2 * px(x, y + 1)] for x in range(128)).rstrip() for y in range(0, 64, 2)]

    def title(self):
        return hashlib.sha1("\n".join(self.text()[8:12]).encode()).hexdigest()[:12]

    def data_utility(self, name):
        """Open a native DATA UTILITY function and verify the title it draws."""
        title = goto_du_function(self.dev, native_state(self.dev, name))
        if title != name.upper():
            raise AssertionError(f"expected {name.upper()}, got {title!r}")
        return True

    def to_main(self):
        for _ in range(8):
            if self.m.screen() == 1:
                break
            self.tap("exit", 0.5)

    def no_overlap(self):
        """Active user samples in the DSP: none overlaps another, all lie in the user bank."""
        rows = []
        for i in range(spec.SAMPLE_COUNT):
            at = META + i * 0x45C
            if self.m.uc.mem_read(at + 11, 1)[0] == 1:
                base, length = self.u32(at), self.u32(at + 4)
                if base >= DSP_MIN:
                    rows.append((base, base + length))
        rows.sort()
        return all(a[1] <= b[0] for a, b in zip(rows, rows[1:])), rows


def entry(name, ok, detail):
    return {"id": f"swap:{name}", "ok": bool(ok), "detail": detail}


FILLER = {s: (f"f{s}", 300_000) for s in range(520, 524)}     # samples no pattern uses: the file is larger than a 2 MiB budget


PROBE_PAGE = 0x90000000   # not mapped by the machine: test-only code lives here, outside the firmware image


def install_probe(box, source):
    """Assemble test-only code into a page of its own and write it there, so a growing runtime never squeezes it.
    `call name` calls the runtime symbol `name`; bl cannot reach the firmware from this page, so it goes through ip."""
    uc = box.m.uc
    if not any(start <= PROBE_PAGE <= end for start, end, _ in uc.mem_regions()):
        uc.mem_map(PROBE_PAGE, 0x1000, unicorn.UC_PROT_ALL)
    text = re.sub(r'^(\s*)call (\w+)$', lambda m: f"{m[1]}ldr ip, ={box.sym[m[2]]:#x}\n{m[1]}blx ip", source, flags=re.M)
    assembled = spec.arm.assemble(text, origin=PROBE_PAGE)
    if len(assembled.bytes) > 0x1000:
        raise ValueError('probe exceeds its page')
    uc.mem_write(PROBE_PAGE, assembled.bytes)
    return assembled


def small(slots, frames=FRAMES):
    return {s: (f"s{s}", frames) for s in slots}


# ------------------------------------------------------------------ start
def case_start(payload, flash):
    out = []
    plain = Box(payload, flash, small(range(500, 504)), [500])
    out.append(entry("on_and_only_the_pattern_for_a_file_the_dsp_holds",
                     plain.state("MODE") == 1 and plain.residents() == [500] and not plain.m.asserts,
                     f"Modus {plain.state('MODE')}, im DSP {plain.residents()}: nur das Sample des Startpatterns"))
    cap = 0x40000
    box = Box(payload, flash, small(range(500, 510)), [500, 501], cap=cap)
    out.append(entry("start_reads_the_header_and_the_first_pattern",
                     box.state("MODE") == 1 and box.residents() == [500, 501]
                     and box.parses - box.metadata_parses == 2 and box.metadata_parses == 8 and not box.m.asserts,
                     f"Modus {box.state('MODE')}, im DSP {box.residents()}, zwei PCM- und acht Metadatenlesungen"))
    held = Box(payload, flash, small(range(500, 510)), [500, 501], cap=cap, held=0x2000)
    held.until(lambda: len(held.residents()) == 10, 15.0, 0.5)
    out.append(entry("exit_at_power_on_keeps_the_firmware_load",
                     held.state("MODE") == 0 and held.residents() == list(range(500, 510)) and not held.m.asserts,
                     f"EXIT gehalten: Modus {held.state('MODE')}, im DSP {held.residents()}"))
    return out


def case_small_library(payload, flash):
    """The real budget and five small samples, a file the DSP could hold whole: the start loads only the live pattern, the OSC
    knob still reaches every indexed sample and loads the chosen one, a pattern switch loads what the new pattern needs."""
    samples = small(range(500, 505))
    box = Box(payload, flash, samples, [500], bank={1: [503, 504]}, record_dsp=True)
    started = box.state("MODE") == 1 and box.residents() == [500]
    part = box.dev.call(spec.FIRMWARE['PART'], 0)
    record = box.u32(part + 8)
    premature = []

    def actual(uc, access, at, size, value, _):
        if value & 0xFFFF == 501 and not box.resident(501):
            premature.append(501)
    hook = box.m.uc.hook_add(unicorn.UC_HOOK_MEM_WRITE, actual, begin=part + 0x34, end=part + 0x35)
    try:
        box.m.send([1, 1, 0, 1, 0])
        chosen = box.until(lambda: box.u16(record + 8) == 501 and box.u16(part + 0x34) == 501, 3.0)
    finally:
        box.m.uc.hook_del(hook)
    osc_pcm = chosen and box.dsp_bytes(*box.extent(501)) == wav_pcm(501, FRAMES)
    after_osc = box.residents()
    box.key("play", 0.2)
    box.choose(1)
    switched = box.until(lambda: box.running() == 1, 12.0)
    pcm = switched and all(box.dsp_bytes(*box.extent(s)) == wav_pcm(s, FRAMES) for s in (503, 504))
    after = box.residents()
    return [entry("a_small_library_starts_with_the_pattern_only",
                  started and not box.m.asserts, f"Modus {box.state('MODE')}, im DSP nach dem Start {[500] if started else 'falsch'}"),
            entry("a_small_library_loads_the_osc_choice",
                  chosen and osc_pcm and not premature and after_osc == [500, 501] and not box.m.asserts,
                  dict(chosen=chosen, pcm_equal=osc_pcm, premature=premature, resident=after_osc)),
            entry("a_small_library_loads_on_a_pattern_switch",
                  switched and pcm and after == [500, 501, 503, 504] and not box.m.asserts,
                  dict(switched=switched, pcm_equal=pcm, resident=after))]


def case_long_set(payload, flash):
    """The real budget and a file over 50 MB: sixteen unused samples of 3 MiB and four small ones."""
    samples = {**small(range(500, 504)), **{s: (f"big{s}", 1_572_864) for s in range(510, 526)}}
    box = Box(payload, flash, samples, [500], bank={1: [501, 502]})
    ready = box.until(lambda: box.u32(spec.BOOT_LEASE) == 0
                      and box.u32(box.u32(box.m.profile.screens) + 0x24) == 0, 30.0, 0.2)
    size = len(sampleset.build({int(k): tuple(v) for k, v in samples.items()}))
    started = ready and box.state("MODE") == 1 and box.residents() == [500]
    box.key("play", 0.2)
    playing = box.u32(box.u32(0xC03405BC) + 0x308) == 1
    box.choose(1)
    switched = box.until(lambda: box.running() == 1, 12.0)
    after = box.residents()
    return [entry("a_set_larger_than_the_dsp_starts_and_switches",
                  size >= 50_000_000 and started and playing and switched
                  and after[:3] == [500, 501, 502] and not any(s >= 510 for s in after)
                  and not box.m.asserts,
                  f"Datei {size} Byte, Start mit {[500] if started else 'falsch'}, gewechselt {switched}, im DSP {after}")]


# ------------------------------------------------------------------ switching
def case_gate(payload, flash):
    big = 300_000                                # 600000 bytes each: the card needs seconds for the pair
    samples = {**small([500]), 501: ("g501", big), 502: ("g502", big), **FILLER}
    box = Box(payload, flash, samples, [500], bank={1: [501, 502]}, cap=0x200000)
    seen = box.watch_switches({1: (501, 502)})
    box.key("play", 0.2)
    t0 = box.now()
    box.choose(1)
    ends = []
    box.m.uc.hook_add(unicorn.UC_HOOK_CODE, lambda uc, *_: ends.append((round(box.now(), 2), uc.reg_read(box.m.A.UC_ARM_REG_R1))),
                      begin=spec.FIRMWARE["SWITCH"], end=spec.FIRMWARE["SWITCH"])
    box.m.uc.ctl_flush_tb()
    switched = box.until(lambda: box.running() == 1, 30.0)
    first = next((s for s in seen if s[1] == 1), None)
    refused = [t for t, number in ends if number == 0 and first and t < first[0]]
    return [entry("a_switch_waits_until_the_samples_are_in",
                  switched and first is not None and first[2] and len(refused) >= 1 and not box.m.asserts,
                  f"gewählt bei {round(t0, 2)} s, Wechsel {first}, Sequenzenden ohne Wechsel {refused[:6]}")]


def case_chain(payload, flash):
    big = 300_000
    samples = {**small([500]), 503: ("c503", big), 504: ("c504", big), **FILLER}
    box = Box(payload, flash, samples, [500], bank={3: [503, 504]}, cap=0x200000)
    seen = box.watch_switches({3: (503, 504)})
    box.chain(3, 1)
    box.key("play", 0.2)
    switched = box.until(lambda: box.running() == 3, 30.0)
    first = next((s for s in seen if s[1] == 3 and s[2]), None)
    refused = [s for s in seen if s[1] == 3 and not s[2]]
    return [entry("the_chain_waits_until_the_samples_are_in",
                  switched and first is not None and len(refused) >= 1 and not box.m.asserts,
                  f"Kette nach 3: Versuche {seen[:6]}, gewechselt {switched}")]


def case_switch_beats_loading(payload, flash):
    """Playback first: patterns 0 and 1 chain into each other with their samples in the DSP while the swap reads the
    neighbours' large samples ahead. A pattern switch posts its load to the command task, which also runs the swap's step;
    the load must not wait behind the read-ahead (before the fix: 117 and 178 ms, the switch hung)."""
    big = 500_000                                  # 1 MB each: the read-ahead of the neighbours lasts the whole window
    bank = {0: [500, 501], 1: [502, 503], 2: list(range(510, 516)), 249: list(range(516, 522))}
    samples = {**small(range(500, 504)), **{s: (f"n{s}", big) for s in range(510, 522)}}
    box = Box(payload, flash, samples, [500, 501], bank=bank)
    box.m.mmc_irq_ns = 10000                       # card near the device's rate, as in docs/messungen sample swap
    live = box.u32(PATPTR) + 4
    for block, target in ((live, 1), (BANK, 1), (BANK + 0x4000, 0)):
        box.m.uc.mem_write(block + 37, bytes([0]))  # one bar
        box.m.uc.mem_write(block + CHAIN_TO, struct.pack("<HB", target + 1, 1))
    for glob in (0xC06A2A94, 0xC08A2940):
        if bytes(box.m.uc.mem_read(glob, 4)) == b"GLST":
            box.m.uc.mem_write(glob + 31, bytes([1]))
    posts, loads, chunks = [], [], []
    on = []

    def post(uc, *_):
        if on and uc.reg_read(box.m.A.UC_ARM_REG_R0) == 0:
            posts.append(box.m.time_ns)

    def dispatch(uc, *_):
        if on and bytes(uc.mem_read(uc.reg_read(box.m.A.UC_ARM_REG_R1) + 4, 1))[0] == 0:
            loads.append(box.m.time_ns)
    box.m.uc.hook_add(unicorn.UC_HOOK_CODE, post, begin=0xC002D5D8, end=0xC002D5D8)
    box.m.uc.hook_add(unicorn.UC_HOOK_CODE, dispatch, begin=0xC002D684, end=0xC002D684)
    box.m.uc.hook_add(unicorn.UC_HOOK_CODE, lambda *_: on and chunks.append(1), begin=box.sym["chunk"], end=box.sym["chunk"])
    box.m.uc.ctl_flush_tb()
    seen = box.watch_switches({0: (500, 501), 1: (502, 503)})
    on.append(True)
    box.key("play", 0.2)
    warm = box.until(lambda: len(seen) >= 4 and all(box.resident(s) for s in range(500, 504)), 15.0)
    on.clear()
    waits = [round((next(x for x in loads if x >= t) - t) / 1e6, 2) for t in posts if any(x >= t for x in loads)]
    return [entry("a_switch_load_does_not_wait_behind_the_read_ahead",
                  warm and len(waits) >= 3 and len(waits) == len(posts) and max(waits) < 25 and chunks
                  and not box.m.asserts,
                  dict(switched=warm, switches=seen[-6:], load_wait_ms=waits, read_ahead_chunks=len(chunks)))]


def case_eviction(payload, flash):
    cap = 0x80000
    bank = {0: [500, 501], 1: [502, 503], 2: [504, 505], 3: [506, 507]}
    box = Box(payload, flash, small(range(500, 510)), [500, 501], bank=bank, cap=cap, record_dsp=True)
    mark_at = spec.NO_SAVE + 4 * (500 >> 5)
    box.m.uc.mem_write(mark_at, struct.pack("<I", 1 << (500 & 31)))
    box.key("play", 0.2)
    rows = []
    ok = True
    evicted = False
    evicted_name = False
    for n in (1, 2, 3, 0, 1, 2, 3, 0):
        box.choose(n)
        hit = box.until(lambda: box.running() == n, 20.0)
        box.run(0.5)
        live = all(box.resident(s) for s in bank[n])
        pcm = live and all(box.dsp_bytes(*box.extent(s)) == wav_pcm(s, FRAMES) for s in bank[n])
        if n == 3:
            evicted |= not box.resident(500) and not box.resident(501)
            pointer = box.dev.call(0xC0099788, 500)
            evicted_name |= (not box.resident(500) and pointer == NAMES + 500 * 32 + 12
                             and bytes(box.m.uc.mem_read(pointer, 16)).split(b'\0', 1)[0] == b's500')
        clean, extents = box.no_overlap()
        top = max((e for b, e in extents if b != DRAWN_WAVE_AT), default=DSP_MIN)   # DRAWN WAVE's fixed place is no swap sample
        rows.append(dict(pattern=n, switched=hit, live=live, pcm_equal=pcm, resident=box.residents(), top=hex(top)))
        ok = ok and hit and live and pcm and clean and top <= DSP_MIN + spec.DSP_GUARD + cap
    mark_cleared = box.u32(mark_at) == 0
    return [entry("the_dsp_holds_only_the_active_set", ok and evicted and not box.m.asserts, rows),
            entry("eviction_clears_the_no_save_mark", evicted and mark_cleared and not box.m.asserts,
                  dict(evicted=evicted, mark_cleared=mark_cleared)),
            entry('an_evicted_sample_keeps_its_displayed_name', evicted_name and not box.m.asserts, rows)]


def case_factory_eviction(payload, flash):
    """A factory-numbered sample in the file swaps like a user sample: loaded when a pattern needs it, evicted, reloaded. The
    budget holds two patterns' samples and not a third's, so 330 and 331 have to make way for patterns 2 and 3."""
    shift = 50 if firmware.build_of(payload) == "hacktribe" else 40      # the firmware's own import number for 330 and 331
    samples = {**small(range(500, 506)), **{s: (f"s{s}", FRAMES, 48000, "pcm16", s, s + shift) for s in (330, 331)}}
    bank = {0: [500, 501], 1: [330, 331], 2: [502, 503], 3: [504, 505]}
    box = Box(payload, flash, samples, [500, 501], bank=bank, cap=0x5A000, record_dsp=True)
    box.key("play", 0.2)
    rows, ok, loads, evicted = [], True, 0, False
    for n in (1, 2, 3, 0, 1, 2, 3, 0):
        box.choose(n)
        hit = box.until(lambda: box.running() == n, 20.0)
        box.run(0.5)
        live = all(box.resident(s) for s in bank[n])
        pcm = live and all(box.dsp_bytes(*box.extent(s)) == wav_pcm(s, FRAMES) for s in bank[n])
        loads += n == 1 and live and pcm
        evicted |= n != 1 and not box.resident(330) and not box.resident(331)
        clean, _ = box.no_overlap()
        rows.append(dict(pattern=n, switched=hit, live=live, pcm_equal=pcm, resident=box.residents(range(18, 999))))
        ok = ok and hit and live and pcm and clean
    return [entry("a_factory_sample_in_the_file_is_loaded_evicted_and_reloaded",
                  ok and loads == 2 and evicted and not box.m.asserts, rows)]


def case_part_change(payload, flash):
    box = Box(payload, flash, small(range(500, 506)), [500], cap=0x40000)
    part = box.dev.call(spec.FIRMWARE["PART"], 0)
    before = box.resident(505)
    box.set_parts(box.u32(PATPTR) + 4, [505])
    box.m.uc.mem_write(box.u32(part + 8) + 8, struct.pack("<H", 505))
    box.dev.call(0xC0099FFC, part)
    held = box.u16(part + 0x34) == 500 and box.m.uc.mem_read(part + 0x39, 1)[0] != 0xFF
    loaded = box.until(lambda: box.resident(505), 5.0)
    published = box.u16(part + 0x34) == 505 and box.m.uc.mem_read(part + 0x39, 1)[0] != 0xFF
    return [entry("a_part_waits_for_pcm_before_publishing_its_new_sample",
                  not before and held and loaded and published and not box.m.asserts,
                  f"vorher geladen {before}, alter Part gehalten {held}, danach geladen {loaded}, Part veröffentlicht {published}")]


MG_LATER = 0xC0190100 + 0xC28   # script_migrate.s: MG_WORK + MG_LATER, the red's folder step after the start
MG_LATER_ON = 0x444C4F46         # MG_LATER_ON: the next frame on the main screen asks for the folders
SLOW_CARD_NS = 400_000           # a 64-byte chunk every 0.4 ms: one swap read waits on the card for several UI frames


def case_folder_race(payload, flash):
    """KORG/blechtribe's folders after the start (script_migrate.s) never use the card alongside a swap step: FatFs and Korg's card
    driver have no lock, and a f_stat or f_mkdir from the UI task while a swap read waited on the card took the driver's request
    away (assertion SDCardDriver.cpp line 465, seen when the pattern load at power-on was taken out). Forced: a slow card, a part
    on a sample the DSP does not hold, and the folder step asked for again the moment the swap's step starts, so the next frame on
    the main screen comes while the step's read waits. The folders' card calls then wait for the round's end (script_card_gate.s)."""
    box = Box(payload, flash, small(range(500, 506)), [500], cap=0x40000)
    started = box.u32(MG_LATER) == 0
    box.m.mmc_irq_ns = SLOW_CARD_NS
    part = box.dev.call(spec.FIRMWARE["PART"], 0)
    box.set_parts(box.u32(PATPTR) + 4, [505])
    box.m.uc.mem_write(box.u32(part + 8) + 8, struct.pack("<H", 505))
    box.dev.call(0xC0099FFC, part)
    caught = box.until(lambda: box.state("INSTEP") == 1, 5.0, 0.001)
    if caught:
        box.m.uc.mem_write(MG_LATER, struct.pack("<I", MG_LATER_ON))
    loaded = box.until(lambda: box.resident(505) and box.u32(MG_LATER) == 0, 20.0)
    return [entry("folder_step_not_alongside_a_swap_read", started and caught and loaded and not box.m.asserts,
                  f"Ordner nach dem Start {started}, Swap-Schritt erwischt {caught}, 505 geladen und Ordner erneut angesehen "
                  f"{loaded}, Assertions {box.m.asserts}")]


DATA_FILE_NAME, DATA_FILE_BYTES = b"cardrace", bytes(range(64))


def case_ui_card_race(payload, flash):
    """The runtime's card users in the UI task (here korg.file.write's flush, script_data.s; the store, korg.file reads, the
    media viewer, the BLECH menu and the FX collection go the same way, script_card_gate.s) never use the card alongside a swap
    round: FatFs and Korg's card driver have no lock, and a FatFs call from the UI task while a swap read waited on the card took
    the driver's request away (assertion SDCardDriver.cpp line 465). Forced: a slow card, a part on a sample the DSP does not
    hold, a runtime armed without plugins and a data file asked onto the card the moment the swap's step starts, so the next
    frame on the main screen writes it while the step's read waits. The write then waits for the round."""
    import plugin_api28_cases
    from tools.patch import script_hooks
    box = Box(payload, flash, small(range(500, 506)), [500], cap=0x40000)
    symbols = plugin_api28_cases.runtime_symbols(firmware.identify(payload).build)
    runtime, block = script_hooks.RUNTIME, script_hooks.POOL + 0x10000
    box.dev.call(symbols["script_runtime_init"], runtime, script_hooks.POOL, 0x10000)
    box.m.uc.mem_write(runtime + symbols["SCRIPT_CONTROL_ARMED"], struct.pack("<I", 1))
    box.m.uc.mem_write(block, DATA_FILE_NAME.ljust(16, b"\0") + struct.pack("<I", 0) + DATA_FILE_BYTES)
    box.m.uc.mem_write(script_hooks.DATA_FILE, struct.pack("<4I", block, len(DATA_FILE_BYTES), 0, 0))
    box.m.mmc_irq_ns = SLOW_CARD_NS
    part = box.dev.call(spec.FIRMWARE["PART"], 0)
    box.set_parts(box.u32(PATPTR) + 4, [505])
    box.m.uc.mem_write(box.u32(part + 8) + 8, struct.pack("<H", 505))
    box.dev.call(0xC0099FFC, part)
    caught = box.until(lambda: box.state("INSTEP") == 1, 5.0, 0.001)
    if caught:
        frames = box.u32(runtime + symbols["SCRIPT_CONTROL_FRAMES"])
        box.m.uc.mem_write(script_hooks.DATA_FILE + 8, struct.pack("<2I", 1, (frames + 0x80000000) & 0xFFFFFFFF))
    done = box.until(lambda: box.resident(505) and box.u32(script_hooks.DATA_FILE + 8) == 0, 20.0)
    volume = fat32.Volume(bytes(box.m.mmc.card.medium.data))
    try:
        stored = volume.read("KORG/blechtribe/Plugin/Data/" + DATA_FILE_NAME.decode() + "/00.bin")
    except Exception as missing:
        stored = repr(missing)
    finally:
        volume.close()
    return [entry("ui_card_call_not_alongside_a_swap_read", caught and done and stored == DATA_FILE_BYTES and not box.m.asserts,
                  f"Swap-Schritt erwischt {caught}, 505 geladen und Datei geschrieben {done}, Datei auf der Karte "
                  f"{stored == DATA_FILE_BYTES}, Assertions {box.m.asserts}")]


def case_osc_choice(payload, flash):
    samples = small([500, 501, 503, 504, 505])
    box = Box(payload, flash, samples, [500], cap=0x40000, record_dsp=True)
    part = box.dev.call(spec.FIRMWARE['PART'], 0)
    record = box.u32(part + 8)
    selections, premature = [], []

    def desired(uc, access, at, size, value, _):
        target = value & 0xFFFF
        selections.append(dict(target=target, actual=box.u16(part + 0x34), loaded=box.resident(target)))

    def actual(uc, access, at, size, value, _):
        target = value & 0xFFFF
        if target in (501, 503) and not box.resident(target):
            premature.append(target)

    hooks = [box.m.uc.hook_add(unicorn.UC_HOOK_MEM_WRITE, desired, begin=record + 8, end=record + 9),
             box.m.uc.hook_add(unicorn.UC_HOOK_MEM_WRITE, actual, begin=part + 0x34, end=part + 0x35)]
    rows = []
    try:
        for target, delta in ((501, 1), (503, 1), (501, -1)):
            previous = box.u16(part + 0x34)
            start = len(selections)
            box.m.send([1, 1, 0, delta & 255, 0])
            settled = box.until(lambda: box.u16(record + 8) == target and box.u16(part + 0x34) == target,
                                3.0)
            trace = selections[start:]
            accepted = any(item['target'] == target and item['actual'] == previous for item in trace)
            pcm = settled and box.dsp_bytes(*box.extent(target)) == wav_pcm(target, FRAMES)
            name = bytes(box.m.uc.mem_read(NAMES + target * 32 + 12, 16)).split(b'\0', 1)[0]
            rows.append(dict(target=target, delta=delta, selected=accepted, settled=settled,
                             pcm_equal=pcm, name_equal=name == samples[target][0].encode()))
    finally:
        for hook in hooks:
            box.m.uc.hook_del(hook)
    volume = fat32.Volume(bytes(box.m.mmc.card.medium.data))
    try:
        unchanged = volume.read(f'KORG/{cardstore.card_folder(payload)}/Sample/e2sSample.all') == sampleset.build(samples)
    finally:
        volume.close()
    return [entry('osc_selects_indexed_unloaded_samples_and_skips_empty_slots',
                  all(row['selected'] and row['settled'] and row['pcm_equal'] and row['name_equal'] for row in rows)
                  and unchanged and not box.m.asserts, dict(steps=rows, library_unchanged=unchanged)),
            entry('osc_keeps_the_previous_part_until_pcm_is_ready',
                  not premature and any(row['settled'] for row in rows) and not box.m.asserts,
                  dict(premature=premature, selections=selections))]


def case_osc_after_card_error(payload, flash):
    """One disk error on the swap's file handle. FatFs keeps it in the handle (FIL + 7), so every later seek on it fails;
    measured so on the red: MODE 2, then the OSC knob skipped every sample not loaded yet. The swap opens the file again."""
    samples = small([500, 501, 503, 504, 505])
    box = Box(payload, flash, samples, [500], cap=0x40000, record_dsp=True)
    part = box.dev.call(spec.FIRMWARE['PART'], 0)
    record = box.u32(part + 8)
    armed = [1]

    def seek(uc, *_):
        if armed[0] and uc.reg_read(unicorn.arm_const.UC_ARM_REG_R0) == spec.FIL:
            armed[0] = 0
            uc.mem_write(spec.FIL + 7, bytes([1]))         # FR_DISK_ERR, as FatFs latches it after a failed sector read
    hook = box.m.uc.hook_add(unicorn.UC_HOOK_CODE, seek, begin=spec.FIRMWARE['F_LSEEK'], end=spec.FIRMWARE['F_LSEEK'])
    box.m.uc.ctl_flush_tb()
    rows = []
    try:
        for target, delta in ((501, 1), (503, 1), (501, -1)):
            box.m.send([1, 1, 0, delta & 255, 0])
            settled = box.until(lambda: box.u16(record + 8) == target and box.u16(part + 0x34) == target, 5.0)
            pcm = settled and box.dsp_bytes(*box.extent(target)) == wav_pcm(target, FRAMES)
            rows.append(dict(target=target, delta=delta, desired=box.u16(record + 8), actual=box.u16(part + 0x34),
                             settled=settled, pcm_equal=pcm, mode=box.state('MODE')))
    finally:
        box.m.uc.hook_del(hook)
    failed = [s for s in samples if box.u32(spec.STATE + spec.FAILED + 4 * (s >> 5)) >> (s & 31) & 1]
    return [entry('osc_reaches_unloaded_samples_after_a_disk_error_on_the_swap_file',
                  not armed[0] and all(row['settled'] and row['pcm_equal'] for row in rows) and box.state('MODE') == 1
                  and not failed and not box.m.asserts,
                  dict(steps=rows, injected=not armed[0], mode=box.state('MODE'), failed=failed))]


def case_voice_residency(payload, flash):
    from sample_residency_probe import probe
    result = probe(payload, check_eviction=True)
    return [entry("old_native_voices_pin_their_import_until_cpu_cleanup", result["ok"], result)]


def case_alias_eviction(payload, flash):
    box = Box(payload, flash, {500: ("first", 1000), 501: ("second", 1000)}, [500, 501],
              cap=4096, record_dsp=True)
    number = bytes(box.m.uc.mem_read(NAMES + 500 * 32 + 30, 2))
    box.m.uc.mem_write(NAMES + 602 * 32 + 30, number)
    box.set_parts(box.u32(PATPTR) + 4, [602])
    box.set_parts(BANK, [602])
    for index in (0, 1):
        part = box.dev.call(spec.FIRMWARE["PART"], index)
        box.m.uc.mem_write(box.u32(part + 8) + 8, struct.pack("<H", 602))
        box.dev.call(spec.FIRMWARE["PART_UPDATE"], part)
    box.m.uc.mem_write(spec.STATE + spec.PROT, struct.pack("<32H", 602, *([0xFFFF] * 31)))
    before = box.dsp_bytes(*box.extent(500))
    wrapper = 0xC1000000
    box.m.uc.mem_write(wrapper, spec.arm.assemble(f"""
        push {{r11, lr}}
        ldr r11, ={spec.STATE}
        bl {box.sym['place']}
        pop {{r11, pc}}
        .pool
    """, origin=wrapper).bytes)
    chosen = box.dev.call(wrapper, 1000)
    kept = box.resident(500) and box.resident(602) and box.dsp_bytes(*box.extent(500)) == before
    other_removed = not box.resident(501)
    refused = box.dev.call(wrapper, 3000)
    protected = box.resident(500) and box.resident(602) and box.dsp_bytes(*box.extent(500)) == before
    for slot in (500, 602):
        box.m.uc.mem_write(spec.NO_SAVE + 4 * (slot >> 5), struct.pack("<I", 1 << (slot & 31)))
    removed = box.dev.call(spec.FIRMWARE["DELETE"], box.meta_index(500))
    aliases_empty = not box.resident(500) and not box.resident(602)
    marks_clear = all(box.u32(spec.NO_SAVE + 4 * (slot >> 5)) == 0 for slot in (500, 602))
    return [entry("a_live_alias_protects_its_physical_dsp_sample",
                  chosen != 0 and kept and other_removed and not box.m.asserts,
                  dict(address=hex(chosen), alias_kept=kept, unused_slot_removed=other_removed)),
            entry("a_protected_physical_sample_is_not_evicted_to_make_room",
                  refused == 0 and protected and not box.m.asserts,
                  dict(address=hex(refused), alias_kept=protected)),
            entry("native_unload_clears_all_alias_no_save_marks",
                  removed == 1 and aliases_empty and marks_clear and not box.m.asserts,
                  dict(removed=removed, aliases_empty=aliases_empty, marks_clear=marks_clear))]


def memory_line(box):
    """(free bytes the Memory line got, its text): the sampling window's Memory line, two pages right, in resampling."""
    got = {}

    def value(uc, *_):
        got['bytes'] = uc.reg_read(unicorn.arm_const.UC_ARM_REG_R1)

    def text(uc, *_):
        sp = uc.reg_read(unicorn.arm_const.UC_ARM_REG_SP)
        got['text'] = bytes(uc.mem_read(struct.unpack('<I', uc.mem_read(sp, 4))[0], 24)).split(b'\0')[0].decode('latin-1')
    hooks = [box.m.uc.hook_add(unicorn.UC_HOOK_CODE, value, begin=0xC008C6AC, end=0xC008C6AC),
             box.m.uc.hook_add(unicorn.UC_HOOK_CODE, text, begin=0xC008C6D0, end=0xC008C6D0)]
    box.dev.call(0xC0083DB0, 42, 0)
    box.run(0.3)
    window = box.u32(box.u32(box.m.profile.screens) + 0x24)
    box.dev.call(0xC006B440, window, 1)
    box.run(0.3)
    box.key('right')
    box.key('right')
    box.tap('exit', 0.5)
    for h in hooks:
        box.m.uc.hook_del(h)
    return got.get('bytes'), got.get('text')


def mb_text(free):
    tenths = free * 10 >> 20
    return f"{tenths // 10}.{tenths % 10} [MB]"


def case_memory_line(payload, flash):
    """The Memory line shows free sample memory in MB; with the swap on the gaps its evictions leave count too."""
    out = []
    box = Box(payload, flash, small(range(500, 504)), [500, 501], held=spec.KILL)
    native = box.dev.call(0xC004E218)
    got, text = memory_line(box)
    out.append(entry('the_memory_line_shows_korgs_free_memory_in_mb_while_the_swap_is_off',
                     box.state('MODE') == 0 and got == native and text == mb_text(native) and not box.m.asserts,
                     dict(mode=box.state('MODE'), native=native, got=got, text=text)))
    cap = 0x80000
    bank = {0: [500, 501], 1: [502, 503], 2: [504, 505], 3: [506, 507]}
    samples = small(range(500, 508))
    samples[506] = ("s506", 20000)
    samples[507] = ("s507", 20000)
    box = Box(payload, flash, samples, [500, 501], bank=bank, cap=cap)
    box.key("play", 0.2)
    lo = DSP_MIN + spec.DSP_GUARD
    for n in (1, 2, 3):
        box.choose(n)
        box.until(lambda: box.running() == n, 20.0)
        box.run(0.5)
    box.key("stop", 0.3)
    clean, extents = box.no_overlap()
    used = sum(min(e, lo + cap) - max(b, lo) for b, e in extents if e > lo and b < lo + cap)
    cursor = box.u32(CURSOR)
    gaps = (cursor - lo) - used
    expected = cap - used
    got, text = memory_line(box)
    row = dict(mode=box.state('MODE'), resident=box.residents(), cursor=hex(cursor), gaps_below_cursor=gaps,
               korg_view=lo + cap - cursor, expected=expected, got=got, text=text)
    out.append(entry('the_memory_line_counts_the_gaps_the_swap_left_below_the_cursor',
                     box.state('MODE') == 1 and clean and gaps > 0 and got == expected
                     and got == (lo + cap - cursor) + gaps and text == mb_text(expected) and not box.m.asserts, row))
    return out


# ------------------------------------------------------------------ cache
def case_cache(payload, flash):
    out = []
    box = Box(payload, flash, small(range(500, 506)), [500], bank={1: [502], 2: [503]}, cap=0x40000, record_dsp=True)
    box.key("play", 0.2)
    filled = box.until(lambda: box.cached(502), 8.0)
    box.choose(1)
    switched = box.until(lambda: box.running() == 1, 10.0)
    base, length = box.extent(502)
    pcm_ok = box.dsp_bytes(base, length) == wav_pcm(502, FRAMES)
    out.append(entry("neighbours_are_read_ahead_and_copied_from_ram",
                     filled and switched and box.state("STAT_SRC") == 1 and pcm_ok and not box.m.asserts,
                     f"im Cache {filled}, gewechselt {switched}, Quelle des letzten Ladens {box.state('STAT_SRC')} (1 = RAM), PCM gleich {pcm_ok}"))
    return out


def case_live_use(payload, flash):
    """Live use: menus keep the swap loading, sample screens pause it, a missing sample leaves its part empty, the
    lower line counts the loaded samples of the chosen pattern."""
    out = []
    big = 300_000
    samples = {**small(range(500, 503)), 503: ("l503", big), 504: ("l504", big), **FILLER}
    bank = {1: [502], 2: [503, 504], 3: [501, 509]}
    box = Box(payload, flash, samples, [500], bank=bank, cap=0x200000)
    box.key("play", 0.2)
    filled = box.until(lambda: box.cached(502), 8.0)
    gen = box.state("GEN")
    box.dev.call(SWITCH_SCREEN, 14, 0)
    box.run(0.5)
    kept = box.state("GEN") == gen and box.cached(502)
    box.choose(1)
    switched = box.until(lambda: box.running() == 1, 10.0)
    out.append(entry("a_menu_keeps_the_cache_and_the_switch_comes",
                     filled and kept and switched and box.resident(502) and box.m.screen() == 14 and not box.m.asserts,
                     f"im Cache {filled}, im Menü behalten {kept}, gewechselt {switched}, 502 geladen {box.resident(502)}"))
    box.to_main()
    box.dev.call(SWITCH_SCREEN, 37, 0)
    box.run(0.5)
    paused = box.state("GEN") != gen and box.state("SESSION") == 0 and not box.cached(502)
    box.to_main()
    out.append(entry("sample_edit_still_drops_the_cache",
                     paused and not box.m.asserts, f"in SAMPLE EDIT verworfen {paused}"))

    drawn = []
    at = box.dev.a(0xC003F7D0)

    def text(uc, *_):
        line = bytes(uc.mem_read(uc.reg_read(box.m.A.UC_ARM_REG_R0), 20)).split(b"\0")[0].decode("latin1")
        if line.startswith("NEXT:") and (not drawn or drawn[-1][1] != line):
            drawn.append((round(box.now(), 2), line))
    box.m.uc.hook_add(unicorn.UC_HOOK_CODE, text, begin=at, end=at)
    box.m.uc.ctl_flush_tb()
    box.choose(2)
    switched = box.until(lambda: box.running() == 2, 30.0)
    box.run(0.5)
    lines = [t for _, t in drawn]
    counted = [t for t in lines if t.startswith("NEXT:003 ") and "/2" in t]        # pattern 2 shows as 003
    out.append(entry("the_lower_line_counts_the_loaded_samples_while_they_load",
                     switched and "NEXT:003 0/2" in counted and "NEXT:003 1/2" in counted
                     and lines and "/" not in lines[-1] and not box.m.asserts,
                     dict(switched=switched, drawn=drawn[:12])))

    box.choose(3)
    switched = box.until(lambda: box.running() == 3, 10.0)
    part = box.dev.call(spec.FIRMWARE["PART"], 1)
    out.append(entry("a_sample_missing_from_the_card_lets_the_switch_come",
                     switched and box.resident(501) and not box.resident(509)
                     and box.u16(BANK + 3 * 0x4000 + 0x808 + 0x330) == 509 and not box.m.asserts,
                     dict(switched=switched, running=box.running(), resident=box.residents(), part=hex(part))))
    return out


VALUE_WINDOWS = (0xC00E34F0, 0xC00E3538)   # first word of the OSC/sample-name and the parameter value window, red 2.02


def case_value_window(payload, flash):
    """Sequencer stopped, the OSC knob turns part 0 to a 200 KB sample the swap still has to load. The knob's value window
    stays open about 2 s after the turn; the swap loads while it is open, so the part plays the sample well before it
    closes. Measured in the emulator: 2.5 to 3.2 s while the window paused the swap, 0.7 to 0.75 s without the pause.
    The check is that the part plays it while the window is still open, so a few ms of layout timing do not matter.
    A real window (the sampling window) still pauses the swap until it is closed."""
    frames = 100_000
    samples = {s: (f"v{s}", frames) for s in (500, 501, 502)}
    out = []
    box = Box(payload, flash, samples, [500], record_dsp=True)
    box.run(0.5)
    part = box.dev.call(spec.FIRMWARE['PART'], 0)
    manager = box.u32(box.m.profile.screens)
    seen = []

    def window_class():
        window = box.u32(manager + 0x24)
        return box.u32(window) if window else 0
    start = box.now()
    box.m.send([1, 1, 0, 1, 0])
    switched = box.until(lambda: seen.append(window_class()) or box.u16(part + 0x34) == 501, 1.5, 0.01)
    took = round(box.now() - start, 3)
    still_open = window_class() in VALUE_WINDOWS
    free = box.dev.call(box.sym['screen_free']) if still_open else None
    pcm = switched and box.dsp_bytes(*box.extent(501)) == wav_pcm(501, frames)
    out.append(entry("the_osc_value_window_does_not_pause_the_load",
                     switched and still_open and free == 1 and pcm and not box.m.asserts,
                     dict(switched=switched, seconds=took, window_open=still_open, screen_free=free, pcm_equal=pcm,
                          windows=sorted({hex(w) for w in seen}), asserts=box.m.asserts[:2])))
    box.run(2.5)
    box.m.send([2, 5, 0, 90, 0])
    box.run(0.2)
    knob = window_class()
    knob_free = box.dev.call(box.sym['screen_free'])
    out.append(entry("a_parameter_value_window_is_free",
                     knob == VALUE_WINDOWS[1] and knob_free == 1 and not box.m.asserts,
                     dict(window=hex(knob), screen_free=knob_free)))

    held = Box(payload, flash, samples, [500])
    held.run(0.5)
    part = held.dev.call(spec.FIRMWARE['PART'], 0)
    manager = held.u32(held.m.profile.screens)
    held.m.send([1, 1, 0, 1, 0])
    held.run(0.05)
    held.dev.call(spec.FIRMWARE['OPEN_WINDOW'], 42, 0)
    held.run(0.1)
    window = held.u32(manager + 0x24)
    kind = held.u32(window) if window else 0
    blocked = held.dev.call(held.sym['screen_free'])
    early = held.until(lambda: held.u16(part + 0x34) == 501, 1.5, 0.05)
    open_still = held.u32(manager + 0x24) != 0
    held.tap('exit', 0.3)
    closed = held.u32(manager + 0x24) == 0
    later = closed and held.until(lambda: held.u16(part + 0x34) == 501, 4.0)
    out.append(entry("the_sampling_window_still_pauses_the_load",
                     kind not in VALUE_WINDOWS and kind != 0 and blocked == 0 and not early and open_still and later
                     and not held.m.asserts,
                     dict(window=hex(kind), screen_free=blocked, loaded_while_open=early, open_after_1_5s=open_still,
                          closed=closed, loaded_after_exit=later, asserts=held.m.asserts[:2])))
    return out


def case_corner_counter(payload, flash):
    """The corner counter of the main screen (top left): "loaded/needed" while the samples of the waiting or the playing
    pattern load, gone when they are in, nothing drawn when nothing loads and nothing drawn inside a menu."""
    out = []
    big = 300_000
    samples = {**small(range(500, 503)), 503: ("k503", big), 504: ("k504", big), 505: ("k505", big), **FILLER}
    bank = {1: [502], 2: [503, 504, 505]}
    width, height = spec.CORNER_W, spec.CORNER_H
    corner_at = spec.AUX + spec.AUX_WORDS['A_CORNER']

    def watch(box):
        """Every draw of the corner: (time, screen, text or None for the clear)."""
        calls = []
        text_at, clear_at = box.dev.a(0xC003F7D0), box.dev.a(0xC003F55C)
        r = box.m.A

        def text(uc, *_):
            if uc.reg_read(r.UC_ARM_REG_R1) == spec.CORNER_X and uc.reg_read(r.UC_ARM_REG_R2) == spec.CORNER_Y:
                line = bytes(uc.mem_read(uc.reg_read(r.UC_ARM_REG_R0), 8)).split(b"\0")[0].decode("latin1")
                calls.append((round(box.now(), 2), box.m.screen(), line))

        def clear(uc, *_):
            if [uc.reg_read(x) for x in (r.UC_ARM_REG_R0, r.UC_ARM_REG_R1, r.UC_ARM_REG_R2, r.UC_ARM_REG_R3)] == [0, 0, width, height]:
                calls.append((round(box.now(), 2), box.m.screen(), None))
        box.m.uc.hook_add(unicorn.UC_HOOK_CODE, text, begin=text_at, end=text_at)
        box.m.uc.hook_add(unicorn.UC_HOOK_CODE, clear, begin=clear_at, end=clear_at)
        box.m.uc.ctl_flush_tb()
        return calls

    def booted():
        """A Box whose display shows the main screen: the loading animation plays to its end over it first (load_bar.compose)."""
        return Box(payload, flash, samples, [500], bank=bank, cap=0x200000)   # Box waits for the animation's end

    def lit(box):
        fb = box.dev.fb()
        return any((fb[(y // 8) * 128 + x] >> (y % 8)) & 1 for x in range(width) for y in range(height))

    def counts(calls):
        seen = []
        for _, _, line in calls:
            if line and (not seen or seen[-1] != line):
                seen.append(line)
        return seen

    # nothing to load: nothing is drawn
    box = booted()
    calls = watch(box)
    box.key("play", 0.2)
    box.run(2.0)
    out.append(entry("no_counter_when_nothing_loads", not calls and not lit(box) and box.u32(corner_at) == 0
                     and not box.m.asserts, dict(calls=calls[:6], lit=lit(box))))

    # a pattern is chosen at PLAY: its three samples load one after the other, the counter counts up and goes
    box.choose(2)
    box.run(0.6)
    shown = lit(box)
    on_main = all(screen == 1 for _, screen, _ in calls)
    switched = box.until(lambda: box.running() == 2, 40.0)
    box.run(1.0)
    seen = counts(calls)
    up = [int(t.split("/")[0]) for t in seen if t.endswith("/3")]
    lines = [line for _, _, line in calls if line]
    refreshed = any(a == b for a, b in zip(lines, lines[1:]))     # an unchanged count is drawn again: a repaint that wiped it heals
    out.append(entry("the_counter_counts_up_and_goes_when_the_samples_are_in",
                     switched and refreshed and shown and seen[:1] == ["0/3"] and up == sorted(set(up)) and len(up) >= 3 and calls[-1][2] is None
                     and not lit(box) and box.u32(corner_at) == 0 and on_main and not box.m.asserts,
                     dict(switched=switched, drawn=seen, last_is_clear=calls[-1][2] is None, lit_after=lit(box))))

    # stopped: the pattern is the playing one at once, the counter shows what its parts still wait for
    box = booted()
    box.run(2.0)
    calls = watch(box)
    box.choose(2)
    box.run(0.6)
    shown = lit(box)
    box.until(lambda: box.u32(corner_at) == 0, 30.0)
    box.run(0.5)
    seen = counts(calls)
    out.append(entry("the_counter_shows_the_loads_of_the_pattern_that_is_chosen_at_stop",
                     shown and "0/3" in seen and not lit(box) and box.u32(corner_at) == 0 and not box.m.asserts,
                     dict(drawn=seen, lit_after=lit(box))))

    # a menu: nothing is drawn while it is open though the swap goes on loading; back on the main screen the counter returns
    box = booted()
    box.run(2.0)
    calls = watch(box)
    box.dev.call(SWITCH_SCREEN, 14, 0)
    box.run(0.5)
    in_menu_screen = box.m.screen()
    box.choose(2)
    loading = box.until(lambda: len(box.residents()) > 1, 20.0)
    box.run(0.3)
    in_menu = [c for c in calls if c[1] != 1]
    left = len(box.residents()) < 4
    box.dev.call(SWITCH_SCREEN, 1, 0)
    box.run(0.1)
    back = box.m.screen() == 1 and box.until(lambda: lit(box), 3.0)
    box.until(lambda: box.u32(corner_at) == 0, 40.0)
    box.run(1.0)
    out.append(entry("nothing_is_drawn_inside_a_menu",
                     in_menu_screen == 14 and loading and left and not in_menu and back and not lit(box)
                     and box.u32(corner_at) == 0 and not box.m.asserts,
                     dict(menu_screen=in_menu_screen, loaded_in_menu=loading, drawn_in_menu=in_menu[:4], back_on_main=back,
                          lit_after=lit(box))))
    return out


def case_checksum(payload, flash):
    box = Box(payload, flash, small(range(500, 506)), [500], bank={1: [502]}, cap=0x40000, record_dsp=True)
    box.key("play", 0.2)
    filled = box.until(lambda: box.cached(502), 8.0)
    entry_at = box.u32(spec.DIR + 502 * 16)
    box.m.uc.mem_write(entry_at + 0x4A0 + 0x100, b"\x5a\xa5\x5a\xa5")
    gen = box.state("GEN")
    box.choose(1)
    switched = box.until(lambda: box.running() == 1, 15.0)
    base, length = box.extent(502)
    pcm_ok = box.dsp_bytes(base, length) == wav_pcm(502, FRAMES)
    return [entry("a_foreign_write_in_the_cache_is_never_used",
                  filled and switched and box.state("GEN") != gen and box.state("STAT_SRC") == 0 and pcm_ok and not box.m.asserts,
                  f"im Cache {filled}, gewechselt {switched}, Cache verworfen {box.state('GEN') != gen}, "
                  f"Quelle {box.state('STAT_SRC')} (0 = Karte), PCM gleich {pcm_ok}")]


def case_equal(payload, flash):
    """A sample the swap loads gets the same tables and the same PCM as the firmware's own loader gives it."""
    samples = {500: ("e500", 9000), 501: ("e501", 7001, 48000, "pcm24"), 502: ("e502", 5000, 44100, "stereo16"), 503: ("e503", 3333)}
    plain = Box(payload, flash, samples, [500], record_dsp=True, held=0x2000)
    plain.until(lambda: len(plain.residents()) == 4, 15.0, 0.5)
    box = Box(payload, flash, samples, [500], cap=0x10000, record_dsp=True)
    box.set_parts(box.u32(PATPTR) + 4, [500, 501, 502, 503])
    loaded = box.until(lambda: all(box.resident(s) for s in (501, 502, 503)), 8.0)
    rows, ok = [], loaded and plain.state("MODE") == 0 and box.state("MODE") == 1
    for s in (501, 502, 503):
        pi, bi = plain.meta_index(s), box.meta_index(s)
        pm = bytearray(plain.m.uc.mem_read(META + pi * 0x45C, 0x45C))
        bm = bytearray(box.m.uc.mem_read(META + bi * 0x45C, 0x45C))
        pp = bytearray(plain.m.uc.mem_read(PLAYBACK + pi * 16, 16))
        bp = bytearray(box.m.uc.mem_read(PLAYBACK + bi * 16, 16))
        pcm_plain = plain.dsp_bytes(*plain.extent(s))
        pcm_box = box.dsp_bytes(*box.extent(s))
        for t in (pm, bm, pp, bp):
            t[0:4] = b"\0\0\0\0"
        kind = samples[s][3] if len(samples[s]) > 3 else 'pcm16'
        expected = wav_pcm(s, samples[s][1], kind)
        same = (pm == bm and pp == bp and pcm_plain == pcm_box == expected
                and pm[9] == int(kind == 'stereo16')
                and plain.m.uc.mem_read(NAMES + s * 32, 32) == box.m.uc.mem_read(NAMES + s * 32, 32))
        rows.append(dict(slot=s, same=same, pcm=len(pcm_box)))
        ok = ok and same
    return [entry("the_swap_loads_like_the_firmware", ok and not box.m.asserts and not plain.m.asserts, rows)]


# ------------------------------------------------------------------ the cache's owner
EXPORT_PATTERNS = [("menu", 1), ("menu", 30), ("menu", 1)]
FLOWS = [
    # (name, page, steps, a flow that makes the file it needs) as highram_watch.py measured them with Hacktribe 2.02
    ("import sample", "import sample", [("menu", 1), ("turn1", 1), ("menu", 6), ("menu", 30), ("menu", 1)], None),
    ("export all sample", "export all sample", [("menu", 1), ("menu", 1), ("menu", 60), ("menu", 1)], None),
    ("export all pattern", "export all pattern", EXPORT_PATTERNS, None),
    # IMPORT ALL PATTERN's browser opens in KORG/blechtribe/Patterns (script_patterns.s, pat_browse_hook), but Korg builds the
    # file's path from the levels it walked itself and opens SD:/<name> from there. Upper Folder goes to SD:, the walk goes down.
    # The import itself runs about 80 s of model time before its OK screen.
    ("import all pattern", "import all pattern", [("menu", 1), ("menu", 1), ("menu", 1), ("turn1", 1), ("menu", 1), ("patterns_dir", 1),
                                                  ("menu", 1), ("pattern_file", 1), ("menu", 90), ("menu", 1)],
     ("export all pattern", EXPORT_PATTERNS)),
    ("sampling and resampling", None, None, None),
]


def plain_wav(frames):
    data = sampleset.pcm(frames, 3)
    return (b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, 48000, 96000, 2, 16)
            + b"data" + struct.pack("<I", len(data)) + data)


WRITERS = ("import all pattern",)   # flows that write the native work buffer


def pattern_file_delta(box):
    folder = f"KORG/{cardstore.card_folder(box.payload)}/Patterns"   # EXPORT ALL PATTERN writes there, the browser opens there
    volume = fat32.Volume(bytes(box.m.mmc.card.medium.data))
    try:
        entries = volume.listdir(folder)
    finally:
        volume.close()
    patterns = [entry.name for entry in entries if not entry.is_dir and entry.name.lower().endswith(".e2sallpat")]
    if patterns != ["electribe_sampler_allpattern.e2sallpat"]:
        raise ValueError(f"expected one generated pattern export, found {patterns}")
    # The native browser starts on Upper Folder and lists directories before the export.
    return 1 + sum(entry.is_dir and not entry.name.startswith(".") for entry in entries)


def patterns_dir_delta(box):
    """From Upper Folder in KORG/<card folder> to its Patterns folder: Korg's browser lists the directories by name."""
    volume = fat32.Volume(bytes(box.m.mmc.card.medium.data))
    try:
        entries = volume.listdir(f"KORG/{cardstore.card_folder(box.payload)}")
    finally:
        volume.close()
    folders = sorted((entry.name for entry in entries if entry.is_dir and not entry.name.startswith(".")), key=str.lower)
    return 1 + folders.index("Patterns")


def steps_on(box, page, steps):
    found = box.data_utility(page)
    for k, wait in steps:
        if k == "patterns_dir":
            box.dev.turn(patterns_dir_delta(box), wait)
        elif k == "pattern_file":
            box.dev.turn(pattern_file_delta(box), wait)
        elif k.startswith("turn"):
            box.dev.turn(int(k[4:]), wait)
        else:
            box.tap(k, wait)
    box.to_main()
    return found


def perform_flow(box, page, steps):
    if page:
        return steps_on(box, page, steps)
    box.m.press(KEYS["shift"], True)
    box.run(0.1)
    box.tap("rec", 0.2)
    box.m.press(KEYS["shift"], False)
    box.run(1.0)
    for _ in range(3):
        box.tap("right", 0.5)
    box.tap("rec", 2.0)
    box.tap("rec", 2.0)
    box.run(5.0)
    box.tap("stop", 1.0)
    box.tap("exit", 1.0)
    return True


def flow_task(payload, flash, index, *, box_type=Box):
    name, page, steps, before = FLOWS[index]
    box = box_type(payload, flash, small(range(500, 506)), [500], bank={1: [501, 502], 249: [503]}, cap=0x40000,
              extra={"/imp.wav": plain_wav(20000).hex()} if name == "import sample" else None)
    if before:
        steps_on(box, *before)
    box.key("play", 0.2)
    filled = box.until(lambda: box.state("CFILL") == 1 and box.cached(501), 10.0)
    box.key("stop", 0.5)
    gen = box.state("GEN")
    ours = [(lo, hi) for lo, hi, _ in spec.AREAS]
    writes = []

    def write(uc, access, addr, size, value, _):
        pc = uc.reg_read(box.m.A.UC_ARM_REG_PC)
        if not any(lo <= pc < hi for lo, hi in ours):
            writes.append((hex(pc), hex(addr), box.state("GEN") != gen))
    handles = [box.m.uc.hook_add(unicorn.UC_HOOK_MEM_WRITE, write, begin=lo, end=hi - 1)
               for lo, hi in ((WORK_BUFFER, spec.ARENA_L_END), (spec.ARENA_U, spec.ARENA_U_END))]
    box.m.uc.ctl_flush_tb()
    found = perform_flow(box, page, steps)
    for h in handles:
        box.m.uc.hook_del(h)
    box.to_main()
    early = [w for w in writes if not w[2]]
    out = [entry(f"{name.replace(' ', '_')}_drops_the_cache_before_writing",
                 filled and found and box.state("GEN") != gen and not early and not box.m.asserts
                 and (writes or name not in WRITERS),
                 f"Cache gefüllt {filled}, Seite gefunden {found}, verworfen {box.state('GEN') != gen}, "
                 f"fremde Schreibzugriffe im Arbeitspuffer {len(writes)}, davon vor dem Verwerfen {early[:3]}")]
    if name == "export all sample":
        # the swap holds only part of the file in the DSP: EXPORT ALL SAMPLE must leave the file as it was
        samples = small(range(500, 506))
        source = sampleset.build({int(k): tuple(v) for k, v in samples.items()})
        volume = fat32.Volume(bytes(box.m.mmc.card.medium.data))
        try:
            exported = volume.read(f"KORG/{cardstore.card_folder(payload)}/Sample/e2sSample.all")
        finally:
            volume.close()
        out.append(entry("export_all_sample_leaves_the_sample_file_unchanged", exported == source,
                         f"{len(exported)} Bytes nach dem Export, {len(source)} vorher, gleich {exported == source}"))
    return out


def case_flows(payload, flash):
    return [e for i in range(len(FLOWS)) for e in flow_task(payload, flash, i)]


def case_failure_gates(payload, flash):
    box = Box(payload, flash, small(range(500, 506)), [500], bank={1: [501], 2: [502]}, cap=0x20000)
    box.key("play", 0.2)
    box.choose(1)
    box.run(6.0)
    failed = bool(box.u32(spec.STATE + spec.FAILED + 4 * (501 >> 5)) & (1 << (501 & 31)))
    out = [entry("a_temporarily_full_dsp_switches_before_loading_the_target",
                 not failed and box.state("MODE") == 1 and box.running() == 1
                 and not box.resident(500) and box.resident(501) and not box.m.asserts,
                 f"Platz gescheitert {failed}, laufendes Pattern {box.running()}, Ziel geladen {box.resident(501)}")]
    box.m.uc.mem_write(spec.STATE + spec.OFF["TSTATE"], struct.pack("<I", spec.sample_swap_io.LATCHED))
    box.choose(2)
    box.run(6.0)
    out.append(entry("a_latched_transport_fault_keeps_the_running_pattern",
                     box.state("MODE") == 2 and box.running() == 1 and box.state("REQ") == 2
                     and not box.resident(502) and not box.m.asserts,
                     f"Modus {box.state('MODE')}, laufendes Pattern {box.running()}, angefordert {box.state('REQ')}"))
    return out


def case_full_session(payload, flash, *, box_type=Box):
    samples = small(range(500, 506))
    source = sampleset.build({int(k): tuple(v) for k, v in samples.items()})
    box = box_type(payload, flash, samples, [500], bank={1: [501, 502], 249: [503]}, cap=0x40000,
              extra={"/imp.wav": plain_wav(20000).hex()})
    ours = [(lo, hi) for lo, hi, _ in spec.AREAS]
    state = dict(generation=None, writes=0, cache_writes=0, early=[])

    def write(uc, access, addr, size, value, _):
        pc = uc.reg_read(box.m.A.UC_ARM_REG_PC)
        if not any(lo <= pc < hi for lo, hi in ours):
            state["writes"] += 1
            if spec.ARENA_L <= addr < spec.ARENA_L_END or spec.ARENA_U <= addr < spec.ARENA_U_END:
                state["cache_writes"] += 1
            if box.state("GEN") == state["generation"] and len(state["early"]) < 3:
                state["early"].append((hex(pc), hex(addr)))

    handles = [box.m.uc.hook_add(unicorn.UC_HOOK_MEM_WRITE, write, begin=lo, end=hi - 1)
               for lo, hi in ((WORK_BUFFER, spec.ARENA_L_END), (spec.ARENA_U, spec.ARENA_U_END))]
    box.m.uc.ctl_flush_tb()
    rows = []
    try:
        for index in (4, 2, 3, 0, 1):
            name, page, steps, _ = FLOWS[index]
            box.to_main()
            box.key("stop", 0.3)
            box.key("play", 0.2)
            filled = box.until(lambda: box.cached(503), 10.0)
            box.key("stop", 0.5)
            gen = box.state("GEN")
            state["generation"] = gen if filled else None
            before = state["writes"]
            before_cache = state["cache_writes"]
            if index == 0:
                # IMPORT ALL PATTERN leaves the browser three folders below the card root, on Upper Folder.
                steps = [("menu", 1), ("menu", 1), ("menu", 1), *steps]
            found = perform_flow(box, page, steps)
            box.to_main()
            rows.append(dict(mode=name, filled=filled, found=found, dropped=box.state("GEN") != gen,
                             writes=state["writes"] - before, cache_writes=state["cache_writes"] - before_cache))
            if index == 1:
                volume = fat32.Volume(bytes(box.m.mmc.card.medium.data))
                exported = volume.read(f"KORG/{cardstore.card_folder(payload)}/Sample/e2sSample.all")
                volume.close()
                rows[-1]["source_bytes_after_export"] = len(exported)
                rows[-1]["source_slots_after_export"] = (sum(offset != 0 for offset in struct.unpack_from("<1000I", exported, 16))
                                                         if len(exported) >= 4096 else None)
                # the swap holds only part of the file in the DSP: EXPORT ALL SAMPLE must leave the file as it was
                rows[-1]["source_unchanged_after_export"] = exported == source
    finally:
        for handle in handles:
            box.m.uc.hook_del(handle)
    ok = all(r["filled"] and r["found"] and r["dropped"] and (r["writes"] or r["mode"] not in WRITERS)
             and r.get("source_slots_after_export", len(samples)) == len(samples)
             and r.get("source_unchanged_after_export", True) for r in rows)
    return [entry("one_session_drops_each_cache_before_foreign_writes",
                  ok and not state["early"] and not box.m.asserts,
                  dict(modes=rows, writes=state["writes"], early=state["early"]))]


def case_prefetch_targets(payload, flash):
    box = Box(payload, flash, small(range(500, 507)), [500],
              bank={1: [500, 501], 249: [500, 502], 3: [500, 503], 2: [500, 504]},
              cap=0x40000, record_dsp=True)
    box.chain(3, 255)
    box.key("play", 0.2)
    filled = box.until(lambda: box.resident(503) and box.cached(501) and box.cached(502), 10.0)
    outside = not box.cached(504) and not box.resident(504)
    box.choose(1)
    box.choose(2)
    switched = box.until(lambda: box.running() == 2, 15.0)
    intact = box.dsp_bytes(*box.extent(500)) == wav_pcm(500, FRAMES)
    target = box.dsp_bytes(*box.extent(504)) == wav_pcm(504, FRAMES)
    clean, _ = box.no_overlap()
    return [entry("both_neighbours_and_the_chain_target_survive_a_new_choice",
                  filled and outside and switched and intact and target and clean and not box.m.asserts,
                  dict(prefetched=filled, distant_not_prefetched=outside, switched=switched,
                       shared_pcm_intact=intact, target_pcm_equal=target, no_overlap=clean))]


def case_store(payload, flash):
    at = spec.STORE_CODE - IMAGE
    if payload[at:at + 4] == b"\xff" * 4:
        return []
    import sample_persistence_cases
    import sample_snapshot_cases
    import sample_store_cases
    checks = (sample_persistence_cases.cases(payload) + sample_store_cases.cases(payload)
              + sample_snapshot_cases.cases(payload))
    return [entry("store:" + c["id"], c["ok"], {k: v for k, v in c.items() if k not in ("id", "ok")})
            for c in checks]


def case_file_owner(payload, flash):
    import reader_lifecycle_cases
    return [entry(f'file_owner:{i}', row['ok'], row) for i, row in enumerate(reader_lifecycle_cases.cases(payload))]


def case_integrity(payload, flash):
    import swap_integrity_cases
    return [entry(row['id'], row['ok'], row) for row in swap_integrity_cases.cases(payload, flash)]


def case_import_menu(payload, flash):
    import sample_import_menu_cases
    return sample_import_menu_cases.all_cases(payload, flash)


def case_factory_after_fault(payload, flash):
    """A latched DSP fault holds back indexed user samples only; a part still switches to a factory sample."""
    box = Box(payload, flash, small(range(500, 506)), [500], cap=0x40000)
    part = box.dev.call(spec.FIRMWARE["PART"], 0)
    box.m.uc.mem_write(spec.STATE + spec.OFF["TSTATE"], struct.pack("<I", spec.sample_swap_io.LATCHED))
    box.m.uc.mem_write(box.u32(part + 8) + 8, struct.pack("<H", 10))
    box.dev.call(0xC0099FFC, part)
    factory = box.u16(part + 0x34)
    box.m.uc.mem_write(box.u32(part + 8) + 8, struct.pack("<H", 505))
    box.dev.call(0xC0099FFC, part)
    held = box.u16(part + 0x34)
    return [entry("a_latched_fault_still_lets_a_part_take_a_factory_sample",
                  factory == 10 and held == 10 and not box.resident(505) and not box.m.asserts,
                  f"Fehler gesetzt, Werkssample gewählt: Part {factory}; danach Nutzersample 505 (nicht geladen): Part {held}")]


def case_bad_journal(payload, flash):
    """A recovery file that cannot be used must not keep the collection from loading."""
    folder = cardstore.card_folder(bytes(payload))
    garbage = bytes((i * 37 + 11) % 256 for i in range(4160))
    out = []
    for cap, name in ((0x40000, "swap"), (None, "native")):
        box = Box(payload, flash, small(range(500, 504)), [500, 501], cap=cap,
                  extra={f"KORG/{folder}/Sample/e2sSample.txn": garbage.hex()})
        mode, residents = box.state("MODE"), box.residents()
        expected = [500, 501]
        out.append(entry(f"a_broken_journal_does_not_block_the_{name}_load",
                         mode == 1 and residents == expected and not box.m.asserts,
                         f"Modus {mode}, im DSP {residents}"))
    return out


def case_native_dsp(payload, flash):
    import native_dsp_scope_cases
    return [entry(row['id'], row['ok'], row) for row in native_dsp_scope_cases.runtime_cases(payload, flash)]


def case_native_sample_faults(payload, flash):
    import capture_fault_cases
    import sample_export_fault_cases
    rows = [('capture', failure, capture_fault_cases.case(payload, failure))
            for failure in ('none', 'preexisting', 'stop', 'end')]
    rows += [('export', failure, sample_export_fault_cases.case(payload, failure))
             for failure in ('none', 'preexisting', 'read')]
    return [entry(f'native_{kind}_{failure}', row['ok'], row) for kind, failure, row in rows]


def case_protection(payload, flash):
    import sample_protection_cases
    return [entry(row['id'], row['ok'], row) for row in sample_protection_cases.cases(payload)]


def case_unloaded_names(payload, flash):
    samples = small([500, 501, 503, 998])
    reads, started = [], []

    def observe(box):
        def read(uc, *_):
            if box.state('PREP') == 1:
                file = uc.reg_read(unicorn.arm_const.UC_ARM_REG_R0)
                reads.append((box.u32(file + 8), uc.reg_read(unicorn.arm_const.UC_ARM_REG_R2)))

        def parse(*_):
            if box.state('PREP') == 1:
                started.append(box.residents())

        box.m.uc.hook_add(unicorn.UC_HOOK_CODE, read, begin=spec.FIRMWARE['F_READ'], end=spec.FIRMWARE['F_READ'])
        box.m.uc.hook_add(unicorn.UC_HOOK_CODE, parse, begin=spec.FIRMWARE['PARSER'], end=spec.FIRMWARE['PARSER'])

    box = Box(payload, flash, samples, [500], cap=0x40000, record_dsp=True, before_boot=observe)

    def displayed(slot):
        pointer = box.dev.call(0xC0099788, slot)
        expected = NAMES + slot * 32 + 12
        return (bytes(box.m.uc.mem_read(pointer, 16)).split(b'\0', 1)[0].decode('ascii')
                if pointer == expected else None)

    before = [dict(slot=slot, resident=box.resident(slot), name=displayed(slot)) for slot in (501, 503, 998)]
    library = sampleset.build(samples)
    pcm = [(struct.unpack_from('<I', library, 16 + slot * 4)[0] + 44, FRAMES * 2) for slot in samples]
    overlaps = [(at, size) for at, size in reads if any(at < start + count and at + size > start for start, count in pcm)]

    def empty_index(empty):
        volume = fat32.Volume(empty.m.mmc.card.medium.data)
        try:
            path = f'KORG/{cardstore.card_folder(payload)}/Sample/e2sSample.all'
            data = bytearray(volume.read(path))
            data[16:4096] = bytes(4096 - 16)
            volume.write(path, data, overwrite=True)
        finally:
            volume.close()
        empty.m.uc.mem_write(spec.HDR, library[:4096])

    empty = Box(payload, flash, samples, [], cap=0x40000, before_boot=empty_index)
    phantom_name = empty.dev.call(0xC0099788, 501)
    return [entry('names_are_visible_before_pcm_residency',
                  all(not row['resident'] and row['name'] == samples[row['slot']][0] for row in before)
                  and box.residents() == [500] and not box.m.asserts, before),
            entry('startup_reads_active_pcm_before_names_and_skips_inactive_pcm',
                  started == [[500], [500], [500]] and reads and not overlaps and not box.m.asserts,
                  dict(metadata_starts=started, metadata_read_requests=len(reads), pcm_overlaps=overlaps)),
            entry('an_empty_index_with_orphaned_audio_replaces_stale_catalogue_ram',
                  empty.state('MODE') == 1 and empty.residents() == [] and phantom_name == 0
                  and not any(empty.m.uc.mem_read(spec.HDR + 16, 4096 - 16)) and not empty.m.asserts,
                  dict(mode=empty.state('MODE'), resident=empty.residents(), phantom_name=phantom_name))]


def case_name_read_failures(payload, flash):
    rows = []
    samples = small([500, 501, 503, 504])
    for failure in ('read', 'short'):
        injected = []

        def observe(box):
            def read(uc, *_):
                if box.state('PREP') != 1:
                    return
                count = uc.reg_read(unicorn.arm_const.UC_ARM_REG_R2)
                got = uc.reg_read(unicorn.arm_const.UC_ARM_REG_R3)
                uc.mem_write(got, struct.pack('<I', 0 if failure == 'read' else count - 1))
                uc.reg_write(unicorn.arm_const.UC_ARM_REG_R0, int(failure == 'read'))
                uc.reg_write(unicorn.arm_const.UC_ARM_REG_PC, uc.reg_read(unicorn.arm_const.UC_ARM_REG_LR))
                injected.append(count)
            box.m.uc.hook_add(unicorn.UC_HOOK_CODE, read, begin=spec.FIRMWARE['F_READ'], end=spec.FIRMWARE['F_READ'])

        box = Box(payload, flash, samples, [500], cap=0x40000, before_boot=observe)
        pointer = box.dev.call(0xC0099788, 501)
        volume = fat32.Volume(bytes(box.m.mmc.card.medium.data))
        try:
            unchanged = volume.read(f'KORG/{cardstore.card_folder(payload)}/Sample/e2sSample.all') == sampleset.build(samples)
        finally:
            volume.close()
        owner = box.u32(spec.FILE_OWNER + 8)
        ok = (injected and pointer == 0 and box.residents() == [500] and unchanged and not box.m.asserts
              and (failure != 'read' or box.state('MODE') == 2 and owner == 1))
        rows.append(entry(f'{failure}_failure_does_not_publish_an_unloaded_name', ok,
                          dict(injected=len(injected), pointer=pointer, mode=box.state('MODE'),
                               uncertain=owner, resident=box.residents(), library_unchanged=unchanged)))
    return rows


def case_import_card_restart(payload, flash):
    import sample_import_card_cases
    return sample_import_card_cases.cases(payload, flash, ("full", "cuts"))


def case_import_card_io(payload, flash):
    import sample_import_card_cases
    return sample_import_card_cases.cases(payload, flash, ("short_journal", "short_index", "unlink"))

def case_import_header_publication(payload, flash):
    import sample_import_card_cases
    return sample_import_card_cases.cases(payload, flash, ("header_empty", "header_short"))


def case_import_journal_publication(payload, flash):
    import sample_import_card_cases
    return sample_import_card_cases.cases(payload, flash, ("journal_empty", "journal_short"))

def case_import_mode(payload, flash):
    import sample_import_menu_cases
    return [sample_import_menu_cases.rejected_case(payload, flash, missing=missing) for missing in (False, True)]

def case_native_persist_edits(payload, flash):
    import native_sample_persistence_cases as p
    return [p.edit_case(payload, write=False, flash=flash),
            p.edit_case(payload, write=True, flash=flash),
            p.edit_case(payload, write=True, fail=True, flash=flash),
            p.edit_case(payload, write=True, relocated=True, flash=flash),
            p.category_case(payload, flash=flash)]


def case_native_persist_delete(payload, flash):
    import native_sample_persistence_cases as p
    return [p.delete_case(payload, fail=failed, flash=flash) for failed in (False, True)] + [p.delete_case(payload, shared=True, flash=flash)]


def case_native_persist_captures(payload, flash):
    import native_sample_persistence_cases as p
    return [p.capture_case(payload, source=source, stereo=stereo, flash=flash)
            for source in (0, 1) for stereo in (0, 1)]


def case_native_persist_capture_failures(payload, flash):
    import native_sample_persistence_cases as p
    return [p.capture_case(payload, write=False, flash=flash),
            p.capture_case(payload, fail=True, flash=flash),
            p.capture_case(payload, offloaded=True, flash=flash),
            p.capture_case(payload, missing=True, flash=flash),
            p.capture_case(payload, library_alias=True, flash=flash),
            p.capture_case(payload, indirect_alias=True, flash=flash),
            p.capture_case(payload, small_alias=True, flash=flash)]


# ------------------------------------------------------------------ review 2026-11-29
def fail_reads(box, count=1, when=lambda: True):
    """The next `count` F_READ calls after arming return FatFs status 1 with nothing read."""
    left = [0]

    def read(uc, *_):
        if left[0] <= 0 or box.state('PREP') == 1 or not when():
            return
        left[0] -= 1
        uc.mem_write(uc.reg_read(unicorn.arm_const.UC_ARM_REG_R3), struct.pack('<I', 0))
        uc.reg_write(unicorn.arm_const.UC_ARM_REG_R0, 1)
        uc.reg_write(unicorn.arm_const.UC_ARM_REG_PC, uc.reg_read(unicorn.arm_const.UC_ARM_REG_LR))
    box.m.uc.hook_add(unicorn.UC_HOOK_CODE, read, begin=spec.FIRMWARE['F_READ'], end=spec.FIRMWARE['F_READ'])
    box.m.uc.ctl_flush_tb()
    return left


def case_card_error_keeps_switching(payload, flash):
    """A card read error while loading stops loading, but patterns that need no load still switch."""
    box = Box(payload, flash, small(range(500, 506)), [500], bank={1: [], 2: [502], 3: [500]}, cap=0x40000)
    left = fail_reads(box)
    box.key("play", 0.2)
    left[0] = 1000                     # a card that keeps failing: the swap's retries on a reopened file run out
    box.choose(2)
    faulted = box.until(lambda: box.state("MODE") == 2, 8.0)
    box.choose(1)
    empty = box.until(lambda: box.running() == 1, 8.0)
    box.choose(3)
    resident = box.until(lambda: box.running() == 3, 8.0)
    return [entry("a_card_error_still_lets_loaded_patterns_switch",
                  faulted and empty and resident and not box.resident(502) and not box.m.asserts,
                  dict(faulted=faulted, mode=box.state("MODE"), empty_pattern=empty, resident_pattern=resident,
                       running=box.running(), uncertain=box.u32(spec.FILE_OWNER + 8), tstate=box.state("TSTATE")))]


def case_card_reinserted_then_delete(payload, flash):
    """The swap's file stays open after a load. Pulled and put back, the card gives that handle a dead volume id."""
    import native_sample_persistence_cases as p
    box = Box(payload, flash, small(range(500, 506)), [500], bank={1: [501]}, cap=0x40000, record_dsp=True)
    box.key("play", 0.2)
    box.choose(1)
    loaded = box.until(lambda: box.running() == 1 and box.state("FILE") == 1, 8.0)
    box.key("stop", 0.4)
    image = box.m.mmc.card
    box.m.eject_card()
    box.run(1.5)
    box.m.insert_card(image)
    box.run(4.0)
    box.m.dsp_mem.update(box.dsp)
    _, screen, _ = p.select_edit(box, 501)
    box.dev.call(0xC0069538, screen, 9)
    statuses, _, _, _ = p.witnesses(box)
    box.tap("menu", 0.4)
    box.tap("menu", 2.0)
    box.to_main()
    return [entry("a_card_put_back_still_saves", loaded and statuses == [0] and not box.resident(501) and not box.m.asserts,
                  dict(loaded=loaded, status=statuses, file=box.state("FILE"), mode=box.state("MODE"),
                       still_loaded=box.resident(501)))]


def case_selection_beats_chain(payload, flash):
    """A pattern picked while its samples still load plays next, as in the firmware; the chain does not take over."""
    big = 300_000
    samples = {**small([500]), 501: ("c501", big), 502: ("c502", big), **FILLER}
    box = Box(payload, flash, samples, [500], bank={1: [501], 2: [502]}, cap=0x200000)
    box.chain(2, 1)
    box.key("play", 0.2)
    box.choose(1)
    numbers = []
    box.until(lambda: numbers.append(box.running()) or box.running() == 1, 30.0)
    order = [n for i, n in enumerate(numbers) if i == 0 or numbers[i - 1] != n]
    return [entry("a_pending_selection_wins_over_the_chain", order == [0, 1] and not box.m.asserts,
                  dict(running=order, req=box.state("REQ"), loaded=box.residents()))]


def case_osc_skips_failed(payload, flash):
    """A slot whose load failed is skipped by the OSC knob like an empty one; chosen, its part would never sound."""
    box = Box(payload, flash, small([500, 501, 503, 504]), [500], cap=0x40000, record_dsp=True)
    part = box.dev.call(spec.FIRMWARE['PART'], 0)
    record = box.u32(part + 8)
    word = spec.STATE + spec.FAILED + 4 * (501 >> 5)
    box.m.uc.mem_write(word, struct.pack('<I', box.u32(word) | 1 << (501 & 31)))
    box.m.send([1, 1, 0, 1, 0])
    settled = box.until(lambda: box.u16(record + 8) == 503 and box.u16(part + 0x34) == 503, 3.0)
    return [entry('osc_skips_a_failed_slot', settled and not box.m.asserts,
                  dict(chosen=box.u16(record + 8), playing=box.u16(part + 0x34)))]


# ------------------------------------------------------------------ no room (sample_swap.py NO_ROOM)
def error_window(box):
    """The firmware's error window the swap opens, with its text line, or None."""
    manager = box.u32(box.m.profile.screens)
    if not box.u32(manager + 0x24) or box.u32(manager + 0x30) != spec.ERROR_WINDOW:
        return None
    text = spec.sample_errors.STATE + spec.sample_errors.S_TEXT
    return bytes(box.m.uc.mem_read(text, 32)).split(b"\0", 1)[0].decode()


def selection_box(payload, flash, frames):
    """A budget of three 80000-byte samples, laid out 500, 501, 502; pattern 1 (502, empty, 500) leaves 501 in the middle,
    loaded but unused. Part 0 then turns from 502 to 503 (`frames` long) with the OSC knob."""
    samples = {**small(range(500, 503)), 503: ("s503", frames)}
    box = Box(payload, flash, samples, [500, 501, 502], bank={1: [502, 0xFFFF, 500]}, cap=0x40000, record_dsp=True)
    box.choose(1)
    box.until(lambda: box.running() == 1, 3.0)
    box.run(0.5)
    part = box.dev.call(spec.FIRMWARE["PART"], 0)
    layout = [box.extent(s)[0] for s in (500, 501, 502)]
    before = box.residents()
    record = box.u32(part + 8)
    chosen = []                  # the swap may answer while the knob's value window is open and set 502 back within 0.2 s
    hook = box.m.uc.hook_add(unicorn.UC_HOOK_MEM_WRITE, lambda uc, access, at, size, value, _: chosen.append(value & 0xFFFF),
                             begin=record + 8, end=record + 9)
    box.m.uc.ctl_flush_tb()
    box.m.send([1, 1, 0, 1, 0])
    box.run(0.2)
    box.m.uc.hook_del(hook)
    turned = 503 in chosen
    return box, part, dict(layout_in_order=layout == sorted(layout), before=before, turned=turned)


def case_selection_without_room(payload, flash):
    """503 needs 100000 bytes. With 501 gone the DSP would have 102144 free, but in two pieces (501's gap and the tail): no
    place holds it. Nothing is moved out, the part keeps 502 and its value goes back to it, the error window says so.
    Before: 501 was evicted for nothing and the part kept asking for 503 without a word."""
    box, part, setup = selection_box(payload, flash, 50_000)
    shown = box.until(lambda: error_window(box) is not None, 6.0)
    text = error_window(box)
    pattern = box.u16(box.u32(PATPTR) + 0x80C)
    record = box.u16(box.u32(part + 8) + 8)
    playing = box.u16(part + 0x34)
    after = box.residents()
    box.tap("exit", 0.5)
    box.run(2.0)
    quiet = error_window(box) is None and box.residents() == after and box.u16(part + 0x34) == 502
    failed = box.u32(spec.STATE + spec.FAILED + 4 * (503 >> 5)) >> (503 & 31) & 1
    ok = (setup["layout_in_order"] and setup["before"] == [500, 501, 502] and setup["turned"] and shown
          and text == "Not Enough Space" and pattern == record == playing == 502 and after == [500, 501, 502]
          and quiet and not failed and not box.m.asserts)
    return [entry("a_selection_without_room_says_not_enough_space_and_keeps_the_old_sample", ok,
                  dict(**setup, window=text, pattern=pattern, record=record, playing=playing, resident=after,
                       quiet_after_exit=quiet, failed=failed, asserts=box.m.asserts))]


def case_selection_with_room(payload, flash):
    """The same turn to a 503 of 60000 bytes: 501 goes, 503 takes its gap and the part plays it, no window."""
    box, part, setup = selection_box(payload, flash, 30_000)
    loaded = box.until(lambda: box.u16(part + 0x34) == 503, 6.0)
    pcm = loaded and box.dsp_bytes(*box.extent(503)) == wav_pcm(503, 30_000)
    clean, _ = box.no_overlap()
    ok = (setup["turned"] and loaded and pcm and clean and error_window(box) is None
          and box.residents() == [500, 502, 503] and not box.m.asserts)
    return [entry("a_selection_with_room_moves_out_an_unused_sample_and_loads", ok,
                  dict(**setup, loaded=loaded, pcm_equal=pcm, resident=box.residents(), window=error_window(box)))]


def case_header_points_at_another_slot(payload, flash):
    """An index entry that leads to another slot's record loads nothing: that record would land in the DSP unasked."""
    samples = small(range(500, 506))
    library = bytearray(sampleset.build({int(k): tuple(v) for k, v in samples.items()}))
    struct.pack_into('<I', library, 16 + 501 * 4, struct.unpack_from('<I', library, 16 + 503 * 4)[0])
    path = f"KORG/{cardstore.card_folder(bytes(payload))}/Sample/e2sSample.all"

    def rewrite(box):
        volume = fat32.Volume(box.m.mmc.card.medium.data)
        try:
            volume.delete(path)
            volume.write(path, bytes(library))
        finally:
            volume.close()
    box = Box(payload, flash, samples, [500], bank={1: [501]}, cap=0x40000, before_boot=rewrite)
    box.key("play", 0.2)
    box.choose(1)
    box.run(6.0)
    failed = bool(box.u32(spec.STATE + spec.FAILED + 4 * (501 >> 5)) & (1 << (501 & 31)))
    return [entry('a_record_of_another_slot_is_not_loaded',
                  box.residents() == [500] and failed and box.state("MODE") == 1 and not box.m.asserts,
                  dict(loaded=box.residents(), failed=failed, mode=box.state("MODE")))]


def case_a_broken_entry_costs_only_its_slot(payload, flash):
    """A record cut off by the end of the file, or an index entry behind the end, fails only its own slot. The other samples keep
    their names and load when a pattern needs them, as the firmware's own load goes on past such an entry. Before, the start's
    pass over the names gave up on the whole file and the swap stopped (mode 2): no sample outside the first pattern ever loaded."""
    samples = small(range(500, 506))
    whole = sampleset.build({int(k): tuple(v) for k, v in samples.items()})
    cut = whole[:-3000]                                     # the record of 505, the last one, ends 3000 bytes early
    behind = bytearray(whole)
    struct.pack_into('<I', behind, 16 + 504 * 4, len(whole) + 0x1000)
    struct.pack_into('<I', behind, 16 + 1010 * 4, 0x12345678)   # a word behind the last slot, no slot of the device
    path = f"KORG/{cardstore.card_folder(bytes(payload))}/Sample/e2sSample.all"
    out = []
    for name, library, bad in (("cut", cut, 505), ("behind", bytes(behind), 504)):
        def rewrite(box, library=library):
            volume = fat32.Volume(box.m.mmc.card.medium.data)
            try:
                volume.delete(path)
                volume.write(path, library)
            finally:
                volume.close()
        box = Box(payload, flash, samples, [500], bank={1: [503]}, cap=0x40000, before_boot=rewrite)
        mode = box.state("MODE")
        names = {s: bytes(box.m.uc.mem_read(NAMES + s * 32 + 12, 16)).split(b"\0")[0].decode("latin1")
                 for s in range(501, 506) if s != bad}
        box.key("play", 0.2)
        box.choose(1)
        box.until(lambda: box.resident(503), 6.0)
        out.append(entry(f"a_{name}_entry_fails_only_its_slot",
                         mode == 1 and all(n == f"s{s}" for s, n in names.items()) and box.residents() == [500, 503]
                         and box.state("MODE") == 1 and not box.m.asserts,
                         dict(mode=mode, names=names, loaded=box.residents(), mode_after=box.state("MODE"))))
    return out


SE_MODEL_PTR = 0xC0345A08          # the sample model's pointer: +0x3FC the slot SAMPLE EDIT shows (sample_swap.SE_MODEL_PTR)
SE_GO_PAGE = 0xC0069538            # SAMPLE EDIT's page setter (screen, page); page 9 is DELETE SAMPLE


def case_sample_edit_lists_every_slot(payload, flash):
    """SAMPLE EDIT's sample choice steps through every slot e2sSample.all holds, not only the ones in the DSP: the swap starts with
    the live pattern's samples only, so before, the dial stayed on them and the rest of the library could not be edited. Choosing
    an unloaded slot loads it (the PCM is the file's); a slot whose record is broken is listed too, fails its load without
    stopping the swap and can be deleted on DELETE SAMPLE. Back on the main screen the pattern's own sample comes back."""
    samples = small(range(500, 508))
    whole = bytearray(sampleset.build({int(k): tuple(v) for k, v in samples.items()}))
    at = struct.unpack_from("<I", whole, 16 + 504 * 4)[0]
    whole[at + 8:at + 64] = bytes(range(56))                # the record of 504 is garbage, its header entry is fine
    broken = bytes(whole)
    path = f"KORG/{cardstore.card_folder(bytes(payload))}/Sample/e2sSample.all"

    def rewrite(box):
        volume = fat32.Volume(box.m.mmc.card.medium.data)
        try:
            volume.delete(path)
            volume.write(path, broken)
        finally:
            volume.close()

    def library(box):
        volume = fat32.Volume(bytes(box.m.mmc.card.medium.data))
        try:
            return volume.read(path)
        finally:
            volume.close()

    box = Box(payload, flash, samples, [500], cap=0x40000, record_dsp=True, before_boot=rewrite)
    slot = lambda: box.u32(box.u32(SE_MODEL_PTR) + 0x3FC)
    failed = lambda s: bool(box.u32(spec.STATE + spec.FAILED + 4 * (s >> 5)) >> (s & 31) & 1)
    start = dict(mode=box.state("MODE"), loaded=box.residents())
    box.dev.call(SWITCH_SCREEN, 37, 0)
    box.run(0.5)
    box.dev.press("menu", 0.5)
    steps = []
    for _ in range(8):
        box.dev.turn(1)
        s = slot()
        if s == 504:
            box.until(lambda: failed(504), 3.0)
            steps.append(dict(slot=s, failed=failed(s), loaded=box.resident(s)))
        else:
            loaded = box.until(lambda: box.resident(s), 3.0)
            pcm = loaded and box.dsp_bytes(*box.extent(s)) == wav_pcm(s, FRAMES)
            steps.append(dict(slot=s, loaded=loaded, pcm_equal=pcm))
    walked = [step["slot"] for step in steps] == [501, 502, 503, 504, 505, 506, 507, 500]
    loads = all(step.get("pcm_equal") for step in steps if step["slot"] != 504)
    broken_listed = any(step["slot"] == 504 and step["failed"] and not step["loaded"] for step in steps)
    unchanged = library(box) == broken
    mode_browse = box.state("MODE")
    for _ in range(8):
        if slot() == 504:
            break
        box.dev.turn(-1)
    on_broken = slot() == 504
    screen = box.u32(box.u32(box.m.profile.screens) + 0x20)
    box.dev.call(SE_GO_PAGE, screen, 9)
    box.run(0.5)
    box.tap("menu", 0.5)
    box.tap("menu", 2.0)
    data = library(box)
    expected = bytearray(broken)
    struct.pack_into("<I", expected, 16 + 504 * 4, 0)
    deleted = data == bytes(expected)
    box.to_main()
    back = box.until(lambda: box.resident(500), 3.0)
    ok = (start["mode"] == 1 and walked and loads and broken_listed and unchanged and mode_browse == 1 and on_broken
          and deleted and box.state("MODE") == 1 and back and not box.m.asserts)
    return [entry("sample_edit_lists_and_loads_every_slot_of_the_file", ok,
                  dict(start=start, steps=steps, library_unchanged=unchanged, mode_browsing=mode_browse, on_broken=on_broken,
                       broken_deleted=deleted, mode_after=box.state("MODE"), pattern_sample_back=back, asserts=box.m.asserts))]


def case_slot_anchor(payload, flash):
    """A slot's first load starts at the cluster the start pass over the names kept, also in a file that lies in pieces.

    The card has had its first start before: the folders that start makes take clusters, and after a cluster was given out
    the kept ones no longer count.
    """
    path = f"KORG/{cardstore.card_folder(bytes(payload))}/Sample/e2sSample.all"
    bank = {1: [508], 2: [501], 3: [509], 4: [502]}
    first = Box(payload, flash, small(range(500, 510)), [500], bank=bank, cap=0x40000,
                before_boot=lambda box: sample_seek_cases.fragment(box.m.mmc.card.medium.data, path))
    first.run(6.0)
    card = bytes(first.m.mmc.card.medium.data)

    def same_card(box):
        box.m.mmc.card.medium.data[:] = card

    box = Box(payload, flash, small(range(500, 510)), [500], bank=bank, cap=0x40000, record_dsp=True, before_boot=same_card)
    fat, seeks, open_seek = [0], [], []

    def seek(uc, *_):
        slot = uc.reg_read(box.m.A.UC_ARM_REG_R0)
        open_seek[:] = [slot, box.u32(spec.ANCHOR + slot * 8) == box.u32(spec.HDR + 16 + slot * 4), fat[0]]

    def parsed(*_):
        if open_seek:
            seeks.append(dict(slot=open_seek[0], known=open_seek[1], fat_steps=fat[0] - open_seek[2]))
            open_seek.clear()

    box.m.uc.hook_add(unicorn.UC_HOOK_CODE, lambda *_: fat.__setitem__(0, fat[0] + 1), begin=0xC009C5E4, end=0xC009C5E4)
    box.m.uc.hook_add(unicorn.UC_HOOK_CODE, seek, begin=box.sym["slot_seek"], end=box.sym["slot_seek"])
    box.m.uc.hook_add(unicorn.UC_HOOK_CODE, parsed, begin=spec.FIRMWARE["PARSER"], end=spec.FIRMWARE["PARSER"])
    box.m.uc.ctl_flush_tb()
    rows = []
    for n, (slot,) in bank.items():
        before = len(seeks)
        box.choose(n)
        loaded = box.until(lambda: box.resident(slot), 10.0)
        rows.append(dict(slot=slot, loaded=loaded, pcm_equal=loaded and box.dsp_bytes(*box.extent(slot)) == wav_pcm(slot, FRAMES),
                         seeks=seeks[before:]))
    ok = (all(row["loaded"] and row["pcm_equal"] and row["seeks"] for row in rows)
          and all(s["known"] and s["fat_steps"] == 0 for row in rows for s in row["seeks"]) and not box.m.asserts)
    return [entry("a_slot_is_reached_without_walking_the_cluster_chain", ok, rows)]


def case_full_dsp_switch(payload, flash):
    out = []
    for chain in (False, True):
        box = Box(payload, flash, small(range(500, 504)), [500, 501], bank={1: [502, 503]},
                  cap=0x30000, record_dsp=True)
        box.m.uc.mem_write(box.u32(PATPTR) + 0x805 + 0x330, bytes([1]))
        evictions, boundaries = [], []

        def evicted(uc, *_):
            evictions.append((box.running(), uc.reg_read(box.m.A.UC_ARM_REG_R4)))

        def boundary(uc, *_):
            if box.running() == 0:
                boundaries.append(box.residents())

        box.m.uc.hook_add(unicorn.UC_HOOK_CODE, evicted,
                          begin=box.sym['evict_deleted'], end=box.sym['evict_deleted'])
        box.m.uc.hook_add(unicorn.UC_HOOK_CODE, boundary,
                          begin=box.sym['ss_gate_seq'], end=box.sym['ss_gate_seq'])
        box.m.uc.ctl_flush_tb()
        if chain:
            box.chain(1, 1)
        box.key('play', 0.2)
        if not chain:
            box.choose(1)
        switched = box.until(lambda: box.running() == 1, 6.0)
        loaded = box.until(lambda: all(box.resident(s) for s in (502, 503)), 6.0)
        parts = [box.u16(box.dev.call(spec.FIRMWARE['PART'], i) + 0x34) for i in range(2)]
        kinds = [box.m.uc.mem_read(box.dev.call(spec.FIRMWARE['PART'], i) + 0x39, 1)[0] for i in range(2)]
        pcm = loaded and all(box.dsp_bytes(*box.extent(s)) == wav_pcm(s, FRAMES) for s in (502, 503))
        clean, _ = box.no_overlap()
        ok = (switched and loaded and pcm and clean and parts == [502, 503] and 254 not in kinds
              and len(boundaries) == 1 and boundaries[0] == [500, 501]
              and evictions and all(number == 1 for number, _ in evictions) and not box.m.asserts)
        out.append(entry('a_full_dsp_' + ('chain' if chain else 'selection') + '_switches_then_loads', ok,
                         dict(switched=switched, loaded=loaded, pcm_equal=pcm, parts=parts, kinds=kinds,
                              boundaries=boundaries, evictions=evictions, resident=box.residents(), asserts=box.m.asserts)))
    return out


def case_full_dsp_stopped(payload, flash):
    box = Box(payload, flash, small(range(500, 504)), [500, 501], bank={1: [502, 503]},
              cap=0x30000, record_dsp=True)
    before = box.residents()
    box.choose(1)
    loaded = box.until(lambda: box.running() == 1 and all(box.resident(s) for s in (502, 503)), 6.0)
    parts = [box.u16(box.dev.call(spec.FIRMWARE['PART'], i) + 0x34) for i in range(2)]
    kinds = [box.m.uc.mem_read(box.dev.call(spec.FIRMWARE['PART'], i) + 0x39, 1)[0] for i in range(2)]
    pcm = loaded and all(box.dsp_bytes(*box.extent(s)) == wav_pcm(s, FRAMES) for s in (502, 503))
    clean, _ = box.no_overlap()
    ok = (before == [500, 501] and loaded and parts == [502, 503] and 254 not in kinds and pcm and clean
          and box.residents() == [502, 503] and error_window(box) is None and not box.m.asserts)
    return [entry('a_full_dsp_loads_a_stopped_pattern', ok,
                  dict(before=before, loaded=loaded, parts=parts, kinds=kinds, pcm_equal=pcm,
                       resident=box.residents(), asserts=box.m.asserts))]


def case_full_dsp_voice(payload, flash):
    box = Box(payload, flash, small(range(500, 504)), [500, 501], cap=0x30000, record_dsp=True)
    box.m.send([4, 0, 0, 100, 1])
    box.run(0.1)
    voices = [i for i in range(24) if box.dev.call(spec.FIRMWARE['VOICE_USED'], i)
              and box.u16(spec.FIRMWARE['VOICES'] + i * 0x48 + 0x40) == 550]
    old_pcm = box.dsp_bytes(*box.extent(500))
    box.set_parts(box.u32(PATPTR) + 4, [502, 503])
    for i in range(16):
        part = box.dev.call(spec.FIRMWARE['PART'], i)
        box.m.uc.mem_write(box.u32(part + 8) + 8, struct.pack('<H', 502 + i if i < 2 else 0xFFFF))
        box.dev.call(0xC0099D88, part)
    box.run(0.8)
    pinned = (voices and all(box.dev.call(spec.FIRMWARE['VOICE_USED'], i) for i in voices)
              and box.resident(500) and box.dsp_bytes(*box.extent(500)) == old_pcm)
    for i in voices:
        box.dev.call(0xC0091AD0, spec.FIRMWARE['VOICES'] + i * 0x48)
    loaded = box.until(lambda: all(box.resident(s) for s in (502, 503)), 6.0)
    pcm = loaded and all(box.dsp_bytes(*box.extent(s)) == wav_pcm(s, FRAMES) for s in (502, 503))
    ok = pinned and loaded and pcm and not box.resident(500) and not box.m.asserts
    return [entry('a_full_dsp_keeps_a_voice_sample_until_native_cleanup_then_loads', ok,
                  dict(voices=voices, pinned=bool(pinned), loaded=loaded, pcm_equal=pcm,
                       resident=box.residents(), asserts=box.m.asserts))]


def case_full_dsp_incomplete(payload, flash):
    box = Box(payload, flash, small(range(500, 507)), [500, 501],
              bank={1: [502, 503], 2: [504, 505, 506]}, cap=0x30000, record_dsp=True)
    box.choose(2)
    prepared = box.until(lambda: box.running() == 2 and box.residents() == [504, 505], 6.0)
    box.run(0.3)
    incomplete = not box.resident(506)
    box.key('play', 0.2)
    box.choose(1)
    switched = box.until(lambda: box.running() == 1, 6.0)
    loaded = box.until(lambda: all(box.resident(s) for s in (502, 503)), 6.0)
    pcm = loaded and all(box.dsp_bytes(*box.extent(s)) == wav_pcm(s, FRAMES) for s in (502, 503))
    ok = prepared and incomplete and switched and loaded and pcm and not box.m.asserts
    return [entry('an_incomplete_live_pattern_does_not_starve_a_full_dsp_switch', ok,
                  dict(prepared=prepared, incomplete=incomplete, switched=switched, loaded=loaded,
                       pcm_equal=pcm, resident=box.residents(), asserts=box.m.asserts))]


def case_room_skip(payload, flash):
    """Pattern 1 needs 502 (600000 bytes), 503 (700000 bytes) and 512 beside 500 and 501 of pattern 0, in a budget of 1245184
    bytes. 503 never fits beside 502, even with 500 and 501 gone. 512 and the chosen pattern 2's 513 still fit and must load while
    pattern 1 plays its four bars. Before: the loader retried 503 at every step and nothing after it in the part list, nor the
    target, ever loaded."""
    samples = {**small([500, 501]), 502: ("r502", 300_000), 503: ("r503", 350_000), **small([512, 513], 20_000)}
    box = Box(payload, flash, samples, [500, 501], bank={1: [502, 503, 512], 2: [513]}, cap=0x130000, record_dsp=True)
    box.m.uc.mem_write(BANK + 0x4000 + 37, bytes([3]))           # pattern 1 plays four bars
    box.key("play", 0.2)
    box.choose(1)
    switched = box.until(lambda: box.running() == 1, 10.0)
    for _ in range(20):       # for a moment after a switch the firmware refuses a choice, or takes it and drops it at the switch's end
        box.choose(2)
        box.run(0.1)
        if box.u32(box.u32(PSEL_PTR) + 0x318) == 2:
            break
    chosen = box.u32(box.u32(PSEL_PTR) + 0x318) == 2
    loaded = box.until(lambda: box.resident(512) and box.resident(513), 5.0)
    playing = box.running()
    pcm = loaded and all(box.dsp_bytes(*box.extent(s)) == wav_pcm(s, 20_000) for s in (512, 513))
    clean, _ = box.no_overlap()
    ok = switched and chosen and loaded and playing == 1 and pcm and box.resident(502) and clean and not box.m.asserts
    return [entry("a_sample_without_room_does_not_hold_back_the_others", ok,
                  dict(switched=switched, chosen=chosen, loaded=loaded, playing=playing, pcm_equal=pcm,
                       resident=box.residents(), no_room=box.u32(spec.AUX + spec.AUX_WORDS["A_ROOM"]), asserts=box.m.asserts))]


def case_two_ended(payload, flash):
    """Pattern 0 plays 500 and 501 (80000 bytes each) from the low end of a 1245184-byte budget, pattern 1 needs 502 and 503
    (600000 bytes each). 502 loads while pattern 0 still plays; once 500 and 501 are free, 503 must find one piece of 600000
    bytes beside it. Before: 502 lay right behind 501, leaving 160000 bytes in front of it and 485184 behind, and 503 never
    loaded while pattern 1 played."""
    out = []
    samples = {**small([500, 501]), 502: ("r502", 300_000), 503: ("r503", 300_000)}
    for chain in (False, True):
        box = Box(payload, flash, samples, [500, 501], bank={1: [502, 503]}, cap=0x130000, record_dsp=True)
        if chain:
            box.chain(1, 1)
        box.key("play", 0.2)
        if not chain:
            box.choose(1)
        switched = box.until(lambda: box.running() == 1, 10.0)
        loaded = box.until(lambda: box.resident(502) and box.resident(503), 20.0)
        playing = box.running()
        pcm = loaded and all(box.dsp_bytes(*box.extent(s)) == wav_pcm(s, 300_000) for s in (502, 503))
        clean, rows = box.no_overlap()
        ok = switched and loaded and playing == 1 and pcm and clean and not box.m.asserts
        out.append(entry("a_switch_" + ("chain" if chain else "selection") + "_leaves_the_free_space_in_one_piece", ok,
                         dict(switched=switched, loaded=loaded, playing=playing, pcm_equal=pcm, rows=[hex(a) for r in rows for a in r],
                              resident=box.residents(), no_room=box.u32(spec.AUX + spec.AUX_WORDS["A_ROOM"]), asserts=box.m.asserts)))
    return out


def library_path(box):
    return bytes(box.m.uc.mem_read(spec.STATE + spec.PATH, 128)).split(b"\0")[0].decode("latin1")


def restarted(payload, flash, box, live):
    """A new start of the same card."""
    image = bytes(box.m.mmc.card.medium.data)
    with patch.object(sys.modules[__name__], "card", lambda *_args, **_kwargs: SDCard(MemoryMedium(bytearray(image)))):
        return Box(payload, flash, {}, live)


def case_export_imported_list(payload, flash):
    """IMPORT SAMPLE of a whole .all makes that file the library until the next start, which loads e2sSample.all again. EXPORT ALL
    SAMPLE then copies it over e2sSample.all, also the samples the DSP does not hold. The library's own file stays refused, by
    whatever path the browser opened it, and a canceled copy leaves no half file."""
    import import_preview_cases as preview
    own = sampleset.build({500: ("own", 1000)})
    other = {500: ("foreign", 3000), 600: ("second", 90_000)}
    foreign = sampleset.build(other)
    folder = f"KORG/{cardstore.card_folder(payload)}/Sample"
    default = f"SD:{folder}/e2sSample.all"

    def stored(box):
        volume = fat32.Volume(bytes(box.m.mmc.card.medium.data))
        try:
            return volume.read(f"{folder}/e2sSample.all")
        except fat32.NotFound:
            return None
        finally:
            volume.close()

    def imported(walk):
        box = Box(payload, flash, {500: ("own", 1000)}, [500], extra={"/LISTS/other.all": foreign.hex()})
        box.data_utility("import sample")
        box.tap("menu", 0.6)
        for name in walk:
            preview.goto(box, name)
            box.tap("menu", 0.6)
        box.run(4.0)                  # the last MENU answered "Import All Samples"
        box.to_main()
        return box

    def export(box):
        codes = []
        box.m.uc.hook_add(unicorn.UC_HOOK_CODE, lambda uc, *_: codes.append(uc.reg_read(box.m.A.UC_ARM_REG_R0)),
                          begin=0xC0039FC0, end=0xC0039FC0)
        found = box.data_utility("export all sample")
        box.tap("menu", 3.0)
        box.to_main()
        return found, codes

    out = []
    box = imported(["LISTS", "other.all", "other.all"])
    before = library_path(box), stored(box) == own, box.resident(600)
    found, codes = export(box)
    again = restarted(payload, flash, box, [600])
    loaded = again.until(lambda: again.resident(600), 10.0)
    detail = dict(before=before, found=found, codes=codes, saved=stored(box) == foreign, path=library_path(box), loaded=loaded,
                  owner=box.u32(spec.FILE_OWNER), mode=box.state("MODE"), asserts=box.m.asserts + again.m.asserts)
    out.append(entry("export_all_sample_saves_an_imported_list", before == ("SD:/LISTS/other.all", True, False) and found
                     and codes == [0] and detail["saved"] and detail["path"] == default and loaded and detail["owner"] == 0
                     and detail["mode"] == 1 and not detail["asserts"], detail))

    box = imported(["KORG", cardstore.card_folder(payload), "Sample", "e2sSample.all", "e2sSample.all"])
    path = library_path(box)
    found, codes = export(box)
    detail = dict(path=path, found=found, codes=codes, unchanged=stored(box) == own, asserts=box.m.asserts)
    out.append(entry("export_all_sample_never_copies_a_list_onto_itself", found and codes == [spec.sample_errors.OUR_CODE]
                     and path != default and detail["unchanged"] and not box.m.asserts, detail))

    box = imported(["LISTS", "other.all", "other.all"])

    def cancel(uc, *_):
        uc.mem_write(uc.reg_read(box.m.A.UC_ARM_REG_R0) + 0x19, b"\1")

    at = spec.FIRMWARE["EXPORT_PROGRESS"]
    box.m.uc.hook_add(unicorn.UC_HOOK_CODE, cancel, begin=at, end=at)
    found, codes = export(box)
    again = restarted(payload, flash, box, [500])
    detail = dict(found=found, codes=codes, file=stored(box) is not None, path=library_path(box), owner=box.u32(spec.FILE_OWNER),
                  mode=box.state("MODE"), screen=again.m.screen(), asserts=box.m.asserts + again.m.asserts)
    out.append(entry("a_canceled_export_keeps_the_imported_list_playing", found and codes == [1] and not detail["file"]
                     and detail["path"] == "SD:/LISTS/other.all" and detail["owner"] == 0 and detail["mode"] == 1
                     and detail["screen"] == 1 and not detail["asserts"], detail))
    return out


GROUPS = (case_start, case_small_library, case_long_set, case_gate, case_chain, case_eviction, case_part_change, case_folder_race, case_ui_card_race, case_memory_line, case_cache, case_checksum,
          case_equal, *[(lambda i: lambda payload, flash: flow_task(payload, flash, i))(i) for i in range(len(FLOWS))],
          case_failure_gates, case_prefetch_targets, case_alias_eviction, case_voice_residency, case_store,
          case_file_owner, case_integrity, case_native_dsp, case_native_sample_faults, case_osc_choice, case_osc_after_card_error,
          case_import_menu, case_factory_after_fault, case_bad_journal, case_protection, case_unloaded_names,
          case_name_read_failures, case_import_card_restart, case_import_card_io,
          case_import_header_publication, case_import_journal_publication, case_import_mode,
          case_native_persist_edits, case_native_persist_delete, case_native_persist_captures,
          case_native_persist_capture_failures, case_factory_eviction, case_card_error_keeps_switching,
          case_card_reinserted_then_delete, case_selection_beats_chain,
          case_osc_skips_failed, case_header_points_at_another_slot, case_live_use,
          case_switch_beats_loading, case_slot_anchor, case_a_broken_entry_costs_only_its_slot,
          case_selection_without_room, case_selection_with_room,
          case_full_dsp_switch, case_full_dsp_stopped, case_full_dsp_voice, case_full_dsp_incomplete,
          case_sample_edit_lists_every_slot, case_room_skip, case_two_ended, case_corner_counter, case_value_window,
          case_export_imported_list)


def group_entries(payload, flash, i):
    return GROUPS[i](payload, flash)


def cases_task(i):
    return group_entries(parallel.shared["payload"], parallel.shared["flash"], i)


def cases(payload, flash=None):
    return [e for i in range(len(GROUPS)) for e in group_entries(payload, flash, i)]


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("command", choices=["cases"])
    p.add_argument("--patched", required=True, type=Path)
    p.add_argument("--flash", nargs="*", default=[], type=Path)
    p.add_argument("--group", type=int, action="append")
    a = p.parse_args()
    payload = a.patched.read_bytes()[HEADER:]
    flash = load_flash(a.flash) if a.flash else None
    groups = a.group if a.group else range(len(GROUPS))
    result = [e for i in groups for e in group_entries(payload, flash, i)]
    print(json.dumps(result, indent=1, ensure_ascii=False))
    return 0 if all(e["ok"] for e in result) else 1


if __name__ == "__main__":
    sys.exit(main())
