# SPDX-License-Identifier: GPL-2.0-or-later
"""Emulator checks for the touch-sync patch (tools/patch/touch_sync.py): with TOUCH BPM SYNC on, and always with the master effect
Reverse, the effect gets the touch on the grid of the bar.

check.py runs them on every patched copy that carries the patch's hook. They look at what reaches the effect: the calls of
0xC003EF2C with source 0 (the touch). For Reverse the factory Looper's record in RAM is set to loop_type 1, so the effect catalog is
not needed.

    tools/emu/.venv/bin/python tools/emu/touch_sync_cases.py cases --patched NEW.VSB [--flash dump.bin] [--only N]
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
import touch_sync as spec  # noqa: E402
import synthaddr  # noqa: E402
import lifetime  # noqa: E402
import menu_cases as mc  # noqa: E402
import parallel  # noqa: E402
from machine import load_flash  # noqa: E402
from mfx_cases import GLOBALS, SET_MFX  # noqa: E402
from pswitch_cases import PLAYER_PTR, SLOTS  # noqa: E402
from tap_motion_cases import TBox, TEMPO, for_build as tap_for_build  # noqa: E402

IMAGE = 0xC0000000
GETTER_MFX = 0xC003E750
REC_UNIT, REC_LOOP_LENGTH, REC_LOOP_TYPE, UNIT_LOOPER = 446, 459, 461, 0x3F
MFX_TYPE, MFX_HELD = 61, 65      # in a stored pattern
TIMING, BEAT = 34, 38            # tempo, swing, length and beat
BEAT_16, BEAT_8_TRI = 0, 2
PATTERN_PTR = 0xC033E6A4         # the pattern in RAM, its block from +4; the same on the synth
HOLD_KEY = 0x07
RELEASE_MS = 30                 # the firmware's own way from the finger to the effect
GRID_MS = 6                     # the tick comes every 2 ms, the step is looked at every 2 ms
RENEW_MS = 8                    # how long Reverse is without the touch between two slots, at most
VALUES = ("OFF", "1/1", "1/2", "1/4", "1/8", "1/12", "1/16")
GRID_STEPS = (None, 16, 8, 4, 2, 4 / 3, 1)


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
    return {"id": f"touchsync:{name}", "ok": bool(ok), "detail": str(detail)}


class SyncBox(TBox):
    """A device with a log of the touches the master effect gets. The effect is Korg's looper, as Reverse or as Korg stores it."""

    def __init__(self, payload, flash=None, reverse=True, setting=0):
        super().__init__(payload, flash, card=False)
        records = {n: self.dev.call(GETTER_MFX, n) for n in range(40)}
        self.looper = next(n for n, rec in records.items() if self.m.uc.mem_read(rec + REC_UNIT, 1)[0] == UNIT_LOOPER)
        self.other = next(n for n, rec in records.items() if self.m.uc.mem_read(rec + REC_UNIT, 1)[0] != UNIT_LOOPER)
        rec = records[self.looper]
        self.factory_type = self.m.uc.mem_read(rec + REC_LOOP_TYPE, 1)[0]
        if reverse:
            self.m.uc.mem_write(rec + REC_LOOP_TYPE, b"\x01")
            self.m.uc.mem_write(rec + REC_LOOP_LENGTH, b"\x7f")
        self.set_grid(setting)
        self.ensure_master_fx()
        self.set_effect(self.looper)
        self.log = []                                 # (ms, step, on), without repeats

        def seen(uc, _address, _size, _data):
            if uc.reg_read(self.m.A.UC_ARM_REG_R0) == 0:
                on = uc.reg_read(self.m.A.UC_ARM_REG_R1) != 0
                if not self.log or self.log[-1][2] != on:
                    self.log.append((self.ms(), self.step(), on))
        self.m.uc.hook_add(unicorn.UC_HOOK_CODE, seen, begin=spec.FX_SOURCE, end=spec.FX_SOURCE)
        self.m.uc.ctl_flush_tb()
        tempo = self.u32(TEMPO)
        self.step_ms = 150000 / tempo
        self.slot = 4 if tempo >= 1200 else 2 if tempo >= 600 else 1

    def set_grid(self, value):
        self.m.uc.mem_write(spec.TS_SETTING, struct.pack("<I", value))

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
        """Run until the sequencer comes into this step of the pattern; -> the time."""
        for _ in range(8000):
            if self.step() % 64 == step:
                return self.ms()
            self.run(0.002)
        raise RuntimeError(f"step {step} did not come")

    def on_grid(self, log):
        """True when the loop starts anew at the first step of each slot and is let go only just before."""
        starts = [ms for ms, _, on in log if on]
        each = all(abs(b - a - self.slot * self.step_ms) < GRID_MS for a, b in zip(starts, starts[1:]))
        gaps = all(b[0] - a[0] < RENEW_MS for a, b in zip(log, log[1:]) if b[2])
        return bool(starts) and each and gaps and all(step % self.slot == (0 if on else self.slot - 1) for _, step, on in log)

    def rows(self, log=None):
        return [(round(ms), step, "on" if on else "off") for ms, step, on in (self.log if log is None else log)]


def case_grid(payload, flash):
    """Reverse: the finger comes down in the middle of a slot, in an even and in an odd one: it starts and stops on the grid only."""
    out = []
    for name, start in (("even", 1), ("odd", 5)):
        box = SyncBox(payload, flash)
        box.key("play", 0.0)
        box.to_step(start)
        box.finger(True)
        box.to_step(start + 22)
        log = list(box.log)
        up = box.finger(False)
        box.run(0.1)
        after = box.log[len(log):]
        out.append(entry(f"reverse_on_the_grid_from_an_{name}_slot", box.on_grid(log) and len(log) >= 4 and not box.m.asserts,
                         f"finger at step {start}, slots of {box.slot} steps: {box.rows(log)}"))
        out.append(entry(f"reverse_let_go_ends_it_{name}", len(after) == 1 and not after[0][2] and after[0][0] - up < RELEASE_MS,
                         f"let go at {up:.0f} ms: {box.rows(after)}"))
    return out


def case_stopped(payload, flash):
    """With the sequencer standing the touch goes through at once, for Reverse and with TOUCH BPM SYNC on."""
    out = []
    for name, reverse, setting in (("reverse", True, 0), ("sync", False, 1)):
        box = SyncBox(payload, flash, reverse, setting)
        down = box.finger(True)
        box.run(0.1)
        first = list(box.log)
        up = box.finger(False)
        box.run(0.1)
        last = box.log[len(first):]
        ok = len(first) == 1 and first[0][2] and first[0][0] - down < RELEASE_MS and len(last) == 1 and not last[0][2] and last[0][0] - up < RELEASE_MS
        out.append(entry(f"standing_sequencer_at_once_{name}", ok, f"finger {down:.0f} to {up:.0f} ms: {box.rows()}"))
    return out


def case_off(payload, flash):
    """With TOUCH BPM SYNC OFF Korg's Looper and another effect get the touch at once, and nothing switches it after that."""
    out = []
    for name in ("looper", "other"):
        box = SyncBox(payload, flash, reverse=False)
        box.set_effect(getattr(box, name))
        box.key("play", 0.0)
        box.to_step(1)
        box.log.clear()
        down = box.finger(True)
        box.to_step(20)
        up = box.finger(False)
        box.run(0.1)
        ok = [r[2] for r in box.log] == [True, False] and box.log[0][0] - down < RELEASE_MS and box.log[1][0] - up < RELEASE_MS
        out.append(entry(f"off_{name}_untouched", ok and box.factory_type == 0, f"finger {down:.0f} to {up:.0f} ms, stored loop_type {box.factory_type}: {box.rows()}"))
    return out


def grid_entries(payload, flash, values, beat=BEAT_16, name=""):
    """TOUCH BPM SYNC: a finger in the middle of a part of the bar reaches the effect at the next one and stays until it is let go."""
    out = []
    for value in values:
        box = SyncBox(payload, flash, reverse=False, setting=value)
        if value % 2:
            box.set_effect(box.other)
        box.m.uc.mem_write(box.u32(PATTERN_PTR) + 4 + BEAT, bytes([beat]))
        box.key("play", 0.0)
        bar = box.to_step(16)        # with triplets as well: their bars have 12 steps, numbered from 0, 16, 32 and 48
        part = GRID_STEPS[value] * box.step_ms
        box.run(0.4 * box.step_ms / 1000)
        box.log.clear()
        down = box.finger(True)
        want = bar + (int((down - bar) / part) + 1) * part
        box.run((want - down + 10 * box.step_ms) / 1000)
        held = list(box.log)
        up = box.finger(False)
        box.run(0.1)
        after = box.log[len(held):]
        ok = (len(held) == 1 and held[0][2] and abs(held[0][0] - want) <= GRID_MS and len(after) == 1 and not after[0][2]
              and after[0][0] - up < RELEASE_MS and not box.m.asserts)
        out.append(entry(f"grid_{VALUES[value].replace('/', '_')}{name}", ok,
                         f"bar at {bar:.0f} ms, finger {down:.0f} ms, next {VALUES[value]} at {want:.0f} ms, let go {up:.0f} ms: {box.rows()}"))
    return out


def case_grid_long(payload, flash):
    return grid_entries(payload, flash, (1, 2, 3))


def case_grid_short(payload, flash):
    return grid_entries(payload, flash, (4, 5, 6))


def case_grid_triplets(payload, flash):
    return grid_entries(payload, flash, (3, 5), BEAT_8_TRI, "_8_tri")


def case_waiting(payload, flash):
    """A touch that waits is let go again before the grid: the effect hears nothing of it. STOP, a pause, or the setting put to OFF, gives it at once."""
    out = []
    box = SyncBox(payload, flash, reverse=False, setting=1)
    box.key("play", 0.0)
    box.to_step(2)
    box.log.clear()
    box.finger(True)
    box.run(0.2)
    box.finger(False)
    box.to_step(20)
    out.append(entry("short_touch_between_is_silent", not any(r[2] for r in box.log), f"{box.rows()}"))
    for name in ("stop", "pause", "off"):
        box = SyncBox(payload, flash, reverse=False, setting=1)
        box.key("play", 0.0)
        box.to_step(2)
        box.log.clear()
        box.finger(True)
        box.run(0.1)
        waited = not box.log
        at = box.ms()
        if name != "off":
            box.key("stop" if name == "stop" else "play", 0.2)
        else:
            box.set_grid(0)
            box.run(0.2)
        out.append(entry(f"waiting_touch_after_{name}", waited and [r[2] for r in box.log] == [True] and box.log[0][0] - at < 120, f"at {at:.0f} ms: {box.rows()}"))
    return out


def case_reverse_own_grid(payload, flash):
    """Reverse keeps its own slots whatever TOUCH BPM SYNC says."""
    box = SyncBox(payload, flash, setting=6)
    box.key("play", 0.0)
    box.to_step(1)
    box.finger(True)
    box.to_step(24)
    return [entry("reverse_keeps_its_slots_with_1_16", box.on_grid(box.log) and len(box.log) >= 4, f"{box.rows()}")]


def case_hold(payload, flash):
    """MFX HOLD keeps Reverse going on the grid without the finger; switching it off ends it."""
    box = SyncBox(payload, flash)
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
        box = SyncBox(payload, flash)
        now = box.pattern_number()
        block = box.dev.a(SLOTS) + (now + 1) * 0x4000
        box.m.uc.mem_write(block + MFX_TYPE, bytes([box.looper]))
        box.m.uc.mem_write(block + MFX_HELD, bytes([held]))
        running = box.u32(PATTERN_PTR) + 4
        box.m.uc.mem_write(block + TIMING, bytes(box.m.uc.mem_read(running + TIMING, 5)))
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
    """A touch recorded as a motion over the steps 16 to 31 plays Reverse on the grid."""
    box = SyncBox(payload, flash)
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
    """Another effect chosen with the finger down gets the touch for good; back on Reverse it goes by the grid again."""
    out = []
    for name, at in (("odd_slot", 6), ("even_slot", 9)):
        box = SyncBox(payload, flash)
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


def newest_record(dev):
    files = [r for r in mc.settings_raw(dev.m.mmc.card.medium.data).values() if len(r) >= 24 and r[:4] == b"GSET"]
    return max(files, key=lambda r: struct.unpack_from("<I", r, 8)[0]) if files else None


def case_page(payload, flash):
    """FEATURES > TOUCH BPM SYNC is OFF by default; the dial steps through the values, stops at the ends and acts at once; WRITE keeps the value
    in the version of the settings file, next to USB AUDIO, and the next start reads both."""
    def setting(dev):
        return struct.unpack("<I", dev.m.uc.mem_read(spec.TS_SETTING, 4))[0]

    dev = mc.boot(payload, flash, files=mc.CARD_FOLDER, adapter=True, seconds=3.0)
    page = mc.feature_pages().index("TOUCH BPM SYNC")       # boot looks which pages the set has
    mc.goto_group(dev, mc.GROUP_FEATURES, page)
    first = mc.texts_of(dev)[:2], setting(dev)
    up = []
    for _ in range(7):
        dev.turn(1, wait=0.3)
        up.append((mc.texts_of(dev)[1], setting(dev)))
    down = []
    for _ in range(3):
        dev.turn(-1, wait=0.3)
        down.append((mc.texts_of(dev)[1], setting(dev)))
    mc.press(dev, "write", wait=0.6)
    dev.run(3.0)
    one = newest_record(dev)
    mc.press(dev, "edit_next")
    usb = mc.texts_of(dev)[0]
    dev.turn(1, wait=0.3)
    mc.press(dev, "write", wait=0.6)
    dev.run(3.0)
    both = newest_record(dev)
    again = mc.boot(payload, flash, image=bytes(dev.m.mmc.card.medium.data), adapter=True, seconds=3.0)
    mc.goto_group(again, mc.GROUP_FEATURES, page)
    kept = mc.texts_of(again)[:2], setting(again)
    mc.press(again, "edit_next")
    kept_usb = mc.texts_of(again)[:2]
    return [entry("page_off_by_default", first == (("TOUCH BPM SYNC", "OFF"), 0), f"page {page}: {first}"),
            entry("dial_steps_through_the_values", up == [(VALUES[n], n) for n in (1, 2, 3, 4, 5, 6, 6)] and down == [(VALUES[n], n) for n in (5, 4, 3)], f"up {up}, down {down}"),
            entry("write_keeps_it_in_the_version", one is not None and one[4] & 0x1F == 7 + 3 and both is not None and both[4] & 0x1F == 13 + 3,
                  f"1/4: version {one and one[4] & 0x1F}; with USB AUDIO ({usb}) on: {both and both[4] & 0x1F}"),
            entry("the_next_start_reads_it", kept == (("TOUCH BPM SYNC", "1/4"), 3) and kept_usb[0] == "USB AUDIO" and kept_usb[1].startswith("ON") and not again.m.asserts,
                  f"after the start: {kept}, {kept_usb}")]


GROUPS = (case_grid, case_stopped, case_off, case_grid_long, case_grid_short, case_waiting, case_reverse_own_grid, case_hold, case_pattern_change, case_motion,
          case_change_effect, case_page, case_grid_triplets)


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
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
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
