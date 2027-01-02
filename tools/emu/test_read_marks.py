# SPDX-License-Identifier: GPL-2.0-only
"""The C read hook of the start phase (arm_tick.c, blech_mark_read) marks what Probe._read marks."""

import ctypes
import random
import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import machine  # noqa: E402
from bootmap import IMAGE, IMAGE_SIZE, SPLASH, Probe, _ReadMarks  # noqa: E402


class ReadMarksTest(unittest.TestCase):
    def test_it_marks_the_same_bytes_as_the_python_hook_until_the_main_screen(self):
        library = machine._arm_tick_library()
        if library is None:
            self.skipTest("no C compiler")
        rng = random.Random(1)
        reads = [(IMAGE + rng.randrange(IMAGE_SIZE - 4), rng.choice((1, 2, 4))) for _ in range(500)] + [(IMAGE, 4), (IMAGE + IMAGE_SIZE - 4, 4), (SPLASH, 4)]
        python = types.SimpleNamespace(main=False, image_read=bytearray(IMAGE_SIZE), note=lambda name: None)
        native = bytearray(IMAGE_SIZE)
        seen = (ctypes.c_char * IMAGE_SIZE).from_buffer(native)
        marks = _ReadMarks(ctypes.addressof(seen), IMAGE, IMAGE_SIZE, 0)

        def read(address, size):
            Probe._read(python, None, 0, address, size, 0, None)
            library.blech_mark_read(None, ctypes.c_int(0), ctypes.c_uint64(address), ctypes.c_int(size), ctypes.c_int64(0), ctypes.byref(marks))

        for address, size in reads:
            read(address, size)
        self.assertEqual(native, python.image_read)
        self.assertGreater(sum(native), 500)
        library.blech_mark_read(None, ctypes.c_int(0), ctypes.c_uint64(IMAGE + IMAGE_SIZE - 1), ctypes.c_int(4), ctypes.c_int64(0), ctypes.byref(marks))
        python.image_read[-1] = 1            # past the end nothing is written
        self.assertEqual(native, python.image_read)
        python.main, marks.off = True, 1
        read(IMAGE + 0x1000, 4)
        read(IMAGE + 0x1010, 4)
        self.assertEqual(native, python.image_read)


if __name__ == "__main__":
    unittest.main()
