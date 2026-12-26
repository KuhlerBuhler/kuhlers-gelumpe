; The user's own power-off animation, SD:KORG/blechtribe/Media/poweroff.blla: read into RAM ahead of time, because the power-off
; runs in the command task and must never wait for a card (tools/patch/power_off.py plays it). It goes into the loading
; animation's slot, which is free once that animation is over.
.equ OFF_ACTIVE, 0xC01A5BF0      ; tools/patch/power_off.py:OFF_ACTIVE, 1 while the power-off draws
.equ OFF_FILE, 4                 ; from OFF_ACTIVE (power_off.py:OFF_FILE): 1 a good file in OFF_SLOT, 0 none on this card, -1 to be read,
                                 ; below that the frames until then (blech_sysex.py sets -16 when a file arrives over USB)
.equ OFF_PLAY, 0xC01DE000        ; tools/patch/power_off.py:PLAY_AT, FF without the patch power-off
.equ OFF_SLOT, 0xC01A6000        ; tools/patch/load_bar.py:ANIM_SLOT
.equ OFF_SLOT_BYTES, 0x4000
.equ OFF_VALIDATE, 0xC01D8004    ; tools/patch/load_bar.py:bar_entry + 4: (file) -> 1 when it may be played; FF without the patch load-bar
.equ OFF_LOADING, 0xC0181F00     ; tools/patch/load_bar.py:STATE + S_EXPECT, 1 while the loading animation plays

; Once a frame past the first main screen, behind menu_card_watch (UI task). Clobbers r0 to r3 and r12.
poweroff_frame:
    push {r4-r6, lr}
    ldr r0, =OFF_PLAY
    ldr r0, [r0]
    cmn r0, #1
    ldrne r0, =OFF_VALIDATE
    ldrne r0, [r0]
    cmnne r0, #1
    beq poweroff_out
    ldr r4, =OFF_ACTIVE
    ldr r0, =MENU_STATE
    ldr r0, [r0, #M_CARD]
    cmp r0, #CARD_DONE
    mvnne r0, #0                 ; no card: Blechy, and the next card is looked at
    strne r0, [r4, #OFF_FILE]
    bne poweroff_out
    ldr r0, =OFF_LOADING
    ldr r0, [r0]
    cmp r0, #1
    beq poweroff_out
    ldr r0, [r4, #OFF_FILE]
    adds r0, r0, #1
    strmi r0, [r4, #OFF_FILE]
    bne poweroff_out
    str r0, [r4, #OFF_FILE]      ; 0 first, then the look at OFF_ACTIVE: play_begin does it the other way round, so the slot
    ldr r0, [r4]                 ; is never written while it plays
    cmp r0, #1
    beq poweroff_out
    bl card_error_box            ; a card that stopped answering holds each open for 4 s, and the box would not take EXIT
    cmp r0, #1                   ; meanwhile: Blechy until the next card
    beq poweroff_out
    ldr r5, =HOOK_CARD
    add r0, r5, #CARD_FIL
    ldr r1, =poweroff_path
    mov r2, #1
    ldr r12, =FS_OPEN
    bl card_call
    cmp r0, #0
    bne poweroff_out
    add r0, r5, #CARD_FIL
    ldr r1, =OFF_SLOT
    ldr r2, =OFF_SLOT_BYTES
    add r3, r5, #CARD_BR
    ldr r12, =FS_READ
    bl card_call
    mov r6, r0
    add r0, r5, #CARD_FIL
    ldr r12, =FS_CLOSE
    bl card_call
    cmp r6, #0
    bne poweroff_out
    ldr r0, =OFF_SLOT            ; a file shorter than it says would leave the tail of the one before in the slot
    ldrb r1, [r0, #12]
    ldrb r2, [r0, #13]
    orr r1, r1, r2, lsl #8
    ldr r2, [r5, #CARD_BR]
    cmp r2, r1
    blo poweroff_out
    ldr r12, =OFF_VALIDATE
    blx r12
    cmp r0, #1
    bne poweroff_out
    .word 0xE10F3000             ; mrs r3, cpsr
    orr r2, r3, #0x80
    .word 0xE121F002             ; msr cpsr_c, r2
    ldr r1, [r4, #OFF_FILE]
    cmp r1, #0                   ; a file that came over USB meanwhile is read next
    streq r0, [r4, #OFF_FILE]
    .word 0xE121F003             ; msr cpsr_c, r3
poweroff_out:
    pop {r4-r6, pc}
.pool
poweroff_path:
    .asciz "SD:KORG/blechtribe/Media/poweroff.blla"
.align 4
