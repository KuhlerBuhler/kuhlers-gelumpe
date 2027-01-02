# SPDX-License-Identifier: GPL-2.0-or-later
"""Recording goes on over a chain in a sync group (docs/ideen/112-aufnahme-ueber-kette.md): a part of the pattern switch patch.

The firmware's chain step returns while a recording runs (REC sets the player's flag +0x321, and the step also asks the transport's
state), so a recording stays in its pattern. When the pattern is chained and its
CHAIN TO pattern is in the same sync group (not OFF), rec_gate lets the step go on as in playback. The pattern left behind is copied
from the pattern in RAM into its block of the pattern bank in RAM before the next one is loaded over it (rec_keep), and its number is
marked as not in the flash (RC_MARKS) until the firmware has written that block (rec_saved). WRITE saves every marked pattern along
with the one it is for (rec_write); nothing else here writes the flash.

The chain step runs a quarter of a step before the pattern ends, and the firmware writes a note of the last step at that step's end,
when the next pattern is already loaded: rec_step moves what is written there into the block of the pattern left behind.

A recording that ended before the pattern did (the firmware ends a motion recording after one pass, REC can be pressed again) is kept
the same way: RC_REC remembers that something was recorded since the pattern was loaded.

A motion recording's pass can also end between the chain step and the end of the load. The recording is to go on in the next pattern
then too, so rec_pass_end leaves the transport's state as it is and rec_resume ends the pass. REC and STOP set the state on their own
way; rec_resume finds the recording off after them.

tools/patch/pattern_switch.py assembles this source, sets the hooks and declares the RAM; it owns the sync group's state read here.
"""

CODE_AT = 0xC01E0000            # FF in all three builds, in the 128 KiB kept for code (docs/patcher.md)
CODE_END = 0xC01E0800
RAM_AT = 0xC01E0800
RAM_SIZE = 0x70
MARKS_AT = RAM_AT + 0x40        # 250 bits, byte n >> 3, bit n & 7: 0 the pattern's block in RAM is newer than the flash (FF at start: none)
MARKS_SIZE = 32

GATE_HOOK = 0xC00799A4          # ldrb r3, [r0, #0x321]: the chain step's first instruction; REC sets that flag, "the chain is off"
GATE_WORD = 0xE5D03321
GATE_BACK = 0xC00799A8
GATE_GO = 0xC00799CC            # behind the step's two tests, that flag and the transport's state (it goes on only in 1, play, and 7)
ARM_HOOK = 0xC0079A78           # strb r5, [r4, #0x320]: the chain step has chosen the next pattern and is about to post its load
ARM_WORD = 0xE5C45320
REC_HOOK = 0xC005D938           # strb r4, [r2]: the engine's recording is turned on or off (r4 = 1, 0)
REC_WORD = 0xE5C24000
STEP_END_HOOK = 0xC005EC58      # mov r6, #2: the sequencer is at the end of a step, before it writes the parts' recorded notes
STEP_END_WORD = 0xE3A06002
STEP_HOOK = 0xC005C540          # b STEP_BACK: a recorded note is written into its step (r4 = the part, r5 = the step)
STEP_BACK = 0xC005C54C
SAVED_HOOK = 0xC002A0F4         # b 0xC0029AB8: the end of the flash write of patterns, (object, address, length, source)
FLASH_WRITE = 0xC0029AB8
WRITE_HOOK = 0xC00383E0         # bl 0xC004C28C in the WRITE command: only it saves the pattern in RAM
PASS_END_HOOK = 0xC0082BE8      # bl TRANSPORT_SET, (transport object, 1, 0): only the end of a motion recording's pass comes here, REC and STOP do not
PATTERN_WRITE = 0xC004C28C      # (any, pattern, source, 1 copy the source into the block): writes the block into the flash, 0 written
REC_SET = 0xC005D918            # (on): turns the engine's recording on or off; off also ends the pass of a motion recording
TRANSPORT_SET = 0xC0082A20      # (transport object, state, 0): sets the state and tells the display

FIRMWARE_PLACES = ["GATE_HOOK", "GATE_BACK", "GATE_GO", "ARM_HOOK", "REC_HOOK", "STEP_END_HOOK", "STEP_HOOK", "STEP_BACK", "SAVED_HOOK", "FLASH_WRITE", "WRITE_HOOK", "PASS_END_HOOK", "PATTERN_WRITE", "REC_SET", "TRANSPORT_SET"]

SOURCE = """
.equ RC, @RAM@
.equ RC_CUR, 0                  ; the running pattern when the chain may take it along in the recording, FFFFFFFF not
.equ RC_FROM, 4                 ; the pattern the chain step left, until its load copies it back; FFFFFFFF none
.equ RC_REC, 8                  ; 1 something was recorded (or may be) since the pattern was loaded
.equ RC_HELD, 0xC               ; the bank block RC_SAMPLES belongs to, FFFFFFFF none
.equ RC_SMASK, 0x10             ; one bit per byte of RC_SAMPLES that is waiting
.equ RC_TAKEN, 0x14             ; 1 from rec_keep to rec_copy: this load is the chain's, in a recording
.equ RC_PAUSED, 0x18            ; 1 from rec_copy to rec_resume: the engine's recording is off while the load sets the parts' values
.equ RC_SAMPLES, 0x20           ; the sample numbers changed live, two bytes per part
.equ RC_MARKS, 0x40
.equ RC_ENDS, 0x60              ; 2 from the chain step to the end of the pattern's last step, 1 up to the end of the next step
.equ RC_OLD, 0x64               ; the bank block of the pattern the chain left, FFFFFFFF none
.equ RC_NEW, 0x68               ; the bank block of the pattern loaded over it
.equ ENGINE_REC, 0xC06900A4     ; byte: the engine records (REC_SET)
.equ PANEL, 0xC033E6F8
.equ PATPTR, 0xC033E6A4
.equ BANK, 0xC08B2940
.equ TRANSPORT, 0xC0030D28
.equ PLAYER, 0xC002FAFC
.equ PATTERNS, 250
.equ CHAIN_AT, 0x3B00
.equ GROUP_LOW, 0x80            ; the sync group at 0x3B80
.org @CODE@

; In place of the chain step's first instruction (r0 = the player, lr = its caller): a pattern chained to one of its sync group goes on
; behind the step's tests also while a recording runs, everything else runs the step as the firmware has it.
rec_gate:
@BUILD_LOCK@    push {r4, r5, r6, lr}
    mov r4, r0
    ldr r5, =RC
    mvn r1, #0
    str r1, [r5, #RC_CUR]
    bl TRANSPORT
    ldr r3, [r0, #0x308]
    sub r1, r3, #4              ; 4 recording, 5 a motion recording's pass
    cmp r1, #1
    bls rg_recorded
    cmp r3, #1
    ldreq r1, [r5, #RC_REC]
    cmpeq r1, #1
    bne rg_firmware
rg_recorded:
    ldr r1, =PANEL
    ldr r1, [r1]
    ldr r1, [r1, #0x18]
    tst r1, #@KILL@
    bne rg_firmware
    ldr r6, [r4, #0x318]
    cmp r6, #PATTERNS
    bhs rg_firmware
    ldr r0, =PATPTR
    ldr r0, [r0]
    add r0, r0, #CHAIN_AT
    ldrh r1, [r0, #4]           ; CHAIN TO, counts from 1
    sub r1, r1, #1
    cmp r1, #PATTERNS
    bhs rg_firmware
    cmp r1, r6
    beq rg_firmware
    ldrh r0, [r0, #GROUP_LOW + 4]
    cmp r0, #0
    beq rg_firmware
    ldr r2, =BANK
    add r2, r2, r1, lsl #14
    add r2, r2, #CHAIN_AT
    ldrh r2, [r2, #GROUP_LOW]
    cmp r0, r2
    bne rg_firmware
    str r6, [r5, #RC_CUR]
    b @GATE_GO@
rg_firmware:
    mov r0, r4
    pop {r4, r5, r6, lr}
    ldrb r3, [r0, #0x321]       ; the replaced instruction
    b @GATE_BACK@

; The chain step switches now. Clobbers r1 and r2.
rec_arm:
    ldr r2, =RC
    ldr r1, [r2, #RC_CUR]
    str r1, [r2, #RC_FROM]
    mvn r1, #0
    str r1, [r2, #RC_OLD]
    mov r1, #2
    str r1, [r2, #RC_ENDS]
    strb r5, [r4, #0x320]       ; the replaced instruction
    bx lr

; Keeps r0 and r2, clobbers r12.
rec_on:
    strb r4, [r2]               ; the replaced instruction
    cmp r4, #0
    bxeq lr
    ldr r12, =RC
    str r4, [r12, #RC_REC]
    str r4, [r12, #RC_ENDS]     ; 1: a recording started after a STOP has no note of the pattern before
    bx lr

; The end of a step, before the notes are written. The firmware's r0 to r3 and r12 are free here. It also runs during the start: no
; literal is read, and RC_ENDS is FF there, below 0.
rec_step_end:
    mov r2, #(RC & 0xFF000000)
    orr r2, r2, #(RC & 0x00FF0000)
    orr r2, r2, #(RC & 0x0000FF00)
    orr r2, r2, #(RC & 0x000000FF)
    ldr r1, [r2, #RC_ENDS]
    cmp r1, #0
    subgt r1, r1, #1
    strgt r1, [r2, #RC_ENDS]
    mov r6, #2                  ; the replaced instruction
    bx lr

; A note was written into step r5 of part r4 of the pattern in RAM. At the end of the last step of a pattern the chain left, the step
; goes into that pattern's block, and the pattern in RAM gets its own back. A load that is not through yet (RC_TAKEN) keeps the note
; by itself. The firmware goes on with r4 and restores r5 to r11 from its stack.
rec_step:
    ldr r12, =RC
    ldr r0, [r12, #RC_ENDS]
    cmp r0, #1
    ldreq r0, [r12, #RC_TAKEN]
    cmpeq r0, #0
    bne rt_out
    ldr r6, [r12, #RC_OLD]
    cmn r6, #1
    beq rt_out
    ldr r8, [r12, #RC_NEW]
    ldr r7, =PATPTR
    ldr r7, [r7]
    add r7, r7, #4
    mov r1, #0x330
    mul r0, r4, r1
    mov r1, #12
    mla r2, r5, r1, r0
    add r2, r2, #0x800
    add r2, r2, #0x30
    mov r3, #3
rt_word:
    ldr r0, [r7, r2]
    str r0, [r6, r2]
    ldr r0, [r8, r2]
    str r0, [r7, r2]
    add r2, r2, #4
    subs r3, r3, #1
    bne rt_word
    ldr r1, =BANK
    sub r1, r6, r1
    mov r1, r1, lsr #14
    add r12, r12, #RC_MARKS
    ldrb r0, [r12, r1, lsr #3]
    and r2, r1, #7
    mov r3, #1
    bic r0, r0, r3, lsl r2
    strb r0, [r12, r1, lsr #3]
rt_out:
    b @STEP_BACK@

; From copy_hook before it carries a sync group's values (r4 = the pattern in RAM, r5 = the source): the pattern the chain left goes
; back into its bank block. A value a sync group carried in and nobody changed since (it equals SG_BUF) stays the block's own. A
; sample number changed live waits in RC_SAMPLES for rec_copy: sg_sample compares it with the block. Keeps r4 to r11. The firmware
; loads a pattern during the start; up to rec_keep_go no literal is read, and RC_FROM is FF there.
rec_keep:
    mov r12, #(RC & 0xFF000000)
    orr r12, r12, #(RC & 0x00FF0000)
    orr r12, r12, #(RC & 0x0000FF00)
    orr r12, r12, #(RC & 0x000000FF)
    ldr r0, [r12, #RC_FROM]
    cmp r0, #PATTERNS
    bxhs lr
rec_keep_go:
    push {r4-r11, lr}
    mov r10, r12
    mov r11, r0
    mov r1, #1
    str r1, [r10, #RC_TAKEN]    ; before RC_FROM goes: rec_pass_end can come in between, from the sequencer's task
    mvn r1, #0
    str r1, [r10, #RC_FROM]
    ldr r6, =BANK
    add r6, r6, r0, lsl #14
    cmp r6, r5
    beq rk_out
    str r6, [r10, #RC_OLD]
    str r5, [r10, #RC_NEW]
    mov r0, #0
    str r0, [r10, #RC_SMASK]
    ldr r7, =@SGNUM@
    ldr r7, [r7]
    cmp r7, r6
    ldreq r7, =@SG_BUF@
    movne r7, #0                ; not 0: what the carry put into the pattern in RAM
    mov r8, #0                  ; 1 when an edit goes into the block
    mov r9, #0
rk_word:
    ldr r1, [r4, r9]
    ldr r2, [r6, r9]
    cmp r1, r2
    addeq r9, r9, #4
    beq rk_next
rk_byte:
    ldrb r5, [r4, r9]
    ldrb r2, [r6, r9]
    cmp r5, r2
    blne rk_differs
    add r9, r9, #1
    tst r9, #3
    bne rk_byte
rk_next:
    cmp r9, #0x4000
    blo rk_word
    ldr r0, [r10, #RC_SMASK]
    cmp r0, #0
    strne r6, [r10, #RC_HELD]
    cmp r8, #0
    beq rk_out
    add r1, r10, #RC_MARKS
    ldrb r0, [r1, r11, lsr #3]
    and r2, r11, #7
    mov r3, #1
    bic r0, r0, r3, lsl r2
    strb r0, [r1, r11, lsr #3]
rk_out:
    pop {r4-r11, pc}

; One byte that differs: r5 = the pattern in RAM's, r9 = its offset. Clobbers r0 to r3 and r12.
rk_differs:
    mvn r3, #0                  ; its place in SG_BUF, none
    mov r1, #0                  ; its place in the part
    mov r2, #0                  ; the part
    cmp r9, #0x800
    blo rk_head
    cmp r9, #0x3B00
    bhs rk_put
    sub r1, r9, #0x800
rk_part:
    cmp r1, #0x330
    subhs r1, r1, #0x330
    addhs r2, r2, #1
    bhs rk_part
    sub r0, r1, #1
    cmp r0, #0x2F
    bhs rk_put
    mov r12, #0x2F
    mla r3, r2, r12, r0
    add r3, r3, #10
    b rk_carried
rk_head:
    ldr r12, =@MFX_STATE@
    ldr r0, [r12]
    cmp r0, #1                  ; MFX 2 is on: the type, pad and HOLD in RAM are its own, the pattern's type is in S_A
    bne rk_own
    cmp r9, #0x3E
    cmpne r9, #0x3F
    cmpne r9, #0x41
    bxeq lr
    cmp r9, #0x3D
    bne rk_own
    ldrb r5, [r12, #4]
    ldrb r0, [r6, r9]
    cmp r0, r5
    bxeq lr
rk_own:
    ldr r12, =@SG_HEAD_AT@
    mov r0, #0
rk_find:
    ldr r2, [r12, r0, lsl #2]
    cmp r2, r9
    moveq r3, r0
    addlo r0, r0, #1
    blo rk_find
    mov r2, #0
rk_carried:
    cmp r7, #0
    beq rk_put
    cmn r3, #1
    beq rk_put
    ldrb r0, [r7, r3]
    cmp r0, r5
    bxeq lr
rk_put:
    cmp r9, #0x3C               ; the pad's touch and place are no edits (pc_dirty)
    cmpne r9, #0x3E
    cmpne r9, #0x3F
    movne r8, #1
    bic r0, r1, #1
    cmp r0, #8
    strbne r5, [r6, r9]
    bxne lr
    and r0, r1, #1
    add r0, r0, r2, lsl #1
    add r1, r10, #RC_SAMPLES
    strb r5, [r1, r0]
    ldr r1, [r10, #RC_SMASK]
    mov r3, #1
    orr r1, r1, r3, lsl r0
    str r1, [r10, #RC_SMASK]
    bx lr

; memcpy of copy_hook, then what waits for the new pattern: the sample numbers rec_keep held back. The load goes on to set every part's
; mute and the pattern's effect values, which a running recording takes for turned knobs and writes as motion lanes, so the engine's
; recording is off until rec_resume. Up to rec_copy_go no literal is read and nothing written (RC_REC is FF during the start).
rec_copy:
    push {r4, lr}
    bl @MEMCPY@
    mov r12, #(RC & 0xFF000000)
    orr r12, r12, #(RC & 0x00FF0000)
    orr r12, r12, #(RC & 0x0000FF00)
    orr r12, r12, #(RC & 0x000000FF)
    ldr r0, [r12, #RC_REC]
    cmp r0, #1
    popne {r4, pc}
rec_copy_go:
    mov r4, r12
    ldr r2, [r4, #RC_HELD]
    cmn r2, #1
    beq ry_state
    mvn r0, #0
    str r0, [r4, #RC_HELD]
    ldr r3, [r4, #RC_SMASK]
    add r1, r4, #RC_SAMPLES
    add r2, r2, #0x800
    add r2, r2, #8
ry_sample:
    tst r3, #1
    ldrbne r0, [r1]
    strbne r0, [r2]
    tst r3, #2
    ldrbne r0, [r1, #1]
    strbne r0, [r2, #1]
    add r1, r1, #2
    add r2, r2, #0x330
    movs r3, r3, lsr #2
    bne ry_sample
ry_state:
    bl TRANSPORT
    ldr r3, [r0, #0x308]
    sub r1, r3, #4
    mov r0, #0
    cmp r1, #1
    strhi r0, [r4, #RC_REC]
    movhi r2, #0
    ldrls r2, [r4, #RC_TAKEN]
    cmp r2, #1
    ldreq r3, =ENGINE_REC       ; already 0 when the pass ended before this copy; the load is the recording's all the same
    strbeq r0, [r3]
    streq r2, [r4, #RC_PAUSED]
    str r0, [r4, #RC_TAKEN]     ; after RC_PAUSED, for rec_pass_end
    pop {r4, pc}

; At the end of a load (voice_end): the recording goes on. A motion recording's pass ends and the recording stands ready for the next
; knob, since the new pattern has no motion lane for it. A recording that was stopped meanwhile stops in the engine too. Up to
; rec_resume_go no literal is read (RC_PAUSED is FF during the start).
rec_resume:
    mov r12, #(RC & 0xFF000000)
    orr r12, r12, #(RC & 0x00FF0000)
    orr r12, r12, #(RC & 0x0000FF00)
    orr r12, r12, #(RC & 0x000000FF)
    ldr r0, [r12, #RC_PAUSED]
    cmp r0, #1
    bxne lr
rec_resume_go:
    push {r4, lr}
    ldr r1, =ENGINE_REC
    strb r0, [r1]
    bl TRANSPORT
    mov r4, r0
    ldr r3, [r0, #0x308]
    cmp r3, #4
    beq re_out
    mov r0, #0
    bl @REC_SET@
    ldr r3, [r4, #0x308]
    cmp r3, #5
    bne re_out
    mov r1, #0
    strb r1, [r4, #0x30D]
    mov r0, r4
    mov r1, #4
    mov r2, #0
    bl @TRANSPORT_SET@
re_out:
    ldr r12, =RC
    mov r0, #0
    str r0, [r12, #RC_PAUSED]   ; last: up to here rec_pass_end leaves the state alone
    pop {r4, pc}

; In place of the call that sets the transport to playing at the end of a motion recording's pass (r0 to r2 are that call's). Not while
; the chain switches in a recording, from its step to rec_resume. Clobbers r3 and r12.
rec_pass_end:
    ldr r12, =RC
    ldr r3, [r12, #RC_FROM]
    cmp r3, #PATTERNS
    bxlo lr
    ldr r3, [r12, #RC_TAKEN]
    cmp r3, #1
    ldrne r3, [r12, #RC_PAUSED]
    cmpne r3, #1
    bxeq lr
    b @TRANSPORT_SET@

; The flash write of patterns (r1 = the address, r2 = the length, r3 = the source, a block of the bank) -> r0 as the firmware's, 1 when
; written: then the blocks are no longer newer than the flash.
rec_saved:
    push {r4, r5, r6, lr}
    mov r4, r2
    mov r5, r3
    bl @FLASH_WRITE@
    cmp r0, #1
    bne rs_out
    ldr r1, =BANK
    subs r5, r5, r1
    blo rs_out
    mov r5, r5, lsr #14
    ldr r6, =RC + RC_MARKS
rs_next:
    cmp r5, #PATTERNS
    bhs rs_out
    subs r4, r4, #0x4000
    bmi rs_out
    ldrb r1, [r6, r5, lsr #3]
    and r2, r5, #7
    mov r3, #1
    orr r1, r1, r3, lsl r2
    strb r1, [r6, r5, lsr #3]
    add r5, r5, #1
    b rs_next
rs_out:
    pop {r4, r5, r6, pc}

; WRITE, in place of the firmware's pattern write: then every other pattern that is newer than the flash. The first that fails ends it
; and is reported as a failed WRITE; its mark and those behind it stay.
rec_write:
    push {r4, r5, r6, lr}
    bl @PATTERN_WRITE@
    mov r4, r0
    mov r5, #0
    ldr r6, =RC + RC_MARKS
rw_next:
    cmp r4, #0
    bne rw_out
    ldrb r0, [r6, r5, lsr #3]
    and r1, r5, #7
    mov r2, #1
    tst r0, r2, lsl r1
    bne rw_clean
    mov r1, r5
    ldr r2, =BANK
    add r2, r2, r5, lsl #14
    mov r3, #0
    bl @PATTERN_WRITE@
    mov r4, r0
rw_clean:
    add r5, r5, #1
    cmp r5, #PATTERNS
    blo rw_next
rw_out:
    mov r0, r4
    pop {r4, r5, r6, pc}

; From pc_dirty, when the pattern in RAM is as its block: r0 = 1 when that block is newer than the flash. Clobbers r1 to r3.
rec_unsaved:
    push {r4, lr}
    bl PLAYER
    ldr r1, [r0, #0x318]
    mov r0, #0
    cmp r1, #PATTERNS
    bhs ru_out
    ldr r2, =RC + RC_MARKS
    ldrb r2, [r2, r1, lsr #3]
    and r1, r1, #7
    mov r3, #1
    tst r2, r3, lsl r1
    moveq r0, #1
ru_out:
    pop {r4, pc}
.pool
"""
