"""Emulator checks for the BLECH menu screen (tools/patch/script_menu.s).

check.py runs `menu_cases` on every patched copy that carries the menu: the
screen sits in the Edit ring between Global and Data Util, the page counter
stays gap-free, WRITE opens no pattern window, EXIT returns to the main screen,
and with EXIT held at power-on the firmware's ring is the stock one.

    tools/emu/.venv/bin/python tools/emu/menu_cases.py cases --base SYSTEM.VSB --patched NEW.VSB [--flash dump.bin]
"""
import argparse
import json
import re
import struct
import sys
import zlib
from pathlib import Path

ROOT = Path(getattr(sys, "_MEIPASS", "") or Path(__file__).resolve().parents[2])   # the app's frozen service unpacks its data files here
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).parent))
from tools.patch import build_mode, load_bar, script_hooks
from machine import load_flash
from sdcard import MemoryMedium, SDCard
import fat32
import synthaddr
import firmware
from splash_cases import Dev, SWITCH_SCREEN, TICK, has_start_hook
from unicorn import arm_const
import cardstore
import highram_watch as hw
import lifetime
import parallel
import sampleset
import splash_editor
from splash_cases import DESC13, bmp, display_of, image_of
from tools.patch import arm
import unicorn
import du_groups_cases
from data_utility import goto_du_function
from mfx_cases import Box, S_BOOT, S_MODE
from unicorn import UC_HOOK_CODE
# The case modules that import this one are imported inside the functions that use them: at the top they would be an import cycle.

HEADER = 0x100
IMAGE = 0xC0000000
MENU = 0x2D
STATE = script_hooks.MENU_STATE
HW_TEMPO = 0xC0691518            # the tempo in tenths of a BPM (tools/patch/script_hw.s)
S_ON, S_PAGE, S_ENTER, S_COUNT, S_RUN, S_MFX = 0, 4, 8, 12, 16, 20
S_SET_RUN, S_SET_MFX = S_RUN, S_MFX
S_TITLE, S_VALUE, S_LINE3 = 0x40, 0x60, 0x80
COUNTER_VTABLE = 0xC00E5218
SCREEN_MANAGER = 0xC03404C0   # -> the screen manager (heap, moves with the flash content); the tick gets it plus 0x10
UI_REDRAW_AT = 0x10 + 0x4C     # the tick's redraw byte in the manager (script_app.s:UI_REDRAW_AT)
KILL = 0x2000
KEYS = {"menu": 0x09, "edit_prev": 0x08, "edit_next": 0x0C, "exit": 0x0D, "write": 0x0E}


def has_menu(payload):
    """True when the screen factory reads its table from our copy."""
    literal = 0xC0061B90 if synthaddr.is_synth(payload) else 0xC006E68C
    return struct.unpack_from("<I", payload, literal - IMAGE)[0] == script_hooks.MENU_TABLE


def for_build(payload):
    global MENU, RING, BASE_RING, SYNC_GROUP, DU_FUNCS, FX_EXPORT, US_PAGE, PCM_PAGE, LIST_DEV, LIST_VERSION, LIST_COUNT
    synth = synthaddr.is_synth(payload)
    US_PAGE = synth and payload[US_MAGIC_AT - IMAGE:US_MAGIC_AT - IMAGE + 4] == b"BLUS"   # IMPORT SAMPLE comes with the user samples (user_samples.py)
    PCM_PAGE = synth and b"EXPORT PCM\0" in payload
    LIST_DEV = None if synth else len(LIST_PAGES)   # DEV MODE (BLECH's SysEx may write the image) is a Sampler row
    LIST_VERSION = len(LIST_PAGES) + (0 if synth else 1)
    LIST_COUNT = LIST_VERSION + 1
    FX_EXPORT = b"SD:KORG/blechtribe/Presets/e2sFx.all" in payload   # EXPORT ALL EFFECTS comes with the loader of the collection (fx_card.s)
    DU_FUNCS = 11 if synth else 14     # the functions of DATA UTILITY's list (screen 15), the blue has no sample functions
    SYNC_GROUP = True                  # the page SYNC GROUP is in the ring on both (the synth since 24.10.)
    MENU = 37 if synth else 45
    BASE_RING = 28 if synth else 29
    RING = BASE_RING + 2 + (1 if SYNC_GROUP else 0) + CUT_PAGES


def card_image(files=None):
    img = fat32.format_image(64 * 1024 * 1024)
    volume = fat32.Volume(img)
    for path, data in (files or {}).items():
        volume.write(path, data)
    volume.close()
    return img


OS_TICKS = 0xC06A292C                   # the OS tick, 1 ms (script_hw.s:OS_TICKS)
M_IDLE = 0x156                           # IDLE SAVE: 0 OFF, 1 ON, 2 BATTERY ONLY (script_menu.s:M_IDLE)
IDLE_ON, IDLE_BATT = 1, 2


def keep_awake(dev):
    """IDLE POWER SAVE never dims in a case that does not test it: the last touch (script_idle.s:IS_LAST) is set to now once a
    second of device time. RAM only, so the settings (byte 7, FLAGS2_IDLE_OFF) and their file version stay as they are and
    idle_input still sees every message, it just never finds the device asleep. IDLE SAVE BATTERY ONLY (the default without
    a settings file) is set to ON once: a WRITE then gives the file version of the case's own field, not version 6."""
    if dev.read(STATE + M_IDLE, 1)[0] == IDLE_BATT:
        dev.m.uc.mem_write(STATE + M_IDLE, bytes([IDLE_ON]))
    m, ticks, last = dev.m, dev.a(OS_TICKS), [-1e18]
    run_slice = m.run_slice

    def awake(*args, **kwargs):
        if m.time_ns - last[0] >= 1e9:
            last[0] = m.time_ns
            m.uc.mem_write(script_hooks.IDLE, bytes(m.uc.mem_read(ticks, 4)))
        return run_slice(*args, **kwargs)

    m.run_slice = awake


def boot(payload, flash=None, held=0, files=None, adapter=False, card=True, seconds=1.2, idle=False, image=None):
    """A device booted to the main screen; with `adapter` on mains power (the bottom LEDs and the backlight show their normal state).
    Without `idle` IDLE POWER SAVE is held awake (keep_awake). `image` is the card's image instead of one made of `files`."""
    global INIT_PAGE, LAST_PAGE, STEREO_PAGE, TUBE_PAGE, BUILD_PAGE
    for_build(payload)
    INIT_PAGE = payload[INIT_CODE - 0xC0000000:INIT_CODE - 0xC0000000 + 4] != b"\xff" * 4
    LAST_PAGE = payload[LAST_CODE - 0xC0000000:LAST_CODE - 0xC0000000 + 4] != b"\xff" * 4
    STEREO_PAGE = payload[STEREO_CODE - 0xC0000000:STEREO_CODE - 0xC0000000 + 4] != b"\xff" * 4
    TUBE_PAGE = has_tube(payload)
    BUILD_PAGE = build_mode.present(payload)
    dev = Dev(payload, flash, held)
    dev.m.adapter = adapter
    if card:
        dev.m.insert_card(SDCard(MemoryMedium(card_image(files) if image is None else image)))
    dev.run(seconds)
    if not idle:
        keep_awake(dev)
    return dev


def after_loading_animation(dev):
    """Runs until the loading animation is over, as a user waits for it: while it plays every key, the wheel and the pads do
    nothing (load_bar.lb_input). Returns at once where the set has no loading animation or no load was expected."""
    if dev.u32(load_bar.MEDIA_CODE) == 0xFFFFFFFF:
        return
    end = dev.m.time_ns / 1e9 + load_bar.HOLD_MS / 1000 + 30
    while dev.u32(load_bar.STATE) == 1 and dev.m.time_ns / 1e9 < end and not dev.m.asserts:
        dev.run(0.05)


def state(dev, offset):
    return dev.u32(STATE + offset)


def text(dev, offset):
    return dev.read(STATE + offset, 32).split(b"\0")[0].decode("latin-1")


def ui_redraw(dev):
    """The redraw byte of the screen tick in this device's screen manager, as the runtime finds it."""
    return dev.u32(SCREEN_MANAGER) + UI_REDRAW_AT


def screen_object(dev):
    return dev.m.u32(dev.u32(SCREEN_MANAGER) + 0x20)


def counter(dev):
    """(index, total) of the page counter of the screen shown, or None."""
    obj = screen_object(dev)
    if not obj:
        return None
    begin, end = dev.u32(obj + 0x10), dev.u32(obj + 0x14)
    for at in range(begin, end, 4):
        widget = dev.u32(at)
        if widget and dev.u32(widget) == dev.a(COUNTER_VTABLE):
            return dev.u32(widget + 0x38), dev.u32(widget + 0x3C)
    return None


def go(dev, number):
    dev.call(SWITCH_SCREEN, number, 0)
    dev.run(0.4)


def press(dev, key, wait=0.25):
    dev.press(key, wait=wait)


GROUP_PLUGINS, GROUP_GAMES, GROUP_TOOLS, GROUP_CUSTOM, GROUP_FEATURES, GROUP_DISPLAY, GROUP_LED, GROUP_PADS, GROUP_PSAVE, GROUP_SPLASH = range(10)
CUSTOM_DISPLAY, CUSTOM_LED, CUSTOM_PADS, CUSTOM_PSAVE, CUSTOM_SPLASH = 0, 1, 2, 3, 4   # the rows of CUSTOMIZATION, each a group; SPLASH holds IMPORT, DRAW and RESET
S_LEVEL, S_GROUP, S_RAW, S_TOP, S_TABW = 0xE0, 0xE4, 0xE8, 0xEC, 0xF0
TAB_TEXT_POINTER = 0x38                                               # the tab widget keeps a pointer to its text at this offset
LIST_PAGES = ["FEATURES", "PLUGINS", "CUSTOMIZATION"]                 # the groups of level 1 of a menu without apps, in this order; GAMES and TOOLS follow when an app is declared in them
LIST_GROUPS = LIST_PAGES
LIST_FEATURES, LIST_PLUGINS, LIST_CUSTOM = range(3)                   # their places in that list
FEATURE_PAGES = ["MFX 2", "PATTERN CONFIRM", "TAP MOTION", "NOTE ASSIST"]   # the pages of the group FEATURES, each with an ON/OFF value
FEAT_MFX, FEAT_PC, FEAT_TM, FEAT_NA = range(len(FEATURE_PAGES))
SYNC_GROUP = True
SYNC_GROUP_AT = 0x3B80                                                # the group in a pattern block, u16 little endian


INIT_CODE = 0xC014FD00                                               # the patch init-pattern (tools/patch/init_pattern.py); with it our pages of DATA UTILITY end with SET INIT PATTERN
INIT_PAGE = False                                                     # set by boot(): whether the copy has the patch
LAST_CODE = 0xC014FE00                                               # the patch last-pattern (tools/patch/last_pattern.py); with it FEATURES has LAST PATTERN
LAST_PAGE = False                                                     # set by boot(): whether the copy has the patch
STEREO_CODE = 0xC014FF00                                             # the patch stereo-pad (tools/patch/stereo_pad.py); with it FEATURES ends with STEREO 1 PAD
STEREO_PAGE = False                                                   # set by boot(): whether the copy has the patch
TUBE_PAGE = False                                                     # set by boot(): whether the copy has the patch tube-curve (TUBE, TUBE DRIVE, TUBE ASYM before KEY PADS)

BUILD_PAGE = False                                                    # set by boot(): whether the copy has the patch build-mode; BUILD MODE is the last page then


def has_tube(payload):
    """True when the caller's P0.L in the DSP boot stream holds the tube routine (script_hooks.py TUBE_MARK, TUBE_MARK_ON)."""
    mark, on = (0xC01176D6, 0x20F6) if synthaddr.is_synth(payload) else (0xC0131F90, 0x2186)
    return struct.unpack_from("<H", payload, mark - IMAGE)[0] == on


VERSION_TEXT = 0xC014FCF0                                            # the patch blech-version (tools/patch/blech_version.mjs): the title of VERSION
LIST_DEV = len(LIST_PAGES)                                           # DEV MODE, in front of VERSION on the Sampler (for_build sets None on the synth)
LIST_VERSION = LIST_DEV + 1                                          # VERSION, the last row of the list (behind GAMES and TOOLS where an app is declared)
LIST_COUNT = LIST_VERSION + 1
BASE_NAMES = {"hacktribe": "HACKTRIBE", "stock": "KORG RED", "synth": "KORG BLUE"}   # the value of VERSION: the firmware the runtime is built for


def version_texts(payload):
    """(title, value) of BLECH > VERSION for a copy: the version text the set wrote (BLECH where it has no blech-version) and its firmware."""
    raw = bytes(payload[VERSION_TEXT - IMAGE:VERSION_TEXT - IMAGE + 16])
    title = "BLECH" if raw[0] == 0xFF else raw.split(b"\0")[0].decode("latin-1")
    build = "synth" if synthaddr.is_synth(payload) else firmware.build_of(payload)
    return title, BASE_NAMES[build]


def feature_pages():
    """The pages of FEATURES: the switches, LAST PATTERN, STEREO 1 PAD, TUBE, TUBE DRIVE and TUBE ASYM where the set has their patches,
    KEY PADS, FILTER TOGGLE, AUTO SAVE, GLIDE CHAIN, GLIDE SWITCH and USB AUDIO, last BUILD MODE where the set has it (SYNC GROUP is a page of the ring, LEVEL_SYNC; SET INIT PATTERN is in DATA UTILITY)."""
    return (FEATURE_PAGES + ["LAST PATTERN"] * LAST_PAGE + ["STEREO 1 PAD"] * STEREO_PAGE + ["TUBE", "TUBE DRIVE", "TUBE ASYM"] * TUBE_PAGE
            + ["KEY PADS", "FILTER TOGGLE", "AUTO SAVE"] + GLIDE_PAGES + USB_AUDIO_PAGES + ["BUILD MODE"] * BUILD_PAGE)


GLIDE_PAGES = ["GLIDE CHAIN", "GLIDE SWITCH"]                          # BPM GLIDE (bpm_glide_cases.py), OFF by default
USB_AUDIO_PAGES = ["USB AUDIO"]                                       # usb_audio_cases.py, OFF by default


def feature_count():
    return len(feature_pages())


FX_EXPORT = True
US_PAGE = False                                                       # set by for_build(): the blue's IMPORT SAMPLE, where the user samples are in the image
PCM_PAGE = False                                                      # set by for_build(): the blue's EXPORT PCM (script_pcm_export.s)
US_MAGIC_AT = 0xC013A00C                                              # user_samples.py: the vector at CODE2, its magic "BLUS" at +12


def du_pages():
    """Our pages of DATA UTILITY, behind the firmware's functions: EXPORT ALL CUSTOMIZATIONS (its title is cut to fit), EXPORT ALL
    PLUGINS, EXPORT ALL EFFECTS where the runtime has the collection on the card, SET INIT PATTERN where the set has the patch, and on
    the blue IMPORT SAMPLE, SAMPLE EDIT and EXPORT PCM."""
    return ["EXPORT ALL CUSTOM", "EXPORT ALL PLUGINS"] + ["EXPORT ALL EFFECTS"] * FX_EXPORT + ["SET INIT PATTERN"] * INIT_PAGE + ["IMPORT SAMPLE", "SAMPLE EDIT"] * US_PAGE + ["EXPORT PCM"] * PCM_PAGE
TAB_LABELS = ["BLECH", "Plugins", "Games", "Tools", "Custom", "Feature", "Display", "LED", "Pads", "Power", "Splash", "Pattern", "Global"]
FIRMWARE_TAB = "Data Util"                                            # the firmware's own label, already at the edge of its box: ours has to look the same, not have room to spare
RING = 34                                                             # the total of the page counter with the page BLECH, the page of Blechy, SYNC GROUP, CUT and CUT BY in the ring
BASE_RING = 29
CUT_PAGES = 2                                                         # CUT and CUT BY behind the Part menu's last page (cut_groups_cases.py): every page from STEP EDIT on moves up by two
SYNC_AT = 15                                                          # the counter's index of SYNC GROUP (16/34): behind CHAIN REPEAT, the Part menu moves up by one
LEVEL_BLECHY = 3                                                      # level 3 of the screen: the page of Blechy, the last of the ring
LEVEL_SYNC = 4                                                        # level 4: the page SYNC GROUP between the Pattern menu and the Part menu
LEVEL_PLUGIN = 5                                                      # level 5: MANAGE PLUGINS, one page a plugin
LEVEL_PSUB = 6                                                        # level 6: the pages of one plugin: ACTIVE, DESCRIPTION, the pages it added, REMOVE
LEVEL_GLOBAL = 7                                                      # level 7: PLUGIN RUNTIME, the last page of GLOBAL PARAMETERS (21/21)
LEVEL_DU = 8                                                          # level 8: our pages of DATA UTILITY, behind the firmware's functions
GLOBAL_PAGES = 20                                                     # the firmware's pages of GLOBAL PARAMETERS (screen 9)
S_PSEL = 0xFB                                                         # byte: the plugin the pages of level 6 are about (the page of level 5 it was opened from)
S_BRW_ON = 0x154                                                      # byte: M_BRW_ON, nonzero while the page shows as the firmware's file browser
S_BRW_N = 0x148                                                       # word: M_BRW_N, the rows of the browser
PLUGIN_MANAGE = 0                                                     # the one page of PLUGINS: MANAGE PLUGINS
PLUGIN_ACTIVE = 0                                                     # the first page of one plugin: ACTIVE, the dial switches it ON and OFF
PLUGIN_DESCRIPTION = 1                                                # the second page; the pages it added follow, REMOVE is the last
PRESS = "press  [ Enter ]"                                            # the third line of every Data Util page
VALUE_ROWS = range(30, 64)                                           # the pixel rows the value (and the firmware's third line) use
TAB_ROWS = range(1, 9)                                               # the rows of the tab's text, inside the black bar
MENU_WIDGET, COUNTER_WIDGET = 0x24, 0x28
SET_TITLE, SET_VALUE, SET_LINE3, SET_COUNTER = 0xC00857E4, 0xC0085828, 0xC0085888, 0xC008A8A8


def _enter(dev, level, group=0, page=0):
    auto_save = dev.u32(STATE + 0x1FC)          # S_AS: the jump is no leaving by the player, AUTO SAVE stays out of it
    dev.m.uc.mem_write(STATE + 0x1FC, struct.pack("<I", 0))
    go(dev, 8)
    dev.m.uc.mem_write(STATE + 0x1FC, struct.pack("<I", auto_save))
    dev.m.uc.mem_write(STATE + S_LEVEL, struct.pack("<II", level, group))
    dev.m.uc.mem_write(STATE + S_ENTER, struct.pack("<I", page))
    go(dev, MENU)


def goto_ring(dev):
    """The one page BLECH in the ring of the firmware (level 0), entered fresh."""
    _enter(dev, 0)


def goto_blechy(dev):
    """The page of Blechy, the last of the ring (level 3 of the screen), entered fresh."""
    _enter(dev, LEVEL_BLECHY)


def goto_top(dev, page=0):
    """The list of the groups (level 1) at `page`, entered fresh."""
    _enter(dev, 1, 0, page)


def goto_group(dev, group, page=0):
    """The pages of `group` (level 2) at `page`, entered fresh (what ENTER on the group's row and some EDIT presses reach)."""
    _enter(dev, 2, group, page)


def open_splash(dev):
    """SPLASH IMPORT with its browser open: the page shows "press  [ Enter ]" first, ENTER opens the list of the .bmp files."""
    goto_group(dev, GROUP_SPLASH, 0)
    press(dev, "menu", 0.6)


def goto_plugin(dev, plugin=0, page=None):
    """The page of a plugin in MANAGE PLUGINS (level 5: its name and its state, the dial moves through the list), or with `page` that
    page of its own pages (level 6: ACTIVE where the dial switches it, DESCRIPTION, the pages it added, REMOVE); `plugin` counted
    as the list counts (loaded ones first), entered fresh."""
    go(dev, 8)
    dev.m.uc.mem_write(STATE + S_PSEL, bytes([plugin]))
    if page is None:
        _enter(dev, LEVEL_PLUGIN, 0, plugin)
    else:
        _enter(dev, LEVEL_PSUB, 0, page)


def goto_global(dev):
    """PLUGIN RUNTIME, the page of GLOBAL PARAMETERS behind the firmware's last (level 7), entered fresh."""
    _enter(dev, LEVEL_GLOBAL)


def goto_du(dev, page=0):
    """Our page `page` of DATA UTILITY (level 8, du_pages()), entered fresh."""
    _enter(dev, LEVEL_DU, 0, page)


def tab(dev):
    """The text on the tab of the BLECH screen: BLECH above the groups, the group's name inside one (the tab widget points at it)."""
    widget = state(dev, S_TABW)
    return dev.read(dev.u32(widget + TAB_TEXT_POINTER), 16).split(b"\0")[0].decode("latin-1")


def texts_of(dev):
    return text(dev, S_TITLE), text(dev, S_VALUE), text(dev, S_LINE3)


def lit(fb, rows=VALUE_ROWS):
    """The set of (x, y) pixels that are on in the given rows of a display (bytes, page-major)."""
    return {(x, y) for y in rows for x in range(128) if (fb[(y // 8) * 128 + x] >> (y % 8)) & 1}


def dark(fb, rows, left=0, right=128):
    """The pixels that are off in the given rows between two columns: the white glyphs on the black bar of the tab."""
    return {(x, y) for y in rows for x in range(left, right) if not (fb[(y // 8) * 128 + x] >> (y % 8)) & 1}


def frame(dev):
    """The frame as the firmware drew it: the frame buffer, not the display (the load bar's look changes only what is sent)."""
    return dev.read(0xC031B310, 1024)


def draw_texts(dev, value, line3):
    """Draw only the given value and third line (zero-terminated texts) on the BLECH screen and return the frame: the firmware's own text widget, nothing of ours."""
    widget = dev.u32(screen_object(dev) + MENU_WIDGET)
    scratch = script_hooks.CARD + 0xF00
    dev.m.uc.mem_write(scratch, value.encode() + b"\0")
    dev.m.uc.mem_write(scratch + 64, line3.encode() + b"\0")
    dev.m.uc.mem_write(widget + ORIG_FLAG, b"\0")      # the ORIG badge is not a text of the page: it would be in both frames and count as shared pixels
    dev.call(SET_VALUE, widget, scratch)
    dev.call(SET_LINE3, widget, scratch + 64)
    dev.run(0.25)
    return frame(dev)


def draw_tab(dev, label, index=None, total=None):
    """Show `label` on the tab (optionally with another counter) and return the frame."""
    scratch = script_hooks.CARD + 0xE00
    dev.m.uc.mem_write(scratch, label.encode() + b"\0")
    dev.m.uc.mem_write(state(dev, S_TABW) + TAB_TEXT_POINTER, struct.pack("<I", scratch))
    dev.m.uc.mem_write(ui_redraw(dev), b"\1")
    if index is not None:
        counter_widget = dev.u32(screen_object(dev) + COUNTER_WIDGET)
        dev.m.uc.mem_write(STATE + S_RAW, struct.pack("<I", 1))
        dev.call(SET_COUNTER, counter_widget, index, total)
        dev.m.uc.mem_write(STATE + S_RAW, struct.pack("<I", 0))
    dev.run(0.25)
    return frame(dev)


def label_problem(dev, label, index=None, total=None):
    """None when the tab shows `label` whole with room to spare beside its counter, else what is wrong. The text is white on the
    black bar. The counter is what is left with an empty label; the label is whole when a narrow letter more still shows up
    left of the counter (a label that runs into the counter, or into the edge of its box, shows nothing more)."""
    counter_ink = dark(draw_tab(dev, "", index, total), TAB_ROWS, 0, 80)
    plain = dark(draw_tab(dev, label, index, total), TAB_ROWS, 0, 80)
    more = dark(draw_tab(dev, label + "i", index, total), TAB_ROWS, 0, 80)
    counter_left = min((x for x, _ in counter_ink), default=80)
    label_ink = plain - counter_ink
    grown = more - plain
    if not label_ink:
        return f"{label!r}: nothing shows"
    if max(x for x, _ in label_ink) >= counter_left - 1:
        return f"{label!r} reaches the counter (column {max(x for x, _ in label_ink)} of {counter_left})"
    if not grown or max(x for x, _ in grown) >= counter_left - 1:
        return f"{label!r} is cut off: another letter does not fit before the counter at column {counter_left}"
    return None


def page_overlap(dev):
    """None when the page on screen is clean, else what is wrong with it. Clean means: the third line is empty or is the Data Util
    line `press  [ Enter ]` under an empty value (the firmware draws the line from column 28 on the row of the value, so any
    value runs into it), the value alone and the line alone share no pixel, neither the title, the value nor the line reach the
    edge of the display (a text that is too wide is cut off), and the tab's label is whole beside its counter. A page shown as the
    file browser (the plugin list, SPLASH IMPORT) does not draw the three lines, so only its label is checked."""
    title, value, line3 = texts_of(dev)
    shown = frame(dev)
    wrong = []
    if dev.read(STATE + S_BRW_ON, 1)[0]:
        problem = label_problem(dev, tab(dev)) if tab(dev) != FIRMWARE_TAB else None   # IMPORT SAMPLE's browser keeps Data Util's tab
        return [problem] if problem else None
    if line3 and (line3 != PRESS or value):
        wrong.append(f"third line {line3!r} beside value {value!r}")
    only_value = lit(draw_texts(dev, value, ""))
    only_line = lit(draw_texts(dev, "", line3))
    shared = only_value & only_line
    if shared:
        wrong.append(f"{len(shared)} pixels of value {value!r} and line {line3!r} on top of each other")
    for name, rows in (("title", range(13, 30)), ("value", range(30, 47)), ("line", range(30, 47))):
        xs = [x for x, _ in (lit(shown, rows) if name != "line" else only_line)]
        if xs and (min(xs) < 2 or max(xs) > 125):
            wrong.append(f"{name} reaches the edge: columns {min(xs)} to {max(xs)}")
    problem = label_problem(dev, tab(dev)) if tab(dev) != FIRMWARE_TAB else None
    if problem:
        wrong.append(problem)
    return wrong or None


def value_row_leftovers(dev):
    """The pixels of the value row on screen that the value alone does not draw (what an earlier text left there or the third line
    drew over it), and those of the value that are missing. Redraws the value row, so call it last before the next key.
    On a file browser page the rows hold the browser, not the value: everything below the tab is held against the page drawn again
    on a blank frame."""
    if dev.read(STATE + S_BRW_ON, 1)[0]:
        shown = lit(frame(dev), range(8, 64))
        dev.m.uc.mem_write(0xC031B310 + 128, b"\0" * (1024 - 128))
        dev.m.uc.mem_write(ui_redraw(dev), b"\1")
        dev.run(0.3)
        alone = lit(frame(dev), range(8, 64))
        return shown - alone, alone - shown
    shown = lit(frame(dev), range(30, 47))
    alone = lit(draw_texts(dev, texts_of(dev)[1], ""), range(30, 47))
    return shown - alone, alone - shown


APPS_STATE_SIZE = 216                                                # SCRIPT_APPS.stateSize in data/script/contract.mjs: the table of apps ends the runtime


def apps_open_address():
    """Where the runtime keeps the word of the open app (its script entry, 0 when none): the app table is the end of the runtime area."""
    area = json.loads((ROOT / "data" / "patches" / "script-runtime.json").read_text())["ram"][0]
    return int(area["at"], 16) + area["length"] - APPS_STATE_SIZE


def open_app_entry(dev):
    """The script entry of the open app, 0 when none."""
    return dev.u32(apps_open_address())


def blechy_dark(dev):
    """On his page, with DISPLAY INVERT ON and then OFF (the page is left as it was): what the controller RAM holds against his
    picture ("plain", "complement" or "other") and whether the controller is reversed (0xA7). Either way the panel shows him
    light on dark, the complement of his picture (the LCD clears a pixel slowly, so a dark figure on a clear field smears)."""
    app = load_bar.APP_PICTURE

    def look():
        for _ in range(10):        # his picture and the controller RAM compared after the same frame
            pic, ram = dev.read(app, 1024), dev.fb()
            kind = "plain" if ram == pic else "complement" if ram == bytes(b ^ 0xFF for b in pic) else None
            if kind and dev.m.shown() == bytes(b ^ 0xFF for b in pic):
                return kind, dev.m.lcd_reverse
            dev.run(0.02)
        return "other", dev.m.lcd_reverse

    was = state(dev, S_INVERT)
    out = {}
    for name, value in (("on", 1), ("off", 0)):
        dev.m.uc.mem_write(STATE + S_INVERT, struct.pack("<I", value))
        dev.run(0.3)
        out[name] = look()
    dev.m.uc.mem_write(STATE + S_INVERT, struct.pack("<I", was))
    dev.run(0.3)
    return out


DU_FUNCS = 14


def firmware_menu_cases(dev):
    """PLUGIN RUNTIME as the last page of GLOBAL PARAMETERS and our pages behind DATA UTILITY's functions (Pascal 29.10.): EDIT goes
    through them and the firmware's pages both ways, the counters count them, EXIT goes where the firmware's EXIT goes."""
    out = []

    def add(name, ok, detail):
        out.append({"id": f"menu:{name}", "ok": bool(ok), "detail": detail})

    here = lambda: (dev.screen()["number"], state(dev, S_LEVEL) if dev.screen()["number"] == MENU else None, counter(dev),
                    texts_of(dev)[:2] if dev.screen()["number"] == MENU else None, tab(dev) if dev.screen()["number"] == MENU else None)
    total = GLOBAL_PAGES + 1
    go(dev, 8)
    press(dev, "menu", wait=0.5)
    first = here()
    press(dev, "edit_prev", wait=0.6)
    ours = here()
    press(dev, "edit_next", wait=0.6)
    wrapped = here()
    press(dev, "edit_prev", wait=0.6)
    press(dev, "edit_prev", wait=0.6)
    last = here()
    press(dev, "edit_next", wait=0.6)
    again = here()
    press(dev, "write", wait=0.6)
    window = dev.screen()["window"]
    press(dev, "exit", wait=0.6)
    left = dev.screen()["number"]
    want = (MENU, LEVEL_GLOBAL, (GLOBAL_PAGES, total), ("PLUGIN RUNTIME", "ON"), "Global")
    add("global_has_plugin_runtime_last", first == (9, None, (0, total), None, None) and ours == want and wrapped == first
        and last == (9, None, (GLOBAL_PAGES - 1, total), None, None) and again == want and window == 0 and left == 8 and not dev.m.asserts,
        f"first {first}, left {ours}, right {wrapped}, left twice {last}, right {again}, WRITE window {window}, EXIT to {left}")

    pages = du_pages()
    total = DU_FUNCS + len(pages)
    goto_du_function(dev, 0)
    first = here()
    firmware_tab = dark(frame(dev), TAB_ROWS, 0, 39)
    press(dev, "edit_prev", wait=0.6)
    seen = [here()]
    our_tab = dark(frame(dev), TAB_ROWS, 0, 39)
    for _ in pages:
        press(dev, "edit_prev", wait=0.6)
        seen.append(here())
    for _ in pages:
        press(dev, "edit_next", wait=0.6)
    press(dev, "edit_next", wait=0.6)
    round_trip = here()
    press(dev, "edit_prev", wait=0.6)
    press(dev, "exit", wait=0.6)
    left = dev.screen()["number"]
    want = [(MENU, LEVEL_DU, (DU_FUNCS + i, total), None, "Data Util") for i in reversed(range(len(pages)))] + [(15, None, (DU_FUNCS - 1, total), None, None)]
    shown = [(x[0], x[1], x[2], None, x[4]) for x in seen]
    titles = [x[3][0] for x in seen[:-1]]
    add("data_util_tab_as_the_firmware", our_tab == firmware_tab and len(our_tab) > 20, f"{len(our_tab)} label pixels, the firmware's {len(firmware_tab)}, "
        f"differ {len(our_tab ^ firmware_tab)}")
    add("data_util_has_our_pages_last", first == (15, None, (0, total), None, None) and shown == want and titles == list(reversed(pages))
        and round_trip == first and left == 14 and not dev.m.asserts, f"first {first}, left through {seen}, back {round_trip}, EXIT to {left}")
    return out


def blechy_ring_cases(dev):
    """The page of Blechy, the last of the ring: after Event, before the Pattern menu, shown live and gone with EXIT."""
    out = []

    def add(name, ok, detail):
        out.append({"id": f"menu:{name}", "ok": bool(ok), "detail": detail})

    here = lambda: (dev.screen()["number"], state(dev, S_LEVEL), counter(dev), open_app_entry(dev) != 0)
    go(dev, 10)
    press(dev, "edit_next", wait=0.8)
    press(dev, "edit_next", wait=0.8)
    landed = here()
    picture = dev.fb()
    add("blechy_follows_blech", landed == (MENU, LEVEL_BLECHY, (BASE_RING + 2 + CUT_PAGES, RING), True) and any(picture) and not dev.m.asserts, f"{landed}")
    add("blechy_page_shows_him_alone", len(lit(picture, range(64))) > 300 and not lit(picture, range(64)) & {(x, y) for y in range(64) for x in range(70, 128)}, f"{len(lit(picture, range(64)))} pixels")
    dark = blechy_dark(dev)
    add("blechy_page_dark_either_way", dark["on"] == ("plain", True) and dark["off"] == ("complement", False) and not dev.m.asserts, f"{dark}")
    press(dev, "edit_next", wait=0.8)
    pattern = (dev.screen()["number"], counter(dev), open_app_entry(dev))
    add("blechy_right_goes_to_pattern", pattern == (3, (0, RING), 0), f"{pattern}")
    if SYNC_GROUP:
        # SYNC GROUP sits between CHAIN REPEAT, the Pattern menu's last page (15), and the Part menu (17): 16 of the ring (Pascal 29.10.)
        group = lambda: bytes(dev.read(dev.u32(0xC033E6A4) + 4 + SYNC_GROUP_AT, 2))
        for _ in range(SYNC_AT - 1):
            press(dev, "edit_next", wait=0.3)
        chain = (dev.screen()["number"], counter(dev))
        press(dev, "edit_next", wait=0.8)
        sync = (dev.screen()["number"], state(dev, S_LEVEL), counter(dev), open_app_entry(dev), texts_of(dev)[:2], tab(dev))
        add("sync_group_follows_chain_repeat", chain == (3, (SYNC_AT - 1, RING)) and sync == (MENU, LEVEL_SYNC, (SYNC_AT, RING), 0, ("SYNC GROUP", "OFF"), "Pattern")
            and not dev.m.asserts, f"{chain}, then {sync}")
        dev.turn(3, wait=0.3)
        three = (texts_of(dev)[:2], group())
        dev.turn(-10, wait=0.3)
        off = (texts_of(dev)[:2], group())
        add("sync_group_page_sets_the_pattern", three == (("SYNC GROUP", "3"), b"\x03\x00") and off == (("SYNC GROUP", "OFF"), b"\x00\x00")
            and not dev.m.asserts, f"turned +3: {three}, then -10: {off}")
        press(dev, "edit_next", wait=0.8)
        part = (dev.screen()["number"], counter(dev))
        press(dev, "edit_prev", wait=0.8)
        back_sync = (dev.screen()["number"], state(dev, S_LEVEL), counter(dev))
        press(dev, "edit_prev", wait=0.8)
        back_chain = (dev.screen()["number"], counter(dev))
        add("sync_group_between_pattern_and_part", part == (7, (SYNC_AT + 1, RING)) and back_sync == (MENU, LEVEL_SYNC, (SYNC_AT, RING))
            and back_chain == (3, (SYNC_AT - 1, RING)) and not dev.m.asserts, f"right {part}, left {back_sync}, left {back_chain}")
        press(dev, "edit_next", wait=0.8)
        dev.turn(2, wait=0.3)
        press(dev, "write", wait=0.6)
        window = dev.screen()["number"]
        add("sync_group_write_saves_the_pattern", window == 18 and group() == b"\x02\x00" and not dev.m.asserts,
            f"WRITE on SYNC GROUP opens the firmware's pattern write screen (18, as on the Pattern menu's pages): {window}, the group {group()}")
        press(dev, "exit", wait=0.6)
        press(dev, "exit", wait=0.8)
        main = dev.screen()["number"]
        add("sync_group_exit_goes_to_main", main == 1 and not dev.m.asserts, f"screen {main}")
    go(dev, 10)
    for _ in range(3):                  # BLECH, Blechy, the Pattern menu on its first page (Event's EDIT right sets it)
        press(dev, "edit_next", wait=0.8)
    press(dev, "edit_prev", wait=0.8)
    back = here()
    add("blechy_pattern_left_comes_back", back == landed, f"{back}")
    press(dev, "edit_prev", wait=0.8)
    blech = (dev.screen()["number"], state(dev, S_LEVEL), counter(dev), open_app_entry(dev))
    add("blechy_left_goes_to_blech", blech == (MENU, 0, (BASE_RING + 1 + CUT_PAGES, RING), 0), f"{blech}")
    goto_blechy(dev)
    dev.run(0.5)
    before = bytes(dev.m.mmc.card.medium.data) if dev.m.mmc.card else b""
    for key in ("menu", "write"):
        press(dev, key, wait=0.5)
    after = here()
    add("blechy_enter_and_write_do_nothing", after[:2] == (MENU, LEVEL_BLECHY) and after[3] and dev.screen()["window"] == 0 and (not before or bytes(dev.m.mmc.card.medium.data) == before) and not dev.m.asserts, f"{after}")
    dev.turn(5, wait=0.4)
    dev.turn(-9, wait=0.4)
    turned = here()
    add("blechy_dial_changes_nothing", turned == after, f"{turned}")
    uc, arm = dev.m.uc, dev.m.A
    redraw, ticks, sets = ui_redraw(dev), [], []
    code = (script_hooks.MORE3_START, script_hooks.MORE3_END)
    code2 = (script_hooks.MORE4_START, script_hooks.MORE4_END)
    hooks = [uc.hook_add(unicorn.UC_HOOK_CODE, lambda u, a, s, d: ticks.append(u.reg_read(arm.UC_ARM_REG_R0)), begin=dev.a(TICK), end=dev.a(TICK)),
             uc.hook_add(unicorn.UC_HOOK_MEM_WRITE, lambda u, acc, a, size, value, d: sets.append((u.reg_read(arm.UC_ARM_REG_PC), value & 0xFF)), begin=redraw, end=redraw)]
    uc.ctl_flush_tb()
    press(dev, "exit", wait=0.8)
    for hook in hooks:
        uc.hook_del(hook)
    uc.ctl_flush_tb()
    main = (dev.screen()["number"], open_app_entry(dev))
    add("blechy_exit_goes_to_main", main == (1, 0) and not dev.m.asserts, f"{main}")
    # The byte the runtime sets to have the main screen drawn whole is the one the tick reads: the tick's argument plus 0x4C. The
    # runtime takes it from the screen manager's pointer, never a fixed address (the manager moves with the flash content).
    ours = [value for pc, value in sets if code[0] <= pc < code[1] or code2[0] <= pc < code2[1]]
    add("blechy_exit_redraws_through_the_screen_manager", ticks and all(r0 + 0x4C == redraw for r0 in ticks) and 1 in ours,
        f"redraw byte {redraw:#x}, tick arguments {sorted({hex(r0) for r0 in ticks})}, runtime writes {ours}")
    bad = []
    for key in range(0x30):
        goto_blechy(dev)
        dev.m.press(key, True)
        dev.run(0.05)
        dev.m.press(key, False)
        dev.run(0.15)
        if dev.m.asserts:
            bad.append(key)
            break
    add("blechy_all_keys_run", not bad, f"no assertion over 48 keys on his page" if not bad else f"assertion at key {bad}")
    # EDIT off his page: no frame shows a pixel of him that the next page does not have (Discord 26.10., blue with BLECH 1.3.3: his head
    # and feet stayed on SYNC GROUP; the page drew only its widgets over his last picture for 35 ms before the full redraw came). Here EDIT
    # right goes on to the Pattern menu and EDIT left back to the page BLECH.
    bits = lambda fb: {(i, k) for i, b in enumerate(fb) for k in range(8) if b >> k & 1}

    def sending(before, look, after):
        """Whether `look` caught the controller in the middle of one transfer: its first bytes are already those of the next look,
        the rest still those of the one before (a full frame goes in in order and can straddle a 5 ms look)."""
        if after is None or look == after:
            return False
        cut = next(j for j in range(len(look)) if look[j] != after[j])
        return look[cut:] == before[cut:]

    left = []
    for key in ("edit_next", "edit_prev"):
        goto_blechy(dev)
        dev.run(1.0)
        last = (frame(dev), dev.fb())
        dev.m.press(KEYS[key], True)
        looks = []
        for k in range(40):
            dev.run(0.005)
            if k == 10:
                dev.m.press(KEYS[key], False)
            looks.append((frame(dev), dev.fb()))
        dev.run(0.5)
        settled = (frame(dev), dev.fb())
        for i, kind in enumerate(("frame", "display")):
            his = bits(last[i]) - bits(settled[i])
            seq = [last[i]] + [look[i] for look in looks] + [None]
            # only his pixels in bytes still as in his picture: the next page draws in steps (its title bar solid first, the text cut in a
            # frame later), and that bar can cover a pixel of him in a byte that is neither his picture nor the settled page
            kept = lambda look: {(j, b) for j, b in his if look[j] == last[i][j]}
            stale = [5 * k for k in range(1, len(seq) - 1) if seq[k] != last[i] and kept(seq[k]) and not sending(seq[k - 1], seq[k], seq[k + 1])]
            if stale:
                left.append(f"{key} {kind} at {stale[:4]} ms")
    add("blechy_leaves_no_trace", not left and not dev.m.asserts,
        "EDIT right and left off his page: every look every 5 ms is his last picture or has none of his pixels the next page lacks"
        + (f"; his pixels on the next page: {left}" if left else ""))
    go(dev, 8)
    return out


def ring_cases(payload, flash=None):
    """The ring, the firmware's menus with our pages and the list that remembers its group, on one device."""
    out = []

    def add(name, ok, detail):
        out.append({"id": f"menu:{name}", "ok": bool(ok), "detail": detail})

    dev = boot(payload, flash)
    add("armed", state(dev, S_ON) == 1 and state(dev, S_COUNT) == 1 and state(dev, S_LEVEL) == 0, f"on={state(dev, S_ON)}, ring pages={state(dev, S_COUNT)}")

    # the ring: BLECH is one page of it, the last menu behind Event, then the page of Blechy (device 18.10.), in the look of Data Util's page
    here = lambda: (dev.screen()["number"], state(dev, S_LEVEL), state(dev, S_PAGE), counter(dev), texts_of(dev), tab(dev))
    go(dev, 10)
    press(dev, "edit_next")
    page = here()
    press(dev, "edit_next")
    after = (dev.screen()["number"], state(dev, S_LEVEL))
    press(dev, "edit_prev")
    again = here()
    press(dev, "edit_prev")
    add("ring_forward", page == (MENU, 0, 0, (BASE_RING + 1 + CUT_PAGES, RING), ("BLECH", "", PRESS), "BLECH") and after == (MENU, LEVEL_BLECHY), f"{page}, then {after}")
    add("ring_backward", again == page and dev.screen()["number"] == 10, f"{again}, then screen {dev.screen()['number']}")
    go(dev, 8)
    press(dev, "edit_next")
    right = dev.screen()["number"]
    press(dev, "edit_prev")
    add("global_and_data_util_are_neighbours", right == 14 and dev.screen()["number"] == 8, f"Global right {right}, then left {dev.screen()['number']}")

    go(dev, 14)
    add("neighbour_counters", counter(dev) == (BASE_RING - 1 + CUT_PAGES, RING), f"Data Util {counter(dev)}")
    go(dev, 8)
    add("global_counter", counter(dev) == (BASE_RING - 2 + CUT_PAGES, RING), f"Global {counter(dev)}")
    go(dev, 10)
    add("event_counter", counter(dev) == (BASE_RING + CUT_PAGES, RING), f"Event {counter(dev)}")
    out.extend(firmware_menu_cases(dev))

    # the list opens on the group it was last left from, also after a trip through the other menus (device 18.10.)
    goto_ring(dev)
    press(dev, "menu", wait=0.4)
    for _ in range(LIST_PLUGINS):
        press(dev, "edit_next", wait=0.3)
    press(dev, "menu", wait=0.4)
    inside = (state(dev, S_LEVEL), state(dev, S_GROUP))
    press(dev, "exit", wait=0.4)
    press(dev, "exit", wait=0.4)
    go(dev, 8)
    go(dev, 10)
    press(dev, "edit_next", wait=0.4)
    press(dev, "menu", wait=0.4)
    back = (state(dev, S_LEVEL), state(dev, S_PAGE), texts_of(dev)[0])
    add("list_remembers_the_group", inside == (2, GROUP_PLUGINS) and back == (1, LIST_PLUGINS, LIST_PAGES[LIST_PLUGINS]), f"in {inside}, back {back}")
    return out


def list_cases(payload, flash=None):
    """The list of the groups, its pages, EXIT, WRITE, the value and every key, on a device of its own."""
    out = []

    def add(name, ok, detail):
        out.append({"id": f"menu:{name}", "ok": bool(ok), "detail": detail})

    dev = boot(payload, flash)
    # ENTER opens the list of the groups, ENTER on a group its pages, EXIT goes up one level each time and leaves at the ring
    dev.m.uc.mem_write(STATE + S_TOP, struct.pack("<I", 0))     # the list as after power-on, on its first group
    goto_ring(dev)
    press(dev, "menu")
    steps = []
    for _ in range(LIST_COUNT):
        steps.append((dev.screen()["number"], state(dev, S_LEVEL), state(dev, S_PAGE), counter(dev), texts_of(dev), tab(dev)))
        press(dev, "edit_next")
    wrapped = (dev.screen()["number"], state(dev, S_PAGE))
    want = [(MENU, 1, page, (page, LIST_COUNT), (title, "", PRESS), "BLECH") for page, title in enumerate(LIST_PAGES)]
    if LIST_DEV is not None:
        want.append((MENU, 1, LIST_DEV, (LIST_DEV, LIST_COUNT), ("DEV MODE", "OFF", ""), "BLECH"))
    want.append((MENU, 1, LIST_VERSION, (LIST_VERSION, LIST_COUNT), (*version_texts(payload), ""), "BLECH"))
    add("enter_opens_the_list_of_groups", steps == want and wrapped == (MENU, 0), f"{steps}, then {wrapped}")
    # VERSION, the last row: the version of the set this copy was patched with and the firmware it is for; ENTER, WRITE and the dial change nothing
    goto_top(dev, LIST_VERSION)
    shown = texts_of(dev)
    press(dev, "menu", wait=0.4)
    press(dev, "write", wait=0.4)
    dev.turn(1, wait=0.2)
    after = (dev.screen()["number"], state(dev, S_LEVEL), state(dev, S_PAGE), texts_of(dev), dev.screen()["window"])
    title = version_texts(payload)[0]
    add("version_page", shown == (*version_texts(payload), "") and (title == "BLECH" or re.fullmatch(r"BLECH \d+\.\d+\.\d+|BLECH \d+\.\d+(\.\d+)? BETA", title))
        and after == (MENU, 1, LIST_VERSION, shown, 0) and not dev.m.asserts, f"{shown}, after ENTER, WRITE and the dial {after}")
    # ENTER on PLUGINS opens the list of MANAGE PLUGINS straight away; without plugins its one page says so, EXIT goes back to the row
    goto_top(dev, LIST_PLUGINS)
    press(dev, "menu", wait=0.4)
    inside = (dev.screen()["number"], state(dev, S_LEVEL), state(dev, S_GROUP), state(dev, S_PAGE), counter(dev), texts_of(dev))
    plugins_tab = tab(dev)
    press(dev, "exit", wait=0.4)
    out_again = (state(dev, S_LEVEL), state(dev, S_PAGE), text(dev, S_TITLE))
    add("enter_goes_into_the_group", inside == (MENU, 2, GROUP_PLUGINS, 0, (0, 1), ("MANAGE PLUGINS", "No Plugin", "")) and plugins_tab == "Plugins"
        and out_again == (1, LIST_PLUGINS, "PLUGINS"), f"{inside}, EXIT {out_again}")
    goto_top(dev, LIST_FEATURES)
    press(dev, "menu")
    features = (state(dev, S_LEVEL), state(dev, S_GROUP), counter(dev), tab(dev), [])
    want = [(title, "OFF" if title in GLIDE_PAGES + USB_AUDIO_PAGES else {"BUILD MODE": "", "TUBE": "OFF", "TUBE DRIVE": "5", "TUBE ASYM": "4"}.get(title, "ON")) for title in feature_pages()]   # the tube curve starts off, at its default DRIVE 5 and ASYM 4
    for _ in want:
        features[4].append(texts_of(dev)[:2])
        press(dev, "edit_next")
    add("features_group_lists_the_switches", features[:4] == (2, GROUP_FEATURES, (0, len(want)), "Feature")
        and features[4] == want and state(dev, S_PAGE) == 0, str(features))
    goto_top(dev, LIST_FEATURES)
    press(dev, "menu")
    press(dev, "edit_prev")
    wrapped = (state(dev, S_PAGE), counter(dev), text(dev, S_TITLE))
    press(dev, "edit_next")
    forward = (state(dev, S_PAGE), counter(dev), text(dev, S_TITLE), dev.screen()["number"])
    last = feature_count() - 1
    add("group_pages_wrap_and_count_alone", wrapped == (last, (last, last + 1), feature_pages()[last]) and forward == (0, (0, last + 1), FEATURE_PAGES[0], MENU),
        f"{wrapped}, {forward}")
    press(dev, "exit")
    up = (dev.screen()["number"], state(dev, S_LEVEL), state(dev, S_PAGE), counter(dev), text(dev, S_TITLE))
    add("exit_goes_one_level_up", up == (MENU, 1, LIST_FEATURES, (LIST_FEATURES, LIST_COUNT), "FEATURES") and tab(dev) == "BLECH", str(up))
    goto_top(dev, LIST_CUSTOM)
    press(dev, "menu")
    press(dev, "edit_next")
    press(dev, "exit")
    back_at = (state(dev, S_LEVEL), state(dev, S_PAGE), text(dev, S_TITLE))
    add("exit_returns_to_the_groups_row", back_at == (1, LIST_CUSTOM, "CUSTOMIZATION"), str(back_at))
    press(dev, "exit")
    to_ring = (dev.screen()["number"], state(dev, S_LEVEL), text(dev, S_TITLE))
    press(dev, "exit")
    add("exit_to_main", to_ring == (MENU, 0, "BLECH") and dev.screen()["number"] == 1 and not dev.m.asserts, f"{to_ring}, then screen {dev.screen()['number']}")
    press(dev, "menu")
    add("menu_key_returns", dev.screen()["number"] == MENU and state(dev, S_LEVEL) == 0, f"screen {dev.screen()['number']}, level {state(dev, S_LEVEL)}")

    goto_group(dev, GROUP_FEATURES, FEAT_MFX)
    first = dev.screen()
    press(dev, "write", wait=0.4)
    window = dev.screen()
    add("write_opens_nothing", first["number"] == MENU and window["number"] == MENU and window["window"] == 0 and not dev.m.asserts,
        f"screen {window['number']}, window {window['window']}")
    goto_global(dev)
    dev.turn(1, wait=0.2)
    dev.turn(-1, wait=0.2)
    turned = (state(dev, S_RUN), text(dev, S_TITLE), text(dev, S_VALUE))
    add("value_turns_plugin_runtime", turned == (0, "PLUGIN RUNTIME", "OFF, RESTART"), str(turned))
    seen_keys = set()
    for key in range(0x30):
        go(dev, MENU)
        dev.m.press(key, True)
        dev.run(0.05)
        dev.m.press(key, False)
        dev.run(0.15)
        seen_keys.add(dev.screen()["number"])
        if dev.m.asserts:
            break
    add("all_keys_run", not dev.m.asserts, f"no assertion over 48 keys, screens {sorted(seen_keys)}" if not dev.m.asserts else f"asserts {dev.m.asserts}")
    return out


def page_cases(payload, flash=None):
    """No page is crowded or shows a cut-off label, on a device of its own."""
    out = []

    def add(name, ok, detail):
        out.append({"id": f"menu:{name}", "ok": bool(ok), "detail": detail})

    dev = boot(payload, flash)
    # no page runs its texts together or into the edge, none shows a label that is cut off
    pages = [("ring", 0), ("global", 0)] + [("du", page) for page in range(len(du_pages()))] + [("list", page) for page in range(LIST_COUNT)] + [(GROUP_PLUGINS, 0)]
    pages += [(GROUP_CUSTOM, page) for page in range(2)] + [(GROUP_DISPLAY, page) for page in range(7)] + [(GROUP_LED, page) for page in range(8 + (custom_extra(dev) > 0))]
    pages += [(GROUP_PADS, page) for page in range(3)] + [(GROUP_PSAVE, page) for page in range(2)] + [(GROUP_FEATURES, page) for page in range(feature_count())]
    crowded = []
    for group, page in pages:
        if group == "ring":
            goto_ring(dev)
        elif group == "global":
            goto_global(dev)
        elif group == "du":
            goto_du(dev, page)
        elif group == "list":
            goto_top(dev, page)
        else:
            goto_group(dev, group, page)
        found = page_overlap(dev)
        if found:
            crowded.append((group, page, texts_of(dev)[0], found))
    add("pages_are_clean", not crowded, f"{len(pages)} pages, crowded: {crowded}")
    goto_blechy(dev)
    add("blechy_page_has_no_text", texts_of(dev) == ("", "", ""), f"{texts_of(dev)}")
    goto_ring(dev)
    clipped =[problem for label in TAB_LABELS for problem in [label_problem(dev, label, 38, 40)] if problem]
    add("tab_labels_fit", not clipped, f"{len(TAB_LABELS)} labels beside the widest counter (39/40): {clipped}")
    return out


def exit_held_cases(payload, flash=None):
    """With EXIT held at power-on the firmware's menus stay stock."""
    out = []

    def add(name, ok, detail):
        out.append({"id": f"menu:{name}", "ok": bool(ok), "detail": detail})

    stock = boot(payload, flash, held=KILL)
    go(stock, 8)
    press(stock, "edit_next")
    add("exit_held_is_stock", state(stock, S_ON) != 1 and stock.screen()["number"] == 14 and counter(stock) == (BASE_RING - 2, BASE_RING) and not stock.m.asserts,
        f"on={state(stock, S_ON):#x}, screen {stock.screen()['number']}, Data Util {counter(stock)}")
    press(stock, "edit_prev")
    press(stock, "edit_next")
    go(stock, 14)
    press(stock, "edit_prev")
    add("exit_held_left_is_stock", stock.screen()["number"] == 8 and not stock.m.asserts, f"screen {stock.screen()['number']}")
    # the ring of the firmware is untouched: Event goes straight on to the Pattern menu and back, there is no page of Blechy
    go(stock, 10)
    press(stock, "edit_next", wait=0.5)
    on_right = (stock.screen()["number"], counter(stock))
    press(stock, "edit_prev", wait=0.5)
    on_left = (stock.screen()["number"], counter(stock))
    add("exit_held_has_no_blechy_page", on_right == (3, (0, BASE_RING)) and on_left == (10, (BASE_RING - 1, BASE_RING)) and state(stock, S_ON) != 1 and not stock.m.asserts,
        f"Event right {on_right}, Pattern left {on_left}")
    # CHAIN REPEAT goes straight on to the Part menu, GLOBAL PARAMETERS and DATA UTILITY wrap round their own pages
    go(stock, 7)
    press(stock, "edit_prev", wait=0.5)
    part_left = (stock.screen()["number"], counter(stock))
    press(stock, "edit_next", wait=0.5)
    chain_right = (stock.screen()["number"], counter(stock))
    go(stock, 8)
    press(stock, "menu", wait=0.5)
    press(stock, "edit_prev", wait=0.5)
    global_left = (stock.screen()["number"], counter(stock))
    go(stock, 14)
    press(stock, "menu", wait=0.5)
    press(stock, "edit_prev", wait=0.5)
    du_left = (stock.screen()["number"], counter(stock))
    add("exit_held_firmware_menus_are_stock", part_left == (3, (14, BASE_RING)) and chain_right == (7, (15, BASE_RING)) and global_left == (9, (GLOBAL_PAGES - 1, GLOBAL_PAGES))
        and du_left == (15, (DU_FUNCS - 1, DU_FUNCS)) and not stock.m.asserts, f"Part left {part_left}, then right {chain_right}, Global left {global_left}, Data Util left {du_left}")
    return out


def blechy_ring_part(payload, flash=None):
    """blechy_ring_cases on a device of its own."""
    return blechy_ring_cases(boot(payload, flash))


ORIG_X, ORIG_ROWS = range(36, 51), range(55, 62)     # where the firmware draws its ORIG badge (15 x 8 at 36, 55); the last row of the plate is left out, the theme's checker runs through it
ORIG_FLAG = 0x49                                     # the byte of the text widget (the screen's widget at 0x24) that the firmware's draw reads


def orig_pixels(dev):
    """The lit pixels of the ORIG badge's place."""
    return {(x, y) for x, y in lit(dev.fb(), ORIG_ROWS) if x in ORIG_X}


def orig_shown(dev):
    """True when the page shows the ORIG badge (the widget's flag is set and the badge is on the display), False when it shows none;
    None when the flag and the display disagree."""
    flag = dev.read(dev.u32(screen_object(dev) + MENU_WIDGET) + ORIG_FLAG, 1)[0]
    pixels = len(orig_pixels(dev))
    return True if flag and pixels > 20 else False if not flag and not pixels else None


def orig_pages():
    """(name, how to reach it) of every page of the BLECH menu that shows a setting (BUILD MODE, the last of FEATURES, shows none)."""
    pages = [("PLUGIN RUNTIME", lambda dev: goto_global(dev))]
    for group, count in ((GROUP_DISPLAY, 7), (GROUP_LED, 9), (GROUP_PADS, 3), (GROUP_PSAVE, 2), (GROUP_FEATURES, feature_count() - BUILD_PAGE)):
        pages += [(f"{group}:{page}", lambda dev, group=group, page=page: goto_group(dev, group, page)) for page in range(count)]
    return pages


def orig_cases(payload, flash=None):
    """The ORIG badge on the pages of the BLECH menu, as the firmware shows it on its own: on the value that is stored (the file's, the
    defaults without one), gone after the dial changed it, back when it is turned back; at the place and in the look of the
    firmware's badge (GLOBAL PARAMETERS); a changed value kept with WRITE is the stored one afterwards; pages that show no setting
    have no badge."""
    out = []

    def add(name, ok, detail):
        out.append({"id": f"menu:orig_{name}", "ok": bool(ok), "detail": detail})

    dev = boot(payload, flash, files=CARD_FOLDER, adapter=True)
    start, changed, back, stuck = {}, {}, {}, []
    for name, reach in orig_pages():
        reach(dev)
        before = texts_of(dev)
        start[name] = orig_shown(dev)
        for step in (1, -1):
            dev.turn(step, wait=0.3)
            if texts_of(dev) != before:
                break
        else:
            stuck.append(name)
            continue
        changed[name] = orig_shown(dev)
        dev.turn(-step, wait=0.3)
        back[name] = (orig_shown(dev), texts_of(dev) == before)
        if not back[name][1]:       # the colour pages are hue, saturation and brightness over three levels: a step back need not be the value before; the next page starts on a device of its own
            dev = boot(payload, flash, files=CARD_FOLDER, adapter=True)
    add("shown_on_the_stored_value", start and all(v is True for v in start.values()), f"{start}")
    add("gone_after_a_change", changed and not any(changed.values()) and not stuck, f"changed {changed}, pages where the dial changed nothing {stuck}")
    add("back_on_returning", back and all(shown == restored for shown, restored in back.values()) and sum(restored for _, restored in back.values()) > 20, f"(badge, the value is the one before) {back}")

    # the same plate in the same place as on the firmware's own pages
    goto_group(dev, GROUP_FEATURES, FEAT_PC)
    ours = orig_pixels(dev)
    go(dev, 9)
    dev.run(0.4)
    theirs = orig_pixels(dev)
    add("look_of_the_firmware", ours and ours == theirs, f"ours {len(ours)} pixels, GLOBAL PARAMETERS {len(theirs)}, same {ours == theirs}")

    # a changed value kept with WRITE is the stored one; the old one is a change then
    goto_group(dev, GROUP_FEATURES, FEAT_TM)
    dev.turn(-1, wait=0.3)
    off = orig_shown(dev), texts_of(dev)[1]
    press(dev, "write", wait=0.6)
    kept = orig_shown(dev)
    dev.turn(1, wait=0.3)
    on = orig_shown(dev), texts_of(dev)[1]
    dev.turn(-1, wait=0.3)
    off_again = orig_shown(dev), texts_of(dev)[1]
    add("write_keeps_the_new_value", off == (False, "OFF") and kept is True and on == (False, "ON") and off_again == (True, "OFF"),
        f"changed {off}, after WRITE {kept}, back to the old value {on}, to the kept one {off_again}")

    # the value a settings file holds at the start: PATTERN CONFIRM off and the display not inverted are the file's, the other pages are the defaults
    stored = boot(payload, flash, files={**CARD_FOLDER, SETTINGS_PATHS[0]: settings_file_v2(2, 3 | PC_OFF_BIT, look_word(0, invert=0))}, adapter=True)
    goto_group(stored, GROUP_FEATURES, FEAT_PC)
    file_off = texts_of(stored)[1], orig_shown(stored)
    stored.turn(1, wait=0.3)
    file_on = texts_of(stored)[1], orig_shown(stored)
    stored.turn(-1, wait=0.3)
    file_off_again = texts_of(stored)[1], orig_shown(stored)
    goto_group(stored, GROUP_DISPLAY, 4)
    inverted_off = texts_of(stored)[1], orig_shown(stored)
    add("file_value_is_the_stored_one", file_off == ("OFF", True) and file_on == ("ON", False) and file_off_again == ("OFF", True) and inverted_off[1] is True and not stored.m.asserts,
        f"PATTERN CONFIRM {file_off}, turned up {file_on}, back {file_off_again}; DISPLAY INVERT {inverted_off}")

    # without a card the defaults are the stored values
    bare = boot(payload, flash, adapter=True, card=False)
    goto_group(bare, GROUP_FEATURES, FEAT_TM)
    bare_page = orig_shown(bare)
    bare.turn(-1, wait=0.3)
    add("no_card_shows_the_defaults", bare_page is True and orig_shown(bare) is False and not bare.m.asserts, f"at the start {bare_page}, after the dial {orig_shown(bare)}")

    # the pages that show no setting have none: the list of the groups, the groups themselves, VERSION
    plain = {}
    for name, reach in (("groups", lambda: goto_top(dev, 0)), ("plugins", lambda: goto_group(dev, GROUP_PLUGINS, 0)), ("version", lambda: goto_top(dev, LIST_VERSION)),
                        ("sync_group", lambda: _enter(dev, LEVEL_SYNC)), ("ring", lambda: goto_ring(dev))):
        reach()
        plain[name] = orig_shown(dev)
    add("not_on_pages_without_a_setting", not any(plain.values()), f"{plain}")
    return out


def egg_part(payload, flash=None):
    """The egg on the page VERSION (egg_cases.py) on devices of its own."""
    import egg_cases
    return egg_cases.cases(payload, flash)


def du_window_counter_part(payload, flash=None):
    """The page counter of a DATA UTILITY window shows the function's place in the list: Korg's firmware built SOFTWARE UPDATE (14) as
    13 and IMPORT SAMPLE (9) as 8, the blue's SOFTWARE UPDATE (11) as 8 (script_hooks.WORDS, docs/messungen/2026-11-23-data-utility-zaehler.md).
    The window's counter is read where it is made, at the counter constructor (r1 the index, r2 the total)."""
    synth = synthaddr.is_synth(payload)
    make = 0xC007A110 if synth else 0xC008A83C
    out = []
    for index, name in ((10, "software_update"),) if synth else ((8, "import_sample"), (13, "software_update")):
        dev = boot(payload, flash, adapter=True)
        made = []
        dev.m.uc.hook_add(unicorn.UC_HOOK_CODE, lambda uc, *_: made.append((uc.reg_read(arm_const.UC_ARM_REG_R1), uc.reg_read(arm_const.UC_ARM_REG_R2))),
                          begin=make, end=make)
        goto_du_function(dev, index)
        made.clear()
        press(dev, "menu", wait=1.0)
        out.append({"id": f"menu:du_window_counter_{name}", "ok": made[:1] == [(index, DU_FUNCS)] and not dev.m.asserts,
                    "detail": f"function {index + 1} of {DU_FUNCS}, its window made the counter {made}"})
    return out


def du_groups_part(payload, flash=None):
    return du_groups_cases.navigation_cases(payload, flash)


def du_groups_native_part(payload, flash=None):
    return du_groups_cases.native_cases(payload, flash)


def du_groups_fallback_part(payload, flash=None):
    return du_groups_cases.fallback_cases(payload, flash)


def du_groups_same_files_part(payload, flash=None):
    return du_groups_cases.same_files_cases(payload, flash) + du_groups_cases.pcm_export_cases(payload)


# What cases_task(i) runs, in the order of cases(). Each boots its own device, so they run side by side.
WORKING_INDEX = {"synth": 24}            # Korg's "Working..." window in the screen factory (script_hooks.py WK_INDEX), 25 on the Sampler


def working_seen(dev):
    """True while Korg's "Working..." window is the window open and its box is on the display (its top edge, rows 12 and 13)."""
    mgr = dev.u32(SCREEN_MANAGER)
    if not mgr or not dev.u32(mgr + 0x24) or dev.u32(mgr + 0x30) != WORKING_INDEX.get(dev.m.profile.build, 25):
        return False
    fb = dev.fb()
    return any(all((fb[(y // 8) * 128 + x] >> (y % 8)) & 1 for x in range(6, 120)) for y in (12, 13))


def watch_working(dev, do, settle):
    """Runs `do` and then `settle` seconds -> (whether the window reached the display meanwhile, whether it is gone after)."""
    seen = []
    run_slice = dev.m.run_slice

    def slice_(*args, **kwargs):
        out = run_slice(*args, **kwargs)
        if not seen and working_seen(dev):
            seen.append(dev.m.time_ns)
        return out
    dev.m.run_slice = slice_
    try:
        do()
        dev.run(settle)
    finally:
        dev.m.run_slice = run_slice
    mgr = dev.u32(SCREEN_MANAGER)
    gone = not (dev.u32(mgr + 0x24) and dev.u32(mgr + 0x30) == WORKING_INDEX.get(dev.m.profile.build, 25))
    return bool(seen), gone


def working_cases(payload, flash=None):
    """Korg's "Working..." window (script_menu.s, menu_working) while the UI task reads or writes the card or the flash: opening the
    plugin list reads the header of every plugin file, WRITE saves the settings, a card put in after the start is mounted and its
    settings read. Each shows the firmware's window on the display while it runs and closes it after, and the screen then is the
    one it would be without it."""
    out = []

    def add(name, ok, detail):
        out.append({"id": f"menu:working_{name}", "ok": bool(ok), "detail": detail})

    def blech(name):
        block = bytearray(256)
        struct.pack_into("<I", block, 0, 0x52435347)
        block[36:52] = name.encode().ljust(16, b"\0")
        return bytes(block)

    files = {**CARD_FOLDER, **{f"/KORG/blechtribe/Plugin/file{i:02d}.blech": blech(f"file{i:02d}") for i in range(30)}}
    dev = boot(payload, flash, files=files)
    goto_top(dev, LIST_PLUGINS)
    seen, gone = watch_working(dev, lambda: dev.press("menu", 0.05), 1.0)
    listed = (state(dev, S_LEVEL), counter(dev), texts_of(dev))
    add("plugin_list", seen and gone and listed == (LEVEL_PLUGIN, (0, 30), ("file00", "OFF", "")) and not dev.m.asserts,
        f"window on the display {seen}, closed after {gone}, then {listed}")
    goto_group(dev, GROUP_FEATURES, FEAT_PC)
    dev.turn(-1, 0.3)
    seen, gone = watch_working(dev, lambda: dev.press("write", 0.05), 1.0)
    add("write", seen and gone and texts_of(dev)[0] == "PATTERN CONFIRM" and not dev.m.asserts, f"window on the display {seen}, closed after {gone}, then {texts_of(dev)}")
    late = boot(payload, flash, files=files, card=False)
    late.run(0.5)
    seen, gone = watch_working(late, lambda: late.m.insert_card(SDCard(MemoryMedium(card_image(files)))), 2.5)
    add("card_put_in", seen and gone and state(late, 0x1B0) == 0xFF and not late.m.asserts,
        f"window on the display {seen}, closed after {gone}, card state {state(late, 0x1B0):#x} (0xff read)")
    return out


PLUGIN_MAGIC = 0x52435347
LIST_TITLES_AT = script_hooks.CARD + 0x300   # the plugin names the list read, 16 bytes each (script_menu.s:LIST_TITLES)


def plugin_file(name, size=256):
    block = bytearray(size)
    struct.pack_into("<I", block, 0, PLUGIN_MAGIC)
    block[36:52] = name.encode().ljust(16, b"\0")
    return bytes(block)


def open_list_counted(payload, flash, image):
    """Boots with the card `image`, opens MANAGE PLUGINS -> (device, the card blocks read meanwhile)."""
    dev = boot(payload, flash, image=image)
    goto_top(dev, LIST_PLUGINS)
    dev.run(0.3)
    before = dev.m.mmc.card.sectors_read
    dev.press("menu", 0.05)
    dev.run(2.0)
    return dev, dev.m.mmc.card.sectors_read - before


def list_reads_part(payload, flash=None):
    """Opening MANAGE PLUGINS reads the header of every plugin file at the folder entry f_readdir has just read
    (script_menu.s:menu_list_entry), not by its path: the block reads grow with the number of files, not with its square
    (1.4.10: 9, 69, 314, 964 reads for 1, 10, 30, 60 files). A folder that holds names of every length, AppleDouble files, files
    that are no plugin, gaps of deleted files and a fragmented plugin lists the same plugin names in the order of the folder."""
    out = []

    def add(name, ok, detail):
        out.append({"id": f"menu:list_{name}", "ok": bool(ok), "detail": detail})

    measured, ok = [], True
    for n in (1, 10, 30, 60):
        files = {**CARD_FOLDER, **{f"/KORG/blechtribe/Plugin/Plugin file {i:02d}.blech": plugin_file(f"file{i:02d}") for i in range(n)}}
        dev, reads = open_list_counted(payload, flash, card_image(files))
        names = [dev.read(LIST_TITLES_AT + 16 * i, 16).split(b"\0")[0].decode("latin-1") for i in range(n)]
        ok = ok and counter(dev) == (0, n) and names == [f"file{i:02d}" for i in range(n)] and reads <= 10 + 3 * n and not dev.m.asserts
        measured.append(f"{n} files {reads} reads")
    add("reads_linear", ok, ", ".join(measured) + " (at most 10 + 3 per file)")

    img = fat32.format_image(64 * 1024 * 1024)
    volume = fat32.Volume(img)
    for path, data in CARD_FOLDER.items():
        volume.write(path, data)
    folder = "/KORG/blechtribe/Plugin/"
    for i in range(40):
        name = (f"p{i:02d}" if i % 3 == 0 else f"Plugin with a rather long file name number {i:02d}" if i % 6 == 1 else f"Long plugin name {i:02d}" if i % 3 == 1 else f"PLUG{i:02d}") + ".blech"
        volume.write(folder + (name.upper() if i % 5 == 0 else name), plugin_file(f"title{i:02d}"[:15], 256 + 512 * (i % 4)))
        if i % 3 == 0:
            volume.write(folder + f"gap{i:02d}.blech", plugin_file("gone", 1024))
        if i % 7 == 0:
            volume.write(folder + f"._x{i:02d}.blech", b"\0\5\x16\7" + bytes(4092))
            volume.write(folder + f"notes{i:02d}.blech", b"no plugin" * 20)
    for i in range(0, 40, 3):
        volume.delete(folder + f"gap{i:02d}.blech")
    volume.hint = 2                                     # the next file fills the gaps first: one in several pieces
    volume.write(folder + "fragmented.blech", plugin_file("fragmented", 6000))
    volume.write(folder + "readme.txt", b"text")
    chain = volume.chain(volume.stat(folder + "fragmented.blech").cluster)
    want = []
    for e in volume.listdir(folder):
        data = volume.read(folder + e.name) if not e.is_dir else b""
        if (e.name.lower().endswith(".blech") and not e.name.startswith(".") and len(e.name) <= 31 and len(data) >= 52
                and struct.unpack_from("<I", data)[0] == PLUGIN_MAGIC):
            want.append(data[36:51].split(b"\0")[0].decode())
    volume.close()
    dev, reads = open_list_counted(payload, flash, img)
    names = [dev.read(LIST_TITLES_AT + 16 * i, 16).split(b"\0")[0].decode("latin-1") for i in range(len(want))]
    pieces = 1 + sum(b != a + 1 for a, b in zip(chain, chain[1:]))
    add("titles_from_entries", counter(dev) == (0, len(want)) and names == want and pieces > 1 and not dev.m.asserts,
        f"{len(want)} plugins in folder order {names == want} (first differing: {next((p for p in zip(names, want) if p[0] != p[1]), None)}), "
        f"fragmented file in {pieces} pieces, {reads} reads")
    return out


QUEUE_PUT = 0xC0070978                  # puts an event (r1) into Korg's event queue (r0), tools/patch/event_queue.py


def event_queue_part(payload, flash=None):
    """Two events put at the same time both arrive: the firmware's put runs on its own, and at each of its instructions where interrupts
    are on, another task puts a whole event in between. Also across the wrap of the index, and the caller's interrupt state comes back."""
    put = synthaddr.tr(QUEUE_PUT) if synthaddr.is_synth(payload) else QUEUE_PUT
    queue, first, second, stack, back = 0xC0700000, 0xC0702000, 0xC0702100, 0xC0704000, 0xC0705000
    uc = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_ARM)
    uc.mem_map(IMAGE, 0x800000)
    uc.mem_write(IMAGE, bytes(payload))
    uc.mem_write(first, struct.pack("<4I", 0, 0x11, 0x1111, 0x111111))
    uc.mem_write(second, struct.pack("<4I", 0, 0x22, 0x2222, 0x222222))

    def execute(begin, until):
        uc.ctl_flush_tb()          # a block translated before runs past an end inside it
        uc.emu_start(begin, until)

    def run(start, cpsr, other_at=put):
        """The put, with the other task's put before the instruction at `other_at` if interrupts are on there. -> (whether it got in,
        the events in the queue, CPSR at the end)"""
        uc.mem_write(queue, bytes(0x10 + 256 * 16))
        uc.mem_write(queue + 4, struct.pack("<2I", start, start))
        for reg, value in ((arm_const.UC_ARM_REG_CPSR, cpsr), (arm_const.UC_ARM_REG_SP, stack), (arm_const.UC_ARM_REG_LR, back),
                           (arm_const.UC_ARM_REG_R0, queue), (arm_const.UC_ARM_REG_R1, first)):
            uc.reg_write(reg, value)
        if other_at != put:
            execute(put, other_at)
        entered = other_at != put and not uc.reg_read(arm_const.UC_ARM_REG_CPSR) & 0x80
        if entered:
            task = uc.context_save()
            uc.reg_write(arm_const.UC_ARM_REG_R0, queue)
            uc.reg_write(arm_const.UC_ARM_REG_R1, second)
            execute(put, back)
            uc.context_restore(task)
        execute(other_at, back)
        write, read = struct.unpack("<2I", uc.mem_read(queue + 4, 8))
        places = [(read + i) & 0xFF for i in range((write - read) & 0xFF)]
        events = [struct.unpack("<B3x2I", uc.mem_read(queue + 0x10 + 16 * at, 12)) for at in places]
        return entered, sorted(events), uc.reg_read(arm_const.UC_ARM_REG_CPSR)

    one, two = (0x11, 0x1111, 0x111111), (0x22, 0x2222, 0x222222)
    lost, entered, plain = [], 0, []
    for start in (0, 254, 255):
        for cpsr in (0x13, 0x93):        # supervisor mode, interrupts on and off
            _, events, after = run(start, cpsr)
            plain.append(events == [one] and after & 0xFF == cpsr)
        at = put + 4
        while struct.unpack_from("<I", payload, at - 4 - IMAGE)[0] != 0xE12FFF1E:        # up to the function's bx lr
            came, events, _ = run(start, 0x13, at)
            entered += came
            if came and events != [one, two]:
                lost.append((start, (at - put) // 4, events))
            at += 4
    return [{"id": "menu:event_queue_puts_one", "ok": all(plain), "detail": str(plain)},
            {"id": "menu:event_queue_keeps_both", "ok": entered > 0 and not lost,
             "detail": f"{entered} interruptions, lost at (index, instruction, events) {lost[:6]}"}]


CASES_PARTS = (ring_cases, blechy_ring_part, list_cases, page_cases, exit_held_cases, orig_cases, egg_part, du_window_counter_part, du_groups_part, du_groups_native_part, du_groups_fallback_part, du_groups_same_files_part, working_cases, list_reads_part, event_queue_part)


def cases(payload, flash=None, settings=True):
    """The menu cases as check.py entries [{id, ok, detail}]; the settings cases (settings_cases) come last unless `settings` is False."""
    out = [entry for part in CASES_PARTS for entry in part(payload, flash)]
    if settings:
        out.extend(settings_cases(payload, flash))
    return out


S_EFF_RUN, S_EFF_MFX, S_GEN, S_STATUS = 24, 28, 32, 36
RUNTIME = script_hooks.RUNTIME
CARD_STATUS = 164
SETTINGS_PATHS = ("/KORG/blechtribe/settings.a.bin", "/KORG/blechtribe/settings.b.bin")
CARD_FOLDER = {"/KORG/blechtribe/Sample/placeholder": b"1"}
MEDIA = "/KORG/blechtribe/Media/"     # the folder SPLASH IMPORT lists
FS_OPEN = 0xC009DB60


def settings_file(generation, flags, bad_crc=False, trusted=(), count=None):
    head = struct.pack("<IHHII", 0x54455347, 1, len(trusted) if count is None else count, generation, flags) + struct.pack(f"<{len(trusted)}I", *trusted)
    crc = zlib.crc32(head) & 0xFFFFFFFF
    return head + struct.pack("<I", crc ^ (1 if bad_crc else 0))


def settings_file_v2(generation, flags, look, bad_crc=False, trusted=()):
    """A version 2 settings file: version 1 plus the look word (bottom LEDs and backlight)."""
    head = struct.pack("<IHHIII", 0x54455347, 2, len(trusted), generation, flags, look) + struct.pack(f"<{len(trusted)}I", *trusted)
    crc = zlib.crc32(head) & 0xFFFFFFFF
    return head + struct.pack("<I", crc ^ (1 if bad_crc else 0))


def look_word(mode=0, led=(0, 0, 0), backlight=(0, 0, 0), invert=0):
    """The look word of a settings file: mode (0 METER, 1 COLOR, 2 OFF), LED red/green/blue, backlight red/green/blue, 0 to 15 each, bit 28 the display inverted."""
    return mode | led[0] << 4 | led[1] << 8 | led[2] << 12 | backlight[0] << 16 | backlight[1] << 20 | backlight[2] << 24 | invert << 28


def read_settings(image):
    """The settings files on a card image as {name: (generation, flags)} for the valid ones."""
    return {name: (generation, flags) for name, (generation, flags, _) in read_settings_full(image).items()}


def settings_extras(image):
    """Byte 5 of each settings file on a card image (bit 0: METER LOUD RAINBOW, bit 1: METER STILL OFF), valid or not."""
    volume = fat32.Volume(bytes(image))
    out = {}
    for path in SETTINGS_PATHS:
        try:
            raw = volume.read(path)
        except fat32.FatError:
            continue
        if len(raw) >= 20 and raw[:4] == b"GSET":
            out[path.rsplit(".", 2)[1]] = raw[5]
    volume.close()
    return out


def read_settings_full(image):
    """The valid settings files as {name: (generation, flags, trusted checksums)}."""
    return {name: (generation, flags, trusted) for name, (generation, flags, trusted, _) in read_settings_look(image).items()}


def read_settings_look(image):
    """The valid settings files as {name: (generation, flags, trusted checksums, look)}, look None for version 1. Version 3 (BLECH
    1.3.8) is version 2 with up to 64 checksums instead of 16; version 4 is version 3 with byte 7 as the second flag byte; version 5 is
    version 4 with TUBE ASYM in bits 5 to 7 of byte 4 (the version bits 0 to 4); version 6 is version 5 with IDLE SAVE BATTERY ONLY
    in bit 7 of byte 6 (the count is bits 0 to 6); version 7 is version 6 with USB AUDIO on."""
    volume = fat32.Volume(bytes(image))
    out = {}
    for path in SETTINGS_PATHS:
        try:
            raw = volume.read(path)
        except fat32.FatError:
            continue
        if len(raw) < 20 or raw[:4] != b"GSET":
            continue
        version, extras = raw[4] & 0x1F, raw[5]
        count = (raw[6] & 0x7F if version >= 6 else raw[6]) if version >= 4 else struct.unpack_from("<H", raw, 6)[0]
        head = {1: 16, 2: 20, 3: 20, 4: 20, 5: 20, 6: 20, 7: 20}.get(version)
        if head is None or (raw[4] >> 5 and version < 5) or extras & ~0xFF:   # byte 5: bit 0 is METER LOUD RAINBOW, bit 1 METER STILL OFF, bit 2 STEREO 1 PAD OFF, bit 3 LAST PATTERN OFF, bit 4 KEY PADS OFF, bit 5 FILTER TOGGLE OFF, bit 6 KNOB LEDS OFF (once HT OSC OFF), bit 7 AUTO SAVE OFF
            continue
        size = head + 4 * count
        if count > (64 if version >= 3 else 16) or len(raw) != size + 4 or zlib.crc32(raw[:size]) & 0xFFFFFFFF != struct.unpack_from("<I", raw, size)[0]:
            continue
        look = struct.unpack_from("<I", raw, 16)[0] if version >= 2 else None
        out[path.rsplit(".", 2)[1]] = (*struct.unpack_from("<II", raw, 8), list(struct.unpack_from(f"<{count}I", raw, head)), look)
    volume.close()
    return out


def custom_export_cases(payload, flash=None):
    """EXPORT ALL CUSTOMIZATIONS (DATA UTILITY) writes KORG/blechtribe/e2sCustom.all: the settings record without the plugin
    checksums. Nothing reads that file at start; copied over settings.a.bin the settings loader takes it, and the look is back."""
    out = []

    def add(name, ok, detail):
        out.append({"id": f"menu:{name}", "ok": bool(ok), "detail": detail})

    dev = boot(payload, flash, files=CARD_FOLDER, adapter=True)
    set_look(dev, led=(15, 7, 0), backlight=(3, 9, 12))
    look = [state(dev, at) for at in (S_LED_MODE, S_LED_R, S_LED_G, S_LED_B, S_BL_R, S_BL_G, S_BL_B, S_INVERT)]
    dev.m.uc.mem_write(STATE + 44, struct.pack("<I", 1))              # one allowed checksum: the export leaves it out
    dev.m.uc.mem_write(STATE + 0x1C0, struct.pack("<I", 0x12345678))
    goto_du(dev, du_pages().index("EXPORT ALL CUSTOM"))
    page = texts_of(dev)
    before = read_settings(dev.m.mmc.card.medium.data)
    press(dev, "menu", wait=0.8)
    shown = texts_of(dev)[:2]
    volume = fat32.Volume(bytes(dev.m.mmc.card.medium.data))
    try:
        written = volume.read("/KORG/blechtribe/e2sCustom.all")
    except fat32.FatError:
        written = None
    volume.close()
    ok_file = written is not None and written[:4] == b"GSET" and struct.unpack_from("<H", written, 6)[0] == 0 \
        and struct.unpack_from("<I", written, len(written) - 4)[0] == zlib.crc32(written[:-4]) & 0xFFFFFFFF
    add("export_custom_writes_the_file", page == ("EXPORT ALL CUSTOM", "", PRESS) and shown == ("EXPORT ALL CUSTOM", "exported") and ok_file
        and read_settings(dev.m.mmc.card.medium.data) == before and not dev.m.asserts,
        f"{page}, then {shown}, file {len(written or b'')} bytes, settings files untouched {read_settings(dev.m.mmc.card.medium.data) == before}")
    again = boot(payload, flash, files={**CARD_FOLDER, SETTINGS_PATHS[0]: written or b""}, adapter=True)
    back = [state(again, at) for at in (S_LED_MODE, S_LED_R, S_LED_G, S_LED_B, S_BL_R, S_BL_G, S_BL_B, S_INVERT)]
    add("export_custom_reads_back_as_settings", back == look and state(again, 44) == 0 and not again.m.asserts, f"look {back}, wanted {look}, checksums {state(again, 44)}")
    return out


def settings_cases(payload, flash=None):
    out = custom_export_cases(payload, flash)

    def add(name, ok, detail):
        out.append({"id": f"menu:{name}", "ok": bool(ok), "detail": detail})

    # defaults without a settings file, the script loader sees no file
    dev = boot(payload, flash, files=CARD_FOLDER)
    add("settings_defaults", (state(dev, S_SET_RUN), state(dev, S_SET_MFX), state(dev, S_EFF_RUN), state(dev, S_EFF_MFX)) == (1, 1, 1, 1)
        and dev.u32(RUNTIME + CARD_STATUS) == 2,
        f"set {state(dev, S_SET_RUN)}/{state(dev, S_SET_MFX)}, effective {state(dev, S_EFF_RUN)}/{state(dev, S_EFF_MFX)}, card status {dev.u32(RUNTIME + CARD_STATUS)}")

    # edit, show the hint, save: generation 1 goes to settings.b.bin, nothing else on the card changes
    goto_global(dev)
    dev.turn(-1, wait=0.2)
    first = (text(dev, S_TITLE), text(dev, S_VALUE), text(dev, S_LINE3))
    goto_group(dev, GROUP_FEATURES, FEAT_MFX)
    dev.turn(-1, wait=0.2)
    second = (text(dev, S_TITLE), text(dev, S_VALUE), text(dev, S_LINE3))
    before = bytes(dev.m.mmc.card.medium.data)
    press(dev, "write", wait=0.6)
    saved = text(dev, S_VALUE), state(dev, S_STATUS)
    card = bytes(dev.m.mmc.card.medium.data)
    files = read_settings(card)
    add("settings_edit_and_save", first == ("PLUGIN RUNTIME", "OFF, RESTART", "") and second == ("MFX 2", "OFF, RESTART", "")
        and saved == ("saved", 1) and files == {"b": (1, 0)} and state(dev, S_EFF_RUN) == 1 and state(dev, S_GEN) == 1 and card != before,
        f"{first}, {second}, after WRITE {saved}, files {files}")
    press(dev, "write", wait=0.6)
    files = read_settings(dev.m.mmc.card.medium.data)
    add("settings_second_write_alternates", files == {"a": (2, 0), "b": (1, 0)}, f"files {files}")
    page = state(dev, S_PAGE)
    press(dev, "edit_next")
    add("settings_status_clears_with_the_page", state(dev, S_STATUS) == 0 and page == 0, f"status {state(dev, S_STATUS)}, page {page}")

    # the next start reads the file: scripts and MFX 2 are off, the loader reports it
    image = bytes(dev.m.mmc.card.medium.data)
    again = Dev(payload, flash, 0)
    again.m.insert_card(SDCard(MemoryMedium(bytearray(image))))
    again.run(1.2)
    add("settings_read_at_start", (state(again, S_SET_RUN), state(again, S_SET_MFX), state(again, S_EFF_RUN), state(again, S_EFF_MFX), state(again, S_GEN)) == (0, 0, 0, 0, 2)
        and again.u32(RUNTIME + CARD_STATUS) == 9,
        f"effective {state(again, S_EFF_RUN)}/{state(again, S_EFF_MFX)}, generation {state(again, S_GEN)}, card status {again.u32(RUNTIME + CARD_STATUS)}")

    # no card at all: the menu still arms with the defaults, and a save goes to the flash (flash_settings_cases)
    bare = Dev(payload, flash, 0)
    bare.run(1.2)
    goto_group(bare, GROUP_FEATURES, FEAT_MFX)
    press(bare, "write", wait=0.6)
    add("settings_without_card", state(bare, S_ON) == 1 and (state(bare, S_EFF_RUN), state(bare, S_EFF_MFX)) == (1, 1) and text(bare, S_VALUE) == "saved in flash"
        and flash_record(bare.m.flash.mem, FLASH_SET_A) is not None and not bare.m.asserts,
        f"on={state(bare, S_ON)}, value {text(bare, S_VALUE)!r}, status {state(bare, S_STATUS):#x}")

    # a protected card: FatFs refuses the open for writing with 10, as the real one would (the emulator's card has no write protect)
    prot = boot(payload, flash, files=CARD_FOLDER)
    before = bytes(prot.m.mmc.card.medium.data)

    def refuse(uc, address, size, user):
        if uc.reg_read(arm_const.UC_ARM_REG_R2) & 0x1E:
            uc.reg_write(arm_const.UC_ARM_REG_R0, 10)
            uc.reg_write(arm_const.UC_ARM_REG_PC, uc.reg_read(arm_const.UC_ARM_REG_LR))

    prot.m.uc.hook_add(unicorn.UC_HOOK_CODE, refuse, begin=prot.a(FS_OPEN), end=prot.a(FS_OPEN))
    prot.m.uc.ctl_flush_tb()
    # back to the default keep_awake changed: unchanged settings, so the refused card stays the last word (no flash save after it)
    prot.m.uc.mem_write(STATE + M_IDLE, bytes([IDLE_BATT]))
    goto_group(prot, GROUP_FEATURES, FEAT_MFX)
    press(prot, "write", wait=0.6)
    add("settings_protected_card", text(prot, S_VALUE) == "card protected" and bytes(prot.m.mmc.card.medium.data) == before and not prot.m.asserts,
        f"value {text(prot, S_VALUE)!r}, card unchanged {bytes(prot.m.mmc.card.medium.data) == before}")

    # no BLECH folder on the card, as on the blue, which keeps KORG/electribe: the save makes KORG/blechtribe, the next start reads it
    nofolder = boot(payload, flash, files={"/KORG/electribe/Sample/placeholder": b"1"})
    if nofolder.u32(0xC0190100) == 1:          # the blue asks to copy KORG/electribe first (migrate_cases.py); EXIT starts without
        press(nofolder, "exit", wait=0.6)
    goto_group(nofolder, GROUP_FEATURES, FEAT_MFX)
    nofolder.turn(-1, wait=0.2)
    press(nofolder, "write", wait=0.6)
    made = read_settings(nofolder.m.mmc.card.medium.data)
    later = Dev(payload, flash, 0)
    later.m.insert_card(SDCard(MemoryMedium(bytearray(nofolder.m.mmc.card.medium.data))))
    later.run(1.2)
    add("settings_without_folder", text(nofolder, S_VALUE) == "saved" and made == {"b": (1, 1)} and state(later, S_SET_MFX) == 0 and not nofolder.m.asserts and not later.m.asserts,
        f"value {text(nofolder, S_VALUE)!r}, files {made}, MFX 2 after the restart {state(later, S_SET_MFX)}")

    # MFX 2 off in the file: the touch pad starts as in the stock firmware and TOUCH SCALE stays the stock key
    medium = MemoryMedium(card_image({**CARD_FOLDER, SETTINGS_PATHS[0]: settings_file(1, 1)}))
    off = Box(payload, flash, card=SDCard(medium))
    on = Box(payload, flash, card=SDCard(MemoryMedium(card_image({**CARD_FOLDER, SETTINGS_PATHS[0]: settings_file(1, 3)}))))
    off.key("touch_scale", 1.0)
    on.key("touch_scale", 1.2)
    add("settings_mfx_off_is_stock", off.mode() == 1 and off.state(S_BOOT) != 1 and off.state(S_MODE) != 1 and on.state(S_MODE) == 1 and not off.m.asserts,
        f"off: mode {off.mode()}, MFX 2 mode {off.state(S_MODE):#x}; on: MFX 2 mode {on.state(S_MODE)}")

    # export with nothing loaded says so and writes nothing
    empty = boot(payload, flash, files=CARD_FOLDER)
    before = bytes(empty.m.mmc.card.medium.data)
    goto_du(empty, du_pages().index("EXPORT ALL PLUGINS"))
    page = text(empty, S_TITLE), text(empty, S_VALUE)
    press(empty, "write", wait=0.6)
    add("export_without_scripts", page == ("EXPORT ALL PLUGINS", "") and text(empty, S_VALUE) == "no plugins" and bytes(empty.m.mmc.card.medium.data) == before,
        f"{page}, then {text(empty, S_VALUE)!r}")
    goto_top(empty, LIST_PLUGINS)
    edit = texts_of(empty)
    press(empty, "menu", wait=0.4)
    add("manage_plugins_without_plugins", edit == ("PLUGINS", "", PRESS) and texts_of(empty) == ("MANAGE PLUGINS", "No Plugin", "")
        and (state(empty, S_LEVEL), state(empty, S_PAGE)) == (2, PLUGIN_MANAGE) and not empty.m.asserts,
        f"{edit}, ENTER says {texts_of(empty)} and stays: level {state(empty, S_LEVEL)}, page {state(empty, S_PAGE)}")

    # one valid and one corrupt file: the valid one is used, a newer corrupt one is ignored
    for name, files, want in [
        ("older_valid_newer_corrupt", {SETTINGS_PATHS[0]: settings_file(5, 2), SETTINGS_PATHS[1]: settings_file(6, 0, bad_crc=True)}, (0, 1, 5)),
        ("newer_valid_wins", {SETTINGS_PATHS[0]: settings_file(5, 2), SETTINGS_PATHS[1]: settings_file(4, 1)}, (0, 1, 5)),
        ("truncated_is_ignored", {SETTINGS_PATHS[0]: settings_file(5, 3)[:19]}, (1, 1, 0)),
        ("trusted_list_is_read", {SETTINGS_PATHS[0]: settings_file(2, 3, trusted=[11, 22])}, (1, 1, 2)),
        ("count_larger_than_the_file_is_ignored", {SETTINGS_PATHS[0]: settings_file(2, 0, trusted=[11], count=3)}, (1, 1, 0)),
        ("seventeen_checksums_are_ignored", {SETTINGS_PATHS[0]: settings_file(2, 0, trusted=list(range(17)))}, (1, 1, 0)),
        ("garbage_is_ignored", {SETTINGS_PATHS[0]: b"\xff" * 20, SETTINGS_PATHS[1]: bytes(range(20))}, (1, 1, 0)),
    ]:
        probe = boot(payload, flash, files={**CARD_FOLDER, **files})
        got = (state(probe, S_EFF_RUN), state(probe, S_EFF_MFX), state(probe, S_GEN) if "trusted" not in name else state(probe, 44))
        add(f"settings_{name}", got == want, f"effective scripts/MFX/{'generation' if 'trusted' not in name else 'trusted'} {got}, wanted {want}")
    return out


# the pages of the group CUSTOMIZATION
PAGE_LED_MODE, PAGE_LED_R, PAGE_LED_G, PAGE_LED_B, PAGE_BL_R, PAGE_BL_G, PAGE_BL_B, PAGE_INVERT = range(0, 8)
S_PC = 0x158                          # the page PATTERN CONFIRM: 1 on (the default), 0 off
S_TM = 0x15C                          # the page TAP MOTION: 1 on (the default), 0 off
TM_SETTING = 0xC0188F00               # the word of the patch tap-motion: FFFFFFFF never written, 1 on, 0 off
TM_ONCE_BIT = 32                      # bit 5 of the flags of the settings file: TAP MOTION is ONCE (bit 3, off, wins)
TM_OFF_BIT = 8                        # bit 3 of the flags of the settings file: TAP MOTION is off
S_NA = 0xFC                           # the page NOTE ASSIST: 1 on (the default), 0 off
S_KP = 0x104                          # the page KEY PADS: 1 on (the default), 0 off
S_FT = 0x1C0                          # the page FILTER TOGGLE: 1 on (the default), 0 off
S_AS = 0x1FC                          # the page AUTO SAVE: 1 on (the default), 0 off
NA_SETTING = 0xC0189F00               # the word of the patch note-assistant: FFFFFFFF never written, 1 on, 0 off
NA_OFF_BIT = 16                       # bit 4 of the flags of the settings file: NOTE ASSIST is off
PS_SETTING = 0xC0180F10               # the word of the patch pattern-switch: FFFFFFFF never written, 1 on, 0 off
PC_OFF_BIT = 4                        # bit 2 of the flags of the settings file: the confirmation is off
S_INVERT, S_INVERT_SENT = 0x1B8, 0x1BC
S_CARD = 0x1B0                        # M_CARD of tools/patch/script_menu.s
SD_INIT_LOCK = 0xC031BEEC             # Korg's SD init lock, the same address in the synth
MENU_TICKS = 0xC06A292C               # the OS tick count, one per millisecond (tools/patch/script_menu.s)
INVERT_BIT = 1 << 28
S_LED_MODE, S_LED_R, S_LED_G, S_LED_B, S_BL_R, S_BL_G, S_BL_B, S_LED_EFF, S_LED_V, S_BL_ON, S_BL_PWM = 0xA0, 0xA4, 0xA8, 0xAC, 0xB0, 0xB4, 0xB8, 0xBC, 0xC0, 0xC4, 0xC8
LED_FIRST, LED_COUNT = 0x4C, 12
GPIO_PINS = 0x38                      # GP6P3, P4 and P5: backlight red, green, blue
DIM_FLAG = 0xC00F9310
POWER_CONNECT = 0xC0028AB4             # the firmware sets the dimming for power save (1) or the normal light (0)
SMOOTH = 0xC0088220                   # the level smoothing the meter calls; its arguments are the two levels
LED_LOCK = 0xB98                      # LED manager + 0xB98: the lock a plugin holds
LED_MANAGER = 0xC0345A1C
POWER_SAVE_OBJECT = 0xC0691324        # Global power save (0 off, 1 auto, 2 always) is the byte at +0x29 of the object this points to


def leds(dev):
    return [dev.m.leds.get(i) for i in range(LED_FIRST, LED_FIRST + LED_COUNT)]


def steady_leds(dev, tries=20):
    """The lower LEDs once the firmware has written all four: it sets them one after another, and a colour that moves every
    frame (RAINBOW at LOUD) can be read between two of them."""
    for _ in range(tries):
        now = leds(dev)
        if now[:3] * (LED_COUNT // 3) == now:
            return now
        dev.run(0.005)
    return now


def pins(dev):
    return dev.m.gpio.get(3, 0) & GPIO_PINS


def custom_extra(dev):
    """The rows of CUSTOMIZATION behind DISPLAY and LED: PAD COLOR and POWER SAVE where the set has the pad colours, SPLASH where it
    also has the splash editor."""
    import pad_colors
    if dev.u32(pad_colors.CODE_AT) == 0xFFFFFFFF:
        return 0
    return 2 if dev.u32(splash_editor.IMPORT_ENTRY) == 0xFFFFFFFF else 3


def goto_page(dev, number):
    """Open a look page: the bottom LEDs and their levels in LED, the backlight levels and DISPLAY INVERT in DISPLAY."""
    if number <= PAGE_LED_B:
        goto_group(dev, GROUP_LED, number - PAGE_LED_MODE)
    elif number <= PAGE_BL_B:
        goto_group(dev, GROUP_DISPLAY, number - PAGE_BL_R)
    else:
        goto_group(dev, GROUP_DISPLAY, 4)


def set_look(dev, mode=None, led=None, backlight=None):
    """Set the look: the mode through the main dial, the colours as red, green, blue (0 to 15, 0 0 0 the stock state) in the menu's state,
    which the pages show as hue, saturation and brightness; a step of the mode page and back makes the menu apply them."""
    if mode is not None:
        goto_page(dev, PAGE_LED_MODE)
        dev.turn(mode - state(dev, S_LED_MODE), wait=0.25)
    for values, at in ((led, S_LED_R), (backlight, S_BL_R)):
        if values is not None:
            dev.m.uc.mem_write(STATE + at, struct.pack("<III", *values))
    if led is not None or backlight is not None:
        goto_page(dev, PAGE_LED_MODE)
        here = state(dev, S_LED_MODE)
        step = -1 if here else 1
        dev.turn(step, wait=0.25)
        dev.turn(-step, wait=0.25)


def meter_level(dev, level):
    """Feed the meter a level: the level smoothing the meter calls is handed the same number for both sides."""
    dev._level = level
    if getattr(dev, "_level_hook", None) is None:
        def poke(uc, address, size, user):
            for reg in (arm_const.UC_ARM_REG_R0, arm_const.UC_ARM_REG_R1):
                uc.mem_write(uc.reg_read(reg), struct.pack("<i", dev._level))
        dev._level_hook = dev.m.uc.hook_add(unicorn.UC_HOOK_CODE, poke, begin=dev.a(SMOOTH), end=dev.a(SMOOTH))
        dev.m.uc.ctl_flush_tb()


def watch_pins(dev):
    """Record every change of the backlight pins as (device time ns, pins) in dev.pin_log."""
    dev.pin_log = []
    write = dev.m.gpio_write

    def traced(off, value):
        before = dev.m.gpio.get(3, 0)
        write(off, value)
        after = dev.m.gpio.get(3, 0)
        if (before ^ after) & GPIO_PINS:
            dev.pin_log.append((dev.m.time_ns, after & GPIO_PINS))

    dev.m.gpio_write = traced


def duty(dev, seconds):
    """Fraction of the next `seconds` of device time each backlight pin was on, as {'R': .., 'G': .., 'B': ..}, and the number of pin changes."""
    dev.pin_log.clear()
    first, at = dev.m.gpio.get(3, 0) & GPIO_PINS, dev.m.time_ns
    dev.run(seconds)
    end = dev.m.time_ns
    on = {8: 0, 16: 0, 32: 0}
    now, since = first, at
    for when, value in dev.pin_log:
        for bit in on:
            if now & bit:
                on[bit] += when - since
        now, since = value, when
    for bit in on:
        if now & bit:
            on[bit] += end - since
    return {name: round(on[bit] / (end - at), 3) for name, bit in zip("RGB", on)}, len(dev.pin_log)


def look_cases(payload, flash=None, rest=True):
    """The options of the group CUSTOMIZATION: bottom LEDs (METER, COLOR, OFF, a colour), backlight colour mixed from three levels,
    the file, a missing card, EXIT at power-on, the firmware's own switches (the lock a plugin holds, power save)."""
    out = []

    def add(name, ok, detail):
        out.append({"id": f"menu:look_{name}", "ok": bool(ok), "detail": detail})

    # defaults: nothing changes, with a card and without one
    dev = boot(payload, flash, files=CARD_FOLDER, adapter=True)
    add("defaults_are_stock", state(dev, S_LED_EFF) == 0 and state(dev, S_BL_ON) == 0x38 and state(dev, S_BL_PWM) == 0 and leds(dev) == [120] * 12 and pins(dev) == GPIO_PINS and not dev.m.asserts,
        f"effective LED kind {state(dev, S_LED_EFF)}, pins {pins(dev):#x}, LEDs {leds(dev)}")
    bare = boot(payload, flash, adapter=True, card=False)
    add("without_card_is_stock", state(bare, S_ON) == 1 and leds(bare) == [120] * 12 and pins(bare) == GPIO_PINS and state(bare, S_LED_EFF) == 0, f"LEDs {leds(bare)}, pins {pins(bare):#x}")

    # the pages
    texts = []
    for page in range(PAGE_LED_MODE, PAGE_BL_B + 1):
        goto_page(dev, page)
        texts.append((text(dev, S_TITLE), text(dev, S_VALUE), text(dev, S_LINE3)))
    add("pages", texts == [("BOTTOM LEDS", "METER", ""),
                           ("LED HUE", "STOCK", ""), ("LED SAT", "STOCK", ""), ("LED BRIGHT", "STOCK", ""),
                           ("BACKLIGHT HUE", "STOCK", ""), ("BACKLIGHT SAT", "STOCK", ""), ("BACKLIGHT BRIGHT", "STOCK", "")], str(texts))

    # the colour pages are hue (0 to 95, 16 to a sector of the wheel), saturation and brightness (0 to 15) of the stored red, green, blue
    rgb = lambda at: [state(dev, at + 4 * k) for k in range(3)]
    def shown(first):
        out = []
        for k in range(3):
            goto_page(dev, first + k)
            out.append(text(dev, S_VALUE))
        return out
    def dial(page, steps, at):
        goto_page(dev, page)
        dev.turn(steps, wait=0.25)
        return rgb(at)
    set_look(dev, backlight=(0, 0, 0))
    from_stock_up = [dial(PAGE_BL_G, 3, S_BL_R), dial(PAGE_BL_B, 3, S_BL_R)]
    from_stock_down = dial(PAGE_BL_B, -1, S_BL_R)
    set_look(dev, backlight=(0, 0, 0))
    first_hue = dial(PAGE_BL_R, 1, S_BL_R)
    set_look(dev, backlight=(15, 7, 0))
    orange = shown(PAGE_BL_R)
    next_sector = dial(PAGE_BL_R, 16, S_BL_R)
    set_look(dev, backlight=(15, 14, 14))
    white = dial(PAGE_BL_G, -1, S_BL_R)
    set_look(dev, backlight=(8, 8, 8))
    grey = dial(PAGE_BL_R, 1, S_BL_R)
    set_look(dev, backlight=(0, 0, 1))
    floor = dial(PAGE_BL_B, -8, S_BL_R)
    set_look(dev, backlight=(1, 0, 0))
    skipped = dial(PAGE_BL_R, 1, S_BL_R)
    set_look(dev, backlight=(0, 0, 0))
    add("hue_pages", from_stock_up == [[0, 0, 0]] * 2 and from_stock_down == [14, 0, 0] and first_hue == [15, 1, 0] and orange == ["7", "15", "15"]
        and next_sector == [8, 15, 0] and white == [0, 0, 0] and grey == [8, 8, 8] and floor == [0, 0, 1] and skipped == [1, 1, 0],
        f"up on SAT and BRIGHT {from_stock_up}, down on BRIGHT {from_stock_down}, HUE up {first_hue}, 15 7 0 shows {orange}, a sector on {next_sector}, "
        f"15 14 14 less saturated {white}, grey {grey}, brightness floor {floor}, small colour {skipped}")

    # DISPLAY, LED and PAD COLOR are rows of CUSTOMIZATION: ENTER opens their pages, EXIT goes back to the row (device 18.10.)
    rows, ins, backs = [], [], []
    for row, group, title, tag in ((CUSTOM_DISPLAY, GROUP_DISPLAY, "BACKLIGHT HUE", "Display"), (CUSTOM_LED, GROUP_LED, "BOTTOM LEDS", "LED")):
        goto_group(dev, GROUP_CUSTOM, row)
        rows.append(texts_of(dev))
        press(dev, "menu", 0.4)
        ins.append((state(dev, S_LEVEL), state(dev, S_GROUP), state(dev, S_PAGE), tab(dev), text(dev, S_TITLE), counter(dev)[1]))
        press(dev, "exit", 0.4)
        backs.append((state(dev, S_LEVEL), state(dev, S_GROUP), state(dev, S_PAGE), tab(dev)))
    press(dev, "exit", 0.4)
    top = (state(dev, S_LEVEL), state(dev, S_PAGE))
    add("customization_groups", rows == [("DISPLAY", "", PRESS), ("LED", "", PRESS)]
        and ins == [(2, GROUP_DISPLAY, 0, "Display", "BACKLIGHT HUE", 7), (2, GROUP_LED, 0, "LED", "BOTTOM LEDS", 9)]
        and backs == [(2, GROUP_CUSTOM, CUSTOM_DISPLAY, "Custom"), (2, GROUP_CUSTOM, CUSTOM_LED, "Custom")] and top[0] == 1 and not dev.m.asserts,
        f"rows {rows}, ENTER {ins}, EXIT {backs}, EXIT {top}")

    # bottom LEDs: a fixed colour, the colour as meter, off, and back to the stock meter
    set_look(dev, mode=1, led=(15, 7, 0))
    dev.run(0.4)
    color = leds(dev)
    set_look(dev, mode=0)
    meter_level(dev, 0)
    dev.run(1.0)
    quiet = leds(dev)
    meter_level(dev, 254)
    dev.run(1.0)
    loud = leds(dev)
    set_look(dev, mode=2)
    dev.run(0.5)
    off = leds(dev)
    set_look(dev, mode=0, led=(0, 0, 0))
    meter_level(dev, 254)
    dev.run(1.0)
    stock_loud = leds(dev)
    set_look(dev, mode=1)
    dev.run(0.5)
    stock_color = leds(dev)
    add("led_color", color == [255, 119, 0] * 4, f"{color}")
    add("led_meter_in_a_colour", quiet == [63, 29, 0] * 4 and loud[:3] == loud[3:6] == loud[6:9] == loud[9:] and loud[0] > 200 and loud[1] > quiet[1] and loud[2] == 0, f"quiet {quiet}, loud {loud}")
    add("led_off", off == [0] * 12, f"{off}")
    add("led_stock_meter_keeps_its_colours", stock_loud[:3] == stock_loud[3:6] and stock_loud[0] > 200 and stock_loud[1] == 0, f"{stock_loud}")
    add("led_color_without_a_colour_is_the_stock_white", stock_color == [120] * 12, f"{stock_color}")
    set_look(dev, mode=0)

    # the meter in four colours (device 18.10.): STILL red, LOUD pink from the palette, the zones left at STOCK keep the firmware's
    goto_group(dev, GROUP_LED, 4)
    still_page = texts_of(dev)
    dev.turn(2, wait=0.3)
    goto_group(dev, GROUP_LED, 7)
    dev.turn(7, wait=0.3)
    loud_page = texts_of(dev)
    meter_level(dev, 0)
    dev.run(1.0)
    m_still = leds(dev)
    meter_level(dev, 254)
    dev.run(1.0)
    m_loud = leds(dev)
    goto_group(dev, GROUP_LED, 4)
    dev.turn(-2, wait=0.3)
    goto_group(dev, GROUP_LED, 7)
    dev.turn(-7, wait=0.3)
    meter_level(dev, 254)
    dev.run(1.0)
    m_stock = leds(dev)
    add("led_meter_four_colours", still_page == ("METER STILL", "STOCK", "") and loud_page == ("METER LOUD", "PINK", "")
        and m_still == [255, 0, 0] * 4 and m_loud == [255, 0, 160] * 4 and m_stock[:3] == m_stock[3:6] and m_stock[0] > 200 and m_stock[1] == 0
        and state(dev, S_LED_EFF) == 0 and not dev.m.asserts, f"pages {still_page} {loud_page}, still {m_still}, loud {m_loud}, back to STOCK {m_stock}")

    # METER STILL RAINBOW (device wish 19.10.): the still meter turns round the colour wheel; WRITE keeps it as bit 30 of the flags
    goto_group(dev, GROUP_LED, 4)
    dev.turn(8, wait=0.3)
    rainbow_page = texts_of(dev)
    meter_level(dev, 0)
    dev.run(0.5)
    first = steady_leds(dev)     # the hue moves every tick: a read between two of the twelve channels mixes two hues
    dev.run(1.0)
    second = steady_leds(dev)
    wheel = lambda l: l[:3] * 4 == l and sorted(l[:3])[0] == 0 and sum(l[:3]) in (255, 256)      # 256: a 1 goes out as 2
    # RAINBOW with a colour on the LED pages (device 22.10.: the LED colour had no effect any more): the zones left at STOCK
    # take that colour, as bright as the level, the still meter stays on the wheel
    set_look(dev, mode=0, led=(15, 7, 0))
    meter_level(dev, 254)
    dev.run(1.0)
    r_loud = leds(dev)
    meter_level(dev, 0)
    dev.run(0.5)
    r_still = steady_leds(dev)  # as `first` above: a plain read can fall between two of the twelve channels
    set_look(dev, mode=0, led=(0, 0, 0))
    add("led_meter_rainbow_keeps_the_led_colour", r_loud == loud and sorted(r_still[:3])[0] == 0 and sum(r_still[:3]) in (255, 256) and not dev.m.asserts,
        f"loud {r_loud} (the meter in that colour {loud}), still {r_still[:3]}")
    press(dev, "write", wait=0.6)
    files = read_settings(dev.m.mmc.card.medium.data)
    flags = max(files.values())[1] if files else 0
    again = Dev(payload, flash, 0)
    again.m.adapter = True
    again.m.insert_card(SDCard(MemoryMedium(bytearray(dev.m.mmc.card.medium.data))))
    again.run(1.5)
    kept = again.read(STATE - 0x1C, 1)[0]
    add("led_meter_still_rainbow", rainbow_page == ("METER STILL", "RAINBOW", "") and wheel(first) and wheel(second) and first != second
        and flags >> 30 & 1 == 1 and flags >> 16 & 7 == 0 and kept == 8 and not dev.m.asserts and not again.m.asserts,
        f"page {rainbow_page}, still {first[:3]} then {second[:3]} 1 s later, flags {flags:#x}, after a restart STILL {kept}")
    goto_group(dev, GROUP_LED, 4)
    dev.turn(-8, wait=0.3)

    # METER LOUD RAINBOW (device wish 24.10.): the full meter turns round the wheel too, a round a bar at the tempo;
    # WRITE keeps it as bit 0 of byte 5 of the file, the three bits of LOUD stay 0
    goto_group(dev, GROUP_LED, 7)
    dev.turn(8, wait=0.3)
    loud_rainbow_page = texts_of(dev)
    meter_level(dev, 254)
    dev.run(0.5)
    l_first = steady_leds(dev)
    dev.run(0.5)
    l_second = steady_leds(dev)
    tempo_at = synthaddr.tr(HW_TEMPO) if synthaddr.is_synth(payload) else HW_TEMPO
    tempo = dev.u32(tempo_at)
    phase = lambda d: int.from_bytes(d.read(STATE - 0x17, 2), "little")
    def turn(at, seconds=1.0):
        dev.m.uc.mem_write(tempo_at, struct.pack("<I", at))
        before = phase(dev)
        dev.run(seconds)
        dev.m.uc.mem_write(tempo_at, struct.pack("<I", tempo))
        return (phase(dev) - before) & 0xFFFF
    slow, fast = turn(600), turn(1200)
    press(dev, "write", wait=0.6)
    image = dev.m.mmc.card.medium.data
    files = read_settings(image)
    newest = max(files, key=lambda n: files[n][0]) if files else None
    l_flags = files[newest][1] if newest else 0
    extras = settings_extras(image).get(newest, 0)
    again = Dev(payload, flash, 0)
    again.m.adapter = True
    again.m.insert_card(SDCard(MemoryMedium(bytearray(image))))
    again.run(1.5)
    l_kept = again.read(STATE - 0x1C, 4)
    add("led_meter_loud_rainbow", loud_rainbow_page == ("METER LOUD", "RAINBOW", "") and wheel(l_first) and wheel(l_second) and l_first != l_second
        and 1.6 < fast / max(slow, 1) < 2.4 and extras == 1 and l_flags >> 25 & 7 == 0 and l_kept[3] == 8 and l_kept[0] == 0
        and not dev.m.asserts and not again.m.asserts,
        f"page {loud_rainbow_page}, loud {l_first[:3]} then {l_second[:3]}, hue steps in 1 s at 60 BPM {slow}, at 120 BPM {fast}, "
        f"byte 5 {extras}, flags {l_flags:#x}, after a restart the meter bytes {list(l_kept)}")
    goto_group(dev, GROUP_LED, 7)
    dev.turn(-8, wait=0.3)

    # METER STILL OFF: the still meter stays dark, the louder zones keep their colours; WRITE keeps it as bit 1 of byte 5 of the
    # file, the three bits of STILL stay 0 (and STOCK, the page's first value, lights the still meter)
    goto_group(dev, GROUP_LED, 4)
    meter_level(dev, 0)
    dev.run(0.5)
    still_stock = leds(dev)
    dev.turn(9, wait=0.3)
    off_page = texts_of(dev)
    dev.run(0.5)
    off_still = leds(dev)
    dev.turn(1, wait=0.3)
    clamp_page = texts_of(dev)
    meter_level(dev, 254)
    dev.run(1.0)
    off_loud = leds(dev)
    meter_level(dev, 0)
    press(dev, "write", wait=0.6)
    image = dev.m.mmc.card.medium.data
    files = read_settings(image)
    newest = max(files, key=lambda n: files[n][0]) if files else None
    off_flags = files[newest][1] if newest else 0
    off_extras = settings_extras(image).get(newest, 0)
    again = Dev(payload, flash, 0)
    again.m.adapter = True
    again.m.insert_card(SDCard(MemoryMedium(bytearray(image))))
    again.run(1.5)
    off_kept = again.read(STATE - 0x1C, 4)
    add("led_meter_still_off", off_page == ("METER STILL", "OFF", "") and clamp_page == off_page and any(still_stock)
        and off_still == [0] * 12 and off_loud[0] > 200 and off_extras & 2 == 2 and off_flags >> 16 & 7 == 0 and off_flags >> 30 & 1 == 0
        and off_kept[0] == 9 and not dev.m.asserts and not again.m.asserts,
        f"page {off_page}, one more turn {clamp_page}, STOCK still {still_stock[:3]}, OFF still {off_still}, loud {off_loud[:3]}, "
        f"byte 5 {off_extras}, flags {off_flags:#x}, after a restart the meter bytes {list(off_kept)}")
    goto_group(dev, GROUP_LED, 4)
    dev.turn(-9, wait=0.3)

    # the firmware's own switches stay: nothing changes while a plugin holds the lock, nothing lights with Global power save
    lock = boot(payload, flash, adapter=True)
    set_look(lock, mode=1, led=(15, 7, 0))
    lock.run(0.4)
    lock.m.uc.mem_write(lock.u32(LED_MANAGER) + LED_LOCK, b"\x01")
    set_look(lock, mode=2)
    lock.run(0.5)
    add("led_lock_of_a_plugin_wins", leds(lock) == [255, 119, 0] * 4, f"{leds(lock)}")
    save = boot(payload, flash, adapter=True)
    set_look(save, mode=1, led=(15, 7, 0))
    save.run(0.4)
    save.m.uc.mem_write(save.u32(POWER_SAVE_OBJECT) + 0x29, b"\x02")
    save.run(0.6)
    add("led_power_save_stays", leds(save) == [0] * 12 and not save.m.asserts, f"{leds(save)}")

    # backlight: a level of 0 or 15 is a plain pin, a level between is a software PWM of 16 ticks
    mix = boot(payload, flash, files=CARD_FOLDER, adapter=True)
    watch_pins(mix)
    results, flags, lights = {}, {}, {}
    for name, levels in (("green", (0, 15, 0)), ("red5", (5, 0, 0)), ("mix", (3, 8, 12)), ("one_of_16", (1, 14, 0))):
        set_look(mix, backlight=levels)
        mix.run(0.3)
        results[name] = duty(mix, 1.0)
        flags[name] = state(mix, S_BL_PWM)
        lights[name] = mix.m.backlight.levels(mix.m.time_ns)   # what the emulator page draws the display in (backlight.py)
    near = lambda got, want: all(abs(got[k] - want[k]) <= 0.02 for k in "RGB")
    add("backlight_plain_pin", results["green"][0] == {"R": 0.0, "G": 1.0, "B": 0.0} and results["green"][1] == 0 and flags["green"] == 0 and flags["mix"] == 1, f"{results['green']}")
    add("backlight_pwm_duty", near(results["red5"][0], {"R": 5 / 16, "G": 0, "B": 0}) and near(results["mix"][0], {"R": 3 / 16, "G": 8 / 16, "B": 12 / 16})
        and near(results["one_of_16"][0], {"R": 1 / 16, "G": 14 / 16, "B": 0}), f"{results}")
    drawn = lambda got, want: got is not None and all(abs(g - w * 255) <= 3 for g, w in zip(got, want))
    add("backlight_colour_reaches_the_page", drawn(lights["green"], (0, 1, 0)) and drawn(lights["red5"], (5 / 16, 0, 0))
        and drawn(lights["mix"], (3 / 16, 8 / 16, 12 / 16)) and drawn(lights["one_of_16"], (1 / 16, 14 / 16, 0)), f"{lights}")
    # the PWM table sits in front of the card init's tick (M_SD_T0, 0xD4), the flash save's next try (M_FL_RETRY, 0xD8) and the
    # bytes of IMPORT SAMPLE and SAMPLE EDIT (0xDC to 0xDF): those may hold anything, the light stays as set, and setting the look keeps them
    # (M_IS_STEP at 0xDC stays 0: menu_enter_page clears it on every page the look walks through)
    kept = mix.read(STATE + 0xD4, 12)
    noise = bytes([0xFF, 0x7F, 0x3F, 0x38, 0x12, 0x34, 0x56, 0x78, 0x00, 0x38, 0x18, 0x28])
    set_look(mix, backlight=(3, 8, 12))
    mix.m.uc.mem_write(STATE + 0xD4, noise)
    mix.run(0.3)
    beside = duty(mix, 1.0)
    set_look(mix, backlight=(5, 0, 0))
    after = mix.read(STATE + 0xD4, 12)
    mix.m.uc.mem_write(STATE + 0xD4, kept)
    add("backlight_pwm_leaves_its_neighbours", near(beside[0], {"R": 3 / 16, "G": 8 / 16, "B": 12 / 16}) and after == noise and not mix.m.asserts,
        f"duty with the neighbours set {beside[0]}, the neighbours after a new look {after.hex()} (want {noise.hex()})")
    # power save: the firmware's own dimming, as without our patch (red and green for 2 of 18 ticks in turn, never blue)
    set_look(mix, backlight=(0, 0, 12))
    mix.call(POWER_CONNECT, 1)
    mix.run(0.3)
    dimmed = duty(mix, 1.0)
    mix.call(POWER_CONNECT, 0)
    mix.run(0.3)
    resumed = duty(mix, 1.0)
    set_look(mix, backlight=(0, 0, 0))
    mix.run(0.3)
    stock = duty(mix, 1.0)
    lights["stock"] = mix.m.backlight.levels(mix.m.time_ns)
    add("backlight_power_save_stays", abs(dimmed[0]["R"] - 0.037) < 0.02 and abs(dimmed[0]["G"] - 0.037) < 0.02 and dimmed[0]["B"] == 0 and not mix.m.asserts, f"{dimmed}")
    add("backlight_back_from_power_save", near(resumed[0], {"R": 0, "G": 0, "B": 12 / 16}), f"{resumed}")
    add("backlight_zero_is_stock_white", stock[0] == {"R": 1.0, "G": 1.0, "B": 1.0} and stock[1] == 0 and state(mix, S_BL_PWM) == 0
        and lights["stock"] == [255, 255, 255], f"{stock} {lights['stock']}")
    # INTENSITY scales every level and keeps the mix; POWER SAVE, DISPLAY LIGHT gives power save the colour at its own intensity
    # (device 18.10.), 1 to 15 lighting at 3 to 15 (device 19.10.: 1 was dark on battery)
    set_look(mix, backlight=(0, 0, 12))
    goto_group(mix, GROUP_DISPLAY, 3)
    page = texts_of(mix)
    mix.turn(-7, wait=0.3)
    mix.run(0.3)
    scaled = duty(mix, 1.0)[0], texts_of(mix)[1]
    goto_group(mix, GROUP_PSAVE, 0)
    save_page = texts_of(mix)
    mix.turn(4, wait=0.3)
    mix.call(POWER_CONNECT, 1)
    mix.run(0.3)
    saved = duty(mix, 1.0)[0]
    mix.call(POWER_CONNECT, 0)
    mix.run(0.3)
    after = duty(mix, 1.0)[0]
    add("backlight_intensity", page == ("INTENSITY", "15", "") and scaled[1] == "8" and near(scaled[0], {"R": 0, "G": 0, "B": 6 / 16}), f"page {page}, at 8 {scaled}")
    add("backlight_save_light", save_page == ("DISPLAY LIGHT", "STOCK", "") and near(saved, {"R": 0, "G": 0, "B": 4 / 16}) and near(after, {"R": 0, "G": 0, "B": 6 / 16})
        and not mix.m.asserts, f"page {save_page}, power save at 4 {saved}, back {after}")
    mix.turn(-4, wait=0.3)
    goto_group(mix, GROUP_DISPLAY, 3)
    mix.turn(7, wait=0.3)
    set_look(mix, backlight=(0, 0, 0))

    # WRITE keeps everything in the file, the next start reads it
    keep = boot(payload, flash, files=CARD_FOLDER, adapter=True)
    set_look(keep, mode=0, led=(15, 7, 0), backlight=(0, 15, 6))
    press(keep, "write", wait=0.6)
    files = read_settings_look(keep.m.mmc.card.medium.data)
    size = len(fat32.Volume(bytes(keep.m.mmc.card.medium.data)).read(SETTINGS_PATHS[1]))
    add("file_holds_the_look", files.get("b", (0, 0, 0, None))[3] == look_word(0, (15, 7, 0), (0, 15, 6), 1) and files["b"][:2] == (1, 3) and size == 24, f"{files}, {size} bytes")
    again = Dev(payload, flash, 0)
    again.m.adapter = True
    again.m.insert_card(SDCard(MemoryMedium(bytearray(keep.m.mmc.card.medium.data))))
    watch_pins(again)
    again.run(1.5)
    meter_level(again, 0)
    again.run(1.0)
    got = [state(again, o) for o in (S_LED_MODE, S_LED_R, S_LED_G, S_LED_B, S_BL_R, S_BL_G, S_BL_B)]
    shown = duty(again, 1.0)[0]
    add("start_reads_and_applies_the_look", got == [0, 15, 7, 0, 0, 15, 6] and state(again, S_LED_EFF) == 1 and leds(again) == [63, 29, 0] * 4
        and shown["R"] == 0 and abs(shown["G"] - 1.0) < 0.02 and abs(shown["B"] - 6 / 16) < 0.02 and not again.m.asserts, f"{got}, LEDs {leds(again)}, light {shown}")

    # an old file (version 1) leaves the look at the stock settings, a damaged one is ignored, a look word out of range falls back
    old = boot(payload, flash, files={**CARD_FOLDER, SETTINGS_PATHS[0]: settings_file(3, 3)}, adapter=True)
    add("version1_file_is_stock", (state(old, S_LED_MODE), state(old, S_LED_EFF), state(old, S_BL_ON), state(old, S_GEN)) == (0, 0, 0x38, 3) and leds(old) == [120] * 12,
        f"mode {state(old, S_LED_MODE)}, generation {state(old, S_GEN)}")
    bad = boot(payload, flash, files={**CARD_FOLDER, SETTINGS_PATHS[0]: settings_file_v2(2, 3, 3)}, adapter=True)
    add("mode_out_of_range_is_meter", state(bad, S_LED_MODE) == 0 and state(bad, S_LED_EFF) == 0, f"mode {state(bad, S_LED_MODE)}")
    flawed = boot(payload, flash, files={**CARD_FOLDER, SETTINGS_PATHS[0]: settings_file_v2(2, 3, look_word(1, (15, 0, 0)), bad_crc=True)}, adapter=True)
    add("bad_checksum_is_ignored", state(flawed, S_LED_MODE) == 0 and state(flawed, S_GEN) == 0 and leds(flawed) == [120] * 12, f"mode {state(flawed, S_LED_MODE)}")

    # EXIT at power-on: all of it stays stock, whatever the file says
    held = boot(payload, flash, held=KILL, files={**CARD_FOLDER, SETTINGS_PATHS[0]: settings_file_v2(4, 3, look_word(1, (15, 7, 0), (3, 8, 12)))}, adapter=True)
    watch_pins(held)
    held.run(0.5)
    kept = duty(held, 1.0)
    add("exit_held_is_stock", state(held, S_ON) != 1 and leds(held) == [120] * 12 and kept[0] == {"R": 1.0, "G": 1.0, "B": 1.0} and kept[1] == 0 and not held.m.asserts,
        f"on={state(held, S_ON):#x}, LEDs {leds(held)}, light {kept}")
    if rest:                                   # the suites after it; check.py runs each as a task of its own (LOOK_PARTS)
        for suite in look_rest():
            out.extend(suite(payload, flash))
    return out


def cases_task(i):
    """Part `i` of the screen cases in a worker (parallel.py, CASES_PARTS)."""
    return CASES_PARTS[i](parallel.shared["payload"], parallel.shared["flash"])


def splash_menu_cases(payload, flash=None):
    """CUSTOMIZATION, where the build has the splash editor: SPLASH IMPORT lists the .bmp files in KORG/blechtribe/Media but splash.bmp (the
    card's copy of the start image in use), never those in KORG/blechtribe; the dial picks one and ENTER reads it into the start image; the value row shows the name alone (a name of more than 11 characters without ".bmp", cut
    to 11), SPLASH DRAW opens the editor (Global, page SPLASH SCREEN), SPLASH RESET drops the stored image and the VSB's own comes back; the
    three are a group of their own, the row SPLASH of CUSTOMIZATION opens it.
    Without the editor (the synth) the group keeps its 8 pages."""
    out = []

    def add(name, ok, detail):
        out.append({"id": f"menu:splash_{name}", "ok": bool(ok), "detail": detail})

    pic = [[1 if (x + 2 * y) % 7 == 0 else 0 for x in range(128)] for y in range(64)]
    dev = boot(payload, flash, files={**CARD_FOLDER, MEDIA + "start.bmp": bmp(pic)})
    if dev.u32(splash_editor.IMPORT_ENTRY) == 0xFFFFFFFF:
        goto_group(dev, GROUP_CUSTOM, 0)
        add("no_pages_without_the_editor", counter(dev) is not None and counter(dev)[1] == 2 + custom_extra(dev), f"counter {counter(dev)}")
        return out
    goto_group(dev, GROUP_CUSTOM, CUSTOM_SPLASH)
    row = texts_of(dev)
    press(dev, "menu", 0.4)
    inside = (state(dev, S_LEVEL), state(dev, S_GROUP), counter(dev), tab(dev))
    press(dev, "exit", 0.4)
    out_again = (state(dev, S_GROUP), state(dev, S_PAGE), texts_of(dev)[0])
    pages = 3 + 2 * (dev.u32(load_bar.MEDIA_CODE) != 0xFFFFFFFF)   # IMPORT, DRAW, RESET, and LOADING ANIM and ANIM LOOP with the animation
    add("group_of_its_own", row == ("SPLASH", "", PRESS) and inside == (2, GROUP_SPLASH, (0, pages), "Splash") and out_again == (GROUP_CUSTOM, CUSTOM_SPLASH, "SPLASH")
        and not dev.m.asserts, f"row {row}, ENTER {inside}, EXIT {out_again}")
    goto_group(dev, GROUP_SPLASH, 0)
    entry = (texts_of(dev), dev.read(STATE + S_BRW_ON, 1)[0])
    reads = dev.m.mmc.card.commands[18]
    dev.run(0.4)
    landed_reads = dev.m.mmc.card.commands[18] - reads
    press(dev, "menu", 0.6)
    opened = (texts_of(dev), dev.read(STATE + S_BRW_ON, 1)[0])
    press(dev, "exit", 0.4)
    closed = (texts_of(dev), dev.read(STATE + S_BRW_ON, 1)[0], state(dev, S_LEVEL), state(dev, S_GROUP), state(dev, S_PAGE))
    add("import_entry_first", entry == (("SPLASH IMPORT", "", PRESS), 0) and landed_reads == 0 and opened == (("SPLASH IMPORT", "start.bmp", ""), 1)
        and closed == (("SPLASH IMPORT", "", PRESS), 0, 2, GROUP_SPLASH, 0) and not dev.m.asserts,
        f"landed {entry}, card reads while on it {landed_reads}; ENTER {opened}; EXIT {closed}")
    press(dev, "menu", 0.6)
    before = texts_of(dev)
    press(dev, "menu", 0.6)
    after = texts_of(dev)
    stored = dev.read(splash_editor.RECBUF + 8, 1024) == image_of(pic)
    add("import", before == ("SPLASH IMPORT", "start.bmp", "") and after[:2] == ("SPLASH IMPORT", "loaded") and stored and not dev.m.asserts,
        f"{before} -> {after}, image {'stored' if stored else 'not stored'}")
    press(dev, "edit_next", 0.4)
    page = texts_of(dev)
    press(dev, "menu", 0.8)
    st = dev.u32(splash_editor.STATE + 4)
    battery = range(84, 98)                  # the status bar's battery symbol redraws itself in page 0 (docs/hintergrund/startbild-editor.md)
    want = splash_cases_display(image_of(pic))
    differ = [i for i, (a, b) in enumerate(zip(dev.fb(), want)) if a != b and i not in battery]
    add("draw_opens_the_editor", page == ("SPLASH DRAW", "", PRESS) and dev.screen()["number"] == 9 and dev.screen()["page"] == splash_editor.PAGE and st == 1
        and len(differ) <= 1 and not dev.m.asserts, f"{page}, screen {dev.screen()}, editor mode {st}, display bytes not the image (battery aside): {differ}")
    pic2 = [[1 if (x * 3 + y) % 5 == 0 else 0 for x in range(128)] for y in range(64)]
    # Media/splash.bmp is the card's copy of the start image in use and a .bmp in KORG/blechtribe is not read: mine.bmp is the only name
    media = boot(payload, flash, files={**CARD_FOLDER, "/KORG/blechtribe/old.bmp": bmp(pic), MEDIA + "splash.bmp": bmp(pic), MEDIA + "mine.bmp": bmp(pic2)})
    open_splash(media)
    listed = [texts_of(media)[1]]
    for step in (1, -1, -1):
        media.turn(step, wait=0.3)
        listed.append(texts_of(media)[1])
    press(media, "menu", 0.6)
    stored = media.read(splash_editor.RECBUF + 8, 1024) == image_of(pic2)
    add("import_lists_media", listed == ["mine.bmp"] * 4 and media.u32(STATE + S_BRW_N) == 1 and texts_of(media)[1] == "loaded" and stored
        and not media.m.asserts, f"dial {listed}, {media.u32(STATE + S_BRW_N)} listed, image {'stored' if stored else 'not stored'}")
    root = boot(payload, flash, files={**CARD_FOLDER, "/KORG/blechtribe/old.bmp": bmp(pic)})
    open_splash(root)
    shown = (texts_of(root)[1], root.u32(STATE + S_BRW_N))
    press(root, "menu", 0.6)
    add("import_not_from_blechtribe", shown[1] == 0 and texts_of(root)[1] == "no .bmp file" and not root.m.asserts,
        f"KORG/blechtribe/old.bmp, no Media folder: browser {shown}, ENTER -> {texts_of(root)[1]!r}")
    bare = boot(payload, flash, files=CARD_FOLDER)
    # the value row shows the value alone: no "press  [ Enter ]" on its row, nothing left of SPLASH DRAW's line from before the key
    goto_group(bare, GROUP_SPLASH, 1)
    press(bare, "edit_prev", 0.4)
    press(bare, "menu", 0.6)
    nofile = texts_of(bare)
    extra, missing = value_row_leftovers(bare)
    add("no_file_value_clean", nofile == ("SPLASH IMPORT", "no .bmp file", "") and not extra and not missing and not bare.m.asserts,
        f"{nofile}, {len(extra)} pixels beside the value, {len(missing)} of it missing")
    open_splash(bare)
    press(bare, "menu", 0.6)
    add("import_without_file", texts_of(bare)[1] == "no .bmp file", str(texts_of(bare)))
    lit_rows = {y for y in range(10, 62) for x in range(3, 120) if (bare.fb()[(y // 8) * 128 + x] >> (y % 8)) & 1}
    add("browser_empty", bare.read(STATE + S_BRW_ON, 1)[0] == 2 and lit_rows and max(lit_rows) - min(lit_rows) < 10,
        f"browser {bare.read(STATE + S_BRW_ON, 1)[0]}, rows lit between the edges {sorted(lit_rows)}")
    if not synthaddr.is_synth(payload):      # the blue Electribe's DATA UTILITY has no IMPORT SAMPLE to hold it against
        differ = browser_against_import_sample(payload, flash)
        add("browser_like_import_sample", differ == 0, f"{differ} pixels differ from the firmware's IMPORT SAMPLE (rows 10 to 63)")

    # the list: only .bmp files, no names starting with a dot (macOS ._ files), the dial walks them and stops at the ends, ENTER takes
    # the one shown; a name like Windows gives a second download
    other = [[1 if (x * y) % 5 == 0 else 0 for x in range(128)] for y in range(64)]
    files = {**CARD_FOLDER, MEDIA + "start.bmp": bmp(pic), MEDIA + "._start.bmp": b"\0" * 4096,
             MEDIA + "notes.txt": b"x", MEDIA + "start (1).bmp": bmp(other)}
    dev = boot(payload, flash, files=files)
    open_splash(dev)
    seen = [texts_of(dev)[1]]
    for step in (1, 1, -1, -1, -1):
        dev.turn(step, wait=0.3)
        seen.append(texts_of(dev)[1])
    names = {"start.bmp": pic, "start (1)": other}     # a name of more than 11 characters is shown without ".bmp"
    walked = sorted(seen[:2]) == sorted(names) and seen[2] == seen[1] and seen[3] == seen[0] and seen[4] == seen[5] == seen[0]
    dev.turn(1, wait=0.3)
    shown = texts_of(dev)[1]
    press(dev, "menu", 0.6)
    taken = texts_of(dev)[1]
    stored = shown in names and dev.read(splash_editor.RECBUF + 8, 1024) == image_of(names[shown])
    closed = (texts_of(dev)[2], dev.read(STATE + S_BRW_ON, 1)[0])
    add("list", walked and taken == "loaded" and stored and closed == ("", 0) and not dev.m.asserts,
        f"dial {seen}, ENTER on {shown!r} -> {taken!r}, image {'stored' if stored else 'not stored'}, browser after it {closed}")
    dev = boot(payload, flash, files=files)  # loaded closes the browser: the next check opens it again on a fresh card
    open_splash(dev)
    clean = []
    for step in (0, 1):                      # a name, the next name over it, then what ENTER said over that
        if step:
            dev.turn(step, wait=0.3)
        clean.append((texts_of(dev), *map(len, value_row_leftovers(dev))))
    dev.turn(-1, wait=0.3)
    press(dev, "menu", 0.6)
    clean.append((texts_of(dev), *map(len, value_row_leftovers(dev))))
    add("list_value_clean", [c[0][1:] for c in clean] == [(seen[0], ""), (seen[1], ""), ("loaded", "")] and all(c[1:] == (0, 0) for c in clean)
        and not dev.m.asserts, f"(texts, pixels beside the value, missing): {clean}")
    # a long name is cut to 11 characters (12 of the widest letter run into each other), ENTER still reads the file of that name
    dev = boot(payload, flash, files={**CARD_FOLDER, MEDIA + "a-very-long-name-here.bmp": bmp(other)})
    open_splash(dev)
    long_texts, long_crowded = texts_of(dev), page_overlap(dev)
    if dev.read(STATE + S_BRW_ON, 1)[0]:     # the browser row: ".." after the cut name, clear of the scrollbar (x 120 on)
        near_bar = {p for p in lit(frame(dev), range(10, 51)) if 108 <= p[0] < 120}
        long_crowded = long_crowded or (f"row ink next to the scrollbar {sorted(near_bar)[:4]}" if near_bar else None)
        long_crowded = long_crowded or (lambda e, m: f"{len(e)} pixels left over, {len(m)} missing" if e or m else None)(*value_row_leftovers(dev))
    press(dev, "menu", 0.6)
    stored = dev.read(splash_editor.RECBUF + 8, 1024) == image_of(other)
    add("long_name_cut", long_texts == ("SPLASH IMPORT", "a-very-long", "") and long_crowded is None and texts_of(dev)[1] == "loaded" and stored
        and not dev.m.asserts, f"{long_texts}, {long_crowded}, ENTER -> {texts_of(dev)[1]!r}, image {'stored' if stored else 'not stored'}")
    desc = lambda d: d.u32(DESC13)
    record_id = lambda d: struct.unpack_from("<I", d.m.flash.mem, splash_editor.FLASH_RECORD)[0]
    dev = boot(payload, flash, files={**CARD_FOLDER, MEDIA + "start.bmp": bmp(pic)})
    open_splash(dev)
    press(dev, "menu", 0.6)
    imported = (desc(dev), record_id(dev))
    press(dev, "edit_next", 0.4)
    press(dev, "edit_next", 0.4)
    reset_page = texts_of(dev)
    press(dev, "menu", 0.8)
    reset_after = texts_of(dev)
    orig = dev.u32(splash_editor.STATE + 0x34)
    add("reset", imported == (splash_editor.RECBUF + 8, splash_editor.RECORD_ID) and reset_page == ("SPLASH RESET", "", PRESS)
        and reset_after[:2] == ("SPLASH RESET", "original back") and desc(dev) == orig != splash_editor.RECBUF + 8 and record_id(dev) == 0 and not dev.m.asserts,
        f"after import image {imported[0]:#x}, record id {imported[1]:#x}; {reset_page} -> {reset_after}, image {desc(dev):#x} (VSB's {orig:#x}), record id {record_id(dev):#x}")
    again = Dev(payload, flash, 0)
    again.m.flash.mem[:] = dev.m.flash.mem
    again.m.insert_card(SDCard(MemoryMedium(card_image(CARD_FOLDER))))
    again.run(1.2)
    add("reset_kept_after_restart", desc(again) == orig and not again.m.asserts, f"next start draws {desc(again):#x}, the VSB's image is {orig:#x}")
    return out


def wheel_burst(dev, delta, steps=20, gap=0.015):
    """`steps` dial events `gap` seconds apart, as a fast turn sends them, then run until the display stays the same for 0.3 s
    -> ms from the last event to the last change of the display (the lag)."""
    for _ in range(steps):
        dev.turn(delta, wait=gap)
    last_event = dev.m.time_ns
    shown, stable_since, changed_at = dev.fb(), dev.m.time_ns, dev.m.time_ns
    while dev.m.time_ns - stable_since < 300e6 and dev.m.time_ns - last_event < 10e9:
        dev.run(0.01)
        if dev.fb() != shown:
            shown, stable_since, changed_at = dev.fb(), dev.m.time_ns, dev.m.time_ns
    return (changed_at - last_event) / 1e6


WHEEL_LAG_MS = 150     # IMPORT SAMPLE of DATA UTILITY measured 60 to 70 ms with 30 files (docs/messungen/2026-11-09-menue-liste-rad.md)


def wheel_cases(payload, flash=None):
    """The value dial on the lists with a browser look: PLUGINS (MANAGE PLUGINS) moves through its plugins with the dial and stops at
    the ends, SPLASH IMPORT and PLUGINS keep up with a fast turn (20 steps 15 ms apart, display settled within WHEEL_LAG_MS of the last
    step), and SPLASH IMPORT still reads names past the 64 it keeps in its list."""
    out = []

    def add(name, ok, detail):
        out.append({"id": f"menu:wheel_{name}", "ok": bool(ok), "detail": detail})

    def blech(name):
        block = bytearray(256)
        struct.pack_into("<I", block, 0, 0x52435347)
        block[36:52] = name.encode().ljust(16, b"\0")
        return bytes(block)

    names = [f"file{i:02d}" for i in range(30)]
    dev = boot(payload, flash, files={**CARD_FOLDER, **{f"/KORG/blechtribe/Plugin/{n}.blech": blech(n) for n in names}})
    goto_top(dev, LIST_PLUGINS)
    press(dev, "menu", 1.5)
    opened = (state(dev, S_LEVEL), counter(dev), texts_of(dev))
    seen = []
    for step in (1, 1, -1, -1):
        dev.turn(step, wait=0.4)
        seen.append((state(dev, S_LEVEL), counter(dev)[0], texts_of(dev)[0]))
    add("plugin_list_moves", opened == (LEVEL_PLUGIN, (0, 30), ("file00", "OFF", "")) and seen == [(LEVEL_PLUGIN, 1, "file01"), (LEVEL_PLUGIN, 2, "file02"),
        (LEVEL_PLUGIN, 1, "file01"), (LEVEL_PLUGIN, 0, "file00")] and not dev.m.asserts, f"opened {opened}, dial {seen}")
    lag = wheel_burst(dev, 1)
    up = (counter(dev)[0], texts_of(dev)[0], dev.read(STATE + 0x14C, 1)[0])
    lag_down = wheel_burst(dev, -1)
    add("plugin_list_fast", up == (20, "file20", 20) and counter(dev)[0] == 0 and max(lag, lag_down) <= WHEEL_LAG_MS and not dev.m.asserts,
        f"20 steps up -> {up}, lag {lag:.0f} ms; 20 down -> {counter(dev)}, lag {lag_down:.0f} ms (bound {WHEEL_LAG_MS})")
    dev.turn(-3, wait=0.4)
    low = counter(dev)
    goto_plugin(dev, 29)
    dev.turn(2, wait=0.4)
    add("plugin_list_stops_at_the_ends", low == (0, 30) and counter(dev) == (29, 30) and texts_of(dev)[0] == "file29", f"below the first {low}, past the last {counter(dev)}")
    goto_plugin(dev, 0, PLUGIN_ACTIVE)
    page = texts_of(dev)
    dev.turn(1, wait=0.4)
    add("plugin_active_page", page == ("ACTIVE", "OFF", "") and state(dev, S_LEVEL) == LEVEL_PSUB and counter(dev) == (0, 3), f"{page}, then dial up {texts_of(dev)}, counter {counter(dev)}")

    pic = [[0] * 128 for _ in range(64)]
    dev = boot(payload, flash, files={**CARD_FOLDER, **{f"{MEDIA}{n}.bmp": bmp(pic) for n in names}})
    if dev.u32(splash_editor.IMPORT_ENTRY) == 0xFFFFFFFF:
        return out
    open_splash(dev)
    lag = wheel_burst(dev, 1)
    up = texts_of(dev)[1]
    lag_down = wheel_burst(dev, -1)
    add("splash_import_fast", up == "file20.bmp" and texts_of(dev)[1] == "file00.bmp" and max(lag, lag_down) <= WHEEL_LAG_MS and not dev.m.asserts,
        f"20 steps up -> {up!r}, lag {lag:.0f} ms; 20 down -> {texts_of(dev)[1]!r}, lag {lag_down:.0f} ms (bound {WHEEL_LAG_MS})")
    # past the 64 names kept in the list the name is read from the card, ENTER loads that file
    other = [[1 if (x * y) % 5 == 0 else 0 for x in range(128)] for y in range(64)]
    many = {f"{MEDIA}f{i:02d}.bmp": bmp(other if i == 66 else pic) for i in range(70)}
    dev = boot(payload, flash, files={**CARD_FOLDER, **many})
    open_splash(dev)
    for _ in range(66):
        dev.turn(1, wait=0.05)
    dev.run(0.5)
    shown = texts_of(dev)[1]
    press(dev, "menu", 0.8)
    stored = dev.read(splash_editor.RECBUF + 8, 1024) == image_of(other)
    add("splash_import_past_64", shown == "f66.bmp" and texts_of(dev)[1] == "loaded" and stored and not dev.m.asserts,
        f"66 steps -> {shown!r}, ENTER -> {texts_of(dev)[1]!r}, image {'stored' if stored else 'not stored'}")
    return out


def browser_against_import_sample(payload, flash=None, turns=4):
    """SPLASH IMPORT against the firmware's own file browser (DATA UTILITY, IMPORT SAMPLE, screen 39) with the same names: five
    .wav files and the folder KORG there, KORG.bmp and the five names as .bmp here. After `turns` steps of the dial the folder row is
    out of sight (its icon is the folder's), so rows 10 to 63 (below the header with its tab) are compared -> the pixels that differ,
    or None when IMPORT SAMPLE was not reached."""
    names =["Clap Melodic Long", "Claps Synthwave", "Deep House Tom", "Kick", "Snare 909 roomy"]
    rows = lambda fb: {(x, y) for y in range(10, 64) for x in range(128) if (fb[(y // 8) * 128 + x] >> (y % 8)) & 1}
    img = fat32.format_image(64 * 1024 * 1024)
    vol = fat32.Volume(img)
    for name in names:
        vol.write(f"/{name}.wav", hw.plain_wav(2000))
    vol.write(f"/KORG/{hw.folder(payload)}/Sample/x.txt", b"x")
    vol.close()
    ref = Dev(payload, flash, 0)
    ref.m.insert_card(SDCard(MemoryMedium(img)))
    ref.run(1.2)
    for _ in range(40):
        if ref.m.screen() == 1:
            break
        ref.run(0.5)
    ref.run(2)
    goto_du_function(ref, 8)                     # DATA UTILITY > IMPORT SAMPLE, through its group
    ref.m.press(hw.KEYS["menu"], True)
    ref.run(0.1)
    ref.m.press(hw.KEYS["menu"], False)
    ref.run(1.5)
    if ref.m.screen() != 39:
        return None
    for _ in range(turns):
        ref.turn(1, 0.8)
    pic = [[0] * 128 for _ in range(64)]
    files = {**CARD_FOLDER, MEDIA + "KORG.bmp": bmp(pic), **{f"{MEDIA}{name}.bmp": bmp(pic) for name in names}}
    ours = boot(payload, flash, files=files)
    open_splash(ours)
    for _ in range(turns):
        ours.turn(1, wait=0.4)
    return len(rows(ref.fb()) ^ rows(ours.fb()))


def splash_cases_display(image):
    return display_of(image)


def pad_colour_cases(payload, flash=None):
    """CUSTOMIZATION, PAD COLOR and SELECT COLOR (patch pad-colors): the pads take the chosen colours at once, both together take the
    colour that is left, the two pages never hold the same colour, WRITE keeps them for the next start, EXIT at power-on is stock."""
    import pad_colors
    out = []

    def add(name, ok, detail):
        out.append({"id": f"menu:padcolor_{name}", "ok": bool(ok), "detail": detail})

    pad = lambda d, n: (d.m.leds.get(0x2C + 2 * n, 0), d.m.leds.get(0x2D + 2 * n, 0))
    wait = 10.0 if synthaddr.is_synth(payload) else 1.2       # the synth reaches its main screen after about 8 s (docs/messungen/2026-10-16-blech-synth.md)
    dev = boot(payload, flash, files=CARD_FOLDER, adapter=True, seconds=wait)
    if dev.u32(pad_colors.CODE_AT) == 0xFFFFFFFF:
        return out
    stock = pad(dev, 0)
    goto_group(dev, GROUP_PADS, 0)
    p8 = texts_of(dev)
    press(dev, "edit_next", wait=0.4)
    p9 = texts_of(dev)
    add("pages", p8 == ("PAD COLOR", "RED", "") and p9 == ("SELECT COLOR", "BLUE", "") and stock == (0, 255),
        f"{p8} {p9}, pad 1 (the selected part) {stock}")
    dev.turn(1, wait=0.4)
    pink = texts_of(dev)[1], pad(dev, 0)
    dev.turn(1, wait=0.4)
    skipped = texts_of(dev)[1]
    add("select_at_once", pink == ("PINK", (255, 255)), f"SELECT one step up: {pink}")
    add("never_the_same", skipped == "BLUE", f"one more step from PINK skips RED (the PAD COLOR): {skipped}")
    press(dev, "edit_prev", wait=0.4)
    dev.turn(1, wait=0.4)
    pad_pink = texts_of(dev)[1]
    press(dev, "edit_next", wait=0.4)
    dev.turn(1, wait=0.4)
    sel_red = texts_of(dev)[1], pad(dev, 0)
    add("pad_skips_select", pad_pink == "PINK" and sel_red == ("RED", (255, 0)), f"PAD COLOR from RED skips BLUE: {pad_pink}; SELECT then RED: {sel_red}")
    go(dev, 1)
    dev.m.send([4, 3, 0, 100, 1])
    dev.run(0.15)
    both = pad(dev, 3)
    dev.m.send([4, 3, 0, 0, 0])
    dev.run(0.3)
    add("overlap_is_the_colour_left", both == (0, 255), f"pad 4 held and selected (PINK and RED): {both}, the colour left is blue")
    # OVERLAP chosen (device 18.10.): red instead of the colour left
    goto_group(dev, GROUP_PADS, 2)
    over_page = texts_of(dev)
    sent = len(dev.m.panel_log)
    dev.turn(1, wait=0.4)
    over_red = texts_of(dev)[1]
    over_pads = sum(1 for m in dev.m.panel_log[sent:] if m[0] == 0 and 0x2C <= m[1] < 0x4C)
    go(dev, 1)
    dev.m.send([4, 3, 0, 100, 1])
    dev.run(0.15)
    both_red = pad(dev, 3)
    dev.m.send([4, 3, 0, 0, 0])
    dev.run(0.3)
    add("overlap_chosen", over_page == ("OVERLAP", "AUTO", "") and over_red == "RED" and both_red == (255, 0), f"page {over_page}, then {over_red}, pad 4 held and selected {both_red}")
    add("overlap_sent_at_once", over_pads >= 32, f"pad LED messages right after the turn on OVERLAP: {over_pads} (all 32 go out at once, not after the menu)")
    goto_group(dev, GROUP_PADS, 0)
    press(dev, "write", wait=0.6)
    word = read_settings_look(dev.m.mmc.card.medium.data).get("b", (0, 0, 0, None))[3]
    add("file_holds_them", word is not None and (word >> 2) & 3 == pad_colors.PINK and (word >> 29) & 3 == 1, f"look word {word:#x}" if word is not None else "no file")
    again = Dev(payload, flash, 0)
    again.m.adapter = True
    again.m.insert_card(SDCard(MemoryMedium(bytearray(dev.m.mmc.card.medium.data))))
    again.run(wait + 0.8)
    add("start_reads_them", again.u32(pad_colors.PC_SETTING) == pad_colors.PINK | pad_colors.RED << 4 | 1 << 8 and pad(again, 0) == (255, 0) and not again.m.asserts,
        f"setting {again.u32(pad_colors.PC_SETTING):#x}, pad 1 {pad(again, 0)}")
    held = Dev(payload, flash, KILL)
    held.m.adapter = True
    held.m.insert_card(SDCard(MemoryMedium(bytearray(dev.m.mmc.card.medium.data))))
    held.run(wait + 0.8)
    add("exit_held_is_stock", pad(held, 0) == (0, 255) and not held.m.asserts, f"pad 1 {pad(held, 0)}")

    # power save: while the firmware dims (its switch 0xC0028AB4 with 1), every LED goes out dimmed by LED DIMMING (stage 2 when
    # never set, pad_colors.led_dim), at once; back with 0
    def dimmed(d):
        before = dict(d.m.leds)
        d.call(pad_colors.DIM_SWITCH, 1)
        d.run(0.3)
        during = dict(d.m.leds)
        d.call(pad_colors.DIM_SWITCH, 0)
        d.run(0.3)
        return before, during, dict(d.m.leds)
    plain = boot(payload, flash, files=CARD_FOLDER, adapter=True, seconds=wait)
    before, during, after = dimmed(plain)
    lit = {led: v for led, v in before.items() if v and not 0x4C <= led <= 0x57}   # the bottom RGB LEDs: power save switches them off itself
    quarter = {led: during.get(led, 0) for led in lit}
    # every LED is dimmed by the default stage, the knob LEDs too while KNOB LEDS is ON (device test 15.11.; until then they went out, 18.10.)
    add("power_save_dims_every_led", lit and any(led <= 4 for led in lit) and all(quarter[led] == pad_colors.led_dim(v, pad_colors.LED_DIM_DEFAULT) for led, v in lit.items())
        and {led: after.get(led, 0) for led in lit} == lit
        and not plain.m.asserts, f"lit before {lit}, while dimmed {quarter}, after {({led: after.get(led, 0) for led in lit})}")
    before, during, after = dimmed(again)
    add("power_save_with_colours", pad(again, 0) == (255, 0) and (during.get(0x2C, 0), during.get(0x2D, 0)) == (pad_colors.led_dim(255, pad_colors.LED_DIM_DEFAULT), 0) and not again.m.asserts,
        f"pad 1 in RED while dimmed {(during.get(0x2C, 0), during.get(0x2D, 0))}, after {pad(again, 0)}")
    battery = boot(payload, flash, files=CARD_FOLDER, seconds=wait)
    dims = battery.read(pad_colors.DIM_FLAG, 1)[0] != 0      # whether the firmware dims on battery depends on POWER SAVE in the flash (Auto in the dump)
    want = (0, pad_colors.led_dim(255, pad_colors.LED_DIM_DEFAULT)) if dims else (0, 255)
    add("power_save_on_battery_from_the_start", pad(battery, 0) == want and not battery.m.asserts,
        f"on battery the firmware {'dims' if dims else 'does not dim (POWER SAVE of this flash)'} from power-on: pad 1 {pad(battery, 0)}, TAP LED {battery.m.leds.get(0x14, 0)}")
    before, during, after = dimmed(held)
    add("power_save_exit_held_is_stock", during.get(0x2D, 0) == 255 and not held.m.asserts, f"EXIT held: pad 1 blue while dimmed {during.get(0x2D, 0)}")
    # POWER SAVE, LED DIMMING: stages 0 to 5, 2 when never set (Pascal's decision 08.12.: 5 the brightest, 1 the dimmest, 0 off);
    # 5 leaves every LED (the knobs too), 1 is the dimmest stage that still lights them, 0 sends them dark
    goto_group(plain, GROUP_PSAVE, 1)
    first = texts_of(plain)
    # the base is what the firmware wants while dimmed (LED manager + 0x4E + 8 * LED): knob LED 1 follows the turned value
    mgr = synthaddr.tr(0xC0345A1C) if synthaddr.is_synth(payload) else 0xC0345A1C
    def at(turn):
        plain.turn(turn, wait=0.4)
        plain.call(pad_colors.DIM_SWITCH, 1)
        plain.run(0.3)
        d = dict(plain.m.leds)
        want = {led: plain.read(plain.u32(mgr) + 0x4E + 8 * led, 1)[0] for led in range(0x4C)}
        plain.call(pad_colors.DIM_SWITCH, 0)
        plain.run(0.3)
        shown = {led: v for led, v in want.items() if v}
        return texts_of(plain)[1], shown, {led: d.get(led, 0) for led in shown}
    none, full, part = at(-8), at(11), at(-3)
    # at stage 5 BLECH leaves every LED as the firmware sends it, the knob LEDs too; at 0 every LED is dark
    add("power_save_led_dimming", first == ("LED DIMMING", str(pad_colors.LED_DIM_DEFAULT), "") and none[0] == "0" and none[1]
        and all(v == 0 for v in none[2].values())
        and full[0] == "5" and full[1] and full[2] == full[1]
        and part[0] == "2" and all(part[2][led] == pad_colors.led_dim(v, 2) for led, v in part[1].items())
        and not plain.m.asserts,
        f"page {first}; at {none[0]} {none[1]} -> {none[2]}; at {full[0]} {full[1]} -> {full[2]}; at {part[0]} {part[1]} -> {part[2]}")
    # live (device test 15.11.: the LEDs took a new stage only after the menu was left): while dimmed, each turn of the page sends
    # every LED at once in the new stage, without a change of the power save switch
    plain.call(pad_colors.DIM_SWITCH, 0)                # the page stands at step 2; first what the firmware wants
    plain.run(0.3)
    full_now = {led: v for led, v in plain.m.leds.items() if v and not 0x4C <= led <= 0x57}
    plain.call(pad_colors.DIM_SWITCH, 1)
    plain.run(0.3)
    live = []
    for turn, step in ((-1, 1), (-3, 0), (11, 5), (-1, 4)):
        plain.turn(turn, wait=0.4)
        live.append((texts_of(plain)[1], step, {led: plain.m.leds.get(led, 0) for led in full_now}))
    # the curve (device 01.12.: on a linear scale 0 to 50 percent looked undimmed): from stage 0 to 5 every step of the dial sends
    # each lit LED brighter than the one before, 0 sends it dark, 1 still lights it, 5 leaves it
    plain.turn(-7, wait=0.4)                            # 4 -> 0
    curve = [(texts_of(plain)[1], {led: plain.m.leds.get(led, 0) for led in full_now})]
    for _ in range(5):
        plain.turn(1, wait=0.4)
        curve.append((texts_of(plain)[1], {led: plain.m.leds.get(led, 0) for led in full_now}))
    plain.turn(-3, wait=0.4)                            # 5 -> 2 again for WRITE below
    back_at = texts_of(plain)[1]
    plain.call(pad_colors.DIM_SWITCH, 0)
    plain.run(0.3)
    add("power_save_led_dimming_live", full_now and all(shown == str(step) and all(leds[led] == pad_colors.led_dim(v, step)
        for led, v in full_now.items()) for shown, step, leds in live) and not plain.m.asserts, f"lit {full_now}; while dimmed, at once after each turn: {live}")
    shown_steps = [s for s, _ in curve]
    add("power_save_led_dimming_curve", full_now and shown_steps == [str(k) for k in range(6)] and back_at == "2"
        and all(curve[0][1][led] == 0 and curve[1][1][led] > 0 and curve[-1][1][led] == v and all(a[1][led] < b[1][led] for a, b in zip(curve, curve[1:]))
                for led, v in full_now.items())
        and not plain.m.asserts, f"lit {full_now}; per step of the dial {[(s, sorted(set(leds.values()))) for s, leds in curve]}")
    press(plain, "write", wait=0.6)
    look = read_settings_look(plain.m.mmc.card.medium.data).get("b", (0, 0, 0, None))
    keep = Dev(payload, flash, 0)
    keep.m.adapter = True
    keep.m.insert_card(SDCard(MemoryMedium(bytearray(plain.m.mmc.card.medium.data))))
    keep.run(wait + 0.8)
    goto_group(keep, GROUP_PSAVE, 1)
    add("power_save_led_dimming_kept", texts_of(keep)[1] == "2" and not keep.m.asserts, f"after WRITE and a new start: {texts_of(keep)}, file {look}")
    # a file of BLECH up to 1.4.x holds the percent it dimmed by (code: bits 6 and 7 and 31 of the flags, bit 31 of the look
    # word): it shows the nearest stage and dims by it at once, and the file stays as it is until WRITE; 100 percent was dark in
    # 1.4.x and is stage 0, 90 (the darkest step of 1.5 test builds, which still lit) is stage 1
    for code, percent in ((3, 100), (6, 20), (2, 90)):
        step = pad_colors.LED_DIM_STEP[code]
        flags = 3 | (code & 3) << 6 | (code >> 2 & 1) << 31
        file = settings_file_v3(2, flags, look_word() | (code >> 3 & 1) << 31)
        old = boot(payload, flash, files={**CARD_FOLDER, SETTINGS_PATHS[0]: file}, adapter=True, seconds=wait)
        before = {led: v for led, v in old.m.leds.items() if v and not 0x4C <= led <= 0x57}
        old.call(pad_colors.DIM_SWITCH, 1)
        old.run(0.3)
        during = {led: old.m.leds.get(led, 0) for led in before}
        old.call(pad_colors.DIM_SWITCH, 0)
        old.run(0.3)
        goto_group(old, GROUP_PSAVE, 1)
        shown = texts_of(old)[1]
        add(f"power_save_led_dimming_from_{percent}_percent", shown == str(step) and before
            and all(during[led] == pad_colors.led_dim(v, step) for led, v in before.items())
            and settings_raw(old.m.mmc.card.medium.data).get("a") == file and not old.m.asserts,
            f"file of 1.4.x with {percent} percent: page {shown} (want {step}), lit {before} -> dimmed {during}")
    out += chord_cases(payload, flash, add, pad, wait)
    return out


def chord_cases(payload, flash, add, pad, wait):
    """SEQUENCER mode, part 1 Poly 1: the steps that hold 2 or more notes show pink, the others red (device wish 18.10.); the same
    steps of a Mono part and with EXIT held at power-on stay red. Part 1 gets chords on steps 5, 9 and 13, one note on 3, 7, 11 and 15."""
    def chords(held, voice):
        dev = boot(payload, flash, held=held, files=CARD_FOLDER, adapter=True, seconds=wait)
        live = dev.u32(0xC033E6A4) + 4 + 0x800
        dev.m.uc.mem_write(live + 2, bytes([voice]))
        for step in range(16):
            notes = [61, 65] if step in (4, 8, 12) else [63] if step % 4 == 2 else []
            dev.m.uc.mem_write(live + 0x30 + 12 * step, bytes([1 if notes else 0, 60, 100, 1, *notes, *[0] * (4 - len(notes))]))
        press(dev, 0x15, wait=0.5)
        return dev, [pad(dev, n) for n in range(16)]
    poly, lit = chords(0, 2)
    pink = [n for n in range(16) if lit[n] == (255, 255)]
    red = [n for n in range(16) if lit[n] == (255, 0)]
    add("chord_pink", pink == [4, 8, 12] and red == [2, 6, 10, 14] and not poly.m.asserts, f"Poly 1: pink {pink}, red {red}, all {lit}")
    mono, lit = chords(0, 0)
    add("chord_mono_red", [n for n in range(16) if lit[n] == (255, 0)] == [2, 4, 6, 8, 10, 12, 14] and not mono.m.asserts, f"Mono 1: {lit}")
    held, lit = chords(KILL, 2)
    add("chord_exit_held_is_stock", [n for n in range(16) if lit[n] == (255, 0)] == [2, 4, 6, 8, 10, 12, 14] and not held.m.asserts,
        f"EXIT held at power-on, Poly 1: {lit}")
    chord_start_cases(payload, flash, add, pad, wait)
    chord_off_cases(payload, flash, add, pad, wait)
    tie_cases(payload, flash, add, pad, wait)
    selected_pad_cases(payload, flash, add, pad, wait)
    return []


def selected_pad_cases(payload, flash, add, pad, wait):
    """SEQUENCER mode: the firmware lights the pad of the selected part in blue (Part < and Part > move it, a pad pressed in TRIGGER
    mode selects its part), and the pads show that part's steps. On that pad the colours of a step swap (Pascal's wish 08.12.): an
    empty step stays blue, one note goes purple (red and blue), a chord red; a step that holds a note tied from the step before
    is one note, as in the firmware. Parts 1 to 6 Poly 1, each with its step on the pad of its own part: 1 empty, 2 one note, 3 a
    chord, 4 empty, 5 tied from step 4, 6 in the middle of a tie over steps 5 to 7."""
    dev = boot(payload, flash, files=CARD_FOLDER, adapter=True, seconds=wait)
    first = dev.u32(0xC033E6A4) + 4 + 0x800
    plans = ({}, {1: (60, [63])}, {2: (60, [61, 65])}, {}, {3: (127, [61]), 4: (60, [61])},
             {4: (127, [61]), 5: (127, [61]), 6: (60, [61])})
    for part, plan in enumerate(plans):
        live = first + 0x330 * part
        dev.m.uc.mem_write(live + 2, bytes([2]))
        for step in range(64):
            gate, notes = plan.get(step, (0, []))
            dev.m.uc.mem_write(live + 0x30 + 12 * step, bytes([1 if notes else 0, gate, 100, 1, *notes, *[0] * (4 - len(notes))]))
    press(dev, 0x15, wait=0.5)
    blue, purple, red = (0, 255), (255, 255), (255, 0)
    walk = [pad(dev, 0)]
    for part in range(1, 6):
        press(dev, 0x0F, wait=0.4)                       # Part >
        walk.append(pad(dev, part))
    want = [blue, purple, red, blue, purple, purple]
    add("selected_pad_swaps_colours", walk == want and not dev.m.asserts,
        f"selected pad of parts 1 to 6 (empty, one note, chord, empty, tied, tied): {walk}, want {want}")
    for _ in range(3):
        press(dev, 0x0B, wait=0.4)                       # Part <
    back = [pad(dev, n) for n in range(16)]
    add("selected_pad_follows_part_keys", back[2] == red and all(back[n] == (0, 0) for n in range(16) if n != 2) and not dev.m.asserts,
        f"Part < three times from part 6 to part 3 (its chord on the selected pad): {back}")
    press(dev, 0x13, wait=0.4)                           # TRIGGER mode, pad 6 selects part 6
    dev.m.send([4, 5, 0, 100, 1])
    dev.run(0.15)
    dev.m.send([4, 5, 0, 0, 0])
    dev.run(0.3)
    press(dev, 0x15, wait=0.5)
    picked = [pad(dev, n) for n in range(8)]
    add("selected_pad_by_trigger", picked[5] == purple and picked[4] == red and picked[6] == red and not dev.m.asserts,
        f"pad 6 pressed in TRIGGER mode, then SEQUENCER: {picked}")
    dev.m.send([0, 0x15, 1, 0, 0])                       # SEQUENCER held + pad 3 selects part 3 quietly (TRIGGER held would switch modes)
    dev.run(0.2)
    dev.m.send([4, 2, 0, 100, 1])
    dev.run(0.15)
    dev.m.send([4, 2, 0, 0, 0])
    dev.run(0.2)
    dev.m.send([0, 0x15, 0, 0, 0])
    dev.run(0.4)
    held = [pad(dev, n) for n in range(8)]
    add("selected_pad_by_sequencer_held", held[2] == red and all(held[n] == (0, 0) for n in range(8) if n != 2) and not dev.m.asserts,
        f"SEQUENCER held + pad 3 (part 3, its chord on pad 3): {held}")


def chord_start_cases(payload, flash, add, pad, wait):
    """SEQUENCER mode, part 1 Poly 1: only notes that start on a step count for the chord's pink, a note tied over from the step
    before does not (user report on 1.4.10: legato played on a Poly part lit steps pink that start one note). Step 3 ties 61 into
    step 4, which starts 65: red. Step 6 ties 61 into step 7, which starts 65 and 68: pink. Step 11 starts 61 and 65: pink."""
    dev = boot(payload, flash, files=CARD_FOLDER, adapter=True, seconds=wait)
    live = dev.u32(0xC033E6A4) + 4 + 0x800
    dev.m.uc.mem_write(live + 2, bytes([2]))
    plan = {2: (127, [61]), 3: (60, [61, 65]), 5: (127, [61]), 6: (60, [61, 65, 68]), 10: (60, [61, 65])}
    for step in range(16):
        gate, notes = plan.get(step, (0, []))
        dev.m.uc.mem_write(live + 0x30 + 12 * step, bytes([1 if notes else 0, gate, 100, 1, *notes, *[0] * (4 - len(notes))]))
    press(dev, 0x15, wait=0.5)
    lit = [pad(dev, n) for n in range(16)]
    want = {2: (255, 0), 3: (255, 0), 5: (255, 0), 6: (255, 255), 10: (255, 255)}
    add("chord_counts_only_started_notes", {n: lit[n] for n in want} == want and not dev.m.asserts,
        f"Poly 1, legato 3 into 4, 6 into 7 with two new notes, 11 a chord: {lit}, want {want}")


def chord_off_cases(payload, flash, add, pad, wait):
    """SEQUENCER mode, part 1 Poly 1, a chord on steps 1 to 8: a step turned off goes dark on both LEDs, its chord's blue does not
    stay lit (user report on 1.4.10: the blue of the last step turned off stayed on until the next one went off). Full blue was
    taken for "nothing sent yet" and the blue was never cleared."""
    dev = boot(payload, flash, files=CARD_FOLDER, adapter=True, seconds=wait)
    live = dev.u32(0xC033E6A4) + 4 + 0x800
    dev.m.uc.mem_write(live + 2, bytes([2]))
    for step in range(16):
        notes = [60, 64, 67] if step < 8 else []
        dev.m.uc.mem_write(live + 0x30 + 12 * step, bytes([1 if notes else 0, 60, 100, 1, *notes, *[0] * (4 - len(notes))]))
    press(dev, 0x15, wait=0.5)
    looks = []
    for step in (7, 6):
        dev.m.send([4, step, 0, 100, 1])
        dev.run(0.15)
        dev.m.send([4, step, 0, 0, 0])
        dev.run(0.3)
        looks.append([pad(dev, n) for n in range(8)])
    ok = looks[0][6:] == [(255, 255), (0, 0)] and looks[1][6:] == [(0, 0), (0, 0)]
    add("chord_step_off_goes_dark", ok and not dev.m.asserts, f"Poly 1, chords on 1 to 8, step 8 then 7 off: {looks}")


def tie_cases(payload, flash, add, pad, wait):
    """SEQUENCER mode: a note tied over several steps (TIE, gate 127, the note on both steps) lights every step it holds as the
    firmware does, red, on the selected pad red and blue (Pascal's decision 08.12.: the dimmed tail of 1.5 test builds is gone,
    it confused more than it helped). Part 1, Mono 1: steps 1 to 5 one tied note, step 7 tied into step 8 on another note, step
    10 tied into nothing; Poly 1: one note held over steps 1 to 4, a second from step 3 to 6, which starts no chord. Each against
    the same steps with EXIT held at power-on (the firmware's own LEDs)."""
    def steps(held, voice, plan):
        dev = boot(payload, flash, held=held, files=CARD_FOLDER, adapter=True, seconds=wait)
        live = dev.u32(0xC033E6A4) + 4 + 0x800
        dev.m.uc.mem_write(live + 2, bytes([voice]))
        for step in range(64):
            gate, notes = plan.get(step, (0, []))
            dev.m.uc.mem_write(live + 0x30 + 12 * step, bytes([1 if notes else 0, gate, 100, 1, *notes, *[0] * (4 - len(notes))]))
        press(dev, 0x15, wait=0.5)
        return dev, [pad(dev, n) for n in range(16)]
    mono = {0: (127, [61]), 1: (127, [61]), 2: (127, [61]), 3: (127, [61]), 4: (60, [61]), 6: (127, [61]), 7: (60, [65]),
            9: (127, [61]), 11: (60, [61]), 12: (60, [61])}
    poly = {0: (127, [61]), 1: (127, [61]), 2: (127, [61, 65]), 3: (127, [61, 65]), 4: (127, [65]), 5: (60, [65])}
    for name, voice, plan in (("mono", 0, mono), ("poly", 2, poly)):
        dev, lit = steps(0, voice, plan)
        _, stock = steps(KILL, voice, plan)
        want = [((255, 255) if n == 0 else (255, 0)) if n in plan else (0, 0) for n in range(16)]
        add(f"tie_no_tail_{name}", lit == stock == want and not dev.m.asserts,
            f"{name}, tied steps: {lit}, EXIT held at power-on {stock}, want {want}")


def invert_cases(payload, flash=None):
    """The page DISPLAY INVERT of the group CUSTOMIZATION: ON is the default (a card without a file, no card, a version 1 file, a
    damaged file), the controller is told 0xA7 (reverse display) or 0xA6 (normal) once per change, the file keeps it (bit 28 of
    the look word, a version 2 file without the bit is OFF), and EXIT at power-on leaves the controller alone. The emulator's
    controller (machine.py) swaps dark and clear on 0xA7: shown() is the complement of the RAM."""
    out = []

    def add(name, ok, detail):
        out.append({"id": f"menu:look_invert_{name}", "ok": bool(ok), "detail": detail})

    ram = lambda dev: bytes(b for row in dev.m.fb for b in row)
    flipped = lambda dev: dev.m.shown() == bytes(b ^ 0xFF for b in ram(dev)) and ram(dev) != bytes(len(ram(dev)))
    plain = lambda dev: dev.m.shown() == ram(dev)
    status = lambda dev: (state(dev, S_INVERT), dev.m.lcd_reverse, dev.m.lcd_reverse_sent)

    # ON is the default, with a card without a file and without a card: the controller is told 0xA7 once
    dev = boot(payload, flash, files=CARD_FOLDER, adapter=True)
    bare = boot(payload, flash, adapter=True, card=False)
    add("default_on", status(dev) == (1, True, 1) and status(bare) == (1, True, 1) and flipped(dev) and flipped(bare) and state(bare, S_ON) == 1,
        f"with card {status(dev)}, without {status(bare)}")

    # the page, off and on through the main dial: one command per change, the whole display swaps, the main screen too
    goto_page(dev, PAGE_INVERT)
    page = texts_of(dev), counter(dev), tab(dev)
    dev.turn(-1, wait=0.4)
    dev.run(0.3)
    off = texts_of(dev), status(dev), plain(dev)
    dev.turn(-1, wait=0.3)
    dev.run(0.3)
    still = status(dev)
    go(dev, 1)
    dev.run(0.5)
    main_off = dev.screen()["number"], status(dev), plain(dev)
    add("page", page == (("DISPLAY INVERT", "ON", ""), (4, 7), "Display"), f"{page}")
    add("off_swaps_the_display", off == (("DISPLAY INVERT", "OFF", ""), (0, False, 2), True) and still == (0, False, 2),
        f"{off}, dial again {still}")
    add("main_screen_plain", main_off == (1, (0, False, 2), True) and not dev.m.asserts, f"{main_off}")
    goto_page(dev, PAGE_INVERT)
    dev.turn(1, wait=0.4)
    dev.run(0.3)
    on = texts_of(dev), status(dev), flipped(dev)
    add("on_swaps_back", on == (("DISPLAY INVERT", "ON", ""), (1, True, 3), True), f"{on}")

    # WRITE keeps it in the same file as the other CUSTOMIZATION values (bit 28), the next start reads it and shows it
    keep = boot(payload, flash, files=CARD_FOLDER, adapter=True)
    set_look(keep, led=(15, 7, 0))
    goto_page(keep, PAGE_INVERT)
    keep.turn(-1, wait=0.4)
    press(keep, "write", wait=0.6)
    files = read_settings_look(keep.m.mmc.card.medium.data)
    word = files.get("b", (0, 0, 0, None))[3]
    add("file_holds_off", word is not None and word == look_word(0, (15, 7, 0), (0, 0, 0), 0), f"{files}")
    again = Dev(payload, flash, 0)
    again.m.adapter = True
    again.m.insert_card(SDCard(MemoryMedium(bytearray(keep.m.mmc.card.medium.data))))
    again.run(2.0)
    add("start_reads_off", status(again) == (0, False, 0) and plain(again) and not again.m.asserts, f"{status(again)}, screen {again.screen()['number']}")

    # a version 1 file says nothing about it and a damaged file is ignored: ON; a version 2 file without the bit is OFF
    quiet = []
    for name, files in (("v1", {SETTINGS_PATHS[0]: settings_file(3, 3)}),
                        ("bad_crc", {SETTINGS_PATHS[0]: settings_file_v2(3, 3, look_word(1, (15, 0, 0)), bad_crc=True)})):
        probe = boot(payload, flash, files={**CARD_FOLDER, **files}, adapter=True)
        quiet.append((name, status(probe)))
    add("files_without_it_stay_on", all(got == (1, True, 1) for _, got in quiet), f"{quiet}")
    plain_file = boot(payload, flash, files={**CARD_FOLDER, SETTINGS_PATHS[0]: settings_file_v2(3, 3, look_word(1, (15, 0, 0)))}, adapter=True)
    add("file_without_the_bit_is_off", status(plain_file) == (0, False, 0) and plain(plain_file), f"{status(plain_file)}")

    # EXIT at power-on: stock, the controller is never told anything, whatever the file says
    held = boot(payload, flash, held=KILL, files={**CARD_FOLDER, SETTINGS_PATHS[0]: settings_file_v2(4, 3, look_word(invert=1))}, adapter=True)
    held.run(0.5)
    add("exit_held_is_stock", state(held, S_ON) != 1 and status(held)[1:] == (False, 0) and plain(held) and not held.m.asserts, f"on={state(held, S_ON):#x}, {status(held)}")
    return out


def confirm_cases(payload, flash=None):
    """The page PATTERN CONFIRM on level 1 of the BLECH menu: ON is the default and writes nothing to the word of the pattern switch,
    the dial changes the word at once, WRITE keeps OFF as bit 2 of the flags (the look word and the other flags stay), the next start
    reads it, EXIT at power-on leaves the word alone."""
    out = []

    def add(name, ok, detail):
        out.append({"id": f"menu:confirm_{name}", "ok": bool(ok), "detail": detail})

    status = lambda dev: (state(dev, S_PC), dev.u32(PS_SETTING))

    # defaults: with a card without a file and without a card the word is never written, with a file without the bit it is written ON
    dev = boot(payload, flash, files=CARD_FOLDER, adapter=True)
    bare = boot(payload, flash, adapter=True, card=False)
    plain = boot(payload, flash, files={**CARD_FOLDER, SETTINGS_PATHS[0]: settings_file_v2(2, 3, look_word(1, (15, 0, 0)))}, adapter=True)
    add("default_on", status(dev) == (1, 0xFFFFFFFF) and status(bare) == (1, 0xFFFFFFFF) and status(plain) == (1, 1), f"card {status(dev)}, no card {status(bare)}, file without the bit {status(plain)}")

    # the page: the same style as the others, the dial acts at once, a second turn the same way changes nothing
    goto_group(dev, GROUP_FEATURES, FEAT_PC)
    page = texts_of(dev), counter(dev), tab(dev)
    dev.turn(-1, wait=0.3)
    off = texts_of(dev), status(dev)
    dev.turn(-1, wait=0.3)
    still = status(dev)
    dev.turn(1, wait=0.3)
    back = texts_of(dev), status(dev)
    add("page", page == (("PATTERN CONFIRM", "ON", ""), (FEAT_PC, feature_count()), "Feature"), f"{page}")
    add("dial_acts_at_once", off == (("PATTERN CONFIRM", "OFF", ""), (0, 0)) and still == (0, 0) and back == (("PATTERN CONFIRM", "ON", ""), (1, 1)) and not dev.m.asserts, f"{off}, again {still}, back {back}")

    # WRITE keeps OFF in the flags and leaves the look word and the other flags alone
    keep = boot(payload, flash, files=CARD_FOLDER, adapter=True)
    set_look(keep, led=(15, 7, 0))
    goto_group(keep, GROUP_FEATURES, FEAT_PC)
    keep.turn(-1, wait=0.3)
    press(keep, "write", wait=0.6)
    files = read_settings_look(keep.m.mmc.card.medium.data)
    got = files.get("b", (0, 0, 0, None))
    add("file_holds_off", got[:2] == (1, 3 | PC_OFF_BIT) and got[3] == look_word(0, (15, 7, 0), invert=1), f"{files}")
    again = Dev(payload, flash, 0)
    again.m.adapter = True
    again.m.insert_card(SDCard(MemoryMedium(bytearray(keep.m.mmc.card.medium.data))))
    again.run(2.0)
    add("start_reads_off", status(again) == (0, 0) and not again.m.asserts, f"{status(again)}")
    goto_group(again, GROUP_FEATURES, FEAT_PC)
    add("start_shows_off", texts_of(again) == ("PATTERN CONFIRM", "OFF", ""), f"{texts_of(again)}")

    # ON written again clears the bit; a damaged file and a file of version 1 with the bit behave as the format says
    on = boot(payload, flash, files={**CARD_FOLDER, SETTINGS_PATHS[0]: settings_file_v2(2, 3 | PC_OFF_BIT, look_word())}, adapter=True)
    goto_group(on, GROUP_FEATURES, FEAT_PC)
    on.turn(1, wait=0.3)
    press(on, "write", wait=0.6)
    kept = read_settings_look(on.m.mmc.card.medium.data)
    newest = max(kept.values(), key=lambda v: v[0])
    add("file_holds_on", status(on) == (1, 1) and newest[:2] == (3, 3), f"{status(on)}, {kept}")
    flawed = boot(payload, flash, files={**CARD_FOLDER, SETTINGS_PATHS[0]: settings_file_v2(2, 3 | PC_OFF_BIT, 0, bad_crc=True)}, adapter=True)
    old = boot(payload, flash, files={**CARD_FOLDER, SETTINGS_PATHS[0]: settings_file(3, 3 | PC_OFF_BIT)}, adapter=True)
    add("old_and_damaged_files", status(flawed) == (1, 0xFFFFFFFF) and status(old) == (0, 0), f"damaged {status(flawed)}, version 1 {status(old)}")

    # EXIT at power-on: the menu stays unarmed, the word is never written
    held = boot(payload, flash, held=KILL, files={**CARD_FOLDER, SETTINGS_PATHS[0]: settings_file_v2(4, 3 | PC_OFF_BIT, 0)}, adapter=True)
    held.run(0.5)
    add("exit_held_is_stock", state(held, S_ON) != 1 and held.u32(PS_SETTING) == 0xFFFFFFFF and not held.m.asserts, f"on={state(held, S_ON):#x}, word {held.u32(PS_SETTING):#x}")
    return out


def tap_motion_cases(payload, flash=None):
    """The page TAP MOTION on level 1 of the BLECH menu, the same style as PATTERN CONFIRM: ON is the default and writes nothing to the word of the
    TAP motion patch, the dial changes the word at once, WRITE keeps OFF as bit 3 of the flags (the other flags and the look word stay), the
    next start reads it, EXIT at power-on leaves the word alone."""
    out = []

    def add(name, ok, detail):
        out.append({"id": f"menu:tap_motion_{name}", "ok": bool(ok), "detail": detail})

    status = lambda dev: (state(dev, S_TM), dev.u32(TM_SETTING))

    dev = boot(payload, flash, files=CARD_FOLDER, adapter=True)
    bare = boot(payload, flash, adapter=True, card=False)
    plain = boot(payload, flash, files={**CARD_FOLDER, SETTINGS_PATHS[0]: settings_file_v2(2, 3, look_word(1, (15, 0, 0)))}, adapter=True)
    add("default_on", status(dev) == (1, 0xFFFFFFFF) and status(bare) == (1, 0xFFFFFFFF) and status(plain) == (1, 1), f"card {status(dev)}, no card {status(bare)}, file without the bit {status(plain)}")

    goto_group(dev, GROUP_FEATURES, FEAT_TM)
    page = texts_of(dev), counter(dev), tab(dev)
    dev.turn(-1, wait=0.3)
    off = texts_of(dev), status(dev)
    dev.turn(-1, wait=0.3)
    still = status(dev)
    dev.turn(1, wait=0.3)
    back = texts_of(dev), status(dev)
    add("page", page == (("TAP MOTION", "ON", ""), (FEAT_TM, feature_count()), "Feature"), f"{page}")
    add("dial_acts_at_once", off == (("TAP MOTION", "OFF", ""), (0, 0)) and still == (0, 0) and back == (("TAP MOTION", "ON", ""), (1, 1)) and not dev.m.asserts, f"{off}, again {still}, back {back}")

    # ONCE: one step up from ON, the word is 2, the page says ONCE; WRITE keeps it as bit 5, a start reads it back, bit 3 wins
    dev.turn(1, wait=0.3)
    once = texts_of(dev), status(dev)
    dev.turn(1, wait=0.3)
    capped = status(dev)
    keep_once = boot(payload, flash, files=CARD_FOLDER, adapter=True)
    goto_group(keep_once, GROUP_FEATURES, FEAT_TM)
    keep_once.turn(1, wait=0.3)
    press(keep_once, "write", wait=0.6)
    stored = read_settings_look(keep_once.m.mmc.card.medium.data).get("b", (0, 0, 0, None))
    again_once = Dev(payload, flash, 0)
    again_once.m.adapter = True
    again_once.m.insert_card(SDCard(MemoryMedium(bytearray(keep_once.m.mmc.card.medium.data))))
    again_once.run(2.0)
    both = boot(payload, flash, files={**CARD_FOLDER, SETTINGS_PATHS[0]: settings_file_v2(2, 3 | TM_OFF_BIT | TM_ONCE_BIT, look_word())}, adapter=True)
    add("once_value", once == (("TAP MOTION", "ONCE", ""), (2, 2)) and capped == (2, 2) and stored[:2] == (1, 3 | TM_ONCE_BIT)
        and status(again_once) == (2, 2) and status(both) == (0, 0) and not dev.m.asserts, f"{once}, again {capped}, file {stored}, start {status(again_once)}, bit 3 and 5 {status(both)}")
    dev.turn(-1, wait=0.3)
    dev.turn(-1, wait=0.3)
    dev.turn(1, wait=0.3)
    # NOTE ASSIST follows: EDIT next goes there, EDIT previous comes back
    press(dev, "edit_next", wait=0.4)
    nxt = texts_of(dev)[0], counter(dev)
    press(dev, "edit_prev", wait=0.4)
    add("page_before_note_assist", nxt == ("NOTE ASSIST", (FEAT_NA, feature_count())) and texts_of(dev)[0] == "TAP MOTION", f"after EDIT next {nxt}, after EDIT previous {texts_of(dev)}")

    # WRITE keeps OFF in the flags, next to the other bits and the look word
    keep = boot(payload, flash, files=CARD_FOLDER, adapter=True)
    set_look(keep, led=(15, 7, 0))
    goto_group(keep, GROUP_FEATURES, FEAT_PC)
    keep.turn(-1, wait=0.3)
    goto_group(keep, GROUP_FEATURES, FEAT_TM)
    keep.turn(-1, wait=0.3)
    press(keep, "write", wait=0.6)
    files = read_settings_look(keep.m.mmc.card.medium.data)
    got = files.get("b", (0, 0, 0, None))
    add("file_holds_off", got[:2] == (1, 3 | PC_OFF_BIT | TM_OFF_BIT) and got[3] == look_word(0, (15, 7, 0), invert=1), f"{files}")
    again = Dev(payload, flash, 0)
    again.m.adapter = True
    again.m.insert_card(SDCard(MemoryMedium(bytearray(keep.m.mmc.card.medium.data))))
    again.run(2.0)
    add("start_reads_off", status(again) == (0, 0) and not again.m.asserts, f"{status(again)}")
    goto_group(again, GROUP_FEATURES, FEAT_TM)
    add("start_shows_off", texts_of(again) == ("TAP MOTION", "OFF", ""), f"{texts_of(again)}")

    # ON written again clears the bit and leaves the pattern confirmation's bit
    on = boot(payload, flash, files={**CARD_FOLDER, SETTINGS_PATHS[0]: settings_file_v2(2, 3 | PC_OFF_BIT | TM_OFF_BIT, look_word())}, adapter=True)
    goto_group(on, GROUP_FEATURES, FEAT_TM)
    on.turn(1, wait=0.3)
    press(on, "write", wait=0.6)
    kept = read_settings_look(on.m.mmc.card.medium.data)
    newest = max(kept.values(), key=lambda v: v[0])
    add("file_holds_on", status(on) == (1, 1) and newest[:2] == (3, 3 | PC_OFF_BIT), f"{status(on)}, {kept}")

    # EXIT at power-on: the menu stays unarmed, the word is never written
    held = boot(payload, flash, held=KILL, files={**CARD_FOLDER, SETTINGS_PATHS[0]: settings_file_v2(4, 3 | TM_OFF_BIT, 0)}, adapter=True)
    held.run(0.5)
    add("exit_held_is_stock", state(held, S_ON) != 1 and held.u32(TM_SETTING) == 0xFFFFFFFF and not held.m.asserts, f"on={state(held, S_ON):#x}, word {held.u32(TM_SETTING):#x}")
    return out


def note_assist_menu_cases(payload, flash=None):
    """The page NOTE ASSIST on level 1 of the BLECH menu, the same style as TAP MOTION: ON is the default and writes nothing to the word of the
    note assistant patch, the dial changes the word at once, WRITE keeps OFF as bit 4 of the flags (the other flags and the look word stay),
    the next start reads it, EXIT at power-on leaves the word alone."""
    out = []

    def add(name, ok, detail):
        out.append({"id": f"menu:note_assist_{name}", "ok": bool(ok), "detail": detail})

    status = lambda dev: (state(dev, S_NA), dev.u32(NA_SETTING))

    dev = boot(payload, flash, files=CARD_FOLDER, adapter=True)
    bare = boot(payload, flash, adapter=True, card=False)
    plain = boot(payload, flash, files={**CARD_FOLDER, SETTINGS_PATHS[0]: settings_file_v2(2, 3 | TM_OFF_BIT, look_word(1, (15, 0, 0)))}, adapter=True)
    add("default_on", status(dev) == (1, 0xFFFFFFFF) and status(bare) == (1, 0xFFFFFFFF) and status(plain) == (1, 1), f"card {status(dev)}, no card {status(bare)}, file without the bit {status(plain)}")

    goto_group(dev, GROUP_FEATURES, FEAT_NA)
    page = texts_of(dev), counter(dev), tab(dev)
    dev.turn(-1, wait=0.3)
    off = texts_of(dev), status(dev)
    dev.turn(-1, wait=0.3)
    still = status(dev)
    dev.turn(1, wait=0.3)
    back = texts_of(dev), status(dev)
    add("page", page == (("NOTE ASSIST", "ON", ""), (FEAT_NA, feature_count()), "Feature"), f"{page}")
    add("dial_acts_at_once", off == (("NOTE ASSIST", "OFF", ""), (0, 0)) and still == (0, 0) and back == (("NOTE ASSIST", "ON", ""), (1, 1)) and not dev.m.asserts, f"{off}, again {still}, back {back}")

    # EDIT next goes to the next page of FEATURES (LAST PATTERN or STEREO 1 PAD where the set has them, else it wraps to the first), EDIT previous comes back
    press(dev, "edit_next", wait=0.4)
    wrapped = texts_of(dev)[0], counter(dev)
    press(dev, "edit_prev", wait=0.4)
    nxt = (FEAT_NA + 1) % feature_count()
    after = (feature_pages()[nxt], (nxt, feature_count()))
    add("page_is_last", wrapped == after and texts_of(dev)[0] == "NOTE ASSIST", f"after EDIT next {wrapped}, after EDIT previous {texts_of(dev)}")

    # WRITE keeps OFF in the flags, next to the other bits and the look word
    keep = boot(payload, flash, files=CARD_FOLDER, adapter=True)
    set_look(keep, led=(15, 7, 0))
    goto_group(keep, GROUP_FEATURES, FEAT_TM)
    keep.turn(-1, wait=0.3)
    goto_group(keep, GROUP_FEATURES, FEAT_NA)
    keep.turn(-1, wait=0.3)
    press(keep, "write", wait=0.6)
    files = read_settings_look(keep.m.mmc.card.medium.data)
    got = files.get("b", (0, 0, 0, None))
    add("file_holds_off", got[:2] == (1, 3 | TM_OFF_BIT | NA_OFF_BIT) and got[3] == look_word(0, (15, 7, 0), invert=1), f"{files}")
    again = Dev(payload, flash, 0)
    again.m.adapter = True
    again.m.insert_card(SDCard(MemoryMedium(bytearray(keep.m.mmc.card.medium.data))))
    again.run(2.0)
    add("start_reads_off", status(again) == (0, 0) and state(again, S_TM) == 0 and not again.m.asserts, f"{status(again)}, TAP MOTION {state(again, S_TM)}")
    goto_group(again, GROUP_FEATURES, FEAT_NA)
    add("start_shows_off", texts_of(again) == ("NOTE ASSIST", "OFF", ""), f"{texts_of(again)}")

    # ON written again clears the bit and leaves the other bits
    on = boot(payload, flash, files={**CARD_FOLDER, SETTINGS_PATHS[0]: settings_file_v2(2, 3 | PC_OFF_BIT | NA_OFF_BIT, look_word())}, adapter=True)
    goto_group(on, GROUP_FEATURES, FEAT_NA)
    on.turn(1, wait=0.3)
    press(on, "write", wait=0.6)
    kept = read_settings_look(on.m.mmc.card.medium.data)
    newest = max(kept.values(), key=lambda v: v[0])
    add("file_holds_on", status(on) == (1, 1) and newest[:2] == (3, 3 | PC_OFF_BIT), f"{status(on)}, {kept}")

    # EXIT at power-on: the menu stays unarmed, the word is never written
    held = boot(payload, flash, held=KILL, files={**CARD_FOLDER, SETTINGS_PATHS[0]: settings_file_v2(4, 3 | NA_OFF_BIT, 0)}, adapter=True)
    held.run(0.5)
    add("exit_held_is_stock", state(held, S_ON) != 1 and held.u32(NA_SETTING) == 0xFFFFFFFF and not held.m.asserts, f"on={state(held, S_ON):#x}, word {held.u32(NA_SETTING):#x}")
    return out

LP_SETTING = 0xC014FEFC               # the word of the patch last-pattern: FFFFFFFF never written, 1 on, 0 off
LP_OFF = 8                            # bit 3 of byte 5 of the settings file: LAST PATTERN is off


def settings_file_v3(generation, flags, look, extras=0):
    """A version 3 settings file without plugin checksums, `extras` its byte 5."""
    head = struct.pack("<IBBHIII", 0x54455347, 3, extras, 0, generation, flags, look)
    return head + struct.pack("<I", zlib.crc32(head) & 0xFFFFFFFF)


def last_pattern_menu_cases(payload, flash=None):
    """The page LAST PATTERN of FEATURES where the set has the patch last-pattern: ON is the default and writes nothing to the
    patch's word, the dial changes the word at once, WRITE keeps OFF as bit 3 of byte 5 of the settings file (next to the meter's bits),
    the next start reads it, EXIT at power-on leaves the word alone."""
    out = []

    def add(name, ok, detail):
        out.append({"id": f"menu:last_pattern_{name}", "ok": bool(ok), "detail": detail})

    dev = boot(payload, flash, files=CARD_FOLDER, adapter=True)
    if not LAST_PAGE:
        add("no_page_without_patch", "LAST PATTERN" not in feature_pages(), "the set has no last-pattern")
        return out
    word = lambda d: d.u32(LP_SETTING)
    bare = boot(payload, flash, adapter=True, card=False)
    plain = boot(payload, flash, files={**CARD_FOLDER, SETTINGS_PATHS[0]: settings_file_v3(2, 3, look_word(), extras=1)}, adapter=True)
    add("default_on", word(dev) == 0xFFFFFFFF and word(bare) == 0xFFFFFFFF and word(plain) == 1,
        f"card {word(dev):#x}, no card {word(bare):#x}, file without the bit {word(plain):#x}")

    page_at = feature_pages().index("LAST PATTERN")
    goto_group(dev, GROUP_FEATURES, page_at)
    page = texts_of(dev), counter(dev), tab(dev)
    dev.turn(-1, wait=0.3)
    off = texts_of(dev), word(dev)
    dev.turn(1, wait=0.3)
    back = texts_of(dev), word(dev)
    add("page", page == (("LAST PATTERN", "ON", ""), (page_at, feature_count()), "Feature"), f"{page}")
    add("dial_acts_at_once", off == (("LAST PATTERN", "OFF", ""), 0) and back == (("LAST PATTERN", "ON", ""), 1) and not dev.m.asserts,
        f"{off}, back {back}")

    # WRITE keeps OFF in byte 5 next to METER LOUD RAINBOW, which writes the byte whole
    keep = boot(payload, flash, files={**CARD_FOLDER, SETTINGS_PATHS[0]: settings_file_v3(2, 3, look_word(), extras=1)}, adapter=True)
    goto_group(keep, GROUP_FEATURES, page_at)
    keep.turn(-1, wait=0.3)
    press(keep, "write", wait=0.6)
    image = keep.m.mmc.card.medium.data
    files = read_settings_look(image)
    extras = settings_extras(image).get("b", 0)
    add("file_holds_off", "b" in files and extras == 1 | LP_OFF, f"byte 5 {extras:#x}, {files}")
    again = Dev(payload, flash, 0)
    again.m.adapter = True
    again.m.insert_card(SDCard(MemoryMedium(bytearray(image))))
    again.run(2.0)
    goto_group(again, GROUP_FEATURES, page_at)
    add("start_reads_off", word(again) == 0 and texts_of(again) == ("LAST PATTERN", "OFF", "") and not again.m.asserts,
        f"{word(again):#x}, {texts_of(again)}")

    # ON written again clears the bit and leaves the meter's
    goto_group(again, GROUP_FEATURES, page_at)
    again.turn(1, wait=0.3)
    press(again, "write", wait=0.6)
    newest = max(read_settings_look(again.m.mmc.card.medium.data).items(), key=lambda kv: kv[1][0])[0]
    extras = settings_extras(again.m.mmc.card.medium.data).get(newest, 0)
    add("file_holds_on", word(again) == 1 and extras == 1, f"{word(again):#x}, byte 5 {extras:#x}")

    # EXIT at power-on: the menu stays unarmed, the word is never written
    held = boot(payload, flash, held=KILL, files={**CARD_FOLDER, SETTINGS_PATHS[0]: settings_file_v3(4, 3, 0, extras=LP_OFF)}, adapter=True)
    held.run(0.5)
    add("exit_held_is_stock", state(held, S_ON) != 1 and word(held) == 0xFFFFFFFF and not held.m.asserts,
        f"on={state(held, S_ON):#x}, word {word(held):#x}")
    return out


KP_OFF = 16                           # bit 4 of byte 5 of the settings file: KEY PADS is off
FT_OFF = 32                           # bit 5 of byte 5: FILTER TOGGLE is off
AS_OFF = 128                          # bit 7 of byte 5: AUTO SAVE is off


def switch_menu_cases(payload, flash, name, title, slot, bit, from_end):
    """A switch page near the end of FEATURES (KEY PADS, FILTER TOGGLE, AUTO SAVE): ON is the default (no file, a file without the bit), the
    dial switches it at once, WRITE keeps OFF as its bit of byte 5 of the settings file (next to the meter's bits), the next start
    reads it."""
    out = []

    def add(case, ok, detail):
        out.append({"id": f"menu:{name}_{case}", "ok": bool(ok), "detail": detail})

    dev = boot(payload, flash, files=CARD_FOLDER, adapter=True)
    bare = boot(payload, flash, adapter=True, card=False)
    plain = boot(payload, flash, files={**CARD_FOLDER, SETTINGS_PATHS[0]: settings_file_v3(2, 3, look_word(), extras=1)}, adapter=True)
    add("default_on", state(dev, slot) == 1 and state(bare, slot) == 1 and state(plain, slot) == 1,
        f"card {state(dev, slot)}, no card {state(bare, slot)}, file without the bit {state(plain, slot)}")

    page_at = feature_pages().index(title)
    goto_group(dev, GROUP_FEATURES, page_at)
    page = texts_of(dev), counter(dev), tab(dev)
    dev.turn(-1, wait=0.3)
    off = texts_of(dev), state(dev, slot)
    dev.turn(1, wait=0.3)
    back = texts_of(dev), state(dev, slot)
    add("page", page == ((title, "ON", ""), (page_at, feature_count()), "Feature") and page_at == feature_count() - BUILD_PAGE - len(GLIDE_PAGES + USB_AUDIO_PAGES) - from_end, f"{page}")
    add("dial_acts_at_once", off == ((title, "OFF", ""), 0) and back == ((title, "ON", ""), 1) and not dev.m.asserts,
        f"{off}, back {back}")

    # WRITE keeps OFF in byte 5 next to METER LOUD RAINBOW, which writes the byte whole
    keep = boot(payload, flash, files={**CARD_FOLDER, SETTINGS_PATHS[0]: settings_file_v3(2, 3, look_word(), extras=1)}, adapter=True)
    goto_group(keep, GROUP_FEATURES, page_at)
    keep.turn(-1, wait=0.3)
    press(keep, "write", wait=0.6)
    image = keep.m.mmc.card.medium.data
    files = read_settings_look(image)
    extras = settings_extras(image).get("b", 0)
    add("file_holds_off", "b" in files and extras == 1 | bit, f"byte 5 {extras:#x}, {files}")
    again = Dev(payload, flash, 0)
    again.m.adapter = True
    again.m.insert_card(SDCard(MemoryMedium(bytearray(image))))
    again.run(2.0)
    goto_group(again, GROUP_FEATURES, page_at)
    add("start_reads_off", state(again, slot) == 0 and texts_of(again) == (title, "OFF", "") and not again.m.asserts,
        f"{state(again, slot)}, {texts_of(again)}")

    # ON written again clears the bit and leaves the meter's
    again.turn(1, wait=0.3)
    press(again, "write", wait=0.6)
    newest = max(read_settings_look(again.m.mmc.card.medium.data).items(), key=lambda kv: kv[1][0])[0]
    extras = settings_extras(again.m.mmc.card.medium.data).get(newest, 0)
    add("file_holds_on", state(again, slot) == 1 and extras == 1, f"{state(again, slot)}, byte 5 {extras:#x}")
    return out


def key_pads_menu_cases(payload, flash=None):
    """The page KEY PADS, third to last of FEATURES (bit 4 of byte 5)."""
    return switch_menu_cases(payload, flash, "key_pads", "KEY PADS", S_KP, KP_OFF, 3)


def filter_toggle_menu_cases(payload, flash=None):
    """The page FILTER TOGGLE, second to last of FEATURES (bit 5 of byte 5)."""
    return switch_menu_cases(payload, flash, "filter_toggle", "FILTER TOGGLE", S_FT, FT_OFF, 2)


def media_menu_cases(payload, flash=None):
    """CUSTOMIZATION, SPLASH, LOADING ANIM and ANIM LOOP (the loading animation from the card, Pascal 14.11.): the two last pages of the
    group where the set has the loading animation; they show byte 14 of KORG/blechtribe/Media/loading.blla as the start read it and
    write it at once on the dial: LOADING ANIM CARD, BLECHY, OFF (bits 2 and 1), ANIM LOOP ON, OFF (bit 0); nothing else of the file
    changes. Without the file both say "no file" and the dial writes nothing. Without the loading animation the group keeps 3 pages."""
    import loadbar_cases
    out = []

    def add(name, ok, detail):
        out.append({"id": f"menu:media_{name}", "ok": bool(ok), "detail": detail})

    path = "/KORG/blechtribe/Media/loading.blla"
    anim = loadbar_cases.blla(loadbar_cases.small_lists(), 21)
    files = {**CARD_FOLDER, "/KORG/blechtribe/Sample/e2sSample.all": sampleset.build(sampleset.sized(4, 24000))}

    def on_card(dev):
        volume = fat32.Volume(bytes(dev.m.mmc.card.medium.data))
        try:
            return volume.read(path)
        except fat32.FatError:
            return None
        finally:
            volume.close()

    dev = boot(payload, flash, files={**files, path: anim}, seconds=3.0)
    if dev.u32(load_bar.MEDIA_CODE) == 0xFFFFFFFF:
        goto_group(dev, GROUP_SPLASH, 0)
        add("no_pages_without_the_animation", counter(dev) is not None and counter(dev)[1] == 3, f"counter {counter(dev)}")
        return out
    goto_group(dev, GROUP_SPLASH, 3)
    seen = [(texts_of(dev)[:2], counter(dev), on_card(dev)[14])]
    for turn in (1, 1, 1, -1, -1):
        dev.turn(turn, wait=0.4)
        seen.append((texts_of(dev)[:2], counter(dev), on_card(dev)[14]))
    want = [(("LOADING ANIM", "CARD"), (3, 5), 0), (("LOADING ANIM", "BLECHY"), (3, 5), 4), (("LOADING ANIM", "OFF"), (3, 5), 2),
            (("LOADING ANIM", "OFF"), (3, 5), 2), (("LOADING ANIM", "BLECHY"), (3, 5), 4), (("LOADING ANIM", "CARD"), (3, 5), 0)]
    add("loading_anim", seen == want and not dev.m.asserts, f"page, counter and byte 14 on the card, start and after the turns +1 +1 +1 -1 -1 (one step each, stops at the ends): {seen}")
    press(dev, "edit_next", 0.4)
    loop = [(texts_of(dev)[:2], on_card(dev)[14])]
    for turn in (-1, -1, 1):
        dev.turn(turn, wait=0.4)
        loop.append((texts_of(dev)[:2], on_card(dev)[14]))
    rest = on_card(dev)
    add("anim_loop", loop == [(("ANIM LOOP", "ON"), 0), (("ANIM LOOP", "OFF"), 1), (("ANIM LOOP", "OFF"), 1), (("ANIM LOOP", "ON"), 0)]
        and rest[:14] == anim[:14] and rest[15:] == anim[15:] and not dev.m.asserts,
        f"page and byte 14, start and after the turns -1 -1 +1: {loop}; the rest of the file {'unchanged' if rest[:14] + rest[15:] == anim[:14] + anim[15:] else 'changed'}")
    bare = boot(payload, flash, files=files, seconds=3.0)
    goto_group(bare, GROUP_SPLASH, 3)
    before = texts_of(bare)[:2]
    bare.turn(1, wait=0.4)
    after = texts_of(bare)[:2]
    add("no_file", before == after == ("LOADING ANIM", "no file") and on_card(bare) is None and not bare.m.asserts,
        f"without Media/loading.blla: {before} -> {after}, the file {'is there' if on_card(bare) is not None else 'still missing'}")
    return out


def knob_leds_cases(payload, flash=None):
    """CUSTOMIZATION, LED, KNOB LEDS (patch pad-colors, wish 12.11.): ON is stock (no file, a file without the bit), OFF sends the five
    knob LEDs 0 to 4 dark at once while the firmware keeps its own values, a knob turned on the main screen lights none of them, ON
    sends them again; WRITE keeps OFF as bit 6 of byte 5 next to the meter's bit 0, the next start has them dark, EXIT held at
    power-on lights them as stock. In power save ON shows them dimmed like every other LED and OFF dark, also from power-on."""
    import pad_colors
    out = []

    def add(case, ok, detail):
        out.append({"id": f"menu:knob_leds_{case}", "ok": bool(ok), "detail": detail})

    wait = 10.0 if synthaddr.is_synth(payload) else 1.2       # the synth reaches its main screen after about 8 s
    knobs = lambda d: [d.m.leds.get(led, 0) for led in range(5)]
    # -> the LED manager (0xC0345A1C, the synth's own place there), + 0x4E + 8 * LED the brightness the firmware wants
    manager = synthaddr.tr(0xC0345A1C) if synthaddr.is_synth(payload) else 0xC0345A1C
    wanted = lambda d: [d.read(d.u32(manager) + 0x4E + 8 * led, 1)[0] for led in range(5)]
    meter_file = {**CARD_FOLDER, SETTINGS_PATHS[0]: settings_file_v3(2, 3, look_word(), extras=1)}
    dev = boot(payload, flash, files=meter_file, adapter=True, seconds=wait)
    if dev.u32(pad_colors.CODE_AT) == 0xFFFFFFFF:
        return out
    stock = knobs(dev)
    add("default_on", any(stock[1:]) and stock[1:] == wanted(dev)[1:], f"knob LEDs {stock}, the firmware wants {wanted(dev)}")

    goto_group(dev, GROUP_LED, 8)
    page = texts_of(dev), counter(dev)
    dev.turn(-1, wait=0.4)
    off = texts_of(dev), knobs(dev), wanted(dev)
    add("page", page == (("KNOB LEDS", "ON", ""), (8, 9)), f"{page}")
    add("off_at_once", off[0] == ("KNOB LEDS", "OFF", "") and off[1] == [0] * 5 and off[2][1:] == stock[1:] and not dev.m.asserts,
        f"{off[0]}, sent {off[1]}, the firmware still wants {off[2]}")
    leave_to_main(dev)
    dev.m.send([2, 1, 0, 100, 0])
    dev.run(0.05)
    dev.m.send([2, 1, 0, 40, 0])
    dev.run(0.4)
    add("knob_turned_stays_dark", knobs(dev) == [0] * 5 and not dev.m.asserts, f"after PAN turned on the main screen {knobs(dev)}")
    dev.run(1.5)                # the firmware's PAN window closes first, a menu key during it goes to the window
    goto_group(dev, GROUP_LED, 8)
    dev.turn(1, wait=0.4)
    on = texts_of(dev), knobs(dev)
    add("on_again", on[0] == ("KNOB LEDS", "ON", "") and on[1][1:] == stock[1:] and not dev.m.asserts, f"{on}")

    dev.turn(-1, wait=0.4)
    press(dev, "write", wait=0.6)
    image = dev.m.mmc.card.medium.data
    newest = max(read_settings_look(image).items(), key=lambda kv: kv[1][0])[0]
    extras = settings_extras(image).get(newest, 0)
    add("file_holds_off", extras == 1 | 0x40, f"byte 5 {extras:#x}")
    again = Dev(payload, flash, 0)
    again.m.adapter = True
    again.m.insert_card(SDCard(MemoryMedium(bytearray(image))))
    again.run(wait + 0.8)
    dark = knobs(again)
    goto_group(again, GROUP_LED, 8)
    add("start_reads_off", dark == [0] * 5 and texts_of(again)[1] == "OFF" and not again.m.asserts, f"knob LEDs {dark}, page {texts_of(again)}")
    held = Dev(payload, flash, KILL)
    held.m.adapter = True
    held.m.insert_card(SDCard(MemoryMedium(bytearray(image))))
    held.run(wait + 0.8)
    add("exit_held_is_stock", knobs(held)[1:] == stock[1:] and not held.m.asserts, f"knob LEDs {knobs(held)}")
    again.turn(1, wait=0.4)
    press(again, "write", wait=0.6)
    newest = max(read_settings_look(again.m.mmc.card.medium.data).items(), key=lambda kv: kv[1][0])[0]
    extras = settings_extras(again.m.mmc.card.medium.data).get(newest, 0)
    add("file_holds_on", extras == 1 and knobs(again)[1:] == stock[1:], f"byte 5 {extras:#x}, knob LEDs {knobs(again)}")

    # power save (device test 15.11.: dark in power save whatever KNOB LEDS said, ON did not bring them back): while the firmware
    # dims, ON shows them dimmed like every other LED (step 3 when LED DIMMING was never set), OFF keeps them dark
    quarter = lambda d: [pad_colors.led_dim(v, pad_colors.LED_DIM_DEFAULT) for v in wanted(d)]
    lit = boot(payload, flash, files=meter_file, adapter=True, seconds=wait)
    goto_group(lit, GROUP_LED, 8)
    lit.call(pad_colors.DIM_SWITCH, 1)
    lit.run(0.3)
    dim_on = knobs(lit), quarter(lit)
    lit.turn(-1, wait=0.4)
    dim_off = texts_of(lit)[1], knobs(lit)
    lit.turn(1, wait=0.4)
    dim_on_again = texts_of(lit)[1], knobs(lit), quarter(lit)
    lit.call(pad_colors.DIM_SWITCH, 0)
    lit.run(0.3)
    add("power_save_on_dimmed", any(dim_on[0][1:]) and dim_on[0][1:] == dim_on[1][1:] and not lit.m.asserts,
        f"dimmed with ON {dim_on[0]}, 75 percent dimmed of the firmware's {dim_on[1]}")
    add("power_save_off_dark", dim_off == ("OFF", [0] * 5) and not lit.m.asserts, f"OFF while dimmed: {dim_off}")
    add("power_save_on_again", dim_on_again[0] == "ON" and any(dim_on_again[1][1:]) and dim_on_again[1][1:] == dim_on_again[2][1:]
        and not lit.m.asserts, f"ON while dimmed: {dim_on_again}")
    add("power_save_back", knobs(lit)[1:] == wanted(lit)[1:] and any(knobs(lit)[1:]), f"after power save {knobs(lit)}, the firmware wants {wanted(lit)}")
    # a start in power save (the firmware dims from power-on, on battery here) with the file's OFF stays dark, with ON lights dimmed
    for name, file_image, want_dark in (("start_off", image, True), ("start_on", again.m.mmc.card.medium.data, False)):
        dev = Dev(payload, flash, 0)
        dev.m.insert_card(SDCard(MemoryMedium(bytearray(file_image))))
        dev.run(wait + 0.8)
        dev.call(pad_colors.DIM_SWITCH, 1)              # whether the firmware dims on battery depends on POWER SAVE in the flash
        dev.run(0.3)
        seen, want = knobs(dev), quarter(dev)
        add(f"power_save_{name}", (seen == [0] * 5 if want_dark else any(seen[1:]) and seen[1:] == want[1:]) and not dev.m.asserts,
            f"knob LEDs {seen}, 75 percent dimmed of the firmware's {want}, dims from power-on {dev.read(pad_colors.DIM_FLAG, 1)[0] != 0}")
    return out


GLOBAL_PAGE_OBJECT = 0xC0691240       # -> the object of GLOBAL PARAMETERS; SET_GLOBAL_PAGE(object, page) sets the page screen 9 opens on
SET_GLOBAL_PAGE = 0xC007B084
CHAIN_MODE_PAGE, CHAIN_MODE_BYTE = 18, 0x1F   # page 19/20 of GLOBAL PARAMETERS and its byte in the Global values (docs/messungen/2026-10-13)
GLOBAL_LIVE = 0xC033E6A0              # -> the Global object, its 0x100 bytes of values at +4
GLOBAL_FLASH = 0x230000               # the flash sector the firmware saves them to


def global_values(dev):
    return dev.read(dev.u32(GLOBAL_LIVE) + 4, 0x100)


def count_erases(dev):
    """Counts the sector erases of the flash from now on, in dev.erases."""
    dev.erases = []
    flash = dev.m.flash
    erase = flash.erase

    def counted(size, _erase=erase):
        dev.erases.append(flash.addr & ~(size - 1))
        _erase(size)
    flash.erase = counted


def leave_to_main(dev):
    """EXIT until the main screen (GLOBAL PARAMETERS: 9, 8, 1; BLECH: up through its levels, then 1)."""
    for _ in range(5):
        if dev.m.screen() == 1:
            break
        press(dev, "exit", wait=0.4)
    dev.run(0.5)


def auto_save_cases(payload, flash=None):
    """AUTO SAVE (issue 391): leaving GLOBAL PARAMETERS with a changed value saves the Globals as WRITE there does (one erase of
    the sector at 0x230000), leaving BLECH with a changed setting writes the settings file as WRITE there does; no change writes
    nothing, WRITE and then EXIT save once, and with the page OFF leaving saves nothing (stock). A start that only reads the flash
    and the card (no switch-off, as a cut of the power) shows what was saved."""
    out = switch_menu_cases(payload, flash, "auto_save", "AUTO SAVE", S_AS, AS_OFF, 1)

    def add(case, ok, detail):
        out.append({"id": f"menu:auto_save_{case}", "ok": bool(ok), "detail": detail})

    import last_pattern_cases
    first = boot(payload, flash, files=CARD_FOLDER)
    kept = last_pattern_cases.switch_off(first)  # a flash whose Global sector holds the values of this start
    if kept is None:
        add("switch_off", False, "the device did not switch off")
        return out
    card = bytearray(first.m.mmc.card.medium.data)

    def start(flash_image, card_image):
        dev = Dev(payload, flash_image, 0)
        dev.m.insert_card(SDCard(MemoryMedium(bytearray(card_image))))
        dev.run(1.5)
        count_erases(dev)
        return dev

    def global_page(dev):
        go(dev, 9)
        dev.call(SET_GLOBAL_PAGE, dev.u32(GLOBAL_PAGE_OBJECT), CHAIN_MODE_PAGE)
        go(dev, 9)

    dev = start(kept, card)
    global_page(dev)
    leave_to_main(dev)
    add("global_unchanged_no_write", dev.erases == [] and not dev.m.asserts, f"erases {dev.erases}")

    global_page(dev)
    was = global_values(dev)[CHAIN_MODE_BYTE]
    dev.turn(1, wait=0.4)
    now = global_values(dev)[CHAIN_MODE_BYTE]
    leave_to_main(dev)
    saved = dev.erases == [GLOBAL_FLASH]
    again = start(bytes(dev.m.flash.mem), dev.m.mmc.card.medium.data)
    add("global_saved_on_leave", was != now and saved and global_values(again)[CHAIN_MODE_BYTE] == now and not dev.m.asserts,
        f"CHAIN MODE {was} -> {now}, erases on leaving {dev.erases}, after a start without switch-off {global_values(again)[CHAIN_MODE_BYTE]}")

    global_page(again)
    again.turn(-1, wait=0.4)
    press(again, "write", wait=1.5)
    leave_to_main(again)
    add("write_then_exit_saves_once", again.erases == [GLOBAL_FLASH], f"erases {again.erases}")

    dev = start(kept, card)
    before = bytes(dev.m.mmc.card.medium.data)
    goto_group(dev, GROUP_DISPLAY, 4)
    leave_to_main(dev)
    add("blech_unchanged_no_write", bytes(dev.m.mmc.card.medium.data) == before and dev.erases == [], f"erases {dev.erases}")

    goto_group(dev, GROUP_DISPLAY, 4)
    inverted = state(dev, S_INVERT)
    dev.turn(-1 if inverted else 1, wait=0.4)
    now = state(dev, S_INVERT)
    leave_to_main(dev)
    files = read_settings_look(dev.m.mmc.card.medium.data)
    newest = max(files.items(), key=lambda kv: kv[1][0])[1] if files else None
    again = start(bytes(dev.m.flash.mem), dev.m.mmc.card.medium.data)
    add("blech_saved_on_leave", now != inverted and newest is not None and (newest[3] >> 28 & 1) == now and state(again, S_INVERT) == now
        and not dev.m.asserts, f"DISPLAY INVERT {inverted} -> {now}, the newest file's look {newest and hex(newest[3])}, after a start without switch-off {state(again, S_INVERT)}")

    # AUTO SAVE OFF, kept with WRITE: leaving saves neither the Globals nor the settings
    page_at = feature_pages().index("AUTO SAVE")
    goto_group(again, GROUP_FEATURES, page_at)
    again.turn(-1, wait=0.3)
    press(again, "write", wait=0.6)
    off = start(bytes(again.m.flash.mem), again.m.mmc.card.medium.data)
    before = bytes(off.m.mmc.card.medium.data)
    global_page(off)
    off.turn(1, wait=0.4)
    leave_to_main(off)
    goto_group(off, GROUP_DISPLAY, 4)
    off.turn(1 if state(off, S_INVERT) == 0 else -1, wait=0.4)
    leave_to_main(off)
    add("off_is_stock", state(off, S_AS) == 0 and off.erases == [] and bytes(off.m.mmc.card.medium.data) == before and not off.m.asserts,
        f"AUTO SAVE {state(off, S_AS)}, erases {off.erases}, card {'changed' if bytes(off.m.mmc.card.medium.data) != before else 'unchanged'}")
    return out


EARLY_SITE = 0xC0038D34               # the first instruction of the command that loads e2sSample.all: the early hook of the menu
SAMPLE_LOADER = 0xC00364F0            # the sample loader itself, called from that command


def early_card(payload, files):
    """A card with a sample file (so the loader runs for a good second) and the given files."""
    image = fat32.format_image(64 * 1024 * 1024)
    volume = fat32.Volume(image)
    if not synthaddr.is_synth(payload):
        volume.write(f"KORG/{cardstore.card_folder(payload)}/Sample/e2sSample.all", sampleset.build(sampleset.sized(20, 4 * 48000)))
    for path, data in files.items():
        volume.write(path, data)
    volume.close()
    return SDCard(MemoryMedium(bytearray(image)))


def early_run(payload, flash, files, held=0):
    """Boots with a sample file on the card and notes, at the moment the sample loader starts, the look words of the menu, the backlight
    pins and the screen, and the device time of the loader's start and of the main screen. Returns a dict."""
    dev = Dev(payload, flash, held)
    m = dev.m
    m.adapter = True
    m.insert_card(early_card(payload, files))
    seen = {}

    def at_loader(uc, address, size, user):
        if "loader_ms" not in seen:
            seen.update(loader_ms=m.time_ns / 1e6, on=state(dev, S_ON), led_eff=state(dev, S_LED_EFF), bl_on=state(dev, S_BL_ON), bl_pwm=state(dev, S_BL_PWM),
                        led_v=dev.read(STATE + S_LED_V, 3), pins=pins(dev), screen=dev.screen()["number"])
    m.uc.hook_add(unicorn.UC_HOOK_CODE, at_loader, begin=SAMPLE_LOADER, end=SAMPLE_LOADER)

    def at_site(uc, address, size, user):              # the early hook: its branch at EARLY_SITE, back at the instruction after it
        key = "hook_in_ms" if address == EARLY_SITE else "hook_out_ms"
        if key not in seen and (key == "hook_in_ms" or "hook_in_ms" in seen):
            seen[key] = m.time_ns / 1e6
    m.uc.hook_add(unicorn.UC_HOOK_CODE, at_site, begin=EARLY_SITE, end=EARLY_SITE + 4)
    m.uc.ctl_flush_tb()
    while m.time_ns / 1e9 < 3.0 and not m.asserts:
        m.run_until(m.time_ns / 1e9 + 0.002)
        if dev.screen()["number"] == 1 and "main_ms" not in seen:
            seen["main_ms"] = m.time_ns / 1e6
            break
    seen["asserts"] = list(m.asserts)
    return seen


def default_level_cases(payload, flash=None):
    """The colour pages show STOCK for a state in which nothing is set (the device is at full light then): no file, or a file whose look word has
    zeros, shows that and acts as the firmware does; a file with values shows them as hue, saturation and brightness; the dial turns down from
    full brightness and zero stored is that state again."""
    out = []

    def add(name, ok, detail):
        out.append({"id": f"menu:look_default_{name}", "ok": bool(ok), "detail": detail})

    levels = lambda dev: [(text(dev, S_TITLE), text(dev, S_VALUE)) for page in range(PAGE_LED_R, PAGE_BL_B + 1) if goto_page(dev, page) is None]
    fresh = boot(payload, flash, files=CARD_FOLDER, adapter=True)
    zero = boot(payload, flash, files={**CARD_FOLDER, SETTINGS_PATHS[0]: settings_file_v2(2, 3, look_word(0))}, adapter=True)
    mixed = boot(payload, flash, files={**CARD_FOLDER, SETTINGS_PATHS[0]: settings_file_v2(2, 3, look_word(0, (0, 0, 5), (0, 7, 0)))}, adapter=True)
    want_stock = [(title, "STOCK") for title in ("LED HUE", "LED SAT", "LED BRIGHT", "BACKLIGHT HUE", "BACKLIGHT SAT", "BACKLIGHT BRIGHT")]
    add("no_file_shows_15", levels(fresh) == want_stock, f"{levels(fresh)}")
    add("zero_word_shows_15_and_acts_as_before", levels(zero) == want_stock and state(zero, S_LED_EFF) == 0 and state(zero, S_BL_ON) == 0x38 and state(zero, S_BL_PWM) == 0,
        f"{levels(zero)}, LED kind {state(zero, S_LED_EFF)}, light pins {state(zero, S_BL_ON):#x}")
    add("file_with_values_reads_as_before", levels(mixed) == [("LED HUE", "64"), ("LED SAT", "15"), ("LED BRIGHT", "5"), ("BACKLIGHT HUE", "32"), ("BACKLIGHT SAT", "15"), ("BACKLIGHT BRIGHT", "7")]
        and state(mixed, S_LED_EFF) == 1, f"{levels(mixed)}, LED kind {state(mixed, S_LED_EFF)}")

    # the dial: up on the brightness from the state changes nothing, down starts at 15 each, zero stored is the state again
    goto_page(fresh, PAGE_LED_B)
    fresh.turn(3, wait=0.3)
    up = [state(fresh, S_LED_R + 4 * k) for k in range(3)]
    fresh.turn(-1, wait=0.3)
    down = [state(fresh, S_LED_R + 4 * k) for k in range(3)], texts_of(fresh)[:2]
    set_look(fresh, led=(0, 0, 0))
    goto_page(fresh, PAGE_LED_B)
    back = [state(fresh, S_LED_R + 4 * k) for k in range(3)], texts_of(fresh)[:2], state(fresh, S_LED_EFF)
    add("dial_from_the_default", up == [0, 0, 0] and down == ([14, 0, 0], ("LED BRIGHT", "14")) and back == ([0, 0, 0], ("LED BRIGHT", "STOCK"), 0), f"up {up}, down {down}, back {back}")
    return out


def card_later_cases(payload, flash=None):
    """Another card for the one pulled after a start with a card (menu_card_watch in tools/patch/script_menu.s): the
    whole settings file is read as at the start, CUSTOMIZATION included (backlight, bottom LEDs, display polarity, pad colours),
    and every switch with it. Each step is compared with a device that started with that card. What the power-on runs with
    stays (the plugin runtime and MFX 2), a card without a settings file changes nothing, nothing is written to the card. After a start
    without a card the first card put in is read the same way."""
    import pad_colors
    out = []

    def add(name, ok, detail):
        out.append({"id": f"menu:card_later_{name}", "ok": bool(ok), "detail": detail})

    wait = 10.0 if synthaddr.is_synth(payload) else 1.2
    pad = lambda d: (d.m.leds.get(0x2C, 0), d.m.leds.get(0x2D, 0))

    def look(d):
        return {"led": (state(d, S_LED_EFF), state(d, S_LED_V)), "light": (state(d, S_BL_ON), state(d, S_BL_PWM), pins(d)),
                "leds": steady_leds(d), "invert": (state(d, S_INVERT), d.m.lcd_reverse), "pads": (d.u32(pad_colors.PC_SETTING), pad(d)),
                "switches": (state(d, S_SET_RUN), state(d, S_SET_MFX), state(d, S_PC), state(d, S_TM), state(d, S_NA), state(d, S_KP),
                             state(d, S_FT), state(d, S_AS))}

    # scripts off, MFX 2 on, TAP MOTION and NOTE ASSIST off; LED COLOR orange, a blue backlight, DISPLAY INVERT OFF, pads PINK
    first = settings_file_v2(4, 0x2 | 0x8 | 0x10, look_word(1, (15, 7, 0), (0, 0, 15), 0) | pad_colors.PINK << 2 | 1 << 29)
    # scripts on, PATTERN CONFIRM off; bottom LEDs OFF, a red backlight, DISPLAY INVERT ON, pads BLUE
    second = settings_file_v2(9, 0x1 | 0x4, look_word(2, (0, 0, 0), (15, 0, 0), 1) | pad_colors.BLUE << 2)
    files_a = {**CARD_FOLDER, SETTINGS_PATHS[0]: first}
    files_b = {**CARD_FOLDER, SETTINGS_PATHS[0]: second}
    ref_a = look(boot(payload, flash, files=files_a, adapter=True, seconds=wait))
    ref_b = look(boot(payload, flash, files=files_b, adapter=True, seconds=wait))

    dev = boot(payload, flash, files=files_a, adapter=True, seconds=wait)
    eff = state(dev, S_EFF_RUN), state(dev, S_EFF_MFX)
    dev.m.eject_card()
    dev.run(0.5)
    pulled = look(dev)
    card_b = SDCard(MemoryMedium(card_image(files_b)))
    untouched = bytes(card_b.medium.data)
    dev.m.insert_card(card_b)
    dev.run(1.0)
    got_b = look(dev)
    kept = state(dev, S_EFF_RUN), state(dev, S_EFF_MFX)
    add("swap_reads_the_other_card", ref_a != ref_b and pulled == ref_a and got_b == ref_b and not dev.m.asserts, f"pulled {pulled}; other card {got_b}; started with it {ref_b}")
    add("runtime_stays", kept == eff, f"plugin runtime and MFX 2 in effect before {eff}, after {kept}")
    add("card_not_written", bytes(dev.m.mmc.card.medium.data) == untouched, "the card was " + ("not written" if bytes(dev.m.mmc.card.medium.data) == untouched else "written"))

    # a card with KNOB LEDS OFF swapped in while a menu page is up: the knob LEDs go dark then, not once the main screen is back
    knobs = lambda d: [d.m.leds.get(led, 0) for led in range(5)]
    on_page = boot(payload, flash, files=files_a, adapter=True, seconds=wait)
    lit = knobs(on_page)
    goto_group(on_page, GROUP_LED, 0)
    on_page.m.eject_card()
    on_page.run(0.5)
    on_page.m.insert_card(SDCard(MemoryMedium(card_image({**CARD_FOLDER, SETTINGS_PATHS[0]: settings_file_v3(5, 0, look_word(), 0x40)}))))
    on_page.run(1.0)
    add("swap_knob_leds_at_once", any(lit[1:]) and knobs(on_page) == [0] * 5 and not on_page.m.asserts,
        f"knob LEDs with the first card {lit}, with the other card on a menu page {knobs(on_page)}")

    # a card that is identified only at the power-on clock: the card before left the controller at 12.5 MHz, 4-bit (device 14.11.)
    slow = boot(payload, flash, files=files_a, adapter=True, seconds=wait)
    slow.m.eject_card()
    slow.run(0.5)
    clock = slow.m.mmc.regs.get(4, 0), slow.m.mmc.regs.get(0, 0)
    slow.m.insert_card(SDCard(MemoryMedium(card_image(files_b)), slow_ident=True))
    slow.run(1.0)
    add("swap_identifies_at_the_start_clock", look(slow) == ref_b and slow.u32(SD_INIT_LOCK) == 0 and state(slow, S_CARD) == 0xFF
        and not slow.m.asserts, f"card out: MMCCLK {clock[0]:#x}, MMCCTL {clock[1]:#x}; other card {look(slow)}, lock {slow.u32(SD_INIT_LOCK)}, "
        f"card state {state(slow, S_CARD):#x}; started with it {ref_b}")

    # a card still going in: no answer yet, and its detect switch opens once 0.5 s after the first contact (device 15.11.)
    moving = boot(payload, flash, files=files_a, adapter=True, seconds=wait)
    moving.m.eject_card()
    moving.run(0.5)
    card_m = SDCard(MemoryMedium(card_image(files_b)))
    card_m.fail("no_response")
    moving.m.insert_card(card_m)
    moving.run(0.5)
    moving.m.eject_card()
    moving.run(0.04)
    card_m.heal()
    moving.m.insert_card(card_m)
    moving.run(1.0)
    add("card_going_in_is_read_once_in", look(moving) == ref_b and moving.u32(SD_INIT_LOCK) == 0 and state(moving, S_CARD) == 0xFF
        and not moving.m.asserts, f"other card {look(moving)}, lock {moving.u32(SD_INIT_LOCK)}, card state {state(moving, S_CARD):#x}; "
        f"started with it {ref_b}")

    # started without a card: the first card put in is read as a swapped one
    bare_dev = boot(payload, flash, adapter=True, card=False, seconds=wait)
    bare = look(bare_dev)
    bare_dev.m.insert_card(SDCard(MemoryMedium(card_image(files_a))))
    bare_dev.run(1.5)
    after_bare = look(bare_dev)
    add("start_without_card_reads_the_first", bare != ref_a and after_bare == ref_a and bare_dev.u32(SD_INIT_LOCK) == 0
        and not bare_dev.m.asserts, f"without card {bare}; card put in {after_bare}; started with it {ref_a}")
    # the service took that device for hung (PR #690): it sends the panel nothing then, so it must still reach its idle wait
    waits = bare_dev.m.idle_waits
    bare_dev.run(2.0)
    waits = bare_dev.m.idle_waits - waits
    bare_dev.press("exit", 0.5)         # the card's settings ask SAVE TO FLASH?; EXIT keeps them in RAM
    bare_dev.press("menu", 0.5)
    screen = bare_dev.screen()["number"]
    add("card_put_in_keeps_running", waits > 1000 and screen not in (None, 1) and not bare_dev.m.asserts,
        f"idle waits in 2 s after the card went in {waits}, screen after MENU {screen}")

    blank = boot(payload, flash, files=files_a, adapter=True, seconds=wait)
    blank.m.eject_card()
    blank.run(0.5)
    before = look(blank)
    blank.m.insert_card(SDCard(MemoryMedium(card_image(CARD_FOLDER))))
    blank.run(1.0)
    after = look(blank)
    add("card_without_file_keeps", before == after and not blank.m.asserts, f"before {before}, after {after}")

    # a card still powering up when it is read: Korg's SD init runs out of ACMD41 rounds and locks every later init ("No Card.")
    # until a card interrupt (docs/messungen/2026-11-14-karte-init-sperre.md). The menu clears the lock and reads it once more.
    def card_struck(d, x=109):
        """(card symbol on the main screen at x, stroke through it): right edge full, the inner columns' rows 3 to 6 as card_stroke draws."""
        cols = bytes(d.m.fb[0])[x:x + 6]
        return cols[5] & 0xFE == 0xFE, [c & 0x78 for c in cols[1:5]] == [0x40, 0x20, 0x10, 0x08]

    def busy_card(d):
        d.m.eject_card()
        d.run(0.5)
        card = SDCard(MemoryMedium(card_image(files_b)), never_ready=True)
        d.m.insert_card(card)
        for _ in range(160):
            d.run(0.25)
            if d.u32(SD_INIT_LOCK):
                break
        return card

    healed = boot(payload, flash, files=files_a, adapter=True, seconds=wait)
    card = busy_card(healed)
    locked = healed.u32(SD_INIT_LOCK), state(healed, S_CARD), look(healed)
    card.never_ready = False
    healed.run(4.0)
    add("locked_card_read_again", locked[0] == 1 and locked[1] >= 0x100 and locked[2] == ref_a and look(healed) == ref_b
        and healed.u32(SD_INIT_LOCK) == 0 and state(healed, S_CARD) == 0xFF and not healed.m.asserts,
        f"locked {locked[0]}, card state {locked[1]:#x}; read again {look(healed)}; started with it {ref_b}")

    # Korg's ACMD41 loop holds the UI task for as long as the card stays busy: 50000 rounds, half a minute and more on the
    # device (15.11.); acmd41_round_hook ends it after CARD_INIT_MS (2 s)
    ticks = synthaddr.tr(MENU_TICKS) if synthaddr.is_synth(payload) else MENU_TICKS
    held = boot(payload, flash, files=files_a, adapter=True, seconds=wait)
    held.m.eject_card()
    held.run(0.5)
    first_busy = SDCard(MemoryMedium(card_image(files_b)), never_ready=True)
    held.m.insert_card(first_busy)
    read_at = locked_at = None
    for _ in range(200):
        held.run(0.1)
        if read_at is None and state(held, S_CARD) == 0xFF:
            read_at = held.u32(ticks)
        if read_at is not None and held.u32(SD_INIT_LOCK):
            locked_at = held.u32(ticks)
            break
    span = None if locked_at is None else locked_at - read_at
    before = look(held)
    first_busy.never_ready = False      # the device (15.11.): the first init after power-on stayed busy, the next one mounted
    held.run(3.0)
    add("busy_card_holds_the_ui_briefly", span is not None and span <= 2500 and before == ref_a and look(held) == ref_b
        and not held.m.asserts, f"read to lock {span} ms (2000 the limit), look {before}; 3 s later {look(held)}, the card's {ref_b}")

    stuck = boot(payload, flash, files=files_a, adapter=True, seconds=wait)
    busy_card(stuck)
    for _ in range(80):
        stuck.run(0.25)
        if state(stuck, S_CARD) == 0xFC:
            break
    first = state(stuck, S_CARD)
    stuck.run(5.0)
    add("busy_card_read_once_more_only", first == 0xFC and state(stuck, S_CARD) == 0xFC and stuck.u32(SD_INIT_LOCK) == 1
        and look(stuck) == ref_a and not stuck.m.asserts, f"card state {first:#x}, 5 s later {state(stuck, S_CARD):#x}, lock {stuck.u32(SD_INIT_LOCK)}")
    struck = card_struck(stuck)
    stuck.m.eject_card()
    stuck.run(0.5)
    stuck.m.insert_card(SDCard(MemoryMedium(card_image(files_b))))
    stuck.run(1.5)
    # busy at power-on: the start's own init locks out, the card is read once more after the start. The card gets ready when
    # the start arms that read (CARD_WAIT): the loading animation of the load from the flash may still cover the screen then.
    late = Dev(payload, flash, 0)
    late.m.adapter = True
    slow = SDCard(MemoryMedium(card_image(files_a)), never_ready=True)
    late.m.insert_card(slow)
    armed = []

    def arm(uc, access, address, size, value, user):
        if value >= 0x100 and not armed:
            armed.append((late.u32(SD_INIT_LOCK), value))
            slow.never_ready = False
    late.m.run_until(0.001)     # past bootcache.power_on: a kept run would skip the hook
    watch = late.m.uc.hook_add(unicorn.UC_HOOK_MEM_WRITE, arm, begin=late.a(STATE + S_CARD), end=late.a(STATE + S_CARD) + 3)
    for _ in range(300):
        late.run(0.1)
        if late.screen()["number"] == 1 and state(late, S_CARD) != 0xFFFFFFFF:
            break
    late.m.uc.hook_del(watch)
    at_start = armed[0] if armed else (late.u32(SD_INIT_LOCK), state(late, S_CARD))
    late.run(4.0)
    add("card_busy_at_start_read_after", at_start[0] == 1 and at_start[1] >= 0x100 and look(late) == ref_a and late.u32(SD_INIT_LOCK) == 0
        and not late.m.asserts, f"when the read again was armed lock {at_start[0]}, card state {at_start[1]:#x}; read after {look(late)}; started with it {ref_a}")
    add("stuck_card_swapped_reads",look(stuck) == ref_b and stuck.u32(SD_INIT_LOCK) == 0 and not stuck.m.asserts, f"other card {look(stuck)}; started with it {ref_b}")
    press(stuck, "exit", wait=0.6)     # SAVE TO FLASH? covers the top row
    add("stuck_card_symbol_struck", struck == (True, True) and card_struck(stuck) == (True, False) and not stuck.m.asserts,
        f"(symbol, stroke) locked out {struck}, the other card read {card_struck(stuck)}")

    # CMD8 lost while the card goes in: Korg drops CMD8's answer, and an SDHC card that missed it stays busy on ACMD41 for good
    # (SD spec 4.2.3.1; docs/messungen/2026-11-22-karte-cmd8-verloren.md). acmd41_round_hook starts over with CMD0 and CMD8, so the
    # card mounts in the same init: SD_INIT_LOCK is never set, at the start nor on a card put in later.
    lost_cmd8 = lambda files: SDCard(MemoryMedium(card_image(files)), faults=[{"kind": "no_response", "cmds": [8], "count": 1}])
    cold = Dev(payload, flash, 0)
    cold.m.adapter = True
    cold_card = lost_cmd8(files_a)
    cold.m.insert_card(cold_card)
    cold_lock = 0
    for _ in range(300):
        cold.run(0.1)
        cold_lock |= cold.u32(SD_INIT_LOCK)
        if cold.screen()["number"] == 1 and state(cold, S_CARD) == 0xFF:
            break
    cold.run(1.0)
    add("cmd8_lost_at_start_mounts", cold_card.faults[0].hits == 1 and not cold_lock and state(cold, S_CARD) == 0xFF
        and look(cold) == ref_a and not cold.m.asserts,
        f"CMD8 dropped {cold_card.faults[0].hits}x, lock seen {cold_lock}, card state {state(cold, S_CARD):#x}; {look(cold)}, started with it {ref_a}")

    hot = boot(payload, flash, files=files_a, adapter=True, seconds=wait)
    hot.m.eject_card()
    hot.run(0.5)
    hot_card = lost_cmd8(files_b)
    hot.m.insert_card(hot_card)
    hot_lock = 0
    for _ in range(30):
        hot.run(0.1)
        hot_lock |= hot.u32(SD_INIT_LOCK)
    add("cmd8_lost_on_insert_mounts", hot_card.faults[0].hits == 1 and not hot_lock and state(hot, S_CARD) == 0xFF
        and look(hot) == ref_b and not hot.m.asserts,
        f"CMD8 dropped {hot_card.faults[0].hits}x, lock seen {hot_lock}, card state {state(hot, S_CARD):#x} after 3 s; {look(hot)}, the card's {ref_b}")

    # One ACMD41 lost: Korg keeps the answer registers as the OCR anyway, so the next ACMD41 sends CMD55's R1 as its voltage window, and
    # a card that gets a window without its voltages goes inactive until it loses power (SD spec 4.2.3; the slot stays powered while the
    # device is off). acmd41_round_hook sets the OCR back to 0 after a failed round: the card mounts in the same init.
    lost_acmd41 = lambda files: SDCard(MemoryMedium(card_image(files)), faults=[{"kind": "no_response", "cmds": [41], "count": 1}])
    cold = Dev(payload, flash, 0)
    cold.m.adapter = True
    cold_card = lost_acmd41(files_a)
    cold.m.insert_card(cold_card)
    cold_lock = 0
    for _ in range(300):
        cold.run(0.1)
        cold_lock |= cold.u32(SD_INIT_LOCK)
        if cold.screen()["number"] == 1 and state(cold, S_CARD) == 0xFF:
            break
    cold.run(1.0)
    add("acmd41_lost_at_start_mounts", cold_card.faults[0].hits == 1 and not cold_card.inactive and not cold_lock
        and state(cold, S_CARD) == 0xFF and look(cold) == ref_a and not cold.m.asserts,
        f"ACMD41 dropped {cold_card.faults[0].hits}x, card inactive {cold_card.inactive}, lock seen {cold_lock}, card state {state(cold, S_CARD):#x}; "
        f"{look(cold)}, started with it {ref_a}")

    hot = boot(payload, flash, files=files_a, adapter=True, seconds=wait)
    hot.m.eject_card()
    hot.run(0.5)
    hot_card = lost_acmd41(files_b)
    hot.m.insert_card(hot_card)
    hot_lock = 0
    for _ in range(30):
        hot.run(0.1)
        hot_lock |= hot.u32(SD_INIT_LOCK)
    add("acmd41_lost_on_insert_mounts", hot_card.faults[0].hits == 1 and not hot_card.inactive and not hot_lock
        and state(hot, S_CARD) == 0xFF and look(hot) == ref_b and not hot.m.asserts,
        f"ACMD41 dropped {hot_card.faults[0].hits}x, card inactive {hot_card.inactive}, lock seen {hot_lock}, card state {state(hot, S_CARD):#x} "
        f"after 3 s; {look(hot)}, the card's {ref_b}")

    started = boot(payload, flash, files=files_a, adapter=True, seconds=wait)
    gen = state(started, S_GEN)
    started.m.uc.mem_write(STATE + S_LED_R, struct.pack("<I", 3))
    started.run(1.0)
    add("card_at_start_read_once", gen == 4 and state(started, S_LED_R) == 3 and not started.m.asserts, f"generation {gen}, a level set after the start {state(started, S_LED_R)}")
    return out


def early_look_cases(payload, flash=None):
    """The look (backlight colour, bottom LED colour) is set by the time the sample loader starts, not only after it ends: the menu arms and
    reads its settings from a hook on the loading command, before the loader. Compared with the same copy without that hook (the
    instruction put back), which arms behind the loader, and with the main screen's time, which must not get later."""
    if synthaddr.is_synth(payload):
        return synth_start_cases(payload, flash) + boot_light_cases(payload, flash)
    out = []

    def add(name, ok, detail):
        out.append({"id": f"menu:early_look_{name}", "ok": bool(ok), "detail": detail})

    files = {**CARD_FOLDER, SETTINGS_PATHS[0]: settings_file_v2(2, 3, look_word(1, (15, 7, 0), (5, 0, 0)))}
    late_payload = bytearray(payload)
    struct.pack_into("<I", late_payload, EARLY_SITE - IMAGE, 0xE3A03000)          # mov r3, #0, the instruction the hook replaced
    early = early_run(payload, flash, files)
    late = early_run(bytes(late_payload), flash, files)
    add("armed_before_the_loader", early.get("on") == 1 and early.get("screen") != 1 and late.get("on") != 1, f"at the loader's start: early copy armed {early.get('on')}, copy without the hook {late.get('on')}")
    add("look_applied_before_the_loader", early.get("led_eff") == 2 and tuple(early.get("led_v", b"")) == (255, 119, 0) and early.get("bl_pwm") == 1 and early.get("bl_on") == 0x08
        and early.get("pins", 0) & 0x38 in (0, 0x08) and late.get("led_eff") != 2, f"LED kind {early.get('led_eff')}, colour {tuple(early.get('led_v', b''))}, light pins {early.get('bl_on')}, PWM {early.get('bl_pwm')}; without the hook {late.get('led_eff')}")
    # The loader waits for the early hook (menu_arm_load and migrate_start read the card): 17.2 ms at the device pace on 2026-11-10, more
    # since then (the Patterns backup and the update guard read at power-on too). Both copies may differ by the hook's own time, measured
    # here from its entry to its return, plus 8 ms for the emulator's noise (the loader starts 4 to 5 ms after the hook in both copies; a
    # copy without the hook was 17.2 ms earlier on the main screen after the dead card change, 5.6 ms before it). The fixed 25 ms broke
    # once the hook took 22.8 ms (develop 15e90ad6, red: the main screen 27.4 ms later).
    # The main screen also comes in whole steps: #756 added well under 1 us to the start (the same 578 blocks of its code ran, only
    # moved) and the main screen with the hook came 10.0 ms later on red (1576.5 -> 1586.5 ms, without the hook 1557.5 both times).
    # So the main screen gets one such step of 10 ms on top.
    hook = early.get("hook_out_ms", 0) - early.get("hook_in_ms", 0)
    add("loader_starts_at_the_same_time", abs(early["loader_ms"] - late["loader_ms"]) < hook + 8, f"loader {early['loader_ms']:.1f} ms with the hook, {late['loader_ms']:.1f} ms without (the settings are read first now, not afterwards), the hook {hook:.1f} ms")
    add("main_screen_not_later", 0 < hook < 60 and early["main_ms"] <= late["main_ms"] + hook + 8 + 10 and not early["asserts"], f"main screen at {early['main_ms']:.1f} ms with the hook, {late['main_ms']:.1f} ms without, the hook {hook:.1f} ms")
    held = early_run(payload, flash, files, held=KILL)
    add("exit_held_stays_stock", held.get("on") != 1 and held.get("pins") == GPIO_PINS and not held["asserts"], f"armed {held.get('on'):#x}, light pins {held.get('pins'):#x}")
    return out + boot_light_cases(payload, flash)


BOOT_LIGHT_SITE = 0xC00289D8          # behind the firmware's first flash read in the start: the hook that sets the colour at power-on
BOOT_LIGHT_SYNTH = 0xC0025E48         # the same place on the blue (`cmp r0, r3`)
BOOT_SLOT = 250                       # *GLOBALS + 250, Global byte 250 (byte 246 of the block in the flash): 0x80 plus the pins of the colour
BOOT_FLASH = 0x2300F6                 # that byte in the flash
DRAW_IMAGE = 0xC003F650               # the firmware's picture function; its first call in the start draws the start image


def boot_light_run(payload, flash, files, held=0):
    """Boots on mains power and notes every change of the backlight pins and the time of the first picture (the start image).
    Returns (dev, pin changes [(ms, pins)], ms of the start image, pins at that moment). dev.image_shown is (first, last ms) the
    display shows a full picture (more than 2000 pixels lit) in the first 0.5 s, in 2 ms steps: the start image."""
    draw = synthaddr.tr(DRAW_IMAGE) if synthaddr.is_synth(payload) else DRAW_IMAGE
    dev = Dev(payload, flash, held)
    dev.m.adapter = True
    dev.m.insert_card(SDCard(MemoryMedium(card_image(files))))
    watch_pins(dev)
    seen = {}

    def at_draw(uc, address, size, user):
        if "ms" not in seen:
            seen.update(ms=dev.m.time_ns / 1e6, pins=pins(dev))
    dev.m.uc.hook_add(unicorn.UC_HOOK_CODE, at_draw, begin=draw, end=draw)
    dev.m.uc.ctl_flush_tb()
    shown = []
    for step in range(1, 251):
        dev.m.run_until(step * 0.002)
        if sum(bin(b).count("1") for row in dev.m.fb for b in row) > 2000:
            shown.append(step * 2)
        elif shown:
            break
    dev.image_shown = (shown[0], shown[-1]) if shown else None
    dev.m.run_until(1.2)
    return dev, [(round(t / 1e6, 2), v) for t, v in dev.pin_log], seen.get("ms"), seen.get("pins")


def after_white(changes):
    """The pin changes behind the first time all three pins were on."""
    first = next((i for i, (_, v) in enumerate(changes) if v == GPIO_PINS), len(changes))
    return changes[first + 1:]


def boot_light_cases(payload, flash=None):
    """The backlight colour at power-on: the colour the settings file holds goes into Global byte 250 when the menu reads it, the
    firmware saves the Globals at switch-off, and the next start sets the pins of that colour before the start image is drawn, then
    keeps them through the firmware's own light calls until the menu is armed. EXIT at power-on stays stock white, a card without a
    settings file goes back to white once the menu is armed, WRITE of another colour updates the byte."""
    import last_pattern_cases
    synth = synthaddr.is_synth(payload)
    site, word = (BOOT_LIGHT_SYNTH, 0xE1500003) if synth else (BOOT_LIGHT_SITE, 0xE3500F49)
    if struct.unpack_from("<I", payload, site - IMAGE)[0] == word:
        return []
    out = []

    def add(name, ok, detail):
        out.append({"id": f"menu:boot_light_{name}", "ok": bool(ok), "detail": detail})

    red = {**CARD_FOLDER, SETTINGS_PATHS[0]: settings_file_v2(2, 3, look_word(0, (0, 0, 0), (15, 0, 0)))}
    dev = boot(payload, flash, files=red)
    globals_at = dev.u32(synthaddr.tr(POWER_SAVE_OBJECT) if synth else POWER_SAVE_OBJECT)
    slot = dev.read(globals_at + BOOT_SLOT, 1)[0] if globals_at else None
    kept = last_pattern_cases.switch_off(dev)
    add("kept_at_switch_off", slot == 0x88 and kept is not None and kept[BOOT_FLASH] == 0x88,
        f"Global byte 250 after the settings {slot}, in the flash after switch-off {kept[BOOT_FLASH] if kept else 'no switch-off'}")
    if kept is None:
        return out
    dev, changes, image_ms, image_pins = boot_light_run(payload, kept, red)
    white = after_white(changes)                # the firmware lights red, green, blue one after the other at about 52 ms
    first_red = next((t for t, v in white if v == 0x08), None)
    # Korg's blue draws its start image before the flash answers, so the colour comes while it is shown; with the splash editor
    # the image comes from the editor's start hook behind the flash read, as on the red, so the colour comes first there too
    if synth and not has_start_hook(payload):
        shown = dev.image_shown
        add("colour_while_the_start_image", shown is not None and first_red is not None and shown[0] <= first_red < shown[1],
            f"red from {first_red} ms, start image drawn at {image_ms} ms, on the display from {shown and shown[0]} to {shown and shown[1]} ms, changes {changes[:6]}")
    else:
        add("colour_before_the_start_image", image_ms is not None and image_pins == 0x08 and first_red is not None and first_red < image_ms,
            f"red from {first_red} ms, start image at {image_ms} ms with pins {image_pins}, changes {changes[:6]}")
    add("colour_until_armed", first_red is not None and all(v == 0x08 for t, v in white if t >= first_red) and pins(dev) == 0x08 and state(dev, S_ON) == 1
        and not dev.m.asserts, f"pin changes after the white {white[:6]}, pins now {pins(dev):#x}")
    held, changes, image_ms, image_pins = boot_light_run(payload, kept, red, held=KILL)
    add("exit_held_stays_white", image_pins == GPIO_PINS and after_white(changes) == [] and pins(held) == GPIO_PINS and state(held, S_ON) != 1,
        f"start image pins {image_pins}, changes {changes[:6]}, pins now {pins(held):#x}")
    bare, changes, image_ms, image_pins = boot_light_run(payload, kept, CARD_FOLDER)
    lit = (0x08 in [v for _, v in after_white(changes)]) if synth else image_pins == 0x08
    add("no_settings_file_back_to_white", lit and pins(bare) == GPIO_PINS and state(bare, S_ON) == 1,
        f"start image pins {image_pins}, changes after the white {after_white(changes)[:4]}, pins once armed {pins(bare):#x}")
    dev = boot(payload, kept, files=red, adapter=True)
    set_look(dev, backlight=(0, 15, 0))
    before = dev.read(globals_at + BOOT_SLOT, 1)[0]
    press(dev, "write", wait=0.6)
    after = dev.read(globals_at + BOOT_SLOT, 1)[0]
    add("write_updates_the_byte", before == 0x88 and after == 0x90 and state(dev, S_STATUS) == 1,
        f"Global byte 250 after the change {before:#x}, after WRITE {after:#x}, status {state(dev, S_STATUS)}")
    # Device report 30.10.: HUE 15, SAT 13, BRIGHT 14 (stored 14, 13, 2) and DISPLAY INVERT on kept the start white, because all three
    # levels are above 0. The start only has on and off per channel: a channel stays on when it is at least half of the strongest.
    set_look(dev, backlight=(0, 0, 0))
    goto_page(dev, PAGE_BL_R)
    dev.turn(15, wait=0.25)
    goto_page(dev, PAGE_BL_G)
    dev.turn(-2, wait=0.25)
    goto_page(dev, PAGE_BL_B)
    dev.turn(-1, wait=0.25)
    levels = [state(dev, S_BL_R + 4 * k) for k in range(3)]
    press(dev, "write", wait=0.6)
    after = dev.read(globals_at + BOOT_SLOT, 1)[0]
    add("hsv_15_13_14_byte", levels == [14, 13, 2] and after == 0x98 and state(dev, S_BL_ON) == 0x38 and state(dev, S_STATUS) == 1,
        f"HUE 15, SAT 13, BRIGHT 14 stores {levels}, Global byte 250 after WRITE {after:#x} (red and green), pins of the menu {state(dev, S_BL_ON):#x}")
    rule = []
    for colour, want in (((15, 7, 0), 0x88), ((15, 8, 0), 0x98), ((8, 8, 8), 0xB8), ((0, 0, 1), 0xA0), ((15, 1, 14), 0xA8), ((1, 15, 1), 0x90)):
        set_look(dev, backlight=colour)
        press(dev, "write", wait=0.6)
        rule.append((colour, dev.read(globals_at + BOOT_SLOT, 1)[0], want))
    add("pins_follow_the_strongest", all(got == want for _, got, want in rule), f"colour, byte, wanted: {[(c, hex(g), hex(w)) for c, g, w in rule]}")
    his = {**CARD_FOLDER, SETTINGS_PATHS[0]: settings_file_v2(2, 3, look_word(0, (0, 0, 0), (14, 13, 2), invert=1))}
    mine = boot(payload, kept, files=his)
    kept_his = last_pattern_cases.switch_off(mine)
    if kept_his is None:
        add("his_colour_starts_yellow", False, "no switch-off")
        return out
    mine, changes, image_ms, image_pins = boot_light_run(payload, kept_his, his)
    lit = [v for t, v in after_white(changes) if v]
    first = image_pins if not synth else (lit[0] if lit else None)
    add("his_colour_starts_yellow", kept_his[BOOT_FLASH] == 0x98 and first == 0x18,
        f"flash byte {kept_his[BOOT_FLASH]:#x} after the settings 14, 13, 2 with INVERT on, start image pins {image_pins}, first lit pins {first}, changes {changes[:6]}")
    # Device 30.10.: the flash still holds 0xB8 from the build before the pin rule. The first start is white (the card cannot be read
    # before the start image), the menu then rewrites the byte, the next switch-off saves it and the start after that is yellow.
    old = bytearray(kept_his)
    old[BOOT_FLASH] = 0xB8
    stale, changes, image_ms, first_pins = boot_light_run(payload, bytes(old), his)
    stale_lit = [v for t, v in after_white(changes) if v]
    stale_first = first_pins if not synth else (stale_lit[0] if stale_lit else None)
    again = boot(payload, bytes(old), files=his)
    healed = last_pattern_cases.switch_off(again)
    byte_now = healed[BOOT_FLASH] if healed else None
    # the blue reads its first lit pins only after the white phase (see first above), so only the Sampler builds show the stale white
    add("old_byte_heals_after_one_switch_off", (synth or stale_first == 0x38) and byte_now == 0x98,
        f"flash byte 0xb8 starts with pins {stale_first}, after one switch-off the flash holds {byte_now}")
    return out


def synth_start_cases(payload, flash=None):
    """Settings and startup ordering at the native Synth user-data continuation."""
    files = {**CARD_FOLDER, SETTINGS_PATHS[0]: settings_file_v2(2, 3, look_word(1, (15, 7, 0), (5, 0, 0)))}
    observed = []
    for held in (0, KILL):
        dev = Dev(payload, flash, held)
        dev.m.adapter = True
        dev.m.insert_card(early_card(payload, files))
        seen = {}

        def record(uc, address, size, user):
            seen[user] = dict(on=state(dev, S_ON), led=state(dev, S_LED_EFF),
                colour=tuple(dev.read(STATE + S_LED_V, 3)), pwm=state(dev, S_BL_PWM),
                screen=dev.m.screen(), ms=round(dev.m.time_ns / 1e6, 3))

        for address, label in ((0xC0028170, 'before'), (0xC0028174, 'native')):
            dev.m.uc.hook_add(unicorn.UC_HOOK_CODE, record, user_data=label, begin=address, end=address)
        dev.run(1.2)
        observed.append((dev, seen))
    dev, normal = observed[0]
    killed, bypass = observed[1]
    before, native = normal.get('before', {}), normal.get('native', {})
    return [
        dict(id='menu:synth_start_after_user_data', ok=before.get('on') != 1 and native.get('on') == 1,
             detail=normal),
        dict(id='menu:synth_start_settings', ok=native.get('led') == 2 and native.get('colour') == (255,119,0) and native.get('pwm') == 1,
             detail=native),
        dict(id='menu:synth_start_before_main', ok=native.get('screen') != 1 and dev.m.screen() == 1,
             detail=dict(at_hook=native.get('screen'), final=dev.m.screen())),
        dict(id='menu:synth_start_exit', ok=bypass.get('native', {}).get('on') != 1 and state(killed, S_ON) != 1 and killed.m.screen() == 1,
             detail=bypass),
        dict(id='menu:synth_start_native_once', ok=all(not d.m.asserts and len(d.m.dsp_uploads) == 1 for d, _ in observed),
             detail=[dict(asserts=d.m.asserts, dsp_uploads=len(d.m.dsp_uploads)) for d, _ in observed]),
    ]


FLASH_SET_A, FLASH_SET_B = 0x7FD000, 0x7FE000   # the two sectors of the settings in the flash (menu_flash_save), odd generations in A


def flash_record(image, at):
    """The settings copy in a flash image at `at` -> (generation, record) when it is whole (tag and CRC as menu_flash_check), else None."""
    raw = bytes(image[at:at + 0x120])
    if raw[:4] != b"GSET" or raw[4] & 0x1F not in (3, 4, 5, 6, 7):
        return None
    size = 24 + 4 * ((raw[6] & 0x7F if raw[4] & 0x1F >= 6 else raw[6]) | (raw[7] << 8 if raw[4] == 3 else 0))
    if size > 24 + 4 * 64:
        return None
    word, crc = struct.unpack_from("<II", raw, size)
    if word >> 16 != 0x4C46 or zlib.crc32(raw[:size + 4]) & 0xFFFFFFFF != crc:
        return None
    return word & 0xFFFF, raw[:size]


def changed_sectors(before, after):
    """The 4 KiB sectors of the flash whose bytes differ."""
    return [hex(at) for at in range(0, len(before), 0x1000) if before[at:at + 0x1000] != after[at:at + 0x1000]]


def flash_settings_cases(payload, flash=None):
    """The BLECH settings in the flash, their main store (menu_flash_read, menu_flash_save, autosave_leave in
    tools/patch/script_menu.s): a change goes to the flash when the BLECH screen is left (AUTO SAVE, the default) or by
    WRITE, with a card in after the card's file (1.4.7), and the next start without a card reads it;
    a card with a settings file wins at the start; after a start with a card, a card put in for the pulled one (or the first after a start without one) applies its
    settings at once and asks "SAVE TO FLASH?" (MENU writes them, EXIT keeps them in RAM only), pulled without saving the flash
    copy runs again;
    CUSTOMIZATION has no row SAVE TO FLASH; a torn copy falls back to the other one. The flash is only ever erased and written in the
    two sectors FLASH_SET_A and FLASH_SET_B."""
    out = []

    def add(name, ok, detail):
        out.append({"id": f"menu:flash_settings_{name}", "ok": bool(ok), "detail": detail})

    wait = 10.0 if synthaddr.is_synth(payload) else 1.2
    ours = [(FLASH_SET_A, 0x1000), (FLASH_SET_B, 0x1000)]

    def watch(dev):
        """Every erase from now on as (sector, size, ms)."""
        erased, fl = [], dev.m.flash
        plain = fl.erase

        def erase(size):
            erased.append((fl.addr & ~(size - 1), size, round(dev.m.time_ns / 1e6)))
            plain(size)
        fl.erase = erase
        return erased

    def start(image, files=None):
        """A device started from this flash, with a card holding `files` or without a card (None)."""
        return boot(payload, bytes(image), files=files, adapter=True, card=files is not None, seconds=wait)

    def switches(dev):
        return state(dev, S_TM), state(dev, S_NA)

    def flags(image, at):
        rec = flash_record(image, at)
        return None if rec is None else (rec[0], struct.unpack_from("<I", rec[1], 12)[0])

    # 1. no card: TAP MOTION OFF on its page stays out of the flash while the BLECH screen is open; leaving it writes it, once, into
    # sector A (generation 1)
    dev = boot(payload, flash, adapter=True, card=False, seconds=wait)
    blank = bytes(dev.m.flash.mem)
    erased = watch(dev)
    goto_group(dev, GROUP_FEATURES, FEAT_TM)
    dev.turn(-1, wait=0)
    dev.run(3.0)
    in_menu = list(erased)
    leave_to_main(dev)
    first = bytes(dev.m.flash.mem)
    dev.run(3.0)
    settled = bytes(dev.m.flash.mem)
    got = flags(first, FLASH_SET_A)
    add("change_written_on_leave", in_menu == [] and switches(dev) == (0, 1) and got is not None and got[0] == 1 and got[1] & TM_OFF_BIT
        and flags(first, FLASH_SET_B) is None and changed_sectors(blank, first) == [hex(FLASH_SET_A)] and settled == first
        and [e[:2] for e in erased] == ours[:1] and not dev.m.asserts,
        f"erases while in the menu {in_menu}; switches {switches(dev)}, copy A {got}, B {flags(first, FLASH_SET_B)}, sectors changed "
        f"{changed_sectors(blank, first)}, erases {erased}")

    # 2. the next start without a card reads it; a second change goes to sector B (generation 2), A stays
    again = start(first)
    kept = switches(again), again.u32(TM_SETTING)
    erased = watch(again)
    goto_group(again, GROUP_FEATURES, FEAT_NA)
    again.turn(-1, wait=0.3)
    leave_to_main(again)
    second = bytes(again.m.flash.mem)
    third = start(second)
    add("restart_reads_flash", kept == ((0, 1), 0) and switches(third) == (0, 0) and flags(second, FLASH_SET_B) is not None and flags(second, FLASH_SET_B)[0] == 2
        and second[FLASH_SET_A:FLASH_SET_A + 0x1000] == first[FLASH_SET_A:FLASH_SET_A + 0x1000] and [e[:2] for e in erased] == ours[1:]
        and not again.m.asserts and not third.m.asserts,
        f"start after the first change {kept}, after the second {switches(third)}, copy B {flags(second, FLASH_SET_B)}, erases {erased}")

    # 3. a torn copy B (one byte of its record flipped): the start takes A, the older whole one
    torn = bytearray(second)
    torn[FLASH_SET_B + 12] ^= 0x10
    fallback = start(torn)
    erased_blank = bytearray(second)
    erased_blank[FLASH_SET_A:FLASH_SET_B + 0x1000] = b"\xff" * 0x2000
    nothing = start(erased_blank)
    add("torn_copy_falls_back", switches(fallback) == (0, 1) and switches(nothing) == (1, 1) and not fallback.m.asserts and not nothing.m.asserts,
        f"B torn {switches(fallback)}, both erased {switches(nothing)}")

    # 4. a card with a settings file wins at the start and the flash stays as it is; WRITE goes to the card and to the flash, the
    # main store (generation 3 in A, nothing else)
    card_file = settings_file_v2(7, 0x1, look_word(1, (15, 7, 0)))
    files = {**CARD_FOLDER, SETTINGS_PATHS[0]: card_file}
    carded = start(second, files)
    erased = watch(carded)
    on_card = switches(carded), state(carded, 0x114) >> 16 & 1
    at_start = bytes(carded.m.flash.mem) == second
    goto_group(carded, GROUP_FEATURES, FEAT_TM)
    carded.turn(-1, wait=0.3)
    press(carded, "write", wait=0.6)
    carded.run(3.0)
    written = read_settings(carded.m.mmc.card.medium.data)
    took = flags(bytes(carded.m.flash.mem), FLASH_SET_A)
    plain = start(second, CARD_FOLDER)
    add("card_wins", on_card == ((1, 1), 1) and at_start and any(gen == 8 and fl & TM_OFF_BIT for gen, fl in written.values())
        and took is not None and took[0] == 3 and took[1] & TM_OFF_BIT and not took[1] & NA_OFF_BIT and [e[:2] for e in erased] == ours[:1]
        and switches(plain) == (0, 0) and not carded.m.asserts,
        f"card start {on_card[0]} hold {on_card[1]}, flash {'unchanged' if at_start else 'written'} at the start, erases {erased}, card files {written}, "
        f"copy A after WRITE {took}, card without a file {switches(plain)}")

    def lcd(dev):
        return bytes(b for row in dev.m.fb for b in row)

    def asked(dev):
        return state(dev, 0x114) >> 17 & 1

    def held_bit(dev):
        return state(dev, 0x114) >> 16 & 1

    def title_px(dev):
        """Lit pixels of the question's first two lines (CARD SETTINGS at y 2, SAVE TO FLASH? at y 20) on the display."""
        fb = lcd(dev)
        return sum((fb[(y // 8) * 128 + x] >> (y % 8)) & 1 for y in list(range(2, 9)) + list(range(20, 27)) for x in range(4, 90))

    def put_in(dev, card_files):
        before = lcd(dev)
        dev.m.insert_card(SDCard(MemoryMedium(card_image(card_files))))
        dev.run(1.0)
        return before

    def swap(dev, card_files):
        """Pull the card the device started with (its settings go back to the flash's), then put in one with `card_files`."""
        dev.m.eject_card()
        dev.run(1.0)
        return switches(dev), put_in(dev, card_files)

    # 5. swap after a start with a card: pulled, the flash's settings run again; another card put in: its settings run at once and the
    # display asks "SAVE TO FLASH?"; EXIT keeps them for now and the flash stays; pulled, the copy in the flash runs again; a change
    # after that goes to the flash
    sw = start(second, files)
    erased = watch(sw)
    first_pull, before = swap(sw, files)
    q = switches(sw), asked(sw), held_bit(sw), title_px(sw), lcd(sw) != before
    on_q = lcd(sw)
    press(sw, "exit", wait=0.6)
    ex = switches(sw), asked(sw), held_bit(sw), lcd(sw) != on_q
    kept_flash = bytes(sw.m.flash.mem) == second and not erased
    sw.m.eject_card()
    sw.run(1.0)
    pulled = switches(sw), held_bit(sw)
    goto_group(sw, GROUP_FEATURES, FEAT_TM)
    sw.turn(1, wait=0.3)
    leave_to_main(sw)
    later = flags(bytes(sw.m.flash.mem), FLASH_SET_A)
    add("hot_swap_asks_exit_keeps_ram", first_pull == (0, 0) and q[:3] == ((1, 1), 1, 1) and q[3] > 20 and q[4] and ex[:3] == ((1, 1), 0, 1) and ex[3]
        and kept_flash and pulled == ((0, 0), 0) and later is not None and later[0] == 3 and not later[1] & TM_OFF_BIT and not sw.m.asserts,
        f"first card pulled {first_pull}; card in: switches {q[0]} ask {q[1]} hold {q[2]}, {q[3]} pixels of the question, display changed {q[4]}; "
        f"after EXIT {ex}; flash {'unchanged' if kept_flash else 'written'} while the card was in (erases {erased}); pulled {pulled}; "
        f"a change after it: copy A {later}")

    # 6. MENU on the question writes the card's settings to the flash (generation 3 in A); pulled, they stay; the next start without a card has them
    yes = start(second, files)
    erased = watch(yes)
    swap(yes, files)
    shown = asked(yes)
    press(yes, "menu", wait=0.6)
    after_menu = asked(yes), held_bit(yes)
    saved_yes = bytes(yes.m.flash.mem)
    yes.m.eject_card()
    yes.run(1.0)
    stayed = switches(yes), bytes(yes.m.flash.mem) == saved_yes
    next_start = start(saved_yes)
    took_yes = flags(saved_yes, FLASH_SET_A)
    add("hot_swap_menu_saves", shown == 1 and after_menu == (0, 0) and took_yes is not None and took_yes[0] == 3 and not took_yes[1] & (TM_OFF_BIT | NA_OFF_BIT)
        and changed_sectors(second, saved_yes) == [hex(FLASH_SET_A)] and stayed == ((1, 1), True) and switches(next_start) == (1, 1) and not yes.m.asserts,
        f"asked {shown}, after MENU ask/hold {after_menu}, copy A {took_yes}, erases {erased}; pulled {stayed}; next start {switches(next_start)}")

    # 7. a card at the start wins without a question; pulled, the copy in the flash runs again and the flash is not touched
    boot_card = start(second, files)
    erased = watch(boot_card)
    at_start = switches(boot_card), asked(boot_card), held_bit(boot_card)
    boot_card.m.eject_card()
    boot_card.run(1.0)
    add("start_card_pulled_reverts", at_start == ((1, 1), 0, 1) and switches(boot_card) == (0, 0) and held_bit(boot_card) == 0
        and bytes(boot_card.m.flash.mem) == second and not erased and not boot_card.m.asserts,
        f"start with the card {at_start}, pulled {switches(boot_card)} hold {held_bit(boot_card)}, erases {erased}")

    # 8. a card put in whose settings are what the flash holds: no question, nothing held, nothing written
    same_files = {**CARD_FOLDER, SETTINGS_PATHS[0]: flash_record(second, FLASH_SET_B)[1]}
    same = start(second, files)
    erased = watch(same)
    swap(same, same_files)
    add("same_settings_no_question", switches(same) == (0, 0) and asked(same) == 0 and held_bit(same) == 0 and not erased and not same.m.asserts,
        f"switches {switches(same)}, ask {asked(same)}, hold {held_bit(same)}, erases {erased}")

    # 9. started without a card: a change goes to the flash; the first card put in is read as a swapped one (#725) and asks
    # "SAVE TO FLASH?", the flash already holds what ran without the card so nothing more is written, and the card stays untouched
    bare = start(second)
    erased = watch(bare)
    goto_group(bare, GROUP_FEATURES, FEAT_TM)
    bare.turn(1, wait=0.3)
    leave_to_main(bare)
    bare_rec = flags(bytes(bare.m.flash.mem), FLASH_SET_A)
    first_card = SDCard(MemoryMedium(card_image(files)))
    untouched = bytes(first_card.medium.data)
    bare.m.insert_card(first_card)
    bare.run(1.0)
    read = switches(bare), asked(bare), held_bit(bare)
    press(bare, "exit", wait=0.6)
    kept = asked(bare), held_bit(bare)
    card_same = bytes(bare.m.mmc.card.medium.data) == untouched
    add("cardless_start_reads_first_card", bare_rec is not None and bare_rec[0] == 3 and not bare_rec[1] & TM_OFF_BIT
        and read == ((1, 1), 1, 1) and kept == (0, 1) and card_same and [e[:2] for e in erased] == [ours[0]] and not bare.m.asserts,
        f"a change: copy A {bare_rec}; card put in: switches/ask/hold {read}; after EXIT ask/hold {kept}; card "
        f"{'untouched' if card_same else 'written'}; erases {erased}")

    # 12. MENU on the question while the flash write does not land (programs lost, or the write reports a failure): the card pulled
    # right after keeps its settings and the write is tried again (device 15.11.: blue card saved, pulled, yellow again)
    def lose_programs(dev):
        """Page programs into the two settings sectors leave the flash as it is while the returned switch is on."""
        fl, plain, on = dev.m.flash, dev.m.flash.byte, [True]

        def byte(b, now=0):
            at = fl.addr
            lost = on[0] and fl.cmd == 0x02 and len(fl.buf) >= 3 and FLASH_SET_A <= at < FLASH_SET_B + 0x1000
            keep = fl.mem[at]
            r = plain(b, now)
            if lost:
                fl.mem[at] = keep
            return r
        fl.byte = byte
        return on

    def fail_writes(dev):
        """The firmware's flash write returns 0 for the settings sectors while the returned switch is on."""
        on = [True]
        entry = 0xC0026E24 if synthaddr.is_synth(payload) else 0xC0029AB8
        A = arm_const

        def hook(uc, address, size, user):
            if on[0] and FLASH_SET_A <= uc.reg_read(A.UC_ARM_REG_R1) < FLASH_SET_B + 0x1000:
                uc.reg_write(A.UC_ARM_REG_R0, 0)
                uc.reg_write(A.UC_ARM_REG_PC, uc.reg_read(A.UC_ARM_REG_LR))
        dev.m.uc.hook_add(UC_HOOK_CODE, hook, begin=entry, end=entry)
        return on

    for name, spoil in (("lost", lose_programs), ("failed", fail_writes)):
        lost = start(second, files)
        swap(lost, files)
        on = spoil(lost)
        press(lost, "menu", wait=0.6)
        on[0] = False
        lost.m.eject_card()
        lost.run(1.0)
        pulled = switches(lost)
        lost.run(3.0)
        rec = flags(bytes(lost.m.flash.mem), FLASH_SET_A)
        restart = start(bytes(lost.m.flash.mem))
        add(f"menu_write_{name}_is_tried_again", pulled == (1, 1) and rec is not None and not rec[1] & (TM_OFF_BIT | NA_OFF_BIT)
            and switches(restart) == (1, 1) and not lost.m.asserts and not restart.m.asserts,
            f"pulled right after MENU {pulled}, copy A 3 s later {rec}, next start without a card {switches(restart)}")

    # 10. CUSTOMIZATION has no row SAVE TO FLASH (Pascal 14.11.): the flash takes the settings by itself without a card, by WRITE
    # without a card or by MENU on the question of a swapped card; after a start with a card going through the rows writes nothing
    take = start(second, files)
    erased = watch(take)
    goto_group(take, GROUP_CUSTOM, 0)
    rows = counter(take)
    titles = []
    for row in range(rows[1] if rows else 0):
        goto_group(take, GROUP_CUSTOM, row)
        titles.append(texts_of(take)[0])
    add("no_save_to_flash_row", rows is not None and titles and "SAVE TO FLASH" not in titles and erased == []
        and bytes(take.m.flash.mem) == second and not take.m.asserts, f"rows {rows}, titles {titles}, erases {erased}")

    # 11. AUTO SAVE OFF without a card: leaving writes nothing, as with a card; WRITE still goes to the flash
    off = start(second)
    erased = watch(off)
    off.m.uc.mem_write(STATE + S_AS, struct.pack("<I", 0))
    goto_group(off, GROUP_FEATURES, FEAT_TM)
    off.turn(1, wait=0.3)
    leave_to_main(off)
    left = list(erased)
    goto_group(off, GROUP_FEATURES, FEAT_TM)
    press(off, "write", wait=0.6)
    off_a = flags(bytes(off.m.flash.mem), FLASH_SET_A)
    add("auto_save_off_waits_for_write", left == [] and [e[:2] for e in erased] == ours[:1] and off_a is not None and off_a[0] == 3
        and not off_a[1] & TM_OFF_BIT and not off.m.asserts, f"erases on leaving {left}, after WRITE {erased}, copy A {off_a}")
    # 13. the flash is the main store with a card in as well (1.4.7): started with a card, a change goes to the card and, on leaving
    # the BLECH screen, to the flash; the next start without a card has it
    def card_change(dev):
        """TAP MOTION OFF on its page, then back to the main screen (AUTO SAVE)."""
        goto_group(dev, GROUP_FEATURES, FEAT_TM)
        dev.turn(-1, wait=0.3)
        leave_to_main(dev)
        dev.run(1.0)

    main = start(second, files)
    erased = watch(main)
    card_change(main)
    main_flash = bytes(main.m.flash.mem)
    main_rec = flags(main_flash, FLASH_SET_A)
    main_card = read_settings(main.m.mmc.card.medium.data)
    cardless = start(main_flash)
    add("card_change_reaches_flash", switches(main) == (0, 1) and main_rec is not None and main_rec[0] == 3 and main_rec[1] & TM_OFF_BIT
        and not main_rec[1] & NA_OFF_BIT and any(gen == 8 and fl & TM_OFF_BIT for gen, fl in main_card.values())
        and [e[:2] for e in erased] == ours[:1] and switches(cardless) == (0, 1) and not main.m.asserts and not cardless.m.asserts,
        f"after the change {switches(main)}, copy A {main_rec}, card files {main_card}, erases {erased}; next start without a card {switches(cardless)}")

    # 14. after that change, a card with other settings put in: they run at once and the display asks; EXIT keeps the change in the
    # flash (the next start without a card has it), MENU writes the card's settings over it (generation 4 in B)
    for answer in ("exit", "menu"):
        other = start(second, files)
        card_change(other)
        changed = bytes(other.m.flash.mem)
        erased = watch(other)
        pulled, _ = swap(other, files)
        q = switches(other), asked(other), held_bit(other)
        press(other, answer, wait=0.6)
        other.run(1.0)
        after = switches(other), asked(other)
        left = bytes(other.m.flash.mem)
        recs = flags(left, FLASH_SET_A), flags(left, FLASH_SET_B)
        restart = start(left)
        if answer == "exit":
            ok = left == changed and not erased and switches(restart) == (0, 1)
        else:
            ok = (recs[0] is not None and recs[0][0] == 3 and recs[0][1] & TM_OFF_BIT and recs[1] is not None and recs[1][0] == 4
                  and not recs[1][1] & (TM_OFF_BIT | NA_OFF_BIT) and [e[:2] for e in erased] == ours[1:] and switches(restart) == (1, 1))
        add(f"card_swap_after_change_{answer}", pulled == (0, 1) and q == ((1, 1), 1, 1) and after == ((1, 1), 0) and ok
            and not other.m.asserts and not restart.m.asserts,
            f"pulled {pulled}; card in: switches/ask/hold {q}; after {answer.upper()} {after}; copies A/B {recs}, erases {erased}; "
            f"next start without a card {switches(restart)}")

    # 15. the card only stale (device 18.11.): a start with the card and a change (card and flash in step), a start without a card
    # where PAD COLOR changes into the flash; the next start with that card takes the flash's colour, as the card holds the card
    # generation the flash's copy was written with; the next save brings the card up to date
    def boot_with(image, card_bytes):
        dev = Dev(payload, bytes(image), 0)
        dev.m.adapter = True
        dev.m.insert_card(SDCard(MemoryMedium(bytearray(card_bytes))))
        dev.run(wait)
        return dev

    def pad_colour(dev):
        goto_group(dev, GROUP_PADS, 0)
        return texts_of(dev)[1]

    synced = start(second, files)
    card_change(synced)
    synced_card = bytes(synced.m.mmc.card.medium.data)
    later = start(bytes(synced.m.flash.mem))
    was = pad_colour(later)
    later.turn(1, wait=0.4)
    chosen = texts_of(later)[1]
    leave_to_main(later)
    later.run(1.0)
    back = boot_with(bytes(later.m.flash.mem), synced_card)
    shown = pad_colour(back), switches(back), held_bit(back)
    back.turn(1, wait=0.4)
    next_colour = texts_of(back)[1]
    leave_to_main(back)
    back.run(1.0)
    caught_up = read_settings_look(back.m.mmc.card.medium.data)
    newest = max(caught_up.values(), key=lambda v: v[0]) if caught_up else None
    again = boot_with(bytes(back.m.flash.mem), bytes(back.m.mmc.card.medium.data))
    add("stale_card_takes_the_flash", chosen != was and shown == (chosen, (0, 1), 0) and newest is not None and newest[0] == 9
        and pad_colour(again) == next_colour and not later.m.asserts and not back.m.asserts and not again.m.asserts,
        f"a start without the card: PAD COLOR {was} -> {chosen}; start with "
        f"the card: colour/switches/hold {shown}; a change to {next_colour}: card files {caught_up}; next start {pad_colour(again)}")
    return out


MX_FLAGS2 = STATE - 0x15               # byte 7 of a version 4 settings file in RAM (script_menu.s:MX_FLAGS2), 0 without one
FLAGS2_KNOWN = 0xFF                     # bit 0 LOAD METER, bit 1 IDLE POWER SAVE off, bits 2 and 3 GLIDE CHAIN and GLIDE SWITCH, bit 4 BATTERY % off, bits 5 to 7 TUBE (0 OFF, 1 to 7 TUBE DRIVE)
FLAGS2_TUBE_1 = 0x20                    # TUBE ON at TUBE DRIVE 1
M_TUBE_ASYM = 0x1C7                     # TUBE ASYM 0 to 7 xor 4 (its default) in RAM (script_menu.s), as bits 5 to 7 of byte 4 of a version 5 settings file


def settings_file_v4(generation, flags, look, flags2, extras=0, trusted=(), bad_crc=False, version=4):
    """A version 4 settings file: version 3 with byte 7 as the second flag byte, the checksum count in byte 6 alone. `version` is its
    byte 4: 5 | TUBE ASYM << 5 makes a version 5 file."""
    head = struct.pack("<IBBBBIII", 0x54455347, version, extras, len(trusted), flags2, generation, flags, look) + struct.pack(f"<{len(trusted)}I", *trusted)
    return head + struct.pack("<I", (zlib.crc32(head) & 0xFFFFFFFF) ^ (1 if bad_crc else 0))


def settings_raw(image):
    """Every settings file on a card image as {"a" or "b": bytes}, valid or not."""
    volume = fat32.Volume(bytes(image))
    out = {}
    for path in SETTINGS_PATHS:
        try:
            out[path.rsplit(".", 2)[1]] = volume.read(path)
        except fat32.FatError:
            pass
    volume.close()
    return out


def flash_with(image, record, generation):
    """A flash image with `record` (a whole settings file, its CRC included) as the copy of `generation` (odd in FLASH_SET_A, even in FLASH_SET_B), tag and CRC behind it."""
    out = bytearray(image)
    at = FLASH_SET_A if generation & 1 else FLASH_SET_B
    word = struct.pack("<I", 0x4C46 << 16 | generation)
    whole = record + word
    out[at:at + 0x1000] = b"\xff" * 0x1000
    out[at:at + len(whole) + 4] = whole + struct.pack("<I", zlib.crc32(whole) & 0xFFFFFFFF)
    return bytes(out)


def settings_v4_cases(payload, flash=None):
    """Settings version 4 (script_menu.s): byte 7 is the second flag byte (FLAGS2_*), the plugin count byte 6 alone. A version 3 file
    and a version 3 copy in the flash are read with byte 7 at 0 and written again as version 3; a version 4 file brings its bits
    (reserved ones dropped) and up to 64 checksums; WRITE keeps them as version 4 and falls back to version 3 when they are cleared;
    a version 4 copy in the flash is read without a card; a version 3 file whose byte 7 is not 0 (a count past 64) stays refused.
    Version 5 (TUBE ASYM in bits 5 to 7 of byte 4): read from the card and the flash and written again as version 5; a version 3 or 4
    file with those bits set is refused; TUBE ASYM cleared writes version 4 or 3 again."""
    out = []

    def add(name, ok, detail):
        out.append({"id": f"menu:settings_v4_{name}", "ok": bool(ok), "detail": detail})

    wait = 10.0 if synthaddr.is_synth(payload) else 1.2
    look = look_word(1, (15, 7, 0))

    def start(file, image=flash, card=True):
        files = {**CARD_FOLDER, SETTINGS_PATHS[0]: file} if file is not None else CARD_FOLDER
        return boot(payload, image, files=files if card else None, adapter=True, card=card, seconds=wait)

    def flags2(dev):
        return dev.read(MX_FLAGS2, 1)[0]

    def asym(dev):
        return dev.read(STATE + M_TUBE_ASYM, 1)[0]

    def write(dev, value=None):
        """WRITE from the page TAP MOTION, MX_FLAGS2 set to `value` first -> the newest file on the card as (version, byte 7, generation,
        count, whole: length and CRC right as read_settings_look checks them)."""
        goto_group(dev, GROUP_FEATURES, FEAT_TM)
        if value is not None:
            dev.m.uc.mem_write(MX_FLAGS2, bytes([value]))
        press(dev, "write", wait=0.6)
        dev.run(3.0)
        files = [r for r in settings_raw(dev.m.mmc.card.medium.data).values() if len(r) >= 24 and r[:4] == b"GSET"]
        r = max(files, key=lambda r: struct.unpack_from("<I", r, 8)[0])
        gen = struct.unpack_from("<I", r, 8)[0]
        whole = any(v[0] == gen for v in read_settings_look(dev.m.mmc.card.medium.data).values())
        return r[4], r[7], gen, r[6], whole

    v5 = start(settings_file_v4(7, TM_OFF_BIT, look, FLAGS2_TUBE_1, trusted=(0x2001, 0x2002, 0x2003), version=5 | 3 << 5))
    got5 = flags2(v5), asym(v5), state(v5, S_TM), state(v5, S_GEN)
    w5 = write(v5)
    v5.m.uc.mem_write(STATE + M_TUBE_ASYM, bytes([0]))
    w5c = write(v5)
    add("v5_read_and_written", got5 == (FLAGS2_TUBE_1, 3, 0, 7) and w5 == (5 | 3 << 5, FLAGS2_TUBE_1, 8, 3, True)
        and w5c == (4, FLAGS2_TUBE_1, 9, 3, True) and not v5.m.asserts,
        f"after the start (byte 7, TUBE ASYM, TAP MOTION, generation) {got5}, WRITE wrote {w5}, with TUBE ASYM 0 {w5c}")

    raw3 = struct.pack("<IBBHIII", 0x54455347, 3 | 2 << 5, 0, 0, 3, TM_OFF_BIT, look)
    bits = [start(settings_file_v4(3, TM_OFF_BIT, look, FLAGS2_TUBE_1, version=4 | 2 << 5)),
            start(raw3 + struct.pack("<I", zlib.crc32(raw3) & 0xFFFFFFFF))]
    got_bits = [(flags2(d), asym(d), state(d, S_TM)) for d in bits]
    add("asym_bits_refused_before_v5", got_bits == [(0, 0, 1)] * 2 and not any(d.m.asserts for d in bits),
        f"(byte 7, TUBE ASYM, TAP MOTION) for v4 and v3 with bits 5 to 7 of byte 4 set: {got_bits}")

    v3 = start(settings_file_v3(5, TM_OFF_BIT, look))
    got3 = flags2(v3), state(v3, S_TM), state(v3, S_GEN)
    w3 = write(v3)
    add("v3_read_and_written_as_v3", got3 == (0, 0, 5) and w3 == (3, 0, 6, 0, True) and not v3.m.asserts,
        f"after the start (byte 7, TAP MOTION, generation) {got3}, WRITE wrote (version, byte 7, generation, count) {w3}")

    trusted = tuple(0x1000 + i for i in range(40))
    v4 = start(settings_file_v4(9, TM_OFF_BIT, look, 0xFF, trusted=trusted))
    # bit 1 (IDLE SAVE OFF) lives in M_IDLE in RAM, byte 7 keeps it clear there and WRITE puts it back
    got4 = flags2(v4), v4.m.uc.mem_read(STATE + M_IDLE, 1)[0], state(v4, S_TM), state(v4, S_GEN), state(v4, 44)
    w4 = write(v4)
    add("v4_bits_and_count", got4 == (FLAGS2_KNOWN & ~2, 0, 0, 9, 40) and w4 == (4, FLAGS2_KNOWN, 10, 40, True) and not v4.m.asserts,
        f"byte 7 0xFF with 40 checksums: after the start (byte 7, IDLE SAVE, TAP MOTION, generation, count) {got4}, WRITE wrote {w4}")

    cleared = start(settings_file_v4(3, 0, look, FLAGS2_TUBE_1))
    got_c = flags2(cleared)
    wc = write(cleared, 0)
    add("cleared_bits_write_v3", got_c == FLAGS2_TUBE_1 and wc == (3, 0, 4, 0, True) and not cleared.m.asserts,
        f"byte 7 {FLAGS2_TUBE_1:#x} read as {got_c:#x}, cleared and WRITE wrote {wc}")

    torn = start(settings_file_v4(3, TM_OFF_BIT, look, 1, bad_crc=True))
    raw3 = struct.pack("<IBBBBIII", 0x54455347, 3, 0, 0, 1, 3, TM_OFF_BIT, look)
    high = start(raw3 + struct.pack("<I", zlib.crc32(raw3) & 0xFFFFFFFF))
    over = start(settings_file_v4(3, TM_OFF_BIT, look, 1, trusted=tuple(range(65))))     # 65 checksums: past the limit of version 3 and 4
    refused = [(flags2(d), state(d, S_TM)) for d in (torn, high, over)]
    add("refused_files_keep_defaults", refused == [(0, 1)] * 3 and not any(d.m.asserts for d in (torn, high, over)),
        f"(byte 7, TAP MOTION) for v4 with a wrong CRC, v3 with byte 7 = 1, v4 with 65 checksums: {refused}")

    base = bytes(boot(payload, flash, adapter=True, card=False, seconds=wait).m.flash.mem)
    rec4 = settings_file_v4(1, TM_OFF_BIT, look, FLAGS2_TUBE_1)   # the whole file, its own CRC included
    from_flash = start(None, flash_with(base, rec4, 1), card=False)
    rec3 = settings_file_v3(1, TM_OFF_BIT, look)
    from_v3 = start(None, flash_with(base, rec3, 1), card=False)
    add("flash_copies_read", (flags2(from_flash), state(from_flash, S_TM)) == (FLAGS2_TUBE_1, 0) and (flags2(from_v3), state(from_v3, S_TM)) == (0, 0)
        and not from_flash.m.asserts and not from_v3.m.asserts,
        f"v4 copy (byte 7, TAP MOTION) {(flags2(from_flash), state(from_flash, S_TM))}, v3 copy {(flags2(from_v3), state(from_v3, S_TM))}")

    # without a card WRITE goes to the flash: with a bit in byte 7 a version 4 copy, which the next start without a card reads
    bare = boot(payload, flash, adapter=True, card=False, seconds=wait)
    goto_group(bare, GROUP_FEATURES, FEAT_TM)
    bare.m.uc.mem_write(MX_FLAGS2, bytes([FLAGS2_TUBE_1]))
    press(bare, "write", wait=0.6)
    bare.run(3.0)
    image = bytes(bare.m.flash.mem)
    rec = flash_record(image, FLASH_SET_A) or flash_record(image, FLASH_SET_B)
    back = start(None, image, card=False)
    add("flash_write_v4_read_back", rec is not None and rec[1][4] == 4 and rec[1][7] == FLAGS2_TUBE_1 and flags2(back) == FLAGS2_TUBE_1
        and not bare.m.asserts and not back.m.asserts,
        f"copy {None if rec is None else (rec[0], rec[1][4], rec[1][7])} (generation, version, byte 7), next start byte 7 {flags2(back)}")

    # the same with TUBE ASYM: a version 5 copy in the flash, read back without a card
    bare.m.uc.mem_write(STATE + M_TUBE_ASYM, bytes([6]))
    press(bare, "write", wait=0.6)
    bare.run(3.0)
    image = bytes(bare.m.flash.mem)
    recs = [r for r in (flash_record(image, FLASH_SET_A), flash_record(image, FLASH_SET_B)) if r]
    rec = max(recs, key=lambda r: r[0]) if recs else None
    back = start(None, image, card=False)
    add("flash_write_v5_read_back", rec is not None and rec[1][4] == 5 | 6 << 5 and asym(back) == 6 and flags2(back) == FLAGS2_TUBE_1
        and not bare.m.asserts and not back.m.asserts,
        f"copy {None if rec is None else (rec[0], hex(rec[1][4]), rec[1][7])} (generation, byte 4, byte 7), next start TUBE ASYM {asym(back)}")
    return out


def settings_newer_cases(payload, flash=None):
    """Settings a newer BLECH wrote (version 8 to 31, the low five bits of byte 4): read as version 6 from the card and the flash, what
    they have more is ignored, and the next WRITE leaves version 3 to 6 on both. The checks stay: a wrong CRC, a length that does not
    fit the count and version 0 keep the defaults."""
    out = []
    wait = 10.0 if synthaddr.is_synth(payload) else 1.2
    look = look_word(1, (15, 7, 0))
    trusted = (0x2001, 0x2002, 0x2003)
    defaults = 0, 0, 1, 0      # byte 7, TUBE ASYM, TAP MOTION, checksums

    def add(name, ok, detail):
        out.append({"id": f"menu:settings_newer_{name}", "ok": bool(ok), "detail": detail})

    def record(version, count=len(trusted), bad_crc=False):
        """TUBE ON at TUBE DRIVE 1, TUBE ASYM 3 (xor its default), TAP MOTION OFF, IDLE SAVE BATTERY ONLY and three checksums."""
        head = struct.pack("<IBBBBIII", 0x54455347, version | 3 << 5, 0, count | 0x80, FLAGS2_TUBE_1, 7, TM_OFF_BIT, look) + struct.pack("<3I", *trusted)
        return head + struct.pack("<I", (zlib.crc32(head) & 0xFFFFFFFF) ^ (1 if bad_crc else 0))

    def got(dev):
        return dev.read(MX_FLAGS2, 1)[0], dev.read(STATE + M_TUBE_ASYM, 1)[0], state(dev, S_TM), state(dev, 44)

    def idle(dev):
        return dev.read(STATE + M_IDLE, 1)[0]

    def write(dev):
        goto_group(dev, GROUP_FEATURES, FEAT_TM)
        press(dev, "write", wait=0.6)
        dev.run(3.0)
        copies = [r for r in (flash_record(bytes(dev.m.flash.mem), at) for at in (FLASH_SET_A, FLASH_SET_B)) if r]
        return max(copies, key=lambda r: r[0])[1] if copies else b""

    want = FLAGS2_TUBE_1, 3, 0, 3
    v6 = record(6)
    base = bytes(boot(payload, flash, adapter=True, card=False, seconds=wait).m.flash.mem)
    for version in (8, 31):
        dev = boot(payload, flash, files={**CARD_FOLDER, SETTINGS_PATHS[0]: record(version)}, adapter=True, seconds=wait, idle=True)   # keep_awake would set BATTERY ONLY to ON
        read = got(dev), idle(dev), state(dev, S_GEN)
        copy = write(dev)
        files = settings_raw(dev.m.mmc.card.medium.data)
        new = max((r for r in files.values() if r[4] & 0x1F <= 6), key=lambda r: struct.unpack_from("<I", r, 8)[0], default=b"")
        add(f"v{version}_from_the_card", read == (want, 2, 7) and new[4:8] == v6[4:8] and new[12:-4] == v6[12:-4] and copy[4:8] == v6[4:8]
            and len(read_settings_look(dev.m.mmc.card.medium.data)) >= 1 and not dev.m.asserts,
            f"after the start {read}, WRITE wrote bytes 4 to 7 {new[4:8].hex()} on the card, {copy[4:8].hex()} in the flash")

        image = flash_with(base, record(version), 1)
        dev = boot(payload, image, adapter=True, card=False, seconds=wait, idle=True)
        read = got(dev), idle(dev), state(dev, S_GEN)
        copy = write(dev)
        add(f"v{version}_from_the_flash", read == (want, 2, 7) and copy[4:8] == v6[4:8] and copy[12:-4] == v6[12:-4] and not dev.m.asserts,
            f"after the start {read}, WRITE without a change wrote bytes 4 to 7 {copy[4:8].hex()}")

    refused = {}
    for name, bad in (("crc", record(8, bad_crc=True)), ("count_above_the_length", record(8, count=4)), ("count_below_the_length", record(31, count=2)), ("version_0", record(0))):
        dev = boot(payload, flash, files={**CARD_FOLDER, SETTINGS_PATHS[0]: bad}, adapter=True, seconds=wait)
        bare = boot(payload, flash_with(base, bad, 1), adapter=True, card=False, seconds=wait)
        refused[name] = got(dev), got(bare), len(dev.m.asserts) + len(bare.m.asserts)
    add("broken_ones_refused", all(r == (defaults, defaults, 0) for r in refused.values()),
        f"(byte 7, TUBE ASYM, TAP MOTION, checksums) from the card and from the flash, asserts: {refused}")
    return out


def look_rest():
    """The suites look_cases runs after its own cases, in that order."""
    return (invert_cases, confirm_cases, tap_motion_cases, note_assist_menu_cases, last_pattern_menu_cases, key_pads_menu_cases, filter_toggle_menu_cases, knob_leds_cases, auto_save_cases, default_level_cases, early_look_cases, card_later_cases)


def look_parts():
    """What look_cases_task(i) runs: the look cases themselves, the suites after them, then the splash, pad colour and
    calibration cases, the load meter, idle power save, BPM glide and BATTERY % last. Each boots devices of its own, so they run side by side."""
    from calibrate_cases import cases as calibration_cases
    from load_meter_cases import cases as load_meter_cases
    from idle_save_cases import cases as idle_save_cases
    from bpm_glide_cases import cases as bpm_glide_cases
    from battery_percent_cases import cases as battery_percent_cases
    return ((lambda payload, flash: look_cases(payload, flash, rest=False)), *look_rest(), splash_menu_cases, wheel_cases,
            pad_colour_cases, calibration_cases, flash_settings_cases, settings_v4_cases, settings_newer_cases, media_menu_cases, load_meter_cases,
            idle_save_cases, bpm_glide_cases, battery_percent_cases)


LOOK_PARTS = 1 + len(look_rest()) + 12     # look_parts() without importing calibrate_cases, load_meter_cases, idle_save_cases, bpm_glide_cases and battery_percent_cases


def look_cases_task(i):
    """Part `i` of the look cases in a worker (parallel.py, look_parts)."""
    return look_parts()[i](parallel.shared["payload"], parallel.shared["flash"])


def settings_cases_task():
    """The settings cases in a worker (parallel.py)."""
    return settings_cases(parallel.shared["payload"], parallel.shared["flash"])


def main():
    lifetime.load_gate()
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["cases"])
    parser.add_argument("--base", required=True)
    parser.add_argument("--patched", required=True)
    parser.add_argument("--flash", nargs="*")
    parser.add_argument("--only", help="comma-separated case part names, or du_groups for all group cases")
    args = parser.parse_args()
    payload = Path(args.patched).read_bytes()[HEADER:]
    flash = load_flash(args.flash) if args.flash else None
    # The same tasks as in check.py (without the calibration), side by side and kept as there (taskcache.py)
    tasks = [("menu_cases", "cases_task", (i,)) for i in range(len(CASES_PARTS))] + [("menu_cases", "settings_cases_task", ())]
    tasks += [("menu_cases", "look_cases_task", (i,)) for i in range(LOOK_PARTS - 1)]
    if args.only:
        wanted = set(args.only.split(","))
        known = {part.__name__: i for i, part in enumerate(CASES_PARTS)}
        known.update({"settings_cases": "settings"})
        unknown = wanted - set(known) - {"du_groups"}
        if unknown:
            parser.error("unknown case parts: " + ", ".join(sorted(unknown)))
        selected = {i for name, i in known.items() if name in wanted and isinstance(i, int)}
        if "du_groups" in wanted:
            selected.update(i for name, i in known.items() if name.startswith("du_groups"))
        tasks = [("menu_cases", "cases_task", (i,)) for i in sorted(selected)]
        if "settings_cases" in wanted:
            tasks.append(("menu_cases", "settings_cases_task", ()))
    data = {"payload": payload, "flash": flash, "base": Path(args.base).read_bytes()[HEADER:]}
    result = [c for part in parallel.run_tasks(tasks, data, cache="check") for c in part]
    print(json.dumps(result, indent=1))
    return 0 if all(c["ok"] for c in result) else 1


if __name__ == "__main__":
    sys.exit(main())
