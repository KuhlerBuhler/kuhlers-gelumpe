# SPDX-License-Identifier: GPL-2.0-only
"""The display light as the eye sees it, from the pin changes the firmware makes (backlight.py)."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from backlight import Backlight  # noqa: E402

MS = 1_000_000
R, G, B = 0x08, 0x10, 0x20


def pwm(light, start_ms, periods, edges, period_ms=8):
    """Drive `light` with the same period again and again: `edges` is [(ms into the period, pins)]."""
    for n in range(periods):
        for at, pins in edges:
            light.write(int((start_ms + n * period_ms + at) * MS), pins)
    return int((start_ms + periods * period_ms) * MS)


class BacklightTest(unittest.TestCase):
    def test_white_before_the_firmware_drives_the_pins(self):
        self.assertEqual(Backlight().levels(5 * MS), [255, 255, 255])

    def test_the_start_dims_without_a_colour_of_its_own(self):
        """The pins of a start with POWER SAVE on, as the emulator runs it (Hacktribe with BLECH): white at 63 ms, from 118 ms red and
        green in turn for 1 ms, white again at 291 ms. The one long period before and after is no PWM: it must not light the
        display green or purple."""
        light, seen = Backlight(), []
        edges = [(63, R | G | B), (118, R), (119, 0)]
        for n in range(6):
            edges += [(136 + 27 * n, G), (137 + 27 * n, 0), (154 + 27 * n, R), (155 + 27 * n, 0)]
        edges = [e for e in edges if e[0] < 291] + [(291, R | G | B)]
        for t in range(0, 400, 1):
            while edges and edges[0][0] <= t:
                at, pins = edges.pop(0)
                light.write(at * MS, pins)
            seen.append(light.levels(t * MS))
        self.assertEqual(seen[60], [255, 255, 255])
        self.assertEqual(seen[100], [255, 255, 255])
        self.assertLess(max(max(s) for s in seen[150:290]), 30, "dimmed")
        self.assertEqual(seen[322], [255, 255, 255])
        self.assertLess(max(max(s) - min(s) for s in seen), 30, "never a colour")

    def test_plain_pins_are_full_or_dark(self):
        light = Backlight()
        light.write(0, R | G | B)
        self.assertEqual(light.levels(500 * MS), [255, 255, 255], "stock: white")
        light.write(500 * MS, G)
        self.assertEqual(light.levels(531 * MS), [0, 255, 0])

    def test_a_pwm_level_is_its_share_of_the_period(self):
        """Red at 5 of 16 as the emulator runs it: on 5.5 ms into each 8 ms period, off at its end (2.5 ms lit)."""
        light = Backlight()
        light.write(0, 0)
        end = pwm(light, 0, 10, [(5.5, R), (8, 0)])
        self.assertEqual(light.levels(end), [80, 0, 0], "5/16 of 255, a dimmer red")

    def test_a_mix_of_three_levels(self):
        """3, 8 and 12 of 16: blue rises 2 ms into the period, green 4 ms, red 6.5 ms, all go dark at 8 ms."""
        light = Backlight()
        light.write(0, 0)
        end = pwm(light, 0, 10, [(2, B), (4, B | G), (6.5, R | G | B), (8, 0)])
        self.assertEqual(light.levels(end), [round(1.5 / 8 * 255), round(4 / 8 * 255), round(6 / 8 * 255)])

    def test_a_pin_that_stops_switching_is_plain_again(self):
        light = Backlight()
        light.write(0, 0)
        end = pwm(light, 0, 10, [(5.5, R), (8, 0)])
        light.write(end, R)
        self.assertEqual(light.levels(end + 200 * MS), [255, 0, 0])

    def test_power_off_is_dark(self):
        light = Backlight()
        light.write(0, R | G | B)
        light.off(10 * MS)
        self.assertEqual(light.levels(20 * MS), [0, 0, 0])


if __name__ == "__main__":
    unittest.main()
