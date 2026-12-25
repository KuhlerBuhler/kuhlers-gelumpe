# SPDX-License-Identifier: GPL-2.0-only
"""Build Mode's steps, takes and bookkeeping (script_build.s, script_build_take.s) against a model of the sampler around them."""
import hashlib
import re
import struct
import subprocess
import unittest
from pathlib import Path

from tools.patch import build_bench, build_mode

HEAD = 0x4A0
W, T = 998, 997
LEAD = 48           # TAKE_LEAD
DSP_TOP = 0x1C65EC0
EXIT, STOP, MENU, WRITE, BACK, LEFT, RIGHT, PLAY = range(8)
PADS = 0xC1030000
LEAVE, CONTINUE, NAME, CLEAR = range(1, 5)
NOTES = dict(LONG=1, STEPLONG=2, FULL=3, LOCKED=4, FAILED=5, NOTLOADED=6, SAVEFAILED=7, NOSAMPLES=12)
IDLE = 0xFF
CODE = None


def assembled():
    global CODE
    CODE = CODE or build_bench.assemble_alone()
    return CODE


class Sampler:
    """The firmware's sampler and the swap's orders. A take's sound depends on what slot W holds and on the live pattern, so a
    result shows from which input it was made."""

    def __init__(self, peak=8000, free=0x1900000, tail=700):
        self.peak, self.free, self.tail = peak, free, tail
        self.loaded, self.saved, self.log = {}, {}, []
        self.fail = {}          # order -> how many more times it fails
        self.stuck = set()      # orders the card task never answers
        self.stays = False      # the firmware's window ignores EXIT
        self.unloaded = 0x1900000   # the free memory once everything else is out
        self.window = 0
        self.dsp = bytearray(struct.pack("<8I", DSP_TOP - 4, *range(1, 8)))       # what stands from 0xFF903208 on
        self.source = 0xC1020000
        self.kept = None        # the live pattern while the pads play a slot
        stubs = {
            build_mode.FIRMWARE["TRANSPORT"]: lambda b, *_: b.symbols["HW_TRANSPORT"],
            build_mode.FIRMWARE["STOP"]: self.stop, build_mode.FIRMWARE["START_TAKE"]: self.start,
            build_mode.FIRMWARE["SOURCE_MANAGER"]: lambda b, *_: self.source,
            build_mode.FIRMWARE["DSP_READ"]: self.dsp_read, build_mode.FIRMWARE["DSP_WRITE"]: self.dsp_write,
            build_mode.FIRMWARE["FREE_NATIVE"]: lambda b, *_: self.free,
            build_mode.FIRMWARE["BIND_PADS"]: self.bind_pads, build_mode.FIRMWARE["UNBIND_PADS"]: self.unbind_pads,
            build_mode.FIRMWARE["PADS_OBJECT"]: lambda b, *_: PADS,
            build_mode.FIRMWARE["PAD_MODE"]: lambda b, pads, mode, *_: b.write(pads + 0x308, mode),
            build_mode.FIRMWARE["SELECT_PART"]: lambda b, selection, part, *_: b.write(selection + 0x14, part, 1),
            build_mode.FIRMWARE["SET_LENGTH"]: lambda b, pattern, bars, *_: b.write(pattern + 4 + 37, bars, 1),
            "SC_LOAD": lambda b, _, source, *__: b.uc.mem_write(build_bench.PATTERN_OBJECT + 4, bytes(b.uc.mem_read(source, 0x4000))),
            "script_press_key_glue": self.press,
        }
        self.b = b = build_bench.Bench(assembled(), stubs=stubs)
        template = bytearray(0x4000)
        template[34:36], template[38] = struct.pack("<H", 1200), 0
        b.uc.mem_write(build_mode.FIRMWARE["TEMPLATE"], bytes(template))
        b.open()
        b.uc.mem_write(build_bench.PATTERN_OBJECT + 4, bytes(template))
        b.call("bld_keep_live")
        b.write(b.symbols["LM_OS_TICKS"], 1000)
        b.write(build_mode.FIRMWARE["CURSOR_AT"], 0x100000)
        b.write(build_mode.FIRMWARE["DSP_TOP"], DSP_TOP)
        b.write(build_mode.FIRMWARE["SELECTION"], PADS + 0x400)
        b.write(PADS + 0x414, 5, 1)
        b.write(PADS + 0x308, 2)
        b.write(self.source + 0x3FC, 501)

    # ---- the firmware
    def transport(self, value=None):
        at = self.b.symbols["HW_TRANSPORT"]
        if value is None:
            return self.b.read(at)
        self.b.write(at, value)

    def screen(self, window):
        self.window = window
        self.b.write(build_bench.SCREENS + 0x24, window)

    def dsp_read(self, b, at, buffer, halfwords, area):
        assert (at, halfwords, area) == (0xFF903208, 16, 2)
        b.uc.mem_write(buffer, bytes(self.dsp))

    def dsp_write(self, b, at, buffer, halfwords, *_):
        assert at == 0xFF903208 and self.transport() != 11
        if halfwords >= 16:
            self.dsp[:] = b.uc.mem_read(buffer, halfwords * 2)

    @property
    def limit(self):
        return struct.unpack_from("<I", self.dsp)[0]

    def bind_pads(self, b, model, slot, *_):
        assert model == self.source and slot in self.loaded and self.kept is None and self.transport() == 0
        self.kept = bytes(b.uc.mem_read(build_bench.PATTERN_OBJECT + 4, 0x4000))
        b.uc.mem_write(build_bench.PATTERN_OBJECT + 4, b"\xEE" * 0x4000)
        b.write(model + 0x3FC, slot)

    def unbind_pads(self, b, model, *_):
        b.uc.mem_write(build_bench.PATTERN_OBJECT + 4, self.kept)
        self.kept = None

    def start(self, b, transport, variant, *_):
        assert variant == 1 and b.read(self.source + 0x708) == 1
        self.stereo = b.read(self.source + 0x704)
        self.sound = self.render(self.limit - 0x100000)
        self.log.append(("take", b.word("STEP")))
        self.transport(11)
        return 1

    def render(self, size):
        """Noise with silence before and behind it, from what plays: slot W and the live pattern without the bytes of its name."""
        b = self.b
        live = bytearray(b.uc.mem_read(build_bench.PATTERN_OBJECT + 4, 0x4000))
        live[0x10:0x20], live[0x3C:0x40] = bytes(16), bytes(4)
        key = hashlib.sha256(bytes(live) + self.loaded.get(W, b"")).digest()
        frame = 4 if self.stereo else 2
        frames = size // frame
        noise = (hashlib.shake_128(key).digest(4096) * (size // 4096 + 1))[:size]
        values = [int(v * self.peak / 32768) for v in struct.unpack(f"<{size // 2}h", noise)]
        lead, tail = 500 * frame // 2, (frames - self.tail) * frame // 2
        values[:lead] = [0] * lead
        values[tail:] = [0] * (len(values) - tail)
        return struct.pack(f"<{size // 2}h", *values)

    def stop(self, b, *_):
        if self.transport() == 11:
            self.transport(12)
            self.screen(0x2A)
        elif self.transport() != 12:
            self.transport(0)

    def press(self, b, key, *_):
        assert key == 0x0D and b.word("PRESS") == 1
        if self.window and not self.stays:
            self.screen(0)
            self.transport(0)

    # ---- the card task
    def orders(self):
        b = self.b
        order = b.word("ORDER")
        if not 1 <= order <= 8 or b.word("RESULT"):
            return
        if order in (2, 5) and self.window or order in self.stuck:
            return
        if b.word("CANCEL") == 1:
            b.set(RESULT=2)
            return
        assert order == 8 or self.kept is None, "the pads still play what the order changes"
        self.log.append((order, b.word("OSLOT")))
        if self.fail.get(order):
            self.fail[order] -= 1
            b.set(RESULT=2)
            return
        slot, entry = b.word("OSLOT"), b.word("OENTRY")
        if order == 1:
            assert self.transport() == 12 and len(self.sound) + HEAD <= b.word("TALLOC")
            b.uc.mem_write(entry, bytes(HEAD) + self.sound)
            b.set(TPCM=len(self.sound), TSTART=0x100000)
        elif order == 2:
            assert slot not in self.loaded, "an order 2 needs an empty slot"
            self.loaded[slot] = bytes(b.uc.mem_read(entry, HEAD + b.word("TPCM")))
        elif order == 3:
            self.loaded.pop(slot, None)
        elif order == 4:
            name = bytes(b.uc.mem_read(build_mode.at("NAME"), 16)).split(b"\0")[0].decode()
            self.saved[slot] = (name, self.loaded[slot])
        elif order == 5:
            self.free = self.unloaded
        elif order == 7:
            b.set(LOW=-1)
        elif order == 8 and entry & 2:
            b.uc.mem_write(build_mode.at("NAME"), b"SAMPLE001".ljust(16, b"\0"))
        elif order == 8:
            taken = set(self.saved) | {W, T}
            wanted = range(slot, 499, -1) if entry & 1 else range(slot, 999)
            b.set(OSLOT=next((s for s in wanted if s not in taken), 0xFFFF))
        b.set(RESULT=1)

    def frame(self, count=1):
        b = self.b
        for _ in range(count):
            b.write(b.symbols["LM_OS_TICKS"], b.read(b.symbols["LM_OS_TICKS"]) + 40)
            self.orders()
            b.frame()

    def settle(self, frames=3000):
        """Runs until Build Mode waits for a key again."""
        self.frame()
        for _ in range(frames):
            if self.b.word("WSTEP") == IDLE and not self.b.word("REST") % 255:
                return self
            self.frame()
        raise AssertionError(f"WSTEP {self.b.word('WSTEP')} did not end: {self.log[-5:]}")

    def key(self, which, settle=True):
        at = build_mode.at("EVIN") + which
        self.b.write(at, self.b.read(at, 1) + 1, 1)
        return self.settle() if settle else self.frame()

    def turn(self, clicks):
        self.b.set(WHEELIN=self.b.word("WHEELIN") + clicks)
        self.frame()
        return self.settle()

    def press_together(self, *keys):
        """Keys that went down between two frames."""
        for which in keys:
            at = build_mode.at("EVIN") + which
            self.b.write(at, self.b.read(at, 1) + 1, 1)
        self.frame()

    def takes(self):
        return [step for what, step in self.log if what == "take"]

    # ---- looking at it
    def edit(self, value):
        self.b.pattern_byte(0x900, value)

    def live(self):
        return bytes(self.b.uc.mem_read(build_bench.PATTERN_OBJECT + 4, 0x4000))

    def result(self, step):
        """The entry of a step's result."""
        row = self.b.row(step - 1 + self.b.word("HASBASE"))
        return bytes(self.b.uc.mem_read(row[0], HEAD + row[1])) if row[0] else None

    def steps(self, count):
        """Records `count` steps, each with a pattern of its own, and opens the one behind them."""
        for n in range(count):
            self.edit(10 + self.b.word("STEP"))
            self.key(WRITE)
            assert self.b.word("PROMPT") == CONTINUE, self.b.word("NOTE")
            self.key(WRITE)
        return self

    def check_lease(self, test):
        """No two things in the lease share a byte, and every one lies in it."""
        b, spans = self.b, []
        for i in range(b.word("COUNT") + 1 + b.word("HASBASE")):
            row = b.row(i)
            if row[2]:
                spans.append((row[2], row[2] + 0x4000, f"pattern {i}"))
            if row[0]:
                spans.append((row[0], row[0] + row[9], f"entry {i}"))
                test.assertLessEqual(HEAD + row[1], row[9])
        spans.sort()
        for (_, end, a), (start, _, c) in zip(spans, spans[1:]):
            test.assertLessEqual(end, start, f"{a} reaches into {c}")
        test.assertGreaterEqual(spans[0][0], build_mode.LEASE)
        test.assertLessEqual(spans[-1][1], build_mode.TABLE)


@unittest.skipUnless(build_bench.Uc, "needs unicorn")
class BuildSteps(unittest.TestCase):
    def test_write_records_the_step_and_asks(self):
        s = Sampler()
        s.key(WRITE)
        self.assertEqual((s.b.word("ACTIVE"), s.b.word("PROMPT"), s.b.word("BUSY"), s.b.word("CHOICE")), (4, CONTINUE, 0, 1))
        self.assertEqual(s.loaded[W], s.result(1))
        self.assertEqual(s.transport(), 0)
        s.check_lease(self)
        # 4 steps at 120 BPM and 6 24ths a step: half a second, and the spare frames the DSP needs
        self.assertEqual(s.b.row(0)[1], (LEAD + 24000 + 2) * 2)
        self.assertEqual(struct.unpack("<8I", s.dsp), (DSP_TOP - 4, *range(1, 8)), "Korg's own recording needs the end back")

    def test_continue_opens_an_empty_step_on_the_result(self):
        s = Sampler().steps(1)
        self.assertEqual((s.b.word("STEP"), s.b.word("COUNT"), s.b.word("ACTIVE"), s.b.word("PROMPT")), (2, 1, 1, 0))
        self.assertEqual(s.b.pattern_byte(0x808, size=2), W)
        self.assertEqual((s.b.pattern_byte(0x830), s.b.pattern_byte(0x833), s.b.pattern_byte(0x834), s.b.pattern_byte(0x801), s.b.pattern_byte(37)), (1, 1, 61, 0, 3))
        self.assertEqual(s.b.pattern_byte(0x900), 0)
        self.assertEqual(s.b.pattern_byte(34, size=2), 1200)
        s.check_lease(self)

    def test_exit_at_the_question_drops_the_take(self):
        s = Sampler().steps(1)
        first = s.result(1)
        s.key(WRITE)
        s.key(EXIT)
        self.assertEqual((s.b.word("ACTIVE"), s.b.word("PROMPT"), s.b.word("STEP"), s.b.word("COUNT")), (1, 0, 2, 1))
        self.assertEqual(s.loaded[W], first)
        self.assertIsNone(s.result(2))
        s.key(WRITE)
        self.assertEqual(s.b.word("PROMPT"), CONTINUE)

    def test_dropping_the_first_take_leaves_the_slot_empty(self):
        s = Sampler()
        s.key(WRITE)
        s.key(EXIT)
        self.assertNotIn(W, s.loaded)
        self.assertEqual(s.b.word("INW"), 0)

    def test_save_takes_the_name_and_a_free_number(self):
        s = Sampler().steps(1)
        s.saved[500] = s.saved[502] = ("", b"")
        s.edit(77)
        s.key(WRITE)
        s.turn(1)
        self.assertEqual(s.b.word("CHOICE"), 0)
        s.key(WRITE)
        self.assertEqual((s.b.word("PROMPT"), s.b.word("TARGET")), (NAME, 501))
        s.key(LEFT)
        self.assertEqual(s.b.word("CURSOR"), 16)
        s.turn(1)
        self.assertEqual(s.b.word("TARGET"), 503)
        s.turn(-1)
        self.assertEqual(s.b.word("TARGET"), 501)
        s.key(RIGHT)
        s.turn(1)
        for _ in range(9):
            s.key(RIGHT)
        s.key(RIGHT)
        s.turn(2)
        result = s.result(2)
        s.key(WRITE)
        self.assertEqual(s.saved[501], ("TAMPLE001 B", result))
        self.assertNotIn(W, s.loaded)
        self.assertEqual((s.b.word("ACTIVE"), s.b.word("LOW")), (0xFFFFFFFF, 0xFFFFFFFF))

    def test_a_failed_save_brings_the_result_back(self):
        s = Sampler()
        s.key(WRITE)
        s.turn(1)
        s.key(WRITE)
        s.fail[4] = 1
        s.key(WRITE)
        self.assertEqual((s.b.word("PROMPT"), s.b.word("NOTE")), (NAME, NOTES["SAVEFAILED"]))
        self.assertEqual(s.loaded, {W: s.result(1)})
        s.key(WRITE)
        self.assertIn(500, s.saved)


@unittest.skipUnless(build_bench.Uc, "needs unicorn")
class BuildFailures(unittest.TestCase):
    def test_a_key_calls_the_take_off(self):
        for which in (EXIT, STOP):
            s = Sampler()
            s.key(WRITE, settle=False)
            s.b.until(lambda: s.transport() == 11 or s.orders())
            s.key(which)
            self.assertEqual((s.b.word("ACTIVE"), s.b.word("PROMPT"), s.b.word("NOTE") % 255, s.transport(), s.window), (1, 0, 0, 0, 0))
            self.assertIsNone(s.result(1))
            self.assertEqual(s.limit, DSP_TOP - 4)

    def test_a_key_ends_the_wait_for_a_sample_that_never_loads(self):
        for which in (EXIT, STOP):
            s = Sampler()
            s.b.loading = True
            s.key(WRITE, settle=False)
            s.frame(200)
            self.assertEqual((s.b.word("BUSY"), s.b.word("ACTIVE"), s.takes()), (2, 1, []))
            s.key(which)
            self.assertEqual((s.b.word("BUSY"), s.b.word("ACTIVE"), s.b.word("NOTE") % 255, s.takes()), (0, 1, 0, []))
            s.b.loading = False
            s.key(WRITE)
            self.assertEqual(s.b.word("PROMPT"), CONTINUE)

    def test_the_wait_for_samples_ends_when_nothing_moves(self):
        s = Sampler()
        s.b.loading = True
        s.key(WRITE, settle=False)
        for done in range(1, 7):
            s.b.swap("J_DONE", done * 0x1000)
            s.frame(200)
            self.assertEqual((s.b.word("BUSY"), s.b.word("NOTE") % 255), (2, 0), "a long load is no standstill")
        s.settle(60)
        self.assertEqual((s.b.word("BUSY"), s.b.word("ACTIVE"), s.b.word("NOTE"), s.takes()), (0, 1, NOTES["NOSAMPLES"], []))

    def test_a_chain_whose_samples_never_load_keeps_the_mark(self):
        s = Sampler().steps(3)
        s.turn(-3)
        s.edit(99)
        s.turn(3)
        before = s.takes()
        s.b.loading = True
        s.key(WRITE)
        self.assertEqual((s.b.word("BUSY"), s.b.word("ACTIVE"), s.b.word("STEP"), s.b.word("FLAGS") & 1), (0, 1, 4, 1))
        self.assertEqual((s.b.word("NOTE"), s.takes()), (NOTES["NOSAMPLES"], before))
        s.check_lease(self)

    def test_a_take_that_cannot_be_read(self):
        s = Sampler()
        s.fail[1] = 1
        s.key(WRITE)
        self.assertEqual((s.b.word("ACTIVE"), s.b.word("NOTE"), s.b.word("BUSY")), (1, NOTES["FAILED"], 0))

    def test_one_failed_install_is_tried_again_and_two_are_told(self):
        s = Sampler()
        s.fail[2] = 1
        s.key(WRITE)
        self.assertEqual((s.b.word("PROMPT"), s.b.word("NOTE") % 255), (CONTINUE, 0))
        s = Sampler()
        s.fail[2] = 2
        s.key(WRITE)
        self.assertEqual((s.b.word("PROMPT"), s.b.word("NOTE")), (CONTINUE, NOTES["NOTLOADED"]))
        self.assertIsNotNone(s.result(1))
        self.assertIsNone(s.kept, "slot W is empty, the pads keep the pattern")

    def test_an_order_without_an_answer_keeps_the_pattern_and_the_steps(self):
        for order in (1, 2, 5):
            with self.subTest(order=order):
                s = Sampler(free=1000 if order == 5 else 0x1900000).steps(2)
                s.free = 1000 if order == 5 else s.free
                s.edit(14)
                before, live = [s.result(n) for n in (1, 2)], s.live()
                s.stuck.add(order)
                s.key(WRITE)
                self.assertEqual((s.b.word("NOTE"), s.b.word("WHY"), s.b.word("BUSY"), s.b.word("STEP")), (NOTES["FAILED"], order, 0, 3))
                taken = order == 2
                self.assertEqual((s.b.word("ACTIVE"), s.b.word("PROMPT")), (4, CONTINUE) if taken else (1, 0))
                self.assertEqual([s.result(n) for n in (1, 2)], before)
                self.assertEqual(s.live(), live)
                self.assertEqual(s.result(3) is not None, taken)
                log = list(s.log)
                s.key(WRITE)
                self.assertEqual((s.b.word("NOTE"), s.log), (NOTES["LOCKED"], log), "no second order next to the open one")
                s.stuck.clear()
                s.settle()
                self.assertEqual(s.b.word("ORDER"), 0)
                if taken:
                    s.key(EXIT)
                s.key(WRITE)
                self.assertEqual((s.b.word("PROMPT"), s.b.word("STEP")), (CONTINUE, 3))
                self.assertIsNotNone(s.result(3))

    def test_a_chain_without_an_answer_keeps_every_step(self):
        s = Sampler().steps(3)
        s.edit(14)
        before = [s.result(n) for n in (1, 2, 3)]
        s.turn(-2)
        s.edit(99)
        s.turn(2)
        s.stuck.add(1)
        s.key(WRITE)
        self.assertEqual((s.b.word("NOTE"), s.b.word("ACTIVE"), s.b.word("STEP"), s.b.word("FLAGS") & 1), (NOTES["FAILED"], 1, 4, 1))
        self.assertEqual([s.result(n) for n in (1, 2, 3)], before)
        self.assertEqual(s.b.pattern_byte(0x900), 14)
        s.stuck.clear()
        s.settle()
        s.key(WRITE)
        self.assertEqual((s.b.word("STEP"), s.b.word("FLAGS") & 1, s.b.pattern_byte(0x900)), (4, 0, 14))
        s.check_lease(self)

    def test_leaving_works_while_an_order_is_out(self):
        s = Sampler()
        s.stuck.add(1)
        s.key(WRITE)
        s.key(EXIT)
        s.key(WRITE)
        self.assertEqual(s.b.word("ACTIVE"), 0xFFFFFFFF)
        self.assertEqual(s.b.word("ORDER"), 1, "the memory stays out while the order may write into it")
        s.stuck.clear()
        s.settle()
        s.frame(20)
        self.assertEqual(s.b.word("LOW"), 0xFFFFFFFF)

    def test_a_window_that_stays_does_not_cost_the_take(self):
        s = Sampler()
        s.stays = True
        s.key(WRITE, settle=False)
        s.frame(400)
        self.assertNotEqual(s.b.word("ACTIVE"), 0xFFFFFFFF)
        s.stays = False
        s.screen(0)
        s.transport(0)
        s.settle()
        self.assertEqual((s.b.word("ACTIVE"), s.b.word("PROMPT")), (4, CONTINUE))
        self.assertIsNotNone(s.result(1))

    def test_too_little_sample_memory_unloads_once(self):
        s = Sampler(free=1000)
        s.key(WRITE)
        self.assertEqual(s.b.word("PROMPT"), CONTINUE)
        self.assertEqual(sum(order == 5 for order, _ in s.log), 1)


@unittest.skipUnless(build_bench.Uc, "needs unicorn")
class BuildHistory(unittest.TestCase):
    def test_going_back_shows_the_step_and_menu_loads_its_input(self):
        s = Sampler().steps(3)
        s.edit(14)
        s.turn(-2)
        self.assertEqual((s.b.word("STEP"), s.b.pattern_byte(0x900)), (2, 12))
        s.key(MENU)
        self.assertEqual(s.loaded[W], s.result(1))
        s.turn(2)
        self.assertEqual(s.b.pattern_byte(0x900), 14)
        s.key(MENU)
        self.assertEqual(s.loaded[W], s.result(3))
        s.check_lease(self)

    def test_a_changed_step_is_recorded_again_with_all_behind_it(self):
        s = Sampler().steps(3)
        s.edit(14)
        clean = Sampler()
        for value in (11, 99, 13):
            clean.edit(value)
            clean.key(WRITE)
            clean.key(WRITE)
        before = [s.result(n) for n in (1, 2, 3)]
        s.turn(-2)
        s.edit(99)
        s.turn(2)
        self.assertEqual(s.b.word("FLAGS") & 1, 1)
        self.assertEqual([s.result(n) for n in (1, 2, 3)], before)
        s.key(WRITE)
        self.assertEqual([entry for entry in s.log if entry[0] == "take"][-2:], [("take", 2), ("take", 3)])
        self.assertEqual([s.result(n) for n in (1, 2, 3)], [clean.result(n) for n in (1, 2, 3)])
        self.assertEqual((s.b.word("STEP"), s.b.pattern_byte(0x900), s.b.word("FLAGS") & 1, s.b.word("ACTIVE")), (4, 14, 0, 1))
        self.assertEqual(s.loaded[W], s.result(3))
        s.check_lease(self)

    def test_a_longer_and_a_shorter_step_move_what_lies_below(self):
        for clicks in (4, -2):
            s = Sampler().steps(3)
            s.edit(14)
            s.turn(-2)
            s.b.set(SEL=s.b.word("SEL") + clicks)
            s.key(WRITE)
            s.turn(2)
            s.key(WRITE)
            s.check_lease(self)
            self.assertEqual(s.b.pattern_byte(0x900), 14)
            for step, value in ((2, 12), (1, 11), (3, 13)):
                s.turn(step - s.b.word("STEP"))
                self.assertEqual(s.b.pattern_byte(0x900), value)
            self.assertEqual(s.b.row(1)[1], (LEAD + (4 + clicks) * 6000 + 2) * 2)

    def test_exit_in_a_chain_keeps_what_is_done(self):
        s = Sampler().steps(3)
        s.turn(-3)
        s.edit(99)
        s.turn(3)
        s.key(WRITE, settle=False)
        for _ in range(500):
            if s.transport() == 11 and s.b.word("STEP") == 2:
                break
            s.frame()
        s.key(EXIT)
        self.assertEqual((s.b.word("ACTIVE"), s.b.word("STEP"), s.b.word("FLAGS") & 1), (1, 4, 1))
        self.assertEqual([bool(s.b.row(i)[5]) for i in range(3)], [False, True, False])
        self.assertEqual(s.loaded[W], s.result(3))
        s.check_lease(self)
        s.key(WRITE)
        self.assertEqual(s.b.word("FLAGS") & 1, 0)

    def test_a_full_history_asks_and_starts_over_on_the_last_result(self):
        s = Sampler()
        s.b.set(SEL=1)
        s.steps(15)
        s.edit(40)
        s.key(WRITE)
        s.key(WRITE)
        self.assertEqual((s.b.word("PROMPT"), s.b.word("CONFIRM")), (CLEAR, 2))
        s.key(EXIT)
        self.assertEqual(s.b.word("PROMPT"), CONTINUE)
        last = s.result(16)
        s.key(WRITE)
        s.key(WRITE)
        self.assertEqual((s.b.word("PROMPT"), s.b.word("HASBASE"), s.b.word("STEP"), s.b.word("COUNT")), (0, 1, 1, 0))
        self.assertEqual((s.loaded[W], s.b.word("INW")), (last, 1))
        self.assertEqual(s.b.pattern_byte(0x808, size=2), W)
        self.assertEqual(bytes(s.b.uc.mem_read(s.b.row(0)[0], len(last))), last)
        s.check_lease(self)
        s.steps(2)
        s.turn(-2)
        s.key(MENU)
        self.assertEqual(s.loaded[W], last)
        s.check_lease(self)

    def test_no_room_asks_before_the_take(self):
        s = Sampler()
        s.b.set(SEL=32, SET=3)
        s.steps(1)
        for n in range(20):
            s.key(WRITE)
            if s.b.word("PROMPT") == CLEAR:
                break
            self.assertEqual(s.b.word("PROMPT"), CONTINUE)
            s.key(WRITE)
            if s.b.word("PROMPT") == CLEAR:
                break
        self.assertEqual(s.b.word("PROMPT"), CLEAR)
        s.check_lease(self)
        s.key(MENU)
        self.assertEqual(s.b.word("HASBASE"), 1)
        s.check_lease(self)


    def test_a_changed_option_counts_as_a_change_and_stays_with_its_step(self):
        s = Sampler().steps(3)
        s.turn(-3)
        s.b.set(FADE=25)
        s.turn(3)
        self.assertEqual((s.b.word("FLAGS") & 1, s.b.word("FADE")), (1, 10))
        s.turn(-3)
        self.assertEqual((s.b.word("FLAGS") & 1, s.b.word("FADE")), (0, 25))

    def test_write_on_an_older_step_records_that_one_only(self):
        s = Sampler().steps(3)
        s.edit(14)
        s.turn(-2)
        others = s.result(1), s.result(3)
        s.edit(77)
        s.key(WRITE)
        self.assertEqual(s.takes()[3:], [2])
        self.assertEqual((s.b.word("STEP"), s.b.word("COUNT"), s.b.pattern_byte(0x900)), (2, 3, 77))
        self.assertEqual((s.result(1), s.result(3)), others)
        s.turn(2)
        self.assertEqual((s.b.word("FLAGS") & 1, s.b.pattern_byte(0x900)), (1, 14))

    def test_a_dial_that_never_rests_leaves_every_pattern_with_its_step(self):
        s = Sampler().steps(3)
        s.edit(14)
        for clicks in (-1, -1, -1, 2, -1, 1):
            s.b.set(WHEELIN=s.b.word("WHEELIN") + clicks)
            s.settle()
        s.settle()
        self.assertEqual((s.b.word("STEP"), s.b.pattern_byte(0x900)), (3, 13))
        for step, value in ((1, 11), (2, 12), (4, 14)):
            s.turn(step - s.b.word("STEP"))
            self.assertEqual((s.b.pattern_byte(0x900), s.b.word("FLAGS") & 1), (value, 0))

    def test_a_chain_without_sample_memory_ends_like_exit(self):
        s = Sampler().steps(3)
        s.turn(-3)
        s.edit(99)
        s.turn(3)
        s.key(WRITE, settle=False)
        s.b.until(lambda: s.transport() == 11 or s.orders())
        while s.transport() == 11:
            s.frame()
        s.free = s.unloaded = 1000
        s.settle()
        self.assertEqual((s.b.word("NOTE"), s.b.word("ACTIVE"), s.b.word("STEP"), s.b.word("FLAGS") & 1), (NOTES["FULL"], 1, 4, 1))
        self.assertEqual(s.takes()[3:], [1])
        s.check_lease(self)


class Quiet(Sampler):
    """A sampler that records silence, for takes of megabytes."""

    def __init__(self, tempo, beat, steps):
        super().__init__()
        self.b.pattern_byte(34, tempo, 2)
        self.b.pattern_byte(38, beat)
        self.b.set(SEL=steps, SET=1, FADE=0)

    def render(self, size):
        return bytes(size)


@unittest.skipUnless(build_bench.Uc, "needs unicorn")
class BuildLengths(unittest.TestCase):
    def test_the_length_of_a_selection_follows_beat_and_tempo(self):
        s = Sampler()
        for beat, ticks in enumerate((6, 3, 8, 4, 12)):
            s.b.pattern_byte(38, beat)
            for tempo in (200, 1200, 1234, 3000):
                s.b.pattern_byte(34, tempo, 2)
                for steps in (1, 7, 16, 64):
                    self.assertEqual(s.b.call("bld_frames", steps), steps * ticks * 1200000 // tempo, (beat, tempo, steps))
                    self.assertEqual(s.b.call("bld_steps_within", steps * ticks * 1200000 // tempo), steps)

    def test_the_longest_first_take(self):
        """Its room twice, so that it can be recorded again: 29.0 BPM fits, 28.9 does not."""
        for tempo, starts in ((290, True), (289, False)):
            s = Quiet(tempo, 4, 64)
            s.key(WRITE, settle=False)
            s.b.until(lambda: s.transport() == 11 or s.b.word("NOTE") == NOTES["LONG"] or s.orders())
            self.assertEqual((s.takes(), s.b.word("ACTIVE")), (([1], 2) if starts else ([], 1)), tempo)

    def test_the_longest_take_with_a_step_before_it(self):
        for tempo, prompt in ((218, 0), (217, CLEAR)):
            s = Quiet(tempo, 4, 32)
            s.key(WRITE)
            s.key(WRITE)
            self.assertEqual((s.b.word("PROMPT"), s.b.word("NOTE")), (prompt, 0), tempo)
            if prompt:
                s.key(WRITE)
                self.assertEqual((s.b.word("HASBASE"), s.b.word("STEP")), (1, 1))
            s.key(WRITE)
            self.assertEqual(s.b.word("PROMPT"), CONTINUE)
            s.check_lease(self)

    def test_how_many_steps_the_history_holds(self):
        for tempo, first, later in ((1200, 15, 14), (1250, 16, 15)):
            s = Quiet(tempo, 0, 64)
            for steps in (first, later):
                done = 0
                while s.b.word("PROMPT") != CLEAR:
                    s.key(WRITE)
                    done += s.b.word("PROMPT") == CONTINUE
                    s.key(WRITE)
                self.assertEqual(done, steps, tempo)
                s.check_lease(self)
                s.key(WRITE)


@unittest.skipUnless(build_bench.Uc, "needs unicorn")
class BuildKeys(unittest.TestCase):
    def test_a_key_from_before_the_question_does_not_answer_it(self):
        for other in (MENU, WRITE):
            s = Sampler().settle()
            s.press_together(EXIT, other)
            s.settle()
            self.assertEqual((s.b.word("PROMPT"), s.b.word("ACTIVE"), s.log), (LEAVE, 1, []))
            s.key(other)
            self.assertEqual(s.b.word("ACTIVE"), 0xFFFFFFFF)

    def test_the_clicks_of_several_frames_add_up(self):
        s = Sampler().settle()
        s.b.set(PAGE=1)
        for clicks in (3, 5, -2):
            s.b.set(WHEELIN=s.b.word("WHEELIN") + clicks)
            s.frame()
        self.assertEqual(s.b.word("SEL"), 10)


@unittest.skipUnless(build_bench.Uc, "needs unicorn")
class BuildShape(unittest.TestCase):
    def shaped(self, tail=700, **words):
        s = Sampler(tail=tail)
        s.b.set(**words)
        s.key(WRITE)
        entry = s.result(1)
        stereo = words.get("SET", 2) & 1
        return s, struct.unpack_from("<4I", entry, 0x28), struct.unpack(f"<{(len(entry) - HEAD) // 2}h", entry[HEAD:]), 2 + 2 * stereo, entry[0x34]

    def test_level_fade_and_points(self):
        frames = 24000
        for stereo in (0, 1):
            s, points, pcm, size, one_shot = self.shaped(tail=0, SET=2 | stereo, FADE=10, LOOP=-1)
            channels = 1 + stereo
            raw = struct.unpack(f"<{len(s.sound) // 2}h", s.sound)[LEAD * channels:]
            pcm = pcm[LEAD * channels:]
            peak = max(abs(v) for v in raw[:frames * channels])
            gain = (32393 << 16) // peak
            for i in (0, 500, 4000, 23000, 23290, 23295, frames - 480, frames - 100, frames - 1):
                want = raw[i * channels] * gain >> 16
                if i >= frames - 480:
                    want = want * ((frames - 1 - i) * ((1 << 24) // 480) >> 8) >> 16
                self.assertAlmostEqual(pcm[i * channels], want, delta=1, msg=i)
            self.assertLessEqual(max(map(abs, pcm[:frames * channels])), 32393)
            self.assertEqual((points[0], points[2], points[1], one_shot), (LEAD * size, (frames - 1) * size, (frames - 1) * size, 1))

    def test_cut_silence(self):
        _, points, *_ = self.shaped(SET=2 | 3 << 2)
        self.assertAlmostEqual(points[0] // 2, 500, delta=3)
        self.assertAlmostEqual((points[0] + points[2]) // 2, LEAD + 24002 - 700 - 1, delta=3)

    def test_loop_keeps_the_end_free_of_the_fade(self):
        s, points, pcm, _, one_shot = self.shaped(SET=0, LOOP=12000)
        self.assertEqual((points[0], points[1], one_shot), (LEAD * 2, 24000, 0))
        self.assertEqual(struct.pack(f"<{len(pcm)}h", *pcm), s.sound)

    def test_cut_silence_never_cuts_into_the_loop(self):
        for loop, start in ((12000, 500), (48, LEAD + 48)):
            s, points, *_, one_shot = self.shaped(SET=2 | 3 << 2, LOOP=loop)
            self.assertAlmostEqual(points[0] // 2, start, delta=3)
            self.assertEqual((points[0] + points[1], one_shot), ((LEAD + loop) * 2, 0))
            self.assertAlmostEqual((points[0] + points[2]) // 2, LEAD + 24002 - 700 - 1, delta=3)

    def test_a_silent_take_stays_as_it_is(self):
        s = Sampler(peak=0)
        s.b.set(SET=2 | 3 << 2)
        s.key(WRITE)
        self.assertEqual(s.b.row(0)[6:8], [LEAD, LEAD + 24000])
        self.assertFalse(any(s.result(1)[HEAD:]))


class OutsideClock(Sampler):
    """A sampler whose sequencer follows an external clock: `bpm` is how fast it really is, `shown` what its last pulse says,
    `pulse_ms` how long after the start the sequencer begins; below 0 it runs ahead."""

    def __init__(self, bpm, pulse_ms=13, shown=None, beat=0, down=1):
        super().__init__(tail=0)
        self.step_ms = 60000 / bpm * (6, 3, 8, 4)[beat] / 24
        self.pulse_ms, self.shown, self.down = pulse_ms, shown or bpm, down
        self.b.pattern_byte(38, beat)
        self.b.stubs[build_mode.FIRMWARE["CLOCK_MODE"]] = lambda *_: 3

    def start(self, *args):
        self.began = self.b.read(self.b.symbols["LM_OS_TICKS"])
        return super().start(*args)

    def stop(self, b, *_):
        if self.transport() == 11:
            size = int((b.read(b.symbols["LM_OS_TICKS"]) - self.began) * 48) * (4 if self.stereo else 2)
            self.sound = self.sound[:size]
        super().stop(b)

    def frame(self, count=1):
        b = self.b
        for n in range(count):
            jitter = (0.98, 1.02)[b.read(b.symbols["LM_OS_TICKS"]) // 40 % 2]
            b.write(build_mode.FIRMWARE["CLOCK_PERIOD"], int(60e12 / 2304 / (self.shown * jitter)))
            step, down = 0, self.down
            if self.transport() == 11:
                played = b.read(b.symbols["LM_OS_TICKS"]) + 40 - self.began - self.pulse_ms
                if self.pulse_ms is not None and played >= 0:
                    ticks = int(played * 96 / self.step_ms)
                    step, down = ticks // 96 % 16, 96 - ticks % 96
            b.write(build_mode.FIRMWARE["SEQ_DOWN"], down)
            b.write(b.symbols["HW_STEP"], step)
            super().frame()


@unittest.skipUnless(build_bench.Uc, "needs unicorn")
class BuildHearing(unittest.TestCase):
    def after_a_take(self):
        s = Sampler().settle()
        s.edit(77)
        before = bytes(s.b.uc.mem_read(build_bench.PATTERN_OBJECT + 4, 0x4000))
        s.key(WRITE)
        self.assertEqual((s.b.word("PROMPT"), s.b.read(PADS + 0x308), s.b.read(s.source + 0x3FC)), (CONTINUE, 13, W))
        self.assertEqual(s.kept, before)
        s.b.write(PADS + 0x414, 9, 1)       # the pad that was played is selected
        return s, before

    def given_back(self, s):
        self.assertIsNone(s.kept)
        self.assertEqual((s.b.read(PADS + 0x308), s.b.read(PADS + 0x414, 1), s.b.read(s.source + 0x3FC)), (2, 5, 501))

    def test_exit_gives_the_step_back_as_it_was(self):
        s, before = self.after_a_take()
        s.key(EXIT)
        self.given_back(s)
        self.assertEqual(bytes(s.b.uc.mem_read(build_bench.PATTERN_OBJECT + 4, 0x4000)), before)

    def test_the_next_step_keeps_the_pattern_and_not_the_pads(self):
        s, before = self.after_a_take()
        s.key(WRITE)
        self.given_back(s)
        row = s.b.row(0)
        self.assertEqual(bytes(s.b.uc.mem_read(row[2], 0x4000)), before)

    def test_the_pads_play_on_the_name_page_until_it_is_saved(self):
        s, _ = self.after_a_take()
        s.turn(1)
        s.key(WRITE)
        self.assertEqual(s.b.word("PROMPT"), NAME)
        self.assertIsNotNone(s.kept)
        s.key(EXIT)
        self.assertEqual(s.b.word("PROMPT"), CONTINUE)
        self.assertIsNotNone(s.kept)
        s.turn(1)
        s.key(WRITE)
        s.key(WRITE)
        self.assertEqual(len(s.saved), 1)


class BuildOutsideClock(unittest.TestCase):
    def test_length_and_start_follow_the_sequencer(self):
        for bpm, steps, beat, pulse_ms in ((123.4, 16, 0, 13), (87, 4, 2, 0), (200, 1, 0, 9), (240, 7, 1, 5), (120, 16, 0, -14)):
            with self.subTest(bpm=bpm, steps=steps):
                s = OutsideClock(bpm, pulse_ms, beat=beat)
                s.b.set(SEL=steps, SET=0)
                s.key(WRITE)
                self.assertEqual(s.b.word("PROMPT"), CONTINUE, s.b.word("NOTE"))
                start, end = s.b.row(0)[6:8]
                self.assertAlmostEqual(start, LEAD + max(pulse_ms, 0) * 48, delta=100)
                self.assertLessEqual(end * 2, len(s.sound))
                length = steps * s.step_ms * 48
                self.assertAlmostEqual(end - start, length, delta=max(150, length * 0.03 if steps == 1 else 0))
                s.check_lease(self)

    def test_a_clock_that_gets_much_slower_or_never_comes_drops_the_take(self):
        for s, note in ((OutsideClock(90, shown=130), "LONG"), (OutsideClock(120, pulse_ms=10 ** 6), "FAILED")):
            s.b.set(SEL=16)
            s.key(WRITE)
            self.assertEqual((s.b.word("NOTE"), s.b.word("ACTIVE"), s.result(1)), (NOTES[note], 1, None))
            self.assertEqual(s.limit, DSP_TOP - 4)


@unittest.skipUnless(build_bench.Uc, "needs unicorn")
class MenuPages(unittest.TestCase):
    """The firmware keeps the screen it shows at +0x2C and drops a message that names the same one."""

    def shown_after(self, screen, wanted, page):
        opened, kept = [], []

        def message(b, at, kind, screen, page):
            b.write(at, kind)
            b.write(at + 4, screen)
            b.write(at + 8, page)
            return at

        def remember(menu):
            return lambda b, at, page, *_: kept.append((menu, at, page))

        def receive(b, at, *_):
            shown = b.read(build_bench.SCREENS + 0x2C)
            if b.read(at + 4) != shown:
                self.assertNotEqual(shown, 1, "the object of the menu shown until now is only given back for another menu")
                opened.append((b.read(at + 4), b.read(at + 8)))
                b.write(build_bench.SCREENS + 0x2C, b.read(at + 4))
            b.write(build_bench.SCREENS + 0x28, 0, 1)
        b = build_bench.Bench(assembled(), stubs={build_mode.FIRMWARE["UI_MESSAGE"]: message, build_mode.FIRMWARE["UI_POST"]: receive,
                                                       build_mode.FIRMWARE["PATTERN_PAGES"]: lambda b, *_: 0xC1050000, build_mode.FIRMWARE["PATTERN_PAGE"]: remember(3),
                                                       build_mode.FIRMWARE["PART_PAGES"]: lambda b, *_: 0xC1060000, build_mode.FIRMWARE["PART_PAGE"]: remember(7)})
        b.write(build_bench.SCREENS + 0x2C, screen)
        b.call("bld_switch_screen", wanted, page)
        self.assertEqual(kept, {3: [(3, 0xC1050000, page)], 7: [(7, 0xC1060000, page)]}.get(wanted, []))
        return opened, b

    def test_another_page_of_the_same_menu_opens(self):
        for screen in (3, 7, 19, 21):
            opened, b = self.shown_after(screen, screen, 2)
            self.assertEqual(opened, [(screen, 2)])
            self.assertEqual(b.read(build_bench.SCREENS + 0x2C), screen)

    def test_another_menu_goes_the_firmwares_way(self):
        opened, b = self.shown_after(3, 7, 1)
        self.assertEqual((opened, b.called("SWITCH_SCREEN")[0][:2]), ([], [7, 1]))


@unittest.skipUnless(build_bench.Uc, "needs unicorn")
class KeyLights(unittest.TestCase):
    """WRITE and MENU blink while they wait to be pressed; everywhere else they show what the firmware wants."""
    MANAGER, WRITE_LED, MENU_LED, OWN = 0xC1040000, 0x0B, 0x07, 34

    def setUp(self):
        self.last = {}

    def lit(self, s):
        """{LED: the values sent in 32 frames} of the two keys."""
        b, sent = s.b, {self.WRITE_LED: set(), self.MENU_LED: set()}

        def send(b, manager, led, *_):
            self.assertEqual(b.read(manager + 0xB98, 1), 0, "a held light is not sent")
            if led in sent:
                self.last[led] = b.read(manager + 0x4E + 8 * led, 1)
                sent[led].add(self.last[led])
        b.stubs[b.symbols["SC_LEDSEND"]] = send
        b.write(b.symbols["SC_LEDMGR"], self.MANAGER)
        for led in sent:
            b.write(self.MANAGER + 0x4E + 8 * led, self.OWN, 1)
        frames = b.symbols["HOOK_RUNTIME"] + b.symbols["RT_FRAMES"]
        for _ in range(32):
            b.write(frames, b.read(frames) + 1)
            s.frame()
        self.assertEqual({b.read(self.MANAGER + 0x4E + 8 * led, 1) for led in sent}, {self.OWN})
        return sent[self.WRITE_LED], sent[self.MENU_LED]

    def test_menu_blinks_until_the_shown_steps_input_is_loaded(self):
        s = Sampler().steps(2)
        self.assertEqual(self.lit(s), (set(), set()))
        s.turn(-1)
        self.assertEqual(self.lit(s), (set(), {0, 255}))
        s.key(MENU)
        self.assertEqual((self.last[self.MENU_LED], self.lit(s)), (self.OWN, (set(), set())))

    def test_write_blinks_where_steps_have_to_be_recorded_again(self):
        s = Sampler().steps(2)
        s.turn(-2)
        s.edit(99)
        s.turn(2)
        self.assertEqual(self.lit(s), ({0, 255}, set()))
        s.key(EXIT)
        self.assertEqual((s.b.word("PROMPT"), self.last[self.WRITE_LED], self.lit(s)), (LEAVE, self.OWN, (set(), set())))

    def test_a_selection_never_shrinks_to_nothing(self):
        s = Sampler()
        s.b.set(PAGE=1)
        for free, steps in ((72006, 6), (1000, 1)):
            s.free = free
            s.b.set(SEL=16)
            self.lit(s)
            self.assertEqual(s.b.word("SEL"), steps)

    def test_the_firmware_does_not_get_a_hold_it_did_not_have(self):
        s = Sampler().steps(1)
        s.turn(-1)
        self.lit(s)
        self.assertEqual(s.b.read(self.MANAGER + 0xB98, 1), 0)


class BuildWords(unittest.TestCase):
    def test_the_words_of_the_block_are_apart_and_inside_it(self):
        spans = sorted((offset, offset + width, name) for name, (offset, width) in build_mode.WORDS.items())
        for (_, end, a), (start, _, b) in zip(spans, spans[1:]):
            self.assertLessEqual(end, start, f"{a} reaches into {b}")
        self.assertLessEqual(spans[-1][1], build_mode.BLOCK_BYTES)
        for offset, end, name in spans:
            self.assertEqual(offset % min(end - offset, 4), 0, name)

    def test_the_swaps_words_are_where_the_swap_has_them(self):
        text = Path(build_mode.__file__).with_name("sample_swap.py").read_text()
        fields = re.search(r'FIELDS = """(.*?)"""', text, re.S).group(1).split()
        self.assertEqual(int(re.search(r"^STATE, STATE_END = (\w+),", text, re.M)[1], 16), build_mode.SWAP_STATE)
        for name, offset in build_mode.SWAP_WORDS.items():
            self.assertEqual(4 * fields.index(name), offset, name)

    def test_no_name_of_ours_is_anothers(self):
        """The assembler lets a second .equ win without a word, for the files before it as well."""
        root = Path(build_mode.__file__).parent
        names = lambda text: {equ or label for equ, label in re.findall(r"^\s*\.equ\s+(\w+)|^(\w+):", text, re.M)}
        contract = subprocess.check_output(["node", "--input-type=module", "-e",
                                            "import {asmInclude} from './src/script/arm-tables.mjs'; console.log(asmInclude())"],
                                           cwd=root.parents[1], text=True)
        ours = {file: names(file.read_text()) for file in build_bench.SOURCES}
        others = names(contract).union(*(names(file.read_text()) for file in root.glob("script_*.s") if not file.name.startswith("script_build")))
        for file, mine in ours.items():
            self.assertEqual(mine & others, set(), file.name)
        self.assertEqual(sum(map(len, ours.values())), len(set.union(*ours.values())), "a name in two of our files")


if __name__ == "__main__":
    unittest.main()
