"""The start trace ends before main-screen frame work."""
import importlib.util
import struct
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import bootmap
import machine


class BoundaryMachine:
    main_at = 23_000_000

    def __init__(self, payload, flash):
        self.profile = SimpleNamespace(build=payload.decode())
        self.time_ns = 0
        self.asserts = []
        self.powered = True
        self.reset = None
        self.pre_main_seen = False
        self.main_frame_seen = False
        self.events = {}

    def run_until(self, seconds):
        self.time_ns = round(seconds * 1e9)
        self.pre_main_seen |= self.time_ns >= 21_000_000
        self.main_frame_seen |= self.main_at is not None and self.time_ns >= 25_000_000

    def screen(self):
        return 1 if self.main_at is not None and self.time_ns >= self.main_at else 9

    def loading(self):
        return False

    def note(self, name):
        self.events[name] = self.time_ns


class TraceBoundary(unittest.TestCase):
    def test_each_build_keeps_startup_work_but_stops_before_main_frame(self):
        with patch.object(bootmap, 'Probe', BoundaryMachine):
            for build in (b'hacktribe', b'stock', b'synth'):
                with self.subTest(build=build):
                    m = bootmap.run(build, None, seconds=0.1)
                    self.assertTrue(m.pre_main_seen)
                    self.assertFalse(m.main_frame_seen)
                    self.assertIn('screen_1', m.events)

    def test_a_start_mode_without_main_keeps_its_whole_observation(self):
        with patch.object(bootmap, 'Probe', BoundaryMachine), patch.object(BoundaryMachine, 'main_at', None):
            m = bootmap.run(b'hacktribe', None, seconds=0.1)
        self.assertGreaterEqual(m.time_ns, 100_000_000)
        self.assertTrue(m.pre_main_seen)
        self.assertNotIn('screen_1', m.events)

    def test_a_watchdog_reset_in_a_start_mode_is_a_crash_of_that_start(self):
        class Resets(BoundaryMachine):
            main_at = None

            def run_until(self, seconds):
                super().run_until(seconds)
                if self.time_ns >= 30_000_000:
                    self.reset = {"cause": "timeout", "ms": 30.0}

        with patch.object(bootmap, 'Probe', Resets):
            m = bootmap.run(b'hacktribe', None, seconds=0.1)
        self.assertLess(m.time_ns, 100_000_000)
        self.assertEqual(bootmap.cpu_error(m.asserts), 'watchdog reset (timeout)')


# Places no code of the bare image reaches (as in test_watchdog.py)
PROFILE = SimpleNamespace(build='bare', assert_handler=0xC7F00000, flash_read=0xC7F00010, dsp_upload=0xC7F00020, tx_full=0xC7F00030,
                          user_mark=machine.SAMPLER_USER_MARK, screens=0xC0F00100, site=lambda name: 0xC7F00040, value=lambda name: 0xC0F00100)
MARK = 0xC0F00000


@unittest.skipUnless(importlib.util.find_spec('unicorn'), 'Unicorn not installed')
class ResetVector(unittest.TestCase):
    def boot(self, vector):
        """An image whose start code at 0xC0000070 writes 1 to MARK and then waits for interrupts."""
        image = bytearray(0x1000)
        struct.pack_into('<I', image, 0, vector)
        struct.pack_into('<I', image, 0x20, 0xC0000070)
        struct.pack_into('<6I', image, 0x70, 0xE59F000C, 0xE3A01001, 0xE5801000, 0xEE070F90, 0xEAFFFFFD, MARK)
        with patch.object(machine, 'identify', return_value=PROFILE):
            m = bootmap.run(bytes(image), None, seconds=0.01)
        return m, m.u32(MARK)

    def test_the_start_goes_through_the_reset_vector(self):
        m, mark = self.boot(0xE59FF018)                     # ldr pc, [pc, #0x18]
        self.assertEqual((m.asserts, mark), ([], 1))
        self.assertIn(0xC0000000, m.blocks)

    def test_a_reset_vector_that_is_no_instruction_fails_the_start(self):
        m, mark = self.boot(0xE7F000F0)
        self.assertEqual((len(m.asserts), mark), (1, 0))
        self.assertIn('0xc0000000', m.asserts[0]['file'])


if __name__ == '__main__':
    unittest.main()
