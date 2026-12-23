# SPDX-License-Identifier: GPL-2.0-only
"""The SmartMedia card folder (cardstore.py): inserting it, protecting it and mirroring the firmware's writes back,
in temporary folders. No firmware needed."""

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import cardstore
import fat12
import nand
import ssfdc
from cardstore import CardError, CardStore

MIB = 1024 * 1024
POSIX = os.name != "nt"             # Windows has no read-only folders: there only the files are protected


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "sm"
        self.stores = []

    def tearDown(self):
        for s in self.stores:
            s.close()
        for where, dirs, files in os.walk(self.tmp.name):
            for n in dirs:
                os.chmod(os.path.join(where, n), 0o755)
            for n in files:
                os.chmod(os.path.join(where, n), 0o644)
        self.tmp.cleanup()

    def store(self, **kw):
        s = CardStore(self.root, **kw)
        self.stores.append(s)
        return s

    @property
    def card(self):
        return self.root / "card"

    def firmware_writes(self, s, name, data=None, delete=False):
        """What the firmware does to the card: through FAT12 on the medium the card's chip holds."""
        card = fat12.open_card(s.image)
        card.delete(name) if delete else card.write(name, data, overwrite=True)
        s.image.touch()

    def make_folder(self):
        c = self.card
        c.mkdir(parents=True, exist_ok=True)
        (c / "PAT.ESX").write_bytes(b"P" * 40_000)
        (c / "song one.esx").write_bytes(b"S" * 300)
        (c / "readme.txt").write_bytes(b"R" * 5)
        (c / ".DS_Store").write_bytes(b"junk")
        (c / "Thumbs.db").write_bytes(b"junk")
        (c / "sub").mkdir()
        (c / "sub" / "deep.esx").write_bytes(b"D")

    def writable(self, path):
        return os.access(path, os.W_OK)

    def test_a_new_card_folder_is_empty_and_its_root_holds_the_lock(self):
        self.store()
        self.assertEqual(list(self.card.iterdir()), [])
        self.assertTrue((self.root / ".lock").exists())

    def test_the_folder_comes_from_gelumpe_sm_dir(self):
        with patch.dict(os.environ, {"GELUMPE_SM_DIR": str(self.root)}):
            self.assertEqual(cardstore.default_dir(), self.root)
        with patch.dict(os.environ, {"GELUMPE_SM_DIR": ""}):
            self.assertEqual(cardstore.default_dir(), Path.home() / ".gelumpe" / "sm")

    def test_inserting_copies_the_root_folder_in_and_protects_it(self):
        self.make_folder()
        s = self.store()
        report = s.insert()
        self.assertEqual((report["files"], report["bytes"], report["renamed"]), (3, 40_305, 2))
        self.assertEqual([(Path(x["path"]).name, x["why"]) for x in report["skipped"]],
                         [("sub", "Ordner: die Karte der ESX-1 hat nur den Hauptordner")])
        card = fat12.open_card(s.image)
        self.assertEqual(sorted(card.files()), [("PAT.ESX", 40_000), ("README.TXT", 5), ("SONG_ONE.ESX", 300)])
        self.assertEqual(card.read("SONG_ONE.ESX"), b"S" * 300)
        self.assertEqual(card.check(), [])
        self.assertEqual(s.image.device, 0x76, "a card of 64 MiB")
        self.assertFalse(self.writable(self.card / "PAT.ESX"))
        if POSIX:
            self.assertFalse(self.writable(self.card))
        self.assertTrue(self.writable(self.card / "sub" / "deep.esx"), "a subfolder is not on the card and stays open")
        self.assertIsNone(s.insert(), "a card already in")
        s.eject()
        self.assertTrue(self.writable(self.card))
        self.assertTrue(self.writable(self.card / "PAT.ESX"))
        self.assertEqual(sorted(p.name for p in self.card.iterdir()),
                         [".DS_Store", "PAT.ESX", "Thumbs.db", "readme.txt", "song one.esx", "sub"], "nothing was lost")

    def test_the_os_update_goes_into_the_root_as_system_bss_only_with_the_card_out(self):
        s = self.store(flusher=False)
        s.put_system(b"update")
        self.assertEqual([p.name for p in self.card.iterdir()], ["SYSTEM.BSS"])
        self.assertEqual((self.card / "SYSTEM.BSS").read_bytes(), b"update")
        s.insert()
        self.assertEqual(fat12.open_card(s.image).read("SYSTEM.BSS"), b"update")
        with self.assertRaises(CardError):
            s.put_system(b"other")
        s.eject()
        self.assertEqual((self.card / "SYSTEM.BSS").read_bytes(), b"update")

    def test_an_update_file_that_is_already_there_is_kept_in_a_subfolder_not_overwritten(self):
        s = self.store(flusher=False)
        s.put_system(b"mine")
        s.put_system(b"mine")
        self.assertEqual([p.name for p in self.card.iterdir()], ["SYSTEM.BSS"], "the same file again leaves nothing behind")
        s.put_system(b"second")
        self.assertEqual((self.card / "SYSTEM.BSS").read_bytes(), b"second")
        kept = self.card / "vorher"
        self.assertEqual((kept / "SYSTEM-vorher.BSS").read_bytes(), b"mine")
        s.put_system(b"third")
        self.assertEqual((kept / "SYSTEM-vorher.BSS").read_bytes(), b"mine", "an earlier copy is never replaced")
        self.assertEqual((kept / "SYSTEM-vorher-2.BSS").read_bytes(), b"second")
        s.put_system(b"mine")
        self.assertEqual(sorted(p.name for p in kept.iterdir()), ["SYSTEM-vorher-2.BSS", "SYSTEM-vorher-3.BSS", "SYSTEM-vorher.BSS"])
        self.assertEqual((kept / "SYSTEM-vorher-3.BSS").read_bytes(), b"third")
        report = s.insert()
        self.assertEqual(fat12.open_card(s.image).files(), [("SYSTEM.BSS", 4)], "the subfolder never reaches the card")
        self.assertEqual([Path(x["path"]).name for x in report["skipped"]], ["vorher"])

    def test_another_bss_in_the_root_is_refused_and_named_and_never_moved(self):
        self.make_folder()
        (self.card / "ESX0102N.BSS").write_bytes(b"korg")
        (self.card / "my update.bss").write_bytes(b"mine")
        (self.card / ".hidden.BSS").write_bytes(b"not on the card")
        (self.card / "OLD.BSS").mkdir()
        (self.card / "OLD.BSS" / "x.esx").write_bytes(b"x")
        s = self.store(flusher=False)
        before = sorted(str(p.relative_to(self.card)) for p in self.card.rglob("*"))
        with self.assertRaises(CardError) as refused:
            s.put_system(b"update")
        self.assertIn("ESX0102N.BSS, my update.bss", str(refused.exception))
        self.assertNotIn("hidden", str(refused.exception), "a hidden file does not go on the card")
        self.assertNotIn("OLD", str(refused.exception), "nor does a folder")
        self.assertEqual(sorted(str(p.relative_to(self.card)) for p in self.card.rglob("*")), before, "nothing moved, nothing new")
        self.assertEqual((self.card / "ESX0102N.BSS").read_bytes(), b"korg")
        for name in ("ESX0102N.BSS", "my update.bss"):
            (self.card / name).unlink()
        s.put_system(b"update")
        self.assertEqual((self.card / "SYSTEM.BSS").read_bytes(), b"update")

    def test_a_file_that_becomes_a_bss_on_the_card_counts_as_one(self):
        """The card takes the 8.3 name (_fat_name), which cuts the extension to three characters."""
        s = self.store(flusher=False)
        for name in ("ESX0102N.BSS_old", "update.bssx", "OLD.BSS~", "SYSTEM.BSS1"):
            with self.subTest(name=name):
                (self.card / name).write_bytes(b"mine")
                with self.assertRaises(CardError) as refused:
                    s.put_system(b"update")
                self.assertTrue(str(refused.exception).endswith(f"Weitere Dateien: {name}"), refused.exception)
                self.assertEqual(sorted(p.name for p in self.card.iterdir()), [name], "nothing moved, nothing new")
                (self.card / name).unlink()
        (self.card / "notes.bs").write_bytes(b"not a .BSS")
        s.put_system(b"update")
        s.insert()
        self.assertEqual(sorted(name for name, _ in fat12.open_card(s.image).files()), ["NOTES.BS", "SYSTEM.BSS"])

    def test_an_update_that_cannot_be_written_leaves_no_temporary_file(self):
        s = self.store(flusher=False)
        s.put_system(b"first")
        with patch("cardstore.os.replace", side_effect=OSError(28, "No space left on device")):
            with self.assertRaises(CardError) as refused:
                s.put_system(b"second")
        self.assertEqual(str(refused.exception), "SYSTEM.BSS: No space left on device")
        self.assertEqual(sorted(p.name for p in self.card.iterdir()), ["SYSTEM.BSS", "vorher"], "no .gelumpe-tmp left")
        self.assertEqual((self.card / "SYSTEM.BSS").read_bytes(), b"first")

    def test_an_update_that_cannot_be_written_says_why(self):
        s = self.store(flusher=False)
        (self.card / "vorher").write_bytes(b"a file where the subfolder goes")
        s.put_system(b"first")
        with self.assertRaises(CardError) as refused:
            s.put_system(b"second")
        self.assertTrue(str(refused.exception).startswith("SYSTEM.BSS: "), refused.exception)
        self.assertEqual((self.card / "SYSTEM.BSS").read_bytes(), b"first", "the one there stays when it cannot be kept")
        self.assertEqual((self.card / "vorher").read_bytes(), b"a file where the subfolder goes")

    def test_what_the_firmware_writes_is_mirrored_and_the_rest_is_left_alone(self):
        self.make_folder()
        s = self.store(flusher=False)
        s.insert()
        self.firmware_writes(s, "USER.ESX", b"all of it")
        self.firmware_writes(s, "PAT.ESX", b"changed")
        self.firmware_writes(s, "README.TXT", delete=True)
        self.assertTrue(s.flush())
        self.assertIsNone(s.sync_error)
        self.assertEqual((self.card / "USER.ESX").read_bytes(), b"all of it")
        self.assertEqual((self.card / "PAT.ESX").read_bytes(), b"changed")
        self.assertFalse((self.card / "readme.txt").exists())
        self.assertEqual((self.card / "song one.esx").read_bytes(), b"S" * 300, "unchanged, not rewritten")
        self.assertTrue((self.card / ".DS_Store").exists(), "a file the card never held is not deleted")
        self.assertEqual((self.card / "sub" / "deep.esx").read_bytes(), b"D")
        self.assertFalse(self.writable(self.card / "USER.ESX"), "protected again after the mirror")
        self.assertFalse(s.flush(), "nothing changed, nothing mirrored")

    def test_a_file_rewritten_with_the_same_size_in_the_same_place_is_mirrored(self):
        """The OS has no clock, so a rewrite may leave size, cluster and date as they were: the content decides."""
        self.make_folder()
        s = self.store(flusher=False)
        s.insert()
        self.firmware_writes(s, "PAT.ESX", b"Q" * 40_000)
        s.flush()
        self.assertEqual((self.card / "PAT.ESX").read_bytes(), b"Q" * 40_000)

    def test_a_name_the_card_changed_is_written_back_under_the_name_it_had(self):
        self.make_folder()
        s = self.store(flusher=False)
        s.insert()
        self.firmware_writes(s, "SONG_ONE.ESX", b"changed song")
        s.flush()
        self.assertEqual((self.card / "song one.esx").read_bytes(), b"changed song")
        self.assertFalse((self.card / "SONG_ONE.ESX").exists())

    def test_host_names_become_8_3_names_on_the_card(self):
        self.assertEqual(cardstore._fat_name("esx0102n.bss"), "ESX0102N.BSS")
        self.assertEqual(cardstore._fat_name("a long name.text"), "A_LONG_N.TEX")
        self.assertEqual(cardstore._fat_name("a.b.c"), "A_B.C")
        self.assertEqual(cardstore._fat_name("Müll"), "M_LL")
        self.assertEqual(cardstore._fat_name("noext."), "NOEXT")

    def test_two_host_files_with_one_8_3_name_go_on_once(self):
        self.card.mkdir(parents=True)
        (self.card / "a long name one.esx").write_bytes(b"1")
        (self.card / "a long name two.esx").write_bytes(b"2")
        s = self.store(flusher=False)
        report = s.insert()
        self.assertEqual(report["files"], 1)
        self.assertEqual([x["why"] for x in report["skipped"]], ["8.3-Name nach dem Anpassen doppelt"])
        self.assertEqual(fat12.open_card(s.image).read("A_LONG_N.ESX"), b"1")

    def test_a_file_left_off_the_card_as_a_second_8_3_name_is_never_overwritten(self):
        self.card.mkdir(parents=True)
        (self.card / "song one.esx").write_bytes(b"first")
        (self.card / "SONG_ONE.ESX").write_bytes(b"second, never on the card")
        s = self.store(flusher=False)
        self.assertEqual([Path(x["path"]).name for x in s.insert()["skipped"]], ["SONG_ONE.ESX"])
        self.firmware_writes(s, "SONG_ONE.ESX", delete=True)
        s.flush()
        self.assertFalse((self.card / "song one.esx").exists(), "the file the card held is gone")
        self.firmware_writes(s, "SONG_ONE.ESX", b"new from the OS")
        s.flush()
        self.assertIn("SONG_ONE.ESX: Im Ordner liegt schon eine Datei", s.sync_error)
        self.assertEqual((self.card / "SONG_ONE.ESX").read_bytes(), b"second, never on the card")
        s.eject()
        self.assertEqual((self.card / "SONG_ONE.ESX").read_bytes(), b"second, never on the card")

    def test_a_file_put_into_the_folder_while_the_card_is_in_is_never_overwritten(self):
        s = self.store(flusher=False)
        s.insert()
        os.chmod(self.card, 0o755)                     # Windows has no read-only folders: there this needs nothing
        (self.card / "USER.ESX").write_bytes(b"mine")
        self.firmware_writes(s, "USER.ESX", b"saved by the OS")
        self.firmware_writes(s, "OTHER.ESX", b"other")
        s.flush()
        self.assertIn("USER.ESX: Im Ordner liegt schon eine Datei", s.sync_error)
        self.assertEqual((self.card / "USER.ESX").read_bytes(), b"mine")
        self.assertEqual((self.card / "OTHER.ESX").read_bytes(), b"other", "the other files are mirrored")

    def test_taking_the_card_out_mirrors_what_was_not_mirrored_yet(self):
        s = self.store(flusher=False)
        s.insert()
        self.firmware_writes(s, "A.BIN", b"x" * 10_000)
        s.eject()
        self.assertEqual((self.card / "A.BIN").read_bytes(), b"x" * 10_000)
        self.assertFalse(s.inserted)

    def test_closing_the_store_takes_the_card_out(self):
        s = self.store(flusher=False)
        s.insert()
        self.firmware_writes(s, "A.BIN", b"closed")
        s.close()
        self.stores.remove(s)
        self.assertEqual((self.card / "A.BIN").read_bytes(), b"closed")
        self.assertTrue(self.writable(self.card / "A.BIN"))

    def test_the_cards_chip_marks_the_card_written(self):
        """A program or an erase of the card's NAND chip is what tells the store the firmware wrote (nand.py)."""
        s = self.store(flusher=False)
        s.insert()
        self.assertFalse(s.image.dirty)
        chip = nand.Nand(s.image)
        chip.command(0x60)
        chip.address(0x00)                              # block 512 of the card's zone 0, far behind the files
        chip.address(0x40)
        chip.command(0xD0)
        self.assertTrue(s.image.dirty)
        self.assertEqual(s.image.generation, 1)
        self.assertFalse(s.image.due(), "not before the card has been quiet for IDLE_S")

    def test_the_flusher_mirrors_once_the_card_is_quiet(self):
        old, cardstore.IDLE_S = cardstore.IDLE_S, 0.2
        try:
            s = self.store()
            s.insert()
            self.firmware_writes(s, "A.BIN", b"z" * 3000)
            deadline = time.monotonic() + 5
            while not (self.card / "A.BIN").exists() and time.monotonic() < deadline:
                time.sleep(0.1)
            self.assertEqual((self.card / "A.BIN").read_bytes(), b"z" * 3000)
        finally:
            cardstore.IDLE_S = old

    def test_a_card_the_firmware_formatted_is_emptied_into_the_folder(self):
        """The OS's Format writes the layout fat12.py reads, its boot sector without the extended fields (byte 38 is
        0, no label; docs/messungen/2026-11-29-esx-start.md): an empty card."""
        self.make_folder()
        s = self.store(flusher=False)
        s.insert()
        card = fat12.Card.new(image=s.image)
        pbr = bytearray(s.image.read(card.start))
        pbr[36:62] = bytes(26)                          # as Korg's Format leaves it
        s.image.write(card.start, bytes(pbr))
        card.write("NEW.ESX", b"after format")
        s.image.touch()
        s.flush()
        self.assertIsNone(s.sync_error)
        self.assertEqual(sorted(p.name for p in self.card.iterdir()), [".DS_Store", "NEW.ESX", "Thumbs.db", "sub"],
                         "what the card held is gone, the rest stays")

    def test_a_card_that_reads_as_nonsense_is_reported_and_the_folder_is_left_as_it_was(self):
        """An erased card (or one in a format fat12.py does not lay out) is not an empty one: nothing is deleted."""
        self.make_folder()
        s = self.store(flusher=False)
        s.insert()
        s.image.raw[:] = ssfdc.Image(s.image.device).raw
        s.image.touch()
        s.flush()
        self.assertIn("Partitionstabelle", s.sync_error)
        self.assertTrue(s.inserted)
        self.assertEqual((self.card / "PAT.ESX").read_bytes(), b"P" * 40_000)

    def test_a_folder_too_big_for_the_card_is_refused(self):
        s = self.store()
        with open(s.dir / "big.bin", "wb") as f:
            f.truncate(65 * MIB)
        with self.assertRaises(CardError) as e:
            s.insert()
        self.assertIn("größer als die Karte (64 MiB)", str(e.exception))
        self.assertFalse(s.inserted)
        self.assertTrue(self.writable(self.card / "big.bin"))

    def test_more_files_than_the_root_folder_holds_are_refused(self):
        s = self.store()
        for i in range(fat12.ROOT_ENTRIES + 1):
            (s.dir / f"F{i}.ESX").write_bytes(b"")
        with self.assertRaises(CardError) as e:
            s.insert()
        self.assertIn(f"auf die Karte passen {fat12.ROOT_ENTRIES}", str(e.exception))

    def test_a_folder_left_protected_by_a_dead_run_is_given_back(self):
        self.make_folder()
        s = self.store(flusher=False)
        s.insert()
        s._lockfile.close()                            # as if the process were gone, without an eject
        self.stores.remove(s)
        s2 = self.store(flusher=False)
        self.assertFalse(s2.inserted)
        self.assertTrue(self.writable(self.card / "PAT.ESX"))
        self.assertTrue(self.writable(self.card))

    def test_two_emulators_cannot_share_a_card_folder(self):
        try:
            import fcntl  # noqa: F401
        except ImportError:
            self.skipTest("no flock on this platform")
        self.store()
        with self.assertRaises(CardError) as e:
            CardStore(self.root)
        self.assertIn("anderen Emulator", str(e.exception))


if __name__ == "__main__":
    unittest.main()
