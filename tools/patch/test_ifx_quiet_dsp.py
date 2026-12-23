"""IFX quiet DSP payload and dispatchers, without firmware data."""
import struct
import unittest

import ifx_quiet_dsp as quiet


def branch_target(at, word):
    """Decode a 32-bit Blackfin JUMP.L or CALL back to its absolute destination."""
    high, low = struct.unpack('<HH', word)
    offset = (high & 0xFF) << 16 | low
    if offset & 0x800000:
        offset -= 1 << 24
    return (at + 2 * offset) & 0xFFFFFFFF


class Payload(unittest.TestCase):
    def test_code_and_state_do_not_overlap(self):
        for build in ('hacktribe', 'stock', 'synth'):
            data = quiet.payload(build)
            self.assertLessEqual(len(data), 2160)
            effect, monitor = struct.unpack_from('<II', data)
            for entry in (effect, monitor):
                self.assertTrue(quiet.CODE + 8 <= entry < quiet.CODE + len(data))
            self.assertNotEqual(effect, monitor)
            self.assertLessEqual(quiet.CODE + len(data), quiet.STATE)

    def test_dispatchers_fit_their_measured_caves(self):
        for build in ('hacktribe', 'stock', 'synth'):
            target = quiet.target(build)
            monitor = quiet.monitor_dispatcher(build)
            self.assertLessEqual(len(monitor), 72)
            self.assertLessEqual(len(quiet.effect_dispatcher(build)), 72)
            at, expected = quiet.arm_marker(build)
            self.assertEqual(expected, int.from_bytes(quiet.call(target['monitor_site'], target['monitor_cave']), 'little'))
            self.assertEqual(at, target['monitor_arm'])

    def test_effect_dispatcher_returns_through_the_replaced_instructions(self):
        for build in ('hacktribe', 'stock', 'synth'):
            # R0 = P1; P0 = [P2++]; RTS
            self.assertIn(bytes.fromhex('41305090' + '1000'), quiet.effect_dispatcher(build))

    def test_main_loop_polls_in_the_effect_cave_and_goes_on_to_its_yield(self):
        for build in ('hacktribe', 'stock', 'synth'):
            target = quiet.target(build)
            effect, monitor = quiet.effect_dispatcher(build), quiet.monitor_dispatcher(build)
            poll, background = quiet.poll_entries(build)
            self.assertTrue(target['effect_cave'] <= poll < target['effect_cave'] + len(effect))
            self.assertTrue(quiet.CODE + 8 <= background < quiet.CODE + len(quiet.payload(build)))
            # P1.L = poll; P1.H = poll >> 16
            self.assertEqual(struct.unpack('<4H', quiet.set_p1(poll)), (0xE109, poll & 0xFFFF, 0xE149, poll >> 16))
            state = target['monitor_cave'] + len(monitor) - 12
            self.assertEqual(branch_target(target['effect_cave'] + len(effect) - 4, effect[-4:]), state)
            # FLUSHINV [P1++]; FLUSHINV [P1]: without them the DSP keeps reading its cached copy of the ARM's words
            self.assertEqual(monitor[-6:-2], bytes.fromhex('69024902'))
            short, = struct.unpack('<H', monitor[-2:])
            self.assertEqual(short >> 12, 2)
            self.assertEqual(state + 10 + 2 * (short & 0xFFF), target['yield_call'])

    def test_branches_wrap_the_address_space_and_refuse_far_targets(self):
        self.assertEqual(branch_target(0x1859C, quiet.call(0x1859C, 0xFFA0B8BC)), 0xFFA0B8BC)
        self.assertEqual(branch_target(0xFFA0B8BC, quiet.jump(0xFFA0B8BC, 0x1859C)), 0x1859C)
        with self.assertRaises(ValueError):
            quiet.call(0x01F18000, 0xFFA0B8BC)
        with self.assertRaises(ValueError):
            quiet.jump(0x1859C, 0xFFA0B8BD)


if __name__ == '__main__':
    unittest.main()
