; SPDX-License-Identifier: GPL-2.0-or-later
; The wave pictures' drawing (tools/patch/sample_wave.py): WAVE with its markers and a text line into CANVAS, and CANVAS over the display.

; r0 = frames from the start of a section, r1 = its length -> r0 the column, less than 0 in front of it
sw_column:
    cmp r0, #0
    mvnlt r0, #0
    bxlt lr
    cmp r1, #0x1000000              ; frame * COLUMNS stays in 31 bits
    movhs r1, r1, lsr #4
    movhs r0, r0, lsr #4
    rsb r0, r0, r0, lsl #3
    mov r0, r0, lsl #4
    b DIVIDE

; the whole picture into CANVAS, r6 = the layout, r7 = the marker's frame
sw_draw:
    push {r7-r11, lr}
    add r0, r4, #CANVAS
    mov r1, #0
    mov r2, #256
sd_clear:
    str r1, [r0], #4
    subs r2, r2, #1
    bne sd_clear
    bl sw_gather
    add r0, r4, #WAVE               ; the loudest value fills the height
    mov r1, #COLUMNS
    ldr r2, =FLOOR
    ldr r3, [r4, #MODE]
    tst r3, #SHAPE
    beq sd_loudest
    ldr r3, [r4, #RISE]
    sub r3, r3, #UNISON
    cmp r3, #4
    ldrlo r2, =0x7FFF               ; the voices of a unison get quieter as they drift apart
sd_loudest:
    ldr r3, [r0], #4
    mov r12, r3, asr #16
    cmp r2, r12
    movlt r2, r12
    mov r3, r3, lsl #16
    cmp r3, #0
    rsblt r3, r3, #0
    movlt r3, r3, lsr #16
    cmplt r2, r3
    movlt r2, r3
    subs r1, r1, #1
    bne sd_loudest
    mov r1, r2
    ldrb r0, [r6, #5]
    mov r0, r0, lsl #20
    bl DIVIDE
    str r0, [r4, #GAIN]
    ldr r0, [r4, #MODE]
    tst r0, #FADED
    blne sw_fade
    mvn r0, #-OUTSIDE-1
    str r0, [r4, #MARKS+12]
    ldr r1, [r4, #MODE]
    tst r1, #TONE+SHAPE
    strne r0, [r4, #MARKS]          ; no point is in the picture, and nothing of it is cut off
    movne r1, #COLUMNS
    strne r1, [r4, #MARKS+4]
    strne r0, [r4, #MARKS+8]
    bne sd_marked
    ldr r8, [r4, #FIRST]            ; the points in columns of the section
    mov r9, #0
sd_mark:
    add r0, r4, #POINTS
    ldr r0, [r0, r9, lsl #2]
    sub r0, r0, r8
    ldr r1, [r4, #SPAN]
    bl sw_column
    cmp r0, #COLUMNS                ; END behind the last frame
    moveq r0, #COLUMNS-1
    add r1, r4, #MARKS
    str r0, [r1, r9, lsl #2]
    add r9, r9, #1
    cmp r9, #3
    blo sd_mark
sd_marked:
    ldrb r1, [r6, #4]
    bl sw_wave
    ldrb r9, [r6, #6]               ; the text line's top, 0 none
    cmp r9, #0
    beq sd_title
    ldr r0, [r4, #ACTIVE]
    ldr r2, =names
    add r2, r2, r0, lsl #3
    mov r0, #LEFT
    bl sw_text
    ldr r0, [r4, #ORIG]
    mov r10, r0, lsr #1
    tst r0, #1
    ldrne r2, =str_orig
    movne r0, #LEFT+34
    blne sw_text
    mov r8, #LEFT+COLUMNS-5
    cmp r7, #0
    movlt r7, #0
sd_digit:                           ; the frame number from its last digit on, at least up to the one the dial turns
    subs r10, r10, #1
    bleq sw_cursor
    mov r0, r7
    mov r1, #10
    bl DIVIDE
    add r1, r0, r0, lsl #2
    sub r2, r7, r1, lsl #1
    mov r7, r0
    mov r0, r8
    bl sw_glyph
    sub r8, r8, #6
    cmp r8, #LEFT                   ; never in front of the picture, whatever digit the firmware names
    blt sd_done
    cmp r7, #0
    cmpeq r10, #0
    bgt sd_digit
sd_done:
    pop {r7-r11, pc}
sd_title:                           ; the window's own title, which the picture covers: its first and its last word beside the value
    ldr r0, =KNOB_OBJECT
    bl TITLE
    mov r8, r0
    mov r7, #0
sd_word:
    ldrb r2, [r0], #1
    cmp r2, #0x20
    moveq r7, r0
    cmp r2, #0x2F                   ; SAMPLE/OSC EDIT stands over a wave
    cmpeq r7, #0
    moveq r8, r0
    cmp r2, #0
    bne sd_word
    mov r9, #TITLE_TOP
    bl sw_word
    movs r8, r7
    movne r9, #TITLE_TOP+8
    blne sw_word
    b sd_done

; r8 = capital letters up to anything else, r9 = top row
sw_word:
    push {r10, lr}
    mov r10, #TITLE_LEFT
wo_next:
    ldrb r2, [r8], #1
    sub r2, r2, #0x41
    cmp r2, #25
    cmpls r10, #TITLE_LAST
    pophi {r10, pc}
    add r2, r2, #LETTERS
    mov r0, r10
    bl sw_glyph
    add r10, r10, #6
    b wo_next

; r8 = a digit's display column, r9 = its top row: a full box, in which the digit is left out
sw_cursor:
    push {r5, r8, lr}
    sub r8, r8, #1
    mov r5, #7
cu_next:
    mov r0, r8
    sub r1, r9, #1
    ldr r2, =0x1FF
    bl sw_put
    add r8, r8, #1
    subs r5, r5, #1
    bne cu_next
    pop {r5, r8, pc}

; r1 = the wave's top row: WAVE with MARKS, in the layout's half height. A note that plays backwards is drawn as it sounds, the
; whole picture turned round.
sw_wave:
    push {r5, r7-r11, lr}
    sub sp, sp, #8
    ldr r0, [r4, #MODE]
    and r0, r0, #BACKWARDS
    stmia sp, {r0, r1}
    add r7, r4, #WAVE
    ldrb r11, [r6, #5]              ; half the height
    mov r5, #0                      ; the column
wv_column:
    ldr r8, =0x55555555             ; every second pixel: what is not heard
    tst r5, #1
    movne r8, r8, lsl #1
    ldr r0, [r7, r5, lsl #2]
    bl sw_pixels
    mov r10, r0
    ldr r0, [r4, #MODE]
    and r0, r0, #FADED+TONE
    cmp r0, #FADED
    bne wv_cut
    add r0, r4, #WHOLE
    ldr r0, [r0, r5, lsl #2]
    bl sw_pixels
    and r0, r0, r8
    orr r10, r10, r0
wv_cut:
    mov r3, r8
    add r8, r4, #MARKS
    ldmia r8, {r0, r1, r2}
    cmp r5, r0
    blt wv_grey
    cmp r5, r1
    ble wv_marks
wv_grey:                            ; cut off
    and r10, r10, r3
wv_marks:
    mov r3, #2                      ; the column's full height
    mov r3, r3, lsl r11
    mov r3, r3, lsl r11
    sub r3, r3, #1
    cmp r5, r0
    cmpne r5, r1
    cmpne r5, r2
    ldreq r10, =0x33333333
    andeq r10, r10, r3
    ldr r0, [r4, #ACTIVE]
    ldr r0, [r8, r0, lsl #2]
    subs r0, r5, r0
    moveq r10, r3
    rsblt r0, r0, #0
    cmp r0, #1
    moveq r10, #0                   ; dark beside the marker
    ldmia sp, {r0, r1}
    cmp r0, #0
    addeq r0, r5, #LEFT
    rsbne r0, r5, #LEFT+COLUMNS-1
    mov r2, r10
    bl sw_put
    add r5, r5, #1
    cmp r5, #COLUMNS
    blo wv_column
    add sp, sp, #8
    pop {r5, r7-r11, pc}

; r0 = a column's peaks, r11 = half the height -> r0 its pixels, bit 0 the top row. Clobbers r1 to r3, r12.
sw_pixels:
    mov r1, r0, asr #16             ; highest
    mov r0, r0, lsl #16
    mov r0, r0, asr #16             ; lowest
    cmp r1, r0
    movlt r0, #0
    bxlt lr
    ldr r2, [r4, #GAIN]
    mul r3, r1, r2
    mul r12, r0, r2
    sub r3, r11, r3, asr #20
    sub r12, r11, r12, asr #20
    cmp r3, #0
    movlt r3, #0
    mov r2, r11, lsl #1
    cmp r12, r2
    movge r12, r2
    mov r2, #2
    mov r2, r2, lsl r12
    sub r2, r2, #1
    mov r1, #1
    mov r1, r1, lsl r3
    sub r1, r1, #1
    bic r0, r2, r1
    bx lr

; r0 = display column, r1 = top row, r2 = up to 32 pixels downwards: turns them over in CANVAS. Clobbers r0 to r3, r12.
sw_put:
    push {r5, lr}
    add r0, r0, r4
    add r0, r0, #CANVAS
    mov r3, r1, lsr #3
    add r0, r0, r3, lsl #7
    and r1, r1, #7
    mov r3, r2, lsl r1
    rsb r1, r1, #32
    mov r2, r2, lsr r1              ; what goes over the fourth byte; 0 for a shift by 32
    mov r12, #4
pt_next:
    ldrb r5, [r0]
    eor r5, r5, r3
    strb r5, [r0], #128
    mov r3, r3, lsr #8
    subs r12, r12, #1
    bne pt_next
    cmp r2, #0
    ldrbne r5, [r0]
    eorne r5, r5, r2
    strbne r5, [r0]
    pop {r5, pc}

; r0 = display column, r2 = glyph numbers up to 0xFF, r9 = top row
sw_text:
    push {r5, r8, lr}
    mov r5, r2
    mov r8, r0
tx_next:
    ldrb r2, [r5], #1
    cmp r2, #0xFF
    popeq {r5, r8, pc}
    mov r0, r8
    bl sw_glyph
    add r8, r8, #6
    b tx_next

; r0 = display column, r2 = the glyph, r9 = top row
sw_glyph:
    push {r5, r8, r10, lr}
    add r2, r2, r2, lsl #2
    ldr r5, =font
    add r5, r5, r2
    mov r8, r0
    mov r10, #5
gl_next:
    mov r0, r8
    mov r1, r9
    ldrb r2, [r5], #1
    bl sw_put
    add r8, r8, #1
    subs r10, r10, #1
    bne gl_next
    pop {r5, r8, r10, pc}

; CANVAS over the display's picture: r9 = the first row, r10 = the row behind the last, r0 = how many words of four columns from the right
sw_blit:
    push {r5, r7-r11, lr}
    mov lr, r0
    ldr r2, =SCREEN
    add r3, r4, #CANVAS
bl_page:
    cmp r10, #0
    pople {r5, r7-r11, pc}
    mov r0, #0xFF                   ; the page's rows of the picture
    cmp r9, #0
    movgt r0, r0, lsl r9
    cmp r10, #8
    rsblt r1, r10, #8
    movlt r0, r0, lsl r1
    andlt r0, r0, #0xFF
    movlt r0, r0, lsr r1
    ands r0, r0, #0xFF
    addeq r2, r2, #128
    addeq r3, r3, #128
    beq bl_skip
    orr r0, r0, r0, lsl #8          ; four columns at once
    orr r0, r0, r0, lsl #16
    ldr r7, =FIRST_LANES
    and r7, r7, r0
    ldr r8, =LAST_LANES
    and r8, r8, r0
    mov r1, #32
bl_word:
    cmp r1, lr
    addhi r2, r2, #4
    addhi r3, r3, #4
    bhi bl_on
    cmp r1, #32
    moveq r11, r7
    movne r11, r0
    cmp r1, #1
    moveq r11, r8
    ldr r5, [r2]
    ldr r12, [r3], #4
    bic r5, r5, r11
    and r12, r12, r11
    orr r5, r5, r12
    str r5, [r2], #4
bl_on:
    subs r1, r1, #1
    bne bl_word
bl_skip:
    sub r9, r9, #8
    sub r10, r10, #8
    b bl_page
.pool
