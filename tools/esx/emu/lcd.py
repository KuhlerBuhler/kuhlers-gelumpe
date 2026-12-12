# SPDX-License-Identifier: GPL-2.0-only
"""An HD44780-compatible character display on four data lines, driven pin by pin.

The board calls `pins(e, rs, rw, data)` whenever a line may have changed; a falling edge of E latches a
nibble (write) and a rising edge puts one on the bus (read, `bus`). After power-on the controller takes
whole commands from the upper four lines until a function set switches it to four bits; from then on
nibbles pair up, high first. Reads answer the busy flag (never set) and the address counter, or data.

The ESX-1 shows two lines: positions 0-7 are DDRAM 0x00-0x07, 8-13 are 0x40-0x45 (bootloader
0x0C002B00). `lines()` gives them as text: the character ROM's printable range as ASCII, the eight
custom characters (CGRAM) as their code in braces unless `glyphs` names them.
"""


class Lcd:
    WIDTH = (8, 6)

    def __init__(self):
        self.ddram = bytearray(b" " * 0x80)
        self.cgram = bytearray(64)
        self.ac = 0
        self.cg = False              # the address counter points into CGRAM
        self.increment = True
        self.shift = False
        self.on = False
        self.four_bit = False
        self.half = None             # the high nibble of a byte in four-bit mode
        self.read_half = 0
        self.e = 0
        self.bus = 0x0F              # what the display drives on D7-D4 during a read
        self.changes = 0             # bumped on every change of what is shown

    # ---- pins ----------------------------------------------------------------------------------
    def pins(self, e, rs, rw, data):
        e = 1 if e else 0
        if e and not self.e and rw:                  # rising edge, read: put the next nibble on the bus
            byte = (self.ac & 0x7F) if not rs else self._read_data(peek=True)
            self.bus = (byte >> 4) & 0x0F if self.read_half == 0 else byte & 0x0F
        if self.e and not e:                         # falling edge
            if rw:
                if self.four_bit:
                    if self.read_half == 1 and rs:
                        self._read_data(peek=False)
                    self.read_half ^= 1
            else:
                self._nibble(rs, data & 0x0F)
        self.e = e

    def _nibble(self, rs, nibble):
        if not self.four_bit:
            byte = nibble << 4                       # eight-bit mode with D3-D0 not connected
            self._byte(rs, byte)
            return
        if self.half is None:
            self.half = nibble
            return
        byte, self.half = self.half << 4 | nibble, None
        self._byte(rs, byte)

    # ---- the controller ------------------------------------------------------------------------
    def _byte(self, rs, b):
        self.read_half = 0
        if rs:
            self._write_data(b)
        elif b & 0x80:
            self.ac, self.cg = b & 0x7F, False
        elif b & 0x40:
            self.ac, self.cg = b & 0x3F, True
        elif b & 0x20:
            self.four_bit = not (b & 0x10)
            self.half = None
        elif b & 0x10:
            pass                                     # cursor or display shift: the ESX never shifts
        elif b & 0x08:
            on = bool(b & 0x04)
            if on != self.on:
                self.on = on
                self.changes += 1
        elif b & 0x04:
            self.increment, self.shift = bool(b & 0x02), bool(b & 0x01)
        elif b & 0x02:
            self.ac, self.cg = 0, False
        elif b & 0x01:
            self.ddram[:] = b" " * 0x80
            self.ac, self.cg, self.increment = 0, False, True
            self.changes += 1

    def _step(self):
        self.ac = (self.ac + (1 if self.increment else -1)) & (0x3F if self.cg else 0x7F)

    def _write_data(self, b):
        if self.cg:
            self.cgram[self.ac & 0x3F] = b & 0x1F
        else:
            self.ddram[self.ac & 0x7F] = b
        self._step()
        self.changes += 1

    def _read_data(self, peek):
        b = self.cgram[self.ac & 0x3F] if self.cg else self.ddram[self.ac & 0x7F]
        if not peek:
            self._step()
        return b

    # ---- what is shown -------------------------------------------------------------------------
    def codes(self):
        """The character codes of the two lines."""
        return bytes(self.ddram[0x00:0x08]), bytes(self.ddram[0x40:0x46])

    def glyph(self, code):
        """A custom character (0-7, 8-15 mirror them) as eight rows of five dots."""
        rows = self.cgram[(code & 7) * 8:(code & 7) * 8 + 8]
        return ["".join("#" if r >> (4 - x) & 1 else "." for x in range(5)) for r in rows]

    def lines(self, glyphs=None):
        """The two lines as text. `glyphs` maps a custom character's five-by-eight rows to a letter."""
        glyphs = glyphs or {}

        def char(c):
            if c < 0x10:
                return glyphs.get(tuple(self.glyph(c)), "{%d}" % (c & 7))
            return chr(c) if 0x20 <= c < 0x7E and c != 0x5C else "?"
        return tuple("".join(char(c) for c in line) for line in self.codes())
