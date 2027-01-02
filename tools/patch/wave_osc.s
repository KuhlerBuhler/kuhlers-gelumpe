; SPDX-License-Identifier: GPL-2.0-or-later
; OSC EDIT on a part that plays an oscillator (tools/patch/sample_wave.py, docs/hintergrund/oszillator-wellen.md): two periods of its
; wave, as OSC EDIT shapes it.
;
; The DSP makes the wave, so there is no memory to read it from. Its shape is calculated here from the oscillator's entry in the
; firmware's table and the value of OSC EDIT, the same way on the red and the blue, whose waves have the same numbers. A noise is
; drawn from fixed random numbers, so its picture changes only with OSC EDIT.
;
; A phase is a 32 bit number that wraps after a turn, a value has 16 bits with a sign.

; the entry of an oscillator, 32 bytes
.equ E_WAVE, 0x12               ; the wave, 1 to 0x24; 50 and up is a sample
.equ E_LOW, 0x16                ; the value at OSC EDIT 0 and at 127
.equ E_HIGH, 0x17
.equ E_VALUE, 0x18              ; the value when OSC EDIT does not change it (the byte behind it is 0)
.equ E_SECOND, 0x1C             ; the same for the second value: the pitch of X, the ratio of VPM

.equ SUBS, 8                    ; values a column
.equ POINTS_ALL, COLUMNS * SUBS
.equ STEP, 9586981              ; the phase from one value to the next: two turns over the picture
.equ LAST_WAVE, 0x24
.equ UNISON, 0x0D                ; and the three behind it

; the numbers of a shape, on the stack
.equ BASE, 0                    ; 0 saw, 1 square, 2 triangle, 3 sine
.equ AMOUNT, 4                  ; what the shape does with OSC EDIT
.equ STEP_1, 8                  ; the phases' steps
.equ STEP_2, 12
.equ PASS, 16                   ; not 0: through the high pass of the CHIP waves
.equ PASS_Y, 20
.equ PASS_X, 24
.equ RANDOM, 28
.equ HOLD, 32                   ; how long the noise stays at HELD
.equ HELD, 36
.equ LOW_1, 40                  ; the filters of the noises
.equ LOW_2, 44
.equ SKIP, 48                   ; 2: every second value is enough
.equ NUMBERS, 52

; r7 = the part's record
sw_osc_wave:
    ldrh r0, [r7, #12]
    ldr r1, =OSC_SLOTS
    cmp r0, r1
    bhs sw_closed
    ldr r1, =OSC_TABLE
    ldr r1, [r1]
    add r8, r1, r0, lsl #5
    ldrh r10, [r8, #E_WAVE]
    sub r0, r10, #1
    cmp r0, #LAST_WAVE
    bhs sw_closed
    add r0, r8, #E_VALUE
    bl ow_value
    mov r9, r0
    add r0, r8, #E_SECOND
    bl ow_value
    mov r9, r9, lsl #16
    mov r0, r0, lsl #16
    orr r11, r9, r0, lsr #16
    mov r5, #5
    ldr r6, =main_layout
    mov r0, #SHAPE
    b sw_shown

; r0 = a value's place in the entry r8, r7 = the part's record -> r0 the value (0xC0086CF8 and 0xC0086A78 of the blue). Clobbers r1 to r3.
ow_value:
    ldrb r1, [r0, #1]
    cmp r1, #0
    ldrsbeq r0, [r0]
    bxeq lr
    ldrsb r1, [r8, #E_LOW]
    ldrsb r2, [r8, #E_HIGH]
    ldrb r0, [r7, #15]
    and r0, r0, #0x7F
    mov r0, r0, lsl #1
    add r0, r0, #1
    sub r3, r2, r1
    add r3, r3, #1
    mul r3, r0, r3
    add r0, r1, r3, asr #8
    bx lr

; WAVE with the shape: RISE = the wave, FALL = the value << 16 and the second value
sw_shape:
    push {r4-r11, lr}
    sub sp, sp, #NUMBERS
    add r6, r4, #WAVE
    ldr r10, [r4, #RISE]
    ldr r11, [r4, #FALL]
    mov r4, sp
    mov r0, #0
    mov r1, #NUMBERS
sh_clear:
    subs r1, r1, #4
    str r0, [r4, r1]
    bne sh_clear
    ldr r0, =STEP
    str r0, [r4, #STEP_1]
    str r0, [r4, #STEP_2]
    ldr r0, =0x2545F491
    str r0, [r4, #RANDOM]
    mov r5, #0
    mov r8, #0
    mov r9, r11, asr #16            ; the value
    mov r11, r11, lsl #16
    mov r11, r11, asr #16           ; the second value
    cmp r10, #9
    blo sh_simple
    cmp r10, #0x21
    bhs sh_chip
    sub r10, r10, #9
    and r0, r10, #3
    str r0, [r4, #BASE]
    mov r10, r10, lsr #2
    ldr r1, =sh_groups
    ldr pc, [r1, r10, lsl #2]
sh_simple:
    ldr r1, =sh_simples
    ldr pc, [r1, r10, lsl #2]
sh_chip:
    mov r0, #1
    str r0, [r4, #PASS]
    sub r10, r10, #0x21
    ldr r1, =sh_chips
    ldr pc, [r1, r10, lsl #2]

; every one of these sets the numbers of its shape, r5 and r8 = the phases at the start, r11 = the shape
sh_saw:                             ; two saws, half a turn apart at the end of OSC EDIT
    bl sh_part
    mov r8, r0, lsl #16
    ldr r11, =do_both
    b sh_run
sh_pulse:
    bl sh_part
    mov r0, r0, lsl #16
    add r0, r0, #0x80000000
    cmp r0, #0xFF000000             ; at the end a needle stays
    movhi r0, #0xFF000000
    str r0, [r4, #AMOUNT]
    ldr r11, =do_pulse
    b sh_run
sh_triangle:                        ; up to three times as high, folded back at the limits
    bl sh_part
    mov r0, r0, lsl #2
    add r0, r0, #0x10000
    str r0, [r4, #AMOUNT]
    mov r0, #2
    str r0, [r4, #BASE]
    ldr r11, =do_fold
    b sh_run
sh_sine:                            ; bends its own phase, by a turn at the end
    mov r0, #3
    str r0, [r4, #BASE]
    mov r8, #0x80000000
    bl sh_part
    mul r1, r0, r0
    mov r0, r1, lsr #14
    b sh_bent
sh_dual:
    mov r0, r9
    bl sh_other
    ldr r11, =do_both
    b sh_run
sh_unison:                          ; five voices that drift apart: a moment of it, up to an eighth of a turn from one to the next
    mov r0, r9, lsl #22
    str r0, [r4, #AMOUNT]
    mov r0, #2
    str r0, [r4, #SKIP]
    ldr r0, [r4, #STEP_1]
    mov r0, r0, lsl #1
    str r0, [r4, #STEP_1]
    ldr r11, =do_five
    b sh_run
sh_sync:
    mov r0, #96                     ; an octave for every 32 of OSC EDIT
    mul r0, r9, r0
    bl sh_ratio
    str r0, [r4, #AMOUNT]
    ldr r11, =do_sync
    b sh_run
sh_ring:
    ldr r0, [r4, #BASE]
    cmp r0, #0
    ldrne r1, [r4, #STEP_1]         ; the product of two waves has twice their pitch, the DSP plays all but the saws an octave lower
    movne r1, r1, lsr #1
    strne r1, [r4, #STEP_1]
    mov r0, r9
    bl sh_other
    mov r8, #0x40000000
    ldr r11, =do_ring
    b sh_run
sh_cross:                           ; X: the second value is a pitch
    mov r0, r11
    bl sh_other
    b sh_index
sh_vpm:                             ; VPM: it is a multiple of the pitch, 0 the half
    cmp r11, #32
    movgt r11, #32
    ldr r0, [r4, #STEP_1]
    cmp r11, #0
    mulgt r1, r0, r11
    movle r1, r0, lsr #1
    str r1, [r4, #STEP_2]
    movgt r10, r11, lsl #16
    movle r10, #0x8000
sh_index:                           ; r10 = the ratio: 30 turns over it, with the square of the value
    bl sh_part
    mul r1, r0, r0
    mov r0, r1, lsr #15
    mov r1, #30
    mul r0, r1, r0                  ; turns << 15
    mov r1, r10, lsr #6
    mov r0, r0, lsl #10
    bl DIVIDE
    mov r0, r0, lsl #1              ; turns << 16
sh_bent:
    str r0, [r4, #AMOUNT]
    ldr r11, =do_bent
    b sh_run

sh_chip_noise:                      ; pulses of random sign, held as long as the DSP does
    ldr r1, =CHIP_HOLDS
    ldr r0, [r1, r9, lsl #2]
    str r0, [r4, #AMOUNT]
    ldr r11, =do_chip_noise
    b sh_run
sh_chip_pulse:
    cmp r9, #8
    add r0, r9, #1
    mov r0, r0, lsl #28
    movhs r0, #0xC0000000
    str r0, [r4, #AMOUNT]
    ldr r11, =do_pulse
    b sh_run
sh_chip_stairs:                     ; OSC EDIT clears bits of the triangle
    bl sh_part
    orr r0, r0, #0x700
    orr r0, r0, #0xFF
    str r0, [r4, #AMOUNT]
    ldr r11, =do_stairs
    b sh_run
sh_chip_teeth:                      ; a triangle and one with n times its pitch and an nth of its height
    mov r0, #0
    str r0, [r4, #PASS]
    mov r0, #0x8000
    mov r1, r9
    bl DIVIDE
    str r0, [r4, #AMOUNT]
    ldr r0, [r4, #STEP_1]
    mul r1, r0, r9
    str r1, [r4, #STEP_2]
    ldr r11, =do_teeth
    b sh_run

sh_lofi:                            ; held for 1 to 512 frames
    mul r0, r9, r9
    ldr r1, =575
    mul r0, r1, r0
    mov r0, r0, lsr #8
    bl sh_ratio
    mov r0, r0, lsr #9
    str r0, [r4, #AMOUNT]
    ldr r11, =do_lofi
    b sh_settled
sh_low:                             ; the low pass opens by nine octaves
    ldr r11, =do_low
    b sh_opened
sh_high:
    ldr r11, =do_high
sh_opened:
    sub r0, r9, #127
    mov r1, #218
    mul r0, r1, r0
    bl sh_ratio
    mov r0, r0, lsr #1
    str r0, [r4, #AMOUNT]
    b sh_settled
sh_peak:                            ; a band pass at the pitch, narrower with OSC EDIT
    rsb r0, r9, #0
    mov r0, r0, lsl #7
    bl sh_ratio
    str r0, [r4, #AMOUNT]
    ldr r11, =do_peak
    b sh_settled

sh_settled:                         ; a turn in front of the picture lets the filters settle
    ldr r9, =-POINTS_ALL / 2
    b sh_first
sh_run:
    ldr r0, [r4, #PASS]
    cmp r0, #0
    bne sh_settled
    mov r9, #0
sh_first:
    ldr r0, [r4, #SKIP]
    cmp r0, #0
    moveq r0, #1
    str r0, [r4, #SKIP]
    mov r10, #0                     ; the last value
sh_next:
    mov lr, pc
    bx r11
    ldr r1, [r4, #PASS]
    cmp r1, #0
    beq sh_through
    mov r0, r0, asr #1
    ldr r1, [r4, #PASS_X]
    str r0, [r4, #PASS_X]
    ldr r2, [r4, #PASS_Y]
    add r2, r2, r0
    sub r2, r2, r1
    ldr r1, =32238                  ; the DSP's .9901 a frame
    mul r0, r1, r2
    mov r0, r0, asr #15
    str r0, [r4, #PASS_Y]
    ldr r1, =0x7FFF
    cmp r0, r1
    movgt r0, r1
    cmn r0, r1
    rsblt r0, r1, #0
sh_through:
    cmp r9, #0
    blt sh_kept
    tst r9, #SUBS-1                 ; a column goes from its lowest to its highest value, and joins the one before
    bne sh_column
    cmp r9, #0
    moveq r10, r0
    mov r2, r10
    mov r3, r10
    b sh_grow
sh_column:
    ldr r3, [r6]
    mov r2, r3, asr #16             ; highest
    mov r3, r3, lsl #16
    mov r3, r3, asr #16             ; lowest
sh_grow:
    cmp r2, r0
    movlt r2, r0
    cmp r3, r0
    movgt r3, r0
    mov r3, r3, lsl #16
    mov r3, r3, lsr #16
    orr r3, r3, r2, lsl #16
    str r3, [r6]
    ldr r1, [r4, #SKIP]
    add r1, r1, r9
    tst r1, #SUBS-1
    addeq r6, r6, #4
sh_kept:
    mov r10, r0
    ldr r0, [r4, #STEP_1]
    add r5, r5, r0
    ldr r0, [r4, #STEP_2]
    add r8, r8, r0
    ldr r0, [r4, #SKIP]
    add r9, r9, r0
    cmp r9, #POINTS_ALL
    blt sh_next
    add sp, sp, #NUMBERS
    pop {r4-r11, pc}

; r9 = a value -> r0 = the part of 127 it is, 0 to 0x7FFE; less than 0 counts as 0. Clobbers r1.
sh_part:
    cmp r9, #0
    movle r0, #0
    ldrgt r1, =258
    mulgt r0, r9, r1
    bx lr

; r0 = a value of the DUAL waves -> STEP_2 as many semitones over STEP_1 as the firmware's table has for it, r10 = the ratio << 16.
; Clobbers r0 to r3, r12.
sh_other:
    push {lr}
    cmp r0, #63
    movgt r0, #63
    cmn r0, #63
    mvnlt r0, #62
    ldr r1, =PITCH
    add r1, r1, r0, lsl #1
    ldrsh r0, [r1]
    bl sh_ratio
    mov r10, r0
    ldr r1, [r4, #STEP_1]
    bl sh_times
    str r0, [r4, #STEP_2]
    pop {pc}

; r0 = 256ths of a semitone -> r0 the ratio << 16. Clobbers r1 to r3, r12.
sh_ratio:
    mov r3, #0
ra_up:
    cmp r0, #0
    addlt r0, r0, #0xC00
    sublt r3, r3, #1
    blt ra_up
ra_down:
    cmp r0, #0xC00
    subge r0, r0, #0xC00
    addge r3, r3, #1
    bge ra_down
    and r2, r0, #0xFF
    mov r0, r0, lsr #8
    ldr r1, =semitones
    add r1, r1, r0, lsl #2
    ldmia r1, {r0, r1}
    sub r1, r1, r0
    mul r12, r1, r2
    add r0, r0, r12, lsr #8
    cmp r3, #0
    movge r0, r0, lsl r3
    rsblt r3, r3, #0
    movlt r0, r0, lsr r3
    bx lr

; r0 = a ratio << 16, r1 = a phase -> r0 the phase that many times. Clobbers r1 to r3.
sh_times:
    mov r2, r1, lsr #16
    mul r3, r2, r0
    mov r1, r1, lsl #16
    mov r1, r1, lsr #24
    mul r2, r1, r0
    add r0, r3, r2, lsr #8
    bx lr

; r0 = a phase -> r0 the value of the wave BASE there. Clobbers r1, r2.
sh_base:
    ldr r1, [r4, #BASE]
    cmp r1, #1
    movlo r0, r0, asr #16
    bxlo lr
    moveq r0, r0, asr #31
    eoreq r0, r0, #0x7F00
    eoreq r0, r0, #0xFF
    bxeq lr
    cmp r1, #3
    beq sh_sin
sh_tri:
    add r0, r0, #0xC0000000
    cmp r0, #0
    rsblt r0, r0, #0
    mov r0, r0, lsr #15
    sub r0, r0, r0, lsr #16
    rsb r0, r0, #0x7F00
    add r0, r0, #0xFF
    bx lr
sh_sin:                             ; two parabolas, a thousandth beside the sine
    push {lr}
    bl sh_tri
    cmp r0, #0
    rsblt r1, r0, #0x10000
    addlt r1, r0, #0x10000
    rsbge r1, r0, #0x10000
    mul r0, r1, r0
    mov r0, r0, asr #15
    cmp r0, #0
    rsblt r1, r0, #0
    movge r1, r0
    ldr r2, =7373
    mul r1, r2, r1
    ldr r2, =25394
    add r1, r2, r1, lsr #15
    mul r0, r1, r0
    mov r0, r0, asr #15
    pop {pc}

; the shapes: r5, r8 = the phases -> r0 the value. They keep r4 to r11.
do_both:
    push {r7, lr}
    mov r0, r5
    bl sh_base
    mov r7, r0
    mov r0, r8
    bl sh_base
    add r0, r0, r7
    mov r0, r0, asr #1
    pop {r7, pc}
do_ring:
    push {r7, lr}
    mov r0, r5
    bl sh_base
    mov r7, r0
    mov r0, r8
    bl sh_base
    mul r1, r0, r7
    mvn r0, r1, asr #16             ; half the height, the picture fills it anyway
    pop {r7, pc}
do_pulse:
    ldr r1, [r4, #AMOUNT]
    cmp r5, r1
    ldrlo r0, =0x7FFF
    ldrhs r0, =-0x7FFF
    bx lr
do_fold:
    push {lr}
    mov r0, r5
    bl sh_tri
    ldr r1, [r4, #AMOUNT]
    mov r0, r0, asr #1
    mov r1, r1, lsr #2
    mul r2, r0, r1
    mov r0, r2, asr #13
    ldr r1, =0x7FFF
    cmp r0, r1
    rsbgt r0, r0, r1, lsl #1
    cmn r0, r1
    addlt r0, r0, r1, lsl #1
    rsblt r0, r0, #0
    pop {pc}
do_bent:
    push {lr}
    mov r0, r8
    bl sh_sin
    ldr r1, [r4, #AMOUNT]
    mul r2, r0, r1
    add r0, r5, r2, lsl #1
    b sh_based
do_sync:
    push {lr}
    ldr r0, [r4, #AMOUNT]
    mov r1, r5
    bl sh_times
sh_based:                           ; here a saw starts at its lowest value
    ldr r1, [r4, #BASE]
    cmp r1, #0
    addeq r0, r0, #0x80000000
    pop {lr}
    b sh_base
do_five:
    push {r7-r9, lr}
    ldr r7, [r4, #AMOUNT]
    sub r8, r5, r7, lsl #1
    mov r9, #0
    mov r3, #5
fv_next:
    mov r0, r8
    bl sh_base
    add r9, r9, r0
    add r8, r8, r7
    subs r3, r3, #1
    bne fv_next
    ldr r1, =13107
    mov r0, r9, asr #2
    mul r1, r0, r1
    mov r0, r1, asr #14
    pop {r7-r9, pc}
do_stairs:
    push {lr}
    mov r0, r5
    bl sh_tri
    ldr r1, [r4, #AMOUNT]
    cmp r0, #0
    rsbge r0, r0, #0
    bic r0, r0, r1                  ; keeps the sign
    rsbge r0, r0, #0
    pop {pc}
do_teeth:
    push {r7, lr}
    mov r0, r8
    bl sh_tri
    ldr r1, [r4, #AMOUNT]
    mul r7, r1, r0
    mov r0, r5
    bl sh_tri
    add r0, r0, r7, asr #15
    mov r0, r0, asr #1
    pop {r7, pc}

sh_random:                          ; -> r0. Clobbers r1.
    ldr r0, [r4, #RANDOM]
    eor r0, r0, r0, lsl #13
    eor r0, r0, r0, lsr #17
    eor r0, r0, r0, lsl #5
    str r0, [r4, #RANDOM]
    bx lr
sh_held:                            ; r0 = a random number that stays for AMOUNT 128ths of a frame. Clobbers r1, r2.
    ldr r1, [r4, #HOLD]
    subs r1, r1, #210               ; a value of the picture is 1.64 frames
    strgt r1, [r4, #HOLD]
    ldrgt r0, [r4, #HELD]
    bxgt lr
    ldr r2, [r4, #AMOUNT]
    adds r1, r1, r2
    movlt r1, #0
    str r1, [r4, #HOLD]
    push {lr}
    bl sh_random
    str r0, [r4, #HELD]
    pop {pc}
do_chip_noise:
    push {lr}
    bl sh_held
    mov r0, r0, asr #31
    eor r0, r0, #0x7F00
    eor r0, r0, #0xFF
    pop {pc}
do_lofi:
    push {lr}
    bl sh_held
    mov r0, r0, asr #16
    pop {pc}
do_low:                             ; two low passes in a row, their values << 8
    push {lr}
    bl sh_filter
    ldr r2, [r4, #LOW_2]
    sub r0, r0, r2, asr #8
    mul r0, r3, r0
    add r0, r2, r0, asr #7
    str r0, [r4, #LOW_2]
    mov r0, r0, asr #8
    pop {pc}
do_high:
    push {lr}
    bl sh_filter
    sub r0, r12, r0, asr #1
    pop {pc}
sh_filter:                          ; -> r0 the first low pass, r12 its input, r3 = AMOUNT. Clobbers r1, r2.
    push {lr}
    bl sh_random
    mov r12, r0, asr #17
    ldr r3, [r4, #AMOUNT]
    ldr r2, [r4, #LOW_1]
    sub r0, r12, r2, asr #8
    mul r0, r3, r0
    add r0, r2, r0, asr #7
    str r0, [r4, #LOW_1]
    mov r0, r0, asr #8
    pop {pc}
do_peak:                            ; LOW_1 the low pass, LOW_2 the band pass, << 4
    push {lr}
    bl sh_random
    mov r12, r0, asr #17
    ldr r1, [r4, #LOW_1]
    ldr r2, [r4, #LOW_2]
    ldr r3, =459                    ; 2 pi / 448, a turn has 448 values
    mov r0, r2, asr #4
    mul r0, r3, r0
    add r1, r1, r0, asr #11
    str r1, [r4, #LOW_1]
    ldr r0, [r4, #AMOUNT]
    mov r3, r2, asr #6
    mul r3, r0, r3
    rsb r0, r1, r12, lsl #4
    sub r0, r0, r3, asr #10
    ldr r3, =459
    mov r0, r0, asr #4
    mul r0, r3, r0
    add r2, r2, r0, asr #11
    str r2, [r4, #LOW_2]
    mov r0, r2, asr #4
    add r0, r0, r12, asr #5
    pop {pc}
    .align 4
sh_simples:
    .word sh_saw, sh_saw, sh_pulse, sh_triangle, sh_sine, sh_lofi, sh_low, sh_high, sh_peak
sh_groups:
    .word sh_dual, sh_unison, sh_sync, sh_ring, sh_cross, sh_vpm
sh_chips:
    .word sh_chip_noise, sh_chip_pulse, sh_chip_stairs, sh_chip_teeth
.pool
