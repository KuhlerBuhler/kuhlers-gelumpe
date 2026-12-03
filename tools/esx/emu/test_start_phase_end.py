# SPDX-License-Identifier: GPL-2.0-only
"""The start phase of the ESX-1 ends where the OS's main loop begins, not at the end of bootmap's poll slice, as
tools/emu/test_start_phase_end.py checks for the Electribe 2: a slice of 0.1 s measures the same code and the same reads
as one of 0.002 s, a run on past the main loop marks nothing more, and the start with the core marking what runs and
what is read is the start without it, cycle for cycle. Needs ESX_FW_DIR; skipped without it, a failure when
ESX_EMU_REQUIRED=1."""

import os
import unittest

import bootmap
import firmware
import machine

FOLDER = os.environ.get("ESX_FW_DIR")
REQUIRED = os.environ.get("ESX_EMU_REQUIRED") == "1"
LONG_SLICE_S = 0.1


class StartPhaseEnd(unittest.TestCase):
    def setUp(self):
        if not FOLDER:
            if REQUIRED:
                self.fail("ESX_EMU_REQUIRED=1 but no ESX_FW_DIR")
            self.skipTest("no ESX_FW_DIR")
        self.fw = firmware.Firmware.find(FOLDER)

    def boot(self, slice_s):
        default = bootmap.SLICE_S
        bootmap.SLICE_S = slice_s
        try:
            return bootmap.run(self.fw)
        finally:
            bootmap.SLICE_S = default

    def test_a_longer_slice_measures_the_same_start_phase(self):
        short, long = self.boot(bootmap.SLICE_S), self.boot(LONG_SLICE_S)
        self.assertTrue(short.main)
        self.assertEqual(long.cycles(), short.cycles(), "both end at the main loop's first instruction")
        self.assertEqual(bootmap.runs(bytes(long.ran)), bootmap.runs(bytes(short.ran)))
        self.assertEqual(bytes(long.read), bytes(short.read))
        self.assertEqual(long.events_ms(), short.events_ms())
        # A new NAND: the Recovery runs, the main loop begins at 2237.2 ms (docs/esx-emulator.md).
        self.assertEqual(short.boot_ms, 2237.2)

        # The same start without the marks gets to the main loop on the same cycle.
        plain = machine.Machine(self.fw)
        plain.add_exit(plain.profile.main_loop)
        while not plain.booted and not plain.asserts and plain.time() < bootmap.SECONDS:
            plain.run_until(min(plain.time() + bootmap.SLICE_S, bootmap.SECONDS))
        self.assertEqual((plain.cycles(), plain.core.regs.icount, plain.boot_ms),
                         (short.cycles(), short.core.regs.icount, short.boot_ms))

        # Running on past the main loop marks nothing: the watch ended there.
        ran, read = bytes(short.ran), bytes(short.read)
        start = short.cycles()
        short.clear_exits()
        short.run_until(short.time() + LONG_SLICE_S)
        self.assertGreaterEqual(short.cycles() - start, round(LONG_SLICE_S * machine.CPU_HZ), "it ran on past the main loop")
        self.assertEqual((bytes(short.ran), bytes(short.read)), (ran, read))
        self.assertEqual(short.core.watched, (None, None))


if __name__ == "__main__":
    unittest.main()
