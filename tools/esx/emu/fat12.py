# SPDX-License-Identifier: GPL-2.0-only
"""FAT12 on a SmartMedia card, the way the ESX-1 reads its card: a partition table in logical sector 0, one
FAT12 partition behind it, files in the root folder (8.3 names, no subfolders).

    tools/emu/.venv/bin/python tools/esx/emu/fat12.py new card.nand [--size 32] FILE...      a card image with these files
    tools/emu/.venv/bin/python tools/esx/emu/fat12.py list card.nand                         the files on it

The layout follows the SmartMedia scheme: the data area starts on a block (32 sectors), with 32 sectors a
cluster and 256 root entries. The bootloader mounts such a card and loads files from it (in the emulator,
docs/esx-emulator.md); whether Korg's own card format writes the same layout is open. A card image holds
whatever was put on it, Korg's files too: keep it out of the repo (*.nand is ignored, the guard refuses it).
"""

import argparse
import os
import struct
import sys

import ssfdc

SECTOR = 512
ROOT_ENTRIES = 256
ROOT_SECTORS = ROOT_ENTRIES * 32 // SECTOR
# device -> (cylinders, heads, sectors per track, first sector of the partition, sectors per cluster, sectors per FAT)
LAYOUTS = {
    0x73: (500, 4, 16, 41, 32, 3),      # 16 MiB
    0x75: (500, 8, 16, 35, 32, 6),      # 32 MiB
    0x76: (500, 8, 32, 55, 32, 12),     # 64 MiB
}
SIZES = {16: 0x73, 32: 0x75, 64: 0x76}


class Card:
    def __init__(self, image):
        if image.device not in LAYOUTS:
            raise ValueError(f"no FAT12 layout for SmartMedia device {image.device:#04x}")
        self.image = image
        self.cyl, self.heads, self.spt, self.start, self.spc, self.fat_sectors = LAYOUTS[image.device]
        self.total = self.cyl * self.heads * self.spt
        self.fat_at = self.start + 1
        self.root_at = self.fat_at + 2 * self.fat_sectors
        self.data_at = self.root_at + ROOT_SECTORS
        self.clusters = (self.total - self.data_at) // self.spc

    # ---- making one --------------------------------------------------------------------------
    @classmethod
    def new(cls, device=0x75):
        card = cls(ssfdc.Image(device).format())
        card._format()
        return card

    def _chs(self, lba):
        c, rest = divmod(lba, self.heads * self.spt)
        h, s = divmod(rest, self.spt)
        return bytes([h, ((c >> 2) & 0xC0) | (s + 1), c & 0xFF])

    def _format(self):
        mbr = bytearray(SECTOR)
        size = self.total - self.start
        mbr[446:462] = (b"\x80" + self._chs(self.start) + b"\x01" + self._chs(self.total - 1)
                        + struct.pack("<II", self.start, size))
        mbr[510:] = b"\x55\xaa"
        pbr = bytearray(SECTOR)
        pbr[0:11] = b"\xe9\x00\x00" + b" " * 8
        pbr[11:36] = struct.pack("<HBHBHHBHHHII", SECTOR, self.spc, 1, 2, ROOT_ENTRIES, size, 0xF8,
                                 self.fat_sectors, self.spt, self.heads, self.start, 0)
        pbr[36:62] = struct.pack("<BBBI11s8s", 0, 0, 0x29, 0, b"NO NAME    ", b"FAT12   ")
        pbr[510:] = b"\x55\xaa"
        self.image.write(0, bytes(mbr))
        self.image.write(self.start, bytes(pbr))
        fat = bytearray(self.fat_sectors * SECTOR)
        fat[0:3] = b"\xf8\xff\xff"
        self._write_fat(fat)
        self.image.write(self.root_at, bytes(ROOT_SECTORS * SECTOR))

    # ---- the tables --------------------------------------------------------------------------
    def _fat(self):
        return bytearray(self.image.read(self.fat_at, self.fat_sectors))

    def _write_fat(self, fat):
        for copy in range(2):
            self.image.write(self.fat_at + copy * self.fat_sectors, bytes(fat))

    @staticmethod
    def _get(fat, n):
        v = struct.unpack_from("<H", fat, n * 3 // 2)[0]
        return v >> 4 if n & 1 else v & 0xFFF

    @staticmethod
    def _set(fat, n, value):
        at = n * 3 // 2
        v = struct.unpack_from("<H", fat, at)[0]
        v = (v & 0x000F) | (value << 4) if n & 1 else (v & 0xF000) | value
        struct.pack_into("<H", fat, at, v)

    @staticmethod
    def _name(name):
        base, _, ext = os.path.basename(name).upper().partition(".")
        if not (0 < len(base) <= 8 and len(ext) <= 3):
            raise ValueError(f"{name}: not an 8.3 name")
        return base.ljust(8).encode("ascii") + ext.ljust(3).encode("ascii")

    def _root(self):
        return bytearray(self.image.read(self.root_at, ROOT_SECTORS))

    # ---- files -------------------------------------------------------------------------------
    def files(self):
        """[(name, size)] of the root folder."""
        out = []
        root = self._root()
        for i in range(ROOT_ENTRIES):
            e = root[i * 32:(i + 1) * 32]
            if e[0] == 0:
                break
            if e[0] == 0xE5 or e[11] & 0x18:
                continue
            base, ext = e[:8].decode("ascii").rstrip(), e[8:11].decode("ascii").rstrip()
            out.append((f"{base}.{ext}" if ext else base, struct.unpack_from("<I", e, 28)[0]))
        return out

    def read(self, name):
        key = self._name(name)
        root = self._root()
        for i in range(ROOT_ENTRIES):
            e = root[i * 32:(i + 1) * 32]
            if e[:11] == key:
                first, size = struct.unpack_from("<H", e, 26)[0], struct.unpack_from("<I", e, 28)[0]
                fat, out, n = self._fat(), bytearray(), first
                while 2 <= n < 0xFF8 and len(out) < size:
                    out += self.image.read(self.data_at + (n - 2) * self.spc, self.spc)
                    n = self._get(fat, n)
                return bytes(out[:size])
        raise FileNotFoundError(name)

    def add(self, name, data):
        key = self._name(name)
        if any(self._name(n) == key for n, _ in self.files()):
            raise FileExistsError(name)
        root = self._root()
        slot = next((i for i in range(ROOT_ENTRIES) if root[i * 32] in (0, 0xE5)), None)
        if slot is None:
            raise OSError(f"{name}: the root folder is full")
        fat = self._fat()
        size = self.spc * SECTOR
        need = -(-len(data) // size)                    # an empty file has no cluster
        free = [n for n in range(2, self.clusters + 2) if self._get(fat, n) == 0][:need]
        if len(free) < need:
            raise OSError(f"{name}: the card is full")
        for i, n in enumerate(free):
            self._set(fat, n, free[i + 1] if i + 1 < need else 0xFFF)
            chunk = data[i * size:(i + 1) * size]
            self.image.write(self.data_at + (n - 2) * self.spc, chunk + bytes(size - len(chunk)))
        root[slot * 32:(slot + 1) * 32] = struct.pack("<11sB10sHHHI", key, 0x20, bytes(10), 0, 0x2821,
                                                      free[0] if free else 0, len(data))
        self._write_fat(fat)
        self.image.write(self.root_at, bytes(root))


def main(argv=None):
    ap = argparse.ArgumentParser(description="SmartMedia card images for the ESX-1 emulator.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    new = sub.add_parser("new", help="a new card image with files")
    new.add_argument("image")
    new.add_argument("--size", type=int, choices=sorted(SIZES), default=32, help="MiB")
    new.add_argument("files", nargs="*")
    ls = sub.add_parser("list", help="the files on a card image")
    ls.add_argument("image")
    args = ap.parse_args(argv)
    if args.cmd == "new":
        card = Card.new(SIZES[args.size])
        for path in args.files:
            with open(path, "rb") as f:
                card.add(path, f.read())
        with open(args.image + ".tmp", "wb") as f:
            f.write(card.image.raw)
        os.replace(args.image + ".tmp", args.image)
    with open(args.image, "rb") as f:
        card = Card(ssfdc.Image.load(f.read()))
    for name, size in card.files():
        print(f"{size:10}  {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
