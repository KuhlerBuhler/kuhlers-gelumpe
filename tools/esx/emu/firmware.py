# SPDX-License-Identifier: GPL-2.0-only
"""The user's own ESX-1 firmware: bootloader (.BFS), OS (.BSS) and DSP program (.BDS).

Each file is a 32-byte header and its content, big endian. The header is "KORG", a 32-bit model id (0x71
for the ESX-1), the type ("BFS ", "BSS ", "BDS" and a zero byte) and the version as eight digits; the
32-bit words of the whole file add up to 0. Nothing of the files is copied or kept.

    fw = Firmware.find()                  # $ESX_FW_DIR, or a path
    fw.bfs.payload                        # bootloader, at 0xA0000000
    fw.os_sectors()                       # the OS as the internal NAND holds it
"""

import os
import struct
from dataclasses import dataclass
from pathlib import Path

HEADER = 32
MODEL_ESX1 = 0x71


class FirmwareError(ValueError):
    pass


@dataclass
class Part:
    path: Path
    kind: str           # "BFS", "BSS" or "BDS"
    model: int
    version: str        # "0102" for 1.02
    header: bytes
    payload: bytes

    @property
    def version_text(self):
        return f"{int(self.version[:2])}.{self.version[2:4]}"


def read_part(path, kind):
    data = Path(path).read_bytes()
    if len(data) < HEADER or len(data) % 4 or data[:4] != b"KORG":
        raise FirmwareError(f"{path} is no Korg system file")
    found = data[8:11].decode("latin1")
    if found != kind:
        raise FirmwareError(f"{path} is a {found} file, not {kind}")
    if sum(struct.unpack(f">{len(data) // 4}I", data)) & 0xFFFFFFFF:
        raise FirmwareError(f"{path}: the checksum does not add up to 0, the file is damaged")
    return Part(Path(path), kind, int.from_bytes(data[4:8], "big"), data[12:16].decode("latin1"),
                data[:HEADER], data[HEADER:])


class Firmware:
    PATTERNS = {"BFS": "*.BFS", "BSS": "*.BSS", "BDS": "*.BDS"}

    def __init__(self, bfs, bss, bds=None):
        self.bfs = read_part(bfs, "BFS")
        self.bss = read_part(bss, "BSS")
        self.bds = read_part(bds, "BDS") if bds else None
        models = {p.model for p in (self.bfs, self.bss, self.bds) if p}
        if models != {MODEL_ESX1}:
            raise FirmwareError(f"not ESX-1 firmware (model ids {sorted(hex(m) for m in models)})")

    @classmethod
    def find(cls, folder=None):
        """The three files in `folder` (or $ESX_FW_DIR), found by their extension."""
        folder = Path(folder or os.environ.get("ESX_FW_DIR") or "")
        if not str(folder) or not folder.is_dir():
            raise FirmwareError("no firmware folder: set ESX_FW_DIR or name the folder")
        found = {}
        for kind in ("BFS", "BSS", "BDS"):
            hits = sorted(p for p in folder.iterdir() if p.suffix.upper() == f".{kind}")
            if len(hits) > 1:
                raise FirmwareError(f"{folder} holds more than one .{kind} file")
            found[kind] = hits[0] if hits else None
        if not found["BFS"] or not found["BSS"]:
            raise FirmwareError(f"{folder} needs a .BFS and a .BSS file")
        return cls(found["BFS"], found["BSS"], found["BDS"])

    OS_SECTOR = 0x0000
    DSP_SECTOR = 0x1000             # byte 0x200000, the table the bootloader copies to 0x0C01FC20

    def os_sectors(self):
        """The OS as the internal NAND holds it from logical sector 0: the content, then the header,
        together 2 MiB (hergeleitet). The bootloader loads 0x1000 sectors to 0x0C080000, finds "BSS" at 0x1E8
        of the last one (0x0C008656) and, after an update, checks that their 32-bit words add up to 0
        (0x0C00808A); both hold only with the header at the end."""
        data = self.bss.payload + self.bss.header
        if len(data) != 0x1000 * 512:
            raise FirmwareError(f"the OS is {len(data)} bytes with its header, not 2 MiB")
        return data

    def dsp_sectors(self):
        """The DSP program as the internal NAND holds it from logical sector 0x1000: the .BDS file as it
        is, header first (hergeleitet: the bootloader reads 0x780 sectors there, finds "BDS" at byte 8 and
        checks the word sum of the whole file, 0x0C0025DC, 0x0C00240A, 0x0C002560)."""
        if self.bds is None:
            raise FirmwareError("no .BDS file")
        data = self.bds.header + self.bds.payload
        if len(data) != 0x780 * 512:
            raise FirmwareError(f"the DSP file is {len(data)} bytes, not 0xF0000")
        return data
