# SPDX-License-Identifier: GPL-2.0-only
"""The HD44780 display (lcd.py): four-bit start, the two lines, reads and custom characters. No firmware needed."""

import unittest

import lcd


class Display(unittest.TestCase):
    """The display driven as the bootloader drives it: nibbles with E pulses (0x0C002C08)."""

    def setUp(self):
        self.lcd = lcd.Lcd()

    def nibble(self, rs, value):
        self.lcd.pins(1, rs, 0, value)
        self.lcd.pins(0, rs, 0, value)

    def byte(self, rs, value):
        self.nibble(rs, value >> 4)
        self.nibble(rs, value & 15)

    def read(self, rs):
        out = 0
        for shift in (4, 0):
            self.lcd.pins(1, rs, 1, 0)
            out |= self.lcd.bus << shift
            self.lcd.pins(0, rs, 1, 0)
        return out

    def init(self):
        for n in (3, 3, 3, 2):
            self.nibble(0, n)
        for cmd in (0x28, 0x08, 0x01, 0x06, 0x0C):
            self.byte(0, cmd)

    def test_init_and_two_lines(self):
        self.init()
        self.assertTrue(self.lcd.four_bit and self.lcd.on)
        self.byte(0, 0x80)
        for c in b"KORG":
            self.byte(1, c)
        self.byte(0, 0x80 | 0x40)                 # position 8 is DDRAM 0x40
        for c in b"SX":
            self.byte(1, c)
        self.assertEqual(self.lcd.lines(), ("KORG    ", "SX    "))
        self.assertEqual(self.read(0), 0x42, "busy flag clear, address counter after the two letters")

    def test_custom_characters(self):
        self.init()
        self.byte(0, 0x40 | 2 * 8)                # CGRAM of character 2
        for row in (0b11011, 0b11011, 0b11111, 0b11100, 0b11111, 0b11011, 0b11011, 0):
            self.byte(1, row)
        self.byte(0, 0x80)
        self.byte(1, 2)
        self.assertEqual(self.lcd.glyph(2)[:3], ["##.##", "##.##", "#####"])
        self.assertEqual(self.lcd.lines()[0], "{2}       ")
        self.assertEqual(self.lcd.lines({tuple(self.lcd.glyph(2)): "K"})[0], "K       ")


if __name__ == "__main__":
    unittest.main()
