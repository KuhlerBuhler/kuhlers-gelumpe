# SPDX-License-Identifier: GPL-2.0-only
"""Emulator checks for a recording over a chain (tools/patch/rec_chain.py, docs/ideen/112-aufnahme-ueber-kette.md).

check.py runs `cases` on every patched copy that carries the hook. With REC running, a pattern chained (CHAIN TO) to one of its
sync group switches at its end as in playback and the recording goes on; what was recorded stays in the pattern left behind, in RAM,
and counts as unsaved until WRITE, which saves every such pattern at once. Only chained, only grouped, in another group or with EXIT held at power-on, the recording stays in
its pattern, as Korg's firmware does it.

    tools/emu/.venv/bin/python tools/emu/rec_chain_cases.py cases --patched NEW.VSB [--flash dump.bin] [--only N]
"""

import argparse
import json
import struct
import sys
from pathlib import Path

import unicorn

ROOT = Path(getattr(sys, "_MEIPASS", "") or Path(__file__).resolve().parents[2])   # the app's frozen service unpacks its data files here
sys.path.insert(0, str(ROOT / "tools" / "patch"))
sys.path.insert(0, str(Path(__file__).parent))

import lifetime  # noqa: E402
import mfx_switch  # noqa: E402
import parallel  # noqa: E402
import pattern_switch as spec  # noqa: E402
import rec_chain  # noqa: E402
from machine import load_flash  # noqa: E402
from pswitch_cases import CHAIN_REPEAT, CHAIN_TO, IMAGE, KILL, Box, for_build  # noqa: E402

REC, PLAY, STOP, WRITE, EXIT, TOUCH_SCALE = 0, 2, 1, 0x0E, 0x0D, 5
WRITE_LED = 0x0B
PATTERN_BANK_FLASH = 0x240000       # pattern n is at + n * 0x4000
SIZE = 0x4000
PARTS, PART_SIZE, STEPS, STEP_SIZE = 0x800, 0x330, 0x30, 12
MUTE, SAMPLE = 1, 8                 # bytes of a part the sync group carries
MFX_TYPE = 61
MOTION = (0x100, 0x118)             # the part of each motion lane, 0 the lane is free
PASS = 2.0                          # one bar at 120 BPM
PAD_ONLY = (0x3C, 0x3E, 0x3F)       # the MFX pad's touch and place, no edits


def has_hooks(payload):
    """True when the chain step starts with the branch into the patch's code."""
    for_build(payload)
    word = struct.unpack_from("<I", payload, rec_chain.GATE_HOOK - IMAGE)[0]
    target = rec_chain.GATE_HOOK + 8 + ((word & 0xFFFFFF) - ((word & 0x800000) << 1)) * 4
    return word >> 24 == 0xEA and rec_chain.CODE_AT <= target < rec_chain.CODE_END


def entry(name, ok, detail):
    return {"id": f"recchain:{name}", "ok": bool(ok), "detail": str(detail)}


class RBox(Box):
    """Patterns 0 to 3 are one bar at 120 BPM, part 1 has no steps and no motion lane is used; pattern 0 is loaded."""

    def __init__(self, payload, flash=None, held=0, chain=(2, 3, 1, 0), groups=(7, 7, 7, 7), settings=None):
        super().__init__(payload, flash, held, adapter=True)     # on battery the power save sends every LED at a quarter
        for n in range(4):
            block = bytearray(self.bank(n))
            struct.pack_into("<H", block, 34, 1200)
            block[37] = 0
            for step in range(64):
                block[PARTS + STEPS + step * STEP_SIZE] = 0
            block[MOTION[0]:0x130] = bytes(0x130 - MOTION[0])
            struct.pack_into("<HH", block, CHAIN_TO, chain[n], 1)
            struct.pack_into("<H", block, spec.GROUP_AT, groups[n])
            for at, value in (settings or {}).get(n, {}).items():
                block[at] = value
            self.m.uc.mem_write(self.slots + n * SIZE, bytes(block))
        # With unsaved changes the stopped wheel only browses, so the pattern in RAM gets the block too; then to another pattern and back.
        self.m.uc.mem_write(self.u32(0xC033E6A4) + 4, self.bank(0))
        self.turn(5, 0.6)
        away = self.running()
        self.turn(-5, 0.6)
        if (away, self.running()) != (5, 0) or changed(self.live(), self.bank(0)):
            raise RuntimeError(f"pattern 0 is not loaded: ran {away}, then {self.running()}, differs at {changed(self.live(), self.bank(0))[:8]}")
        self.before = [self.bank(n) for n in range(4)]

    def live(self):
        return self.dev.read(self.u32(0xC033E6A4) + 4, SIZE)

    def bank(self, n):
        return bytes(self.m.uc.mem_read(self.slots + n * SIZE, SIZE))

    def flash_block(self, n):
        at = PATTERN_BANK_FLASH + n * SIZE
        return bytes(self.m.flash.mem[at:at + SIZE])

    def record(self):
        self.dev.press(REC, 0.2)
        self.dev.press(PLAY, 0.05)
        self.started = self.now()

    def now(self):
        return self.m.time_ns / 1e9

    def until(self, seconds):
        """Runs until `seconds` of the emulator's clock."""
        if seconds > self.now():
            self.run(seconds - self.now())

    def pad(self, wait=0.1):
        self.m.send([4, 0, 0, 100, 1])
        self.run(0.06)
        self.m.send([4, 0, 0, 0, 0])
        self.run(wait)

    def switched(self, number, limit=3.0, step=0.01):
        """Runs until pattern `number` runs; the time, or None."""
        end = self.now() + limit
        while self.now() < end:
            if self.running() == number:
                return self.now()
            self.run(step)
        return None

    def wait_for(self, condition, limit, step=0.005):
        """Runs until condition() is true, at most `limit` seconds; whether it became true."""
        end = self.now() + limit
        while not condition() and self.now() < end:
            self.run(step)
        return bool(condition())

    def only_in_ram(self):
        """The patterns marked as only in RAM."""
        data = self.dev.read(rec_chain.MARKS_AT, rec_chain.MARKS_SIZE)
        return [n for n in range(256) if not data[n >> 3] >> (n & 7) & 1]

    def led_values(self, seconds=1.6):
        seen = set()
        for _ in range(int(seconds / 0.05)):
            self.run(0.05)
            seen.add(self.m.leds.get(WRITE_LED, 0))
        return sorted(seen)

    def save(self):
        """EXIT + WRITE: saves the pattern in RAM to its place."""
        self.m.press(EXIT, True)
        self.run(0.2)
        self.dev.press(WRITE, 1.0)
        self.m.press(EXIT, False)
        self.run(1.2)


def steps(block):
    """The steps of part 1 that are on."""
    return [n for n in range(64) if block[PARTS + STEPS + n * STEP_SIZE]]


def lanes(block):
    return sum(1 for b in block[MOTION[0]:MOTION[1]] if b)


def changed(a, b, but_steps=False):
    """Offsets where two blocks differ, without the MFX pad's; `but_steps` leaves out part 1's steps."""
    first, last = PARTS + STEPS, PARTS + PART_SIZE
    return [n for n in range(SIZE) if a[n] != b[n] and n not in PAD_ONLY and not (but_steps and first <= n < last)]


def breathes(values):
    lit = [v for v in values if v]
    return len(lit) >= 5 and all(v % 2 and v < 128 for v in lit)


def case_notes(payload, flash):
    """Three patterns in a chain, the pads play in each: every pattern has its own notes and nothing else changed."""
    b = RBox(payload, flash)
    b.record()
    states, times = [b.transport()], []
    for number in (1, 2):
        b.run(0.4)
        b.pad()
        times.append(b.switched(number))
        states.append(b.transport())
    b.run(0.4)
    b.pad(0.3)
    third = b.live()
    b.dev.press(STOP, 0.4)
    got = [b.bank(0), b.bank(1), third]
    apart = None if None in times else round(times[1] - times[0], 2)
    return [entry("chain_switches_while_recording", None not in times and abs(apart - PASS) < 0.05 and states == [4, 4, 4] and not b.m.asserts,
                  f"patterns 1 and 2 reached: {None not in times}, {apart} s apart; transport {states}, crashes {b.m.asserts}"),
            entry("each_pattern_keeps_its_notes", all(steps(x) for x in got) and b.only_in_ram() == [0, 1],
                  f"steps of part 1 in patterns 0, 1 and the running one: {[steps(x) for x in got]}, only in RAM {b.only_in_ram()}"),
            entry("nothing_else_is_recorded", not any(changed(x, y, True) for x, y in zip(got, b.before)) and b.bank(3) == b.before[3],
                  f"other bytes that changed: {[len(changed(x, y, True)) for x, y in zip(got, b.before)]}")]


def case_stays(payload, flash):
    """Only chained, only in a group, chained to another group, EXIT held at power-on: the recording stays in its pattern."""
    out = []
    for name, chain, groups, held in (("only_chained", (2, 1, 0, 0), (0, 0, 0, 0), 0), ("only_grouped", (0, 0, 0, 0), (7, 7, 7, 7), 0),
                                      ("another_group", (2, 1, 0, 0), (7, 8, 7, 7), 0), ("exit_held", (2, 1, 0, 0), (7, 7, 7, 7), KILL)):
        b = RBox(payload, flash, held, chain, groups)
        b.record()
        b.run(0.4)
        b.pad()
        there = b.switched(1, 4.0, 0.1)
        state = b.transport()
        out.append(entry(f"{name}_stays", there is None and state == 4 and steps(b.live()) and b.bank(0) == b.before[0] and not b.only_in_ram() and not b.m.asserts,
                         f"after two passes pattern {b.running()}, transport {state}, steps {steps(b.live())}, only in RAM {b.only_in_ram()}"))
    return out


def case_motion(payload, flash):
    """A knob turned in each pattern: each gets its own motion lane, and the recording is still on for the next pattern."""
    b = RBox(payload, flash)
    b.record()
    states, times, value = [], [], 0
    knob = 1 if b.dev.synth else 0
    for number in (1, 2):
        end = b.now() + 3.0
        while b.running() != number and b.now() < end:
            b.m.send([2, knob, 0, 20 + value % 200, 0])
            value += 9
            b.run(0.04)
            states.append(b.transport())
        times.append(b.running() == number)
    b.run(0.05)
    after = b.transport()
    third = lanes(b.live())
    b.dev.press(STOP, 0.4)
    got = [lanes(b.bank(n)) for n in (0, 1)]
    return [entry("motion_goes_on", all(times) and set(states) == {4, 5} and after in (4, 5) and not b.m.asserts,
                  f"switched {times}, transport states {sorted(set(states))}, in the third pattern {after}, crashes {b.m.asserts}"),
            entry("each_pattern_keeps_its_motion", got == [1, 1] and third <= 1 and b.only_in_ram() == [0, 1],
                  f"motion lanes in patterns 0 and 1: {got}, in the running one {third}, only in RAM {b.only_in_ram()}")]


class HeldLoad:
    """The pattern load waits at `site`, a call in it, while `hold()` is on: a load that takes longer, whatever the emulator's timing."""

    AT = rec_chain.CODE_END - 0x40                          # FF, behind the patch's code

    def __init__(self, box, site):
        self.uc, self.waiting, self.passes_ended = box.m.uc, False, 0
        word = struct.unpack("<I", self.uc.mem_read(site, 4))[0]
        target = site + 8 + ((word & 0xFFFFFF) - ((word & 0x800000) << 1)) * 4
        code = spec.arm.assemble(f"""
        .org {self.AT:#x}
            push {{r0, r1}}
            ldr r1, =held
        wait:
            ldr r0, [r1]
            cmp r0, #0
            bne wait
            pop {{r0, r1}}
            b {target:#x}
        held:
            .word 0
        .pool
        """)
        (at, data), = code.sections
        self.held = code.symbols["held"]
        self.uc.mem_write(at, data)
        self.uc.mem_write(site, struct.pack("<I", spec.bl_word(site, at)))
        self.uc.ctl_remove_cache(site, site + 4)
        self.uc.hook_add(unicorn.UC_HOOK_CODE, self._waits, begin=code.symbols["wait"], end=code.symbols["wait"])
        self.uc.hook_add(unicorn.UC_HOOK_CODE, self._pass_ends, begin=rec_chain.PASS_END_HOOK, end=rec_chain.PASS_END_HOOK)

    def _waits(self, *_):
        self.waiting = True

    def _pass_ends(self, *_):
        self.passes_ended += 1

    def hold(self, on):
        self.uc.mem_write(self.held, struct.pack("<I", on))


def turn_knob(b, value):
    b.m.send([2, 1 if b.dev.synth else 0, 0, value, 0])
    b.run(0.06)


def case_late_load(payload, flash):
    """A knob turned at the start of a pattern: its pass ends one pattern later, when the chain is loading the next one. With the load held
    until then the recording is on in the next pattern all the same. REC or STOP during the load turns it off."""
    out = []
    for name, site, key, press_after_pass, on in (
            ("motion_goes_on_when_the_pass_ends_before_the_copy", spec.COPY_CALL, None, True, True),
            ("motion_goes_on_when_the_pass_ends_after_the_copy", spec.VOICE_END_CALL, None, True, True),
            ("rec_before_the_pass_ends_keeps_it_off", spec.VOICE_END_CALL, REC, False, False),
            ("rec_after_the_pass_ended_keeps_it_off", spec.VOICE_END_CALL, REC, True, False),
            ("stop_during_the_load_keeps_it_off", spec.VOICE_END_CALL, STOP, True, False)):
        b = RBox(payload, flash)
        load = HeldLoad(b, site)
        b.record()
        turn_knob(b, 90)
        started = b.transport()
        load.hold(True)
        there = b.wait_for(lambda: load.waiting, PASS + 1)
        early = load.passes_ended
        if press_after_pass:
            b.wait_for(lambda: load.passes_ended, PASS + 1)
        if key is not None:
            b.dev.press(key, 0.1)
        passes = load.passes_ended
        load.hold(False)
        b.run(0.3)
        state = b.transport()
        turn_knob(b, 40)
        again = b.transport()
        ok = started == 5 and there and early == 0 and passes == int(press_after_pass) and not b.m.asserts
        if on:
            ok = ok and (b.running(), state, again, lanes(b.live())) == (1, 4, 5, 1)
        else:
            ok = ok and state == again == (0 if key == STOP else 1)
        out.append(entry(name, ok, f"pass running {started == 5}, load held {there}, passes ended before it {early}, while it was held {passes}; pattern {b.running()}, "
                                   f"transport {state}, after a turned knob {again}, motion lanes {lanes(b.live())}, crashes {b.m.asserts}"))
    return out


def case_pass_over(payload, flash):
    """A motion recording's pass that ended before the chain's step (the pattern is repeated) stays off in the next pattern; its motion stays."""
    b = RBox(payload, flash, settings={0: {CHAIN_REPEAT: 2}})
    b.record()
    turn_knob(b, 90)
    started = b.transport()
    over = b.wait_for(lambda: b.transport() == 1, PASS + 1)
    before = b.running()
    there = b.switched(1, 3 * PASS)
    b.run(0.3)
    state = b.transport()
    turn_knob(b, 40)
    again = b.transport()
    return [entry("a_pass_over_before_the_chain_stays_off", started == 5 and over and before == 0 and there is not None and state == again == 1
                  and (lanes(b.bank(0)), lanes(b.live())) == (1, 0) and not b.m.asserts,
                  f"pass running {started == 5}, over in pattern {before}; pattern 1 reached {there is not None}, transport {state}, after a turned knob {again}, "
                  f"motion lanes in pattern 0 {lanes(b.bank(0))}, in the running one {lanes(b.live())}, crashes {b.m.asserts}")]


def case_boundary(payload, flash):
    """A pad shortly before the end: Korg's quantising puts it on step 16 of the old pattern or on step 1 of the new one, never lost. The
    firmware writes step 16 when the next pattern is already loaded; that one keeps its own step 16. A pad held over the end sounds on
    in the next pattern."""
    out, last = [], PARTS + STEPS + 15 * STEP_SIZE
    own = {2: dict(enumerate((1, 40, 90, 1, 64, 0, 0, 0), last))}
    for name, ahead, hold, want in (("late_note_on_the_last_step", 0.10, 0.05, ([15], [15])),
                                    ("early_note_on_the_first_step", 0.03, 0.05, ([], [0, 15])),
                                    ("held_note_goes_over_the_end", 0.10, 0.30, ([15], [0, 1, 15]))):
        b = RBox(payload, flash, settings=own)
        b.record()
        first = b.switched(1)
        if first is None:
            out.append(entry(name, False, "no switch while recording"))
            continue
        b.until(first + PASS - ahead)
        b.m.send([4, 0, 0, 100, 1])
        b.run(hold)
        b.m.send([4, 0, 0, 0, 0])
        b.switched(2, 1.0)
        b.run(0.5)
        got = (steps(b.bank(1)), steps(b.live()))
        kept = b.live()[last:last + STEP_SIZE] == b.before[2][last:last + STEP_SIZE]
        marked = 1 in b.only_in_ram()
        out.append(entry(name, got == want and kept and marked == bool(want[0]) and not b.m.asserts,
                         f"{ahead * 1000:.0f} ms before the end: steps in the old pattern {got[0]}, in the new one {got[1]}, "
                         f"its own step 16 kept {kept}, old pattern only in RAM {marked}, crashes {b.m.asserts}"))
    return out


def case_load_window(payload, flash):
    """A pad struck while the chain loads the next pattern (the engine's recording is off for that moment) is recorded like any other."""
    b = RBox(payload, flash)
    gates = []
    hook = b.m.uc.hook_add(unicorn.UC_HOOK_CODE, lambda *_: gates.append(b.now()), begin=rec_chain.GATE_HOOK, end=rec_chain.GATE_HOOK)
    b.record()
    if b.switched(1) is None or not gates:
        return [entry("a_pad_during_the_load_is_kept", False, "no switch while recording")]
    seen = {}
    for ms in (-2, 0, 1, 2, 3, 4, 6, 9):
        b.until(gates[-1] + PASS + ms / 1000)
        b.m.send([4, 0, 0, 100, 1])
        b.run(0.04)
        b.m.send([4, 0, 0, 0, 0])
        b.run(0.4)
        now = b.running()
        seen[ms] = steps(b.live())
        b.m.uc.mem_write(b.u32(0xC033E6A4) + 4, b.before[now])      # the next pad finds the pattern without this note
    b.m.uc.hook_del(hook)
    return [entry("a_pad_during_the_load_is_kept", all(got == [0] for got in seen.values()) and not b.m.asserts,
                  f"steps in the new pattern by ms after the chain step {seen}, crashes {b.m.asserts}")]


def case_carried(payload, flash):
    """What the sync group carries along is not taken for a recording: a mute and a sample changed in pattern 0 go along and stay in
    pattern 0; pattern 1 and 2 keep their own, though they play the carried ones."""
    part3 = PARTS + 2 * PART_SIZE
    own = {n: {part3 + MUTE: 0} for n in range(4)}
    b = RBox(payload, flash, settings=own)
    live = b.u32(0xC033E6A4) + 4
    sample = b.before[0][part3 + SAMPLE]
    b.m.uc.mem_write(live + part3 + MUTE, b"\1")
    b.m.uc.mem_write(live + part3 + SAMPLE, bytes([sample ^ 1]))
    b.record()
    seen = []
    for number in (1, 2):
        there = b.switched(number)
        b.run(0.2)
        now = b.live()
        seen.append((there is not None, now[part3 + MUTE], now[part3 + SAMPLE] ^ sample))
    b.dev.press(STOP, 0.4)
    zero = b.bank(0)
    return [entry("the_group_carries_while_recording", seen == [(True, 1, 1), (True, 1, 1)] and not b.m.asserts,
                  f"switched, mute, sample difference in patterns 1 and 2: {seen}, crashes {b.m.asserts}"),
            entry("the_edit_stays_in_its_pattern", (zero[part3 + MUTE], zero[part3 + SAMPLE] ^ sample) == (1, 1) and b.only_in_ram() == [0],
                  f"pattern 0: mute {zero[part3 + MUTE]}, sample difference {zero[part3 + SAMPLE] ^ sample}, only in RAM {b.only_in_ram()}"),
            entry("a_carried_value_is_no_edit", b.bank(1) == b.before[1] and b.bank(2) == b.before[2],
                  f"patterns 1 and 2 changed in {len(changed(b.bank(1), b.before[1]))} and {len(changed(b.bank(2), b.before[2]))} bytes")]


def case_mfx2(payload, flash):
    """MFX 2 on: its type is in the pattern in RAM, the pattern left behind keeps its own."""
    b = RBox(payload, flash)
    b.dev.press(TOUCH_SCALE, 0.4)
    on, playing = b.u32(mfx_switch.STATE), b.live()[MFX_TYPE]
    b.record()
    b.run(0.4)
    b.pad()
    there = b.switched(1)
    b.dev.press(STOP, 0.4)
    own, kept = b.before[0][MFX_TYPE], b.bank(0)[MFX_TYPE]
    return [entry("mfx2_is_not_recorded", on == 1 and playing != own and there is not None and kept == own and steps(b.bank(0)) and not b.m.asserts,
                  f"MFX 2 on {on}, type in RAM {playing}, the pattern's own {own}, after the switch {kept}, steps {steps(b.bank(0))}")]


def case_punch_out(payload, flash):
    """REC pressed again before the pattern ends: the pattern plays on, the chain switches, the notes stay."""
    b = RBox(payload, flash)
    b.record()
    b.run(0.4)
    b.pad()
    b.dev.press(REC, 0.1)
    state = b.transport()
    there = b.switched(1)
    b.run(0.1)
    after = b.transport()
    again = b.switched(2)
    b.dev.press(STOP, 0.4)
    return [entry("notes_stay_after_rec_is_off", state == 1 and there is not None and after == 1 and steps(b.bank(0)) and b.only_in_ram() == [0],
                  f"REC off: transport {state}; pattern 1 reached {there is not None}, transport {after}, steps in pattern 0 {steps(b.bank(0))}, only in RAM {b.only_in_ram()}"),
            entry("playback_records_nothing", again is not None and b.bank(1) == b.before[1] and not b.m.asserts,
                  f"pattern 2 reached {again is not None}, pattern 1 changed {len(changed(b.bank(1), b.before[1]))} bytes")]


def case_unsaved(payload, flash):
    """A pattern that is only in RAM counts as unsaved: the WRITE LED breathes, also on another pattern, and the stopped wheel browses.
    One WRITE puts all of them into the flash, and they are there after a restart."""
    b = RBox(payload, flash)
    b.record()
    b.run(0.4)
    b.pad()
    there = b.switched(1)
    b.run(0.4)
    b.pad(0.3)
    b.switched(2)
    b.dev.press(STOP, 0.4)
    marked = b.only_in_ram()
    b.turn(3, 0.6)                                          # pattern 5, as it is in the flash
    same = not changed(b.live(), b.bank(b.running()))
    away, elsewhere = b.led_values(), b.running()
    b.turn(-(elsewhere - 0), 0.6)
    back, notes = b.running(), steps(b.live())
    b.turn(1, 0.6)                                          # to one of its sync group it goes at once, as with any unsaved change
    grouped, still = b.view(), steps(b.bank(0))
    b.turn(-1, 0.6)
    b.turn(-1, 0.3)
    browsing = b.view()
    b.key("exit")
    b.save()
    left, in_flash, dark = b.only_in_ram(), [b.flash_block(n) == b.bank(n) for n in range(4)], b.led_values()
    kept_bank = b.bank(3) == b.before[3]
    out = [entry("led_breathes_on_another_pattern", there is not None and marked == [0, 1] and same and breathes(away),
                 f"only in RAM {marked}; pattern {elsewhere} without a change {same}, WRITE LED {away}"),
           entry("wheel_browses_from_it", back == 0 and notes and browsing == (0, 249, 1),
                 f"back on pattern {back} with steps {notes}, a click to a pattern of no group: running/chosen/pending {browsing}"),
           entry("wheel_in_the_group_keeps_it", grouped == (1, 1, 0) and notes and still == notes,
                 f"a click to pattern 1 of the group: running/chosen/pending {grouped}, steps in pattern 0 {still}"),
           entry("one_write_saves_them_all", left == [] and in_flash[:2] == [True, True] and dark == [0] and kept_bank and not b.m.asserts,
                 f"after WRITE on 0: only in RAM {left}, flash as the bank {in_flash}, LED {dark}, crashes {b.m.asserts}")]
    again = Box(payload, bytes(b.m.flash.mem))
    kept = [steps(bytes(again.m.uc.mem_read(again.slots + n * SIZE, SIZE))) for n in (0, 1)]
    return out + [entry("saved_after_a_restart", notes and kept[0] == notes and kept[1] and not again.m.asserts, f"after a restart: steps {kept}")]


def case_never_saved(payload, flash):
    """Off without WRITE: the flash was never touched, after the restart the patterns are as before the recording."""
    b = RBox(payload, flash)
    before = bytes(b.m.flash.mem[PATTERN_BANK_FLASH:PATTERN_BANK_FLASH + 250 * SIZE])
    b.record()
    b.run(0.4)
    b.pad()
    there = b.switched(1)
    b.dev.press(STOP, 0.4)
    marked = b.only_in_ram()
    after = bytes(b.m.flash.mem[PATTERN_BANK_FLASH:PATTERN_BANK_FLASH + 250 * SIZE])
    again = Box(payload, bytes(b.m.flash.mem))
    fresh = again.dev.read(rec_chain.MARKS_AT, rec_chain.MARKS_SIZE)
    return [entry("the_chain_writes_no_flash", there is not None and marked == [0] and after == before,
                  f"pattern 1 reached {there is not None}, only in RAM {marked}, pattern bank in the flash unchanged {after == before}"),
            entry("a_restart_has_no_marks", fresh == b"\xff" * rec_chain.MARKS_SIZE and not again.m.asserts, f"marks after a restart {fresh.hex()}")]


GROUPS = (case_notes, case_stays, case_motion, case_boundary, case_carried, case_mfx2, case_punch_out, case_unsaved, case_never_saved, case_load_window, case_late_load, case_pass_over)


def group_entries(payload, flash, i):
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
