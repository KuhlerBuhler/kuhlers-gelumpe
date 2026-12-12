# SPDX-License-Identifier: GPL-2.0-only
"""A SmartMedia NAND chip (512 + 16 byte pages) at the command level, over an ssfdc.Image.

The board decides what reaches the chip: a byte written to the data port is a command while CLE is high,
an address byte while ALE is high, data otherwise, and only while CE# is low. The chip answers at once;
R/B# never shows busy.

Commands: FF reset, 90 read ID, 00 / 01 / 50 read from area A (bytes 0-255), B (256-511) or C (spare),
80 ... 10 program, 60 ... D0 erase a block, 70 status. A read runs on into the next page, as on the part.
"""

import hashlib

import ssfdc

STATUS_READY = 0x40
STATUS_WRITABLE = 0x80
STATUS_FAIL = 0x01


class Nand:
    def __init__(self, image, maker=0xEC):
        self.image = image
        self.maker = maker
        self.write_protect = False   # WP# low
        self.log = []                # (command, page) of programs and erases, for tests and reports
        self.dirty = False           # programmed or erased since the host last saved the image
        # SHA-256 of the image as it was before the chip's first program or erase: a snapshot keeps only the pages of
        # `log` and names the image they go on with this (machine.Machine.snapshot)
        self.input_sha = None
        self.pages = image.blocks * ssfdc.PAGES
        self.reset()

    def reset(self):
        self.mode = "idle"
        self.area = 0                # 0, 256 or 512: where the next read or program starts in the page
        self.addr = []
        self.page = 0
        self._at = 0                 # where `page` starts in image.raw, kept with every change of `page`
        self.column = 0
        self.out = b""
        self.buffer = None
        self.failed = False

    # ---- the three kinds of bus write ----------------------------------------------------------
    def command(self, cmd):
        if cmd == 0xFF:
            self.reset()
        elif cmd == 0x90:
            self.mode, self.addr = "id", []
        elif cmd in (0x00, 0x01, 0x50):
            self.area = {0x00: 0, 0x01: 256, 0x50: 512}[cmd]
            self.mode, self.addr = "read", []
        elif cmd == 0x80:
            self.mode, self.addr, self.buffer = "program", [], bytearray(b"\xff" * ssfdc.RAW)
        elif cmd == 0x10 and self.mode == "program":
            self._program()
        elif cmd == 0x60:
            self.mode, self.addr = "erase", []
        elif cmd == 0xD0 and self.mode == "erase":
            self._erase()
        elif cmd == 0x70:
            self.mode = "status"
        else:
            self.mode = "idle"

    def address(self, byte):
        self.addr.append(byte & 0xFF)
        if self.mode == "id":
            self.out = bytes([self.maker, self.image.device])
            self.column = 0
        elif self.mode in ("read", "program") and len(self.addr) >= 2:
            self._turn(self._row(self.addr[1:]))
            self.column = self.area + (self.addr[0] & (0x0F if self.area == 512 else 0xFF))
        elif self.mode == "erase":
            self._turn(self._row(self.addr) & ~(ssfdc.PAGES - 1))

    def write(self, byte):
        if self.mode == "program" and self.column < ssfdc.RAW:
            self.buffer[self.column] = byte & 0xFF
            self.column += 1

    def read(self):
        if self.mode == "read":                   # straight from the page's place in the image
            column = self.column
            if column >= ssfdc.RAW:               # sequential read: on to the next page, from the area start
                self._turn(self.page + 1)
                column = self.area if self.area != 256 else 0
            self.column = column + 1
            return self.image.raw[self._at + column]
        if self.mode == "status":
            return STATUS_READY | (0 if self.write_protect else STATUS_WRITABLE) | (STATUS_FAIL if self.failed else 0)
        if self.mode == "id":
            value = self.out[self.column] if self.column < len(self.out) else 0xFF
            self.column += 1
            return value
        return 0xFF

    # ---- operations ----------------------------------------------------------------------------
    def _turn(self, page):
        """The page that reads, programs and erases address from now on."""
        self.page = page
        self._at = (page % self.pages) * ssfdc.RAW

    @staticmethod
    def _row(parts):
        row = 0
        for i, byte in enumerate(parts):
            row |= byte << (8 * i)
        return row

    def _program(self):
        self.mode = "status"
        self.failed = self.write_protect
        if self.failed:
            return
        self._first()
        at = self._at
        old = int.from_bytes(self.image.raw[at:at + ssfdc.RAW], "big")
        self.image.raw[at:at + ssfdc.RAW] = (old & int.from_bytes(self.buffer, "big")).to_bytes(ssfdc.RAW, "big")   # programming clears bits
        self._wrote("program")
        self.area = 0

    def _erase(self):
        self.mode = "status"
        self.failed = self.write_protect
        if self.failed:
            return
        self._first()
        at = self._at
        self.image.raw[at:at + ssfdc.PAGES * ssfdc.RAW] = b"\xff" * (ssfdc.PAGES * ssfdc.RAW)
        self._wrote("erase")

    def _first(self):
        if self.input_sha is None:
            self.input_sha = hashlib.sha256(self.image.raw).digest()

    def _wrote(self, command):
        self.log.append((command, self.page))
        self.dirty = True
        self.image.touch()
