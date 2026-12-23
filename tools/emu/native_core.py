# SPDX-License-Identifier: GPL-2.0-or-later
"""The machine's inner loop in C (arm_core.c): what machine.Machine needs around it.

`NativeLoop` is mixed into Machine (machine._NativeMachine). The state the loop works on lives in the C struct and shows under
the names machine.py uses (`time_ns`, `raw`, `regs`, `dsp_xfer`, ...), as numbers or as views that behave like the set, dict
or list of the Python model. Registers the C side does not model are answered by Machine._model_read and _model_write, as
without it. A case may put its own `read`, `write`, `dsp_read`, `gpio_read`, `gpio_write` or `run_slice` on a machine: then
every access, or every slice, goes through Python again."""
import collections
import ctypes
import hashlib
import math
import os
from collections.abc import MutableSet
from pathlib import Path

import native_build

SOURCE = Path(__file__).with_name("arm_core.c")
CORE_C_SHA = hashlib.sha256(SOURCE.read_bytes()).hexdigest() if SOURCE.is_file() else None   # part of bootcache.model_now
DONE, LOOK, WATCHDOG, UC_ERROR, ABORT = range(5)
PAGES = (0x01C20, 0x01C21, 0x01F0C, 0x01F0D, 0xFFFEE, 0xFFFEF, 0x01E26)     # the registers kept in C, by 4 KiB page
RECENT = 3000
U32 = 0xFFFFFFFF
UC_HOOK_BLOCK = 8

u32, i32, u64, f64, ptr = ctypes.c_uint32, ctypes.c_int32, ctypes.c_uint64, ctypes.c_double, ctypes.c_void_p
SLOW_READ = ctypes.CFUNCTYPE(u32, u32, u32)
SLOW_WRITE = ctypes.CFUNCTYPE(None, u32, u32, u32)
REGISTER_NS = ctypes.CFUNCTYPE(f64, u32, u32)
CALL = ctypes.CFUNCTYPE(None)
SERVICE = ctypes.CFUNCTYPE(ctypes.c_int)
RATE = ctypes.CFUNCTYPE(f64, u32)


class _Timer(ctypes.Structure):
    _fields_ = [(n, f64) for n in ("hz", "period", "last")] + [(n, u32) for n in ("event", "known", "runs", "seen")] + [
        (n, u32 * 2) for n in ("cfg_known", "mode", "prd")]


class _NsPage(ctypes.Structure):
    _fields_ = [("page", u32), ("have", u32), ("ns", f64)]


class Struct(ctypes.Structure):
    """struct core of arm_core.c."""
    _fields_ = (
        [(n, f64) for n in ("time_ns", "deadline", "ns_per_insn", "wd_expire", "uart_next", "usb_wake", "mmc_irq_ns", "mmc_cell",
                            "flat_ns", "poll_ns", "cycle_ns", "cache_every", "cache_length", "cache_warm", "until", "start")]
        + [(n, u64) for n in ("insns", "idle_waits", "ran", "budget")]
        + [(n, ptr) for n in ("uc", "ram", "emu_start", "emu_stop", "reg_read", "reg_write", "mem_read")]
        + [("slow_read", SLOW_READ), ("slow_write", SLOW_WRITE), ("register_ns", REGISTER_NS), ("uart_lines", CALL),
           ("usb_lines", CALL), ("mmc_raised", CALL), ("service", SERVICE), ("rate", RATE), ("cache_begin", CALL), ("refresh", CALL)]
        + [(n, ptr) for n in ("cache_block", "cache_user", "cache_extra", "cache_g_insns", "cache_record")]
        + [(n, i32) for n in ("r_pc", "r_cpsr", "r_spsr", "r_lr")]
        + [(n, u32) for n in ("blocks", "in_handler", "settled", "lined")] + [("entries", u32 * 4)] + [(n, u32) for n in ("slice", "isr_step")]
        + [(n, u32 * 4) for n in ("raw", "enabled", "uart_level")] + [("card_locked", u32), ("cmr", u32 * 256)]
        + [(n, u32) for n in ("nest_level", "handshake", "mmc_event", "pace", "poll_stop", "tx_idle", "halt", "abort", "foreign",
                              "usb_on", "mmc_pending", "cache_open", "py_mmio")]
        + [("dsp_ctl", u32 * 7), ("dsp_ctl_n", u32), ("dsp_xfer", u32 * 3), ("dsp_xfer_on", u32), ("dsp_lo", u32), ("dsp_hi", u32)]
        + [(n, u32 * 8) for n in ("gpio", "in_mask", "in_level")]
        + [(n, u32) for n in ("light_pins", "flash_pin", "hold_pin")] + [("light", i32), ("recent_at", u32), ("recent_n", u32),
           ("recent", u32 * RECENT), ("timer", _Timer * 4), ("ns", (_NsPage * 4096) * 2), ("regs", (u32 * 1024) * len(PAGES))])


def library():
    """arm_core.c built by native_build, or None: no C compiler, or GELUMPE_CORE=python to keep the Python loop."""
    if os.environ.get("GELUMPE_CORE") == "python":
        return None
    lib = native_build.library(SOURCE)
    if lib is None or lib.blech_core_size() != ctypes.sizeof(Struct):
        return None
    lib.blech_core_run.argtypes = [ptr, f64, ptr]
    lib.blech_core_slice.argtypes = [ptr, f64]
    lib.blech_core_highest.argtypes, lib.blech_core_highest.restype = [ptr, u32], u32
    lib.blech_core_slice_length.argtypes, lib.blech_core_slice_length.restype = [ptr, u32], u32
    lib.blech_core_irq_line.argtypes, lib.blech_core_irq_line.restype = [ptr], u32
    lib.blech_core_next_event.argtypes, lib.blech_core_next_event.restype = [ptr], f64
    for name in ("lines", "irq", "timers_changed"):
        function = getattr(lib, f"blech_core_{name}")
        function.argtypes, function.restype = [ptr], None
    return lib


# ---- views of the C state, in place of the model's own containers ----------------------------------------------------------
class LineSet(MutableSet):
    """Interrupt lines 0 to 127 as a set."""
    def __init__(self, words): self.words = words
    def __contains__(self, i): return 0 <= i < 128 and bool(self.words[i >> 5] >> (i & 31) & 1)
    def __iter__(self): return (i for i in range(128) if self.words[i >> 5] >> (i & 31) & 1)
    def __len__(self): return sum(w.bit_count() for w in self.words)
    def add(self, i): self.words[i >> 5] |= 1 << (i & 31)
    def discard(self, i): self.words[i >> 5] &= ~(1 << (i & 31)) & U32
    @classmethod
    def _from_iterable(cls, it): return set(it)
    def __repr__(self): return repr(set(self))

    def update(self, lines):
        for i in lines: self.add(i)


class Words:
    """A C array as the dict of the model: a number for each key, 0 where nothing was set."""
    def __init__(self, words): self.words = words
    def get(self, i, default=0): return self.words[i] if 0 <= i < len(self.words) else default
    def __getitem__(self, i): return self.words[i]
    def __setitem__(self, i, v): self.words[i] = v & U32
    def items(self): return [(i, v) for i, v in enumerate(self.words) if v]
    def __iter__(self): return (i for i, _ in self.items())
    def __len__(self): return len(self.items())
    def __repr__(self): return repr(dict(self.items()))

    def clear(self):
        ctypes.memset(self.words, 0, ctypes.sizeof(self.words))

    def update(self, other):
        for i, v in dict(other).items(): self[i] = v


class Regs(dict):
    """Register address -> last value written: the pages of PAGES in C, the others here."""
    def __init__(self, struct, changed):
        super().__init__()
        self.pages, self.changed = {page: struct.regs[i] for i, page in enumerate(PAGES)}, changed

    def _native(self, a):
        return None if a & 3 else self.pages.get(a >> 12)

    def get(self, a, default=None):
        page = self._native(a)
        return dict.get(self, a, default) if page is None else page[(a & 0xFFF) >> 2]

    def __getitem__(self, a):
        page = self._native(a)
        return dict.__getitem__(self, a) if page is None else page[(a & 0xFFF) >> 2]

    def __setitem__(self, a, v):
        page = self._native(a)
        if page is None:
            dict.__setitem__(self, a, v)
        else:
            page[(a & 0xFFF) >> 2] = v
            self.changed()

    def __contains__(self, a):
        return dict.__contains__(self, a) if self._native(a) is None else bool(self.get(a))

    def update(self, other):
        for a, v in dict(other).items(): self[a] = v

    def clear(self):
        dict.clear(self)
        for page in self.pages.values(): ctypes.memset(page, 0, ctypes.sizeof(page))
        self.changed()

    def plain(self):
        return {**{a: v for a, v in dict.items(self)},
                **{(page << 12) + 4 * i: v for page, words in self.pages.items() for i, v in enumerate(words) if v}}


class Told(dict):
    """A dict that calls `tell(self)` after a change."""
    def __init__(self, tell, *args):
        super().__init__(*args)
        self.tell = tell
        tell(self)

    def __setitem__(self, k, v):
        super().__setitem__(k, v)
        self.tell(self)

    def __delitem__(self, k):
        super().__delitem__(k)
        self.tell(self)

    def update(self, *args, **kwargs):
        super().update(*args, **kwargs)
        self.tell(self)

    def clear(self):
        super().clear()
        self.tell(self)

    def pop(self, *args):
        value = super().pop(*args)
        self.tell(self)
        return value

    def setdefault(self, k, default=None):
        value = super().setdefault(k, default)
        self.tell(self)
        return value


class Transfer:
    """The running DSP transfer [command, address, words left]."""
    def __init__(self, words): self.words = words
    def __len__(self): return 3
    def __iter__(self): return iter(list(self.words))
    def __getitem__(self, i): return self.words[i]
    def __setitem__(self, i, v): self.words[i] = v & U32
    def __eq__(self, other): return list(self) == list(other)
    def __repr__(self): return repr(list(self))


class Control:
    """The control words of a DSP transfer that came so far."""
    def __init__(self, struct): self.s = struct
    def __len__(self): return self.s.dsp_ctl_n
    def __getitem__(self, i): return self.s.dsp_ctl[:self.s.dsp_ctl_n][i]
    def __eq__(self, other): return self[:] == list(other)
    def __repr__(self): return repr(self[:])

    def append(self, v):
        self.s.dsp_ctl[self.s.dsp_ctl_n] = v
        self.s.dsp_ctl_n += 1


# ---- the names of the model over the struct ----------------------------------------------------------------------------------
def _number(name, out=None, into=None):
    def get(self):
        value = getattr(self._core.s, name)
        return out(value) if out else value

    def put(self, value):
        setattr(self._core.s, name, into(value) if into else value)
    return property(get, put)


def _view(name):
    """A container whose content an assignment replaces in place."""
    def get(self):
        return self._core.views[name]

    def put(self, value):
        view, value = self._core.views[name], value if isinstance(value, dict) else set(value)
        view.clear()
        view.update(value)
    return property(get, put)


class _Replaceable:
    """A method a case may put its own function over (`m.write = f`); `told` learns that the set changed. Putting the
    machine's own method back, or deleting the name, ends it."""
    def __init__(self, name): self.name = name

    def __get__(self, m, cls=None):
        if m is None:
            return self
        own = m.__dict__.get(self.name)
        return own if own is not None else getattr(super(NativeLoop, m), self.name) if self.name != "run_slice" else m._native_slice

    def __set__(self, m, function):
        own = getattr(super(NativeLoop, m), self.name) if self.name != "run_slice" else m._native_slice
        if function == own:
            m.__dict__.pop(self.name, None)
        else:
            m.__dict__[self.name] = function
        m._core.methods(m)

    def __delete__(self, m):
        del m.__dict__[self.name]
        m._core.methods(m)


class _Fixed:
    """A method that runs in C and cannot be replaced on one machine."""
    def __init__(self, function): self.function = function
    def __get__(self, m, cls=None): return self if m is None else self.function.__get__(m, cls)
    def __set__(self, m, value): raise AttributeError(f"{self.function.__name__} runs in C; GELUMPE_CORE=python keeps it replaceable")


class Core:
    """The struct, the library and what Python has to keep alive for them."""
    MMIO = ("read", "write", "dsp_read", "gpio_read", "gpio_write")

    def __init__(self, lib):
        self.lib, self.s, self.keep = lib, Struct(), []
        self.at = ctypes.addressof(self.s)
        s = self.s
        self.views = {"raw": LineSet(s.raw), "enabled": LineSet(s.enabled), "cmr": Words(s.cmr), "gpio": Words(s.gpio),
                      "regs": Regs(s, lambda: lib.blech_core_timers_changed(self.at)),
                      "inputs": Told(self._inputs), "dsp_mem": Told(self._dsp_mem)}
        self.error = ctypes.c_int()

    def _inputs(self, pins):
        s = self.s
        mask, level = [0] * 8, [0] * 8
        for (pair, bit), on in pins.items():
            mask[pair] |= bit
            if on: level[pair] |= bit
        s.in_mask[:], s.in_level[:] = mask, level

    def _dsp_mem(self, mem):
        """Reads between the lowest and the highest address the model holds a word for are answered in Python."""
        self.s.dsp_lo, self.s.dsp_hi = (min(mem) & U32, max(mem) & U32) if mem else (1, 0)

    def methods(self, m):
        self.s.py_mmio = any(name in m.__dict__ for name in self.MMIO)
        self.s.light = -1


class NativeLoop:
    """Machine with its loop in C. `_core` is the Core; see the module's text."""
    NUMBERS = ("time_ns", "deadline", "ns_per_insn", "wd_expire", "insns", "idle_waits", "nest_level", "handshake", "poll_stop",
               "tx_idle", "mmc_irq_ns", "mmc_cell", "pace")
    VIEWS = ("raw", "enabled", "cmr", "gpio", "regs", "inputs", "dsp_mem")
    SHARED = (*NUMBERS, *VIEWS, "dsp_ctl", "dsp_xfer", "recent", "timer_last", "ENTRIES")

    for _name in ("time_ns", "deadline", "ns_per_insn", "wd_expire", "insns", "idle_waits", "nest_level", "handshake"):
        locals()[_name] = _number(_name)
    poll_stop, tx_idle, pace = _number("poll_stop", bool), _number("tx_idle", bool), _number("pace", bool)
    mmc_irq_ns, mmc_cell = _number("mmc_irq_ns", int), _number("mmc_cell", int)
    for _name in VIEWS:
        locals()[_name] = _view(_name)
    for _name in (*Core.MMIO, "run_slice"):
        locals()[_name] = _Replaceable(_name)
    del _name

    @property
    def dsp_ctl(self):
        return Control(self._core.s)

    @dsp_ctl.setter
    def dsp_ctl(self, words):
        s, words = self._core.s, list(words)
        s.dsp_ctl[:len(words)], s.dsp_ctl_n = words, len(words)

    @property
    def dsp_xfer(self):
        return Transfer(self._core.s.dsp_xfer) if self._core.s.dsp_xfer_on else None

    @dsp_xfer.setter
    def dsp_xfer(self, transfer):
        s = self._core.s
        s.dsp_xfer_on = transfer is not None
        if transfer is not None:
            s.dsp_xfer[:] = [v & U32 for v in transfer]

    @property
    def recent(self):
        """The last register accesses, oldest first (a copy)."""
        s = self._core.s
        words = s.recent[:]
        return collections.deque(words[s.recent_at:] + words[:s.recent_at] if s.recent_n == RECENT else words[:s.recent_n], RECENT)

    @recent.setter
    def recent(self, addresses):
        s, words = self._core.s, list(addresses)[-RECENT:]
        s.recent[:len(words)], s.recent_n, s.recent_at = words, len(words), len(words) % RECENT

    @property
    def timer_last(self):
        """Timer -> edges counted so far (a copy)."""
        return {page << 12: int(t.last) for page, t in zip(PAGES, self._core.s.timer) if t.seen}

    @timer_last.setter
    def timer_last(self, last):
        for page, t in zip(PAGES, self._core.s.timer):
            t.seen, t.last = (page << 12) in last, last.get(page << 12, 0)

    @property
    def ENTRIES(self):
        """The four firmware places the loop stops at; a machine that starts another build in RAM sets that build's."""
        return tuple(self._core.s.entries)

    @ENTRIES.setter
    def ENTRIES(self, places):
        self._core.s.entries[:] = places

    def _start_core(self, lib, uclib, ram, regions, timers, constants):
        """Move the shared state into C and map the register regions to it. The class of the machine is this one already."""
        state = {name: self.__dict__.pop(name) for name in self.SHARED}
        core = self._core = Core(lib)
        s = core.s
        s.uc, s.ram = ctypes.cast(self._uch, ptr).value, ram
        for name in ("emu_start", "emu_stop", "reg_read", "reg_write", "mem_read"):
            setattr(s, name, ctypes.cast(getattr(uclib, f"uc_{name}"), ptr).value)
        for name, value in constants.items():
            setattr(s, name, value)
        s.r_pc, s.r_cpsr = self.A.UC_ARM_REG_PC, self.A.UC_ARM_REG_CPSR
        s.r_spsr, s.r_lr = self.A.UC_ARM_REG_SPSR, self.A.UC_ARM_REG_LR
        s.light = -1
        for t, (hz, event) in zip(s.timer, timers):
            t.hz, t.event = hz, event
        for name, value in state.items():
            setattr(self, name, value)
        for name, kind, function in (
                ("slow_read", SLOW_READ, self._slow_read), ("slow_write", SLOW_WRITE, self._slow_write),
                ("register_ns", REGISTER_NS, lambda a, write: self.write_ns(a) if write else self.read_ns(a)),
                ("uart_lines", CALL, self._uart_lines), ("usb_lines", CALL, self._usb_lines), ("mmc_raised", CALL, self._mmc_raised),
                ("service", SERVICE, self._service), ("rate", RATE, self.device_rate), ("cache_begin", CALL, self._cache_begin),
                ("refresh", CALL, self._refresh)):
            callback = kind(self._guarded(function, None if kind in (CALL, SLOW_WRITE) else 0))
            core.keep.append(callback)
            setattr(s, name, callback)
        for base, size in regions:
            user = (ptr * 2)(core.at, base)
            core.keep.append(user)
            status = uclib.uc_mmio_map(self._uch, u64(base), u64(size), ctypes.cast(lib.blech_core_read, ptr), user,
                                       ctypes.cast(lib.blech_core_write, ptr), user)
            if status:
                raise RuntimeError(f"uc_mmio_map failed: {status}")

    def slices_by_block(self):
        """From here on a slice ends between two blocks of code instead of after an exact count of instructions, and the time
        charged is that of the instructions it ran: up to a block (some ten ns) more a slice, and about a third less host time.
        For the emulator someone plays on (server.py); check.py and the cases keep the exact count. Before the first run."""
        from unicorn.unicorn_py3 import unicorn as u
        core, cache, handle = self._core, self._cache, ctypes.c_size_t()
        if cache is not None:                           # two block hooks go through a slower path of Unicorn than one
            u.uclib.uc_hook_del(self._uch, cache.block_hook)
            core.s.cache_block = ctypes.cast(cache.lib.blech_cache_block, ptr).value
            core.s.cache_user = ctypes.addressof(cache.s)
        status = u.uclib.uc_hook_add(self._uch, ctypes.byref(handle), UC_HOOK_BLOCK, ctypes.cast(core.lib.blech_core_block, ptr),
                                     ptr(core.at), u64(1), u64(0))
        if status:
            raise self.uc_error(status)
        core.s.blocks = 1

    def _guarded(self, function, failed):
        uc, s = self.uc, self._core.s

        def call(*args):
            try:
                return function(*args)
            except BaseException as error:
                if uc._hook_exception is None:
                    uc._hook_exception = error
                s.abort = 1
                uc.emu_stop()
                return failed
        return call

    # ---- called from C --------------------------------------------------------------------------------------------------------
    def _slow_read(self, a, size):
        if not size:                                    # a timer's count, its time already spent
            return self.timer_count(*self.COUNTERS[a]) & U32
        value = self._model_read(a, size)
        self._changed(a)
        return value

    def _slow_write(self, a, value, size):
        self._model_write(a, value, size)
        self._changed(a)

    def _changed(self, a):
        """After an access Python answered: what C has to know of it."""
        s, page = self._core.s, a >> 12
        if page == 0x01C40:
            s.mmc_pending = self.mmc.irq()
            return
        if page == 0x01E26:
            s.light = self.backlight.state() if self.powered and not s.py_mmio else -1
        self._refresh()

    def _refresh(self):
        """Sum up for C what the Python side of the model holds: the next UART byte, the lines that are up, the card, USB, and
        whether the run ends."""
        s, regs = self._core.s, self._core.views["regs"]
        upcoming, words = math.inf, [0, 0, 0, 0]
        for base, u in self.uart.items():
            if u["busy"] and u["busy"] < upcoming: upcoming = u["busy"]
            if u["wire"] and u["arrive"] < upcoming: upcoming = u["arrive"]
            ier = dict.get(regs, base + 0x04, 0)
            if (ier & 1 and u["rx"]) or (ier & 2 and u["thre"]):
                event = self.UART_EVENTS[base]
                words[event >> 5] |= 1 << (event & 31)
        s.uart_next = upcoming
        s.uart_level[:] = words
        s.mmc_pending = self.mmc.irq()
        s.usb_on, s.usb_wake = self.usb.connected, self.usb.wake
        s.card_locked = 1 if getattr(self.mmc.card, "write_protect", False) else 0
        s.halt = bool(self.asserts) or not self.powered or self.reset is not None
        s.foreign = bool(self.uc._callbacks)
        if self.uc._hook_exception is not None:
            s.abort = 1

    def _uart_lines(self):
        now = self.time_ns
        for base, u in self.uart.items():
            if u["busy"] and now >= u["busy"]:
                u["thre"], u["busy"] = True, 0
            if u["wire"] and now >= u["arrive"]:         # one byte at a time, as in Machine.lines
                u["rx"].append(u["wire"].popleft())
                u["arrive"] = now + self.BYTE_TIMES[base]
        self._refresh()

    def _usb_lines(self):
        if self.time_ns >= self.usb.wake:
            self.usb.service(self.time_ns)
        if self.usb.irq():
            self.raw.add(self.USB_LINE)
        self._refresh()

    def _mmc_raised(self):
        self.mmc.raised()
        self._core.s.mmc_pending = self.mmc.irq()

    def _service(self):
        over = self.service()
        self._refresh()
        return 1 if over else 0

    def _cache_begin(self):
        self._cache.begin(self.time_ns)
        self._core.s.cache_open = self._cache.mem_hook is not None

    # ---- the loop -------------------------------------------------------------------------------------------------------------
    def _enter(self):
        """Before C runs: what callers changed since, the slice lengths a test may have set, the cache sampler."""
        s, cache = self._core.s, self._cache
        s.abort, self.uc._hook_exception = 0, None
        s.slice, s.isr_step = self.slice_lengths()
        if cache is None:
            s.cache_extra = None
        else:
            at, kind = ctypes.addressof(cache.s), type(cache.s)
            s.cache_extra, s.cache_g_insns, s.cache_record = (at + getattr(kind, n).offset for n in ("extra", "g_insns", "record"))
            s.cache_every, s.cache_length, s.cache_warm = cache.every, cache.length, cache.warm
            s.cache_open = cache.mem_hook is not None
        self._refresh()

    def _raise(self, error):
        failure = self.uc._hook_exception
        if failure is not None:
            raise failure
        if error:
            raise self.uc_error(error)

    def _native_slice(self, limit=math.inf):
        self._enter()
        start = self.time_ns
        error = self._core.lib.blech_core_slice(self._core.at, limit)
        self._raise(error)
        return start

    def run_until(self, seconds):
        if "run_slice" in self.__dict__:
            return super().run_until(seconds)
        self.start_registers()
        core, until = self._core, seconds * 1e9
        while self.time_ns < until and not self.asserts and self.powered and self.reset is None:
            self._enter()
            core.error.value = 0
            why = core.lib.blech_core_run(core.at, until, ctypes.addressof(core.error))
            if why in (UC_ERROR, ABORT):
                self._raise(core.error.value)
            if why == WATCHDOG:
                self.watchdog_reset("timeout")
                break
            if why == LOOK:
                self.look_display()
            if "run_slice" in self.__dict__:
                return super().run_until(seconds)
        self._look_booted()

    def _lines(self):
        self._refresh()
        self._core.lib.blech_core_lines(self._core.at)
        self._raise(0)

    def _irq(self):
        self._core.lib.blech_core_irq(self._core.at)

    def _highest(self, fiq=False):
        return self._core.lib.blech_core_highest(self._core.at, 1 if fiq else 0)

    def _next_event(self):
        self._refresh()
        return self._core.lib.blech_core_next_event(self._core.at)

    def _slice_length(self, in_isr):
        self._enter()
        return self._core.lib.blech_core_slice_length(self._core.at, 1 if in_isr else 0)

    def _pending(self):
        return bool(self._core.lib.blech_core_irq_line(self._core.at))

    lines, irq, highest, next_event = _Fixed(_lines), _Fixed(_irq), _Fixed(_highest), _Fixed(_next_event)
    slice_length, _irq_line = _Fixed(_slice_length), _Fixed(_pending)

    def timer_count(self, base, hz, upper):
        self._tcfg.clear()                              # C writes the timers' registers without a word
        return super().timer_count(base, hz, upper)

    def timer_period(self, base):
        self._tper.clear()
        return super().timer_period(base)

    # ---- snapshots ------------------------------------------------------------------------------------------------------------
    def model_state(self):
        """The machine's attributes with the shared ones as the plain values of the Python model."""
        state = dict(self.__dict__)
        state.update({name: getattr(self, name) for name in self.NUMBERS})
        state.update({name: set(getattr(self, name)) for name in ("raw", "enabled")})
        state.update({name: dict(getattr(self, name).items()) for name in ("cmr", "gpio", "inputs", "dsp_mem")})
        state.update(ENTRIES=self.ENTRIES, regs=self.regs.plain(), dsp_ctl=self.dsp_ctl[:], recent=self.recent, timer_last=self.timer_last,
                     dsp_xfer=None if self.dsp_xfer is None else list(self.dsp_xfer))
        return state

    def put_state(self, name, value):
        if name in self.SHARED:
            setattr(self, name, value)
            self._core.s.light = -1
        else:
            super().put_state(name, value)
