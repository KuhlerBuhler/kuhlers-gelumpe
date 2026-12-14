; ---- DRAW WAVE on red and Hacktribe: sample 499 (index 498) plays one loop of 512 samples drawn on the touchpad
; (docs/hintergrund/firmware-extras.md). The start loads it (paint_boot), each frame renders the current pattern's points when
; they changed (paint_frame), SHIFT and a touch paint them while the selected part plays it (paint_input). The points live in
; the pattern: PW_HEAD 1 once drawn, points 0 to 63 from PW_LOW, 64 to 127 from PW_HIGH + 64; WRITE keeps them.
.equ PW_HEAD, 3                 ; bytes of the pattern block from 0x3B00 on: 0 or FF never drawn (the default sine), 1 drawn
.equ PW_LOW, 4                  ; points 0 to 63 at 0x3B04
.equ PW_HIGH, 0x42              ; points 64 to 127 at 0x3B82 (0x3B42 + 64): the sync group sits at 0x3B80
.equ PO_DRAW_SLOT, 498
.equ PO_PATPTR, 0xC033E6A4      ; the pattern in RAM, its block at +4
.equ PO_NAMES, 0xC047B08C       ; the firmware's name table, 32 bytes a slot: +0x12 the wave number
.equ PO_META, 0xC036AD88        ; its metadata, 0x45C a physical index: +11 1 when loaded
.equ PO_RECORD, 0x494           ; the sample record the import takes (egg_sample.py RECORD)
.equ PO_SHIFT_LED, 10
.equ PO_TIMER, 0x01F0D010       ; the free-running counter the runtime reads (dice.py TIMER3): the seed of a random wave
.equ PO_SWAP_HDR, 0xC2768000    ; the sample swap's copy of the e2sSample.all header (sample_swap.py HDR): "e2s ", then the offsets
.equ PAINT_SHOWN, PAINT+PO_SHOWN

; Command task, the start, right after the egg's sample: the record of DRAWN WAVE goes through the firmware's import onto 498
; with silent PCM, as egg_load does with BLECH. Only with the egg-sample patch (its voice lookup lets 498 through); a sample of
; e2sSample.all on 498, loaded or left to the swap until a pattern plays it, keeps it (state 2), no room in the DSP memory leaves it off (3). EXIT held at power-on: nothing. Keeps r4 to r11.
paint_boot:
    push {r4-r8, lr}
    ldr r4, =PAINT
    mov r0, #0
    strb r0, [r4, #PO_DRAW]
    strb r0, [r4, #PO_SHOWN]
    mov r0, #1
    strb r0, [r4, #PO_FORCE]
    mov r0, #0xFF
    strb r0, [r4, #PO_LASTX]
    ldr r0, =PANEL
    ldr r0, [r0]
    cmp r0, #0
    cmnne r0, #1
    beq pb_out
    ldr r0, [r0, #0x18]
    tst r0, #KILL_MASK
    bne pb_out
    ldr r0, =EGG_SAMPLE+4
    ldr r0, [r0]
    ldr r1, =EGG_SAMPLE_MAGIC
    cmp r0, r1
    bne pb_out
    ldr r0, =PO_NAMES+PO_DRAW_SLOT*32+0x12
    ldrh r0, [r0]
    cmp r0, #0x31
    bls pb_taken
    sub r0, r0, #50
    bl 0xC004E2F0                   ; (wave number minus 50) -> the physical index
    ldr r1, =0x45C
    ldr r2, =PO_META
    mla r7, r1, r0, r2
    ldrb r0, [r7, #11]
    cmp r0, #1
    beq pb_taken
    ldr r1, =PO_SWAP_HDR
    ldr r0, [r1]
    ldr r2, =0x20733265
    cmp r0, r2
    bne pb_free
    ldr r0, [r1, #16 + PO_DRAW_SLOT * 4]
    cmp r0, #0
    bne pb_taken
pb_free:
    ldr r8, =PO_CURSOR
    ldr r0, [r8]
    ldr r1, =PO_DSP_TOP
    cmp r0, r1
    bhi pb_room                     ; samples loaded at start reach into the place
    sub sp, sp, #8
    mov r0, sp
    bl 0xC00369F0                   ; -> the work buffer: 1024 bytes of PCM, the record behind
    mov r5, r0
    mov r0, #0
    ldr r1, =1024+PO_RECORD
pb_zero:
    subs r1, r1, #4
    str r0, [r5, r1]
    bne pb_zero
    add r6, r5, #1024
    ldr r2, =paint_template
    mov r1, #0
pb_copy:
    ldr r0, [r2, r1]
    str r0, [r6, r1]
    add r1, r1, #4
    cmp r1, #80
    blo pb_copy
    ldr r0, =PO_NAMES+PO_DRAW_SLOT*32+0x12
    ldrh r0, [r0]                   ; the slot's wave number: the import keeps its mapping
    strh r0, [r6, #0x14]
    mov r0, #0
    str r0, [r6, #0x3C]             ; size 0 for the import's check against the free count, which ends at the place
    ldr r0, =PO_DSP_TOP
    ldr r1, [r8]
    push {r1, r2}
    str r0, [r8]                    ; the import places at the allocation pointer: the fixed place, then the pointer back
    mov r0, r6
    bl 0xC004EDF0                   ; the import: DSP memory, names, play table, metadata -> 1 placed
    pop {r1, r2}
    str r1, [r8]
    cmp r0, #0
    beq pb_refused
    mov r1, #1024
    str r1, [r7, #4]                ; the PCM bytes in the metadata: the swap's first fit keeps clear of the place
    ldr r1, [r6, #0x38]             ; the DSP byte address the import gave
    str r1, [r4, #PO_DSP_AT]
    mov r0, r5
    mov r2, #512
    bl 0xC004EF28                   ; (buffer, DSP byte address, words)
    bl 0xC0036A08                   ; the work buffer back
    add sp, sp, #8
    mov r0, #1
    b pb_state
pb_refused:
    bl 0xC0036A08
    add sp, sp, #8
pb_room:
    mov r0, #3
    b pb_state
pb_taken:
    mov r0, #2
pb_state:
    strb r0, [r4, #PO_STATE]
pb_out:
    pop {r4-r8, pc}

; UI task, each frame: the current pattern's points to PO_LAST, the loop rendered and written to the DSP when they changed; the
; SHIFT LED blinks while the selected part plays 498; the picture of the wave on the main screen while SHIFT is held there (or a
; touch paints), the firmware's own screen back once it is not. Keeps r4 to r11.
paint_frame:
    push {r4-r8, lr}
    ldr r4, =PAINT
    ldrb r0, [r4, #PO_STATE]
    cmp r0, #1
    bne pf_out
    ldr r0, =PO_NAMES+PO_DRAW_SLOT*32+0x19
    mov r1, #0
    strb r1, [r0]                   ; 0: the voice takes +0x18 (start 0, forward), OSC EDIT is the brightness, not a start point
    bl paint_block
    movs r5, r0
    beq pf_out
    bl paint_points
    mov r6, r0
    bl paint_harmonics
    ldrb r1, [r4, #PO_H]
    cmp r0, r1
    strbne r0, [r4, #PO_H]
    movne r6, #1
    mov r0, r6
    ldrb r1, [r4, #PO_FORCE]
    cmp r1, #1
    moveq r0, #1
    movs r6, r0
    beq pf_led
    mov r0, #0
    strb r0, [r4, #PO_FORCE]
    bl paint_render
    add r0, r4, #PO_PCM
    ldr r1, [r4, #PO_DSP_AT]
    mov r2, #512
    bl 0xC004EF28                   ; (buffer, DSP byte address, words)
pf_led:
    bl paint_on_wave
    mov r7, r0
    ldr r1, =HOOK_RUNTIME
    ldr r1, [r1, #RT_FRAMES]
    tst r1, #8                      ; 16 frames a blink at 25 frames a second
    movne r1, #255
    moveq r1, #0
    cmp r7, #0
    moveq r1, #0
    ldrb r0, [r4, #PO_LED]
    cmp r0, r1
    beq pf_screen
    strb r1, [r4, #PO_LED]
    mov r0, #PO_SHIFT_LED
    bl script_led_glue
pf_screen:
    mov r0, r7
    bl paint_may_show
    cmp r0, #0
    bne pf_show
    ldrb r0, [r4, #PO_SHOWN]
    cmp r0, #1
    bne pf_out
    mov r0, #0
    strb r0, [r4, #PO_SHOWN]
    ldr r1, =SCREEN_MANAGER
    ldr r1, [r1]
    mov r0, #1
    strb r0, [r1, #UI_REDRAW_AT]
    b pf_out
pf_show:
    ldr r0, =HOOK_RUNTIME
    mov r1, #1
    str r1, [r0, #SCRIPT_CONTROL_DISPLAY_ACTIVE]
    ldrb r0, [r4, #PO_SHOWN]
    cmp r0, #1
    cmpeq r6, #0
    beq pf_out
    mov r0, #1
    strb r0, [r4, #PO_SHOWN]
    bl paint_picture
pf_out:
    pop {r4-r8, pc}

; -> r0 the live pattern block, 0 while there is none. Clobbers r1.
paint_block:
    ldr r0, =PO_PATPTR
    ldr r0, [r0]
    cmp r0, #0
    cmnne r0, #1
    moveq r0, #0
    addne r0, r0, #4
    bx lr

; r0 = point (0 to 127), r5 = block -> r0 the address of the point in the block. Clobbers r1.
paint_point_at:
    add r1, r5, #0x3B00
    cmp r0, #64
    addlo r0, r0, #PW_LOW
    addhs r0, r0, #PW_HIGH
    add r0, r1, r0
    bx lr

; r0 = point -> r0 its default value, the sine. Clobbers r1, r2.
paint_default:
    push {lr}
    mov r0, r0, lsl #2
    bl paint_sin
    mov r0, r0, asr #8
    add r0, r0, #128
    pop {pc}

; r4 = PAINT, r5 = block: the points the pattern plays (its own once drawn, else the default) to PO_LAST -> r0 1 when one changed.
; Clobbers r1 to r3, r12.
paint_points:
    push {r6-r8, lr}
    add r1, r5, #0x3B00
    ldrb r6, [r1, #PW_HEAD]
    mov r7, #0
    mov r8, #0
pp_point:
    mov r0, r7
    cmp r6, #1
    bne pp_default
    bl paint_point_at
    ldrb r0, [r0]
    b pp_have
pp_default:
    bl paint_default
pp_have:
    add r1, r4, #PO_LAST
    ldrb r2, [r1, r7]
    cmp r2, r0
    strbne r0, [r1, r7]
    movne r8, #1
    add r7, r7, #1
    cmp r7, #128
    blo pp_point
    mov r0, r8
    pop {r6-r8, pc}

; r5 = block -> r0 1 when the selected part plays 498. Clobbers r1, r2.
paint_on_wave:
    ldr r1, =HW_PART
    ldr r1, [r1]
    cmp r1, #15
    movhi r0, #0
    bxhi lr
    ldr r2, =0x330
    mla r1, r2, r1, r5
    add r1, r1, #0x800
    ldrh r1, [r1, #8]
    ldr r2, =PO_DRAW_SLOT
    cmp r1, r2
    moveq r0, #1
    movne r0, #0
    bx lr

; r0 = 1 when the selected part plays 498 -> r0 1 when the picture may stand: SHIFT held (or a touch paints) on the main screen,
; no app open. Clobbers r1.
paint_may_show:
    cmp r0, #0
    bxeq lr
    mov r0, #0
    ldr r1, =APP_STATE
    ldr r1, [r1]
    cmp r1, #0
    bxne lr
    ldr r1, =SCREEN_MANAGER
    ldr r1, [r1]
    cmp r1, #0
    cmnne r1, #1
    bxeq lr
    ldr r1, [r1, #0x2c]
    cmp r1, #1
    bxne lr
    ldr r1, =MENU_STATE
    ldrb r1, [r1, #KP_SHIFT]
    cmp r1, #1
    moveq r0, #1
    bxeq lr
    ldr r1, =PAINT
    ldrb r1, [r1, #PO_DRAW]
    cmp r1, #1
    moveq r0, #1
    bx lr

; r4 = PAINT: the points of PO_LAST as a line across the picture, 255 at the top. Clobbers r0 to r3, r12.
paint_picture:
    push {r5-r8, lr}
    bl display_clear
    mov r5, #0
    mvn r8, #0
pc_point:
    add r0, r4, #PO_LAST
    ldrb r6, [r0, r5]
    rsb r6, r6, #255
    mov r0, #55
    mul r6, r0, r6
    mov r6, r6, lsr #8              ; its row, 0 to 54: the hint takes the rows below
    cmp r8, #0                      ; r8 the row of the point before, none for the first
    movlt r8, r6
    cmp r6, r8                      ; r7 the first row of the column, r8 the last: the line joins the two
    movlo r7, r6
    movhs r7, r8
    movhs r8, r6
pc_row:
    mov r0, r5
    mov r1, r7
    mov r2, #1
    bl display_set_pixel
    add r7, r7, #1
    cmp r7, r8
    bls pc_row
    mov r8, r6
    add r5, r5, #1
    cmp r5, #128
    blo pc_point
    push {r4}
    ldr r4, =str_po_tap
    mov r5, #2
    mov r6, #57
    bl display_draw_text
    pop {r4}
    pop {r5-r8, pc}

; r0 = the panel message -> r0 1 to drop it. While SHIFT is held and the selected part plays 498 on the main screen, the touchpad
; paints and none of the touch reaches the firmware: the TOUCHPAD key, or a position that comes first, starts the stroke; every
; position sets the point under it, the points between it and the last one on a straight line; the release ends it. A touch that
; starts otherwise is the firmware's up to its release, which it gets too, so the Master FX never stays touched. Clobbers r0 to r3, r12.
paint_input:
    push {r4-r8, lr}
    mov r6, r0
    ldr r4, =PAINT
    ldrb r0, [r4, #PO_STATE]
    cmp r0, #1
    bne pi_pass
    ldrb r0, [r6, #0x0c]
    cmp r0, #5
    beq pi_move
    cmp r0, #0
    bne pi_pass
    ldrb r0, [r6, #0x0d]
    cmp r0, #3
    beq pi_tap
    cmp r0, #34
    bne pi_pass
paint_input_end:
    ldrb r0, [r6, #0x0e]
    cmp r0, #0
    ldrb r0, [r4, #PO_DRAW]
    moveq r1, #0
    strbeq r1, [r4, #PO_DRAW]       ; the release ends the touch, it goes where the press went
    beq pi_owner
    cmp r0, #0
    bleq paint_claim
    b pi_owner
pi_move:
    ldrb r0, [r4, #PO_DRAW]
    cmp r0, #0
    bleq paint_claim
    cmp r0, #1
    bne pi_pass
    bl paint_block
    movs r5, r0
    beq pi_drop
    add r1, r5, #0x3B00
    ldrb r0, [r1, #PW_HEAD]
    cmp r0, #1
    beq pi_point
    mov r7, #0                      ; the first stroke in this pattern: the default wave becomes its own
pi_init:
    mov r0, r7
    bl paint_default
    mov r8, r0
    mov r0, r7
    bl paint_point_at
    strb r8, [r0]
    add r7, r7, #1
    cmp r7, #128
    blo pi_init
    add r1, r5, #0x3B00
    mov r0, #1
    strb r0, [r1, #PW_HEAD]
pi_point:
    ldrb r0, [r6, #0x0d]
    ldrb r1, [r6, #0x0e]
    orr r0, r1, r0, lsl #8
    mov r7, r0, lsr #3              ; the point: raw X 0 to 1023 over 128
    cmp r7, #127
    movhi r7, #127
    ldrb r0, [r6, #0x0f]
    ldrb r1, [r6, #0x10]
    orr r0, r1, r0, lsl #8
    mov r8, r0, lsr #2              ; the value: raw Y 0 to 1023 over 256
    cmp r8, #255
    movhi r8, #255
    ldrb r2, [r4, #PO_LASTX]
    ldrb r3, [r4, #PO_LASTV]
    strb r7, [r4, #PO_LASTX]
    strb r8, [r4, #PO_LASTV]
    cmp r2, #0xFF
    moveq r2, r7
    moveq r3, r8
    bl paint_line
pi_drop:
    mov r0, #1
    pop {r4-r8, pc}
pi_owner:
    cmp r0, #1
    beq pi_drop
pi_pass:
    mov r0, #0
    pop {r4-r8, pc}

; r4 = PAINT -> r0 1 when a touch or TAP belongs to DRAW WAVE: SHIFT held, the selected part on 498, the main screen, no app;
; r5 the block. Clobbers r1 to r3, r12.
paint_may_paint:
    push {lr}
    bl paint_block
    movs r5, r0
    popeq {pc}
    ldr r1, =MENU_STATE
    ldrb r1, [r1, #KP_SHIFT]
    cmp r1, #1
    movne r0, #0
    popne {pc}
    bl paint_on_wave
    bl paint_may_show
    pop {pc}

; r4 = PAINT: a touch begins -> r0 and PO_DRAW 1 when it paints (no point before it), 2 when it is the firmware's.
; Clobbers r1 to r3, r5, r12.
paint_claim:
    push {lr}
    bl paint_may_paint
    cmp r0, #0
    moveq r0, #2
    strb r0, [r4, #PO_DRAW]
    mov r1, #0xFF
    strb r1, [r4, #PO_LASTX]
    pop {pc}

; TAP while SHIFT is held and the selected part plays 498 on the main screen: a new random wave, none of it (press nor
; release) reaching the firmware. Any other TAP is the firmware's.
pi_tap:
    ldrb r0, [r6, #0x0e]
    cmp r0, #0
    beq pi_tap_up
    bl paint_may_paint
    cmp r0, #0
    beq pi_pass
    bl paint_random
    mov r0, #1
    strb r0, [r4, #PO_TAP]
    b pi_drop
pi_tap_up:
    ldrb r0, [r4, #PO_TAP]
    cmp r0, #1
    bne pi_pass
    mov r0, #0
    strb r0, [r4, #PO_TAP]
    b pi_drop

; r4 = PAINT, r5 = block: a random wave into the pattern, 8 random levels joined by straight lines over the 128 points, the last
; back to the first so the loop has no jump. The pattern counts as drawn. The xorshift32 state (PO_RNG) goes on from the press
; before and takes Timer3 in: a press at the same Timer3 reading still rolls a new wave. Clobbers r0 to r3, r12.
paint_random:
    push {r4-r8, lr}
    sub sp, sp, #8
    ldr r0, =PO_TIMER
    ldr r0, [r0]
    ldr r12, [r4, #PO_RNG]
    eor r12, r12, r0
    eor r12, r12, r0, lsl #16
    orr r12, r12, #1
    mov r1, #0
prn_level:
    eor r12, r12, r12, lsl #13
    eor r12, r12, r12, lsr #17
    eor r12, r12, r12, lsl #5
    mov r0, r12, lsr #24
    strb r0, [sp, r1]
    add r1, r1, #1
    cmp r1, #8
    blo prn_level
    str r12, [r4, #PO_RNG]
    mov r7, #0
prn_point:
    mov r1, r7, lsr #4
    ldrb r6, [sp, r1]               ; the level at the start of the segment
    add r1, r1, #1
    and r1, r1, #7
    ldrb r8, [sp, r1]               ; the one at its end
    sub r8, r8, r6
    and r1, r7, #15
    mul r8, r1, r8
    add r8, r6, r8, asr #4
    mov r0, r7
    bl paint_point_at
    strb r8, [r0]
    add r7, r7, #1
    cmp r7, #128
    blo prn_point
    add r1, r5, #0x3B00
    mov r0, #1
    strb r0, [r1, #PW_HEAD]
    add sp, sp, #8
    pop {r4-r8, pc}

; r5 = block -> r0 the harmonics the wave plays, 1 to 32: OSC EDIT of the selected part when it plays 498, else of the first part
; that does, 0 gives 32 and 127 gives 1 (32 when no part plays 498). Clobbers r1 to r3, r12.
paint_harmonics:
    push {lr}
    ldr r1, =HW_PART
    ldr r1, [r1]
    cmp r1, #15
    bhi ph_scan
    bl paint_part_on
    beq ph_have
ph_scan:
    mov r1, #0
ph_next:
    bl paint_part_on
    beq ph_have
    add r1, r1, #1
    cmp r1, #16
    blo ph_next
    mov r0, #32
    pop {pc}
ph_have:
    ldrb r0, [r2, #11]
    pop {lr}
    b paint_bright

; r1 = part, r5 = block -> r2 its record, flags EQ when it plays 498. Clobbers r3, r12.
paint_part_on:
    ldr r3, =0x330
    mla r2, r3, r1, r5
    add r2, r2, #0x800
    ldrh r3, [r2, #8]
    ldr r12, =PO_DRAW_SLOT
    cmp r3, r12
    bx lr

; r0 = OSC EDIT (0 to 127) -> r0 the harmonics, 32 - OSC EDIT * 31 / 127. Clobbers r1 to r3.
paint_bright:
    push {lr}
    cmp r0, #127
    movhi r0, #127
    rsb r0, r0, r0, lsl #5
    mov r1, #127
    bl paint_udiv
    rsb r0, r0, #32
    pop {pc}

; The parameter window of OSC EDIT (code 1, kp_title_hook): -> r0 1 when it edits DRAWN WAVE, the selected part playing 498.
; Clobbers r1 to r3, r12.
paint_osc_edit:
    push {r5, lr}
    ldr r0, =PAINT
    ldrb r0, [r0, #PO_STATE]
    cmp r0, #1
    movne r0, #0
    popne {r5, pc}
    bl paint_block
    movs r5, r0
    blne paint_on_wave
    pop {r5, pc}

; -> r0 the text of the selected part's harmonics, "1" to "32" (kp_value_hook, with paint_osc_edit 1). Clobbers r1 to r3, r12.
paint_osc_value:
    push {r5, lr}
    bl paint_block
    mov r5, r0
    ldr r1, =HW_PART
    ldr r1, [r1]
    bl paint_part_on
    ldrb r0, [r2, #11]
    bl paint_bright
    ldr r2, =PAINT+PO_TEXT
    cmp r0, #10
    blo pov_one
    mov r1, #0x30                ; '0'
pov_ten:
    sub r0, r0, #10
    add r1, r1, #1
    cmp r0, #10
    bhs pov_ten
    strb r1, [r2], #1
pov_one:
    add r0, r0, #0x30            ; '0'
    strb r0, [r2], #1
    mov r0, #0
    strb r0, [r2]
    ldr r0, =PAINT+PO_TEXT
    pop {r5, pc}

; r5 = block, (r2, r3) and (r7, r8) two points and their values: every point from one to the other gets the value on the straight
; line between them; one point alone gets the second value. Clobbers r0 to r3, r12.
paint_line:
    push {r4-r11, lr}
    cmp r2, r7
    bne pl_two
    mov r0, r7
    bl paint_point_at
    strb r8, [r0]
    pop {r4-r11, pc}
pl_two:
    movlo r4, r2                    ; r4, r6 the left point and its value, r10, r12 the right ones
    movlo r6, r3
    movlo r10, r7
    movlo r12, r8
    movhi r4, r7
    movhi r6, r8
    movhi r10, r2
    movhi r12, r3
    sub r11, r10, r4                ; the width
    subs r8, r12, r6                ; the rise, r7 1 when it falls
    movge r7, #0
    movlt r7, #1
    rsblt r8, r8, #0
    mov r9, r4
pl_point:
    sub r0, r9, r4
    mul r0, r8, r0
    mov r1, r11
    bl paint_udiv
    cmp r7, #0
    addeq r12, r6, r0
    subne r12, r6, r0
    mov r0, r9
    bl paint_point_at
    strb r12, [r0]
    add r9, r9, #1
    cmp r9, r10
    bls pl_point
    pop {r4-r11, pc}

; Korg's 0xC004E26C, whole: the lowest physical index whose metadata says loaded, -1 for none. SAMPLE EDIT opens only with one,
; DATA UTILITY offers its sample functions only with one; the row of DRAWN WAVE (its DSP address the fixed place) does not count
; while DRAW WAVE holds 498.
paint_first_sample:
    push {r4, r5}
    ldr r12, =PAINT
    ldrb r12, [r12, #PO_STATE]
    ldr r1, =PO_META
    ldr r3, =999
    ldr r4, =PO_DSP_TOP
    ldr r5, =0x45C
pfs_row:
    ldrb r0, [r1, #11]
    cmp r0, #1
    bne pfs_next
    cmp r12, #1
    bne pfs_found
    ldr r0, [r1]
    cmp r0, r4
    bne pfs_found
pfs_next:
    add r1, r1, r5
    subs r3, r3, #1
    bne pfs_row
    mvn r0, #0
    pop {r4, r5}
    bx lr
pfs_found:
    rsb r0, r3, #0x3E4
    add r0, r0, #3
    pop {r4, r5}
    bx lr
paint_pool:
.pool
str_po_bright:
    .asciz "WAVE BRIGHT"
str_po_tap:
    .asciz "TAP: RANDOM"

.align 4
; The first 80 bytes of the record of DRAWN WAVE (fields as egg_sample.py record_template): slot 498, User, period 0x2A3C (C at
; note 60 for a loop of 512 samples at 48 kHz), loop 0 to 1024 bytes, not one-shot, 1024 bytes of PCM, 48000 Hz.
paint_template:
    .word 0x524401f2, 0x204e5741, 0x45564157, 0x0
    .word 0x110000, 0x0, 0x1007f00, 0x0
    .word 0x2a3c0000, 0xffff, 0x0, 0x0
    .word 0x400, 0x0, 0x0, 0x400
    .word 0x1000001, 0x4b0, 0xbb80, 0x1f20000
paint_end:
