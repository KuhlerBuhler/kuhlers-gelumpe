; korg.padHold: the pad class bit of the capture mask (a pad message is class 4). Bits 16 to 31 of the mask mark a pad whose
; press was kept from the firmware: its release is kept from it as well, even when the hold ended in between, and a release
; whose press went through goes through, so the firmware never sees a pad held that is up, nor the other way round.
.equ INPUT_PAD_BIT, 1 << 4
; korg.pressKey: the last byte of the panel messages a plugin puts into the panel queue (script_press_key_glue). The panel's own
; messages carry 0 there (measured in the emulator on all three builds); a message with the mark goes to the firmware untouched and
; reaches no plugin, so a plugin's press never comes back to it as an event.
.equ PK_MARK, 0xB7
.equ PK_MARK_WORD, 0xB7000000

script_input_hook:
    push {r0-r12, lr}
    .word 0xE10FC000 ; mrs r12, cpsr
    push {r12, lr}
    ; The power key while the device still starts (no screen yet, or screen 0): the firmware takes it only after the start, which
    ; may wait a long time on a card that does not answer (device 18.10.: batteries out was the only way). The power hold
    ; (GPIO 7.11) is let go once the key has been held for 5 s, as Doom's error screen does. Let go earlier, the message is dropped:
    ; the firmware would switch off at the end of the start (device 19.10.: only a 5 s hold switches off). The key is read on its
    ; pin, as the firmware's power manager does (0xC00172D0). Not with EXIT held at power-on, not where it is not measured.
    ldrb r1, [r0, #0x0c]
    cmp r1, #6
    bne input_power_no
    ldrb r1, [r0, #0x0d]
    cmp r1, #1
    bne input_power_no
    ldr r1, =POWER_HOLD_MASK
    cmp r1, #0
    beq input_power_no
    ldr r1, =PANEL
    ldr r1, [r1]
    cmp r1, #0
    cmnne r1, #1
    beq input_power_screen
    ldr r1, [r1, #0x18]
    tst r1, #0x2000
    bne input_power_no
input_power_screen:
    ldr r1, =SCREEN_MANAGER
    ldr r1, [r1]
    cmp r1, #0
    cmnne r1, #1
    beq input_power_off
    ldr r1, [r1, #0x2c]
    cmp r1, #0
    bne input_power_no
input_power_off:
    ldr r6, =POWER_HOLD_STEPS
input_power_held:
    ldr r1, =GPIO_IN67
    ldr r1, [r1]
    tst r1, #0x80000000
    bne input_drop
    mov r0, #POWER_HOLD_STEP_MS
    bl OS_WAIT
    subs r6, r6, #1
    bne input_power_held
    ldr r0, =0x01E26000
    mov r1, #0
    mov r2, #3
    ldr r3, =POWER_HOLD_MASK
    bl GPIO_WRITE
input_power_wait:
    b input_power_wait
input_power_no:
    bl nr_input
    cmp r0, #0
    ldr r0, [sp, #8]
    bne input_drop
    bl idle_input                ; IDLE POWER SAVE: a touch keeps the device awake, the one that wakes it is swallowed
    cmp r0, #0
    ldr r0, [sp, #8]
    bne input_drop
    push {r0, lr}
    bl script_popup_input
    pop {r0, lr}

    bl bootmenu_input
    cmp r0, #0
    ldr r0, [sp, #8]
    bne input_drop
    bl migrate_input
    cmp r0, #0
    ldr r0, [sp, #8]
    bne input_drop
    bl menu_ask_input            ; the question "SAVE TO FLASH?" of a card put in after the start takes the keys
    cmp r0, #0
    ldr r0, [sp, #8]
    bne input_drop
    bl loadbar_input             ; while the loading animation plays every key, the wheel, the knobs, the pads and the touch pad do nothing
    cmp r0, #0
    ldr r0, [sp, #8]
    bne input_drop
    ldr r4, =HOOK_RUNTIME
    ldr r1, [r4, #RT_ARMED]
    cmp r1, #1
    bne input_pass
script_input_guard_end:
    ldrb r1, [r0, #0x13]
    cmp r1, #PK_MARK
    beq input_pass
    bl preview_input             ; IMPORT SAMPLE: the pads play the marked WAV (script_preview.s)
    cmp r0, #0
    ldr r0, [sp, #8]
    bne input_drop
    bl rs_input                  ; RESAMPLING on the blue: SHIFT + REC, PLAY, STOP and REC (script_resample.s)
    cmp r0, #0
    ldr r0, [sp, #8]
    bne input_drop
    bl remap_input
    ldr r0, [sp, #8]
    bl shortcut_input
    cmp r0, #0
    ldr r0, [sp, #8]
    bne input_drop
    bl paint_input               ; DRAW WAVE: SHIFT and a touch paint the wave (script_paint_osc.s)
    cmp r0, #0
    ldr r0, [sp, #8]
    bne input_drop
    mov r8, #0
    ldr r1, =SCREEN_MANAGER
    ldr r1, [r1]
    cmp r1, #0
    beq input_screen_ok
    cmn r1, #1
    beq input_screen_ok
    ldr r1, [r1, #0x2c]
    cmp r1, #MENU_SCREEN
    bne input_screen_ok
    ldr r1, =MENU_STATE
    ldr r2, [r1, #M_ON]
    cmp r2, #1
    bne input_pass
    ldr r2, [r1, #M_LEVEL]
    cmp r2, #M_LEVEL_BLECHY
    bne input_pass
    mov r8, #1
input_screen_ok:
    ldr r1, =PANEL
    ldr r1, [r1]
    cmp r1, #0
    beq input_pass
    cmn r1, #1
    beq input_pass
    ldr r1, [r1, #0x18]
    tst r1, #0x2000
    bne input_pass
    ldrb r1, [r0, #0x18]
    ldrb r2, [r0, #0x19]
    orrs r1, r1, r2
    bne input_pass
    mov r5, r0
    ldrb r6, [r5, #0x0c]
    ldrb r2, [r5, #0x0d]
    ldrb r3, [r5, #0x0e]
    ldrb r12, [r5, #0x0f]
    mov r7, #0
    cmp r8, #0
    beq input_dispatch
    cmp r6, #5
    beq input_dispatch
    cmp r6, #0
    bne input_pass
    cmp r2, #34
    bne input_pass
input_dispatch:
    cmp r6, #0
    beq input_button
    cmp r6, #1
    beq input_encoder
    cmp r6, #2
    beq input_knob
    cmp r6, #4
    beq input_pad
    cmp r6, #5
    beq input_touch
    b input_pass
input_button:
    cmp r2, #13
    bne input_button_go
    ldr r1, =APP_STATE
    ldr r1, [r1]
    cmp r1, #0
    beq input_button_go
    cmp r3, #0
    beq input_pass
    mov r0, r4
    bl script_app_close
    ldr r1, =SCREEN_MANAGER        ; an app from the BLECH menu draws on the main screen: EXIT goes on as MENU, so the firmware
    ldr r1, [r1]                   ; shows the menu at the app again (as MENU there does) and ENTER opens it once more
    ldr r1, [r1, #0x2c]
    cmp r1, #1
    moveq r1, #0x09
    strbeq r1, [r5, #0x0d]
    b input_pass
input_button_go:
    cmp r2, #34
    bne input_button_post
    ldr r7, =RT_TOUCH
    add r7, r4, r7
    cmp r3, #0
    movne r1, #1
    moveq r1, #0
    str r1, [r7]
    mov r7, #0
input_button_post:
    cmp r3, #0
    mov r1, #EV_BUTTON_RELEASE
    movne r1, #EV_BUTTON_PRESS
    mov r3, #0
    b input_post
input_encoder:
    mov r1, #EV_ENCODER
    mov r3, r12, lsl #24
    mov r3, r3, asr #24
    b input_post
input_knob:
    mov r1, #EV_KNOB
    orr r3, r12, r3, lsl #8
    cmp r2, #SCRIPT_KNOBS
    bhs input_post
    ldr r7, =RT_KNOBS
    add r7, r4, r7
    str r3, [r7, r2, lsl #2]
    mov r7, #0
    b input_post
input_pad:
    mov r1, #EV_PAD
    orr r7, r12, r3, lsl #8
    ldrb r3, [r5, #0x10]
    cmp r3, #0
    movne r3, #1
    b input_post
input_touch:
    mov r1, #EV_TOUCH
    orr r2, r3, r2, lsl #8
    ldrb r3, [r5, #0x10]
    orr r3, r3, r12, lsl #8
    ldr r7, =RT_TOUCH
    add r7, r4, r7
    ldr r0, [r7]
    cmp r0, #2
    mov r0, #2
    str r0, [r7]
    movne r7, #1
    moveq r7, #0
input_post:
    sub sp, sp, #16
    str r1, [sp]
    str r2, [sp, #4]
    str r3, [sp, #8]
    str r7, [sp, #12]
    mov r0, r4
    mov r1, sp
    bl script_ring_post
    add sp, sp, #16
    cmp r8, #0
    bne input_pass
    cmp r6, #5
    bleq touch_lock_input
    cmp r6, #0
    bne input_mask
    ldrb r1, [r5, #0x0d]
    cmp r1, #13
    beq input_pass
input_mask:
    cmp r6, #0
    bne input_mask_held
    bl script_key_hold
    cmp r0, #0
    bne input_drop
input_mask_held:
    ldr r1, [r4, #RT_CAPTURE_MASK]
    ldr r2, =APP_STATE
    ldr r2, [r2]
    cmp r2, #0
    beq input_mask_free
    cmp r6, #0
    bne input_mask_app
    bl script_key_pass
    cmp r0, #0
    bne input_mask_go
input_mask_app:
    orr r1, r1, #1
    b input_mask_go
input_mask_free:                ; no app open: a key the firmware gets is noted, so its release follows an app opened meanwhile
    cmp r6, #0
    bne input_mask_go
    tst r1, #1
    bleq key_pass_note
input_mask_go:
    cmp r6, #4
    beq input_mask_pad
    cmp r6, #2
    beq input_mask_knob
input_mask_bit:
    mov r2, #1
    mov r2, r2, lsl r6
    tst r1, r2
    beq input_pass
input_drop:
    pop {r12, lr}
    .word 0xE12FF00C ; msr cpsr_cxsf, r12
    pop {r0-r12, lr}
    bx lr
; korg.knobHold: a knob whose bit is clear in KNOB_HOLD stays away from the firmware (script_knob_hold_glue).
input_mask_knob:
    ldrb r2, [r5, #0x0d]
    cmp r2, #SCRIPT_KNOBS
    bhs input_mask_bit
    ldr r3, =KNOB_HOLD
    ldr r3, [r3]
    mov r0, #1
    tst r3, r0, lsl r2
    beq input_drop
    b input_mask_bit
input_mask_pad:
    ldrb r2, [r5, #0x0d]
    cmp r2, #16
    bhs input_mask_bit
    add r2, r2, #16
    mov r3, #1
    mov r3, r3, lsl r2
    .word 0xE10F7000 ; mrs r7, cpsr
    orr r12, r7, #0x80
    .word 0xE121F00C ; msr cpsr_c, r12
    ldr r0, [r4, #RT_CAPTURE_MASK]
    ldrb r2, [r5, #0x10]
    cmp r2, #0
    beq input_pad_release
    tst r0, #INPUT_PAD_BIT
    orrne r0, r0, r3
    biceq r0, r0, r3
    b input_pad_store
input_pad_release:
    tst r0, r3
    bic r0, r0, r3
input_pad_store:
    str r0, [r4, #RT_CAPTURE_MASK]
    .word 0xE121F007 ; msr cpsr_c, r7
    bne input_drop
input_pass:
    pop {r12, lr}
    .word 0xE12FF00C ; msr cpsr_cxsf, r12
    pop {r0-r12, lr}
    ldrb r3, [r0, #0x18]
    ldr pc, =0xC0028380

; r0 = a panel message -> r0 = 1 to drop it: the loading animation (tools/patch/load_bar.py lb_input) takes it while it plays, and a key
; or pad pressed under it until that is let go; 0 where the set has no loading animation. Clobbers r1 to r3 and r12.
loadbar_input:
    ldr r12, =LB_INPUT
    ldr r1, [r12]
    cmn r1, #1
    bxne r12
    mov r0, #0
    bx lr

; IDLE POWER SAVE (script_idle.s): r0 = a panel message -> r0 = 1 to swallow it. Runs first, before the questions and menus
; take the keys. A touch notes the time. The first press of a key or pad, a turn of the encoder or a touchpad touch while the
; light is dimmed or dark (a stage shown and no touch since) wakes the device and is swallowed with all that belongs to it: the
; repeats and the release of its key, the pressure and the release of its pad, the touchpad's positions until it is let go.
; A press that went to the firmware while awake is down (IS_DOWN) until its release: all of it keeps going there, also past
; stage 1, so the firmware never sees a key or pad held that is up. A knob is never swallowed: once it moved IDLE_KNOB_MOVE
; from where it was last seen (or was not seen yet) it notes the time, which wakes the device, and goes on like any knob.
; The power key notes the time. A message with PK_MARK (korg.pressKey, the remote) is left alone: rm_post_go noted it.
; Clobbers r1 to r3 and r12.
idle_input:
    push {r4-r6, lr}
    mov r5, r0
    mov r0, #0
    ldrb r1, [r5, #0x13]
    cmp r1, #PK_MARK
    beq idle_in_out
    ldr r4, =IDLE
    ldrb r1, [r4, #IS_STAGE]
    cmp r1, #4
    bhi idle_in_out              ; FF: menu_arm did not run (EXIT held at power-on)
    ldr r12, =IDLE_TICKS
    ldr r12, [r12]
    mov r6, #0
    cmp r1, #0
    beq idle_in_kind
    ldr r1, [r4, #IS_LAST]
    sub r1, r12, r1
    ldr r2, =IDLE_FIRST_MS
    cmp r1, r2
    movge r6, #1                 ; r6 = 1: asleep (signed, a touch noted after the tick was read is no time at all)
idle_in_kind:
    ldr r1, =TR_AT               ; TRANSFER's box is up: a new press goes no further, as if it had to wake the device
    ldr r1, [r1, #TR_SHOWN]
    cmp r1, #1
    moveq r6, #1
    ldrb r1, [r5, #0x0c]
    ldrb r2, [r5, #0x0d]
    cmp r1, #0
    beq idle_in_key
    cmp r1, #1
    beq idle_in_turn
    cmp r1, #2
    beq idle_in_knob
    cmp r1, #4
    beq idle_in_pad
    cmp r1, #5
    beq idle_in_pos
    cmp r1, #6                   ; the power key: noted, never swallowed
    bne idle_in_out
    cmp r2, #1
    beq idle_in_seen
    b idle_in_out
idle_in_key:
    cmp r2, #64
    bhs idle_in_out
    mov r1, r2, lsr #5
    add r3, r4, r1, lsl #2
    add r3, r3, #IS_KEYS
    and r2, r2, #31
    mov r1, #1
    mov r1, r1, lsl r2
    ldrb r2, [r5, #0x0e]
idle_in_bit:                     ; r1 = the bit of the key or pad, r3 = its word, r2 not 0 for a press
    ldr r0, [r3]
    tst r0, r1
    beq idle_in_free
    cmp r2, #0                   ; it woke the device: swallowed until its release, which is swallowed too
    biceq r0, r0, r1
    streq r0, [r3]
    mov r0, #1
    b idle_in_out
idle_in_free:
    ldr r0, [r3, #IS_DOWN]
    cmp r2, #0
    biceq r0, r0, r1             ; a release goes to the firmware and ends the press
    beq idle_in_down
    tst r0, r1
    bne idle_in_seen             ; down: its repeats and pressure go on
    cmp r6, #0
    bne idle_in_swallow
    orr r0, r0, r1
idle_in_down:
    str r0, [r3, #IS_DOWN]
    b idle_in_seen
idle_in_swallow:
    ldr r0, [r3]
    orr r0, r0, r1
    str r0, [r3]
idle_in_wake:
    str r12, [r4, #IS_LAST]
    mov r0, #1
    b idle_in_out
idle_in_seen:
    str r12, [r4, #IS_LAST]
    mov r0, #0
idle_in_out:
    pop {r4-r6, pc}
idle_in_turn:                    ; the encoder
    cmp r6, #0
    bne idle_in_wake
    b idle_in_seen
idle_in_knob:
    ldr r1, =TR_AT
    ldr r1, [r1, #TR_SHOWN]
    cmp r1, #1
    beq idle_in_wake
    cmp r2, #IDLE_KNOBS
    bhs idle_in_out
    ldrb r1, [r5, #0x0f]
    cmp r1, #0xFF
    moveq r1, #0xFE              ; FF is "not seen yet"
    add r3, r4, #IS_KNOBS
    ldrb r0, [r3, r2]
    cmp r0, #0xFF
    beq idle_in_moved
    subs r0, r1, r0
    rsbmi r0, r0, #0
    cmp r0, #IDLE_KNOB_MOVE      ; less is ADC noise: passes, no touch
    movlo r0, #0
    blo idle_in_out
idle_in_moved:
    strb r1, [r3, r2]
    b idle_in_seen
idle_in_pad:
    cmp r2, #16
    bhs idle_in_out
    add r3, r4, #IS_PADS
    mov r1, #1
    mov r1, r1, lsl r2
    ldrb r2, [r5, #0x10]
    b idle_in_bit
idle_in_pos:                     ; a touchpad position: swallowed while the touch that woke is held, goes on while it is down
    ldr r0, [r4, #IS_KEYS+4]
    tst r0, #1 << (IDLE_TOUCH_KEY-32)
    movne r0, #1
    bne idle_in_out
    ldr r1, [r4, #IS_DOWN_KEYS+4]
    tst r1, #1 << (IDLE_TOUCH_KEY-32)
    bne idle_in_seen
    cmp r6, #0
    beq idle_in_seen
    orr r0, r0, #1 << (IDLE_TOUCH_KEY-32)
    str r0, [r4, #IS_KEYS+4]
    b idle_in_wake
script_input_pass_end:
script_input_literals:
.pool
script_input_literals_end:

; r0 runtime, r1 normalized event record -> r0 published.
script_ring_post:
    push {r4-r8, lr}
    mov r4, r0
    mov r5, r1
    .word 0xE10F6000 ; mrs r6, cpsr
    orr r7, r6, #0x80
    .word 0xE121F007 ; msr cpsr_c, r7
    ldr r7, [r4, #RT_RING_HEAD]
    ldr r8, [r4, #RT_RING_TAIL]
    cmp r7, r8
    beq ring_append
    ldr r0, [r5]
    cmp r0, #EV_KNOB
    bne ring_append
    sub r0, r7, #1
    and r0, r0, #SCRIPT_RING-1
    ldr r1, =RT_RING
    add r1, r4, r1
    add r1, r1, r0, lsl #4
    ldr r0, [r1]
    cmp r0, #EV_KNOB
    bne ring_append
    ldr r0, [r1, #4]
    ldr r2, [r5, #4]
    cmp r0, r2
    bne ring_append
    ldr r0, [r5, #8]
    str r0, [r1, #8]
    b ring_posted
ring_append:
    sub r0, r7, r8
    cmp r0, #SCRIPT_RING
    bhs ring_full
    and r0, r7, #SCRIPT_RING-1
    ldr r1, =RT_RING
    add r1, r4, r1
    add r1, r1, r0, lsl #4
    ldmia r5, {r0, r2, r3, r12}
    stmia r1, {r0, r2, r3, r12}
    add r7, r7, #1
    str r7, [r4, #RT_RING_HEAD]
ring_posted:
    mov r0, #1
    b ring_post_return
ring_full:
    ldr r0, [r4, #RT_OVERFLOW]
    add r0, r0, #1
    str r0, [r4, #RT_OVERFLOW]
    mov r0, #0
ring_post_return:
    .word 0xE12FF006 ; msr cpsr_cxsf, r6
    pop {r4-r8, pc}
.pool

; r0 runtime, r1 output record -> r0 copied; tail is released last.
script_ring_take:
    push {r4-r8, lr}
    mov r4, r0
    mov r5, r1
    .word 0xE10F6000 ; mrs r6, cpsr
    orr r7, r6, #0x80
    .word 0xE121F007 ; msr cpsr_c, r7
    ldr r7, [r4, #RT_RING_TAIL]
    ldr r8, [r4, #RT_RING_HEAD]
    cmp r7, r8
    beq ring_empty
    and r0, r7, #SCRIPT_RING-1
    ldr r1, =RT_RING
    add r1, r4, r1
    add r1, r1, r0, lsl #4
    ldmia r1, {r0, r2, r3, r12}
    stmia r5, {r0, r2, r3, r12}
    add r7, r7, #1
    str r7, [r4, #RT_RING_TAIL]
    mov r0, #1
    b ring_take_return
ring_empty:
    mov r0, #0
ring_take_return:
    .word 0xE12FF006 ; msr cpsr_cxsf, r6
    pop {r4-r8, pc}
.pool

script_frame_hook:
    push {r0-r12, lr}
    .word 0xE10FC000 ; mrs r12, cpsr
    push {r12, lr}
    ldr r0, =HOOK_RUNTIME
    bl script_frame_run
    pop {r12, lr}
    .word 0xE12FF00C ; msr cpsr_cxsf, r12
    pop {r0-r12, lr}
    ldr r0, =0xC0083710
    ldr r0, [r0]
    ldr pc, =0xC0083700
.pool
script_frame_wrapper_end:

script_frame_run:
    push {r4-r11, lr}
    sub sp, sp, #4
    mov r4, r0
    bl nr_frame
    bl bootmenu_frame
    bl migrate_frame
    mov r7, #0
    mov r8, #ERR_OK
    ldr r1, [r4, #RT_ARMED]
    cmp r1, #1
    bne frame_return
script_frame_guard_end:
    ldr r1, =PANEL
    ldr r1, [r1]
    cmp r1, #0
    beq frame_return
    cmn r1, #1
    beq frame_return
    ldr r1, [r1, #0x18]
    tst r1, #0x2000
    bne frame_return
    ldr r1, [r4, #RT_FRAMES]
    add r1, r1, #1
    str r1, [r4, #RT_FRAMES]
    ldr r1, [r4, #RT_READY]
    cmp r1, #1
    beq frame_gate_open
    ldr r1, =SCREEN_MANAGER
    ldr r1, [r1]
    cmp r1, #0
    beq frame_return
    cmn r1, #1
    beq frame_return
    ldr r1, [r1, #0x2c]
    cmp r1, #1
    bne frame_return
    str r1, [r4, #RT_READY]
frame_gate_open:
    bl menu_card_watch           ; only past the first main screen: the start phase reads the card at menu_arm_load
    bl poweroff_frame            ; the user's power-off animation from the card into RAM (script_poweroff.s)
    bl tube_tick                 ; the TUBE block to the DSP when it changed (script_menu.s)
    bl ifx_quiet_tick
    bl menu_ask_frame            ; the question of a card put in after the start
    bl rs_frame                  ; RESAMPLING on the blue (script_resample.s)
    bl blechy_follow
    bl shortcut_tick
    bl remote_tick
    bl script_press_key_tick
    bl load_meter_frame          ; LOAD METER: the reading and the digits (script_load_meter.s)
    bl idle_frame                ; IDLE POWER SAVE: the stage, the light and the LEDs (script_idle.s)
    bl glide_frame               ; BPM GLIDE: GLIDE CHAIN and GLIDE SWITCH (script_glide.s)
    bl battery_frame             ; BATTERY %: the percent next to the load meter (script_battery.s)
    bl declick_frame             ; DECLICK: the moved points of a sample (script_sample_edit.s)
    bl se_frame                  ; SAMPLE EDIT's pages of the BLECH menu: "saved" goes after 2 s (script_sample_edit.s)
    bl cut_frame                 ; CUT and CUT BY: a part chosen on the panel redraws the page (script_cut.s)
    bl preview_frame             ; IMPORT SAMPLE: the preview's slot, binding and pad colours (script_preview.s)
    bl paint_frame               ; DRAW WAVE: the wave, the SHIFT LED and the picture (script_paint_osc.s)
    bl nr_status_frame           ; NATIVE RECORDING: the blinking dot while a recording runs
    bl player_frame              ; PLAY WAV: the time and the rest in the view of the player (player.s)
    ldr r1, =APP_STATE
    ldr r1, [r1]
    cmp r1, #0
    beq frame_app_ok
    ldr r2, [r1, #SCRIPT_ENTRY_BLOB]
    ldr r3, =HOOK_POOL
    cmp r2, r3
    blo frame_app_ok
    ldr r1, =SCREEN_MANAGER
    ldr r1, [r1]
    cmp r1, #0
    beq frame_app_close
    cmn r1, #1
    beq frame_app_close
    ldr r1, [r1, #0x2c]
    cmp r1, #1
    beq frame_app_main
    ldr r1, =APP_STATE
    ldr r2, [r1, #SCRIPT_APPS_GRACE]
    cmp r2, #0
    beq frame_app_close
    sub r2, r2, #1
    str r2, [r1, #SCRIPT_APPS_GRACE]
    b frame_app_ok
frame_app_main:
    ldr r1, =APP_STATE
    mov r2, #0
    str r2, [r1, #SCRIPT_APPS_GRACE]
    b frame_app_ok
frame_app_close:
    bl script_app_close
frame_app_ok:
    mov r1, #0
    str r1, [r4, #RT_PAUSED]
    ldr r2, =CARD_CLOCK
    str r1, [r2]
    ldr r2, =WRITE_CLOCK
    str r1, [r2]
    mov r1, #1
    str r1, [r4, #RT_FRAME_ACTIVE]
    ldr r1, =SCRIPT_TIMER_ADDRESS
    ldr r1, [r1]
    str r1, [r4, #RT_FRAME_START]
    mov r0, r4
    bl script_led_begin_frame
    mov r0, r4
    bl script_events_poll
    mov r0, r4
    mov r1, #TIMER_KIND_MS
    bl script_timers_poll
    ldr r6, [r4, #RT_CURSOR_PHASE]
    cmp r6, #SCRIPT_PHASE_IDLE
    bne frame_loop
    mov r6, #SCRIPT_PHASE_READY
    str r6, [r4, #RT_CURSOR_PHASE]
    ldr r5, [r4, #RT_HEAD]
    str r5, [r4, #RT_CURSOR_ENTRY]
frame_loop:
    ldr r5, [r4, #RT_CURSOR_ENTRY]
    cmp r5, #0
    beq frame_phase_done
    ldr r1, [r5, #SCRIPT_ENTRY_STATE]
    cmp r1, #SCRIPT_STATE_ARMED
    beq frame_armed
    cmp r1, #SCRIPT_STATE_DISABLED
    bne frame_next_entry
    cmp r6, #SCRIPT_PHASE_READY
    bne frame_next_entry
    ldr r1, [r5, #SCRIPT_ENTRY_READY_SENT]
    cmp r1, #0
    bne frame_next_entry
    mov r1, #1
    str r1, [r5, #SCRIPT_ENTRY_READY_SENT]
    mov r0, r4
    mov r1, r5
    bl script_display_fault
    b frame_next_entry
frame_armed:
    ldr r1, [r5, #SCRIPT_ENTRY_READY_SENT]
    cmp r6, #SCRIPT_PHASE_READY
    beq frame_ready_candidate
    cmp r1, #1
    bne frame_next_entry
    ldr r2, [r4, #RT_CURSOR_EVENT]
    cmp r2, #EV_OPEN
    cmpne r2, #EV_CLOSE
    beq frame_app_event
    cmp r2, #EV_TIMER
    beq frame_timer_event
    cmp r2, #EV_FRAME
    bne frame_candidate
    mov r0, r5
    bl script_app_closed
    cmp r0, #0
    bne frame_next_entry
    b frame_candidate
frame_app_event:
    ldr r1, [r4, #RT_CURSOR_ARGS]
    cmp r1, r5
    bne frame_next_entry
    b frame_candidate
frame_timer_event:
    ldr r1, [r4, #RT_CURSOR_ARGS+8]
    cmp r1, r5
    bne frame_next_entry
    b frame_candidate
frame_ready_candidate:
    cmp r1, #0
    bne frame_next_entry
frame_candidate:
    ldr r1, =SCRIPT_TIMER_ADDRESS
    ldr r1, [r1]
    ldr r2, [r4, #RT_FRAME_START]
    cmp r1, r2
    sub r1, r1, r2
    ldrlo r2, =SCRIPT_TIMER_PERIOD
    addlo r1, r1, r2
    ldr r2, [r4, #RT_MAXTICKS]
    cmp r1, r2
    bhi frame_pause
    cmp r6, #SCRIPT_PHASE_READY
    bne frame_dispatch
    mov r1, #1
    str r1, [r5, #SCRIPT_ENTRY_READY_SENT]
    mov r1, #EV_READY
    str r1, [r4, #RT_CURSOR_EVENT]
    mov r1, #0
    str r1, [r4, #RT_CURSOR_ARGS]
    str r1, [r4, #RT_CURSOR_ARGS+4]
    str r1, [r4, #RT_CURSOR_ARGS+8]
frame_dispatch:
    ldr r1, [r5, #SCRIPT_ENTRY_NEXT]
    str r1, [r4, #RT_CURSOR_ENTRY]
    mov r0, r4
    mov r1, r5
    ldr r2, [r4, #RT_CURSOR_EVENT]
    add r3, r4, #RT_CURSOR_ARGS
    ldr r12, =VM_SCRIPT_RUN_EVENT
    blx r12
    cmp r8, #ERR_OK
    moveq r8, r0
    cmp r0, #ERR_OK
    beq frame_dispatched
    mov r0, r4
    mov r1, r5
    bl script_display_fault
frame_dispatched:
    ldr r1, [r4, #RT_HANDLED]
    add r7, r7, r1
    ldr r1, =SCRIPT_TIMER_ADDRESS
    ldr r1, [r1]
    ldr r2, [r4, #RT_FRAME_START]
    cmp r1, r2
    sub r1, r1, r2
    ldrlo r2, =SCRIPT_TIMER_PERIOD
    addlo r1, r1, r2
    ldr r2, [r4, #RT_MAXTICKS]
    cmp r1, r2
    bhi frame_pause
    b frame_loop
frame_next_entry:
    ldr r5, [r5, #SCRIPT_ENTRY_NEXT]
    str r5, [r4, #RT_CURSOR_ENTRY]
    b frame_loop
frame_phase_done:
    cmp r6, #SCRIPT_PHASE_READY
    beq frame_start_queue
    cmp r6, #SCRIPT_PHASE_QUEUED
    beq frame_queue
    mov r6, #SCRIPT_PHASE_IDLE
    str r6, [r4, #RT_CURSOR_PHASE]
    b frame_finish
frame_start_queue:
    mov r6, #SCRIPT_PHASE_QUEUED
    str r6, [r4, #RT_CURSOR_PHASE]
    ldr r1, [r4, #RT_RING_HEAD]
    str r1, [r4, #RT_CURSOR_RING_END]
frame_queue:
    ldr r1, [r4, #RT_RING_TAIL]
    ldr r2, [r4, #RT_CURSOR_RING_END]
    cmp r1, r2
    beq frame_start_frame
    mov r0, r4
    add r1, r4, #RT_CURSOR_EVENT
    bl script_ring_take
    ldr r5, [r4, #RT_HEAD]
    str r5, [r4, #RT_CURSOR_ENTRY]
    b frame_loop
frame_start_frame:
    mov r6, #SCRIPT_PHASE_FRAME
    str r6, [r4, #RT_CURSOR_PHASE]
    mov r1, #EV_FRAME
    str r1, [r4, #RT_CURSOR_EVENT]
    mov r1, #0
    str r1, [r4, #RT_CURSOR_ARGS]
    str r1, [r4, #RT_CURSOR_ARGS+4]
    str r1, [r4, #RT_CURSOR_ARGS+8]
    ldr r5, [r4, #RT_HEAD]
    str r5, [r4, #RT_CURSOR_ENTRY]
    b frame_loop
frame_pause:
    mov r1, #1
    str r1, [r4, #RT_PAUSED]
frame_finish:
    mov r0, r4
    bl script_clock_update
    mov r0, r4
    bl script_led_hold_guard
    mov r0, r4
    mov r1, #0
    bl holds_sync
    mov r0, r4
    bl script_touch_lock_guard
    mov r0, r4
    bl script_sim_input_guard
    mov r0, r4
    bl script_popup_frame
    mov r0, r4
    bl egg_frame

    mov r0, r4
    bl script_display_blit
    bl display_calibrate
    bl transfer_frame            ; TRANSFER: a file comes over USB, the box over everything else (script_transfer.s)
    mov r0, r4
    bl script_store_flush
    mov r0, r4
    bl script_data_flush
    mov r0, r4
    bl objects_write_flush
    bl script_seq_flush
    ldr r1, [r4, #RT_PAUSED]
    cmp r1, #0
    bne frame_no_led_flush
    mov r0, r4
    bl script_led_flush
frame_no_led_flush:
    mov r1, #0
    str r1, [r4, #RT_FRAME_ACTIVE]
frame_return:
    mov r0, r7
    mov r1, r8
    add sp, sp, #4
    pop {r4-r11, pc}
.pool
script_frame_return_end:


nr_frame:
    push {r4, lr}
    bl nr_reader_frame
    bl nr_view_frame
    bl nr_ui_ack
    bl nr_play_inject_frame
    bl nr_transport_frame
    bl nr_busy
    cmp r0, #0
    beq nr_frame_idle
    bl testmode_keep_awake
    bl nr_close_capture_app
    b nr_frame_done
nr_frame_idle:
    bl nr_card_flush
nr_frame_done:
    pop {r4, pc}
.pool
; The PLAY the setup took (nr_input in recording_ui.s and recording_ui_synth.s) goes to the firmware once the setup closed, as a press of our own
; (korg.pressKey's path, the release follows a frame later); the firmware then plays the pattern instead of sampling.
nr_play_inject_frame:
    ldr r1, =NATIVE_RECORDING
    ldrb r0, [r1, #NR_PLAY_INJECT]
    cmp r0, #NR_PLAY_PENDING
    bxne lr
    ldr r0, [r1, #NR_SETUP]
    cmp r0, #0
    bxne lr
    push {r4, lr}
    mov r0, #2
    strb r0, [r1, #NR_PLAY_INJECT]
    bl script_press_key_glue
    pop {r4, pc}
.pool
; A take started by PLAY (NR_PLAY_BOUND) runs with the transport: once the transport ran (1 play, 2 pause, 3 and 4 with REC,
; the firmware's word, measured in the emulator), its stop (0) stops the take. Pause and REC on or off during the take keep it,
; so REC stays the firmware's pattern recording. A take that ended by itself (error, REC in the setup) unbinds.
nr_transport_frame:
    ldr r1, =NATIVE_RECORDING
    ldrb r0, [r1, #NR_PLAY_BOUND]
    cmp r0, #NR_PLAY_WAIT
    cmpne r0, #NR_PLAY_RUN
    bxne lr
    push {r4, lr}
    mov r4, r0
    bl nr_busy
    cmp r0, #0
    beq nr_transport_unbind
    ldr r0, =HW_TRANSPORT
    ldr r0, [r0]
    cmp r0, #0
    beq nr_transport_stopped
    cmp r0, #4
    bhi nr_transport_done
    mov r0, #NR_PLAY_RUN
    ldr r1, =NATIVE_RECORDING
    strb r0, [r1, #NR_PLAY_BOUND]
    b nr_transport_done
nr_transport_stopped:
    cmp r4, #NR_PLAY_RUN
    bne nr_transport_done
    mov r0, #0
    bl nr_post
nr_transport_unbind:
    mov r0, #0
    ldr r1, =NATIVE_RECORDING
    strb r0, [r1, #NR_PLAY_BOUND]
nr_transport_done:
    pop {r4, pc}
.pool

; Preserves API arguments; NE means the recording worker still owns card resources.
nr_card_busy:
    push {r0-r3, r4, lr}
    bl nr_busy
    cmp r0, #0
    pop {r0-r3, r4, lr}
    bx lr

; Manual card actions leave their arguments and RAM state intact while busy.
nr_card_action:
    push {lr}
    bl nr_card_busy
    pushne {r0, r1}
    ldrne r1, =MENU_STATE
    movne r0, #M_STATUS_CARD_BUSY
    strne r0, [r1, #M_STATUS]
    popne {r0, r1}
    pop {pc}
.pool
; NATIVE RECORDING: a blinking dot on the main screen's top row while a recording runs, so it shows outside the RECORD view
; (page 0, columns 78 to 82, rows 2 to 6, in the columns 75 to 83 that are free on the main screen on all three builds,
; docs/messungen/2026-11-16-batterie-prozent.md). Columns that hold exactly the dot are ours, so no flag is kept: when the
; recording ends it is cleared there. Only changed bytes are written and marked. Keeps r4 to r11.
.equ NR_DOT_COL, 78
nr_status_frame:
    push {r4-r6, lr}
    bl load_meter_shown
    cmp r0, #0
    beq nr_status_out
    bl nr_busy
    mov r4, r0
    ldr r5, =nr_dot
    ldr r6, =MG_VRAM+NR_DOT_COL
    mov r2, #1
    mov r3, #0
nr_status_cmp:
    ldrb r0, [r6, r3]
    bic r0, r0, #1
    ldrb r1, [r5, r3]
    cmp r0, r1
    movne r2, #0
    add r3, r3, #1
    cmp r3, #5
    blo nr_status_cmp
    cmp r4, #0
    beq nr_status_off
    ldr r0, =LM_OS_TICKS
    ldr r0, [r0]
    tst r0, #512
    bne nr_status_off
    cmp r2, #1
    beq nr_status_out
    b nr_status_put
nr_status_off:
    cmp r2, #1
    bne nr_status_out
    add r5, r5, #8
nr_status_put:
    mov r3, #0
nr_status_col:
    ldrb r0, [r6, r3]
    and r0, r0, #1
    ldrb r1, [r5, r3]
    orr r0, r0, r1
    strb r0, [r6, r3]
    add r3, r3, #1
    cmp r3, #5
    blo nr_status_col
    mov r0, #NR_DOT_COL
    mov r1, #0
    mov r2, #NR_DOT_COL+4
    mov r3, #7
    ldr r12, =MG_MARK
    blx r12
nr_status_out:
    pop {r4-r6, pc}
.pool
.align 2
nr_dot:                          ; the dot, then five blank columns
    .byte 0x38, 0x7C, 0x7C, 0x7C, 0x38, 0, 0, 0
    .byte 0, 0, 0, 0, 0, 0, 0, 0
.align 2
nr_frame_end:
