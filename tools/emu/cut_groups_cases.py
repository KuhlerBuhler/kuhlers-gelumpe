# SPDX-License-Identifier: GPL-2.0-only
"""Emulator cases of CUT GROUPS (tools/patch/script_cut.s, docs/messungen/2026-12-07-cut-gruppen.md): per part CUT and CUT BY,
1 to 16 or OFF, in bytes 46 and 47 of the part's block in the pattern. A note of a part with CUT n releases every other part
whose CUT BY is n: from a step, a pad and Gate Arp alike. OFF changes nothing, a note of the cut part on the same step still
sounds, a part does not cut itself. The pages CUT and CUT BY sit behind the Part menu's last page, show the selected part and
go into the pattern, which keeps them through WRITE, another pattern and a new power-on.

    tools/emu/.venv/bin/python tools/emu/cut_groups_cases.py --vsb PATCHED.VSB [--flash FLASH.BIN] [--only N]
"""
import argparse
import json
import struct
import sys
from pathlib import Path

ROOT = Path(getattr(sys, "_MEIPASS", "") or Path(__file__).resolve().parents[2])
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "patch"))
sys.path.insert(0, str(Path(__file__).parent))

import lifetime
import menu_cases as mc
import parallel
import pswitch_cases as ps
import synthaddr
import unicorn
from dsp_model import DspModel
from machine import load_flash

IMAGE = 0xC0000000
NOTE_ON = 0xC005AD44            # (part, source, note, velocity), the site of the hook (synth from data/synth-map/cut-groups.json)
RELEASE = 0xC00917F8            # the release of a whole part the hook calls
PATPTR = 0xC033E6A4             # the pattern object; its block from +4
HW_PART = 0xC06B2428            # the selected part
PART_BASE, PART_STRIDE, STEP_AT, STEP_SIZE = 0x800, 0x330, 0x30, 12
CUT, CUT_BY = 46, 47
PART_SCREEN, STEP_EDIT, PATTERN_WRITE = 7, 19, 18
PART_LAST = 7                   # the Part menu's last page; its counter index is 15 + 7 + 1 with SYNC GROUP
LEVEL_CUT = 13
TAP_PLAY, STOP, GATE_ARP, WRITE = 0x02, 0x01, 0x04, 0x0E


def has_hooks(payload):
    """True when NOTE_ON starts with a branch into the runtime (the hook cut_note_on)."""
    at = (synthaddr.tr(NOTE_ON) if synthaddr.is_synth(payload) else NOTE_ON) - IMAGE
    return struct.unpack_from("<I", payload, at)[0] >> 24 == 0xEA


def entry(name, ok, detail):
    return {"id": f"cutgroups:{name}", "ok": bool(ok), "detail": str(detail)}


class Rig:
    """A booted device with the DSP model, a count of the part releases and the times of NOTE_ON."""

    def __init__(self, payload, flash=None, held=0):
        self.box = ps.Box(payload, flash, held=held, card=False, dsp=True)
        self.dev, self.m = self.box.dev, self.box.m
        self.dsp = DspModel.attach(self.m)
        self.releases, self.notes = [], []
        uc = self.m.uc
        uc.hook_add(unicorn.UC_HOOK_CODE, lambda u, a, s, d: self.releases.append(self.ms()),
                    begin=self.dev.a(RELEASE), end=self.dev.a(RELEASE))
        uc.hook_add(unicorn.UC_HOOK_CODE, lambda u, a, s, d: self.notes.append((self.ms(), u.reg_read(unicorn.arm_const.UC_ARM_REG_R0))),
                    begin=self.dev.a(NOTE_ON), end=self.dev.a(NOTE_ON))
        uc.ctl_flush_tb()

    def ms(self):
        return self.m.time_ns / 1e6

    def run(self, seconds):
        self.box.dev.run(seconds)

    def part_at(self, part, offset):
        return self.dev.u32(PATPTR) + 4 + PART_BASE + PART_STRIDE * part + offset

    def cut(self, part, cut, by):
        self.m.uc.mem_write(self.part_at(part, CUT), bytes([cut, by]))

    def steps(self, parts, gate=48):
        """parts: {part: {step: note}}; every other step of every part off."""
        base = self.dev.u32(PATPTR) + 4
        self.m.uc.mem_write(base + 37, bytes([0]))
        for p in range(16):
            for s in range(64):
                notes = parts.get(p, {})
                on = s in notes
                self.m.uc.mem_write(base + PART_BASE + p * PART_STRIDE + STEP_AT + s * STEP_SIZE,
                                    bytes([1 if on else 0, gate, 100, 1 if on else 0, notes.get(s, 0) + 1 if on else 0, 0, 0, 0]))

    def tie(self, part, steps):
        """The first of `steps` starts a note held through the others (gate 127, trigger 0 behind the first)."""
        for i, s in enumerate(steps):
            self.m.uc.mem_write(self.part_at(part, STEP_AT + STEP_SIZE * s + 1), bytes([127, 100, 1 if i == 0 else 0]))

    def pad(self, number, down, velocity=100):
        self.m.send([4, number, 0, velocity if down else 0, 1 if down else 0])

    def sounding(self, part):
        return sorted(v for v, (owner, _) in self.dsp.voices().items() if owner == part)

    def gates_on(self, part, since):
        return [round(t - since, 2) for t, _, owner, on in self.dsp.gates if owner == part and on and t >= since]


def scene(payload, flash, kind, cuts, held=0):
    """Part 2 holds a note (its pad, or for Gate Arp a long tied note of the sequencer), part 3 holds its pad too; then part 1
    plays from a step, its pad or Gate Arp. cuts: {part: (CUT, CUT BY)}. -> what sounds before and 60 ms after part 1's first note."""
    r = Rig(payload, flash, held=held)
    for part, (cut, by) in cuts.items():
        r.cut(part, cut, by)
    if kind == "gate_arp":
        r.steps({1: {s: 40 for s in range(16)}})
        r.tie(1, range(16))
        r.dev.press(GATE_ARP, 0.3)
        r.dev.press(TAP_PLAY, 0.0)
        r.run(0.3)
    else:
        r.steps({0: {0: 36, 8: 36}} if kind == "step" else {})
        r.pad(1, True)
        r.pad(2, True)
        r.run(0.3)
    before = (r.sounding(1), r.sounding(2))
    t0 = r.ms()
    if kind == "step":
        r.dev.press(TAP_PLAY, 0.0)
    elif kind == "pad":
        r.pad(0, True)
    else:
        r.m.send([0, 0x22, 1, 0, 0])
        r.m.send([5, 0x01, 0x00, 0x01, 0x00])
    for _ in range(60):
        r.run(0.01)
        if any(n[0] >= t0 and n[1] == 0 for n in r.notes):
            break
    first = next((t for t, part in r.notes if t >= t0 and part == 0), None)
    r.run(0.06)
    after = (r.sounding(1), r.sounding(2))
    return {"before": before, "after": after, "part1_note": first is not None, "releases": len([t for t in r.releases if t >= t0]),
            "asserts": len(r.m.asserts)}


def case_play(payload, flash):
    """Step, pad and Gate Arp: part 1 CUT 1 releases part 2 (CUT BY 1), part 3 (CUT BY 2) keeps sounding."""
    out = []
    for kind in ("step", "pad", "gate_arp"):
        got = scene(payload, flash, kind, {0: (1, 0), 1: (0, 1), 2: (0, 2)})
        ok = (got["part1_note"] and got["before"][0] and not got["after"][0] and got["releases"] >= 1 and not got["asserts"]
              and (kind == "gate_arp" or got["after"][1]))
        out.append(entry(f"{kind}_cuts", ok, f"part 2 and 3 sounding before {got['before']}, after part 1's note {got['after']}, "
                                             f"releases {got['releases']}"))
    return out


def case_off(payload, flash):
    """All OFF: no release, part 2 sounds on as on the firmware alone (EXIT held at power-on, the runtime not armed); a part with
    CUT 1 and CUT BY 1 does not cut itself, and a CUT that no part is cut by releases nothing."""
    out = []
    for kind in ("step", "pad"):
        armed = scene(payload, flash, kind, {})
        alone = scene(payload, flash, kind, {}, held=mc.KILL)
        ok = (armed["after"] == alone["after"] and armed["before"] == alone["before"] and armed["after"][0]
              and armed["releases"] == 0 and alone["releases"] == 0 and not armed["asserts"])
        out.append(entry(f"off_{kind}_is_firmware", ok, f"armed {armed['before']} -> {armed['after']}, firmware alone "
                                                      f"{alone['before']} -> {alone['after']}, releases {armed['releases']}"))
    own = scene(payload, flash, "pad", {0: (1, 1)})
    out.append(entry("part_does_not_cut_itself", own["releases"] == 0 and own["after"][0] and not own["asserts"],
                     f"part 1 CUT 1, CUT BY 1: releases {own['releases']}, part 2 {own['after'][0]}"))
    nobody = scene(payload, flash, "pad", {0: (3, 0), 1: (0, 1)})
    out.append(entry("other_group_keeps", nobody["releases"] == 0 and nobody["after"][0] and not nobody["asserts"],
                     f"part 1 CUT 3, part 2 CUT BY 1: releases {nobody['releases']}, part 2 {nobody['after'][0]}"))
    return out


def case_same_step(payload, flash):
    """Both parts on steps 1 and 5: the cut part's own note on the same step sounds, in either order of the parts."""
    out = []
    for source, target in ((0, 1), (1, 0)):
        r = Rig(payload, flash)
        r.cut(source, 1, 0)
        r.cut(target, 0, 1)
        r.steps({0: {0: 36, 4: 36}, 1: {0: 40, 4: 40}})
        t0 = r.ms()
        r.dev.press(TAP_PLAY, 0.0)
        heard = []
        for _ in range(80):
            r.run(0.01)
            heard.append(bool(r.sounding(target)))
        gates = r.gates_on(target, t0)
        r.dev.press(STOP, 0.3)
        ok = len(gates) >= 2 and any(heard[:20]) and len(r.releases) >= 2 and not r.m.asserts
        out.append(entry(f"same_step_part{source + 1}_cuts_part{target + 1}", ok,
                         f"gates of part {target + 1} at {gates[:4]} ms, sounding in the first 200 ms {any(heard[:20])}, releases {len(r.releases)}"))
    return out


def page_state(dev):
    return dev.screen()["number"], mc.state(dev, mc.S_LEVEL), mc.counter(dev)


def to_part_last(dev):
    mc.go(dev, PART_SCREEN)
    for _ in range(12):
        if dev.screen()["page"] == PART_LAST:
            return
        dev.press(mc.KEYS["edit_next"], 0.25)


def case_menu(payload, flash):
    """The ring: Part menu's last page, CUT, CUT BY, STEP EDIT and back; the dial sets the selected part's value, OFF to 16 (0xFF shows
    OFF); a
    part chosen with its pad shows its own value; with EXIT held at power-on the Part menu goes on to STEP EDIT as before."""
    out = []
    box = ps.Box(payload, flash, card=True)
    dev = box.dev
    mc.for_build(payload)
    ring = mc.RING
    last_index = mc.SYNC_AT + 1 + PART_LAST          # zero-based, the counter shows one more
    to_part_last(dev)
    last = page_state(dev)
    dev.press(mc.KEYS["edit_next"], 0.8)
    cut = page_state(dev) + (mc.texts_of(dev)[:2], mc.tab(dev))
    dev.press(mc.KEYS["edit_next"], 0.8)
    by = page_state(dev) + (mc.texts_of(dev)[:2],)
    dev.press(mc.KEYS["edit_next"], 0.8)
    step = (dev.screen()["number"], mc.counter(dev))
    dev.press(mc.KEYS["edit_prev"], 0.8)
    back_by = page_state(dev)
    dev.press(mc.KEYS["edit_prev"], 0.8)
    back_cut = page_state(dev)
    dev.press(mc.KEYS["edit_prev"], 0.8)
    back_part = (dev.screen()["number"], dev.screen()["page"], mc.counter(dev))
    out.append(entry("ring", last[2] == (last_index, ring)
                     and cut == (mc.MENU, LEVEL_CUT, (last_index + 1, ring), ("CUT", "OFF"), "Part")
                     and by == (mc.MENU, LEVEL_CUT, (last_index + 2, ring), ("CUT BY", "OFF"))
                     and step == (STEP_EDIT, (last_index + 3, ring)) and back_by == by[:3] and back_cut == cut[:3]
                     and back_part == (PART_SCREEN, PART_LAST, (last_index, ring)) and not dev.m.asserts,
                     f"last part page {last}, then {cut}, {by}, {step}; back {back_by}, {back_cut}, {back_part}"))

    # the dial on CUT of part 1
    dev.press(mc.KEYS["edit_next"], 0.8)
    byte = lambda part, at: dev.read(dev.u32(PATPTR) + 4 + PART_BASE + PART_STRIDE * part + at, 1)[0]
    dev.m.uc.mem_write(dev.u32(PATPTR) + 4 + PART_BASE + CUT, bytes([0xFF]))   # a byte the firmware never wrote shows OFF, the dial counts from 0
    dev.press(mc.KEYS["edit_prev"], 0.8)
    dev.press(mc.KEYS["edit_next"], 0.8)
    seen = [(mc.texts_of(dev)[1], byte(0, CUT))]
    for delta in (3, 20, -30, 1):
        dev.turn(delta, 0.3)
        seen.append((mc.texts_of(dev)[1], byte(0, CUT)))
    out.append(entry("dial_sets_cut", seen == [("OFF", 0xFF), ("3", 3), ("16", 16), ("OFF", 0), ("1", 1)] and not dev.m.asserts, f"{seen}"))

    # part 3 chosen with its pad: the page shows part 3's value and the dial writes part 3
    box.m.send([4, 2, 0, 100, 1])
    dev.run(0.1)
    box.m.send([4, 2, 0, 0, 0])
    dev.run(0.3)
    chosen = dev.u32(HW_PART)
    shown = mc.texts_of(dev)[1]
    dev.turn(2, 0.3)
    out.append(entry("page_follows_part", chosen == 2 and shown == "OFF" and byte(2, CUT) == 2 and byte(0, CUT) == 1 and not dev.m.asserts,
                     f"part {chosen + 1} chosen, shown {shown}, then part 3 CUT {byte(2, CUT)}, part 1 CUT {byte(0, CUT)}"))

    # WRITE on the page saves the pattern; the values come back after another pattern and after a new power-on
    dev.press(mc.KEYS["edit_next"], 0.8)
    dev.turn(5, 0.3)
    n = box.running()
    dev.press(WRITE, 1.0)
    window = dev.screen()["number"]
    for _ in range(3):
        if not box.dirty():
            break
        dev.press(WRITE, 1.0)
    saved = not box.dirty()
    dev.press(mc.KEYS["exit"], 0.5)
    box.turn(1)
    dev.run(0.6)
    away = box.running()
    box.turn(-1)
    dev.run(0.6)
    kept = (byte(0, CUT), byte(2, CUT), byte(2, CUT_BY))
    later = ps.Box(payload, bytes(dev.m.flash.mem), card=False)
    again = tuple(later.dev.read(later.dev.u32(PATPTR) + 4 + PART_BASE + PART_STRIDE * p + at, 1)[0] for p, at in ((0, CUT), (2, CUT), (2, CUT_BY)))
    out.append(entry("write_and_reload_keep", window == PATTERN_WRITE and saved and away != n and box.running() == n and kept == (1, 2, 5)
                     and again == (1, 2, 5) and later.running() == n and not dev.m.asserts and not later.m.asserts,
                     f"WRITE opens screen {window}, saved {saved}, pattern {n} -> {away} -> {box.running()}: {kept}; after power-on "
                     f"pattern {later.running()}: {again}"))

    stock = ps.Box(payload, flash, held=mc.KILL, card=True)
    to_part_last(stock.dev)
    stock.dev.press(mc.KEYS["edit_next"], 0.8)
    right = (stock.dev.screen()["number"], mc.counter(stock.dev))
    stock.dev.press(mc.KEYS["edit_prev"], 0.8)
    left = (stock.dev.screen()["number"], stock.dev.screen()["page"])
    out.append(entry("exit_held_is_firmware", right == (STEP_EDIT, (mc.SYNC_AT + PART_LAST + 1, mc.BASE_RING)) and left == (PART_SCREEN, PART_LAST)
                     and not stock.m.asserts, f"EDIT right from the last Part page {right}, EDIT left {left}"))
    return out


GROUPS = (case_play, case_off, case_same_step, case_menu)


def group_entries(payload, flash, i):
    return GROUPS[i](payload, flash) if i < len(GROUPS) else []


def cases_task(i):
    """group_entries in a worker (parallel.py)."""
    return group_entries(parallel.shared["payload"], parallel.shared["flash"], i)


def cases(payload, flash=None):
    return [e for i in range(len(GROUPS)) for e in group_entries(payload, flash, i)]


def main():
    lifetime.load_gate()
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--vsb", required=True, type=Path)
    p.add_argument("--flash", type=Path)
    p.add_argument("--only", type=int)
    a = p.parse_args()
    raw = a.vsb.read_bytes()
    payload = raw[0x100:] if len(raw) == 0x200100 else raw
    flash = load_flash(a.flash) if a.flash else None
    got = group_entries(payload, flash, a.only) if a.only is not None else cases(payload, flash)
    print(json.dumps(got, indent=1))
    sys.exit(0 if all(e["ok"] for e in got) else 1)


if __name__ == "__main__":
    main()
