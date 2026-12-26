; USB AUDIO, the sound itself: a task of our own copies the DSP's capture ring into UL_RING, ua_send (script_usb_audio.s) sends it.
; Korg's DSP command 0x37 writes one word per frame into a ring of 100 ms, from the word its source pointer names; the command sets
; the input, ul_begin then points it at the master (UL_CAPTURE, script_usb_sound_sampler.s and _synth.s). No DSP code is added.
; A task of its own, as the ring wants a reader every UL_LATE ms: while a file goes over USB, CommandTask stands still for up to
; 120 ms and UiTask for up to 151 ms (measured in the emulator). It takes the place of Korg's StartupTask, which has ended by then,
; with its 9 KiB stack. Priority 0: Korg's USB task has it too and computes for up to 129 ms at a stretch while it takes in a file, so
; ul_priority puts that one to 1 while the sound runs. The order of Korg's own tasks stays.
; The sound runs while a computer reads EP2. The capture is given up for a plugin's korg.audio and for Korg's sampling; the
; computer then gets silence, and the sound comes back by itself.
; The reader comes from the native recording (pull request 675, tools/patch/recording_reader.s there).
.equ UL_ANSWER, 0x88            ; 16 bytes: the answer to a computer's question (ua_answer_sound)
.equ UL_TASK, 0xA0              ; 1 once the task was started
.equ UL_STATE, 0xA4             ; UL_WAITING and so on
.equ UL_SEEN, 0xA8              ; the tick at which the computer last took a packet
.equ UL_FIFO, 3                 ; the first two only fill the double buffer, also when nobody reads
.equ UL_GAPS, 0xAC              ; how often the task came too late for the ring
.equ UL_CURSOR, 0xB0            ; the DSP address of the next frame to read
.equ UL_TICK, 0xB4              ; the tick of the last read
.equ UL_TAKEN, 0xB8             ; packets the controller took since the host configured the device, up to UL_FIFO
.equ UL_PORT, 0xBC              ; 1 once the host port did not answer: nothing more goes to the DSP until power-off
.equ UL_INFO, 0xC0              ; the DSP's capture state as read, UL_INFO_HALFWORDS: +0 on, +4 the ring's size, +8 where it writes,
                                ; +12 the source, +40 (Sampler) Korg's sampling
.equ UL_TEMP, 0xEC
.equ UL_ZERO, 0xF0              ; the count of frames at tick 0, as the last read shows it; 0 before the first one
.equ UL_CLICK, 0xF4             ; 8 bytes: UL_CLICK_MARK of a click that is not sent yet, else 0, and its place in the count of frames
.equ UL_CLICK_MARK, 0x004B4C43  ; "CLK", bit 24 on the first beat of a bar
.equ UL_TINIB, 0x100            ; the kernel's description of the task, 8 words
.equ UL_END, 0x120
.equ UL_WAITING, 0              ; nobody reads
.equ UL_SOUND, 1
.equ UL_BLOCKED, 2              ; somebody else has the capture
.equ UL_NO_TAP, 3               ; the DSP has no word to capture (a blue without blue-resampling-dsp)
.equ UL_ERROR, 4                ; UL_PORT
.equ UL_PERIOD, 20              ; ms between two reads
.equ UL_AWAY, 2000              ; ms without a packet taken: nobody reads
.equ UL_PRIORITY, 0
.equ UL_DSP_BYTES, 19200        ; the DSP's ring, 192 bytes a ms
.equ UL_GUARD, 1024             ; bytes left unread behind the DSP's pointer
.equ UL_LATE, 89                ; (UL_DSP_BYTES - 2 * UL_GUARD) / 192: a read later than this may have lost frames
.equ UL_CHUNK, 4096
.equ UL_FRAMES, 8192            ; UL_RING in frames of 4 bytes: more than UA_KEEP and a chunk
.equ UL_ACK, 40                 ; ms the DSP gets to take the start command
.equ UL_AS_READ, 0
.equ UL_STEREO, 1               ; the DSP has the left channel in the upper half, USB wants it first
.equ UL_MONO, 2                 ; the upper half on both channels
.equ UL_HOST, 0x60000000
.equ UL_FETCH_TICKS, 100
.equ UL_FETCH_POLLS, 0x100000
.equ UL_KERNEL_ACTIVATE, 0xC00003D8     ; (control block), interrupts off: puts a task that rests into the ready queue
.equ UL_TCB, 0xC06A24E4         ; StartupTask's control block: +8 its description, +0xC its state, 0 at rest, +0xD its priority
.equ UL_USB_TCB, 0xC06A2584     ; the USB task's
.equ UL_BUSY, 0x21              ; of its state: ready to run, or in a queue sorted by priority
.equ UL_VOICE_TCB, 0xC06A25E4   ; VoiceTask's
.equ UL_LOCK_COUNT, 0xC06A2480  ; of the DSP's lock: 0 while a task has it
.equ UL_KERNEL_QUEUE, 0xC00018F0        ; (control block), interrupts off: into the ready queue of its priority
.equ UL_KERNEL_UNQUEUE, 0xC0001978      ; the same out of it
.equ UL_FW_WRITE_RAW, 0xC00146B4
.equ UL_FW_GET, 0xC0015C98
.equ UL_FW_LOCK, 0xC0000D80
.equ UL_FW_UNLOCK, 0xC0000CA8

; From PeriodicTask. The new task goes first, from the kernel's next switch on.
ul_task_start:
    push {r4, lr}
    ldr r0, =UL_TCB
    ldrb r1, [r0, #0xC]
    cmp r1, #0
    popne {r4, pc}
    .word 0xE10F4000            ; mrs r4, cpsr
    orr r1, r4, #0x80
    .word 0xE121F001            ; msr cpsr_c, r1
    ldr r1, [r0, #8]
    ldr r2, =USB_AUDIO+UL_TINIB
    mov r3, #8
ul_task_copy:
    ldr r12, [r1], #4
    str r12, [r2], #4
    subs r3, r3, #1
    bne ul_task_copy
    sub r2, r2, #32
    ldr r3, =ul_task
    str r3, [r2, #8]
    mov r3, #UL_PRIORITY
    str r3, [r2, #0xC]
    strb r3, [r0, #0xD]
    str r2, [r0, #8]
    ldr r2, =USB_AUDIO
    mov r3, #1
    str r3, [r2, #UL_TASK]
    bl UL_KERNEL_ACTIVATE
    .word 0xE121F004            ; msr cpsr_c, r4
    pop {r4, pc}

ul_task:
    ldr r4, =USB_AUDIO
ul_task_loop:
    bl ul_step
    bl ul_priority
    mov r0, #UL_PERIOD
    bl OS_WAIT
    b ul_task_loop

; r4 = USB_AUDIO in everything below
ul_priority:
    ldr r0, [r4, #UL_STATE]
    cmp r0, #UL_SOUND
    moveq r1, #UL_PRIORITY+1
    movne r1, #UL_PRIORITY
    ldr r2, =UL_USB_TCB
    .word 0xE10F3000            ; mrs r3, cpsr
    orr r0, r3, #0x80
    .word 0xE121F000            ; msr cpsr_c, r0
    ldrb r0, [r2, #0xC]
    tst r0, #UL_BUSY            ; then the next round does it
    bne ul_priority_kept
    strb r1, [r2, #0xD]
ul_priority_kept:
    .word 0xE121F003            ; msr cpsr_c, r3
    bx lr

ul_step:
    push {r5, lr}
    ldr r0, [r4, #UL_STATE]
    cmp r0, #UL_NO_TAP
    popeq {r5, pc}
    cmp r0, #UL_ERROR
    popeq {r5, pc}
    bl ul_wanted
    mov r5, r0
    ldr r0, [r4, #UL_STATE]
    cmp r0, #UL_SOUND
    beq ul_step_sound
    mov r0, r5
    cmp r5, #UL_SOUND
    bleq ul_begin
    bl ul_state
    pop {r5, pc}
ul_step_sound:
    cmp r5, #UL_SOUND
    bne ul_step_end
    bl ul_poll
    bl ul_state
    pop {r5, pc}
ul_step_end:
    bl ul_end
    mov r0, r5
    bl ul_state
    pop {r5, pc}

; r0 = the state to go on with. Silence and sound follow each other in one count of frames; what waits is dropped at the change.
ul_state:
    ldr r1, [r4, #UL_STATE]
    cmp r0, r1
    bxeq lr
    .word 0xE10F3000            ; mrs r3, cpsr
    orr r1, r3, #0x80
    .word 0xE121F001            ; msr cpsr_c, r1
    str r0, [r4, #UL_STATE]
    ldr r0, [r4, #UA_MADE]
    str r0, [r4, #UA_SENT]
    .word 0xE121F003            ; msr cpsr_c, r3
    bx lr

; -> r0 UL_WAITING, UL_BLOCKED, or UL_SOUND when a computer reads and the capture may be ours
ul_wanted:
    push {r5, lr}
    ldr r0, [r4, #UA_RUN]
    cmp r0, #1
    bne ul_wanted_no
    ldr r0, =LM_OS_TICKS
    ldr r0, [r0]
    ldr r1, [r4, #UL_SEEN]
    sub r0, r0, r1
    cmp r0, #UL_AWAY
    bhs ul_wanted_no
    bl ul_blocked
    cmp r0, #0
    moveq r0, #UL_SOUND
    movne r0, #UL_BLOCKED
    pop {r5, pc}
ul_wanted_no:
    mov r0, #UL_WAITING
    pop {r5, pc}
.pool

ul_info:
    push {r3, lr}
    ldr r0, =UL_DSP_STATE
    add r1, r4, #UL_INFO
    mov r2, #UL_INFO_HALFWORDS
    mov r3, #UL_AS_READ
    bl ul_fetch
    pop {r3, pc}

; -> r0 1 when UL_INFO shows our capture running
ul_ours:
    ldr r0, [r4, #UL_PORT]
    ldr r1, [r4, #UL_INFO+40]
    orrs r0, r0, r1
    bne ul_ours_no
    ldr r0, [r4, #UL_INFO]
    cmp r0, #1
    bne ul_ours_no
    ldr r0, [r4, #UL_INFO+4]
    ldr r1, =UL_DSP_BYTES
    cmp r0, r1
    ldreq r0, [r4, #UL_INFO+12]
    ldreq r1, =UL_CAPTURE
    cmpeq r0, r1
    bne ul_ours_no
    ldr r0, [r4, #UL_INFO+8]
    ldr r1, =UL_DSP_RING
    subs r0, r0, r1
    blo ul_ours_no
    ldr r1, =UL_DSP_BYTES
    cmp r0, r1
    bhs ul_ours_no
    tst r0, #3
    bne ul_ours_no
    mov r0, #1
    bx lr
ul_ours_no:
    mov r0, #0
    bx lr

; Starts the capture and points it at the master -> r0 the state
ul_begin:
    push {r5, r6, lr}
    bl ul_tap
    cmp r0, #0
    moveq r0, #UL_NO_TAP
    beq ul_begin_port
    bl ul_info
    ldr r0, [r4, #UL_INFO]
    ldr r1, [r4, #UL_INFO+40]
    orrs r0, r0, r1
    beq ul_begin_free
    bl ul_drop                  ; a capture of our own that a stop did not reach
    mov r0, #UL_BLOCKED
    b ul_begin_port
ul_begin_free:
    mov r0, #UL_ERROR
    ldr r1, [r4, #UL_PORT]
    cmp r1, #0
    bne ul_begin_port
    bl ul_start
    mov r5, #UL_ACK
ul_begin_wait:                  ; the DSP takes the command in its own time and sets the source then
    mov r0, #1
    bl OS_WAIT
    bl ul_info
    ldr r0, [r4, #UL_INFO]
    cmp r0, #1
    ldreq r0, [r4, #UL_INFO+12]
    ldreq r1, =UL_INPUT
    cmpeq r0, r1
    beq ul_begin_source
    subs r5, r5, #1
    bne ul_begin_wait
    b ul_begin_fail
ul_begin_source:
    ldr r0, =UL_CAPTURE
    str r0, [r4, #UL_TEMP]
    ldr r0, =UL_SOURCE
    bl ul_write
    ldr r0, =LM_OS_TICKS
    ldr r5, [r0]
    bl ul_info
    bl ul_ours
    cmp r0, #1
    bne ul_begin_fail
    str r5, [r4, #UL_TICK]
    ldr r0, [r4, #UL_INFO+8]
    str r0, [r4, #UL_CURSOR]
    mov r0, #0
    str r0, [r4, #UL_ZERO]
    mov r0, #UL_SOUND
    b ul_begin_port
ul_begin_fail:                  ; the start may still be on its way: the stop goes after it
    ldr r0, [r4, #UL_INFO]
    ldr r1, [r4, #UL_INFO+40]
    orrs r0, r0, r1
    bleq ul_stop
    bl ul_drop
    mov r0, #UL_BLOCKED
ul_begin_port:
    ldr r1, [r4, #UL_PORT]
    cmp r1, #0
    movne r0, #UL_ERROR
    pop {r5, r6, pc}

; Ends our capture, never somebody else's: UL_CAPTURE is the source only we set, UL_INPUT the one our start sets first
ul_end:
    push {r5, lr}
    bl ul_info
    bl ul_drop
    pop {r5, pc}
ul_drop:
    ldr r0, [r4, #UL_INFO]
    ldr r1, [r4, #UL_INFO+40]
    cmp r0, #1
    cmpeq r1, #0
    bxne lr
    ldr r0, [r4, #UL_INFO+12]
    ldr r1, =UL_CAPTURE
    cmp r0, r1
    bxne lr
    b ul_stop
.pool

; Everything the DSP wrote since the last read but UL_GUARD -> r0 the state
ul_poll:
    push {r5-r11, lr}
    ldr r0, =LM_OS_TICKS
    ldr r11, [r0]
    bl ul_info
    bl ul_ours
    cmp r0, #1
    bne ul_poll_lost
    ldr r7, =UL_DSP_RING+UL_DSP_BYTES
    ldr r8, [r4, #UL_INFO+8]
    ldr r6, [r4, #UL_CURSOR]
    ldr r9, [r4, #UL_TICK]
    sub r0, r11, r9
    cmp r0, #UL_LATE
    blo ul_poll_length
    bl ul_gap                   ; go on half a ring behind the DSP
    mov r9, r11
    sub r6, r8, #UL_DSP_BYTES/2
    ldr r0, =UL_DSP_RING
    cmp r6, r0
    addlo r6, r6, #UL_DSP_BYTES
ul_poll_length:
    subs r5, r8, r6
    addlo r5, r5, #UL_DSP_BYTES
    subs r5, r5, #UL_GUARD
    movlo r5, #0
ul_poll_chunk:
    cmp r5, #0
    beq ul_poll_done
    mov r10, #UL_CHUNK
    cmp r10, r5
    movhi r10, r5
    sub r0, r7, r6
    cmp r10, r0
    movhi r10, r0
    ldr r1, [r4, #UA_MADE]
    mov r1, r1, lsl #19         ; the frame's place in UL_FRAMES
    mov r1, r1, lsr #17
    rsb r0, r1, #UL_FRAMES*4
    cmp r10, r0
    movhi r10, r0
    ldr r0, =UL_RING
    add r1, r1, r0
    mov r0, r6
    mov r2, r10, lsr #1
    mov r3, #UL_LAYOUT
    bl ul_fetch
    ldr r0, [r4, #UL_PORT]
    cmp r0, #0
    bne ul_poll_lost
    add r6, r6, r10
    cmp r6, r7
    subhs r6, r6, #UL_DSP_BYTES
    ldr r0, [r4, #UA_MADE]
    add r0, r0, r10, lsr #2
    str r0, [r4, #UA_MADE]
    sub r5, r5, r10
    b ul_poll_chunk
ul_poll_done:
    str r6, [r4, #UL_CURSOR]
    str r11, [r4, #UL_TICK]
    subs r8, r8, r6             ; what the DSP was ahead at r11
    addlo r8, r8, #UL_DSP_BYTES
    ldr r0, [r4, #UA_MADE]
    add r0, r0, r8, lsr #2
    add r1, r11, r11, lsl #1    ; 48 frames a tick
    sub r0, r0, r1, lsl #4
    str r0, [r4, #UL_ZERO]
    ldr r0, =LM_OS_TICKS        ; the DSP may have gone over the oldest frames while they were copied
    ldr r0, [r0]
    sub r0, r0, r9
    cmp r0, #UL_LATE
    blhs ul_gap
    mov r0, #UL_SOUND
    pop {r5-r11, pc}
ul_poll_lost:
    ldr r0, [r4, #UL_PORT]
    cmp r0, #0
    movne r0, #UL_ERROR
    moveq r0, #UL_BLOCKED
    pop {r5-r11, pc}
ul_gap:
    ldr r0, [r4, #UL_GAPS]
    add r0, r0, #1
    str r0, [r4, #UL_GAPS]
    bx lr
.pool

; ---- Korg's metronome click, r0 = 1 on the first beat of a bar: SeqTask calls it for every click that is to be heard. The master does
; not have the click, so the computer makes its own: ua_send puts it into the stream, before the sound of its moment is read.
ul_click_hook:
    ldr r3, =USB_AUDIO
    ldr r1, [r3, #UL_STATE]
    cmp r1, #UL_SOUND
    ldreq r2, [r3, #UL_ZERO]
    cmpeq r2, #0
    beq ul_click_korg
    cmp r1, #UL_SOUND
    bne ul_click_korg
    ldr r1, =LM_OS_TICKS
    ldr r1, [r1]
    add r1, r1, r1, lsl #1
    add r2, r2, r1, lsl #4
    ldr r1, =UL_CLICK_MARK
    cmp r0, #0
    orrne r1, r1, #0x1000000
    add r3, r3, #UL_CLICK
    stmia r3, {r1, r2}          ; at once: the USB interrupt sends it
ul_click_korg:
    push {fp, lr}
    ldr pc, =0xC001419C
.pool

; One DSP read as Korg's 0xC001488C drives the host port, under the firmware's DSP lock (UL_FW_LOCK 1): wait for GPIO 6.1
; set and the port ready (0x80), seven control words with the count rounded up to whole 16-halfword groups, wait for the
; start (status bit 0 or GPIO 6.1 clear), then per group GPIO 6.1 clear and 16 data reads; the padded tail is read and
; dropped. One DSP command per call (Korg's 0xC0014AFC sends a remainder as a second one) and a tight loop instead of its
; -O0 code per halfword. Unlike Korg's read every wait is bounded (UL_FETCH_TICKS, UL_FETCH_POLLS from its first
; unready poll): each loop tests its condition first and only then ul_fetch_late, so a task switch alone cannot time it
; out. On a timeout the target keeps what was copied so far.
; r0 DSP byte address, r1 ARM target (word aligned for UL_STEREO), r2 halfwords to keep (1 to 65520, even unless
; UL_AS_READ), r3 layout, r4 the context. Keeps r4 to r11.
ul_fetch:
    ldr r12, [r4, #UL_PORT]
    cmp r12, #0
    bxne lr
    push {r4-r11, lr}
    sub sp, sp, #4                   ; [sp] polls left in the current wait, [sp, #4] the context
    mov r4, r0
    mov r5, r1
    mov r6, r2
    mov r7, r3
    bl ul_lock
    ldr r8, =UL_HOST                 ; what UL_FW_GET returns
    ldr r9, =GPIO_IN67
    mov r12, #0                      ; r12 0: the current wait has no deadline yet, r11 its start tick
ul_fetch_idle:
    ldr r0, [r9]
    tst r0, #2
    bne ul_fetch_ready
    bl ul_fetch_late
    b ul_fetch_idle
ul_fetch_ready:
    mov r12, #0
ul_fetch_port:
    .word 0xE1D800B2                 ; ldrh r0, [r8, #2]
    tst r0, #0x80
    bne ul_fetch_header
    bl ul_fetch_late
    b ul_fetch_port
ul_fetch_header:
    mov r12, #0
    mov r0, #0xA9
    .word 0xE1C800B2                 ; strh r0, [r8, #2]
    .word 0xE1C840B2                 ; strh r4, [r8, #2]
    mov r0, r4, lsr #16
    .word 0xE1C800B2                 ; strh r0, [r8, #2]
    add r10, r6, #15
    bic r10, r10, #15
    .word 0xE1C8A0B2                 ; strh r10, [r8, #2]
    mov r0, #2
    .word 0xE1C800B2                 ; strh r0, [r8, #2]
    mov r0, #0
    .word 0xE1C800B2                 ; strh r0, [r8, #2]
    .word 0xE1C800B2                 ; strh r0, [r8, #2]
ul_fetch_start:
    .word 0xE1D800B2                 ; ldrh r0, [r8, #2]
    tst r0, #1
    bne ul_fetch_group
    ldr r0, [r9]
    tst r0, #2
    beq ul_fetch_group
    bl ul_fetch_late
    b ul_fetch_start
ul_fetch_group:
    mov r12, #0
ul_fetch_wait:
    ldr r0, [r9]
    tst r0, #2
    beq ul_fetch_take
    bl ul_fetch_late
    b ul_fetch_wait
ul_fetch_take:
    sub r10, r10, #16
    mov r3, #16
    cmp r6, #16
    movlo r3, r6
    sub r6, r6, r3
    rsb r2, r3, #16
    cmp r3, #0
    beq ul_fetch_drop
    cmp r7, #UL_STEREO
    beq ul_fetch_stereo
    cmp r7, #UL_MONO
    beq ul_fetch_mono
ul_fetch_plain:
    .word 0xE1D800B0                 ; ldrh r0, [r8]
    .word 0xE0C500B2                 ; strh r0, [r5], #2
    subs r3, r3, #1
    bne ul_fetch_plain
    b ul_fetch_drop
ul_fetch_stereo:
    .word 0xE1D800B0                 ; ldrh r0, [r8]
    .word 0xE1D810B0                 ; ldrh r1, [r8]
    orr r0, r1, r0, lsl #16
    str r0, [r5], #4
    subs r3, r3, #2
    bne ul_fetch_stereo
    b ul_fetch_drop
ul_fetch_mono:
    .word 0xE1D800B0                 ; ldrh r0, [r8] (lower half, dropped)
    .word 0xE1D800B0                 ; ldrh r0, [r8]
    orr r0, r0, r0, lsl #16
    str r0, [r5], #4
    subs r3, r3, #2
    bne ul_fetch_mono
ul_fetch_drop:
    cmp r2, #0
    beq ul_fetch_next
ul_fetch_pad:
    .word 0xE1D800B0                 ; ldrh r0, [r8]
    subs r2, r2, #1
    bne ul_fetch_pad
ul_fetch_next:
    cmp r10, #0
    bne ul_fetch_group
ul_fetch_unlock:
    mov r0, #1
    ldr r12, =UL_FW_UNLOCK
    blx r12
    add sp, sp, #4
    pop {r4-r11, pc}
; Called with bl from a wait loop in ul_fetch (sp as there) after an unready poll; the first one starts the
; wait's deadline. Returns when time is left, else ends the fetch.
ul_fetch_late:
    cmp r12, #0
    bne ul_fetch_count
    mov r12, #1
    ldr r0, =LM_OS_TICKS
    ldr r11, [r0]
    ldr r0, =UL_FETCH_POLLS
    str r0, [sp]
    bx lr
ul_fetch_count:
    ldr r0, [sp]
    subs r0, r0, #1
    str r0, [sp]
    beq ul_fetch_timeout
    ldr r0, =LM_OS_TICKS
    ldr r0, [r0]
    sub r0, r0, r11
    cmp r0, #UL_FETCH_TICKS
    bxlo lr
ul_fetch_timeout:
    ldr r1, [sp, #4]
    mov r0, #1
    str r0, [r1, #UL_PORT]
    b ul_fetch_unlock
.pool

; Takes the DSP's lock. The lock does not know who has it, and VoiceTask (7) can lose the CPU with it: 76 ms behind a file over USB
; (measured in the emulator). So VoiceTask gets our priority while we wait.
; least-code: only VoiceTask, the holder of the long waits that were measured (UiTask: 1.4 ms at most). If another one shows up, the lock has to note its holder.
ul_lock:
    push {r4-r6, lr}
    ldr r5, =UL_VOICE_TCB
    .word 0xE10F4000            ; mrs r4, cpsr
    orr r0, r4, #0x80
    .word 0xE121F000            ; msr cpsr_c, r0
    ldrb r6, [r5, #0xD]
    ldr r0, =UL_LOCK_COUNT
    ldr r0, [r0]
    cmp r0, #0
    bne ul_lock_wait
    ldrb r0, [r5, #0xC]
    cmp r0, #1
    moveq r1, #UL_PRIORITY
    bleq ul_requeue
ul_lock_wait:
    .word 0xE121F004            ; msr cpsr_c, r4
    mov r0, #1
    bl UL_FW_LOCK
    ldrb r0, [r5, #0xD]
    cmp r0, r6
    popeq {r4-r6, pc}
    orr r0, r4, #0x80
    .word 0xE121F000            ; msr cpsr_c, r0
    ldrb r0, [r5, #0xC]
    mov r1, r6
    cmp r0, #1
    beq ul_lock_ready
    strb r1, [r5, #0xD]
    b ul_lock_done
ul_lock_ready:
    bl ul_requeue
ul_lock_done:
    .word 0xE121F004            ; msr cpsr_c, r4
    pop {r4-r6, pc}
; r5 = a task that is ready, r1 = its new priority, interrupts off. We run with the highest one: no dispatch needed.
ul_requeue:
    push {r1, lr}
    mov r0, r5
    bl UL_KERNEL_UNQUEUE
    pop {r1}
    strb r1, [r5, #0xD]
    mov r0, r5
    bl UL_KERNEL_QUEUE
    pop {pc}
.pool

; UL_TEMP's word to the DSP address r0, under the firmware's DSP lock
ul_write:
    push {r4-r7, lr}
    sub sp, sp, #4
    mov r5, r0
    add r6, r4, #UL_TEMP
    bl ul_lock
    bl UL_FW_GET
    mov r1, r5
    mov r2, r6
    mov r3, #2
    mov r7, #2
    str r7, [sp]
    bl UL_FW_WRITE_RAW
    mov r0, #1
    bl UL_FW_UNLOCK
    add sp, sp, #4
    pop {r4-r7, pc}
.pool
