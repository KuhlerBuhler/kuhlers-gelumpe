; SPDX-License-Identifier: GPL-2.0-or-later
; The waveform on SAMPLE EDIT's pages START POINT, END POINT and LOOP START POINT and in the SAMPLE START window of the main screen
; (tools/patch/sample_wave.py, which writes the .equ lines of the firmware's addresses in front).
;
; All of it runs in the UI task, once a frame, after the firmware drew its screen and before the display is sent. The picture's
; section follows START and END, so it goes in and out while they are set. The peaks are read from the DSP while a picture is
; open: one pair (lowest, highest sample) a column, in short reads. Until the peaks of a new section are good enough
; (sw_ready), the ones of the section before are drawn at their new place.

.equ COLUMNS, 112
.equ LEFT, 8                    ; the display column of the picture's first one: the rim of the look (load_bar.py) needs clear pixels beside it
.equ MARGIN_SHIFT, 4            ; the section shows a 16th of START to END on either side of it
.equ GOOD, 4                    ; passes after which a section's peaks are good enough to be shown
.equ BLOCK_SHIFT, 5             ; a read has 32 bytes, the 16 words the DSP's port takes at least
.equ READS, 16                  ; reads a frame that refine a section
.equ BURST, COLUMNS             ; reads a frame until sw_ready: every column once, so a new section shows its own peaks after GOOD frames
.equ TRIES_SHIFT, 6             ; a column with more than 64 blocks is read in 64 places
.equ FLOOR, 1024                ; a sample quieter than this (of 32768) is not drawn at full height
.equ NOTHING, 0x80007FFF        ; a column without a value: lowest 0x7FFF, highest 0x8000

; STATE
.equ VIEW, 0                    ; what the last frame showed: 0 nothing, 2 START, 3 END, 4 LOOP (SAMPLE EDIT's page), 5 main screen
.equ KEY, 4                     ; the sample the peaks belong to: DSP offset, bytes, physical index, SHIFT and the REVERSE bit
.equ FIRST, 20                  ; the section: its first frame (SPAN its length)
.equ FRAMES, 24
.equ SHIFT, 28                  ; bytes of a frame as a shift: 1 mono, 2 stereo
.equ POINTS, 32                 ; START, END, LOOP in frames, in the order of the pages
.equ PASS, 44                   ; the scan reads block after block of every column: which one is next, and of which column
.equ COL, 48
.equ PER_COL, 52                ; SPAN / COLUMNS and the rest of it
.equ REST, 56
.equ BLOCKS, 60                 ; blocks a column, and the next power of two
.equ PASSES, 64                 ; at most 1 << TRIES_SHIFT
.equ SPAN, 68
.equ DIRTY, 72                  ; 1: the picture has to be drawn again
.equ DRAWN, 76                  ; what it was drawn for: view, the marker, START, END, LOOP, ORIG
.equ ACTIVE, 100                ; the marker being set, 0 START, 1 END, 2 LOOP
.equ GAIN, 104                  ; pixels a sample value, << 20
.equ MARKS, 108                 ; START, END, LOOP in columns
.equ ORIG, 120                  ; bit 0: the firmware's page has its ORIG badge; from bit 1 on the digit the dial turns, 1 the last, 0 none
.equ OLD_FIRST, 124             ; the section OLD belongs to; a length of 0: none
.equ OLD_SPAN, 128
.equ WAVE, 0x90                 ; the section's peaks
.equ OLD, WAVE+COLUMNS*4        ; the ones of the section before
.equ SHOWN, OLD+COLUMNS*4       ; the ones drawn
.equ CANVAS, 0x600              ; the picture, laid out as the display's memory
.equ BUFFER, 0xA00

; takes the place of the frame function's `pop {r4, lr}`; r0 to r2 hold the arguments of the display's send
sw_hook:
    push {r0-r3, r12, lr}
    bl sw_frame
    pop {r0-r3, r12, lr}
    pop {r4, lr}
    b FLUSH

sw_frame:
    push {r4-r11, lr}
    sub sp, sp, #4
    ldr r0, =PANEL
    ldr r0, [r0]
    cmp r0, #0
    ldrne r0, [r0, #0x18]
    mvneq r0, #0
    tst r0, #KILL
    bne sw_out
    ldr r4, =STATE
    ldr r0, =MANAGER
    ldr r0, [r0]
    cmp r0, #0
    beq sw_closed
    ldr r1, [r0, #0x2C]             ; the screen
    ldr r2, [r0, #0x24]             ; the window over it
    cmp r1, #1
    beq sw_main
    cmp r1, #38
    cmpeq r2, #0
    bne sw_closed
    ldr r7, [r0, #0x20]             ; the screen's object
    mov r8, #0
    ldr r0, =SE_PAGE
    ldr r5, [r0]
    cmp r5, #EDITED                 ; the page while its number is edited, digit by digit
    blo sw_page
    sub r5, r5, #EDITED
    ldr r8, [r7, #DIGIT]
    add r8, r8, #1
sw_page:
    sub r0, r5, #2
    cmp r0, #2
    bhi sw_closed
    str r0, [r4, #ACTIVE]
    bl MODEL_GET
    ldr r0, [r0, #0x3FC]
    bl SAMPLE_INDEX
    bl sw_load
    cmp r0, #0
    beq sw_closed
    ldr r0, [r7, #ORIG_BADGE]
    ldrb r0, [r0, #ORIG_SHOWN]
    cmp r0, #0
    movne r0, #1
    orr r0, r0, r8, lsl #1
    str r0, [r4, #ORIG]
    ldr r6, =page_layout
    b sw_show

; the parameter window of OSC EDIT on a part that plays a sample from the DSP
sw_main:
    cmp r2, #0
    beq sw_closed
    ldr r2, [r2]
    ldr r0, =KNOB_WINDOW
    cmp r2, r0
    bne sw_closed
    ldr r0, =KNOB_VALUE
    ldr r0, [r0]
    cmp r0, #1
    bne sw_closed
    ldr r0, =PATTERN
    ldr r0, [r0]
    cmp r0, #0
    beq sw_closed
    ldr r1, =PART
    ldr r1, [r1]
    ldr r2, =0x330
    mla r7, r2, r1, r0
    add r7, r7, #0x800
    ldrh r0, [r7, #12]
    ldr r1, =DRAWN_WAVE
    cmp r0, r1
    beq sw_closed                   ; OSC EDIT is the brightness there
    bl SAMPLE_INDEX
    mov r5, #5
    bl sw_load
    cmp r0, #0
    beq sw_closed
    ldrb r0, [r7, #15]              ; OSC EDIT: 0 to 63 forwards from this 64th of the sample, 64 to 127 backwards from the 1st to the last (0xC0095418)
    cmp r0, #64
    movlo r3, #0
    movhs r3, #1
    subhs r0, r0, #63
    str r3, [r4, #ACTIVE]
    ldr r1, [r4, #POINTS]
    ldr r2, [r4, #POINTS+4]
    sub r2, r2, r1
    mov r6, r2, lsr #6              ; (end - start) * value / 64 in 32 bits
    and r2, r2, #63
    mul r6, r0, r6
    mul r12, r0, r2
    add r6, r6, r12, lsr #6
    add r1, r1, r6
    add r2, r4, #POINTS
    str r1, [r2, r3, lsl #2]
    str r1, [r4, #POINTS+8]
    ldr r6, =main_layout

; r4 = STATE, r5 = the view, r6 = its layout
sw_show:
    str r5, [r4, #VIEW]
    bl sw_scan
    add r0, r4, #POINTS
    ldr r1, [r4, #ACTIVE]
    ldr r7, [r0, r1, lsl #2]        ; the marker
    add r8, r4, #DRAWN
    ldr r9, [r4, #DIRTY]
    mov r0, r5
    bl sw_differs
    mov r0, r7
    bl sw_differs
    ldr r0, [r4, #POINTS]
    bl sw_differs
    ldr r0, [r4, #POINTS+4]
    bl sw_differs
    ldr r0, [r4, #POINTS+8]
    bl sw_differs
    ldr r0, [r4, #ORIG]
    bl sw_differs
    cmp r9, #0
    blne sw_draw
    mov r0, #0
    str r0, [r4, #DIRTY]
    bl sw_blit
    b sw_out
sw_closed:
    mov r0, #0
    str r0, [r4, #VIEW]
sw_out:
    add sp, sp, #4
    pop {r4-r11, pc}

; r0 = a value, r8 = its place in DRAWN: keeps it, r9 is not 0 when it changed
sw_differs:
    ldr r1, [r8]
    eor r1, r1, r0
    orr r9, r9, r1
    str r0, [r8], #4
    bx lr

; r0 = a sample's index (0 to 998, less than 0 none) -> r0 0 when it is not in the DSP; else its size, points and section are in
; STATE, and the peaks start again when they belong to another sample or section, or no picture was open
sw_load:
    push {r5-r11, lr}
    cmp r0, #0
    blt sl_none
    bl PHYSICAL
    mov r5, r0
    ldr r1, =0x45C
    mul r2, r1, r0
    ldr r6, =META
    add r6, r6, r2
    ldrb r1, [r6, #11]
    cmp r1, #1
    bne sl_none
    ldr r7, =PLAY
    add r7, r7, r5, lsl #4
    ldrb r1, [r6, #9]
    cmp r1, #1
    moveq r9, #2
    movne r9, #1
    ldr r0, [r6]
    ldr r1, [r6, #4]
    movs r2, r1, lsr r9
    beq sl_none
    str r2, [r4, #FRAMES]
    str r9, [r4, #SHIFT]
    ldmia r7, {r2, r3, r12}         ; START in the DSP, LOOP and END from there
    sub r2, r2, r0
    add r3, r2, r3
    add r12, r2, r12
    mov r2, r2, asr r9
    mov r3, r3, asr r9
    mov r12, r12, asr r9
    add r11, r4, #POINTS
    str r2, [r11]
    str r12, [r11, #4]
    str r3, [r11, #8]
    ldrb r2, [r7, #15]
    and r2, r2, #2
    orr r9, r2, r9, lsl #8
    add r11, r4, #KEY
    ldmia r11, {r2, r3, r6, r7}
    stmia r11, {r0, r1, r5, r9}
    cmp r0, r2
    cmpeq r1, r3
    cmpeq r5, r6
    cmpeq r9, r7
    movne r0, #1
    moveq r0, #0
    bl sw_section
    mov r0, #1
    pop {r5-r11, pc}
sl_none:
    mov r0, #0
    pop {r5-r11, pc}

; r0 = 1 for another sample: the section round START and END
sw_section:
    push {r5-r9, lr}
    mov r9, r0
    ldr r0, [r4, #POINTS]
    ldr r1, [r4, #POINTS+4]
    subs r2, r1, r0
    movlt r2, #0
    mov r3, r2, lsr #MARGIN_SHIFT
    add r3, r3, #2
    mov r12, #1                     ; its ends move in steps shorter than a column, so a slow turn rarely starts the scan again
ss_step:
    cmp r2, r12, lsl #8
    movge r12, r12, lsl #1
    bge ss_step
    sub r12, r12, #1
    sub r5, r0, r3
    bic r5, r5, r12
    add r6, r1, r3
    add r6, r6, r12
    bic r6, r6, r12
    ldr r7, [r4, #FRAMES]
    cmp r5, #0
    movlt r5, #0
    cmp r6, r7
    movgt r6, r7
    subs r6, r6, r5
    movle r5, #0
    movle r6, r7
    cmp r9, #0
    movne r0, #0
    strne r0, [r4, #OLD_SPAN]
    bne ss_start
    ldr r7, [r4, #FIRST]
    ldr r8, [r4, #SPAN]
    cmp r7, r5
    cmpeq r8, r6
    bne ss_other
    ldr r0, [r4, #VIEW]
    cmp r0, #0
    bne ss_out
ss_other:
    bl sw_ready
    bhs ss_other_kept
    ldr r1, [r4, #OLD_SPAN]         ; not good yet, but better than nothing once every column has a value
    cmp r1, #0
    cmpeq r0, #1                    ; PASS
    bne ss_start
ss_other_kept:
    str r7, [r4, #OLD_FIRST]
    str r8, [r4, #OLD_SPAN]
    add r0, r4, #WAVE
    add r1, r4, #OLD
    mov r2, #COLUMNS
ss_keep:
    ldr r3, [r0], #4
    str r3, [r1], #4
    subs r2, r2, #1
    bne ss_keep
ss_start:
    str r5, [r4, #FIRST]
    str r6, [r4, #SPAN]
    bl sw_columns
    bl sw_restart
ss_out:
    pop {r5-r9, pc}

; -> flags: hs when the section's peaks are good enough to be shown; r0 PASS. Clobbers r1.
sw_ready:
    ldr r0, [r4, #PASS]
    ldr r1, [r4, #PASSES]
    cmp r0, #GOOD
    cmplo r0, r1
    bx lr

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

; the frames a column stands for
sw_columns:
    push {r5, lr}
    ldr r5, [r4, #SPAN]
    mov r0, r5
    mov r1, #COLUMNS
    bl DIVIDE
    str r0, [r4, #PER_COL]
    mov r1, #COLUMNS
    mul r2, r0, r1
    sub r2, r5, r2
    str r2, [r4, #REST]
    pop {r5, pc}

; the scan starts again
sw_restart:
    ldr r0, [r4, #PER_COL]
    ldr r1, [r4, #SHIFT]
    rsb r1, r1, #BLOCK_SHIFT        ; a block's frames as a shift
    mov r2, #1
    add r0, r0, r2, lsl r1
    mov r0, r0, lsr r1
    str r0, [r4, #BLOCKS]
sr_double:
    cmp r2, r0
    movlo r2, r2, lsl #1
    blo sr_double
    cmp r2, #1 << TRIES_SHIFT
    movhi r2, #1 << TRIES_SHIFT
    str r2, [r4, #PASSES]
    mov r0, #0
    str r0, [r4, #PASS]
    str r0, [r4, #COL]
    mov r0, #1
    str r0, [r4, #DIRTY]
    add r0, r4, #WAVE               ; no value yet
    ldr r1, =NOTHING
    mov r2, #COLUMNS
sr_empty:
    str r1, [r0], #4
    subs r2, r2, #1
    bne sr_empty
    bx lr

; r0 = a column (0 to COLUMNS) -> r0 its first frame. Clobbers r1, r2, r12.
sw_first:
    ldr r1, [r4, #REST]
    mul r2, r0, r1
    ldr r1, =37450                  ; / 112 for everything below 43690
    mul r12, r2, r1
    ldr r1, [r4, #PER_COL]
    mul r2, r0, r1
    add r0, r2, r12, lsr #22
    ldr r1, [r4, #FIRST]
    add r0, r0, r1
    bx lr

; r0 = a column, r1 = one of its blocks: reads it into BUFFER -> r0 its frames, 0 when the column ends before it
sw_block:
    push {r5, r6, r7, lr}
    mov r5, r0
    mov r6, r1
    bl sw_first
    mov r7, r0
    add r0, r5, #1
    bl sw_first
    ldr r3, [r4, #SHIFT]
    rsb r3, r3, #BLOCK_SHIFT
    add r7, r7, r6, lsl r3
    sub r5, r0, r7
    cmp r6, #0
    cmpeq r5, #0
    moveq r5, #1                    ; fewer frames than columns: a frame stands in several
    cmp r5, #0
    movle r0, #0
    pople {r5, r6, r7, pc}
    mov r1, #1
    mov r1, r1, lsl r3
    cmp r5, r1
    movgt r5, r1
    add r0, r4, #BUFFER
    mov r1, r7
    mov r2, r5
    bl sw_read
    mov r0, r5
    pop {r5, r6, r7, pc}

; r0 = buffer, r1 = first frame, r2 = frames: through the firmware's DSP read, which takes the lock of the DSP's port
sw_read:
    ldr r3, [r4, #SHIFT]
    ldr r12, [r4, #KEY]
    add r1, r12, r1, lsl r3
    mov r2, r2, lsl r3
    mov r2, r2, lsr #1
    b DSP_READ

; r0 = frames in memory, r1 = how many, r2 = a column's peaks -> r2 with them. Clobbers r0, r1, r3, r12.
sw_peaks:
    push {r5, lr}
    ldr r3, [r4, #SHIFT]
    mov r1, r1, lsl r3
    mov r12, r2, lsl #16
    mov r12, r12, asr #16           ; lowest
    mov r2, r2, asr #16             ; highest
sk_next:
    ldrsh r5, [r0], #2
    cmp r5, r12
    movlt r12, r5
    cmp r5, r2
    movgt r2, r5
    subs r1, r1, #2
    bgt sk_next
    mov r12, r12, lsl #16
    mov r2, r2, lsl #16
    orr r2, r2, r12, lsr #16
    pop {r5, pc}

; the next blocks: one near the start of every column, then one near the middle, then the quarters, and so on
sw_scan:
    push {r5-r9, lr}
    bl sw_ready
    movhs r5, #READS
    movlo r5, #BURST
sc_next:
    ldr r6, [r4, #PASS]
    ldr r0, [r4, #PASSES]
    cmp r6, r0
    pophs {r5-r9, pc}
    mov r7, #0                      ; r7 = the pass with its bits turned round
    mov r1, r6
sc_turn:
    movs r0, r0, lsr #1
    beq sc_turned
    and r2, r1, #1
    orr r7, r2, r7, lsl #1
    mov r1, r1, lsr #1
    b sc_turn
sc_turned:
    ldr r0, [r4, #BLOCKS]
    cmp r0, #1 << TRIES_SHIFT
    addhi r7, r6, r7, lsl #TRIES_SHIFT      ; the pass moves the place inside its 64th of the column: even steps miss tones of their length
    mulhi r1, r7, r0
    movhi r7, r1, lsr #2*TRIES_SHIFT
    cmp r7, r0
    bhs sc_pass
    ldr r8, [r4, #COL]
    mov r0, r8
    mov r1, r7
    bl sw_block
    movs r1, r0
    beq sc_column
    add r9, r4, #WAVE
    add r9, r9, r8, lsl #2
    ldr r2, [r9]
    add r0, r4, #BUFFER
    bl sw_peaks
    str r2, [r9]
sc_column:
    add r8, r8, #1
    str r8, [r4, #COL]
    cmp r8, #COLUMNS
    blo sc_more
sc_pass:
    mov r0, #0
    str r0, [r4, #COL]
    add r6, r6, #1
    str r6, [r4, #PASS]
    sub r0, r6, #1
    tst r0, r6
    moveq r0, #1                    ; drawing costs more than reading: only after passes 1, 2, 4, 8 and so on
    streq r0, [r4, #DIRTY]
sc_more:
    subs r5, r5, #1
    bne sc_next
    pop {r5-r9, pc}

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
    mov r8, #0
    add r9, r4, #WAVE
    add r10, r4, #SHOWN
    bl sw_ready
    movhs r11, #0
    ldrlo r11, [r4, #OLD_SPAN]
sd_shown:
    ldr r2, [r9, r8, lsl #2]
    cmp r11, #0
    beq sd_keep
    mov r0, r8
    bl sw_first
    ldr r1, [r4, #OLD_FIRST]
    sub r0, r0, r1
    mov r1, r11
    bl sw_column
    ldr r2, [r9, r8, lsl #2]
    cmp r0, #COLUMNS
    addlo r1, r4, #OLD
    ldrlo r2, [r1, r0, lsl #2]
sd_keep:
    str r2, [r10, r8, lsl #2]
    add r8, r8, #1
    cmp r8, #COLUMNS
    blo sd_shown
    add r0, r4, #SHOWN              ; the loudest value fills the height
    mov r1, #COLUMNS
    ldr r2, =FLOOR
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
    ldrb r1, [r6, #4]
    bl sw_wave
    ldrb r9, [r6, #6]               ; the text line's top, 0 none
    cmp r9, #0
    beq sd_done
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
    cmp r7, #0
    cmpeq r10, #0
    bgt sd_digit
sd_done:
    pop {r7-r11, pc}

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

; r1 = the wave's top row: SHOWN with MARKS, in the layout's half height
sw_wave:
    push {r5, r7-r11, lr}
    sub sp, sp, #8
    str r1, [sp]
    add r7, r4, #SHOWN
    ldrb r11, [r6, #5]              ; half the height
    mov r5, #0                      ; the column
wv_column:
    ldr r0, [r7], #4
    mov r10, #0                     ; the column's pixels, bit 0 the top row
    mov r1, r0, asr #16             ; highest
    mov r0, r0, lsl #16
    mov r0, r0, asr #16             ; lowest
    cmp r1, r0
    blt wv_cut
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
    bic r10, r2, r1
wv_cut:
    add r8, r4, #MARKS
    ldmia r8, {r0, r1, r2}
    cmp r5, r0
    blt wv_grey
    cmp r5, r1
    ble wv_marks
wv_grey:                            ; cut off: every second pixel
    ldr r3, =0x55555555
    tst r5, #1
    movne r3, r3, lsl #1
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
    add r0, r5, #LEFT
    ldr r1, [sp]
    mov r2, r10
    bl sw_put
    add r5, r5, #1
    cmp r5, #COLUMNS
    blo wv_column
    add sp, sp, #8
    pop {r5, r7-r11, pc}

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

; CANVAS over the display's picture, the layout's columns and rows
sw_blit:
    push {r5, r7-r11, lr}
    ldrb r9, [r6, #2]               ; first row, the row behind the last
    ldrb r10, [r6, #3]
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
    subs r1, r1, #1
    bne bl_word
bl_skip:
    sub r9, r9, #8
    sub r10, r10, #8
    b bl_page
.pool
