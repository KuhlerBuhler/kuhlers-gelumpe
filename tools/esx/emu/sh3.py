# SPDX-License-Identifier: GPL-2.0-only
"""The SH-3 core (sh3.c) for Python.

The registers are a ctypes structure over the core's own memory, so reading and writing them costs no
call. Memory the core runs from (flash, SDRAM) is a ctypes buffer the caller maps at a physical address;
every other access goes to `mmio(addr, value, size, write)`, which returns the value of a read, or to the
handler `mmio_map` gave its area.

    core = Core(mmio)
    ram = core.map(0x0C000000, 32 << 20)
    core.mmio_map(0x14000000, AREA, port)         # area 5 to its own handler
    core.reset()
    stop = core.run(1_000_000)
"""

import ctypes
import hashlib
from pathlib import Path

import native

SOURCE = Path(__file__).with_name('sh3.c')

STOP_LIMIT, STOP_SLEEP, STOP_EXIT, STOP_FAULT, STOP_HOST, STOP_DOUBLE = range(6)
STOP_NAMES = {STOP_LIMIT: 'limit', STOP_SLEEP: 'sleep', STOP_EXIT: 'exit', STOP_FAULT: 'fault',
              STOP_HOST: 'host', STOP_DOUBLE: 'double fault'}
STOP_ON_ADDRESS, STOP_ON_ILLEGAL, STOP_ON_TRAPA = 1, 2, 4

EXC_ADDR_READ, EXC_ADDR_WRITE, EXC_TRAPA, EXC_ILLEGAL, EXC_SLOT, EXC_FETCH = 0x0E0, 0x100, 0x160, 0x180, 0x1A0, 0x1000

SR_T, SR_S, SR_IMASK, SR_Q, SR_M = 0x1, 0x2, 0xF0, 0x100, 0x200
SR_BL, SR_RB, SR_MD = 0x10000000, 0x20000000, 0x40000000

REGION_WRITE = 1
TRACE = 256
AREA = 1 << 26                  # an area of the SH-3, 64 MiB: the unit of mmio_map

u32 = ctypes.c_uint32


class State(ctypes.Structure):
    """sh3_state in sh3.c, field by field."""
    _fields_ = [('r', u32 * 16), ('bank', u32 * 8),
                ('sr', u32), ('gbr', u32), ('vbr', u32), ('ssr', u32), ('spc', u32),
                ('mach', u32), ('macl', u32), ('pr', u32), ('pc', u32),
                ('tra', u32), ('expevt', u32), ('intevt', u32),
                ('irq_level', u32), ('irq_intevt', u32), ('sleeping', u32), ('stop', u32), ('stop_on', u32),
                ('fault_code', u32), ('fault_pc', u32), ('fault_addr', u32),
                ('trace_pos', u32), ('pad', u32), ('icount', ctypes.c_uint64), ('trace', u32 * TRACE)]


MMIO = ctypes.CFUNCTYPE(u32, ctypes.c_void_p, u32, u32, u32, u32)

_lib = None


def core_id():
    """The core as the reports name it: 'sh3-' and the start of the SHA-256 of its source, with LF line ends, so a
    checkout with CRLF names the same core."""
    return 'sh3-' + hashlib.sha256(SOURCE.read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:12]


def load():
    """The built core (built on first use)."""
    global _lib
    if _lib is None:
        lib = native.library(SOURCE)
        vp = ctypes.c_void_p
        for name, res, args in (('sh3_new', vp, []), ('sh3_free', None, [vp]), ('sh3_regs', vp, [vp]),
                                ('sh3_state_size', u32, []), ('sh3_reset', None, [vp]),
                                ('sh3_map', ctypes.c_int, [vp, u32, u32, vp, u32]), ('sh3_set_mmio', None, [vp, MMIO, vp]),
                                ('sh3_run', u32, [vp, ctypes.c_uint64]), ('sh3_add_exit', ctypes.c_int, [vp, u32]),
                                ('sh3_clear_exits', None, [vp]), ('sh3_set_sr', None, [vp, u32]),
                                ('sh3_watch', None, [vp, u32, u32, vp, vp]),
                                ('sh3_replay', None, [vp, u32]), ('sh3_replayed', ctypes.c_uint64, [vp])):
            fn = getattr(lib, name)
            fn.restype = res
            fn.argtypes = args
        if lib.sh3_state_size() != ctypes.sizeof(State):
            raise RuntimeError(f'sh3_state is {lib.sh3_state_size()} bytes in C, {ctypes.sizeof(State)} here')
        _lib = lib
    return _lib


def _nothing(addr, value, size, write):
    return 0


class Core:
    """One SH-3. `mmio(addr, value, size, write)` serves every access outside the mapped memory that no handler
    of `mmio_map` serves; `write` is true for a write."""

    def __init__(self, mmio=None):
        self.lib = load()
        self.c = self.lib.sh3_new()
        self.regs = State.from_address(self.lib.sh3_regs(self.c))
        # The handler of each of the 64 areas of the 32-bit address space, by addr >> 26 (mmio_map).
        self.handlers = [mmio or _nothing] * 64
        self.regions = []
        self.watched = (None, None)                # the masks of watch(), kept alive while the core marks them
        self.error = None
        self._callback = MMIO(self._dispatch())
        self.lib.sh3_set_mmio(self.c, self._callback, None)

    def _dispatch(self):
        """The callback the core calls for an access outside its memory: it calls the handler of the address's area
        itself, so the model's handler is the only Python frame below it. An exception is carried out of the C frame and
        raised in run()."""
        handlers = self.handlers

        def mmio(_ctx, addr, value, size, write):
            try:
                result = handlers[addr >> 26](addr, value, size, write)
                return 0 if write or result is None else result & 0xFFFFFFFF
            except BaseException as exc:           # noqa: BLE001: carried out of the C frame, raised in run()
                self.error = exc
                self.regs.stop = STOP_HOST
                return 0
        return mmio

    def mmio_map(self, base, size, handler):
        """Accesses in [base, base + size) go to `handler(addr, value, size, write)` instead of `mmio`, with the
        address as the CPU gave it. As in map(), a `base` below 0x20000000 is physical, reached through P0 to P3;
        from 0xE0000000 on it is P4. Whole areas only (AREA, 64 MiB)."""
        if base % AREA or size % AREA or size <= 0:
            raise ValueError(f'{base:#010x} + {size:#x} is not made of whole areas of 64 MiB')
        if base + size <= 0x20000000:
            starts = range(base, 0xE0000000, 0x20000000)          # P0 (four images), P1, P2, P3
        elif 0xE0000000 <= base and base + size <= 1 << 32:
            starts = (base,)
        else:
            raise ValueError(f'{base:#010x} + {size:#x} is neither physical nor in P4')
        for start in starts:
            for area in range(start >> 26, (start + size) >> 26):
                self.handlers[area] = handler

    def map(self, base, size, writable=True, data=None):
        """Memory at physical `base` (29 bits); the core reads and writes it without a callback. It must not
        overlap memory already mapped. Returns the ctypes buffer, which stays valid while the core lives."""
        buf = (ctypes.c_ubyte * size)()
        if data:
            ctypes.memmove(buf, bytes(data), min(len(data), size))
        status = self.lib.sh3_map(self.c, base, size, buf, REGION_WRITE if writable else 0)
        if status == -2:
            raise ValueError(f'{base:#010x} + {size:#x} overlaps memory already mapped')
        if status < 0:
            raise ValueError('no free memory region in the core')
        self.regions.append((base, size, buf))
        return buf

    def _region(self, addr, n):
        phys = addr & 0x1FFFFFFF
        for base, size, buf in self.regions:
            if base <= phys and phys + n <= base + size:
                return buf, phys - base
        raise ValueError(f'{addr:#010x} is not in mapped memory')

    def read(self, addr, n):
        """Bytes of mapped memory, by any address that maps to it (P0 to P3)."""
        buf, off = self._region(addr, n)
        return bytes(memoryview(buf).cast('B')[off:off + n])

    def write(self, addr, data):
        buf, off = self._region(addr, len(data))
        memoryview(buf).cast('B')[off:off + len(data)] = bytes(data)

    def read32(self, addr):
        return int.from_bytes(self.read(addr, 4), 'big')

    def write32(self, addr, value):
        self.write(addr, (value & 0xFFFFFFFF).to_bytes(4, 'big'))

    def reset(self):
        self.lib.sh3_reset(self.c)

    def set_sr(self, value):
        """SR as LDC writes it: the register banks swap when the selection changes."""
        self.lib.sh3_set_sr(self.c, value)

    def add_exit(self, pc):
        if self.lib.sh3_add_exit(self.c, pc) < 0:
            raise ValueError('too many exit addresses')

    def clear_exits(self):
        self.lib.sh3_clear_exits(self.c)

    def watch(self, base=None, size=0, ran=True, read=True):
        """Marks from now on which bytes of [base, base + size) the CPU runs and reads, by physical address (any
        address of P0 to P3 that maps there). `ran` gets both bytes of every instruction it fetches, a delay slot's
        too. `read` gets every byte a data read of mapped memory takes: a PC-relative literal is one; a fetch, MOVA
        and an access that goes to a handler are not. Returns (ran, read): ctypes buffers of `size` bytes, 0 or
        1, that fill while the core runs, None for one not asked for. watch() without a base switches it off; a
        new call starts new masks. Called from a handler during a run, it marks from the next run (sh3_watch)."""
        if base is None or not (ran or read):
            self.lib.sh3_watch(self.c, 0, 0, None, None)
            self.watched = (None, None)
            return self.watched
        masks = tuple((ctypes.c_ubyte * size)() if want else None for want in (ran, read))
        self.lib.sh3_watch(self.c, base & 0x1FFFFFFF, size, *masks)
        self.watched = masks
        return masks

    def replay(self, on):
        """Whether the core replays the passes of a loop it has seen before (sh3.c, "the passes of a loop"); on from the
        start. It changes no result, only how long a run takes."""
        self.lib.sh3_replay(self.c, bool(on))

    @property
    def replayed(self):
        """How many of the instructions so far (icount) were replayed."""
        return self.lib.sh3_replayed(self.c)

    def run(self, count):
        """Runs up to `count` instructions; returns why it stopped (STOP_*)."""
        stop = self.lib.sh3_run(self.c, count)
        if self.error is not None:
            exc, self.error = self.error, None
            raise exc
        return stop

    def trace(self):
        """The last PCs, oldest first."""
        pos = self.regs.trace_pos
        n = min(pos, TRACE)
        return [self.regs.trace[(pos - n + i) % TRACE] for i in range(n)]

    def close(self):
        if self.c:
            self.lib.sh3_free(self.c)
            self.c = None
            self.regs = None

    def __del__(self):
        try:
            self.close()
        except Exception:                          # noqa: BLE001: interpreter shutdown
            pass
