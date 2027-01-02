; SPDX-License-Identifier: GPL-2.0-or-later
; What DECAY/RELEASE does to the sound (tools/patch/sample_wave.py, docs/hintergrund/huellkurve.md).
;
; With AMP EG on the note rises for the attack and falls for the decay; the DSP's level is the square of the envelope the firmware
; reads from its curves. The picture is the wave with that level, or a full block of it for an oscillator, whose wave the CPU does not
; know. With AMP EG off DECAY is the time a one shot sample sounds, and the marker stands where it ends (sample_wave.s).

.equ RISING, 5                  ; the firmware's curves of the attack and the decay
.equ FALLING, 1
.equ STAGE, 402653160           ; 0xFFFFFF steps, 2000 times the rate a second, in frames of 48 kHz

; r7 = the part's record: +24 ATTACK, +25 DECAY/RELEASE, +30 AMP EG
sw_decay:
    mov r5, #6
    ldr r6, =main_layout
    ldrb r8, [r7, #30]
    bl sw_loaded
    cmp r0, #0
    blt sw_closed
    cmpeq r8, #0                    ; an oscillator without the envelope: DECAY does not change its level
    beq sw_closed
    mov r9, r0
    bl sw_stages
    cmp r9, #0
    bne sw_decay_sample
sw_tone_shown:                      ; r10, r11 = the attack and the decay in frames of 48 kHz
    mov r0, #FADED+TONE
sw_shown:                           ; r0 = MODE, r10, r11 = RISE, FALL: a picture without points
    str r0, [r4, #MODE]
    str r10, [r4, #RISE]
    str r11, [r4, #FALL]
    mov r0, #0
    str r0, [r4, #POINTS]
    str r0, [r4, #POINTS+4]
    str r0, [r4, #POINTS+8]
    mov r0, #3
    str r0, [r4, #ACTIVE]
    b sw_show

; r7 = the part's record, r8 = AMP EG -> r10, r11 = the attack and the decay in frames of 48 kHz. Clobbers r0 to r3, r12.
sw_stages:
    push {lr}
    cmp r8, #0
    ldrbne r0, [r7, #24]
    moveq r0, #2                    ; the firmware's own attack
    and r0, r0, #0x7F
    bl sw_stage
    mov r10, r0, lsr #1             ; an attack takes half the time
    ldrb r0, [r7, #25]
    and r0, r0, #0x7F
    bl sw_stage
    mov r11, r0
    pop {pc}

; r0 = a value of DECAY, 0 to 127 -> r0 how long its stage takes in frames of 48 kHz. Clobbers r1 to r3, r12.
sw_stage:
    push {lr}
    bl RATE
    mov r1, r0
    ldr r0, =STAGE
    bl DIVIDE
    pop {pc}

; WAVE as a wave at full height
sw_tone:
    add r0, r4, #WAVE
    ldr r1, =0x7FFF8001
    mov r2, #COLUMNS
to_column:
    str r1, [r0], #4
    subs r2, r2, #1
    bne to_column
    bx lr

; WAVE with the level the note has at each column; a sample's own wave goes to WHOLE
sw_fade:
    push {r5, r7-r11, lr}
    add r7, r4, #WAVE
    ldr r8, [r4, #MODE]
    ldr r9, [r4, #RISE]
    ldr r10, [r4, #FALL]
    mov r5, #0
fa_column:
    mov r0, r5
    tst r8, #TONE
    beq fa_sample
    ldr r1, =9362                   ; * 8 / 7: the value of DECAY whose stage ends in this column
    mul r0, r5, r1
    mov r0, r0, lsr #13
    bl sw_stage
    b fa_level
fa_sample:
    ldr r0, [r7]
    str r0, [r7, #WHOLE-WAVE]
    mov r0, r5
    bl sw_passed
    cmp r0, #0
    blt fa_next                     ; the note does not play it
fa_level:
    subs r1, r0, r9
    bhs fa_falling
    mov r1, r9
    bl sw_ratio
    mov r1, #RISING
    bl CURVE
    b fa_square
fa_falling:
    mov r0, r1
    cmp r0, r10
    movhs r0, #0
    bhs fa_scale
    mov r1, r10
    bl sw_ratio
    mov r1, #FALLING
    bl CURVE
    rsb r0, r0, #0x10000
    sub r0, r0, #1
fa_square:
    mul r1, r0, r0
    mov r0, r1, lsr #16
fa_scale:
    ldr r2, [r7]
    mov r1, r2, asr #16             ; highest
    mov r2, r2, lsl #16
    mov r2, r2, asr #16             ; lowest
    mul r3, r1, r0
    mul r12, r2, r0
    mov r3, r3, lsr #16
    mov r3, r3, lsl #16
    orr r3, r3, r12, lsr #16
    str r3, [r7]
fa_next:
    add r7, r7, #4
    add r5, r5, #1
    cmp r5, #COLUMNS
    blo fa_column
    pop {r5, r7-r11, pc}

; r0 < r1, both below 2^31 -> r0 = r0 / r1 as 16 bits
sw_ratio:
    cmp r1, #0x8000
    movhs r1, r1, lsr #1
    movhs r0, r0, lsr #1
    bhs sw_ratio
    cmp r0, r1
    subhs r0, r1, #1                ; the bits shifted out can make them equal
    mov r0, r0, lsl #16
    b DIVIDE
.pool
