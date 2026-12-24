# SPDX-License-Identifier: GPL-2.0-or-later
"""Builds the sample-wave patch (the waveform while a sample is cut) for firmware 2.02 red, Hacktribe and Korg's own build.

SAMPLE EDIT's pages START POINT, END POINT and LOOP START POINT show the open sample from START to END with a 16th of it on either
side, so the picture goes in and out while the points are set, and shows the whole sample when they stand at its ends. The marker
being set is a solid line, the other points are dashed, what lies before START or behind END is drawn in every second pixel. The
SAMPLE START window of the main screen (OSC EDIT turned on a part with a sample) shows the same section with the place the note
starts at. The code is tools/patch/sample_wave.s.

The peaks of the open sample are read from the DSP when a picture opens, through the firmware's own DSP read, and kept in RAM: while
a point is set nothing is read. Only a section too short for them is read again, once it stands still. No other sample's are kept, so a load, an import, REVERSE, TURN MONO, a recording and the sample swap need no part of this patch, and a sample that is not in
the DSP simply keeps the firmware's page.

With EXIT held at power-on, and before the panel object exists, the hook runs only the firmware's instruction (docs/patcher.md,
"Notschalter"). The state needs no start value: the area is FF in the image, which belongs to no sample.

    python3 tools/patch/sample_wave.py --vsb SYSTEM.VSB [--out data/patches/sample-wave.json]
"""

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

import arm
import ramdecl

HEADER = 0x100
RAM = 0xC0000000

CODE_AT = 0xC01D9000            # FF in the image on every build, in the 128 KiB kept for code (docs/patcher.md)
CODE_END = 0xC01DA000
STATE = 0xC01E4000              # the state, the peaks, the picture and the buffer of the DSP reads (sample_wave.s)
STATE_SIZE = 0x4000

HOOK = 0xC0083708               # `pop {r4, lr}` of the frame function, right before its tail call sends the display
HOOK_WAS = 0xE8BD4010
FLUSH = 0xC008370C              # that tail call
SCREEN = 0xC031B310             # the display's memory, 8 pages of 128 bytes
PANEL = 0xC033E6F8              # pointer to the panel object, +0x18 the keys held at power-on
KILL_SWITCH = 0x2000            # EXIT (bit 13)
MANAGER = 0xC03404C0            # pointer to the screen manager: +0x24 the window over the screen, +0x2C the screen (1 main, 38 SAMPLE EDIT)
SE_PAGE = 0xC0691278            # SAMPLE EDIT's page: 2 START POINT, 3 END POINT, 4 LOOP START POINT
EDITED = 15                     # added to it while the page's number is edited digit by digit
DIGIT = 0x160                   # in the screen's object: the digit the dial turns, 0 the last
MODEL_GET = 0xC0035AD8          # -> SAMPLE EDIT's model, +0x3FC the slot
SAMPLE_INDEX = 0xC004E4EC       # slot -> the sample's index, less than 0 when the slot plays none
PHYSICAL = 0xC004E2F0           # index -> the row of META and PLAY
META = 0xC036AD88               # 0x45C a row: +0 DSP offset, +4 PCM bytes, +9 stereo, +11 in the DSP
PLAY = 0xC0362EE8               # 16 a row: +0 start in the DSP, +4 loop and +8 end from there, +15 bit 1 REVERSE
ORIG_BADGE = 0x2C               # in the screen's object: pointer to the widget of the page's ORIG badge
ORIG_SHOWN = 0x48               # in that widget: not 0 while the page shows the badge
KNOB_WINDOW = 0xC00E3538        # the first word of the value window of the knobs and encoders (its method table)
KNOB_VALUE = 0xC06BD828         # the value that window shows: 1 OSC EDIT
PATTERN = 0xC033E6A4            # pointer to the pattern: a part's record at 0x800 + 0x330 * part, +12 the slot, +15 OSC EDIT
PART = 0xC06B2428               # the selected part
DRAWN_WAVE = 498                # the slot of DRAW WAVE (script_paint_osc.s)
DSP_READ = 0xC004EDDC           # (buffer, DSP byte address, 16 bit words), takes the lock of the DSP's port
DIVIDE = 0xC00021FC             # r0 / r1, signed

# The firmware code the patch calls or sits in, the same bytes on both builds.
SPANS = (
    (0xC0083700, 0xC, "151ae2c2e248c7bfb0a20f1cf17c7161b745aba9b544b769b589d6ac60bfa781"),
    (0xC004EDDC, 0x14, "426f600b1d005b62cf80b254add060252e6bb5c4096d5256043fa52e0cbb30af"),
    (0xC004E2F0, 0x34, "675b2a102036631fc0d01634272bfb9fbf536b8f9ece00d30423b6d1a3a0fcd1"),
    (0xC004E4EC, 0x20, "742be7f8c590684c70ea283b2c2956609d6a0c3b582c277abdd54ad5349f2897"),
    (0xC0035AD8, 0x30, "9a81ab1798b0b89013510d3cdef1cc823dd9b068f72d8af9abf8ccef5feacadd"),
    (0xC00021FC, 0x20, "0604b08f441e437dc2725f2b4b1cbe388ee1b91f75a3e2be5457f8159870020c"),
)

GLYPHS = {
    "0": "3E5149453E", "1": "00427F4000", "2": "4261514946", "3": "2141454B31", "4": "1814127F10", "5": "2745454539",
    "6": "3C4A494930", "7": "0171090503", "8": "3649494936", "9": "064949291E", "A": "7E1111117E", "D": "7F4141221C",
    "E": "7F49494941", "G": "3E4149497A", "I": "00417F4100", "L": "7F40404040", "N": "7F0408107F", "O": "3E4141413E",
    "P": "7F09090906", "R": "7F09192946", "S": "4649494931", "T": "01017F0101",
}
ORDER = "".join(GLYPHS)

# first column, columns, first row, the row behind the last, top of the wave, half its height, top of the text line (0 none)
PAGE_LAYOUT = (3, 123, 10, 63, 24, 15, 11)
MAIN_LAYOUT = (3, 123, 15, 33, 15, 8, 0)
FIRST_LANES = 0xFFFFFFFF << 8 * PAGE_LAYOUT[0] & 0xFFFFFFFF                     # those columns in the display's first and last word
LAST_LANES = 0xFFFFFFFF >> 8 * (128 - PAGE_LAYOUT[0] - PAGE_LAYOUT[1])


def glyphs_of(word):
    return ", ".join(str(ORDER.index(c)) for c in word)


def tables():
    names = "\n".join("    .byte " + ", ".join([glyphs_of(name)] + ["0xFF"] * (8 - len(name))) for name in ("START", "END", "LOOP"))
    font = "\n".join("    .byte " + ", ".join(f"0x{glyph[i:i + 2]}" for i in range(0, 10, 2)) for glyph in GLYPHS.values())
    row = lambda layout: "    .byte " + ", ".join(map(str, layout))  # noqa: E731
    return f"page_layout:\n{row(PAGE_LAYOUT)}\nmain_layout:\n{row(MAIN_LAYOUT)}\nnames:\n{names}\nstr_orig:\n    .byte {glyphs_of('ORIG')}, 0xFF\nfont:\n{font}\n    .align 4\n"


def source():
    equ = dict(STATE=STATE, FLUSH=FLUSH, SCREEN=SCREEN, PANEL=PANEL, KILL=KILL_SWITCH, MANAGER=MANAGER, SE_PAGE=SE_PAGE, EDITED=EDITED, DIGIT=DIGIT, MODEL_GET=MODEL_GET,
               SAMPLE_INDEX=SAMPLE_INDEX, PHYSICAL=PHYSICAL, META=META, PLAY=PLAY, ORIG_BADGE=ORIG_BADGE, ORIG_SHOWN=ORIG_SHOWN, KNOB_WINDOW=KNOB_WINDOW, KNOB_VALUE=KNOB_VALUE, PATTERN=PATTERN, PART=PART,
               DRAWN_WAVE=DRAWN_WAVE, DSP_READ=DSP_READ, DIVIDE=DIVIDE, FIRST_LANES=FIRST_LANES, LAST_LANES=LAST_LANES)
    head = "\n".join(f".equ {name}, {value:#x}" for name, value in equ.items())
    return f"{head}\n.org {CODE_AT:#x}\n{Path(__file__).with_suffix('.s').read_text()}\n{tables()}"


def build_code():
    code = arm.assemble(source())
    (at, data), = code.sections
    return at, data, code.symbols


def file_offset(addr):
    return addr - RAM + HEADER


def sha(data):
    return hashlib.sha256(data).hexdigest()


def branch_word(at, target):
    return 0xEA000000 | (((target - (at + 8)) >> 2) & 0xFFFFFF)


def build_patch(vsb):
    at, code, symbols = build_code()
    if at != CODE_AT or at + len(code) > CODE_END:
        raise SystemExit(f"code is {len(code):#x} bytes, room for {CODE_END - CODE_AT:#x}")

    def was(addr, n):
        return vsb[file_offset(addr):file_offset(addr) + n]

    for lo, size in ((CODE_AT, len(code)), (STATE, STATE_SIZE)):
        if was(lo, size) != b"\xff" * size:
            raise SystemExit(f"{lo:#x}..{lo + size:#x} is not free in this VSB")
    for addr, length, expected in SPANS:
        if sha(was(addr, length)) != expected:
            raise SystemExit(f"the firmware code at {addr:#x} is not the one the patch was written for")

    return {
        "format": "gelumpe-patch", "version": 1, "id": "sample-wave",
        "name": "Wellenform beim Schneiden: START POINT, END POINT, LOOP START POINT und SAMPLE START zeigen das Sample",
        "builds": ["hacktribe", "stock"],
        "changes": [
            {"file": file_offset(CODE_AT), "bytes": code.hex(), "expect": sha(was(CODE_AT, len(code))),
             "note": "sample wave: the peaks read from the DSP while a picture is open, the picture, its text line and font"},
            {"file": file_offset(HOOK), "bytes": struct.pack("<I", branch_word(HOOK, symbols["sw_hook"])).hex(), "expect": sha(was(HOOK, 4)),
             "note": "the frame function's last step jumps to sw_hook, which draws the picture and runs `pop {r4, lr}` before the display is sent"},
        ],
        "hooks": [
            {"site": f"0x{HOOK:08X}", "kind": "instruction", "chain": "frame", "position": "after", "swallow": False,
             "note": "draws the waveform over the finished frame, then the frame function sends the display as before"},
        ],
        "startPhase": [
            {"file": file_offset(HOOK), "length": 4,
             "why": "the frame function runs from the start; before the panel object exists and with EXIT held the hook runs only the firmware's instruction, "
                    "and no page or window with a sample is open before the main screen"},
            {"file": file_offset(CODE_AT), "length": len(code), "why": "the code the hook above reaches: the kill switch test comes first"},
        ],
        "ram": [
            ramdecl.area(STATE, STATE_SIZE, "run time state: the open view, the peaks, the picture and the buffer of the DSP reads",
                         "tools/patch/sample_wave.py:STATE"),
        ],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--vsb", required=True, type=Path)
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    raw = a.vsb.read_bytes()
    if len(raw) != 0x200100:
        raise SystemExit("a VSB has 0x200100 bytes")
    text = json.dumps(build_patch(raw), indent=1) + "\n"
    if a.out:
        a.out.write_text(text)
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
