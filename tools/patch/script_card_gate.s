; Every FatFs call of the runtime goes through card_call (r12 the function, r0 to r3 its arguments, r0 its result). FatFs and
; Korg's card driver have no lock, and the sample swap reads and writes e2sSample.all in the command task (prio 6), which
; preempts the UI task (prio 4) the runtime's card users run in (store, korg.file, media, BLECH menu, FX collection). A FatFs
; call from there while a swap read waited on the card took the driver's request away (assertion SDCardDriver.cpp line 465).
; Two marks in the swap's screen words (sample_swap.py: A_CMDCARD, A_UICARD) let one FatFs call run at a time, as FatFs' own
; reentrant build locks it:
; - another task marks A_UICARD for the call and looks at A_CMDCARD; while the command task holds it, it takes its mark back,
;   sleeps 1 ms and tries again. So it never holds its mark while it waits.
; - the command task marks A_CMDCARD (a swap round marks it for the whole round, sample_swap.py: ss_round) and waits while
;   A_UICARD is marked: the other task is then inside its call, or about to see the command task's mark and step back. A swap
;   round skips instead of waiting. Calls inside a round go straight through: the round holds the card.
; Before the scheduler runs the OS sleep never returns, and nothing else uses the card: calls go straight through.
.equ CG_AUX, 0xC2767E00         ; sample_swap.py:AUX
.equ CG_CMDCARD, 172            ; sample_swap.py:AUX_WORDS A_CMDCARD
.equ CG_UICARD, 176             ; sample_swap.py:AUX_WORDS A_UICARD
.equ CG_CMDCARD_ON, 0x43505753  ; sample_swap.py:CMDCARD_ON
.equ CG_UICARD_ON, 0x44524143   ; sample_swap.py:UICARD_ON
.equ CG_CURRENT_TASK, 0xC06A289C
.equ CG_COMMAND_TASK, 0xC06A2564
.equ CG_STARTED, 0xC06A2928     ; nonzero once the scheduler runs (sample_swap_io.py:STARTED)
.equ CG_WAIT_MS, 2000           ; a round holds the card up to its budget (40 ms) and a card retry. Past this a mark counts as
                                ; left over (a reset in a round) and the call goes ahead
.align 4

card_call:
    push {r4-r8, lr}
    mov r6, r12
    ldr r4, =CG_STARTED
    ldr r4, [r4]
    cmp r4, #0
    beq cg_direct
    ldr r4, =CG_AUX
    ldr r5, =CG_WAIT_MS
    ldr r7, =CG_CURRENT_TASK
    ldr r7, [r7]
    ldr r8, =CG_COMMAND_TASK
    cmp r7, r8
    beq cg_command
cg_other:
    ldr r7, =CG_UICARD_ON
    str r7, [r4, #CG_UICARD]
    ldr r7, [r4, #CG_CMDCARD]
    ldr r8, =CG_CMDCARD_ON
    cmp r7, r8
    bne cg_other_go
    mov r7, #0
    str r7, [r4, #CG_UICARD]
    subs r5, r5, #1
    streq r7, [r4, #CG_CMDCARD]
    beq cg_other
    bl cg_sleep
    b cg_other
cg_other_go:
    blx r6
    mov r1, #0
    str r1, [r4, #CG_UICARD]
    pop {r4-r8, pc}
cg_command:
    ldr r7, [r4, #CG_CMDCARD]
    ldr r8, =CG_CMDCARD_ON
    cmp r7, r8
    beq cg_direct
    str r8, [r4, #CG_CMDCARD]
cg_command_wait:
    ldr r7, [r4, #CG_UICARD]
    ldr r8, =CG_UICARD_ON
    cmp r7, r8
    bne cg_command_go
    subs r5, r5, #1
    beq cg_command_go
    bl cg_sleep
    b cg_command_wait
cg_command_go:
    blx r6
    mov r1, #0
    str r1, [r4, #CG_CMDCARD]
    pop {r4-r8, pc}
cg_direct:
    blx r6
    pop {r4-r8, pc}

; The OS sleep for 1 ms. Keeps r0 to r3, the call's arguments (the flags do not survive).
cg_sleep:
    push {r0-r3, r12, lr}
    mov r0, #1
    ldr r12, =OS_WAIT
    blx r12
    pop {r0-r3, r12, pc}
.pool
card_call_end:
