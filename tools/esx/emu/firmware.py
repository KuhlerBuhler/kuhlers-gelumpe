# SPDX-License-Identifier: GPL-2.0-only
"""The user's own ESX-1 firmware, and where the places the emulator needs sit in it.

The firmware is three files: bootloader (.BFS), OS (.BSS) and DSP program (.BDS). Each is a 32-byte header and
its content, big endian. The header is "KORG", a 32-bit model id (0x71 for the ESX-1), the type ("BFS ", "BSS ",
"BDS" and a zero byte) and the version as eight digits; the 32-bit words of the whole file add up to 0. Nothing
of the files is copied or kept.

The emulator hooks a few places of the firmware (the bootloader right after it chose the start mode, the OS's
main loop once the start is done, the DSP loader's halt), runs two bootloader routines on their own (runner.py:
the ECC page read, the word sum) and reads two OS tables (the global defaults, the Effect switch's codes). The patch
system reads three more places of the OS (`os_ram`): the clear of the OS's RAM at its first call, where its kernel's
pool starts and how big it is, and the call of the key init through its literal pool word (data/patch-ram-esx.mjs,
data/hooks-esx.mjs). Their addresses are facts of a build, not of the emulator. `identify` looks them up by
their code, compared as 32 instruction halfwords with everything
that depends on where they sit masked out (branch targets, pc-relative load offsets), so a build that moved a place is
found where it is and one that lacks it is refused with the name of what is missing. The repository keeps only a hash
of those masked halfwords per place, nothing of the firmware itself (no Korg data in the repository).

Bootloader routines run from SDRAM: its start copies them there (0xA0002008). Their places are RAM addresses,
found in the .BFS through that copy table, which `identify` reads out of the copy routine's code. The OS runs
from where the bootloader loads it, which `identify` reads out of the bootloader's code as well.

    tools/emu/.venv/bin/python tools/esx/emu/firmware.py /path/to/firmware
    tools/emu/.venv/bin/python tools/esx/emu/firmware.py /path/to/firmware --sign bss 0x0C0CBCE4
"""

import argparse
import hashlib
import json
import struct
import sys
from dataclasses import dataclass, field
from pathlib import Path

HEADER = 32
MODEL_ESX1 = 0x71
FLASH = 0xA0000000           # the content of the .BFS as the CPU reads it from flash (P2)
WINDOW = 32                  # instruction halfwords a signature covers (64 bytes)


class FirmwareError(ValueError):
    """A file that is not ESX-1 firmware, or a folder without it; the message says what is wrong."""


class ProfileError(ValueError):
    """The firmware is not a build the emulator knows how to hook; the message names what was not found."""


@dataclass
class Part:
    path: Path | None        # the file it was read from, None when it came as bytes
    kind: str                # "BFS", "BSS" or "BDS"
    model: int
    version: str             # "0102" for 1.02
    header: bytes
    payload: bytes

    @property
    def version_text(self):
        return f"{int(self.version[:2])}.{self.version[2:4]}"

    @property
    def sha256(self):
        """Of the whole file, header and content."""
        return hashlib.sha256(self.header + self.payload).hexdigest()


def find_files(folder, kinds=("BFS", "BSS", "BDS")):
    """{kind: path or None}: the file of each kind in `folder`, found by its extension, at most one of each; files of
    other kinds are not looked at. An empty name is refused, not taken as the current folder (an unset variable in
    `--fw-dir "$ESX_FW_DIR"`)."""
    if not folder or not str(folder).strip():
        raise FirmwareError("Kein Ordner mit der Firmware angegeben.")
    folder = Path(folder)
    if not folder.is_dir():
        raise FirmwareError(f"Kein Ordner mit der Firmware: {folder}")
    found = {}
    for kind in kinds:
        hits = sorted(p for p in folder.iterdir() if p.suffix.upper() == f".{kind}")
        if len(hits) > 1:
            raise FirmwareError(f"{folder} enthält mehr als eine .{kind}-Datei.")
        found[kind] = hits[0] if hits else None
    return found


def read_part(data, kind, name=None, path=None):
    """The part in the bytes of one file, or FirmwareError. `name` is what the messages call the file."""
    name = name or f"Die .{kind}-Datei"
    data = bytes(data)
    if len(data) < HEADER or len(data) % 4 or data[:4] != b"KORG":
        raise FirmwareError(f"{name} ist keine Systemdatei von Korg.")
    found = data[8:11].decode("latin1")
    if found != kind:
        raise FirmwareError(f"{name} ist eine {found}-Datei, keine {kind}-Datei.")
    if sum(struct.unpack(f">{len(data) // 4}I", data)) & 0xFFFFFFFF:
        raise FirmwareError(f"{name}: Die 32-Bit-Wörter ergeben nicht 0, die Datei ist beschädigt.")
    return Part(path, kind, int.from_bytes(data[4:8], "big"), data[12:16].decode("latin1"), data[:HEADER], data[HEADER:])


class Firmware:
    """Bootloader, OS and (optional) DSP program, each a Part."""
    OS_SECTOR = 0x0000
    DSP_SECTOR = 0x1000             # byte 0x200000, the table the bootloader copies to 0x0C01FC20

    def __init__(self, bfs, bss, bds=None):
        self.bfs, self.bss, self.bds = bfs, bss, bds
        models = {p.model for p in (bfs, bss, bds) if p}
        if models != {MODEL_ESX1}:
            raise FirmwareError(f"Das ist keine Firmware der ESX-1 (Modell {', '.join(sorted(hex(m) for m in models))}).")

    @classmethod
    def from_bytes(cls, bfs, bss, bds=None):
        """The firmware from the bytes of its files (what a worker gets, parallel.py)."""
        return cls(read_part(bfs, "BFS"), read_part(bss, "BSS"), read_part(bds, "BDS") if bds else None)

    @classmethod
    def find(cls, folder):
        """The files in `folder`, found by their extension (find_files)."""
        found = find_files(folder)
        if not found["BFS"] or not found["BSS"]:
            raise FirmwareError(f"{Path(folder)} braucht eine .BFS- und eine .BSS-Datei.")
        return cls(*(read_part(p.read_bytes(), kind, p.name, p) if p else None for kind, p in found.items()))

    def files(self):
        """The bytes of the three files (bds None without one)."""
        return tuple(p.header + p.payload if p else None for p in (self.bfs, self.bss, self.bds))

    def versions(self):
        return {"bootloader": self.bfs.version_text, "os": self.bss.version_text,
                "dsp": self.bds.version_text if self.bds else None}

    def os_sectors(self):
        """The OS as the internal NAND holds it from logical sector 0: the content, then the header,
        together 2 MiB (derived). The bootloader loads 0x1000 sectors to 0x0C080000, finds "BSS" at 0x1E8
        of the last one (0x0C008656) and, after an update, checks that their 32-bit words add up to 0
        (0x0C00808A); both hold only with the header at the end."""
        data = self.bss.payload + self.bss.header
        if len(data) != 0x1000 * 512:
            raise FirmwareError(f"Das OS hat mit seinem Kopf {len(data)} Byte, nicht 2 MiB.")
        return data

    def dsp_sectors(self):
        """The DSP program as the internal NAND holds it from logical sector 0x1000: the .BDS file as it
        is, header first (derived: the bootloader reads 0x780 sectors there, finds "BDS" at byte 8 and
        checks the word sum of the whole file, 0x0C0025DC, 0x0C00240A, 0x0C002560)."""
        if self.bds is None:
            raise FirmwareError("Keine .BDS-Datei.")
        data = self.bds.header + self.bds.payload
        if len(data) != 0x780 * 512:
            raise FirmwareError(f"Die DSP-Datei hat {len(data)} Byte, nicht 0xF0000.")
        return data


@dataclass(frozen=True)
class Site:
    """One place in the code. `part` is the file it is in ("bfs" or "bss"), `at` where it runs in the builds
    measured so far (tried first: a flash address, a RAM address of the bootloader's copies or of the OS), `sig`
    the hash of the masked window that starts there. `entry` is the byte offset of the place inside the window.
    `reads` take a value out of the code: (name, byte offset, kind). "literal" is the word a `mov.l @(disp,PC),Rn`
    at that offset loads, which is how the address of a table is found; "pool" is the address of that word itself
    (where a patch's literal hook sits); "imm" the number a `mov #imm,Rn` there sets; "copies" is the copy table of the
    bootloader, read out of its copy routine."""
    name: str
    part: str
    at: int
    sig: str
    entry: int = 0
    reads: tuple = ()


# Signatures made with `firmware.py DIR --sign PART ADDR` from bootloader 1.01 and OS 1.02 (the one build known).
SITES = (
    Site("copies", "bfs", 0xA0002008, "178a5f1d2b2c42b7", reads=(("copies", 0, "copies"),)),   # copies the RAM parts
    Site("os_start", "bfs", 0xA000230E, "7536dfa37d7fba8d",                  # the normal start: load the OS, jump in
         reads=(("os_base", 0x22, "literal"), ("os_entry", 0x3A, "literal"))),
    Site("after_mode", "bfs", 0xA0002162, "e126ab5f04d2d422", entry=0x2A),   # bootloader main, the start mode in r0
    Site("ecc_page", "bfs", 0x0C0010EC, "e93adcebabf023c4"),                 # read 256 bytes of NAND with their ECC
    Site("word_sum", "bfs", 0x0C0080B2, "887cbb6dff6791fe"),                 # store the word that makes a sum 0
    Site("global_defaults", "bss", 0x0C0B134C, "c510d4485d702588", entry=0x8,   # copies the OS's global defaults
         reads=(("global_defaults", 0xC, "literal"),)),
    Site("rotary", "bss", 0x0C0CA70C, "faa2baa2ff3e4e7c", reads=(("rotary_table", 0x20, "literal"),)),   # Effect switch
    Site("dsp_halt", "bss", 0x0C08819A, "5d45bc35312531a8", entry=0x2A),    # the DSP loader stops here for good
    Site("recovery", "bss", 0x0C0C719E, "a60ed82ad0515144"),                 # the start check found no user area
    Site("main_loop", "bss", 0x0C0CBCE4, "6e4c7d2fff926b54", entry=0x6),    # the start is done, the main loop begins
    # Before that the init task loads patterns and samples, while a cyclic handler scrolls "ELECTRIBE SX": its last load.
    Site("last_load", "bss", 0x0C0CBC06, "eeb40bddb50129f9"),
    # "All Init" clears the patterns' memory (the routine before it, through `fill`), makes patterns, songs and the
    # samples' header and saves each.
    Site("all_init", "bss", 0x0C0BCB8A, "be4f17df0bec8a13", entry=0x2C, reads=(("fill", 0x16, "literal"),)),
    Site("save_patterns", "bss", 0x0C0B8F48, "8ac255d65d44ab29", reads=(("take_buffer", 0x12, "literal"),)),
    Site("save_pair", "bss", 0x0C0B8FAA, "07bfd40149e3e308",     # in save_patterns: two patterns to 32 sectors
         reads=(("write_sectors", 0x10, "literal"), ("give_buffer", 0x3A, "literal"))),
    # The OS's first call (from 0x0C081004) clears its RAM byte by byte, two ranges [start, end).
    Site("bss_clear", "bss", 0x0C0CC4EC, "2f58056d69fe9425",
         reads=(("bss_start", 0x0, "literal"), ("bss_split", 0x2, "literal"), ("bss_resume", 0x10, "literal"),
                ("bss_end", 0x12, "literal"))),
    # The kernel takes its pool's start from a word and its size from a field of a block (the load at 0x0C0CC902).
    Site("kernel_pool", "bss", 0x0C0CC8EC, "172b1e8c67c5cb0b", entry=0x16,
         reads=(("pool_start_word", 0x16, "literal"), ("pool_block", 0x22, "literal"),
                ("pool_size_field", 0x24, "imm"))),
    # The OS's init calls the key init through a literal pool word, loaded here; the jsr follows (data/hooks-esx.mjs).
    Site("key_init", "bss", 0x0C0CB600, "746b757145216e51", entry=0xE,
         reads=(("key_init_word", 0xE, "pool"), ("key_init", 0xE, "literal"))),
)
REQUIRED = ("copies", "os_start", "after_mode", "ecc_page", "word_sum", "global_defaults", "rotary", "dsp_halt",
            "main_loop")


def halfwords(payload):
    return struct.unpack(f">{len(payload) // 2}H", bytes(payload[:len(payload) // 2 * 2]))


def mask_word(w):
    """The halfword without what depends on where it sits: the offset of a branch (bra, bsr, bt, bf, bt/s, bf/s)
    and of a pc-relative load (mov.w and mov.l @(disp,PC), mova)."""
    if w & 0xE000 == 0xA000:                       # bra, bsr: disp12
        return w & 0xF000
    if w & 0xF900 == 0x8900:                       # bt, bf, bt/s, bf/s: disp8
        return w & 0xFF00
    if w & 0xB000 == 0x9000:                       # mov.w and mov.l @(disp,PC),Rn: disp8
        return w & 0xFF00
    if w & 0xFF00 == 0xC700:                       # mova @(disp,PC),R0
        return 0xC700
    return w


def digest(masked):
    return hashlib.sha256(struct.pack(f">{len(masked)}H", *masked)).hexdigest()[:16]


def window(words, offset):
    """Masked halfwords of the window at byte `offset` of a part's content."""
    return [mask_word(x) for x in words[offset // 2:offset // 2 + WINDOW]]


def sign(payload, offset):
    """The signature of the window at byte `offset` of a part's content."""
    return digest(window(halfwords(payload), offset))


def search(payload, wanted):
    """{signature: [offsets]} of every window in a part that matches one of `wanted` (a set of signatures).
    Slow, one to two seconds for the OS: only for a place that is not where it usually is."""
    w = [mask_word(x) for x in halfwords(payload)]
    packed = struct.pack(f">{len(w)}H", *w)
    found = {}
    for i in range(len(w) - WINDOW + 1):
        s = hashlib.sha256(packed[i * 2:i * 2 + WINDOW * 2]).hexdigest()[:16]
        if s in wanted:
            found.setdefault(s, []).append(i * 2)
    return found


def pool_word(payload, offset, address):
    """Where the word lies that the `mov.l @(disp,PC),Rn` at byte `offset` (running at `address`) loads."""
    (w,) = struct.unpack_from(">H", payload, offset)
    if w & 0xF000 != 0xD000:
        raise ProfileError(f"0x{address:08x} ist kein pc-relativer Ladebefehl.")
    return ((address + 4) & ~3) + 4 * (w & 0xFF)


def literal(payload, offset, address):
    """The word the `mov.l @(disp,PC),Rn` at byte `offset` (running at `address`) loads."""
    return struct.unpack_from(">I", payload, offset + pool_word(payload, offset, address) - address)[0]


def immediate(payload, offset, address):
    """The number the `mov #imm,Rn` at byte `offset` sets (sign extended, as the CPU does)."""
    (w,) = struct.unpack_from(">H", payload, offset)
    if w & 0xF000 != 0xE000:
        raise ProfileError(f"0x{address:08x} setzt keine Zahl (mov #imm,Rn).")
    return (w & 0xFF) - 0x100 if w & 0x80 else w & 0xFF


# The bootloader's copy routine is a row of two kinds of block: a copy (destination, end and source as literals
# into r6, r4, r5, a branch to the byte loop) and a clear (start and end into r2, r6, a branch to its loop); `rts`
# ends it. Each kind is known by the hash of its masked halfwords, as a Site is (no code of the firmware here):
# all ten of a copy, the eight of a clear but the branch's delay slot, which clears r7 in one and is a nop in others.
COPY_BLOCK = (tuple(range(10)), "4d03247b44f0c33e")
CLEAR_BLOCK = ((0, 1, 2, 4, 5, 6, 7), "99105ccc2a023536")


def read_copies(payload, offset, address):
    """((RAM start, RAM end, flash source), ...) of the copy routine at byte `offset`; empty copies left out."""
    w = lambda i: struct.unpack_from(">H", payload, offset + 2 * i)[0]
    block = lambda i, kind: digest([mask_word(w(i + k)) for k in kind[0]]) == kind[1]
    copies, i = [], 0
    while offset + 2 * i + 2 <= len(payload) and i < 0x200:
        if block(i, COPY_BLOCK):
            dst, end, src = (literal(payload, offset + 2 * (i + k), address + 2 * (i + k)) for k in range(3))
            if end > dst:
                copies.append((dst, end, src))
            i += 10
        elif block(i, CLEAR_BLOCK):
            i += 8
        elif w(i) == 0x000B:                       # rts
            return tuple(copies)
        else:
            break
    raise ProfileError(f"Die Kopierschleife des Bootloaders hat bei 0x{address + 2 * i:08x} eine unbekannte Form.")


def read_value(payload, offset, address, kind):
    """What a read takes out of the code at byte `offset` of a part (the code runs at `address`)."""
    if kind == "literal":
        return literal(payload, offset, address)
    if kind == "pool":
        return pool_word(payload, offset, address)
    if kind == "imm":
        return immediate(payload, offset, address)
    if kind == "copies":
        return read_copies(payload, offset, address)
    raise ValueError(kind)


@dataclass
class Profile:
    build: str                        # the versions of bootloader, OS and DSP program: "1.01/1.02/1.02"
    sites: dict = field(default_factory=dict)     # name -> address of the place where it runs
    values: dict = field(default_factory=dict)    # name -> what a read took out of the code
    copies: tuple = ()                # (RAM start, RAM end, flash source) of the bootloader's copies to SDRAM
    moved: tuple = ()                 # sites found away from their usual address
    missing: tuple = ()               # sites not found or not readable (only optional ones, a missing required one is an error)
    checks: dict = field(default_factory=dict)    # name -> (address of its window where it runs, signature)

    def site(self, name):
        """Address of a place the caller cannot do without, or ProfileError that names it."""
        if name not in self.sites:
            raise ProfileError(f"{name} fehlt in dieser Firmware.")
        return self.sites[name]

    def value(self, name):
        if name not in self.values:
            raise ProfileError(f"{name} fehlt in dieser Firmware.")
        return self.values[name]

    @property
    def after_mode(self): return self.sites["after_mode"]
    @property
    def main_loop(self): return self.sites["main_loop"]
    @property
    def os_base(self): return self.values["os_base"]
    @property
    def global_defaults(self): return self.values["global_defaults"]
    @property
    def rotary_table(self): return self.values["rotary_table"]

    def intact(self, name, read):
        """Whether the code of a place is still what its signature says, read where it runs: `read(address, n)`
        gives n bytes. Code in SDRAM can be overwritten; a hook there checks this when it is hit. A place without
        a signature (a profile made by hand) counts as intact."""
        if name not in self.checks:
            return True
        at, sig = self.checks[name]
        return digest([mask_word(x) for x in halfwords(read(at, WINDOW * 2))]) == sig

    def summary(self):
        """What a tool tells about the firmware (no firmware bytes)."""
        return {"build": self.build, "moved": list(self.moved), "missing": list(self.missing)}


def offset_of(part, at, size, copies=(), os_base=None):
    """Byte offset in a part's content of the code that runs at `at`, or None."""
    if part == "bfs":
        for ram, end, src in copies:
            if ram <= at < end:
                return src - FLASH + at - ram
        return at - FLASH if FLASH <= at < FLASH + size else None
    return at - os_base if os_base is not None and os_base <= at < os_base + size else None


def address_of(part, offset, copies=(), os_base=None):
    """Where the code at byte `offset` of a part runs: bootloader code inside a copy in RAM, the rest in flash."""
    if part == "bfs":
        for ram, end, src in copies:
            if 0 <= offset - (src - FLASH) < end - ram:
                return ram + offset - (src - FLASH)
        return FLASH + offset
    return os_base + offset


def build_of(fw):
    return "/".join(p.version_text if p else "-" for p in (fw.bfs, fw.bss, fw.bds))


def os_word(fw, profile, address):
    """The 32-bit word of the OS file at a RAM address of its content (big endian, as loaded)."""
    at = address - profile.os_base
    if not 0 <= at <= len(fw.bss.payload) - 4:
        raise ProfileError(f"0x{address:08x} liegt nicht im Inhalt des OS.")
    return struct.unpack_from(">I", fw.bss.payload, at)[0]


def os_ram(fw, profile):
    """The RAM the OS keeps inside its image, as the code says ([start, end), RAM addresses): `bss` the two ranges its
    first call clears, `pool` its kernel's pool (start from the word the kernel loads, size from the field of the
    block), and `key_init`, the key init and the literal pool word the OS's init calls it through. ProfileError when a
    place is missing."""
    v = profile.value
    bss = ((v("bss_start"), v("bss_split")), (v("bss_resume"), v("bss_end")))
    start = os_word(fw, profile, v("pool_start_word"))
    size = os_word(fw, profile, v("pool_block") + v("pool_size_field"))
    return {"bss": bss, "pool": (start, start + size),
            "key_init": {"word": v("key_init_word"), "target": v("key_init")}}


def identify(fw, sites=SITES, required=REQUIRED):
    """The Profile of a Firmware, or ProfileError. First the places in flash, which give the copy table and where
    the OS runs; then the places in RAM, through those."""
    payloads = {"bfs": fw.bfs.payload, "bss": fw.bss.payload}
    words = {k: halfwords(v) for k, v in payloads.items()}
    profile = Profile(build_of(fw))
    moved, missing = [], []
    flash = [s for s in sites if s.part == "bfs" and FLASH <= s.at < FLASH + len(payloads["bfs"])]
    for group in (flash, [s for s in sites if s not in flash]):
        found, lost = {}, []
        for s in group:
            size = len(payloads[s.part])
            off = offset_of(s.part, s.at, size, profile.copies, profile.values.get("os_base"))
            if off is not None and off <= size - WINDOW * 2 and digest(window(words[s.part], off)) == s.sig:
                found[s.name] = off
            else:
                lost.append(s)
        for part in ("bfs", "bss"):
            mine = [s for s in lost if s.part == part]
            if not mine:
                continue
            # Look further only for what is not at its usual place.
            hits = search(payloads[part], {s.sig for s in mine})
            for s in mine:
                at = hits.get(s.sig, [])
                if len(at) == 1:
                    found[s.name] = at[0]
                    moved.append(s.name)
                elif s.name in required:
                    raise ProfileError("Das ist keine ESX-1-Firmware, die der Emulator kennt: " + s.name
                                       + (" ist mehrfach da." if at else " fehlt."))
                else:
                    missing.append(s.name)
        for s in group:
            if s.name not in found:
                continue
            off = found[s.name]
            where = address_of(s.part, off, profile.copies, profile.values.get("os_base"))
            try:
                values = {key: read_value(payloads[s.part], off + o, where + o, kind) for key, o, kind in s.reads}
            except (ProfileError, struct.error) as error:
                if s.name in required:
                    raise ProfileError(f"{s.name}: {error}" if isinstance(error, ProfileError) else
                                       f"{s.name} lässt sich nicht lesen.") from None
                missing.append(s.name)
                continue
            profile.copies = values.pop("copies", profile.copies)
            profile.values.update(values)
            profile.sites[s.name] = where + s.entry
            profile.checks[s.name] = (where, s.sig)
    profile.moved, profile.missing = tuple(moved), tuple(missing)
    return profile


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("folder", help="folder with the .BFS, .BSS and .BDS files")
    p.add_argument("--sign", nargs=2, action="append", default=[], metavar=("PART", "ADDR"),
                   help="print the signature of the window at this address of bfs or bss, where it runs")
    a = p.parse_args()
    try:
        fw = Firmware.find(a.folder)
        if a.sign:
            # Where a RAM address sits in a file needs the copy table and the OS's place: what can be found of them.
            known = identify(fw, required=())
            for part, spec in a.sign:
                if part not in ("bfs", "bss"):
                    raise ValueError(f"PART is bfs or bss, not {part}")
                payload = getattr(fw, part).payload
                off = offset_of(part, int(spec, 0), len(payload), known.copies, known.values.get("os_base"))
                if off is None:
                    raise ValueError(f"{spec} is not in the {part} as far as this firmware is known")
                print(f"{part} {spec} {sign(payload, off)}")
            return 0
        prof = identify(fw)
    except ProfileError as error:
        print(f"Nicht erkannt: {error}", file=sys.stderr)
        return 1
    except ValueError as error:                       # FirmwareError, or a --sign the firmware does not have
        print(error, file=sys.stderr)
        return 1
    copies = [f"0x{ram:08x}-0x{end:08x} <- 0x{src:08x}" for ram, end, src in prof.copies]
    try:
        ram = os_ram(fw, prof)
        kept = {"bss": [[f"0x{s:08x}", f"0x{e:08x}"] for s, e in ram["bss"]],
                "pool": [f"0x{x:08x}" for x in ram["pool"]],
                "key_init": {k: f"0x{x:08x}" for k, x in ram["key_init"].items()}}
    except ProfileError:
        kept = None                                   # a build without the places of the patch system still runs
    print(json.dumps({**prof.summary(), "sites": {k: f"0x{v:08x}" for k, v in prof.sites.items()},
                      "values": {**{k: f"0x{v:x}" for k, v in prof.values.items()}, "copies": copies}, "os_ram": kept},
                     indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
