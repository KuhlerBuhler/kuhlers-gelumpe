; SPDX-License-Identifier: GPL-2.0-or-later
; The waveform on SAMPLE EDIT's pages START POINT, END POINT and LOOP START POINT and in the windows of SAMPLE START and DECAY on a part
; that plays a sample (tools/patch/sample_wave.py). The frame of it is wave_frame.s, the drawing wave_draw.s.
;
; The picture's section follows START and END, so it goes in and out while they are set. The peaks (lowest, highest sample of a cell
; of 2^n frames) of the whole sample are read from the DSP once, when a picture opens, and every section is drawn from them: setting
; a point reads nothing. A section too short for those cells gets cells of its own after it stood still for STAND frames.

.equ SHORT, 4800                ; a loop that ends this soon after the note's start (0.1 s at 48 kHz) is a tone, its picture that of an oscillator

.equ SLICED, 0x458              ; in a row of META: its slices

; r0 = the screen manager, r1 = the screen, r2 = the window over it: SAMPLE EDIT's pages
sw_pages:
    mov r3, #0
    str r3, [r4, #SEEN]             ; elsewhere the sample itself can change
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

; DECAY on a sample: r7 = the part's record, r8 = AMP EG, r10, r11 = the attack and the decay in frames of 48 kHz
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
    beq dc_gate
    orrs r0, r2, r9
    bne dc_scaled
    ldr r0, [sp]
    ldr r1, [r4, #POINTS+4]
    sub r0, r1, r0
    cmp r0, #SHORT                  ; so short a loop is a tone
    blt sw_tone_shown
    orr r9, r9, #LOOPED
dc_scaled:
    bl sw_speed
    str r10, [r4, #RISE]
    str r11, [r4, #FALL]
    orr r9, r9, #FADED
    str r9, [r4, #MODE]
    tst r9, #LOOPED
    beq dc_whole
    ldr r0, [sp]                    ; as long as the sample, or as the note is heard
    str r0, [r4, #POINTS]
    ldr r1, [r4, #POINTS+4]
    sub r0, r1, r0
    add r1, r11, r11, lsl #2
    add r1, r10, r1, lsr #4
    cmp r0, r1
    movlt r0, r1
    mov r8, r0
    mov r1, #COLUMNS
    bl DIVIDE
    str r0, [r4, #LOOPED_COL]
    mov r1, #COLUMNS
    mul r2, r0, r1
    sub r2, r8, r2
    str r2, [r4, #LOOPED_REST]
    mov r3, #3
    b dc_shown
dc_gate:
    str r9, [r4, #MODE]
    ldrb r0, [r7, #25]
    and r0, r0, #0x7F
    cmp r0, #127                    ; the firmware never ends that one
    cmpne r2, #0                    ; and holds a loop as long as the key
    beq dc_whole
    bl sw_speed
    add r2, r10, r11
    ldr r0, [sp]
    cmp r9, #0
    bne dc_backwards
    str r0, [r4, #POINTS]
    str r0, [r4, #POINTS+8]
    add r0, r0, r2
    ldr r1, [r4, #POINTS+4]
    cmp r0, r1
    movge r3, #3                    ; the sample ends before the gate does
    movlt r3, #1
    strlt r0, [r4, #POINTS+4]
    b dc_shown
dc_backwards:
    str r0, [r4, #POINTS+4]
    str r0, [r4, #POINTS+8]
    sub r0, r0, r2
    ldr r1, [r4, #POINTS]
    cmp r0, r1
    movle r3, #3
    movgt r3, #0
    strgt r0, [r4, #POINTS]
    b dc_shown
dc_whole:
    ldr r0, [sp]
    add r1, r4, #POINTS
    and r3, r9, #1
    str r0, [r1, r3, lsl #2]
    str r0, [r1, #8]
    mov r3, #3
dc_shown:
    str r3, [r4, #ACTIVE]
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
; there early and gets finer
sw_scan:
    ldr r0, [r4, #MODE]
    tst r0, #SHAPE
    bxne lr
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
    ldr r0, [r4, #MODE]
    tst r0, #SHAPE
    bne sw_shape
    tst r0, #TONE
    bne sw_tone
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
