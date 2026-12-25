; SPDX-License-Identifier: GPL-2.0-or-later
; The waveform on SAMPLE EDIT's pages START POINT, END POINT and LOOP START POINT and in the windows of SAMPLE START and DECAY on a part
; that plays a sample (tools/patch/sample_wave.py). The frame of it is wave_frame.s, the drawing wave_draw.s.
;
; The picture's section follows START and END, so it goes in and out while they are set. The peaks (lowest, highest sample of a cell
; of 2^n frames) of the whole sample are read from the DSP once, when a picture opens, and every section is drawn from them: setting
; a point reads nothing. A section too short for those cells gets cells of its own; until they are read the ones before stay in use.

.equ SHORT, 4800                ; a loop that ends this soon after the note's start (0.1 s at 48 kHz) is a tone, its picture that of an oscillator

.equ FAR_SHIFT, 4               ; a gate is shown up to 16 times as long as the sample
.equ SLICED, 0x458              ; in a row of META: its slices

; r0 = the screen manager, r1 = the screen, r2 = the window over it: SAMPLE EDIT's pages
sw_pages:
    mov r3, #0
    str r3, [r4, #SEEN]             ; elsewhere the sample itself can change
    cmp r2, #0
    bne sw_closed
    ldr r7, [r0, #0x20]             ; the screen's object
    mov r8, #0
    ldr r0, =SE_PAGE
    ldr r5, [r0]
    cmp r1, #45                     ; CATEGORY is a page of the BLECH menu between RENAME and START
    cmpeq r5, #1
    ldreq r0, [r4, #VIEW]
    cmpeq r0, #1
    beq sw_ahead
    cmp r1, #38
    bne sw_closed
    cmp r5, #EDITED                 ; the page while its number is edited, digit by digit
    blo sw_page
    sub r5, r5, #EDITED
    ldr r8, [r7, #DIGIT]
    add r8, r8, #1
sw_page:
    cmp r5, #4
    strhi r3, [r4, #KEY+4]          ; REVERSE and TURN MONO change the sample: it counts as another one
    bhi sw_closed
    bl MODEL_GET
    ldr r0, [r0, #0x3FC]
    bl SAMPLE_INDEX
    bl sw_load
    cmp r0, #0
    beq sw_closed
    bl sw_whole
    subs r0, r5, #2
    str r0, [r4, #ACTIVE]
    bge sw_page_shown
    mov r5, #1                      ; the pages in front of START: the sample is read ahead, START has its picture at once
    str r5, [r4, #VIEW]
sw_ahead:
    bl sw_scan
    b sw_out
sw_page_shown:
    ldr r0, [r7, #ORIG_BADGE]
    ldrb r0, [r0, #ORIG_SHOWN]
    cmp r0, #0
    movne r0, #1
    orr r0, r0, r8, lsl #1
    str r0, [r4, #ORIG]
    ldr r6, =page_layout
    b sw_show

; OSC EDIT on a part that plays a sample from the DSP; anything else goes to wave_osc.s
sw_osc_edit:
    ldrh r0, [r7, #12]
    ldr r1, =DRAWN_WAVE
    cmp r0, r1
    beq sw_closed                   ; OSC EDIT is the brightness there
    bl SAMPLE_INDEX
    mov r5, #5
    bl sw_load
    cmp r0, #0
    beq sw_osc_wave
    bl sw_whole
    bl sw_start
    cmp r3, #0
    blt sw_closed
    str r3, [r4, #ACTIVE]
    str r3, [r4, #MODE]             ; BACKWARDS
    add r2, r4, #POINTS
    str r1, [r2, r3, lsl #2]
    str r1, [r4, #POINTS+8]
    ldr r6, =main_layout
    b sw_show

; r7 = the part's record, POINTS = the sample's -> r1 the frame a note starts at, r3 = 1 when it plays backwards, less than 0 for a
; sliced sample: which slice a note plays is up to its step. Clobbers r0, r2, r12.
sw_start:
    ldr r0, [r4, #KEY+8]
    ldr r1, =0x45C
    mul r2, r0, r1
    ldr r1, =META
    add r2, r2, r1
    ldrb r0, [r2, #9]
    ldrb r1, [r2, #SLICED]
    cmp r0, #0
    movne r1, #0                    ; the firmware plays slices of mono samples only (0xC0099E08)
    cmp r1, #0
    mvnne r3, #0
    bxne lr
    ldrb r0, [r7, #15]              ; OSC EDIT: 0 to 63 forwards from this 64th of the sample, 64 to 127 backwards from the 1st to the last (0xC0095418)
    cmp r0, #64
    movlo r3, #0
    movhs r3, #1
    subhs r0, r0, #63
    ldr r1, [r4, #POINTS]
    ldr r2, [r4, #POINTS+4]
    sub r2, r2, r1
    and r12, r2, #63                ; (end - start) * value / 64 in 32 bits
    mul r12, r0, r12
    mov r2, r2, lsr #6
    mul r2, r0, r2
    add r1, r1, r2
    add r1, r1, r12, lsr #6
    bx lr

; r7 = the part's record -> r0 1 its sample's data is in STATE, 0 it plays an oscillator, less than 0 the sample is not in the DSP
sw_loaded:
    push {lr}
    ldrh r0, [r7, #12]
    bl SAMPLE_INDEX
    cmp r0, #0
    movlt r0, #0
    poplt {pc}
    bl sw_load
    cmp r0, #0
    mvneq r0, #0
    pop {pc}

; DECAY on a sample: r7 = the part's record, r8 = AMP EG, r10, r11 = the attack and the decay in frames of 48 kHz. The section shows what
; is heard: the sample until the note is gone, or until the gate ends, also when that is behind the sample's last frame.
sw_decay_sample:
    bl sw_start
    cmp r3, #0
    blt sw_closed
    mov r9, r3
    str r1, [sp]                    ; the frame the note starts at
    ldr r0, [r4, #KEY+8]
    ldr r1, =PLAY
    add r0, r1, r0, lsl #4
    ldrb r2, [r0, #14]              ; one shot
    cmp r8, #0
    beq dc_speed
    orr r9, r9, #FADED
    tst r9, #BACKWARDS
    cmpeq r2, #0
    bne dc_speed
    ldr r0, [sp]
    ldr r1, [r4, #POINTS+4]
    sub r0, r1, r0
    cmp r0, #SHORT                  ; so short a loop is a tone
    blt sw_tone_shown
    orr r9, r9, #LOOPED
dc_speed:
    push {r2}
    bl sw_speed
    pop {r2}
    ldr r0, [sp]                    ; the sound goes from here on, or back from here
    add r12, r4, #POINTS
    and r1, r9, #BACKWARDS
    str r0, [r12, r1, lsl #2]
    eor r8, r1, #1                  ; the point it ends at
    ldr r1, [r12, r8, lsl #2]
    subs r1, r1, r0
    rsblt r1, r1, #0                ; how far that is
    mov r3, #3                      ; no marker
    str r3, [r4, #ACTIVE]
    tst r9, #FADED
    beq dc_gate
    str r10, [r4, #RISE]
    str r11, [r4, #FALL]
    add r2, r11, r11, lsl #2
    add r2, r10, r2, lsr #4         ; as long as the note is heard
    cmp r2, r1
    biclt r9, r9, #LOOPED           ; gone before the loop's end
    movge r2, r1
    tst r9, #LOOPED
    beq dc_shown
    str r9, [r4, #MODE]
    add r8, r11, r11, lsl #2
    add r8, r10, r8, lsr #4
    mov r0, r8
    mov r1, #COLUMNS
    bl DIVIDE
    str r0, [r4, #LOOPED_COL]
    mov r1, #COLUMNS
    mul r2, r0, r1
    sub r2, r8, r2
    str r2, [r4, #LOOPED_REST]
    ldr r0, [sp]
    ldr r1, [r4, #POINTS+8]         ; LOOP can lie in front of the note's start
    cmp r0, r1
    movgt r0, r1
    ldr r1, [r4, #POINTS+4]
    b dc_section
dc_gate:
    ldrb r12, [r7, #25]
    and r12, r12, #0x7F
    cmp r12, #127                   ; the firmware never ends that one
    cmpne r2, #0                    ; and holds a loop as long as the key
    moveq r2, r1
    beq dc_shown
    add r2, r10, r11
    mov r3, r8                      ; the marker stands where the gate ends, in the sample
    cmp r2, r1
    blt dc_shown
    mov r3, #2                      ; or behind it; so far behind that the sample gets too narrow it stays where it is
    cmp r2, r1, lsl #FAR_SHIFT
    movgt r2, r1, lsl #FAR_SHIFT
dc_shown:                           ; r0 = the note's start, r1 = the frames to the sample's end, r2 = those to show, r3 = the marker behind them
    bic r2, r2, #0x80000000
    mov r12, #1                     ; the section's length goes in steps, so that the wave stands still for some values
dc_step:
    cmp r2, r12, lsl #3
    movhs r12, r12, lsl #1
    bhs dc_step
    add r8, r2, r12
    sub r8, r8, #1
    rsb r12, r12, #0
    and r8, r8, r12
    cmp r2, r1
    bgt dc_behind
    cmp r8, r1
    movgt r8, r1
dc_behind:
    str r9, [r4, #MODE]
    str r3, [r4, #ACTIVE]
    tst r9, #BACKWARDS
    rsbne r2, r2, #0
    rsbne r8, r8, #0
    str r0, [r4, #POINTS+8]
    cmp r3, #3
    addne r2, r0, r2
    addne r3, r4, r3, lsl #2
    strne r2, [r3, #POINTS]
    add r1, r0, r8
    cmp r0, r1
    movgt r2, r0
    movgt r0, r1
    movgt r1, r2
dc_section:
    ldr r2, [r4, #TURNED]
    cmp r2, r11
    strne r11, [r4, #TURNED]
    movne r2, #0
    strne r2, [r4, #STILL]
    bl sw_section
    b sw_show

; r10, r11 = lengths in frames of 48 kHz -> in frames of the sample, for the pad's note 60: 2^((note + OSC PITCH + SAMPLE TUNE - the
; key the sample plays one frame a frame at) / 12). r7 = the part's record. Clobbers r0 to r3, r12.
sw_speed:
    push {r5, lr}
    ldr r0, [r4, #KEY+8]
    ldr r1, =PERIOD
    add r1, r1, r0, lsl #3
    ldrh r2, [r1]
    ldr r1, =PLAY
    add r1, r1, r0, lsl #4
    ldrsb r1, [r1, #12]
    rsb r2, r2, r1, lsl #8
    ldrsb r0, [r7, #40]
    ldr r1, =PITCH
    add r1, r1, r0, lsl #1
    ldrsh r1, [r1]
    add r2, r2, r1
    add r2, r2, #60 << 8            ; in 256ths of a semitone
    mov r5, #0                      ; octaves
sp_up:
    cmp r2, #0
    addlt r2, r2, #0xC00
    sublt r5, r5, #1
    blt sp_up
sp_down:
    cmp r2, #0xC00
    subge r2, r2, #0xC00
    addge r5, r5, #1
    bge sp_down
    mov r0, r2, lsr #8
    and r2, r2, #0xFF
    ldr r1, =semitones
    add r1, r1, r0, lsl #2
    ldmia r1, {r0, r1}
    sub r1, r1, r0
    mul r12, r1, r2
    add r12, r0, r12, lsr #8        ; << 16
    mov r0, r10
    bl sp_length
    mov r10, r0
    mov r0, r11
    bl sp_length
    mov r11, r0
    pop {r5, pc}
; r0 = a length below 2^23, r12 = 1 to 2 << 16, r5 = octaves. Clobbers r1 to r3.
sp_length:
    mov r1, r0, lsr #11
    mul r2, r1, r12
    ldr r1, =0x7FF
    and r1, r0, r1
    mul r3, r1, r12
    mov r0, r2, lsr #5
    add r0, r0, r3, lsr #16
    cmp r5, #0
    rsblt r1, r5, #0
    movlt r0, r0, lsr r1
    bxlt lr
    cmp r5, #7                      ; stays below 2^30, longer than any sample
    movgt r1, #7
    movle r1, r5
    mov r0, r0, lsl r1
    bx lr

; r0 = a column -> r0 the frames the note played when it gets there, less than 0 for a column it does not play. r8 = MODE. Clobbers r1 to r3, r12.
sw_passed:
    push {lr}
    tst r8, #LOOPED
    beq pa_section
    add r3, r4, #LOOPED_COL
    bl sw_share
    pop {pc}
pa_section:
    bl sw_first
    ldr r1, [r4, #POINTS+8]         ; the frame the note starts at
    tst r8, #BACKWARDS
    subeq r0, r0, r1
    rsbne r0, r0, r1
    pop {pc}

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
    mov r0, #1
    strne r0, [r4, #CHANGED]
    pop {r5-r11, pc}
sl_none:
    mov r0, #0
    pop {r5-r11, pc}

; r0, r1 = the first and the last frame of interest: the section with them, and which cells have to be read. It stays where it is while
; both are inside and three quarters of it or more lie between them: only the marker moves then, and the wave stands still. It ends
; where the sample does, or where they do.
sw_whole:                           ; START and END
    ldr r0, [r4, #POINTS]
    ldr r1, [r4, #POINTS+4]
sw_section:
    push {r5-r11, lr}
    mov r10, r0
    mov r11, r1
    ldr r9, [r4, #CHANGED]
    mov r0, #0
    str r0, [r4, #CHANGED]
    cmp r9, #0
    bne ss_overview
    ldr r0, [r4, #VIEW]
    ldr r1, [r4, #SEEN]
    orrs r0, r0, r1
    bne ss_points
ss_overview:                        ; also when a picture opens again: the cells there stay in use until they are read once more
    mov r0, #1
    str r0, [r4, #SEEN]
    add r5, r4, #OVERVIEW
    mov r6, #0
    ldr r7, [r4, #FRAMES]
    mov r8, #CELLS_SHIFT
    bl sw_level
    add r0, r4, #CELLS
    str r0, [r5, #L_DATA]
    add r1, r4, #DETAIL_CELLS
    ldr r2, =READY
    add r2, r2, r4
    str r1, [r2, #L_DATA]
    add r1, r1, #4 << DETAIL_SHIFT
    str r1, [r2, #NEXT-READY+L_DATA]
    mov r1, #0
    str r1, [r2, #L_SPAN]
    str r1, [r2, #NEXT-READY+L_SPAN]
    str r1, [r4, #SPAN]
    str r9, [r2, #BLANK-READY]
    cmp r9, #0
    beq ss_points
    ldr r1, =NOTHING
    mov r2, #1 << CELLS_SHIFT
ss_empty:
    str r1, [r0], #4
    subs r2, r2, #1
    bne ss_empty
ss_points:
    mov r0, r10
    mov r1, r11
    subs r2, r1, r0
    movlt r2, #0
    ldr r7, [r4, #FIRST]
    ldr r8, [r4, #SPAN]
    cmp r8, #0
    beq ss_fit
    cmp r0, r7
    blt ss_fit
    add r3, r7, r8
    cmp r1, r3
    bgt ss_fit
    sub r3, r8, r8, lsr #2
    cmp r2, r3
    bge ss_same
ss_fit:
    mov r3, r2, lsr #MARGIN_SHIFT
    add r3, r3, #2
    rsb r12, r2, #COLUMNS+1         ; no section is shorter than a frame a column
    cmp r3, r12, asr #1
    movlt r3, r12, asr #1
    subs r5, r0, r3
    movlt r5, #0
    cmp r5, r0
    movgt r5, r0
    add r6, r1, r3
    ldr r12, [r4, #FRAMES]
    cmp r12, r1
    movlt r12, r1
    cmp r6, r12
    movgt r6, r12
    subs r6, r6, r5
    movle r5, #0
    movle r6, r12
    cmp r7, r5
    cmpeq r8, r6
    beq ss_same
    str r5, [r4, #FIRST]
    str r6, [r4, #SPAN]
    bl sw_columns
    mov r0, #0
    str r0, [r4, #STILL]
    mov r0, #1
    str r0, [r4, #DIRTY]
    ldr r5, =NEXT                   ; what is being read is of no use beside the section
    add r5, r5, r4
    bl sw_reach
    cmp r0, #0
    movlt r0, #0
    strlt r0, [r5, #L_SPAN]
    pop {r5-r11, pc}
ss_same:
    mov r8, #2                      ; a column needs a cell of its own, and half as much again once the section stands still
    ldr r0, [r4, #STILL]
    cmp r0, #STAND
    addlo r0, r0, #1
    strlo r0, [r4, #STILL]
    cmp r0, #STAND
    movhs r8, #3
    movhs r1, #0
    ldrlo r1, [r4, #VIEW]           ; DECAY takes what it has while it is turned: its section changes far more often than START's
    cmp r1, #6
    popeq {r5-r11, pc}
    ldr r0, [r4, #PER_COL]          ; a column has two of the sample's cells or more: they are good enough
    ldr r1, [r4, #OVERVIEW+L_CELL]
    cmp r1, #0
    popeq {r5-r11, pc}
    mov r0, r0, lsr r1
    movs r0, r0, lsr #1
    popne {r5-r11, pc}
    ldr r5, =READY
    add r5, r5, r4
    bl sw_reach
    cmp r0, r8
    popge {r5-r11, pc}
    add r5, r5, #NEXT-READY
    bl sw_reach
    cmp r0, r8
    popge {r5-r11, pc}
    ldr r6, [r4, #FIRST]            ; with an eighth on either side, for the next sections
    ldr r7, [r4, #SPAN]
    add r7, r7, r6
    ldr r0, [r4, #SPAN]
    subs r6, r6, r0, lsr #3
    movlt r6, #0
    add r7, r7, r0, lsr #3
    ldr r0, [r4, #FRAMES]
    cmp r7, r0
    movgt r7, r0
    bic r6, r6, #15                 ; reads start on whole blocks from the sample's start, as the firmware's do
    sub r7, r7, r6
    mov r8, #DETAIL_SHIFT
    bl sw_level
    pop {r5-r11, pc}

; r5 = READY or NEXT -> r0 how many of its cells a column of the section has, times two; less than 0 when the section lies outside.
; Clobbers r1 to r3, r12.
sw_reach:
    ldmia r5, {r0, r1, r2}
    cmp r1, #0
    beq re_none
    ldr r3, [r4, #FIRST]
    ldr r12, [r4, #SPAN]
    add r12, r3, r12
    cmp r3, #0                      ; beside the sample there is nothing to read
    movlt r3, #0
    cmp r3, r0
    blo re_none
    add r0, r0, r1
    cmp r12, r0
    ldrhi r3, [r4, #FRAMES]
    cmphi r3, r0
    bhi re_none
    ldr r0, [r4, #PER_COL]
    mov r0, r0, lsl #1
    movs r2, r2
    moveq r0, #255                  ; every frame has its cell
    movne r0, r0, lsr r2
    bx lr
re_none:
    mvn r0, #0
    bx lr

; r5 = OVERVIEW or NEXT, r6 = its first frame, r7 = its length, r8 = its cells at most as a shift. Clobbers r0 to r3.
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

; r0 = a column (0 to COLUMNS) -> r0 its first frame. Clobbers r1 to r3, r12.
sw_first:
    push {lr}
    add r3, r4, #PER_COL
    bl sw_share
    ldr r1, [r4, #FIRST]
    add r0, r0, r1
    pop {pc}

; r0 = a column, r3 = a length / COLUMNS and the rest of it -> r0 that column's share of the length. Clobbers r1, r2, r12.
sw_share:
    ldr r1, [r3, #4]
    mul r2, r0, r1
    ldr r1, =37450                  ; / 112 for everything below 43690
    mul r12, r2, r1
    ldr r1, [r3]
    mul r2, r0, r1
    add r0, r2, r12, lsr #22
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
; there early and gets finer. The section's take the place of READY once they are complete.
sw_scan:
    ldr r0, [r4, #MODE]
    tst r0, #SHAPE
    bxne lr
    push {r5-r11, lr}
    mov r11, #READS
    ldr r5, =BLANK
    ldr r0, [r5, r4]!
    cmp r0, #0
    bne sw_glance
sc_next:
    ldr r5, =NEXT
    add r5, r5, r4
    ldr r0, [r5, #L_SPAN]
    cmp r0, #0
    beq sc_sample
    ldr r6, [r5, #L_NEXT]
    ldr r0, [r5, #L_ORDER]
    cmp r6, r0
    blo sc_found
    sub r7, r5, #NEXT-READY
    ldr r6, [r7, #L_DATA]
    ldmia r5, {r0-r3, r8-r10}
    stmia r7, {r0-r3, r8-r10}
    str r6, [r5, #L_DATA]
    mov r0, #0
    str r0, [r5, #L_SPAN]
    mov r0, #1
    str r0, [r4, #DIRTY]
sc_sample:
    add r5, r4, #OVERVIEW
    ldr r6, [r5, #L_NEXT]
    ldr r0, [r5, #L_ORDER]
    cmp r6, r0
    pophs {r5-r11, pc}
sc_found:
    cmp r11, #0
    popeq {r5-r11, pc}
    add r1, r6, #1
    str r1, [r5, #L_NEXT]
    add r2, r4, #OVERVIEW
    cmp r5, r2
    bne sc_order
    tst r1, r6
    moveq r2, #1                    ; drawing costs more than reading: only after 1, 2, 4, 8 reads and so on
    streq r2, [r4, #DIRTY]
sc_order:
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
    ldr r10, [r5, #L_DATA]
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
    sub r11, r11, #1
    b sc_next

; the first thing a picture of another sample shows: GLANCE frames of every column, as high above the middle as below, until the
; reads have been there. r5 = where BLANK is.
sw_glance:
    mov r0, #0
    str r0, [r5]
    ldr r0, [r4, #OVERVIEW+L_ORDER]
    cmp r0, #READS                  ; read whole in this frame
    bls sc_next
    mov r0, #1
    str r0, [r4, #DIRTY]
    ldr r8, [r4, #SHIFT]
    mov r5, #0                      ; the column
gw_column:
    mov r0, r5
    bl sw_first
    mov r7, r0
    bic r6, r0, #15
    ldr r1, [r4, #FRAMES]
    sub r1, r1, r6
    cmp r6, #0
    cmpge r1, #GLANCE
    blt gw_next
    ldr r1, [r4, #KEY]
    add r1, r1, r6, lsl r8
    add r0, r4, #BUFFER
    mov r2, #GLANCE/2
    mov r2, r2, lsl r8
    bl DSP_READ
    add r0, r4, #BUFFER
    mov r1, #GLANCE
    ldr r2, =NOTHING
    bl sw_peaks
    mov r0, r2, asr #16
    mov r1, r2, lsl #16
    mov r1, r1, asr #16
    rsb r1, r1, #0
    cmp r0, r1
    movlt r0, r1
    cmp r0, #0x8000
    subeq r0, r0, #1
    rsb r1, r0, #0
    mov r1, r1, lsl #16
    mov r1, r1, lsr #16
    orr r1, r1, r0, lsl #16
    add r0, r4, #CELLS
    ldr r2, [r4, #OVERVIEW+L_CELL]
    mov r7, r7, lsr r2
    str r1, [r0, r7, lsl #2]
gw_next:
    add r5, r5, #1
    cmp r5, #COLUMNS
    blo gw_column
    pop {r5-r11, pc}

; the columns' peaks into WAVE, from READY where it reaches over the section, else from the sample's cells
sw_gather:
    ldr r0, [r4, #MODE]
    tst r0, #SHAPE
    bne sw_shape
    tst r0, #TONE
    bne sw_tone
    push {r5-r11, lr}
    ldr r5, =READY
    add r5, r5, r4
    bl sw_reach
    cmp r0, #0
    addlt r5, r4, #OVERVIEW
    ldr r10, [r5, #L_DATA]
    ldr r11, =NOTHING
    mov r8, #0
    ldr r0, [r4, #MODE]
    tst r0, #LOOPED
    movne r6, #0
    ldreq r6, [r4, #FIRST]
sg_column:
    ldr r2, =NOTHING
    mov r12, r2, lsl #16
    mov r9, r12, asr #16            ; lowest
    mov r2, r2, asr #16             ; highest
    str r2, [sp, #-4]!
    add r0, r8, #1
    ldr r1, [r4, #MODE]
    tst r1, #LOOPED
    bne sg_looped
    bl sw_first
    mov r7, r0
    ldr r2, [sp], #4
    ldr r1, [r4, #FRAMES]
    cmp r6, r1                      ; beside the sample there is silence
    movhs r2, #0
    movhs r9, #0
    bhs sg_ranged
    sub r1, r7, #1                  ; the column's last frame
    cmp r1, r6
    movlt r1, r6                    ; fewer frames than columns: a frame stands in several
    mov r0, r6
    bl sw_range
    b sg_ranged
sg_looped:
    add r3, r4, #LOOPED_COL
    bl sw_share
    mov r7, r0
    ldr r2, [sp], #4
    bl sw_around
sg_ranged:
    cmp r2, r9
    movlt r2, r11                   ; not read yet: as the column before
    movge r9, r9, lsl #16
    movge r2, r2, lsl #16
    orrge r2, r2, r9, lsr #16
    mov r11, r2
    add r0, r4, #WAVE
    str r2, [r0, r8, lsl #2]
    mov r6, r7
    add r8, r8, #1
    cmp r8, #COLUMNS
    blo sg_column
    add r0, r4, #WAVE               ; a column reaches to the one before it, so that a steep wave has no gaps
    ldr r2, [r0], #4
    mov r8, #COLUMNS-1
sg_join:
    ldr r1, [r0]
    mov r3, r1
    ldr r12, =NOTHING
    cmp r2, r12
    beq sg_joined
    mov r5, r1, lsl #16             ; its lowest and highest, << 16
    mov r6, r1, asr #16
    mov r6, r6, lsl #16
    mov r7, r2, asr #16             ; and those of the one before
    mov r7, r7, lsl #16
    mov r9, r2, lsl #16
    cmp r5, r7
    movgt r5, r7
    cmp r6, r9
    movlt r6, r9
    orr r3, r6, r5, lsr #16
sg_joined:
    str r3, [r0], #4
    mov r2, r1
    subs r8, r8, #1
    bne sg_join
    pop {r5-r11, pc}

; r0, r1 = the first and the last frame, r2, r9 = the highest and lowest value so far, r5, r10 = the cells -> r2, r9 with theirs. Clobbers
; r0, r1, r3.
sw_range:
    ldr r3, [r5, #L_FIRST]
    sub r0, r0, r3
    sub r1, r1, r3
    ldr r3, [r5, #L_SPAN]           ; points can lie outside
    cmp r0, r3
    subge r0, r3, #1
    cmp r1, r3
    subge r1, r3, #1
    cmp r0, #0
    movlt r0, #0
    cmp r1, r0
    movlt r1, r0
    ldr r3, [r5, #L_CELL]
    mov r0, r0, lsr r3
    rsb r3, r0, r1, lsr r3
    add r0, r10, r0, lsl #2
ra_cell:
    ldrsh r1, [r0], #2
    cmp r1, r9
    movlt r9, r1
    ldrsh r1, [r0], #2
    cmp r1, r2
    movgt r2, r1
    subs r3, r3, #1
    bpl ra_cell
    bx lr

; what the note plays from the frame r6 to r7 after its start, END going on at LOOP: r2, r9 as sw_range, r5, r10 = the cells. Clobbers r0, r1, r3, r12.
sw_around:
    push {r6-r8, r11, lr}
    sub r7, r7, r6                  ; how many
    ldr r11, [r4, #POINTS+4]
    ldr r8, [r4, #POINTS+8]
    ldr r0, [r4, #POINTS]
    sub r1, r11, r0
    subs r6, r6, r1
    addlt r6, r11, r6               ; before the loop
    blt ar_from
    sub r3, r11, r8                 ; the loop's length
    cmp r3, #1
    movlt r3, #1
    cmp r7, r3
    movge r0, r8
    movge r1, r11
    bge ar_last
    push {r2, r3}
    mov r0, r6
    mov r1, r3
    bl DIVIDE
    mov r1, r0
    pop {r2, r3}
    mul r0, r1, r3
    sub r6, r6, r0
    add r6, r8, r6
ar_from:
    add r7, r6, r7
    sub r7, r7, #1                  ; the last frame
    mov r0, r6
    cmp r7, r11
    movlt r1, r7
    movge r1, r11
    bl sw_range
    subs r7, r7, r11
    ble ar_done
    mov r0, r8
    add r1, r8, r7
    cmp r1, r11
    movgt r1, r11
ar_last:
    bl sw_range
ar_done:
    pop {r6-r8, r11, pc}
.pool
