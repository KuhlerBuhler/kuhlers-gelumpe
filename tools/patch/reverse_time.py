# SPDX-License-Identifier: GPL-2.0-or-later
"""Builds the reverse-time patch: the master effect Reverse plays in time, whenever the pad is touched (docs/effekt-katalog.md).

Korg's looper unit (0x3F) can play the last moments backwards (loop_type 1), but it starts where the finger comes down. While the
sequencer runs, this patch gives the touch to the effect on the grid instead: the time is cut into slots, the even ones play
normally, the odd ones start the loop at their first tick and end it at their last. So every second slot is the one before it,
backwards. X sets the length of a slot: 4, 2, 1 or half a step. The slots count from the start of the bar. Letting go ends the
effect at once, and with the sequencer standing the touch goes through as it is.

It acts on a master preset whose unit is 0x3F with loop_type 1 stored (the factory Looper stores 0), every other effect gets the
touch untouched.

    python3 tools/patch/reverse_time.py --vsb SYSTEM.VSB [--out data/patches/reverse-time.json]
    python3 tools/patch/reverse_time.py --vsb blue/SYSTEM.VSB --build synth [--out data/patches/reverse-time-synth.json]

Four hooks:
  touch and Y      0xC0097F8C and 0xC0097F64, the jumps to 0xC003EF2C (source, value), which puts a source of the preset's map (0 the
                   touch, 1 X, 2 Y) into the effect; the finger, the motion playback and the plugins all end there
  sequencer tick   0xC005F354 and 0xC005F518, the two calls of 0xC005E914 in the SeqTask (every 2 ms)

The loop itself stays at loop_length 127: the unit takes 8 steps and halves them until they are no longer than half a second, and a
slot is at most that long. With a shorter loop_length the unit starts one loop too early (both measured 2027-01-02).
"""

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import arm  # noqa: E402
import ramdecl  # noqa: E402
import synthaddr  # noqa: E402

HEADER = 0x100
RAM = 0xC0000000

CODE_AT = 0xC01E0900            # free (FF) in all three images, behind the chain recording (tools/patch/rec_chain.py)
CODE_END = 0xC01E0C00
STATE = 0xC01E0C00              # RAM only, FF at power-on
STATE_END = 0xC01E0C0C

TOUCH_JUMP = 0xC0097F8C
Y_JUMP = 0xC0097F64
FX_SOURCE = 0xC003EF2C
TICK_CALL_A = 0xC005F354
TICK_CALL_B = 0xC005F518
SEQ_TICK = 0xC005E914
FIRMWARE_PLACES = ["TOUCH_JUMP", "Y_JUMP", "FX_SOURCE", "TICK_CALL_A", "TICK_CALL_B", "SEQ_TICK"]
BUILD = "hacktribe"

SOURCE = """
.equ PATPTR, 0xC033E6A4         ; the pattern object
.equ MFX_TYPE, 0x41             ; in it: the master effect, 0 the first
.equ CONTROLS, 0xC00263E0       ; () -> the object that holds what the effect's controls are set to
.equ CONTROLS_MFX, 0x4000       ; added to it:
.equ C_TOUCH, 0x20              ; 1 while the pad is touched, held or played by a motion
.equ C_X, 0x22                  ; 0 to 126
.equ C_Y, 0x23
.equ GETTER_MFX, 0xC003E750     ; (number): the record of a master preset
.equ REC_UNIT, 446              ; in a record: the unit, and the stored value of the looper's loop_type
.equ REC_LOOP_TYPE, 461
.equ UNIT_LOOPER, 0x3F
.equ TRANSPORT, 0xC06BC318      ; 0 while the sequencer stands
.equ TEMPO, 0xC0691518          ; in tenths of a BPM
.equ BEATS_LEFT, 0xC0690DCC     ; byte: quarters left in the bar, 4 to 1
.equ STEPS_LEFT, 0xC068FC6E     ; byte: steps left in the quarter, with the running one
.equ STEP_LEFT, 0xC068FC80      ; 96 to 1, what is left of the step
.equ TICK_DIV, 0xC06900A0       ; ticks for each of those 96
.equ QUARTER, 2304              ; ticks
.equ HALF_STEP, 288
.equ FX_SOURCE, @FX_SOURCE@
.equ SOURCE_TOUCH, 0
.equ SOURCE_Y, 2
.equ TOUCHED, 0x3F8000          ; 127 << 15
.equ STATE, @STATE@
.equ S_OUT, 0                   ; 1 while the effect has the touch
.equ S_BLOCK, 4                 ; the half step of the bar last seen, 0 to 31
.equ S_TYPE, 8                  ; the master effect last seen
.equ SEQ_TICK, @SEQ_TICK@

.org @CODE_AT@

; r0 = SOURCE_TOUCH, r1 = TOUCHED or 0, on the way to the effect.
rev_touch:
    push {r0, r1, r4, lr}
    ldr r4, =STATE
    cmp r1, #0
    beq rev_touch_now
    bl rev_waits
    popeq {r0, r1, r4, pc}      ; rev_tick starts it on the grid
    mov r1, #1
rev_touch_now:
    str r1, [r4, #S_OUT]
    pop {r0, r1, r4, lr}
    b FX_SOURCE

; r0 = SOURCE_Y, r1 = the value. Y is the loudness of the loop: in a normal slot it would let the loop be heard.
rev_y:
    push {r0, r1, r4, lr}
    ldr r4, =STATE
    ldr r0, [r4, #S_OUT]
    cmp r0, #1
    beq rev_y_now
    bl rev_waits
    popeq {r0, r1, r4, pc}
rev_y_now:
    pop {r0, r1, r4, lr}
    b FX_SOURCE

; eq while the sequencer runs and the master effect is the reversed looper. Clobbers r0 to r3 and r12.
rev_waits:
    push {lr}
    ldr r0, =TRANSPORT
    ldr r0, [r0]
    cmp r0, #0
    blne rev_active
    cmp r0, #1
    pop {pc}

; r0 = 1 while the master effect is a looper stored as reversed. Clobbers r1 to r3 and r12.
rev_active:
    push {lr}
    ldr r0, =PATPTR
    ldr r0, [r0]
    cmp r0, #0
    popeq {pc}
    ldrb r0, [r0, #MFX_TYPE]
    and r0, r0, #0x7F
    bl GETTER_MFX
    ldrb r1, [r0, #REC_UNIT]
    cmp r1, #UNIT_LOOPER
    ldrbeq r1, [r0, #REC_LOOP_TYPE]
    cmpeq r1, #1
    mov r0, #0
    moveq r0, #1
    pop {pc}

; r1 = X -> r0 = the length of a slot in half steps, no longer than the loop. Clobbers r2 and r3.
rev_length:
    mov r0, #8
    cmp r1, #32
    movhs r0, #4
    cmp r1, #80
    movhs r0, #2
    cmp r1, #104
    movhs r0, #1
    ldr r2, =TEMPO
    ldr r2, [r2]
rl_fit:
    mov r3, #150                ; tenths of a BPM for each half step: half a second
    mul r3, r0, r3
    cmp r3, r2
    bxls lr
    movs r0, r0, lsr #1
    bne rl_fit
    mov r0, #1
    bx lr

; r0 = the half step of the bar the sequencer is in, 0 to 31. Clobbers r1 to r3.
rev_position:
    ldr r0, =STEPS_LEFT
    ldrb r0, [r0]
    sub r0, r0, #1
    mov r1, #96
    mul r2, r0, r1
    ldr r0, =STEP_LEFT
    ldr r0, [r0]
    add r0, r0, r2
    ldr r1, =TICK_DIV
    ldr r1, [r1]
    mul r2, r0, r1              ; the ticks left in the quarter
    rsbs r2, r2, #QUARTER
    movlo r2, #0
    ldr r0, =BEATS_LEFT
    ldrb r0, [r0]
    rsb r0, r0, #4
    mov r0, r0, lsl #3
rp_half:
    subs r2, r2, #HALF_STEP
    addhs r0, r0, #1
    bhi rp_half
    and r0, r0, #31
    bx lr

; In place of the sequencer tick.
rev_tick:
    push {r4, r5, r6, r7, lr}
    sub sp, sp, #4
    bl SEQ_TICK
    ldr r6, =STATE
    bl CONTROLS
    add r7, r0, #CONTROLS_MFX
    ldr r0, =PATPTR
    ldr r0, [r0]
    cmp r0, #0
    beq rt_out
    ldrb r0, [r0, #MFX_TYPE]
    ldr r1, [r6, #S_TYPE]
    cmp r0, r1
    strne r0, [r6, #S_TYPE]
    ldrbne r0, [r7, #C_TOUCH]   ; the firmware has set up the new effect with the touch as it is
    strne r0, [r6, #S_OUT]
    ldr r0, =TRANSPORT
    ldr r0, [r0]
    cmp r0, #0
    beq rt_out
    bl rev_position             ; also without a touch, so that one in the middle of a slot waits for the next
    ldr r1, [r6, #S_BLOCK]
    str r0, [r6, #S_BLOCK]
    cmp r0, r1
    beq rt_out
    mov r5, r0
    ldrb r0, [r7, #C_TOUCH]
    cmp r0, #0
    beq rt_out
    bl rev_active
    cmp r0, #0
    beq rt_out
    ldrb r1, [r7, #C_X]
    bl rev_length
    sub r1, r0, #1
    tst r5, r1
    bne rt_out                  ; inside a slot
    ands r4, r5, r0
    movne r4, #1
    ldr r0, [r6, #S_OUT]
    cmp r0, r4
    beq rt_out
    str r4, [r6, #S_OUT]
    mov r0, #SOURCE_TOUCH
    movs r1, r4
    ldrne r1, =TOUCHED
    bl FX_SOURCE
    cmp r4, #0
    beq rt_out
    ldrb r1, [r7, #C_Y]         ; the touch has set the loop to full loudness, Y turns it down
    mov r1, r1, lsl #15
    mov r0, #SOURCE_Y
    bl FX_SOURCE
rt_out:
    add sp, sp, #4
    pop {r4, r5, r6, r7, pc}

.align 4
.pool
"""


def use_build(build):
    """For the synth (the blue Electribe 2) the firmware's places have their own addresses (data/synth-map/)."""
    global BUILD
    BUILD = build
    synthaddr.use(globals(), FIRMWARE_PLACES, build)


def source():
    sampler = globals().get("_SAMPLER_ADDRESSES", {})
    text = SOURCE
    for name in ("STATE", "CODE_AT", "FX_SOURCE", "SEQ_TICK"):
        text = text.replace(f"@{name}@", f"{sampler.get(name, globals()[name]):#x}")
    return synthaddr.source(text, own=[(CODE_AT, CODE_END), (STATE, STATE_END)]) if BUILD == "synth" else text


def build_code():
    code = arm.assemble(source())
    (at, data), = code.sections
    return at, data, code.symbols


def file_offset(addr):
    return addr - RAM + HEADER


def branch(at, target, link=False):
    return struct.pack("<I", (0xEB000000 if link else 0xEA000000) | ((target - (at + 8)) >> 2) & 0xFFFFFF)


def build_patch(vsb, build="hacktribe"):
    use_build(build)
    at, code, symbols = build_code()
    if at != CODE_AT or at + len(code) > CODE_END:
        raise SystemExit(f"code is {len(code):#x} bytes, room for {CODE_END - CODE_AT:#x}")

    def was(addr, n):
        return vsb[file_offset(addr):file_offset(addr) + n]

    def sha(addr, n):
        return hashlib.sha256(was(addr, n)).hexdigest()

    for start, end in ((CODE_AT, CODE_END), (STATE, STATE_END)):
        if was(start, end - start) != b"\xff" * (end - start):
            raise SystemExit(f"{start:#x}..{end:#x} is not free in this VSB")
    # (place, what it leads to now, what it leads to then, a call, chain, position, swallows, note, why in the start phase)
    sets_up = "the firmware sets up the master effect when it loads the first pattern"
    ticks = "the SeqTask calls the sequencer tick from its first pass on"
    sites = [
        (TOUCH_JUMP, FX_SOURCE, "rev_touch", False, "before", True, "the touch waits for the grid while a reversed looper is the master effect and the sequencer runs", sets_up),
        (Y_JUMP, FX_SOURCE, "rev_y", False, "before", True, "Y of the reversed looper reaches the effect only while the loop plays", sets_up),
        (TICK_CALL_A, SEQ_TICK, "rev_tick", True, "after", False, "makes the original call, then switches the effect at the slots", ticks),
        (TICK_CALL_B, SEQ_TICK, "rev_tick", True, "after", False, "makes the original call, then switches the effect at the slots", ticks),
    ]
    for place, target, _, link, *_ in sites:
        if was(place, 4) != branch(place, target, link):
            raise SystemExit(f"{place:#x} does not lead to {target:#x} in this VSB")

    return {
        "format": "gelumpe-patch", "version": 1, "id": "reverse-time",
        "name": "Reverse spielt im Takt",
        "builds": ["synth"] if build == "synth" else ["hacktribe", "stock"],
        "changes": [
            {"file": file_offset(CODE_AT), "bytes": code.hex(), "expect": sha(CODE_AT, len(code)),
             "note": "the master effect Reverse: gives the touch to the effect on the grid of the bar"},
            *({"file": file_offset(place), "bytes": branch(place, symbols[to], link).hex(), "expect": sha(place, 4), "note": note}
              for place, _, to, link, _, _, note, _ in sites),
        ],
        "hooks": [
            {"site": f"{place:#010X}".replace("0X", "0x"), "kind": "call" if link else "instruction", "chain": "seq-tick" if link else "mfx-source",
             "position": position, "swallow": swallow, "note": note}
            for place, _, _, link, position, swallow, note, _ in sites
        ],
        "startPhase": [
            *({"file": file_offset(place), "length": 4, "why": why} for place, *_, why in sites),
            {"file": file_offset(CODE_AT), "length": len(code), "why": "at start the code makes the firmware's own calls and keeps its state words"},
        ],
        "ram": [ramdecl.area(STATE, STATE_END - STATE, "whether the effect has the touch, the half step of the bar and the effect last seen", "tools/patch/reverse_time.py:STATE")],
    }


def main():
    p = argparse.ArgumentParser(description="Builds the reverse-time patch")
    p.add_argument("--vsb", required=True, type=Path)
    p.add_argument("--build", choices=["hacktribe", "synth"], default="hacktribe", help="synth: the blue Electribe 2's file, with the places of data/synth-map/")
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
