.equ IQ_READY, 0
.equ IQ_PATTERN, 4
.equ IQ_SLEEP, 8
.equ IQ_MASK, 12
.equ IQ_LAST, 16
.equ IQ_READ, 80
.equ IQ_PATTERN_NO, 144
.equ IQ_BUSY, 148
.equ IQ_BYTES, 160
.equ IQ_WAIT_MS, 5000
.equ IQ_NEW_BITS, 1
.equ IQ_SAMPLES, 240000

ifx_quiet_note_hook:
    push {r4, r5, r6, lr}
    push {r0-r5, r12, lr}
    .word 0xE10FC000
    push {r12, lr}
    ldr r1, =IFX_QUIET
    ldr r2, [r1, #IQ_READY]
    cmp r2, #1
    bne ifx_quiet_note_out
    ldrb r4, [r0, #IQ_PARTNO]
    cmp r4, #16
    bhs ifx_quiet_note_out
    ldr r2, =OS_TICKS
    ldr r2, [r2]
    add r1, r1, #IQ_LAST
    str r2, [r1, r4, lsl #2]
    mov r5, #1
    mov r5, r5, lsl r4
    mov r2, #IQ_SYNTH
    cmp r2, #0
    bne ifx_quiet_note_clear
    ldrsb r2, [r0, #0x39]
    cmp r2, #3
    orreq r5, r5, r5, lsl #1
    beq ifx_quiet_note_clear
    tst r4, #1
    beq ifx_quiet_note_clear
    sub r0, r4, #1
    bl SC_PART_OBJ
    ldrsb r2, [r0, #0x39]
    cmp r2, #3
    orreq r5, r5, r5, lsr #1
ifx_quiet_note_clear:
    ldr r1, =IFX_QUIET
    ldr r2, [r1, #IQ_SLEEP]
    bic r2, r2, r5
    str r2, [r1, #IQ_SLEEP]
ifx_quiet_note_out:
    pop {r12, lr}
    .word 0xE12FF00C
    pop {r0-r5, r12, lr}
    b IQ_NOTE_BACK
.pool

; The firmware's host write (red 0xC0014C34) returns without a transfer below 16 halfwords, so every write here sends one
; 16-halfword block. r0 mask: the block at STATE + 0x30 holds the ready halfword 1 and the sleep mask at + 4, both owned by the ARM.
ifx_quiet_control:
    push {r4, lr}
    ldr r4, =IFX_QUIET
    add r1, r4, #IQ_READ
    str r0, [r1, #4]
    mov r0, #1
    str r0, [r1]
    mov r0, #0
    bl ifx_quiet_block
    ldr r0, =IQ_DSP_STATE + 0x30
    ldr r12, =HW_DSP_WRITE
    blx r12
    pop {r4, pc}
.pool

; r1 block: words 2 to 7 get r0; returns r1 unchanged and r2 = 16 halfwords for HW_DSP_WRITE.
ifx_quiet_block:
    mov r2, #8
ifx_quiet_block_fill:
    str r0, [r1, r2]
    add r2, r2, #4
    cmp r2, #32
    blo ifx_quiet_block_fill
    mov r2, #16
    bx lr

; The dispatcher remains inactive until every uploaded word reads back correctly.
ifx_quiet_upload:
    push {r4-r8, lr}
    sub sp, sp, #32
    ldr r4, =IQ_PAYLOAD
    ldr r5, =IQ_DSP_CODE
    ldr r6, =IQ_PAYLOAD_BYTES
    mov r0, r5
    mov r1, r4
    mov r2, r6, lsr #1
    ldr r12, =HW_DSP_WRITE
    blx r12
ifx_quiet_verify_chunk:
    cmp r6, #32
    movhi r7, #32
    movls r7, r6
    mov r8, #0
ifx_quiet_verify_fill:
    ldr r0, [r4, r8]
    mvn r0, r0
    str r0, [sp, r8]
    add r8, r8, #4
    cmp r8, r7
    blo ifx_quiet_verify_fill
    mov r0, r5
    mov r1, sp
    mov r2, r7, lsr #1
    mov r3, #2
    ldr r12, =IQ_DSP_READ
    blx r12
    mov r8, #0
ifx_quiet_verify_word:
    ldr r0, [r4, r8]
    ldr r1, [sp, r8]
    cmp r0, r1
    bne ifx_quiet_upload_failed
    add r8, r8, #4
    cmp r8, r7
    blo ifx_quiet_verify_word
    add r4, r4, r7
    add r5, r5, r7
    subs r6, r6, r7
    bne ifx_quiet_verify_chunk
    mov r0, #1
    b ifx_quiet_upload_out
ifx_quiet_upload_failed:
    mov r0, #0
ifx_quiet_upload_out:
    add sp, sp, #32
    pop {r4-r8, pc}
.pool

; r0 part: muted in this pattern and no note for five seconds.
ifx_quiet_candidate:
    ldr r1, =SC_PATPTR
    ldr r1, [r1]
    ldr r2, =IFX_QUIET
    ldr r2, [r2, #IQ_PATTERN]
    cmp r1, r2
    bne ifx_quiet_not_candidate
    ldr r2, =HW_PATTERN
    ldr r2, [r2]
    ldr r3, =IFX_QUIET
    ldr r3, [r3, #IQ_PATTERN_NO]
    cmp r2, r3
    bne ifx_quiet_not_candidate
    ldr r2, =0x330
    mul r2, r0, r2
    add r1, r1, r2
    ldrb r1, [r1, #0x805]
    cmp r1, #0
    beq ifx_quiet_not_candidate
    ldr r1, =IFX_QUIET + IQ_LAST
    ldr r1, [r1, r0, lsl #2]
    ldr r2, =OS_TICKS
    ldr r2, [r2]
    subs r2, r2, r1
    bmi ifx_quiet_not_candidate
    ldr r1, =IQ_WAIT_MS
    cmp r2, r1
    movhs r0, #1
    bxhs lr
ifx_quiet_not_candidate:
    mov r0, #0
    bx lr
.pool

; r0 state, r1 current pattern, r2 milliseconds.
ifx_quiet_reset:
    str r1, [r0, #IQ_PATTERN]
    ldr r1, =HW_PATTERN
    ldr r1, [r1]
    str r1, [r0, #IQ_PATTERN_NO]
    mov r1, #0
    str r1, [r0, #IQ_SLEEP]
    str r1, [r0, #IQ_MASK]
    add r0, r0, #IQ_LAST
    mov r1, #16
ifx_quiet_reset_part:
    str r2, [r0], #4
    subs r1, r1, #1
    bne ifx_quiet_reset_part
    bx lr
.pool

; r0: active parts, or all bits set when a voice read is incomplete or invalid.
ifx_quiet_busy:
    push {r4-r8, lr}
    sub sp, sp, #112
    mvn r0, #0
    str r0, [sp]
    ldr r0, =IQ_DSP_STATE + 0x18
    mov r1, sp
    mov r2, #2
    mov r3, #2
    ldr r12, =IQ_DSP_READ
    blx r12
    ldr r0, [sp]
    cmp r0, #0
    bne ifx_quiet_busy_failed
    ldr r4, =0xFF900EAC
    mov r5, #24
    mov r6, #0
ifx_quiet_busy_voice:
    mvn r0, #0
    str r0, [sp]
    str r0, [sp, #100]
    mov r0, r4
    mov r1, sp
    mov r2, #52
    mov r3, #2
    ldr r12, =IQ_DSP_READ
    blx r12
    ldr r0, [sp]
    cmn r0, #1
    beq ifx_quiet_busy_failed
    cmp r0, #0
    beq ifx_quiet_busy_next
    ldr r0, [sp, #100]
    cmp r0, #32
    bhs ifx_quiet_busy_failed
    tst r0, #1
    bne ifx_quiet_busy_failed
    mov r0, r0, lsr #1
    mov r1, #1
    orr r6, r6, r1, lsl r0
ifx_quiet_busy_next:
    add r4, r4, #0x68
    subs r5, r5, #1
    bne ifx_quiet_busy_voice
    mov r0, r6
    b ifx_quiet_busy_out
ifx_quiet_busy_failed:
    mvn r0, #0
ifx_quiet_busy_out:
    add sp, sp, #112
    pop {r4-r8, pc}
.pool

; Returns the parts whose effect runs an oscillator (units 17 to 22: chorus, flanger, phaser, tremolo, level mod, ring
; mod): a sleeping part stops it, and it would come back off the beat. A failed read counts as one.
ifx_quiet_oscillators:
    push {r4, r5, lr}
    sub sp, sp, #36
    mov r1, #32
    mvn r0, #0
ifx_quiet_units_fill:
    subs r1, r1, #4
    str r0, [sp, r1]
    bne ifx_quiet_units_fill
    ldr r0, =IQ_DSP_UNITS
    mov r1, sp
    mov r2, #16
    mov r3, #2
    ldr r12, =IQ_DSP_READ
    blx r12
    mov r0, #0
    mov r4, #0
    mov r5, #1
ifx_quiet_unit:
    ldrb r1, [sp, r4]
    and r1, r1, #0x7F
    cmp r1, #0x7F
    beq ifx_quiet_unit_oscillator
    sub r1, r1, #17
    cmp r1, #6
    bhs ifx_quiet_unit_next
ifx_quiet_unit_oscillator:
    mov r2, r4, lsr #1
    orr r0, r0, r5, lsl r2
ifx_quiet_unit_next:
    add r4, r4, #1
    cmp r4, #32
    blo ifx_quiet_unit
    add sp, sp, #36
    pop {r4, r5, pc}
.pool

; r0 parts: switches them on as the note path does and forgets that they slept.
ifx_quiet_wake:
    push {r4, r5, r6, lr}
    mov r4, r0
    mov r5, #0
ifx_quiet_wake_part:
    mov r6, #1
    tst r4, r6, lsl r5
    beq ifx_quiet_wake_next
    mov r0, r5
    mov r1, #0
    ldr r12, =IQ_PART_ON
    blx r12
ifx_quiet_wake_next:
    add r5, r5, #1
    cmp r5, #16
    blo ifx_quiet_wake_part
    ldr r1, =IFX_QUIET
    ldr r0, [r1, #IQ_SLEEP]
    bic r0, r0, r4
    str r0, [r1, #IQ_SLEEP]
    pop {r4, r5, r6, pc}
.pool

ifx_quiet_tick:
    push {r4-r11, lr}
    sub sp, sp, #4
    ldr r0, =IQ_MARK
    ldrh r1, [r0, #2]
    ldrh r0, [r0]
    orr r0, r0, r1, lsl #16
    ldr r1, =IQ_MARK_WORD
    cmp r0, r1
    bne ifx_quiet_tick_out
    ldr r4, =IFX_QUIET
    ldr r0, [r4, #IQ_READY]
    cmp r0, #1
    beq ifx_quiet_tick_started
    cmp r0, #2
    beq ifx_quiet_tick_out
    bl ifx_quiet_upload
    cmp r0, #1
    bne ifx_quiet_activation_failed
    ldr r5, =IQ_PAYLOAD
    add r1, r4, #IQ_READ
    ldr r0, [r5]
    str r0, [r1]
    ldr r0, [r5, #4]
    str r0, [r1, #4]
    mov r0, #0
    bl ifx_quiet_block
    ldr r0, =IQ_DSP_STATE
    ldr r12, =HW_DSP_WRITE
    blx r12
    ldr r0, [r5]
    mvn r0, r0
    str r0, [r4, #IQ_READ]
    ldr r0, [r5, #4]
    mvn r0, r0
    str r0, [r4, #IQ_READ + 4]
    ldr r0, =IQ_DSP_STATE
    add r1, r4, #IQ_READ
    mov r2, #4
    mov r3, #2
    ldr r12, =IQ_DSP_READ
    blx r12
    ldr r0, [r5]
    ldr r1, [r4, #IQ_READ]
    cmp r0, r1
    bne ifx_quiet_activation_failed
    ldr r0, [r5, #4]
    ldr r1, [r4, #IQ_READ + 4]
    cmp r0, r1
    bne ifx_quiet_activation_failed
    mov r0, #0
    bl ifx_quiet_control
    ldr r0, =SC_PATPTR
    ldr r1, [r0]
    ldr r0, =OS_TICKS
    ldr r2, [r0]
    mov r0, r4
    bl ifx_quiet_reset
    mov r0, #1
    str r0, [r4, #IQ_READY]
    b ifx_quiet_tick_started
ifx_quiet_activation_failed:
    mov r0, #2
    str r0, [r4, #IQ_READY]
    b ifx_quiet_tick_out
ifx_quiet_tick_started:
    ldr r0, =SC_PATPTR
    ldr r6, [r0]
    cmp r6, #0
    cmnne r6, #1
    beq ifx_quiet_tick_out
    ldr r1, [r4, #IQ_PATTERN]
    cmp r1, r6
    bne ifx_quiet_tick_reset
    ldr r0, =HW_PATTERN
    ldr r0, [r0]
    ldr r1, [r4, #IQ_PATTERN_NO]
    cmp r0, r1
    beq ifx_quiet_tick_mask
ifx_quiet_tick_reset:
    ldr r0, [r4, #IQ_SLEEP]
    bl ifx_quiet_wake
    ldr r0, =OS_TICKS
    ldr r2, [r0]
    mov r0, r4
    mov r1, r6
    bl ifx_quiet_reset
ifx_quiet_tick_mask:
    ldr r9, [r4, #IQ_MASK]
    mov r7, #0
    mov r8, #0
ifx_quiet_candidates:
    mov r0, r8
    bl ifx_quiet_candidate
    cmp r0, #1
    moveq r0, #1
    orreq r7, r7, r0, lsl r8
    add r8, r8, #1
    cmp r8, #16
    blo ifx_quiet_candidates
    ldr r0, [r4, #IQ_SLEEP]
    orrs r0, r0, r7
    beq ifx_quiet_tick_new_bits
    bl ifx_quiet_oscillators
    bic r7, r7, r0
    ldr r1, [r4, #IQ_SLEEP]
    ands r0, r0, r1
    blne ifx_quiet_wake
ifx_quiet_tick_new_bits:
    ; At most IQ_NEW_BITS newly eligible parts a tick: each new bit costs the DSP monitor a store, and 16 in the first
    ; sample of an IFX ON ramp exceed its budget (docs/messungen/2026-11-24-ifx-dsp-last.md).
    and r2, r7, r9
    bic r0, r7, r9
    mov r1, #IQ_NEW_BITS
ifx_quiet_new_bits:
    rsb r3, r0, #0
    and r3, r0, r3
    orr r2, r2, r3
    bic r0, r0, r3
    subs r1, r1, #1
    bne ifx_quiet_new_bits
    mov r7, r2
    str r7, [r4, #IQ_MASK]
    mov r0, r7
    bl ifx_quiet_control
    and r0, r7, r9
    ldr r1, [r4, #IQ_SLEEP]
    bics r6, r0, r1
    beq ifx_quiet_tick_out
    add r1, r4, #IQ_READ
    mov r0, #16
    mvn r2, #0
ifx_quiet_clear_read:
    str r2, [r1], #4
    subs r0, r0, #1
    bne ifx_quiet_clear_read
    ldr r0, =IQ_DSP_STATE + 0x100
    add r1, r4, #IQ_READ
    mov r2, #32
    mov r3, #2
    ldr r12, =IQ_DSP_READ
    blx r12
    mov r8, #0
ifx_quiet_find_ready:
    mov r0, #1
    tst r6, r0, lsl r8
    beq ifx_quiet_find_next
    add r0, r4, #IQ_READ
    ldr r0, [r0, r8, lsl #2]
    ldr r1, =IQ_SAMPLES
    cmp r0, r1
    beq ifx_quiet_read_busy
ifx_quiet_find_next:
    add r8, r8, #1
    cmp r8, #16
    blo ifx_quiet_find_ready
    b ifx_quiet_tick_out
ifx_quiet_read_busy:
    bl ifx_quiet_busy
    str r0, [r4, #IQ_BUSY]
    mov r8, #0
ifx_quiet_sleep_part:
    mov r10, #1
    mov r10, r10, lsl r8
    and r0, r7, r9
    tst r0, r10
    beq ifx_quiet_sleep_next
    ldr r0, [r4, #IQ_SLEEP]
    tst r0, r10
    bne ifx_quiet_sleep_next
    add r0, r4, #IQ_READ
    ldr r0, [r0, r8, lsl #2]
    ldr r1, =IQ_SAMPLES
    cmp r0, r1
    bne ifx_quiet_sleep_next
    mov r11, #0
    mov r0, #IQ_SYNTH
    cmp r0, #1
    beq ifx_quiet_sleep_ready
    mov r0, r8
    bl SC_PART_OBJ
    mov r11, r0
    ldr r12, =IQ_OWNS
    blx r12
    cmp r0, #0
    beq ifx_quiet_sleep_next
    mov r0, r11
    ldr r12, =IQ_PAIRED
    blx r12
    mov r11, r0
    cmp r11, #0
    beq ifx_quiet_sleep_ready
    cmp r8, #15
    bhs ifx_quiet_sleep_next
    orr r10, r10, r10, lsl #1
    and r0, r7, r9
    and r0, r0, r10
    cmp r0, r10
    bne ifx_quiet_sleep_next
    add r0, r4, #IQ_READ + 4
    ldr r0, [r0, r8, lsl #2]
    ldr r1, =IQ_SAMPLES
    cmp r0, r1
    bne ifx_quiet_sleep_next
    add r0, r8, #1
    bl ifx_quiet_candidate
    cmp r0, #1
    bne ifx_quiet_sleep_next
ifx_quiet_sleep_ready:
    ldr r0, [r4, #IQ_BUSY]
    tst r0, r10
    bne ifx_quiet_sleep_next
    mov r0, r8
    bl ifx_quiet_candidate
    cmp r0, #1
    bne ifx_quiet_sleep_next
    mov r0, r8
    mov r1, r11
    bl IQ_PART_OFF
    ldr r0, [r4, #IQ_SLEEP]
    orr r0, r0, r10
    str r0, [r4, #IQ_SLEEP]
ifx_quiet_sleep_next:
    add r8, r8, #1
    cmp r8, #16
    blo ifx_quiet_sleep_part
ifx_quiet_tick_out:
    add sp, sp, #4
    pop {r4-r11, pc}
.pool
