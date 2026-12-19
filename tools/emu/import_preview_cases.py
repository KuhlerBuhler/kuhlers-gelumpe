# SPDX-License-Identifier: GPL-2.0-only
"""Emulator cases of the pad preview in the IMPORT SAMPLE file browser (tools/patch/script_preview.s).

A card with own samples (sampleset.py, no Korg data) and WAV files in its root. DATA UTILITY > IMPORT SAMPLE, the cursor on
a WAV, the transport stopped: every pad plays that file. The first press loads it into a free user slot (998 down to 500)
and binds it to the pads, later presses restart it; moving the cursor or leaving the browser deletes the slot again. The
pads are red until the file is loaded, blue after. A file longer than five seconds is cut to five seconds. When the DSP is
full the sample swap makes room if it is on; without it the screen says DSP FULL. The pattern, the selected part, the
pad mode and the card stay as they were.

    tools/emu/.venv/bin/python tools/emu/import_preview_cases.py --vsb PATCHED.VSB [--flash FLASH.BIN]
"""

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

import unicorn

import import_slots_cases as slots
import parallel
import sampleset
import swap_cases as c
from dsp_model import DspModel
from machine import load_flash
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.patch import pad_colors, script_hooks  # noqa: E402

PREVIEW = script_hooks.PREVIEW  # the preview's words, in its own slot behind DUG_STATE
STATE, SLOT = 0, 8
IDLE, LOADING, BOUND, FREE = 0, 2, 4, 7
LIST = 0xC0345ECC               # the file browser's list: view at +8, entries from +0x308 to +0x30C
SCREENS = 0xC03404C0            # the screen manager: +0x2C screen, +0x20 screen object (+0x3C its step)
IMPORT_SCREEN = 39
LEDS = 0xC0345A1C               # the LED manager: the value of LED n at +0x4E + 8 * n
PAD_RED, PAD_BLUE = 0x2C, 0x2D  # pad n: red LED 0x2C + 2n, blue LED 0x2D + 2n
PADS_REFRESH = 0xC00892D4       # (LED manager, force): sends every pad LED again
PAD_MODES = 0xC0044C00          # the pad mode object: the mode at +0x308
SET_PAD_MODE = 0xC0060A70       # (pad mode object, mode)
PREVIEW_MODE = 13               # the pad mode of SAMPLE EDIT, which the preview uses while it plays
SELECTION, SELECT = 0xC0348880, 0xC0044E14   # [SELECTION] + 0x14 = the selected part; SELECT(selection, part)
PLAY = 0xC0044874               # (pad, on, velocity, 1): the note the pads play
TRANSPORT = 0xC0030D28          # the transport object: +0x308 is 1 while the sequencer plays
DSP_END = 0x1C65EC0
SLOT_FIRST = 998
MODES = (3, 4, 5, 6, 7, 0, 2, 9)
SHORT, LONG = 20000, 300000     # frames of 48 kHz mono: 0.4 s and 6.25 s
FIVE_SECONDS = 48000 * 5 * 2    # bytes of the cut long file
PINK_PADS = pad_colors.PINK | pad_colors.RED << 4 | 1 << 8   # PAD COLOR PINK, SELECT COLOR RED, as the BLECH menu stores them
NAMES = 0xC047B080              # the slot records, 0x20 each
KILL = 0x2000                   # EXIT held at power-on: the swap stays off (tools/patch/sample_swap.py KILL)


def has_hooks(payload):
    """True when the swap carries the preview's entry (CODE1 + 4) and the runtime the preview's text."""
    if not c.has_hooks(payload):
        return False
    vector = struct.unpack_from("<I", payload, c.spec.CODE1 + 4 - c.IMAGE)[0]
    return c.spec.CODE1 <= vector < c.spec.CODE1_END and b"DSP FULL\0" in payload


def entry(name, ok, detail):
    return {"id": f"preview:{name}", "ok": bool(ok), "detail": str(detail)}


def files():
    return {"/a1.wav": c.plain_wav(SHORT).hex(), "/b2.wav": c.plain_wav(SHORT).hex(), "/c3.wav": c.plain_wav(LONG).hex()}


def boot(payload, flash, **kw):
    return c.Box(payload, flash, c.small(range(500, 506)), [500, 501], extra=files(), **kw)


def word(box, offset):
    return box.u32(PREVIEW + offset)


def state(box):
    return word(box, STATE)


def pad(box, n, velocity=100):
    box.m.send([4, n, 0, velocity, 1])
    box.run(0.05)


def release(box, n):
    box.m.send([4, n, 0, 0, 0])
    box.run(0.1)


def names(box):
    out = []
    for p in range(box.u32(LIST + 0x308), box.u32(LIST + 0x30C), 4):
        raw = bytes(box.m.uc.mem_read(box.u32(box.u32(p) + 8), 40))
        out.append(raw.split(b"\0")[0].decode("latin-1"))
    return out


def cursor(box):
    return box.u32(box.u32(LIST + 8) + 0x364)


def goto(box, name):
    box.dev.turn(names(box).index(name) - cursor(box), 0.6)
    box.run(0.3)
    return names(box)[cursor(box)] == name


def browser(box, name="a1.wav"):
    box.data_utility("import sample")
    box.tap("menu", 1.0)
    return box.m.screen() == IMPORT_SCREEN and goto(box, name)


def step(box):
    return box.u32(box.u32(SCREENS) + 0x20) and box.u32(box.u32(box.u32(SCREENS) + 0x20) + 0x3C)


def leds(box):
    base = box.u32(LEDS) + 0x4E
    red = [box.m.uc.mem_read(base + 8 * (PAD_RED + 2 * n), 1)[0] for n in range(16)]
    blue = [box.m.uc.mem_read(base + 8 * (PAD_BLUE + 2 * n), 1)[0] for n in range(16)]
    return red, blue


def all_red(box):
    red, blue = leds(box)
    return all(v == 255 for v in red) and not any(blue)


def all_blue(box):
    red, blue = leds(box)
    return all(v == 255 for v in blue) and not any(red)


def pad_mode(box):
    return box.u32(box.dev.call(PAD_MODES) + 0x308)


def part(box):
    return box.m.uc.mem_read(box.u32(SELECTION) + 0x14, 1)[0]


def pattern(box):
    return bytes(box.m.uc.mem_read(box.u32(c.PATPTR) + 4, 0x4000))


def card_hash(box):
    return hashlib.sha256(bytes(box.m.mmc.card.medium.data)).hexdigest()


def notes(box):
    """Every note-on the pads play from now on (a list that grows)."""
    seen = []

    def at(uc, *_):
        if uc.reg_read(box.m.A.UC_ARM_REG_R1):
            seen.append(uc.reg_read(box.m.A.UC_ARM_REG_R0))
    box.m.uc.hook_add(unicorn.UC_HOOK_CODE, at, begin=PLAY, end=PLAY)
    box.m.uc.ctl_flush_tb()
    return seen


def bound(box, limit=5.0):
    return box.until(lambda: state(box) == BOUND, limit)


def unloaded(box, limit=3.0):
    return box.until(lambda: state(box) == IDLE and not box.resident(SLOT_FIRST), limit)


def length(box):
    return box.extent(SLOT_FIRST)[1] if box.resident(SLOT_FIRST) else None


# ------------------------------------------------------------------ the flow on one file
def case_flow(payload, flash):
    box = boot(payload, flash, record_dsp=True)
    dsp = DspModel.attach(box.m)
    box.dev.call(SELECT, box.u32(SELECTION), 5)
    box.run(0.3)
    before = dict(part=part(box), mode=pad_mode(box), pattern=pattern(box), card=card_hash(box), res=box.residents())
    opened = browser(box)
    box.run(0.3)
    first_leds = leds(box)
    red_first = all_red(box)
    played = notes(box)
    pad(box, 3)
    loaded = bound(box)
    box.run(0.2)
    slot = word(box, SLOT)
    during = dict(mode=pad_mode(box), blue=all_blue(box), resident=box.resident(SLOT_FIRST),
                  voices=sorted({dsp.voice(v)["part"] for v in dsp.voices()}), notes=len(played))
    release(box, 3)
    box.run(0.3)
    pad(box, 7, 90)
    box.run(0.1)
    restarted = len(played) == during["notes"] + 1 and state(box) == BOUND
    restart_notes = len(played)
    release(box, 7)
    moved = goto(box, "b2.wav")
    gone = unloaded(box)
    box.run(0.2)
    after_move = dict(part=part(box), mode=pad_mode(box), red=all_red(box), res=box.residents())
    goto(box, "c3.wav")
    pad(box, 0)
    long_bound = bound(box, 8.0)
    cut = length(box)
    release(box, 0)
    goto(box, "a1.wav")
    unloaded(box)
    box.tap("menu", 1.0)
    korg_menu = step(box) == 1 and state(box) == IDLE and not box.resident(SLOT_FIRST)
    box.tap("exit", 0.6)
    browser(box)
    pad(box, 2)
    bound(box)
    release(box, 2)
    box.tap("exit", 1.0)
    left = unloaded(box) and box.m.screen() != IMPORT_SCREEN
    end = dict(part=part(box), mode=pad_mode(box), pattern=pattern(box), card=card_hash(box), res=box.residents())
    return [entry("browser_opens", opened, f"screen {box.m.screen()}, entries {names(box) if opened else '-'}"),
            entry("pads_red_before_load", red_first, first_leds),
            entry("pad_loads_and_plays", loaded and slot == SLOT_FIRST and during["resident"] and during["notes"] >= 1
                  and during["voices"], f"slot {slot}, {during}"),
            entry("pads_blue_when_loaded", during["blue"], during),
            entry("preview_pad_mode_while_bound", during["mode"] == PREVIEW_MODE, during["mode"]),
            entry("press_restarts", restarted, f"{restart_notes} notes after {during['notes']}"),
            entry("cursor_move_unloads", moved and gone, f"moved {moved}, unloaded {gone}"),
            entry("pads_red_again", after_move["red"], after_move),
            entry("selection_restored", after_move["part"] == before["part"] == 5 and end["part"] == 5,
                  f"before {before['part']}, after the move {after_move['part']}, at the end {end['part']}"),
            entry("pad_mode_restored", after_move["mode"] == before["mode"] == end["mode"],
                  f"before {before['mode']}, after the move {after_move['mode']}, at the end {end['mode']}"),
            entry("five_seconds", long_bound and cut == FIVE_SECONDS, f"{LONG} frames load as {cut} bytes"),
            entry("korg_keys_unchanged", korg_menu, f"MENU on the file opens the destination selector: {korg_menu}"),
            entry("exit_unloads", left, f"screen {box.m.screen()}, state {state(box)}"),
            entry("pattern_untouched", end["pattern"] == before["pattern"], "the live pattern is byte for byte the same"),
            entry("resident_samples_kept", end["res"] == before["res"] == after_move["res"],
                  f"before {before['res']}, after {end['res']}"),
            entry("card_untouched", end["card"] == before["card"], "the card image is byte for byte the same"),
            entry("no_assertion", not box.m.asserts, box.m.asserts)]


# ------------------------------------------------------------------ every pad mode
def case_modes(payload, flash):
    box = boot(payload, flash)
    opened = browser(box)
    out = []
    for mode in MODES:
        box.dev.call(SET_PAD_MODE, box.dev.call(PAD_MODES), mode)
        box.run(0.3)
        set_to = pad_mode(box)
        pad(box, 4)
        taken = bound(box) and pad_mode(box) == PREVIEW_MODE
        release(box, 4)
        goto(box, "b2.wav")
        gone = unloaded(box)
        restored = pad_mode(box)
        goto(box, "a1.wav")
        out.append(entry(f"pads_taken_mode_{mode}", opened and set_to == mode and taken and gone and restored == mode,
                         f"mode {set_to}, bound {taken}, unloaded {gone}, mode after {restored}"))
    out.append(entry("modes_no_assertion", not box.m.asserts, box.m.asserts))
    return out


# ------------------------------------------------------------------ only at STOP
def transport(box):
    return box.u32(box.dev.call(TRANSPORT) + 0x308)


def case_sequencer(payload, flash):
    """Korg keeps the sequencer out of the browser: DATA UTILITY does not open while it plays and PLAY does nothing in the
    browser. The preview still checks the transport word itself; set by hand, the pads stay with the firmware."""
    box = boot(payload, flash)
    box.key("play", 0.3)
    playing = transport(box) == 1
    blocked = not box.data_utility("import sample") or box.m.screen() != IMPORT_SCREEN
    box.key("stop", 0.5)
    box.to_main()
    opened = browser(box)
    box.key("play", 0.3)
    no_play = transport(box) == 0
    box.m.uc.mem_write(box.dev.call(TRANSPORT) + 0x308, struct.pack("<I", 1))
    box.run(0.2)
    red_off = not all_red(box)
    pad(box, 1)
    box.run(1.0)
    quiet = state(box) == IDLE and not box.resident(SLOT_FIRST)
    release(box, 1)
    box.m.uc.mem_write(box.dev.call(TRANSPORT) + 0x308, struct.pack("<I", 0))
    box.run(0.2)
    pad(box, 1)
    after = bound(box)
    release(box, 1)
    return [entry("browser_only_at_stop", playing and blocked and opened and no_play,
                  f"playing {playing}, DATA UTILITY blocked {blocked}, PLAY in the browser ignored {no_play}"),
            entry("sequencer_running_no_preview", quiet and red_off, f"state {state(box)}, pads not red {red_off}"),
            entry("stop_then_preview", after, f"state {state(box)}"),
            entry("sequencer_no_assertion", not box.m.asserts, box.m.asserts)]


# ------------------------------------------------------------------ other formats, broken files, fast hands, no card
def case_robust(payload, flash):
    extra = {"/a1.wav": c.plain_wav(SHORT).hex(), "/b2.wav": c.plain_wav(SHORT).hex(), "/bad.wav": (b"RIFF" + bytes(60)).hex(),
             "/d24.wav": sampleset.wav(1, "d24", LONG, kind="pcm24").hex(),
             "/st.wav": sampleset.wav(2, "st", LONG, kind="stereo16").hex()}
    box = c.Box(payload, flash, c.small(range(500, 506)), [500, 501], extra=extra)
    before = dict(part=part(box), mode=pad_mode(box), res=box.residents())
    opened = browser(box)
    out = []
    for name, want in (("d24.wav", FIVE_SECONDS), ("st.wav", 2 * FIVE_SECONDS)):
        goto(box, name)
        pad(box, 0)
        ok = bound(box, 8.0)
        got = length(box)
        release(box, 0)
        out.append(entry(f"five_seconds_{name[:-4]}", opened and ok and got == want, f"{name}: {LONG} frames load as {got} bytes"))
    goto(box, "bad.wav")
    unloaded(box)
    pad(box, 0)
    box.run(1.5)
    release(box, 0)
    out.append(entry("broken_file_loads_nothing", state(box) == IDLE and not box.resident(SLOT_FIRST) and not box.m.asserts,
                     f"state {state(box)}, 998 resident {box.resident(SLOT_FIRST)}"))
    goto(box, "a1.wav")
    for i in range(12):
        pad(box, i % 16)
        box.dev.turn(1 if i % 2 == 0 else -1, 0.03)
        release(box, i % 16)
    goto(box, "b2.wav")
    settled = unloaded(box, 5.0)
    box.run(0.3)
    out.append(entry("fast_turns_and_presses", settled and part(box) == before["part"] and pad_mode(box) == before["mode"]
                     and box.residents() == before["res"] and not box.m.asserts,
                     f"state {state(box)}, part {part(box)}, mode {pad_mode(box)}, in the DSP {box.residents()}"))
    goto(box, "a1.wav")
    box.m.eject_card()
    box.run(0.5)
    pad(box, 0)
    box.run(1.5)
    release(box, 0)
    box.tap("exit", 1.0)
    out.append(entry("card_removed", unloaded(box) and not box.m.asserts,
                     f"state {state(box)}, 998 resident {box.resident(SLOT_FIRST)}, asserts {box.m.asserts}"))
    return out


# ------------------------------------------------------------------ a full DSP
def full_dsp(box):
    box.m.uc.mem_write(c.CURSOR, struct.pack("<I", DSP_END - 0x400))


def case_swap_evicts(payload, flash):
    """Swap on (a small budget), pattern 1 live: 502 and at least one of pattern 0's 500 and 501 are in the DSP, and no part
    uses those. (502 packs at the low end of the tight budget and may move 500 out for that.) The DSP is full, so the
    preview's 120000 bytes go where the swap makes room; 502 of the live pattern stays."""
    box = c.Box(payload, flash, c.small(range(500, 506)), [500, 501], bank={1: [502]}, cap=0x40000,
                extra={"/a1.wav": c.plain_wav(60000).hex()})
    box.choose(1)
    switched = box.until(lambda: box.running() == 1, 15.0)
    box.run(1.0)
    before = box.residents()
    opened = browser(box)
    full_dsp(box)
    pad(box, 6)
    loaded = bound(box)
    during = box.residents()
    release(box, 6)
    box.tap("exit", 1.0)
    gone = unloaded(box)
    box.to_main()
    box.choose(0)
    back = box.until(lambda: box.running() == 0 and {500, 501} <= set(box.residents()), 15.0)
    return [entry("swap_on_makes_room", box.state("MODE") == 1 and switched and opened and loaded and 502 in before
                  and bool({500, 501} & set(before)) and set(before) <= {500, 501, 502}
                  and 502 in during and SLOT_FIRST in during and len(during) < len(before) + 1,
                  f"swap mode {box.state('MODE')}, before {before}, while bound {during}"),
            entry("swap_on_exit_unloads", gone, f"state {state(box)}"),
            entry("swap_on_moved_out_come_back", back, f"pattern {box.running()}, in the DSP {box.residents()}"),
            entry("swap_no_assertion", not box.m.asserts, box.m.asserts)]


def case_swap_wakes(payload, flash):
    """The swap starts on for every library (MODE 1), pattern 1 live. The DSP is full, so the preview makes the swap move
    500 and 501 out; back on pattern 0 the swap loads them again."""
    box = c.Box(payload, flash, c.small(range(500, 506)), [500, 501], bank={1: [502]},
                extra={"/a1.wav": c.plain_wav(60000).hex()})
    at_start = box.state("MODE")
    box.choose(1)
    switched = box.until(lambda: box.running() == 1, 15.0)
    box.run(1.0)
    before = box.residents()
    box.m.uc.mem_write(c.symbols(box.payload)["ss_cap"], struct.pack("<I", 0x40000))
    opened = browser(box)
    full_dsp(box)
    pad(box, 6)
    loaded = bound(box)
    during = box.residents()
    release(box, 6)
    box.tap("exit", 1.0)
    gone = unloaded(box)
    box.to_main()
    box.choose(0)
    back = box.until(lambda: box.running() == 0 and {500, 501} <= set(box.residents()), 15.0)
    return [entry("swap_wakes_and_makes_room", at_start == 1 and box.state("MODE") == 1 and switched and opened and loaded
                  and 502 in during and SLOT_FIRST in during and not {500, 501} <= set(during),
                  f"swap mode {at_start} then {box.state('MODE')}, before {before}, while bound {during}"),
            entry("swap_wakes_exit_unloads", gone, f"state {state(box)}"),
            entry("moved_out_come_back", back, f"pattern {box.running()}, in the DSP {box.residents()}"),
            entry("swap_wakes_no_assertion", not box.m.asserts, box.m.asserts)]


def dsp_full_seen(box, n):
    at = c.IMAGE + box.payload.find(b"DSP FULL\0")
    reads = []
    box.m.uc.hook_add(unicorn.UC_HOOK_MEM_READ, lambda *_: reads.append(1), begin=at, end=at + 8)
    full_dsp(box)
    before = box.residents()
    pad(box, n)
    box.until(lambda: bool(reads), 3.0)
    box.run(0.3)
    release(box, n)
    return len(reads), before


def case_dsp_full(payload, flash):
    """DSP FULL only when every sample in the DSP belongs to the live pattern. With EXIT held at power-on the script runtime
    is off, so the preview does nothing at all."""
    box = c.Box(payload, flash, c.small(range(500, 506)), [500, 501], extra=files(), held=KILL)
    box.run(1.0)
    out = [entry("exit_held_preview_off", box.state("MODE") == 0 and state(box) > FREE and not box.resident(SLOT_FIRST),
                 f"swap mode {box.state('MODE')}, preview state {state(box):#x} (above {FREE}: never started)")]
    box = c.Box(payload, flash, c.small(range(500, 502)), [500, 501], cap=0x40000,
                extra={"/a1.wav": c.plain_wav(LONG).hex()})
    opened = browser(box)
    reads, before = dsp_full_seen(box, 9)
    out += [entry("dsp_full_all_live", opened and reads >= 8 and box.residents() == before and not box.resident(SLOT_FIRST),
                  f"swap mode {box.state('MODE')}, text bytes read {reads}, in the DSP {box.residents()}"),
            entry("dsp_full_no_assertion", not box.m.asserts, box.m.asserts)]
    return out


# ------------------------------------------------------------------ loading starts on a press, a move cancels it
def case_cancel(payload, flash):
    box = boot(payload, flash)
    before = dict(res=box.residents(), cursor=box.u32(c.CURSOR))
    opened = browser(box)
    seen = []
    for name in ("b2.wav", "c3.wav", "a1.wav", "c3.wav"):
        goto(box, name)
        box.run(0.5)
        seen.append((state(box), box.resident(SLOT_FIRST)))
    no_press = all(s == IDLE and not r for s, r in seen)
    pad(box, 0)
    started = box.until(lambda: state(box) == LOADING, 1.0)
    box.run(0.2)
    box.dev.turn(-1, 0.02)
    ticks = 0
    while state(box) == LOADING and ticks < 100:
        box.run(0.02)
        ticks += 1
    release(box, 0)
    gone = unloaded(box)
    box.run(0.3)
    return [entry("cursor_alone_loads_nothing", opened and no_press, f"(state, 998 resident) per file {seen}"),
            entry("move_cancels_load", started and ticks * 0.02 < 0.5 and gone,
                  f"load ended {ticks * 0.02:.2f} s after the move, unloaded {gone}"),
            entry("cancel_frees_room", box.residents() == before["res"] and box.u32(c.CURSOR) == before["cursor"]
                  and all_red(box), f"in the DSP {box.residents()}, cursor {box.u32(c.CURSOR):#x} was {before['cursor']:#x}"),
            entry("cancel_no_assertion", not box.m.asserts, box.m.asserts)]


# ------------------------------------------------------------------ the pad LEDs after the browser, factory slots
def pad_leds(box):
    """What the panel got last for the 32 pad LEDs, the manager's two tables and the pad colours' sent cache."""
    sent = bytes(box.m.uc.mem_read(pad_colors.STATE + pad_colors.S_SENT, 32))
    return dict(panel=[box.m.leds.get(PAD_RED + i, 0) for i in range(32)], manager=leds(box), sent=sent)


def leave(box, with_preview):
    """DATA UTILITY > IMPORT SAMPLE and back to the main screen, with or without a press on a pad in between."""
    shown = None
    if with_preview:
        browser(box)
        pad(box, 3)
        bound(box)
        shown = pad_leds(box)["panel"]
        release(box, 3)
        goto(box, "b2.wav")
        pad(box, 4)
        bound(box)
        release(box, 4)
    else:
        box.data_utility("import sample")
        box.tap("menu", 1.0)
    box.to_main()
    box.run(0.5)
    return dict(pad_leds(box), shown=shown)


def case_leds_restored(payload, flash):
    out = []
    for label, word in (("default", None), ("pink", PINK_PADS)):
        ends = {}
        for with_preview in (False, True):
            box = boot(payload, flash)
            if word is not None:
                box.m.uc.mem_write(pad_colors.PC_SETTING, struct.pack("<I", word))
                box.dev.call(PADS_REFRESH, box.u32(LEDS), 1)
                box.run(0.3)
            ends[with_preview] = leave(box, with_preview)
            ends[with_preview]["screen"] = box.m.screen()
            pad(box, 5)
            ends[with_preview]["pressed"] = pad_leds(box)["panel"]
            release(box, 5)
            ends[with_preview]["asserts"] = list(box.m.asserts)
        plain, previewed = ends[False], ends[True]
        shown = previewed.pop("shown")
        plain.pop("shown")
        out.append(entry(f"leds_restored_{label}", plain == previewed and not plain["asserts"] and shown != previewed["panel"],
                         f"without {plain['panel']}, with {previewed['panel']}, loaded file showed {shown}, "
                         f"screens {plain['screen']}/{previewed['screen']}"))
    return out


def factory_table(box):
    """The slot records of the factory slots (index 0 to 498). The preview's slot 998 is not in it: Korg's delete leaves
    the name of the file in that record, and PV_NAME reads the slot as empty."""
    return bytes(box.m.uc.mem_read(NAMES, 0x20 * 499))


def record_table(box):
    """All slot records but the preview's slot 998."""
    return bytes(box.m.uc.mem_read(NAMES, 0x20 * SLOT_FIRST))


def case_factory_slots(payload, flash):
    if not slots.has_hooks(payload):
        return [entry("factory_slots_skipped", True, "this build does not import onto factory slots")]
    low = slots.lowest(payload)
    ends = {}
    for with_preview in (False, True):
        box = boot(payload, flash)
        start = factory_table(box)
        names_before = slots.name_of(box.dev, low - 1)
        if with_preview:
            browser(box)
            pad(box, 3)
            bound(box)
            during = factory_table(box)
            release(box, 3)
            box.tap("exit", 1.0)
        browser(box)
        box.tap("menu", 1.0)
        reached = slots.step_to(box.dev, low)
        box.tap("menu", 1.0)
        box.until(lambda: slots.name_of(box.dev, low - 1) == "a1", 20.0)
        box.run(3.0)
        ends[with_preview] = dict(reached=reached, name=slots.name_of(box.dev, low - 1), before=names_before,
                                  table=record_table(box), card=card_hash(box), res=box.residents(),
                                  pattern=pattern(box), state=state(box), slot_free=not box.resident(SLOT_FIRST),
                                  factory_kept=start == during if with_preview else True,
                                  asserts=list(box.m.asserts))
    plain, previewed = ends[False], ends[True]
    return [entry("factory_slots_untouched_while_bound", previewed["factory_kept"], "the factory slot records while a file is loaded"),
            entry("import_on_factory_slot", plain["reached"] and plain["name"] == previewed["name"] == "a1" != plain["before"],
                  f"slot {low}: {plain['before']!r} before, {plain['name']!r} without, {previewed['name']!r} after a preview"),
            entry("import_after_preview_same", all(plain[k] == previewed[k] for k in ("table", "card", "res", "pattern")),
                  {k: plain[k] == previewed[k] for k in ("table", "card", "res", "pattern")}),
            entry("preview_slot_free_after_import", previewed["slot_free"] and previewed["state"] == IDLE, previewed["state"]),
            entry("factory_no_assertion", not plain["asserts"] and not previewed["asserts"], plain["asserts"] + previewed["asserts"])]


GROUPS = (case_flow, case_modes, case_sequencer, case_robust, case_swap_evicts, case_dsp_full, case_swap_wakes, case_cancel,
          case_leds_restored, case_factory_slots)


def group_entries(payload, flash, i):
    return GROUPS[i](payload, flash)


def cases_task(i):
    """group_entries in a worker (parallel.py)."""
    return group_entries(parallel.shared["payload"], parallel.shared["flash"], i)


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--vsb", required=True, type=Path)
    p.add_argument("--flash", type=Path)
    p.add_argument("--group", type=int, action="append")
    a = p.parse_args()
    payload = a.vsb.read_bytes()[c.HEADER:]
    flash = load_flash(a.flash) if a.flash else None
    if not has_hooks(payload):
        raise SystemExit("this copy does not have the import preview")
    out = [e for i in (a.group or range(len(GROUPS))) for e in group_entries(payload, flash, i)]
    print(json.dumps(out, indent=1))
    sys.exit(0 if all(e["ok"] for e in out) else 1)


if __name__ == "__main__":
    main()
