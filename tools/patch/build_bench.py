# SPDX-License-Identifier: GPL-2.0-only
"""Runs script_build.s, script_build_take.s and script_build_preset.s alone in Unicorn, over synthetic RAM and with the firmware's functions as Python
stand-ins. For the arithmetic and the bookkeeping of Build Mode; the emulator cases run the whole firmware."""
import re
import struct
from pathlib import Path

from tools.patch import build_mode
from tools.patch.arm import assemble

try:
    from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_ARM, Uc
    from unicorn.arm_const import UC_ARM_REG_CPSR, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R10, UC_ARM_REG_SP
except ModuleNotFoundError:
    Uc = None

RAM, RAM_BYTES = 0xC0000000, 0x04000000
RETURN = 0xC0001000             # where a call comes back to
STACK = 0xC1F00000
PATTERN_OBJECT = 0xC1000000     # stands in for the live pattern's object; the block is at +4
SCREENS = 0xC1010000
SOURCES = [Path(__file__).with_name(name) for name in ("script_build.s", "script_build_take.s", "script_build_preset.s")]


# What the two files take from the rest of the runtime. The words and the firmware's functions are where they really are; the
# runtime's own routines only need an address of their own here.
SYMBOLS = {
    "HW_PANEL_KEY": 0xC0042BB8, "HW_STEP": 0xC06904B0, "HW_TRANSPORT": 0xC06BC318, "LM_OS_TICKS": 0xC06A292C, "MG_VRAM": 0xC031B310,
    "SCREEN_MANAGER": 0xC03404C0, "SC_LEDMGR": 0xC0345A1C, "SC_LEDSEND": 0xC00875F4, "SC_LOAD": 0xC004AB84,
    "SC_PART_OBJ": 0xC009AF20, "SC_PART_SOUND": 0xC0099FFC, "SC_PATPTR": 0xC033E6A4, "SC_PLAYER": 0xC002FAFC, "SWITCH_SCREEN": 0xC0083D28,
    "HOOK_RUNTIME": 0xC01AE000, "MG_MARK": 0xC001531C, "MENU_STATE": 0xC01D6E00, "DISPLAY_FB": 0xC01D6704,
    "SCRIPT_FONT": 0xC01521E1, "SD_INPUT": 0x1E26070, "PK_MARK": 0xB7, "RT_FRAMES": 0x98, "UI_REDRAW_AT": 0x5C,
    "SC_EXIT": 0xFFFFFFFC, "SC_SAVE": 0xFFFFFFFD, "SC_RESET": 0xFFFFFFFE, "SC_LED_VALUE": 0x4E, "SC_WRITE_LED": 0x0B,
    "FS_OPEN": 0xC009DB60, "FS_READ": 0xC009DD74, "FS_WRITE": 0xC009DFB8, "FS_CLOSE": 0xC009E3DC, "FS_OPENDIR": 0xC009E660,
    "FS_READDIR": 0xC009E740, "FS_CLOSEDIR": 0xC009E728,
    "APP_STATE": 0xC1110000, "SCRIPT_APPS_OPEN": 0, "SCRIPT_APPS_TABLE": 8, "SCRIPT_APP_NAME": 4,
    **{name: 0xC1100000 + 16 * i for i, name in enumerate((
        "display_clear", "display_draw_number", "display_draw_text", "display_set_pixel", "remap_input", "sc_push_values",
        "script_led_hold_glue", "script_press_key_glue", "script_part_copy_glue", "card_call", "card_create", "mg_suffix", "app_count", "app_nth", "script_app_open", "script_app_close"))},
}


def assemble_alone(symbols=SYMBOLS):
    """Both files at their place; the names from the other files come from `symbols`."""
    text = "".join(path.read_text() for path in SOURCES)
    own = set(re.findall(r"^(\w+):", text, re.M)) | set(re.findall(r"^\.equ (\w+)", text, re.M))
    constants = build_mode.constants()
    own |= set(re.findall(r"^\.equ (\w+)", constants, re.M))
    used = set(re.findall(r"[A-Za-z_]\w+", re.sub(r'"[^"]*"|;.*', "", text)))
    outside = "".join(f".equ {name}, {symbols[name]}\n" for name in sorted(used - own) if name in symbols)
    return assemble(outside + constants + text, origin=build_mode.CODE)


class Bench:
    """`stubs` maps a firmware address or a symbol to a function(bench, r0, r1, r2, r3) -> r0; the rest returns 0."""

    def __init__(self, code, symbols=SYMBOLS, stubs=None):
        self.symbols = {**symbols, **code.symbols}
        self.uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        self.uc.mem_map(RAM, RAM_BYTES)
        self.uc.mem_write(build_mode.CODE, code.bytes)
        self.end = build_mode.CODE + len(code.bytes)
        self.calls = []
        self.loading = False    # the swap still has samples to load
        self.stubs = {self.address(key): act for key, act in (stubs or {}).items()}
        self.uc.mem_write(build_mode.BLOCK, b"\xff" * build_mode.BLOCK_BYTES)
        self.write(self.symbols["SC_PATPTR"], PATTERN_OBJECT)
        self.write(self.symbols["SCREEN_MANAGER"], SCREENS)
        self.write(SCREENS + 0x2C, 1)
        self.uc.mem_write(build_mode.FIRMWARE["BEATS"], bytes((6, 3, 8, 4, 12)))
        self.pattern_byte(34, 1200, 2)
        self.uc.hook_add(UC_HOOK_CODE, self._outside, begin=RAM, end=build_mode.CODE - 1)
        self.uc.hook_add(UC_HOOK_CODE, self._outside, begin=self.end, end=RAM + RAM_BYTES - 1)

    def address(self, key):
        return self.symbols[key] if isinstance(key, str) else key

    def _outside(self, uc, pc, _size, _):
        if pc == RETURN:
            uc.emu_stop()
            return
        args = [uc.reg_read(UC_ARM_REG_R0 + i) for i in range(4)]
        self.calls.append((pc, *args))
        act = self.stubs.get(pc)
        uc.reg_write(UC_ARM_REG_R0, (act(self, *args) or 0) & 0xFFFFFFFF if act else 0)
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def call(self, name, *args, limit=200_000_000):
        """Run a routine to its end; -> r0. r10 is the block, as build_frame leaves it."""
        uc = self.uc
        uc.reg_write(UC_ARM_REG_CPSR, 0x13)
        uc.reg_write(UC_ARM_REG_SP, STACK)
        uc.reg_write(UC_ARM_REG_LR, RETURN)
        uc.reg_write(UC_ARM_REG_R10, build_mode.BLOCK)
        for i, value in enumerate(args):
            uc.reg_write(UC_ARM_REG_R0 + i, value & 0xFFFFFFFF)
        uc.emu_start(self.address(name), RETURN, count=limit)
        if uc.reg_read(UC_ARM_REG_PC) != RETURN:
            raise AssertionError(f"{name} did not return, pc {uc.reg_read(UC_ARM_REG_PC):#x}")
        if uc.reg_read(UC_ARM_REG_SP) != STACK:
            raise AssertionError(f"{name} left the stack off by {uc.reg_read(UC_ARM_REG_SP) - STACK}")
        return uc.reg_read(UC_ARM_REG_R0)

    def called(self, key):
        """The arguments of every call of a stand-in so far."""
        at = self.address(key)
        return [args for pc, *args in self.calls if pc == at]

    # ---- memory
    def read(self, at, size=4):
        return int.from_bytes(self.uc.mem_read(at, size), "little")

    def write(self, at, value, size=4):
        self.uc.mem_write(at, (value & (1 << 8 * size) - 1).to_bytes(size, "little"))

    def word(self, name):
        offset, width = build_mode.WORDS[name]
        return self.read(build_mode.BLOCK + offset, width)

    def set(self, **words):
        for name, value in words.items():
            offset, width = build_mode.WORDS[name]
            self.write(build_mode.BLOCK + offset, value, width)

    def swap(self, name, value=None):
        at = build_mode.SWAP_STATE + build_mode.SWAP_WORDS[name]
        if value is None:
            return self.read(at)
        self.write(at, value)

    def pattern_byte(self, offset, value=None, size=1):
        if value is None:
            return self.read(PATTERN_OBJECT + 4 + offset, size)
        self.write(PATTERN_OBJECT + 4 + offset, value, size)

    def row(self, index):
        """A row of the table as 16 words."""
        return list(struct.unpack("<16I", self.uc.mem_read(build_mode.TABLE + build_mode.ROW_BYTES * index, 64)))

    # ---- running it
    def open(self, **words):
        """The state right after the way in: step 1 open, nothing recorded."""
        self.set(**{name: 0 for name in build_mode.WORDS})
        self.set(ACTIVE=1, LOW=build_mode.LEASE, SLOT_W=998, SLOT_T=997, SEL=4, SET=2, FADE=10, LOOP=-1, METRO=-1, RRFROM=-1,
                 STOPWAIT=-1, CONFIRM=-1, WSTEP=0xFF, TABLE=build_mode.TABLE)
        for name in ("MODE", "TSTATE"):
            self.swap(name, 1 if name == "MODE" else 0)
        self.call("bld_open_step", 1, build_mode.TABLE - build_mode.PATTERN_BYTES)
        self.set(**words)

    def frame(self, count=1):
        for _ in range(count):
            if self.word("BUSY") == 2 and not self.loading:
                self.set(SETTLED=1)
            self.call("build_frame")

    def until(self, done, frames=2000):
        for n in range(frames):
            if done():
                return n
            self.frame()
        raise AssertionError(f"not reached in {frames} frames: WSTEP {self.word('WSTEP')}, ORDER {self.word('ORDER')}, NOTE {self.word('NOTE')}")
