# SPDX-License-Identifier: GPL-2.0-only
"""The SmartMedia format (ssfdc.py): ECC, block addresses and logical sectors on an image. No firmware needed."""

import random
import unittest

import ssfdc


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


if __name__ == "__main__":
    unittest.main()
