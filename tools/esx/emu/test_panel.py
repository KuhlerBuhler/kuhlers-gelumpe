# SPDX-License-Identifier: GPL-2.0-only
"""The front panel of the board (machine.py): the schedules of keys, knobs, MIDI, dial and Effect switch, the
inputs between two runs, MIDI in and out, and the knobs, the ribbon, the Effect switch, the dial and the LEDs at
the pins, on a board with a dummy bootloader and NAND. No firmware needed."""

import types
import unittest

import firmware
import machine
import ssfdc

OS_BASE = 0x0C080000               # made up for the dummy OS, as are the table's place and content
ROTARY = OS_BASE + 0x60000


class Keys(unittest.TestCase):
    def test_a_key_schedule_parses_and_refuses_points_off_the_matrix(self):
        self.assertEqual(machine.parse_keys("9,0+11,3@0"), (0.0, {(9, 0), (11, 3)}))
        self.assertEqual(machine.parse_keys("@0.3"), (0.3, set()))
        with self.assertRaises(ValueError):
            machine.parse_keys("9,6@1")
        with self.assertRaises(ValueError):
            machine.parse_keys("9,0")                 # no @SECONDS
        self.assertEqual(machine.parse_knob("1,3,0x3FF@2.5"), (2.5, (1, 3), 1023))
        self.assertEqual(machine.parse_midi("FAF8@1"), (1.0, b"\xfa\xf8"))
        self.assertEqual((machine.parse_dial("+2@3"), machine.parse_dial("-1@3"), machine.parse_effect("9@1")),
                         ((3.0, 2), (3.0, -1), (1.0, 9)))
        with self.assertRaises(ValueError):
            machine.parse_effect("16@1")
        with self.assertRaises(ValueError):
            machine.parse_knob("4,0,0@0")

    def test_a_schedule_takes_its_inputs_by_time_and_at_one_time_keys_first(self):
        events = machine.schedule([(0.5, {(9, 2)})], [(0.5, (2, 3), 7)], [(0.2, b"\xfa")], [(0.5, 1)], [(0.1, 9)])
        self.assertEqual([(t, kind) for t, kind, _ in events], [(0.1, 4), (0.2, 2), (0.5, 0), (0.5, 1), (0.5, 3)])


class Leds(unittest.TestCase):
    """The LED matrix at the pins, on a board with a dummy bootloader and NAND (no firmware runs)."""

    def setUp(self):
        # A dummy OS with a made-up Effect switch table: a permutation that is neither the identity nor its own
        # inverse, so a lookup the wrong way round fails.
        os_ = bytearray(0x70000)
        at = ROTARY - OS_BASE
        os_[at:at + 16] = bytes((5 * i + 3) % 16 for i in range(16))
        fw = types.SimpleNamespace(bfs=types.SimpleNamespace(payload=bytes(1024), header=bytes(32)), bds=None,
                                   bss=types.SimpleNamespace(payload=bytes(os_)))
        profile = firmware.Profile("test", values={"os_base": OS_BASE, "rotary_table": ROTARY})
        self.m = machine.Machine(fw, internal=ssfdc.Image(0xE6), profile=profile)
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
        self.m.effect(10)                             # position 2 = table[3]: code 0b0011, columns 4 and 5 closed
        self.assertEqual(self.m.drive("G"), ~(0x10 | 0x80) & 0xFF)
        self.m.effect(5)                              # position 13 = table[2]: code 0b0010, columns 0, 4, 5 closed
        self.assertEqual(self.m.drive("G"), ~(0x01 | 0x10 | 0x80) & 0xFF)
        self.m.chip.write(0xA4000130, machine.ROW_CODE[13] << 4, 1)
        self.assertEqual(self.m.drive("G"), 0xFF, "only row 14 carries the switch")
        self.assertEqual(self.m.drive("H"), 0xEF, "at rest PH5 and PH6 high, PH4 low")
        self.m.dial_pins = 1
        self.assertEqual(self.m.drive("H") & 0x70, 0x20)
        self.assertEqual([s for _, s in machine.dial_states(0, 1)], [1, 0, 2, 3])
        self.assertEqual([s for _, s in machine.dial_states(0, -2)], [2, 0, 1, 3] * 2)
        times = [t for t, _ in machine.dial_states(1.0, 2)]
        self.assertAlmostEqual(times[4] - times[3], machine.DIAL_HOLD + machine.DIAL_GAP)

    def test_the_inputs_hold_from_now_on_and_refuse_what_the_panel_has_not(self):
        self.m.chip.write(0xA4000110, 0x5500, 2)      # PJCR: PJ7-PJ4 outputs
        self.m.chip.write(0xA4000130, machine.ROW_CODE[9] << 4, 1)
        self.m.press((9, 2))
        self.assertEqual(self.m.drive("G"), ~0x04 & 0xFF, "PLAY held: column 2 of row 9 low")
        self.m.press((9, 2), False)
        self.assertEqual(self.m.drive("G"), 0xFF)
        self.m.chip.write(0xA4000106, 0x4455, 2)      # PD7, PD5, PD3-PD0 outputs
        self.m.chip.write(0xA4000126, 0x20, 1)        # group 2 selected
        self.m.knob((2, 3), 0x155)
        self.assertEqual(self.m.chip.analog[3], 0x155, "a knob of the selected group reaches its input at once")
        for bad in (lambda: self.m.press((16, 0)), lambda: self.m.press((0, 6)), lambda: self.m.knob((3, 4), 0),
                    lambda: self.m.knob((0, 0), 1024), lambda: self.m.effect(16)):
            with self.assertRaises(ValueError):
                bad()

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


class Midi(unittest.TestCase):
    """MIDI in and out of the board, on the same dummy board."""

    def setUp(self):
        Leds.setUp(self)

    def test_midi_out_hands_on_whole_messages_and_empties_the_transmitter(self):
        tx = self.m.chip.tx
        tx += [0x90, 0x3C, 0x7F, 0xF8, 0x3E, 0x40, 0xB0, 0x07]
        self.assertEqual(self.m.midi_out(), [b"\x90\x3c\x7f", b"\xf8", b"\x90\x3e\x40"],
                         "a clock in between stands alone, running status is written out")
        self.assertEqual(tx, [], "the transmitter's bytes are taken")
        tx += [0x64, 0xF0, 0x42, 0x01, 0xF8, 0x02, 0xF7, 0xC0, 0x05, 0xF2, 0x01]
        self.assertEqual(self.m.midi_out(), [b"\xb0\x07\x64", b"\xf8", b"\xf0\x42\x01\x02\xf7", b"\xc0\x05"],
                         "the controller ends in the next call, the SysEx is whole, the song position waits")
        tx += [0x02, 0x10]
        self.assertEqual(self.m.midi_out(), [b"\xf2\x01\x02"], "after a system message there is no running status")

    def test_midi_in_before_the_start_is_dropped(self):
        self.assertFalse(self.m.midi(b"\xfa"))
        self.assertEqual((self.m.midi_dropped, list(self.m.chip.rx)), (1, []))
        self.m.booted = True
        self.assertTrue(self.m.midi(b"\xc0\x05"))
        self.assertEqual(list(self.m.chip.rx), [0xC0, 0x05])


if __name__ == "__main__":
    unittest.main()
