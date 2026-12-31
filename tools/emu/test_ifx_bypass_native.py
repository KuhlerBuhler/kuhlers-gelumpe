"""The IFX bypass gate with generated DSP memory, without firmware data."""
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'patch'))
import ifx_quiet_dsp as quiet
from blackfin_backend import BlackfinBackend, REGISTER_NAMES
import blackfin_worker

REG = {name: index for index, name in enumerate(REGISTER_NAMES)}
HALT, STACK, PART, CONTROL, SECOND = 0x01F16000, 0x01F1F000, 0xFF800B08, 0xFF902B7C, 0xFF902BA4


@unittest.skipUnless(blackfin_worker.find(), 'build a Blackfin worker')
class Bypass(unittest.TestCase):
    def setUp(self):
        self.dsp = BlackfinBackend(blackfin_worker.find()).__enter__()
        self.addCleanup(self.dsp.close)
        self.dsp.write(quiet.CODE, quiet.payload('hacktribe'))
        self.dsp.write(quiet.STATE, bytes(0x1000))
        self.dsp.write(quiet.STATE, quiet.payload('hacktribe')[:8])
        self.dsp.write(quiet.STATE + 0x30, b'\x01\0')
        self.dsp.write(quiet.target('hacktribe')['effect_cave'], quiet.effect_dispatcher('hacktribe'))
        self.dsp.write(HALT, b'\0\0')
        self.put(PART + 42 * 4, CONTROL)
        self.put(PART + 43 * 4, 0x1200)
        self.put(PART + 48 * 4, SECOND)
        self.put(PART + 49 * 4, 0x1200)
        self.put(0x4C30 + 4 * 4, 0x1000)
        self.put(0x4C30, 0x1000)
        self.put(0x1000 + 0x18, 0x1200)
        self.put(0x1000 + 0x20, 0x1200)
        self.units(4, 0)

    def units(self, first, second):
        self.dsp.write(0xFF9007CC, bytes((first, second)))

    def off(self, dirty=1):
        self.put(quiet.STATE + 0x18, dirty)
        self.put(quiet.STATE + 0x1C, 1)

    def put(self, at, value):
        self.dsp.write(at, struct.pack('<I', value))

    def word(self, at):
        return struct.unpack('<I', self.dsp.read(at, 4))[0]

    def gate(self, stop=HALT):
        for name, value in (('SP', STACK), ('FP', STACK), ('RETS', HALT), ('P1', CONTROL),
                            ('P2', PART + 0xAC), ('LC0', 16), ('PC', quiet.target('hacktribe')['effect_cave'])):
            self.dsp.set_register(REG[name], value)
        result = self.dsp.run(10000, until=stop)
        self.assertTrue(result['reached'], result)
        return self.dsp.register(REG['P2'])

    def test_on_replays_original_load_without_marking_dirty(self):
        self.put(PART + 92 * 4, 0x7FFF0000)
        self.assertEqual(self.gate(), PART + 0xB0)
        self.assertEqual(self.dsp.register(REG['P0']), 0x1200)
        self.assertEqual(self.dsp.register(REG['R0']), CONTROL)
        self.assertEqual(self.word(quiet.STATE + 0x18), 0)

    def test_part_marked_off_skips_both_calls_but_not_the_native_mixer(self):
        self.off()
        self.assertEqual(self.gate(stop=quiet.target('hacktribe')['join']), PART + 0xCC)
        self.assertEqual(self.dsp.register(REG['R0']), 0)
        self.assertEqual(self.word(quiet.STATE + 0x1C), 1)

    def test_dry_part_that_is_not_marked_off_runs(self):
        self.assertEqual(self.gate(), PART + 0xB0)
        self.assertEqual(self.word(quiet.STATE + 0x1C), 0)

    def test_effect_with_an_oscillator_runs_again_when_it_replaces_a_skipped_one(self):
        for units in [(unit, 0) for unit in range(17, 23)] + [(10, 21), (5, 0)]:
            self.off(dirty=0)
            self.units(*units)
            self.assertEqual(self.gate(), PART + 0xB0, units)
            self.assertEqual(self.word(quiet.STATE + 0x1C), 0, units)

    def test_wet_word_38_does_not_hold_the_gate_open(self):
        # Word 38 follows the effect's own dry/wet crossfade; only the IFX ON ramp in word 93 counts.
        self.off()
        self.put(PART + 38 * 4, 0x40000000)
        self.assertEqual(self.gate(stop=quiet.target('hacktribe')['join']), PART + 0xCC)
        self.assertEqual(self.word(PART + 38 * 4), 0x40000000)

    def test_quick_on_holds_the_off_gains_until_the_reset_ends(self):
        self.off()
        self.put(PART + 104 * 4, 0x7FB90000)
        self.gate(stop=quiet.target('hacktribe')['join'])
        self.put(PART + 92 * 4, 0x7FFF0000)
        self.put(PART + 93 * 4, 0x01000000)
        self.put(PART + 94 * 4, 0x7E000000)
        self.assertEqual(self.gate(stop=quiet.target('hacktribe')['join']), PART + 0xCC)
        self.assertEqual(self.word(PART + 93 * 4), 0)
        self.assertEqual(self.word(PART + 94 * 4), 0x7FB90000)
        self.dsp.write(quiet.STATE + 0x18, bytes(4))
        self.assertEqual(self.gate(), PART + 0xB0)
        self.assertEqual(self.word(quiet.STATE + 0x1C), 0)

    def test_gate_keeps_every_register_the_original_call_keeps(self):
        names = ['R4', 'R5', 'R6', 'R7', 'P3', 'P4', 'P5', 'I0', 'M0', 'LT0', 'LB0', 'LC1']
        self.off()
        for stop in (quiet.target('hacktribe')['join'], HALT):
            if stop == HALT:
                self.dsp.write(quiet.STATE + 0x18, bytes(4))
                self.put(PART + 92 * 4, 0x7FFF0000)
            for i, name in enumerate(names):
                self.dsp.set_register(REG[name], 0x40 + 4 * i)
            before = {name: self.dsp.register(REG[name]) for name in names}
            self.gate(stop=stop)
            self.assertEqual({name: self.dsp.register(REG[name]) for name in names}, before)
            self.assertEqual(self.dsp.register(REG['P1']), CONTROL)
            self.assertEqual(self.dsp.register(REG['LC0']), 16)
            self.assertEqual(self.dsp.register(REG['SP']), STACK)

    def test_trigger_that_sets_the_full_gain_still_waits_for_the_reset(self):
        # A trigger moves word 93 to its target in one step, past every ramp value.
        self.off()
        self.gate(stop=quiet.target('hacktribe')['join'])
        self.put(PART + 92 * 4, 0x7FFF0000)
        self.put(PART + 93 * 4, 0x7FFF0000)
        self.assertEqual(self.gate(stop=quiet.target('hacktribe')['join']), PART + 0xCC)
        self.assertEqual(self.word(PART + 93 * 4), 0)
        self.dsp.write(quiet.STATE + 0x18, bytes(4))
        self.put(PART + 93 * 4, 0x7FFF0000)
        self.assertEqual(self.gate(), PART + 0xB0)
        self.assertEqual(self.word(quiet.STATE + 0x1C), 0)

    def test_other_parts_run_while_one_is_off(self):
        self.put(quiet.STATE + 0x18, 0xFFFE)
        self.put(quiet.STATE + 0x1C, 0xFFFE)
        self.put(PART + 92 * 4, 0x7FFF0000)
        self.put(PART + 93 * 4, 0x7FFF0000)
        self.assertEqual(self.gate(), PART + 0xB0)
        self.assertEqual(self.word(quiet.STATE + 0x1C), 0xFFFE)

    def poll(self, armed=True):
        target = quiet.target('hacktribe')
        self.dsp.write(target['monitor_cave'], quiet.monitor_dispatcher('hacktribe'))
        self.dsp.write(quiet.STATE + 0x30, struct.pack('<H', armed))
        for name, value in (('SP', STACK), ('FP', STACK), ('RETS', HALT), ('PC', quiet.poll_entries('hacktribe')[0])):
            self.dsp.set_register(REG[name], value)
        self.assertTrue(self.dsp.run(400, until=target['yield_call'])['reached'])
        self.assertEqual(self.dsp.register(REG['SP']), STACK)
        self.assertEqual(self.dsp.register(REG['RETS']), HALT)

    def test_unarmed_main_loop_drops_the_cache_lines_the_arm_writes_and_marks_nothing(self):
        # The worker has no data cache; this checks the address: P1 moved from STATE to the next 32-byte line.
        for _ in range(16):
            self.poll(armed=False)
        self.assertEqual(self.dsp.register(REG['P1']), quiet.MASK & ~31)
        self.assertEqual(self.word(quiet.STATE + 0x1C), 0)

    def test_background_drops_the_cache_lines_every_256th_pass(self):
        self.put(quiet.STATE + 0x24, 0xFE)
        self.poll()
        self.assertEqual(self.word(quiet.STATE + 0x24), 0xFF)
        self.poll()
        self.assertEqual(self.word(quiet.STATE + 0x24), 0x100)

    def marked(self):
        """Has the main loop marked part 1 off after it has looked at every part?"""
        self.put(quiet.STATE + 0x18, 0)
        self.put(quiet.STATE + 0x1C, 0)
        for _ in range(15):
            self.poll()
        self.assertEqual(self.word(quiet.STATE + 0x1C) & 1, 0)
        self.poll()
        off = self.word(quiet.STATE + 0x1C)
        self.assertEqual(off, self.word(quiet.STATE + 0x18) & 1)     # only part 1 has an effect, and its field is to be cleared
        return off

    def test_main_loop_marks_a_dry_part_off_and_leaves_the_others(self):
        self.assertEqual(self.marked(), 1)
        for word in (92, 93):                        # IFX ON, or its gain still ramping down
            self.put(PART + word * 4, 1)
            self.assertEqual(self.marked(), 0, word)
            self.put(PART + word * 4, 0)

    def test_main_loop_never_marks_an_oscillator_a_second_stage_or_the_limiter(self):
        for units in [(unit, 0) for unit in range(17, 23)] + [(4, 1), (10, 21), (5, 0), (0, 0), (39, 0)]:
            self.units(*units)
            self.assertEqual(self.marked(), 0, units)


if __name__ == '__main__':
    unittest.main()
