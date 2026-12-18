# SPDX-License-Identifier: GPL-2.0-only
"""FAT12 on a SmartMedia card, the way the ESX-1 reads its card: a partition table in logical sector 0, one
FAT12 partition behind it, files in the root folder (8.3 names, no subfolders).

    tools/emu/.venv/bin/python tools/esx/emu/fat12.py new card.nand [--size 32] FILE...      a card image with these files
    tools/emu/.venv/bin/python tools/esx/emu/fat12.py ls card.nand                           the files on it
    tools/emu/.venv/bin/python tools/esx/emu/fat12.py check card.nand                        its tables, "ok" when they agree
    tools/emu/.venv/bin/python tools/esx/emu/fat12.py cat card.nand NAME > NAME              one file

The layout follows the SmartMedia scheme: the data area starts on a block (32 sectors), with 32 sectors a
cluster and 256 root entries. The bootloader mounts such a card and loads files from it, and the OS lists and saves
files in its card menu; its own Format writes the same partition table, FATs and boot sector values, without the
extended fields (in the emulator, docs/messungen/2026-11-29-esx-start.md). `open_card` reads only this layout and
refuses anything else, so an erased card or one of another format is never taken for an empty one. Files are
written, replaced and deleted in place (the card folder, cardstore.py). A card image holds whatever was put on it,
Korg's files too: keep it out of the repo (*.nand is ignored, the guard refuses it).
"""

import argparse
import os
import string
import struct
import sys

import ssfdc

SECTOR = 512
ROOT_ENTRIES = 256
ROOT_SECTORS = ROOT_ENTRIES * 32 // SECTOR
END = 0xFFF                     # the FAT value that ends a chain; 0xFF8 and above all end one
# device -> (cylinders, heads, sectors per track, first sector of the partition, sectors per cluster, sectors per FAT)
LAYOUTS = {
    0x73: (500, 4, 16, 41, 32, 3),      # 16 MiB
    0x75: (500, 8, 16, 35, 32, 6),      # 32 MiB
    0x76: (500, 8, 32, 55, 32, 12),     # 64 MiB
}
SIZES = {16: 0x73, 32: 0x75, 64: 0x76}
NAME_CHARS = frozenset(string.ascii_uppercase + string.digits + "!#$%&'()-@^_`{}~")   # what an 8.3 name may hold


class FatError(ValueError):
    """Anything wrong with a request or an image; the message is for the user."""


class NotFound(FatError, FileNotFoundError):
    pass


class Exists(FatError, FileExistsError):
    pass


class CardFull(FatError):
    pass


class BadName(FatError):
    pass


class Card:
    def __init__(self, image):
        if image.device not in LAYOUTS:
            raise FatError(f"Für das SmartMedia-Gerät {image.device:#04x} gibt es kein FAT12-Layout.")
        self.image = image
        self.cyl, self.heads, self.spt, self.start, self.spc, self.fat_sectors = LAYOUTS[image.device]
        self.total = self.cyl * self.heads * self.spt
        self.fat_at = self.start + 1
        self.root_at = self.fat_at + 2 * self.fat_sectors
        self.data_at = self.root_at + ROOT_SECTORS
        self.clusters = (self.total - self.data_at) // self.spc

    # ---- making one --------------------------------------------------------------------------
    @classmethod
    def new(cls, device=0x75, image=None):
        """An empty card: `image` (erased and formatted here) or a new one of `device`."""
        card = cls((image if image is not None else ssfdc.Image(device)).format())
        card._format()
        return card

    def _chs(self, lba):
        c, rest = divmod(lba, self.heads * self.spt)
        h, s = divmod(rest, self.spt)
        return bytes([h, ((c >> 2) & 0xC0) | (s + 1), c & 0xFF])

    def _boot_sectors(self):
        """The partition table and the partition's boot sector, as this layout has them."""
        mbr = bytearray(SECTOR)
        size = self.total - self.start
        mbr[446:462] = (b"\x80" + self._chs(self.start) + b"\x01" + self._chs(self.total - 1)
                        + struct.pack("<II", self.start, size))
        mbr[510:] = b"\x55\xaa"
        pbr = bytearray(SECTOR)
        pbr[0:11] = b"\xe9\x00\x00" + b" " * 8
        small = size if size < 0x10000 else 0           # above 65535 sectors (64 MiB) the 32-bit field holds the size
        pbr[11:36] = struct.pack("<HBHBHHBHHHII", SECTOR, self.spc, 1, 2, ROOT_ENTRIES, small, 0xF8,
                                 self.fat_sectors, self.spt, self.heads, self.start, 0 if small else size)
        pbr[36:62] = struct.pack("<BBBI11s8s", 0, 0, 0x29, 0, b"NO NAME    ", b"FAT12   ")
        pbr[510:] = b"\x55\xaa"
        return bytes(mbr), bytes(pbr)

    def _format(self):
        mbr, pbr = self._boot_sectors()
        self.image.write(0, mbr)
        self.image.write(self.start, pbr)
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

    def _chain(self, fat, first):
        """The clusters of a chain from `first`, and the value it ends on (END and up when it ends as it should)."""
        chain, seen, n = [], set(), first
        while 2 <= n < self.clusters + 2 and n not in seen:
            chain.append(n)
            seen.add(n)
            n = self._get(fat, n)
        return chain, n

    @staticmethod
    def _name(name):
        base, _, ext = os.path.basename(name).upper().partition(".")
        if not (0 < len(base) <= 8 and len(ext) <= 3) or not set(base + ext) <= NAME_CHARS:
            raise BadName(f"{name}: kein 8.3-Name (bis 8 Zeichen, Punkt, bis 3 Zeichen; "
                          "A-Z, 0-9 und !#$%&'()-@^_`{}~).")
        return base.ljust(8).encode("ascii") + ext.ljust(3).encode("ascii")

    def _root(self):
        return bytearray(self.image.read(self.root_at, ROOT_SECTORS))

    def _entries(self, root):
        """(slot, 11-byte name, attributes, first cluster, size) of every entry in use, up to the end mark."""
        for i in range(ROOT_ENTRIES):
            e = root[i * 32:(i + 1) * 32]
            if e[0] == 0:
                break
            if e[0] == 0xE5:
                continue
            yield i, bytes(e[:11]), e[11], struct.unpack_from("<H", e, 26)[0], struct.unpack_from("<I", e, 28)[0]

    @staticmethod
    def _text(key):
        """An 11-byte directory name as it is written: NAME.EXT."""
        base, ext = key[:8].decode("ascii", "replace").rstrip(), key[8:].decode("ascii", "replace").rstrip()
        return f"{base}.{ext}" if ext else base

    def _find(self, root, key):
        return next((e for e in self._entries(root) if e[1] == key and not e[2] & 0x18), None)

    def _runs(self, clusters):
        """The clusters as runs of neighbours, as (first sector, sectors): a file written in one piece is one run."""
        runs = []
        for n in clusters:
            if runs and n == runs[-1][1]:
                runs[-1][1] += 1
            else:
                runs.append([n, n + 1])
        return [(self.data_at + (a - 2) * self.spc, (b - a) * self.spc) for a, b in runs]

    # ---- files -------------------------------------------------------------------------------
    def files(self):
        """[(name, size)] of the root folder."""
        out = []
        for _, key, attr, _, size in self._entries(self._root()):
            if not attr & 0x18:
                out.append((self._text(key), size))
        return out

    def read(self, name):
        found = self._find(self._root(), self._name(name))
        if found is None:
            raise NotFound(f"Nicht auf der Karte: {name}")
        size = found[4]
        chain, _ = self._chain(self._fat(), found[3])
        out = bytearray()
        for sector, count in self._runs(chain):
            if len(out) >= size:
                break
            out += self.image.read(sector, count)
        if len(out) < size:
            raise FatError(f"{name}: die Clusterkette ist kürzer als die Datei.")
        return bytes(out[:size])

    def write(self, name, data, overwrite=False):
        """A file in the root folder; one that is there is replaced only with `overwrite`."""
        key = self._name(name)
        data = bytes(data)
        root, fat = self._root(), self._fat()
        old = self._find(root, key)
        if old is not None and not overwrite:
            raise Exists(f"{name} gibt es schon.")
        slot = old[0] if old else next((i for i in range(ROOT_ENTRIES) if root[i * 32] in (0, 0xE5)), None)
        if slot is None:
            raise CardFull(f"Der Hauptordner der Karte ist voll ({ROOT_ENTRIES} Einträge).")
        mine = self._chain(fat, old[3])[0] if old else []
        reuse = set(mine)
        size = self.spc * SECTOR
        need = -(-len(data) // size)                    # an empty file has no cluster
        free = [n for n in range(2, self.clusters + 2) if self._get(fat, n) == 0 or n in reuse][:need]
        if len(free) < need:
            raise CardFull(f"Die Karte ist voll: {len(data)} Byte brauchen {need} Cluster, frei sind {len(free)}.")
        for n in mine:
            self._set(fat, n, 0)
        for i, n in enumerate(free):
            self._set(fat, n, free[i + 1] if i + 1 < need else END)
        at = 0
        for sector, count in self._runs(free):
            chunk = data[at:at + count * SECTOR]
            self.image.write(sector, chunk + bytes(count * SECTOR - len(chunk)))
            at += count * SECTOR
        root[slot * 32:(slot + 1) * 32] = struct.pack("<11sB10sHHHI", key, 0x20, bytes(10), 0, 0x2821,
                                                      free[0] if free else 0, len(data))
        self._write_fat(fat)
        self.image.write(self.root_at, bytes(root))

    def add(self, name, data):
        """A new file in the root folder (Exists when one of that name is there)."""
        self.write(name, data)

    def delete(self, name):
        root, fat = self._root(), self._fat()
        found = self._find(root, self._name(name))
        if found is None:
            raise NotFound(f"Nicht auf der Karte: {name}")
        for n in self._chain(fat, found[3])[0]:
            self._set(fat, n, 0)
        root[found[0] * 32] = 0xE5
        self._write_fat(fat)
        self.image.write(self.root_at, bytes(root))

    def check(self):
        """Problems found in the tables; an empty list means they agree."""
        problems = []
        fat = self._fat()
        if bytes(fat) != self.image.read(self.fat_at + self.fat_sectors, self.fat_sectors):
            problems.append("FAT-Kopien weichen ab")
        seen = {}
        for _, key, attr, first, size in self._entries(self._root()):
            if attr & 0x08:
                continue                                # the volume label holds no cluster
            name = self._text(key)
            chain, end = self._chain(fat, first)
            if first and not chain:
                problems.append(f"{name}: der erste Cluster {first} liegt außerhalb der Karte")
            elif chain and end < 0xFF8:
                problems.append(f"{name}: die Clusterkette endet nicht")
            if not attr & 0x10 and len(chain) != -(-size // (self.spc * SECTOR)):
                problems.append(f"{name}: {len(chain)} Cluster für {size} Byte")
            for n in chain:
                if n in seen:
                    problems.append(f"Cluster {n} gehört {name} und {seen[n]}")
                seen[n] = name
        counted = sum(1 for n in range(2, self.clusters + 2) if self._get(fat, n))
        if counted != len(seen):
            problems.append(f"{counted - len(seen)} Cluster belegt, aber nirgends eingetragen")
        return problems


def open_card(image):
    """The card on `image` if it holds the layout of LAYOUTS: a partition table and a boot sector as `Card.new`
    writes them. Anything else, an erased card or another format, raises FatError rather than reading as empty."""
    card = Card(image)
    mbr, pbr = card._boot_sectors()
    found_mbr, found_pbr = image.read(0), image.read(card.start)
    if found_mbr[446:] != mbr[446:]:
        raise FatError("Auf der Karte steht keine Partitionstabelle, wie die ESX-1 sie liest.")
    if found_pbr[11:36] != pbr[11:36] or found_pbr[510:] != pbr[510:]:
        raise FatError("Der Startsektor der Partition beschreibt kein FAT12, wie fat12.py es anlegt.")
    return card


def load(path):
    with open(path, "rb") as f:
        return ssfdc.Image.load(f.read())


def main(argv=None):
    ap = argparse.ArgumentParser(description="SmartMedia card images for the ESX-1 emulator.")
    sub = ap.add_subparsers(dest="command", required=True)
    new = sub.add_parser("new", help="a new card image with files, then its files")
    new.add_argument("image")
    new.add_argument("--size", type=int, choices=sorted(SIZES), default=32, help="MiB")
    new.add_argument("files", nargs="*")
    sub.add_parser("ls", help="the files on a card image").add_argument("image")
    sub.add_parser("check", help="whether the tables of a card image agree; ok when they do").add_argument("image")
    cat = sub.add_parser("cat", help="one file of a card image to stdout")
    cat.add_argument("image")
    cat.add_argument("name")
    args = ap.parse_args(argv)
    if args.command == "new":
        card = Card.new(SIZES[args.size])
        for path in args.files:
            with open(path, "rb") as f:
                card.add(path, f.read())
        with open(args.image + ".tmp", "wb") as f:
            f.write(card.image.raw)
        os.replace(args.image + ".tmp", args.image)
    if args.command == "check":
        try:
            problems = open_card(load(args.image)).check()
        except FatError as error:
            problems = [str(error)]
        print("\n".join(problems) or "ok")
        return 1 if problems else 0
    card = open_card(load(args.image))
    if args.command == "cat":
        sys.stdout.buffer.write(card.read(args.name))
        return 0
    for name, size in card.files():
        print(f"- {size:10d} /{name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
