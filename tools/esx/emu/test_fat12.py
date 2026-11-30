# SPDX-License-Identifier: GPL-2.0-only
"""Card images with FAT12 (fat12.py): every layout, and files that go on and come back. No firmware needed."""

import contextlib
import io
import random
import tempfile
import unittest
from pathlib import Path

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

    def test_a_card_of_64_mib_keeps_its_size_in_the_32_bit_field(self):
        """Its partition has more than 65535 sectors, more than the 16-bit field holds."""
        card = fat12.Card.new(0x76)
        pbr = card.image.read(card.start)
        self.assertEqual((int.from_bytes(pbr[19:21], "little"), int.from_bytes(pbr[32:36], "little")),
                         (0, card.total - card.start))
        card.add("A.ESX", b"a")
        self.assertEqual(fat12.open_card(card.image).read("A.ESX"), b"a")

    def test_files_are_replaced_and_deleted_in_place_and_the_tables_still_agree(self):
        card = fat12.Card.new(0x73)
        size = card.spc * fat12.SECTOR
        card.write("A.ESX", b"a" * (3 * size))
        card.write("B.ESX", b"b" * 10)
        card.write("A.ESX", b"c" * (2 * size), overwrite=True)
        self.assertEqual(card.files(), [("A.ESX", 2 * size), ("B.ESX", 10)], "replaced in its own entry")
        self.assertEqual(card.read("A.ESX"), b"c" * (2 * size))
        self.assertEqual(card.check(), [])
        with self.assertRaises(fat12.Exists):
            card.write("A.ESX", b"d")
        card.delete("a.esx")
        self.assertEqual(card.files(), [("B.ESX", 10)])
        self.assertEqual(card.check(), [], "its clusters are free again")
        card.write("C.ESX", b"e" * size)
        self.assertEqual(card.files(), [("C.ESX", size), ("B.ESX", 10)], "a deleted entry is used again")
        with self.assertRaises(fat12.NotFound):
            card.delete("A.ESX")
        with self.assertRaises(fat12.BadName):
            card.write("A B.ESX", b"")
        with self.assertRaises(fat12.BadName):
            card.write("ÄRGER.ESX", b"")

    def test_a_full_card_and_a_full_root_folder_are_refused_and_change_nothing(self):
        card = fat12.Card.new(0x73)
        before = bytes(card.image.raw)
        with self.assertRaises(fat12.CardFull) as e:
            card.write("BIG.BIN", bytes((card.clusters + 1) * card.spc * fat12.SECTOR))
        self.assertIn("Die Karte ist voll", str(e.exception))
        self.assertEqual(bytes(card.image.raw), before)
        for i in range(fat12.ROOT_ENTRIES):
            card.write(f"F{i}", b"")
        with self.assertRaises(fat12.CardFull) as e:
            card.write("ONE.MOR", b"")
        self.assertIn("Hauptordner", str(e.exception))

    def test_check_finds_copies_that_differ_chains_that_cross_and_clusters_nobody_holds(self):
        card = fat12.Card.new(0x73)
        card.write("A.ESX", b"a" * 20_000)               # two clusters
        card.write("B.ESX", b"b" * 10)
        fat = card._fat()
        card._set(fat, 40, fat12.END)                     # a cluster marked as used that no file holds
        card.image.write(card.fat_at, bytes(fat))         # only the first copy
        problems = card.check()
        self.assertIn("FAT-Kopien weichen ab", problems)
        self.assertIn("1 Cluster belegt, aber nirgends eingetragen", problems)
        card._set(fat, 40, 0)
        card._set(fat, 4, 3)                              # B.ESX (cluster 4) runs on into A.ESX's second cluster
        card._write_fat(fat)
        self.assertEqual(card.check(), ["B.ESX: 2 Cluster für 10 Byte", "Cluster 3 gehört B.ESX und A.ESX"])

    def test_open_card_refuses_an_erased_card_and_another_layout(self):
        with self.assertRaises(fat12.FatError) as e:
            fat12.open_card(ssfdc.Image(0x75).format())
        self.assertIn("Partitionstabelle", str(e.exception))
        card = fat12.Card.new(0x75)
        pbr = bytearray(card.image.read(card.start))
        pbr[13] = 16                                      # 16 sectors a cluster: not the layout fat12.py writes
        card.image.write(card.start, bytes(pbr))
        with self.assertRaises(fat12.FatError) as e:
            fat12.open_card(card.image)
        self.assertIn("Startsektor", str(e.exception))
        with self.assertRaises(fat12.FatError):
            fat12.open_card(ssfdc.Image(0xE6).format())  # 8 MiB: no layout

    def test_open_card_takes_the_boot_sector_korgs_format_writes(self):
        """The OS's Format leaves out the extended fields of the boot sector: byte 38 is 0, no label
        (docs/messungen/2026-11-29-esx-start.md)."""
        for device in (0x75, 0x76):
            card = fat12.Card.new(device)
            card.write("A.ESX", b"a" * 20_000)
            pbr = bytearray(card.image.read(card.start))
            pbr[36:62] = bytes(26)
            card.image.write(card.start, bytes(pbr))
            found = fat12.open_card(card.image)
            self.assertEqual(found.files(), [("A.ESX", 20_000)])
            self.assertEqual(found.check(), [])

    def test_the_command_line_makes_lists_checks_and_cats(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, image = Path(tmp) / "pat.esx", str(Path(tmp) / "card.nand")
            source.write_bytes(b"pattern")

            def run(*argv):
                out = io.BytesIO()
                text = io.TextIOWrapper(out, encoding="utf-8", newline="\n", write_through=True)
                with contextlib.redirect_stdout(text):
                    code = fat12.main(list(argv))
                    text.flush()
                return code, out.getvalue()

            self.assertEqual(run("new", image, "--size", "16", str(source)), (0, b"-          7 /PAT.ESX\n"))
            self.assertEqual(run("ls", image), (0, b"-          7 /PAT.ESX\n"))
            self.assertEqual(run("check", image), (0, b"ok\n"))
            self.assertEqual(run("cat", image, "pat.esx"), (0, b"pattern"))
            Path(image).write_bytes(bytes(ssfdc.Image(0x73).raw))
            code, out = run("check", image)
            self.assertEqual(code, 1)
            self.assertIn("Partitionstabelle".encode(), out)


if __name__ == "__main__":
    unittest.main()
