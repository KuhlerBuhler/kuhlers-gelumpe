# SPDX-License-Identifier: GPL-2.0-or-later
"""Builds the sample-wave patch (the waveform while a sample is cut, and what DECAY does to it) for firmware 2.02 red, Hacktribe and
Korg's own build, and with --build synth for the blue Electribe 2.

SAMPLE EDIT's pages START POINT, END POINT and LOOP START POINT show the open sample from START to END with a 16th of it on either
side, so the picture goes in and out while the points are set, and shows the whole sample when they stand at its ends. It does so in
steps: while both points are inside and fill three quarters of it the wave stands still and only the line moves. The marker
being set is a solid line, the other points are dashed, what lies before START or behind END is drawn in every second pixel. The
SAMPLE START window of the main screen (OSC EDIT turned on a part with a sample) shows the same section with the place the note
starts at.

On the main screen the picture covers the window's title; its first and last word stand small beside the value.

DECAY/RELEASE turned on the main screen shows what it does to the loudness (docs/hintergrund/huellkurve.md). With AMP EG on the wave
gets quieter as the note does, in the SAMPLE START window too, and every second pixel of the wave at full level stays. With AMP EG off
(the firmware's "Gate Time:") a one shot sample has the line where its gate ends; a gate that ends behind the sample has none, and
neither has a looped one, which sounds as long as the key is held. The section stays in the sample and shows half of it or more. An
oscillator, whose wave the CPU does not know, shows the envelope as a block, each column a value of DECAY; with AMP EG off DECAY does
not change its loudness, and the firmware's window stays.

OSC EDIT turned on an oscillator shows two periods of its wave (docs/hintergrund/oszillator-wellen.md), calculated from the
oscillator's entry and the value; nothing is read from the DSP. Audio In has no wave, the firmware's window stays. The blue plays
oscillators only, so it has the pictures of OSC EDIT and DECAY/RELEASE on them.

The code is wave_frame.s (which picture is open), sample_wave.s (the sample's peaks, on the blue wave_synth.s in its place),
wave_decay.s (the envelope), wave_osc.s (the wave of an oscillator) and wave_draw.s.

The peaks of the open sample are read from the DSP when a picture opens, through the firmware's own DSP read, and kept in RAM: while
a point is set nothing is read. Only a section too short for them is read again. The pages in front of START POINT read ahead. No
other sample's are kept, so a load, an import, REVERSE, TURN MONO, a recording and the sample swap need no part of this patch, and a
sample that is not in the DSP simply keeps the firmware's page.

With EXIT held at power-on, and before the panel object exists, the hook runs only the firmware's instruction (docs/patcher.md,
"Notschalter"). The state needs no start value: the area is FF in the image, which belongs to no sample.

    python3 tools/patch/sample_wave.py --vsb SYSTEM.VSB [--out data/patches/sample-wave.json]
    python3 tools/patch/sample_wave.py --build synth --vsb SYSTEM.VSB [--out data/patches/sample-wave-synth.json]
"""

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

import arm
import ramdecl
import synthaddr

HEADER = 0x100
RAM = 0xC0000000

CODE_AT = 0xC01D9000            # FF in the image on every build, in the 128 KiB kept for code (docs/patcher.md)
CODE_END = 0xC01DB000
STATE = 0xC01E4000              # the state, the peaks, the picture and the buffer of the DSP reads (wave_frame.s)
STATE_SIZE = 0x4000
SYNTH_STATE_SIZE = 0x680        # up to the buffer: the blue reads no sample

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
PLAY = 0xC0362EE8               # 16 a row: +0 start in the DSP, +4 loop and +8 end from there, +12 SAMPLE TUNE, +14 one shot, +15 bit 1 REVERSE
ORIG_BADGE = 0x2C               # in the screen's object: pointer to the widget of the page's ORIG badge
ORIG_SHOWN = 0x48               # in that widget: not 0 while the page shows the badge
KNOB_WINDOW = 0xC00E3538        # the first word of the value window of the knobs and encoders (its method table)
KNOB_VALUE = 0xC06BD828         # the value that window shows: 1 OSC EDIT, 8 DECAY/RELEASE
TITLE = 0xC0078744              # (the knob window's object) -> the title of that window
PATTERN = 0xC033E6A4            # pointer to the pattern: a part's record at 0x800 + 0x330 * part, +12 the slot, +15 OSC EDIT, +24 ATTACK, +25 DECAY/RELEASE, +30 AMP EG, +40 OSC PITCH
PART = 0xC06B2428               # the selected part
DRAWN_WAVE = 498                # the slot of DRAW WAVE (script_paint_osc.s)
DSP_READ = 0xC004EDDC           # (buffer, DSP byte address, 16 bit words), takes the lock of the DSP's port
DIVIDE = 0xC00021FC             # r0 / r1, signed
RATE = 0xC0096704               # a value of DECAY -> the rate of its stage
CURVE = 0xC0095E74              # (how far a stage is, 16 bits, which curve) -> 16 bits
PERIOD = 0xC0350648             # 8 a row: the key the sample plays one frame a frame at, in 256ths of a semitone
PITCH = 0xC00E901A              # OSC PITCH, -64 to 63 -> 256ths of a semitone, s16; the oscillators with two pitches use the same numbers
CHIP_HOLDS = 0xC00E7604         # OSC EDIT of CHIP-NOISE, 0 to 127 -> how long a pulse is, 128ths of a frame
OSC_TABLE = 0xC004E3B4          # pointer to the entries of the slots, 32 bytes each (wave_osc.s)
SYNTH_OSC_TABLE = 0xC0086DA4
OSC_SLOTS = 1000
SYNTH_OSC_SLOTS = 409

# What the blue has too, at its own addresses (data/synth-map/).
SHARED_PLACES = ["HOOK", "FLUSH", "SCREEN", "PANEL", "MANAGER", "KNOB_WINDOW", "KNOB_VALUE", "TITLE", "PATTERN", "PART", "DIVIDE", "RATE", "CURVE", "PITCH", "CHIP_HOLDS"]

# The firmware code the patch calls or sits in, the same bytes on both Sampler builds.
SPANS = (
    (0xC0078744, 0x98, "7496364b972d12d83202fca5a471dd6c5496cfec9662e3f5d6f6e69f45a994df"),
    (0xC0083700, 0xC, "151ae2c2e248c7bfb0a20f1cf17c7161b745aba9b544b769b589d6ac60bfa781"),
    (0xC004EDDC, 0x14, "426f600b1d005b62cf80b254add060252e6bb5c4096d5256043fa52e0cbb30af"),
    (0xC004E2F0, 0x34, "675b2a102036631fc0d01634272bfb9fbf536b8f9ece00d30423b6d1a3a0fcd1"),
    (0xC004E4EC, 0x20, "742be7f8c590684c70ea283b2c2956609d6a0c3b582c277abdd54ad5349f2897"),
    (0xC0035AD8, 0x30, "9a81ab1798b0b89013510d3cdef1cc823dd9b068f72d8af9abf8ccef5feacadd"),
    (0xC00021FC, 0x20, "0604b08f441e437dc2725f2b4b1cbe388ee1b91f75a3e2be5457f8159870020c"),
    (0xC0096704, 0x3C, "b4521ae644e410fa63ff1abb4002b8d8631b596afa4c32628ee413c55e020d0f"),
    (0xC0095E74, 0x54, "7c65ffc32f639950542f016db5d15c903e60d07def40b9333ee379c557c0b508"),
    (0xC00E8F9A, 0x100, "e09a3ba473abacf0f5d64b52e336bd914142929d1edaf19dfc8933b7cb8e3014"),
    (0xC00E7604, 0x200, "453af0008cb60a3262a95966af00be95cacaccea8e3d41a7f58dc7b99d273741"),
    (0xC004E3B4, 4, "2eafeeff7ff3edb8bc4a43af0261029dedd33101e9bf278eba35c7ea23221115"),
)
SYNTH_SPANS = (
    (0xC006B404, 0x10, "1fdb3f82e8bf2a3335a863f049223b9ff61c4b8826c7494641290d17dc3da54d"),
    (0xC0073D04, 0xC, "151ae2c2e248c7bfb0a20f1cf17c7161b745aba9b544b769b589d6ac60bfa781"),
    (0xC0001EC8, 0x20, "0604b08f441e437dc2725f2b4b1cbe388ee1b91f75a3e2be5457f8159870020c"),
    (0xC0083FAC, 0x30, "3bd3a1e82c666d9936b36001eeb004d5e69671fa71f2561cbaa21cc76e628a8f"),
    (0xC008372C, 0x54, "1493d07fcb18007bf33ac671c4e0ef62ea315d9da50b0dbbab4cc08f7805af10"),
    (0xC00CD4DC, 0x100, "e09a3ba473abacf0f5d64b52e336bd914142929d1edaf19dfc8933b7cb8e3014"),
    (0xC00CD214, 0x200, "453af0008cb60a3262a95966af00be95cacaccea8e3d41a7f58dc7b99d273741"),
    (0xC0086DA4, 4, "32e7cafda149990716fe971706ea50dc877846d2333b52b17df4b6f4292df898"),
)

GLYPHS = {                     # A to Z without a gap: wave_draw.s counts from A
    "0": "3E5149453E", "1": "00427F4000", "2": "4261514946", "3": "2141454B31", "4": "1814127F10", "5": "2745454539",
    "6": "3C4A494930", "7": "0171090503", "8": "3649494936", "9": "064949291E", "A": "7E1111117E", "B": "7F49494936",
    "C": "3E41414122", "D": "7F4141221C", "E": "7F49494941", "F": "7F09090901", "G": "3E4149497A", "H": "7F0808087F",
    "I": "00417F4100", "J": "2040413F01", "K": "7F08142241", "L": "7F40404040", "M": "7F020C027F", "N": "7F0408107F",
    "O": "3E4141413E", "P": "7F09090906", "Q": "3E4151215E", "R": "7F09192946", "S": "4649494931", "T": "01017F0101",
    "U": "3F4040403F", "V": "1F2040201F", "W": "3F4038403F", "X": "6314081463", "Y": "0708700807", "Z": "6151494543",
}
ORDER = "".join(GLYPHS)

# first column, columns, first row, the row behind the last, top of the wave, half its height, top of the text line (0 none)
PAGE_LAYOUT = (3, 123, 10, 63, 24, 15, 11)
MAIN_LAYOUT = (3, 123, 15, 31, 15, 7, 0)
FIRST_LANES = 0xFFFFFFFF << 8 * PAGE_LAYOUT[0] & 0xFFFFFFFF                     # those columns in the display's first and last word
LAST_LANES = 0xFFFFFFFF >> 8 * (128 - PAGE_LAYOUT[0] - PAGE_LAYOUT[1])


BUILD = "hacktribe"


def use_build(build):
    """For the synth the firmware's places have their own addresses (data/synth-map/); the code and the state stay where they are."""
    global BUILD
    BUILD = build
    synthaddr.use(globals(), SHARED_PLACES, build)


def state_size():
    return SYNTH_STATE_SIZE if BUILD == "synth" else STATE_SIZE


def glyphs_of(word):
    return ", ".join(str(ORDER.index(c)) for c in word)


def tables():
    names = "\n".join("    .byte " + ", ".join([glyphs_of(name)] + ["0xFF"] * (8 - len(name))) for name in ("START", "END", "LOOP"))
    font = "\n".join("    .byte " + ", ".join(f"0x{glyph[i:i + 2]}" for i in range(0, 10, 2)) for glyph in GLYPHS.values())
    row = lambda layout: "    .byte " + ", ".join(map(str, layout))  # noqa: E731
    semitones = "\n".join(f"    .word {round(65536 * 2 ** (n / 12))}" for n in range(13))
    return f"semitones:\n{semitones}\npage_layout:\n{row(PAGE_LAYOUT)}\nmain_layout:\n{row(MAIN_LAYOUT)}\nnames:\n{names}\nstr_orig:\n    .byte {glyphs_of('ORIG')}, 0xFF\nfont:\n{font}\n    .align 4\n"


def source():
    names = ["STATE", "FLUSH", "SCREEN", "PANEL", "MANAGER", "KNOB_WINDOW", "KNOB_VALUE", "TITLE", "PATTERN", "PART", "DIVIDE", "RATE", "CURVE", "PITCH", "CHIP_HOLDS",
             "FIRST_LANES", "LAST_LANES"]
    if BUILD != "synth":
        names += ["SE_PAGE", "EDITED", "DIGIT", "MODEL_GET", "SAMPLE_INDEX", "PHYSICAL", "META", "PLAY", "ORIG_BADGE", "ORIG_SHOWN", "DRAWN_WAVE", "DSP_READ", "PERIOD"]
    head = "\n".join(f".equ {name}, {globals()[name]:#x}" for name in names) + f"\n.equ KILL, {KILL_SWITCH:#x}"
    head += f"\n.equ KNOB_OBJECT, {KNOB_VALUE - 0x318:#x}\n.equ LETTERS, {ORDER.index('A')}"
    table, slots = (SYNTH_OSC_TABLE, SYNTH_OSC_SLOTS) if BUILD == "synth" else (OSC_TABLE, OSC_SLOTS)
    head += f"\n.equ OSC_TABLE, {table:#x}\n.equ OSC_SLOTS, {slots}"
    files = ("wave_frame.s", "wave_synth.s" if BUILD == "synth" else "sample_wave.s", "wave_decay.s", "wave_osc.s", "wave_draw.s")
    code = "\n".join((Path(__file__).parent / name).read_text() for name in files)
    return f"{head}\n.org {CODE_AT:#x}\n{code}\n{tables()}"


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


def build_patch(vsb, build="hacktribe"):
    use_build(build)
    synth = build == "synth"
    at, code, symbols = build_code()
    if at != CODE_AT or at + len(code) > CODE_END:
        raise SystemExit(f"code is {len(code):#x} bytes, room for {CODE_END - CODE_AT:#x}")

    def was(addr, n):
        return vsb[file_offset(addr):file_offset(addr) + n]

    for lo, size in ((CODE_AT, len(code)), (STATE, state_size())):
        if was(lo, size) != b"\xff" * size:
            raise SystemExit(f"{lo:#x}..{lo + size:#x} is not free in this VSB")
    for addr, length, expected in SYNTH_SPANS if synth else SPANS:
        if sha(was(addr, length)) != expected:
            raise SystemExit(f"the firmware code at {addr:#x} is not the one the patch was written for")

    return {
        "format": "gelumpe-patch", "version": 1, "id": "sample-wave",
        "name": "Bild beim Drehen: OSC EDIT zeigt die Welle, DECAY/RELEASE, wie der Ton ausklingt" if synth else
                "Wellenform beim Schneiden: START POINT, END POINT, LOOP START POINT, SAMPLE START und DECAY/RELEASE zeigen das Sample, OSC EDIT die Welle",
        "builds": ["synth"] if synth else ["hacktribe", "stock"],
        "changes": [
            {"file": file_offset(CODE_AT), "bytes": code.hex(), "expect": sha(was(CODE_AT, len(code))),
             "note": "sample wave: the wave of OSC EDIT, the envelope of DECAY, the picture" if synth else
                     "sample wave: the peaks read from the DSP while a picture is open, the wave of OSC EDIT, the envelope of DECAY, the picture, its text line and font"},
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
            ramdecl.area(STATE, state_size(), "run time state: the open view and the picture" if synth else
                         "run time state: the open view, the peaks, the picture and the buffer of the DSP reads",
                         "tools/patch/sample_wave.py:STATE"),
        ],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--vsb", required=True, type=Path)
    p.add_argument("--build", choices=["hacktribe", "synth"], default="hacktribe", help="synth: the blue Electribe 2's file")
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    raw = a.vsb.read_bytes()
    if len(raw) != 0x200100:
        raise SystemExit("a VSB has 0x200100 bytes")
    text = json.dumps(build_patch(raw, a.build), indent=1) + "\n"
    if a.out:
        a.out.write_text(text)
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
