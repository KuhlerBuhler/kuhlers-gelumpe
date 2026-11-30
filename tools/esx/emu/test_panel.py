# SPDX-License-Identifier: GPL-2.0-only
"""The front panel of the board (machine.py): the schedules of keys, knobs, MIDI, dial and Effect switch,
and the knobs, the ribbon, the Effect switch, the dial and the LEDs at the pins, on a board with a dummy
bootloader and NAND. No firmware needed."""

import types
import unittest

import machine
import ssfdc


class Keys(unittest.TestCase):
    def test_a_key_schedule_parses_and_refuses_points_off_the_matrix(self):
        self.assertEqual(machine.parse_keys("0=9,0+11,3"), (0.0, {(9, 0), (11, 3)}))
        self.assertEqual(machine.parse_keys("0.3="), (0.3, set()))
        with self.assertRaises(ValueError):
            machine.parse_keys("1=9,6")
        self.assertEqual(machine.parse_knob("2.5=1,3,0x3FF"), (2.5, (1, 3), 1023))
        self.assertEqual(machine.parse_midi("1=FA F8"), (1.0, b"\xfa\xf8"))
        self.assertEqual((machine.parse_dial("3=+2"), machine.parse_dial("3=-1"), machine.parse_effect("1=9")),
                         ((3.0, 2), (3.0, -1), (1.0, 9)))
        with self.assertRaises(ValueError):
            machine.parse_effect("1=16")
        with self.assertRaises(ValueError):
            machine.parse_knob("0=4,0,0")


class Leds(unittest.TestCase):
    """The LED matrix at the pins, on a board with a dummy bootloader and NAND (no firmware runs)."""

    def setUp(self):
        # A dummy OS with a made-up Effect switch table: a permutation that is neither the identity nor its own
        # inverse, so a lookup the wrong way round fails.
        os_ = bytearray(0x70000)
        at = machine.ROTARY_TABLE - machine.OS_BASE
        os_[at:at + 16] = bytes((5 * i + 3) % 16 for i in range(16))
        fw = types.SimpleNamespace(bfs=types.SimpleNamespace(payload=bytes(1024), header=bytes(32)), bds=None,
                                   bss=types.SimpleNamespace(payload=bytes(os_)))
        self.m = machine.Machine(fw, internal=ssfdc.Image(0xE6))
        self.m.chip.write(0xA4000104, 0x5555, 2)      # PCCR: all outputs
        self.m.chip.write(0xA4000106, 0x0055, 2)      # PDCR: PD3-PD0 outputs

    def drive(self, row, pattern, cycles):
        self.m.chip.write(0xA4000124, 0, 1)           # blank, as the OS does (0x0C0B3C3A)
        self.m.chip.write(0xA4000126, row + machine.LED_FIRST_CODE, 1)
        self.m.chip.write(0xA4000124, pattern, 1)
        self.m.idle += cycles

    def test_the_knobs_of_the_selected_group_reach_the_converter(self):
        self.m.chip.write(0xA4000106, 0x4455, 2)      # PDCR: PD7, PD5 and PD3-PD0 outputs
        self.m.knobs = {(2, 1): 0x3FF, (1, 0): 7}
        self.m.chip.write(0xA4000126, 0x20, 1)        # PD5: group 2
        self.assertEqual(self.m.chip.analog, [machine.KNOB_MID, 0x3FF, machine.KNOB_MID, machine.KNOB_MID])
        self.m.chip.write(0xA4000126, 0x80, 1)        # PD7: group 1
        self.assertEqual(self.m.chip.analog[0], 7)
        self.m.chip.write(0xA4000090, 0x20, 1)        # ADST
        self.assertEqual(self.m.chip.read(0xA4000080, 2), (7 >> 2) << 8 | (7 << 6) & 0xC0,
                         "a word read of ADDRAH: H above, as the OS reads it (0x0C0814D8)")

    def test_the_ribbon_rests_released_and_the_others_at_mid_scale(self):
        self.m.chip.write(0xA4000106, 0x4455, 2)      # PD7, PD5, PD3-PD0 outputs
        self.m.chip.write(0xA4000126, 0x80, 1)        # group 1: (1,2) is the ribbon
        self.assertEqual(self.m.chip.analog, [machine.KNOB_MID, machine.KNOB_MID, 0x3FF, machine.KNOB_MID])
        self.assertEqual(set(machine.KNOBS), {(g, c) for g in range(4) for c in range(4)} - {(3, 2), (3, 3)},
                         "12 knobs, the slider and the ribbon; (3,2) and (3,3) unused")
        self.assertEqual(set(machine.KNOB_REST), {k for k, name in machine.KNOBS.items() if name == "Ribbon"})

    def test_the_effect_switch_closes_its_code_on_row_14_and_the_dial_drives_ph5_ph6(self):
        self.m.chip.write(0xA4000110, 0x5500, 2)      # PJCR: PJ7-PJ4 outputs
        self.m.chip.write(0xA4000130, machine.ROW_CODE[14] << 4, 1)   # select scan row 14
        self.m.effect = 10                            # position 2 = table[3]: code 0b0011, columns 4 and 5 closed
        self.assertEqual(self.m.drive("G"), ~(0x10 | 0x80) & 0xFF)
        self.m.effect = 5                             # position 13 = table[2]: code 0b0010, columns 0, 4, 5 closed
        self.assertEqual(self.m.drive("G"), ~(0x01 | 0x10 | 0x80) & 0xFF)
        self.m.chip.write(0xA4000130, machine.ROW_CODE[13] << 4, 1)
        self.assertEqual(self.m.drive("G"), 0xFF, "only row 14 carries the switch")
        self.assertEqual(self.m.drive("H"), 0xEF, "at rest PH5 and PH6 high, PH4 low")
        self.m.dial = 1
        self.assertEqual(self.m.drive("H") & 0x70, 0x20)
        self.assertEqual([s for _, s in machine.dial_states(0, 1)], [1, 0, 2, 3])
        self.assertEqual([s for _, s in machine.dial_states(0, -2)], [2, 0, 1, 3] * 2)
        times = [t for t, _ in machine.dial_states(1.0, 2)]
        self.assertAlmostEqual(times[4] - times[3], machine.DIAL_HOLD + machine.DIAL_GAP)

    def test_an_led_is_lit_when_its_row_drives_it_long_enough(self):
        self.m.leds()
        for _ in range(20):
            self.drive(0, 0x81, 1000)
            self.drive(5, 0x02, 3)                    # a glimpse: far below its share
            for row in range(1, machine.LED_ROWS):
                self.drive(row, 0, 1000)
        self.assertEqual(self.m.leds(), {(0, 0), (0, 7)})
        self.drive(3, 0x10, 1000)                     # one row held: lit all the window
        self.assertEqual(self.m.leds(), {(3, 4)})


if __name__ == "__main__":
    unittest.main()
