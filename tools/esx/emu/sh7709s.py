# SPDX-License-Identifier: GPL-2.0-only
"""The on-chip peripherals of the SH7709S that the ESX-1 firmware uses, without anything of the board.

Modelled: the I/O ports (direction per pin, a callback for what the board drives), the interrupt controller
(INTC and INTC2 with INTEVT2, priorities from IPRA to IPRE), the three timers (TMU), the FIFO serial port
SCIF (MIDI on the ESX-1), the A/D converter, the clock and watchdog registers. Every other on-chip register
behaves like memory, and the first access to each is noted in `unknown` with the PC.

Addresses are as the CPU sees them: P4 (0xFFFFxxxx) and area 1 through P2 (0xA4000000).
"""

import collections

# ---- interrupt sources: name -> (INTEVT2 code, priority register, bit of its 4-bit field) -------------
SOURCES = {
    "TUNI0": (0x400, "IPRA", 12), "TUNI1": (0x420, "IPRA", 8), "TUNI2": (0x440, "IPRA", 4),
    "IRQ0": (0x600, "IPRC", 0), "IRQ1": (0x620, "IPRC", 4), "IRQ2": (0x640, "IPRC", 8), "IRQ3": (0x660, "IPRC", 12),
    "IRQ4": (0x680, "IPRD", 0), "IRQ5": (0x6A0, "IPRD", 4),
    "DEI0": (0x800, "IPRE", 12), "DEI1": (0x820, "IPRE", 12), "DEI2": (0x840, "IPRE", 12), "DEI3": (0x860, "IPRE", 12),
    "ERI2": (0x900, "IPRE", 4), "RXI2": (0x920, "IPRE", 4), "BRI2": (0x940, "IPRE", 4), "TXI2": (0x960, "IPRE", 4),
    "ADI": (0x980, "IPRE", 0),
}
PORTS = "ABCDEFGHJKL"           # then SC: control at 0xA4000100 + 2i, data at 0xA4000120 + 2i


class Dma:
    """One DMA channel: SAR, DAR, DMATCR, CHCR, and the CPU cycle its running transfer ends."""

    def __init__(self):
        self.sar = self.dar = self.tcr = self.chcr = 0
        self.due = None


def output_mask(cr):
    """The pins a control register value makes outputs (01)."""
    return sum(1 << pin for pin in range(8) if (cr >> (2 * pin)) & 3 == 1)


class Ports:
    """Twelve 8-bit ports. Per pin two bits of the control register: 00 other function, 01 output,
    10 and 11 input. A read gives the latch on output pins and `drive(port)` on the others. Which pins are
    outputs is kept per control register write (`control`)."""

    NAMES = list(PORTS) + ["SC"]

    def __init__(self, drive=None, changed=None):
        self.cr = [0] * 12
        self.dr = [0] * 12
        self.out = [0] * 12                            # output_mask(cr), set with every write of cr
        self.drive = drive or (lambda port: 0xFF)      # the board: levels on pins it drives
        self.changed = changed or (lambda port: None)  # the board: called after a write to a port

    def control(self, i, value):
        """Sets a control register, without telling the board (the board's own set-up)."""
        self.cr[i] = value & 0xFFFF
        self.out[i] = output_mask(self.cr[i])

    def level(self, i):
        out = self.out[i]
        return (self.dr[i] & out) | (self.drive(self.NAMES[i]) & ~out & 0xFF)

    def read(self, offset, size):
        if offset < 0x20:
            return self.cr[offset >> 1]
        return self.level((offset - 0x20) >> 1)

    def write(self, offset, value, size):
        if offset < 0x20:
            self.control(offset >> 1, value)
            self.changed(self.NAMES[offset >> 1])
        else:
            self.dr[(offset - 0x20) >> 1] = value & 0xFF
            self.changed(self.NAMES[(offset - 0x20) >> 1])


class Timer:
    """One TMU channel: counts down at its rate, reloads from TCOR on underflow and sets UNF."""

    def __init__(self):
        self.tcor = self.tcnt = 0xFFFFFFFF
        self.tcr = 0
        self.running = False
        self.at = 0                                   # CPU cycle of the last count step
        self.per = 0                                  # Chip.period of this timer, set with every write of TCR


class Chip:
    """Time is counted in whole CPU cycles (`now`, set by the board), so where a run is split never moves an
    interrupt. `cpu_per_pclk` is the CPU clock over the peripheral clock (4 with FRQCR 0x0112)."""

    def __init__(self, core, cpu_per_pclk=4, drive=None, changed=None, retime=None, dma=None, dma_unit=48):
        self.core = core
        self.cpu_per_pclk = cpu_per_pclk
        self.retime = retime or (lambda: None)       # the board: a timer write may move the next event
        # The board moves the data of a DMA transfer: dma(src, dst, unit, count, src_step, dst_step).
        self.dma_move = dma or (lambda *transfer: None)
        self.dma_unit = dma_unit                      # CPU cycles per unit of a transfer (Modellannahme)
        self.dma = [Dma() for _ in range(4)]
        self.dmaor = 0
        self.now = 0                                  # CPU cycles, set by the board
        self.ports = Ports(drive, changed)
        self.store = {}
        self.unknown = collections.OrderedDict()      # (addr, size, 'R'/'W') -> PC of the first access
        self.ipr = {"IPRA": 0, "IPRB": 0, "IPRC": 0, "IPRD": 0, "IPRE": 0}
        self.pending = set()
        self.intevt2 = 0
        self.irr0 = 0
        self.timers = [Timer() for _ in range(3)]
        for t in self.timers:
            t.per = self.period(t)
        self.tstr = 0
        self.scif = {"SCSMR": 0, "SCBRR": 0xFF, "SCSCR": 0, "SCFCR": 0}
        self.tx = []                                  # bytes sent on SCIF (MIDI out)
        self.rx = collections.deque()                 # bytes to receive (MIDI in)
        self.adc = {"ADCSR": 0, "ADCR": 0}
        self.analog = [0x200] * 4                     # 10-bit values of AN0-AN3, mid-scale
        self.adc_data = [0] * 4

    # ---- interrupts ---------------------------------------------------------------------------
    def priority(self, name):
        _, reg, shift = SOURCES[name]
        return (self.ipr[reg] >> shift) & 0xF

    def raise_(self, name):
        self.pending.add(name)
        self.update_irq()

    def clear(self, name):
        self.pending.discard(name)
        self.update_irq()

    def update_irq(self):
        best, level = None, 0
        for name in self.pending:
            p = self.priority(name)
            if p > level or (p == level and best and SOURCES[name][0] < SOURCES[best][0]):
                best, level = name, p
        regs = self.core.regs
        if best is None:
            regs.irq_level = 0
        else:
            regs.irq_level, regs.irq_intevt = level, SOURCES[best][0]
            self.intevt2 = SOURCES[best][0]

    # ---- timers -------------------------------------------------------------------------------
    def period(self, t):
        """CPU cycles per count step of a timer, 0 for the RTC and external clocks (kept in `t.per`)."""
        div = {0: 4, 1: 16, 2: 64, 3: 256}.get(t.tcr & 7)
        return self.cpu_per_pclk * div if div else 0

    def advance(self, now):
        """Bring the counters to CPU cycle `now`; underflows set UNF and raise TUNIn, finished DMA transfers
        set TE and raise DEIn."""
        self.now = now
        self._dma_finish(now)
        for i, t in enumerate(self.timers):
            per = t.per
            if not t.running or not per:
                t.at = now
                continue
            steps = (now - t.at) // per
            if steps <= 0:
                continue
            t.at += steps * per
            if steps <= t.tcnt:
                t.tcnt -= steps
                continue
            steps -= t.tcnt + 1                       # down to zero, then one more step underflows
            t.tcnt = t.tcor - (steps % (t.tcor + 1))
            t.tcr |= 0x100
            if t.tcr & 0x20:
                self.raise_(f"TUNI{i}")

    def next_event(self, now):
        """CPU cycle of the next timer underflow that raises an interrupt or of the next DMA end, or None."""
        best = None
        for t in self.timers:
            per = t.per
            if t.running and per and t.tcr & 0x20:
                at = max(now + 1, t.at + (t.tcnt + 1) * per)
                best = at if best is None else min(best, at)
        for d in self.dma:
            if d.due is not None:
                at = max(now + 1, d.due)
                best = at if best is None else min(best, at)
        return best

    # ---- DMA controller -------------------------------------------------------------------------
    def _dma_read(self, addr):
        if addr == 0xA4000060:
            return self.dmaor
        i, reg = divmod(addr - 0xA4000020, 0x10)
        d = self.dma[i]
        return (d.sar, d.dar, d.tcr, d.chcr)[reg // 4]

    def _dma_write(self, addr, value):
        if addr == 0xA4000060:
            self.dmaor = (value & ~6) | (self.dmaor & value & 6)       # AE and NMIF clear when written 0
        else:
            i, reg = divmod(addr - 0xA4000020, 0x10)
            d = self.dma[i]
            if reg == 0:
                d.sar = value & 0xFFFFFFFF
            elif reg == 4:
                d.dar = value & 0xFFFFFFFF
            elif reg == 8:
                d.tcr = value & 0xFFFFFF
            else:
                d.chcr = (value & ~2) | (d.chcr & value & 2)          # TE clears when written 0
                if not d.chcr & 2:
                    self.pending.discard(f"DEI{i}")
                    self.update_irq()
        first = self._dma_next()
        for d in self.dma:
            if d.chcr & 1 and self.dmaor & 1 and not d.chcr & 2 and not self.dmaor & 6:
                if d.due is None:                     # starts now; the whole transfer takes unit time each
                    d.due = self.now + (d.tcr or 1 << 24) * self.dma_unit
            else:
                d.due = None
        due = self._dma_next()
        if due is not None and (first is None or due < first):
            # A transfer now ends before every one that was running: the board's slice may end too late. A transfer
            # that stopped only leaves the slice ending at its old end, where nothing happens.
            self.retime()

    def _dma_next(self):
        """CPU cycle the first running transfer ends, or None."""
        dues = [d.due for d in self.dma if d.due is not None]
        return min(dues) if dues else None

    def _dma_finish(self, now):
        for i, d in enumerate(self.dma):
            if d.due is None or d.due > now:
                continue
            unit = (1, 2, 4, 16)[(d.chcr >> 3) & 3]
            count = d.tcr or 1 << 24
            step = lambda mode: (0, unit, -unit, 0)[mode]
            src_step, dst_step = step((d.chcr >> 12) & 3), step((d.chcr >> 14) & 3)
            self.dma_move(d.sar, d.dar, unit, count, src_step, dst_step)
            d.sar = (d.sar + src_step * count) & 0xFFFFFFFF
            d.dar = (d.dar + dst_step * count) & 0xFFFFFFFF
            d.tcr, d.due = 0, None
            d.chcr |= 2                               # TE
            if d.chcr & 4:                            # IE
                self.raise_(f"DEI{i}")

    # ---- register access ----------------------------------------------------------------------
    def read(self, addr, size):
        if 0xA4000000 <= addr < 0xA4000020:
            return self._intc2_read(addr, size)
        if 0xA4000020 <= addr < 0xA4000064:
            return self._dma_read(addr)
        if 0xA4000080 <= addr < 0xA4000094:
            return self._adc_read(addr, size)
        if 0xA4000100 <= addr < 0xA4000138:
            return self.ports.read(addr - 0xA4000100, size)
        if 0xA4000150 <= addr < 0xA4000160:
            return self._scif_read(addr)
        if 0xFFFFFE90 <= addr < 0xFFFFFEB8:
            return self._tmu_read(addr)
        if addr in (0xFFFFFEE2, 0xFFFFFEE4):
            return self.ipr["IPRA" if addr == 0xFFFFFEE2 else "IPRB"]
        if addr in (0xFFFFFF84, 0xFFFFFF86):           # WTCNT and WTCSR read as bytes
            return self.store.get(addr, 0) & 0xFF
        return self._plain(addr, size, None)

    def write(self, addr, value, size):
        if 0xA4000000 <= addr < 0xA4000020:
            return self._intc2_write(addr, value)
        if 0xA4000020 <= addr < 0xA4000064:
            return self._dma_write(addr, value)
        if 0xA4000080 <= addr < 0xA4000094:
            return self._adc_write(addr, value)
        if 0xA4000100 <= addr < 0xA4000138:
            return self.ports.write(addr - 0xA4000100, value, size)
        if 0xA4000150 <= addr < 0xA4000160:
            return self._scif_write(addr, value)
        if 0xFFFFFE90 <= addr < 0xFFFFFEB8:
            return self._tmu_write(addr, value)
        if addr in (0xFFFFFEE2, 0xFFFFFEE4):
            self.ipr["IPRA" if addr == 0xFFFFFEE2 else "IPRB"] = value & 0xFFFF
            return self.update_irq()
        if addr in (0xFFFFFF84, 0xFFFFFF86):           # 16-bit writes with the key 0x5A or 0xA5 in the upper byte
            if (value >> 8) in (0x5A, 0xA5):
                self.store[addr] = value & 0xFF
            return None
        return self._plain(addr, size, value)

    def _plain(self, addr, size, value):
        key = (addr, size, "R" if value is None else "W")
        if key not in self.unknown:
            self.unknown[key] = self.core.regs.pc
        if value is None:
            return self.store.get(addr, 0)
        self.store[addr] = value
        return None

    def _intc2_read(self, addr, size):
        if addr == 0xA4000000:
            return self.intevt2
        if addr == 0xA4000004:
            return self.irr0
        return {0xA4000016: self.ipr["IPRC"], 0xA4000018: self.ipr["IPRD"], 0xA400001A: self.ipr["IPRE"]}.get(
            addr, self.store.get(addr, 0))

    def _intc2_write(self, addr, value):
        if addr == 0xA4000004:                        # IRR0: writing 0 clears a request flag
            self.irr0 &= value
            for n in range(6):
                if not self.irr0 & (1 << n):
                    self.pending.discard(f"IRQ{n}")
            return self.update_irq()
        reg = {0xA4000016: "IPRC", 0xA4000018: "IPRD", 0xA400001A: "IPRE"}.get(addr)
        if reg:
            self.ipr[reg] = value & 0xFFFF
            return self.update_irq()
        self.store[addr] = value
        return None

    def irq(self, n):
        """An IRQn pin request (the board decides when): sets its IRR0 flag and raises it."""
        self.irr0 |= 1 << n
        self.raise_(f"IRQ{n}")

    def _tmu_read(self, addr):
        if addr == 0xFFFFFE90:
            return self.store.get(addr, 0)
        if addr == 0xFFFFFE92:
            return self.tstr
        i, reg = divmod(addr - 0xFFFFFE94, 12)
        self.advance(self.now)
        t = self.timers[i]
        return (t.tcor, t.tcnt, t.tcr)[reg // 4]

    def _tmu_write(self, addr, value):
        self.advance(self.now)
        self._tmu_set(addr, value)
        self.retime()                                 # the next underflow may now come sooner

    def _tmu_set(self, addr, value):
        if addr == 0xFFFFFE90:
            self.store[addr] = value
            return
        if addr == 0xFFFFFE92:
            self.tstr = value & 7
            for i, t in enumerate(self.timers):
                start = bool(value & (1 << i))
                if start and not t.running:
                    t.at = self.now
                t.running = start
            return
        i, reg = divmod(addr - 0xFFFFFE94, 12)
        t = self.timers[i]
        if reg == 0:
            t.tcor = value & 0xFFFFFFFF
        elif reg == 4:
            t.tcnt, t.at = value & 0xFFFFFFFF, self.now
        else:
            t.tcr = value & 0xFFFF
            t.per = self.period(t)
            if not t.tcr & 0x100:
                self.pending.discard(f"TUNI{i}")
            elif t.tcr & 0x20:
                self.pending.add(f"TUNI{i}")
            self.update_irq()

    def _scif_read(self, addr):
        if addr == 0xA4000158:                        # SCSSR2: transmit empty and done, data ready when there is some
            return 0x0060 | (0x0002 if self.rx else 0)
        if addr == 0xA400015A:
            value = self.rx.popleft() if self.rx else 0
            if not self.rx:
                self.clear("RXI2")
            return value
        if addr == 0xA400015E:                        # SCFDR2: transmit count 0, receive count
            return min(len(self.rx), 16)
        name = {0xA4000150: "SCSMR", 0xA4000152: "SCBRR", 0xA4000154: "SCSCR", 0xA400015C: "SCFCR"}.get(addr)
        return self.scif.get(name, 0)

    def _scif_write(self, addr, value):
        if addr == 0xA4000156:
            self.tx.append(value & 0xFF)
            return
        name = {0xA4000150: "SCSMR", 0xA4000152: "SCBRR", 0xA4000154: "SCSCR", 0xA400015C: "SCFCR"}.get(addr)
        if name:
            self.scif[name] = value
        if addr == 0xA4000154:
            if value & 0x40 and self.rx:
                self.raise_("RXI2")
            # The transmitter sends at once, so its FIFO is always empty (TDFE): with TIE set, TXI2 is requested
            # until the handler has nothing left to send and clears TIE (the OS's MIDI out, 0x0C0B428E).
            if value & 0x80:
                self.raise_("TXI2")
            else:
                self.clear("TXI2")

    def receive(self, data):
        """Bytes arriving on the SCIF receive line (MIDI in)."""
        self.rx.extend(data)
        if self.scif["SCSCR"] & 0x40:
            self.raise_("RXI2")

    def _adc_read(self, addr, size=1):
        if addr == 0xA4000090:
            return self.adc["ADCSR"]
        if addr == 0xA4000092:
            return self.adc["ADCR"]
        channel, low = divmod(addr - 0xA4000080, 4)
        value = self.adc_data[channel]
        high, low_byte = value >> 2, (value << 6) & 0xC0
        if low:
            return low_byte
        # The OS reads ADDRxH as a word and keeps its upper byte (0x0C0814D8), so a word read gives H in the
        # upper byte; L in the lower one is a Modellannahme.
        return (high << 8) | low_byte if size == 2 else high

    def _adc_write(self, addr, value):
        if addr == 0xA4000092:
            self.adc["ADCR"] = value
            return
        if addr != 0xA4000090:
            return
        csr = value & 0x7F | (self.adc["ADCSR"] & value & 0x80)   # ADF clears when written 0 after a read
        if csr & 0x20:                                # ADST: convert at once, all four channels
            self.adc_data = [v & 0x3FF for v in self.analog]
            csr = (csr & ~0x20) | 0x80
            if csr & 0x40:
                self.raise_("ADI")
        self.adc["ADCSR"] = csr
