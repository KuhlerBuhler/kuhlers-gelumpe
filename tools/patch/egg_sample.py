# SPDX-License-Identifier: GPL-2.0-or-later
"""Builds the egg-sample patch: the sample BLECH that the egg on the page VERSION (script_egg.s) loads onto sample 500 (index 499)
for firmware 2.02, Hacktribe and Korg's own build (docs/hintergrund/firmware-extras.md, Sample 500).

The sound is data/egg/blech.wav (Pascal's own recording, mono, 32 kHz, 16 bit, 1 s). It goes into the image as 4-bit IMA ADPCM,
16,000 bytes, spread over several free runs of the image: no run of the set is that large on Hacktribe. A table in front of the
code names each piece (address, length); the decoder walks them in order and carries its state across.

Nothing is reserved for the sample. At the unlock the runtime calls egg_load through the entry at EGG_CODE:

- the sequencer runs or SAMPLE EDIT is busy: 3, nothing changes;
- index 499 already holds a loaded sample (the egg's from an earlier unlock, or one the user imported there): 1;
- the DSP memory has less than the 64,000 bytes free (0xC004E218): 2, nothing changes;
- else the firmware's work buffer (0xC00369F0) takes the decoded PCM and behind it a 1172-byte sample record, the firmware's own
  import (0xC004EDF0) places it on 499 as the loader does with a sample of e2sSample.all, and the DSP writer (0xC004EF28) moves the
  PCM to the address the import gave: 0.

Once the egg is unlocked (Global byte 251, script_egg.s) the start loads it again each time, right after e2sSample.all
(egg_sample_boot in script_egg_sample.s, called from the runtime's start hook in the command task); without room it stays off
without a message. The sample never goes into e2sSample.all, so it cannot be passed on with the file: BLECH's card writer only
takes 500 to 998, and EXPORT ALL SAMPLE asks 0xC004EBD4 for each slot twice (EXPORT_SITES: the pass that builds the file's
index, then the pass that writes the samples), where egg_export answers "nothing to export" for 499 while it holds the egg's sample (the DSP address the import gave, kept at EGG_DSP_AT, and loaded).
It answers the same for 498 while that holds the wave of DRAW WAVE (script_paint_osc.s keeps its DSP address at PAINT_DSP_AT),
and egg_pick (PICK_SITE) steps the destination of IMPORT SAMPLE over samples 499 and 500, so no import lands on DRAW WAVE's slot or
the egg's.

The voice asks for a slot's entry at 0xC0099788, which gives nothing for 421 to 499. On Hacktribe this patch replaces its
`cmp r0, #0x1A4` with egg_voice, which lets 498 and 499 through as well; on Korg's build ht-osc has that instruction already
and its ho_voice lets them through (ht_osc.py). The blue Electribe 2 (synth) gets nothing: its runtime has an empty egg_sample_load.

    python3 tools/patch/egg_sample.py --vsb SYSTEM.VSB [--out data/patches/egg-sample.json]
"""

import argparse
import hashlib
import json
import struct
import sys
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import arm  # noqa: E402

HEADER = 0x100
RAM = 0xC0000000
HACKTRIBE_CODE = (0x170100, 0x40)    # erased in Korg's own build, same rule as src/firmware.mjs buildOf
ROOT = Path(getattr(sys, "_MEIPASS", "") or Path(__file__).resolve().parents[2])   # the app's frozen service unpacks its data files here
WAV = ROOT / "data" / "egg" / "blech.wav"

EGG_CODE = 0xC01AD200                # the entry the runtime calls (script_egg_sample.s), the same in both builds
EGG_MAGIC = 0x53474745               # "EGGS" at EGG_CODE + 4
SLOT = 499                           # sample 500
DRAW_SLOT = 498                      # sample 499: DRAW WAVE (script_paint_osc.s)
PAINT_DSP_AT = 0xC018F734            # word: DRAW WAVE's DSP byte address (script_hooks.py PAINT + 4), FF before its start
RATE = 32000
NAME = "BLECH"
CATEGORY = 17                        # User (Hacktribe shows [Wave])
RECORD = 0x494                       # the sample record the import takes (esli)
TEMPLATE = 80                        # its first bytes carry every field that is not zero (tools/emu/sampleset.py esli)

EGG_DSP_AT = EGG_CODE + 16           # word: the DSP byte address of the egg's sample since this start, 0 none (the image's RAM copy)
# bl 0xC004EBD4 in EXPORT ALL SAMPLE's two loops over the slots, the same in both builds: the index (0xC0039ECC), the samples
# (0xC0039FF8). Both must skip 499, or the index would name an offset that holds no sample of 499.
EXPORT_SITES = {0xC0039EE8: 0xEB005339, 0xC003A020: 0xEB0052EB}
EXPORT_ENTRY = 0xC004EBD4            # (slot, record, ...) -> 0 when the slot has nothing to export

VOICE_SITE = 0xC00997A4              # cmp r0, #0x1A4 in the voice's slot lookup 0xC0099788
VOICE_WAS = 0xE3500F69
PICK_SITE = 0xC006A25C               # str r1, [r4] in IMPORT SAMPLE's destination selector (import_slots.py): r1 the new display number
PICK_WAS = 0xE5841000

# The free runs the pieces go into, in this order: the run with the code first (it starts at EGG_CODE), then the largest. Measured
# against the BLECH set with lang-de on develop (free runs of data/patch-ram.mjs minus what the set writes or declares); the area
# 0xC016DC00..0xC0170000 stays to lang-de. The set's overlap test (test/patch-ram.test.mjs) fails when a patch grows into one.
RUNS = {
    "hacktribe": [(EGG_CODE, 0xC01ADF00), (0xC014F000, 0xC014FC00), (0xC01A4080, 0xC01A4A00), (0xC01A3220, 0xC01A3C00),
                  (0xC0181A50, 0xC0181F00), (0xC018BF90, 0xC018C400), (0xC01AC840, 0xC01ACC00), (0xC0183490, 0xC0183800),
                  (0xC01885D0, 0xC0188800), (0xC018FF00, 0xC0190100), (0xC01AC620, 0xC01AC800), (0xC0173E30, 0xC0174000)],
    "stock": [(EGG_CODE, 0xC01ADF00), (0xC0145E40, 0xC014EE00)],
}
LANG = (0xC016DC00, 0xC0170000)

STEPS = (7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41, 45, 50, 55, 60, 66, 73, 80, 88, 97, 107, 118,
         130, 143, 157, 173, 190, 209, 230, 253, 279, 307, 337, 371, 408, 449, 494, 544, 598, 658, 724, 796, 876, 963, 1060, 1166,
         1282, 1411, 1552, 1707, 1878, 2066, 2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358, 5894, 6484, 7132, 7845,
         8630, 9493, 10442, 11487, 12635, 13899, 15289, 16818, 18500, 20350, 22385, 24623, 27086, 29794, 32767)
ADJUST = (-1, -1, -1, -1, 2, 4, 6, 8)


def read_wav(path=WAV):
    """The samples of a mono 16-bit WAV at RATE."""
    with wave.open(str(path), "rb") as w:
        if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, RATE):
            raise ValueError(f"{path} must be mono, 16 bit, {RATE} Hz")
        raw = w.readframes(w.getnframes())
    return list(struct.unpack(f"<{len(raw) // 2}h", raw))


def step(state, nibble):
    """One IMA ADPCM nibble: (prediction, index) -> the new state; the prediction is the sample."""
    pred, index = state
    s = STEPS[index]
    diff = s >> 3
    if nibble & 4:
        diff += s
    if nibble & 2:
        diff += s >> 1
    if nibble & 1:
        diff += s >> 2
    pred = pred - diff if nibble & 8 else pred + diff
    pred = max(-32768, min(32767, pred))
    index = max(0, min(88, index + ADJUST[nibble & 7]))
    return pred, index


def encode(samples, start=(0, 0)):
    """samples -> (ADPCM bytes, low nibble first). The encoder follows the decoder's own state, so the two never drift."""
    state = start
    nibbles = []
    for x in samples:
        s = STEPS[state[1]]
        diff = x - state[0]
        n = 0
        if diff < 0:
            n, diff = 8, -diff
        for bit in (4, 2, 1):
            if diff >= s:
                n |= bit
                diff -= s
            s >>= 1
        nibbles.append(n)
        state = step(state, n)
    if len(nibbles) & 1:
        nibbles.append(0)
    return bytes(nibbles[i] | nibbles[i + 1] << 4 for i in range(0, len(nibbles), 2))


def decode(data, count, start=(0, 0)):
    """The reference decoder: count samples from ADPCM bytes."""
    state = start
    out = []
    for b in data:
        for n in (b & 15, b >> 4):
            if len(out) == count:
                return out
            state = step(state, n)
            out.append(state[0])
    return out


def record_template():
    """The first TEMPLATE bytes of the sample record for 499; the runtime copies the slot's wave number to +0x14."""
    data = RATE * 2
    out = bytearray(TEMPLATE)
    struct.pack_into("<H", out, 0, SLOT)
    out[2:18] = NAME.encode("ascii").ljust(16, b"\0")
    struct.pack_into("<H", out, 18, CATEGORY)
    out[25], out[27] = 0x7F, 1
    struct.pack_into("<H", out, 34, 0x42E6)
    struct.pack_into("<H", out, 36, 0xFFFF)
    struct.pack_into("<I", out, 44, data - 2)           # loop
    struct.pack_into("<I", out, 48, data - 2)           # end
    out[52] = 1                                         # one shot
    struct.pack_into("<I", out, 60, data)
    out[64], out[67] = 1, 1
    struct.pack_into("<H", out, 68, 0x04B0)
    struct.pack_into("<I", out, 72, RATE)
    struct.pack_into("<H", out, 78, SLOT)
    return bytes(out)


def source(count, start, chunks):
    steps = list(STEPS) + [0]
    step_words = "\n".join("    .word " + ", ".join(f"{steps[i] | steps[i + 1] << 16:#x}" for i in range(j, min(j + 8, len(steps)), 2))
                           for j in range(0, len(steps), 8))
    table = "\n".join(f"    .word {a:#x}, {n}" for a, n in chunks)
    tmpl = record_template()
    tmpl_words = "\n".join("    .word " + ", ".join(f"{w:#x}" for w in struct.unpack_from("<4I", tmpl, i)) for i in range(0, TEMPLATE, 16))
    return f"""
.equ SLOT, {SLOT}
.equ NAMES, 0xC047B08C              ; the firmware's name table, 32 bytes a slot: +0x12 the wave number
.equ META, 0xC036AD88               ; its metadata, 0x45C a physical index: +11 1 when loaded
.equ TRANSPORT, 0xC06BC318          ; not 0 while the sequencer plays or records
.equ SE_BUSY, 0xC0345EC4            ; byte: SAMPLE EDIT is busy
.equ PANEL, 0xC033E6F8
.equ PCM_BYTES, {count * 2}
.equ SAMPLES, {count}
.org {EGG_CODE:#x}
    b egg_load
    .word {EGG_MAGIC:#x}
    b egg_decode
    b egg_voice
    .word 0                         ; EGG_DSP_AT

; -> r0 0 when the sample now lies on 499, 1 when 499 already holds a loaded sample, 2 when the DSP memory has no room for it,
; 3 when the sequencer runs or SAMPLE EDIT is busy. Keeps r4 to r11.
egg_load:
    push {{r4, r5, r6, lr}}
    sub sp, sp, #8
    ldr r0, =TRANSPORT
    ldr r0, [r0]
    cmp r0, #0
    bne egg_load_busy
    ldr r0, =SE_BUSY
    ldrb r0, [r0]
    cmp r0, #0
    bne egg_load_busy
    bl egg_loaded
    cmp r0, #0
    movne r0, #1
    bne egg_load_out
    bl 0xC004E218                   ; -> the free DSP bytes
    ldr r1, =PCM_BYTES
    cmp r0, r1
    blo egg_load_room
    mov r0, sp
    bl 0xC00369F0                   ; -> the work buffer
    mov r4, r0
    bl egg_decode
    ldr r5, =PCM_BYTES
    add r5, r4, r5                  ; the record behind the PCM
    mov r0, #0
    ldr r1, ={RECORD:#x}
egg_load_zero:
    subs r1, r1, #4
    str r0, [r5, r1]
    bne egg_load_zero
    ldr r2, =egg_template
    mov r1, #0
egg_load_copy:
    ldr r0, [r2, r1]
    str r0, [r5, r1]
    add r1, r1, #4
    cmp r1, #{TEMPLATE}
    blo egg_load_copy
    ldr r0, =NAMES + {SLOT * 32 + 0x12:#x}
    ldrh r0, [r0]                   ; the slot's wave number: the import keeps its mapping
    strh r0, [r5, #0x14]
    mov r0, r5
    bl 0xC004EDF0                   ; the import: DSP memory, names, play table, metadata -> 1 placed
    cmp r0, #0
    beq egg_load_refused
    ldr r1, [r5, #0x38]             ; the DSP byte address the import gave
    ldr r0, ={EGG_DSP_AT:#x}
    str r1, [r0]                    ; EXPORT ALL leaves this sample out (egg_export)
    mov r0, r4
    ldr r2, =SAMPLES
    bl 0xC004EF28                   ; (buffer, DSP byte address, words)
    bl 0xC0036A08                   ; the work buffer back
    mov r0, #0
    b egg_load_out
egg_load_refused:
    bl 0xC0036A08
egg_load_room:
    mov r0, #2
    b egg_load_out
egg_load_busy:
    mov r0, #3
egg_load_out:
    add sp, sp, #8
    pop {{r4, r5, r6, pc}}

; -> r0 1 when 499 holds a loaded sample (its metadata says loaded, as the import checks) or an oscillator. Clobbers r1 to r3, r12.
egg_loaded:
    push {{lr}}
    ldr r0, =NAMES + {SLOT * 32 + 0x12:#x}
    ldrh r0, [r0]
    cmp r0, #0x31
    movls r0, #1
    popls {{pc}}
    sub r0, r0, #50
    bl 0xC004E2F0                   ; (wave number minus 50) -> the physical index
    ldr r1, =0x45C
    ldr r2, =META
    mla r0, r1, r0, r2
    ldrb r0, [r0, #11]
    cmp r0, #1
    movne r0, #0
    pop {{pc}}

; Replaces bl 0xC004EBD4 in EXPORT ALL SAMPLE's two loops (r0 the slot, r1 to r3 and one word on the stack its arguments): 499 while it
; holds the egg's sample has nothing to export, so e2sSample.all never carries it; every other slot goes to the firmware.
egg_export:
    push {{r0-r4, lr}}
    ldr r4, ={EGG_DSP_AT:#x}
    ldr r1, =SLOT
    cmp r0, r1
    ldrne r4, ={PAINT_DSP_AT:#x}    ; 498: DRAW WAVE's wave
    subne r1, r1, #{SLOT - DRAW_SLOT}
    cmpne r0, r1
    bne egg_export_native
    bl egg_row
    cmp r0, #0
    beq egg_export_native
    ldr r0, [r0]                    ; the row's DSP byte address
    ldr r1, [r4]
    cmp r0, r1
    bne egg_export_native
    pop {{r0-r4, lr}}
    mov r0, #0
    bx lr
egg_export_native:
    pop {{r0-r4, lr}}
    b {EXPORT_ENTRY:#x}

; r0 = slot -> r0 the metadata row of its sample when that is loaded, else 0 (an oscillator, nothing loaded). Clobbers r1 to r3, r12.
egg_row:
    push {{lr}}
    ldr r1, =NAMES + 0x12
    add r1, r1, r0, lsl #5
    ldrh r0, [r1]
    cmp r0, #0x31
    movls r0, #0
    popls {{pc}}
    sub r0, r0, #50
    bl 0xC004E2F0                   ; (wave number minus 50) -> the physical index
    ldr r1, =0x45C
    ldr r2, =META
    mla r0, r1, r0, r2
    ldrb r1, [r0, #11]
    cmp r1, #1
    movne r0, #0
    pop {{pc}}

; replaces str r1, [r4] in IMPORT SAMPLE's destination selector (r1 the new display number after the wrap, [r4] the old one):
; sample 499 is DRAW WAVE's and sample 500 the egg's, the selector steps over both in the direction it went, to 501 going up and
; to 498 going down, also when a fast turn lands on either. r3 is free here (the selector loads it again at 0xC006A260).
egg_pick:
    ldr r12, ={DRAW_SLOT + 1}
    sub r3, r1, r12
    cmp r3, #1
    bhi egg_pick_store              ; neither 499 nor 500
    ldr r3, [r4]
    cmp r3, r1
    addlt r1, r12, #2               ; turned up: 501
    subge r1, r12, #1               ; turned down: 498
egg_pick_store:
    str r1, [r4]
    bx lr

; r0 = destination: the sample's 16-bit PCM decoded from the pieces of egg_table -> r0 0 when all SAMPLES are written. Keeps r4 to r11.
egg_decode:
    push {{r4-r11, lr}}
    mov r4, r0
    ldr r12, =egg_table
    ldr r5, [r12]
    ldr r6, [r12, #4]
    ldr r7, [r12, #8]
    ldr r9, [r12, #12]
    add r8, r12, #16
    mov r3, #0x8000
egg_dec_chunk:
    subs r9, r9, #1
    bmi egg_dec_done
    ldmia r8!, {{r10, r11}}
egg_dec_byte:
    subs r11, r11, #1
    bmi egg_dec_chunk
    ldrb r12, [r10], #1
    and r0, r12, #15
    bl egg_nib
    subs r5, r5, #1
    beq egg_dec_done
    mov r0, r12, lsr #4
    bl egg_nib
    subs r5, r5, #1
    bne egg_dec_byte
egg_dec_done:
    mov r0, r5
    pop {{r4-r11, pc}}

; r0 = nibble, r4 = destination, r6 = prediction, r7 = step index, r3 = 0x8000: one sample to [r4], r4 moves on. Clobbers r1, r2.
egg_nib:
    ldr r1, =egg_steps
    add r1, r1, r7, lsl #1
    ldrh r1, [r1]
    mov r2, r1, lsr #3
    tst r0, #4
    addne r2, r2, r1
    tst r0, #2
    addne r2, r2, r1, lsr #1
    tst r0, #1
    addne r2, r2, r1, lsr #2
    tst r0, #8
    subne r6, r6, r2
    addeq r6, r6, r2
    cmp r6, r3
    subge r6, r3, #1
    cmn r6, r3
    rsblt r6, r3, #0
    strh r6, [r4], #2
    ldr r1, =egg_adjust
    and r2, r0, #7
    ldrsb r2, [r1, r2]
    adds r7, r7, r2
    movmi r7, #0
    cmp r7, #88
    movgt r7, #88
    bx lr

; replaces cmp r0, #0x1A4 in the voice's slot lookup (Hacktribe): the same flags, but 498 and 499 count as slots with an entry
egg_voice:
    ldr r12, =SLOT
    cmp r0, r12
    subne r12, r12, #{SLOT - DRAW_SLOT}
    cmpne r0, r12
    cmpne r0, #0x1A4
    bx lr
.pool
.align 4
egg_table:
    .word SAMPLES, {start[0] & 0xFFFFFFFF:#x}, {start[1]}, {len(chunks)}
{table}
egg_steps:
{step_words}
egg_adjust:
    .byte {", ".join(f"{a & 0xFF:#x}" for a in ADJUST)}
egg_template:
{tmpl_words}
"""


def assemble(count, start, chunks):
    code = arm.assemble(source(count, start, chunks))
    (at, data), = code.sections
    return at, data, code.symbols


def place(blob, build, count, start=(0, 0)):
    """The code, then the blob spread over RUNS[build] -> (code, symbols, [(address, bytes)])."""
    runs = RUNS[build]
    n = 1
    while True:
        at, code, symbols = assemble(count, start, [(0, 0)] * n)
        pieces = []
        left = blob
        first = (at + len(code) + 3) & ~3
        for i, (lo, hi) in enumerate(runs):
            lo = first if i == 0 else lo
            if not left:
                break
            take = min(hi - lo, len(left))
            if take > 0:
                pieces.append((lo, left[:take]))
                left = left[take:]
        if left:
            raise ValueError(f"{build}: {len(left)} bytes of the sample find no free run")
        if len(pieces) == n:
            at, code, symbols = assemble(count, start, [(a, len(b)) for a, b in pieces])
            return code, symbols, pieces
        n = len(pieces)


def file_offset(address):
    return address - RAM + HEADER


def sha(data):
    return hashlib.sha256(data).hexdigest()


def build_of(raw):
    run = raw[HACKTRIBE_CODE[0]:HACKTRIBE_CODE[0] + HACKTRIBE_CODE[1]]
    if run != b"\xff" * HACKTRIBE_CODE[1]:
        return "hacktribe"
    if raw[0x10:0x13] == b"E2\0":
        raise ValueError("the synth has no user samples")
    return "stock"


def bl_word(at, target):
    return 0xEB000000 | (((target - (at + 8)) >> 2) & 0xFFFFFF)


def build_patch(raw, build=None, wav=WAV):
    build = build or build_of(raw)
    samples = read_wav(wav)
    blob = encode(samples)
    code, symbols, pieces = place(blob, build, len(samples))

    def was(addr, n):
        return raw[file_offset(addr):file_offset(addr) + n]

    writes = [(EGG_CODE, code)] + pieces
    for addr, data in writes:
        if LANG[0] < addr + len(data) and addr < LANG[1]:
            raise ValueError(f"{addr:#x} lies in the area of lang-de")
        if was(addr, len(data)) != b"\xff" * len(data):
            raise ValueError(f"{addr:#x}..{addr + len(data):#x} is not free in this {build} VSB")
    changes = [{"file": file_offset(EGG_CODE), "bytes": code.hex(), "expect": sha(was(EGG_CODE, len(code))),
                "note": "egg sample: the loader, the ADPCM decoder, the table of the pieces and the sample record of BLECH"}]
    changes += [{"file": file_offset(addr), "bytes": data.hex(), "expect": sha(was(addr, len(data))),
                 "note": f"egg sample: piece {i + 1} of {len(pieces)} of BLECH as ADPCM"} for i, (addr, data) in enumerate(pieces)]
    patch = {
        "format": "gelumpe-patch", "version": 1, "id": "egg-sample",
        "name": "Sample 500 des Ostereis",
        "builds": [build],
        "changes": changes,
        "hooks": [],
        "ram": [],
    }
    for site, word in EXPORT_SITES.items():
        if struct.unpack("<I", was(site, 4))[0] != word:
            raise ValueError(f"EXPORT ALL SAMPLE's loop is not where the patch expects it in this VSB ({site:#x})")
        changes.append({"file": file_offset(site), "bytes": struct.pack("<I", bl_word(site, symbols["egg_export"])).hex(),
                        "expect": sha(was(site, 4)), "note": "EXPORT ALL SAMPLE asks egg_export for each slot: the egg's sample on 499 stays out of the file"})
        patch["hooks"].append({"site": f"0x{site:08X}", "kind": "instruction", "chain": "egg-sample", "position": "replace",
                               "swallow": False, "note": "EXPORT ALL SAMPLE leaves the egg's sample on 499 out of e2sSample.all"})
    if struct.unpack("<I", was(PICK_SITE, 4))[0] != PICK_WAS:
        raise ValueError(f"IMPORT SAMPLE's destination selector is not where the patch expects it in this VSB ({PICK_SITE:#x})")
    changes.append({"file": file_offset(PICK_SITE), "bytes": struct.pack("<I", bl_word(PICK_SITE, symbols["egg_pick"])).hex(),
                    "expect": sha(was(PICK_SITE, 4)), "note": "IMPORT SAMPLE's destination selector calls egg_pick: it steps over samples 499 (DRAW WAVE) and 500 (the egg)"})
    patch["hooks"].append({"site": f"0x{PICK_SITE:08X}", "kind": "instruction", "chain": "egg-sample", "position": "replace",
                           "swallow": False, "note": "IMPORT SAMPLE's destination skips sample 499, the slot of DRAW WAVE"})
    patch["startPhase"] = [{"file": file_offset(EGG_CODE), "length": len(code),
                            "why": "once the egg is unlocked the start loads BLECH onto 499 right after e2sSample.all (egg_load)"}]
    if build == "hacktribe":
        if struct.unpack("<I", was(VOICE_SITE, 4))[0] != VOICE_WAS:
            raise ValueError(f"the voice's slot lookup is not where the patch expects it in this VSB ({VOICE_SITE:#x})")
        changes.append({"file": file_offset(VOICE_SITE), "bytes": struct.pack("<I", bl_word(VOICE_SITE, symbols["egg_voice"])).hex(),
                        "expect": sha(was(VOICE_SITE, 4)), "note": "the voice's slot lookup calls egg_voice: 498 and 499 have an entry as well"})
        patch["hooks"][:0] = [{"site": f"0x{VOICE_SITE:08X}", "kind": "instruction", "chain": "egg-sample", "position": "replace",
                           "swallow": False, "note": "the voice's slot lookup gives the entries of 498 and 499, DRAW WAVE's and the egg's samples"}]
        patch["startPhase"] = [
            {"file": file_offset(VOICE_SITE), "length": 4,
             "why": "the voice's slot lookup runs when the first pattern loads at start, which now calls egg_voice"},
            {"file": file_offset(EGG_CODE), "length": len(code),
             "why": "egg_voice runs with that call; once the egg is unlocked the start also loads BLECH onto 499 (egg_load)"},
        ]
    return patch


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--vsb", required=True, type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--wav", type=Path, default=WAV)
    a = p.parse_args()
    raw = a.vsb.read_bytes()
    if len(raw) != 0x200100:
        raise SystemExit("a VSB has 0x200100 bytes")
    text = json.dumps(build_patch(raw, wav=a.wav), indent=1) + "\n"
    if a.out:
        a.out.write_text(text)
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
