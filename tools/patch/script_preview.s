; IMPORT SAMPLE pad preview (docs/hintergrund/sample-swap.md, "Vorhören im IMPORT SAMPLE"). In the file browser of IMPORT SAMPLE,
; with the sequencer stopped, every pad plays the marked WAV the way SAMPLE EDIT plays its sample. A pad press asks for it;
; CommandTask loads it with Korg's own import into a free user slot, nothing goes to the card, and the sample swap cuts it to
; 5 s. The UI task then binds all 16 parts to that slot in pad mode 13 and plays part 0. Moving off the WAV, leaving the browser
; or starting the sequencer puts pattern, pad mode and part selection back, and CommandTask deletes the slot. The pads show red
; on a WAV that is not loaded and blue once it is. On a full DSP the swap moves out samples the live pattern does not use (it
; wakes if it slept because the library fit) and loads them again later; "DSP FULL" only when none may go. Moving off the WAV
; while it loads cancels the load at the parser's next chunk.
.equ PV_STATE, 0
.equ PV_ENTRY, 4               ; the list index of the WAV asked for
.equ PV_SLOT, 8
.equ PV_MODE, 12               ; the pad mode before the preview took the pads
.equ PV_SEL, 16                ; the selected part before
.equ PV_LED, 20                ; 1 while the pads show the preview's colours
.equ PV_VEL, 24
.equ PV_DOWN, 28               ; a bit per pad held
.equ PV_TAP, 32                ; a pad was pressed on a WAV that is not loaded yet
.equ PV_PATH, 64
.equ PV_PATH_BYTES, 128
.equ PS_IDLE, 0
.equ PS_REQUESTED, 1           ; UI: load PV_PATH
.equ PS_LOADING, 2             ; CommandTask works on it
.equ PS_READY, 3               ; loaded in PV_SLOT, not bound yet
.equ PS_BOUND, 4
.equ PS_FULL, 5
.equ PS_ERROR, 6
.equ PS_FREE, 7                ; UI: delete PV_SLOT
.equ PV_IMPORT_SCREEN, 39
.equ PV_LIST, 0xC0345ECC       ; the file list: +8 its view (0 outside the browser), +0x308/+0x30C the entries
.equ PV_LIST_PATH, 0xC003CA08  ; (list, index) -> "SD:/name.wav" in a static buffer
.equ PV_IMPORT, 0xC003644C     ; Korg's WAV import (path, slot) -> 0 or an error, 0x21 Memory Full
.equ PV_DELETE, 0xC004E558
.equ PV_NAME, 0xC0099788       ; (slot) -> its name, 0 for an empty slot
.equ PV_TRANSPORT, 0xC0030D28
.equ PV_MODEL, 0xC0035AD8
.equ PV_BIND, 0xC007F2B4       ; SAMPLE EDIT's (model, slot): keeps the pattern and sets all 16 parts to the slot
.equ PV_UNBIND, 0xC007F130     ; (model): the pattern back
.equ PV_PADS, 0xC0044C00
.equ PV_PAD_MODE, 0xC0060A70   ; (pads, mode)
.equ PV_PAD, 0xC0044874        ; (pad, on, velocity, 1)
.equ PV_SELECTION, 0xC0348880
.equ PV_SELECT, 0xC0044E14     ; (selection, part)
.equ PV_LEDS, 0xC0345A1C
.equ PV_LED_SEND, 0xC00875F4   ; (manager, led, force)
.equ PV_LED_REFRESH, 0xC00892D4
.equ PV_SWAP, 0xC0188800       ; the sample swap's state (sample_swap.py:STATE)
.equ PV_SWAP_WORD, 0x1FC       ; sample_swap.py:PREVIEW
.equ PV_SWAP_PLACE, 0xC019E004 ; sample_swap.py:ss_preview_vector
.equ PV_CURSOR, 0xC00F9C80     ; the end of the DSP memory Korg hands out
.equ PV_MEMORY_FULL, 0x21
.equ PV_POPUP_MS, 2000
.align 4

; r0 = the list index of the marked WAV, -1 for none; r1 = 1 in the browser at STOP, where the pads belong to the preview.
pv_where:
    push {r4, r5, r6, lr}
    mvn r4, #0
    mov r5, #0
    ldr r0, =SCREEN_MANAGER
    ldr r0, [r0]
    cmp r0, #0
    cmnne r0, #1
    beq pv_where_out
    ldr r1, [r0, #0x2c]
    cmp r1, #PV_IMPORT_SCREEN
    bne pv_where_out
    ldr r1, [r0, #0x24]
    cmp r1, #0
    bne pv_where_out
    ldr r0, [r0, #0x20]
    cmp r0, #0
    beq pv_where_out
    ldr r0, [r0, #0x3c]
    cmp r0, #0
    bne pv_where_out
    ldr r6, =PV_LIST
    ldr r0, [r6, #8]
    cmp r0, #0
    beq pv_where_out
    bl PV_TRANSPORT
    cmp r0, #0
    beq pv_where_out
    ldr r0, [r0, #0x308]
    cmp r0, #0
    bne pv_where_out
    mov r5, #1
    ldr r0, [r6, #8]
    ldr r0, [r0, #0x364]
    ldr r1, [r6, #0x308]
    ldr r2, [r6, #0x30c]
    sub r2, r2, r1
    mov r2, r2, lsr #2
    cmp r0, r2
    bhs pv_where_out
    ldr r1, [r1, r0, lsl #2]
    cmp r1, #0
    beq pv_where_out
    ldrb r1, [r1, #4]
    cmp r1, #1
    moveq r4, r0
pv_where_out:
    mov r0, r4
    mov r1, r5
    pop {r4, r5, r6, pc}
.pool

; r0 = a panel message -> r0 = 1 to swallow it. A key pressed while the parts play the preview puts them back first.
preview_input:
    push {r4, r5, r6, lr}
    mov r4, r0
    ldr r6, =PREVIEW
    ldrb r0, [r4, #0x0c]
    cmp r0, #4
    beq pvi_pad
    cmp r0, #0
    bne pvi_pass
    ldrb r0, [r4, #0x0e]
    cmp r0, #0
    beq pvi_pass
    ldr r0, [r6, #PV_STATE]
    cmp r0, #PS_BOUND
    bleq pv_unbind
    b pvi_pass
pvi_pad:
    bl pv_where
    cmp r1, #0
    beq pvi_pass
    mov r5, r0
    ldrb r1, [r4, #0x0d]
    and r1, r1, #15
    mov r2, #1
    mov r2, r2, lsl r1
    ldr r3, [r6, #PV_DOWN]
    ldrb r0, [r4, #0x10]
    cmp r0, #0
    beq pvi_release
    tst r3, r2
    bne pvi_drop
    orr r3, r3, r2
    str r3, [r6, #PV_DOWN]
    cmn r5, #1
    beq pvi_drop
    ldrb r0, [r4, #0x0f]
    str r0, [r6, #PV_VEL]
    ldr r0, [r6, #PV_STATE]
    cmp r0, #PS_BOUND
    ldreq r0, [r6, #PV_ENTRY]
    cmpeq r0, r5
    movne r0, #1
    strne r0, [r6, #PV_TAP]
    bne pvi_drop
    mov r0, #0
    mov r1, #1
    ldr r2, [r6, #PV_VEL]
    mov r3, #1
    bl PV_PAD
    b pvi_drop
pvi_release:
    bic r3, r3, r2
    str r3, [r6, #PV_DOWN]
    cmp r3, #0
    bne pvi_drop
    ldr r0, [r6, #PV_STATE]
    cmp r0, #PS_BOUND
    bne pvi_drop
    mov r0, #0
    mov r1, #0
    mov r2, #0
    mov r3, #1
    bl PV_PAD
pvi_drop:
    mov r0, #1
    pop {r4, r5, r6, pc}
pvi_pass:
    mov r0, #0
    pop {r4, r5, r6, pc}
.pool
preview_input_end:

; UI task: all 16 parts to the loaded slot, pad mode 13, then part 0 plays.
pv_bind:
    push {r4, r5, r6, lr}
    ldr r6, =PREVIEW
    ldr r0, =PV_SELECTION
    ldr r0, [r0]
    ldrb r0, [r0, #0x14]
    str r0, [r6, #PV_SEL]
    bl PV_PADS
    ldr r0, [r0, #0x308]
    str r0, [r6, #PV_MODE]
    bl PV_MODEL
    ldr r1, [r6, #PV_SLOT]
    bl PV_BIND
    bl PV_PADS
    mov r1, #13
    bl PV_PAD_MODE
    mov r0, #PS_BOUND
    str r0, [r6, #PV_STATE]
    mov r0, #0
    str r0, [r6, #PV_TAP]
    mov r1, #1
    ldr r2, [r6, #PV_VEL]
    mov r3, #1
    bl PV_PAD
    pop {r4, r5, r6, pc}

; UI task: the sound off, selection, pattern and pad mode back; CommandTask then deletes the slot.
pv_unbind:
    push {r4, r5, r6, lr}
    ldr r6, =PREVIEW
    mov r0, #0
    mov r1, #0
    mov r2, #0
    mov r3, #1
    bl PV_PAD
    ldr r0, =PV_SELECTION
    ldr r0, [r0]
    ldr r1, [r6, #PV_SEL]
    bl PV_SELECT
    bl PV_MODEL
    bl PV_UNBIND
    bl PV_PADS
    ldr r1, [r6, #PV_MODE]
    bl PV_PAD_MODE
    mov r0, #PS_FREE
    str r0, [r6, #PV_STATE]
    pop {r4, r5, r6, pc}
.pool

; Frame hook (UI task): follows the cursor, binds a loaded WAV, shows DSP FULL and sets the pad colours.
preview_frame:
    push {r4, r5, r6, r7, lr}
    ldr r6, =PREVIEW
    bl pv_where
    mov r4, r0
    cmp r1, #0
    streq r1, [r6, #PV_DOWN]
    streq r1, [r6, #PV_TAP]
    ldr r5, [r6, #PV_STATE]
    cmp r5, #PS_FREE
    movhi r5, #PS_IDLE
    strhi r5, [r6, #PV_STATE]
    ldr r7, [r6, #PV_ENTRY]
    cmp r5, #PS_BOUND
    bne pvf_ready
    cmp r7, r4
    blne pv_unbind
    b pvf_leds
pvf_ready:
    cmp r5, #PS_READY
    bne pvf_requested
    cmp r7, r4
    movne r0, #PS_FREE
    strne r0, [r6, #PV_STATE]
    bleq pv_bind
    b pvf_leds
pvf_requested:
    cmp r5, #PS_LOADING
    bne pvf_asked
    cmp r7, r4
    beq pvf_leds
    .word 0xE10F3000             ; mrs r3, cpsr
    orr r2, r3, #0x80
    .word 0xE121F002             ; msr cpsr_c, r2
    ldr r1, =PV_SWAP             ; moved off while loading: bit 30 stops the parser at its next chunk, set again each frame
    ldr r0, [r1, #PV_SWAP_WORD]
    cmp r0, #2                   ; not while the swap places (2) or before/after a load (0)
    cmpne r0, #0
    orrne r0, r0, #0x40000000
    strne r0, [r1, #PV_SWAP_WORD]
    .word 0xE121F003             ; msr cpsr_c, r3
    b pvf_leds
pvf_asked:
    cmp r5, #PS_REQUESTED
    bne pvf_full
    cmp r7, r4
    beq pvf_leds
    .word 0xE10F3000             ; mrs r3, cpsr
    orr r2, r3, #0x80
    .word 0xE121F002             ; msr cpsr_c, r2
    ldr r0, [r6, #PV_STATE]
    cmp r0, #PS_REQUESTED
    moveq r0, #PS_IDLE
    streq r0, [r6, #PV_STATE]
    .word 0xE121F003             ; msr cpsr_c, r3
    b pvf_leds
pvf_full:
    cmp r5, #PS_FULL
    bne pvf_error
    bl pv_popup
    b pvf_settle
pvf_error:
    cmp r5, #PS_ERROR
    bne pvf_idle
pvf_settle:
    mov r0, #PS_IDLE
    str r0, [r6, #PV_STATE]
    mov r0, #0
    str r0, [r6, #PV_TAP]
    b pvf_leds
pvf_idle:
    cmp r5, #PS_IDLE
    bne pvf_leds
    cmn r4, #1
    beq pvf_leds
    ldr r0, [r6, #PV_TAP]
    cmp r0, #0
    beq pvf_leds
    mov r0, #0
    str r0, [r6, #PV_TAP]
    str r4, [r6, #PV_ENTRY]
    ldr r0, =PV_LIST
    mov r1, r4
    bl PV_LIST_PATH
    add r1, r6, #PV_PATH
    mov r2, #PV_PATH_BYTES - 1
pvf_copy:
    ldrb r3, [r0], #1
    strb r3, [r1], #1
    cmp r3, #0
    beq pvf_copied
    subs r2, r2, #1
    bne pvf_copy
    strb r2, [r1]
pvf_copied:
    mov r0, #PS_REQUESTED
    str r0, [r6, #PV_STATE]
pvf_leds:
    cmn r4, #1
    beq pvf_leds_off
    ldr r0, [r6, #PV_STATE]
    cmp r0, #PS_BOUND
    ldreq r0, [r6, #PV_ENTRY]
    cmpeq r0, r4
    moveq r5, #1
    movne r5, #0
    mov r0, #1
    str r0, [r6, #PV_LED]
    ldr r4, =PV_LEDS
    ldr r4, [r4]
    cmp r4, #0
    beq pvf_done
    mov r7, #0x2c
pvf_led:
    and r0, r7, #1
    cmp r0, r5
    moveq r0, #255
    movne r0, #0
    mov r1, r7
    bl pv_led
    add r7, r7, #1
    cmp r7, #0x4c
    blo pvf_led
    b pvf_done
pvf_leds_off:
    ldr r0, [r6, #PV_LED]
    cmp r0, #0
    beq pvf_done
    mov r0, #0
    str r0, [r6, #PV_LED]
    ldr r0, =PV_LEDS
    ldr r0, [r0]
    cmp r0, #0
    blne PV_LED_REFRESH
pvf_done:
    pop {r4, r5, r6, r7, pc}
.pool

; r0 = brightness, r1 = LED (pad n: red 0x2C + 2n, blue the next), r4 = the LED manager. Into both tables the way the firmware's
; pad light writes it, and out only when it changed. Clobbers r0 to r3 and r12.
pv_led:
    add r3, r4, r1, lsl #3
    ldrb r2, [r3, #0x4e]
    cmp r2, r0
    bxeq lr
    strb r0, [r3, #0x4e]
    add r3, r3, #0x2c0
    strb r0, [r3, #0x4e]
    mov r0, r4
    mov r2, #1
    b PV_LED_SEND

; The runtime's popup with "Error" and "DSP FULL" for 2 s.
pv_popup:
    push {r4, r5, r6, lr}
    bl display_clear
    ldr r4, =pv_text_error
    mov r5, #49
    mov r6, #20
    bl display_draw_text
    ldr r4, =pv_text_full
    mov r5, #40
    mov r6, #32
    bl display_draw_text
    ldr r0, =DISPLAY_FB
    ldr r1, =popup_picture
    mov r2, #SCRIPT_DISPLAY_BYTES
pv_popup_copy:
    subs r2, r2, #4
    ldr r3, [r0, r2]
    str r3, [r1, r2]
    bne pv_popup_copy
    mov r0, #0
    ldr r1, =popup_builder
    str r0, [r1]
    ldr r1, =popup_close_native
    str r0, [r1]
    ldr r0, =HOOK_RUNTIME
    bl script_clock_update
    ldr r1, =PV_POPUP_MS
    add r0, r0, r1
    ldr r1, =popup_deadline
    str r0, [r1]
    mov r0, #1
    ldr r1, =popup_active
    str r0, [r1]
    pop {r4, r5, r6, pc}
.pool
pv_text_error:
    .asciz "Error"
pv_text_full:
    .asciz "DSP FULL"
.align 4

; CommandTask, behind each round of its command handler (script_audio_service.s): loads or deletes the preview's slot.
preview_command:
    ldr r0, =PREVIEW
    ldr r1, [r0, #PV_STATE]
    cmp r1, #PS_FREE
    beq pvc_free
    cmp r1, #PS_REQUESTED
    bxne lr
pvc_idle_end:
    push {r4, r5, r6, r7, r8, lr}
    mov r4, r0
    .word 0xE10F3000             ; mrs r3, cpsr
    orr r2, r3, #0x80
    .word 0xE121F002             ; msr cpsr_c, r2
    ldr r1, [r4, #PV_STATE]
    cmp r1, #PS_REQUESTED
    moveq r1, #PS_LOADING
    streq r1, [r4, #PV_STATE]
    ldr r6, =PV_SWAP
    moveq r1, #1                 ; cut to 5 s; set with LOADING, so a cancel from the UI task (bit 30) is never lost
    streq r1, [r6, #PV_SWAP_WORD]
    .word 0xE121F003             ; msr cpsr_c, r3
    bne pvc_out
    ldr r5, =998
pvc_slot:
    mov r0, r5
    bl PV_NAME
    cmp r0, #0
    beq pvc_slot_found
    sub r5, r5, #1
    cmp r5, #500
    bhs pvc_slot
    mov r0, #0                   ; no slot left: DSP FULL, never FREE (PV_SLOT is an old number then)
    str r0, [r6, #PV_SWAP_WORD]
    mov r0, #PV_MEMORY_FULL
    b pvc_result
pvc_slot_found:
    str r5, [r4, #PV_SLOT]
    add r0, r4, #PV_PATH
    mov r1, r5
    bl PV_IMPORT
    cmp r0, #PV_MEMORY_FULL
    bne pvc_swap_word
    ldr r0, [r6, #PV_SWAP_WORD]
    eor r0, r0, #0x80000000      ; parsed (bit 31) and not cancelled (bit 30): ask the swap for room
    tst r0, #0xC0000000
    bne pvc_full
    add r0, r0, #31
    bic r0, r0, #31
    ldr r12, =PV_SWAP_PLACE
    ldr r12, [r12]
    blx r12
    cmp r0, #0
    beq pvc_full
    ldr r8, =PV_CURSOR
    ldr r2, [r8]
    push {r2, r3}
    str r0, [r8]
    mov r0, #1
    str r0, [r6, #PV_SWAP_WORD]
    add r0, r4, #PV_PATH
    mov r1, r5
    bl PV_IMPORT
    pop {r2, r3}
    ldr r1, [r8]
    cmp r1, r2
    strlo r2, [r8]
    b pvc_swap_word
pvc_full:
    mov r0, #PV_MEMORY_FULL
pvc_swap_word:
    ldr r2, [r6, #PV_SWAP_WORD]
    mov r1, #0
    str r1, [r6, #PV_SWAP_WORD]
    tst r2, #0x40000000          ; cancelled: whatever came of it, the slot goes
    movne r1, #PS_FREE
    bne pvc_set
pvc_result:
    cmp r0, #0
    moveq r1, #PS_READY
    beq pvc_set
    cmp r0, #PV_MEMORY_FULL
    moveq r1, #PS_FULL
    movne r1, #PS_ERROR
pvc_set:
    str r1, [r4, #PV_STATE]
pvc_out:
    pop {r4, r5, r6, r7, r8, pc}
pvc_free:
    push {r4, lr}
    mov r4, r0
    ldr r0, [r4, #PV_SLOT]
    bl PV_DELETE
    mov r0, #PS_IDLE
    str r0, [r4, #PV_STATE]
    pop {r4, pc}
pvc_pool:
.pool
pvc_pool_end:
