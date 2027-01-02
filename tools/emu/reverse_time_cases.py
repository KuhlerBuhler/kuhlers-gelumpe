# SPDX-License-Identifier: GPL-2.0-or-later
"""Emulator checks for the reverse-time patch (tools/patch/reverse_time.py): the master effect Reverse gets the touch only on the grid.

check.py runs them on every patched copy that carries the patch's hook. They look at what reaches the effect: the calls of
0xC003EF2C with source 0 (the touch). The factory Looper's record in RAM is set to loop_type 1, so the effect catalog is not needed.

    tools/emu/.venv/bin/python tools/emu/reverse_time_cases.py cases --patched NEW.VSB [--flash dump.bin] [--only N]
"""

import argparse
import json
import struct
import sys
from pathlib import Path

ROOT = Path(getattr(sys, "_MEIPASS", "") or Path(__file__).resolve().parents[2])   # the app's frozen service unpacks its data files here
sys.path.insert(0, str(ROOT / "tools" / "patch"))
sys.path.insert(0, str(Path(__file__).parent))

import unicorn  # noqa: E402
import reverse_time as spec  # noqa: E402
import synthaddr  # noqa: E402
import lifetime  # noqa: E402
import parallel  # noqa: E402
from machine import load_flash  # noqa: E402
from mfx_cases import GLOBALS, SET_MFX  # noqa: E402
from pswitch_cases import PLAYER_PTR, SLOTS  # noqa: E402
from tap_motion_cases import TBox, TEMPO, for_build as tap_for_build  # noqa: E402

IMAGE = 0xC0000000
GETTER_MFX = 0xC003E750
REC_UNIT, REC_LOOP_LENGTH, REC_LOOP_TYPE, UNIT_LOOPER = 446, 459, 461, 0x3F
MFX_TYPE, MFX_HELD = 61, 65      # in a stored pattern
HOLD_KEY = 0x07
RELEASE_MS = 30                 # the firmware's own way from the finger to the effect


def for_build(payload):
    tap_for_build(payload)
    spec.use_build("synth" if synthaddr.is_synth(payload) else "hacktribe")


def has_hooks(payload):
    """True when the touch's jump to the effect leads into the patch's code."""
    for_build(payload)
    word = struct.unpack_from("<I", payload, spec.TOUCH_JUMP - IMAGE)[0]
    off = (word & 0xFFFFFF) | (0xFF000000 if word & 0x800000 else 0)
    at = (spec.TOUCH_JUMP + 8 + (off << 2)) & 0xFFFFFFFF
    return word >> 24 == 0xEA and spec.CODE_AT <= at < spec.CODE_END


def entry(name, ok, detail):
    return {"id": f"reverse:{name}", "ok": bool(ok), "detail": str(detail)}


class RBox(TBox):
    """A device whose master effect is a looper, reversed or as Korg stores it, with a log of the touches the effect gets."""

    def __init__(self, payload, flash=None, reversed_loop=True):
        super().__init__(payload, flash, card=False)
        records = {n: self.dev.call(GETTER_MFX, n) for n in range(40)}
        self.looper = next(n for n, rec in records.items() if self.m.uc.mem_read(rec + REC_UNIT, 1)[0] == UNIT_LOOPER)
        self.other = next(n for n, rec in records.items() if self.m.uc.mem_read(rec + REC_UNIT, 1)[0] != UNIT_LOOPER)
        rec = records[self.looper]
        self.factory_type = self.m.uc.mem_read(rec + REC_LOOP_TYPE, 1)[0]
        if reversed_loop:
            self.m.uc.mem_write(rec + REC_LOOP_TYPE, b"\x01")
            self.m.uc.mem_write(rec + REC_LOOP_LENGTH, b"\x7f")
        self.ensure_master_fx()
        self.set_effect(self.looper)
        self.log = []                                 # (ms, step, on), without repeats
        at = spec.FX_SOURCE

        def seen(uc, _address, _size, _data):
            if uc.reg_read(self.m.A.UC_ARM_REG_R0) == 0:
                on = uc.reg_read(self.m.A.UC_ARM_REG_R1) != 0
                if not self.log or self.log[-1][2] != on:
                    self.log.append((self.ms(), self.step(), on))
        self.m.uc.hook_add(unicorn.UC_HOOK_CODE, seen, begin=at, end=at)
        self.m.uc.ctl_flush_tb()
        tempo = self.u32(TEMPO)
        self.slot = 4 if tempo >= 1200 else 2 if tempo >= 600 else 1

    def pattern_number(self):
        return struct.unpack("<I", self.m.uc.mem_read(self.u32(PLAYER_PTR) + 0x318, 4))[0]

    def ms(self):
        return self.m.time_ns / 1e6

    def set_effect(self, number):
        self.dev.call(SET_MFX, self.dev.u32(GLOBALS) + 0x4004, number, 1)
        self.run(0.3)

    def finger(self, down):
        self.m.send([0, 0x22, 1 if down else 0, 0, 0])
        if down:
            self.m.send([5, 2, 0, 2, 0])
        return self.ms()

    def to_step(self, step):
        """Run until the sequencer is in this step of the pattern."""
        for _ in range(8000):
            if self.step() % 64 == step:
                return
            self.run(0.002)
        raise RuntimeError(f"step {step} did not come")

    def on_grid(self, log):
        """True when every change in the log is at a slot's first step: on at an odd slot, off at an even one."""
        return bool(log) and all(step % (2 * self.slot) == (self.slot if on else 0) for _, step, on in log)

    def rows(self, log=None):
        return [(round(ms), step, "on" if on else "off") for ms, step, on in (self.log if log is None else log)]


def case_grid(payload, flash):
    """The finger comes down in the middle of a slot, in an even and in an odd one: the effect starts and stops on the grid only."""
    out = []
    for name, start in (("even", 1), ("odd", 5)):
        box = RBox(payload, flash)
        box.key("play", 0.0)
        box.to_step(start)
        box.finger(True)
        box.to_step(start + 22)
        log = list(box.log)
        up = box.finger(False)
        box.run(0.1)
        after = box.log[len(log):]
        out.append(entry(f"on_the_grid_from_an_{name}_slot", box.on_grid(log) and len(log) >= 4 and not box.m.asserts,
                         f"finger at step {start}, slots of {box.slot} steps: {box.rows(log)}"))
        if log and log[-1][2]:
            out.append(entry(f"let_go_ends_it_{name}", len(after) == 1 and not after[0][2] and after[0][0] - up < RELEASE_MS,
                             f"let go at {up:.0f} ms: {box.rows(after)}"))
        else:
            out.append(entry(f"let_go_in_a_normal_slot_{name}", not after, f"let go at {up:.0f} ms: {box.rows(after)}"))
    return out


def case_stopped(payload, flash):
    """With the sequencer standing the touch goes through at once."""
    box = RBox(payload, flash)
    down = box.finger(True)
    box.run(0.1)
    first = list(box.log)
    up = box.finger(False)
    box.run(0.1)
    last = box.log[len(first):]
    ok = len(first) == 1 and first[0][2] and first[0][0] - down < RELEASE_MS and len(last) == 1 and not last[0][2] and last[0][0] - up < RELEASE_MS
    return [entry("standing_sequencer_at_once", ok, f"finger {down:.0f} to {up:.0f} ms: {box.rows()}")]


def case_others(payload, flash):
    """Korg's Looper and another effect get the touch at once while the sequencer runs, and nothing switches it after that."""
    out = []
    for name in ("looper", "other"):
        box = RBox(payload, flash, reversed_loop=False)
        box.set_effect(getattr(box, name))
        box.key("play", 0.0)
        box.to_step(1)
        box.log.clear()
        down = box.finger(True)
        box.to_step(20)
        up = box.finger(False)
        box.run(0.1)
        ok = [r[2] for r in box.log] == [True, False] and box.log[0][0] - down < RELEASE_MS and box.log[1][0] - up < RELEASE_MS
        out.append(entry(f"{name}_untouched", ok and box.factory_type == 0, f"finger {down:.0f} to {up:.0f} ms, stored loop_type {box.factory_type}: {box.rows()}"))
    return out


def case_hold(payload, flash):
    """MFX HOLD keeps the effect going on the grid without the finger; switching it off ends it."""
    box = RBox(payload, flash)
    box.key("play", 0.0)
    box.to_step(1)
    box.finger(True)
    box.run(0.1)
    box.dev.press(HOLD_KEY, 0.1)
    box.finger(False)
    box.to_step(37)
    log = list(box.log)
    box.dev.press(HOLD_KEY, 0.1)
    after = box.log[len(log):]
    box.run(2.5)
    quiet = box.log[len(log) + len(after):]
    return [entry("mfx_hold_stays_on_the_grid", box.on_grid(log) and len(log) >= 7, f"held without a finger: {box.rows(log)}"),
            entry("mfx_hold_off_ends_it", log[-1][2] and [r[2] for r in after] == [False] and not quiet and not box.m.asserts,
                  f"after HOLD off: {box.rows(after)}, later {box.rows(quiet)}")]


def case_pattern_change(payload, flash):
    """A pattern change into a pattern that holds Reverse goes on by the grid, into one that does not hold it ends it."""
    out = []
    for name, held in (("held", 1), ("free", 0)):
        box = RBox(payload, flash)
        now = box.pattern_number()
        block = box.dev.a(SLOTS) + (now + 1) * 0x4000
        box.m.uc.mem_write(block + MFX_TYPE, bytes([box.looper]))
        box.m.uc.mem_write(block + MFX_HELD, bytes([held]))
        box.key("play", 0.0)
        box.to_step(1)
        box.finger(True)
        box.run(0.1)
        box.dev.press(HOLD_KEY, 0.1)
        box.finger(False)
        box.dev.turn(1, 0.3)
        box.to_step(61)
        before = len(box.log)
        box.to_step(30)
        log = box.log[before:]
        changed = box.pattern_number() == now + 1
        good = box.on_grid(log) and len(log) >= 6 if held else len(log) <= 1 and not box.log[-1][2]
        out.append(entry(f"pattern_change_{name}", changed and good and not box.m.asserts,
                         f"pattern {now} to {box.pattern_number()}, the new one holds {held}: {box.rows(log)}"))
    return out


def case_motion(payload, flash):
    """A touch recorded as a motion over the steps 16 to 31 plays back on the grid."""
    box = RBox(payload, flash)
    box.record_gesture()
    box.log.clear()
    box.key("play", 0.0)
    box.to_step(40)
    log = list(box.log)
    while log and not log[0][2]:
        log.pop(0)
    # the last change is the finger's release in the motion, which ends the effect wherever it is
    return [entry("motion_on_the_grid", len(log) >= 4 and box.on_grid(log[:-1]) and all(16 <= r[1] <= 32 for r in log) and not log[-1][2],
                  f"recorded in the steps 16 to 31, played: {box.rows(log)}")]


def case_change_effect(payload, flash):
    """Another effect chosen with the finger down, in a slot with and in one without the loop, gets the touch for good; back on Reverse
    it goes by the grid again."""
    out = []
    for name, at in (("loop", 6), ("normal", 9)):
        box = RBox(payload, flash)
        box.key("play", 0.0)
        box.to_step(1)
        box.finger(True)
        box.to_step(at)
        before = len(box.log)
        box.set_effect(box.other)
        box.to_step(30)
        other = box.log[before:]
        out.append(entry(f"other_effect_keeps_the_touch_{name}", box.log[-1][2] and len(other) <= 1, f"changed at step {at}: {box.rows(box.log)}"))
        box.set_effect(box.looper)
        settled = len(box.log)
        box.to_step(60)
        back = box.log[settled:]
        out.append(entry(f"back_on_reverse_on_the_grid_{name}", box.on_grid(back) and len(back) >= 4 and not box.m.asserts, f"back on Reverse: {box.rows(back)}"))
    return out


GROUPS = (case_grid, case_stopped, case_others, case_hold, case_motion, case_change_effect, case_pattern_change)


def group_entries(payload, flash, i):
    """check.py entries of case group i; each boots its own devices, so they can run side by side."""
    for_build(payload)
    return GROUPS[i](payload, flash)


def cases_task(i):
    """group_entries in a worker (parallel.py)."""
    return group_entries(parallel.shared["payload"], parallel.shared["flash"], i)


def cases(payload, flash=None):
    return [e for i in range(len(GROUPS)) for e in group_entries(payload, flash, i)]


def main():
    lifetime.load_gate()
    lifetime.exit_with_parent()
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("what", choices=("cases",))
    p.add_argument("--patched", required=True, type=Path)
    p.add_argument("--flash", nargs="*", default=[], type=Path)
    p.add_argument("--only", type=int, help="run one group")
    a = p.parse_args()
    payload = a.patched.read_bytes()[0x100:]
    flash = load_flash(a.flash) if a.flash else None
    entries = group_entries(payload, flash, a.only) if a.only is not None else cases(payload, flash)
    print(json.dumps(entries, indent=1))
    return 0 if all(e["ok"] for e in entries) else 1


if __name__ == "__main__":
    sys.exit(main())
