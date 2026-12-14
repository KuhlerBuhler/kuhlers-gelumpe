; ---- DRAW WAVE's render (tools/patch/paint_osc.py is the reference, test_paint_osc.py holds both bit for bit)
.equ PO_STATE, 0                ; byte: FF not started, 1 the wave lies on 498, 2 498 holds another sample, 3 no room in the DSP memory
.equ PO_DRAW, 1                 ; byte: the touch: 0 none, 1 it paints (it began with SHIFT held on 498), 2 the firmware's
.equ PO_LASTX, 2                ; byte: the point the touch painted last, FF none
.equ PO_LASTV, 3                ; byte: its value
.equ PO_DSP_AT, 4               ; word: the DSP byte address of the wave (egg_sample.py PAINT_DSP_AT)
.equ PO_SHOWN, 8                ; byte: 1 while the picture of the wave is on the main screen
.equ PO_LED, 9                  ; byte: the level last asked for the SHIFT LED
.equ PO_FORCE, 10               ; byte: 1 renders at the next frame whatever the points
.equ PO_H, 11                   ; byte: the harmonics the loop was last rendered with, 1 to 32 (OSC EDIT, paint_harmonics); 0 is 32
.equ PO_TAP, 12                 ; byte: 1 while the press of TAP that rolled a random wave waits for its release
.equ PO_TEXT, 13                ; 3 bytes: the value text of the OSC EDIT window, "1" to "32"
.equ PO_LAST, 16                ; 128 bytes: the points last rendered
.equ PO_COEF, 144               ; 32 pairs of words: a' and b' of harmonics 1 to 32
.equ PO_PCM, 400                ; 512 halfwords: the loop
.equ PO_RNG, 1424               ; word: the xorshift32 state of the random wave, kept from press to press

; r4 = PAINT: the points at PO_LAST -> the loop at PO_PCM (and the coefficients at PO_COEF). Keeps r4 to r11.
paint_render:
    push {r4-r11, lr}
    ldr r6, =paint_sine
    add r10, r4, #PO_COEF
    mov r11, #4                 ; 4h: the step of harmonic h over 128 points in a table of 512
pr_harmonic:
    mov r7, #0
    mov r8, #0
    mov r2, #0
    add r9, r4, #PO_LAST
    mov r5, #128
pr_point:
    ldrb r0, [r9], #1
    sub r0, r0, #128
    and r3, r2, #127
    tst r2, #128
    rsbne r3, r3, #128
    mov r3, r3, lsl #1
    ldrh r3, [r6, r3]
    tst r2, #256
    rsbne r3, r3, #0
    mla r8, r0, r3, r8
    add r1, r2, #128
    and r3, r1, #127
    tst r1, #128
    rsbne r3, r3, #128
    mov r3, r3, lsl #1
    ldrh r3, [r6, r3]
    tst r1, #256
    rsbne r3, r3, #0
    mla r7, r0, r3, r7
    add r2, r2, r11
    subs r5, r5, #1
    bne pr_point
    mov r7, r7, asr #16
    mov r8, r8, asr #16
    stmia r10!, {r7, r8}
    add r11, r11, #4
    cmp r11, #128
    bls pr_harmonic
    ldrb r0, [r4, #PO_H]        ; the harmonics above PO_H drop out (OSC EDIT)
    cmp r0, #0
    moveq r0, #32
    add r9, r4, #PO_COEF
    add r9, r9, r0, lsl #3
    mov r1, #0
    mov r2, #0
pr_cut:
    cmp r0, #32
    bhs pr_cut_done
    stmia r9!, {r1, r2}
    add r0, r0, #1
    b pr_cut
pr_cut_done:
    add r9, r4, #PO_COEF        ; the bound of the sum: |a'| + |b'| over all
    mov r5, #64
    mov r12, #0
pr_bound:
    ldr r0, [r9], #4
    cmp r0, #0
    rsblt r0, r0, #0
    add r12, r12, r0
    subs r5, r5, #1
    bne pr_bound
    mov r11, #0                 ; the smallest shift with bound <= 2^shift: the sum fits 16 bits
    mov r0, #1
pr_shift:
    cmp r0, r12
    bhs pr_sum
    add r11, r11, #1
    mov r0, r0, lsl #1
    b pr_shift
pr_sum:
    add r10, r4, #PO_PCM
    mov r12, #0                 ; the peak
    mov r0, #0
pr_sample:
    mov r1, #0
    mov r2, r0
    add r9, r4, #PO_COEF
    mov r5, #32
pr_term:
    ldmia r9!, {r7, r8}
    and r3, r2, #127
    tst r2, #128
    rsbne r3, r3, #128
    mov r3, r3, lsl #1
    ldrh r3, [r6, r3]
    tst r2, #256
    rsbne r3, r3, #0
    mla r1, r8, r3, r1
    add lr, r2, #128
    and r3, lr, #127
    tst lr, #128
    rsbne r3, r3, #128
    mov r3, r3, lsl #1
    ldrh r3, [r6, r3]
    tst lr, #256
    rsbne r3, r3, #0
    mla r1, r7, r3, r1
    add r2, r2, r0
    subs r5, r5, #1
    bne pr_term
    mov r1, r1, asr r11
    strh r1, [r10], #2
    cmp r1, #0
    rsblt r1, r1, #0
    cmp r1, r12
    movgt r12, r1
    add r0, r0, #1
    cmp r0, #512
    blo pr_sample
    cmp r12, #0
    beq pr_done
    ldr r0, =0x3F448000         ; 32393 << 15: the factor that brings the peak to 32393, in Q15
    mov r1, r12
    bl paint_udiv
    mov r2, r0
    add r10, r4, #PO_PCM
    mov r5, #512
pr_scale:
    ldrsh r1, [r10]
    mul r1, r2, r1
    mov r1, r1, asr #15
    strh r1, [r10], #2
    subs r5, r5, #1
    bne pr_scale
pr_done:
    pop {r4-r11, pc}

; r0 / r1 -> r0, unsigned, r1 not 0. Clobbers r1 to r3.
paint_udiv:
    mov r2, #0
    mov r3, #1
pu_align:
    cmp r1, r0, lsr #1
    movls r1, r1, lsl #1
    movls r3, r3, lsl #1
    bls pu_align
pu_step:
    cmp r0, r1
    subhs r0, r0, r1
    orrhs r2, r2, r3
    mov r1, r1, lsr #1
    movs r3, r3, lsr #1
    bne pu_step
    mov r0, r2
    bx lr

; r0 = i -> r0 the Q15 sine of i / 512 of a turn (any i, only its low 9 bits count). Clobbers r1, r2.
paint_sin:
    and r1, r0, #127
    tst r0, #128
    rsbne r1, r1, #128
    mov r1, r1, lsl #1
    ldr r2, =paint_sine
    ldrh r1, [r2, r1]
    tst r0, #256
    rsbne r1, r1, #0
    mov r0, r1
    bx lr
.pool
.align 4
paint_sine:                     ; round(32767 * sin(pi/2 * j/128)) for j 0 to 128, a halfword each
    .word 0x1920000, 0x4b60324, 0x7d90648, 0xafb096a, 0xe1c0c8c, 0x113a0fab, 0x145512c8, 0x176e15e2
    .word 0x1a8218f9, 0x1d931c0b, 0x209f1f1a, 0x23a62223, 0x26a82528, 0x29a32826, 0x2c992b1f, 0x2f872e11
    .word 0x326e30fb, 0x354d33df, 0x382436ba, 0x3af2398c, 0x3db83c56, 0x40733f17, 0x432541ce, 0x45cd447a
    .word 0x4869471c, 0x4afb49b4, 0x4d814c3f, 0x4ffb4ebf, 0x52685133, 0x54c9539b, 0x571d55f5, 0x59645842
    .word 0x5b9c5a82, 0x5dc75cb3, 0x5fe35ed7, 0x61f060eb, 0x63ee62f1, 0x65dd64e8, 0x67bc66cf, 0x698b68a6
    .word 0x6b4a6a6d, 0x6cf86c23, 0x6e966dc9, 0x70226f5e, 0x719d70e2, 0x73077254, 0x745f73b5, 0x75a57504
    .word 0x76d87641, 0x77fa776b, 0x79097884, 0x7a057989, 0x7aee7a7c, 0x7bc57b5c, 0x7c887c29, 0x7d397ce3
    .word 0x7dd57d89, 0x7e5f7e1d, 0x7ed57e9c, 0x7f377f09, 0x7f867f61, 0x7fc17fa6, 0x7fe97fd8, 0x7ffd7ff5
    .word 0x7fff
