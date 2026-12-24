# SPDX-License-Identifier: GPL-2.0-only
"""Boot the Sampler firmware on an emulated AM180x and watch its display.

Only the ARM side runs. Peripherals are modelled as far as the firmware needs
them to reach the main screen; the DSP is a stand-in that answers with fixed
values. Every device fact below is from docs/messungen/2026-10-08-emulator-boot.md.
"""

import argparse
import collections
import ctypes
import hashlib
import json
import math
import mmap
import os
import pickle
import struct
import sys
import types
import zlib
from pathlib import Path

import devicetime
import factorybank
from backlight import Backlight, MASK as BACKLIGHT_PINS
from firmware import HARDWARE_MARKS, SAMPLER_USER_MARK, identify
from panel_leds import PanelLeds
import musb
from sdcard import IRQ as MMC_IRQ, MMCController
import lifetime
import native_build
import native_core
from sdcard import MemoryMedium, SDCard
# bootcache is imported inside main: it imports this module (import cycle).

NS_PER_INSN = 5            # the flat rate (GELUMPE_PACE=flat), and Thumb code's at the device pace
SLICE = 20_000             # upper bound of instructions between interrupt checks
MMC_IRQ_NS = 100_000        # the card interrupt is looked at once per this much device time, as the 20000-instruction slices did
POLL_NS = 200              # a timer read in a polling loop, flat (GELUMPE_PACE=flat)
ISR_STEP = 256             # slice length while an interrupt handler runs, so the next pending one follows at once
# Device pace (devicetime.Pace): a slice is charged by the cost of the code the slice before stopped in: one 300 MHz cycle an
# instruction, taken branches, the multiplier and the data cache as measured on the device (docs/emulator.md, Gerätetakt).
# With a C compiler, devicetime.CacheSample follows taken branches and both caches instead (cache_sample.c); GELUMPE_PACE=static
# keeps Pace alone. GELUMPE_PACE=flat charges NS_PER_INSN for every instruction.
PACE = os.environ.get("GELUMPE_PACE", "device") != "flat"
CACHE_SAMPLE = os.environ.get("GELUMPE_PACE", "device") == "device"

AINTC = 0xFFFEE000
GNLR = AINTC + 0x1C        # global nesting level: an IRQ whose channel (CMR) is this number or higher is not passed
GNLR_NONE = 0x100          # its reset level, which blocks no channel
GPIO = 0x01E26000
MMC = 0x01C40000
SPI0, SPI1 = 0x01C41000, 0x01F0E000
UART0, UART1, UART2 = 0x01C42000, 0x01D0C000, 0x01D0D000
EV_UART = {UART0: 25, UART1: 53, UART2: 61}
# Time one byte (10 bits) takes on the wire: panel at 115200 baud, MIDI at 31250.
BYTE_NS = {UART0: 86_800, UART1: 320_000, UART2: 86_800}
TIMERS = {0x01C20000: (24e6, 21), 0x01C21000: (24e6, 23),
          0x01F0C000: (150e6, 68), 0x01F0D000: (150e6, 96)}
TIMER_COUNTERS = {t + off: (t, hz, off == 0x14) for t, (hz, _) in TIMERS.items() for off in (0x10, 0x14)}
# The watchdog (docs/messungen/2026-11-16-watchdog-neustart.md). On the AM1808 only Timer64P1 can reset the chip. Its WDTCR holds
# WDKEY in bits 31:16, WDFLAG (bit 15, set by a timeout) and WDEN (bit 14). With TGCR in timer mode 2 (watchdog), WDEN set
# together with key 0xA5C6 makes it pre-active, then 0xDA7E active: the 64-bit counter TIM34:TIM12 counts at the timer clock from
# what it holds; it resets the chip when it reaches PRD34:PRD12. In the active state 0xA5C6 then 0xDA7E serves it (counter back to
# 0), any other key resets the chip at once. Derived from the TRM (SPRUH82), not measured on the device. The firmware never
# writes WDTCR (docs/hintergrund/skript-laufzeit.md); the stub of tools/device/watchdog_restart.py does.
WD_TIMER = 0x01C21000
WDTCR = WD_TIMER + 0x28
WD_KEY1, WD_KEY2 = 0xA5C6, 0xDA7E
WDEN, WDFLAG = 1 << 14, 1 << 15
CFGCHIP2 = 0x01C14184
DSP_DATA, DSP_CTRL = 0x60000000, 0x60000002
DSP_SYNC = 0x2C            # a one-word write to the control port that no transfer starts with (docs/messungen/2026-10-14-stock-blech.md)
# Where the firmware routines and variables below sit is a fact of the build, looked up when the image is loaded
# (firmware.py: Profile). What the model does for each of them:
#   assert_handler  the assertion handler; the run ends in front of it and the message is kept
#   flash_read      driver read(dev, address, length, destination), 1 on success; the bytes are copied in one go
#   dsp_upload      boot(dsp, image, length): 271008 bytes over SPI1, 1 on success; the DSP is a stand-in
#   tx_full         UART send loop: the byte did not fit the queue, retried up to 100000 times; ends the slice
#   screens         pointer to the screen manager: +0x2C number of the current screen
FLASH_SIZE = 0x1000000
# typical busy times of a SPI NOR erase and page program (datasheet class values, not measured on the device): 4 KiB, 32 KiB, 64 KiB
FLASH_BUSY_NS = {0x1000: 45_000_000, 0x8000: 150_000_000, 0x10000: 200_000_000, "program": 700_000}
FIRMWARE_AT = 0x20000      # flash offset of the firmware image (SOFTWARE UPDATE writes [0x20000, 0x220000), measured 2026-10-10)
USER_MARK = 0x220000       # flash offset the firmware checks at start; without the mark it offers the update
MAIN_SCREEN = 1            # the screen the firmware shows once it has started
LOADING_SCREEN = 46        # Korg's own build shows this screen while it loads the user data; 0 for a moment before the main screen
LOADING_SCREENS = {"stock": LOADING_SCREEN, "synth": 38}
LOADING_SCREEN_BY_S = 0.3  # ... and it is up by then (measured: 0.07 s)
STOCK_BOOT_LIMIT_S = 12.0  # ... which takes about 6 s with a used flash (finish_boot)
# The loading animation (load_bar.STATE, load_bar.BAR_CODE) plays over the main screen to its end, about 9 s after power-on.
LOAD_BAR_STATE, LOAD_BAR_CODE, LOAD_BAR_LIMIT_S = 0xC0181F00, 0xC01D8000, 15.0
LOAD_BAR_B_LAST = 88          # load_bar.B_LAST: written only by the load from the flash (bar_load, bar_step)
LOAD_BAR_READY = 0xC01AC838  # load_bar.ANIM_VARS + A_READY: 2 once the animation drew
PANEL_VERSION = 0x96       # what the panel reports; the panel is hardware, so this is not read out of the firmware under test

MMIO_REGIONS = ((0x01C00000, 0x400000), (AINTC, 0x2000), (DSP_DATA, 0x10000), (0x62000000, 0x10000), (0x64000000, 0x10000),
                (0x66000000, 0x10000), (0x68000000, 0x8000), (0xB0000000, 0x8000), (0x11800000, 0x100000))

# What a snapshot keeps (Machine.snapshot): the RAM the model maps, read in chunks, kept per non-zero page (page 0 is 0xC0000000's).
SNAP_REGIONS = ((0xC0000000, 0x08000000), (0xFFFF0000, 0x10000), (0x80000000, 0x20000))
SNAP_SKIP = frozenset(("A", "uc", "_reg_read", "_uch", "_reg_buf", "_reg_ref", "_mem_read", "_word_buf",
                       "_pace", "_reg_ids", "profile", "ENTRIES", "_read_ns", "_write_ns", "_cache", "_ram", "_core"))     # the library's handles and the build's places, made again by __init__
SNAP_CHUNK = 0x100000
PAGE = 0x1000
ZERO_PAGE = bytes(PAGE)
ZERO_CHUNK = bytes(SNAP_CHUNK)


def card_in_memory(card):
    """A card whose image is a bytearray in memory (sdcard.MemoryMedium), which a snapshot can hold."""
    return type(card.medium) is MemoryMedium and isinstance(card.medium.data, bytearray)


def _card_pages(data, base):
    """The pages of a card image that differ from `base` (an empty card without one), as an index and the pages."""
    index, pages = [], bytearray()
    for chunk in range(0, len(data), SNAP_CHUNK):
        have = bytes(data[chunk:chunk + SNAP_CHUNK])
        if have == (bytes(base[chunk:chunk + SNAP_CHUNK]) if base is not None else ZERO_CHUNK[:len(have)]):
            continue                    # a whole chunk at once; only a changed one is looked at page by page
        for off in range(0, len(have), PAGE):
            page = have[off:off + PAGE]
            if page != (bytes(base[chunk + off:chunk + off + PAGE]) if base is not None else ZERO_PAGE[:len(page)]):
                index.append(chunk + off)
                pages += page
    return {"index": index, "pages": zlib.compress(bytes(pages), 1)}


def _put(owner, name, value):
    """owner[name] = value, but a dict, list, set, deque or bytearray that is already there is filled in place."""
    held = owner.get(name)
    if type(held) is type(value) and isinstance(held, (dict, set)):
        held.clear()
        held.update(value)
    elif type(held) is type(value) and isinstance(held, (list, bytearray)):
        held[:] = value
    elif type(held) is type(value) and isinstance(held, collections.deque) and held.maxlen == value.maxlen:
        held.clear()
        held.extend(value)
    else:
        owner[name] = value

BOOT_STEPS = (1.0, 2.0, 3.0)   # device times a run can start from a kept boot (bootcache.py)

PANEL_ID = bytes.fromhex("0000000047454c55")   # made up; any value but 0 and all ones
INPUT_LEVEL = 0xFF9030EC  # DSP: audio input level, upper word drawn as 0-5 bars, CLIP above 0x5A7EF811


def pin(bank, number):
    """GPIO bank and pin as (register pair, bit mask)."""
    return bank // 2, 1 << ((bank % 2) * 16 + number)


def blank_flash(mark=SAMPLER_USER_MARK):
    """An erased flash with the user-data mark at 0x220000 and, for the Sampler, a factory sample bank of our own
    (factorybank.py) at 0x800000. The firmware boots from it with empty patterns and no samples, and fills in what
    it needs; the factory bank is what gives each factory slot its own entry, so a sample for one of them can be
    loaded. The synth has no sample slots and keeps its own PCM flash (synth_pcm_flash.py), so it gets no bank."""
    mem = bytearray(b"\xff" * FLASH_SIZE)
    mem[USER_MARK:USER_MARK + 16] = mark + bytes(16 - len(mark))
    if mark == SAMPLER_USER_MARK:
        bank = factorybank.build()
        mem[factorybank.BASE:factorybank.BASE + len(bank)] = bank
    return mem


def hardware_of_flash(flash):
    """"red" or "blue" by the user-data mark of a flash, None when it has neither (erased, or a mark we do not know)."""
    mark = bytes(flash[USER_MARK:USER_MARK + 12]) if flash else b""
    return next((name for name, m in HARDWARE_MARKS.items() if m == mark), None)


def hardware_flash(hardware):
    """A blank flash of the red or the blue hardware."""
    return blank_flash(HARDWARE_MARKS[hardware])


def blank_flash_like(flash):
    """A blank flash of the hardware `flash` belongs to; None (the build decides) for no flash or an unknown mark."""
    hardware = hardware_of_flash(flash)
    return hardware_flash(hardware) if hardware else None


class SysexReader:
    """Complete SysEx messages out of a MIDI byte stream. Realtime bytes and
    channel messages (notes from the pads, clock) are dropped."""

    def __init__(self):
        self.buf = None

    def feed(self, data):
        out = []
        for b in data:
            if b >= 0xF8:
                continue
            if b == 0xF0:
                self.buf = bytearray([b])
            elif self.buf is not None:
                if b == 0xF7:
                    out.append(bytes(self.buf + b"\xf7"))
                    self.buf = None
                elif b & 0x80:
                    self.buf = None
                else:
                    self.buf.append(b)
        return out


class Flash:
    """Serial NOR flash on SPI1, selected while GPIO 2.14 is low.

    An erase or a page program keeps the chip busy (status bit 0, WIP) for FLASH_BUSY_NS after it starts, as a real chip
    does, and a page program clears the write enable as an erase does. While busy the chip takes no command but the status
    read. The firmware's driver polls the status with a 1 us delay (0xC001673C) between polls, at most 10,000 or 4,000,000
    times (0xC001E940 and its two callers on red/HT, read 2026-11-14), so the calling task keeps the CPU. The times are
    typical datasheet values for a SPI NOR of this size, not measured on the device."""

    def __init__(self, image, mark=SAMPLER_USER_MARK):
        self.mem = bytearray(image) if image else blank_flash(mark)
        self.selected = False
        self.cmd = None
        self.buf = []
        self.addr = 0
        self.wel = False
        self.dirty = False          # erased or programmed since the host last saved it
        self.commands = collections.Counter()
        self.now = 0                # device time (ns) of the last select or byte, set by the machine
        self.busy_until = 0         # end of the running erase or program
        self.programmed = False     # a page program took data since the last select

    def busy(self):
        return self.now < self.busy_until

    def select(self, on, now=0):
        self.now = now
        if not on and self.programmed:      # a page program starts when the chip is let go
            self.busy_until = now + FLASH_BUSY_NS["program"]
            self.wel = False
        self.selected = on
        self.cmd, self.buf, self.programmed = None, [], False

    def byte(self, b, now=0):
        self.now = now
        if self.cmd is None:
            self.cmd = b
            self.commands[b] += 1
            if self.busy() and b != 0x05:
                self.cmd = -1               # busy: every command but the status read is ignored
                return 0xFF
            if b == 0x06: self.wel = True
            if b == 0x04: self.wel = False
            return 0xFF
        self.buf.append(b)
        c, n = self.cmd, len(self.buf)
        if c == -1: return 0xFF
        if c == 0x05: return (0x02 if self.wel else 0x00) | (0x01 if self.busy() else 0x00)
        if c == 0x9F: return (0x01, 0x20, 0x18)[min(n - 1, 2)]
        if n == 3:
            self.addr = int.from_bytes(bytes(self.buf), "big")
            if self.wel and c == 0x20: self.erase(0x1000)
            if self.wel and c == 0x52: self.erase(0x8000)
            if self.wel and c == 0xD8: self.erase(0x10000)
            return 0xFF
        if n > 3 and c == 0x03:
            v = self.mem[self.addr]
            self.addr = (self.addr + 1) % FLASH_SIZE
            return v
        if n > 3 and c == 0x02 and self.wel:
            self.mem[self.addr] &= b
            self.dirty = True
            self.programmed = True
            self.addr = (self.addr & ~0xFF) | ((self.addr + 1) & 0xFF)
        return 0xFF

    def erase(self, size):
        start = self.addr & ~(size - 1)
        self.mem[start:start + size] = b"\xff" * size
        self.dirty = True
        self.wel = False
        self.busy_until = self.now + FLASH_BUSY_NS[size]


class Machine:
    def __init__(self, payload, flash=None, profile=None, *, dsp_backend=None):
        """`profile` is the build's Profile (firmware.py); without it the payload is looked at, and a payload that
        is not a Sampler 2.02 build the emulator knows raises firmware.ProfileError."""
        self._dsp_clocked = getattr(dsp_backend, 'host_transport', None) == 'fifo'
        if self._dsp_clocked and not callable(getattr(dsp_backend, 'bind_clock', None)):
            raise ValueError('native HOSTDP FIFO transport requires ARM/DSP clock coupling')
        self.dsp_backend = dsp_backend
        self.profile = profile or identify(payload)
        p = self.profile
        self.ENTRIES = (p.assert_handler, p.flash_read, p.dsp_upload, p.tx_full)
        import unicorn
        from unicorn import arm_const

        if unicorn.__version__ != "2.1.4":
            raise RuntimeError("Install unicorn==2.1.4")
        self.A = arm_const
        uc = self.uc = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_ARM)
        from unicorn.unicorn_py3 import unicorn as _lib
        self._reg_read, self._uch = _lib.uclib.uc_reg_read, uc._uch
        self._reg_buf = ctypes.c_uint32()
        self._reg_ref = ctypes.byref(self._reg_buf)
        self._mem_read = _lib.uclib.uc_mem_read
        self._word_buf = ctypes.create_string_buffer(4)
        self._reg_ids = [getattr(arm_const, f"UC_ARM_REG_R{i}") for i in range(13)] + [arm_const.UC_ARM_REG_SP,
                         arm_const.UC_ARM_REG_LR, arm_const.UC_ARM_REG_PC]
        uc.ctl_set_cpu_model(arm_const.UC_CPU_ARM_926)
        # Page 0 is the first page of the RAM at 0xC0000000, one memory, as on the device: the reset path's write of the
        # IRQ vector literal at 0x34 shows at 0xC0000034 (docs/messungen/2026-10-08-geraeteprotokoll.md, bytes +0x34/+0x35).
        # Windows has no such flags; its mmap of no file is this process's own memory anyway.
        private = {"flags": mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS} if hasattr(mmap, "MAP_PRIVATE") else {}
        self._ram = mmap.mmap(-1, 0x08000000, **private)
        ram = ctypes.addressof(ctypes.c_char.from_buffer(self._ram))
        uc.mem_map_ptr(0xC0000000, 0x08000000, unicorn.UC_PROT_ALL, ram)
        uc.mem_map_ptr(0, 0x1000, unicorn.UC_PROT_ALL, ram)
        uc.mem_write(0xC0000000, payload)
        uc.mem_map(0xFFFF0000, 0x10000, unicorn.UC_PROT_ALL)
        uc.mem_map(0x80000000, 0x20000, unicorn.UC_PROT_ALL)

        self.regs = {}
        self.recent = collections.deque(maxlen=3000)
        self.time_ns = 0
        self._dsp_arm_fraction = 0
        self._dsp_arm_count = 0
        self._dsp_arm_idle = False
        if self._dsp_clocked:
            dsp_backend.bind_clock(0)
        self.insns = 0
        self.pace = PACE           # charge slices at the device's pace (devicetime.Pace), not NS_PER_INSN flat
        self._pace = devicetime.Pace()   # its decoded code is made again after a restore ...
        self.walks = self._pace.walks    # ... the loops that walk through memory are part of the state
        self.ns_per_insn = NS_PER_INSN   # the rate of the next slice (device_rate)
        self._read_ns, self._write_ns = {}, {}   # device ns of a register access, by 4 KiB page
        self.asserts = []
        self.raw, self.enabled, self.cmr = set(), set(), {}
        self.nest_level = GNLR_NONE
        self._tcfg, self._tper = {}, {}      # timer configuration as read from regs; see _wr
        self.timer_last = {}
        self.wd_state = "off"      # watchdog (WDTCR): off, pre (0xA5C6 with WDEN), active (0xDA7E), service (0xA5C6 while active)
        self.wd_since = None       # device time in ns the counter started from wd_count0, None while it does not count
        self.wd_count0 = 0
        self.wd_expire = math.inf  # device time in ns the counter reaches the period
        self.reset = None          # the chip reset by the watchdog: {"cause", "ms"}; the run ends there (reboot() starts again)
        self.deadline, self.poll_stop, self.tx_idle = math.inf, False, False
        # One byte shifts while the next waits in the TX buffer; SPIBUF holds one result.
        self.spi = {b: {"wire": collections.deque(), "buf": 0, "full": False} for b in (SPI0, SPI1)}
        self.uart = {b: {"tx": bytearray(), "rx": collections.deque(), "thre": False, "busy": 0,
                         "wire": collections.deque(), "arrive": 0} for b in EV_UART}
        self.gpio = {}
        self.handshake = 0
        # Pins driven from outside: power button released, no SD card.
        self.inputs = {pin(7, 15): 1, pin(4, 1): 1}
        self.adapter = False       # panel message 7: plug symbol, power switch ignored; meaning open
        self.held = 0              # buttons held at power-on, answer to 0x91; bit n = button n is assumed
        self.panel_version = PANEL_VERSION
        self.powered = True        # false once the firmware lets go of the power hold
        self.report_power = False
        self.flash = Flash(flash, p.user_mark)
        self.image_size = len(payload)     # restore() clears what the payload wrote
        self.image_sha = hashlib.sha256(payload).digest()
        # The device runs what its flash holds there, so the flash holds the image this machine runs; an
        # update then shows as a change of that region, and a restart can boot from it (server.py).
        self.flash.mem[FIRMWARE_AT:FIRMWARE_AT + len(payload)] = payload
        self.sysex, self.midi_seen = SysexReader(), 0
        self.tx_waiting = False
        self.mmc = MMCController()  # no card until insert_card()
        self.mmc_irq_ns = MMC_IRQ_NS   # a check may look at the card interrupt more often (migrate_cases.py)
        self.mmc_cell = -1         # the mmc_irq_ns interval in which the card interrupt was last looked at
        # USB0 (musb.py). It follows every register write; reads and its interrupt only count once a cable is in
        # (usb_connect), so a machine without one runs as before.
        self.usb = musb.MUSB()
        self.usb_sysex = SysexReader()
        self.dsp_ctl, self.dsp_xfer = [], None
        self.dsp_uploads = []      # device time in ms of every DSP program upload, i.e. every DSP boot
        self.dsp_mem = {INPUT_LEVEL: 0, INPUT_LEVEL + 2: 0}     # nothing plugged into the input
        self.leds, self.panel_log = {}, []
        self.backlight = Backlight()   # the display light, GPIO 6.3 to 6.5 (backlight.py)
        self.panel_leds = PanelLeds()   # every LED change with its device time (panel_leds.py)
        self.panel_count = 0       # messages to the panel; since #595 an idle main screen sends none (meter LEDs only on a change)
        self.idle_waits = 0        # slices that ended in the firmware's wait-for-interrupt: an idle device ~3000 a second, a spinning one none
        self.fb = [[0] * 128 for _ in range(8)]
        self.lcd_page = self.lcd_col = 0
        self.lcd_reverse_sent = 0  # how many 0xA6 or 0xA7 the controller has been sent
        self.lcd_reverse = False   # 0xA7 sent: the controller shows every pixel the other way round, 0xA6 normal
        self.lcd_on = True         # 0xAE switches the controller's display off (all pixels clear, RAM kept), 0xAF on again
        self.frames = 0
        self.screens = 0           # display changes, sampled every 100 ms of device time
        self._seen = None
        self.booted = False        # the main screen has been shown; looked at every 100 ms of device time and at the end of a run_until
        self.boot_ms = None        # device time of that look, in ms
        self.midi_dropped = 0      # messages that came before the device had started

        # The loop in C (native_core.py) for the plain machine; a subclass, a DSP worker or the flat rate keeps the Python loop.
        core = native_core.library() if type(self) is Machine and dsp_backend is None and self.pace else None
        if core is not None:
            self.__class__ = _NativeMachine
            self._start_core(core, _lib.uclib, ram, MMIO_REGIONS, TIMERS.values(), {
                "flat_ns": NS_PER_INSN, "poll_ns": POLL_NS, "cycle_ns": devicetime.CYCLE_NS, "mmc_event": MMC_IRQ,
                "light_pins": BACKLIGHT_PINS, "flash_pin": pin(2, 14)[1], "hold_pin": pin(7, 11)[1]})
        else:
            for base, size in MMIO_REGIONS:
                self._mmio_map(base, size)
        # Four firmware entry points are handled here, not by code hooks: a code hook with a Python
        # callback makes every instruction of the run cost about 20 ns more (measured, 2026-10-13).
        # An exit address costs nothing while the code runs; the run stops in front of it.
        uc.ctl_exits_enabled(True)
        uc.ctl_set_exits(list(self.ENTRIES))
        self._cache = None
        if self._dsp_clocked:
            library = _arm_tick_library()
            if library is None:
                uc.hook_add(unicorn.UC_HOOK_CODE, self._dsp_arm_tick)
            else:
                self._native_clock(library)
        elif self.pace and CACHE_SAMPLE:
            library = devicetime.cache_library()
            if library is not None:
                self._cache = devicetime.CacheSample(_lib.uclib, self._uch, library)
                self._cache.flush = uc.ctl_flush_tb

    def _native_clock(self, library):
        """Run _dsp_arm_tick in C (arm_tick.c): the clock fields move into the struct the C hook updates,
        read and written through _NativeClockMachine's properties, so MMIO handlers and other hooks see
        the time of the instruction that runs, as with the Python hook."""
        from unicorn.unicorn_py3 import unicorn as u
        state = {name: self.__dict__.pop(name) for name in _NativeClockMachine.CLOCK}
        self._tick = _ArmTick(budget=NO_BUDGET, stop=ctypes.cast(u.uclib.uc_emu_stop, ctypes.c_void_p).value)
        self._tick_epoch = 0
        self.__class__ = _NativeClockMachine
        for name, value in state.items():
            setattr(self, name, value)
        handle = u.uc_hook_h()
        status = u.uclib.uc_hook_add(self._uch, ctypes.byref(handle), u.uc.UC_HOOK_CODE,
                                     ctypes.cast(library.blech_arm_tick, ctypes.c_void_p),
                                     ctypes.c_void_p(ctypes.addressof(self._tick)), ctypes.c_uint64(1),
                                     ctypes.c_uint64(0))
        if status:
            raise u.UcError(status)
        self._tick_hook = (library, handle)
        self._tick_library, self._foreign_hooks = library, {}
        self._poll_seen, self._poll_skip, self._replay, self._scratch = {}, {}, collections.deque(), None
        add, remove = self.uc.hook_add, self.uc.hook_del

        def hook_add(kind, callback, user_data=None, begin=1, end=0, *args, **kwargs):
            handle = add(kind, callback, user_data, begin, end, *args, **kwargs)
            self._foreign_hooks[handle] = (kind, begin, end)
            return handle

        def hook_del(handle):
            self._foreign_hooks.pop(handle, None)
            return remove(handle)

        self.uc.hook_add, self.uc.hook_del = hook_add, hook_del

    def _dsp_arm_tick(self, uc, address, size, data):
        elapsed = self._dsp_arm_fraction + self.ns_per_insn
        self.time_ns += int(elapsed)
        self._dsp_arm_fraction = elapsed - int(elapsed)
        self._dsp_arm_count += 1

    def _dsp_sync(self):
        if getattr(self, '_dsp_clocked', False):
            self.dsp_backend.advance_to(int(self.time_ns))

    def reg(self, reg_id):
        """A 32-bit register, read straight through the library: Unicorn's reg_read costs about
        1.7 us in Python and the slice loop reads four registers per slice."""
        self._reg_read(self._uch, reg_id, self._reg_ref)
        return self._reg_buf.value

    def _mmio_map(self, base, size):
        """uc.mmio_map with the one Python frame this model needs per access. Unicorn's own wrapper
        adds two, and the firmware makes millions of accesses a second while it polls."""
        from unicorn.unicorn_py3 import unicorn as u
        uc, rd, wr = self.uc, self._rd, self._wr

        def guard(error):
            if uc._hook_exception is None:
                uc._hook_exception = error
            uc.emu_stop()

        def read(handle, off, size, key):
            try:
                return rd(uc, off, size, base)
            except BaseException as error:
                guard(error)
                return 0

        def write(handle, off, size, value, key):
            try:
                wr(uc, off, size, value, base)
            except BaseException as error:
                guard(error)

        rf, wf = u.MMIO_READ_CFUNC(read), u.MMIO_WRITE_CFUNC(write)
        status = u.uclib.uc_mmio_map(uc._uch, base, size, rf, 0, wf, 0)
        if status:
            raise u.UcError(status)
        uc._mmio_callbacks[(base, base + size)] = (rf, wf)       # unicorn keeps no reference of its own

    def insert_card(self, card):
        """Put an SDCard (sdcard.py) into the slot; GPIO 4.1 goes low. Call before running."""
        if hasattr(card, "power_on"):
            card.power_on()                 # the slot powers the card as it goes in
        self.mmc.card = card
        self.inputs[pin(4, 1)] = 0

    def eject_card(self):
        self.mmc.card = None
        self.inputs[pin(4, 1)] = 1

    # ---- snapshots ---------------------------------------------------------
    def snapshot(self, card_base=None):
        """Everything this machine has built up so far, as bytes: the CPU, the RAM pages that are not
        zero, the model's own state and a card in the slot. `from_snapshot` gives a machine that goes on exactly
        as this one would. A card is kept when it is an image in memory (sdcard.MemoryMedium), as its pages that
        differ from `card_base` (the image as it was when the machine started, bootcache.py) or, without it, from
        an empty card. A card on a folder of the host (cardstore.py) is the host's and cannot be kept. Without
        instance methods that someone wrapped around the model (their owner puts them back after restoring)."""
        if self.dsp_backend is not None:
            raise ValueError('Blackfin backend sessions cannot be snapshotted')
        card = self.mmc.card
        if card is not None and not card_in_memory(card):
            raise ValueError("a card on a folder of the host cannot be snapshotted")
        image = card.medium.data if card is not None else None
        if card is not None:
            card.medium.data = b""              # its pages are kept next to the RAM's
        try:
            state = {k: v for k, v in self.model_state().items()
                     if k not in SNAP_SKIP and not isinstance(v, (types.FunctionType, types.MethodType))}
            flash = state.pop("flash")
            state["flash"] = {k: v for k, v in flash.__dict__.items() if k != "mem"}
            state["cache"] = self._cache.state() if self._cache is not None else None
            pages = bytearray()
            index = []
            for base, size in SNAP_REGIONS:
                for chunk in range(0, size, SNAP_CHUNK):
                    data = bytes(self.uc.mem_read(base + chunk, min(SNAP_CHUNK, size - chunk)))
                    if data == ZERO_CHUNK[:len(data)]:
                        continue
                    for off in range(0, len(data), PAGE):
                        page = data[off:off + PAGE]
                        if page != ZERO_PAGE:
                            index.append(base + chunk + off)
                            pages += page
            blob = {
                "ctx": self.uc.context_save(), "state": state,
                "flash_sha": hashlib.sha256(flash.mem).digest(),
                "flash_mem": zlib.compress(bytes(flash.mem), 1) if flash.dirty else None,
                "index": index, "pages": zlib.compress(bytes(pages), 1),
                "card": None if card is None else {"size": len(image), **_card_pages(image, card_base)},
            }
            return pickle.dumps(blob, pickle.HIGHEST_PROTOCOL)
        finally:
            if card is not None:
                card.medium.data = image

    @classmethod
    def from_snapshot(cls, snap, payload, flash=None):
        """A machine in the state `snapshot` was taken in. `payload` and `flash` are what the original was
        made with (the snapshot holds only what changed since); a kept card comes into the slot as well, from an
        empty card (a snapshot with `card_base` needs that card: `restore`)."""
        m = cls(payload, flash)
        card = pickle.loads(snap).get("card")
        if card is not None:
            m.insert_card(SDCard(MemoryMedium(bytearray(card["size"]))))
        m.restore(snap)
        return m

    def restore(self, snap):
        """Put this machine into the state `snapshot` was taken in. It has to be made with the same payload and
        flash and not have run, and a card in its slot has to be the image the snapshot's `card_base` was (an empty
        one without). The objects the caller may hold stay the same: the machine, its flash, the card and its
        image, and the dicts, lists and sets of the model."""
        if self.dsp_backend is not None:
            raise ValueError('Blackfin backend sessions cannot restore snapshots')
        blob = pickle.loads(snap)
        uc = self.uc
        if blob["flash_mem"] is not None:
            self.flash.mem[:] = zlib.decompress(blob["flash_mem"])
        elif hashlib.sha256(self.flash.mem).digest() != blob["flash_sha"]:
            raise ValueError("the snapshot was taken with another flash")
        held_card = self.mmc.card
        if (blob.get("card") is None) != (held_card is None):
            raise ValueError("the snapshot and this machine differ in the card in the slot")
        if held_card is not None and (not card_in_memory(held_card) or len(held_card.medium.data) != blob["card"]["size"]):
            raise ValueError("the card in the slot is not the snapshot's")
        uc.mem_write(0xC0000000, bytes(self.image_size))  # what the machine was built with and the RAM then changed
        pages = zlib.decompress(blob["pages"])
        for i, at in enumerate(blob["index"]):
            uc.mem_write(at, pages[i * PAGE:(i + 1) * PAGE])
        uc.context_restore(blob["ctx"])
        state = blob["state"]
        flash_state = state.pop("flash")
        mmc = state.pop("mmc")
        cache = state.pop("cache", None)
        for k, v in state.items():
            self.put_state(k, v)
        if self._cache is not None and cache is not None:
            self._cache.restore(cache)
        self.flash.__dict__.update(flash_state)
        kept_card, mmc.card = mmc.card, held_card
        held_mmc = self.mmc
        held_mmc.__dict__.update(mmc.__dict__)
        if held_card is not None:
            medium, data = held_card.medium, held_card.medium.data
            held_card.__dict__.update({**kept_card.__dict__, "medium": medium})
            medium.__dict__.update({**kept_card.medium.__dict__, "data": data})
            changed = zlib.decompress(blob["card"]["pages"])
            for i, at in enumerate(blob["card"]["index"]):
                data[at:at + PAGE] = changed[i * PAGE:(i + 1) * PAGE]

    def model_state(self):
        """The machine's attributes by name, each a plain value of the model (native_core.py keeps some of them in C)."""
        return self.__dict__

    def put_state(self, name, value):
        _put(self.__dict__, name, value)

    # ---- register access ---------------------------------------------------
    def _rd(self, uc, off, size, base):
        a = base + off
        self.recent.append(a)
        timer = TIMER_COUNTERS.get(a)
        if timer:                                    # the hottest read: firmware delay loops
            self.time_ns += self.read_ns(a)          # poll_time(a)
            if self.time_ns >= self.deadline:
                self.poll_stop = True
                uc.emu_stop()
            return self.timer_count(*timer) & 0xFFFFFFFF
        if self.pace and not self._dsp_clocked:
            self.time_ns += self.read_ns(a)
        return self._model_read(a, size)

    def _model_read(self, a, size):
        """What the register at `a` answers, its time already spent."""
        if MMC <= a < MMC + 0x100:
            return self.mmc.read(a - MMC, size) & 0xFFFFFFFF
        if musb.BASE <= a < musb.BASE + musb.SIZE and self.usb.connected:
            return self.usb.read(a - musb.BASE, size, self.time_ns) & 0xFFFFFFFF
        v = self.read(a)
        return (self.regs.get(a, 0) if v is None else v) & 0xFFFFFFFF

    def _wr(self, uc, off, size, value, base):
        a = base + off
        self.recent.append(a)
        if self.pace and not self._dsp_clocked:
            self.time_ns += self.write_ns(a)
        self._model_write(a, value, size)

    def _model_write(self, a, value, size):
        if MMC <= a < MMC + 0x100:
            self.mmc.write(a - MMC, value, size)
            return
        if musb.BASE <= a < musb.BASE + musb.SIZE:
            self.usb.write(a - musb.BASE, value, size, self.time_ns)
            if self.usb.connected:
                self.deadline = min(self.deadline, self.usb.wake)
                return
        if not self.write(a, value):
            self.regs[a] = value
            if a & ~0xFFF in TIMERS:             # the timers' configuration is read far more often than it is written
                self._tcfg.clear()
                self._tper.clear()

    def read(self, a):
        timer = TIMER_COUNTERS.get(a)
        if timer:
            self.poll_time(a)
            return self.timer_count(*timer)
        if a == WDTCR:                               # WDKEY reads 0
            return WDEN if self.wd_state != "off" else 0
        if a == DSP_CTRL:
            self._dsp_sync()
            return self.dsp_backend.status() if self.dsp_backend is not None else 0x85
        if a == DSP_DATA: return self.dsp_read()
        if a in (SPI0 + 0x40, SPI1 + 0x40):          # SPIBUF, RXEMPTY once read
            s = self.spi[a - 0x40]
            self.spi_settle(s)
            if s["full"]:
                s["full"] = False
                return s["buf"]
            return s["buf"] | 0x80000000
        if a in (SPI0 + 0x10, SPI1 + 0x10):          # SPIFLG
            s = self.spi[a - 0x10]
            self.spi_settle(s)
            return 0x200 | (0x100 if s["full"] else 0)
        base = a & ~0xFF
        if base in self.uart:
            u, reg = self.uart[base], a & 0xFF
            if reg == 0x00: return u["rx"].popleft() if u["rx"] else 0
            if reg == 0x14: return (0 if u["busy"] else 0x60) | (1 if u["rx"] else 0)
            if reg == 0x08:
                ier = self.regs.get(base + 0x04, 0)
                fifo = 0xC0 if self.regs.get(base + 0x08, 0) & 1 else 0
                if ier & 1 and u["rx"]: return fifo | 0x04
                if ier & 2 and u["thre"]:
                    u["thre"] = False
                    return fifo | 0x02
                return fifo | 0x01
        if GPIO <= a < GPIO + 0x100:
            return self.gpio_read(a - GPIO)
        if a == 0x01E00004: return self.regs.get(a, 0) & ~1          # USB reset clears itself
        if a == CFGCHIP2: return self.regs.get(a, 0) | 0x20000        # USB PHY clock good
        if a == 0x01E00460:
            # OTGMODE 2 in CFGCHIP2 forces device mode; the chip then reports a
            # session by itself. No cable is modelled.
            forced = (self.regs.get(CFGCHIP2, 0) >> 13) & 3 == 2
            return self.regs.get(a, 0) | (1 if forced else 0)
        if a in (AINTC + 0x900, AINTC + 0x904):     # HIPIR1 / HIPIR2
            return self.highest(fiq=a == AINTC + 0x900)
        if a == GNLR:
            return self.nest_level
        return None

    def write(self, a, v):
        if a == WDTCR:
            self.watchdog_write(v)
            return True
        if self.dsp_backend is not None and a in (DSP_CTRL, DSP_DATA):
            self._dsp_sync()
            if a == DSP_CTRL:
                self.dsp_backend.control(v)
            else:
                self.dsp_backend.write_word(v)
            return True
        if a == DSP_CTRL:
            if not self.dsp_ctl and v & 0xFFFF == DSP_SYNC:      # Korg's build writes a lone sync word between frames
                return True
            self.dsp_ctl.append(v & 0xFFFF)
            if len(self.dsp_ctl) == 7:
                cmd, lo, hi, count = self.dsp_ctl[:4]
                self.dsp_xfer = [cmd, (hi << 16) | lo, count]
                self.dsp_ctl = []
            return True
        if a == DSP_DATA:
            if self.dsp_xfer and self.dsp_xfer[2] > 0:
                self.dsp_xfer[1] += 2
                self.dsp_xfer[2] -= 1
            return True
        if a in (SPI0 + 0x38, SPI0 + 0x3C, SPI1 + 0x38, SPI1 + 0x3C):
            base = a & ~0xFF
            s = self.spi[base]
            if base == SPI0:
                self.lcd(v & 0xFF)
            if len(s["wire"]) >= 2:
                s["buf"], s["full"] = s["wire"].popleft(), True
            s["wire"].append(self.flash.byte(v & 0xFF, self.time_ns) if base == SPI1 and self.flash.selected else 0)
            return True
        base = a & ~0xFF
        if base in self.uart:
            u, reg = self.uart[base], a & 0xFF
            if reg == 0x00:
                # The holding register empties only when the byte is out; the
                # interrupt handler gives up after eight rounds in one go.
                u["tx"].append(v & 0xFF)
                u["thre"], u["busy"] = False, self.time_ns + BYTE_NS[base]
                self.deadline = min(self.deadline, u["busy"])
                if base == UART0 and len(u["tx"]) % 5 == 0:
                    self.panel(bytes(u["tx"][-5:]))
                return True
            if reg == 0x04:
                if v & 2 and not self.regs.get(a, 0) & 2 and not u["busy"]: u["thre"] = True
                self.regs[a] = v
                return True
        if GPIO <= a < GPIO + 0x100:
            self.regs[a] = v
            self.gpio_write(a - GPIO, v)
            return True
        if AINTC <= a < AINTC + 0x2000:
            off = a - AINTC
            if off == 0x20: self.raw.add(v & 0x7F)
            elif off == 0x24: self.raw.discard(v & 0x7F)
            elif off == 0x28: self.enabled.add(v & 0x7F)
            elif off == 0x2C: self.enabled.discard(v & 0x7F)
            elif off == 0x1C: self.nest_level = v & 0x1FF
            elif 0x200 <= off < 0x210: self._bits(self.raw, off - 0x200, v, True)
            elif 0x280 <= off < 0x290: self._bits(self.raw, off - 0x280, v, False)
            elif 0x300 <= off < 0x310: self._bits(self.enabled, off - 0x300, v, True)
            elif 0x380 <= off < 0x390: self._bits(self.enabled, off - 0x380, v, False)
            elif 0x400 <= off < 0x500:
                for i in range(4): self.cmr[off - 0x400 + i] = (v >> (8 * i)) & 0xFF
            self.regs[a] = v
            return True
        return False

    @staticmethod
    def _bits(target, word_off, v, add):
        for i in range(32):
            if v >> i & 1:
                (target.add if add else target.discard)(word_off * 8 + i)

    def spi_settle(self, s):
        # The SPI driver writes the next byte before it collects the previous one.
        # Each poll lets the oldest byte on the wire finish into SPIBUF.
        if s["wire"]:
            s["buf"], s["full"] = s["wire"].popleft(), True

    # ---- GPIO ----------------------------------------------------------------
    def gpio_read(self, off):
        if off < 0x10: return self.regs.get(GPIO + off, 0)
        pair, reg = divmod(off - 0x10, 0x28)
        w = self.gpio.get(pair, 0)
        if reg == 0x04: return w
        if reg == 0x10:
            for (p, bit), level in self.inputs.items():
                if p == pair: w = (w | bit) if level else (w & ~bit)
            if pair == 2:                # GPIO 4.0, the lock switch of the card: high = write protected (the firmware's disk status, 0xC0016DB8)
                w = (w | 1) if getattr(self.mmc.card, "write_protect", False) else (w & ~1)
            if pair == 3:
                if getattr(self.dsp_backend, 'host_transport', None) == 'fifo':
                    self._dsp_sync()
                    w = (w & ~2) | (self.dsp_backend.frdy() << 1)
                else:
                    self.handshake ^= 2
                    w = (w & ~2) | self.handshake
            return w
        return self.regs.get(GPIO + off, 0)

    def gpio_write(self, off, v):
        if off < 0x10: return
        pair, reg = divmod(off - 0x10, 0x28)
        old = w = self.gpio.get(pair, 0)
        if reg == 0x04: w = v
        elif reg == 0x08: w |= v
        elif reg == 0x0C: w &= ~v
        self.gpio[pair] = w & 0xFFFFFFFF
        if pair == 3 and reg in (0x04, 0x08, 0x0C) and ((old ^ w) | v) & BACKLIGHT_PINS:
            self.backlight.write(self.time_ns, w & BACKLIGHT_PINS)
        if pair == 1 and (old ^ w) & 0x4000:        # GPIO 2.14: flash chip select
            self.flash.select(not w & 0x4000, self.time_ns)
        hold = pin(7, 11)[1]
        if pair == 3 and old & hold and not w & hold:   # GPIO 7.11: power hold let go
            self.powered = False
            self.backlight.off(self.time_ns)
            self.fb = [[0] * 128 for _ in range(8)]
            self.lcd_reverse = False
            self.lcd_on = True
            self.uc.emu_stop()

    def gpio_out(self, bank, number):
        p, bit = pin(bank, number)
        return 1 if self.gpio.get(p, 0) & bit else 0

    # ---- DSP host port -------------------------------------------------------
    def dsp_read(self):
        if self.dsp_backend is not None:
            self._dsp_sync()
            return self.dsp_backend.read_word()
        # Transfers start with 7 control words [0xA9 read | 0xAB write, address low,
        # address high, count of 16-bit words, 2, 0, 0]. Unmodelled words read 0,
        # which leaves bit 31 of the DSP outboxes clear, so the CPU stops waiting.
        x = self.dsp_xfer
        if not x or x[2] <= 0: return 0
        addr = x[1]
        x[1] += 2
        x[2] -= 1
        return self.dsp_mem.get(addr, 0)

    # ---- panel controller: UART0, 5-byte messages ----------------------------
    def panel(self, msg):
        self.panel_count += 1
        rx = self.uart[UART0]["wire"]
        if msg[0] == 0x80:
            rx.extend(bytes([0x80, 0, 0, 0, self.panel_version]))
            self.report_power = True
        elif msg[0] == 0x91:
            # Big-endian words; 0x91 carries buttons 0x00-0x1F, 0x92 the rest (0xC0028040).
            rx.extend(b"\x91" + (self.held & 0xFFFFFFFF).to_bytes(4, "big")
                      + b"\x92" + (self.held >> 32).to_bytes(4, "big"))
        elif msg[0] == 0x90:
            # The panel's 64-bit identity, low word in 0xA0, high in 0xA1. With an
            # empty record at flash 0x7EF000 the firmware stores this one there.
            rx.extend(bytes([0xA0]) + PANEL_ID[4:] + bytes([0xA1]) + PANEL_ID[:4])
        elif msg[0] == 0x00:
            self.leds[msg[1]] = msg[2]
            self.panel_leds.message(self.time_ns + BYTE_NS[UART0], msg[1], msg[2])   # the last byte is out one byte time later
        if self.report_power and msg[0] != 0x80:
            # The power source follows the version handshake. Boot asks twice;
            # only the application, the second time, takes it in.
            self.report_power = False
            self.send([0x07, 1 if self.adapter else 0, 0, 0, 0])
        self.panel_log.append(msg)

    def send(self, msg):
        """A 5-byte message from the panel, as if a control was used."""
        self.receive(UART0, msg)

    def battery(self, raw):
        """Panel message 6 with a battery reading: the firmware's battery model keeps it (+0x320) and takes its level from the
        threshold table of the Global BATTERY TYPE (docs/messungen/2026-11-16-batterie-prozent.md). 1 is the power key and 0
        reads as empty, so a reading is 2 to 255; on battery one at or below the table's last threshold switches off."""
        if not 2 <= raw <= 255:
            raise ValueError(f"a battery reading is 2 to 255, not {raw} (1 is the power key)")
        self.send([0x06, raw, 0, 0, 0])

    def power_source(self, adapter):
        """Panel message 7: mains power (the plug symbol) or battery, as the panel reports a plug put in or pulled."""
        self.adapter = bool(adapter)
        self.send([0x07, 1 if adapter else 0, 0, 0, 0])

    def receive(self, base, data):
        """Bytes coming in on a UART line; they arrive one byte time apart."""
        self.uart[base]["wire"].extend(bytes(data))

    def u32(self, addr):
        return struct.unpack("<I", bytes(self.uc.mem_read(addr, 4)))[0]

    def screen(self):
        """Number of the screen the firmware shows, None while there is no screen manager yet."""
        try:
            mgr = self.u32(self.profile.screens)
            return self.u32(mgr + 0x2C) if mgr else None
        except Exception:                # unmapped: not our firmware, or too early
            return None

    def midi(self, data):
        """A MIDI message into the DIN input. Returns False when it was dropped.

        Nothing can send MIDI to a device that has not started, so a message that comes before the main
        screen is dropped. The firmware does not take it: the receive interrupt before the MIDI handler
        exists ends in the assertion at MidiHandler.cpp line 85 (measured, MIDI at 40 ms of device time)."""
        if not self.booted:
            self.midi_dropped += 1
            return False
        self.receive(UART1, data)
        return True

    def midi_out(self):
        """SysEx messages the firmware sent on DIN out since the last call."""
        tx = self.uart[UART1]["tx"]
        new, self.midi_seen = bytes(tx[self.midi_seen:]), len(tx)
        return self.sysex.feed(new)

    def usb_connect(self):
        """Plug the USB cable into a computer. It enumerates the device as soon as the firmware connects (SOFTCONN)."""
        self.usb.connect(self.time_ns)

    def usb_midi(self, data):
        """MIDI messages from the computer over USB, as USB-MIDI event packets on endpoint 1. They wait in the host
        until the device is configured and takes them, up to 512 bytes a packet."""
        self.usb.send(musb.midi_events(data), self.time_ns)

    def usb_midi_out(self):
        """SysEx messages the firmware sent to the computer over USB since the last call."""
        new = musb.midi_bytes(self.usb.received)
        del self.usb.received[:len(self.usb.received) // 4 * 4]
        return self.usb_sysex.feed(new)

    def press(self, button, down=True):
        self.send([0x00, button, 1 if down else 0, 0, 0])

    # ---- display: SPI0, command or data by GPIO 8.1 --------------------------
    def lcd(self, b):
        if self.gpio_out(8, 1):
            if self.lcd_col < 128: self.fb[self.lcd_page][self.lcd_col] = b
            self.lcd_col += 1
        elif 0xB0 <= b <= 0xB7:
            self.lcd_page = b - 0xB0
            if self.lcd_page == 0: self.frames += 1
        elif 0x10 <= b <= 0x1F:
            self.lcd_col = (self.lcd_col & 0x0F) | ((b & 0x0F) << 4)
        elif b <= 0x0F:
            self.lcd_col = (self.lcd_col & 0xF0) | b
        elif b in (0xA6, 0xA7):
            self.lcd_reverse = b == 0xA7
            self.lcd_reverse_sent += 1
        elif b in (0xAE, 0xAF):
            self.lcd_on = b == 0xAF

    def shown(self):
        """The display as the panel shows it, page-major bytes with a set bit for a dark pixel: the controller RAM, or its
        complement after 0xA7 (reverse display); nothing after 0xAE (display off)."""
        if not self.lcd_on:
            return bytes(1024)
        flat = b"".join(map(bytes, self.fb))
        return bytes(b ^ 0xFF for b in flat) if self.lcd_reverse else flat

    def png(self, path, scale=4):
        """The display as a PNG: a set pixel black, a clear one transparent, so the viewer's background shows through
        it as the backlight does through a clear cell (grey with alpha)."""
        rows = b""
        shown = self.shown()
        for y in range(64):
            line = b"".join(b"\0\xff" if (shown[(y // 8) * 128 + x] >> (y % 8)) & 1 else b"\0\0"
                            for x in range(128) for _ in range(scale))
            rows += (b"\0" + line) * scale

        def chunk(t, d):
            return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
        Path(path).write_bytes(b"\x89PNG\r\n\x1a\n"
                               + chunk(b"IHDR", struct.pack(">IIBBBBB", 128 * scale, 64 * scale, 8, 4, 0, 0, 0))
                               + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))

    # ---- interrupts ----------------------------------------------------------
    def highest(self, fiq=False):
        """The pending, enabled interrupt with the highest priority (lowest CMR channel), 0x80000000 for none.

        An IRQ whose channel number is the global nesting level (GNLR) or higher is held back until the level drops, as
        the AM1808's controller does by its manual (not measured on the device). Korg's IRQ dispatcher
        (0xC00013D0 on the synth, 0xC00015B0 on red/HT) disables the line it serves, sets GNLR to that line's channel and
        enables IRQs before it calls the handler, so only a higher priority line nests; it puts the old level back
        afterwards. Without the level, a lower line nested inside a handler that itself had interrupted the DIN send
        handler halfway through its count update (0xC00206BC to 0xC00206CC on the synth), and the line's send queue lost a
        byte: every reply longer than the 1024-byte queue came out broken."""
        live = [i for i in self.raw & self.enabled if (self.cmr.get(i, 0) < 2) == fiq
                and (fiq or self.cmr.get(i, 0) < self.nest_level)]
        return min(live, key=lambda i: (self.cmr.get(i, 0), i)) if live else 0x80000000

    def read_ns(self, a):
        """Device ns a read of the register at `a` costs: devicetime.periph_read_ns, POLL_NS flat or in the DSP-coupled run
        (its poll-ahead times the reads by the instructions alone)."""
        if not self.pace or self._dsp_clocked:
            return POLL_NS
        ns = self._read_ns.get(a >> 12)
        if ns is None:
            ns = self._read_ns[a >> 12] = devicetime.periph_read_ns(a)
        return ns

    def write_ns(self, a):
        ns = self._write_ns.get(a >> 12)
        if ns is None:
            ns = self._write_ns[a >> 12] = devicetime.periph_write_ns(a)
        return ns

    def poll_time(self, a):
        """A polling loop reading the timer at `a` lets time pass, but not past the next timer edge, UART byte or card answer."""
        self.time_ns += self.read_ns(a)
        if self.time_ns >= self.deadline:
            self.poll_stop = True
            self.uc.emu_stop()

    # ---- watchdog: Timer64P1 resets the chip ---------------------------------
    def watchdog_write(self, v):
        """A write to WDTCR. Only in watchdog mode (TGCR timer mode 2) does it do anything."""
        key = v >> 16 & 0xFFFF
        tgcr = self.regs.get(WD_TIMER + 0x24, 0)
        state = self.wd_state
        if state == "off":
            if (tgcr >> 2) & 3 == 2 and v & WDEN and key == WD_KEY1:
                self.wd_state = "pre"
        elif state == "pre":
            if key == WD_KEY2:
                lo, hi = self.regs.get(WD_TIMER + 0x10, 0), self.regs.get(WD_TIMER + 0x14, 0)
                self._watchdog_start(hi << 32 | lo)
                self.wd_state = "active"
        elif state == "active" and key == WD_KEY1:
            self.wd_state = "service"
        elif state == "service" and key == WD_KEY2:
            self._watchdog_start(0)
            self.wd_state = "active"
        elif not (state == "service" and key == WD_KEY1):
            self.watchdog_reset("key")
            self.uc.emu_stop()                       # the write is the last thing the chip does
        self._tcfg.clear()
        self._tper.clear()

    def _watchdog_start(self, count):
        prd = self.regs.get(WD_TIMER + 0x1C, 0) << 32 | self.regs.get(WD_TIMER + 0x18, 0)
        hz = TIMERS[WD_TIMER][0]
        self.wd_since, self.wd_count0 = self.time_ns, count
        self.wd_expire = self.time_ns + max(0, prd - count) / hz * 1e9

    def watchdog_count(self, upper):
        """TIM12 (TIM34 when `upper`) of the running watchdog counter."""
        count = self.wd_count0 + int((self.time_ns - self.wd_since) * TIMERS[WD_TIMER][0] / 1e9)
        return count >> 32 if upper else count & 0xFFFFFFFF

    def watchdog_reset(self, cause):
        """The chip resets: nothing runs on. `reboot()` gives the machine that starts again."""
        if self.reset is None:
            self.reset = {"cause": cause, "ms": round(self.time_ns / 1e6, 3)}
            self.wd_expire = math.inf

    def reboot(self):
        """A new machine as the chip starts again after the reset: what the flash holds now, with this flash and card. Not
        modelled: whether the power hold (GPIO 7.11, cleared by the reset) keeps the device on, and RAM the reset leaves."""
        image = bytes(self.flash.mem[FIRMWARE_AT:FIRMWARE_AT + self.image_size])
        same = hashlib.sha256(image).digest() == self.image_sha
        m = Machine(image, bytes(self.flash.mem), self.profile if same else None)
        m.adapter, m.panel_version = self.adapter, self.panel_version
        if self.mmc.card is not None:
            m.insert_card(self.mmc.card)
        return m

    def timer_count(self, base, hz, upper):
        """TIM12 (TIM34 when `upper`) as the device shows it: 0 while that half is in reset or not enabled, and
        for a timer the firmware sets to watchdog mode (TGCR timer mode 2: 0x01C21000, measured on the device,
        whose counter stays 0) until the watchdog is armed (watchdog_count); else counting at hz from time 0, wrapping at PRD + 1 in continuous mode."""
        cfg = self._tcfg.get((base, upper))
        if cfg is None:
            tgcr, tcr = self.regs.get(base + 0x24, 0), self.regs.get(base + 0x20, 0)
            mode = 0 if (tgcr >> 2) & 3 == 2 or not tgcr >> upper & 1 else (tcr >> (22 if upper else 6)) & 3
            cfg = self._tcfg[(base, upper)] = (mode, self.regs.get(base + (0x1C if upper else 0x18), 0) or 0xFFFFFFFF)
        mode, prd = cfg
        if not mode:
            return self.watchdog_count(upper) if base == WD_TIMER and self.wd_since is not None else 0
        ticks = int(self.time_ns * hz / 1e9)
        return ticks % (prd + 1) if mode == 2 else min(ticks, prd)

    def timer_period(self, base):
        """Period in ns of a timer that raises its interrupt (TINT12 enabled, continuous), else None."""
        try:
            return self._tper[base]
        except KeyError:
            pass
        period = None
        if self.regs.get(base + 0x44, 0) & 1 and (self.regs.get(base + 0x20, 0) >> 6) & 3 == 2:
            period = (self.regs.get(base + 0x18, 0) + 1) / TIMERS[base][0] * 1e9
        self._tper[base] = period
        return period

    def next_event(self):
        """Device time in ns of the next timer edge, UART byte or card interrupt, inf when none is pending."""
        at = [self.wd_expire]
        for base in TIMERS:
            period = self.timer_period(base)
            if period is not None:
                at.append((int(self.time_ns // period) + 1) * period)
        for u in self.uart.values():
            if u["busy"]: at.append(u["busy"])
            if u["wire"]: at.append(u["arrive"])
        # A card chunk that is ready is raised at the next mmc_irq_ns cell (lines()). Without it an idle CPU that waits for
        # the card slept to the next timer edge: with the short handler slices of the nesting level (GNLR) it idles there
        # far more often, and SOFTWARE UPDATE read SYSTEM.VSB at a third of the speed.
        if self.mmc.irq():
            at.append((self.time_ns // self.mmc_irq_ns + 1) * self.mmc_irq_ns)
        if self.mmc.busy_until is not None:
            at.append(max(self.mmc.busy_until, self.time_ns + 1))
        if self.usb.connected:
            at.append(self.usb.wake)
        return min(at)

    def slice_length(self, in_isr):
        """Instructions to run next: at most SLICE, ending where the next timer edge or UART byte
        falls so that it happens at its own time, and short while a handler runs so that the next
        pending interrupt is taken when it returns, as the controller does, not one slice later. Korg's handlers run
        in SVC mode behind the dispatcher, which has set a nesting level (GNLR) until they return: short then as well,
        or a line the level holds back waits for the next slice end and a line of higher priority that comes again
        by then is taken first every time (the 1 kHz tick starved behind TIMER64P2 with long slices)."""
        self.deadline = self.next_event()
        left = self.deadline - self.time_ns
        # Also short while IRQs are masked with a line pending: the scheduler's exit path after a handler runs in SVC with
        # IRQs off, and a long slice from there let TIMER64P2 come again first every time (1 kHz tick starved, 2026-11-18).
        masked = self.reg(self.A.UC_ARM_REG_CPSR) & 0x80 and self.raw & self.enabled
        short = in_isr or self.nest_level < GNLR_NONE or masked
        return max(1, min(ISR_STEP if short else SLICE, math.ceil(left / self.ns_per_insn) if left < math.inf else SLICE))

    def device_rate(self, cpsr):
        """ns per instruction for the code at pc: NS_PER_INSN, or with `pace` the device's rate for it
        (devicetime.Pace). Thumb code runs at NS_PER_INSN."""
        if not self.pace or cpsr & 0x20:
            return NS_PER_INSN
        pc = self.reg(self.A.UC_ARM_REG_PC)
        if self._mem_read(self._uch, pc, self._word_buf, 4):
            return NS_PER_INSN
        word = int.from_bytes(self._word_buf.raw, "little")
        return self._pace.rate(pc, word, lambda n: self.reg(self._reg_ids[n]), self.time_ns, self._code)

    def _code(self, at, count):
        """`count` instruction words from `at`, fewer where the memory ends."""
        try:
            data = bytes(self.uc.mem_read(at, 4 * count))
        except Exception:
            return [int.from_bytes(self._word_buf.raw, "little")]
        return struct.unpack(f"<{count}I", data)

    def waiting(self, pc):
        """True when the slice ended in a wait: wait-for-interrupt (mcr p15, 0, Rd, c7, c0, 4) just
        executed, or the UART send loop gave up its slice."""
        if self.tx_idle:
            return True
        if pc < 4 or self.reg(self.A.UC_ARM_REG_CPSR) & 0x20:
            return False
        return int.from_bytes(self.uc.mem_read(pc - 4, 4), "little") & 0xFFFF0FFF == 0xEE070F90

    def lines(self):
        for base, u in self.uart.items():
            if u["busy"] and self.time_ns >= u["busy"]:
                u["thre"], u["busy"] = True, 0
            # The interrupt handler gives up after eight rounds, so a whole
            # message landing in the receiver at once aborts the firmware.
            if u["wire"] and self.time_ns >= u["arrive"]:
                u["rx"].append(u["wire"].popleft())
                u["arrive"] = self.time_ns + BYTE_NS[base]
            ier = self.regs.get(base + 0x04, 0)
            if (ier & 1 and u["rx"]) or (ier & 2 and u["thre"]):
                self.raw.add(EV_UART[base])
        for base, (hz, event) in TIMERS.items():
            period = self.timer_period(base)
            if period is None: continue
            n = int(self.time_ns // period)
            if n != self.timer_last.get(base, n):
                self.raw.add(event)
            self.timer_last[base] = n
        cell = self.time_ns // self.mmc_irq_ns
        if cell != self.mmc_cell:
            self.mmc_cell = cell
            if self.mmc.irq():
                self.raw.add(MMC_IRQ)
                self.mmc.raised()
        if self.usb.connected:
            if self.time_ns >= self.usb.wake:
                self.usb.service(self.time_ns)
            if self.usb.irq():
                self.raw.add(musb.IRQ)

    def _irq_line(self):
        return bool(self.regs.get(AINTC + 0x10, 0) & 1
                    and self.regs.get(AINTC + 0x1500, 0) & 2
                    and not self.highest() & 0x80000000)

    def irq(self):
        uc, A = self.uc, self.A
        cpsr = self.reg(A.UC_ARM_REG_CPSR)
        if cpsr & 0x80 or not self._irq_line(): return
        if getattr(self, '_dsp_clocked', False):
            self._dsp_arm_idle = False
        pc = self.reg(A.UC_ARM_REG_PC)
        uc.reg_write(A.UC_ARM_REG_CPSR, (cpsr & ~0x3F) | 0x92)
        uc.reg_write(A.UC_ARM_REG_SPSR, cpsr)
        uc.reg_write(A.UC_ARM_REG_LR, pc + 4)
        uc.reg_write(A.UC_ARM_REG_PC, 0x18)

    # ---- running -------------------------------------------------------------
    def service(self):
        """The CPU stands in front of one of ENTRIES (an exit address: the run stops there before the
        instruction, and starting there again stops at once). Do what the model does for it, then move
        on. Returns True when the slice is over."""
        uc, A = self.uc, self.A
        pc = uc.reg_read(A.UC_ARM_REG_PC)
        p = self.profile
        if pc == p.assert_handler:
            self._assert()
            return True
        if pc == p.tx_full:
            # On the device the transmit interrupt empties the queue while this loop
            # spins; here interrupts come only between slices, so end the slice.
            # It is reached again when the slice resumes at this address; let that pass.
            self.tx_waiting = not self.tx_waiting
            if self.tx_waiting:
                self.tx_idle = True
                return True
        elif pc == p.flash_read and self._flash_read():
            return False
        elif pc == p.dsp_upload:
            self._dsp_upload()
            return False
        self.step_over(pc)
        return False

    def step_over(self, pc):
        """Run the one instruction at an exit address."""
        uc = self.uc
        uc.ctl_exits_enabled(False)
        try:
            uc.emu_start(pc, pc + 4, count=1)
        finally:
            uc.ctl_exits_enabled(True)

    def _assert(self):
        uc = self.uc
        r1, r2 = uc.reg_read(self.A.UC_ARM_REG_R1), uc.reg_read(self.A.UC_ARM_REG_R2)
        try:
            name = bytes(uc.mem_read(r1, 80)).split(b"\0")[0].decode("latin1")
        except Exception:
            name = "?"
        polled = [hex(a) for a, _ in collections.Counter(self.recent).most_common(3)]
        self.asserts.append({"file": name, "line": r2, "polled": polled})

    def _flash_read(self):
        # Byte by byte over the SPI model, booting reads 4 MiB of patterns at
        # about a tenth of device speed; the same bytes copied in one go.
        # True when done, False to let the driver run (out of range).
        uc, A = self.uc, self.A
        start, length, dest = (uc.reg_read(r) for r in (A.UC_ARM_REG_R1, A.UC_ARM_REG_R2, A.UC_ARM_REG_R3))
        if start + length > FLASH_SIZE:
            return False
        uc.mem_write(dest, bytes(self.flash.mem[start:start + length]))
        self.flash.commands[0x03] += 1
        uc.reg_write(A.UC_ARM_REG_R0, 1)
        uc.reg_write(A.UC_ARM_REG_PC, uc.reg_read(A.UC_ARM_REG_LR))
        return True

    def _dsp_upload(self):
        uc = self.uc
        if self.dsp_backend is not None:
            self._dsp_sync()
            address = uc.reg_read(self.A.UC_ARM_REG_R1)
            count = uc.reg_read(self.A.UC_ARM_REG_R2)
            if not 0 < count <= 1 << 20:
                raise ValueError('invalid Blackfin boot stream length')
            self.dsp_backend.boot(bytes(uc.mem_read(address, count)))
        self.dsp_uploads.append(round(self.time_ns / 1e6, 2))
        uc.reg_write(self.A.UC_ARM_REG_R0, 1)
        uc.reg_write(self.A.UC_ARM_REG_PC, uc.reg_read(self.A.UC_ARM_REG_LR))

    def run_slice(self, limit=math.inf):
        """Run the CPU for one slice and let device time pass, an idle CPU up to the next event
        but not past limit (ns). Returns the time the slice began."""
        uc, A = self.uc, self.A
        if self._dsp_clocked:
            limit = min(limit, self.time_ns + 1000000)
            if self._dsp_arm_idle:
                if not self._irq_line():
                    start = self.time_ns
                    self.time_ns = max(self.time_ns, min(self.next_event(), limit))
                    self._dsp_sync()
                    return start
                self._dsp_arm_idle = False
        cpsr = self.reg(A.UC_ARM_REG_CPSR)
        in_isr = cpsr & 0x1F == 0x12
        in_handler = in_isr or self.nest_level < GNLR_NONE   # Korg's handlers run in SVC behind the dispatcher (GNLR set)
        count = self.slice_length(in_isr)
        if self._dsp_clocked and limit < math.inf:
            count = min(count, max(1, math.ceil((limit - self.time_ns) / self.ns_per_insn)))
        self._dsp_arm_count = 0
        start, self.poll_stop, self.tx_idle = self.time_ns, False, False
        cache = self._cache
        if cache is not None:
            cache.begin(self.time_ns)
        ran = False
        if not (self.reg(A.UC_ARM_REG_PC) in self.ENTRIES and self.service()):
            pc = self.reg(A.UC_ARM_REG_PC)
            if self._dsp_clocked and hasattr(self, '_tick'):
                self._tick.budget = count            # arm_tick.c ends the slice, not emu_start's count
                try:
                    uc.emu_start(pc | (1 if cpsr & 0x20 else 0), 0)
                finally:
                    self._tick.budget = NO_BUDGET
            else:
                uc.emu_start(pc | (1 if cpsr & 0x20 else 0), 0, count=count)
            ran = True
        self.insns += self._dsp_arm_count if self._dsp_clocked else count
        pc = self.reg(A.UC_ARM_REG_PC)
        wait = self.waiting(pc)
        if wait and not self.tx_idle:
            self.idle_waits += 1
        asleep = not self._irq_line() if self._dsp_clocked else bool(self.highest() & 0x80000000)
        extra = cache.extra if cache is not None else 0.0     # branches and caches, CacheSample
        if wait and asleep:
            if self._dsp_clocked:
                self._dsp_arm_idle = True
            self.time_ns = max(self.time_ns + round(extra), min(self.next_event(), limit))
        elif self._dsp_clocked:
            if not self._dsp_arm_count and not self.poll_stop:
                self.time_ns += max(1, round(self.ns_per_insn))
        elif self.poll_stop:            # a stopped poll loop has already spent its time on the reads, not on its branches
            self.time_ns += round(extra)
        elif cache is not None:
            charged = count * devicetime.CYCLE_NS + extra
            self.time_ns += round(charged)
            if ran and not wait:
                self.ns_per_insn = charged / count      # plans the next slice's length (slice_length)
        else:
            self.time_ns += round(count * self.ns_per_insn)
        self._dsp_sync()
        # Where a slice that ran its instructions stopped is a sample of the code that runs; it sets the rate of the next
        # slice. Not where a slice starts, nor where a wait, a poll or a modelled routine stopped it: those are the
        # interrupt vector, a register read or a routine's address more often than not. Nor in a handler: its slices
        # are ISR_STEP long from the vector, so they stop at the same few places every time; it runs at the rate of
        # the code it interrupted.
        if cache is None and ran and not in_handler and not wait and not self.poll_stop and pc not in self.ENTRIES:
            self.ns_per_insn = self.device_rate(self.reg(A.UC_ARM_REG_CPSR))
        return start

    @staticmethod
    def slice_lengths():
        return SLICE, ISR_STEP

    def start_registers(self):
        """The CPU as the bootloader leaves it, before the first instruction."""
        if self.insns == 0:
            self.uc.reg_write(self.A.UC_ARM_REG_CPSR, 0xD3)
            self.uc.reg_write(self.A.UC_ARM_REG_PC, 0xC0000000)     # the reset vector, it leads to 0xC0000070

    def look_display(self):
        shot = self.shown()
        if shot != self._seen:
            self.screens += 1
            self._seen = shot
        self._look_booted()

    def run_until(self, seconds):
        self.start_registers()
        while self.time_ns < seconds * 1e9 and not self.asserts and self.powered and self.reset is None:
            start = self.run_slice(seconds * 1e9)
            if self.time_ns >= self.wd_expire:
                self.watchdog_reset("timeout")
                break
            self.lines()
            self.irq()
            if self.time_ns // 100_000_000 != start // 100_000_000:
                self.look_display()
        self._look_booted()

    def loading(self):
        """True while a Korg build is loading behind its progress bar: its loading screen is up,
        or the screen manager is between that and the main screen. A start mode that sits on another screen is not loading."""
        loading_screen = LOADING_SCREENS.get(self.profile.build)
        if loading_screen is None:
            return False
        number = self.screen()
        if number == loading_screen:
            self._saw_loading = True
        return number == loading_screen or (getattr(self, "_saw_loading", False) and number in (None, 0))

    def finish_boot(self, limit_s=STOCK_BOOT_LIMIT_S):
        """Wait through the Korg builds' loading screens, at most `limit_s` in total,
        then run one second past the main screen so its state is ready for interaction, and to the end of the loading animation
        over it, which drops every input (also for a caller that ran past the loading screen before)."""
        if self.profile.build not in LOADING_SCREENS:
            return
        if self.time_ns < LOADING_SCREEN_BY_S * 1e9:
            self.run_until(LOADING_SCREEN_BY_S)
        loaded = False
        while self.loading() and self.time_ns < limit_s * 1e9 and not self.asserts and self.powered and self.reset is None:
            self.run_until(self.time_ns / 1e9 + 0.02)
            loaded = True
        if loaded:
            self.run_until(self.time_ns / 1e9 + 1.0)
        end = self.time_ns / 1e9 + LOAD_BAR_LIMIT_S
        while self.load_bar_playing() and self.time_ns < end * 1e9 and not self.asserts and self.powered and self.reset is None:
            self.run_until(self.time_ns / 1e9 + 0.05)

    def load_bar_playing(self):
        """True while BLECHTRIBE's loading animation of the load from the flash still covers the screen after the load. The one
        over the load of e2sSample.all (B_LAST stays FF) is not waited for: the cases run with it on screen."""
        code, state, bar = (struct.unpack("<I", bytes(self.uc.mem_read(a, 4)))[0]
                            for a in (LOAD_BAR_CODE, LOAD_BAR_STATE, LOAD_BAR_STATE + LOAD_BAR_B_LAST))
        return code >> 24 == 0xEA and state == 1 and bar != 0xFFFFFFFF

    def load_bar_drew(self):
        """True once BLECHTRIBE's loading animation has drawn over the start image."""
        code, ready = (struct.unpack("<I", bytes(self.uc.mem_read(a, 4)))[0] for a in (LOAD_BAR_CODE, LOAD_BAR_READY))
        return code >> 24 == 0xEA and ready == 2

    def _look_booted(self):
        screen = self.screen()
        loading_screen = LOADING_SCREENS.get(self.profile.build)
        if loading_screen is not None and screen == loading_screen:
            self._saw_loading = True
        if not self.booted and screen == MAIN_SCREEN:
            self.booted, self.boot_ms = True, round(self.time_ns / 1e6, 1)


class _NativeMachine(native_core.NativeLoop, Machine):
    """A Machine whose loop runs in C (arm_core.c); see Machine.__init__."""
    COUNTERS, UART_EVENTS, BYTE_TIMES, USB_LINE = TIMER_COUNTERS, EV_UART, BYTE_NS, musb.IRQ

    @staticmethod
    def uc_error(status):
        from unicorn import UcError
        return UcError(status)


NO_BUDGET = (1 << 64) - 1


class _ArmTick(ctypes.Structure):
    _fields_ = [('time_ns', ctypes.c_double), ('fraction', ctypes.c_double),
                ('ns_per_insn', ctypes.c_double), ('count', ctypes.c_uint64),
                ('budget', ctypes.c_uint64), ('stop', ctypes.c_void_p)]


class _PollScratch:
    """A second Unicorn for Machine._poll_ahead: it runs the loop once from a copy of the machine's state
    (registers, SCTLR, the memory pages it touches, copied as it touches them) with DSP_CTRL reading a fixed
    status. run() returns the instructions of one run, the instruction number (from 1) of each DSP_CTRL read in
    it and the read's address, or None when the run is not one that repeats unchanged."""
    RAM = ((0xC0000000, 0x08000000), (0xFFFF0000, 0x10000), (0x80000000, 0x20000), (0, 0x1000))
    REGISTERS = tuple(range(66, 79)) + (12, 10)        # R0-R12, SP, LR (unicorn arm_const ids)

    def __init__(self, machine):
        import unicorn
        A = machine.A
        self.machine, self.A = machine, A
        uc = self.uc = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_ARM)
        uc.ctl_set_cpu_model(A.UC_CPU_ARM_926)
        uc.mmio_map(DSP_DATA & ~0xFFF, 0x1000, self._read, None, self._write, None)
        uc.hook_add(unicorn.UC_HOOK_MEM_UNMAPPED, self._unmapped)
        uc.hook_add(unicorn.UC_HOOK_CODE, self._code)
        uc.hook_add(unicorn.UC_HOOK_MEM_WRITE, self._stored)
        uc.hook_add(unicorn.UC_HOOK_INTR, self._interrupt)
        self.pages = set()

    def _unmapped(self, uc, access, address, size, value, data):
        page = address & ~0xFFF
        if self.bad or not any(base <= page < base + size for base, size in self.RAM):
            self.bad = True
            return False
        uc.mem_map(page, 0x1000)
        uc.mem_write(page, bytes(self.machine.uc.mem_read(page, 0x1000)))
        self.pages.add(page)
        return True

    def _read(self, uc, offset, size, data):
        if (DSP_DATA & ~0xFFF) + offset != DSP_CTRL or size != 2:
            self.bad = True
            uc.emu_stop()
            return 0
        self.reads.append((self.count, uc.reg_read(self.A.UC_ARM_REG_PC)))
        return self.status

    def _write(self, uc, offset, size, value, data):
        self.bad = True
        uc.emu_stop()

    def _code(self, uc, address, size, data):
        if address == self.pc and self.count:
            self.done = True
            uc.emu_stop()
            return
        self.count += 1
        if address in self.machine.ENTRIES or any(begin <= address <= end for _, begin, end in self.hooks):
            self.bad = True
            uc.emu_stop()

    def _stored(self, uc, access, address, size, value, data):
        self.stored.add((address, size))

    def _interrupt(self, uc, number, data):
        self.bad = True
        uc.emu_stop()

    def run(self, pc, status, limit):
        m, A, uc = self.machine, self.A, self.uc
        sctlr = m.uc.reg_read(A.UC_ARM_REG_CP_REG, (15, 0, 0, 1, 0, 0, 0))
        if sctlr & 1:                                  # MMU on: the copy would not translate addresses alike
            return None
        self.hooks = [(kind, begin, end) for kind, begin, end in m._foreign_hooks.values()]
        if any(kind != 4 or begin > end for kind, begin, end in self.hooks):    # 4: UC_HOOK_CODE with a range
            return None
        for page in self.pages:
            uc.mem_unmap(page, 0x1000)
        self.pages = set()
        uc.ctl_flush_tb()
        self.pc, self.status, self.count, self.reads, self.stored = pc, status, 0, [], set()
        self.bad = self.done = False
        cpsr = m.reg(A.UC_ARM_REG_CPSR)
        before = [m.reg(r) for r in self.REGISTERS]
        uc.reg_write(A.UC_ARM_REG_CP_REG, (15, 0, 0, 1, 0, 0, 0, sctlr))
        uc.reg_write(A.UC_ARM_REG_CPSR, cpsr)
        for r, value in zip(self.REGISTERS, before):
            uc.reg_write(r, value)
        try:
            uc.emu_start(pc | (1 if cpsr & 0x20 else 0), 0, count=limit + 1)
        except Exception:
            return None
        if (self.bad or not self.done or not self.reads or self.reads[0] != (1, pc)
                or uc.reg_read(A.UC_ARM_REG_CPSR) != cpsr or [uc.reg_read(r) for r in self.REGISTERS] != before):
            return None
        for address, size in self.stored:              # memory as it was: the next run starts alike
            if uc.mem_read(address, size) != m.uc.mem_read(address, size):
                return None
        return self.count, [n for n, _ in self.reads], [a for _, a in self.reads]


def _arm_tick_library():
    """arm_tick.c built by native_build, or None: no C compiler, or GELUMPE_ARM_TICK=python to keep the
    Python hook."""
    if os.environ.get('GELUMPE_ARM_TICK') == 'python':
        return None
    return native_build.library(Path(__file__).with_name('arm_tick.c'))


class _NativeClockMachine(Machine):
    """A clocked Machine whose per-instruction clock runs in C; see Machine._native_clock."""
    CLOCK = ('time_ns', '_dsp_arm_fraction', '_dsp_arm_count', 'ns_per_insn')

    @property
    def time_ns(self):
        value = self._tick.time_ns
        return int(value) if self._time_is_int else value

    @time_ns.setter
    def time_ns(self, value):
        self._tick.time_ns = value
        self._time_is_int = type(value) is int

    @property
    def _dsp_arm_fraction(self):
        return self._tick.fraction

    @_dsp_arm_fraction.setter
    def _dsp_arm_fraction(self, value):
        self._tick.fraction = value

    @property
    def _dsp_arm_count(self):
        return self._tick.count

    @_dsp_arm_count.setter
    def _dsp_arm_count(self, value):
        self._tick.count = value
        self._tick_epoch += 1                 # a new slice: reads of the last tell nothing about this one
        if getattr(self, '_replay', None):
            raise RuntimeError('a slice ended inside a computed poll loop')

    def read(self, a):
        if a == DSP_CTRL and self.dsp_backend is not None:
            if self._replay:
                return self._replayed()
            return self._poll_ahead(Machine.read(self, a))
        return Machine.read(self, a)

    # A firmware loop that only polls DSP_CTRL. When a read comes from an instruction that read the same status
    # a short while before, one run of the loop from the current state is computed in a scratch Unicorn
    # (_PollScratch). If that run reads no device but DSP_CTRL, ends at this instruction with the same
    # registers and leaves memory as it found it, every further run is the same until the status changes. The
    # DSP is then moved on in one request (blackfin_worker op 20), advanced at each read of the runs as
    # advance_to would, up to the read that sees a new status or the end of the slice. The ARM skips the whole
    # runs, its clock counted as arm_tick.c would; the reads of the last part run gets the statuses the DSP
    # gave (_replay). Same results as running every read.
    POLL_READS = 4096
    POLL_PERIOD = 512

    def _replayed(self):
        pc, time, status = self._replay.popleft()
        if self._tick.time_ns != time or self.reg(self.A.UC_ARM_REG_PC) != pc:
            raise RuntimeError(f'poll loop left its computed path at 0x{self.reg(self.A.UC_ARM_REG_PC):08x}')
        return status

    def _poll_ahead(self, status):
        tick, port = self._tick, self.dsp_backend
        if (tick.budget == NO_BUDGET or self.POLL_READS < 1 or not getattr(port, 'clock_bound', False)
                or not port.loaded):
            return status
        count, epoch, pc = tick.count, self._tick_epoch, self.reg(self.A.UC_ARM_REG_PC)
        last = self._poll_seen.get(pc)
        self._poll_seen[pc] = (epoch, count, status)
        if last is None or last[0] != epoch or last[2] != status or not 0 < count - last[1] <= self.POLL_PERIOD:
            return status
        skip = self._poll_skip.get(pc)
        if skip and skip[0]:
            skip[0] -= 1
            return status
        if self._scratch is None:
            self._scratch = _PollScratch(self)
        loop = self._scratch.run(pc, status, self.POLL_PERIOD)
        if loop is None:
            self._back_off(pc)
            return status
        period, offsets, pcs = loop
        m = len(offsets)
        gaps = (ctypes.c_uint32 * m)(*[offsets[j + 1] - offsets[j] for j in range(m - 1)],
                                     period - offsets[-1] + offsets[0])
        n = min(self.POLL_READS // m, (tick.budget - count) // period) * m
        if n < 1:
            return status
        steps, times, fractions = (ctypes.c_uint32 * n)(), (ctypes.c_double * n)(), (ctypes.c_double * n)()
        self._tick_library.blech_arm_ahead(ctypes.byref(tick), gaps, ctypes.c_uint32(m), ctypes.c_uint32(n),
                                           ctypes.c_int64(port._clock_origin_ns), ctypes.c_int64(port._clock_hz),
                                           ctypes.c_int64(port._clock_cycles), steps, times, fractions)
        steps = list(steps)
        for i, step in enumerate(steps):
            if step > 1000000:                # advance_to would split it; leave such reads to it
                n = i
                break
        if n < 1:
            return status
        done, changed = port.ahead(status, steps[:n], [int(t) for t in times[:n]])
        if done < 32:
            self._back_off(pc)
        else:
            self._poll_skip.pop(pc, None)
        runs = done // m                      # whole runs: the ARM is at this read again after them
        if runs:
            r = runs * m
            tick.time_ns, tick.fraction = times[r - 1], fractions[r - 1]
            tick.count = count + runs * period
            self.recent.extend([DSP_CTRL] * min(r, self.recent.maxlen))
            self._poll_seen[pc] = (epoch, tick.count, status)
        for r in range(runs * m + 1, done + 1):
            self._replay.append((pcs[r % m], times[r - 1], changed if r == done else status))
        return changed if runs and runs * m == done else status

    def _back_off(self, pc):
        skip = self._poll_skip.setdefault(pc, [0, 1])
        skip[1] = min(skip[1] * 2, 4096)
        skip[0] = skip[1]

    @property
    def ns_per_insn(self):
        return self._ns_per_insn

    @ns_per_insn.setter
    def ns_per_insn(self, value):
        self._ns_per_insn = value
        self._tick.ns_per_insn = value


# The card symbol's two places in page 0 of a frame (8 pages of 128 columns): Korg's 109 to 114 and the main screen's 94 to
# 99 (BATTERY %, script_battery.s:card_place). A case that compares a frame with the firmware's own leaves them out.
CARD_COLUMNS = (*range(94, 100), *range(109, 115))


def without_card(frame):
    out = bytearray(frame)
    for x in CARD_COLUMNS:
        out[x] = 0
    return bytes(out)


def load_flash(paths):
    data = b"".join(Path(p).read_bytes() for p in paths)
    if len(data) != FLASH_SIZE:
        raise ValueError(f"flash files must add up to 16 MiB, got {len(data)} bytes")
    return data


def main():
    lifetime.exit_with_parent()      # ends with the test run that started this, also when that is killed
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--vsb", required=True, type=Path)
    parser.add_argument("--flash", nargs="*", default=[], type=Path,
                        help="own flash dump, one file or parts in address order; "
                             "without it the flash is blank: empty patterns, no samples")
    parser.add_argument("--hardware", choices=sorted(HARDWARE_MARKS),
                        help="without --flash: a blank flash of this hardware instead of the one of the build")
    parser.add_argument("--seconds", type=float, default=6.0, help="device time to run")
    parser.add_argument("--hold-power", action="store_true", help="keep the power button pressed")
    parser.add_argument("--held", type=lambda x: int(x, 0), default=0,
                        help="buttons held at power-on as a bit mask, e.g. 0x18000000")
    parser.add_argument("--png", type=Path, help="write the display here")
    parser.add_argument("--send", action="append", default=[], metavar="HEX@SECONDS",
                        help="panel message at a device time, e.g. 0009010000@3.0")
    parser.add_argument("--midi", action="append", default=[], metavar="HEX@SECONDS",
                        help="SysEx into the DIN input at a device time, e.g. f042500000f7@3.0")
    args = parser.parse_args()
    try:
        raw = args.vsb.read_bytes()
        if len(raw) != 0x200100:
            raise ValueError("VSB must contain a 0x100-byte header and 0x200000-byte payload")
        flash = load_flash(args.flash) if args.flash else bytes(hardware_flash(args.hardware)) if args.hardware else None
        sends = sorted((float(at), bytes.fromhex(msg), "panel") for msg, at in (x.split("@") for x in args.send))
        if any(len(msg) != 5 for _, msg, _ in sends):
            raise ValueError("a panel message has 5 bytes")
        sends += [(float(at), bytes.fromhex(msg), "midi") for msg, at in (x.split("@") for x in args.midi)]
        if any(kind == "midi" and (msg[:1] != b"\xf0" or msg[-1:] != b"\xf7") for _, msg, kind in sends):
            raise ValueError("a MIDI message here is one SysEx, F0 to F7")
        # Every run starts the same way, so the start up to the first event is made once and kept (bootcache.py);
        # a run from a snapshot goes on exactly as one from power-on.
        first = min([at for at, _, _ in sends] + [args.seconds])
        start = max([t for t in BOOT_STEPS if t <= first] or [0])
        if start:
            import bootcache
            m, _ = bootcache.booted(raw[0x100:], flash, args.held, start, hold_power=args.hold_power)
        else:
            m = Machine(raw[0x100:], flash)
            if args.hold_power:
                m.inputs[pin(7, 15)] = 0
            m.held = args.held
        midi_out = []
        for at, msg, kind in sorted(sends, key=lambda x: x[0]):
            m.run_until(at)
            if kind == "panel":
                m.send(msg)
            else:
                m.midi(msg)
            midi_out += m.midi_out()
        m.run_until(args.seconds)
        midi_out += m.midi_out()
        if args.png:
            m.png(args.png)
    except ImportError:
        print("Install tools/emu/requirements.txt in tools/emu/.venv", file=sys.stderr)
        return 1
    except Exception as error:
        print(f"Emulation failed: {error}", file=sys.stderr)
        return 1
    report = {
        "schema": 1, "suite": "boot", "unicorn": "2.1.4", "hardware_contact": False,
        "firmware_sha256": hashlib.sha256(raw).hexdigest(), "build": m.profile.build,
        "flash": bool(args.flash), "hardware": hardware_of_flash(m.flash.mem),
        "device_ms": round(m.time_ns / 1e6), "instructions": m.insns,
        "asserts": m.asserts, "frames": m.frames, "screens": m.screens,
        "display_lit": sum(bin(b).count("1") for row in m.fb for b in row),
        "display_sha256": hashlib.sha256(bytes(b for row in m.fb for b in row)).hexdigest(),
        "powered": m.powered, "reset": m.reset,
        "panel_messages": sorted({f"{x[0]:02x}" for x in m.panel_log}),
        "leds_on": sorted(k for k, v in m.leds.items() if v),
        "flash_commands": sorted(f"{c:02x}" for c in m.flash.commands),
        "interrupts": sorted(m.enabled),
        "midi_out": [x.hex() for x in midi_out],
        "booted_ms": m.boot_ms, "midi_dropped": m.midi_dropped,
    }
    print(json.dumps(report, sort_keys=True))
    return 1 if m.asserts else 0


if __name__ == "__main__":
    sys.exit(main())
