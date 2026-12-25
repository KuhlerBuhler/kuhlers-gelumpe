; A long SysEx reply over USB (32 KiB of a file, 37 KiB on the line, about 105 ms) must not hold up the sequencer. Korg's send routine
; keeps the USB ring's lock until the last byte is in the ring, and every note also goes out over USB: SeqTask waited for the lock, up
; to the whole reply, and its tick (0xC005E914) makes up for 96 units at most, so notes were lost. TX_BEGIN also stops the MIDI clock
; on every port (CLOCK_OUT + 5, bit 0) (docs/hintergrund/usb.md, "Pattern beim Lesen").
; While a reply goes out over USB, UR_SENDING holds the USB ring. A short message (note, CC, start) for that ring then goes into
; UR_QUEUE, in order, and out right behind the reply: put into the ring at once it would break the SysEx. When the queue is full its
; sender sleeps until the reply is through. The MIDI clock runs on over DIN; for USB it is left out until the reply is through.
; Korg's note start drops a note when the fuller of the two output rings is over 80 percent full. The USB ring is full for the whole reply, so
; meanwhile the DIN ring alone counts, and the reply only ends for UR_SENDING when the USB ring is down to half.
; The first sender owns the state; a second task that sends SysEx meanwhile waits at the ring's lock, as before.
.equ USB_RING, 0xC034040C
.equ RING_PUT, 0xC0024BF4               ; (ring, bytes, count): takes the ring's lock, waits for room; tasks only
.equ RING_PUT_CLOCK, 0xC00251A8         ; (ring, byte): the same for the timer interrupt, without the lock
.equ CLOCK_OUT, 0xC033E67C
.equ CLOCK_OUT_ON, 0xC0025E50
.equ CLOCK_OUT_OFF, 0xC0025E24
.equ UR_NOTE3, 0xC0027788               ; the USB half of the three senders of 3, 2 and 1 bytes: bl RING_PUT
.equ UR_NOTE2, 0xC00277C4
.equ UR_NOTE1, 0xC0027820
.equ UR_REPLY, 0xC0027850               ; Korg's sender of a buffer: beq for port 2, USB
.equ UR_NOTE_FILL, 0xC005B434           ; Korg's note start: bl RING_FILL, over 80 the note is dropped
.equ RING_FILL, 0xC0027E3C              ; (MIDI object, port): how full the output ring is in percent; port 1 DIN, 2 USB, 0 the fuller one
.equ RING_COUNT, 0x14                   ; halfwords in a ring: the bytes in it, its size
.equ RING_SIZE, 0x16
.equ UR_DRAIN_MS, 50                    ; a computer that stops reading must not hold the task for longer
.equ UR_SENDING, USB_REPLY              ; USB_RING while a reply goes out, anything else (FF at power-on) is none
.equ UR_COUNT, 4                        ; how many messages the queue got since the reply began
.equ UR_QUEUE, 8                        ; UR_MAX entries: up to three bytes, the count in the fourth
.align 4

; r0 = the ring, r1 = the bytes, r2 = their count, Z = the port is USB; {r3, r4, r5, lr} are on the stack
usb_reply_hook:
    beq ur_usb
    ldr r12, =UR_REPLY + 4
    bx r12
ur_usb:
    ldr r4, =UR_SENDING
    ldr r3, [r4]
    cmp r3, r0
    bne ur_own
    pop {r3, r4, r5, lr}
    b RING_PUT
ur_own:
    push {r6, r7}
    push {r0-r3}
    mov r5, #0
    str r5, [r4, #UR_COUNT]
    str r0, [r4]
    ldr r0, =CLOCK_OUT
    ldrb r6, [r0, #5]
    bl CLOCK_OUT_ON
    pop {r0-r3}
    bl RING_PUT
    mov r7, #UR_DRAIN_MS
ur_drain:
    ldr r3, =USB_RING
    ldrh r2, [r3, #RING_COUNT]
    ldrh r3, [r3, #RING_SIZE]
    cmp r3, r2, lsl #1
    bhs ur_next
    mov r0, #1
    bl OS_WAIT
    subs r7, r7, #1
    bne ur_drain
ur_next:
    .word 0xE10F3000 ; mrs r3, cpsr
    orr r1, r3, #0x80
    .word 0xE121F001 ; msr cpsr_c, r1
    ldr r2, [r4, #UR_COUNT]
    mov r1, #0
    cmp r5, r2
    strhs r1, [r4]
    .word 0xE121F003 ; msr cpsr_c, r3
    bhs ur_done
    add r1, r4, #UR_QUEUE
    add r1, r1, r5, lsl #2
    ldrb r2, [r1, #3]
    ldr r0, =USB_RING
    bl RING_PUT
    add r5, r5, #1
    b ur_next
ur_done:
    tst r6, #1
    bne ur_back
    ldr r0, =CLOCK_OUT
    bl CLOCK_OUT_OFF
ur_back:
    pop {r6, r7}
    pop {r3, r4, r5, pc}

usb_note3_hook:
    ldr lr, =UR_NOTE3 + 4
    b usb_short
usb_note2_hook:
    ldr lr, =UR_NOTE2 + 4
    b usb_short
usb_note1_hook:
    ldr lr, =UR_NOTE1 + 4
; r0 = the ring, r1 = the bytes, r2 = their count (1 to 3)
usb_short:
    ldr r12, =UR_SENDING
    ldr r3, [r12]
    cmp r3, r0
    bne RING_PUT
    push {r4, r5, r6, lr}
    .word 0xE10F6000 ; mrs r6, cpsr
    orr r3, r6, #0x80
    .word 0xE121F003 ; msr cpsr_c, r3
    ldr r3, [r12]                       ; the reply may have ended since
    cmp r3, r0
    bne ur_direct
    ldr r4, [r12, #UR_COUNT]
    cmp r4, #UR_MAX
    bhs ur_full
    add r3, r12, r4, lsl #2
    strb r2, [r3, #UR_QUEUE + 3]
ur_copy:
    subs r2, r2, #1
    ldrb r5, [r1, r2]
    add r3, r3, r2
    strb r5, [r3, #UR_QUEUE]
    sub r3, r3, r2
    bne ur_copy
    add r4, r4, #1
    str r4, [r12, #UR_COUNT]
    .word 0xE121F006 ; msr cpsr_c, r6
    pop {r4, r5, r6, pc}
ur_direct:
    .word 0xE121F006 ; msr cpsr_c, r6
    pop {r4, r5, r6, lr}
    b RING_PUT
ur_full:
    .word 0xE121F006 ; msr cpsr_c, r6
    push {r0-r3}
    mov r0, #1
    bl OS_WAIT
    pop {r0-r3}
    pop {r4, r5, r6, lr}
    b usb_short

; r0 = the MIDI object, r1 = 0: the fuller ring
note_fill_hook:
    ldr lr, =UR_NOTE_FILL + 4
    ldr r2, =UR_SENDING
    ldr r2, [r2]
    ldr r3, =USB_RING
    cmp r2, r3
    moveq r1, #1
    b RING_FILL

; The timer interrupt's clock, start and stop byte for the USB ring: r0 = the ring, r1 = the byte.
usb_clock_hook:
    ldr r2, =UR_SENDING
    ldr r2, [r2]
    cmp r2, r0
    bne RING_PUT_CLOCK
    and r2, r1, #0xFF
    cmp r2, #0xF8
    bne RING_PUT_CLOCK
    bx lr
.pool
usb_clock_end:
