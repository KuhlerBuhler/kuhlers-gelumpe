"""Input and patch guards of the native IFX verification harness."""
import hashlib
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'dsp'))
import ifx_quiet_qemu as probe


class Guards(unittest.TestCase):
    def test_patch_requires_expected_original_bytes(self):
        patch = dict(changes=[dict(file=2, bytes='0405', expect=hashlib.sha256(b'\x02\x03').hexdigest())])
        self.assertEqual(probe.apply_verified(bytes(range(8)), patch), b'\x00\x01\x04\x05\x04\x05\x06\x07')
        with self.assertRaisesRegex(ValueError, 'expected'):
            probe.apply_verified(bytes(8), patch)

    def test_patch_refuses_overlap_and_outside_writes(self):
        change = dict(file=2, bytes='0405', expect=hashlib.sha256(b'\x02\x03').hexdigest())
        with self.assertRaisesRegex(ValueError, 'overlap'):
            probe.apply_verified(bytes(range(8)), dict(changes=[change, change]))
        with self.assertRaisesRegex(ValueError, 'outside'):
            probe.apply_verified(bytes(range(3)), dict(changes=[change]))

    def test_input_sequence_is_bounded_reproducible_and_exercises_nonzero_edges(self):
        values = probe.sample_inputs(256)
        self.assertEqual(values, probe.sample_inputs(256))
        self.assertEqual(len(values), 256)
        self.assertIn(-(1 << 31), values)
        self.assertIn((1 << 31) - 1, values)
        self.assertGreater(sum(value != 0 for value in values), 240)
        self.assertTrue(all(-(1 << 31) <= value < 1 << 31 for value in values))
        for count in (0, 15, 4097):
            with self.assertRaises(ValueError):
                probe.sample_inputs(count)

    def test_budget_applies_masks_like_the_arm_one_new_part_a_write(self):
        self.assertEqual(list(probe.arm_masks(0, 0xFFFF)), [(2 << n) - 1 for n in range(16)])
        self.assertEqual(list(probe.arm_masks(0xAAAA, 0xFFFF)), [0xAAAB, 0xAAAF, 0xAABF, 0xAAFF, 0xABFF, 0xAFFF, 0xBFFF, 0xFFFF])
        self.assertEqual(list(probe.arm_masks(0xFFFF, 0x5555)), [0x5555])
        self.assertEqual(list(probe.arm_masks(0xFFFF, 0)), [0])

    def test_monitor_mask_cannot_address_parts_outside_the_device(self):
        for mask in (-1, 0x10000, None):
            with self.assertRaisesRegex(ValueError, '16 parts'):
                probe.compare(b'', {}, 'hacktribe', '', monitor_mask=mask)

    def test_comparison_rejects_an_unknown_signal_mode_before_loading_firmware(self):
        for mode in ('', 'bypass', None):
            with self.assertRaisesRegex(ValueError, 'comparison mode'):
                probe.compare(b'', {}, 'hacktribe', '', mode=mode)

    def test_reset_wait_is_bounded_and_does_not_claim_scheduler_time(self):
        class Fake:
            target = {'loader': 0x1859C}
            def __init__(self):
                self.calls = []
            def word(self, address):
                return int(len(self.calls) < 3)
            def background(self):
                self.calls.append(self.target['loader'])
        box = Fake()
        self.assertEqual(probe.finish_reset(box, limit=3), 3)
        self.assertEqual(box.calls, [0x1859C] * 3)
        with self.assertRaisesRegex(ValueError, 'bounded'):
            probe.finish_reset(Fake(), limit=0)
        with self.assertRaisesRegex(RuntimeError, 'did not finish'):
            probe.finish_reset(Fake(), limit=2)

    def test_ifx_off_waits_for_the_firmware_ramp_of_word_93(self):
        class Fake:
            target = {'part': 0x1000}
            def __init__(self):
                self.memory, self.frames = {0x1000 + 4 * 93: 3}, 0
            def put(self, address, value):
                self.memory[address] = value
            def word(self, address):
                return self.memory.get(address, 0)
            def frame(self):
                self.frames += 1
                self.memory[0x1000 + 4 * 93] -= 1
        box = Fake()
        self.assertEqual(probe.ramp_off((box,)), 3)
        self.assertEqual(box.word(0x1000 + 4 * 92), 0)
        stuck = Fake()
        stuck.frame = lambda: None
        with self.assertRaisesRegex(RuntimeError, 'did not reach zero'):
            probe.ramp_off((stuck,), limit=4)
        with self.assertRaisesRegex(ValueError, 'bounded'):
            probe.ramp_off((box,), limit=0)

    def test_reset_observation_rejects_an_unbounded_sample_count(self):
        for count in (0, 1023, 65537, None):
            with self.assertRaisesRegex(ValueError, 'zero-input observation'):
                probe.reset(b'', {}, 'hacktribe', '', zero_samples=count)

    def test_unit_staging_uses_the_executed_descriptor_defaults(self):
        memory = bytearray(1024)
        memory[0x104] = 2
        struct.pack_into('<I', memory, 0x114, 0x200)
        struct.pack_into('<II', memory, 0x200, 0x300, 0x320)
        memory[0x305], memory[0x325] = 127, 12
        read = lambda address, size: memory[address:address + size]
        values = probe.staging_defaults(read, 0x100)
        self.assertEqual(len(values), 26)
        self.assertEqual(values[:2], [127 << 8, 12 << 8])
        self.assertEqual(values[2:24], [0] * 22)
        self.assertEqual(values[24:], [127 << 8, 127 << 8])
        memory[0x104] = 25
        with self.assertRaisesRegex(ValueError, 'staging parameter area'):
            probe.staging_defaults(read, 0x100)


if __name__ == '__main__':
    unittest.main()
