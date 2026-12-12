# SPDX-License-Identifier: GPL-2.0-only
"""How long code that runs in the emulator takes on the device.

The ARM runs at 300 MHz (PLL0 24 MHz x 25 / 2, read on the device): one cycle is `CYCLE_NS`. Measured on the own device
(docs/messungen/2026-10-16-emulator-timing.md, `tools/device/timing_probe.py`; docs/emulator.md, Gerätetakt):

- A plain ALU instruction takes one cycle, a taken branch three: the timing_probe loop of three ALU instructions and a
  taken branch runs at 20.15 ns a round, 4 x 3.33 + 6.67 = 20.0.
- A dependent multiply costs 6.7 ns more.
- Reading memory costs more per byte the less the data cache helps: 0.91 ns/B when it hits, 7.09 ns/B when it misses on
  every line (a streaming read over more than the cache holds), 12.76 ns/B uncached. Derived from the same loops with
  the cycle base above.

`Pace` applies those surcharges while the emulator runs (machine.Machine.run_slice): once per slice it looks at
the code where the CPU stopped and gives the device nanoseconds per instruction for the next slice. See its docstring for
how and for what it assumes. `estimate_device_ns` is the same arithmetic for a stretch counted by hand.

`CacheSample` (cache_sample.c) replaces Pace where a C compiler is there: it follows every block for taken branches and
the instruction cache, and the data side in short windows (see its docstring).
"""
import ctypes
import hashlib
import zlib
from pathlib import Path

import native_build

CYCLE_NS = 10 / 3               # 300 MHz
TAKEN_BRANCH_EXTRA_NS = 2 * CYCLE_NS    # a taken branch takes three cycles
MUL_EXTRA_NS = 6.7              # per dependent multiply, on top of its cycle
READ_HIT_EXTRA_NS_PER_BYTE = 0.91
READ_STREAM_EXTRA_NS_PER_BYTE = 7.09
READ_UNCACHED_EXTRA_NS_PER_BYTE = 12.76
UNKNOWN_BRANCH_TAKEN = 0.5      # a conditional branch forwards is taken this often (model assumption)

# Peripheral accesses are uncached and wait for their bus. Reads measured on the device (EXEC micro benchmarks, 25.11.2026):
# Timer 178, GPIO 197, AINTC 88, EMIFA CS2 (the DSP's host port) 217 ns. Writes go through the write buffer: 25 ns measured
# for GPIO; on EMIFA a write holds the bus for setup 1, strobe 3 and hold 1 cycles at 100 MHz (the CS2 register read on the
# device), 50 ns, derived. Other peripheral reads are taken as GPIO's (model assumption).
PERIPH_READ_NS = ((0x01C20000, 0x01C22000, 178), (0x01F0C000, 0x01F0E000, 178), (0x01E26000, 0x01E27000, 197),
                  (0xFFFEE000, 0xFFFF0000, 88), (0x60000000, 0x70000000, 217))
OTHER_PERIPH_READ_NS = 197
PERIPH_WRITE_NS = 25
EMIFA_WRITE_NS = 50
EMIFA = (0x60000000, 0x70000000)


def periph_read_ns(a):
    """Device ns a read of the peripheral register at `a` takes."""
    for lo, hi, ns in PERIPH_READ_NS:
        if lo <= a < hi:
            return ns
    return OTHER_PERIPH_READ_NS


def periph_write_ns(a):
    """Device ns a write to the peripheral register at `a` holds the CPU."""
    return EMIFA_WRITE_NS if EMIFA[0] <= a < EMIFA[1] else PERIPH_WRITE_NS


# Model assumptions (Modellannahme in docs/emulator.md), not measured:
DCACHE_BYTES = 16 * 1024        # AM1808 data sheet: 16 KiB data cache. Measured only: 4 KiB hit, 256 KiB missed
UNCACHED = (0xC4000000, 0xC8000000)   # the uncached view of the SDRAM (timing_probe.py ALIAS)
RAM = (0xC0000000, 0xC8000000)  # reads elsewhere (registers, the vector page) get no surcharge
WALK_GAP_NS = 1_000_000         # two samples of one loop at most this far apart belong to the same walk (a slice of
                                # SLICE instructions takes up to about 0.7 ms at the uncached rate)
SCAN = 64                       # instructions looked at ahead of the sampled one
LOOP_BACK = 1024                # a backward branch at most this many bytes back closes a loop around the sample


def estimate_device_ns(insns, taken_branches=0, mul_insns=0, read_hit_bytes=0, read_stream_bytes=0, read_uncached_bytes=0):
    """Device nanoseconds for a stretch of `insns` instructions, given what it did besides plain one-cycle instructions:
    taken branches, dependent multiplies, bytes read from data that was in the cache, bytes streamed from RAM, bytes read
    through the uncached alias (0xC4000000)."""
    return (insns * CYCLE_NS + taken_branches * TAKEN_BRANCH_EXTRA_NS + mul_insns * MUL_EXTRA_NS
            + read_hit_bytes * READ_HIT_EXTRA_NS_PER_BYTE + read_stream_bytes * READ_STREAM_EXTRA_NS_PER_BYTE
            + read_uncached_bytes * READ_UNCACHED_EXTRA_NS_PER_BYTE)


# ---- ARM decoding, only as far as the cost needs it ------------------------------------------------------------------
END, LOOP_END = "end", "loop"


def decode(w, at):
    """What one ARM instruction at `at` costs and how it ends a block:
    (multiplies, read: (base register, bytes, writes the base back) or None, flow) with flow None (falls through),
    ("loop", target) for a plain branch backwards, ("fwd", target) for a conditional branch forwards, END otherwise
    (call, return, jump, load or write of pc)."""
    cond = w >> 28
    if cond == 0xF:
        return 0, None, (END if (w >> 25) & 7 == 0b101 else None)       # blx imm ends; pld and friends do not
    op = (w >> 25) & 7
    if op == 0b101:                                                     # b, bl
        if w & (1 << 24):
            return 0, None, END
        off = w & 0xFFFFFF
        target = (at + 8 + ((off - (1 << 24) if off & 0x800000 else off) << 2)) & 0xFFFFFFFF
        if target <= at:
            return 0, None, (LOOP_END, target)
        return 0, None, (("fwd", target) if cond != 0xE else END)
    if w & 0x0FFFFFD0 == 0x012FFF10:                                    # bx, blx reg
        return 0, None, END
    if op <= 1 and w & 0x0F0000F0 == 0x00000090:                         # mul, mla, umull, smull, umlal, smlal
        return 1, None, None
    if op == 0b000 and w & 0x90 == 0x90 and (w >> 5) & 3:                # ldrh, ldrsb, ldrsh, ldrd, strh, strd
        sh, load, p, wb = (w >> 5) & 3, w & (1 << 20), w & (1 << 24), w & (1 << 21)
        rn = (w >> 16) & 15
        if load:
            return 0, (rn, 1 if sh == 2 else 2, not p or bool(wb)), None
        if sh == 2:                                                     # ldrd
            return 0, (rn, 8, not p or bool(wb)), None
        return 0, None, None
    if (w >> 26) & 3 == 1:                                              # ldr, ldrb, str, strb
        if (w >> 25) & 1 and w & 0x10:
            return 0, None, None                                        # media instructions, not on this core
        load, rd, rn = w & (1 << 20), (w >> 12) & 15, (w >> 16) & 15
        if not load:
            return 0, None, None
        read = (rn, 1 if w & (1 << 22) else 4, not w & (1 << 24) or bool(w & (1 << 21)))
        return 0, read, (END if rd == 15 else None)
    if op == 0b100:                                                     # ldm, stm
        if not w & (1 << 20):
            return 0, None, None
        n = bin(w & 0xFFFF).count("1")
        return 0, ((w >> 16) & 15, 4 * n, bool(w & (1 << 21))), (END if w & 0x8000 else None)
    if op <= 1 and (w >> 12) & 15 == 15 and not 8 <= (w >> 21) & 15 <= 11:   # mov pc, add pc, ...
        return 0, None, END
    return 0, None, None


def advances(w):
    """The register an add or sub of an immediate to itself moves (rN = rN +- imm), else None."""
    if (w >> 26) & 3 == 0 and w & (1 << 25) and (w >> 21) & 15 in (2, 4) and (w >> 12) & 15 == (w >> 16) & 15:
        return (w >> 16) & 15
    return None


class Region:
    """The code a sample stands for: the loop around it, or the instructions from it to the end of its block.
    `fixed` is the surcharge in ns that does not depend on data (taken branches, multiplies, reads that cannot miss: off
    pc or sp), `reads` the other reads as (base register, bytes, walks: the base moves through memory inside a loop)."""
    __slots__ = ("start", "n", "fixed", "reads", "loop")

    def __init__(self, start, n, fixed, reads, loop):
        self.start, self.n, self.fixed, self.reads, self.loop = start, n, fixed, reads, loop


def block_start(pc, words):
    """Where the block holding `pc` begins: after the nearest instruction in front of it that branches or ends a block,
    at most SCAN instructions back."""
    back = max(0, min(SCAN, (pc - RAM[0]) // 4 if pc >= RAM[0] else pc // 4))
    if not back:
        return pc
    before = words(pc - 4 * back, back)
    for i in range(len(before) - 1, -1, -1):
        if decode(before[i], pc - 4 * (len(before) - i))[2] is not None:
            return pc - 4 * (len(before) - 1 - i)
    return pc - 4 * len(before)


def region(pc, words):
    """Region for a sample at `pc`. `words(address, count)` gives the instruction words there."""
    ahead = words(pc, SCAN)
    end, loop, ends = None, None, False
    for i, w in enumerate(ahead):
        _, _, flow = decode(w, pc + 4 * i)
        if flow is None or flow[0] == "fwd":
            continue
        if flow != END and pc - LOOP_BACK <= flow[1] <= pc:
            loop = flow[1]
        end, ends = pc + 4 * i, True
        break
    if end is None:
        end = pc + 4 * (len(ahead) - 1)
    start = loop if loop is not None else pc
    body = words(start, (end - start) // 4 + 1)
    moved = {advances(w) for w in body} if loop is not None else set()
    fixed, reads = 0.0, []
    for i, w in enumerate(body):
        mul, read, flow = decode(w, start + 4 * i)
        fixed += mul * MUL_EXTRA_NS
        if flow is not None and flow[0] == "fwd":
            fixed += UNKNOWN_BRANCH_TAKEN * TAKEN_BRANCH_EXTRA_NS
        if read:
            rn, size, wb = read
            if rn in (13, 15):
                fixed += size * READ_HIT_EXTRA_NS_PER_BYTE
            else:
                reads.append((rn, size, loop is not None and (wb or rn in moved)))
    if loop is not None:
        fixed += TAKEN_BRANCH_EXTRA_NS                  # the branch back, once a round
    elif ends:
        # one taken branch per block: spread over the whole block, not only the part from the sample on
        fixed += TAKEN_BRANCH_EXTRA_NS * len(body) / ((end - block_start(pc, words)) // 4 + 1)
    return Region(start, len(body), fixed, tuple(reads), loop is not None)


class Pace:
    """Device ns per instruction for the code at a sample point, with what the data cache does.

    The emulator runs in slices of up to `machine.SLICE` instructions and cannot afford to look at every memory
    access (a Unicorn memory hook with a Python callback makes it 5 to 7 times slower, measured). So where a slice
    stops after its instructions it takes the pc as a sample: the code there, decoded once (`region`), stands for the
    next slice, which is charged at its rate (machine.Machine.run_slice says which slices give no sample). In a loop
    the region is the whole loop, so every sample in it gives the same rate; in straight code it is the rest of the
    block.

    Reads: off pc or sp they hit the cache. Through the uncached alias they cost the uncached rate. A read whose base
    register walks through memory in a loop (written back, or moved by an add/sub of itself) misses on every line once
    the walk covers more than the data cache: two samples of that loop in quick succession (WALK_GAP_NS) more than
    DCACHE_BYTES apart, moving the same way. Everything else hits; so does a walk's first sample. Branches: a loop takes
    its branch back once a round, a forward conditional branch is taken half the time, straight code takes one branch at
    the end of its block. Writes and the instruction cache cost nothing extra here (peripheral accesses are charged where
    they happen, machine.Machine._rd and _wr); Thumb code runs at the base rate."""

    def __init__(self):
        self.regions = {}               # (pc, word at pc) -> Region; derived from the code, not part of a snapshot
        self.walks = {}                 # (loop start, base register) -> [first address, last address, last time, span]

    def rate(self, pc, word, reg, now_ns, words):
        """ns per instruction at `pc` (holding `word`). `reg(n)` reads register n, `words(address, count)` code."""
        key = (pc, word)
        r = self.regions.get(key)
        if r is None:
            r = self.regions[key] = region(pc, words)
        extra = r.fixed
        for rn, size, walks in r.reads:
            a = reg(rn)
            if not RAM[0] <= a < RAM[1]:
                continue
            if UNCACHED[0] <= a < UNCACHED[1]:
                extra += size * READ_UNCACHED_EXTRA_NS_PER_BYTE
            elif walks and self._streams((r.start, rn), a, now_ns):
                extra += size * READ_STREAM_EXTRA_NS_PER_BYTE
            else:
                extra += size * READ_HIT_EXTRA_NS_PER_BYTE
        return CYCLE_NS + extra / r.n

    def _streams(self, key, a, now_ns):
        """True when the loop `key` walks on from where it was sampled last, and the walk covers more than the cache."""
        walk = self.walks.get(key)
        if walk is None or now_ns - walk[2] > WALK_GAP_NS or (a - walk[1]) * (walk[1] - walk[0]) < 0:
            self.walks[key] = [a, a, now_ns, 0]         # a new walk, or the loop turned round: from here
            return False
        walk[1], walk[2] = a, now_ns
        walk[3] = max(walk[3], abs(a - walk[0]))
        return walk[3] > DCACHE_BYTES


# ---- caches and branches, followed in C (cache_sample.c) -----------------------------------------------------------------
# Measured on the device (EXEC micro benchmarks, 25.11.2026; docs/emulator.md, Gerätetakt). Both caches: 16 KiB, 4 ways,
# 32-byte lines, random replacement (c0 cache type 0x1D152152, c1 0x0005107D read on the device).
I_MISS_NS = 237                 # an instruction cache line from SDRAM
D_FILL_NS = 254                 # a data cache line fill on a read miss
D_WB_NS = 0                     # a dirty line going out: a read-modify-write stream costs no more than its fills (derived)
UNCACHED_READ_NS = 196          # a read through the uncached alias, also the first word of an ldm burst
UNCACHED_WRITE_NS = 75
DATA_ACCESS_NS = CYCLE_NS       # a load or store word that hits: ldr 1.4 to 2.4 cycles with its use, str 2.2, ldm and stm
                                # 1.1 a register (model assumption: one cycle on top of the instruction's)
PAGES = 1 << 17                 # 256-byte pages of the first 32 MiB of SDRAM; code elsewhere shares one entry
PAGE_CAP = 1 << 20              # a page's window counts are halved past this, so its rate follows what runs now
PAGE_MIN_INSNS = 256            # below this many window instructions a page runs at the rate of all windows
WINDOW_EVERY_NS = 997_300_000   # a data-side window opens about once a second of device time, drifting against the 1 ms
                                # tick and the 40 ms screen tick so it does not see the same phase of them every time ...
WINDOW_NS = 10_000_000          # ... for 10 ms, the first of which only fills the cache. Every 197 ms for 6 ms cost 10 %
                                # more run time while playing, this 2 % (measured)
WINDOW_WARM_NS = 1_000_000
UC_HOOK_BLOCK, UC_HOOK_MEM_RW = 8, 1024 | 2048
SDRAM_HOOKED = (0x80000000, 0xC7FFFFFF)     # shared RAM up to the uncached alias' end; the memory hook looks at this


class _Cache(ctypes.Structure):
    _fields_ = [("tag", (ctypes.c_uint32 * 4) * 128), ("dirty", (ctypes.c_uint8 * 4) * 128)]


class _Sample(ctypes.Structure):
    _fields_ = ([(n, ctypes.c_double) for n in ("taken_ns", "i_miss_ns", "d_fill_ns", "d_wb_ns", "unc_rd_ns", "unc_wr_ns",
                                                 "access_ns", "mul_ns", "extra", "g_cost", "g_insns")]
                + [(n, ctypes.c_uint64) for n in ("base", "last_end", "unc_next")]
                + [(n, ctypes.c_uint32) for n in ("pages", "cap", "min_insns", "rng", "cur", "record", "block", "unc_block")]
                + [("insns", ctypes.POINTER(ctypes.c_uint32)), ("cost", ctypes.POINTER(ctypes.c_double)),
                   ("mem_read", ctypes.c_void_p), ("ic", _Cache), ("dc", _Cache)])


CACHE_C = Path(__file__).with_name("cache_sample.c")
# bootcache.model_now hashes this: a change to the C model alone makes the kept boots unreachable. The app's frozen
# sidecar has no C source and runs Pace.
CACHE_C_SHA = hashlib.sha256(CACHE_C.read_bytes()).hexdigest() if CACHE_C.is_file() else None


def cache_library():
    """cache_sample.c built by native_build, or None without the source or a C compiler."""
    return native_build.library(CACHE_C) if CACHE_C_SHA else None


class CacheSample:
    """Device ns a slice costs on top of one cycle an instruction, followed in C.

    A block hook runs all the time: a block that does not start where the one before ended was reached by a taken
    branch (TAKEN_BRANCH_EXTRA_NS), and every 32-byte line of it goes through the instruction cache (I_MISS_NS on a miss).
    A C block hook costs no measurable run time; a memory hook makes Unicorn about twice as slow, and adding or removing
    one needs the translated code flushed. So the data side is a sample: every `every` ns of device time a window of
    `length` ns opens with a memory hook. Its first `warm` ns only fill the data cache (not in the first window: the
    caches start empty on the device as well); the rest charges every access as
    it happens (DATA_ACCESS_NS, a fill on a read miss, the uncached alias) and every dependent multiply, and keeps them
    per 256-byte code page. Outside the windows each block is charged its page's mean data-side ns per instruction,
    or the mean of all windows for a page not seen often enough. Every block counts as ARM code (4 bytes an instruction)."""

    def __init__(self, uclib, uch, library, every=WINDOW_EVERY_NS, length=WINDOW_NS, warm=WINDOW_WARM_NS):
        self.uclib, self.uch, self.lib = uclib, uch, library
        self.every, self.length, self.warm = every, length, warm
        self.insns = (ctypes.c_uint32 * (PAGES + 1))()
        self.cost = (ctypes.c_double * (PAGES + 1))()
        self.s = _Sample(taken_ns=TAKEN_BRANCH_EXTRA_NS, i_miss_ns=I_MISS_NS, d_fill_ns=D_FILL_NS, d_wb_ns=D_WB_NS,
                         unc_rd_ns=UNCACHED_READ_NS, unc_wr_ns=UNCACHED_WRITE_NS, access_ns=DATA_ACCESS_NS,
                         mul_ns=MUL_EXTRA_NS, base=RAM[0], pages=PAGES, cap=PAGE_CAP, min_insns=PAGE_MIN_INSNS, rng=1,
                         insns=ctypes.cast(self.insns, ctypes.POINTER(ctypes.c_uint32)),
                         cost=ctypes.cast(self.cost, ctypes.POINTER(ctypes.c_double)),
                         mem_read=ctypes.cast(uclib.uc_mem_read, ctypes.c_void_p))
        self.block_hook = self._add(UC_HOOK_BLOCK, library.blech_cache_block, 1, 0)
        self.mem_hook = None
        self.flush = None               # set by the caller: flushes the translated code (a hook is compiled into it)

    def _add(self, kind, function, begin, end):
        handle = ctypes.c_size_t()
        status = self.uclib.uc_hook_add(self.uch, ctypes.byref(handle), kind, ctypes.cast(function, ctypes.c_void_p),
                                        ctypes.c_void_p(ctypes.addressof(self.s)), ctypes.c_uint64(begin),
                                        ctypes.c_uint64(end))
        if status:
            raise OSError(f"uc_hook_add failed: {status}")
        return handle

    def _data(self, on):
        if on == (self.mem_hook is not None):
            return
        if on:
            self.mem_hook = self._add(UC_HOOK_MEM_RW, self.lib.blech_cache_mem, *SDRAM_HOOKED)
        else:
            self.uclib.uc_hook_del(self.uch, self.mem_hook)
            self.mem_hook = None
        self.flush()

    def begin(self, now_ns):
        """Before a slice that starts at device time `now_ns`: open or close the data-side window, clear the count."""
        phase = now_ns % self.every if self.every else 0
        data = phase < self.length or not self.every
        self._data(data)
        # The first window counts from its start: the caches are empty then on the device as well (power-on, reset).
        self.s.record = int(data and (phase >= self.warm or not self.every or not self.s.g_insns))
        self.s.extra = 0.0

    @property
    def extra(self):
        """Device ns the slice cost on top of one cycle an instruction."""
        return self.s.extra

    def state(self):
        """What a snapshot keeps: the caches, the counts, the page tables."""
        sample = _Sample.from_buffer_copy(self.s)
        sample.insns, sample.cost, sample.mem_read = None, None, None     # this process' addresses
        return {"sample": bytes(sample), "insns": zlib.compress(bytes(self.insns), 1),
                "cost": zlib.compress(bytes(self.cost), 1), "data": self.mem_hook is not None}

    def restore(self, state):
        mem_read = self.s.mem_read
        ctypes.memmove(ctypes.addressof(self.s), state["sample"], ctypes.sizeof(self.s))
        self.s.insns = ctypes.cast(self.insns, ctypes.POINTER(ctypes.c_uint32))     # this sampler's tables, not the
        self.s.cost = ctypes.cast(self.cost, ctypes.POINTER(ctypes.c_double))       # snapshotted one's
        self.s.mem_read = mem_read
        ctypes.memmove(self.insns, zlib.decompress(state["insns"]), ctypes.sizeof(self.insns))
        ctypes.memmove(self.cost, zlib.decompress(state["cost"]), ctypes.sizeof(self.cost))
        self._data(state["data"])
