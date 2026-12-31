; USB AUDIO (FEATURES of the BLECH menu, off by default): a second USB interface only for GELUMPE, class FF with one bulk IN
; endpoint (EP2, 16 bit stereo, 48000 frames a second), next to Korg's MIDI interface 0 on EP1 (docs/hintergrund/usb.md).
; Korg's driver knows EP0 and EP1. Five hooks add the rest: the endpoint setup of a bus reset, the interrupt handler, the two
; dispatchers of control requests and the 2 ms tick of PeriodicTask.
; The setting works from the next power-on: the firmware shows itself on the bus 240 ms before the settings are read, so
; ua_start takes the pull-up off for UA_OFF_MS and the host enrols the device again with both interfaces. While UA_ON is not
; 1 (setting off, EXIT held at power-on, before the settings are read) every hook goes straight on in Korg's code.
; The sender never waits: a frame the host does not fetch in time is left out and counted (UA_LOST).
; The sound comes from the task in script_usb_sound.s. Without it the device sends silence at the same rate, so a computer that
; begins to read is noticed (UL_SEEN).
.equ UA_ON, 0                   ; 1 while the device enrols with interface 1; FF at power-on is not
.equ UA_SET, 4                  ; the setting, 1 on (menu_settings_load, the page USB AUDIO)
.equ UA_RUN, 8                  ; 1 while a host has the device configured
.equ UA_OFF, 12                 ; 1 while the pull-up is off
.equ UA_LAST, 16                ; the OS tick the frames are counted up to (at UA_OFF: when the pull-up went off)
.equ UA_MADE, 20                ; frames made
.equ UA_SENT, 24                ; frames put into the FIFO or left out, of the same count
.equ UA_LOST, 28                ; frames left out since the host configured the device
.equ UA_STATUS, 32              ; 2 bytes: the answer to GET_STATUS and GET_INTERFACE
.equ UA_CONFIG, 36              ; the configuration descriptor as sent: Korg's 83 bytes and the 16 of ua_interface
.equ UA_OFF_MS, 200
.equ UA_KEEP, 4800              ; frames that may wait: 100 ms
.equ UA_USB, 0x01E00000
.equ UA_EP2, 0x01E00520         ; EP2's TXMAXP, TXCSR at +2
.equ UA_FIFO2, 0x01E00428
.equ UA_FIFO_AT, 136            ; EP2's place in the FIFO RAM in 8 bytes: behind EP0 (64), EP1 out and in (512 each)
.equ UA_FIFO_SIZE, 0x16         ; 512 bytes, double buffered
.equ UA_IRQ, 4                  ; EP2 sent a packet: bit 2 of the wrapper's and the core's interrupt registers
.equ UA_VENDOR, 0x22            ; the request of Microsoft's descriptors: the vendor request Korg's dispatcher passes on
.equ UA_TABLE, 0xC00A40B4       ; Korg's descriptors: the device and +4 the configuration at Full Speed, +8 and +0xC at High Speed

; Once at the start, behind the settings (menu_arm_load).
ua_start:
    ldr r3, =USB_AUDIO
    ldr r0, [r3, #UA_SET]
    cmp r0, #1
    bxne lr
    mov r1, #0
    str r1, [r3, #UA_RUN]
    str r0, [r3, #UA_OFF]
    add r2, r3, #UL_ANSWER
    mov r12, #UL_END-UL_ANSWER
ua_start_clear:
    str r1, [r2], #4
    subs r12, r12, #4
    bne ua_start_clear
    ldr r1, =LM_OS_TICKS
    ldr r1, [r1]
    str r1, [r3, #UA_LAST]
    ldr r2, =UA_USB+0x400
    .word 0xE10FC000            ; mrs r12, cpsr
    orr r1, r12, #0x80
    .word 0xE121F001            ; msr cpsr_c, r1: IRQ off
    ldrb r1, [r2, #1]           ; POWER: SOFTCONN off
    bic r1, r1, #0x40
    strb r1, [r2, #1]
    str r0, [r3, #UA_ON]
    .word 0xE121F00C            ; msr cpsr_c, r12
    bx lr

; ---- PeriodicTask, every 2 ms: in place of bl 0xC0025568
ua_tick_hook:
    push {r0, r1}
    ldr r1, =USB_AUDIO
    ldr r0, [r1]
    cmp r0, #1
    bleq ua_tick
    pop {r0, r1}
    ldr lr, =0xC002A828
    ldr pc, =0xC0025568
ua_tick_hook_end:
.pool

ua_tick:
    push {r4-r6, lr}
    ldr r4, =USB_AUDIO
    ldr r5, =LM_OS_TICKS
    ldr r5, [r5]
    ldr r0, [r4, #UA_LAST]
    sub r0, r5, r0
    ldr r1, [r4, #UA_OFF]
    cmp r1, #1
    bne ua_tick_frames
    cmp r0, #UA_OFF_MS
    poplo {r4-r6, pc}
    mov r1, #0
    str r1, [r4, #UA_OFF]
    str r5, [r4, #UA_LAST]
    ldr r2, =UA_USB+0x400
    .word 0xE10F6000            ; mrs r6, cpsr
    orr r1, r6, #0x80
    .word 0xE121F001            ; msr cpsr_c, r1
    ldrb r1, [r2, #1]
    orr r1, r1, #0x40
    strb r1, [r2, #1]
    .word 0xE121F006            ; msr cpsr_c, r6
    pop {r4-r6, pc}
ua_tick_frames:
    ldr r1, [r4, #UL_TASK]
    cmp r1, #1
    beq ua_tick_count
    mov r6, r0
    bl ul_task_start
    mov r0, r6
ua_tick_count:
    .word 0xE10F6000            ; mrs r6, cpsr
    orr r1, r6, #0x80
    .word 0xE121F001            ; msr cpsr_c, r1: the interrupt handler sends too
    str r5, [r4, #UA_LAST]
    ldr r1, [r4, #UL_STATE]
    cmp r1, #UL_SOUND           ; then ul_poll counts them
    ldrne r1, [r4, #UA_MADE]
    addne r0, r0, r0, lsl #1    ; 48 frames a tick
    addne r1, r1, r0, lsl #4
    strne r1, [r4, #UA_MADE]
    bl ua_send
    .word 0xE121F006            ; msr cpsr_c, r6
    pop {r4-r6, pc}

; Fills EP2 as long as a buffer is free and a whole packet is there. IRQ off or in the USB interrupt.
ua_send:
    push {r4-r9, lr}
    ldr r4, =USB_AUDIO
    ldr r0, [r4, #UA_RUN]
    cmp r0, #1
    popne {r4-r9, pc}
    ldr r5, =UA_EP2
    ldrh r9, [r5]
    movs r9, r9, lsr #2         ; frames a packet: 0 from a bus reset until ua_ep_hook ran, the loop below would never end
    popeq {r4-r9, pc}
ua_send_next:
    ldrh r0, [r5, #2]
    tst r0, #0x11               ; TXPKTRDY: no buffer free; SENDSTALL: halted
    popne {r4-r9, pc}
    ldr r0, [r4, #UL_CLICK]
    cmp r0, #0
    bne ua_send_click
    ldr r0, [r4, #UA_MADE]
    ldr r6, [r4, #UA_SENT]
    sub r0, r0, r6
    cmp r0, r9
    poplo {r4-r9, pc}
    cmp r0, #UA_KEEP
    bls ua_send_packet
    sub r0, r0, r9              ; too late for these: go on with the newest packet
    add r6, r6, r0
    ldr r1, [r4, #UA_LOST]
    add r1, r1, r0
    str r1, [r4, #UA_LOST]
ua_send_packet:
    ldr r2, =UA_FIFO2
    ldr r3, =UL_RING
    ldr r7, [r4, #UL_STATE]
    mov r8, r9
ua_send_frame:
    mov r0, r6, lsl #19         ; its place in UL_FRAMES
    cmp r7, #UL_SOUND
    ldreq r0, [r3, r0, lsr #17]
    movne r0, #0
    str r0, [r2]
    add r6, r6, #1
    subs r8, r8, #1
    bne ua_send_frame
    str r6, [r4, #UA_SENT]
ua_send_ready:
    ldr r0, =0x2001             ; MODE (transmit) and TXPKTRDY
    strh r0, [r5, #2]
    b ua_send_next
ua_send_click:                  ; a packet of 8 bytes between the full ones: UL_CLICK_MARK, then how many frames further on the click is
    ldr r2, =UA_FIFO2
    str r0, [r2]
    ldr r0, [r4, #UL_CLICK+4]
    ldr r6, [r4, #UA_SENT]
    sub r0, r0, r6
    str r0, [r2]
    mov r0, #0
    str r0, [r4, #UL_CLICK]
    b ua_send_ready
.pool

; ---- the USB interrupt handler, behind EOIR: in place of mov r3, #0. The sources it read are at [fp, #-0xc]; its own loop
; leaves bit 2 alone.
ua_irq_hook:
    ldr r3, [fp, #-0xC]
    tst r3, #UA_IRQ
    blne ua_sent
    mov r3, #0
    ldr pc, =0xC0020118
.pool

ua_sent:
    ldr r1, =LM_OS_TICKS
    ldr r1, [r1]
    ldr r0, =USB_AUDIO
    ldr r2, [r0, #UL_TAKEN]
    cmp r2, #UL_FIFO
    streq r1, [r0, #UL_SEEN]
    addlo r2, r2, #1
    strlo r2, [r0, #UL_TAKEN]
    b ua_send
.pool

; ---- the endpoint setup of a bus reset, r0 = UA_USB: Korg's for EP1, then EP2
ua_ep_hook:
    push {r4, lr}
    bl ua_ep_korg
    ldr r4, =USB_AUDIO
    ldr r0, [r4]
    cmp r0, #1
    popne {r4, pc}
    bl ua_stop
    ldr r3, =UA_USB+0x400
    ldrb r12, [r3, #0xE]        ; INDEX
    mov r0, #2
    strb r0, [r3, #0xE]
    mov r0, #UA_FIFO_SIZE
    strb r0, [r3, #0x62]        ; TXFIFOSZ
    mov r0, #UA_FIFO_AT
    strh r0, [r3, #0x64]        ; TXFIFOADDR
    strb r12, [r3, #0xE]
    ldrb r0, [r3, #1]           ; POWER, bit 4: High Speed
    tst r0, #0x10
    mov r0, #64
    movne r0, #512
    ldr r1, =UA_EP2
    strh r0, [r1]
    ldrh r0, [r3, #6]           ; INTRTXE
    orr r0, r0, #UA_IRQ
    strh r0, [r3, #6]
    bl ua_flush
    pop {r4, pc}
ua_ep_korg:
    push {fp, lr}
    ldr pc, =0xC0019974

; EP2 empty, its data toggle at DATA0, not halted. The flush goes out twice for the two buffers.
ua_flush:
    ldr r1, =UA_EP2
    ldr r0, =0x2048
    strh r0, [r1, #2]
    strh r0, [r1, #2]
    bx lr

ua_stop:
    ldr r1, =USB_AUDIO
    mov r0, #0
    str r0, [r1, #UA_RUN]
    ldr r1, =UA_USB
    mov r0, #UA_IRQ
    str r0, [r1, #0x34]         ; INTMSKCLRR
    bx lr

ua_run:
    push {lr}
    bl ua_flush
    ldr r1, =USB_AUDIO
    mov r0, #0
    str r0, [r1, #UA_LOST]
    str r0, [r1, #UL_TAKEN]
    ldr r0, [r1, #UA_MADE]      ; ul_poll may be at it: only what waits is dropped
    str r0, [r1, #UA_SENT]
    ldr r0, =LM_OS_TICKS
    ldr r0, [r0]
    str r0, [r1, #UA_LAST]
    sub r0, r0, #UL_AWAY
    str r0, [r1, #UL_SEEN]
    mov r0, #1
    str r0, [r1, #UA_RUN]
    ldr r1, =UA_USB
    mov r0, #UA_IRQ
    str r0, [r1, #0x30]         ; INTMSKSETR
    pop {pc}
.pool

; ---- the dispatcher of control requests, r0 = the class object, r1 = the 8 bytes of the request: the ones without an answer
; for interface 1 and EP2. Korg's stalls them, and asserts on an endpoint above 1.
ua_setup_hook:
    ldr r2, =USB_AUDIO
    ldr r2, [r2]
    cmp r2, #1
    bne ua_setup_korg
    ldrb r2, [r1]
    ldrb r3, [r1, #1]
    cmp r2, #0
    cmpeq r3, #9
    beq ua_setup_config
    ldrb r12, [r1, #4]
    cmp r2, #1                  ; interface 1
    cmpeq r12, #1
    beq ua_setup_interface
    cmp r2, #2
    cmpeq r12, #0x82
    beq ua_setup_endpoint
ua_setup_korg:
    push {fp, lr}
    ldr pc, =0xC00231EC
ua_setup_config:                ; SET_CONFIGURATION: Korg's own answers it
    push {r0, r1, r2, lr}
    ldrb r2, [r1, #2]
    cmp r2, #1
    bne ua_setup_unset
    bl ua_run
    pop {r0, r1, r2, lr}
    b ua_setup_korg
ua_setup_unset:
    bl ua_stop
    pop {r0, r1, r2, lr}
    b ua_setup_korg
ua_setup_interface:             ; SET_INTERFACE: only setting 0
    push {r4-r6, lr}
    mov r6, #0
    cmp r3, #11
    bne ua_setup_answer
    ldrb r12, [r1, #2]
    cmp r12, #0
    bne ua_setup_answer
    b ua_setup_clear
ua_setup_endpoint:              ; CLEAR_FEATURE and SET_FEATURE: ENDPOINT_HALT
    push {r4-r6, lr}
    mov r6, #0
    ldrb r12, [r1, #2]
    cmp r12, #0
    bne ua_setup_answer
    cmp r3, #1
    beq ua_setup_clear
    cmp r3, #3
    bne ua_setup_answer
    mov r6, #1
    ldr r12, =UA_EP2
    ldr lr, =0x2010             ; SENDSTALL
    strh lr, [r12, #2]
    b ua_setup_answer
ua_setup_clear:
    mov r6, #1
    mov r4, r0
    mov r5, r1
    bl ua_flush
    mov r0, r4
    mov r1, r5
ua_setup_answer:                ; r6: 1 done, 0 stall
    ldr r4, [r0, #4]
    ldrb r2, [r1, #1]
    ldrb r1, [r1]
    mov r0, r4
    ldr r12, =0xC0020D4C        ; the request on its way
    blx r12
    mov r0, r4
    cmp r6, #1
    ldreq r12, =0xC0020D90
    ldrne r12, =0xC0020DB8
    blx r12
    mov r0, r4
    ldr r12, =0xC0020D24        ; the next stage: status
    blx r12
    mov r0, r6
    pop {r4-r6, pc}

; ---- the dispatcher of the answers, same arguments: the configuration with interface 1, the state of interface 1 and EP2, and
; Microsoft's descriptors, which give interface 1 the driver WinUSB
ua_answer_hook:
    ldr r2, =USB_AUDIO
    ldr r12, [r2]
    cmp r12, #1
    bne ua_answer_korg
    push {r4-r7, lr}
    mov r4, r0
    mov r5, r1
    mov r6, r2
    ldrb r2, [r5]
    ldrb r3, [r5, #1]
    ldrb r12, [r5, #4]
    cmp r2, #0x80
    cmpeq r3, #6
    beq ua_answer_descriptor
    cmp r2, #0x81
    cmpeq r12, #1
    beq ua_answer_interface
    cmp r2, #0x82
    cmpeq r12, #0x82
    beq ua_answer_endpoint
    cmp r3, #UA_VENDOR
    bne ua_answer_pass
    and r3, r2, #0xFE
    cmp r3, #0xC0
    bne ua_answer_pass
    cmp r12, #1
    beq ua_answer_sound
    ldr r2, =ua_ms_driver
    mov r3, #40
    cmp r12, #4
    beq ua_answer_send
    ldr r2, =ua_ms_guid
    mov r3, #146
    cmp r12, #5
    beq ua_answer_send
ua_answer_pass:
    mov r0, r4
    mov r1, r5
    pop {r4-r7, lr}
ua_answer_korg:
    push {fp, lr}
    ldr pc, =0xC00234A4
ua_answer_sound:                ; interface 1: version, state, channels, 0, then gaps, frames left out, frames made (32 bit each)
    ldr r0, [r6, #UL_STATE]
    mov r0, r0, lsl #8
    orr r0, r0, #1
    orr r0, r0, #UL_CHANNELS << 16
    add r2, r6, #UL_ANSWER
    str r0, [r2]
    ldr r0, [r6, #UL_GAPS]
    str r0, [r2, #4]
    ldr r0, [r6, #UA_LOST]
    str r0, [r2, #8]
    ldr r0, [r6, #UA_MADE]
    str r0, [r2, #12]
    mov r3, #16
    b ua_answer_send
ua_answer_descriptor:
    ldrb r0, [r5, #3]
    ldrb r1, [r5, #2]
    cmp r0, #3
    cmpeq r1, #0xEE
    ldreq r2, =ua_ms_string
    moveq r3, #18
    beq ua_answer_send
    cmp r1, #0
    bne ua_answer_pass
    cmp r0, #1
    beq ua_answer_device
    cmp r0, #2
    bne ua_answer_pass
    ldr r0, [r4, #4]
    ldrb r0, [r0, #0x58]        ; High Speed
    cmp r0, #0
    ldr r1, =UA_TABLE
    ldrne r1, [r1, #0xC]
    ldreq r1, [r1, #4]
    add r2, r6, #UA_CONFIG
    ldrb r3, [r1, #2]
    bl ua_copy
    ldr r1, =ua_interface
    mov r3, #16
    bl ua_copy
    cmp r0, #0
    moveq r1, #64               ; EP2's packets at Full Speed
    strbeq r1, [r2, #-3]
    moveq r1, #0
    strbeq r1, [r2, #-2]
    add r2, r6, #UA_CONFIG
    ldrb r3, [r2, #2]
    add r3, r3, #16
    strb r3, [r2, #2]
    mov r1, #2
    strb r1, [r2, #4]
    b ua_answer_send
ua_answer_device:               ; Korg's, as release 1.01: Windows asks for Microsoft's descriptors only once for a release and keeps a no
    ldr r0, [r4, #4]
    ldrb r0, [r0, #0x58]        ; High Speed
    cmp r0, #0
    ldr r1, =UA_TABLE
    ldrne r1, [r1, #8]
    ldreq r1, [r1]
    add r2, r6, #UA_CONFIG
    mov r3, #18
    bl ua_copy
    mov r0, #1
    strb r0, [r2, #-6]
    sub r2, r2, #18
    mov r3, #18
    b ua_answer_send
ua_answer_interface:            ; GET_STATUS, GET_INTERFACE: 0
    mov r0, #0
    cmp r3, #0
    moveq r3, #2
    beq ua_answer_status
    cmp r3, #10
    bne ua_answer_pass
    mov r3, #1
    b ua_answer_status
ua_answer_endpoint:             ; GET_STATUS: halted or not
    cmp r3, #0
    bne ua_answer_pass
    ldr r0, =UA_EP2
    ldrh r0, [r0, #2]
    mov r0, r0, lsr #4
    and r0, r0, #1
    mov r3, #2
ua_answer_status:
    str r0, [r6, #UA_STATUS]
    add r2, r6, #UA_STATUS
ua_answer_send:                 ; r2 = the bytes, r3 = how many: at most what the host asked for
    ldrb r0, [r5, #6]
    ldrb r1, [r5, #7]
    orr r0, r0, r1, lsl #8
    cmp r3, r0
    movhi r3, r0
    ldr r0, [r4, #4]
    mov r1, #0
    ldr r12, =0xC001FDD0
    blx r12
    mov r0, #1
    pop {r4-r7, pc}

; r3 bytes from r1 to r2, both behind them after it. Clobbers r12.
ua_copy:
    ldrb r12, [r1], #1
    strb r12, [r2], #1
    subs r3, r3, #1
    bne ua_copy
    bx lr
.pool
ua_interface:                   ; interface 1: class FF, EP2 in, bulk, 512 bytes
    .byte 9, 4, 1, 0, 1, 0xFF, 0, 0, 0
    .byte 7, 5, 0x82, 2, 0, 2, 0
ua_ms_string:                   ; string 0xEE, "MSFT100" and the request of the next two
    .byte 18, 3, 0x4D, 0, 0x53, 0, 0x46, 0, 0x54, 0, 0x31, 0, 0x30, 0, 0x30, 0, UA_VENDOR, 0
ua_ms_driver:                   ; extended compat ID: interface 1 is "WINUSB"
    .byte 40, 0, 0, 0, 0, 1, 4, 0, 1, 0, 0, 0, 0, 0, 0, 0
    .byte 1, 1, 0x57, 0x49, 0x4E, 0x55, 0x53, 0x42, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0
ua_ms_guid:                     ; extended properties: DeviceInterfaceGUIDs, which a program finds the interface by
    .byte 146, 0, 0, 0, 0, 1, 5, 0, 1, 0, 136, 0, 0, 0, 7, 0, 0, 0, 42, 0
    .byte 68, 0, 101, 0, 118, 0, 105, 0, 99, 0, 101, 0, 73, 0, 110, 0, 116, 0, 101, 0
    .byte 114, 0, 102, 0, 97, 0, 99, 0, 101, 0, 71, 0, 85, 0, 73, 0, 68, 0, 115, 0
    .byte 0, 0, 80, 0, 0, 0, 123, 0, 56, 0, 66, 0, 51, 0, 55, 0, 68, 0, 70, 0
    .byte 51, 0, 51, 0, 45, 0, 48, 0, 56, 0, 69, 0, 54, 0, 45, 0, 52, 0, 54, 0
    .byte 49, 0, 52, 0, 45, 0, 66, 0, 67, 0, 54, 0, 70, 0, 45, 0, 66, 0, 55, 0
    .byte 56, 0, 50, 0, 54, 0, 70, 0, 65, 0, 68, 0, 53, 0, 68, 0, 50, 0, 48, 0
    .byte 125, 0, 0, 0, 0, 0
.align 4
ua_end:
