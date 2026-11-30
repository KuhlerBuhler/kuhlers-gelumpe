# SPDX-License-Identifier: GPL-2.0-only
"""The ESX-1 models without firmware: SmartMedia format, NAND chip, display, on-chip peripherals.

    python -m unittest test_models        (from tools/esx/emu)
"""
import random
import types
import unittest

import fat12
import lcd
import machine
import nand
import sh3
import sh7709s
import ssfdc
import startmodes


class Ssfdc(unittest.TestCase):
    def test_ecc_of_uniform_pages_and_single_bit_errors(self):
        self.assertEqual(ssfdc.ecc(bytes(256)), b"\xff\xff\xff")
        self.assertEqual(ssfdc.ecc(b"\xff" * 256), b"\xff\xff\xff")
        rng = random.Random(3)
        data = bytearray(rng.randrange(256) for _ in range(256))
        good = ssfdc.ecc(data)
        seen = set()
        for byte in (0, 1, 77, 255):
            for bit in range(8):
                data[byte] ^= 1 << bit
                bad = ssfdc.ecc(data)
                data[byte] ^= 1 << bit
                syndrome = int.from_bytes(bytes(a ^ b for a, b in zip(good, bad)), "big")
                self.assertEqual(bin(syndrome).count("1"), 11, "one flipped bit changes 11 parity bits")
                seen.add(syndrome)
        self.assertEqual(len(seen), 32, "every bit has its own syndrome")

    def test_block_address_has_even_parity_and_round_trips(self):
        for logical in (0, 1, 2, 500, 999):
            field = int.from_bytes(ssfdc.block_address(logical), "big")
            self.assertEqual(bin(field).count("1") % 2, 0)
            self.assertEqual(ssfdc.logical_of(field), logical)
        self.assertIsNone(ssfdc.logical_of(0x0000), "the CIS block")
        self.assertIsNone(ssfdc.logical_of(0xFFFF), "an erased block")
        self.assertIsNone(ssfdc.logical_of(0x1003), "bad parity")
        with self.assertRaises(ValueError):
            ssfdc.block_address(1000)

    def test_a_write_goes_where_the_redundant_areas_put_the_block(self):
        """A driver places blocks freely: here logical block 195 sits where the layout would put 191. Writing
        191 must leave 195 alone and take a free block."""
        image = ssfdc.Image(0x76).format()
        place = image.physical(191)
        for p in range(ssfdc.PAGES):
            image.program(place, p, bytes([p]) * 512, ssfdc.block_address(195))
        image.write(191 * ssfdc.PAGES, b"\x5a" * 512)
        self.assertEqual(image.read(195 * ssfdc.PAGES + 7), bytes([7]) * 512, "195 kept")
        self.assertEqual(image.read(191 * ssfdc.PAGES), b"\x5a" * 512)
        table = image.table()
        self.assertEqual(table[195], place)
        self.assertNotEqual(table[191], place)
        image.write(191 * ssfdc.PAGES + 1, b"\xa5" * 512)
        self.assertEqual(image.table()[191], table[191], "a mapped block is written in place")

    def test_image_writes_logical_sectors_and_reads_them_back(self):
        image = ssfdc.Image(0x75).format()
        self.assertEqual((image.blocks, image.zones), (2048, 2))
        self.assertEqual(image.page(0, 0)[:10], ssfdc.CIS)
        data = bytes(random.Random(4).randrange(256) for _ in range(512 * 40))
        image.write(31990, data)                    # crosses a block and the zone border at logical block 1000
        self.assertEqual(image.read(31990, 40), data)
        table = image.table()
        self.assertEqual(table[999], 1000, "zone 0 starts after the CIS block")
        self.assertEqual(table[1000], 1024, "zone 1 starts at physical block 1024")
        raw = image.page(table[999], 31)
        self.assertEqual(raw[512 + 13:512 + 16], ssfdc.ecc(raw[:256]))
        self.assertEqual(raw[512 + 8:512 + 11], ssfdc.ecc(raw[256:512]))

    def test_an_image_saved_as_bytes_loads_again(self):
        image = ssfdc.Image(0xE6).format()
        image.write(100, b"\x5a" * 512)
        again = ssfdc.Image.load(bytes(image.raw))
        self.assertEqual((again.device, again.read(100)), (0xE6, b"\x5a" * 512))
        with self.assertRaises(ValueError):
            ssfdc.Image.load(bytes(1000))


class Chip(unittest.TestCase):
    def setUp(self):
        self.image = ssfdc.Image(0x73).format()
        self.chip = nand.Nand(self.image, maker=0x98)

    def address(self, *parts):
        for p in parts:
            self.chip.address(p)

    def test_id_and_status(self):
        self.chip.command(0x90)
        self.address(0)
        self.assertEqual((self.chip.read(), self.chip.read()), (0x98, 0x73))
        self.chip.command(0x70)
        self.assertEqual(self.chip.read(), 0xC0, "ready and writable")
        self.chip.write_protect = True
        self.assertEqual(self.chip.read(), 0x40)

    def test_reads_areas_and_runs_on_into_the_next_page(self):
        self.chip.command(0x50)
        self.address(0, 0, 0)
        spare = bytes(self.chip.read() for _ in range(16))
        self.assertEqual(spare[6:8], b"\x00\x00", "the CIS block's address")
        self.chip.command(0x01)
        self.address(0, 0, 0)
        self.assertEqual(bytes(self.chip.read() for _ in range(10)), ssfdc.CIS, "area B: the second copy")
        self.chip.command(0x00)
        self.address(0, 31, 0)
        run = bytes(self.chip.read() for _ in range(528 + 10))
        self.assertEqual(run[528:538], self.image.page(1, 0)[:10], "page 31 runs on into page 32")

    def test_program_clears_bits_and_erase_sets_them(self):
        self.chip.command(0x80)
        self.address(0, 64, 0)
        for b in b"\x0f\xf0":
            self.chip.write(b)
        self.chip.command(0x10)
        self.assertEqual(self.image.page(2, 0)[:2], b"\x0f\xf0")
        self.chip.command(0x80)
        self.address(0, 64, 0)
        self.chip.write(0xF0)
        self.chip.command(0x10)
        self.assertEqual(self.image.page(2, 0)[:1], b"\x00", "programming only clears bits")
        self.chip.command(0x60)
        self.address(64, 0)
        self.chip.command(0xD0)
        self.assertEqual(self.image.page(2, 0), b"\xff" * 528)
        self.assertEqual(self.chip.log, [("program", 64), ("program", 64), ("erase", 64)])

    def test_write_protect_refuses_programs(self):
        self.chip.write_protect = True
        self.chip.command(0x80)
        self.address(0, 64, 0)
        self.chip.write(0)
        self.chip.command(0x10)
        self.assertEqual(self.chip.read() & 1, 1, "status says fail")
        self.assertEqual(self.image.page(2, 0)[0], 0xFF)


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


class Fat12(unittest.TestCase):
    def test_every_layout_starts_its_data_on_a_block_and_stays_fat12(self):
        for device in fat12.LAYOUTS:
            card = fat12.Card(ssfdc.Image(device).format())
            self.assertEqual(card.data_at % ssfdc.PAGES, 0, f"{device:#x}: data on a block border")
            self.assertLessEqual(card.clusters, 4084, f"{device:#x}: FAT12")
            self.assertGreaterEqual(card.fat_sectors * 512 * 2 // 3, card.clusters + 2, f"{device:#x}: the FAT holds all")
            self.assertLessEqual(card.total * 512, ssfdc.DEVICES[device][0] * 1000 // 1024, "1000 of 1024 blocks a zone")

    def test_files_go_on_and_come_back_also_from_the_raw_image(self):
        card = fat12.Card.new(0x75)
        big = bytes(random.Random(6).randrange(256) for _ in range(40_000))   # three clusters of 16 KiB
        card.add("esx0102n.bss", big)
        card.add("EMPTY.TXT", b"")
        card.add("A", b"x")
        again = fat12.Card(ssfdc.Image.load(bytes(card.image.raw)))
        self.assertEqual(again.files(), [("ESX0102N.BSS", 40_000), ("EMPTY.TXT", 0), ("A", 1)])
        self.assertEqual((again.read("ESX0102N.BSS"), again.read("empty.txt"), again.read("a")), (big, b"", b"x"))
        mbr = again.image.read(0)
        self.assertEqual((mbr[510:], mbr[450], int.from_bytes(mbr[454:458], "little")), (bytes([0x55, 0xAA]), 0x01, 35))
        with self.assertRaises(FileExistsError):
            card.add("A", b"y")
        with self.assertRaises(ValueError):
            card.add("TOOLONGNAME.BSS", b"")
        with self.assertRaises(FileNotFoundError):
            card.read("NONE.BIN")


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


class StartModes(unittest.TestCase):
    def test_only_screens_that_stood_count_and_repeats_fold(self):
        screens = [(0.0, "A", "1"), (0.001, "B", "1"), (0.5, "A", "1"), (0.6, "A", "1"), (0.7, "C", "2")]
        self.assertEqual(startmodes.settled(screens, 0.705), ["B|1", "A|1"], "A for 1 ms and C for 5 ms do not count")
        self.assertEqual(startmodes.settled(screens, 0.8), ["B|1", "A|1", "C|2"])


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


class Peripherals(unittest.TestCase):
    def setUp(self):
        self.core = sh3.Core()
        self.drive = {"G": 0x5A}
        self.changed = []
        self.chip = sh7709s.Chip(self.core, 3, drive=lambda p: self.drive.get(p, 0xFF),
                                 changed=self.changed.append)

    def test_ports_read_the_latch_on_outputs_and_the_board_on_inputs(self):
        self.chip.write(0xA400010C, 0x0055, 2)    # PGCR: G0-G3 output, G4-G7 other function
        self.chip.write(0xA400012C, 0x0F, 1)
        self.assertEqual(self.chip.read(0xA400012C, 1), 0x5F)
        self.assertEqual(self.changed, ["G", "G"])

    def test_timer_underflow_raises_its_interrupt_at_its_priority(self):
        self.chip.write(0xFFFFFEE2, 0x7000, 2)    # IPRA: TMU0 at 7
        self.chip.write(0xFFFFFE94, 99, 4)        # TCOR0
        self.chip.write(0xFFFFFE98, 99, 4)        # TCNT0
        self.chip.write(0xFFFFFE9C, 0x20, 2)      # UNIE, Pclk/4
        self.chip.write(0xFFFFFE92, 1, 1)         # start
        at = self.chip.next_event(0)
        self.assertEqual(at, 100 * 4 * 3, "100 steps of Pclk/4, three CPU cycles per Pclk")
        self.chip.advance(at - 50)
        self.assertEqual(self.core.regs.irq_level, 0)
        self.chip.advance(at + 1)
        self.assertEqual((self.core.regs.irq_level, self.core.regs.irq_intevt), (7, 0x400))
        self.assertTrue(self.chip.read(0xFFFFFE9C, 2) & 0x100, "UNF")
        self.chip.write(0xFFFFFE9C, 0x20, 2)      # the handler clears UNF
        self.assertEqual(self.core.regs.irq_level, 0)

    def test_a_timer_write_asks_the_board_to_plan_anew(self):
        calls = []
        chip = sh7709s.Chip(self.core, 3, retime=lambda: calls.append(1))
        chip.write(0xFFFFFE98, 5, 4)              # TCNT0
        chip.write(0xFFFFFE92, 1, 1)              # TSTR
        chip.read(0xFFFFFE98, 4)
        self.assertEqual(len(calls), 2, "writes move the next underflow, reads do not")

    def test_a_dma_transfer_ends_after_its_units_and_raises_dei(self):
        moved = []
        chip = sh7709s.Chip(self.core, 3, dma=lambda *t: moved.append(t), dma_unit=10)
        chip.write(0xA400001A, 0x7000, 2)         # IPRE: DMAC at 7
        chip.write(0xA4000020, 0xA8000000, 4)     # SAR0: the DSP port, as the OS sets it (0x0C0884EA)
        chip.write(0xA4000024, 0xAC0F0670, 4)     # DAR0
        chip.write(0xA4000028, 402, 4)            # DMATCR0
        chip.write(0xA4000060, 1, 2)              # DMAOR: DME
        chip.write(0xA400002C, 0x404D, 4)         # CHCR0: destination up, words, IE, DE
        self.assertEqual(chip.next_event(0), 4020, "402 units of 10 cycles")
        chip.advance(4019)
        self.assertEqual(moved, [])
        chip.advance(4020)
        self.assertEqual(moved, [(0xA8000000, 0xAC0F0670, 2, 402, 0, 2)])
        self.assertEqual((chip.read(0xA400002C, 4) & 2, chip.read(0xA4000024, 4), chip.read(0xA4000028, 4)),
                         (2, 0xAC0F0670 + 804, 0), "TE, DAR moved on, count done")
        self.assertEqual((self.core.regs.irq_level, chip.read(0xA4000000, 4)), (7, 0x800), "DEI0")
        chip.write(0xA400002C, 0x4048, 4)         # the handler disables the channel and clears TE (0x0C08858C)
        self.assertEqual((self.core.regs.irq_level, chip.next_event(5000)), (0, None))

    def test_the_transmitter_asks_for_data_while_tie_is_set(self):
        self.chip.write(0xA400001A, 0x0050, 2)    # IPRE: SCIF at 5
        self.chip.write(0xA4000154, 0x80 | 0x20, 2)
        self.assertEqual((self.core.regs.irq_level, self.chip.read(0xA4000000, 4)), (5, 0x960), "TXI2")
        self.chip.write(0xA4000156, 0xF8, 1)
        self.chip.write(0xA4000154, 0x20, 2)      # nothing left to send: TIE off
        self.assertEqual((self.core.regs.irq_level, self.chip.tx), (0, [0xF8]))

    def test_the_higher_priority_wins_and_intevt2_names_it(self):
        self.chip.write(0xA4000016, 0x000C, 2)    # IPRC: IRQ0 at 12
        self.chip.write(0xFFFFFEE2, 0x7000, 2)
        self.chip.raise_("TUNI0")
        self.chip.irq(0)
        self.assertEqual((self.core.regs.irq_level, self.chip.read(0xA4000000, 4)), (12, 0x600))
        self.chip.write(0xA4000004, 0xFE, 1)      # IRR0: clear IRQ0
        self.assertEqual((self.core.regs.irq_level, self.chip.read(0xA4000000, 4)), (7, 0x400))

    def test_serial_port_and_converter(self):
        self.chip.write(0xA4000156, 0x90, 1)
        self.assertEqual(self.chip.tx, [0x90])
        self.assertEqual(self.chip.read(0xA4000158, 2) & 0x60, 0x60, "transmit empty")
        self.chip.analog[1] = 0x3FF
        self.chip.write(0xA4000090, 0x20, 1)      # ADST
        self.assertTrue(self.chip.read(0xA4000090, 1) & 0x80, "ADF")
        self.assertEqual((self.chip.read(0xA4000084, 1), self.chip.read(0xA4000086, 1)), (0xFF, 0xC0))

    def test_other_registers_are_storage_and_noted_once(self):
        self.chip.write(0xFFFFFF60, 0x000B, 2)
        self.assertEqual(self.chip.read(0xFFFFFF60, 2), 0x000B)
        self.assertEqual(list(self.chip.unknown), [(0xFFFFFF60, 2, "W"), (0xFFFFFF60, 2, "R")])


if __name__ == "__main__":
    unittest.main()
