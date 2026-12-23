# SPDX-License-Identifier: GPL-2.0-only
"""The NAND chip at the command level (nand.py): ID, status, reads that run on, program, erase and write
protect. No firmware needed."""

import unittest

import nand
import ssfdc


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

    def test_reads_of_areas_b_and_c_run_on_from_their_start_in_the_next_page(self):
        self.image.raw[528 + 512:528 + 528] = bytes(range(16))          # page 1's spare area
        self.chip.command(0x50)
        self.address(14, 0, 0)
        self.assertEqual(bytes(self.chip.read() for _ in range(4)), bytes([self.image.raw[526], self.image.raw[527], 0, 1]),
                         "area C runs on into the next page's spare area")
        self.image.raw[528:528 + 4] = b"\x11\x22\x33\x44"
        self.chip.command(0x01)
        self.address(254, 0, 0)
        run = bytes(self.chip.read() for _ in range(2 + 16 + 3))       # bytes 510-527 of page 0, then page 1
        self.assertEqual(run[-3:], b"\x11\x22\x33", "area B runs on into the next page from byte 0")

    def test_a_read_goes_on_where_it_stopped_after_a_status_and_sees_a_program(self):
        self.chip.command(0x00)
        self.address(0, 64, 0)
        self.assertEqual(self.chip.read(), 0xFF)
        self.chip.command(0x70)
        self.assertEqual(self.chip.read(), 0xC0)
        self.image.raw[64 * 528 + 1] = 0x5A                               # the page changes in between
        self.chip.command(0x00)                                           # back to reading, no new address
        self.assertEqual(self.chip.read(), 0x5A, "the next byte of the same page, as the image holds it now")

    def test_a_read_past_the_last_page_wraps_to_the_first(self):
        last = self.image.blocks * ssfdc.PAGES - 1
        self.chip.command(0x00)
        self.address(0, last & 0xFF, last >> 8)
        run = bytes(self.chip.read() for _ in range(528 + 10))
        self.assertEqual(run[528:], ssfdc.CIS, "page 0 follows the last page")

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
        self.assertFalse(self.chip.dirty, "nothing written")

    def test_a_program_and_an_erase_make_the_chip_dirty_and_tell_its_image(self):
        """What the host keeps (the NAND file, the card folder) is written back only after the chip wrote."""
        touched = []
        self.image.touch = lambda: touched.append(len(self.chip.log))
        self.chip.command(0x90)
        self.address(0)
        self.chip.command(0x00)
        self.address(0, 64, 0)
        self.chip.read()
        self.assertEqual((self.chip.dirty, touched), (False, []), "reads write nothing")
        self.chip.command(0x80)
        self.address(0, 64, 0)
        self.chip.write(0)
        self.chip.command(0x10)
        self.assertEqual((self.chip.dirty, touched), (True, [1]))
        self.chip.dirty = False                             # the host saved it
        self.chip.command(0x60)
        self.address(64, 0)
        self.chip.command(0xD0)
        self.assertEqual((self.chip.dirty, touched), (True, [1, 2]))


if __name__ == "__main__":
    unittest.main()
