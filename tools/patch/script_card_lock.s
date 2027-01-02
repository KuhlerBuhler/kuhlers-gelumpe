; Korg's card driver task (SDCardDriverTask, task 8) serves one request at a time and has no lock. Its two entries, the read and
; write (CL_RW) and the card init (CL_INIT), each post the request, wake task 8 and wait for its flag. A second task that posts
; while a request runs wakes task 8 a second time, and the driver stops with the assertion SDCardDriver.cpp line 205 ("System
; Error E 148 N S:00205", seen on the blue on a card inserted while it ran). Both entries branch here (SITES in script_hooks.py):
; one task at a time goes through, another one sleeps 1 ms and tries again. That covers every card user, Korg's own in any task
; as well as the runtime's.
; The lock is the innermost one. Its holder waits only for task 8, which never comes here, and never for another lock, so it
; cannot deadlock with card_call (script_card_gate.s), whose marks are taken before FatFs calls down to here. card_call stays:
; it keeps whole FatFs calls apart (the volume's window and the file objects), this lock only the driver's requests.
; The lock is one word at CARD_LOCK: the holder's task, 0 or FF (power-on) when free. The same task coming back in goes straight
; through without taking it again. Before the scheduler runs there is one thread and nothing to wait for (the task word may read 0,
; which takes nothing). With interrupts masked a call goes straight through (no sleep possible, and wup_tsk refuses there anyway).
; It sits in the second code section: MORE3 keeps its 4.5 KiB (test/patch-ram.test.mjs), so every word counts here.
.equ CL_RW, 0xC003FC64
.equ CL_INIT, 0xC003FD38
.equ CL_CURRENT_TASK, 0xC06A289C
.equ CB_DELAY, 0xC0018368      ; Korg's (controller, us): counts the CPU through the microseconds
.equ CB_COMMAND, 0xC00178E0    ; the two calls of it that branch here
.equ CB_DONE, 0xC0018310
.equ CB_SPIN, 200              ; rounds of 1 us at Korg's pace before the first sleep: most blocks are done by then
.equ CB_SLEPT, 999             ; what one sleep of 1 ms adds to the round count; Korg's loop adds the last one itself
.align 4

; The two entries: Korg's first instruction is push {r4, r5, lr} in both. It runs here with lr pointing at cl_back, so the
; function returns here, and r4 (the lock) and r5 (1 when this call took it), which the function saves and restores, survive it.
card_drv_rw:
    ldr r12, =CL_RW + 4
    b cl_enter
card_drv_init:
    ldr r12, =CL_INIT + 4
cl_enter:
    push {r0-r5, r12, lr}
    ldr r4, =CARD_LOCK
    mov r5, #0
cl_try:
    ldr r0, =CL_CURRENT_TASK
    ldr r0, [r0]
    .word 0xE10F3000 ; mrs r3, cpsr
    tst r3, #0x80
    bne cl_go
    orr r1, r3, #0x80
    .word 0xE121F001 ; msr cpsr_c, r1
    ldr r1, [r4]
    cmp r1, #0
    cmnne r1, #1
    streq r0, [r4]
    moveq r5, #1
    cmpne r1, r0
    .word 0xE121F003 ; msr cpsr_c, r3
    beq cl_go
    mov r0, #1
    bl OS_WAIT
    b cl_try
cl_go:
    pop {r0-r3}
    ldr r12, [sp, #8]
    add lr, pc, #4
    push {r4, r5, lr}
    bx r12
cl_back:
    cmp r5, #0
    movne r1, #0
    strne r1, [r4]
    pop {r4, r5, r12, pc}

; In place of the 1 us delay in the two loops of Korg's driver that wait for a busy card: the end of a block transfer (DATDNE,
; 0xC00182C8) and the line before a command (0xC0017890). A card may stay busy for 250 ms on a write. Task 8 (priority 5) counted
; the CPU through it, so CommandTask (6) and VoiceTask (7) stood still, and so did every task that waited for a lock one of
; them held: VoiceTask in the middle of a DSP transfer kept the DSP lock, and USB AUDIO's task (script_usb_sound.s) missed the
; DSP's ring (case usb_audio_sound_bit_exact). After CB_SPIN rounds the task sleeps 1 ms per round instead. r11 is the frame of
; Korg's loop, its round count is at -8; it counts on by the time slept, so the 5,000,000 rounds stay a timeout of about 5 s.
card_busy_command:
    ldr lr, =CB_COMMAND + 4
    b cb_wait
card_busy_done:
    ldr lr, =CB_DONE + 4
cb_wait:
    ldr r12, [r11, #-8]
    cmp r12, #CB_SPIN
    blt cb_delay
    ldr r2, =CL_CURRENT_TASK
    ldr r2, [r2]
    cmp r2, #0
    beq cb_delay
    .word 0xE10F2000 ; mrs r2, cpsr
    tst r2, #0x80
    bne cb_delay
    ldr r2, =CB_SLEPT
    add r12, r12, r2
    str r12, [r11, #-8]
    mov r0, #1
    b OS_WAIT
cb_delay:
    ldr r12, =CB_DELAY
    bx r12
.pool
card_drv_end:
