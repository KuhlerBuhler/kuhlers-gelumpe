# SPDX-License-Identifier: GPL-2.0-only
"""The flash file: blank start, write-back of the firmware's changes, and what a restart finds."""

import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from flashstore import FLASH_SIZE, FlashError, FlashStore, default_dir  # noqa: E402
from machine import FLASH_BUSY_NS, Flash, hardware_flash  # noqa: E402
from server import Emulator, VSB_SIZE  # noqa: E402
from test_server import FakeMachine  # noqa: E402


class FlashMachine(FakeMachine):
    """A stand-in that keeps the flash it was given and changes it the way the firmware does."""

    def __init__(self, payload, flash):
        super().__init__(payload, flash)
        self.flash = Flash(flash)

    def run_until(self, seconds):
        super().run_until(seconds)
        if self.steps == 3:
            self.flash.mem[0x300000:0x300008] = b"PERSIST6"
            self.flash.dirty = True


class FlashTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = FlashStore(Path(self.tmp.name) / "flash")
        self.machines = []

    def tearDown(self):
        self.tmp.cleanup()

    def emulator(self):
        def factory(payload, flash):
            m = FlashMachine(payload, flash)
            self.machines.append(m)
            return m

        emu = Emulator(factory, flash_store=self.store)
        emu.load_firmware(bytes(VSB_SIZE))
        return emu

    def run_a_while(self, emu, n=0):
        emu.start()
        deadline = time.monotonic() + 5
        while self.machines[n].steps < 5 and time.monotonic() < deadline:
            time.sleep(0.02)

    def test_without_a_file_the_device_starts_erased_and_nothing_is_written_until_the_firmware_changes_it(self):
        emu = self.emulator()
        self.run_a_while(emu)
        self.assertEqual(self.machines[0].flash.mem[0x220000:0x22000C], b"KORGele2sUSR", "the blank flash carries the user-data mark")
        emu.stop()
        self.assertEqual(self.store.path.read_bytes()[0x300000:0x300008], b"PERSIST6", "stopping writes the changes back")
        self.assertEqual(self.store.path.stat().st_size, FLASH_SIZE)

    def test_a_restart_boots_from_what_the_firmware_wrote(self):
        emu = self.emulator()
        self.run_a_while(emu)
        emu.stop()
        again = self.emulator()
        again.start()
        self.assertEqual(self.machines[1].flash.mem[0x300000:0x300008], b"PERSIST6")
        again.stop()

    def test_changes_are_written_while_the_device_runs(self):
        emu = self.emulator()
        emu.start()
        deadline = time.monotonic() + 8
        while not self.store.path.exists() and time.monotonic() < deadline:
            time.sleep(0.1)
        self.assertTrue(self.store.path.exists())
        emu.stop()

    def test_a_flash_file_of_the_wrong_size_is_refused_and_left_alone(self):
        self.store.path.write_bytes(b"short")
        emu = self.emulator()
        with self.assertRaises(ValueError) as e:
            emu.start()
        self.assertIn("Flash-Datei", str(e.exception))
        self.assertEqual(self.store.path.read_bytes(), b"short")
        with self.assertRaises(FlashError):
            self.store.load()

    def test_the_synth_keeps_its_user_data_in_a_file_of_its_own(self):
        emu = self.emulator()
        emu.build = "synth"          # what identify says of the blue Electribe's image
        self.run_a_while(emu)
        emu.stop()
        self.assertFalse(self.store.path.exists(), "the Sampler's flash file is left alone")
        own = self.store.path.with_name("flash-synth.bin")
        self.assertEqual(own.read_bytes()[0x300000:0x300008], b"PERSIST6")

    def test_hacktribe_for_the_blue_runs_on_the_blue_flash(self):
        def factory(payload, flash):
            m = FlashMachine(payload, flash)
            self.machines.append(m)
            return m

        blue_head = bytearray(VSB_SIZE)
        blue_head[0x10:0x13] = b"E2\0"
        emu = Emulator(factory, flash_store=self.store)
        emu.load_firmware(bytes(blue_head))
        self.run_a_while(emu)
        emu.stop()
        self.assertEqual(bytes(self.machines[0].flash.mem[0x220000:0x22000C]), b"KORGelec2USR", "a blank start has the blue's mark")
        self.assertFalse(self.store.path.exists(), "the red's flash file is left alone")
        self.assertEqual(self.store.path.with_name("flash-synth.bin").read_bytes()[0x300000:0x300008], b"PERSIST6")

    def test_the_check_takes_the_flash_of_the_hardware_of_the_original(self):
        calls = []
        emu = self.emulator()
        emu.checker = lambda base, patched, flash, allow, allow_code, boot_flash=None, progress=None: calls.append((flash, boot_flash)) or {"ok": True, "checks": []}
        blue_head = bytearray(VSB_SIZE)
        blue_head[0x10:0x13] = b"E2\0"
        emu.check(bytes(blue_head) * 2, [])
        emu.check(bytes(VSB_SIZE) * 2, [])
        self.assertEqual(bytes(calls[0][1][0x220000:0x22000C]), b"KORGelec2USR")
        self.assertIsNone(calls[1][1], "a red original keeps the machine's own blank flash")
        self.store.other("flash-synth.bin").save(b"\x01" * FLASH_SIZE)
        emu.check(bytes(blue_head) * 2, [])
        self.assertEqual(calls[2][1][:4], b"\x01" * 4, "the blue's own flash file when there is one")
        emu.check(bytes(VSB_SIZE) * 2, [], hardware="blue")
        self.assertEqual(calls[3][1][:4], b"\x01" * 4, "Sampler head on the blue: the page names the hardware")

    def test_the_cases_of_the_check_run_on_a_blank_flash_not_the_users(self):
        calls = []
        emu = self.emulator()
        emu.checker = lambda base, patched, flash, allow, allow_code, boot_flash=None, progress=None: calls.append((flash, boot_flash)) or {"ok": True, "checks": []}
        self.store.save(b"\x02" * FLASH_SIZE)
        self.store.other("flash-synth.bin").save(b"\x01" * FLASH_SIZE)
        emu.check(bytes(VSB_SIZE) * 2, [])
        emu.check(bytes(VSB_SIZE) * 2, [], hardware="blue")
        self.assertEqual([boot[:1] for _, boot in calls], [b"\x02", b"\x01"], "the start scenarios boot from the user's flash")
        self.assertIsNone(calls[0][0], "red: the machine's own blank flash")
        self.assertEqual(bytes(calls[1][0]), bytes(hardware_flash("blue")), "Sampler code on the blue: the blue's blank flash")

    def test_the_flash_folder_sits_next_to_the_card_folder(self):
        self.assertEqual(default_dir(Path("/a/b/sd")), Path("/a/b/flash"))

    def test_a_file_of_another_size_has_a_store_of_its_own_size(self):
        """The ESX-1's internal NAND: one raw image of 528-byte pages, kept the same way as the flash."""
        size = 528 * 32 * 4
        store = FlashStore(Path(self.tmp.name) / "nand", "esx.nand", size=size)
        self.assertIsNone(store.load())
        store.save(b"\xff" * size)
        self.assertEqual(store.load(), b"\xff" * size)
        self.assertEqual(store.other("other.nand").size, size, "a second file in the folder has the same size")
        store.path.write_bytes(b"\xff" * FLASH_SIZE)
        with self.assertRaises(FlashError) as e:
            store.load()
        self.assertIn(f"hat {FLASH_SIZE} Byte, ein Flash hat {size}.", str(e.exception), "the message names the size")
        self.assertEqual(self.store.size, FLASH_SIZE, "without a size: the Electribe's flash")


class FlashBusyTest(unittest.TestCase):
    """The chip stays busy after an erase or a page program like a real SPI NOR, so the firmware's wait loop runs."""

    def command(self, flash, now, *data):
        flash.select(True, now)
        out = [flash.byte(b, now) for b in data]
        flash.select(False, now)
        return out

    def status(self, flash, now):
        return self.command(flash, now, 0x05, 0)[1]

    def test_a_sector_erase_reports_busy_until_its_time_is_over(self):
        f = Flash(None)
        self.command(f, 0, 0x06)
        self.command(f, 0, 0x20, 0x7F, 0xD0, 0x00)
        self.assertEqual(self.status(f, 1_000_000) & 0x01, 0x01)
        self.assertEqual(self.status(f, FLASH_BUSY_NS[0x1000]), 0x00)
        self.assertEqual(f.mem[0x7FD000:0x7FE000], b"\xff" * 0x1000)

    def test_while_busy_the_chip_takes_only_the_status_read(self):
        f = Flash(None)
        f.mem[0x7FE000] = 0x12
        self.command(f, 0, 0x06)
        self.command(f, 0, 0x20, 0x7F, 0xD0, 0x00)
        self.assertEqual(self.command(f, 10, 0x03, 0x7F, 0xE0, 0x00, 0)[4], 0xFF)
        self.command(f, 20, 0x06)
        self.assertEqual(self.status(f, 30) & 0x02, 0x00)
        self.command(f, 40, 0x20, 0x7F, 0xE0, 0x00)
        self.assertEqual(f.mem[0x7FE000], 0x12)

    def test_a_page_program_is_busy_after_the_chip_is_let_go_and_drops_the_write_enable(self):
        f = Flash(None)
        f.mem[0x7FD000:0x7FD002] = b"\xff\xff"
        self.command(f, 0, 0x06)
        self.command(f, 0, 0x02, 0x7F, 0xD0, 0x00, 0x12, 0x34)
        self.assertEqual(f.mem[0x7FD000:0x7FD002], b"\x12\x34")
        self.assertEqual(self.status(f, 1_000), 0x01)
        self.assertEqual(self.status(f, FLASH_BUSY_NS["program"]), 0x00)

    def test_status_and_id_reads_leave_the_chip_idle(self):
        f = Flash(None)
        self.command(f, 0, 0x9F, 0, 0, 0)
        self.assertEqual(self.status(f, 0), 0x00)


if __name__ == "__main__":
    unittest.main()
