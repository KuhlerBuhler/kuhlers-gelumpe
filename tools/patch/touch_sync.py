# SPDX-License-Identifier: GPL-2.0-or-later
"""Builds the touch-sync patch: a touch on the pad reaches the master effect on the grid of the bar (FEATURES > TOUCH BPM SYNC and
the master effect Reverse, docs/patcher.md).

With TOUCH BPM SYNC on 1/1, 1/2, 1/4, 1/8, 1/12 or 1/16 (OFF by default) a touch waits for the next such part of the bar while the
sequencer runs. Letting go acts at once, and with the sequencer standing the touch goes through as it is.

The effect Reverse is always on the grid, whatever the setting. It is Korg's looper unit (0x3F) with loop_type 1 stored, which plays
the last moments backwards from the touch on (the factory Looper stores 0). The time is cut into slots, and the loop starts anew with
each of them, so every slot is the one before it, backwards. The touch goes off just before a slot ends, not at its start, where the
next kick would be heard forwards for a moment. A slot is one kick beat long: four steps from 120 BPM on, two steps from 60 BPM on (a
170 BPM track written at 85 has its kick every two steps), one step below. The loop itself stays at loop_length 127: the unit takes 8
steps and halves them until they are no longer than half a second, and a slot is at most that long. With a shorter loop_length the
unit starts one loop too early (both measured 2027-01-02).

    python3 tools/patch/touch_sync.py --vsb SYSTEM.VSB [--out data/patches/touch-sync.json]
    python3 tools/patch/touch_sync.py --vsb blue/SYSTEM.VSB --build synth [--out data/patches/touch-sync-synth.json]

Three hooks:
  touch            0xC0097F8C, the jump to 0xC003EF2C (source, value), which puts a source of the preset's map (0 the touch) into the
                   effect; the finger, the motion playback and the plugins all end there
  sequencer tick   0xC005F354 and 0xC005F518, the two calls of 0xC005E914 in the SeqTask (every 2 ms)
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
STATE_END = 0xC01E0C10
TS_SETTING = STATE + 12         # the setting word the BLECH menu writes: 1 to 6 (1/1 to 1/16), anything else is off

TOUCH_JUMP = 0xC0097F8C
FX_SOURCE = 0xC003EF2C
TICK_CALL_A = 0xC005F354
TICK_CALL_B = 0xC005F518
SEQ_TICK = 0xC005E914
FIRMWARE_PLACES = ["TOUCH_JUMP", "FX_SOURCE", "TICK_CALL_A", "TICK_CALL_B", "SEQ_TICK"]
BUILD = "hacktribe"

SOURCE = """
.equ PATPTR, 0xC033E6A4         ; the pattern object
.equ MFX_TYPE, 0x41             ; in it: the master effect, 0 the first
.equ CONTROLS, 0xC00263E0       ; () -> the object that holds what the effect's controls are set to
.equ CONTROLS_MFX, 0x4000       ; added to it:
.equ C_TOUCH, 0x20              ; 1 while the pad is touched, held or played by a motion
.equ GETTER_MFX, 0xC003E750     ; (number): the record of a master preset
.equ REC_UNIT, 446              ; in a record: the unit, and the stored value of the looper's loop_type
.equ REC_LOOP_TYPE, 461
.equ UNIT_LOOPER, 0x3F
.equ TRANSPORT, 0xC06BC318      ; 0 stopped, 1 playing, 2 paused, 3 ready to record, 4 recording
.equ TEMPO, 0xC0691518          ; in tenths of a BPM
.equ BEATS_LEFT, 0xC0690DCC     ; byte: quarters left in the bar, 4 to 1
.equ STEPS_LEFT, 0xC068FC6E     ; byte: steps left in the quarter, with the running one
.equ STEP_LEFT, 0xC068FC80      ; 96 to 1, what is left of the step
.equ TICK_DIV, 0xC06900A0       ; ticks for each of those 96
.equ QUARTER, 2304              ; ticks
.equ FX_SOURCE, @FX_SOURCE@
.equ SOURCE_TOUCH, 0
.equ TOUCHED, 0x3F8000          ; 127 << 15
.equ STATE, @STATE@
.equ S_OUT, 0                   ; 1 while the effect has the touch
.equ S_POS, 4                   ; the place in the bar at the tick before, in ticks
.equ S_TYPE, 8                  ; the master effect last seen
.equ S_SETTING, 12              ; TS_SETTING
.equ GRIDS, 6
.equ SEQ_TICK, @SEQ_TICK@

.org @CODE_AT@

; r0 = SOURCE_TOUCH, r1 = TOUCHED or 0, on the way to the effect.
ts_touch:
    push {r0, r1, r4, lr}
    ldr r4, =STATE
    cmp r1, #0
    beq ts_touch_now
    bl ts_grid
    cmp r0, #0
    popne {r0, r1, r4, pc}      ; ts_tick gives it to the effect on the grid
    mov r1, #1
ts_touch_now:
    str r1, [r4, #S_OUT]
    pop {r0, r1, r4, lr}
    b FX_SOURCE

; -> r0 = the length of a slot in ticks, 0 where a touch acts at once; r1 = 1 when the effect gets the touch anew in each slot.
; Clobbers r2, r3 and r12.
ts_grid:
    push {r4, lr}
    mov r1, #0
    ldr r0, =TRANSPORT
    ldr r0, [r0]
    cmp r0, #1
    cmpne r0, #4
    movne r0, #0
    popne {r4, pc}
    bl ts_reverse
    cmp r0, #0
    beq ts_grid_setting
    mov r0, #2304               ; four steps, which last half a second at 120 BPM
    mov r1, #1200
    ldr r2, =TEMPO
    ldr r2, [r2]
ts_grid_fit:
    cmp r1, r2
    movhi r1, r1, lsr #1
    movhi r0, r0, lsr #1
    bhi ts_grid_fit
    mov r1, #1
    pop {r4, pc}
ts_grid_setting:
    ldr r2, =STATE
    ldr r2, [r2, #S_SETTING]
    sub r2, r2, #1
    cmp r2, #GRIDS
    ldrlo r3, =ts_grids
    ldrlo r0, [r3, r2, lsl #2]
    movhs r0, #0
    mov r1, #0
    pop {r4, pc}

; r0 = 1 while the master effect is a looper stored as reversed. Clobbers r1 to r3 and r12.
ts_reverse:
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

; r0 = the place in the bar in ticks. Clobbers r1 to r3.
ts_position:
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
    mov r1, #QUARTER
    mul r3, r0, r1
    add r0, r2, r3
    bx lr

; r1 / r0 -> r2. Clobbers r1.
ts_slot:
    mov r2, #0
ts_slot_next:
    subs r1, r1, r0
    addhs r2, r2, #1
    bhs ts_slot_next
    bx lr

; In place of the sequencer tick.
ts_tick:
    push {r4, r5, r6, r7, r8, lr}
    bl SEQ_TICK
    ldr r4, =STATE
    bl CONTROLS
    add r0, r0, #CONTROLS_MFX
    ldrb r5, [r0, #C_TOUCH]
    ldr r0, =PATPTR
    ldr r0, [r0]
    cmp r0, #0
    beq ts_tick_out
    ldrb r0, [r0, #MFX_TYPE]
    ldr r1, [r4, #S_TYPE]
    cmp r0, r1
    strne r0, [r4, #S_TYPE]
    strne r5, [r4, #S_OUT]      ; the firmware has set up the new effect with the touch as it is
    bl ts_position              ; also without a touch, so that one in the middle of a slot waits for the next
    mov r7, r0
    ldr r6, [r4, #S_POS]
    str r7, [r4, #S_POS]
    cmp r5, #0
    beq ts_tick_out
    bl ts_grid
    mov r8, r1
    mov r5, #1                  ; what the effect is to have from here on
    cmp r0, #0
    beq ts_tick_give            ; the sequencer was stopped or the setting went OFF while a touch waited
    ldr r1, [r4, #S_OUT]
    cmp r8, #0
    cmpne r1, #0
    beq ts_tick_wait
    subs r6, r7, r6             ; Reverse has the touch: it lets go where the next tick can reach the next slot
    movlo r6, #0
    add r6, r6, r7
    ldr r1, =TICK_DIV           ; one tick is longer than the other by up to this
    ldr r1, [r1]
    add r6, r6, r1
    mov r5, #0
    b ts_tick_compare
ts_tick_wait:
    cmp r7, r6                  ; the bar starts again, a slot as well when it is the whole bar
    blo ts_tick_give
ts_tick_compare:
    mov r1, r7
    bl ts_slot
    mov r7, r2
    mov r1, r6
    bl ts_slot
    cmp r7, r2
    beq ts_tick_out             ; inside a slot
ts_tick_give:
    ldr r0, [r4, #S_OUT]
    cmp r0, r5
    beq ts_tick_out
    str r5, [r4, #S_OUT]
    mov r0, #SOURCE_TOUCH
    movs r1, r5
    ldrne r1, =TOUCHED
    bl FX_SOURCE
ts_tick_out:
    pop {r4, r5, r6, r7, r8, pc}

.align 4
ts_grids:                       ; 1/1, 1/2, 1/4, 1/8, 1/12, 1/16 of a bar of four quarters
    .word 9216, 4608, 2304, 1152, 768, 576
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
    ticks = "the SeqTask calls the sequencer tick from its first pass on"
    sites = [
        (TOUCH_JUMP, FX_SOURCE, "ts_touch", False, "before", True,
         "with TOUCH BPM SYNC on or Reverse as the master effect the touch waits for the grid while the sequencer runs",
         "the firmware sets up the master effect when it loads the first pattern"),
        (TICK_CALL_A, SEQ_TICK, "ts_tick", True, "after", False, "makes the original call, then gives the effect the touch on the grid", ticks),
        (TICK_CALL_B, SEQ_TICK, "ts_tick", True, "after", False, "makes the original call, then gives the effect the touch on the grid", ticks),
    ]
    for place, target, _, link, *_ in sites:
        if was(place, 4) != branch(place, target, link):
            raise SystemExit(f"{place:#x} does not lead to {target:#x} in this VSB")

    return {
        "format": "gelumpe-patch", "version": 1, "id": "touch-sync",
        "name": "Touchpad im Takt",
        "builds": ["synth"] if build == "synth" else ["hacktribe", "stock"],
        "changes": [
            {"file": file_offset(CODE_AT), "bytes": code.hex(), "expect": sha(CODE_AT, len(code)),
             "note": "TOUCH BPM SYNC and the master effect Reverse: gives the touch to the effect on the grid of the bar"},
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
        "ram": [ramdecl.area(STATE, STATE_END - STATE, "whether the effect has the touch, the place in the bar, the effect last seen and TS_SETTING at +12 for the BLECH menu",
                             "tools/patch/touch_sync.py:STATE")],
    }


def main():
    p = argparse.ArgumentParser(description="Builds the touch-sync patch")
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
