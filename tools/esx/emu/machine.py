# SPDX-License-Identifier: GPL-2.0-only
"""The ESX-1 board around the SH-3 core: Korg's own bootloader starts from reset and loads the OS.

    tools/emu/.venv/bin/python tools/esx/emu/machine.py --fw-dir /path/to/firmware --seconds 3
    tools/emu/.venv/bin/python tools/esx/emu/machine.py --fw-dir /path/to/firmware --nand ~/esx.nand --seconds 6 \\
        --keys 9,0+11,3@0 --keys @0.3 --keys 9,2@0.5 --keys @0.8
                                        (All Init: WRITE + SOLO at power on, then confirm; the image is kept)
    tools/emu/.venv/bin/python tools/esx/emu/fat12.py new card.nand /path/to/firmware/ESX0102N.BSS
    tools/emu/.venv/bin/python tools/esx/emu/machine.py --fw-dir /path/to/firmware --card card.nand --seconds 6 \\
        --keys 9,5+10,5@0 --keys @0.3   (ND VerUp: the OS from the card into the internal NAND)
    tools/emu/.venv/bin/python tools/esx/emu/machine.py --fw-dir /path/to/firmware --seconds 3 --midi C005@2.6
                                        (program change C0 05 on MIDI channel 1: pattern A.06)
    tools/emu/.venv/bin/python tools/esx/emu/machine.py --fw-dir /path/to/firmware --nand-dir --sm-dir --seconds 3
                                        (the NAND from ~/.gelumpe/nand/esx.nand, the card from ~/.gelumpe/sm/card)

The run prints one line of JSON (main); its start up to the first input comes from a kept start when there is one
(bootcache.py; GELUMPE_CACHE=off starts at power-on), with the same report. What the board connects, as the firmware
drives it (derived from the bootloader, docs/esx-emulator.md):

    flash        512 KiB at 0x00000000 (0xA0000000): the bootloader as its update writes it, 0x7BFE0 bytes of
                 content, the file header at 0x7BFE0 (0x0C008318), then flash sector 10 (16 KiB at 0x7C000),
                 the tube calibration block ("TUBECALIBDATA"); erased here, which the firmware reads as none
    SDRAM        32 MiB at 0x0C000000
    NAND         data port 0xB4000000; port E: CE# of the internal NAND on PE1, of the card on PE3,
                 CLE PE4, ALE PE5, WP# PE6; port F: R/B# PF3 (internal), PF2 (card), PF0 low = a card in the slot,
                 read each time the firmware goes to the card (0x0C00608C), so a card goes in and out while it runs
    display      HD44780, D7-D4 on SC3-SC0, RS SC5, R/W SC6, E PE2
    LEDs         13 rows of 8, multiplexed: row r selected by PD3-PD0 = r + 3, its LEDs on PC7-PC0 (0x0C0B3C3A)
    knobs        4 groups of 4 on AN0-AN3, the group selected by PD7 (bit 0) and PD5 (bit 1) (0x0C081442): 12 knobs,
                 the slider and the ribbon (KNOBS); (3,2) and (3,3) are unused on the ESX-1
    Effect       a 16-position rotary switch on key scan row 14, its code on columns 0, 1, 4 and 5
    dial         the rotary encoder on PH5 (bit 0) and PH6 (bit 1), at rest both high
    MIDI         SCIF channel 2; the transmitter sends at once, so TXI2 runs while TIE is set
    DMA          4 channels; each frame the OS reads 402 words from the DSP port and sends it 1000 (0x0C088478)
    keys         row select on PJ7-PJ4 (code = bitrev4(row) ^ 1), columns on PG0-PG4 and PG7, low = pressed
    straps       PH4 low (ESX-1, not EMX-1), PG6 high, key row 6 column 0 closed
    DSP          host port 0xA8000000 (data), 0xA8000002 (status); PD6 low = ready; its frame interrupt
                 on IRQ3 (PH3), which sets the flag the audio task waits for (OS 0x0C0B1408)

The clocks: FRQCR 0x0112 sets CPU : bus : peripheral = 4 : 2 : 1 (PLL1 x2, IFC /1, PFC /4; SH7709S hardware
manual, section 9.4.1 and Table 9.4), and only a peripheral clock of 24 MHz gives the firmware's round values:
SCBRR2 0x17 is 31250 baud for MIDI, TMU0 0x5DB at Pphi/16 a 1 ms kernel tick, TMU1 96 steps per quarter note.
So bus (CKIO) 48 MHz, CPU 96 MHz (derived; whether a 12 MHz crystal times four or a 48 MHz clock feeds it is
not known). Modellannahmen: one instruction per CPU clock, a NAND that is never busy,
and a DSP mailbox: it takes every word, reads 0 as data and 0x0040 as status (bit 6 "done", bit 2 clear
"no error": the loader 0x0C08819A waits for the one and stops for good on the other), and once PH3 is
switched to IRQ3 it raises IRQ3 every 64 samples at 44.1 kHz (the real period is not known). A new internal
NAND gets the OS's own defaults in its global block (GLOBAL_SECTOR); a device from the factory has Korg's
own data there (derived), which none of the three files holds. A knob nobody set stands at mid-scale, the
ribbon at released, the Effect switch at FX type 0.

The places of the firmware the board hooks or reads come from its profile (firmware.py): the main loop of the OS,
whose start ends the boot (`booted`), the DSP loader's halt (an assert), the tables of the global defaults and
of the Effect switch, and where the OS runs.
"""

import argparse
import collections
import ctypes
import hashlib
import json
import os
import pickle
import sys
import time
import types
import zlib
from pathlib import Path

# lifetime.py and flashstore.py from tools/emu
sys.path.append(str(Path(__file__).resolve().parents[2] / "emu"))

import cardstore  # noqa: E402
import firmware  # noqa: E402
import flashstore  # noqa: E402
import lcd as lcd_mod  # noqa: E402
import lifetime  # noqa: E402
import nand as nand_mod  # noqa: E402
import native  # noqa: E402
import sh3  # noqa: E402
import sh7709s  # noqa: E402
import ssfdc  # noqa: E402

BUS_HZ = 48_000_000                         # CKIO; FRQCR 0x0112: CPU twice that, peripheral clock half of it
CPU_HZ = 2 * BUS_HZ
PCLK_HZ = BUS_HZ // 2
DSP_FRAME = CPU_HZ * 64 // 44_100           # CPU cycles between two DSP frame interrupts (Modellannahme)
DSP_STATUS = 0x0040
DMA_UNIT = CPU_HZ // 2_000_000              # a DMA unit takes 0.5 us: the DSP's pace is not known (Modellannahme)
UNKNOWN_KEPT = 64                           # unserved bus addresses noted one by one, the rest only counted
SDRAM = 0x0C000000
SDRAM_SIZE = 32 << 20
FLASH_SIZE = 512 << 10
FLASH_CODE = 0x7C000                         # content and header; the bootloader reads its header at 0x7BFE0
INTERNAL_DEVICE = 0x76                       # the internal NAND: 64 MiB (Modellannahme, its size is not known)
# The internal NAND as a file that outlives a run (flashstore.py): esx.nand in the NAND folder, the raw image with 528
# bytes a page. It holds the OS and the DSP program: never in the repo.
NAND_FILE = "esx.nand"
NAND_BYTES = ssfdc.DEVICES[INTERNAL_DEVICE][0] // ssfdc.PAGE * ssfdc.RAW
NAND_ENV = "GELUMPE_NAND_DIR"

ROW_CODE = [((int(f"{r:04b}"[::-1], 2)) ^ 1) for r in range(16)]   # scan row -> code on PJ7-PJ4
CODE_ROW = {code: row for row, code in enumerate(ROW_CODE)}
COLUMN_MASK = {0: 0x01, 1: 0x02, 2: 0x04, 3: 0x08, 4: 0x10, 5: 0x80}
# Row 6, column 0 has no key, and the bootloader starts its factory modes 18 and 19 unless it reads closed
# (0xA00024D6): a fixed contact on a sold unit (derived). The OS scan ignores that point (0x0C0E0416).
STRAPS = {(6, 0)}
LED_ROWS = 13
LED_FIRST_CODE = 3                          # PD3-PD0 of LED row 0 (table 0x0C00A008: 3 to 15)
LED_DUTY = 0.25                             # lit: on for at least this part of its row's share of the time
LED_WINDOW_S = 0.1                          # the report's leds_on: what was lit in the last 0.1 s of the run
SCREEN_SAMPLE_S = 0.1                       # the report's screens: display changes seen every 0.1 s
KNOB_MID = 0x200                            # a knob nobody set: mid-scale of the 10-bit converter (Modellannahme)
# The ribbon at (1,2): the OS takes more than 52 of 63 as released (0x0C0813CC); at mid-scale it would be
# touched and the arpeggiator would play on (Modellannahme: released reads full scale).
KNOB_REST = {(1, 2): 0x3FF}
# (group, channel) -> control, from the factory test's name table (0xA0025A90) and the OS's ids (0x0C0D0730).
KNOBS = {(0, 0): "EG Time", (0, 1): "Depth", (0, 2): "Slider", (0, 3): "Cutoff", (1, 0): "Pitch/Glide",
         (1, 1): "Speed", (1, 2): "Ribbon", (1, 3): "EG Int", (2, 0): "Pan", (2, 1): "FX Edit 1",
         (2, 2): "Start Point", (2, 3): "Resonance", (3, 0): "Level", (3, 1): "FX Edit 2"}
# The global block: MIDI channels, controller numbers, clock, filters, from logical sector 0x17E0, which the OS
# loads unchecked at every start (0x0C0B91D4). The OS has defaults for its bytes 0x20-0xDF (the profile's
# global_defaults, 0x0C0DADAC in OS 1.02) but never copies them: the copy of 0xC0 bytes at 0x0C0B1354 has no caller,
# and its count is part of the profile's signature. The defaults are read from the user's own OS file at run time;
# nothing of them is in this repository (an image kept with --nand holds them like the OS).
GLOBAL_SECTOR = 0x17E0
GLOBAL_DEFAULTS_SIZE = 0xC0
# The patterns and after them, from 0x2800, the songs, up to the samples' header.
PATTERN_SECTOR, SAMPLE_SECTOR = 0x1800, 0x3000
# Where with_patterns runs the OS's routines, outside the device's memory: they return to the start of it, the buffer
# they ask the kernel for is behind that, the stack grows down from the end.
WORK, WORK_SIZE = 0x10000000, 0x10000
WORK_BUFFER = WORK + 0x1000
ALL_INIT_LIMIT = 50_000_000                   # instructions; it takes about 6 million
# The Effect switch: the OS reads a 4-bit code on columns 0, 1, 4 and 5 of scan row 14 and turns it into a
# position with the table at 0x0C0E046A (the profile's rotary_table, read by 0x0C0CA70C); 0x0C09EAB2 adds 8
# (mod 16): the FX type. With no column closed (code 1111) it reads FX type 0. The OS decodes row 15 the same
# way (to 0x0C1786B5) but nothing reads it.
ROTARY_COLUMNS = (0, 1, 4, 5)
EFFECT_ROW = 14
# The dial: PH5 and PH6 run through 1, 0, 2 back to 3 for a step up, 2, 0, 1 for a step down; the input task
# reads them at 0x0C0BCD34.
DIAL_UP, DIAL_DOWN = (1, 0, 2, 3), (2, 0, 1, 3)
DIAL_HOLD, DIAL_GAP = 0.004, 0.06            # seconds per state and between steps (Modellannahme)
# Places of the profile the machine hooks itself: the main loop's start ends the boot, the DSP loader's
# endless loop (status bit 2 set) is a halt of the firmware and ends the run with an assert.
MARKS = ("main_loop", "dsp_halt")
HALTS = ("dsp_halt",)
# Data bytes of a MIDI message by its status: channel messages by their upper nibble, system common by their byte.
MIDI_DATA = {0x8: 2, 0x9: 2, 0xA: 2, 0xB: 2, 0xC: 1, 0xD: 1, 0xE: 2}
MIDI_SYSTEM = {0xF1: 1, 0xF2: 2, 0xF3: 1, 0xF4: 0, 0xF5: 0, 0xF6: 0}
PORT_C, PORT_D, PORT_E, PORT_H, PORT_J, PORT_SC = (sh7709s.Ports.NAMES.index(p) for p in ("C", "D", "E", "H", "J", "SC"))
# The bus by area (_map_bus): base, size, the machine's handler. Anything else goes to _unserved.
BUS = ((0x04000000, sh3.AREA, "_chip_io"), (0x08000000, sh3.AREA, "_dsp_port"), (0x14000000, sh3.AREA, "_nand_port"),
       (0xE0000000, 0x10000000, "_chip_io"), (0xF0000000, 0x08000000, "_arrays"), (0xF8000000, 0x08000000, "_chip_io"))

# What a snapshot keeps (Machine.snapshot): the SDRAM, read in chunks, kept per non-zero page.
SNAP_CHUNK = 0x100000
PAGE = 0x1000
ZERO_PAGE = bytes(PAGE)
ZERO_CHUNK = bytes(SNAP_CHUNK)
ERASED_PAGE = b"\xff" * PAGE                  # an erased card: what a card's pages differ from without card_base
ERASED_CHUNK = b"\xff" * SNAP_CHUNK
# Made again by __init__ from the firmware (its profile, the places hooked, the Effect switch's table), the core and its
# memory, and the parts a snapshot keeps on their own: the chip, the internal NAND and the card, the NAND port's handlers.
SNAP_SKIP = frozenset(("fw", "profile", "_marks", "_rotary", "core", "flash", "sdram", "chip", "internal", "card",
                       "_nand_takes", "_nand_read"))
BOOT_STEPS = (0.8, 2.5)   # device times a run can start from a kept boot (bootcache.py): after the main loop began
                          # following All Init (0.74 s) and the Recovery (2.24 s), before the LEDs' last 0.1 s of a run of 1 and 3 s


def firmware_shas(fw):
    """The SHA-256 of each of the three files (None without a .BDS): the profile, the hooked places and the Effect
    switch's table, which a snapshot does not keep, come from them."""
    return tuple(part and part.sha256 for part in (fw.bfs, fw.bss, fw.bds))


def card_in_memory(card):
    """A card whose image is in memory (an ssfdc.Image), which a snapshot can hold; the card folder's
    (cardstore.CardImage) is the host's."""
    return type(card.image) is ssfdc.Image


def _card_pages(data, base):
    """The pages of a card image that differ from `base` (an erased card without one), as an index and the pages."""
    index, pages = [], bytearray()
    for chunk in range(0, len(data), SNAP_CHUNK):
        have = bytes(data[chunk:chunk + SNAP_CHUNK])
        if have == (bytes(base[chunk:chunk + SNAP_CHUNK]) if base is not None else ERASED_CHUNK[:len(have)]):
            continue                    # a whole chunk at once; only a changed one is looked at page by page
        for off in range(0, len(have), PAGE):
            page = have[off:off + PAGE]
            if page != (bytes(base[chunk + off:chunk + off + PAGE]) if base is not None else ERASED_PAGE[:len(page)]):
                index.append(chunk + off)
                pages += page
    return {"index": index, "pages": zlib.compress(bytes(pages), 1)}


def _base_sha(base, size):
    """SHA-256 of what a kept card's pages differ from: `base`, or an erased card of `size` bytes without one. restore
    lays the pages only over a card that holds that, so the card comes back as it was and not as a mix of two."""
    if base is not None:
        return hashlib.sha256(base).digest()
    h = hashlib.sha256()
    for at in range(0, size, SNAP_CHUNK):
        h.update(ERASED_CHUNK[:size - at])
    return h.digest()


def _kept(obj, skip=()):
    """The attributes of a part of the model a snapshot keeps: without `skip` and without the functions and methods
    on it (the board's callbacks, bound again by __init__, or what someone put there)."""
    return {k: v for k, v in obj.__dict__.items()
            if k not in skip and not isinstance(v, (types.FunctionType, types.MethodType))}


def _put(owner, name, value):
    """owner[name] = value, but a dict, list, set, deque or bytearray that is already there is filled in place."""
    held = owner.get(name)
    if type(held) is type(value) and isinstance(held, (dict, set)):
        held.clear()
        held.update(value)
    elif type(held) is type(value) and isinstance(held, (list, bytearray)):
        held[:] = value
    elif type(held) is type(value) and isinstance(held, collections.deque) and held.maxlen == value.maxlen:
        held.clear()
        held.extend(value)
    else:
        owner[name] = value


def _no_chip():
    return 0xFF                                 # the NAND data port with no CE# low


class Machine:
    def __init__(self, fw, internal=None, card=None, keys=(), cpu_hz=CPU_HZ, cpu_per_pclk=CPU_HZ // PCLK_HZ, straps=STRAPS,
                 global_defaults=True, profile=None):
        """`profile` is the firmware's Profile (firmware.py); without it the files are looked at, and firmware the
        emulator does not know raises firmware.ProfileError."""
        self.fw = fw
        self.profile = p = profile or firmware.identify(fw)
        self.cpu_hz = cpu_hz
        self.idle = 0                                 # CPU cycles skipped while the CPU slept
        self.core = sh3.Core(self._unserved)
        self._map_bus()
        self.flash = self.core.map(0x00000000, FLASH_SIZE, writable=False, data=self.flash_image(fw))
        self.sdram = self.core.map(SDRAM, SDRAM_SIZE)
        self._reslice = False
        self.chip = sh7709s.Chip(self.core, cpu_per_pclk, drive=self.drive, changed=self.changed, retime=self.retime,
                                 dma=self.dma_transfer, dma_unit=DMA_UNIT)
        # PHCR after reset: all inputs. The OS clears bits 7-6 to make PH3 its IRQ3 pin (0x0C0B1458), so they
        # were not 00 before (Modellannahme for the other pins).
        self.chip.ports.control(PORT_H, 0xAAAA)
        self.lcd = lcd_mod.Lcd()
        self.internal = nand_mod.Nand(internal or self.internal_image(fw, global_defaults=global_defaults, profile=p))
        self.card = None                              # the card's chip while one is in the slot (insert_card)
        self._select(self.chip.ports.level(PORT_E))
        if card is not None:
            self.insert_card(card)
        self.keys = set(keys)                         # (scan row, column 0-5) held
        self.straps = set(straps)                     # matrix points closed on the board
        self.knobs = {}                               # (group, channel) -> 10-bit value; KNOB_REST or KNOB_MID if not set
        self.effect_type = 0                          # FX type 0-15 the Effect switch stands at (0: no column closed)
        self.dial_pins = 3                            # PH6, PH5 of the dial; 3 at rest
        self._dial = collections.deque()              # (CPU cycle, pin state) the dial still has to go through
        self._dial_free = 0                           # CPU cycle from which a new step may start: the last one has rested
        start = p.rotary_table - p.os_base
        self._rotary = list(fw.bss.payload[start:start + 16])
        self.dsp_words = 0
        self.dsp_log = []
        self.dsp_frames = 0
        self.next_frame = None                        # CPU cycle of the next IRQ3, once PH3 is IRQ3
        self.unknown = {}                             # external accesses nobody serves: (phys, size, R/W) -> PC
        self.unknown_more = 0                         # accesses beyond the first UNKNOWN_KEPT addresses
        self.screen_log = []                          # (device time s, line 1, line 2) on every change of the text
        self.screens = 0                              # text changes, looked at every 100 ms of device time (_look)
        self._look_step = round(SCREEN_SAMPLE_S * cpu_hz)
        self._next_look = self._look_step             # CPU cycle of the next look
        self._looked = None                           # the text at the last look
        self._shown = None
        self._seen = 0
        self._led_row, self._led_byte, self._led_at = None, 0, 0
        self._led_on = [[0] * 8 for _ in range(LED_ROWS)]  # CPU cycles each LED was driven since leds_since
        self.leds_since = 0
        self.asserts = []             # faults and halts of the firmware: {kind, code, pc, addr}; the run ends there
        self.booted = False           # the start is done: the OS's main loop began (an exit, so exact to the cycle)
        self.boot_ms = None           # device time of that, in ms
        self.midi_dropped = 0         # MIDI sent before the start was done
        self._midi = bytearray()      # an unfinished message at the end of what midi_out took
        self._running = None          # MIDI running status of the transmitter
        self._stopped = sh3.STOP_LIMIT
        self.exits = set()            # the caller's exit addresses (add_exit)
        self._marks = {p.sites[name]: name for name in MARKS if name in p.sites}
        self._load_cycles = 0         # lengthen_loading: how long the init task waits at its last load
        self._load_end = None         # and until when, once it got there
        self.core.reset()
        self.core.regs.stop_on = sh3.STOP_ON_ADDRESS | sh3.STOP_ON_ILLEGAL
        self._arm()

    @staticmethod
    def flash_image(fw):
        """The flash as the bootloader's own update leaves it: it copies the file header behind the first
        0x7BFE0 bytes of content and sums 0x7C000 bytes (0x0C008318). The last 16 KiB are flash sector 10, the
        tube calibration block ("TUBECALIBDATA"); erased here, which bootloader and OS read as none."""
        image = fw.bfs.payload[:FLASH_CODE - 32] + fw.bfs.header
        return image + b"\xff" * (FLASH_SIZE - len(image))

    @staticmethod
    def global_sector(fw, profile=None):
        """The global block's first sector as the emulator fills it: the 32-byte header unknown (0xFF, so the
        bootloader's "USERVer." says Error), then the OS's own defaults for bytes 0x20-0xDF, then zeros."""
        p = profile or firmware.identify(fw)
        start = p.global_defaults - p.os_base
        defaults = fw.bss.payload[start:start + GLOBAL_DEFAULTS_SIZE]
        return b"\xff" * 32 + defaults + bytes(ssfdc.PAGE - 32 - len(defaults))

    @staticmethod
    def seed_globals(image, fw, profile=None):
        """Writes the global sector into an image whose global block is empty; returns whether it did."""
        if image.read(GLOBAL_SECTOR) != b"\xff" * ssfdc.PAGE:
            return False
        image.write(GLOBAL_SECTOR, Machine.global_sector(fw, profile))
        return True

    @staticmethod
    def internal_image(fw, device=INTERNAL_DEVICE, global_defaults=True, profile=None):
        """An internal NAND with the OS from logical sector 0, the DSP program from 0x1000 and, with
        global_defaults, the global sector at 0x17E0. The size (64 MiB) is a Modellannahme. A factory device
        has Korg's user data from 0x17E0 on (derived; "USRVerUp" writes 0x1420 sectors there from a *.BUS file)."""
        image = ssfdc.Image(device).format()
        image.write(fw.OS_SECTOR, fw.os_sectors())
        if fw.bds is not None:
            image.write(fw.DSP_SECTOR, fw.dsp_sectors())
        if global_defaults:
            image.write(GLOBAL_SECTOR, Machine.global_sector(fw, profile))
        return image

    @staticmethod
    def put_firmware(image, fw):
        """Makes the OS and the DSP program in a kept NAND (the NAND file) those of the loaded files: each part is
        written only where its sectors differ, so an ordinary start moves no block and leaves the image as it was. An ND
        VerUp done in the emulator with another file is undone by that at the next start. Returns the parts it wrote
        ("os", "dsp")."""
        parts = [("os", fw.OS_SECTOR, fw.os_sectors())]
        if fw.bds is not None:
            parts.append(("dsp", fw.DSP_SECTOR, fw.dsp_sectors()))
        wrote = []
        for name, sector, data in parts:
            if image.read(sector, len(data) // ssfdc.PAGE) != data:
                image.write(sector, data)
                wrote.append(name)
        return wrote

    # ---- pins ---------------------------------------------------------------------------------
    def drive(self, port):
        """What the board drives on input pins of `port`; 1 where nothing pulls low."""
        if port == "G":
            code = (self.chip.ports.dr[PORT_J] >> 4) & 0x0F
            row = CODE_ROW[code]
            pressed = 0
            for r, column in self.keys | self.straps | self._effect_points():
                if r == row:
                    pressed |= COLUMN_MASK[column]
            return ~pressed & 0xFF                     # PG6 high, PG5 high
        if port == "H":
            return (0xEF & ~0x60) | (self.dial_pins & 3) << 5   # PH4 low: an ESX-1; PH5, PH6: the dial
        if port == "D":
            return 0xBF                               # PD6 low: the DSP host port is ready
        if port == "SC":
            return 0xF0 | (self.lcd.bus & 0x0F)
        if port == "F":
            return 0xFE if self.card else 0xFF        # PF0 low: a card in the slot (0x0C00608C); R/B# high
        return 0xFF

    def _effect_points(self):
        """The matrix points the Effect switch closes for its FX type: columns whose code bit is 0."""
        code = self._rotary.index((self.effect_type - 8) % 16)
        return {(EFFECT_ROW, column) for bit, column in enumerate(ROTARY_COLUMNS) if not code >> bit & 1}

    def retime(self):
        """Ends the running slice after this instruction: a write moved the next event (a timer, IRQ3)."""
        self._reslice = True
        self.core.regs.stop = sh3.STOP_HOST

    def changed(self, port):
        if port == "H":
            self.retime()                             # PH3 may have become IRQ3
        if port in ("C", "D"):
            self._led_account()
        if port == "D":
            self._knob_group()
        if port in ("E", "SC"):
            ports = self.chip.ports
            pe = ports.level(PORT_E)
            sc = ports.level(PORT_SC)
            self.lcd.pins(pe & 0x04, sc & 0x20, sc & 0x40, sc & 0x0F)
            if port == "E":
                self._select(pe)
                self.internal.write_protect = not (pe & 0x40)
                if self.card:
                    self.card.write_protect = not (pe & 0x40)
            if self.lcd.changes != self._seen:
                self._seen = self.lcd.changes
                lines = self.lcd.lines()
                if lines != self._shown:
                    self._shown = lines
                    self.screen_log.append((self.time(), *lines))

    def _knob_group(self):
        """Puts the knobs of the group that PD7 and PD5 select on AN0-AN3."""
        pd = self.chip.ports.level(PORT_D)
        group = (pd >> 7 & 1) | (pd >> 5 & 1) << 1
        for channel in range(4):
            knob = (group, channel)
            self.chip.analog[channel] = self.knobs.get(knob, KNOB_REST.get(knob, KNOB_MID)) & 0x3FF

    def _led_account(self):
        """Credits the time since the last change of port C or D to the LEDs that were driven, then takes the
        new row and pattern."""
        now = self.cycles()
        if self._led_row is not None:
            dt = now - self._led_at
            for bit in range(8):
                if self._led_byte >> bit & 1:
                    self._led_on[self._led_row][bit] += dt
        ports = self.chip.ports
        row = (ports.level(PORT_D) & 0x0F) - LED_FIRST_CODE
        self._led_row = row if 0 <= row < LED_ROWS else None
        self._led_byte = ports.level(PORT_C)
        self._led_at = now

    def leds(self, reset=True):
        """The lit LEDs as {(row, bit)}: driven for at least LED_DUTY of a row's share of the time since the
        last call (or the start). With reset, the next call measures from now."""
        self._led_account()
        window = self.cycles() - self.leds_since
        lit = {(r, b) for r in range(LED_ROWS) for b in range(8)
               if window and self._led_on[r][b] >= LED_DUTY * window / LED_ROWS}
        if reset:
            self._led_on = [[0] * 8 for _ in range(LED_ROWS)]
            self.leds_since = self.cycles()
        return lit

    def _select(self, pe):
        """Keeps what the NAND data port reaches for _nand_port, from the level `pe` of port E: the chips whose
        CE# is low, and CLE and ALE. Called with every write to port E: nothing else changes its level, as the
        board drives its input pins high."""
        chips = []
        if not pe & 0x02:
            chips.append(self.internal)
        if not pe & 0x08 and self.card:
            chips.append(self.card)
        cle, ale = pe & 0x10, pe & 0x20
        self._nand_takes = [chip.command if cle else chip.address if ale else chip.write for chip in chips]
        self._nand_read = chips[0].read if chips else _no_chip

    # ---- inputs, between two runs -------------------------------------------------------------
    def press(self, key, down=True):
        """Holds the key at (scan row, column 0-5) from now on, or lets go of it."""
        row, column = key
        if not (0 <= row < 16 and column in COLUMN_MASK):
            raise ValueError(f"no key at row {row}, column {column}")
        if down:
            self.keys.add((row, column))
        else:
            self.keys.discard((row, column))

    def knob(self, knob, value):
        """Turns the knob (group 0-3, channel 0-3) to a 10-bit value from now on."""
        group, channel = knob
        if not (0 <= group < 4 and 0 <= channel < 4 and 0 <= value < 1024):
            raise ValueError(f"no knob {group},{channel} or no 10-bit value {value}")
        self.knobs[(group, channel)] = value
        self._knob_group()

    def effect(self, fx_type):
        """Turns the Effect switch to FX type 0-15 from now on; the OS acts on a change only."""
        if not 0 <= fx_type < 16:
            raise ValueError(f"no FX type {fx_type}")
        self.effect_type = fx_type

    def dial(self, steps):
        """Turns the dial `steps` steps (negative: down). Its pin states go in at their device times, after the
        steps still under way and the rest after the last of them (its hold and the gap); the run plans its slices so
        that each comes at its cycle."""
        hold, gap = round(DIAL_HOLD * self.cpu_hz), round(DIAL_GAP * self.cpu_hz)
        states = dial_states(max(self.cycles(), self._dial_free), steps, hold, gap)
        self._dial.extend(states)
        if states:
            self._dial_free = states[-1][0] + hold + gap

    def insert_card(self, image):
        """Puts a SmartMedia card into the slot from now on: an ssfdc.Image, or the card folder's medium
        (cardstore.CardImage). PF0 reads low and the card's chip answers on CE# PE3. Also while the OS runs: the
        bootloader's driver, which the OS calls, reads PF0 each time it goes to the card (0x0C00608C, debounced in
        0x0C007604), and nothing polls it on the main screen; so the OS notices at its next look (its card menu,
        docs/esx-emulator.md)."""
        pe = self.chip.ports.level(PORT_E)
        self.card = nand_mod.Nand(image)
        self.card.write_protect = not (pe & 0x40)
        self._select(pe)

    def eject_card(self):
        """Takes the card out of the slot from now on: PF0 reads high, nothing answers on CE# PE3. What its chip
        programmed is in its image; a command it was in the middle of is lost, as with a card pulled out."""
        self.card = None
        self._select(self.chip.ports.level(PORT_E))

    def _inputs(self, now):
        while self._dial and self._dial[0][0] <= now:
            self.dial_pins = self._dial.popleft()[1]

    def midi(self, data):
        """MIDI bytes into the DIN input (SCIF channel 2). Returns False when they were dropped: before the start
        is done (`booted`) nothing reaches the firmware (Modellannahme: on the Electribe 2 a message that
        early ends in an assertion; on the ESX-1 it is not measured)."""
        if not self.booted:
            self.midi_dropped += 1
            return False
        self.chip.receive(bytes(data))
        return True

    def midi_out(self):
        """The MIDI messages the firmware sent on DIN out since the last call, each whole: a channel message with
        its data bytes (running status written out), a system message, a SysEx from F0 to F7, and every
        real-time byte (clock, start, stop) on its own wherever it came. Takes the bytes out of chip.tx, so that
        stays small; an unfinished message waits for the next call."""
        out, data = [], bytes(self.chip.tx)
        del self.chip.tx[:]
        msg = self._midi
        for b in data:
            if b >= 0xF8:
                out.append(bytes([b]))
                continue
            if msg[:1] == b"\xf0":
                if b == 0xF7:
                    out.append(bytes(msg) + b"\xf7")
                    msg.clear()
                elif b < 0x80:
                    msg.append(b)
                    continue
                else:
                    msg.clear()                       # a status byte ends an unfinished SysEx
            if b == 0xF7:
                continue
            if b >= 0x80:
                msg[:] = bytes([b])
                self._running = b if b < 0xF0 else None
            elif msg:
                msg.append(b)
            elif self._running is not None:
                msg[:] = bytes([self._running, b])
            else:
                continue                              # a data byte without a status
            need = MIDI_DATA.get(msg[0] >> 4) if msg[0] < 0xF0 else MIDI_SYSTEM.get(msg[0])
            if need is not None and len(msg) == need + 1:
                out.append(bytes(msg))
                msg.clear()
        return out

    # ---- snapshots ----------------------------------------------------------------------------
    def parts(self):
        """The model's state as a snapshot keeps it, without the memories: the board's, the chip's and its ports',
        the internal NAND chip's and the card chip's (each without its image)."""
        return {"state": _kept(self, SNAP_SKIP), "chip": _kept(self.chip, ("core", "ports")),
                "ports": _kept(self.chip.ports), "nand": _kept(self.internal, ("image",)),
                "card": None if self.card is None else _kept(self.card, ("image",))}

    def snapshot(self, card_base=None):
        """Everything this machine has built up so far, as bytes: the CPU's registers, the SDRAM pages that are not
        zero, the model's own state, the pages of the internal NAND its chip programmed or erased, and a card in the
        slot. `from_snapshot` gives a machine that goes on exactly as this one would. The firmware, the flash and the
        internal NAND's image are kept as the hashes of what the machine was made with (the three files', the NAND's
        from before its first write, Nand.input_sha); the flash whole only when the host wrote to it. A card is kept
        when its image is in memory (an ssfdc.Image), as its pages that differ from `card_base` (the image as it was
        when the machine started, bootcache.py) or, without it, from an erased card, and the hash of that image. A
        card from a folder of the host (cardstore.py) is the host's and cannot be kept. Without functions and methods that someone put on the model (their owner puts
        them back after restoring)."""
        card = self.card
        if card is not None and not card_in_memory(card):
            raise ValueError("a card from a folder of the host cannot be snapshotted")
        parts = self.parts()
        flash = bytes(self.flash)
        sdram = memoryview(self.sdram).cast("B")
        pages = bytearray()
        index = []
        for chunk in range(0, SDRAM_SIZE, SNAP_CHUNK):
            data = bytes(sdram[chunk:chunk + SNAP_CHUNK])
            if data == ZERO_CHUNK:
                continue
            for off in range(0, len(data), PAGE):
                page = data[off:off + PAGE]
                if page != ZERO_PAGE:
                    index.append(SDRAM + chunk + off)
                    pages += page
        internal = self.internal
        raw = internal.image.raw
        written = sorted({p % internal.pages for command, at in internal.log
                          for p in ((at,) if command == "program" else range(at, at + ssfdc.PAGES))})
        blob = {
            "ctx": bytes(self.core.regs), "state": parts["state"], "chip": parts["chip"], "ports": parts["ports"],
            "fw": firmware_shas(self.fw), "flash_sha": hashlib.sha256(flash).digest(),
            "flash_mem": zlib.compress(flash, 1) if flash != self.flash_image(self.fw) else None,
            "index": index, "pages": zlib.compress(bytes(pages), 1),
            "nand": {"sha": internal.input_sha or hashlib.sha256(raw).digest(), "state": parts["nand"], "index": written,
                     "pages": zlib.compress(b"".join(raw[p * ssfdc.RAW:(p + 1) * ssfdc.RAW] for p in written), 1)},
            "card": None if card is None else {"device": card.image.device, "size": len(card.image.raw),
                                               "base": _base_sha(card_base, len(card.image.raw)),
                                               "state": parts["card"], **_card_pages(card.image.raw, card_base)},
        }
        return pickle.dumps(blob, pickle.HIGHEST_PROTOCOL)

    @classmethod
    def from_snapshot(cls, snap, fw, internal=None, **made):
        """A machine in the state `snapshot` was taken in. `fw`, `internal` and `made` (the constructor's other
        arguments: card, global_defaults, profile) are what the original was made with; the snapshot holds only what
        changed since. A kept card comes into the slot as well, from an erased card when `made` has none (a snapshot
        with `card_base` needs that card)."""
        m = cls(fw, internal=internal, **made)
        card = pickle.loads(snap).get("card")
        if card is not None and m.card is None:
            m.insert_card(ssfdc.Image(card["device"]))
        m.restore(snap)
        return m

    def restore(self, snap):
        """Put this machine into the state `snapshot` was taken in. It has to be made with the same firmware and
        internal NAND and not have run, and a card in its slot has to be the image the snapshot's `card_base` was (an
        erased one without). The objects the caller may hold stay the same: the machine, its chip, the NAND and card
        chips and their images, and the dicts, lists and sets of the model."""
        blob = pickle.loads(snap)
        internal, nand, held_card = self.internal, blob["nand"], self.card
        if self.cycles():
            raise ValueError("this machine has run already")
        if blob["fw"] != firmware_shas(self.fw) or (blob["flash_mem"] is None and
                                                    hashlib.sha256(bytes(self.flash)).digest() != blob["flash_sha"]):
            raise ValueError("the snapshot was taken with another firmware")
        if hashlib.sha256(internal.image.raw).digest() != nand["sha"]:
            raise ValueError("the snapshot was taken with another internal NAND")
        if (blob["card"] is None) != (held_card is None):
            raise ValueError("the snapshot and this machine differ in the card in the slot")
        if held_card is not None and (not card_in_memory(held_card) or (held_card.image.device, len(held_card.image.raw))
                                      != (blob["card"]["device"], blob["card"]["size"])
                                      or hashlib.sha256(held_card.image.raw).digest() != blob["card"]["base"]):
            raise ValueError("the card in the slot is not the snapshot's")
        if len(blob["ctx"]) != ctypes.sizeof(self.core.regs):
            raise ValueError("the snapshot was taken with another core")
        if blob["flash_mem"] is not None:
            memoryview(self.flash).cast("B")[:] = zlib.decompress(blob["flash_mem"])
        ctypes.memset(self.sdram, 0, SDRAM_SIZE)            # what the machine was made with, and the SDRAM then changed
        sdram = memoryview(self.sdram).cast("B")
        pages = zlib.decompress(blob["pages"])
        for i, at in enumerate(blob["index"]):
            sdram[at - SDRAM:at - SDRAM + PAGE] = pages[i * PAGE:(i + 1) * PAGE]
        ctypes.memmove(ctypes.addressof(self.core.regs), blob["ctx"], len(blob["ctx"]))
        raw, written = internal.image.raw, zlib.decompress(nand["pages"])
        for i, p in enumerate(nand["index"]):
            raw[p * ssfdc.RAW:(p + 1) * ssfdc.RAW] = written[i * ssfdc.RAW:(i + 1) * ssfdc.RAW]
        for k, v in nand["state"].items():
            _put(internal.__dict__, k, v)
        if held_card is not None:
            data, changed = held_card.image.raw, zlib.decompress(blob["card"]["pages"])
            for i, at in enumerate(blob["card"]["index"]):
                data[at:at + PAGE] = changed[i * PAGE:(i + 1) * PAGE]
            for k, v in blob["card"]["state"].items():
                _put(held_card.__dict__, k, v)
        for owner, kept in ((self.chip, blob["chip"]), (self.chip.ports, blob["ports"]), (self, blob["state"])):
            for k, v in kept.items():
                _put(owner.__dict__, k, v)
        self._select(self.chip.ports.level(PORT_E))
        self._arm()

    # ---- the bus ------------------------------------------------------------------------------
    def _map_bus(self):
        """The bus as a table of handlers by area, which the core calls itself (sh3.Core.mmio_map): area 1 the
        on-chip I/O through P2, area 2 the DSP host port, area 5 the NAND data port, P4 the on-chip registers with
        the cache and TLB arrays between them (BUS); anything else nobody serves (_unserved)."""
        for base, size, name in BUS:
            self.core.mmio_map(base, size, getattr(self, name))

    def own_bus(self):
        """Whether every area of the bus still goes to the machine's own handler (_map_bus), with nothing someone put
        in between (a kept run would not show it what it saw, bootcache.py)."""
        own = [getattr(self, name) for _, _, name in BUS] + [self._unserved]
        return all(handler in own for handler in self.core.handlers)

    def mmio(self, addr, value, size, write):
        """A bus access outside the mapped memory, by the same handler the core calls for it."""
        return self.core.handlers[addr >> 26](addr, value, size, write)

    def _chip_io(self, addr, value, size, write):
        chip = self.chip
        chip.now = self.cycles()                      # a timer read sees the cycle of this very instruction
        if addr < 0xE0000000:
            addr = 0xA0000000 | addr & 0x1FFFFFFF      # area 1 as the chip names it, through P2
        return chip.write(addr, value, size) if write else chip.read(addr, size)

    @staticmethod
    def _arrays(addr, value, size, write):
        return 0                                      # cache and TLB arrays: nothing to keep

    def _nand_port(self, addr, value, size, write):
        if write:
            for take in self._nand_takes:
                take(value & 0xFF)
            return None
        return self._nand_read()

    def _dsp_port(self, addr, value, size, write):
        return self.dsp(addr & 0xFF, value, write)

    def _unserved(self, addr, value, size, write):
        phys = addr & 0x1FFFFFFF
        key = (phys, size, "W" if write else "R")
        if key not in self.unknown:
            if len(self.unknown) < UNKNOWN_KEPT:
                self.unknown[key] = self.core.regs.pc
            else:
                self.unknown_more += 1                # All Init sums 98 MiB from 0x0C480000 (0x0C0975C2)
        return 0

    def dsp(self, offset, value, write):
        if write:
            self.dsp_words += 1
            if len(self.dsp_log) < 64:
                self.dsp_log.append((offset, value))
            return None
        return DSP_STATUS if offset == 2 else 0

    def dma_transfer(self, src, dst, unit, count, src_step, dst_step):
        """Moves a finished DMA transfer: SDRAM and flash as blocks, the DSP port as words of its mailbox,
        anything else through the bus one unit at a time."""
        dsp = lambda addr: 0x08000000 <= addr & 0x1FFFFFFF < 0x0C000000
        if dsp(src) and src_step == 0:
            data = self.dsp(src & 0xFF, 0, False).to_bytes(unit, "big") * count   # the mailbox answers one value
        elif src_step == unit and self._mapped(src, unit * count):
            data = self.core.read(src, unit * count)
        else:
            data = b"".join((self.mmio(src + i * src_step, 0, unit, False) or 0).to_bytes(unit, "big")
                            for i in range(count))
        if dsp(dst) and dst_step == 0:
            for i in range(min(count, 64 - len(self.dsp_log))):
                self.dsp_log.append((dst & 0xFF, int.from_bytes(data[i * unit:(i + 1) * unit], "big")))
            self.dsp_words += count
        elif dst_step == unit and self._mapped(dst, unit * count):
            self.core.write(dst, data)
        else:
            for i in range(count):
                self.mmio(dst + i * dst_step, int.from_bytes(data[i * unit:(i + 1) * unit], "big"), unit, True)

    def _mapped(self, addr, n):
        try:
            self.core.read(addr, 1)
            self.core.read(addr + n - 1, 1)
            return True
        except ValueError:
            return False

    def frame_due(self, now):
        """Arms the DSP frame interrupt once PH3 is switched to IRQ3 (PHCR bits 7-6 = 00) and raises it when
        due. Returns the cycle of the next one, or None."""
        irq3 = (self.chip.ports.cr[PORT_H] >> 6) & 3 == 0
        if not irq3:
            self.next_frame = None
            return None
        if self.next_frame is None:
            self.next_frame = now + DSP_FRAME
        while now >= self.next_frame:
            self.chip.irq(3)
            self.dsp_frames += 1
            self.next_frame += DSP_FRAME
        return self.next_frame

    # ---- exits --------------------------------------------------------------------------------
    def add_exit(self, pc):
        """Ends a run (STOP_EXIT) when the CPU is about to run the instruction at `pc`."""
        self.exits.add(pc)
        self.core.add_exit(pc)

    def clear_exits(self):
        """Takes the caller's exit addresses away; the machine's own (MARKS) stay."""
        self.exits.clear()
        self._arm()

    def lengthen_loading(self, seconds):
        """The init task waits this long at its last load, with the interrupts running. The device loads longer than the
        model, probably because it reads Korg's samples from the NAND, which the firmware files do not hold."""
        at = self.profile.sites.get("last_load")
        if at is not None and not self.booted:
            self._load_cycles = round(seconds * self.cpu_hz)
            self._marks[at] = "last_load"
            self._arm()

    def _arm(self):
        self.core.clear_exits()
        for pc in set(self._marks) | self.exits:
            self.core.add_exit(pc)

    def _mark(self, pc):
        """A place of the machine was hit: the start is done, or the firmware halted. Code in SDRAM can be
        overwritten, so it counts only while the code there is still the profile's."""
        name = self._marks.get(pc)
        if name == "last_load" and self._load_end is not None:
            self.core.regs.sleeping = self.cycles() < self._load_end    # back from an interrupt
            return
        if name is None or not self.profile.intact(name, self.core.read):
            return
        if name in HALTS:                             # addr is PR: behind the last call the halted code made itself
            self.asserts.append({"kind": "halt", "code": name, "pc": f"{pc:#010x}", "addr": f"{self.core.regs.pr:#010x}"})
        elif name == "last_load":
            self._load_end = self.cycles() + self._load_cycles
            self.core.regs.sleeping = 1
        elif not self.booted:
            self.booted, self.boot_ms = True, round(self.time_ns / 1e6, 1)

    # ---- time ---------------------------------------------------------------------------------
    def cycles(self):
        """Device time in CPU cycles: one per instruction, plus the cycles the CPU slept through."""
        return self.core.regs.icount + self.idle

    def time(self):
        """Device time in seconds."""
        return self.cycles() / self.cpu_hz

    @property
    def time_ns(self):
        """Device time in whole nanoseconds."""
        return (2 * self.cycles() * 1_000_000_000 + self.cpu_hz) // (2 * self.cpu_hz)

    def run_until(self, seconds, wall=None):
        """Runs until `seconds` of device time: the run ends at the CPU cycle nearest to it, so a time between
        two cycles ends too (one cycle later when that is a delay slot, which runs with its branch, as the CPU
        takes no interrupt between them). Returns the reason the core last stopped: STOP_LIMIT at the end, STOP_EXIT at an
        exit address of the caller (add_exit), STOP_FAULT or STOP_DOUBLE at a fault and STOP_EXIT at a halt of the
        firmware; a fault and a halt are noted in `asserts`, and the machine does not run on after one. The time is
        whole CPU cycles and every interrupt and every input is taken at its exact cycle, so splitting a run (an
        exit address, a call in between) changes nothing of what the firmware sees. `wall` ends it after that many
        seconds of real time."""
        end = round(seconds * self.cpu_hz)
        started = time.monotonic()
        if self.asserts:
            return self._stopped
        while self.cycles() < end:
            now = self.cycles()
            self._inputs(now)
            self._look(now)
            self.chip.advance(now)
            events = [e for e in (self.chip.next_event(now), self.frame_due(now), self._dial[0][0] if self._dial else None,
                                  self._next_look) if e is not None]
            horizon = min([end] + events)
            stop = self.core.run(max(1, horizon - now))
            if stop == sh3.STOP_HOST and self._reslice:
                self._reslice = False                 # plan the next slice with the new events
                pc = self.core.regs.pc
                if pc not in self._marks and pc not in self.exits:
                    continue
                stop = sh3.STOP_EXIT                  # the core stopped for the host before it looked at this exit
            if stop == sh3.STOP_SLEEP:
                self.idle += max(0, horizon - self.cycles())
            elif stop == sh3.STOP_EXIT:
                pc = self.core.regs.pc
                self._mark(pc)
                if self.asserts or pc in self.exits:
                    return self._stop(stop)
            elif stop in (sh3.STOP_FAULT, sh3.STOP_DOUBLE):
                r = self.core.regs
                self.asserts.append({"kind": "fault" if stop == sh3.STOP_FAULT else "double", "code": f"{r.fault_code:#x}",
                                     "pc": f"{r.fault_pc:#010x}", "addr": f"{r.fault_addr:#010x}"})
                return self._stop(stop)
            elif stop == sh3.STOP_HOST:
                return self._stop(stop)
            if wall and time.monotonic() - started > wall:
                break
        self._inputs(self.cycles())
        return self._stop(sh3.STOP_LIMIT)

    def _stop(self, stop):
        self._look(self.cycles())
        self.chip.advance(self.cycles())
        self._stopped = stop
        return stop

    def _look(self, now):
        """Counts `screens`: every SCREEN_SAMPLE_S of device time the text is looked at,
        and one that differs from the last look counts (the first look too). The run plans a slice to end there."""
        while now >= self._next_look:
            shot = self.lcd.lines()
            if shot != self._looked:
                self.screens += 1
                self._looked = shot
            self._next_look += self._look_step

    def run(self, seconds, wall=None):
        """Runs for `seconds` of device time from now (run_until)."""
        return self.run_until(self.time() + seconds, wall)

    # ---- the report ---------------------------------------------------------------------------
    def report(self, midi_out=()):
        """The run as machine.py prints it, a dict for json (no firmware bytes). `midi_out` are the messages
        midi_out() gave during the run; leds_on are the LEDs lit since the last leds() call."""
        line1, line2 = self.lcd.codes()
        return {
            "schema": 1, "suite": "boot", "core": sh3.core_id(), "hardware_contact": False,
            "firmware_sha256": self.fw.bss.sha256, "firmware": self.fw.versions(), "build": "esx",
            "device_ms": round(self.time_ns / 1e6), "instructions": self.core.regs.icount,
            "asserts": self.asserts, "screens": self.screens,
            "display_sha256": hashlib.sha256(line1 + line2 + bytes(self.lcd.cgram)).hexdigest(),
            "lines": list(self.lcd.lines()),
            "leds_on": sorted(row * 8 + bit for row, bit in self.leds(reset=False)),
            "nand_writes": len(self.internal.log),
            # The INTEVT2 codes the interrupt controller lets through, the sources with a priority above 0. Sources that
            # share a priority field (DEI0-DEI3; ERI2, RXI2, BRI2, TXI2) come together.
            "interrupts": sorted(code for name, (code, _, _) in sh7709s.SOURCES.items() if self.chip.priority(name)),
            "midi_out": [m.hex() for m in midi_out], "midi_dropped": self.midi_dropped,
            "booted_ms": self.boot_ms, "dsp_words": self.dsp_words,
            "unknown_chip": {f"{a:#010x}/{s}{w}": f"{pc:#010x}" for (a, s, w), pc in self.chip.unknown.items()},
            "unknown_bus": {f"{a:#010x}/{s}{w}": f"{pc:#010x}" for (a, s, w), pc in self.unknown.items()},
        }


def nand_store(folder=None, sm_root=None):
    """The NAND file: esx.nand in `folder`, else in GELUMPE_NAND_DIR, else in nand/ next to the SmartMedia folder
    `sm_root` (cardstore.default_dir() when not given), kept by flashstore.py. load_nand
    reads it."""
    folder = folder or os.environ.get(NAND_ENV) or Path(sm_root or cardstore.default_dir()).parent / "nand"
    return flashstore.FlashStore(folder, NAND_FILE, NAND_BYTES)


def load_nand(store):
    """The image in the NAND file, or None while there is none (a new NAND is made then). A file of another size
    is refused in German and left alone (FlashError)."""
    try:
        data = store.load()
    except flashstore.FlashError:
        raise flashstore.FlashError(
            f"Die NAND-Datei {store.path} hat {store.path.stat().st_size} Byte, ein NAND hat {store.size}. Sie wird "
            "nicht überschrieben; verschiebe sie, dann entsteht ein neues NAND aus OS und DSP-Programm.") from None
    return ssfdc.Image.load(data) if data is not None else None


def load_image(path):
    with open(path, "rb") as f:
        return ssfdc.Image.load(f.read())


def save_image(path, image):
    """Writes the image through a temporary file that reaches the disk before it takes the place of the old one."""
    with open(path + ".tmp", "wb") as f:
        f.write(image.raw)
        f.flush()
        os.fsync(f.fileno())
    os.replace(path + ".tmp", path)


def _event(spec):
    """'VALUE@SECONDS' -> (seconds, value)."""
    value, at, when = spec.rpartition("@")
    if not at:
        raise ValueError(f"{spec!r} has no @SECONDS")
    return float(when), value


def parse_keys(spec):
    """'R,C+R,C@T' -> (T, {(R, C), ...}): from T seconds on exactly these keys are held. '@T' lets go of all."""
    when, keys = _event(spec)
    held = set()
    for key in filter(None, keys.split("+")):
        row, column = (int(x) for x in key.split(","))
        if not (0 <= row < 16 and column in COLUMN_MASK):
            raise ValueError(f"no key at row {row}, column {column}")
        held.add((row, column))
    return when, held


def parse_knob(spec):
    """'GROUP,CHANNEL,VALUE@T' -> (T, (group, channel), value): from T seconds on that knob stands at VALUE."""
    when, rest = _event(spec)
    group, channel, value = (int(x, 0) for x in rest.split(","))
    if not (0 <= group < 4 and 0 <= channel < 4 and 0 <= value < 1024):
        raise ValueError(f"no knob {group},{channel} or no 10-bit value {value}")
    return when, (group, channel), value


def parse_midi(spec):
    """'FAF8@T' -> (T, b'\\xfa\\xf8'): at T seconds these bytes arrive on MIDI in."""
    when, data = _event(spec)
    return when, bytes.fromhex(data)


def parse_dial(spec):
    """'+2@T' -> (T, 2): at T seconds the dial turns that many steps (negative: down)."""
    when, steps = _event(spec)
    return when, int(steps)


def parse_effect(spec):
    """'N@T' -> (T, N): from T seconds on the Effect switch stands at FX type N (0-15)."""
    when, value = _event(spec)
    if not 0 <= int(value) < 16:
        raise ValueError(f"no FX type {value}")
    return when, int(value)


def dial_states(when, steps, hold=DIAL_HOLD, gap=DIAL_GAP):
    """The dial's pin states for `steps` steps from `when` on: [(time, state)], in the unit of `when`, `hold`
    and `gap` (seconds by default, CPU cycles in Machine.dial)."""
    out, t = [], when
    for _ in range(abs(steps)):
        for state in DIAL_UP if steps > 0 else DIAL_DOWN:
            out.append((t, state))
            t += hold
        t += gap
    return out


def hold(m, keys):
    """Exactly these keys held from now on."""
    for key in m.keys - set(keys):
        m.press(key, False)
    for key in set(keys) - m.keys:
        m.press(key)


def schedule(keys=(), knobs=(), midi=(), dial=(), effect=()):
    """The inputs as one list [(T, kind, what)] in the order they are taken: by time, at the same time keys,
    knobs, MIDI, dial and Effect switch."""
    events = [(when, 0, what) for when, what in keys] + [(when, 1, (knob, value)) for when, knob, value in knobs]
    events += [(when, 2, data) for when, data in midi] + [(when, 3, steps) for when, steps in dial]
    events += [(when, 4, value) for when, value in effect]
    return sorted(events, key=lambda e: (e[0], e[1]))


def take(m, kind, what):
    """One input of a schedule, through the machine's calls."""
    if kind == 0:
        hold(m, what)
    elif kind == 1:
        m.knob(*what)
    elif kind == 2:
        m.midi(what)
    elif kind == 3:
        m.dial(what)
    else:
        m.effect(what)


def run_keys(m, seconds, keys, knobs=(), midi=(), dial=(), effect=()):
    """Runs `seconds` of device time and takes the inputs at their times: the held keys of `keys` [(T, keys)],
    the knobs of `knobs` [(T, (group, channel), value)], MIDI in of `midi` [(T, bytes)], dial steps of `dial`
    [(T, steps)] and Effect switch positions of `effect` [(T, FX type)]. Inputs at or after the end are left out."""
    end = m.time() + seconds
    for when, kind, what in schedule(keys, knobs, midi, dial, effect):
        if when >= end:
            break
        if when > m.time():
            stop = m.run_until(when)
            if stop != sh3.STOP_LIMIT:
                return stop
        take(m, kind, what)
    return m.run_until(end)


def with_patterns(image, fw):
    """`image`, or while its patterns and songs are all erased, a copy with the ones the OS starts out with. None of
    the three files holds them: the OS makes them in "All Init" (site `all_init`). Without them the OS reads the erased
    sectors as a pattern: tempo 300, roll on, beat 16 Tri.

    Only that routine runs, on a CPU with the OS in memory and no device around it; what it calls the device or the
    kernel for is done here. An OS it does not get through on leaves `image` as it is."""
    count = SAMPLE_SECTOR - PATTERN_SECTOR
    if image.read(PATTERN_SECTOR, count) != b"\xff" * (count * ssfdc.PAGE):
        return image
    p = firmware.identify(fw)
    if not {"all_init", "save_patterns", "save_pair"} <= p.sites.keys():
        return image
    core = sh3.Core()
    core.map(SDRAM, SDRAM_SIZE)
    core.map(WORK, WORK_SIZE)
    for start, end, source in p.copies:             # the bootloader's parts in RAM, the OS calls its copy routine
        core.write(start, fw.bfs.payload[source - firmware.FLASH:][:end - start])
    core.write(p.os_base, fw.bss.payload)
    core.reset()
    core.set_sr(sh3.SR_MD | sh3.SR_IMASK)
    r = core.regs
    r.stop_on = sh3.STOP_ON_ADDRESS | sh3.STOP_ON_ILLEGAL
    r.r[15], r.pr, r.pc = WORK + WORK_SIZE, WORK, p.site("all_init")
    fill, save, take, give = (p.value(n) for n in ("fill", "write_sectors", "take_buffer", "give_buffer"))
    calls = {fill, save, take, give, p.site("word_sum")}
    for address in calls | {WORK}:
        core.add_exit(address)
    writes = []   # [first sector, data]; a call that goes on where the last one ended is joined to it
    while core.run(ALL_INIT_LIMIT) == sh3.STOP_EXIT and r.pc in calls:
        a, b, c = r.r[4], r.r[5], r.r[6]
        result = 1                                  # word_sum's too: it covers memory that is not there; nothing checks it
        if r.pc == fill:                            # address, byte, count
            core.write(a, bytes([b & 0xFF]) * c)
        elif r.pc == save:                          # first sector, count, address; 0: written
            if not writes or writes[-1][0] + len(writes[-1][1]) // ssfdc.PAGE != a:
                writes.append([a, bytearray()])
            writes[-1][1].extend(core.read(c, b * ssfdc.PAGE))
            result = 0
        elif r.pc == take:                          # pool, size, where its address goes; 0: there is one
            core.write32(c, WORK_BUFFER)
            result = 0
        r.r[0], r.pc = result, r.pr
    done = r.pc == WORK and r.r[0] == 1
    core.close()
    if not done:
        return image
    made = ssfdc.Image.load(image.raw)
    for sector, data in writes:
        made.write(sector, data)
    return made


def main(argv=None):
    lifetime.exit_with_parent()      # ends with the test run that started this, also when that is killed
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--fw-dir", required=True, help="folder with the own .BFS, .BSS and .BDS files")
    ap.add_argument("--seconds", type=float, default=3.0, help="device time to run")
    ap.add_argument("--nand", help="raw image of the internal NAND: read if the file exists, else made from the "
                                   "firmware, and written back after the run. It holds the firmware: keep it out of the repo")
    ap.add_argument("--nand-dir", nargs="?", const=True, metavar="DIR",
                    help="the internal NAND from esx.nand in this folder (made from the firmware while there is none), "
                         "with the OS and DSP program of --fw-dir, written back when the firmware wrote to it or the start "
                         "put that OS or DSP program into it; without DIR GELUMPE_NAND_DIR, else nand/ next to the "
                         "SmartMedia folder. Not with --nand")
    ap.add_argument("--card", help="raw image of a SmartMedia card in the slot (fat12.py makes one), written back "
                                   "after the run")
    ap.add_argument("--sm-dir", nargs="?", const=True, metavar="DIR",
                    help="a SmartMedia card in the slot made from the files in DIR/card (its root folder, cardstore.py); "
                         "what the firmware writes goes back into that folder after the run; without DIR GELUMPE_SM_DIR, "
                         "else ~/.gelumpe/sm. Not with --card")
    ap.add_argument("--keys", action="append", default=[], metavar="ROW,COL[+ROW,COL]@SECONDS",
                    help="from a device time on hold exactly these keys (scan row, column 0-5), e.g. 9,0+11,3@0; "
                         "'@SECONDS' lets go of all. Repeatable")
    ap.add_argument("--knob", action="append", default=[], metavar="GROUP,CHANNEL,VALUE@SECONDS",
                    help="from a device time on this knob (group 0-3, channel 0-3) stands at VALUE (0-1023). Repeatable")
    ap.add_argument("--midi", action="append", default=[], metavar="HEX@SECONDS",
                    help="these bytes into MIDI in at a device time, e.g. C005@2.6; dropped before the start is done. "
                         "Repeatable")
    ap.add_argument("--dial", action="append", default=[], metavar="STEPS@SECONDS",
                    help="turn the dial STEPS steps at a device time, e.g. +1@3 or -2@3. Repeatable")
    ap.add_argument("--effect", action="append", default=[], metavar="N@SECONDS",
                    help="from a device time on the Effect switch stands at FX type N (0-15; it starts at 0, and the OS "
                         "acts on a change only). Repeatable")
    ap.add_argument("--blank-globals", action="store_true",
                    help="a new internal NAND without the global block (as a device whose user data is erased)")
    ap.add_argument("--seed-globals", action="store_true",
                    help="write the OS's global defaults into an existing NAND image whose global block is empty")
    args = ap.parse_args(argv)
    if args.nand and args.nand_dir is not None:
        ap.error("--nand and --nand-dir name two NANDs; take one")
    if args.card and args.sm_dir is not None:
        ap.error("--card and --sm-dir name two cards; take one")
    if "" in (args.nand_dir, args.sm_dir):
        ap.error("--nand-dir and --sm-dir take a folder, not an empty name")
    sm_root = Path(args.sm_dir) if isinstance(args.sm_dir, str) else None
    store = None
    if args.nand_dir is not None:
        try:
            store = nand_store(Path(args.nand_dir) if isinstance(args.nand_dir, str) else None, sm_root)
        except OSError as error:
            print(f"Emulation failed: NAND-Ordner: {error}", file=sys.stderr)
            return 1
    exists = store.path.exists() if store is not None else bool(args.nand) and os.path.exists(args.nand)
    if args.blank_globals and args.seed_globals:
        ap.error("--blank-globals and --seed-globals contradict each other")
    if args.seed_globals and not exists:
        ap.error("--seed-globals needs an existing NAND image (a new one gets the defaults anyway)")
    if args.blank_globals and exists:
        ap.error("--blank-globals only shapes a new NAND; the NAND image exists")
    cards = None
    try:
        inputs = schedule([parse_keys(s) for s in args.keys], [parse_knob(s) for s in args.knob],
                          [parse_midi(s) for s in args.midi], [parse_dial(s) for s in args.dial],
                          [parse_effect(s) for s in args.effect])
        fw = firmware.Firmware.find(args.fw_dir)
        wrote = []
        if store is not None:
            internal = load_nand(store)
            wrote = Machine.put_firmware(internal, fw) if internal is not None else []
            if wrote:
                print(f"NAND file: the {' and '.join(wrote).upper()} sectors differed from the loaded files and were "
                      "written from them", file=sys.stderr)
        else:
            internal = load_image(args.nand) if exists else None
        seeded = bool(internal is not None and args.seed_globals and Machine.seed_globals(internal, fw))
        if seeded:
            print("global block was empty: the OS's defaults written to sector 0x17E0", file=sys.stderr)
        card = load_image(args.card) if args.card else None
        if args.sm_dir is not None:
            cards = cardstore.CardStore(sm_root, flusher=False)
            for skipped in cards.insert()["skipped"]:
                print(f"Nicht auf der Karte: {skipped['path']} ({skipped['why']})", file=sys.stderr)
            card = cards.image
        # The LEDs of the report are the ones lit at the end: their window starts LED_WINDOW_S before it.
        inputs = sorted(inputs + [(max(0.0, args.seconds - LED_WINDOW_S), 5, None)], key=lambda e: (e[0], e[1]))
        # Every run starts the same way up to its first input, so that start is made once and kept (bootcache.py), for
        # its firmware, NAND and card; a run from a snapshot goes on exactly as one from power-on. A card from a folder
        # starts at power-on every time.
        first = min([at for at, _, _ in inputs] + [args.seconds])
        start = max([t for t in BOOT_STEPS if t <= first] or [0])
        if start:
            import bootcache
            m, _ = bootcache.booted(fw, internal, (), start, card=card, global_defaults=not args.blank_globals)
        else:
            m = Machine(fw, internal=internal, card=card, global_defaults=not args.blank_globals)
        if seeded or wrote:
            m.internal.dirty = True                   # what --seed-globals and put_firmware wrote is kept in the NAND file too
        midi_out = []
        for at, kind, what in inputs:
            if at >= args.seconds and kind != 5:
                break
            m.run_until(at)
            if kind == 5:
                m.leds()
            else:
                take(m, kind, what)
            midi_out += m.midi_out()
        m.run_until(args.seconds)
        midi_out += m.midi_out()
        if args.nand:
            save_image(args.nand, m.internal.image)
        if store is not None and m.internal.dirty:
            store.save(m.internal.image.raw)
            m.internal.dirty = False
        if args.card:
            save_image(args.card, card)
        report = m.report(midi_out)
    except native.BuildError as error:
        print("Der SH-3-Kern lässt sich nicht bauen: einen C-Compiler installieren oder CC setzen "
              f"(docs/esx-emulator.md, \"Bauen\").\n{error}", file=sys.stderr)
        return 1
    except Exception as error:
        print(f"Emulation failed: {error}", file=sys.stderr)
        return 1
    finally:
        if cards is not None:
            cards.close()                             # the card comes out: what the firmware wrote goes into the folder
    print(json.dumps(report, sort_keys=True))
    if cards is not None and cards.sync_error:
        print(f"Kartenordner: {cards.sync_error}", file=sys.stderr)
        return 1
    return 1 if m.asserts else 0


if __name__ == "__main__":
    sys.exit(main())
