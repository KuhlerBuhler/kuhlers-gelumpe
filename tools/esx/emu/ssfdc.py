# SPDX-License-Identifier: GPL-2.0-only
"""SmartMedia (SSFDC) physical format, as the ESX-1 keeps it on its internal NAND and its card.

A page is 512 data bytes and a 16-byte redundant area; 32 pages make a block, 1024 blocks a zone, of which
1000 hold logical blocks. The redundant area of every page names its logical block and carries the ECC:

    bytes 0-3 reserved (FF)   4 data status (FF)   5 block status (FF = good)
    6-7  block address        8-10 ECC of bytes 256-511   11-12 block address   13-15 ECC of bytes 0-255

The block address is 0001 0LLL LLLL LLLP: the logical block within its zone and an even parity bit. The
block whose address bytes are 0 is the CIS (bootloader 0x0C006BD2). The ECC is the SmartMedia ECC as it
is stored: line parity bits 7-0 first, then 15-8, then the column parity. Korg's page routine
(0x0C0010EC) computes the two line parity bytes the other way round, and its check (0x0C000EE4) compares
them crosswise; test_esx_firmware.py runs that routine against `ecc`.
"""

PAGE = 512
SPARE = 16
RAW = PAGE + SPARE
PAGES = 32                      # per block
ZONE = 1024                     # physical blocks per zone
LOGICAL = 1000                  # logical blocks per zone
CIS = bytes.fromhex("0103d901ff1802df0120")   # what the driver compares (bootloader 0x0C009F60)

# device code -> (bytes, address cycles); the makers the driver knows are 0x98, 0xEC and 0x04
DEVICES = {0xE6: (8 << 20, 3), 0x73: (16 << 20, 3), 0x75: (32 << 20, 3), 0x76: (64 << 20, 4), 0x79: (128 << 20, 4)}


def _parity(x):
    return bin(x).count("1") & 1


_TABLE = []
for _b in range(256):
    _bit = [(_b >> i) & 1 for i in range(8)]
    _cp = (_bit[0] ^ _bit[2] ^ _bit[4] ^ _bit[6], _bit[1] ^ _bit[3] ^ _bit[5] ^ _bit[7],
           _bit[0] ^ _bit[1] ^ _bit[4] ^ _bit[5], _bit[2] ^ _bit[3] ^ _bit[6] ^ _bit[7],
           _bit[0] ^ _bit[1] ^ _bit[2] ^ _bit[3], _bit[4] ^ _bit[5] ^ _bit[6] ^ _bit[7])
    _TABLE.append(sum(c << i for i, c in enumerate(_cp)) | (_parity(_b) << 6))

# The same sums over a whole half page at once (ecc): each byte becomes its parity bit or its six column parity bits,
# 256 of them one big number; the bits of a byte number select the bytes whose line parity sums that bit.
_ODD = bytes(t >> 6 for t in _TABLE)
_COLUMNS = bytes(t & 0x3F for t in _TABLE)
_LINE = [sum(1 << 8 * (255 - i) for i in range(256) if i >> k & 1) for k in range(8)]
_COLUMN = [sum(1 << 8 * i + j for i in range(256)) for j in range(6)]
_SPREAD = [sum((n >> j & 1) << 2 * j for j in range(4)) for n in range(16)]   # 4 bits to the even places of a byte


def ecc(data):
    """The three ECC bytes of 256 data bytes, in the order of the redundant area. The column parity is the sum (xor)
    of _TABLE's column bits over the bytes; line parity bit k is the sum of bit k of the numbers of the bytes with
    odd parity, the even line parity the same over the inverted numbers."""
    if len(data) != 256:
        raise ValueError("the ECC covers 256 bytes")
    odd = int.from_bytes(bytes(data).translate(_ODD), "big")
    lp_odd = 0
    for k, line in enumerate(_LINE):
        lp_odd |= ((odd & line).bit_count() & 1) << k
    lp_even = lp_odd ^ (0xFF if odd.bit_count() & 1 else 0)
    columns = int.from_bytes(bytes(data).translate(_COLUMNS), "big")
    col = 0
    for j, column in enumerate(_COLUMN):
        col |= ((columns & column).bit_count() & 1) << j
    # the line parities interleave: bits 7..4 make the first byte, 3..0 the second
    hi = _SPREAD[lp_odd >> 4] << 1 | _SPREAD[lp_even >> 4]
    lo = _SPREAD[lp_odd & 15] << 1 | _SPREAD[lp_even & 15]
    return bytes([~lo & 0xFF, ~hi & 0xFF, ((~col << 2) | 3) & 0xFF])


def block_address(logical):
    """The two block address bytes of a logical block within its zone."""
    if not 0 <= logical < LOGICAL:
        raise ValueError(f"logical block {logical} is outside a zone")
    field = 0x1000 | logical << 1
    field |= _parity(field)
    return field.to_bytes(2, "big")


def logical_of(field):
    """The logical block a block address field names, or None (unwritten, CIS, bad parity)."""
    if field & 0xF800 != 0x1000 or _parity(field):
        return None
    return (field >> 1) & 0x3FF


def spare(data, field):
    """The redundant area of a written page."""
    return b"\xff" * 6 + field + ecc(data[256:]) + field + ecc(data[:256])


class Image:
    """A NAND as bytes: `blocks` physical blocks of 32 pages of 528 bytes, erased to 0xFF."""

    def __init__(self, device=0x76, data=None):
        if device not in DEVICES:
            raise ValueError(f"unknown SmartMedia device code {device:#04x}")
        self.device = device
        self.size, self.cycles = DEVICES[device]
        self.blocks = self.size // (PAGE * PAGES)
        self.zones = max(1, self.blocks // ZONE)
        raw = self.blocks * PAGES * RAW
        self.raw = bytearray(data) if data is not None else bytearray(b"\xff" * raw)
        if len(self.raw) != raw:
            raise ValueError(f"an image of {device:#04x} is {raw} bytes, not {len(self.raw)}")

    @classmethod
    def load(cls, data):
        """An image from its raw bytes (528 per page, as `raw` holds them); the size names the device."""
        for device, (size, _) in DEVICES.items():
            if len(data) == size // PAGE * RAW:
                return cls(device, data)
        raise ValueError(f"{len(data)} bytes are no SmartMedia image of a known size")

    def page(self, block, page):
        at = (block * PAGES + page) * RAW
        return self.raw[at:at + RAW]

    def touch(self):
        """The chip calls this after it programmed or erased (nand.py); a card the host mirrors into a folder
        (cardstore.CardImage) notes the time there."""

    def program(self, block, page, data, field):
        if len(data) != PAGE:
            raise ValueError("a page is 512 bytes")
        at = (block * PAGES + page) * RAW
        self.raw[at:at + RAW] = bytes(data) + spare(bytes(data), field)

    def format(self):
        """Erased, with the CIS in the first page of block 0 (in both halves, block address 0). How Korg's own
        format fills the rest of that block is not known; the other pages stay erased."""
        self.raw[:] = b"\xff" * len(self.raw)
        self.program(0, 0, (CIS + bytes(256 - len(CIS))) * 2, b"\x00\x00")
        return self

    def physical(self, logical_block):
        """Where a logical block lives in this layout: zone 0 starts after the CIS block."""
        zone, block = divmod(logical_block, LOGICAL)
        if zone >= self.zones:
            raise ValueError(f"logical block {logical_block} is beyond the {self.zones} zones")
        return zone * ZONE + block + (1 if zone == 0 else 0)

    def write(self, sector, data):
        """Logical sectors (512 bytes each) from `sector` on, into the physical block the redundant areas give
        their logical block. A logical block without one gets a free, erased block of its zone (the layout's
        own place first) and is written whole. A driver places blocks freely, so an image it wrote may hold
        another logical block where the layout would put this one."""
        if len(data) % PAGE:
            raise ValueError("whole sectors only")
        table = self.table()
        used = set(table.values())
        for i in range(len(data) // PAGE):
            logical_block, page = divmod(sector + i, PAGES)
            field = block_address(logical_block % LOGICAL)
            block = table.get(logical_block)
            if block is None:
                block = self._free_block(logical_block, used)
                # A block is written whole: the other pages stay empty data, each as `program` writes it.
                empty = b"\xff" * PAGE + spare(b"\xff" * PAGE, field)
                at = block * PAGES * RAW
                self.raw[at:at + PAGES * RAW] = empty * PAGES
                table[logical_block] = block
                used.add(block)
            self.program(block, page, data[i * PAGE:(i + 1) * PAGE], field)

    def _free_block(self, logical_block, used):
        zone = logical_block // LOGICAL
        first, end = zone * ZONE + (1 if zone == 0 else 0), min((zone + 1) * ZONE, self.blocks)
        erased = b"\xff" * (PAGES * RAW)
        for block in [self.physical(logical_block)] + list(range(first, end)):
            at = block * PAGES * RAW
            if block not in used and self.raw[at:at + PAGES * RAW] == erased:
                return block
        raise ValueError(f"no free block in zone {zone} for logical block {logical_block}")

    def read(self, sector, count=1):
        """Logical sectors as a driver finds them: by the block address in the redundant area."""
        table = self.table()
        out = bytearray()
        for s in range(sector, sector + count):
            logical_block, page = divmod(s, PAGES)
            block = table.get(logical_block)
            out += self.page(block, page)[:PAGE] if block is not None else b"\xff" * PAGE
        return bytes(out)

    def table(self):
        """logical block -> physical block, from the redundant areas."""
        table = {}
        for block in range(self.blocks):
            raw = self.page(block, 0)
            if raw[PAGE + 5] != 0xFF:
                continue
            found = logical_of(int.from_bytes(raw[PAGE + 6:PAGE + 8], "big"))
            if found is not None:
                table.setdefault(block // ZONE * LOGICAL + found, block)
        return table
