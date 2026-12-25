; SPDX-License-Identifier: GPL-2.0-or-later
; What a frame does for the wave pictures: which one is open, and its drawing over the firmware's screen (tools/patch/sample_wave.py,
; which writes the .equ lines of the firmware's addresses in front and puts the files together).
;
; All of it runs in the UI task, once a frame, after the firmware drew its screen and before the display is sent.

.equ COLUMNS, 112
.equ TITLE_LEFT, 80             ; the title beside the value: its first column, its last letter's, its top row, its words of four columns
.equ TITLE_LAST, 118
.equ TITLE_TOP, 32
.equ TITLE_WORDS, 12
.equ LEFT, 8                    ; the display column of the picture's first one: the rim of the look (load_bar.py) needs clear pixels beside it
.equ MARGIN_SHIFT, 4            ; the section shows a 16th of START to END on either side of it
.equ CHUNK_SHIFT, 11            ; a read has at most 2048 bytes
.equ CHUNK, 1 << CHUNK_SHIFT
.equ READS, 8                   ; reads a frame at most
.equ CELLS_SHIFT, 11            ; at most 2048 cells for the whole sample, and as many reads
.equ DETAIL_SHIFT, 9            ; at most 512 for a section and what lies beside it
.equ STAND, 5
.equ GLANCE, 64                 ; frames a column gets at first, when a picture opens
.equ FLOOR, 1024                ; a sample quieter than this (of 32768) is not drawn at full height
.equ NOTHING, 0x80007FFF        ; a column without a value: lowest 0x7FFF, highest 0x8000

; STATE
.equ VIEW, 0                    ; what the last frame showed: 0 nothing, 1 a page in front of START, 2 START, 3 END, 4 LOOP (SAMPLE EDIT's page), 5 OSC EDIT, 6 DECAY (main screen)
.equ KEY, 4                     ; the sample the peaks belong to: DSP offset, bytes, physical index, SHIFT and the REVERSE bit
.equ FIRST, 20                  ; the section: its first frame (SPAN its length)
.equ FRAMES, 24
.equ SHIFT, 28                  ; bytes of a frame as a shift: 1 mono, 2 stereo
.equ POINTS, 32                 ; START, END, LOOP in frames, in the order of the pages
.equ PER_COL, 44                ; SPAN / COLUMNS and the rest of it
.equ REST, 48
.equ SPAN, 52
.equ STILL, 56                  ; frames the section, and DECAY's value, have not changed, up to STAND
.equ DIRTY, 60                  ; 1: the picture has to be drawn again
.equ DRAWN, 64                  ; what it was drawn for: view, the marker, START, END, LOOP, ORIG, MODE, RISE, FALL
.equ ACTIVE, 104                ; the marker being set, 0 START, 1 END, 2 LOOP, 3 none
.equ GAIN, 108                  ; pixels a sample value, << 20
.equ MARKS, 112                 ; START, END, LOOP in columns, and one that is never in the picture
.equ ORIG, 128                  ; bit 0: the firmware's page has its ORIG badge; from bit 1 on the digit the dial turns, 1 the last, 0 none
.equ OVERVIEW, 0x84             ; the cells of the whole sample
.equ WAVE, 0xB4                 ; the peaks, one a column
.equ MODE, 0x274                ; the envelope of DECAY: FADED and how the columns stand in time, 0 none
.equ RISE, 0x278                ; the length of its attack and of its decay, in frames of the sample (TONE: of the output)
.equ FALL, 0x27C
.equ CANVAS, 0x280              ; the picture, laid out as the display's memory
.equ BUFFER, 0x680
.equ LOOPED_COL, 0xE80          ; as PER_COL and REST, for a picture that goes on through the loop
.equ LOOPED_REST, 0xE84
.equ SEEN, 0xE88                ; not 0: only the main screen was shown since the whole sample was last read
.equ READY, 0xE8C               ; the cells of the section, a length of 0: none
.equ NEXT, 0xEA8                ; and those being read to take their place
.equ BLANK, 0xEC4               ; not 0: nothing of the sample was read
.equ CHANGED, 0xEC8             ; not 0: another sample since the section was last worked out
.equ TURNED, 0xECC              ; the length of the decay the section was worked out for
.equ CELLS, 0x1000
.equ DETAIL_CELLS, 0x3000

; OVERVIEW, READY and NEXT
.equ L_FIRST, 0                 ; the first frame and the length
.equ L_SPAN, 4
.equ L_CELL, 8                  ; frames of a cell as a shift
.equ L_STRIDE, 12               ; bytes from one read to the next as a shift
.equ L_ORDER, 16                ; the reads, up to the next power of two
.equ L_NEXT, 20                 ; the next one; L_ORDER: all done
.equ L_DATA, 24                 ; where its cells are

; MODE
.equ BACKWARDS, 1               ; the note plays from END to START
.equ FADED, 2                   ; the wave gets quieter as the note does
.equ LOOPED, 4                  ; the columns go on from END at LOOP
.equ TONE, 8                    ; no wave, a full column a value of DECAY: the column of a value stands for the time that value takes
.equ SHAPE, 16                  ; the wave of an oscillator (wave_osc.s): RISE its number, FALL its two values
.equ OUTSIDE, -8                ; a marker that is not in the picture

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
    mov r1, #0
    str r1, [r4, #MODE]
    str r1, [r4, #RISE]
    str r1, [r4, #FALL]
    ldr r1, [r0, #0x2C]             ; the screen
    ldr r2, [r0, #0x24]             ; the window over it
    cmp r1, #1
    beq sw_main
    b sw_pages

; the parameter window of a knob: r7 = the selected part's record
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
    cmpne r0, #8
    bne sw_closed
    mov r8, r0
    ldr r0, =PATTERN
    ldr r0, [r0]
    cmp r0, #0
    beq sw_closed
    ldr r1, =PART
    ldr r1, [r1]
    ldr r2, =0x330
    mla r7, r2, r1, r0
    add r7, r7, #0x800
    cmp r8, #1
    beq sw_osc_edit
    b sw_decay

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
    ldr r0, [r4, #MODE]
    bl sw_differs
    ldr r0, [r4, #RISE]
    bl sw_differs
    ldr r0, [r4, #FALL]
    bl sw_differs
    cmp r9, #0
    blne sw_draw
    mov r0, #0
    str r0, [r4, #DIRTY]
    ldrb r9, [r6, #2]
    ldrb r10, [r6, #3]
    mov r0, #32
    bl sw_blit
    ldrb r0, [r6, #6]
    cmp r0, #0
    bne sw_out
    mov r9, #TITLE_TOP
    mov r10, #TITLE_TOP+15
    mov r0, #TITLE_WORDS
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

.pool
