# SPDX-License-Identifier: GPL-2.0-only
"""Which screens of a start way count in the report (startmodes.settled). No firmware needed."""

import unittest

import startmodes


class StartModes(unittest.TestCase):
    def test_only_screens_that_stood_count_and_repeats_fold(self):
        screens = [(0.0, "A", "1"), (0.001, "B", "1"), (0.5, "A", "1"), (0.6, "A", "1"), (0.7, "C", "2")]
        self.assertEqual(startmodes.settled(screens, 0.705), ["B|1", "A|1"], "A for 1 ms and C for 5 ms do not count")
        self.assertEqual(startmodes.settled(screens, 0.8), ["B|1", "A|1", "C|2"])


if __name__ == "__main__":
    unittest.main()
