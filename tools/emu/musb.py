# SPDX-License-Identifier: GPL-2.0-only
"""USB0 of the AM1802 as a USB-MIDI device, and the computer at the other end of the cable.

The chip's USB0 is a Mentor MUSBMHDRC core behind TI's wrapper (base 0x01E00000). The firmware runs it in
PDR mode: the wrapper collects the core's interrupts in INTSRCR and raises AINTC channel 58. Firmware 2.02 and
Hacktribe drive it as a High Speed device with a 64-byte EP0 and a 512-byte bulk pair on endpoint 1 (OUT into
the device, IN to the computer), single buffered (docs/hintergrund/usb.md).

Modelled from what the firmware's own driver does with the hardware (read in the Hacktribe image, see
docs/hintergrund/usb.md):
- wrapper interrupt registers (source, set, clear, mask, masked, end of interrupt),
- core registers, the INDEX window, EP0 CSR0 and the TXCSR/RXCSR of endpoint 1 with AUTOSET and AUTOCLEAR,
- the FIFOs as byte queues, read and written in any width.

The computer is a USB host that enumerates the device like Linux does and then exchanges USB-MIDI event
packets (USB-MIDI 1.0, cable 0) on endpoint 1. It is one transaction at a time on the bus, each taking its wire
time at 480 Mbit/s. A transaction the device does not take (NAK: no packet ready, or the last one not read
yet) is tried again in the next microframe after the firmware changed something. Those two timings are derived
from the USB 2.0 specification, not measured on a device.

The model is plain data (no generators or callbacks), so it goes into Machine.snapshot() as it is.
"""

BASE = 0x01E00000
SIZE = 0x1000
IRQ = 58                     # AINTC channel of USB0

# wrapper
CTRLR, INTSRCR, INTSETR, INTCLRR = 0x04, 0x20, 0x24, 0x28
INTMSKR, INTMSKSETR, INTMSKCLRR, INTMASKEDR, EOIR = 0x2C, 0x30, 0x34, 0x38, 0x3C
# core
FADDR, POWER, INDEX, DEVCTL = 0x400, 0x401, 0x40E, 0x460
FIFO0 = 0x420
INTRTXE = 0x406
TXFIFOSZ, RXFIFOSZ, TXFIFOADDR, RXFIFOADDR = 0x462, 0x463, 0x464, 0x466   # of the endpoint in INDEX
FIFO_RAM = 4096              # TI SPRUFM9H 2.6; the first 64 bytes are endpoint 0's
EP_REGS = 0x500              # 0x10 per endpoint; the INDEX window at 0x410 shows the selected one
CSR0_REG, TXCSR1, RXCSR1 = EP_REGS + 2, EP_REGS + 0x12, EP_REGS + 0x16
HSEN, HSMODE, SOFTCONN = 0x20, 0x10, 0x40

# CSR0 (peripheral)
RXPKTRDY0, TXPKTRDY0, SENTSTALL0, DATAEND, SETUPEND, SENDSTALL0 = 0x01, 0x02, 0x04, 0x08, 0x10, 0x20
SERVICEDRXPKTRDY, SERVICEDSETUPEND, FLUSHFIFO0 = 0x40, 0x80, 0x100
# TXCSR / RXCSR (peripheral)
TXPKTRDY, FIFONOTEMPTY, UNDERRUN, TXFLUSH, TXSENDSTALL, TXSENTSTALL, TXCLRDATATOG = 1, 2, 4, 8, 0x10, 0x20, 0x40
AUTOSET = 0x8000
TXMODE = 0x2000
RXPKTRDY, OVERRUN, RXFLUSH, RXSENDSTALL, RXSENTSTALL, RXCLRDATATOG = 1, 4, 0x10, 0x20, 0x40, 0x80
AUTOCLEAR = 0x8000

# INTSRCR bits: TX endpoints 0-4, RX endpoints 8-12, core USB interrupts (INTRUSB) from 16
SRC_EP0, SRC_TX1, SRC_TX2, SRC_RX1, SRC_RESET = 1 << 0, 1 << 1, 1 << 2, 1 << 9, 1 << (16 + 2)

EP0_MAX = 64
MICROFRAME_NS = 125_000
ATTACH_NS = 100_000_000      # the host waits 100 ms after it sees the device connect before it resets the bus (USB 2.0, 7.1.7.3)
RESET_NS = 60_000_000        # bus reset (Linux: 50 ms) and the 10 ms reset recovery before the first request
SET_ADDRESS_NS = 2_000_000   # SetAddress recovery (USB 2.0, 9.2.6.3)
# The host's driver sends the next request of the enumeration after it has seen the last one end: taken as the
# next microframe (an estimate, not measured).

# USB-MIDI 1.0: bytes per event by code index number (CIN), 0 for the reserved ones
CIN_SIZE = (0, 0, 2, 3, 3, 1, 2, 3, 3, 3, 3, 3, 2, 2, 3, 1)


def wire_ns(n):
    """Device ns of one High Speed transaction carrying n data bytes: token, data and handshake with their
    sync fields and gaps, taken as 20 bytes besides the data, at 480 Mbit/s."""
    return (n + 20) * 50 // 3


def midi_events(data):
    """USB-MIDI event packets (cable 0) for a stream of complete MIDI messages."""
    out = bytearray()
    i, data = 0, bytes(data)
    while i < len(data):
        b = data[i]
        if b == 0xF0:
            end = data.index(0xF7, i) + 1
            msg = data[i:end]
            for at in range(0, len(msg), 3):
                part = msg[at:at + 3]
                cin = 4 if at + 3 < len(msg) else 4 + len(part)
                out += bytes([cin]) + part + bytes(3 - len(part))
            i = end
        elif b >= 0xF8 or b == 0xF6:
            out += bytes([0x0F if b >= 0xF8 else 0x05, b, 0, 0])
            i += 1
        elif b in (0xF1, 0xF3):
            out += bytes([0x02]) + data[i:i + 2] + b"\0"
            i += 2
        elif b == 0xF2:
            out += bytes([0x03]) + data[i:i + 3]
            i += 3
        elif 0x80 <= b < 0xF0:
            n = 2 if b >> 4 in (0xC, 0xD) else 3
            out += bytes([b >> 4]) + data[i:i + n] + bytes(3 - n)
            i += n
        else:
            raise ValueError(f"no complete MIDI message at byte {i} (0x{b:02x})")
    return bytes(out)


def midi_bytes(events):
    """The MIDI bytes in a run of USB-MIDI event packets."""
    out = bytearray()
    for at in range(0, len(events) - 3, 4):
        out += events[at + 1:at + 1 + CIN_SIZE[events[at] & 0xF]]
    return bytes(out)


def descriptors(config):
    """Where each descriptor of a configuration starts."""
    at = 0
    while config and at + 1 < len(config) and config[at]:
        yield at
        at += config[at]


class MUSB:
    """USB0 and the host. Machine routes the register block here and calls service() and irq() between slices."""

    def __init__(self):
        self.mem = bytearray(SIZE)       # plain registers as written
        self.csr0 = 0
        self.txcsr = [0] * 5             # TXCSR of endpoints 1-4 (index 0 unused)
        self.rxcsr = [0] * 5
        self.rx = [bytearray() for _ in range(5)]   # packet from the host, not read yet
        self.rx_count = [0] * 5          # size of that packet (COUNT0 / RXCOUNT)
        self.rx_read = [0] * 5           # bytes of it the firmware has read
        self.tx = [bytearray() for _ in range(5)]   # bytes the firmware put into the FIFO
        # From here an IN token of the configured host finds no packet and sets UNDERRUN. The host asks every microframe
        # while it has nothing, so the bit is set again one microframe after the firmware cleared it. The firmware relies
        # on it: a class that gave up sending (no host took its packets) starts again when it sees UNDERRUN.
        self.underrun_at = [float("inf")] * 5
        self.src = self.msk = 0
        self.eoi_wait = False            # the wrapper raised the line and waits for EOIR
        self.hs = False                  # HSMODE: the reset ended in High Speed
        # the host
        self.connected = False           # a computer is there: the cable was in at least once
        self.unplugged = False           # the cable is out again
        self.phase = "detached"          # detached, attach (reset at timer_at), reset (first request at timer_at), enumerate, configured
        self.timer_at = float("inf")
        self.flight = None               # [kind, done_at]: the transaction on the bus
        self.bus_free = 0
        self.ready_at = float("inf")     # the host tries again from here; inf: it was turned away and waits for the device
        self.wake = float("inf")         # device ns service() has something to do
        self.control = []                # requests to send: [setup, wanted]
        self.ctl = None                  # the request on its way: {"setup", "want", "stage", "data"}
        self.requests = []               # every finished request: (setup, data, stalled)
        self.device_desc = self.config_desc = None
        self.out = bytearray()           # USB-MIDI events waiting to go to the device
        self.received = bytearray()      # USB-MIDI events the device sent
        self.packets_out = self.packets_in = 0
        # endpoint 2 IN, only with the firmware's USB AUDIO (tools/patch/script_usb_audio.s)
        self.fifo_place = {}             # (endpoint, register) -> value, as written through INDEX
        self.queue2 = []                 # packets handed over with TXPKTRDY, not fetched yet: two with double buffering
        self.reads_sound = False         # a program on the computer reads endpoint 2
        self.sound = bytearray()         # what it read
        self.marks = []                  # its short packets: (bytes of sound in front, the packet)
        self.sound_next = False          # its turn on the bus: MIDI and sound take turns
        self.faults = []                 # what a real controller or host would not get along with

    # ---- the cable -----------------------------------------------------------
    def connect(self, now):
        self.connected, self.unplugged = True, False
        self._attach(now)

    def disconnect(self):
        """The cable comes out. The controller keeps its registers and the packets nobody fetched until the next bus reset."""
        packets, waiting = list(self.queue2), bytes(self.tx[2])
        self._detach()
        self.unplugged = True
        self.queue2, self.tx[2] = packets, bytearray(waiting)
        self.out.clear()

    def send(self, events, now):
        self.out += events
        self.kick(now)

    def read_sound(self, on, now):
        self.reads_sound = on
        self.kick(now)

    def request(self, setup, want, now):
        """One more control request of the configured host; its end is in `requests`."""
        self.control.append([bytes(setup), want])
        self.kick(now)

    def _attach(self, now):
        if self.connected and not self.unplugged and self.phase == "detached" and self.mem[POWER] & SOFTCONN:
            self.phase, self.timer_at = "attach", now + ATTACH_NS
            self.wake = min(self.wake, self.timer_at)

    def _detach(self):
        self.phase, self.timer_at, self.flight, self.ctl = "detached", float("inf"), None, None
        self.control.clear()
        self.ready_at = float("inf")
        self.underrun_at = [float("inf")] * 5
        self.queue2.clear()
        self.tx[2].clear()

    # ---- interrupt -----------------------------------------------------------
    def irq(self):
        """True once per raise of the wrapper's line: something unmasked is pending and the last one was ended (EOIR)."""
        if self.src & self.msk and not self.eoi_wait:
            self.eoi_wait = True
            return True
        return False

    # ---- registers -------------------------------------------------------------
    def _ep_reg(self, off):
        """The register an offset stands for: the INDEX window maps to the selected endpoint's block."""
        if 0x410 <= off < 0x420:
            return EP_REGS + 0x10 * (self.mem[INDEX] & 0xF) + off - 0x410
        return off

    def _txcsr(self, ep, now):
        if not self.txcsr[ep] & TXPKTRDY and now >= self.underrun_at[ep]:
            self.txcsr[ep] |= UNDERRUN
        return self.txcsr[ep]

    def _byte(self, off, now):
        off = self._ep_reg(off)
        if EP_REGS <= off < EP_REGS + 0x50:
            ep, reg = divmod(off - EP_REGS, 0x10)
            if reg in (2, 3):
                v = self.csr0 if ep == 0 else self._txcsr(ep, now) | (FIFONOTEMPTY if self.tx[ep] else 0)
                return (v >> 8 * (reg - 2)) & 0xFF
            if reg in (6, 7) and ep:
                return (self.rxcsr[ep] >> 8 * (reg - 6)) & 0xFF
            if reg in (8, 9):
                return (self.rx_count[ep] >> 8 * (reg - 8)) & 0xFF
        if off == POWER:
            return (self.mem[POWER] & ~HSMODE | (HSMODE if self.hs else 0)) & 0xFF
        if off == DEVCTL:
            return self.mem[DEVCTL] | 1                 # B-device with a session: the cable brings VBUS
        if 0x402 <= off < 0x406 or off == 0x40A:         # INTRTX/INTRRX/INTRUSB: in PDR mode the wrapper takes them
            return 0
        return self.mem[off]

    def read(self, off, size, now):
        # The registers show the bus as it is at this instruction, not as of the last slice: a packet the host finished
        # a moment ago is already in INTSRCR. Else the driver's ISR, which reads INTMASKEDR and then clears every bit
        # with INTCLRR, would wipe one that only showed up in between and lose its interrupt.
        if now >= self.wake:
            self.service(now)
        if off == CTRLR: return int.from_bytes(self.mem[off:off + 4], "little") & ~1    # the reset bit clears itself
        if off == INTSRCR: return self.src
        if off == INTMSKR: return self.msk
        if off == INTMASKEDR: return self.src & self.msk
        if FIFO0 <= off < FIFO0 + 0x14:
            return self._fifo_read((off - FIFO0) // 4, size, now)
        return sum(self._byte(off + i, now) << 8 * i for i in range(size))

    def write(self, off, value, size, now):
        if now >= self.wake:
            self.service(now)
        if off == INTSETR: self.src |= value; self.wake = now
        elif off == INTCLRR: self.src &= ~value
        elif off == INTMSKSETR: self.msk |= value; self.wake = now
        elif off == INTMSKCLRR: self.msk &= ~value
        elif off == EOIR: self.eoi_wait = False; self.wake = now
        elif off == CTRLR:
            self.mem[off:off + 4] = (value & ~1).to_bytes(4, "little")
            if value & 1:
                self._reset_module()
        elif FIFO0 <= off < FIFO0 + 0x14:
            self._fifo_write((off - FIFO0) // 4, value, size, now)
        else:
            regs = {}
            for i in range(size):
                o = self._ep_reg(off + i)
                b = (value >> 8 * i) & 0xFF
                if EP_REGS <= o < EP_REGS + 0x50 and (o - EP_REGS) % 0x10 in (2, 3, 6, 7):
                    reg = o & ~1
                    regs.setdefault(reg, [self._byte(reg, now), self._byte(reg + 1, now)])[o & 1] = b
                else:
                    self.mem[o] = b
                    if TXFIFOSZ <= o < RXFIFOADDR + 2:
                        self.fifo_place[self.mem[INDEX] & 0xF, o] = b
                    if o == POWER:
                        if b & SOFTCONN:
                            self._attach(now)
                        elif self.phase != "detached":
                            self._detach()
            for reg, (lo, hi) in regs.items():
                ep, kind = divmod(reg - EP_REGS, 0x10)
                v = lo | hi << 8
                if ep == 0: self._csr0_write(v)
                elif kind == 2: self._txcsr_write(ep, v, now)
                else: self._rxcsr_write(ep, v)
                self.kick(now)

    def _reset_module(self):
        held = (self.connected, self.unplugged, self.requests, self.received, self.out, self.reads_sound, self.sound, self.marks)
        self.__init__()
        self.connected, self.unplugged, self.requests, self.received, self.out, self.reads_sound, self.sound, self.marks = held

    def _csr0_write(self, v):
        c = self.csr0
        if v & SERVICEDRXPKTRDY:
            c &= ~RXPKTRDY0
            self.rx[0].clear()
        if v & SERVICEDSETUPEND: c &= ~SETUPEND
        if v & FLUSHFIFO0: self.tx[0].clear()
        c |= v & (TXPKTRDY0 | DATAEND | SENDSTALL0)
        if not v & SENTSTALL0: c &= ~SENTSTALL0
        self.csr0 = c

    def _txcsr_write(self, ep, v, now):
        c = (self._txcsr(ep, now) & 0xFF) | (v & 0xFF00)
        c |= v & TXPKTRDY
        if v & TXFLUSH:
            self.tx[ep].clear()
            c &= ~TXPKTRDY
        c = c & ~TXSENDSTALL | (v & TXSENDSTALL)
        if not v & TXSENTSTALL: c &= ~TXSENTSTALL
        if not v & UNDERRUN and c & UNDERRUN:
            c &= ~UNDERRUN
            if self.underrun_at[ep] < float("inf"):
                self.underrun_at[ep] = (now // MICROFRAME_NS + 1) * MICROFRAME_NS
        self.txcsr[ep] = c & ~(TXFLUSH | TXCLRDATATOG | FIFONOTEMPTY)
        if ep == 2:
            if v & TXFLUSH and self.queue2:
                self.queue2.pop(0)
            if self.txcsr[2] & TXPKTRDY and len(self.queue2) < self._buffers2():
                self._load2()

    def _buffers2(self):
        return 2 if self.fifo_place.get((2, TXFIFOSZ), 0) & 0x10 else 1

    def _load2(self):
        """Endpoint 2's packet goes from the firmware's side to the bus side. With a second buffer free, TXPKTRDY clears at once
        and the interrupt comes (TI SPRUFM9H, 2.7.1.2.1)."""
        self.queue2.append(bytes(self.tx[2]))
        self.tx[2].clear()
        if len(self.queue2) < self._buffers2():
            self._sent2()

    def _sent2(self):
        self.txcsr[2] &= ~TXPKTRDY
        if self.mem[INTRTXE] & 4:
            self.src |= SRC_TX2

    def _fifo_ranges(self):
        """(name, start, end) in the FIFO RAM of what the firmware set up: endpoint 0, and per endpoint out and in."""
        out = [("ep0", 0, EP0_MAX)]
        for ep in range(1, 5):
            for name, size_at, at in ((f"in{ep}", TXFIFOSZ, TXFIFOADDR), (f"out{ep}", RXFIFOSZ, RXFIFOADDR)):
                if (ep, size_at) in self.fifo_place:
                    size = self.fifo_place[ep, size_at]
                    start = 8 * (self.fifo_place.get((ep, at), 0) | self.fifo_place.get((ep, at + 1), 0) << 8)
                    out.append((name, start, start + (8 << (size & 0xF)) * (2 if size & 0x10 else 1)))
        return out

    def _check2(self):
        """Why endpoint 2 would not send on the chip, noted once each in `faults`."""
        maxp, ranges = self._maxp(2, 0), self._fifo_ranges()
        mine = next((r for r in ranges if r[0] == "in2"), None)
        want = next((int.from_bytes(self.config_desc[i + 4:i + 6], "little") for i in descriptors(self.config_desc)
                     if self.config_desc[i + 1] == 5 and self.config_desc[i + 2] == 0x82), 0)
        found = []
        if mine is None or mine[2] - mine[1] < maxp:
            found.append("in2 has no room in the FIFO RAM")
        elif mine[2] > FIFO_RAM or any(r is not mine and r[1] < mine[2] and mine[1] < r[2] for r in ranges):
            found.append("in2 shares FIFO RAM with another endpoint")
        if maxp != want:
            found.append(f"in2: TXMAXP {maxp}, descriptor {want}")
        if not self.txcsr[2] & TXMODE:
            found.append("in2 is not set to transmit")
        self.faults += [f for f in found if f not in self.faults]
        return not found

    def _rxcsr_write(self, ep, v):
        c = (self.rxcsr[ep] & 0xFF) | (v & 0xFF00)
        if not v & RXPKTRDY or v & RXFLUSH:
            if c & RXPKTRDY:
                self.rx[ep].clear()
            c &= ~RXPKTRDY
        c = c & ~RXSENDSTALL | (v & RXSENDSTALL)
        if not v & RXSENTSTALL: c &= ~RXSENTSTALL
        if not v & OVERRUN: c &= ~OVERRUN
        self.rxcsr[ep] = c & ~(RXFLUSH | RXCLRDATATOG)

    def _maxp(self, ep, reg):
        at = EP_REGS + 0x10 * ep + reg
        return int.from_bytes(self.mem[at:at + 2], "little") & 0x7FF

    def _fifo_read(self, ep, size, now):
        buf, at = self.rx[ep], self.rx_read[ep]
        part = buf[at:at + size]
        self.rx_read[ep] = at + size
        if ep and self.rxcsr[ep] & AUTOCLEAR and self.rxcsr[ep] & RXPKTRDY and self.rx_read[ep] >= self._maxp(ep, 4) > 0:
            self.rxcsr[ep] &= ~RXPKTRDY
            buf.clear()
            self.kick(now)
        return int.from_bytes(part + bytes(size - len(part)), "little")

    def _fifo_write(self, ep, value, size, now):
        if ep == 2 and self.txcsr[2] & TXPKTRDY and "in2: FIFO written with no buffer free" not in self.faults:
            self.faults.append("in2: FIFO written with no buffer free")
        self.tx[ep] += value.to_bytes(size, "little")
        if ep and self.txcsr[ep] & AUTOSET and len(self.tx[ep]) >= self._maxp(ep, 0) > 0:
            self.txcsr[ep] |= TXPKTRDY
            self.kick(now)

    # ---- the host ----------------------------------------------------------------
    def kick(self, now):
        """The firmware changed something the host may be waiting for. A host that was turned away tries again in
        the next microframe."""
        if not self.connected or self.phase == "detached":
            return
        if self.ready_at == float("inf"):
            self.ready_at = -(-now // MICROFRAME_NS) * MICROFRAME_NS
        self.wake = min(self.wake, max(self.ready_at, self.bus_free))

    def service(self, now):
        """Everything the host does up to device time `now`. Sets `wake`."""
        while True:
            if self.flight is not None:
                kind, done = self.flight
                if done > now:
                    break
                self.flight = None
                self._complete(kind, done)
                continue
            if self.timer_at <= now:
                at, self.timer_at = self.timer_at, float("inf")
                self._timer(at)
                continue
            # The host decides on the device's state as it is now: a transaction does not start in the past.
            start = max(self.ready_at, self.bus_free, now)
            if start > now or start >= self.timer_at:
                break
            job = self._pick()
            if job is None:
                self.ready_at = float("inf")
                break
            kind, n = job
            self.flight = [kind, start + wire_ns(n)]
            self.bus_free = self.flight[1]
        nxt = [self.timer_at]
        if self.flight is not None:
            nxt.append(self.flight[1])
        elif max(self.ready_at, self.bus_free) < self.timer_at:
            nxt.append(max(self.ready_at, self.bus_free))
        self.wake = min(nxt)

    def _timer(self, at):
        if self.phase == "attach":                       # bus reset
            self.hs = bool(self.mem[POWER] & HSEN)
            self.mem[FADDR] = 0
            self.src |= SRC_RESET
            # The controller flushes the FIFOs and clears INDEX and every control and status register, the packet sizes too
            # (TI SPRUFM9H, 2.7.1, Reset Signaling): until the driver sets the endpoints up again they read 0.
            self.mem[INDEX] = 0
            self.mem[EP_REGS + 0x10:EP_REGS + 0x50] = bytes(0x40)
            self.txcsr, self.rxcsr = [0] * 5, [0] * 5
            for fifo in (*self.tx, *self.rx):
                fifo.clear()
            self.queue2.clear()
            self.phase, self.timer_at = "reset", at + RESET_NS
        elif self.phase == "reset":
            self.phase = "enumerate"
            self.control = [[bytes.fromhex("8006000100004000"), 64], [bytes.fromhex("0005010000000000"), 0]]
        self.ready_at = min(self.ready_at, at)

    def _pick(self):
        if self.ctl is None and self.control:
            setup, want = self.control.pop(0)
            self.ctl = {"setup": setup, "want": want, "stage": "setup", "data": bytearray()}
        if self.ctl is not None:
            stage, c = self.ctl["stage"], self.csr0
            if stage == "setup":
                return "setup", 8
            if stage == "status_out":
                return "status_out", 0
            if c & SENDSTALL0:
                return "stall", 0
            if stage == "in" and c & TXPKTRDY0:
                return "in0", len(self.tx[0])
            if stage == "status_in" and not c & RXPKTRDY0 and c & DATAEND:
                return "status_in", 0
            return None
        if self.phase != "configured":
            return None
        sound = self.reads_sound and self.queue2 and not self.txcsr[2] & TXSENDSTALL and self._check2()
        if sound and self.sound_next:
            return "in2", len(self.queue2[0])
        if self.txcsr[1] & TXPKTRDY and not self.txcsr[1] & TXSENDSTALL:
            return "in1", len(self.tx[1])
        if self.out and not self.rxcsr[1] & (RXPKTRDY | RXSENDSTALL):
            return "out1", min(self._maxp(1, 4) or 512, len(self.out))
        if sound:
            return "in2", len(self.queue2[0])
        return None

    def _complete(self, kind, t):
        ctl = self.ctl
        self.sound_next = kind in ("in1", "out1")
        if kind == "setup":
            self.rx[0][:] = ctl["setup"]
            self.rx_count[0], self.rx_read[0] = 8, 0
            self.csr0 |= RXPKTRDY0
            self.src |= SRC_EP0
            ctl["stage"] = "in" if ctl["setup"][0] & 0x80 and ctl["want"] else "status_in"
        elif kind == "in0":
            packet = bytes(self.tx[0])
            self.tx[0].clear()
            ctl["data"] += packet
            self.csr0 &= ~TXPKTRDY0
            if self.csr0 & DATAEND:
                ctl["stage"] = "status_out"          # the interrupt comes when the status stage is done
            else:
                self.src |= SRC_EP0
                if len(packet) < EP0_MAX or len(ctl["data"]) >= ctl["want"]:
                    ctl["stage"] = "status_out"
        elif kind in ("status_out", "status_in"):
            self.csr0 &= ~DATAEND
            self.src |= SRC_EP0
            self._finished(False, t)
        elif kind == "stall":
            self.csr0 = self.csr0 & ~SENDSTALL0 | SENTSTALL0
            self.src |= SRC_EP0
            self._finished(True, t)
        elif kind == "in1":
            self.received += self.tx[1]
            self.tx[1].clear()
            self.txcsr[1] &= ~TXPKTRDY
            self.underrun_at[1] = (t // MICROFRAME_NS + 1) * MICROFRAME_NS
            self.src |= SRC_TX1
            self.packets_in += 1
        elif kind == "in2" and self.queue2:
            packet = self.queue2.pop(0)
            if len(packet) % 64:
                self.marks.append((len(self.sound), bytes(packet)))
            else:
                self.sound += packet
            self._sent2()
        elif kind == "out1":
            n = min(self._maxp(1, 4) or 512, len(self.out))
            self.rx[1][:] = self.out[:n]
            del self.out[:n]
            self.rx_count[1], self.rx_read[1] = n, 0
            self.rxcsr[1] |= RXPKTRDY
            self.src |= SRC_RX1
            self.packets_out += 1

    def _finished(self, stalled, t):
        """A control request is done: the next steps of the enumeration, as Linux makes them."""
        ctl, self.ctl = self.ctl, None
        setup, data = ctl["setup"], bytes(ctl["data"])
        self.requests.append((setup, data, stalled))
        self.ready_at = (t // MICROFRAME_NS + 1) * MICROFRAME_NS
        req, value = setup[1], int.from_bytes(setup[2:4], "little")
        if stalled:
            return
        if req == 0x05:                                  # SET_ADDRESS
            self.timer_at = t + SET_ADDRESS_NS
            self.control += [[bytes.fromhex("8006000100001200"), 18], [bytes.fromhex("8006000200000900"), 9]]
        elif req == 0x06 and value == 0x0100 and len(data) == 18:
            self.device_desc = data
        elif req == 0x06 and value == 0x0200 and len(data) == 9:
            total = int.from_bytes(data[2:4], "little")
            self.control.append([bytes.fromhex("800600020000") + total.to_bytes(2, "little"), total])
        elif req == 0x06 and value == 0x0200:
            self.config_desc = data
            strings = [bytes.fromhex("80060003000000ff")]   # language IDs, then the device's strings
            for i in (self.device_desc[15], self.device_desc[14], self.device_desc[16]) if self.device_desc else ():
                if i:
                    strings.append(bytes([0x80, 0x06, i, 0x03, 0x09, 0x04, 0xFF, 0x00]))
            self.control += [[s, 255] for s in strings]
            self.control.append([bytes([0x00, 0x09, data[5], 0, 0, 0, 0, 0]), 0])
        elif req == 0x09:                                # SET_CONFIGURATION
            self.phase = "configured"
            self.underrun_at[1] = (t // MICROFRAME_NS + 1) * MICROFRAME_NS
