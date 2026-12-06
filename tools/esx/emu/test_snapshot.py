# SPDX-License-Identifier: GPL-2.0-only
"""A machine made from a snapshot goes on exactly as the one that was snapshotted (machine.py, bootcache.py), as on the
Electribe 2 (tools/emu/test_snapshot.py). On a board with a made-up bootloader assembled here that programs pages of
the internal NAND and of the card, runs a timer and sends on MIDI, without firmware; with the own firmware (ESX_FW_DIR)
a new NAND, the NAND after All Init and a card in the slot. Without ESX_FW_DIR those cases are skipped, with
ESX_EMU_REQUIRED=1 that is a failure. The cache cases keep their files in a temporary folder."""

import collections
import hashlib
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import bootcache
import cardstore
import fat12
import firmware
import machine
import ssfdc

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "patch"))
import sh  # noqa: E402  (the assembler)

FOLDER = os.environ.get("ESX_FW_DIR")
REQUIRED = os.environ.get("ESX_EMU_REQUIRED") == "1"
COUNTER = 0x0C001000               # the made-up bootloader counts its rounds here
TIMER = 2000                       # TMU0 runs from this down at Pphi/4 and underflows every 2001 steps

# The made-up bootloader: TMU0 running with its underflow flag (the interrupt stays masked), block 1 of the internal NAND
# erased, then over and over the counter up by one, its low byte out on MIDI and page r5 programmed with it, on the
# internal NAND (CE# PE1) and on the card (CE# PE3). Port E: CLE 0x10, ALE 0x20, WP# 0x40 high; 0x4A lets go of both.
PROGRAM = sh.assemble(f"""
        mov.l   =0xA4000108,r1
        mov.l   =0x1544,r0              ! PECR: PE1, PE3, PE4, PE5, PE6 outputs
        mov.w   r0,@r1
        mov.l   =0xFFFFFE94,r1          ! TCOR0, TCNT0, TCR0
        mov.l   ={TIMER},r0
        mov.l   r0,@r1
        mov.l   r0,@(4,r1)
        mov     #0x20,r0                ! UNIE, Pphi/4
        mov.w   r0,@(8,r1)
        mov.l   =0xFFFFFE92,r1          ! TSTR: TMU0 runs
        mov     #1,r0
        mov.b   r0,@r1
        mov.l   =0xA4000128,r1          ! PEDR
        mov.l   =0xB4000000,r2          ! the NAND data port
        mov.l   =0xA4000156,r3          ! SCFTDR2: MIDI out
        mov.l   =0x{COUNTER:08X},r4
        mov     #0x58,r0                ! the internal NAND: erase block 1
        mov.b   r0,@r1
        mov     #0x60,r0
        mov.b   r0,@r2
        mov     #0x68,r0
        mov.b   r0,@r1
        mov     #32,r0
        mov.b   r0,@r2
        mov     #0,r0
        mov.b   r0,@r2
        mov     #0x58,r0
        mov.b   r0,@r1
        mov.l   =0xD0,r0
        mov.b   r0,@r2
        mov     #0,r5                   ! the page to program next
loop:   mov.l   @r4,r0
        add     #1,r0
        mov.l   r0,@r4
        mov.b   r0,@r3
        bsr     program
        mov     #0x58,r6                ! the internal NAND's CLE level
        bsr     program
        mov     #0x52,r6                ! the card's
        add     #1,r5
        bra     loop
        nop
program: mov.b  r6,@r1                  ! CLE: program
        mov.l   =0x80,r0
        mov.b   r0,@r2
        mov     r6,r0
        add     #0x10,r0                ! ALE: column 0, page r5
        mov.b   r0,@r1
        mov     #0,r0
        mov.b   r0,@r2
        mov     r5,r0
        mov.b   r0,@r2
        shlr8   r0
        mov.b   r0,@r2
        mov     r6,r0
        add     #-16,r0                 ! data: 16 bytes of the counter
        mov.b   r0,@r1
        mov     #16,r7
data:   mov.l   @r4,r0
        mov.b   r0,@r2
        dt      r7
        bf      data
        mov.b   r6,@r1                  ! CLE: go
        mov     #0x10,r0
        mov.b   r0,@r2
        mov     #0x4A,r0
        rts
        mov.b   r0,@r1
        .pool
""", 0xA0000000).bytes
BOOT, MORE = 0.004, 0.008          # the made-up board: about 2100 pages of each NAND by BOOT, 6300 by BOOT + MORE


def korg(kind, payload):
    """A file as Korg's look: header with the ESX-1's model, then the content; the 32-bit words add up to 0."""
    data = bytearray(b"KORG" + firmware.MODEL_ESX1.to_bytes(4, "big") + kind + b"01020000" + bytes(12) + payload)
    data[28:32] = (-sum(struct.unpack(f">{len(data) // 4}I", data)) & 0xFFFFFFFF).to_bytes(4, "big")
    return bytes(data)


FW = firmware.Firmware.from_bytes(korg(b"BFS ", PROGRAM + bytes(-len(PROGRAM) % 4)), korg(b"BSS ", bytes(0x100)))
PROFILE = firmware.Profile("test", values={"os_base": machine.SDRAM, "rotary_table": machine.SDRAM})


class Board(machine.Machine):
    """The machine on the made-up firmware and its profile."""

    def __init__(self, fw, **kw):
        super().__init__(fw, profile=PROFILE, **kw)


def image(sector=0, device=0xE6):
    """A NAND with something in it, the same every time: what the program erases and programs over changes."""
    out = ssfdc.Image(device).format()
    out.write(sector, bytes(range(256)) * 2 * 64)
    return out


def board(card=True, keys=()):
    m = Board(FW, internal=image(), card=image(0x10) if card else None, keys=keys)
    m.knob((2, 3), 0x155)
    m.dial(2)                           # its pin states come one by one, before and after BOOT
    return m


def plain(value):
    """A value of the model's state as plain data, to compare: objects by their attributes, sets sorted."""
    if isinstance(value, dict):
        return {k: plain(v) for k, v in value.items()}
    if isinstance(value, (set, frozenset)):
        return sorted(map(repr, value))
    if isinstance(value, (list, tuple, collections.deque)):
        return [plain(v) for v in value]
    if isinstance(value, (bytes, bytearray)):
        return bytes(value)
    if hasattr(value, "__dict__"):
        return (type(value).__name__, plain(vars(value)))
    return value


def digest(m, report=True):
    """Everything an outside check can see: the CPU, the SDRAM, the flash, the NAND and the card, the model's state
    (display, MIDI out, DSP words, the chip's timers and interrupts, the inputs) and the report. The report first: it
    credits the LEDs their time up to now, which a second look then finds done. Without it for a look in the middle of
    a run: on a board that has not written port C or D yet it would start the LEDs' count early (Machine.leds)."""
    report = m.report() if report else None
    h = hashlib.sha256()
    h.update(bytes(m.core.regs))
    h.update(m.core.read(machine.SDRAM, machine.SDRAM_SIZE))
    h.update(bytes(m.flash))
    h.update(bytes(m.internal.image.raw))
    if m.card is not None:
        h.update(bytes(m.card.image.raw))
    h.update(repr((m.cycles(), m.lcd.lines(), plain(m.parts()), report)).encode())
    return h.hexdigest()


def fw_or_skip(test):
    if not FOLDER:
        if REQUIRED:
            test.fail("ESX_EMU_REQUIRED=1 but no ESX_FW_DIR")
        test.skipTest("no ESX_FW_DIR")
    return firmware.Firmware.find(FOLDER)


class TemporaryCache:
    """The cache in a temporary folder, switched on, its memory empty, for the cases about the cache."""

    def __enter__(self):
        self.folder = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"GELUMPE_CACHE_DIR": self.folder.name, "GELUMPE_CACHE": ""})
        self.env.start()
        bootcache._memory.clear()
        return Path(self.folder.name)

    def __exit__(self, *exc):
        bootcache._memory.clear()
        self.env.stop()
        self.folder.cleanup()


def kept(folder, kind):
    """The files the cache kept for `kind`; not the lock file _once leaves where there is fcntl (Linux, macOS)."""
    return [p for p in (folder / kind).iterdir() if p.suffix != ".lock"]


class Snapshot(unittest.TestCase):
    """On the made-up board."""

    def straight(self, **kw):
        m = board(**kw)
        m.run_until(BOOT + MORE)
        return m

    def test_a_restored_machine_goes_on_as_the_original_would_have(self):
        for keys in ((), ((9, 2),)):
            with self.subTest(keys=keys):
                m = board(keys=keys)
                m.run_until(BOOT)
                self.assertTrue(m.internal.log and m.card.log and m.chip.tx and m._dial and m.chip.pending,
                                "the snapshot comes in the middle of it all")
                restored = Board.from_snapshot(m.snapshot(), FW, image())     # the card comes in erased, then its pages
                restored.run_until(BOOT + MORE)
                self.assertEqual(digest(restored), digest(self.straight(keys=keys)))

    def test_stopping_to_take_a_snapshot_changes_nothing(self):
        m = board()
        m.run_until(BOOT)
        m.snapshot()
        m.run_until(BOOT + MORE)
        self.assertEqual(digest(m), digest(self.straight()))

    def test_the_nand_is_kept_as_the_pages_its_chip_wrote_and_the_hash_of_what_it_was_made_with(self):
        m = board()
        m.run_until(BOOT)
        blob = machine.pickle.loads(m.snapshot())
        self.assertEqual(blob["nand"]["sha"], hashlib.sha256(image().raw).digest())
        erased = set(range(32, 64))
        programmed = {page for command, page in m.internal.log if command == "program"}
        self.assertEqual(set(blob["nand"]["index"]), erased | programmed)
        self.assertEqual(len(machine.zlib.decompress(blob["nand"]["pages"])), len(erased | programmed) * ssfdc.RAW)
        self.assertLess(len(erased | programmed), m.internal.pages // 4, "not the whole NAND")
        self.assertIsNone(blob["flash_mem"], "the flash is the firmware's: only its hash")

    def test_a_card_in_the_slot_is_kept_and_goes_on_as_the_original(self):
        straight = self.straight()
        m = board()
        before = bytes(m.card.image.raw)
        m.run_until(BOOT)
        for base in (None, before):
            with self.subTest(card_base=base is not None):
                snap = m.snapshot(card_base=base)
                if base is None:
                    restored = Board.from_snapshot(snap, FW, image())        # an erased card comes into the slot
                else:
                    restored = board()
                    held = restored.card
                    held_image = held.image
                    restored.restore(snap)
                    self.assertIs(restored.card, held, "the card the caller put in stays the chip in the slot")
                    self.assertIs(restored.card.image, held_image, "and its image")
                restored.run_until(BOOT + MORE)
                self.assertEqual(digest(restored), digest(straight))

    def test_a_restore_keeps_the_objects_the_caller_holds(self):
        m = board()
        base = bytes(m.card.image.raw)
        m.run_until(BOOT)
        snap = m.snapshot(card_base=base)
        restored = board()
        held = (restored.internal, restored.internal.image, restored.card, restored.card.image, restored.chip,
                restored.chip.ports, restored.chip.tx, restored.chip.timers, restored.keys, restored.knobs, restored._dial,
                restored.screen_log, restored.internal.log)
        restored.restore(snap)
        now = (restored.internal, restored.internal.image, restored.card, restored.card.image, restored.chip,
               restored.chip.ports, restored.chip.tx, restored.chip.timers, restored.keys, restored.knobs, restored._dial,
               restored.screen_log, restored.internal.log)
        for a, b in zip(held, now):
            self.assertIs(a, b)
        self.assertEqual(restored.internal.log, m.internal.log)

    def test_another_firmware_nand_or_card_or_a_machine_that_ran_is_refused(self):
        m = board()
        base = bytes(m.card.image.raw)
        m.run_until(BOOT)
        snap = m.snapshot(card_base=base)
        other_os = firmware.Firmware.from_bytes(korg(b"BFS ", PROGRAM + bytes(-len(PROGRAM) % 4)),
                                                korg(b"BSS ", bytes(range(16)) * 16))
        changed = image(0x10)
        changed.raw[-1000] = 0
        for name, target in (("another OS file, the same NAND", Board(other_os, internal=image(), card=image(0x10))),
                             ("another NAND", Board(FW, internal=image(0x20), card=image(0x10))),
                             ("no card", Board(FW, internal=image())),
                             ("a card of another size", Board(FW, internal=image(), card=image(0x10, 0x73))),
                             ("a card with other content", Board(FW, internal=image(), card=changed)),
                             ("an erased card, for card_base", Board(FW, internal=image(), card=ssfdc.Image(0xE6))),
                             ("a card from a folder", Board(FW, internal=image(), card=cardstore.CardImage(0xE6))),
                             ("a machine that ran and wrote its NAND", m)):
            with self.subTest(name), self.assertRaises(ValueError):
                target.restore(snap)
        with self.assertRaises(ValueError, msg="without card_base the card has to come in erased"):
            board().restore(m.snapshot())
        no_card = board(card=False)
        no_card.run_until(BOOT)
        with self.assertRaises(ValueError):
            board().restore(no_card.snapshot())
        ran = board()
        ran.run_until(1e-7)                    # ten instructions: the program sets up its ports and timer
        self.assertEqual(ran.internal.log, [], "it ran, but wrote nothing yet")
        with self.assertRaises(ValueError):
            ran.restore(snap)

    def test_a_card_from_a_folder_of_the_host_cannot_be_snapshotted(self):
        m = Board(FW, internal=image(), card=cardstore.CardImage(0xE6))
        with self.assertRaises(ValueError):
            m.snapshot()

    def test_power_on_gives_the_machine_a_run_from_power_on_gives(self):
        straight = board()
        straight.run_until(BOOT)
        with TemporaryCache() as folder:
            first = board()
            bootcache.power_on(first, BOOT)
            self.assertTrue(kept(folder, "power-on"), "the run was kept in a file")
            bootcache._memory.clear()
            second = board()
            held = (second.internal.image, second.card.image)
            bootcache.power_on(second, BOOT)        # from the file
            self.assertEqual((second.internal.image, second.card.image), held, "the caller's images stay")
            third = board()
            bootcache.power_on(third, BOOT)         # from memory
            for m in (first, second, third):
                self.assertEqual(digest(m, report=False), digest(straight, report=False))
            for m in (second, straight):
                m.press((9, 2))
                m.run_until(BOOT + MORE)
            self.assertEqual(digest(second), digest(straight))
            watched = board()
            watched.core.handlers[5] = lambda *a: 0xFF
            self.assertIsNone(bootcache._power_on_key(watched, "0.004"), "a handler someone put on the bus has to see the run")
            wrapped = board()
            wrapped.dsp = lambda offset, value, write: 0
            self.assertIsNone(bootcache._power_on_key(wrapped, "0.004"), "so has a method someone put on the machine")


class FirmwareSnapshot(unittest.TestCase):
    """With the own firmware: a run restored at T and run on to T + 1 s ends as a run from power-on to T + 1 s."""

    def setUp(self):
        self.fw = fw_or_skip(self)

    def check(self, made, at, more, card_bases=(None,)):
        """`made()` gives the machine as it starts. The straight run to `at` + `more`, and snapshots at `at` (one per
        card base) of the original, which then runs on and ends as the straight one."""
        straight = made()
        straight.run_until(at + more)
        m = made()
        m.run_until(at)
        snaps = [m.snapshot(card_base=base) for base in card_bases]
        m.run_until(at + more)
        self.assertEqual(digest(m), digest(straight), "stopping to take the snapshot changes nothing")
        return straight, snaps

    def test_a_new_nand_through_the_recovery_and_the_dsp_load(self):
        """Restored at 1.5 s, in the Recovery, and run to 2.5 s: the OS writes the user area, loads the DSP program and
        its main loop begins at 2.24 s."""
        straight, (snap,) = self.check(lambda: machine.Machine(self.fw), 1.5, 1.0)
        restored = machine.Machine.from_snapshot(snap, self.fw)
        restored.run_until(2.5)
        self.assertEqual(digest(restored), digest(straight))
        self.assertEqual(restored.lcd.lines(), ("--------", "A.01  "))
        self.assertGreater(len(restored.internal.log), 1000)

    def test_after_all_init(self):
        """From the NAND All Init left, restored at 0.5 s and run to 1.5 s: the main loop begins at 0.74 s, and the panel
        and the DSP frames run on the main screen."""
        init = machine.Machine(self.fw)
        machine.run_keys(init, 5.2, [machine.parse_keys(s) for s in ("9,0+11,3@0", "@0.3", "9,2@0.5", "@0.8")])
        raw = bytes(init.internal.image.raw)
        straight, (snap,) = self.check(lambda: machine.Machine(self.fw, internal=ssfdc.Image.load(raw)), 0.5, 1.0)
        restored = machine.Machine.from_snapshot(snap, self.fw, ssfdc.Image.load(raw))
        restored.run_until(1.5)
        self.assertEqual(digest(restored), digest(straight))
        self.assertTrue(730 <= restored.boot_ms <= 750, restored.boot_ms)
        with self.assertRaises(ValueError):
            machine.Machine(self.fw).restore(snap)          # a new NAND is another NAND

    def test_a_card_in_the_slot(self):
        """A card from power-on, kept as the pages that differ from an erased card and from the card as it went in."""
        card = fat12.Card.new(0x75)
        card.add("A.ESX", b"A" * 1000)
        raw = bytes(card.image.raw)

        def made():
            return machine.Machine(self.fw, card=ssfdc.Image.load(raw))

        straight, snaps = self.check(made, 1.5, 1.0, (None, raw))
        for base, snap in zip((None, raw), snaps):
            with self.subTest(card_base=base is not None):
                if base is None:
                    restored = machine.Machine.from_snapshot(snap, self.fw)      # an erased card, then its pages
                else:
                    restored = made()
                    restored.restore(snap)
                restored.run_until(2.5)
                self.assertEqual(digest(restored), digest(straight))

    def test_the_boot_cache_gives_the_same_machine_from_memory_and_from_its_file(self):
        straight = machine.Machine(self.fw)
        straight.run_until(2.0)
        with TemporaryCache() as folder:
            first, _ = bootcache.booted(self.fw, seconds=1.0)
            self.assertTrue(kept(folder, "boot"), "the start was kept in a file")
            bootcache._memory.clear()
            second, _ = bootcache.booted(self.fw, seconds=1.0)      # from the file
            third, _ = bootcache.booted(self.fw, seconds=1.0)       # from memory
            self.assertEqual(digest(first, report=False), digest(second, report=False))
            self.assertEqual(digest(first, report=False), digest(third, report=False))
            second.run_until(2.0)
            self.assertEqual(digest(second), digest(straight))
            with mock.patch.dict(os.environ, {"GELUMPE_CACHE": "off"}):
                bootcache._memory.clear()
                fresh, _ = bootcache.booted(self.fw, seconds=1.0)
                self.assertEqual(bootcache._memory, {}, "off: nothing kept, nothing read")
                fresh.run_until(2.0)
                self.assertEqual(digest(fresh), digest(straight))

    def test_power_on_with_a_card_gives_the_machine_a_run_from_power_on_gives(self):
        card = fat12.Card.new(0x75)
        card.add("A.ESX", b"A" * 1000)
        raw = bytes(card.image.raw)

        def made():
            return machine.Machine(self.fw, card=ssfdc.Image.load(raw))

        straight = made()
        straight.run_until(1.0)
        with TemporaryCache() as folder:
            first = made()
            bootcache.power_on(first, 1.0)
            self.assertTrue(kept(folder, "power-on"), "the run was kept in a file")
            bootcache._memory.clear()
            second = made()
            bootcache.power_on(second, 1.0)          # from the file
            for m in (first, second):
                self.assertEqual(digest(m, report=False), digest(straight, report=False))
            for m in (second, straight):
                machine.run_keys(m, 0.5, [(m.time(), {(11, 4)}), (m.time() + 0.2, set())])
            self.assertEqual(digest(second), digest(straight))


if __name__ == "__main__":
    unittest.main()
