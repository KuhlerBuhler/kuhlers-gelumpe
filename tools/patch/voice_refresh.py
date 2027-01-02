# SPDX-License-Identifier: GPL-2.0-or-later
"""Builds the voice-refresh patch (rest rate for steady parts, docs/messungen/2026-12-03-voice-refresh.md) for firmware 2.02 red, Hacktribe and Korg's own build.

The VoiceTask's round robin service visits every sounding part in turn, a single one every 0.5 ms: it asks the DSP
whether a voice ended (0xC009BA04) and sends the part's values again (0xC0096C88), whether they changed or not. With this
patch a part at rest gets only every REST_EVERY-th visit. A part is at rest when its last two refreshes sent only messages
the DSP already had, its flags show plain "sounding" (0x8000: no event, not the release phase 0x100) and its priority byte
is 0. A visit left out does not count against the service's budget of four refreshes, so the service goes on to the parts
that need one. Every visit that runs is the firmware's own, and so is every message: the patch never keeps a message back,
it only leaves whole visits out. What it costs: a value that changes without an event (a knob turned) and the end of a
voice are noticed up to REST_EVERY visits later, 4 ms with a visit every 0.5 ms.

Whether a refresh sent anything new is noted at the entry of the mailbox wrapper (0xC0014CE8): the periodic commands
(0, 0x2B, 0x2C, 0x2D, 0x30) are compared with the last message for the same DSP slot, every other command counts as new.
The wrapper's callers hold the DSP port (resource 1), so the table needs no lock of its own.

With EXIT held at power-on, and before the panel object exists, every hook runs only the firmware's code (docs/patcher.md,
"Notschalter"). The state needs no start value: the area is FF in the image, which reads as "not at rest".

    python3 tools/patch/voice_refresh.py --vsb SYSTEM.VSB [--out data/patches/voice-refresh.json]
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

CODE_AT = 0xC01D7000            # FF in the image on every build, the start of the 128 KiB kept for code (docs/patcher.md)
CODE_END = 0xC01D7240
STATE = 0xC01D7240              # +0 the "something new was sent" word, +0x10 per part the refreshes still owed before it rests,
STATE_SIZE = 0x40               # +0x20 per part the visits counted while it rests
OWED = 0x10
VISITS = 0x20
TABLE = 0xC01D7400              # the last message per DSP slot: 64 lines of 8 bytes for command 0, 32 each for 0x2B, 0x2C and
TABLE_SIZE = 0x700              # 0x2D (from +0x200), 16 lines of 32 bytes for 0x30 (from +0x500)

REST_EVERY = 8                  # a part at rest gets every 8th visit; a power of two

SEND = 0xC0014CE8               # the mailbox wrapper: r2 = the message's halfwords, r3 = how many
SEND_FIRST = 0xE92D4800         # push {fp, lr}, the instruction the jump displaces
VISIT_CALL = 0xC0096F74         # bl POLL in the round robin service; r0 = the part object, r3 = its flags, r4 = its index,
POLL = 0xC009BA04               # r6 = the flag table, r8 = index * 2. The poll frees the voices the DSP reports as ended
VISIT_DONE = 0xC0096F88         # behind the refresh call and the count of the service's budget
REFRESH_CALLS = (0xC0096F7C, 0xC009701C)    # bl REFRESH in the round robin service and in the priority service
REFRESH = 0xC0096C88            # returns 0 when no refresh was due
LOCK = 0xC0000040               # interrupts off, returns the state before in r0
UNLOCK = 0xC0000050             # takes that state
PANEL = 0xC033E6F8              # pointer to the panel object, +0x18 the keys held at power-on
KILL_SWITCH = 0x2000            # EXIT (bit 13)
PART_INDEX = 0x31               # byte of the part object
PRIORITY = 0x89                 # byte of the part object: a refresh is asked for at once
DUE = 0x1000                    # flag: the tick asks for a refresh
SOUNDING = 0x8000               # flag: the part sounds; alone it means no event and not the release phase

# The firmware code the hooks rely on (registers at the sites, what the stubs keep), the same bytes on both builds.
SPANS = (
    (0xC0000040, 0x20, "b75d892c5546a6aa3dce46cf563728d5d5e9df50d931a61c746f8c43d30aeff8"),     # lock, unlock
    (0xC0014CE8, 0x74, "cd3dcd20af453ed8cbb25b22f4a1b3640cc947d16796e10269cfde861c2a1631"),     # the mailbox wrapper
    (0xC0096EEC, 0xBC, "f166c6fdf9a63aedf94660594d13bb8ed8811c48c665412d725746fe5b1524aa"),     # the round robin service
    (0xC0096FB4, 0x98, "b5f33536e89e76efd7ad84a7aae566757a41abbddce6bdc9afa1c6f2c8d89036"),     # the priority service
    (0xC0096C88, 0xA0, "906f494aa77c762c957ebf35a840f40f61d788ecef7ace1d92eee18c713e780b"),     # the refresh
    (0xC009BA04, 0x5C, "79a47e374dd2abccdcdf5e8d40d8b0c2724a7b55c69b2b9271bc14288479ce61"),     # the voice end poll
)


def source():
    return f"""
.equ SEND_BODY, {SEND + 4:#x}
.equ POLL, {POLL:#x}
.equ REFRESH, {REFRESH:#x}
.equ LOCK, {LOCK:#x}
.equ UNLOCK, {UNLOCK:#x}
.equ PANEL, {PANEL:#x}
.equ KILL, {KILL_SWITCH:#x}
.equ STATE, {STATE:#x}
.equ TABLE, {TABLE:#x}
.equ OWED, {OWED:#x}
.equ VISITS, {VISITS:#x}
.equ DUE, {DUE:#x}
.equ SOUNDING, {SOUNDING:#x}
.org {CODE_AT:#x}

; replaces bl POLL in the round robin service: leaves the visit of a part at rest out, {REST_EVERY - 1} times of {REST_EVERY}
vr_visit:
    ldr r12, =PANEL
    ldr r12, [r12]
    cmp r12, #0
    ldrne r12, [r12, #0x18]
    mvneq r12, #0
    tst r12, #KILL
    bne POLL
    bic r12, r3, #DUE
    cmp r12, #SOUNDING
    bne POLL                        ; an event flag or the release phase
    ldrb r12, [r0, #{PRIORITY:#x}]
    cmp r12, #0
    bne POLL
    ldr r2, =STATE
    add r2, r2, r4
    ldrb r12, [r2, #OWED]
    cmp r12, #0
    bne POLL                        ; one of the last two refreshes sent something new
    ldrb r12, [r2, #VISITS]
    add r12, r12, #1
    strb r12, [r2, #VISITS]
    tst r12, #{REST_EVERY - 1}
    beq POLL
    push {{r4, lr}}
    bl LOCK
    ldrh r1, [r6, r8]
    bic r1, r1, #DUE
    strh r1, [r6, r8]
    bl UNLOCK
    pop {{r4, lr}}
    add pc, lr, #{VISIT_DONE - (VISIT_CALL + 4):#x}

; replaces bl REFRESH at both callers: runs it and notes whether it sent something new
vr_refresh:
    ldr r12, =PANEL
    ldr r12, [r12]
    cmp r12, #0
    ldrne r12, [r12, #0x18]
    mvneq r12, #0
    tst r12, #KILL
    bne REFRESH
    push {{r4, r5, r6, lr}}
    mov r4, r0
    ldr r5, =STATE
    mov r1, #0
    str r1, [r5]
    bl REFRESH
    cmp r0, #0
    beq vr_out                      ; no refresh was due
    ldrb r1, [r4, #{PART_INDEX:#x}]
    and r1, r1, #15
    add r1, r5, r1
    ldr r2, [r5]
    cmp r2, #0
    movne r3, #2
    bne vr_set
    ldrb r3, [r1, #OWED]
    cmp r3, #2
    movhi r3, #2                    ; the area starts as FF
    cmp r3, #0
    subne r3, r3, #1
vr_set:
    strb r3, [r1, #OWED]
vr_out:
    pop {{r4, r5, r6, pc}}

; the wrapper's first instruction jumps here: notes whether the message is new for its slot, then the wrapper runs as before
vr_send:
    ldr r12, =PANEL
    ldr r12, [r12]
    cmp r12, #0
    ldrne r12, [r12, #0x18]
    mvneq r12, #0
    tst r12, #KILL
    bne vs_pass
    push {{r4, r5, r6, r8}}
    mov r8, r3, lsl #16
    mov r8, r8, lsr #16             ; the count as the wrapper reads it
    cmp r8, #3
    blo vs_new
    ldrh r12, [r2, #2]              ; the command
    ldr r5, =TABLE
    cmp r12, #0
    beq vs_set
    cmp r12, #0x30
    beq vs_filter
    sub r12, r12, #0x2B
    cmp r12, #2
    bhi vs_new                      ; not a periodic command
    cmp r8, #5
    bhi vs_new
    ldrh r6, [r2, #4]               ; the voice slot, 26 apart: halved it is odd steps, one line per voice
    mov r6, r6, lsr #1
    and r6, r6, #31
    add r5, r5, r6, lsl #3
    add r5, r5, r12, lsl #8
    add r5, r5, #0x200
    b vs_compare
vs_set:
    cmp r8, #5
    bne vs_new                      ; more than one slot in the message
    ldrh r6, [r2, #6]
    and r6, r6, #63
    add r5, r5, r6, lsl #3
    b vs_compare
vs_filter:
    cmp r8, #4
    blo vs_new
    cmp r8, #17
    bhi vs_new
    ldrh r6, [r2, #6]
    and r6, r6, #15
    add r5, r5, r6, lsl #5
    add r5, r5, #0x500
vs_compare:
    ldrh r12, [r5]                  ; a line: the count, then the words from the third on
    strh r8, [r5]
    eor r4, r12, r8
    sub r5, r5, #2
    mov r8, r8, lsl #1
vs_loop:
    sub r8, r8, #2
    ldrh r6, [r2, r8]
    ldrh r12, [r5, r8]
    strh r6, [r5, r8]
    eor r12, r12, r6
    orr r4, r4, r12
    cmp r8, #4
    bhi vs_loop
    cmp r4, #0
    beq vs_out
vs_new:
    ldr r12, =STATE
    mov r6, #1
    str r6, [r12]
vs_out:
    pop {{r4, r5, r6, r8}}
vs_pass:
    push {{fp, lr}}
    b SEND_BODY
.pool
"""


def build_code():
    code = arm.assemble(source())
    (at, data), = code.sections
    return at, data, code.symbols


def file_offset(addr):
    return addr - RAM + HEADER


def sha(data):
    return hashlib.sha256(data).hexdigest()


def branch_word(at, target, link):
    return (0xEB000000 if link else 0xEA000000) | (((target - (at + 8)) >> 2) & 0xFFFFFF)


def build_patch(vsb):
    at, code, symbols = build_code()
    if at != CODE_AT or at + len(code) > CODE_END:
        raise SystemExit(f"code is {len(code):#x} bytes, room for {CODE_END - CODE_AT:#x}")

    def was(addr, n):
        return vsb[file_offset(addr):file_offset(addr) + n]

    for lo, size in ((CODE_AT, len(code)), (STATE, STATE_SIZE), (TABLE, TABLE_SIZE)):
        if was(lo, size) != b"\xff" * size:
            raise SystemExit(f"{lo:#x}..{lo + size:#x} is not free in this VSB")
    for addr, length, expected in SPANS:
        if sha(was(addr, length)) != expected:
            raise SystemExit(f"the firmware code at {addr:#x} is not the one the patch was written for")

    def call(site, target, link, note):
        return {"file": file_offset(site), "bytes": struct.pack("<I", branch_word(site, target, link)).hex(), "expect": sha(was(site, 4)), "note": note}

    def at_start(site, length, why):
        return {"file": file_offset(site), "length": length, "why": why}

    passes = "before the panel object exists and with EXIT held it runs only the firmware's instruction"
    return {
        "format": "gelumpe-patch", "version": 1, "id": "voice-refresh",
        "name": "Ruhe-Takt: ein Part, dessen Werte stehen, wird nur jedes 8. Mal aufgefrischt",
        "builds": ["hacktribe", "stock"],
        "changes": [
            {"file": file_offset(CODE_AT), "bytes": code.hex(), "expect": sha(was(CODE_AT, len(code))),
             "note": "voice refresh: the visit of a part at rest, the note of what a refresh sent, the compare at the mailbox wrapper"},
            call(SEND, symbols["vr_send"], False, "the mailbox wrapper's first instruction jumps to vr_send, which runs it and returns behind it"),
            call(VISIT_CALL, symbols["vr_visit"], True, "the round robin service calls vr_visit, which calls the voice end poll or leaves the visit out"),
            *(call(site, symbols["vr_refresh"], True, "the service calls vr_refresh, which calls the firmware's refresh") for site in REFRESH_CALLS),
        ],
        "hooks": [
            {"site": f"0x{SEND:08X}", "kind": "instruction", "chain": "dsp-mailbox", "position": "before", "swallow": False,
             "note": "compares the message with the last one for its slot, then the wrapper sends it as before"},
            {"site": f"0x{VISIT_CALL:08X}", "kind": "call", "chain": "voice-service", "position": "before", "swallow": True,
             "note": f"a part at rest: {REST_EVERY - 1} of {REST_EVERY} visits clear the refresh flag and go on with the next part; every other visit is the firmware's"},
            *({"site": f"0x{site:08X}", "kind": "call", "chain": "voice-service", "position": "after", "swallow": False,
               "note": "the firmware's refresh runs; then the part's count of refreshes without a new message is kept"} for site in REFRESH_CALLS),
        ],
        "startPhase": [
            at_start(SEND, 4, f"the start sends the DSP its setup through the wrapper; {passes}, afterwards it compares and sends every message"),
            at_start(VISIT_CALL, 4, f"the VoiceTask's service runs from the start; {passes}, and no part sounds before the main screen"),
            *(at_start(site, 4, f"the VoiceTask's service runs from the start; {passes}") for site in REFRESH_CALLS),
            at_start(CODE_AT, len(code), "the three stubs the hooks above reach: the kill switch test first, no call of their own but the firmware's"),
        ],
        "ram": [
            ramdecl.area(STATE, STATE_SIZE, "run time state: whether the running refresh sent something new, per part the refreshes owed before it rests and its visits",
                         "tools/patch/voice_refresh.py:STATE"),
            ramdecl.area(TABLE, TABLE_SIZE, "the last periodic message per DSP slot (commands 0, 0x2B, 0x2C, 0x2D, 0x30)", "tools/patch/voice_refresh.py:TABLE"),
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
