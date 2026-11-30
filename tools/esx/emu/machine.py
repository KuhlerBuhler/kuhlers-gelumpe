# SPDX-License-Identifier: GPL-2.0-only
"""The ESX-1 board around the SH-3 core: Korg's own bootloader starts from reset and loads the OS.

    python machine.py --fw-dir /path/to/firmware --seconds 3
    python machine.py --nand ~/esx.nand --seconds 6 --keys 0=9,0+11,3 --keys 0.3= --keys 0.5=9,2 --keys 0.8=
                                        (All Init: WRITE + SOLO at power on, then confirm; the image is kept)
    python fat12.py new card.nand ESX0102N.BSS && python machine.py --card card.nand --seconds 6 --keys 0=9,5+10,5 --keys 0.3=
                                        (ND VerUp: the OS from the card into the internal NAND)

What the board connects, as the firmware drives it (derived from the bootloader, docs/esx-emulator.md):

    flash        512 KiB at 0x00000000 (0xA0000000): the bootloader as its update writes it, 0x7BFE0 bytes of
                 content, the file header at 0x7BFE0 (0x0C008318), then 16 KiB not from the file (erased)
    SDRAM        32 MiB at 0x0C000000
    NAND         data port 0xB4000000; port E: CE# of the internal NAND on PE1, of the card on PE3,
                 CLE PE4, ALE PE5, WP# PE6; port F: R/B# PF3 (internal), PF2 (card), PF0 low = a card in the slot
    display      HD44780, D7-D4 on SC3-SC0, RS SC5, R/W SC6, E PE2
    LEDs         13 rows of 8, multiplexed: row r selected by PD3-PD0 = r + 3, its LEDs on PC7-PC0 (0x0C0B3C3A)
    knobs        4 groups of 4 on AN0-AN3, the group selected by PD7 (bit 0) and PD5 (bit 1) (0x0C081442)
    MIDI         SCIF channel 2; the transmitter sends at once, so TXI2 runs while TIE is set
    DMA          4 channels; each frame the OS reads 402 words from the DSP port and sends it 1000 (0x0C088478)
    keys         row select on PJ7-PJ4 (code = bitrev4(row) ^ 1), columns on PG0-PG4 and PG7, low = pressed
    straps       PH4 low (ESX-1, not EMX-1), PG6 high, key row 6 column 0 closed
    DSP          host port 0xA8000000 (data), 0xA8000002 (status); PD6 low = ready; its frame interrupt
                 on IRQ3 (PH3), which sets the flag the audio task waits for (OS 0x0C0B1408)

Modellannahmen: the clocks (bus 45.1584 MHz, CPU twice that, peripheral clock a third, from FRQCR 0x0112
and an assumed 11.2896 MHz crystal times four), one instruction per CPU clock, a NAND that is never busy,
and a DSP mailbox: it takes every word, reads 0 as data and 0x0040 as status (bit 6 "done", bit 2 clear
"no error": the loader 0x0C08819A waits for the one and stops for good on the other), and once PH3 is
switched to IRQ3 it raises IRQ3 every 64 samples at 44.1 kHz (the real period is not known).
"""
import argparse
import os
import sys
import time

import firmware
import lcd as lcd_mod
import nand as nand_mod
import sh3
import sh7709s
import ssfdc

BUS_HZ = 45_158_400
CPU_HZ = 2 * BUS_HZ
PCLK_HZ = CPU_HZ // 3
DSP_FRAME = CPU_HZ * 64 // 44_100           # CPU cycles between two DSP frame interrupts (Modellannahme)
DSP_STATUS = 0x0040
DMA_UNIT = CPU_HZ // 2_000_000              # a DMA unit takes 0.5 us: the DSP's pace is not known (Modellannahme)
UNKNOWN_KEPT = 64                           # unserved bus addresses noted one by one, the rest only counted
SDRAM = 0x0C000000
SDRAM_SIZE = 32 << 20
FLASH_SIZE = 512 << 10
FLASH_CODE = 0x7C000                         # content and header; the bootloader reads its header at 0x7BFE0

ROW_CODE = [((int(f"{r:04b}"[::-1], 2)) ^ 1) for r in range(16)]   # scan row -> code on PJ7-PJ4
CODE_ROW = {code: row for row, code in enumerate(ROW_CODE)}
COLUMN_MASK = {0: 0x01, 1: 0x02, 2: 0x04, 3: 0x08, 4: 0x10, 5: 0x80}
# Row 6, column 0 has no key, and the bootloader starts its factory modes 18 and 19 unless it reads closed
# (0xA00024D6): a fixed contact on a sold unit (hergeleitet). The OS scan ignores that point (0x0C0E0416).
STRAPS = {(6, 0)}
LED_ROWS = 13
LED_FIRST_CODE = 3                          # PD3-PD0 of LED row 0 (table 0x0C00A008: 3 to 15)
LED_DUTY = 0.25                             # lit: on for at least this part of its row's share of the time
KNOB_MID = 0x200                            # a knob nobody set: mid-scale of the 10-bit converter (Modellannahme)


class Machine:
    def __init__(self, fw, internal=None, card=None, keys=(), cpu_hz=CPU_HZ, cpu_per_pclk=CPU_HZ // PCLK_HZ, straps=STRAPS):
        self.fw = fw
        self.cpu_hz = cpu_hz
        self.idle = 0                                 # CPU cycles skipped while the CPU slept
        self.core = sh3.Core(self.mmio)
        self.flash = self.core.map(0x00000000, FLASH_SIZE, writable=False, data=self.flash_image(fw))
        self.sdram = self.core.map(SDRAM, SDRAM_SIZE)
        self._reslice = False
        self.chip = sh7709s.Chip(self.core, cpu_per_pclk, drive=self.drive, changed=self.changed, retime=self.retime,
                                 dma=self.dma_transfer, dma_unit=DMA_UNIT)
        # PHCR after reset: all inputs. The OS clears bits 7-6 to make PH3 its IRQ3 pin (0x0C0B1458), so they
        # were not 00 before (Modellannahme for the other pins).
        self.chip.ports.cr[self.chip.ports.NAMES.index("H")] = 0xAAAA
        self.lcd = lcd_mod.Lcd()
        self.internal = nand_mod.Nand(internal or self.internal_image(fw))
        self.card = nand_mod.Nand(card) if card is not None else None
        self.keys = set(keys)                         # (scan row, column 0-5)
        self.straps = set(straps)                     # matrix points closed on the board
        self.knobs = {}                               # (group, channel) -> 10-bit value; KNOB_MID if not set
        self.dsp_words = 0
        self.dsp_log = []
        self.dsp_frames = 0
        self.next_frame = None                        # CPU cycle of the next IRQ3, once PH3 is IRQ3
        self.unknown = {}                             # external accesses nobody serves: (phys, size, R/W) -> PC
        self.unknown_more = 0                         # accesses beyond the first UNKNOWN_KEPT addresses
        self.screens = []                             # (device time s, line 1, line 2) on every change
        self._shown = None
        self._seen = 0
        self._led_row, self._led_byte, self._led_at = None, 0, 0
        self._led_on = [[0] * 8 for _ in range(LED_ROWS)]  # CPU cycles each LED was driven since leds_since
        self.leds_since = 0
        self.core.reset()
        self.core.regs.stop_on = sh3.STOP_ON_ADDRESS | sh3.STOP_ON_ILLEGAL

    @staticmethod
    def flash_image(fw):
        """The flash as the bootloader's own update leaves it: it copies the file header behind the first
        0x7BFE0 bytes of content and sums 0x7C000 bytes (0x0C008318). What the device keeps in the last 16 KiB
        is not known; here they are erased."""
        image = fw.bfs.payload[:FLASH_CODE - 32] + fw.bfs.header
        return image + b"\xff" * (FLASH_SIZE - len(image))

    @staticmethod
    def internal_image(fw, device=0x76):
        """An internal NAND with the OS from logical sector 0 and the DSP program from 0x1000. The size
        (64 MiB) is a Modellannahme; what lies beyond the DSP program is not known yet."""
        image = ssfdc.Image(device).format()
        image.write(fw.OS_SECTOR, fw.os_sectors())
        if fw.bds is not None:
            image.write(fw.DSP_SECTOR, fw.dsp_sectors())
        return image

    # ---- pins ---------------------------------------------------------------------------------
    def drive(self, port):
        """What the board drives on input pins of `port`; 1 where nothing pulls low."""
        if port == "G":
            code = (self.chip.ports.dr[self.chip.ports.NAMES.index("J")] >> 4) & 0x0F
            row = CODE_ROW[code]
            pressed = 0
            for r, column in self.keys | self.straps:
                if r == row:
                    pressed |= COLUMN_MASK[column]
            return ~pressed & 0xFF                     # PG6 high, PG5 high
        if port == "H":
            return 0xEF                               # PH4 low: an ESX-1
        if port == "D":
            return 0xBF                               # PD6 low: the DSP host port is ready
        if port == "SC":
            return 0xF0 | (self.lcd.bus & 0x0F)
        if port == "F":
            return 0xFE if self.card else 0xFF        # PF0 low: a card in the slot (0x0C00608C); R/B# high
        return 0xFF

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
            pe = ports.level(ports.NAMES.index("E"))
            sc = ports.level(ports.NAMES.index("SC"))
            self.lcd.pins(pe & 0x04, sc & 0x20, sc & 0x40, sc & 0x0F)
            if port == "E":
                self.internal.write_protect = not (pe & 0x40)
                if self.card:
                    self.card.write_protect = not (pe & 0x40)
            if self.lcd.changes != self._seen:
                self._seen = self.lcd.changes
                lines = self.lcd.lines()
                if lines != self._shown:
                    self._shown = lines
                    self.screens.append((self.time(), *lines))

    def _knob_group(self):
        """Puts the knobs of the group that PD7 and PD5 select on AN0-AN3."""
        ports = self.chip.ports
        pd = ports.level(ports.NAMES.index("D"))
        group = (pd >> 7 & 1) | (pd >> 5 & 1) << 1
        for channel in range(4):
            self.chip.analog[channel] = self.knobs.get((group, channel), KNOB_MID) & 0x3FF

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
        row = (ports.level(ports.NAMES.index("D")) & 0x0F) - LED_FIRST_CODE
        self._led_row = row if 0 <= row < LED_ROWS else None
        self._led_byte = ports.level(ports.NAMES.index("C"))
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

    def selected(self):
        """The NAND chips whose CE# is low, and CLE and ALE."""
        pe = self.chip.ports.level(self.chip.ports.NAMES.index("E"))
        chips = []
        if not pe & 0x02:
            chips.append(self.internal)
        if not pe & 0x08 and self.card:
            chips.append(self.card)
        return chips, bool(pe & 0x10), bool(pe & 0x20)

    # ---- the bus ------------------------------------------------------------------------------
    def mmio(self, addr, value, size, write):
        if addr >= 0xE0000000:
            if 0xF0000000 <= addr < 0xF8000000:        # cache and TLB arrays: nothing to keep
                return 0
            self.chip.now = self.cycles()              # a timer read sees the cycle of this very instruction
            return self.chip.write(addr, value, size) if write else self.chip.read(addr, size)
        phys = addr & 0x1FFFFFFF
        if 0x04000000 <= phys < 0x08000000:            # area 1: on-chip I/O through P2
            self.chip.now = self.cycles()
            return self.chip.write(0xA0000000 | phys, value, size) if write else self.chip.read(0xA0000000 | phys, size)
        if 0x14000000 <= phys < 0x18000000:            # area 5: the NAND data port
            chips, cle, ale = self.selected()
            if write:
                for chip in chips:
                    (chip.command if cle else chip.address if ale else chip.write)(value & 0xFF)
                return None
            return chips[0].read() if chips else 0xFF
        if 0x08000000 <= phys < 0x0C000000:            # area 2: the DSP host port
            return self.dsp(phys & 0xFF, value, write)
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
        ports = self.chip.ports
        irq3 = (ports.cr[ports.NAMES.index("H")] >> 6) & 3 == 0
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

    # ---- time ---------------------------------------------------------------------------------
    def cycles(self):
        """Device time in CPU cycles: one per instruction, plus the cycles the CPU slept through."""
        return self.core.regs.icount + self.idle

    def time(self):
        """Device time in seconds."""
        return self.cycles() / self.cpu_hz

    def run(self, seconds, wall=None):
        """Runs for `seconds` of device time; returns the reason the core last stopped. The time is whole
        CPU cycles and every interrupt is raised at its exact cycle, so splitting a run (an exit address, a
        call in between) changes nothing of what the firmware sees."""
        end = self.cycles() + int(seconds * self.cpu_hz)
        started = time.monotonic()
        while self.cycles() < end:
            now = self.cycles()
            self.chip.advance(now)
            events = [e for e in (self.chip.next_event(now), self.frame_due(now)) if e is not None]
            horizon = min([end] + events)
            stop = self.core.run(max(1, horizon - now))
            if stop == sh3.STOP_HOST and self._reslice:
                self._reslice = False                 # plan the next slice with the new events
                continue
            if stop == sh3.STOP_SLEEP:
                self.idle += max(0, horizon - self.cycles())
            elif stop in (sh3.STOP_FAULT, sh3.STOP_DOUBLE, sh3.STOP_EXIT, sh3.STOP_HOST):
                self.chip.advance(self.cycles())
                return stop
            if wall and time.monotonic() - started > wall:
                break
        self.chip.advance(self.cycles())
        return sh3.STOP_LIMIT

    def report(self):
        r = self.core.regs
        return {"time_s": round(self.time(), 6), "pc": f"{r.pc:#010x}", "instructions": r.icount,
                "screens": self.screens[-40:], "unknown_chip": {f"{a:#010x}/{s}{w}": f"{pc:#010x}" for (a, s, w), pc in self.chip.unknown.items()},
                "unknown_bus": {f"{a:#010x}/{s}{w}": f"{pc:#010x}" for (a, s, w), pc in self.unknown.items()},
                "unknown_bus_more": self.unknown_more,
                "dsp_words": self.dsp_words, "nand_writes": len(self.internal.log), "midi_out": bytes(self.chip.tx).hex(),
                "leds": sorted(self.leds(reset=False))}


def load_image(path):
    with open(path, "rb") as f:
        return ssfdc.Image.load(f.read())


def save_image(path, image):
    with open(path + ".tmp", "wb") as f:
        f.write(image.raw)
    os.replace(path + ".tmp", path)


def parse_keys(spec):
    """'T=R,C+R,C' -> (T, {(R, C), ...}): from T seconds on exactly these keys are held. 'T=' releases all."""
    when, _, keys = spec.partition("=")
    held = set()
    for key in filter(None, keys.split("+")):
        row, column = (int(x) for x in key.split(","))
        if not (0 <= row < 16 and column in COLUMN_MASK):
            raise ValueError(f"no key at row {row}, column {column}")
        held.add((row, column))
    return float(when), held


def parse_knob(spec):
    """'T=GROUP,CHANNEL,VALUE' -> (T, (group, channel), value): from T seconds on that knob stands at VALUE."""
    when, _, rest = spec.partition("=")
    group, channel, value = (int(x, 0) for x in rest.split(","))
    if not (0 <= group < 4 and 0 <= channel < 4 and 0 <= value < 1024):
        raise ValueError(f"no knob {group},{channel} or no 10-bit value {value}")
    return float(when), (group, channel), value


def parse_midi(spec):
    """'T=FA F8' -> (T, b'\\xfa\\xf8'): at T seconds these bytes arrive on MIDI in."""
    when, _, data = spec.partition("=")
    return float(when), bytes.fromhex(data)


def run_keys(m, seconds, schedule, knobs=(), midi=()):
    """Runs `seconds` of device time and changes the held keys at the times of `schedule` [(T, keys)], the
    knobs at the times of `knobs` [(T, (group, channel), value)] and feeds MIDI in at the times of `midi`
    [(T, bytes)]."""
    end = m.time() + seconds
    events = [(when, 0, keys) for when, keys in schedule] + [(when, 1, (knob, value)) for when, knob, value in knobs]
    events += [(when, 2, data) for when, data in midi]
    for when, kind, what in sorted(events, key=lambda e: (e[0], e[1])):
        if when > m.time():
            stop = m.run(min(when, end) - m.time())
            if stop != sh3.STOP_LIMIT or when >= end:
                return stop
        if kind == 0:
            m.keys = set(what)
        elif kind == 1:
            m.knobs[what[0]] = what[1]
        else:
            m.chip.receive(what)
    return m.run(max(0.0, end - m.time()))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Start Korg's ESX-1 firmware in the emulator.")
    ap.add_argument("--fw-dir", help="folder with the .BFS, .BSS and .BDS files (default $ESX_FW_DIR)")
    ap.add_argument("--seconds", type=float, default=3.0, help="device time to run")
    ap.add_argument("--nand", help="raw image of the internal NAND: read if the file exists, else made from the "
                                   "firmware, and written back after the run. It holds the firmware: keep it out of the repo")
    ap.add_argument("--card", help="raw image of a SmartMedia card in the slot (fat12.py makes one), written back "
                                   "after the run")
    ap.add_argument("--keys", action="append", default=[], metavar="T=ROW,COL[+ROW,COL]",
                    help="from T seconds on hold these keys (scan row, column 0-5); 'T=' releases them. Repeatable")
    ap.add_argument("--knob", action="append", default=[], metavar="T=GROUP,CHANNEL,VALUE",
                    help="from T seconds on this knob (group 0-3, channel 0-3) stands at VALUE (0-1023). Repeatable")
    ap.add_argument("--midi", action="append", default=[], metavar="T=HEX",
                    help="at T seconds these bytes arrive on MIDI in, e.g. 2.5=FA. Repeatable")
    args = ap.parse_args(argv)
    schedule = [parse_keys(s) for s in args.keys]
    knobs = [parse_knob(s) for s in args.knob]
    midi = [parse_midi(s) for s in args.midi]
    internal = load_image(args.nand) if args.nand and os.path.exists(args.nand) else None
    card = load_image(args.card) if args.card else None
    m = Machine(firmware.Firmware.find(args.fw_dir), internal=internal, card=card)
    stop = run_keys(m, args.seconds, schedule, knobs, midi)
    if args.nand:
        save_image(args.nand, m.internal.image)
    if args.card:
        save_image(args.card, m.card.image)
    r = m.report()
    for t, a, b in r["screens"]:
        print(f"{t:9.4f} s  |{a:<8}|{b:<6}|")
    print(f"stop: {sh3.STOP_NAMES[stop]} at {r['pc']} after {r['instructions']} instructions, {r['time_s']} s")
    if stop == sh3.STOP_FAULT:
        print(f"fault {m.core.regs.fault_code:#x} at {m.core.regs.fault_addr:#x}")
    print("on-chip registers without a model:", ", ".join(r["unknown_chip"]) or "none")
    more = f" and {r['unknown_bus_more']} accesses more" if r["unknown_bus_more"] else ""
    print("bus addresses nobody serves:", (", ".join(r["unknown_bus"]) or "none") + more)
    print(f"DSP words written: {r['dsp_words']}, NAND programs and erases: {r['nand_writes']}")
    print("LEDs lit (row, bit):", " ".join(f"{a},{b}" for a, b in r["leds"]) or "none")
    print(f"MIDI out: {len(m.chip.tx)} bytes" + (f", first {bytes(m.chip.tx[:16]).hex(' ')}" if m.chip.tx else ""))
    return 0 if stop != sh3.STOP_FAULT else 1


if __name__ == "__main__":
    sys.exit(main())
