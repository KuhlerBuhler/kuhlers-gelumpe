"""Run the owned silence monitor in the real DSP worker, without Korg data."""
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'patch'))
import ifx_quiet_dsp as quiet
from blackfin_backend import BlackfinBackend, REGISTER_NAMES
import blackfin_worker

WORKER = blackfin_worker.find()
REG = {name: index for index, name in enumerate(REGISTER_NAMES)}
HALT, STACK, VOICES = 0x01F16000, 0x01F1F000, 0xFF900EAC


@unittest.skipUnless(WORKER, 'build a Blackfin worker')
class Monitor(unittest.TestCase):
    def setUp(self):
        self.dsp = BlackfinBackend(WORKER).__enter__()
        self.addCleanup(self.dsp.close)
        self.dsp.write(quiet.CODE, quiet.payload('hacktribe'))
        self.dsp.write(quiet.STATE, bytes(0x1000))
        self.dsp.write(VOICES, bytes(24 * 0x68))
        self.dsp.write(HALT, b'\0\0')
        self.monitor = struct.unpack_from('<I', quiet.payload('hacktribe'), 4)[0]
        self.cave = quiet.target('hacktribe')['monitor_cave']
        self.dsp.write(self.cave, quiet.monitor_dispatcher('hacktribe'))
        self.put(quiet.STATE + 4, self.monitor)

    def put(self, address, value):
        self.dsp.write(address, struct.pack('<I', value))

    def word(self, address):
        return struct.unpack('<I', self.dsp.read(address, 4))[0]

    def run_monitor(self, part=0, signal=0, entry=None):
        for name, value in (('R0', signal), ('SP', STACK), ('FP', STACK), ('RETS', HALT),
                            ('LC0', 16 - part), ('PC', self.cave if entry is None else entry)):
            self.dsp.set_register(REG[name], value)
        result = self.dsp.run(10000, until=HALT)
        self.assertTrue(result['reached'], result)
        return self.word(quiet.STATE + 0x100 + 4 * part)

    def test_enable_discards_old_counter_and_saturates(self):
        self.put(quiet.MASK, 1)
        self.put(quiet.STATE + 0x100, 240000)
        self.assertEqual(self.run_monitor(), 1)
        self.put(quiet.STATE + 0x100, 239999)
        self.assertEqual(self.run_monitor(), 240000)
        self.assertEqual(self.run_monitor(), 240000)
        self.assertEqual(self.run_monitor(signal=1), 0)

    def test_mask_changes_reset_only_the_affected_part(self):
        self.put(quiet.MASK, 1)
        self.assertEqual(self.run_monitor(), 1)
        self.put(quiet.MASK, 9)
        self.assertEqual(self.run_monitor(), 2)
        self.assertEqual(self.run_monitor(part=3), 1)
        self.put(quiet.MASK, 8)
        self.assertEqual(self.run_monitor(), 0)
        self.assertEqual(self.run_monitor(part=3), 2)

    def test_several_new_parts_restart_together_and_a_cleared_mask_stops_all(self):
        for part in (0, 2, 5, 15, 7):
            self.put(quiet.STATE + 0x100 + 4 * part, 240000)
        self.put(quiet.MASK, 0x8025)
        for part in (0, 2, 5, 15):
            self.assertEqual(self.run_monitor(part=part), 1)
        self.assertEqual(self.run_monitor(part=7), 0)
        self.assertEqual(self.run_monitor(part=15), 2)
        self.put(quiet.MASK, 0)
        for part in (0, 2, 5, 15):
            self.assertEqual(self.run_monitor(part=part), 0)

    def test_monitor_preserves_registers_and_loop_state(self):
        # ASTAT is free at the mixer site: the loop writes CC before it reads it again.
        self.put(quiet.MASK, 1)
        names = ['R4', 'R5', 'R6', 'R7', 'P2', 'P3', 'P4', 'P5',
                 'I0', 'I1', 'M0', 'M1', 'LT0', 'LB0', 'LC1', 'LT1', 'LB1']
        for i, name in enumerate(names):
            self.dsp.set_register(REG[name], 0x42 + i)
        before = {name: self.dsp.register(REG[name]) for name in names}
        self.run_monitor(signal=0x1234)
        self.assertEqual({name: self.dsp.register(REG[name]) for name in names}, before)
        self.assertEqual(self.dsp.register(REG['R0']), 0x1234)
        self.assertEqual(self.dsp.register(REG['P0']), 0xA8)

    def test_dispatcher_ignores_the_entry_until_the_arm_enables_a_mask(self):
        # The ARM writes the entry words, reads them back and only then sends a nonzero mask.
        for pointer in (0, self.monitor & 0xFFFF, 0x01F10008):
            self.put(quiet.STATE + 4, pointer)
            self.assertEqual(self.run_monitor(), 0)
            self.assertEqual(self.dsp.register(REG['P0']), 0xA8)
        self.put(quiet.STATE + 4, self.monitor)
        self.put(quiet.MASK, 1)
        self.assertEqual(self.run_monitor(), 1)


if __name__ == '__main__':
    unittest.main()
