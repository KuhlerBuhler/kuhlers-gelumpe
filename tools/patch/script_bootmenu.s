; The boot menu: MENU held alone at power-on lists the firmware files (*.VSB) in KORG/blechtribe/System on the card. The wheel,
; EDIT or PART < > choose, MENU asks "Are You Sure ?", MENU or WRITE loads the file into RAM and starts it, EXIT goes back to the list or,
; in the list, starts the firmware from flash. Nothing here writes the flash: the next power-on starts the firmware from flash.
; Every error before the running image is overwritten (no card, no folder, no file, a read error, a file that is not a sampler
; firmware of 0x200100 bytes, an image whose vectors differ from the running one) shows a line for 1.5 s and the start goes on.
; Both builds take the Sampler's head. A file with the blue's head goes to bm_blue: the red builds change it in RAM and start it
; with its sounds from the card (script_bootblue.s), the blue refuses it. The red builds compare the image's first 0x80 bytes with the running one, the blue
; (MG_BLUE 1) the first 0x78: the word at 0x78 calls the build's main and differs between the blue and the Sampler builds, so the
; blue BLECH starts a red BLECH file (on a red device running the blue, the way back without an update). Both leave out the IRQ
; vector's literal at 0x34: the reset path writes it at address 0, which on the device is 0xC0000000 (bm_same).
; EXIT held at power-on (with MENU or not) never sees the menu.
;
; bootmenu_start runs first in the early hook, in front of migrate_start, menu_arm_load's look already on and before anything of
; the start writes to the card or the flash (splash_sync). It waits there with OS_WAIT as migrate_start does: the input hook gives
; it the keys (bootmenu_input), the frame hook draws (bootmenu_frame). The state lies behind the folder copy's (MG_WORK + BM_AT,
; RAM only, FF at power-on), the folder objects, the names and the file in RAM above the interrupt stack that the sample swap
; uses only once e2sSample.all loads (BM_HIGH, BM_BUF, BM_STUB; declared as shared in script_hooks.py, the blue's own there).
;
; The blue calls bootmenu_start in its card hook, in front of migrate_start. That runs in the start before the scheduler, where
; OS_WAIT never returns: there it only checks the keys, lists the folder and sets BM_RUN. The rest of the start runs on, and the
; frame hook (UI task) takes one step of the menu in each frame (bm_step) and draws it over the firmware's picture. Waiting in the
; UI task instead held the blue's start: after 14 s in the menu it stayed off its main screen for seconds (emulator).
;
; The start: bm_stub is copied to BM_STUB and runs from there, since it overwrites the image this code lies in. With IRQ and FIQ
; off it stops the interrupt sources the start sets up (timers, UARTs, SPI, MMC/SD, GPIO banks, USB, EDMA), resets the interrupt
; controller, copies the image to 0xC0000000, cleans and invalidates the caches and jumps to the reset path 0xC0000070 in SVC
; mode, as after power-on. The Blackfin needs nothing: the start resets and boots it again.
.equ BM_AT, 0xE00               ; MG_WORK + BM_AT: the folder copy uses MG_WORK up to MG_LATER + 4
.equ BM_ACTIVE, 0               ; BM_MAGIC while the menu is up (the input and frame hooks act only then)
.equ BM_KEY, 4                  ; set by the input hook: 1 EXIT, 2 MENU, 3 WRITE, 4 next, 5 previous
.equ BM_SEL, 8
.equ BM_COUNT, 12
.equ BM_PHASE, 16               ; 0 the list, 1 the question, 2 loading, 3 a message (BM_MSG)
.equ BM_MSG, 20
.equ BM_TOP, 24                 ; the first name shown
.equ BM_DOWN, 28                ; two words: the buttons pressed in the menu and not yet up (MENU of the power-on is up before MENU
                                ; can choose)
.equ BM_LB, 36                  ; the loading bar's S_EXPECT as the menu found it, put back when the menu goes
.equ BM_RUN, 40                 ; the blue (MG_BLUE): 1 while the frame hook runs the menu (bm_step), 2 while it waits for the keys
                                ; to be up before it goes; 0 on the red
.equ BM_T0, 44                  ; the blue: the OS tick (ms) a message or the wait for the keys began
; LB_STATE: tools/patch/load_bar.py:STATE (S_EXPECT is its first word). A card with e2sSample.all makes the loading bar expect a
; load before this hook runs; while it does, its page hook sends nothing and the display keeps the start image.
.equ LB_STATE, 0xC0181F00
; BM_MEDIA: tools/patch/load_bar.py:MEDIA_CODE (script_start_sampler.s:MEDIA_LOAD, which only the sampler builds assemble)
.equ BM_MEDIA, 0xC01AD000
.equ BM_MAGIC, 0x544F4F42       ; "BOOT": RAM is FF at power-on
.equ BM_HIGH, 0xC3BF0000
.equ BM_FIL, 0                  ; BM_HIGH + : the file object
.equ BM_DIR, 0x300
.equ BM_INFO, 0x340             ; FILINFO: attribute +8, short name +9, long name pointer +0x18 and its size +0x1C
.equ BM_LFN, 0x380
.equ BM_PATH, 0x480
.equ BM_BR, 0x580               ; the bytes f_read read
.equ BM_NAMES, 0x600            ; BM_MAX names of BM_NAME bytes
.equ BM_NAME, 0x40
.equ BM_MAX, 16
.equ BM_LONG, 0x30              ; a name: the long name (not ended when it fills BM_LONG), then the short name (FILINFO +9)
.equ BM_ROWS, 4
.equ BM_BUF, 0xC3C00000         ; the whole file: 0x100 bytes of header, then the image
.equ BM_FILE, 0x200100
.equ BM_STUB, 0xC3E10000
.equ BM_STACK, 0xC3E20000
.equ BM_IMAGE, 0xC0000000
.equ BM_PANEL_TX, 0xC033E648     ; UART0's send queue (the panel messages go through it): +0x14 bytes queued
.equ BM_UART0_LSR, 0x01C42014
.equ BM_DRAIN, 200              ; waits of one tick for the panel line to go quiet
.equ BM_KEY_MENU, 0x09
.equ BM_KEY_EXIT, 0x0D
.equ BM_KEY_WRITE, 0x0E

; Called from the early hook. Keeps r4 to r11.
bootmenu_start:
    push {r4-r11, lr}
    ldr r4, =MG_WORK
    cmp r4, #0
    beq bm_out
    add r4, r4, #BM_AT
    mov r0, #0
    str r0, [r4, #BM_ACTIVE]
    ldr r0, =PANEL
    ldr r0, [r0]
    cmp r0, #0
    cmnne r0, #1
    beq bm_out
    ldr r1, [r0, #0x18]
    ldr r2, [r0, #0x1C]
    cmp r1, #0x200              ; MENU alone; with EXIT the kill switch wins
    cmpeq r2, #0
    bne bm_out
    mov r0, #0
    str r0, [r4, #BM_DOWN]
    str r0, [r4, #BM_DOWN+4]
    str r0, [r4, #BM_KEY]
    str r0, [r4, #BM_SEL]
    str r0, [r4, #BM_TOP]
    str r0, [r4, #BM_PHASE]
    ldr r5, =BM_HIGH
    bl bm_list
    ldr r12, =BM_MEDIA          ; FF when the patch load-bar is not in the set
    ldr r0, [r12]
    cmn r0, #1
    ldrne r12, =LB_STATE
    ldrne r0, [r12]
    strne r0, [r4, #BM_LB]
    movne r0, #0
    strne r0, [r12]
    ldr r0, =BM_MAGIC
    str r0, [r4, #BM_ACTIVE]
    mov r0, #MG_BLUE            ; the blue: the frame hook runs the menu from here (bm_step)
    str r0, [r4, #BM_RUN]
    cmp r0, #0
    bne bm_out
    ldr r0, [r4, #BM_COUNT]
    cmp r0, #0
    ldreq r0, =bm_t_none
    beq bm_fail
bm_wait:
    mov r0, #20
    ldr r12, =OS_WAIT
    blx r12
    ldr r0, [r4, #BM_KEY]
    mov r1, #0
    str r1, [r4, #BM_KEY]
    ldr r2, [r4, #BM_PHASE]
    cmp r2, #0
    bne bm_ask
    cmp r0, #1
    beq bm_leave
    cmp r0, #2
    moveq r1, #1
    streq r1, [r4, #BM_PHASE]
    cmp r0, #4
    bleq bm_next
    cmp r0, #5
    bleq bm_prev
    b bm_wait
bm_ask:
    cmp r0, #1
    moveq r1, #0
    streq r1, [r4, #BM_PHASE]
    cmp r0, #3
    cmpne r0, #2                ; WRITE or MENU says yes
    bne bm_wait
    bl bm_load                  ; returns only when the file cannot be started, r0 = the message
bm_fail:
    str r0, [r4, #BM_MSG]
    mov r0, #3
    str r0, [r4, #BM_PHASE]
    ldr r0, =1500
    ldr r12, =OS_WAIT
    blx r12
bm_leave:                       ; the start goes on once every button is up (EXIT reaches no screen, no key mode)
    mov r6, #150
bm_leave_wait:
    ldr r0, [r4, #BM_DOWN]
    ldr r1, [r4, #BM_DOWN+4]
    orrs r0, r0, r1
    beq bm_off
    subs r6, r6, #1
    beq bm_off
    mov r0, #20
    ldr r12, =OS_WAIT
    blx r12
    b bm_leave_wait
bm_off:
    mov r0, #0
    str r0, [r4, #BM_ACTIVE]
    ldr r12, =BM_MEDIA
    ldr r0, [r12]
    cmn r0, #1
    ldrne r12, =LB_STATE
    ldrne r0, [r4, #BM_LB]
    strne r0, [r12]
bm_out:
    pop {r4-r11, pc}

; The blue: one step of the menu in each frame (UI task, before the picture is drawn), with the keys, pages and messages of
; bootmenu_start's wait. r1 = the state. Clobbers r0 to r3 and r12.
bm_step:
    push {r4-r6, lr}
    mov r4, r1
    ldr r5, =BM_HIGH
    ldr r6, =LM_OS_TICKS
    ldr r6, [r6]
    ldr r0, [r4, #BM_KEY]
    mov r1, #0
    str r1, [r4, #BM_KEY]
    ldr r2, [r4, #BM_RUN]
    cmp r2, #2
    beq bm_step_leave
    ldr r2, [r4, #BM_PHASE]
    cmp r2, #3
    beq bm_step_msg
    cmp r2, #2
    beq bm_step_load
    cmp r2, #1
    beq bm_step_ask
    ldr r1, [r4, #BM_COUNT]
    cmp r1, #0
    ldreq r0, =bm_t_none
    beq bm_step_fail
    cmp r0, #1
    beq bm_step_leaving
    cmp r0, #2
    moveq r1, #1
    streq r1, [r4, #BM_PHASE]
    cmp r0, #4
    bleq bm_next
    cmp r0, #5
    bleq bm_prev
    pop {r4-r6, pc}
bm_step_ask:
    cmp r0, #1
    moveq r1, #0
    streq r1, [r4, #BM_PHASE]
    cmp r0, #3
    cmpne r0, #2                ; WRITE or MENU says yes
    moveq r1, #2                ; this frame shows "LOADING", the next one reads the file
    streq r1, [r4, #BM_PHASE]
    pop {r4-r6, pc}
bm_step_load:
    bl bm_load                  ; returns only when the file cannot be started, r0 = the message
bm_step_fail:
    str r0, [r4, #BM_MSG]
    mov r0, #3
    str r0, [r4, #BM_PHASE]
    ldr r0, =LM_OS_TICKS
    ldr r0, [r0]
    str r0, [r4, #BM_T0]
    pop {r4-r6, pc}
bm_step_msg:
    ldr r1, [r4, #BM_T0]
    sub r1, r6, r1
    ldr r2, =1500
    cmp r1, r2
    blo bm_step_out
bm_step_leaving:
    mov r1, #2
    str r1, [r4, #BM_RUN]
    str r6, [r4, #BM_T0]
bm_step_leave:                  ; as bm_leave: the menu goes once every button is up, at the latest after 3 s
    ldr r0, [r4, #BM_DOWN]
    ldr r1, [r4, #BM_DOWN+4]
    orrs r0, r0, r1
    beq bm_step_off
    ldr r1, [r4, #BM_T0]
    sub r1, r6, r1
    ldr r2, =3000
    cmp r1, r2
    blo bm_step_out
bm_step_off:
    mov r0, #0
    str r0, [r4, #BM_ACTIVE]
    str r0, [r4, #BM_RUN]
    ldr r1, =SCREEN_MANAGER     ; the firmware draws its own screen again
    ldr r1, [r1]
    mov r2, #1
    strb r2, [r1, #UI_REDRAW_AT]
bm_step_out:
    pop {r4-r6, pc}

; bm_next and bm_prev keep r0, the key bm_wait tests next: a new choice in r0 would read as a key (choice 5 as "previous").
; Clobber r1 and r2.
bm_next:
    ldr r2, [r4, #BM_SEL]
    ldr r1, [r4, #BM_COUNT]
    add r2, r2, #1
    cmp r2, r1
    bxhs lr
    str r2, [r4, #BM_SEL]
    ldr r1, [r4, #BM_TOP]
    add r1, r1, #BM_ROWS-1
    cmp r2, r1
    subhi r1, r2, #BM_ROWS-1
    strhi r1, [r4, #BM_TOP]
    bx lr
bm_prev:
    ldr r2, [r4, #BM_SEL]
    subs r2, r2, #1
    bxmi lr
    str r2, [r4, #BM_SEL]
    ldr r1, [r4, #BM_TOP]
    cmp r2, r1
    strlo r2, [r4, #BM_TOP]
    bx lr

; The *.VSB files of the folder (not folders, not names that start with a dot), up to BM_MAX in folder order, into BM_NAMES: the
; long name to show and the short name to open. r4 = the state, r5 = BM_HIGH. Clobbers r0 to r3 and r12.
bm_list:
    push {r6, r7, lr}
    mov r7, #0
    add r0, r5, #BM_DIR
    ldr r1, =bm_folder
    ldr r12, =FS_OPENDIR
    bl card_call
    cmp r0, #0
    bne bm_list_out
bm_list_next:
    cmp r7, #BM_MAX
    beq bm_list_close
    add r0, r5, #BM_INFO
    add r1, r5, #BM_LFN
    str r1, [r0, #0x18]
    mov r2, #255
    str r2, [r0, #0x1C]
    mov r2, #0
    strb r2, [r1]
    add r0, r5, #BM_DIR
    add r1, r5, #BM_INFO
    ldr r12, =FS_READDIR
    bl card_call
    cmp r0, #0
    bne bm_list_close
    add r1, r5, #BM_INFO
    ldrb r0, [r1, #9]
    cmp r0, #0
    beq bm_list_close
    ldrb r0, [r1, #8]
    tst r0, #0x10
    bne bm_list_next
    add r6, r5, #BM_LFN
    ldrb r0, [r6]
    cmp r0, #0
    addeq r6, r1, #9            ; no long name: the short one
    ldrb r0, [r6]
    cmp r0, #0x2E
    beq bm_list_next
    mov r0, r6
    ldr r1, =bm_ext
    bl mg_suffix
    cmp r0, #1
    bne bm_list_next
    mov r0, #BM_NAME
    mul r2, r7, r0
    add r2, r2, #BM_NAMES
    add r2, r5, r2
    mov r3, #0
bm_list_copy:                   ; the long name, up to BM_LONG bytes: the display stops at its right edge long before
    ldrb r0, [r6, r3]
    strb r0, [r2, r3]
    cmp r0, #0
    addne r3, r3, #1
    cmpne r3, #BM_LONG
    bne bm_list_copy
    add r1, r5, #BM_INFO        ; the short name behind it opens the file, whatever the long name holds
    add r1, r1, #9
    add r2, r2, #BM_LONG
bm_list_short:
    ldrb r0, [r1], #1
    strb r0, [r2], #1
    cmp r0, #0
    bne bm_list_short
    add r7, r7, #1
    b bm_list_next
bm_list_close:
    add r0, r5, #BM_DIR
    ldr r12, =FS_CLOSEDIR
    bl card_call
bm_list_out:
    str r7, [r4, #BM_COUNT]
    pop {r6, r7, pc}

; r4 = the state, r5 = BM_HIGH: the chosen file into BM_BUF, checked, then the start (bm_go never returns). Returns r0 = the
; message when the file cannot be started; the file is closed then. Clobbers r1 to r3 and r12.
bm_load:
    push {r6, r7, lr}
    mov r0, #2
    str r0, [r4, #BM_PHASE]
    mov r0, #60                 ; a frame shows "LOADING" before the card read holds this task
    ldr r12, =OS_WAIT
    blx r12
    add r6, r5, #BM_PATH
    ldr r1, =bm_folder
bm_path_folder:
    ldrb r0, [r1], #1
    strb r0, [r6], #1
    cmp r0, #0
    bne bm_path_folder
    mov r0, #0x2F
    strb r0, [r6, #-1]
    ldr r0, [r4, #BM_SEL]
    mov r1, #BM_NAME
    mul r2, r0, r1
    add r2, r2, #BM_NAMES+BM_LONG
    add r1, r5, r2
bm_path_name:
    ldrb r0, [r1], #1
    strb r0, [r6], #1
    cmp r0, #0
    bne bm_path_name
    add r0, r5, #BM_FIL
    add r1, r5, #BM_PATH
    mov r2, #1
    ldr r12, =FS_OPEN
    bl card_call
    cmp r0, #0
    ldrne r0, =bm_t_read
    bne bm_load_out
    mov r0, #0
    str r0, [r5, #BM_BR]
    add r0, r5, #BM_FIL
    ldr r1, =BM_BUF
    ldr r2, =BM_FILE+1          ; one more than the size: a longer file reads more
    add r3, r5, #BM_BR
    ldr r12, =FS_READ
    bl card_call
    mov r6, r0
    add r0, r5, #BM_FIL
    ldr r12, =FS_CLOSE
    bl card_call
    cmp r6, #0
    ldrne r0, =bm_t_read
    bne bm_load_out
    ldr r0, [r5, #BM_BR]
    ldr r1, =BM_FILE
    cmp r0, r1
    ldrne r0, =bm_t_size
    bne bm_load_out
    ldr r0, =BM_BUF             ; the header: "KORG SYSTEM FILE", the sampler's product "E2S", "SYSTEM"
    ldr r1, =bm_header
    mov r2, #0x28
    bl bm_same
    cmp r0, #0
    bne bm_load_image
    bl bm_blue                  ; the red builds start a blue file too (script_bootblue.s): r0 = 0 ready, else the message
    cmp r0, #0
    beq bm_go
    b bm_load_out
bm_load_image:
    ldr r0, =BM_BUF+0x100       ; vectors and reset path as in the running image; the blue stops in front of the call of main
    ldr r1, =BM_IMAGE
    mov r2, #0x80-8*MG_BLUE
    bl bm_same
    cmp r0, #0
    ldreq r0, =bm_t_kind
    beq bm_load_out
    b bm_go
bm_load_out:
    pop {r6, r7, pc}

; r0, r1, r2 bytes -> r0 = 1 when the same, bytes 0x34 to 0x37 left out (the IRQ vector's literal, see the head). Clobbers r3 and r12.
bm_same:
    subs r2, r2, #1
    movmi r0, #1
    bxmi lr
    sub r3, r2, #0x34
    cmp r3, #4
    bcc bm_same
    ldrb r3, [r0, r2]
    ldrb r12, [r1, r2]
    cmp r3, r12
    beq bm_same
    mov r0, #0
    bx lr

; The image is in BM_BUF + 0x100. Waits until every button is up (a key held at the start is a key mode), copies bm_stub to
; BM_STUB, makes it visible to the instruction side and jumps there. Never returns.
bm_go:
    ldr r0, [r4, #BM_DOWN]
    ldr r1, [r4, #BM_DOWN+4]
    orrs r0, r0, r1
    beq bm_go_copy
    mov r0, #20
    ldr r12, =OS_WAIT
    blx r12
    b bm_go
bm_go_copy:
    ldr r0, =bm_stub
    ldr r1, =BM_STUB
    ldr r2, =bm_stub_end-bm_stub
bm_go_word:
    subs r2, r2, #4
    ldr r3, [r0, r2]
    str r3, [r1, r2]
    bne bm_go_word
    ldr r0, =BM_STUB
    ldr r2, =BM_STUB+bm_stub_end-bm_stub
bm_go_clean:
    .word 0xEE070F3A            ; mcr p15, 0, r0, c7, c10, 1: clean the data cache line of r0
    add r0, r0, #32
    cmp r0, r2
    blo bm_go_clean
    mov r0, #0
    .word 0xEE070F9A            ; mcr p15, 0, r0, c7, c10, 4: drain the write buffer
    .word 0xEE070F15            ; mcr p15, 0, r0, c7, c5, 0: invalidate the instruction cache
    ldr r6, =BM_DRAIN
; The panel takes 5-byte messages. Jump only between two: half a message on the line makes the new start's version question
; read wrong, and the start then begins the panel update (emulator; docs/hintergrund/panel-controller.md).
bm_go_drain:
    .word 0xE10F7000            ; mrs r7, cpsr
    orr r3, r7, #0xC0
    .word 0xE121F003            ; msr cpsr_c, r3: IRQ and FIQ off, so no task queues a message and the TX interrupt waits
    ldr r1, =BM_PANEL_TX
    ldrsh r2, [r1, #0x14]       ; bytes still queued (the firmware queues a whole message with IRQ off)
    ldr r1, =BM_UART0_LSR
    ldr r3, [r1]
    and r3, r3, #0x40           ; TEMT: the last byte is out
    eor r3, r3, #0x40
    orrs r3, r3, r2
    beq bm_go_jump              ; IRQ stays off up to the stub
    .word 0xE121F007            ; msr cpsr_c, r7
    subs r6, r6, #1
    beq bm_go_jump              ; never empty: the stub turns IRQ off itself
    mov r0, #1
    ldr r12, =OS_WAIT
    blx r12
    b bm_go_drain
bm_go_jump:
    ldr r0, =BM_BUF+0x100
    ldr r12, =BM_STUB
    bx r12
.pool

; Runs at BM_STUB, r0 = the image. Only PC-relative literals; addresses inside the stub are given as BM_STUB + offset.
.align 4
bm_stub:
    .word 0xE321F0D3            ; msr cpsr_c, #0xD3: SVC, IRQ and FIQ off
    ldr sp, =BM_STACK
    mov r9, r0
    ldr r1, =BM_STUB+bm_quiet-bm_stub
bm_stub_quiet:
    ldr r2, [r1], #4
    cmp r2, #0
    beq bm_stub_settle
    ldr r3, [r1], #4
    str r3, [r2]
    b bm_stub_quiet
bm_stub_settle:                 ; a DMA transfer already started finishes
    ldr r2, =100000
bm_stub_spin:
    subs r2, r2, #1
    bne bm_stub_spin
    ldr r10, =BM_IMAGE
    ldr r11, =BM_IMAGE+0x200000
bm_stub_copy:
    ldmia r9!, {r0-r7}
    stmia r10!, {r0-r7}
    cmp r10, r11
    blo bm_stub_copy
bm_stub_dclean:
    .word 0xEE17FF7E            ; mrc p15, 0, r15, c7, c14, 3: clean and invalidate the data cache, Z once it is clean
    bne bm_stub_dclean
    mov r0, #0
    .word 0xEE070F9A            ; drain the write buffer
    .word 0xEE070F15            ; invalidate the instruction cache
    ldr r12, =BM_IMAGE+0x70
    bx r12
.pool
bm_quiet:                       ; address, value; 0 ends the list
    .word 0xFFFEE010, 0         ; AINTC GER: no IRQ or FIQ
    .word 0xFFFEF500, 0         ; HIER
    .word 0xFFFEE380, 0xFFFFFFFF, 0xFFFEE384, 0xFFFFFFFF, 0xFFFEE388, 0xFFFFFFFF, 0xFFFEE38C, 0xFFFFFFFF   ; ECR1-4: every channel off
    .word 0x01C20020, 0, 0x01C20024, 0, 0x01C20044, 0x00020002   ; Timer64P0: TCR, TGCR stopped, INTCTLSTAT off and cleared
    .word 0x01C21020, 0, 0x01C21024, 0, 0x01C21044, 0x00020002   ; Timer64P1 (not armed as the watchdog)
    .word 0x01F0C020, 0, 0x01F0C024, 0, 0x01F0C044, 0x00020002   ; Timer64P2
    .word 0x01F0D020, 0, 0x01F0D024, 0, 0x01F0D044, 0x00020002   ; Timer64P3
    .word 0x01C42004, 0, 0x01C42008, 7   ; UART0 (panel): IER off, FIFOs cleared
    .word 0x01D0C004, 0, 0x01D0C008, 7   ; UART1 (MIDI)
    .word 0x01D0D004, 0, 0x01D0D008, 7   ; UART2
    .word 0x01C41008, 0         ; SPI0 SPIINT0
    .word 0x01F0E008, 0         ; SPI1 SPIINT0
    .word 0x01C40004, 0         ; MMC/SD0 MMCIM
    .word 0x01E26008, 0         ; GPIO BINTEN
    .word 0x01E00004, 1         ; USB0 CTRLR: reset (off the bus, its DMA stopped)
    .word 0x01C01028, 0xFFFFFFFF, 0x01C0102C, 0xFFFFFFFF, 0x01C01058, 0xFFFFFFFF, 0x01C01070, 0xFFFFFFFF   ; EDMA3 CC0: EECR, EECRH, IECR, ICR
    .word 0x01E31028, 0xFFFFFFFF, 0x01E31058, 0xFFFFFFFF, 0x01E31070, 0xFFFFFFFF   ; EDMA3 CC1: EECR, IECR, ICR
    .word 0xFFFEE280, 0xFFFFFFFF, 0xFFFEE284, 0xFFFFFFFF, 0xFFFEE288, 0xFFFFFFFF, 0xFFFEE28C, 0xFFFFFFFF   ; SECR1-4: nothing pending
    .word 0
bm_stub_end:

; r0 = the panel message (type at +0x0C). While the menu is up every key, the wheel, the knobs, the pads and the touch pad are taken
; (r0 = 1); the buttons down are counted for the start, EXIT, MENU, WRITE and the steps go to bootmenu_start. Clobbers r0 to r3.
bootmenu_input:
    ldr r1, =MG_WORK
    cmp r1, #0
    beq bm_in_pass
    add r1, r1, #BM_AT
    ldr r2, [r1, #BM_ACTIVE]
    ldr r3, =BM_MAGIC
    cmp r2, r3
    bne bm_in_pass
    ldrb r2, [r0, #0x0c]
    cmp r2, #5
    bhi bm_in_pass              ; power key and mains: as always
    cmp r2, #1
    beq bm_in_wheel
    cmp r2, #0
    bne bm_in_take
    push {r4, r5}
    ldrb r3, [r0, #0x0d]
    cmp r3, #64
    bhs bm_in_key_done
    and r4, r3, #31
    mov r5, #1
    mov r5, r5, lsl r4
    add r4, r1, #BM_DOWN
    cmp r3, #32
    addhs r4, r4, #4
    ldr r2, [r4]
    ldrb r12, [r0, #0x0e]
    cmp r12, #0
    orrne r2, r2, r5
    biceq r2, r2, r5
    str r2, [r4]
bm_in_key_done:
    pop {r4, r5}
    ldrb r2, [r0, #0x0e]
    cmp r2, #0
    beq bm_in_take
    cmp r3, #BM_KEY_EXIT
    moveq r2, #1
    beq bm_in_key
    cmp r3, #BM_KEY_MENU
    moveq r2, #2
    beq bm_in_key
    cmp r3, #BM_KEY_WRITE
    moveq r2, #3
    beq bm_in_key
    cmp r3, #0x0C               ; EDIT >, PART >
    cmpne r3, #0x0F
    moveq r2, #4
    beq bm_in_key
    cmp r3, #0x08               ; EDIT <, PART <
    cmpne r3, #0x0B
    bne bm_in_take
    mov r2, #5
bm_in_key:
    str r2, [r1, #BM_KEY]
bm_in_take:
    mov r0, #1
    bx lr
bm_in_wheel:
    ldrb r3, [r0, #0x0d]
    cmp r3, #0                  ; the main wheel
    bne bm_in_take
    ldrb r3, [r0, #0x0f]
    cmp r3, #0
    beq bm_in_take
    cmp r3, #0x80
    movlo r2, #4
    movhs r2, #5
    b bm_in_key
bm_in_pass:
    mov r0, #0
    bx lr

; From the frame hook (UI task, before the flush): while the menu is up, the runtime's picture gets its text and goes over the
; firmware's frame buffer. Keeps r4 to r11.
bootmenu_frame:
    ldr r1, =MG_WORK
    cmp r1, #0
    bxeq lr
    add r1, r1, #BM_AT
    ldr r2, [r1, #BM_ACTIVE]
    ldr r3, =BM_MAGIC
    cmp r2, r3
    bxne lr
    ldr r2, [r1, #BM_RUN]
    cmp r2, #0
    beq bm_frame_draw
    push {r1, lr}               ; the blue: the menu's step first (bm_step)
    bl bm_step
    pop {r1, lr}
    ldr r2, [r1, #BM_ACTIVE]
    ldr r3, =BM_MAGIC
    cmp r2, r3
    bxne lr
bm_frame_draw:
    push {r4-r10, lr}
    mov r8, r1
    ldr r9, =BM_HIGH+BM_NAMES
    bl display_clear
    ldr r7, [r8, #BM_PHASE]
    cmp r7, #1
    beq bm_frame_ask
    bhi bm_frame_line
    ldr r4, =bm_t_title
    mov r5, #4
    mov r6, #1
    bl display_draw_text
    ldr r10, [r8, #BM_TOP]
    mov r7, #0
bm_frame_row:
    ldr r0, [r8, #BM_COUNT]
    cmp r10, r0
    bhs bm_frame_keys
    mov r0, #BM_NAME
    mul r1, r10, r0
    add r4, r9, r1
    mov r0, #9
    mul r1, r7, r0
    add r6, r1, #12
    mov r5, #12
    bl display_draw_text
    ldr r0, [r8, #BM_SEL]
    cmp r0, r10
    bne bm_frame_row_next
    ldr r4, =bm_t_mark
    mov r5, #4
    bl display_draw_text
bm_frame_row_next:
    add r10, r10, #1
    add r7, r7, #1
    cmp r7, #BM_ROWS
    blo bm_frame_row
bm_frame_keys:
    ldr r4, =bm_t_menu
    mov r5, #4
    mov r6, #47
    bl display_draw_text
    ldr r4, =bm_t_exit
    mov r5, #4
    mov r6, #56
    bl display_draw_text
    b bm_frame_show
bm_frame_ask:
    ldr r4, =bm_t_start
    mov r5, #4
    mov r6, #2
    bl display_draw_text
    bl bm_frame_name
    ldr r4, =bm_t_sure
    mov r5, #4
    mov r6, #28
    bl display_draw_text
    ldr r4, =bm_t_write
    mov r5, #4
    mov r6, #47
    bl display_draw_text
    ldr r4, =bm_t_no
    mov r5, #4
    mov r6, #56
    bl display_draw_text
    b bm_frame_show
bm_frame_line:
    cmp r7, #2
    ldreq r4, =bm_t_loading
    ldrne r4, [r8, #BM_MSG]
    mov r5, #4
    mov r6, #2
    bl display_draw_text
    cmp r7, #2
    bleq bm_frame_name
    cmp r7, #3
    ldreq r4, =bm_t_usual
    moveq r5, #4
    moveq r6, #47
    bleq display_draw_text
bm_frame_show:
    ldr r0, =DISPLAY_FB
    ldr r1, =MG_VRAM
    mov r2, #1024
bm_frame_copy_fb:
    subs r2, r2, #4
    ldr r3, [r0, r2]
    str r3, [r1, r2]
    bne bm_frame_copy_fb
    mov r0, #0
    mov r1, #0
    mov r2, #127
    mov r3, #63
    ldr r12, =MG_MARK
    blx r12
    pop {r4-r10, pc}
bm_frame_name:                  ; the chosen name on the second line
    push {lr}
    ldr r0, [r8, #BM_SEL]
    mov r1, #BM_NAME
    mul r2, r0, r1
    add r4, r9, r2
    mov r5, #4
    mov r6, #14
    bl display_draw_text
    pop {pc}
.align 4
.pool
bm_header:
    .ascii "KORG SYSTEM FILE"
    .ascii "E2S"
    .byte 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0
    .ascii "SYSTEM"
    .byte 0, 0
bm_folder:
    .asciz "SD:KORG/blechtribe/System"
bm_ext:
    .asciz ".vsb"
bm_t_title:
    .asciz "START FROM CARD"
bm_t_mark:
    .asciz ">"
bm_t_menu:
    .asciz "MENU: START"
bm_t_exit:
    .asciz "EXIT: USUAL FIRMWARE"
bm_t_start:
    .asciz "START FIRMWARE"
bm_t_sure:
    .asciz "Are You Sure ?"
bm_t_write:
    .asciz "MENU OR WRITE: YES"
bm_t_no:
    .asciz "EXIT: NO"
bm_t_loading:
    .asciz "LOADING..."
bm_t_usual:
    .asciz "STARTING AS USUAL"
bm_t_none:
    .asciz "NO FIRMWARE ON CARD"
bm_t_read:
    .asciz "CARD READ ERROR"
bm_t_size:
    .asciz "FILE HAS WRONG SIZE"
bm_t_kind:
    .asciz "WRONG FIRMWARE FILE"
.align 4
bootmenu_end:
