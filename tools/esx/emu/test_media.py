# SPDX-License-Identifier: GPL-2.0-only
"""The board's media (machine.py): the card slot, where a card goes in and comes out between two runs and the
firmware sees that at PF0 and on CE# PE3, the internal NAND kept as a file (nand_store, load_nand, put_firmware), and
both on the command line (--nand-dir, --sm-dir). On a board with a made-up bootloader assembled here; no firmware
needed."""

import contextlib
import io
import os
import struct
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import cardstore
import firmware
import machine
import ssfdc

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "patch"))
import sh  # noqa: E402  (the assembler)

RESULT = 0x0C001000                 # where the made-up bootloader leaves what it read: PF, then the card's ID


def korg(kind, payload):
    """A file as Korg's look: header with the ESX-1's model, then the content; the 32-bit words add up to 0."""
    data = bytearray(b"KORG" + firmware.MODEL_ESX1.to_bytes(4, "big") + kind + b"01020000" + bytes(12) + payload)
    data[28:32] = (-sum(struct.unpack(f">{len(data) // 4}I", data)) & 0xFFFFFFFF).to_bytes(4, "big")
    return bytes(data)


# Over and over: PF into RESULT, then READ ID on the card's chip (CE# PE3 low, the internal NAND's PE1 high, WP# PE6
# high), its two bytes behind it; a slot without a card answers 0xFF.
POLL = sh.assemble(f"""
        mov.l   =0xA4000108,r1
        mov.l   =0x1544,r0              ! PECR: PE1, PE3, PE4, PE5, PE6 outputs
        mov.w   r0,@r1
        mov.l   =0xA4000128,r1          ! PEDR
        mov.l   =0xB4000000,r2          ! the NAND data port
        mov.l   =0xA400012A,r3          ! PFDR
        mov.l   =0x{RESULT:08X},r4
loop:   mov.b   @r3,r0
        mov.b   r0,@r4
        mov     #0x52,r0                ! CLE
        mov.b   r0,@r1
        mov.l   =0x90,r0                ! READ ID
        mov.b   r0,@r2
        mov     #0x62,r0                ! ALE
        mov.b   r0,@r1
        mov     #0,r0
        mov.b   r0,@r2
        mov     #0x42,r0                ! data
        mov.b   r0,@r1
        mov.b   @r2,r0
        mov.b   r0,@(1,r4)
        mov.b   @r2,r0
        mov.b   r0,@(2,r4)
        mov     #0x4A,r0                ! both chips let go
        mov.b   r0,@r1
        bra     loop
        nop
        .pool
""", 0xA0000000).bytes


def board(card=None):
    fw = firmware.Firmware.from_bytes(korg(b"BFS ", POLL + bytes(-len(POLL) % 4)), korg(b"BSS ", bytes(0x100)))
    profile = firmware.Profile("test", values={"os_base": machine.SDRAM, "rotary_table": machine.SDRAM})
    return machine.Machine(fw, internal=ssfdc.Image(0xE6), card=card, profile=profile)


def seen(m):
    """What the made-up bootloader read last: PF0, the maker and the device of the card's chip."""
    m.run(0.0005)
    pf, maker, device = m.core.read(RESULT, 3)
    return pf & 1, maker, device


class Slot(unittest.TestCase):
    def test_a_card_goes_in_and_out_between_two_runs_and_the_firmware_sees_it_at_once(self):
        m = board()
        self.assertEqual(seen(m), (1, 0xFF, 0xFF), "no card: PF0 high, nothing answers on CE# PE3")
        m.insert_card(ssfdc.Image(0x75))
        self.assertEqual(seen(m), (0, 0xEC, 0x75), "PF0 low, the card's chip gives its ID")
        self.assertFalse(m.card.write_protect, "WP# PE6 is high")
        m.eject_card()
        self.assertEqual(seen(m), (1, 0xFF, 0xFF))
        self.assertIsNone(m.card)
        m.insert_card(ssfdc.Image(0x73))
        self.assertEqual(seen(m), (0, 0xEC, 0x73), "another card")

    def test_a_card_given_to_the_machine_is_in_the_slot_from_power_on(self):
        m = board(card=ssfdc.Image(0x76))
        self.assertEqual(seen(m), (0, 0xEC, 0x76))
        self.assertEqual(m.internal.log, [], "the internal NAND stays deselected")


class NandFile(unittest.TestCase):
    def setUp(self):
        os_ = bytes(range(256)) * 2 * 64                  # 64 sectors of a made-up OS, 32 of a DSP program
        dsp = bytes(reversed(range(256))) * 2 * 32
        self.fw = types.SimpleNamespace(OS_SECTOR=0, DSP_SECTOR=0x1000, bds=True,
                                        os_sectors=lambda: os_, dsp_sectors=lambda: dsp)
        self.image = ssfdc.Image(0xE6).format()
        self.image.write(0, os_)
        self.image.write(0x1000, dsp)

    def test_a_kept_nand_with_the_loaded_firmware_is_left_as_it_is(self):
        before = bytes(self.image.raw)
        self.assertEqual(machine.Machine.put_firmware(self.image, self.fw), [])
        self.assertEqual(bytes(self.image.raw), before, "no sector written, no block moved")

    def test_another_os_in_the_kept_nand_is_replaced_by_the_loaded_one_in_its_own_blocks(self):
        self.image.write(3, b"\x00" * 512)                # as an ND VerUp with another file would leave it
        table = self.image.table()
        self.assertEqual(machine.Machine.put_firmware(self.image, self.fw), ["os"])
        self.assertEqual(self.image.read(0, 64), self.fw.os_sectors())
        self.assertEqual(self.image.read(0x1000, 32), self.fw.dsp_sectors())
        self.assertEqual(self.image.table(), table, "written where the blocks are")

    def test_the_nand_file_has_the_size_of_the_raw_image_and_its_own_folder(self):
        self.assertEqual(machine.NAND_BYTES, 69_206_016, "64 MiB of 528-byte pages")
        with tempfile.TemporaryDirectory() as tmp:
            store = machine.nand_store(Path(tmp) / "nand")
            self.assertEqual((store.path.name, store.size), ("esx.nand", machine.NAND_BYTES))
            self.assertIsNone(machine.load_nand(store), "none yet: the machine makes a new NAND")
            store.path.write_bytes(b"short")
            with self.assertRaises(machine.flashstore.FlashError) as e:   # tools/emu/flashstore.py
                machine.load_nand(store)
            self.assertIn("Die NAND-Datei", str(e.exception))
            self.assertIn("hat 5 Byte, ein NAND hat 69206016", str(e.exception))
            self.assertIn("entsteht ein neues NAND aus OS und DSP-Programm", str(e.exception))
            self.assertEqual(store.path.read_bytes(), b"short", "left alone")
            with patch.dict(os.environ, {"GELUMPE_NAND_DIR": str(Path(tmp) / "own")}):
                self.assertEqual(machine.nand_store().dir, Path(tmp) / "own")
            with patch.dict(os.environ, {"GELUMPE_NAND_DIR": ""}):
                self.assertEqual(machine.nand_store(sm_root=Path(tmp) / "sm").dir, Path(tmp) / "nand",
                                 "next to the SmartMedia folder, as the Electribe 2's flash next to its card folder")
                with patch.dict(os.environ, {"GELUMPE_SM_DIR": str(Path(tmp) / "x" / "sm")}):
                    self.assertEqual(machine.nand_store().dir, Path(tmp) / "x" / "nand")


class CommandLine(unittest.TestCase):
    """machine.py's command line on the made-up board, its files in a temporary folder: what it refuses, the NAND
    file and the card folder."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        (self.dir / "fw").mkdir()
        (self.dir / "fw" / "TEST.BFS").write_bytes(korg(b"BFS ", POLL + bytes(-len(POLL) % 4)))
        (self.dir / "fw" / "TEST.BSS").write_bytes(korg(b"BSS ", (bytes(range(256)) * 8192)[:0x200000 - 32]))
        profile = firmware.Profile("test", values={"os_base": machine.SDRAM, "rotary_table": machine.SDRAM,
                                                   "global_defaults": machine.SDRAM})
        identify = patch("firmware.identify", return_value=profile)
        identify.start()
        self.addCleanup(identify.stop)

    def cli(self, *argv):
        """Exit code and stderr of a run of 1 ms."""
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = machine.main(["--fw-dir", str(self.dir / "fw"), "--seconds", "0.001", *argv])
        return code, err.getvalue()

    def test_two_nands_two_cards_and_an_empty_folder_are_refused_before_anything_is_read(self):
        for argv in (["--nand", "x.nand", "--nand-dir"], ["--card", "x.nand", "--sm-dir"], ["--sm-dir", ""],
                     ["--nand-dir", ""]):
            with self.subTest(argv=argv), patch("firmware.Firmware.find") as find:
                with self.assertRaises(SystemExit) as e, contextlib.redirect_stderr(io.StringIO()):
                    machine.main(["--fw-dir", "nowhere", *argv])
                self.assertEqual(e.exception.code, 2)
                find.assert_not_called()

    def test_a_nand_file_with_another_os_gets_the_loaded_one_once_and_keeps_it(self):
        fw = firmware.Firmware.find(self.dir / "fw")
        store = machine.nand_store(self.dir / "nand")
        image = ssfdc.Image(machine.INTERNAL_DEVICE).format()
        image.write(fw.OS_SECTOR, fw.os_sectors())
        image.write(3, bytes(512))                        # as an ND VerUp with another file would leave it
        store.save(image.raw)
        code, err = self.cli("--nand-dir", str(store.dir))
        self.assertEqual(code, 0)
        self.assertIn("the OS sectors differed from the loaded files", err)
        self.assertEqual(machine.Machine.put_firmware(machine.load_nand(store), fw), [], "saved, though the run wrote nothing")
        before = store.path.stat().st_mtime_ns
        self.assertEqual(self.cli("--nand-dir", str(store.dir)), (0, ""), "the next start writes nothing")
        self.assertEqual(store.path.stat().st_mtime_ns, before, "and leaves the file as it was")

    def test_a_nand_file_of_another_size_ends_the_run_and_is_left_alone(self):
        (self.dir / "nand").mkdir()
        (self.dir / "nand" / "esx.nand").write_bytes(b"short")
        code, err = self.cli("--nand-dir", str(self.dir / "nand"))
        self.assertEqual(code, 1)
        self.assertIn("Die NAND-Datei", err)
        self.assertEqual((self.dir / "nand" / "esx.nand").read_bytes(), b"short")

    def test_the_card_folder_is_in_the_slot_for_the_run_and_given_back_after_it(self):
        card = self.dir / "sm" / "card"
        (card / "sub").mkdir(parents=True)
        (card / "a.esx").write_bytes(b"A" * 100)
        code, err = self.cli("--sm-dir", str(self.dir / "sm"))
        self.assertEqual(code, 0)
        self.assertEqual(err.splitlines(),
                         [f"Nicht auf der Karte: {card / 'sub'} (Ordner: die Karte der ESX-1 hat nur den Hauptordner)"])
        self.assertEqual((card / "a.esx").read_bytes(), b"A" * 100)
        self.assertTrue(os.access(card / "a.esx", os.W_OK), "no longer write-protected")
        self.assertTrue(os.access(card, os.W_OK))

    def test_a_card_that_does_not_go_back_into_the_folder_ends_the_run_with_1(self):
        insert = cardstore.CardStore.insert

        def erased(store):                                # the card reads as erased when it comes out
            report = insert(store)
            store.image.raw[:] = ssfdc.Image(store.image.device).raw
            store.image.touch()
            return report

        (self.dir / "sm" / "card").mkdir(parents=True)
        (self.dir / "sm" / "card" / "a.esx").write_bytes(b"A")
        with patch.object(cardstore.CardStore, "insert", erased):
            code, err = self.cli("--sm-dir", str(self.dir / "sm"))
        self.assertEqual(code, 1)
        self.assertIn("Kartenordner: Die Karte ließ sich nicht in den Ordner übernehmen", err)
        self.assertEqual((self.dir / "sm" / "card" / "a.esx").read_bytes(), b"A", "nothing deleted")


if __name__ == "__main__":
    unittest.main()
