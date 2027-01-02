; CUT GROUPS: per part CUT 1 to 16 (byte 46 of the part's block in the pattern) and CUT BY 1 to 16 (byte 47), 0 is OFF. A note
; of a part with CUT n first releases every other part whose CUT BY is n, through the firmware's release of a whole part, the one
; All Sound Off (CC 120) calls: flag 0xC0 under the IRQ lock, then the VoiceTask fades the part's level out and closes its voices
; (docs/messungen/2026-12-07-cut-gruppen.md). Every note of a part passes NOTE_ON: steps, pads, Gate Arp and MIDI in. A part does
; not cut itself. A note of the cut part on the same step still sounds: its own NOTE_ON comes after the flag or its voice starts
; after the release (measured). The two values are pages of the ring behind the Part menu's last page (level 13 of the BLECH
; screen, M_LEVEL_CUT), for the selected part; the pattern keeps them when it is written. All of it only with the menu armed.
.equ CUT_NOTE_ON, 0xC005AD44    ; (part, source, note, velocity): the start of every note of a part
.equ CUT_RELEASE, 0xC00917F8    ; (part object): the release of a whole part
.equ CUT_PART_RIGHT, 0xC0065B20 ; the Part menu's step: `mov r0, #19` (STEP EDIT) on EDIT right from its last page
.equ CUT_STEP_LEFT, 0xC006BCAC  ; STEP EDIT's EDIT left (slot 4): `push {r3, r4, r5, lr}`, the Part menu's page 7, then screen 7
.equ CUT_PART_WIDGET, 0xC008AA14 ; (object of 0x5C bytes): the part number widget, "Part:01" under the Part menu's pages
.equ CUT_PART_LAST, 7           ; the Part menu's last page
.equ CUT_STRIDE, 0x330          ; a part's block in the pattern

; r0 = part (0 to 15) -> r1 = the place of its CUT in the pattern in RAM (CUT BY behind it), 0 without a pattern. Clobbers r2.
cut_at:
    ldr r1, =SC_PATPTR
    ldr r1, [r1]
    cmp r1, #0
    cmnne r1, #1
    moveq r1, #0
    bxeq lr
    ldr r2, =CUT_STRIDE
    mla r1, r0, r2, r1
    add r1, r1, #0x800
    add r1, r1, #4+46
    bx lr
.pool

; 0xC005AD44, NOTE_ON: `push {r4-r11, lr}`, r0 the part.
cut_note_on:
    push {r0-r3, r12, lr}
    ldr r3, =MENU_STATE
    ldr r3, [r3, #M_ON]
    cmp r3, #1
    bne cut_note_go
    cmp r0, #15
    bhi cut_note_go
    bl cut_at
    cmp r1, #0
    beq cut_note_go
    ldrb r12, [r1]
    sub r3, r12, #1
    cmp r3, #15
    bhi cut_note_go             ; CUT OFF
    push {r4, r5, r6, r7}
    mov r4, r0                  ; the part that plays
    mov r5, r12                 ; its CUT
    mov r6, #15
cut_note_loop:
    cmp r6, r4
    beq cut_note_next
    mov r0, r6
    bl cut_at
    ldrb r1, [r1, #1]
    cmp r1, r5
    bne cut_note_next
    mov r0, r6
    ldr r12, =SC_PART_OBJ
    blx r12
    ldr r12, =CUT_RELEASE
    blx r12
cut_note_next:
    subs r6, r6, #1
    bpl cut_note_loop
    pop {r4, r5, r6, r7}
cut_note_go:
    pop {r0-r3, r12, lr}
    push {r4-r11, lr}
    ldr pc, =CUT_NOTE_ON+4
.pool

; 0xC0065B20, the Part menu's EDIT right on its last page: `mov r0, #19` (STEP EDIT), r4 the Part menu. With the menu armed CUT
; comes first. The firmware's other way here (EDIT right from any page while its flag +0x358 is set) stays as it was.
cut_part_right:
    mov r0, #19
    ldr r2, =MENU_STATE
    ldr r3, [r2, #M_ON]
    cmp r3, #1
    ldreq r3, [r4, #0x2C]
    cmpeq r3, #CUT_PART_LAST
    moveq r3, #M_LEVEL_CUT
    streq r3, [r2, #M_LEVEL]
    moveq r3, #0
    streq r3, [r2, #M_ENTER]
    moveq r0, #MENU_SCREEN
    ldr pc, =CUT_PART_RIGHT+4
.pool

; 0xC006BCAC, STEP EDIT's EDIT left. With the menu armed CUT BY comes first.
cut_step_left:
    ldr r2, =MENU_STATE
    ldr r3, [r2, #M_ON]
    cmp r3, #1
    bne cut_step_left_go
    mov r3, #M_LEVEL_CUT
    str r3, [r2, #M_LEVEL]
    mov r3, #1
    str r3, [r2, #M_ENTER]
    mov r0, #MENU_SCREEN
    mov r1, #0
    ldr pc, =SWITCH_SCREEN
cut_step_left_go:               ; the firmware's own: the Part menu on its last page
    push {r3, r4, r5, lr}
    ldr pc, =CUT_STEP_LEFT+4
.pool

; From menu_slot_prev and menu_slot_next, frame {r4, lr}: CUT, EDIT left, goes to the Part menu's last page as STEP EDIT's EDIT
; left does; CUT BY, EDIT right, to STEP EDIT.
cut_prev:
    pop {r4, lr}
    b cut_step_left_go
cut_next:
    mov r0, #19
    b menu_leave

; From menu_texts_fill (r0 = kind, 73 CUT or 74 CUT BY, r5 = MENU_STATE, frame {r4 to r7, lr}): the title and the value of the
; selected part (OFF for 0 and for anything above 16); the firmware's part number widget shows the part under it (menu_construct).
cut_text:
    mov r6, r0
    add r0, r5, #M_TITLE
    ldr r1, =str_cut
    cmp r6, #74
    ldreq r1, =str_cut_by
    bl menu_copy
    ldr r0, =HW_PART
    ldr r4, [r0]
    strb r4, [r5, #MX_CUT_PART]
    cmp r4, #15
    bhi cut_text_done
    mov r0, r4
    bl cut_at
    cmp r1, #0
    beq cut_text_done
    sub r2, r6, #73
    ldrb r1, [r1, r2]
    add r0, r5, #M_VALUE
    cmp r1, #16
    movhi r1, #0                ; a byte the firmware never wrote (0xFF) shows as OFF
    cmp r1, #0
    bne cut_text_number
    ldr r1, =str_off
    bl menu_copy
    b cut_text_done
cut_text_number:
    bl menu_dec
cut_text_done:
    pop {r4, r5, r6, r7, pc}
.pool

; From menu_slot_value (r0 = kind, r5 = steps of the main dial, r6 = MENU_STATE, frame {r4 to r6, lr}): 0 (OFF) to 16 into the
; selected part's byte in the pattern in RAM, at once; the pattern keeps it when it is written.
cut_value:
    sub r3, r0, #73
    ldr r0, =HW_PART
    ldr r0, [r0]
    cmp r0, #15
    bhi menu_value_done
    bl cut_at
    cmp r1, #0
    beq menu_value_done
    ldrb r0, [r1, r3]
    cmp r0, #16
    movhi r0, #0
    adds r0, r0, r5
    movmi r0, #0
    cmp r0, #16
    movgt r0, #16
    strb r0, [r1, r3]
    mov r0, #0
    str r0, [r6, #M_STATUS]
    b menu_value_done
.pool

; Called from the frame hook: while CUT or CUT BY is shown and no window is open over it, a part chosen on the panel redraws the
; page with that part's value. Clobbers r0 to r3.
cut_frame:
    ldr r2, =MENU_STATE
    ldr r3, [r2, #M_LEVEL]
    cmp r3, #M_LEVEL_CUT
    bxne lr
    ldr r1, =SCREEN_MANAGER
    ldr r1, [r1]
    cmp r1, #0
    bxeq lr
    cmn r1, #1
    bxeq lr
    ldr r3, [r1, #0x2C]
    cmp r3, #MENU_SCREEN
    bxne lr
    ldr r3, [r1, #0x24]
    cmp r3, #0
    bxne lr
    ldr r0, =HW_PART
    ldr r0, [r0]
    and r0, r0, #0xFF
    ldrb r3, [r2, #MX_CUT_PART]
    cmp r0, r3
    bxeq lr
    ldr r0, [r1, #0x20]
    b menu_show
.pool

str_cut:
    .asciz "CUT"
str_cut_by:
    .asciz "CUT BY"
.align 4
