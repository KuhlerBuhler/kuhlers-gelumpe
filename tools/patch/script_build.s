; Build Mode (docs/hintergrund/build-mode.md): an empty workspace outside the 250 patterns in which a sound is made layer by
; layer by resampling. The red firmwares only; script_build_none.s stands in on the blue. The words are in
; tools/patch/build_mode.py:WORDS. The input task counts the keys it takes (build_input), the UI task does everything else once
; per frame (build_frame; takes, the history and saving are in script_build_take.s), and what touches the sample memory is an order to the card task (tools/patch/build_orders.py).

; -> r0 = BLD_ACTIVE while Build Mode is open (1 to 4), 5 when it is closed and its memory not given back yet, else 0.
; Changes r0 and the flags only.
bld_state:
    ldr r0, =BLD
    ldr r0, [r0, #BLD_ACTIVE]
    sub r0, r0, #1
    cmp r0, #3
    addls r0, r0, #1
    bxls lr
    ldr r0, =BLD
    ldr r0, [r0, #BLD_LOW]
    cmn r0, #1
    moveq r0, #0
    movne r0, #5
    bx lr
bld_state_end:

; -> r0 = 1 and Z set when the set has Build Mode, the sample swap and the pattern switch, else r0 = 0 and Z clear.
; Changes r0 and the flags only.
bld_present:
    push {r1, lr}
    ldr r0, =BLD_MAGIC_AT
    ldr r0, [r0]
    ldr r1, =BLD_MAGIC
    cmp r0, r1
    bne bld_present_no
    ldr r0, =BLD_SWAP_MARK
    ldr r0, [r0]
    cmn r0, #1
    ldrne r0, =BLD_SWITCH_MARK
    ldrne r0, [r0]
    cmnne r0, #1
    beq bld_present_no
    mov r0, #1
    cmp r0, #1
    pop {r1, pc}
bld_present_no:
    mov r0, #0
    cmp r0, #1
    pop {r1, pc}
.pool
bld_present_end:

; ------------------------------------------------------------- the input task
.equ BLD_K_PLAY, 0x02
.equ BLD_K_LEFT, 0x08
.equ BLD_K_MENU, 0x09
.equ BLD_K_SHIFT, 0x0A
.equ BLD_K_RIGHT, 0x0C
.equ BLD_K_EXIT, 0x0D
.equ BLD_K_WRITE, 0x0E
.equ BLD_K_REC, 0x00
.equ BLD_K_STOP, 0x01
.equ BLD_K_BAR, 0x1C
.equ KEYS_EXIT, 0               ; the counters of EVIN and EVSEEN, in the order build_frame takes them
.equ KEYS_STOP, 1
.equ KEYS_MENU, 2
.equ KEYS_WRITE, 3
.equ KEYS_BACK, 4               ; SHIFT + EDIT left
.equ KEYS_LEFT, 5
.equ KEYS_RIGHT, 6
.equ KEYS_PLAY, 7
.equ PG_STEPS, 1
.equ PG_LOOP, 2
.equ PG_FINE, 3
.equ PG_CHANNELS, 4
.equ PG_NORMALIZE, 5
.equ PG_SILENCE, 6
.equ PG_FADE, 7
.equ PG_KORG, 8                 ; from here on the firmware's own pages (bld_ring)
.equ PR_LEAVE, 1
.equ PR_CONTINUE, 2
.equ PR_NAME, 3
.equ PR_CLEAR, 4
.equ PR_PRESET, 5               ; the name of a preset; from here on script_build_preset.s
.equ PR_REPLACE, 6
.equ PR_PRELOAD, 7

; -> r0 the screen's number, r1 the window over it (0 none); r0 = 0 before there is a manager. Changes r0 and r1 only.
bld_screen:
    ldr r0, =SCREEN_MANAGER
    ldr r0, [r0]
    mov r1, #0
    cmp r0, #0
    bxeq lr
    cmn r0, #1
    moveq r0, #0
    bxeq lr
    ldr r1, [r0, #0x24]
    ldr r0, [r0, #0x2c]
    bx lr

; r0 the panel message -> r0 = 1 when Build Mode takes it. Input task. Counts what it takes; the UI task acts on the counters.
build_input:
    ldr r1, =BLD
    ldr r2, [r1, #BLD_ACTIVE]
    sub r2, r2, #1
    cmp r2, #3
    bls build_input_open
    ldrb r2, [r1, #BLD_WSTEP]
    cmp r2, #0xFF
    moveq r0, #0
    bxeq lr
build_input_open:
    push {r4-r8, lr}
    mov r4, r0
    ldr r5, =BLD
    ldrb r0, [r4, #0x13]
    cmp r0, #PK_MARK
    bne bin_panel
    ldrb r0, [r5, #BLD_PRESS]   ; the EXIT Build Mode presses itself goes to the firmware
    cmp r0, #1
    ldrbeq r0, [r4, #0x0c]
    cmpeq r0, #0
    ldrbeq r0, [r4, #0x0d]
    cmpeq r0, #BLD_K_EXIT
    beq bin_pass
    b bin_type
bin_panel:
    mov r0, r4
    bl remap_input
bin_type:
    bl bld_screen
    mov r6, r0
    mov r7, r1
    ldrb r8, [r5, #BLD_PROMPT]
    ldrb r0, [r4, #0x0c]
    cmp r0, #0
    beq bin_key
    cmp r0, #1
    beq bin_wheel
    cmp r0, #4
    beq bin_pad
bin_pass:
    mov r0, #0
    pop {r4-r8, pc}
bin_take:
    mov r0, #1
    pop {r4-r8, pc}

bin_key:
    ldrb r2, [r4, #0x0d]
    ldrb r3, [r4, #0x0e]
    cmp r2, #34
    bhs bin_pass
    add r12, r5, #BLD_KEYS      ; a bit per key whose press was taken: its release is taken as well
    cmp r2, #32
    addhs r12, r12, #4
    and r1, r2, #31
    mov r0, #1
    mov r1, r0, lsl r1
    ldr r0, [r12]
    cmp r3, #0
    bne bin_press
    cmp r2, #BLD_K_SHIFT
    strbeq r3, [r5, #BLD_SHIFT]
    tst r0, r1
    beq bin_pass
    bic r0, r0, r1
    str r0, [r12]
    b bin_take
bin_press:
    push {r0, r1, r12}
    bl bin_rule                 ; r2 the key, r6 screen, r7 window, r8 prompt -> r0 1 to take it
    mov r2, r0
    pop {r0, r1, r12}
    cmp r2, #0
    bicne r0, r0, r1
    orrne r0, r0, r1
    str r0, [r12]
    mov r0, r2
    pop {r4-r8, pc}

bin_rule:
    cmp r2, #BLD_K_SHIFT
    bne bru_not_shift
    mov r0, #1
    strb r0, [r5, #BLD_SHIFT]
    mov r0, #0
    bx lr
bru_not_shift:
    ldrb r3, [r5, #BLD_SHIFT]
    ldrb r0, [r5, #BLD_WSTEP]   ; something runs over several frames: only EXIT and STOP count
    cmp r0, #0xFF
    beq bru_idle
    cmp r2, #BLD_K_EXIT
    moveq r0, #KEYS_EXIT
    beq bru_count
    cmp r2, #BLD_K_STOP
    moveq r0, #KEYS_STOP
    beq bru_count
    b bru_take
bru_idle:
    ldr r0, =APP_STATE
    ldr r0, [r0, #SCRIPT_APPS_OPEN]
    add r0, r0, #1              ; FF before the runtime is set up
    cmp r0, #1
    bls bru_no_app
    cmp r8, #0
    beq bru_app
bru_no_app:
    cmp r7, #0                  ; a window of the firmware (IFX TYPE, a knob's) keeps its keys, but WRITE never saves a pattern
    beq bru_no_window
    cmp r8, #0
    bne bru_no_window
    cmp r2, #BLD_K_WRITE
    bne bru_pass
    b bru_take
bru_no_window:
    cmp r2, #BLD_K_EXIT
    moveq r0, #KEYS_EXIT
    beq bru_count
    cmp r2, #BLD_K_WRITE
    bne bru_menu
    ldr r0, [r5, #BLD_KEYS]     ; EXIT + WRITE saves a pattern elsewhere: here the WRITE must not answer the question EXIT opened
    tst r0, #0x2000             ; 1 << BLD_K_EXIT
    cmpeq r3, #0
    bne bru_take
    mov r0, #KEYS_WRITE
    b bru_count
; An app from the page PLUGINS is open: it gets the keys. EXIT closes it, SHIFT + REC stays off, and MENU and WRITE never reach the
; firmware (script_key_pass).
bru_app:
    cmp r2, #BLD_K_EXIT
    bne bru_app_key
    push {lr}
    bl script_app_close
    pop {lr}
    b bru_take
bru_app_key:
    cmp r2, #BLD_K_REC
    bne bru_pass
    cmp r3, #0
    beq bru_pass
    b bru_take
bru_menu:
    cmp r2, #BLD_K_MENU
    bne bru_modal
    cmp r8, #0
    cmpeq r6, #1
    bne bru_menu_other
bru_menu_count:
    mov r0, #KEYS_MENU
    b bru_count
bru_menu_other:
    cmp r8, #0
    bne bru_menu_count
    b bru_pass
bru_modal:
    cmp r8, #PR_LEAVE
    cmpne r8, #PR_CLEAR
    cmpne r8, #PR_REPLACE
    cmpne r8, #PR_PRELOAD
    beq bru_take
    cmp r8, #0                  ; behind STEP EDIT and PART UTILITY the arrows turn the firmware's own pages
    bne bru_arrows
    cmp r6, #20
    cmpne r6, #22
    bne bru_arrows
    cmp r2, #BLD_K_LEFT
    cmpne r2, #BLD_K_RIGHT
    beq bru_pass
bru_arrows:
    cmp r2, #BLD_K_LEFT
    bne bru_right
    cmp r3, #0
    moveq r0, #KEYS_LEFT
    movne r0, #KEYS_BACK
    b bru_count
bru_right:
    cmp r2, #BLD_K_RIGHT
    bne bru_stop
    cmp r3, #0
    bne bru_take
    mov r0, #KEYS_RIGHT
    b bru_count
bru_stop:
    cmp r2, #BLD_K_STOP
    moveq r0, #KEYS_STOP
    beq bru_count_pass
    cmp r8, #0                  ; on a question the pads play the result, the step's pattern is put aside (bld_hear)
    beq bru_play
    cmp r2, #BLD_K_PLAY
    cmpne r2, #BLD_K_REC
    beq bru_take
bru_play:
    cmp r2, #BLD_K_PLAY
    moveq r0, #KEYS_PLAY
    beq bru_count_pass
    cmp r2, #BLD_K_REC
    bne bru_bar
    cmp r3, #0
    beq bru_pass
    b bru_take
bru_bar:
    sub r1, r2, #BLD_K_BAR
    cmp r1, #3
    bhi bru_pass
    cmp r8, #0
    cmpeq r6, #1
    bne bru_pass
    ldrb r0, [r5, #BLD_PAGE]
    cmp r0, #PG_STEPS
    cmpne r0, #PG_LOOP
    bne bru_pass
    add r1, r1, #BLD_BARIN
    b bru_count_at
bru_count:
    add r1, r0, #BLD_EVIN
bru_count_at:
    ldrb r0, [r5, r1]
    add r0, r0, #1
    strb r0, [r5, r1]
bru_take:
    mov r0, #1
    bx lr
bru_count_pass:
    add r1, r0, #BLD_EVIN
    ldrb r0, [r5, r1]
    add r0, r0, #1
    strb r0, [r5, r1]
bru_pass:
    mov r0, #0
    bx lr

bin_wheel:
    ldrb r0, [r4, #0x0d]
    cmp r0, #0
    bne bin_pass                ; a knob
    cmp r8, #0
    bne bin_wheel_take
    cmp r6, #1
    bne bin_pass
    cmp r7, #0
    bne bin_pass
    bl bld_app
    cmp r0, #0
    bne bin_pass                ; the app's, and never the firmware's (bld_app_mask)
bin_wheel_take:
    ldrsb r0, [r4, #0x0f]
    ldr r1, [r5, #BLD_WHEELIN]
    add r1, r1, r0
    str r1, [r5, #BLD_WHEELIN]
    b bin_take

bin_pad:
    ldrb r2, [r4, #0x0d]
    cmp r2, #15
    bhi bin_pass
    mov r0, #1
    mov r1, r0, lsl r2
    ldr r3, [r5, #BLD_PADS]     ; a bit per pad whose press was taken
    ldrb r0, [r4, #0x10]
    cmp r0, #0
    bne bin_pad_press
    tst r3, r1
    beq bin_pass
    bic r3, r3, r1
    str r3, [r5, #BLD_PADS]
    b bin_take
bin_pad_press:
    ldrb r0, [r5, #BLD_SHIFT]
    cmp r0, #0
    beq bin_pad_plain
    cmp r8, #0                  ; SHIFT + pad jumps to a page of the firmware: LENGTH (2) and METRONOME (16) are not in the ring
    cmpeq r2, #1
    beq bin_pad_drop
    cmp r8, #0
    bne bin_pad_drop
    cmp r2, #15
    bne bin_pass
bin_pad_drop:
    orr r3, r3, r1
    str r3, [r5, #BLD_PADS]
    b bin_take
bin_pad_plain:
    cmp r8, #0
    cmpeq r7, #0
    bne bin_pass
    cmp r6, #1
    bne bin_pass
    ldr r0, [r5, #BLD_ACTIVE]
    cmp r0, #1
    ldrbeq r0, [r5, #BLD_WSTEP]
    cmpeq r0, #0xFF
    bne bin_pass
    ldrb r0, [r5, #BLD_PAGE]
    cmp r0, #PG_STEPS
    cmpne r0, #PG_LOOP
    bne bin_pass
    orr r3, r3, r1
    str r3, [r5, #BLD_PADS]
    add r2, r2, #BLD_PADIN
    ldrb r0, [r5, r2]
    add r0, r0, #1
    strb r0, [r5, r2]
    b bin_take
.pool

; r1 the kinds of input an open app keeps from the firmware: with Build Mode open the dial as well, which changes the pattern
; while no window of the firmware is open. Clobbers r0.
bld_app_mask:
    ldr r0, =BLD
    ldr r0, [r0, #BLD_ACTIVE]
    sub r0, r0, #1
    cmp r0, #3
    bxhi lr
    push {r1, lr}
    bl bld_screen
    cmp r1, #0
    pop {r1, lr}
    orreq r1, r1, #2
    bx lr

; -> r0 the app that is open, 0 none. Changes r0 and the flags only.
bld_app:
    ldr r0, =APP_STATE
    ldr r0, [r0, #SCRIPT_APPS_OPEN]
    cmn r0, #1
    moveq r0, #0
    bx lr
.pool
build_input_end:

; ------------------------------------------------------------- the UI task
; Once per frame, UI task, before the plugins' part of the frame.
build_frame:
    ldr r0, =BLD
    ldr r1, [r0, #BLD_ACTIVE]
    ldr r2, [r0, #BLD_LOW]
    and r1, r1, r2
    ldrsb r2, [r0, #BLD_WSTEP]
    and r1, r1, r2
    cmn r1, #1
    bne build_frame_open
    ldrb r1, [r0, #BLD_NOTE]    ; closed, nothing left to give back: only a note may still stand
    sub r1, r1, #1
    cmp r1, #0xFE
    bxhs lr
build_frame_open:
    push {r4-r11, lr}
    ldr r10, =BLD
    bl bld_order_tick
    ldrb r0, [r10, #BLD_WSTEP]
    cmp r0, #0xFF
    beq bf_idle
    cmp r0, #ST_COUNT
    bhs bf_show
    ldr r1, =bld_step_table
    ldr r12, [r1, r0, lsl #2]
    blx r12
    b bf_show
bf_idle:
    bl bld_state
    cmp r0, #5
    beq bf_reclaim
    cmp r0, #0
    beq bf_show
    bl bld_lost_order
    bl bld_events
bf_show:
    bl bld_hear
    bl bld_show
    pop {r4-r11, pc}

; The surface is closed and the lease still out: it goes back once the last order has ended.
bf_reclaim:
    ldrb r0, [r10, #BLD_ORDER]
    sub r0, r0, #1
    cmp r0, #7
    bhi bf_give_back
    ldrb r0, [r10, #BLD_RESULT]
    cmp r0, #1
    cmpne r0, #2
    bleq bld_close_order
    b bf_show
bf_give_back:
    ldr r0, =BLD_SWAP
    ldr r0, [r0, #SW_TSTATE]
    add r0, r0, #1
    cmp r0, #2
    bhi bf_show
    mov r0, #0
    strb r0, [r10, #BLD_CANCEL]
    mov r0, #7
    bl bld_post
    b bf_show
.pool
build_frame_end:

; ---- the orders
; r0 the order, OSLOT and OENTRY set before -> posted. Clobbers r0 to r3.
bld_post:
    mov r1, #0
    str r1, [r10, #BLD_ODONE]
    strh r1, [r10, #BLD_OWAIT]
    str r1, [r10, #BLD_LASTDONE]
    strb r1, [r10, #BLD_TRIES]
    str r1, [r10, #BLD_OSUM]
    strb r1, [r10, #BLD_OPHASE]
    strb r1, [r10, #BLD_RESULT]
    ldrb r1, [r10, #BLD_OSEQ]
    add r1, r1, #1
    strb r1, [r10, #BLD_OSEQ]
    strb r0, [r10, #BLD_ORDER]
    bx lr

; Takes the open order away: the card task publishes a result only for the order it still finds. Keeps all but r0 to r2.
bld_close_order:
    .word 0xE10F2000            ; mrs r2, cpsr
    orr r1, r2, #0x80
    .word 0xE121F001            ; msr cpsr_c, r1
    mov r1, #0
    strb r1, [r10, #BLD_ORDER]
    strb r1, [r10, #BLD_RESULT]
    .word 0xE121F002            ; msr cpsr_c, r2
    bx lr

; -> r0 the result of the open order (it is closed then), 0 while it runs. Clobbers r0 to r2.
bld_result:
    push {r4, lr}
    ldrb r4, [r10, #BLD_RESULT]
    cmp r4, #0
    blne bld_close_order
    mov r0, r4
    pop {r4, pc}

; An order is open: it needs the swap's step in the card task, which the swap itself asks for only while it is on. An order
; that makes no progress for ten seconds, saving for thirty, is given up.
bld_order_tick:
    push {r4, lr}
    ldrb r0, [r10, #BLD_ORDER]
    sub r1, r0, #1
    cmp r1, #7
    bhi bot_done
    ldrb r1, [r10, #BLD_RESULT]
    cmp r1, #0
    bne bot_done
    ldr r4, =BLD_SWAP
    ldr r1, [r4, #SW_MODE]
    cmp r1, #1
    beq bot_on
    ldr r1, [r4, #SW_POSTED]
    cmp r1, #1
    subhi r1, r1, #1
    strhi r1, [r4, #SW_POSTED]
    bhi bot_count
    mov r1, #50
    str r1, [r4, #SW_POSTED]
    mov r0, #0x7E
    mov r1, #0
    mov r2, #0
    ldr r12, =BLD_POST_COMMAND
    blx r12
    b bot_count
bot_on:
    cmp r0, #2                  ; installing and unloading wait while a window of the firmware is open
    cmpne r0, #5
    bne bot_count
    bl bld_screen
    cmp r1, #0
    bne bot_done
bot_count:
    ldr r0, [r10, #BLD_ODONE]
    ldr r1, [r10, #BLD_LASTDONE]
    str r0, [r10, #BLD_LASTDONE]
    cmp r0, r1
    ldrh r2, [r10, #BLD_OWAIT]
    add r2, r2, #1
    movne r2, #0
    strh r2, [r10, #BLD_OWAIT]
    ldrb r1, [r10, #BLD_ORDER]
    cmp r1, #4
    moveq r0, #752
    movne r0, #250
    cmp r2, r0
    blo bot_done
    ldr r0, [r10, #BLD_ACTIVE]
    cmn r0, #1
    beq bot_closed
    ldrb r0, [r10, #BLD_WSTEP]
    cmp r0, #0xFF               ; given up before, bld_lost_order waits for it
    cmpne r0, #ST_ABORT
    beq bot_done
    sub r0, r0, #ST_LEAVE
    cmp r0, #ST_LEAVE_RETURN-ST_LEAVE
    bls bot_leaving
    mov r0, r1
    bl bld_abort
    b bot_done
bot_leaving:                    ; the pattern from before is back already: the lease follows in bf_reclaim
    mov r0, #1
    strb r0, [r10, #BLD_CANCEL]
    bl bld_surface_closed
    b bot_done
bot_closed:                     ; on the way in, or only the lease is still out: there is no pattern to bring back
    ldrb r0, [r10, #BLD_WSTEP]
    cmp r0, #ST_LEASE
    bne bot_done
    mov r0, #1
    strb r0, [r10, #BLD_CANCEL]
    mov r0, #NT_LOCKED
    bl bld_refuse
bot_done:
    pop {r4, pc}

; ---- what runs over several frames: WSTEP is the index of the routine a frame calls. Each keeps r10 only.
.equ ST_CHECK, 0
.equ ST_QUIET, 1
.equ ST_LEASE, 2
.equ ST_EMPTY, 3
.equ ST_LEAVE, 4
.equ ST_LEAVE_STOPPED, 5
.equ ST_LEAVE_DELETE, 6
.equ ST_LEAVE_RETURN, 7
.equ ST_ABORT, 8
.equ ST_PUT, 9                 ; from here on script_build_take.s
.equ ST_PUT_DELETED, 10
.equ ST_PUT_INSTALLED, 11
.equ ST_TAKE, 12
.equ ST_TAKE_ROOM, 13
.equ ST_TAKE_RUNS, 14
.equ ST_TAKE_READ, 15
.equ ST_TAKE_WINDOW, 16
.equ ST_TAKE_CLOSE, 17
.equ ST_TAKE_LOST, 18
.equ ST_SCAN, 19
.equ ST_SHAPE, 20
.equ ST_TAKEN, 21
.equ ST_DROPPED, 22
.equ ST_CLEAR, 23
.equ ST_SHOWN, 24
.equ ST_CHAIN, 25
.equ ST_CHAIN_LOADED, 26
.equ ST_CHAIN_PLACE, 27
.equ ST_CHAIN_MOVED, 28
.equ ST_CHAIN_PLACED, 29
.equ ST_CHAIN_END, 30
.equ ST_CHAIN_DONE, 31
.equ ST_NAME, 32
.equ ST_NAME_SLOT, 33
.equ ST_SAVE, 34
.equ ST_SAVE_ROOM, 35
.equ ST_SAVE_INSTALLED, 36
.equ ST_SAVE_WRITTEN, 37
.equ ST_SAVE_UNDONE, 38
.equ ST_SAVE_BACK, 39
.equ ST_SAMPLES, 40
.equ ST_PRESAVE, 41              ; script_build_preset.s
.equ ST_PRELOAD, 42
.align 4
bld_step_table:
    .word bld_st_check, bld_st_quiet, bld_st_lease, bld_st_empty
    .word bld_st_leave, bld_st_leave_stopped, bld_st_leave_delete, bld_st_leave_return
    .word bld_st_abort
    .word bld_st_put, bld_st_put_deleted, bld_st_put_installed, bld_st_take
    .word bld_st_take_room, bld_st_take_runs, bld_st_take_read, bld_st_take_window
    .word bld_st_take_close, bld_st_take_lost, bld_st_scan, bld_st_shape
    .word bld_st_taken, bld_st_dropped, bld_st_clear, bld_st_shown
    .word bld_st_chain, bld_st_chain_loaded, bld_st_chain_place, bld_st_chain_moved
    .word bld_st_chain_placed, bld_st_chain_end, bld_st_chain_done, bld_st_name
    .word bld_st_name_slot, bld_st_save, bld_st_save_room, bld_st_save_installed
    .word bld_st_save_written, bld_st_save_undone, bld_st_save_back
    .word bld_st_samples, bld_st_presave, bld_st_preload
.equ ST_COUNT, 43

; r0 = the next step; its wait counter starts at 0. Clobbers r1.
bld_go:
    strb r0, [r10, #BLD_WSTEP]
    mov r1, #0
    strh r1, [r10, #BLD_WAITED]
    bx lr

; r0 = a note (bld_note_table): it stands for two seconds over every screen. Clobbers r1.
bld_note:
    strb r0, [r10, #BLD_NOTE]
    mov r1, #0
    strb r1, [r10, #BLD_WHY]
    mov r1, #50
    strb r1, [r10, #BLD_NOTEWAIT]
    bx lr

; From the page BUILD MODE of FEATURES. Clobbers r0 to r3.
bld_enter:
    push {r10, lr}
    ldr r10, =BLD
    bl bld_state
    cmp r0, #0
    ldrbeq r0, [r10, #BLD_WSTEP]
    cmpeq r0, #0xFF
    moveq r0, #ST_CHECK
    bleq bld_go
    ldr r0, [r10, #BLD_LOW]
    cmn r0, #1
    movne r0, #NT_RESTART
    blne bld_note
    pop {r10, pc}

; r0 = why the way in ended.
bld_refuse:
    push {lr}
    bl bld_note
    mov r0, #0
    strb r0, [r10, #BLD_BUSY]
    mov r0, #0xFF
    bl bld_go
    pop {pc}

bld_st_check:
    push {lr}
    ldrb r0, [r10, #BLD_ORDER]  ; one that was called off on an earlier way in
    sub r0, r0, #1
    cmp r0, #7
    bhi bsc_free
    bl bld_result
    cmp r0, #0
    moveq r0, #NT_LOCKED
    beq bsc_refuse
bsc_free:
    ldr r0, =SD_INPUT
    ldr r0, [r0]
    tst r0, #2
    movne r0, #NT_CARD
    bne bsc_refuse
    ldr r1, =BLD_SWAP
    ldr r0, [r1, #SW_MODE]
    cmp r0, #1
    movne r0, #NT_LOCKED
    bne bsc_refuse
    ldr r0, [r1, #SW_TSTATE]
    cmp r0, #0
    cmnne r0, #1
    beq bsc_go
    cmp r0, #1
    movne r0, #NT_LOCKED
    bne bsc_refuse
    ldrh r0, [r10, #BLD_WAITED]
    add r0, r0, #1
    strh r0, [r10, #BLD_WAITED]
    cmp r0, #25
    poplo {pc}
    mov r0, #NT_LOCKED
bsc_refuse:
    bl bld_refuse
    pop {pc}
bsc_go:
    mov r0, #1
    strb r0, [r10, #BLD_BUSY]
    mov r0, #0
    strb r0, [r10, #BLD_CANCEL]
    mov r0, #ST_QUIET
    bl bld_go
    pop {pc}

; BUSY keeps the swap from picking a new job; the one that runs ends first.
bld_st_quiet:
    push {lr}
    ldr r1, =BLD_SWAP
    ldr r0, [r1, #SW_J_STATE]
    cmp r0, #1
    beq bsq_wait
    bl bld_forget_keys
    mov r0, #0
    strb r0, [r10, #BLD_SHIFT]
    str r0, [r10, #BLD_KEYS]
    str r0, [r10, #BLD_KEYS+4]
    str r0, [r10, #BLD_PADS]
    mov r0, #6
    bl bld_post
    mov r0, #ST_LEASE
    bl bld_go
    pop {pc}
bsq_wait:
    ldrh r0, [r10, #BLD_WAITED]
    add r0, r0, #1
    strh r0, [r10, #BLD_WAITED]
    cmp r0, #250
    movhs r0, #NT_LOCKED
    blhs bld_refuse
    pop {pc}

bld_st_lease:
    push {r4-r7, lr}
    ldrb r0, [r10, #BLD_RESULT]
    cmp r0, #0
    beq bsl_out
    cmp r0, #1
    beq bsl_have
    bl bld_close_order
    mov r0, #NT_LOCKED
    bl bld_refuse
    b bsl_out
bsl_have:
    mov r0, #1                  ; open before the order is closed: a closed surface gives the lease back
    str r0, [r10, #BLD_ACTIVE]
    bl bld_close_order
    ldr r1, =SC_PATPTR
    ldr r1, [r1]
    add r1, r1, #4
    ldr r0, =BLD_HEAD
    bl bld_copy_pattern
    mov r0, #0
    ldr r1, =bld_zero_at_entry
bsl_zero:
    ldrb r2, [r1], #1
    cmp r2, #0xFF
    strbne r0, [r10, r2]
    bne bsl_zero
    ldr r1, =MENU_STATE
    strb r0, [r1, #SC_EXIT]
    strb r0, [r1, #SC_SAVE]
    strb r0, [r1, #SC_RESET]
    strh r0, [r10, #BLD_COUNT]
    str r0, [r10, #BLD_DRAWKEY]
    str r0, [r10, #BLD_LEDKEY]
    mvn r0, #0
    str r0, [r10, #BLD_LOOP]
    strb r0, [r10, #BLD_METRO]
    strb r0, [r10, #BLD_RRFROM]
    strb r0, [r10, #BLD_STOPWAIT]
    strb r0, [r10, #BLD_CONFIRM]
    mov r0, #4
    strb r0, [r10, #BLD_SEL]
    mov r0, #2                  ; mono, normalized, silence kept
    strb r0, [r10, #BLD_SET]
    mov r0, #10
    strb r0, [r10, #BLD_FADE]
    ldr r0, [r10, #BLD_WHEELIN]
    str r0, [r10, #BLD_WHEELSEEN]
    mov r1, #0
bsl_seen:
    add r2, r10, r1
    ldr r0, [r2, #BLD_PADIN]
    str r0, [r2, #BLD_PADSEEN]
    add r1, r1, #4
    cmp r1, #16
    blo bsl_seen
    ldr r0, [r10, #BLD_BARIN]
    str r0, [r10, #BLD_BARSEEN]
    ldr r0, =BLD_ROWS
    str r0, [r10, #BLD_TABLE]
    mov r0, #1
    ldr r1, =BLD_ROWS-BLD_PATTERN_BYTES
    bl bld_open_step
    ldr r0, =BLD_ROWS-BLD_PATTERN_BYTES
    bl bld_blank_pattern
    ldr r0, =BLD_ROWS-BLD_PATTERN_BYTES
    bl bld_load_live
    ldr r0, =SC_PATPTR
    ldr r0, [r0]
    mov r1, #3                  ; four bars
    mov r2, #1
    ldr r12, =BLD_SET_LENGTH
    blx r12
    bl bld_keep_live            ; the length is no edit of the step
    bl bld_preset_reset
    mov r0, #0
    bl bld_page_go
    mov r0, #0
    str r0, [r10, #BLD_OENTRY]
    mov r0, #5
    bl bld_post
    mov r0, #ST_EMPTY
    bl bld_go
bsl_out:
    pop {r4-r7, pc}
bld_zero_at_entry:
    .byte BLD_HASBASE, BLD_PAGE, BLD_PROMPT, BLD_PREVIEW, BLD_FLAGS, BLD_NOTE, BLD_AFTERLOAD, BLD_BLINK, BLD_BAR
    .byte BLD_REST, BLD_LEDON, BLD_PRESS, BLD_INW, BLD_VERDICT, 0xFF
.align 4
.pool

bld_st_empty:
    push {lr}
    bl bld_result
    cmp r0, #0
    popeq {pc}
    mov r0, #0                  ; what stays loaded only narrows the room for the take
    strb r0, [r10, #BLD_BUSY]
    mov r0, #0xFF
    bl bld_go
    pop {pc}

; ---- the way out. The pattern that was open before comes back as it was; the sequencer stops first.
bld_st_leave:
    push {lr}
    mov r0, #1
    strb r0, [r10, #BLD_BUSY]
    mov r0, #0
    strb r0, [r10, #BLD_PROMPT]
    strb r0, [r10, #BLD_PREVIEW]
    bl bld_stop_transport
    mov r0, #ST_LEAVE_STOPPED
    bl bld_go
    pop {pc}

; The firmware's stop, when the sequencer runs or a take is on. Clobbers r0 to r3 and r12.
bld_stop_transport:
    push {r4, lr}
    ldr r4, =HW_TRANSPORT
    ldr r0, [r4]
    cmp r0, #0
    popeq {r4, pc}
    ldr r12, =BLD_TRANSPORT
    blx r12
    ldr r12, =BLD_STOP
    blx r12
    pop {r4, pc}

bld_st_leave_stopped:
    push {lr}
    ldr r0, =HW_TRANSPORT
    ldr r0, [r0]
    cmp r0, #0
    beq bls_stopped
    ldrh r0, [r10, #BLD_WAITED]
    add r0, r0, #1
    strh r0, [r10, #BLD_WAITED]
    cmp r0, #25
    poplo {pc}
bls_stopped:
    ldr r1, =BLD_SWAP
    ldr r0, [r1, #SW_J_STATE]
    cmp r0, #1
    bne bls_quiet
    mov r0, #250
    bl bld_waited
    poplo {pc}
bls_quiet:
    ldrb r0, [r10, #BLD_LEDON]
    cmp r0, #1
    bleq bld_leds_give_back
    ldr r0, =BLD_HEAD
    bl bld_load_live
    mov r0, #0
    bl bld_page_go
    ldrb r0, [r10, #BLD_CANCEL]
    cmp r0, #1
    popeq {lr}
    beq bld_surface_closed
    ldrh r0, [r10, #BLD_SLOT_W]
    strh r0, [r10, #BLD_OSLOT]
    mov r0, #3
    bl bld_post
    mov r0, #ST_LEAVE_DELETE
    bl bld_go
    pop {pc}

bld_st_leave_delete:
    push {lr}
    bl bld_result
    cmp r0, #0
    popeq {pc}
    mov r0, #7
    bl bld_post
    mov r0, #ST_LEAVE_RETURN
    bl bld_go
    pop {pc}

bld_st_leave_return:
    push {lr}
    bl bld_result
    cmp r0, #0
    popeq {pc}
    bl bld_surface_closed
    pop {pc}

; The surface is gone. Whatever still holds the lease keeps it until bf_reclaim gives it back.
bld_surface_closed:
    push {lr}
    mvn r0, #0
    str r0, [r10, #BLD_ACTIVE]
    mov r1, #0
    strb r1, [r10, #BLD_PROMPT]
    strb r1, [r10, #BLD_PAGE]
    strb r1, [r10, #BLD_BUSY]
    bl bld_go
    bl bld_redraw
    pop {pc}

; r0 = WHY: gives up what runs, never the pattern or the steps. The open order is called off, then the keys work again.
; Clobbers r0 to r3 and r12.
bld_abort:
    push {lr}
    strb r0, [r10, #BLD_WHY]
    bl bld_hear_end
    mov r0, #1
    strb r0, [r10, #BLD_CANCEL]
    strb r0, [r10, #BLD_BUSY]
    mov r0, #0
    strb r0, [r10, #BLD_PROMPT]
    bl bld_stop_transport
    mov r0, #ST_ABORT
    bl bld_go
    pop {pc}

; While the firmware's sampling window is open its own pattern is the live one: the window goes first, however long it takes.
; An order without an answer stays open with CANCEL set: bld_lost_order takes it back once it has ended, and until then no
; other order is posted, because the old one may still write into the lease.
bld_st_abort:
    push {r4, lr}
    ldr r0, =HW_TRANSPORT
    ldr r0, [r0]
    cmp r0, #0
    bne bsa_window
    bl bld_screen
    cmp r1, #0
    beq bsa_order
bsa_window:
    mov r0, #250
    bl bld_waited
    bhs bsa_locked
    and r1, r1, #31
    cmp r1, #5
    popne {r4, pc}
    ldr r0, =BLD_SWAP
    ldr r0, [r0, #SW_TSTATE]
    cmp r0, #1                  ; the card task is inside a transfer: the DSP is not free for the window's end
    popeq {r4, pc}
    bl bld_screen
    cmp r1, #0
    bleq bld_stop_transport
    popeq {r4, pc}
    bl bld_free_dsp_end
    bl bld_press_exit
    pop {r4, pc}
bsa_locked:
    mov r0, #NT_LOCKED
    bl bld_note
    mov r0, #ST_ABORT
    pop {r4, lr}
    b bld_go
bsa_order:
    strb r1, [r10, #BLD_PRESS]
    ldrb r0, [r10, #BLD_ORDER]
    sub r0, r0, #1
    cmp r0, #7
    bhi bsa_quiet
    ldrb r0, [r10, #BLD_RESULT]
    cmp r0, #0
    beq bsa_keep
    bl bld_close_order
bsa_quiet:
    mov r0, #0
    strb r0, [r10, #BLD_CANCEL]
bsa_keep:
    mov r0, #0xFF
    strb r0, [r10, #BLD_INW]
    ldr r4, [r10, #BLD_ACTIVE]
    cmp r4, #1
    beq bsa_keys
    cmp r4, #3
    bne bsa_take
    strb r0, [r10, #BLD_RRFROM] ; the chain: every step is in its row, and the one it was asked for is live again
    ldrb r0, [r10, #BLD_RRTO]
    strh r0, [r10, #BLD_STEP]
    bl bld_show_step
    bl bld_mark_input
    mov r4, #1
    b bsa_keys
bsa_take:                       ; a take that is in its row already is asked about, another one leaves the step open
    ldrh r0, [r10, #BLD_STEP]
    bl bld_row
    ldr r0, [r0, #ROW_ENTRY]
    cmp r0, #0
    moveq r4, #1
    movne r4, #4
bsa_keys:
    str r4, [r10, #BLD_ACTIVE]
    mov r0, #0
    strb r0, [r10, #BLD_AFTERLOAD]
    strb r0, [r10, #BLD_PREVIEW]
    bl bld_forget_keys
    ldrb r2, [r10, #BLD_WHY]
    mov r0, #NT_FAILED
    bl bld_note
    strb r2, [r10, #BLD_WHY]
    bl bld_idle
    cmp r4, #4
    pop {r4, lr}
    bxne lr
    push {lr}
    b bld_ask_continue

; Once per frame while the keys work: an order given up earlier has ended. Clobbers r0 to r2.
bld_lost_order:
    ldrb r0, [r10, #BLD_CANCEL]
    cmp r0, #1
    bxne lr
    ldrb r0, [r10, #BLD_RESULT]
    cmp r0, #0
    bxeq lr
    mov r0, #0
    strb r0, [r10, #BLD_CANCEL]
    b bld_close_order
.pool

; ---- patterns and steps
; r0 to, r1 from: one pattern. Clobbers r0 to r3 and r12.
bld_copy_pattern:
    mov r2, #BLD_PATTERN_BYTES
bcp_next:
    ldr r3, [r1], #4
    ldr r12, [r1], #4
    str r3, [r0], #4
    str r12, [r0], #4
    subs r2, r2, #8
    bne bcp_next
    bx lr

; r0 a pattern -> it is the live one, with every part's sound at the voices and its lights on the panel. Clobbers r0 to r3 and r12.
bld_load_live:
    push {r4, r5, lr}
    mov r1, r0
    ldr r5, =SC_PATPTR
    ldr r5, [r5]
    add r0, r5, #4
    bl bld_copy_pattern
    mov r0, r5
    add r1, r5, #4
    mov r2, #1
    ldr r12, =SC_LOAD
    blx r12
    mov r4, #0
bll_part:
    mov r0, r4
    bl bld_part_apply
    add r4, r4, #1
    cmp r4, #16
    blo bll_part
    ldr r0, =SC_LEDMGR
    ldr r0, [r0]
    cmp r0, #0
    ldrne r12, =BLD_PATTERN_LIGHTS
    blxne r12
    pop {r4, r5, lr}

; The main screen keeps a copy of the pattern's name and takes a new one only on this message, which the firmware sends on STOP.
; Clobbers r0 to r3 and r12.
bld_name_changed:
    push {lr}
    ldr r12, =SC_PLAYER
    blx r12
    ldr r1, =0x7FFE
    ldr r12, =BLD_NOTIFY
    blx r12
    pop {lr}
    b bld_redraw

; r0 a part: its sound and its knob values go to the sound engine. Keeps r4 to r11.
bld_part_apply:
    push {r4, lr}
    mov r4, r0
    ldr r12, =SC_PART_OBJ
    blx r12
    ldr r12, =SC_PART_SOUND
    blx r12
    mov r0, r4
    bl sc_push_values
    pop {r4, pc}

; r0 a step -> r0 its row in the table. Clobbers r1.
bld_row:
    ldrb r1, [r10, #BLD_HASBASE]
    add r0, r0, r1
    sub r0, r0, #1
    ldr r1, =BLD_ROWS
    add r0, r1, r0, lsl #6
    bx lr

; r0 a step, r1 where its pattern goes: an empty row with the options as they stand, and the step is the open one.
bld_open_step:
    push {r4, r5, lr}
    mov r4, r0
    mov r5, r1
    strh r4, [r10, #BLD_STEP]
    strh r4, [r10, #BLD_LIVESTEP]
    bl bld_row
    mov r1, #0
    mov r2, #0
bos_clear:
    str r1, [r0, r2]
    add r2, r2, #4
    cmp r2, #BLD_ROW_BYTES
    blo bos_clear
    str r5, [r0, #ROW_PATTERN]
    bl bld_keep_options
    pop {r4, r5, pc}

; r0 a row: the options go into it. Clobbers r1.
bld_keep_options:
    ldrb r1, [r10, #BLD_SEL]
    strb r1, [r0, #ROW_SEL]
    ldrb r1, [r10, #BLD_SET]
    strb r1, [r0, #ROW_SET]
    ldrb r1, [r10, #BLD_FADE]
    strb r1, [r0, #ROW_FADE]
    ldr r1, [r10, #BLD_LOOP]
    str r1, [r0, #ROW_LOOP]
    bx lr

; The live pattern goes back into the row it came from. Clobbers r0 to r3 and r12.
bld_keep_live:
    push {lr}
    ldrh r0, [r10, #BLD_LIVESTEP]
    bl bld_row
    ldr r0, [r0, #ROW_PATTERN]
    ldr r1, =SC_PATPTR
    ldr r1, [r1]
    add r1, r1, #4
    bl bld_copy_pattern
    pop {pc}
.equ ROW_ENTRY, 0
.equ ROW_PCM, 4
.equ ROW_PATTERN, 8
.equ ROW_SEL, 12
.equ ROW_SET, 13
.equ ROW_FADE, 14
.equ ROW_LOOP, 16
.equ ROW_FLAGS, 20
.equ ROW_START, 24
.equ ROW_END, 28
.equ ROW_LOOP_AT, 32
.equ ROW_ROOM, 36
.pool

; ---- the ring of pages
; The firmware's pages of the ring, screen and page: page 8 of Build Mode and up.
bld_ring:
    .byte 3, 0, 3, 1, 3, 2, 3, 4, 3, 5, 3, 6, 3, 7, 3, 8, 3, 9, 3, 10, 3, 11, 3, 12
    .byte 7, 0, 7, 1, 7, 2, 7, 3, 7, 4, 7, 5, 7, 6, 7, 7
    .byte 19, 0, 21, 0          ; STEP EDIT and PART UTILITY; ENTER opens the screens behind them, 20 and 22
bld_ring_end:
.equ PG_COPY, 30                ; behind them the tools, on the main screen again (script_build_preset.s)
.equ PG_PRESAVE, 31
.equ PG_PRELOAD, 32
.equ PG_APPS, 33
.equ PG_COUNT, 34
.align 4

; r0 the page of Build Mode to show. Clobbers r0 to r3 and r12.
bld_page_go:
    push {r4, lr}
    strb r0, [r10, #BLD_PAGE]
    mov r1, #6                  ; the firmware changes the screen in a later frame (bld_page_sync)
    strb r1, [r10, #BLD_SWITCHING]
    cmp r0, #PG_COPY
    movhs r0, #0
    subs r1, r0, #PG_KORG
    movlo r0, #1
    movlo r1, #0
    ldrhs r2, =bld_ring
    addhs r2, r2, r1, lsl #1
    ldrbhs r0, [r2]
    ldrbhs r1, [r2, #1]
    bl bld_switch_screen
    ldrb r0, [r10, #BLD_PAGE]
    cmp r0, #PG_PRELOAD
    bleq bld_preset_list
    pop {r4, pc}

; r0 screen, r1 page. SWITCH_SCREEN does nothing when the screen is already the one asked for, and so does the receiver of its
; message. Another page of the same menu goes behind the first check and names another menu as the one shown for the second.
; The menus take their page from the object that remembers it, not from the message.
; Clobbers r0 to r3 and r12.
bld_switch_screen:
    push {r4-r6, lr}
    sub sp, sp, #24
    mov r4, r0
    mov r5, r1
    cmp r4, #3
    ldreq r12, =BLD_PATTERN_PAGES
    ldreq r6, =BLD_PATTERN_PAGE
    beq bss_page
    cmp r4, #7
    bne bss_switch
    ldr r12, =BLD_PART_PAGES
    ldr r6, =BLD_PART_PAGE
bss_page:
    blx r12
    mov r1, r5
    blx r6
bss_switch:
    ldr r6, =SCREEN_MANAGER
    ldr r6, [r6]
    ldr r2, [r6, #0x2c]
    mov r0, r4
    mov r1, r5
    cmp r2, r4
    beq bss_same
    ldr r12, =SWITCH_SCREEN
    blx r12
    b bss_done
bss_same:
    cmp r4, #1
    beq bss_done
    cmp r4, #3
    movne r0, #3
    moveq r0, #7
    str r0, [r6, #0x2c]
    mov r0, #1
    strb r0, [r6, #0x28]
    mov r0, sp
    mov r1, #8
    mov r2, r4
    mov r3, r5
    ldr r12, =BLD_UI_MESSAGE
    blx r12
    mov r0, sp
    ldr r12, =BLD_UI_POST
    blx r12
bss_done:
    add sp, sp, #24
    pop {r4-r6, pc}

; SHIFT + pad and the firmware's own keys open its menus without Build Mode: PAGE follows the screen. Clobbers r0 to r3.
bld_page_sync:
    push {r4, lr}
    ldrb r0, [r10, #BLD_SWITCHING]
    cmp r0, #0
    subne r0, r0, #1
    strbne r0, [r10, #BLD_SWITCHING]
    popne {r4, pc}
    bl bld_screen
    ldrb r2, [r10, #BLD_PAGE]
    cmp r0, #1
    bne bps_menu
    cmp r2, #PG_COPY
    pophs {r4, pc}
    cmp r2, #PG_KORG
    movhs r2, #0
    strbhs r2, [r10, #BLD_PAGE]
    pop {r4, pc}
bps_menu:
    sub r1, r0, #19             ; 19 to 22 show no page of their own: 20 and 22 belong to the title before them
    cmp r1, #3
    andls r1, r1, #2
    addls r0, r1, #19
    movls r1, #0
    bls bps_known
    ldr r1, =SCREEN_MANAGER
    ldr r1, [r1]
    ldr r1, [r1, #0x20]
    cmp r1, #0
    popeq {r4, pc}
    ldr r1, [r1, #0x2c]
bps_known:
    ldr r3, =bld_ring
    mov r2, #PG_KORG
bps_find:
    ldrb r12, [r3], #1
    ldrb r4, [r3], #1
    cmp r12, r0
    cmpeq r4, r1
    strbeq r2, [r10, #BLD_PAGE]
    popeq {r4, pc}
    add r2, r2, #1
    cmp r2, #PG_COPY
    blo bps_find
    pop {r4, pc}
.pool

; ---- what the counted keys do, one kind per frame, in this order: EXIT, STOP, MENU, WRITE, the arrows, PLAY, the dial, pads, bars
bld_events:
    push {r4-r6, lr}
    bl bld_page_sync
    bl bld_preview_tick
    bl bld_browse_tick
    mov r4, #0
bev_key:
    add r5, r10, r4
    ldrb r0, [r5, #BLD_EVIN]
    ldrb r1, [r5, #BLD_EVSEEN]
    cmp r0, r1
    bne bev_key_hit
    add r4, r4, #1
    cmp r4, #8
    blo bev_key
    ldr r0, [r10, #BLD_WHEELIN]
    ldr r1, [r10, #BLD_WHEELSEEN]
    str r0, [r10, #BLD_WHEELSEEN]
    subs r0, r0, r1
    beq bev_pads
    bl bld_on_wheel
    b bev_out
bev_pads:
    mov r4, #0
bev_pad:
    add r5, r10, r4
    ldrb r0, [r5, #BLD_PADIN]
    ldrb r1, [r5, #BLD_PADSEEN]
    cmp r0, r1
    strbne r0, [r5, #BLD_PADSEEN]
    movne r0, r4
    bne bev_pad_hit
    add r4, r4, #1
    cmp r4, #16
    blo bev_pad
    mov r4, #0
bev_bar:
    add r5, r10, r4
    ldrb r0, [r5, #BLD_BARIN]
    ldrb r1, [r5, #BLD_BARSEEN]
    cmp r0, r1
    strbne r0, [r5, #BLD_BARSEEN]
    strbne r4, [r10, #BLD_BAR]
    add r4, r4, #1
    cmp r4, #4
    blo bev_bar
bev_out:
    pop {r4-r6, pc}
bev_pad_hit:
    bl bld_on_pad
    b bev_out
bev_key_hit:
    strb r0, [r5, #BLD_EVSEEN]
    ldrb r0, [r10, #BLD_CANCEL]
    cmp r0, #1
    beq bev_lost
bev_key_run:
    cmp r4, #KEYS_BACK            ; every other key means the step that is shown
    blne bld_settle_step
    ldrb r5, [r10, #BLD_PROMPT]
    ldr r1, =bld_key_table
    ldr r12, [r1, r4, lsl #2]
    blx r12
    b bev_out
bev_lost:                       ; an order is still out: what would post another one waits, leaving does not
    ldrb r0, [r10, #BLD_PROMPT]
    cmp r0, #PR_LEAVE
    beq bev_key_run
    cmp r0, #0
    bne bev_wait
    cmp r4, #KEYS_MENU
    cmpne r4, #KEYS_WRITE
    bne bev_key_run
bev_wait:
    mov r0, #NT_LOCKED
    bl bld_note
    b bev_out
.align 4
bld_key_table:
    .word bld_on_exit, bld_on_stop, bld_on_menu, bld_on_write, bld_on_back, bld_on_left, bld_on_right, bld_on_play
.pool

; Each of these: r5 the open question (PROMPT), 0 none. They keep r10 only.
bld_on_exit:
    push {lr}
    cmp r5, #0
    bne box_answer
    ldrb r0, [r10, #BLD_PAGE]
    cmp r0, #0
    beq box_ask
    mov r0, #0
    bl bld_page_go
    pop {pc}
box_ask:
    bl bld_screen
    cmp r0, #1
    moveq r0, #PR_LEAVE
    popeq {lr}
    beq bld_ask
    mov r0, #0                  ; a page of the firmware that is not in the ring
    bl bld_page_go
    pop {pc}
box_answer:
    cmp r5, #PR_LEAVE
    moveq r0, #0
    strbeq r0, [r10, #BLD_PROMPT]
    popeq {pc}
    bl bld_answer_exit
    pop {pc}

; r0 = a question to open. A key pressed before it stood there answers nothing. Clobbers r1, r2.
bld_ask:
    strb r0, [r10, #BLD_PROMPT]
bld_forget_keys:
    ldr r1, [r10, #BLD_EVIN]
    ldr r2, [r10, #BLD_EVIN+4]
    str r1, [r10, #BLD_EVSEEN]
    str r2, [r10, #BLD_EVSEEN+4]
    bx lr

bld_on_stop:
    mov r0, #0
    strb r0, [r10, #BLD_PREVIEW]
    bx lr

bld_on_menu:
    push {lr}
    cmp r5, #PR_LEAVE
    beq bom_leave
    cmp r5, #PR_CLEAR
    cmpne r5, #PR_REPLACE
    cmpne r5, #PR_PRELOAD
    beq bom_answer
    cmp r5, #0
    popne {pc}
    ldrb r0, [r10, #BLD_PAGE]
    cmp r0, #PG_COPY
    pop {lr}
    bhs bld_tool_menu
    b bld_load_shown_step
bom_answer:
    bl bld_answer_write
    pop {pc}
bom_leave:
    mov r0, #ST_LEAVE
    bl bld_go
    pop {pc}

bld_on_write:
    push {lr}
    cmp r5, #PR_LEAVE
    beq bom_leave
    cmp r5, #0
    bne bom_answer
    bl bld_record
    pop {pc}

bld_on_back:
    cmp r5, #0
    bxne lr
    mvn r0, #0
    b bld_browse

bld_on_left:
    mvn r0, #0
    b bld_arrow
bld_on_right:
    mov r0, #1
; r0 = -1 or 1: the page before or behind, round the ring; on the name page the cursor.
bld_arrow:
    cmp r5, #PR_NAME
    cmpne r5, #PR_PRESET
    beq bld_name_cursor
    cmp r5, #0
    bxne lr
    ldrb r1, [r10, #BLD_PAGE]
    adds r0, r1, r0
    movmi r0, #PG_COUNT-1
    cmp r0, #PG_COUNT
    movhs r0, #0
    b bld_page_go

; PLAY on STEPS, LOOP and LOOP FINE plays the selection once; everywhere else the pattern runs on as always.
bld_on_play:
    ldrb r0, [r10, #BLD_PAGE]
    sub r0, r0, #1
    cmp r0, #2
    bxhi lr
    cmp r5, #0
    bxne lr
    mov r0, #1
    strb r0, [r10, #BLD_PREVIEW]
    mvn r0, #0
    str r0, [r10, #BLD_PLAYED]
    bx lr

; r0 = the clicks of the dial.
bld_on_wheel:
    ldrb r5, [r10, #BLD_PROMPT]
    cmp r5, #PR_NAME
    cmpne r5, #PR_PRESET
    beq bld_name_wheel
    cmp r5, #PR_CONTINUE
    beq bow_choice
    cmp r5, #0
    bxne lr
    ldrb r1, [r10, #BLD_PAGE]
    cmp r1, #0
    beq bld_browse
    cmp r1, #PG_COPY
    bhs bld_tool_wheel
    cmp r1, #PG_KORG
    bxhs lr
    ldr r2, =bld_wheel_table-4
    ldr pc, [r2, r1, lsl #2]
bow_choice:
    cmp r0, #0
    movlt r0, #1                ; left: yes
    movge r0, #0
    strb r0, [r10, #BLD_CHOICE]
    bx lr
.align 4
bld_wheel_table:
    .word bld_wheel_steps, bld_wheel_loop, bld_wheel_fine, bld_wheel_channels, bld_wheel_normalize, bld_wheel_silence, bld_wheel_fade
.pool

bld_wheel_steps:
    ldrb r1, [r10, #BLD_SEL]
    add r0, r1, r0
; r0 = the number of steps asked for: at least 1, at most what the sample memory holds; the loop start stays inside; the
; sequencer plays the new selection once.
bld_select_steps:
    push {r4, r5, lr}
    mov r4, r0
    ldrb r5, [r10, #BLD_SEL]
    bl bld_steps_max
    cmp r4, r0
    movgt r4, r0
    cmp r4, #1
    movlt r4, #1
    strb r4, [r10, #BLD_SEL]
    bl bld_loop_inside
    cmp r4, r5
    blne bld_preview_start
    pop {r4, r5, pc}

; LOOP goes off when the selection ends before 1 ms of it is left. Clobbers r0 to r3 and r12.
bld_loop_inside:
    push {lr}
    ldr r0, [r10, #BLD_LOOP]
    cmn r0, #1
    popeq {pc}
    ldrb r0, [r10, #BLD_SEL]
    bl bld_frames
    ldr r1, [r10, #BLD_LOOP]
    add r1, r1, #48
    cmp r1, r0
    mvnhi r1, #0
    strhi r1, [r10, #BLD_LOOP]
    pop {pc}

; LOOP step by step: 0 off, 1 the first step.
bld_wheel_loop:
    push {r4, lr}
    mov r4, r0
    bl bld_loop_step
    adds r0, r0, r4
    movmi r0, #0
    ldrb r1, [r10, #BLD_SEL]
    sub r1, r1, #1
    cmp r0, r1
    movgt r0, r1
    bl bld_loop_at_step
    pop {r4, pc}

; r0 = 0 no loop, else the step the loop starts on. Clobbers r0 to r3 and r12.
bld_loop_at_step:
    push {lr}
    subs r0, r0, #1
    mvnmi r0, #0
    bmi bla_store
    bl bld_frames
    mov r1, #48                 ; whole milliseconds, as LOOP FINE counts
    bl bld_divide
    add r0, r0, r0, lsl #1
    mov r0, r0, lsl #4
bla_store:
    str r0, [r10, #BLD_LOOP]
    pop {pc}

; -> r0 the step the loop start lies in, 0 without a loop. Clobbers r0 to r3 and r12.
bld_loop_step:
    push {lr}
    ldr r0, [r10, #BLD_LOOP]
    cmn r0, #1
    moveq r0, #0
    popeq {pc}
    add r0, r0, #47             ; the start of a step is rounded down to a millisecond
    bl bld_steps_within
    add r0, r0, #1
    pop {pc}

bld_wheel_fine:
    push {r4, lr}
    ldr r4, [r10, #BLD_LOOP]
    cmn r4, #1
    popeq {r4, pc}
    add r0, r0, r0, lsl #1
    adds r4, r4, r0, lsl #4
    movmi r4, #0
    ldrb r0, [r10, #BLD_SEL]
    bl bld_frames
    mov r1, #48
    bl bld_divide
    sub r0, r0, #1
    add r0, r0, r0, lsl #1
    mov r0, r0, lsl #4
    cmp r4, r0
    movgt r4, r0
    cmp r4, #0
    movlt r4, #0
    str r4, [r10, #BLD_LOOP]
    pop {r4, pc}

bld_wheel_channels:
    mov r2, #1
    b bld_wheel_switch
bld_wheel_normalize:
    mov r2, #2
bld_wheel_switch:
    ldrb r1, [r10, #BLD_SET]
    eor r1, r1, r2
    strb r1, [r10, #BLD_SET]
    cmp r2, #1
    bxne lr
    push {lr}                   ; stereo needs twice the room
    ldrb r0, [r10, #BLD_SEL]
    bl bld_select_steps
    pop {pc}

bld_wheel_silence:
    ldrb r1, [r10, #BLD_SET]
    add r0, r0, r1, lsr #2
    cmp r0, #3
    movgt r0, #3
    cmp r0, #0
    movlt r0, #0
    and r1, r1, #3
    orr r1, r1, r0, lsl #2
    strb r1, [r10, #BLD_SET]
    bx lr

bld_wheel_fade:
    ldrb r1, [r10, #BLD_FADE]
    adds r0, r0, r1
    movmi r0, #0
    cmp r0, #100
    movgt r0, #100
    strb r0, [r10, #BLD_FADE]
    bx lr

; r0 = a pad on STEPS or LOOP.
bld_on_pad:
    push {r4, lr}
    ldrb r1, [r10, #BLD_BAR]
    add r4, r0, r1, lsl #4
    add r4, r4, #1
    ldrb r0, [r10, #BLD_PAGE]
    cmp r0, #PG_LOOP
    beq bpd_loop
    bl bld_steps_max            ; a blue pad chooses nothing
    cmp r4, r0
    pophi {r4, pc}
    mov r0, r4
    bl bld_select_steps
    pop {r4, pc}
bpd_loop:
    ldrb r0, [r10, #BLD_SEL]
    cmp r4, r0
    pophs {r4, pc}
    bl bld_loop_step
    cmp r0, r4
    moveq r0, #0
    movne r0, r4
    bl bld_loop_at_step
    pop {r4, pc}

; ---- lengths
; r0 / r1 -> r0, the rest in r1. Clobbers r2, r3.
bld_divide:
    mov r2, r0
    mov r3, #32
    mov r0, #0
    push {r4}
    mov r4, #0
bdv_bit:
    movs r2, r2, lsl #1
    adc r4, r4, r4
    mov r0, r0, lsl #1
    cmp r4, r1
    subhs r4, r4, r1
    addhs r0, r0, #1
    subs r3, r3, #1
    bne bdv_bit
    mov r1, r4
    pop {r4}
    bx lr

; r0 steps (0 to 64) -> r0 their length in frames at the pattern's tempo and beat, rounded down; r1 = 0 when that is exact.
; Clobbers r2, r3, r12.
bld_frames:
    push {r4, lr}
    mov r4, r0
    bl bld_outside_tempo
    mov r3, r0
    ldr r12, =SC_PATPTR
    ldr r12, [r12]
    add r12, r12, #4
    ldrb r1, [r12, #38]
    cmp r1, #4
    movhi r1, #0
    ldr r2, =BLD_BEATS
    ldrb r1, [r2, r1]
    cmp r1, #0
    moveq r1, #6
    mul r2, r4, r1
    ldr r0, =1200000
    mul r0, r2, r0
    movs r1, r3
    ldrheq r1, [r12, #34]
    cmp r1, #0
    moveq r1, #1200
    pop {r4, lr}
    b bld_divide

; -> r0 the tempo of an external clock in tenths of a BPM as its last pulse set it, 0 while the device's own clock counts.
; Clobbers r1 to r3 and r12.
bld_outside_tempo:
    push {lr}
    ldr r12, =BLD_CLOCK_MODE
    blx r12
    sub r0, r0, #2
    cmp r0, #2
    movhi r0, #0
    pophi {pc}
    ldr r1, =BLD_CLOCK_PERIOD
    ldr r1, [r1]
    movs r1, r1, lsr #12
    moveq r0, #0
    popeq {pc}
    ldr r0, =63578287           ; 260416666660 >> 12: tenths of a BPM times the period
    bl bld_divide
    pop {pc}
.pool

; r0 frames -> r0 the most steps (0 to 64) that are no longer. Clobbers r1 to r3 and r12.
bld_steps_within:
    push {r4-r6, lr}
    mov r4, r0
    mov r5, #0
    mov r6, #65
bsw_half:
    add r0, r5, r6
    mov r0, r0, lsr #1
    cmp r0, r5
    beq bsw_done
    push {r0}
    bl bld_frames
    cmp r0, r4
    pop {r0}
    movls r5, r0
    movhi r6, r0
    b bsw_half
bsw_done:
    pop {r4-r6, pc}

; -> r0 the most steps the free sample memory takes: a take is two frames longer than the selection, rounded up.
bld_steps_max:
    push {lr}
    ldr r12, =BLD_FREE_NATIVE
    blx r12
    ldrb r1, [r10, #BLD_SET]
    tst r1, #1
    moveq r0, r0, lsr #1
    movne r0, r0, lsr #2
    subs r0, r0, #3
    movmi r0, #0
    bl bld_steps_within
    pop {pc}

; ---- hearing the selection: the sequencer plays it once from the start. PREVIEW 2 waits for the stop, 1 plays, PLAYED is the
; time the sequencer was first seen running.
bld_preview_start:
    mov r0, #2
    strb r0, [r10, #BLD_PREVIEW]
    b bld_stop_transport

bld_preview_tick:
    push {r4, lr}
    ldrb r4, [r10, #BLD_PREVIEW]
    sub r0, r4, #1
    cmp r0, #1
    pophi {r4, pc}
    ldr r0, =HW_TRANSPORT
    ldr r0, [r0]
    cmp r4, #2
    beq bpt_start
    cmp r0, #1
    popne {r4, pc}
    ldr r0, =LM_OS_TICKS
    ldr r4, [r0]
    ldr r0, [r10, #BLD_PLAYED]
    cmn r0, #1
    streq r4, [r10, #BLD_PLAYED]
    popeq {r4, pc}
    sub r4, r4, r0
    ldrb r0, [r10, #BLD_SEL]
    bl bld_frames
    mov r1, #48
    bl bld_divide
    cmp r4, r0
    poplo {r4, pc}
    mov r0, #0
    strb r0, [r10, #BLD_PREVIEW]
    bl bld_stop_transport
    pop {r4, pc}
bpt_start:
    cmp r0, #0
    popne {r4, pc}
    mov r0, #1
    strb r0, [r10, #BLD_PREVIEW]
    mvn r0, #0
    str r0, [r10, #BLD_PLAYED]
    mov r4, #1
bpt_press:
    mov r0, #BLD_K_PLAY
    mov r1, r4
    ldr r12, =HW_PANEL_KEY
    blx r12
    subs r4, r4, #1
    bpl bpt_press
    pop {r4, pc}
.pool

; ------------------------------------------------------------- the display
.equ SHOW_OPTION, 0             ; what a picture of our own shows
.equ SHOW_NOTE, 1
.equ SHOW_QUESTION, 2
.equ SHOW_WORKING, 3
.equ SHOW_NAME, 4

; Once per frame, last. A picture of our own covers the whole screen and is composed only when something in it changed; on the
; firmware's screens Build Mode draws over one field.
bld_show:
    push {r4-r11, lr}
    sub sp, sp, #24
    bl bld_app
    cmp r0, #0
    beq bsh_no_app
    ldr r0, [r10, #BLD_ACTIVE]
    sub r0, r0, #1
    cmp r0, #3
    bls bsh_app
bsh_no_app:
    ldrb r0, [r10, #BLD_NOTE]
    sub r1, r0, #1
    cmp r1, #NT_LAST-1
    bhi bsh_no_note
    ldrb r1, [r10, #BLD_NOTEWAIT]
    subs r1, r1, #1
    strb r1, [r10, #BLD_NOTEWAIT]
    movne r11, #SHOW_NOTE
    bne bsh_own
    mov r0, #0
    strb r0, [r10, #BLD_NOTE]
bsh_no_note:
    ldr r0, [r10, #BLD_ACTIVE]
    sub r0, r0, #1
    cmp r0, #3
    bhi bsh_firmware
    ldrb r0, [r10, #BLD_WSTEP]
    cmp r0, #ST_NAME            ; the name and a free number are there within a frame or two
    cmpne r0, #ST_NAME_SLOT
    moveq r0, #0xFF
    cmp r0, #0xFF
    movne r11, #SHOW_WORKING
    bne bsh_own
    ldrb r0, [r10, #BLD_PROMPT]
    cmp r0, #PR_NAME
    cmpne r0, #PR_PRESET
    moveq r11, #SHOW_NAME
    beq bsh_own
    cmp r0, #0
    movne r11, #SHOW_QUESTION
    bne bsh_own
    bl bld_screen
    cmp r1, #0
    bne bsh_firmware
    cmp r0, #1
    bne bsh_firmware
    ldrb r0, [r10, #BLD_PAGE]
    cmp r0, #PG_COPY
    movhs r11, #SHOW_OPTION
    bhs bsh_own
    sub r0, r0, #1
    cmp r0, #PG_FADE-1
    movls r11, #SHOW_OPTION
    bls bsh_own
    b bsh_firmware
bsh_app:                        ; the picture belongs to the app; a question or a recording ends it
    ldrb r0, [r10, #BLD_WSTEP]
    ldrb r1, [r10, #BLD_PROMPT]
    cmp r0, #0xFF
    cmpeq r1, #0
    moveq r0, #0
    streq r0, [r10, #BLD_DRAWKEY]
    beq bsh_leds
    bl script_app_close
    b bsh_no_app
bsh_firmware:
    ldr r0, [r10, #BLD_DRAWKEY]
    cmp r0, #0
    beq bsh_over
    mov r0, #0                  ; our picture goes: the firmware draws its screen again
    str r0, [r10, #BLD_DRAWKEY]
    bl bld_redraw
    b bsh_leds
bsh_over:
    ldr r0, [r10, #BLD_ACTIVE]
    sub r0, r0, #1
    cmp r0, #3
    bls bsh_field
    b bsh_leds
bsh_field:
    bl bld_draw_field
    b bsh_leds
bsh_own:
    bl bld_draw_key
    ldr r1, [r10, #BLD_DRAWKEY]
    cmp r0, r1
    beq bsh_present
    str r0, [r10, #BLD_DRAWKEY]
    bl display_clear
    mov r8, sp
    bl bld_draw_head
    ldr r1, =bld_draw_table
    ldr r12, [r1, r11, lsl #2]
    blx r12
bsh_present:
    bl bld_send_picture
bsh_leds:
    bl bld_leds
    add sp, sp, #24
    pop {r4-r11, pc}
.align 4
bld_draw_table:
    .word bld_draw_option, bld_draw_note, bld_draw_question, bld_draw_working, bld_draw_name
.pool

; The firmware draws its screen again. Clobbers r0, r1.
bld_redraw:
    ldr r1, =SCREEN_MANAGER
    ldr r1, [r1]
    cmp r1, #0
    cmnne r1, #1
    movne r0, #1
    strbne r0, [r1, #UI_REDRAW_AT]
    bx lr

; r11 what is shown -> r0 a number that changes with everything a picture of ours shows, never 0. Clobbers r1 to r3.
bld_draw_key:
    add r0, r11, #1
    ldr r3, =bld_key_words
bdk_word:
    ldrb r1, [r3], #1
    cmp r1, #0xFF
    beq bdk_last
    ldr r1, [r10, r1]
    add r0, r0, r0, lsl #5
    eor r0, r0, r1
    b bdk_word
bdk_last:
    ldrh r1, [r10, #BLD_FLAGS]
    add r0, r0, r0, lsl #5
    eor r0, r0, r1
    ldrh r1, [r10, #BLD_HASBASE]    ; and NOTE behind it
    add r0, r0, r0, lsl #5
    eor r0, r0, r1
    ldr r1, =HOOK_RUNTIME
    ldr r1, [r1, #RT_FRAMES]
    add r0, r0, r0, lsl #5
    eor r0, r0, r1, lsr #3
    cmp r0, #0
    moveq r0, #1
    bx lr
bld_key_words:                  ; words of the block: PAGE to SEL, SET to LOOP, STEP, TARGET and CURSOR, NAME, the progress
    .byte 0x0C, 0x10, 0x14, 0x18, 0x1C, 0x28, 0x2C, 0x30, 0x34, 0x44, 0xFF
.align 4
.pool

; DISPLAY_FB goes to the firmware's frame buffer where it differs. Clobbers r0 to r3 and r12.
bld_send_picture:
    push {r4, lr}
    ldr r0, =DISPLAY_FB
    ldr r1, =MG_VRAM
    mov r2, #1024
    mov r4, #0
bpr_word:
    subs r2, r2, #4
    ldr r3, [r0, r2]
    ldr r12, [r1, r2]
    cmp r3, r12
    strne r3, [r1, r2]
    movne r4, #1
    cmp r2, #0
    bne bpr_word
    cmp r4, #0
    popeq {r4, pc}
    mov r0, #0
    mov r1, #0
    mov r2, #127
    mov r3, #63
    ldr r12, =MG_MARK
    blx r12
    pop {r4, pc}

; The head of a page: BUILD, dark on light, as the firmware's group field.
bld_draw_head:
    push {r4-r6, lr}
    ldr r4, =str_build
    mov r5, #2
    mov r6, #1
    bl display_draw_text
    ldr r2, =DISPLAY_FB
    mov r1, #0
bdh_column:
    ldrb r0, [r2, r1]
    eor r0, r0, #0xFF
    strb r0, [r2, r1]
    add r3, r2, #128
    ldrb r0, [r3, r1]
    eor r0, r0, #3
    strb r0, [r3, r1]
    add r1, r1, #1
    cmp r1, #67
    blo bdh_column
    pop {r4-r6, pc}
.pool

; r4 text, r5 x, r6 y: twice the size of display_draw_text. r4 and r5 move on. Clobbers r0 to r3 and r12.
bld_big_text:
    push {r7-r11, lr}
bbt_char:
    ldrb r7, [r4], #1
    cmp r7, #0
    beq bbt_done
    cmp r5, #118
    bhi bbt_done
    sub r7, r7, #32
    cmp r7, #98
    movhs r7, #31
    add r7, r7, r7, lsl #2
    ldr r8, =SCRIPT_FONT
    add r7, r8, r7
    mov r8, #0
bbt_column:
    ldrb r9, [r7, r8]
    mov r10, #0
bbt_row:
    mov r0, r9, lsr r10
    tst r0, #1
    beq bbt_next
    mov r11, #3
bbt_dot:
    and r0, r11, #1
    add r0, r0, r5
    add r0, r0, r8, lsl #1
    add r1, r6, r11, lsr #1
    add r1, r1, r10, lsl #1
    mov r2, #1
    bl display_set_pixel
    subs r11, r11, #1
    bpl bbt_dot
bbt_next:
    add r10, r10, #1
    cmp r10, #7
    blo bbt_row
    add r8, r8, #1
    cmp r8, #5
    blo bbt_column
    add r5, r5, #12
    b bbt_char
bbt_done:
    pop {r7-r11, pc}
.pool

; r7 where the text goes, r1 a text: copied without its end, r7 moves on. Clobbers r0.
bld_put_text:
    ldrb r0, [r1], #1
    cmp r0, #0
    strbne r0, [r7], #1
    bne bld_put_text
    bx lr

; r7 where the text goes, r0 a number: its digits, r7 moves on. Clobbers r0 to r3.
bld_put_number:
    push {r4, lr}
    mov r4, #0
bpn_digit:
    mov r1, #10
    bl bld_divide
    add r1, r1, #48
    push {r1}
    add r4, r4, #1
    cmp r0, #0
    bne bpn_digit
bpn_put:
    pop {r1}
    strb r1, [r7], #1
    subs r4, r4, #1
    bne bpn_put
    pop {r4, pc}

; r4 text, r6 y: a line in the small letters, 4 pixels from the side.
bld_draw_line:
    push {lr}
    mov r5, #4
    bl display_draw_text
    pop {pc}

; The line under a value: that the steps before changed (FLAGS bit 0), else nothing.
bld_draw_hint:
    push {lr}
    ldrb r0, [r10, #BLD_FLAGS]
    tst r0, #1
    popeq {pc}
    ldr r4, =str_build_again
    mov r6, #55
    bl bld_draw_line
    pop {pc}

; An option: its name, its value large. r8 = 24 bytes for the value's text.
bld_draw_option:
    ldrb r9, [r10, #BLD_PAGE]
    cmp r9, #PG_COPY
    bhs bld_draw_tool
    push {lr}
    ldr r0, =bld_page_titles
    sub r0, r0, #4
    ldr r4, [r0, r9, lsl #2]
    mov r6, #16
    bl bld_draw_line
    mov r7, r8
    ldr r0, =bld_value_table-4
    ldr r12, [r0, r9, lsl #2]
    blx r12
    mov r0, #0
    strb r0, [r7]
    mov r4, r8
    mov r5, #4
    mov r6, #33
    bl bld_big_text
    bl bld_draw_hint
    pop {pc}
.align 4
bld_page_titles:
    .word str_build_steps, str_build_loop, str_build_fine, str_build_channels, str_build_normalize, str_build_silence, str_build_fade
bld_value_table:
    .word bld_value_steps, bld_value_loop, bld_value_fine, bld_value_channels, bld_value_normalize, bld_value_silence, bld_value_fade
bld_silence_texts:
    .word str_build_off, str_build_start, str_build_end, str_build_both

; Each writes its value at r7. They keep r8 to r11.
bld_value_steps:
    push {lr}
    ldrb r0, [r10, #BLD_SEL]
    bl bld_put_number
    pop {lr}
    ldrb r0, [r10, #BLD_SEL]
    cmp r0, #1
    ldreq r1, =str_build_step1
    beq bld_put_text
    ldr r1, =str_build_stepn
    b bld_put_text
bld_value_loop:
    push {lr}
    bl bld_loop_step
    cmp r0, #0
    beq bvl_off
    push {r0}
    ldr r1, =str_build_step
    bl bld_put_text
    pop {r0}
    bl bld_put_number
    pop {pc}
bvl_off:
    pop {lr}
bld_value_off:
    ldr r1, =str_build_off
    b bld_put_text
bld_value_fine:
    ldr r0, [r10, #BLD_LOOP]
    cmn r0, #1
    beq bld_value_off
    push {lr}
    mov r1, #48
    bl bld_divide
bvf_ms:
    bl bld_put_number
    pop {lr}
    ldr r1, =str_build_ms
    b bld_put_text
bld_value_channels:
    ldrb r0, [r10, #BLD_SET]
    tst r0, #1
    ldreq r1, =str_build_mono
    beq bld_put_text
    ldr r1, =str_build_stereo
    b bld_put_text
bld_value_normalize:
    ldrb r0, [r10, #BLD_SET]
    tst r0, #2
    beq bld_value_off
    ldr r1, =str_build_on
    b bld_put_text
bld_value_silence:
    ldrb r0, [r10, #BLD_SET]
    mov r0, r0, lsr #2
    and r0, r0, #3
    ldr r1, =bld_silence_texts
    ldr r1, [r1, r0, lsl #2]
    b bld_put_text
bld_value_fade:
    ldrb r0, [r10, #BLD_FADE]
    cmp r0, #0
    beq bld_value_off
    push {lr}
    b bvf_ms
.pool

.equ NT_LONG, 1                 ; the notes, two lines each in bld_note_table
.equ NT_STEPLONG, 2
.equ NT_FULL, 3
.equ NT_LOCKED, 4
.equ NT_FAILED, 5
.equ NT_NOTLOADED, 6
.equ NT_SAVEFAILED, 7
.equ NT_RESTART, 8
.equ NT_CARD, 9
.equ NT_SLOT, 10
.equ NT_SAVED, 11
.equ NT_NOSAMPLES, 12
.equ NT_COPIED, 13
.equ NT_PRESAVED, 14
.equ NT_PRELOADED, 15
.equ NT_NOPRESET, 16
.equ NT_LAST, 16
.equ WHY_LOCKED, 9             ; behind RECORDING FAILED: 1 to 8 the order without an answer, 9 the DSP transport is locked
bld_draw_note:
    push {lr}
    ldrb r9, [r10, #BLD_NOTE]
    ldr r0, =bld_note_table
    sub r9, r9, #1
    add r9, r0, r9, lsl #3
    ldr r4, [r9]
    mov r6, #24
    bl bld_draw_line
    ldr r4, [r9, #4]
    mov r6, #36
    bl bld_draw_line
    ldrb r0, [r10, #BLD_NOTE]
    cmp r0, #NT_FAILED
    ldrbeq r0, [r10, #BLD_WHY]
    cmpeq r0, #0
    bne bdt_number
    pop {pc}
bdt_number:
    ldrb r1, [r10, #BLD_NOTE]
    cmp r1, #NT_FAILED
    mov r6, #36
    moveq r5, #100
    beq bdt_draw
    cmp r1, #NT_SAVED
    popne {pc}
    ldrh r0, [r10, #BLD_TARGET]
    add r0, r0, #1
    mov r5, #4
bdt_draw:
    bl display_draw_number
    pop {pc}
.align 4
bld_note_table:
    .word str_bn_long, str_bn_long2, str_bn_steplong, str_bn_none, str_bn_full, str_bn_none, str_bn_locked, str_bn_locked2
    .word str_bn_failed, str_bn_failed2, str_bn_notloaded, str_bn_notloaded2, str_bn_savefailed, str_bn_savefailed2
    .word str_bn_restart, str_bn_none, str_bn_card, str_bn_none, str_bn_slot, str_bn_none
    .word str_bn_saved, str_bn_none, str_bn_nosamples, str_bn_notloaded2, str_bn_copied, str_bn_none
    .word str_bn_preset, str_bn_saved, str_bn_preset, str_bn_loaded, str_bn_nopreset, str_bn_none

; LEAVE BUILD and CLEAR HISTORY in the words of the firmware's own question; CONTINUE? with the dial's choice.
bld_draw_question:
    push {lr}
    ldrb r9, [r10, #BLD_PROMPT]
    cmp r9, #PR_CONTINUE
    beq bdq_choice
    cmp r9, #PR_LEAVE
    ldreq r4, =str_build_leave
    ldrne r4, =str_build_clear
    cmp r9, #PR_REPLACE
    ldreq r4, =str_build_replace
    ldrhi r4, =str_build_preload
    mov r6, #16
    bl bld_draw_line
    ldr r4, =str_build_sure
    mov r6, #33
    bl bld_draw_line
    ldr r4, =str_build_enter
    mov r6, #50
    bl bld_draw_line
    pop {pc}
bdq_choice:
    ldr r4, =str_build_continue
    mov r6, #16
    bl bld_draw_line
    ldrb r0, [r10, #BLD_CHOICE]
    cmp r0, #0
    ldreq r4, =str_build_no
    ldrne r4, =str_build_yes
    mov r5, #4
    mov r6, #33
    bl bld_big_text
    pop {pc}

bld_draw_working:
    push {lr}
    mov r7, r8
    ldr r1, =str_build_working
    bl bld_put_text
    bl bld_progress
    cmp r0, #100
    bhi bdw_no_percent
    push {r0}
    mov r0, #32
    strb r0, [r7], #1
    pop {r0}
    bl bld_put_number
    mov r0, #37
    strb r0, [r7], #1
bdw_no_percent:
    mov r0, #0
    strb r0, [r7]
    mov r4, r8
    mov r6, #24
    bl bld_draw_line
    mov r7, r8
    bl bld_put_place
    mov r4, r8
    mov r6, #36
    bl bld_draw_line
    pop {pc}
.pool

; "BUILD k/m" and its end at r7: the step shown and the number of steps with the open one. Clobbers r0 to r3.
bld_put_place:
    push {lr}
    ldr r1, =str_build
    bl bld_put_text
    mov r0, #32
    strb r0, [r7], #1
    ldrh r0, [r10, #BLD_STEP]
    bl bld_put_number
    mov r0, #47
    strb r0, [r7], #1
    ldrh r0, [r10, #BLD_COUNT]
    add r0, r0, #1
    bl bld_put_number
    mov r0, #0
    strb r0, [r7]
    pop {pc}
.pool

; Over the firmware's screens: on the main screen BUILD k/m is the live pattern's name, so the firmware writes it in its own
; letters, and the pattern's number goes (nothing in the bank belongs to it); in the menus the group field says BUILD.
bld_draw_field:
    push {r4-r8, lr}
    bl bld_screen
    cmp r1, #0
    bne bdf_out
    cmp r0, #1
    beq bdf_main
    ldrb r0, [r10, #BLD_PAGE]
    cmp r0, #PG_KORG
    blo bdf_out
    ldr r0, =str_build
    mov r1, #0
    mov r2, #70
    mov r3, #1
    bl bld_overlay
    b bdf_out
bdf_main:
    bl bld_name_live
    ldrb r0, [r10, #BLD_FLAGS]
    tst r0, #1
    ldrne r0, =str_build_again
    ldreq r0, =str_bn_none
    mov r1, #256+8
    mov r2, #108
    mov r3, #2
    bl bld_overlay
bdf_out:
    pop {r4-r8, pc}
.pool

; Writes BUILD k/m into the live pattern's name when it says something else.
bld_name_live:
    push {r4-r7, lr}
    sub sp, sp, #16
    mov r0, #0
    str r0, [sp]
    str r0, [sp, #4]
    str r0, [sp, #8]
    str r0, [sp, #12]
    mov r7, sp
    bl bld_put_place
    ldr r4, =SC_PATPTR
    ldr r4, [r4]
    add r4, r4, #20             ; the block's +4, the name at 0x10
    mov r5, #12
    mov r6, #0
bnl_word:
    ldr r0, [sp, r5]
    ldr r1, [r4, r5]
    cmp r0, r1
    strne r0, [r4, r5]
    movne r6, #1
    subs r5, r5, #4
    bpl bnl_word
    cmp r6, #0
    blne bld_name_changed
    add sp, sp, #16
    pop {r4-r7, pc}

; r0 a text, r1 the first byte in the frame buffer (page * 128 + column), r2 columns, r3 = 1 dark on light: one line of small
; letters over two pages, written and marked only where it differs. Rows 1 to 7 of the first page in the group field (r3 = 1,
; the two top rows of the next page stay light), rows 2 to 8 on the main screen.
bld_overlay:
    push {r4-r11, lr}
    mov r4, r0
    ldr r5, =MG_VRAM
    add r5, r5, r1
    mov r6, r2
    mov r7, r3
    mov r8, #0                  ; column in the character, 6 with the gap
    mov r9, #0                  ; anything changed
    ldrb r11, [r4], #1
bov_column:
    mov r0, #0
    cmp r11, #0
    beq bov_put
    cmp r8, #5
    beq bov_put
    sub r0, r11, #32
    cmp r0, #98
    movhs r0, #31
    add r0, r0, r0, lsl #2
    ldr r1, =SCRIPT_FONT
    add r0, r0, r8
    ldrb r0, [r1, r0]
bov_put:
    cmp r7, #1
    movne r0, r0, lsl #2
    moveq r0, r0, lsl #1
    eoreq r0, r0, #0xFF
    orreq r0, r0, #0x300
    cmp r7, #2
    eoreq r0, r0, #0xFF
    eoreq r0, r0, #0xFF00
    and r1, r0, #0xFF
    ldrb r2, [r5]
    cmp r1, r2
    strbne r1, [r5]
    movne r9, #1
    mov r1, r0, lsr #8
    ldrb r2, [r5, #128]
    cmp r7, #1
    orreq r1, r1, r2
    cmp r1, r2
    strbne r1, [r5, #128]
    movne r9, #1
    add r5, r5, #1
    cmp r11, #0
    beq bov_next
    add r8, r8, #1
    cmp r8, #6
    moveq r8, #0
    ldrbeq r11, [r4], #1
bov_next:
    subs r6, r6, #1
    bne bov_column
    cmp r9, #0
    beq bov_done
    mov r0, #0
    mov r1, #0
    mov r2, #127
    mov r3, #31
    ldr r12, =MG_MARK
    blx r12
bov_done:
    pop {r4-r11, pc}
.pool

; ---- the lights of STEPS, LOOP and LOOP FINE: the firmware's hold is on there, everywhere else its lights are its own
; -> r0 = 1 while Build Mode holds the LEDs (script_hw.s:script_led_hold_guard). Changes r0 and the flags only.
bld_leds_held:
    ldr r0, =BLD
    ldrb r0, [r0, #BLD_LEDON]
    cmp r0, #1
    movne r0, #0
    bx lr

bld_leds_give_back:
    push {lr}
    mov r0, #0
    strb r0, [r10, #BLD_LEDON]
    str r0, [r10, #BLD_LEDKEY]
    bl script_led_hold_glue
    pop {pc}

; r0 an LED, r1 its brightness, past the hold. The manager's own wish stays in its table for the time after. Clobbers r0 to r3, r12.
bld_led:
    push {r3-r9, lr}
    ldr r4, =SC_LEDMGR
    ldr r4, [r4]
    add r5, r4, r0, lsl #3
    add r6, r5, #0x2C0
    ldrb r7, [r5, #SC_LED_VALUE]
    ldrb r8, [r6, #SC_LED_VALUE]
    strb r1, [r5, #SC_LED_VALUE]
    strb r1, [r6, #SC_LED_VALUE]
    ldrb r9, [r4, #0xB98]
    mov r1, #0
    strb r1, [r4, #0xB98]
    mov r1, r0
    mov r0, r4
    mov r2, #1
    ldr r12, =SC_LEDSEND
    blx r12
    strb r9, [r4, #0xB98]
    strb r7, [r5, #SC_LED_VALUE]
    strb r8, [r6, #SC_LED_VALUE]
    pop {r3-r9, pc}

; r0 an LED of a pad, r1 its brightness, straight to the panel: behind LED_SEND pad-colors sends the pad's other LED too, with the
; manager's own wish for it. Clobbers r0 to r3 and r12.
bld_pad_led:
    push {lr}
    sub sp, sp, #4
    strb r0, [sp]
    strb r1, [sp, #2]
    mov r1, sp
    ldr r12, =BLD_LED_SENDER
    blx r12
    add sp, sp, #4
    pop {pc}

; The keys that wait to be pressed blink: WRITE on STEPS and LOOP and where steps have to be recorded again, MENU while W does not
; carry what the shown step plays. BLINK has a bit for each. Clobbers r0 to r3 and r12.
.equ BL_WRITE, 1
.equ BL_MENU, 2
.equ BL_MENU_LED, 0x07
bld_key_lights:
    push {r4-r6, lr}
    mov r4, #0
    ldr r0, [r10, #BLD_ACTIVE]
    cmp r0, #1
    ldrbeq r0, [r10, #BLD_WSTEP]
    cmpeq r0, #0xFF
    bne bkt_known
    ldrb r0, [r10, #BLD_PROMPT]
    cmp r0, #0
    bne bkt_known
    bl bld_screen
    cmp r0, #1
    bne bkt_known
    bl bld_app
    cmp r0, #0
    bne bkt_known
    ldrb r0, [r10, #BLD_PAGE]
    cmp r0, #PG_COPY
    movhs r4, #BL_MENU
    cmp r0, #PG_FINE
    bhi bkt_known
    cmp r0, #0
    movne r4, #BL_WRITE
    bne bkt_known
    ldrb r4, [r10, #BLD_FLAGS]
    and r4, r4, #BL_WRITE
    bl bld_input_loaded
    orrne r4, r4, #BL_MENU
bkt_known:
    ldrb r5, [r10, #BLD_BLINK]
    cmp r5, #0xFF
    moveq r5, #0
    strb r4, [r10, #BLD_BLINK]
    bic r5, r5, r4              ; these stop: the firmware's own value again
    mov r0, #SC_WRITE_LED
    mov r1, #BL_WRITE
    bl bld_key_light
    mov r0, #BL_MENU_LED
    mov r1, #BL_MENU
    bl bld_key_light
    pop {r4-r6, pc}

; r0 an LED, r1 its bit in r4 (blinks) and r5 (stops).
bld_key_light:
    tst r5, r1
    beq bkl_blinks
    ldr r1, =SC_LEDMGR
    ldr r1, [r1]
    add r1, r1, r0, lsl #3
    ldrb r1, [r1, #SC_LED_VALUE]
    b bld_led
bkl_blinks:
    tst r4, r1
    bxeq lr
    ldr r1, =HOOK_RUNTIME
    ldr r1, [r1, #RT_FRAMES]
    tst r1, #15
    bxne lr
    ands r1, r1, #16
    movne r1, #255
    b bld_led

bld_leds:
    push {r4-r9, lr}
    ldr r0, =SC_LEDMGR
    ldr r0, [r0]
    cmp r0, #0
    cmnne r0, #1
    beq bld_leds_out
    bl bld_key_lights
    ldr r0, [r10, #BLD_ACTIVE]
    cmp r0, #1
    ldrbeq r0, [r10, #BLD_WSTEP]
    cmpeq r0, #0xFF
    bne bld_leds_off
    ldrb r0, [r10, #BLD_PROMPT]
    cmp r0, #0
    bne bld_leds_off
    ldrb r0, [r10, #BLD_PAGE]
    sub r0, r0, #PG_STEPS
    cmp r0, #PG_FINE-PG_STEPS
    bhi bld_leds_off
    bl bld_screen
    cmp r0, #1
    beq bld_leds_on
bld_leds_off:
    ldrb r0, [r10, #BLD_LEDON]
    cmp r0, #1
    bleq bld_leds_give_back
bld_leds_out:
    pop {r4-r9, pc}
bld_leds_on:
    ldrb r0, [r10, #BLD_LEDON]
    cmp r0, #1
    beq bld_leds_key
    mov r0, #1
    strb r0, [r10, #BLD_LEDON]
    bl script_led_hold_glue
bld_leds_key:
    ldrb r0, [r10, #BLD_PAGE]
    cmp r0, #PG_STEPS
    mov r5, #64
    bne bld_leds_no_limit
    bl bld_steps_max
    mov r5, r0
    ldrb r0, [r10, #BLD_SEL]    ; the tempo or the free memory changed under the selection
    cmp r0, r5
    bls bld_leds_no_limit
    movs r0, r5
    moveq r0, #1
    strb r0, [r10, #BLD_SEL]
    bl bld_loop_inside
bld_leds_no_limit:
    mov r6, #0
    ldrb r0, [r10, #BLD_PAGE]
    cmp r0, #PG_STEPS
    blne bld_loop_step
    ldrb r1, [r10, #BLD_PAGE]
    cmp r1, #PG_STEPS
    movne r6, r0
    ldrb r7, [r10, #BLD_SEL]
    ldrb r8, [r10, #BLD_BAR]
    orr r0, r5, r6, lsl #8
    orr r0, r0, r7, lsl #16
    orr r0, r0, r8, lsl #24
    ldrb r1, [r10, #BLD_PAGE]
    eor r0, r0, r1, lsl #28
    orr r0, r0, #0x80
    ldr r1, [r10, #BLD_LEDKEY]
    cmp r0, r1
    beq bld_leds_out
    str r0, [r10, #BLD_LEDKEY]
    mov r4, #0
bld_led_pad:                    ; red: chosen; blue: no room; both: the loop
    add r9, r4, r8, lsl #4
    add r9, r9, #1
    cmp r9, r7
    mov r1, #0
    movls r1, #255
    add r0, r4, r4
    add r0, r0, #0x2C
    bl bld_pad_led
    mov r1, #0
    cmp r9, r5
    movhi r1, #255
    cmp r6, #0
    beq bld_led_blue
    cmp r9, r6
    blo bld_led_blue
    cmp r9, r7
    movls r1, #255
bld_led_blue:
    add r0, r4, r4
    add r0, r0, #0x2D
    bl bld_pad_led
    add r4, r4, #1
    cmp r4, #16
    blo bld_led_pad
    mov r4, #0
bld_led_bar:                    ; red: every step of the sequence is chosen; blue: the pads show it
    add r0, r4, #1
    mov r1, #0
    cmp r7, r0, lsl #4
    movhs r1, #255
    add r0, r4, #0x28
    bl bld_led
    mov r1, #0
    cmp r4, r8
    moveq r1, #255
    add r0, r4, #0x16
    bl bld_led
    add r4, r4, #1
    cmp r4, #4
    blo bld_led_bar
    b bld_leds_out
.pool

; ---- texts
str_build:
    .asciz "BUILD"
str_build_title:
    .asciz "BUILD MODE"
str_build_steps:
    .asciz "STEPS"
str_build_loop:
    .asciz "LOOP START"
str_build_fine:
    .asciz "LOOP FINE"
str_build_channels:
    .asciz "MONO/STEREO"
str_build_normalize:
    .asciz "NORMALIZE"
str_build_silence:
    .asciz "CUT SILENCE"
str_build_fade:
    .asciz "FADE OUT"
str_build_step1:
    .asciz " STEP"
str_build_stepn:
    .asciz " STEPS"
str_build_step:
    .asciz "STEP "
str_build_ms:
    .asciz " MS"
str_build_off:
    .asciz "OFF"
str_build_on:
    .asciz "ON"
str_build_mono:
    .asciz "MONO"
str_build_stereo:
    .asciz "STEREO"
str_build_start:
    .asciz "START"
str_build_end:
    .asciz "END"
str_build_both:
    .asciz "START+END"
str_build_again:
    .asciz "RESAMPLE NEEDED"
str_build_leave:
    .asciz "LEAVE BUILD"
str_build_clear:
    .asciz "CLEAR HISTORY"
str_build_sure:
    .asciz "Are You Sure ?"
str_build_enter:
    .asciz "press  [ Enter ]"
str_build_continue:
    .asciz "CONTINUE?"
str_build_yes:
    .asciz "YES"
str_build_no:
    .asciz "NO"
str_build_save:
    .asciz "SAVE AS"
str_build_number:
    .asciz "NUMBER "
str_build_working:
    .asciz "WORKING..."
str_build_copy:
    .asciz "COPY PART"
str_build_onto:
    .asciz " > "
str_build_free:
    .asciz "TARGET IS EMPTY"
str_build_used:
    .asciz "REPLACES TARGET"
str_build_presave:
    .asciz "SAVE PRESET"
str_build_preload:
    .asciz "LOAD PRESET"
str_build_replace:
    .asciz "REPLACE PRESET"
str_build_nopresets:
    .asciz "NO PRESETS"
str_build_plugins:
    .asciz "PLUGINS"
str_build_noplugins:
    .asciz "NO PLUGINS"
str_bn_copied:
    .asciz "PART COPIED"
str_bn_preset:
    .asciz "PRESET"
str_bn_loaded:
    .asciz "LOADED"
str_bn_nopreset:
    .asciz "NOT A PRESET"
str_bn_none:
    .asciz ""
str_bn_long:
    .asciz "TOO LONG"
str_bn_long2:
    .asciz "STEPS OR TEMPO"
str_bn_steplong:
    .asciz "STEP TOO LONG"
str_bn_full:
    .asciz "MEMORY FULL"
str_bn_locked:
    .asciz "RECORDING"
str_bn_locked2:
    .asciz "LOCKED"
str_bn_failed:
    .asciz "RECORDING"
str_bn_failed2:
    .asciz "FAILED"
str_bn_notloaded:
    .asciz "STEP NOT"
str_bn_notloaded2:
    .asciz "LOADED"
str_bn_savefailed:
    .asciz "SAVE"
str_bn_savefailed2:
    .asciz "FAILED"
str_bn_restart:
    .asciz "RESTART NEEDED"
str_bn_card:
    .asciz "NO CARD"
str_bn_slot:
    .asciz "SLOT IN USE"
str_bn_saved:
    .asciz "SAVED"
str_bn_nosamples:
    .asciz "SAMPLES NOT"
.align 4
