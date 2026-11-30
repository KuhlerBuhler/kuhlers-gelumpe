# SPDX-License-Identifier: GPL-2.0-only
"""Card images with FAT12 (fat12.py): every layout, and files that go on and come back. No firmware needed."""

import random
import unittest

import fat12
import ssfdc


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


if __name__ == "__main__":
    unittest.main()
