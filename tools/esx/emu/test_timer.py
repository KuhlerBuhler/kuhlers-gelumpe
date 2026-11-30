# SPDX-License-Identifier: GPL-2.0-only
"""Emulated time (machine.py): a run ends at the cycle nearest to its time, the start is done at the exact cycle the
main loop begins, a halt or a fault of the firmware ends the run with an assert, a hook in SDRAM counts only while
its code is still there, an exit right after a timer write is still taken, the dial's pin states come at their
cycles and a step waits for the rest of the one before, and the report with its screens looked at every 100 ms. On
a board with a made-up bootloader and OS assembled here; no firmware needed."""

import hashlib
import json
import struct
import sys
import unittest
from pathlib import Path

import firmware
import machine
import sh3
import ssfdc

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "patch"))
import sh  # noqa: E402  (the assembler)

OS_BASE = 0x0C080000               # made up, as everything of this board's firmware
MAIN = 0x0C010000                  # the made-up OS's "main loop", in SDRAM
LOOPS = 96_000                     # the flash counts down this many times before it jumps there


def korg(kind, payload):
    """A file as Korg's look: header with the ESX-1's model, then the content; the 32-bit words add up to 0."""
    data = bytearray(b"KORG" + firmware.MODEL_ESX1.to_bytes(4, "big") + kind + b"01020000" + bytes(12) + payload)
    data[28:32] = (-sum(struct.unpack(f">{len(data) // 4}I", data)) & 0xFFFFFFFF).to_bytes(4, "big")
    return bytes(data)


BOOT = sh.assemble(f"""
        mov.l   =0x{MAIN:08X},r1
        mov.l   ={LOOPS},r2
loop:   dt      r2
        bf      loop
        jmp     @r1
        nop
        .pool
""", 0xA0000000).bytes
OS = sh.assemble(f"""
main:   nop
        mov.l   =1000,r2
wait:   dt      r2
        bf      wait
halt:   bra     halt
        nop
        .pool
""", MAIN)
HALT = OS.symbols["halt"]
FAULT = sh.assemble("mov #1,r1\nmov.l @r1,r2\nnop\n", MAIN).bytes   # a long read at an odd address
SPIN = sh.assemble("nop\nspin: bra spin\nnop\n", MAIN).bytes        # leaves MAIN at once: no main loop, no halt
# A bootloader that starts the timers in the jump's delay slot: the write to TSTR makes the core stop for the host
# (a timer may come sooner) right before MAIN, where it would look at its exits.
RETIMING_BOOT = sh.assemble(f"""
        mov.l   =0x{MAIN:08X},r1
        mov.l   =0xFFFFFE92,r3
        mov     #0,r0
        jmp     @r1
        mov.b   r0,@r3
        .pool
""", 0xA0000000).bytes


def board(code=OS.bytes, check=True, boot=BOOT):
    """A Machine on the made-up firmware, its OS code at MAIN, the main loop and the halt as places of its profile."""
    fw = firmware.Firmware.from_bytes(korg(b"BFS ", boot + bytes(-len(boot) % 4)), korg(b"BSS ", bytes(0x100)))
    window = OS.bytes + bytes(0x80)
    checks = {"main_loop": (MAIN, firmware.sign(window, 0)),
              "dsp_halt": (HALT, firmware.sign(window, HALT - MAIN))} if check else {}
    profile = firmware.Profile("test", sites={"main_loop": MAIN, "dsp_halt": HALT}, checks=checks,
                               values={"os_base": OS_BASE, "rotary_table": OS_BASE})
    m = machine.Machine(fw, internal=ssfdc.Image(0xE6), profile=profile)
    m.core.write(MAIN, code)
    return m


def cycle_of(addr, code=OS.bytes):
    """The cycle at which the made-up firmware is about to run `addr`."""
    m = board(code)
    m.add_exit(addr)
    assert m.run_until(1.0) == sh3.STOP_EXIT
    return m.cycles()


class Time(unittest.TestCase):
    def test_a_run_ends_at_the_cycle_nearest_to_its_time(self):
        m = board(SPIN)
        m.run_until(1000.4 / machine.CPU_HZ)
        self.assertEqual(m.cycles(), 1000)
        m.run_until(2000.6 / machine.CPU_HZ)
        self.assertEqual(m.cycles(), 2001)
        self.assertEqual(m.time_ns, round(2001 * 1e9 / machine.CPU_HZ))

    def test_a_time_between_two_cycles_ends_the_run_and_asking_again_moves_nothing(self):
        m = board(SPIN)
        m.run(1234.25 / machine.CPU_HZ)
        self.assertEqual(m.cycles(), 1234)
        m.run_until(1234.25 / machine.CPU_HZ)
        self.assertEqual(m.cycles(), 1234, "the same time again: no cycle more")
        m.run(0.4 / machine.CPU_HZ)
        self.assertEqual(m.cycles(), 1234, "less than half a cycle on")

    def test_the_start_is_done_at_the_cycle_the_main_loop_begins(self):
        at = cycle_of(MAIN)
        m = board()
        # A branch and its delay slot run together, so the last cycle a run can end on before the jump is at - 2.
        self.assertEqual(m.run_until((at - 2) / machine.CPU_HZ), sh3.STOP_LIMIT)
        self.assertFalse(m.booted, "not before that cycle")
        self.assertEqual(m.run_until((at + 100) / machine.CPU_HZ), sh3.STOP_LIMIT, "the start does not end the run")
        self.assertTrue(m.booted)
        self.assertEqual(m.boot_ms, round(at * 1e3 / machine.CPU_HZ, 1))
        self.assertEqual(m.asserts, [])

    def test_a_halt_ends_the_run_with_an_assert_and_nothing_runs_after(self):
        at = cycle_of(HALT)
        m = board()
        self.assertEqual(m.run_until(0.01), sh3.STOP_EXIT)
        self.assertEqual(m.cycles(), at)
        self.assertEqual(m.asserts, [{"kind": "halt", "code": "dsp_halt", "pc": f"{HALT:#010x}",
                                      "addr": f"{m.core.regs.pr:#010x}"}])
        self.assertEqual(m.run_until(0.02), sh3.STOP_EXIT)
        self.assertEqual(m.cycles(), at, "the machine does not run on after an assert")

    def test_a_fault_ends_the_run_with_an_assert(self):
        m = board(FAULT)
        self.assertEqual(m.run_until(0.01), sh3.STOP_FAULT)
        self.assertEqual(m.asserts, [{"kind": "fault", "code": f"{sh3.EXC_ADDR_READ:#x}", "pc": f"{MAIN + 2:#010x}",
                                      "addr": "0x00000001"}])

    def test_a_hook_in_sdram_counts_only_while_its_code_is_still_there(self):
        changed = bytearray(OS.bytes + bytes(0x40))
        changed[0x30:0x32] = b"\x12\x34"              # inside both windows, never run
        m = board(bytes(changed))
        # 0.5 ms in the halt's loop: its hook is hit every two cycles and does not count
        self.assertEqual(m.run_until(0.0025), sh3.STOP_LIMIT)
        self.assertEqual((m.booted, m.asserts), (False, []), "the code there is not the profile's any more")
        m = board(bytes(changed), check=False)
        m.run_until(0.0025)
        self.assertTrue(m.booted, "a place without a signature (a profile made by hand) counts")

    def test_the_callers_exits_stop_a_run_and_the_machines_own_stay(self):
        m = board()
        m.add_exit(MAIN + 2)
        self.assertEqual(m.run_until(0.01), sh3.STOP_EXIT)
        self.assertTrue(m.booted, "the main loop's hook came first and did not stop the run")
        m.clear_exits()
        self.assertEqual(m.run_until(0.01), sh3.STOP_EXIT)
        self.assertEqual(m.asserts[0]["kind"], "halt", "the halt's hook is still there")

    def test_an_exit_right_after_a_write_that_retimes_the_run_is_still_taken(self):
        m = board(boot=RETIMING_BOOT)
        self.assertEqual(m.run_until(0.00001), sh3.STOP_LIMIT, "before the halt")
        self.assertTrue(m.booted, "the main loop's hook, though the timer write stopped the core before it")
        m = board(boot=RETIMING_BOOT)
        m.add_exit(MAIN)
        self.assertEqual(m.run_until(0.00001), sh3.STOP_EXIT)
        self.assertEqual(m.core.regs.pc, MAIN, "the caller's exit, before MAIN runs")
        self.assertTrue(m.booted)


class Inputs(unittest.TestCase):
    def test_the_dial_goes_through_its_pin_states_at_their_cycles(self):
        m = board(SPIN)
        hold, gap = round(machine.DIAL_HOLD * machine.CPU_HZ), round(machine.DIAL_GAP * machine.CPU_HZ)
        m.run_until(0.001)
        start = m.cycles()
        m.dial(1)
        m.dial(-1)                                    # after the step still under way
        down = start + 4 * hold + gap                 # one hold and one gap after the last state of the step up
        at = [start + i * hold for i in range(4)] + [down + i * hold for i in range(4)]
        states = [1, 0, 2, 3, 2, 0, 1, 3]
        for i, (cycle, state) in enumerate(zip(at, states)):
            if i:
                # A run ends at most one cycle late (a branch and its delay slot run together).
                m.run_until((cycle - 2) / machine.CPU_HZ)
                self.assertEqual(m.dial_pins, states[i - 1], f"not yet at cycle {cycle}")
            m.run_until(cycle / machine.CPU_HZ)
            self.assertEqual(m.dial_pins, state, f"at cycle {cycle}")

    def test_a_step_asked_for_as_the_last_one_comes_to_rest_waits_for_its_hold_and_the_gap(self):
        m = board(SPIN)
        hold, gap = round(machine.DIAL_HOLD * machine.CPU_HZ), round(machine.DIAL_GAP * machine.CPU_HZ)
        m.run_until(0.001)
        rest = m.cycles() + 3 * hold                  # the step's last state, 3, goes in here
        m.dial(1)
        m.run_until(rest / machine.CPU_HZ)
        self.assertEqual(m.dial_pins, 3)
        m.dial(1)                                     # nothing queued any more, but the dial has not rested yet
        m.run_until((rest + hold) / machine.CPU_HZ)
        self.assertEqual(m.dial_pins, 3, "the rest is held, not cut short")
        again = rest + hold + gap
        m.run_until((again - 2) / machine.CPU_HZ)
        self.assertEqual(m.dial_pins, 3, f"not yet at cycle {again}")
        m.run_until(again / machine.CPU_HZ)
        self.assertEqual(m.dial_pins, 1, f"the next step from cycle {again}")


class Report(unittest.TestCase):
    def test_the_report_is_one_json_object_with_the_keys_of_the_contract(self):
        m = board(SPIN)
        m.run_until(0.01)
        report = m.report([b"\xf8"])
        self.assertEqual(set(report), {
            "schema", "suite", "core", "hardware_contact", "firmware_sha256", "firmware", "build", "device_ms",
            "instructions", "asserts", "screens", "display_sha256", "lines", "leds_on", "nand_writes", "interrupts",
            "midi_out", "midi_dropped", "booted_ms", "dsp_words", "unknown_chip", "unknown_bus"})
        self.assertEqual((report["schema"], report["suite"], report["build"], report["hardware_contact"]), (1, "boot", "esx", False))
        self.assertRegex(report["core"], r"^sh3-[0-9a-f]{12}$")
        self.assertEqual(report["firmware_sha256"], hashlib.sha256(m.fw.bss.header + m.fw.bss.payload).hexdigest())
        self.assertEqual(report["firmware"], {"bootloader": "1.02", "os": "1.02", "dsp": None})
        self.assertEqual((report["device_ms"], report["midi_out"], report["leds_on"], report["lines"]),
                         (10, ["f8"], [], ["        ", "      "]))
        self.assertEqual(report["booted_ms"], m.boot_ms)
        self.assertEqual(report["interrupts"], [], "no source has a priority yet")
        m.chip.write(0xFFFFFEE2, 0x7000, 2)          # IPRA: TUNI0 at priority 7
        m.chip.write(0xA400001A, 0x7000, 2)          # IPRE: one field for DEI0 to DEI3
        self.assertEqual(m.report()["interrupts"], [0x400, 0x800, 0x820, 0x840, 0x860], "INTEVT2 codes, as integers")
        json.dumps(report)

    def test_screens_counts_the_text_seen_every_tenth_of_a_second_as_on_the_electribe_2(self):
        m = board(SPIN)
        m.run_until(0.099)
        self.assertEqual(m.screens, 0, "not looked at yet")
        m.run_until(0.1)
        self.assertEqual(m.screens, 1, "the first look counts")
        m.lcd.ddram[0] = ord("A")
        m.run_until(0.12)
        m.lcd.ddram[0] = ord("B")                     # A is gone before the next look
        m.run_until(0.2)
        self.assertEqual((m.screens, m.lcd.lines()[0][0]), (2, "B"), "B at 0.2; A was never seen")
        m.run_until(0.45)
        self.assertEqual(m.screens, 2, "the same text is no change")


if __name__ == "__main__":
    unittest.main()
