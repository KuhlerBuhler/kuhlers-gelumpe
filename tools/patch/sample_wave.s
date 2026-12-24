; SPDX-License-Identifier: GPL-2.0-or-later
; The waveform on SAMPLE EDIT's pages START POINT, END POINT and LOOP START POINT and in the SAMPLE START window of the main screen
; (tools/patch/sample_wave.py, which writes the .equ lines of the firmware's addresses in front).
;
; All of it runs in the UI task, once a frame, after the firmware drew its screen and before the display is sent. The picture's
; section follows START and END, so it goes in and out while they are set. The peaks (lowest, highest sample of a cell of 2^n
; frames) of the whole sample are read from the DSP once, when a picture opens, and every section is drawn from them: setting a
; point reads nothing. A section too short for those cells gets cells of its own after it stood still for STAND frames.

.equ COLUMNS, 112
.equ LEFT, 8                    ; the display column of the picture's first one: the rim of the look (load_bar.py) needs clear pixels beside it
.equ MARGIN_SHIFT, 4            ; the section shows a 16th of START to END on either side of it
.equ CHUNK_SHIFT, 11            ; a read has at most 2048 bytes
.equ CHUNK, 1 << CHUNK_SHIFT
.equ READS, 8                   ; reads a frame at most
.equ CELLS_SHIFT, 11            ; at most 2048 cells for the whole sample, and as many reads
.equ DETAIL_SHIFT, 10           ; at most 1024 for the section
.equ STAND, 5
.equ FLOOR, 1024                ; a sample quieter than this (of 32768) is not drawn at full height
.equ NOTHING, 0x80007FFF        ; a column without a value: lowest 0x7FFF, highest 0x8000

; STATE
.equ VIEW, 0                    ; what the last frame showed: 0 nothing, 2 START, 3 END, 4 LOOP (SAMPLE EDIT's page), 5 main screen
.equ KEY, 4                     ; the sample the peaks belong to: DSP offset, bytes, physical index, SHIFT and the REVERSE bit
.equ FIRST, 20                  ; the section: its first frame (SPAN its length)
.equ FRAMES, 24
.equ SHIFT, 28                  ; bytes of a frame as a shift: 1 mono, 2 stereo
.equ POINTS, 32                 ; START, END, LOOP in frames, in the order of the pages
.equ PER_COL, 44                ; SPAN / COLUMNS and the rest of it
.equ REST, 48
.equ SPAN, 52
.equ STILL, 56                  ; frames the section has not changed, up to STAND
.equ DIRTY, 60                  ; 1: the picture has to be drawn again
.equ DRAWN, 64                  ; what it was drawn for: view, the marker, START, END, LOOP, ORIG
.equ ACTIVE, 88                 ; the marker being set, 0 START, 1 END, 2 LOOP
.equ GAIN, 92                   ; pixels a sample value, << 20
.equ MARKS, 96                  ; START, END, LOOP in columns
.equ ORIG, 108                  ; bit 0: the firmware's page has its ORIG badge; from bit 1 on the digit the dial turns, 1 the last, 0 none
.equ OVERVIEW, 0x70             ; the cells of the whole sample
.equ DETAIL, 0x88               ; and of the section, a length of 0: none
.equ WAVE, 0xA0                 ; the section's peaks, one a column
.equ CANVAS, 0x280              ; the picture, laid out as the display's memory
.equ BUFFER, 0x680
.equ CELLS, 0x1000
.equ DETAIL_CELLS, 0x3000

; OVERVIEW and DETAIL
.equ L_FIRST, 0                 ; the first frame and the length
.equ L_SPAN, 4
.equ L_CELL, 8                  ; frames of a cell as a shift
.equ L_STRIDE, 12               ; bytes from one read to the next as a shift
.equ L_ORDER, 16                ; the reads, up to the next power of two
.equ L_NEXT, 20                 ; the next one; L_ORDER: all done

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

; r0 = 1 for another sample: the section round START and END, and which cells have to be read
sw_section:
    push {r5-r9, lr}
    movs r9, r0
    bne ss_overview
    ldr r0, [r4, #VIEW]
    cmp r0, #0
    bne ss_points
ss_overview:                        ; also when a picture opens again: the cells there stay in use until they are read once more
    add r5, r4, #OVERVIEW
    mov r6, #0
    ldr r7, [r4, #FRAMES]
    mov r8, #CELLS_SHIFT
    bl sw_level
    mov r0, #0
    str r0, [r4, #SPAN]
    cmp r9, #0
    beq ss_points
    add r0, r4, #CELLS
    ldr r1, =NOTHING
    mov r2, #1 << CELLS_SHIFT
ss_empty:
    str r1, [r0], #4
    subs r2, r2, #1
    bne ss_empty
ss_points:
    ldr r0, [r4, #POINTS]
    ldr r1, [r4, #POINTS+4]
    subs r2, r1, r0
    movlt r2, #0
    mov r3, r2, lsr #MARGIN_SHIFT
    add r3, r3, #2
    mov r12, #1                     ; its ends move in steps shorter than a column
ss_step:
    cmp r12, r2, lsr #8
    movls r12, r12, lsl #1
    bls ss_step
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
    ldr r7, [r4, #FIRST]
    ldr r8, [r4, #SPAN]
    cmp r7, r5
    cmpeq r8, r6
    beq ss_same
    str r5, [r4, #FIRST]
    str r6, [r4, #SPAN]
    bl sw_columns
    mov r0, #0
    str r0, [r4, #STILL]
    str r0, [r4, #DETAIL+L_SPAN]
    mov r0, #1
    str r0, [r4, #DIRTY]
    pop {r5-r9, pc}
ss_same:
    ldr r0, [r4, #STILL]
    cmp r0, #STAND
    pophs {r5-r9, pc}
    add r0, r0, #1
    str r0, [r4, #STILL]
    cmp r0, #STAND
    popne {r5-r9, pc}
    ldr r0, [r4, #PER_COL]          ; a column has two of the sample's cells or more: they are good enough
    ldr r1, [r4, #OVERVIEW+L_CELL]
    cmp r1, #0
    popeq {r5-r9, pc}
    mov r0, r0, lsr r1
    movs r0, r0, lsr #1
    popne {r5-r9, pc}
    add r5, r4, #DETAIL
    ldr r6, [r4, #FIRST]
    ldr r7, [r4, #SPAN]
    and r0, r6, #15                 ; reads start on whole blocks from the sample's start, as the firmware's do
    sub r6, r6, r0
    add r7, r7, r0
    mov r8, #DETAIL_SHIFT
    bl sw_level
    pop {r5-r9, pc}

; r5 = OVERVIEW or DETAIL, r6 = its first frame, r7 = its length, r8 = its cells at most as a shift. Clobbers r0 to r3.
sw_level:
    str r6, [r5, #L_FIRST]
    str r7, [r5, #L_SPAN]
    sub r0, r7, #1
    mov r1, #0
sv_cell:
    mov r2, r0, lsr r1
    movs r2, r2, lsr r8
    addne r1, r1, #1
    bne sv_cell
    str r1, [r5, #L_CELL]
    ldr r1, [r4, #SHIFT]
    mov r0, r7, lsl r1
    sub r0, r0, #1
    mov r1, #CHUNK_SHIFT            ; a long sample is not read whole: a chunk a cell
sv_stride:
    mov r2, r0, lsr r1
    movs r3, r2, lsr #CELLS_SHIFT
    addne r1, r1, #1
    bne sv_stride
    str r1, [r5, #L_STRIDE]
    mov r1, #1
sv_order:
    cmp r1, r2                      ; the last read
    movls r1, r1, lsl #1
    bls sv_order
    str r1, [r5, #L_ORDER]
    mov r0, #0
    str r0, [r5, #L_NEXT]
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

; r0 = frames in memory, r1 = how many, r2 = peaks -> r2 with them, r0 behind the frames. Clobbers r1, r3, r12.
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

; the next reads, the section's before the sample's: the first, the one in the middle, the quarters and so on, so the picture is
; there early and gets finer
sw_scan:
    push {r5-r11, lr}
    mov r11, #READS
sc_next:
    add r5, r4, #DETAIL
    add r10, r4, #DETAIL_CELLS
    ldr r0, [r5, #L_SPAN]
    cmp r0, #0
    beq sc_sample
    ldr r6, [r5, #L_NEXT]
    ldr r0, [r5, #L_ORDER]
    cmp r6, r0
    blo sc_found
sc_sample:
    add r5, r4, #OVERVIEW
    add r10, r4, #CELLS
    ldr r6, [r5, #L_NEXT]
    ldr r0, [r5, #L_ORDER]
    cmp r6, r0
    pophs {r5-r11, pc}
sc_found:
    add r1, r6, #1
    str r1, [r5, #L_NEXT]
    tst r1, r6
    moveq r2, #1                    ; drawing costs more than reading: only after 1, 2, 4, 8 reads and so on
    streq r2, [r4, #DIRTY]
    mov r7, #0                      ; r7 = the number with its bits turned round
    mov r1, r6
sc_turn:
    movs r0, r0, lsr #1
    beq sc_turned
    and r2, r1, #1
    orr r7, r2, r7, lsl #1
    mov r1, r1, lsr #1
    b sc_turn
sc_turned:
    ldr r1, [r5, #L_STRIDE]
    mov r7, r7, lsl r1              ; the read's first byte
    ldr r8, [r4, #SHIFT]
    ldr r0, [r5, #L_SPAN]
    rsbs r6, r7, r0, lsl r8
    bls sc_next
    cmp r6, #CHUNK
    movhi r6, #CHUNK
    ldr r0, [r5, #L_FIRST]
    ldr r1, [r4, #KEY]
    add r1, r1, r0, lsl r8
    add r1, r1, r7
    add r0, r4, #BUFFER
    mov r2, r6, lsr #1
    bl DSP_READ                     ; takes the lock of the DSP's port
    ldr r9, [r5, #L_CELL]
    mov r6, r6, lsr r8
    mov r7, r7, lsr r8
    mov r7, r7, lsr r9
    add r10, r10, r7, lsl #2
    mov r8, #1
    mov r8, r8, lsl r9
    add r0, r4, #BUFFER
sc_cell:
    mov r1, r8
    cmp r1, r6
    movgt r1, r6
    ldr r2, =NOTHING
    bl sw_peaks
    str r2, [r10], #4
    subs r6, r6, r8
    bgt sc_cell
    subs r11, r11, #1
    bne sc_next
    pop {r5-r11, pc}

; the columns' peaks into WAVE, from the section's cells once they are all read, else from the sample's
sw_gather:
    push {r5-r11, lr}
    add r5, r4, #DETAIL
    add r10, r4, #DETAIL_CELLS
    ldr r0, [r5, #L_SPAN]
    cmp r0, #0
    beq sg_sample
    ldr r0, [r5, #L_NEXT]
    ldr r1, [r5, #L_ORDER]
    cmp r0, r1
    bhs sg_cells
sg_sample:
    add r5, r4, #OVERVIEW
    add r10, r4, #CELLS
sg_cells:
    ldr r9, [r5, #L_CELL]
    ldr r5, [r5, #L_FIRST]
    ldr r11, =NOTHING
    mov r8, #0
    ldr r6, [r4, #FIRST]
sg_column:
    add r0, r8, #1
    bl sw_first
    mov r7, r0
    sub r1, r7, #1                  ; the column's last frame
    cmp r1, r6
    movlt r1, r6                    ; fewer frames than columns: a frame stands in several
    sub r0, r6, r5
    sub r1, r1, r5
    mov r0, r0, lsr r9
    rsb r3, r0, r1, lsr r9
    add r0, r10, r0, lsl #2
    ldr r2, =NOTHING
    mov r12, r2, lsl #16
    mov r12, r12, asr #16           ; lowest
    mov r2, r2, asr #16             ; highest
sg_cell:
    ldrsh r1, [r0], #2
    cmp r1, r12
    movlt r12, r1
    ldrsh r1, [r0], #2
    cmp r1, r2
    movgt r2, r1
    subs r3, r3, #1
    bpl sg_cell
    cmp r2, r12
    movlt r2, r11                   ; not read yet: as the column before
    blt sg_keep
    mov r12, r12, lsl #16
    mov r2, r2, lsl #16
    orr r2, r2, r12, lsr #16
sg_keep:
    mov r11, r2
    add r0, r4, #WAVE
    str r2, [r0, r8, lsl #2]
    mov r6, r7
    add r8, r8, #1
    cmp r8, #COLUMNS
    blo sg_column
    pop {r5-r11, pc}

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

; r1 = the wave's top row: WAVE with MARKS, in the layout's half height
sw_wave:
    push {r5, r7-r11, lr}
    sub sp, sp, #8
    str r1, [sp]
    add r7, r4, #WAVE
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
