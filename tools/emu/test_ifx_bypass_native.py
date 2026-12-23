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
        self.dsp.write(0xFF9007CC, b'\x04\x00')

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

    def test_fully_dry_skips_both_calls_but_not_the_native_mixer(self):
        self.assertEqual(self.gate(stop=quiet.target('hacktribe')['join']), PART + 0xCC)
        self.assertEqual(self.dsp.register(REG['R0']), 0)
        self.assertEqual(self.word(quiet.STATE + 0x18), 1)

    def test_ramp_and_unarmed_gate_keep_the_original_path(self):
        self.put(PART + 93 * 4, 1)
        self.assertEqual(self.gate(), PART + 0xB0)
        self.put(PART + 93 * 4, 0)
        self.dsp.write(quiet.STATE + 0x30, b'\0\0')
        self.assertEqual(self.gate(), PART + 0xB0)
        self.assertEqual(self.word(quiet.STATE + 0x18), 0)

    def test_wet_word_38_does_not_hold_the_gate_open(self):
        # Word 38 follows the effect's own dry/wet crossfade; only the IFX ON ramp in word 93 counts.
        self.put(PART + 38 * 4, 0x40000000)
        self.assertEqual(self.gate(stop=quiet.target('hacktribe')['join']), PART + 0xCC)
        self.assertEqual(self.word(PART + 38 * 4), 0x40000000)

    def test_quick_on_holds_the_off_gains_until_the_reset_ends(self):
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

    def test_part_marked_off_skips_the_unit_checks_until_ifx_on(self):
        self.gate(stop=quiet.target('hacktribe')['join'])
        self.dsp.write(0xFF9007CD, b'\x01')          # a two-stage type loaded while dry stays dry
        self.assertEqual(self.gate(stop=quiet.target('hacktribe')['join']), PART + 0xCC)
        self.dsp.write(quiet.STATE + 0x18, bytes(4))
        self.put(PART + 92 * 4, 0x7FFF0000)
        self.assertEqual(self.gate(), PART + 0xB0)
        self.assertEqual(self.word(quiet.STATE + 0x1C), 0)

    def test_trigger_that_sets_the_full_gain_still_waits_for_the_reset(self):
        # A trigger moves word 93 to its target in one step, past every ramp value.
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

    def poll(self, background):
        target = quiet.target('hacktribe')
        self.dsp.write(target['monitor_cave'], quiet.monitor_dispatcher('hacktribe'))
        self.put(quiet.STATE + 0x20, background)
        for name, value in (('SP', STACK), ('FP', STACK), ('RETS', HALT), ('PC', quiet.poll_entries('hacktribe')[0])):
            self.dsp.set_register(REG[name], value)
        self.assertTrue(self.dsp.run(200, until=target['yield_call'])['reached'])
        self.assertEqual(self.dsp.register(REG['SP']), STACK)
        self.assertEqual(self.dsp.register(REG['RETS']), HALT)

    def test_main_loop_poll_drops_the_cache_lines_the_arm_writes(self):
        # The worker has no data cache; this checks the address: P1 moved from STATE to the next 32-byte line.
        self.poll(0)
        self.assertEqual(self.dsp.register(REG['P1']), quiet.MASK & ~31)

    def test_background_drops_the_cache_lines_every_256th_pass(self):
        background = quiet.poll_entries('hacktribe')[1]
        self.put(quiet.STATE + 0x24, 0xFE)
        self.dsp.set_register(REG['P0'], 0)
        self.poll(background)
        self.assertEqual(self.word(quiet.STATE + 0x24), 0xFF)
        self.poll(background)
        self.assertEqual(self.word(quiet.STATE + 0x24), 0x100)

    def test_active_second_stage_keeps_original_ownership(self):
        self.dsp.write(0xFF9007CD, b'\x01')
        self.assertEqual(self.gate(), PART + 0xB0)
        self.assertEqual(self.word(quiet.STATE + 0x18), 0)


if __name__ == '__main__':
    unittest.main()
