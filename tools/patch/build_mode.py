# SPDX-License-Identifier: GPL-2.0-or-later
"""Builds the build-mode patch (docs/hintergrund/build-mode.md): the state block of Build Mode and the mark that it is there.

Build Mode is an empty workspace outside the 250 patterns in which a sound is made layer by layer by resampling. Its code
is in the runtime (tools/patch/script_build.s: keys, pages, steps) and in the sample swap (tools/patch/build_orders.py:
everything that touches the sample memory). Both read and write the block below; this patch owns it. The Sampler's builds
only: the blue has neither the sample swap nor the resampling page this works with.

    python3 tools/patch/build_mode.py --vsb SYSTEM.VSB [--out data/patches/build-mode.json]
"""
import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

HEADER = 0x100
RAM = 0xC0000000

BLOCK = 0xC01F2F00              # free (FF) in both red images, the end of the 32 KiB of CODE
BLOCK_BYTES = 0xFC
MAGIC_AT = BLOCK + BLOCK_BYTES  # outside the declared RAM: src/ramspans.mjs refuses a written byte inside it
MAGIC = 0x424D3136
BLOCK_END = MAGIC_AT + 4

CODE = 0xC01EB000               # tools/patch/script_build.s, in the 128 KiB kept for code; the blue's A/B table is there, and Build Mode is not on it
CODE_END = BLOCK
ORDERS_CODE = 0xC01E9000        # tools/patch/build_orders.py, assembled with the sample swap
ORDERS_CODE_END = CODE

LEASE = 0xC27A0000              # the swap's upper cache, Build Mode's while it is open: takes from below, patterns from above
LEASE_END = 0xC3FFD000
HEAD_PATTERN = 0xC3FF9000       # the pattern that was open before
TABLE = 0xC3FF8000              # ROW_BYTES per step, up to 17 rows; row 0 is the base where there is one
PATTERN_BYTES = 0x4000
ROW_BYTES = 64
FOLLOW = TABLE + 0x800          # script_build_take.s: FO_*, how the running take follows an external clock
PRESET = TABLE + 0x440          # script_build_preset.s: PS_*, its state, a path and a file object
PRESETS = TABLE + 0x900         # the names of up to 48 presets, 36 bytes each
MAX_STEPS = 16

SWAP_MARK = 0xC019E000          # sample_swap.py:CODE1, the first word of the swap's code
SWITCH_MARK = 0xC0180000        # pattern_switch.py:CODE_AT

# offset in the block and width in bytes; every byte is FF at power-on, which is "off" for each of them
WORDS = {
    "ACTIVE": (0x00, 4), "LOW": (0x04, 4), "SLOT_W": (0x08, 2), "SLOT_T": (0x0A, 2), "PRESS": (0x0C, 1), "BUSY": (0x0D, 1),
    "PAGE": (0x0E, 1), "PROMPT": (0x0F, 1), "CHOICE": (0x10, 1), "SEL": (0x11, 1), "SET": (0x12, 1), "FADE": (0x13, 1),
    "LOOP": (0x14, 4), "STEP": (0x18, 2), "COUNT": (0x1A, 2), "TARGET": (0x1C, 2), "CURSOR": (0x1E, 1), "REST": (0x1F, 1),
    "PADS": (0x20, 4), "TABLE": (0x24, 4), "NAME": (0x28, 16), "TAKE": (0x38, 4), "ORDER": (0x3C, 1), "RESULT": (0x3D, 1),
    "OSLOT": (0x3E, 2), "OENTRY": (0x40, 4), "ODONE": (0x44, 4), "METRO": (0x48, 1), "TRIES": (0x49, 1), "EDITSLOT": (0x4A, 2),
    "OWAIT": (0x4C, 2), "FLAGS": (0x4E, 1), "RRFROM": (0x4F, 1), "RRTO": (0x50, 1), "HASBASE": (0x51, 1), "NOTE": (0x52, 1),
    "NOTEWAIT": (0x53, 1), "MSRC": (0x54, 4), "MDST": (0x58, 4), "MLEN": (0x5C, 4), "MDONE": (0x60, 4), "TSTART": (0x64, 4),
    "TPCM": (0x68, 4), "TALLOC": (0x6C, 4), "PPOS": (0x70, 4), "PPHASE": (0x74, 1), "SETTLED": (0x75, 1), "WHY": (0x76, 1), "PPEAK": (0x78, 4), "PFIRST": (0x7C, 4),
    "OSUM": (0x80, 4), "BAR": (0x84, 1), "OSEQ": (0x85, 1), "PREVIEW": (0x86, 1), "WSTEP": (0x87, 1), "PLAST": (0x88, 4),
    "LIVESTEP": (0x8C, 2), "STOPWAIT": (0x8E, 1), "CONFIRM": (0x8F, 1), "EVIN": (0x90, 8), "EVSEEN": (0x98, 8),
    "PADIN": (0xA0, 16), "PADSEEN": (0xB0, 16), "BARIN": (0xC0, 4), "BARSEEN": (0xC4, 4), "WHEELIN": (0xC8, 4),
    "WHEELSEEN": (0xCC, 4), "AFTERLOAD": (0xD0, 1), "CANCEL": (0xD1, 1), "QUIET": (0xD2, 1), "ACKSEQ": (0xD3, 1),
    "BLINK": (0xD4, 1), "OPHASE": (0xD5, 1), "SHIFT": (0xD6, 1), "LEDON": (0xD7, 1), "KEYS": (0xD8, 8), "DRAWKEY": (0xE0, 4),
    "LEDKEY": (0xE4, 4), "LASTDONE": (0xE8, 4), "PLAYED": (0xEC, 4), "WAITED": (0xF0, 2), "SWITCHING": (0xF2, 1),
    "PUTROW": (0xF3, 1), "THEN": (0xF4, 1), "VERDICT": (0xF5, 1), "INW": (0xF6, 1), "HEAR": (0xF7, 1), "FRAMES": (0xF8, 4),
}

SWAP_STATE = 0xC0188800         # sample_swap.py:STATE and the words of it the runtime reads
SWAP_WORDS = {"MODE": 0x00, "POSTED": 0x10, "J_STATE": 0x30, "J_DONE": 0x44, "TSTATE": 0x84}

# the firmware's own, the same in both red builds
FIRMWARE = {
    "POST_COMMAND": 0xC002D5D8,  # (r0 command, r1, r2): a message to the card task
    "TRANSPORT": 0xC0030D28,     # -> r0 the transport object
    "STOP": 0xC0082D40,          # (r0 transport object)
    "FREE_NATIVE": 0xC004E218,   # -> r0 the free sample memory in bytes
    "SET_LENGTH": 0xC004A560,    # (r0 live pattern, r1 bars - 1, r2 1)
    "TEMPLATE": 0xC00CFF58,      # the pattern "init": what an empty slot is filled from
    "BEATS": 0xC00E2DDC,         # a byte per BEAT setting: the length of a step in 24ths of a quarter note
    "SOURCE_MANAGER": 0xC0035AD8,  # -> r0 what a recording takes: +0x704 1 stereo, +0x708 1 the master; +0x3FC SAMPLE EDIT's slot
    "BIND_PADS": 0xC007F2B4,     # (r0 that object, r1 slot): keeps the live pattern and puts the slot on all 16 parts
    "UNBIND_PADS": 0xC007F130,   # (r0 that object): the pattern back
    "PADS_OBJECT": 0xC0044C00,   # -> r0 the pads: +0x308 their mode
    "PAD_MODE": 0xC0060A70,      # (r0 the pads, r1 mode), 13 in SAMPLE EDIT
    "PLAY_PAD": 0xC0044874,      # (r0 pad, r1 1 on, r2 velocity, r3 1)
    "SELECTION": 0xC0348880,     # pointer to the selected part's object: +0x14 the part
    "SELECT_PART": 0xC0044E14,   # (r0 that object, r1 part)
    "START_TAKE": 0xC0082F1C,    # (r0 transport object, r1 1 with the sequencer) -> 1 when it records
    "DSP_READ": 0xC00141F8,      # (r0 DSP address, r1 buffer, r2 halfwords, r3 2)
    "DSP_WRITE": 0xC0014284,     # (r0 DSP address, r1 buffer, r2 halfwords, at least 16: fewer are not written)
    "DSP_TOP": 0xC004E238,       # the end of the sample memory in the DSP; a recording stops 4 bytes below
    "CLOCK_MODE": 0xC002B8F0,    # -> r0 the clock that counts now: 0 its own, 2 USB, 3 MIDI, 4 SYNC; CLOCK MODE "Auto" is resolved
    "CLOCK_PERIOD": 0xC0340388,  # picoseconds of 1/2304 of a quarter note, set anew by every pulse of an external clock
    "SEQ_DOWN": 0xC068FC80,      # runs from 96 to 1 within each step, whatever SWING and GROOVE do; 1 before the first tick
    "CURSOR_AT": 0xC00F9C80,     # the end of the used sample memory: where a recording begins
    "UI_MESSAGE": 0xC0070AF0,    # (r0 buffer, r1 type, r2 screen, r3 page): what SWITCH_SCREEN posts behind its checks
    "UI_POST": 0xC0083FE8,       # (r0 buffer)
    "NOTIFY": 0xC0070688,        # (r0 the player, r1 message): 0x7FFE has the main screen read the pattern's number and name again
    "PATTERN_LIGHTS": 0xC00892D4,  # (r0 the LED manager): the pads in their mode and the selected part's lights, as at the end of a pattern change
    "LED_SENDER": 0xC0087578,    # (r0 unused, r1 a message: byte 0 the LED, byte 2 its brightness): to the panel, past the LED manager
    "PATTERN_PAGES": 0xC006758C,  # -> r0 the object that keeps the page of the pattern menu, screen 3
    "PATTERN_PAGE": 0xC007D3C0,  # (r0 that object, r1 page)
    "PART_PAGES": 0xC0065AB4,    # -> r0 the same for the part menu, screen 7
    "PART_PAGE": 0xC007BFD0,     # (r0 that object, r1 page)
}


def at(word):
    """The address of a word of the block."""
    return BLOCK + WORDS[word][0]


def constants():
    """The block as assembler constants: BLD the block, BLD_<word> the offsets. script_bootmenu.s has the names BM_ and bm_."""
    lines = [f".equ BLD, {BLOCK:#x}", f".equ BLD_MAGIC_AT, {MAGIC_AT:#x}", f".equ BLD_MAGIC, {MAGIC:#x}",
             f".equ BLD_SWAP_MARK, {SWAP_MARK:#x}", f".equ BLD_SWITCH_MARK, {SWITCH_MARK:#x}",
             f".equ BLD_LEASE, {LEASE:#x}", f".equ BLD_LEASE_END, {LEASE_END:#x}", f".equ BLD_HEAD, {HEAD_PATTERN:#x}",
             f".equ BLD_ROWS, {TABLE:#x}", f".equ BLD_FOLLOW, {FOLLOW:#x}", f".equ BLD_PRESET, {PRESET:#x}", f".equ BLD_PRESETS, {PRESETS:#x}",
             f".equ BLD_ROW_BYTES, {ROW_BYTES}", f".equ BLD_MAX_STEPS, {MAX_STEPS}",
             f".equ BLD_PATTERN_BYTES, {PATTERN_BYTES:#x}"]
    lines += [f".equ BLD_SWAP, {SWAP_STATE:#x}"] + [f".equ SW_{name}, {offset:#x}" for name, offset in SWAP_WORDS.items()]
    lines += [f".equ BLD_{name}, {address:#x}" for name, address in FIRMWARE.items()]
    return "\n".join(lines + [f".equ BLD_{name}, {offset:#x}" for name, (offset, _) in WORDS.items()]) + "\n"


def present(payload):
    """True when the payload (a VSB without its header) carries the patch."""
    return struct.unpack_from("<I", payload, MAGIC_AT - RAM)[0] == MAGIC


def build_patch(vsb):
    """The patch as a dict; `vsb` is the user's file, read to see that the block is free there."""
    start = BLOCK - RAM + HEADER
    if vsb[start:start + BLOCK_END - BLOCK] != b"\xff" * (BLOCK_END - BLOCK):
        raise SystemExit(f"{BLOCK:#x}..{BLOCK_END:#x} is not free in this VSB")
    return {
        "format": "gelumpe-patch", "version": 1, "id": "build-mode",
        "name": "Build Mode",
        "builds": ["hacktribe", "stock"],
        "changes": [
            {"file": MAGIC_AT - RAM + HEADER, "bytes": struct.pack("<I", MAGIC).hex(), "expect": hashlib.sha256(b"\xff" * 4).hexdigest(),
             "note": "the mark the menu looks for: with it, the sample swap and the pattern switch in the set the page BUILD MODE is there"},
        ],
        "ram": [
            {"at": f"0x{BLOCK:08X}", "length": BLOCK_BYTES,
             "what": "Build Mode: whether it is open, its page and options, the steps, the order to the sample swap, the keys counted for the UI task",
             "source": "tools/patch/build_mode.py:WORDS"},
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
