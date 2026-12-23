# SPDX-License-Identifier: GPL-3.0-or-later
"""The machine's loop in C (arm_core.c, native_core.py) does what the Python loop of machine.py does, to the last bit of the
device time. A program of our own replays random register accesses with interrupts on; no firmware needed. Skipped without a
C compiler, a failure when E2_EMU_REQUIRED=1."""

import os
import random
import struct
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.append(str(HERE.parent / "patch"))

import arm  # noqa: E402
import machine  # noqa: E402
import native_core  # noqa: E402

REQUIRED = os.environ.get("E2_EMU_REQUIRED") == "1"
# Places the program never reaches: the four entries the model stops at, and a screen manager pointer that reads 0.
PROFILE = SimpleNamespace(build="bare", assert_handler=0xC7F00000, flash_read=0xC7F00010, dsp_upload=0xC7F00020,
                          tx_full=0xC7F00030, user_mark=machine.SAMPLER_USER_MARK, screens=0xC0F00100)
TABLE, LOG, TICKS = 0xC0100000, 0xC0200000, 0xC0300000
HOLD = machine.pin(7, 11)[1]
TIMER, GPIO, AINTC = 0x01C20000, machine.GPIO, machine.AINTC

# r10 and r11 belong to the handler, which needs no stack that way. The table's entries are (operation, address, value);
# operation 4 works for `value` bytes and then waits for an interrupt when the address is 1.
PROGRAM = f"""
    ldr r0, ={TIMER}
    ldr r1, =23999
    str r1, [r0, #0x18]
    mov r1, #1
    str r1, [r0, #0x44]
    mov r1, #0x80
    str r1, [r0, #0x20]
    mov r1, #3
    str r1, [r0, #0x24]
    ldr r0, ={AINTC}
    mov r1, #0x800
    str r1, [r0, #0x414]
    mov r1, #21
    str r1, [r0, #0x28]
    mov r1, #1
    str r1, [r0, #0x10]
    ldr r2, ={AINTC + 0x1500}
    mov r1, #2
    str r1, [r2]
    .word 0xE321F013            ; msr cpsr_c, #0x13: IRQs on
again:
    ldr r0, ={TABLE}
    ldr r7, ={LOG}
next:
    ldmia r0!, {{r1, r2, r3}}
    cmp r1, #1
    strlo r3, [r2]
    ldreq r4, [r2]
    streq r4, [r7], #4
    cmp r1, #2
    .word 0x01C230B0            ; strheq r3, [r2]
    cmp r1, #3
    .word 0x01D240B0            ; ldrheq r4, [r2]
    streq r4, [r7], #4
    cmp r1, #4
    bne skip
work:
    ldr r4, [r7, r3]
    subs r3, r3, #4
    bne work
    tst r2, #1
    beq skip
    .word 0xEE070F90            ; mcr p15, 0, r0, c7, c0, 4: wait for interrupt
skip:
    cmp r1, #5
    bne next
    b again
"""
HANDLER = f"""
    ldr r10, ={AINTC}
    ldr r11, [r10, #0x904]
    str r11, [r10, #0x24]
    ldr r10, ={TICKS}
    ldr r11, [r10]
    add r11, r11, #1
    str r11, [r10]
    subs pc, lr, #4
"""


def table(seed, entries=3000):
    """Random accesses to the registers C answers and to some it hands to Python, with work and waits between them."""
    r = random.Random(seed)
    places = [
        lambda: TIMER + 0x1000 * r.randrange(2) + r.choice((0x10, 0x14, 0x18, 0x20, 0x24, 0x44)),
        lambda: 0x01F0C000 + 0x1000 * r.randrange(2) + r.choice((0x10, 0x14, 0x18, 0x20, 0x24, 0x44)),
        lambda: AINTC + r.choice((0x20, 0x24, 0x28, 0x2C, 0x80, 0x200, 0x204, 0x280, 0x300, 0x380, 0x400, 0x414, 0x900)),
        lambda: GPIO + 0x10 + 0x28 * r.randrange(8) + r.choice((0x04, 0x08, 0x0C, 0x10)),      # OUT, SET, CLR, IN
        lambda: machine.UART1 + r.choice((0x00, 0x04, 0x08, 0x14)),
        lambda: 0x01E00000 + 4 * r.randrange(64),
        lambda: 0x01C14000 + 4 * r.randrange(64),
    ]
    tick = [(0, TIMER + 0x18, 23_999), (0, TIMER + 0x44, 1), (0, TIMER + 0x20, 0x80), (0, TIMER + 0x24, 3), (0, AINTC + 0x414, 0x800), (0, AINTC + 0x28, 21)]
    out = []
    for i in range(entries):
        kind = r.random()
        if i % 20 == 0:                                 # whatever came before, the tick is on again
            out += tick
        if kind < 0.1:
            out.append((4, r.random() < 0.2, 4 * r.randrange(1, 4000)))
        elif kind < 0.4:                                # the DSP's host port, halfwords
            out.append((r.choice((2, 2, 3)), machine.DSP_DATA + 2 * r.randrange(2), r.choice((r.randrange(16), r.randrange(1 << 16)))))
        else:
            at = r.choice(places)()
            timer = at >> 12 in (0x01C20, 0x01C21, 0x01F0C, 0x01F0D)
            value = r.choice((0, 1, 3, 0x80, r.randrange(128), r.randrange(1 << 17), r.randrange(1 << 32)))
            write = r.random() < 0.5
            if timer and at & 0xFF == 0x18:
                value = r.randrange(20_000, 400_000)
            if at - GPIO in (0x8C, 0x90, 0x94):         # the pin that holds the power on stays as it is
                value = value | HOLD if at - GPIO == 0x8C else value & ~HOLD
            out.append((0 if write else 1, at, value))
    return b"".join(struct.pack("<3I", *entry) for entry in out) + struct.pack("<3I", 5, 0, 0)


def boot(seed=1, core=True, pace="static", cls=None):
    payload = bytearray(0x2000)
    code, handler = arm.assemble(PROGRAM, 0xC0000070).bytes, arm.assemble(HANDLER, 0xC0001000).bytes
    payload[0x70:0x70 + len(code)] = code
    payload[0x1000:0x1000 + len(handler)] = handler
    payload[0:4] = struct.pack("<I", 0xE59FF018)                            # ldr pc, [pc, #0x18]: the word at 0x20
    payload[0x18:0x20] = struct.pack("<2I", 0xE51FF004, 0xC0001000)         # ldr pc, [pc, #-4]
    payload[0x20:0x24] = struct.pack("<I", 0xC0000070)
    with mock.patch.dict(os.environ, {"GELUMPE_CORE": "" if core else "python"}), \
            mock.patch.multiple(machine, PACE=pace != "flat", CACHE_SAMPLE=pace == "device"):
        m = (cls or machine.Machine)(bytes(payload), None, PROFILE)
    m.uc.mem_write(TABLE, table(seed))
    return m


def seen(m):
    """Everything of a machine that another run could differ in."""
    A, state = m.A, m.model_state()
    names = [n for n in native_core.NativeLoop.SHARED if n not in ("deadline", "poll_stop", "tx_idle", "pace")]
    out = {n: list(state[n]) if n == "recent" else state[n] for n in names}
    out["regs"] = {a: v for a, v in state["regs"].items() if v}             # C does not tell 0 from never written
    out["cmr"], out["gpio"] = ({k: v for k, v in state[n].items() if v} for n in ("cmr", "gpio"))
    out["timer_last"] = {k: int(v) for k, v in state["timer_last"].items()}
    out["dsp_xfer"] = None if state["dsp_xfer"] is None else [v & 0xFFFFFFFF for v in state["dsp_xfer"]]
    out["cpu"] = [m.uc.reg_read(r) for r in (*range(A.UC_ARM_REG_R0, A.UC_ARM_REG_R0 + 13), A.UC_ARM_REG_LR, A.UC_ARM_REG_PC, A.UC_ARM_REG_CPSR)]
    out["ram"] = bytes(m.uc.mem_read(LOG, 0x10000)), bytes(m.uc.mem_read(TICKS, 4))
    out["uart"] = {base: (u["busy"], u["thre"], bytes(u["tx"])) for base, u in m.uart.items()}
    out["backlight"] = m.backlight.levels(m.time_ns)
    out["reset"], out["screens"] = m.reset, m.screens
    return out


def ticks(m):
    return int.from_bytes(m.uc.mem_read(TICKS, 4), "little")


class ArmCore(unittest.TestCase):
    maxDiff = 2000

    def setUp(self):
        with mock.patch.dict(os.environ, {"GELUMPE_CORE": ""}):
            if native_core.library() is None:
                if REQUIRED:
                    self.fail("arm_core.c was not built")
                self.skipTest("no C compiler")

    def same(self, a, b, note=""):
        left, right = seen(a), seen(b)
        for name in left:
            self.assertEqual(left[name], right[name], f"{name} {note}")

    def test_random_accesses_give_the_state_of_the_python_loop(self):
        for pace in ("static", "device"):
            for seed in (0, 1, 2, 113):                 # 113: the light's pins written with what they already are
                native, python = boot(seed, True, pace), boot(seed, False, pace)
                self.assertIsInstance(native, native_core.NativeLoop)
                self.assertNotIsInstance(python, native_core.NativeLoop)
                for step in range(1, 11):
                    for m in (native, python):
                        m.run_until(step * 0.02)
                    self.same(native, python, f"after {step * 20} ms, seed {seed}, {pace}")
                self.assertTrue(native.powered and native.reset is None)
                self.assertGreater(ticks(native), 50)

    def test_a_snapshot_moves_between_the_two_loops(self):
        for first, second in ((True, False), (False, True)):
            straight, made = boot(5, first), boot(5, first)
            straight.run_until(0.03)
            made.run_until(0.03)
            copy = boot(5, second)
            copy.restore(made.snapshot())
            straight.run_until(0.06)
            copy.run_until(0.06)
            self.same(straight, copy, f"native {first} to {second}")

    def test_a_replaced_register_function_sees_every_access(self):
        native, python = boot(6), boot(6, False)
        logs = []
        for m in (native, python):
            log, write, read = [], m.write, m.read
            m.write = lambda a, v, log=log, write=write: (log.append((a, v)), write(a, v))[1]
            m.read = lambda a, log=log, read=read: (log.append(a), read(a))[1]
            m.run_until(0.05)
            logs.append(log)
        self.assertGreater(len(logs[0]), 300)
        self.assertEqual(*logs)
        for m, log in zip((native, python), logs):
            del m.write, m.read
            count = len(log)
            m.run_until(0.08)
            self.assertEqual(len(log), count)
        self.same(native, python)

    def test_a_machine_starts_where_mmap_knows_no_flags(self):
        import mmap
        windows = SimpleNamespace(mmap=lambda fileno, length: mmap.mmap(fileno, length))
        with mock.patch.object(machine, "mmap", windows):
            m = boot(5)
        m.run_until(0.01)
        self.assertGreater(m.time_ns, 0)

    def test_a_replaced_slice_runs_the_python_loop(self):
        native, python = boot(7), boot(7, False)
        counts = []
        for m in (native, python):
            count, run_slice = [0], m.run_slice

            def counted(*args, count=count, run_slice=run_slice):
                count[0] += 1
                return run_slice(*args)
            m.run_slice = counted
            m.run_until(0.02)
            counts.append(count[0])
        self.assertEqual(*counts)
        self.same(native, python)

    def test_entries_changed_while_it_runs_are_the_places_it_stops_at(self):
        code = arm.assemble(PROGRAM, 0xC0000070).bytes
        place = 0xC0000070 + code.index(struct.pack("<I", 0xE8B0000E))      # next: ldmia r0!, {r1, r2, r3}
        native, python = boot(10), boot(10, False)
        stops = []
        for m in (native, python):
            m.run_until(0.02)
            seen_at = []

            def service(m=m, seen_at=seen_at):
                seen_at.append(m.time_ns)
                m.step_over(place)
                return False
            m.service, m.ENTRIES = service, (place, *m.ENTRIES[1:])
            m.uc.ctl_set_exits(list(m.ENTRIES))
            m.uc.ctl_flush_tb()
            m.run_until(0.03)
            stops.append(len(seen_at))
        self.assertGreater(stops[0], 0)
        self.assertEqual(*stops)
        self.same(native, python)

    def test_an_error_in_a_model_function_reaches_the_caller(self):
        m = boot(8)

        def broken(a, v):
            raise ValueError("broken model")
        m.write = broken
        with self.assertRaisesRegex(ValueError, "broken model"):
            m.run_until(0.02)

    def test_code_outside_the_memory_is_an_error_as_in_the_python_loop(self):
        from unicorn import UcError
        said = []
        for core in (True, False):
            m = boot(9, core)
            m.uc.mem_write(0xC0000070, struct.pack("<2I", 0xE51FF004, 0x30000000))
            with self.assertRaises(UcError) as error:
                m.run_until(0.02)
            said.append(error.exception.errno)
        self.assertEqual(*said)

    def test_a_subclass_and_the_flat_rate_keep_the_python_loop(self):
        class Probe(machine.Machine):
            pass
        self.assertNotIsInstance(boot(cls=Probe), native_core.NativeLoop)
        self.assertNotIsInstance(boot(pace="flat"), native_core.NativeLoop)

    def test_slices_by_block_keep_the_tick_and_the_time(self):
        for pace in ("static", "device"):
            exact, block, again = boot(10, pace=pace), boot(10, pace=pace), boot(10, pace=pace)
            for m in (block, again):
                m.slices_by_block()
            calm = struct.pack("<6I", 4, 1, 4000, 5, 0, 0)
            for m in (exact, block, again):
                m.uc.mem_write(TABLE, calm)
                m.run_until(0.5)
            self.assertAlmostEqual(ticks(exact), 500, delta=2)
            self.assertAlmostEqual(ticks(block), ticks(exact), delta=2)
            self.assertAlmostEqual(block.insns / exact.insns, 1, delta=0.02, msg=pace)
            self.same(block, again, "the same run twice")


if __name__ == "__main__":
    unittest.main()
