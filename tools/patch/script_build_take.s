; Build Mode, second part (behind script_build.s): what takes a step's result and moves it. A take, the way of a result to
; slot W, the questions behind it, saving, going back to a step, recording older steps again and clearing the history.
.equ TAKE_LEAD, 48              ; frames cut off the front: the first step sounds 54 to 106 frames after the recording began
.equ TAKE_SPARE, 2              ; frames a take is longer than the selection: the DSP ends one frame early or late
.equ OUTSIDE_SPARE, 6000        ; frames more with an external clock: its first pulse comes up to 125 ms after the start
.equ OUTSIDE_AHEAD, 24          ; 96ths of a step: the first pulse releases 16 at once, so the sequencer runs that far ahead
.equ FO_ON, 0                   ; BLD_FOLLOW: 0 the device's own clock, else where a take under an external one is
.equ FOLLOW_WAITS, 1            ; for its first pulse
.equ FOLLOW_RUNS, 2
.equ FOLLOW_OVER, 3             ; the selection is over
.equ FO_LEAD, 4                 ; frames in front of the first step in this take
.equ FO_T1, 8                   ; two moments of the take: milliseconds since the start, 96ths of a step played by then
.equ FO_P1, 12
.equ FO_T2, 16
.equ FO_P2, 20
.equ HE_PART, 0x40              ; also at BLD_FOLLOW: what bld_hear puts back
.equ HE_PAD_MODE, 0x44
.equ TAKE_HEAD, 0x4A0           ; the descriptor in front of an entry's PCM
.equ TAKE_DSP_END, 0xFF903208
.equ TAKE_SILENCE, 33           ; -60 dBFS
.equ TAKE_PEAK, 32393           ; -0.3 dBFS
.equ TAKE_STUCK, 0xFF           ; VERDICT: called off by a key; else a note, 0 for a good one
.equ TW_RECORDS, 11             ; the transport's word while and after a recording
.equ TW_DONE, 12
.equ W_STEP_NOTE, 0x830         ; part 1 in a pattern: its first step, its mute and its sample
.equ W_NOTE_PLUS_1, 61         ; MIDI note 60, where a take keeps its pitch; 0 is a step without a note
.equ W_PART_MUTE, 0x801
.equ W_PART_SAMPLE, 0x808

; ---- the words of a step that runs
; r0 frames -> carry set when the running step has waited that many. Clobbers r1.
bld_waited:
    ldrh r1, [r10, #BLD_WAITED]
    add r1, r1, #1
    strh r1, [r10, #BLD_WAITED]
    cmp r1, r0
    bx lr

; -> r0 = 1 (Z clear) when EXIT or STOP was pressed since the last look. Clobbers r1.
bld_called_off:
    ldrh r0, [r10, #BLD_EVIN]
    ldrh r1, [r10, #BLD_EVSEEN]
    strh r0, [r10, #BLD_EVSEEN]
    subs r0, r0, r1
    movne r0, #1
    bx lr

; Stops the sequencer and lets the swap end its job, BUSY set before. -> r0 = 1 when both are quiet, 0 not yet, 2 never.
; Clobbers r1 to r3 and r12.
bld_halted:
    push {r4, lr}
    ldrh r0, [r10, #BLD_WAITED]
    cmp r0, #0
    bleq bld_stop_transport
    ldr r4, =BLD_SWAP
    ldr r0, [r4, #SW_MODE]
    cmp r0, #1
    bne bha_never
    ldr r0, [r4, #SW_TSTATE]
    add r0, r0, #1
    cmp r0, #2
    bhi bha_never
    beq bha_wait
    ldr r0, [r4, #SW_J_STATE]
    cmp r0, #1
    beq bha_wait
    ldr r0, =HW_TRANSPORT
    ldr r0, [r0]
    cmp r0, #0
    moveq r0, #1
    popeq {r4, pc}
bha_wait:
    mov r0, #250
    bl bld_waited
    movlo r0, #0
    poplo {r4, pc}
bha_never:
    mov r0, #2
    pop {r4, pc}

; Back to the keys: nothing runs, the swap may load again.
bld_idle:
    mov r0, #0
    strb r0, [r10, #BLD_BUSY]
    mov r0, #0xFF
    b bld_go

; r0 a step -> r0 = 1 + the row whose result the step plays on part 1, 0 for none. Clobbers r1.
bld_input_of:
    ldrb r1, [r10, #BLD_HASBASE]
    add r0, r0, r1
    sub r0, r0, #1
    bx lr

; -> Z set when W carries what the shown step plays. Clobbers r0, r1.
bld_input_loaded:
    push {lr}
    ldrh r0, [r10, #BLD_STEP]
    bl bld_input_of
    ldrb r1, [r10, #BLD_INW]
    cmp r0, r1
    pop {pc}

; r0 a row's number -> r0 the row. Clobbers r1.
bld_row_at:
    ldr r1, =BLD_ROWS
    add r0, r1, r0, lsl #6
    bx lr

; ---- a result to W
; r0 = 1 + the row whose result goes to W, 0 to leave W empty; r1 = the step to go on with. VERDICT says there whether it came.
bld_put:
    strb r0, [r10, #BLD_PUTROW]
    strb r1, [r10, #BLD_THEN]
    mov r0, #0
    strb r0, [r10, #BLD_VERDICT]
    mov r0, #1
    strb r0, [r10, #BLD_BUSY]
    mov r0, #0xFF
    strb r0, [r10, #BLD_INW]
    mov r0, #ST_PUT
    b bld_go

bld_st_put:
    push {lr}
    bl bld_halted
    cmp r0, #1
    poplo {pc}
    bhi bpu_failed
    ldrh r0, [r10, #BLD_SLOT_W]
    strh r0, [r10, #BLD_OSLOT]
    mov r0, #3
    bl bld_post
    mov r0, #ST_PUT_DELETED
    bl bld_go
    pop {pc}
bpu_failed:
    mov r0, #NT_NOTLOADED
bpu_then:
    strb r0, [r10, #BLD_VERDICT]
    ldrb r0, [r10, #BLD_THEN]
    bl bld_go
    pop {pc}

bld_st_put_deleted:
    push {lr}
    bl bld_result
    cmp r0, #1
    poplo {pc}
    bhi bpd_failed
    ldrb r0, [r10, #BLD_PUTROW]
    cmp r0, #0
    strbeq r0, [r10, #BLD_INW]
    beq bpu_then
    mov r1, #0
    strb r1, [r10, #BLD_PPHASE] ; a first try
bpd_install:
    bl bld_put_order
    mov r0, #ST_PUT_INSTALLED
    bl bld_go
    pop {pc}
bpd_failed:
    cmp r0, #3
    bne bpu_failed
    mov r0, #WHY_LOCKED
    bl bld_abort
    pop {pc}

bld_st_put_installed:
    push {lr}
    bl bld_result
    cmp r0, #1
    poplo {pc}
    beq bpi_loaded
    cmp r0, #3
    beq bpd_failed
    ldrb r0, [r10, #BLD_PPHASE]
    cmp r0, #0
    bne bpu_failed
    mov r0, #1
    strb r0, [r10, #BLD_PPHASE]
    b bpd_install
bpi_loaded:
    ldrb r0, [r10, #BLD_PUTROW]
    strb r0, [r10, #BLD_INW]
    mov r0, #0
    bl bld_part_apply
    mov r0, #0
    b bpu_then

; The order that brings the result of PUTROW to slot W. Clobbers r0 to r3.
bld_put_order:
    push {lr}
    ldrh r0, [r10, #BLD_SLOT_W]
    strh r0, [r10, #BLD_OSLOT]
    ldrb r0, [r10, #BLD_PUTROW]
    sub r0, r0, #1
    bl bld_row_at
    ldr r1, [r0, #ROW_ENTRY]
    str r1, [r10, #BLD_OENTRY]
    ldr r1, [r0, #ROW_PCM]
    str r1, [r10, #BLD_TPCM]
    mov r0, #2
    bl bld_post
    pop {pc}
.pool

; ---- a take
; -> r0 the bytes the entry of a take needs, r1 its PCM's; FRAMES = the selection in frames, rounded up. Clobbers r2, r3, r12.
bld_take_size:
    push {lr}
    ldrb r0, [r10, #BLD_SEL]
    bl bld_frames
    cmp r1, #0
    addne r0, r0, #1
    str r0, [r10, #BLD_FRAMES]
    bl bld_outside_tempo
    ldr r1, =BLD_FOLLOW
    cmp r0, #0
    movne r0, #FOLLOW_WAITS
    str r0, [r1, #FO_ON]
    ldr r0, [r10, #BLD_FRAMES]
    addne r0, r0, r0, lsr #3    ; room for a clock that gets slower
    ldrne r1, =OUTSIDE_SPARE
    addne r0, r0, r1
    str r0, [r10, #BLD_FRAMES]
    add r0, r0, #TAKE_LEAD+TAKE_SPARE
    ldrb r1, [r10, #BLD_SET]
    tst r1, #1
    moveq r1, r0, lsl #1
    movne r1, r0, lsl #2
    ldr r0, =TAKE_HEAD+0xFFF
    add r0, r0, r1
    mov r0, r0, lsr #12
    mov r0, r0, lsl #12
    pop {pc}

; r0 the lowest pattern in the lease, r1 the bytes of the next take, r2 how many steps have a result -> r0 = 1 it fits with
; room to record the largest result once more, 2 it does once the history is cleared, 3 it does not. Clobbers r1 to r3, r12.
bld_fits:
    push {r4-r7, lr}
    ldr r4, =BLD_LEASE_END
    sub r4, r4, r0
    add r4, r4, r1
    mov r5, r1
    mov r6, r2
    mov r7, r1                  ; the largest
    ldrb r0, [r10, #BLD_HASBASE]
    bl bld_row_at
    mov r3, #0
    mov r12, r6
bft_row:
    subs r12, r12, #1
    bmi bft_sum
    ldr r3, [r0, #ROW_ROOM]
    cmp r3, r7
    movhi r7, r3
    add r0, r0, #BLD_ROW_BYTES
    b bft_row
bft_sum:
    add r4, r4, r7
    ldr r1, =BLD_LEASE_END-BLD_LEASE
    cmp r6, #BLD_MAX_STEPS
    bhs bft_clear
    cmp r4, r1
    movls r0, #1
    popls {r4-r7, pc}
bft_clear:
    cmp r6, #0
    beq bft_never
    add r3, r3, #BLD_LEASE_END-BLD_ROWS+BLD_PATTERN_BYTES   ; r3 the last result, the base then
    add r3, r3, r5, lsl #1
    cmp r3, r1
    movls r0, #2
    popls {r4-r7, pc}
bft_never:
    mov r0, #3
    pop {r4-r7, pc}
.pool

; WRITE with no question open. An older step, or one behind a changed one, is recorded again; the open step gets its take.
bld_record:
    push {lr}
    bl bld_settle_step
    ldrb r0, [r10, #BLD_FLAGS]
    tst r0, #1
    bne bre_again
    ldrh r0, [r10, #BLD_STEP]
    ldrh r1, [r10, #BLD_COUNT]
    cmp r0, r1
    bls bre_again
    bl bld_input_loaded
    beq bre_take
    mov r0, #1
    strb r0, [r10, #BLD_AFTERLOAD]
    bl bld_load_shown_step
    pop {pc}
bre_again:
    bl bld_chain
    pop {pc}
bre_take:
    mov r0, #0
    strb r0, [r10, #BLD_PPHASE] ; nothing unloaded yet for this take
    bl bld_forget_keys
    bl bld_load_samples
    pop {pc}

; A take of the live pattern begins with the samples its parts play: BUSY 2 lets the swap load them and nothing else.
bld_load_samples:
    mov r0, #0
    strb r0, [r10, #BLD_SETTLED]
    mov r0, #2
    strb r0, [r10, #BLD_BUSY]
    mov r0, #ST_SAMPLES
    b bld_go

bld_st_samples:
    push {lr}
    bl bld_called_off
    movne r0, #0xFF
    bne bsm_refuse
    ldr r2, =BLD_SWAP
    ldr r0, [r2, #SW_MODE]
    cmp r0, #1
    ldrbeq r0, [r10, #BLD_SETTLED]
    cmpeq r0, #0
    bne bsm_take
    ldr r0, [r2, #SW_J_DONE]    ; a window or another user of the file keeps the swap from looking at all
    ldr r1, [r10, #BLD_LASTDONE]
    str r0, [r10, #BLD_LASTDONE]
    cmp r0, r1
    movne r0, #0
    strhne r0, [r10, #BLD_WAITED]
    mov r0, #250
    bl bld_waited
    poplo {pc}
    mov r0, #NT_NOSAMPLES
bsm_refuse:
    mov r1, #1
    strb r1, [r10, #BLD_BUSY]
    bl bld_take_refused
    pop {pc}
bsm_take:
    mov r0, #1
    strb r0, [r10, #BLD_BUSY]
    mov r0, #ST_TAKE
    bl bld_go
    pop {pc}

; ACTIVE 1: the open step's take, right below its pattern. ACTIVE 3: STEP again, from the lower end of the lease up.
bld_st_take:
    push {lr}
    bl bld_halted
    cmp r0, #1
    poplo {pc}
    movhi r0, #NT_LOCKED
    bhi btk_refuse
    bl bld_take_size
    mov r4, r0
    mov r5, r1
    ldr r12, =BLD_FREE_NATIVE
    blx r12
    cmp r0, r5
    blo btk_unload
    ldr r0, [r10, #BLD_ACTIVE]
    cmp r0, #3
    beq btk_again
    ldrh r0, [r10, #BLD_STEP]
    bl bld_row
    ldr r6, [r0, #ROW_PATTERN]
    mov r0, r6
    mov r1, r4
    ldrh r2, [r10, #BLD_COUNT]
    bl bld_fits
    cmp r0, #2
    beq btk_ask
    movhi r0, #NT_LONG
    bhi btk_refuse
    sub r0, r6, r4
    b btk_start
btk_again:
    bl bld_lowest
    mov r6, r0
    ldrh r0, [r10, #BLD_STEP]
    bl bld_row
    ldr r0, [r0, #ROW_ROOM]
    subs r0, r4, r0             ; a longer result moves everything below it down, and that must not reach the take
    movmi r0, #0
    add r1, r0, r4
    ldr r0, =BLD_LEASE
    add r1, r1, r0
    cmp r1, r6
    movhi r0, #NT_STEPLONG
    bhi btk_refuse
btk_start:
    str r0, [r10, #BLD_TAKE]
    str r4, [r10, #BLD_TALLOC]
    mov r0, r5
    bl bld_take_start
    cmp r0, #1
    beq btk_runs
    mov r0, #NT_FAILED          ; the firmware refused and shows why: its window goes first
    strb r0, [r10, #BLD_VERDICT]
    mov r0, #ST_TAKE_WINDOW
    bl bld_go
    pop {pc}
btk_runs:
    mov r0, #ST_TAKE_RUNS
    bl bld_go
    pop {pc}
btk_ask:
    mov r0, #1
    strb r0, [r10, #BLD_CONFIRM]
    bl bld_idle
    mov r0, #PR_CLEAR
    bl bld_ask
    pop {pc}
btk_unload:                     ; once: what the pattern itself does not play goes out
    ldrb r0, [r10, #BLD_PPHASE]
    cmp r0, #0
    movne r0, #NT_FULL
    bne btk_refuse
    mov r0, #1
    strb r0, [r10, #BLD_PPHASE]
    str r0, [r10, #BLD_OENTRY]
    mov r0, #5
    bl bld_post
    mov r0, #ST_TAKE_ROOM
    bl bld_go
    pop {pc}
btk_refuse:
    bl bld_take_refused
    pop {pc}

bld_st_take_room:
    push {lr}
    bl bld_result
    cmp r0, #0
    movne r0, #ST_TAKE
    blne bld_go
    pop {pc}

; -> r0 the lowest used address above the free part of the lease: the open step's pattern. Clobbers r1.
bld_lowest:
    push {lr}
    ldrh r0, [r10, #BLD_COUNT]
    add r0, r0, #1
    bl bld_row
    ldr r0, [r0, #ROW_PATTERN]
    pop {pc}

; r0 a note, 0xFF for none: the take ends before or without a result. Clobbers r0, r1.
bld_take_refused:
    push {lr}
    cmp r0, #0xFF
    blne bld_note
    ldr r0, [r10, #BLD_ACTIVE]
    cmp r0, #3
    moveq r0, #ST_CHAIN_END
    popeq {lr}
    beq bld_go
    mov r0, #1
    str r0, [r10, #BLD_ACTIVE]
    bl bld_idle
    pop {pc}

; r0 the bytes the DSP records -> r0 = 1 when the recording and the sequencer run. Clobbers r1 to r3 and r12.
bld_take_start:
    push {r4, r5, lr}
    mov r4, r0
    ldr r0, [r10, #BLD_ACTIVE]
    cmp r0, #1
    moveq r0, #2
    streq r0, [r10, #BLD_ACTIVE]
    bl bld_forget_keys
    ldr r1, =BLD_FOLLOW
    mov r0, #TAKE_LEAD
    str r0, [r1, #FO_LEAD]
    ldr r12, =BLD_SOURCE_MANAGER
    blx r12
    ldrb r1, [r10, #BLD_SET]
    and r1, r1, #1
    str r1, [r0, #0x704]
    mov r1, #1                  ; the master, not the audio input
    str r1, [r0, #0x708]
    ldr r0, =BLD_CURSOR_AT
    ldr r0, [r0]
    add r0, r0, r4
    bl bld_set_dsp_end
    ldr r12, =BLD_TRANSPORT
    blx r12
    mov r1, #1
    ldr r12, =BLD_START_TAKE
    blx r12
    mov r5, r0
    ldr r0, =LM_OS_TICKS
    ldr r0, [r0]
    str r0, [r10, #BLD_PLAYED]
    cmp r5, #0
    bleq bld_free_dsp_end
    mov r0, r5
    pop {r4, r5, pc}

; Back to the end of the sample memory: the firmware never writes this word again, its own RESAMPLING would stop at the take's end.
bld_free_dsp_end:
    ldr r0, =BLD_DSP_TOP
    ldr r0, [r0]
    sub r0, r0, #4
; r0 the DSP address a recording stops at. Only while nothing records: DSP_WRITE drops fewer than 16 halfwords, so the words behind
; the end go back as they were read. Clobbers r1 to r3 and r12.
bld_set_dsp_end:
    push {r4, lr}
    sub sp, sp, #32
    mov r4, r0
    ldr r0, =TAKE_DSP_END
    mov r1, sp
    mov r2, #16
    mov r3, #2
    ldr r12, =BLD_DSP_READ
    blx r12
    str r4, [sp]
    ldr r0, =TAKE_DSP_END
    mov r1, sp
    mov r2, #16
    ldr r12, =BLD_DSP_WRITE
    blx r12
    add sp, sp, #32
    pop {r4, pc}

; The DSP stops on its own at the end it was given; the firmware's stop follows once that time is over.
bld_st_take_runs:
    push {lr}
    ldr r0, =HW_TRANSPORT
    ldr r0, [r0]
    cmp r0, #TW_DONE
    beq btr_read
    cmp r0, #TW_RECORDS
    bne btr_lost
    bl bld_called_off
    movne r0, #TAKE_STUCK
    bne btr_drop
    ldr r0, =BLD_FOLLOW
    ldr r0, [r0, #FO_ON]
    cmp r0, #0
    beq btr_time
    bl bld_follow
    cmp r0, #0
    bne btr_stop
btr_time:
    ldr r0, [r10, #BLD_FRAMES]
    add r0, r0, #TAKE_LEAD+TAKE_SPARE
    mov r1, #48
    bl bld_divide
    add r0, r0, #20
    ldr r1, =LM_OS_TICKS
    ldr r1, [r1]
    ldr r2, [r10, #BLD_PLAYED]
    sub r1, r1, r2
    cmp r1, r0
    poplo {pc}
btr_stop:
    bl bld_stop_transport
    ldr r0, =HW_TRANSPORT
    ldr r0, [r0]
    cmp r0, #TW_DONE
    popne {pc}
btr_read:
    ldr r1, =BLD_FOLLOW
    ldr r1, [r1, #FO_ON]
    cmp r1, #FOLLOW_WAITS       ; no pulse ever came
    moveq r0, #NT_FAILED
    beq btr_drop
    cmp r1, #FOLLOW_RUNS        ; the recording's end came before the selection's
    moveq r0, #NT_LONG
    beq btr_drop
    bl bld_free_dsp_end
    ldrh r0, [r10, #BLD_SLOT_T]
    strh r0, [r10, #BLD_OSLOT]
    ldr r0, [r10, #BLD_TAKE]
    str r0, [r10, #BLD_OENTRY]
    mov r0, #1
    bl bld_post
    mov r0, #ST_TAKE_READ
    bl bld_go
    pop {pc}
btr_lost:
    mov r0, #25
    bl bld_waited
    poplo {pc}
    mov r0, #NT_FAILED
btr_drop:
    strb r0, [r10, #BLD_VERDICT]
    bl bld_stop_transport
    mov r0, #ST_TAKE_WINDOW
    bl bld_go
    pop {pc}

; A take under an external clock ends when the sequencer has played the selection. How long a step was and when the first one
; began follow from two moments of the take, not from the tempo: that jumps with every pulse. SEQ_DOWN stands at 1 until the
; first pulse; SWING and GROOVE shift a part's step counter against it, so that one is read only at the start.
; -> r0 = 1 once the selection is over, FRAMES and FO_LEAD are true then. Clobbers r1 to r3 and r12.
bld_follow:
    push {r4-r8, lr}
    ldr r4, =BLD_FOLLOW
    ldr r0, =LM_OS_TICKS
    ldr r7, [r0]
    ldr r0, [r10, #BLD_PLAYED]
    sub r7, r7, r0
    ldr r0, =BLD_SEQ_DOWN
    ldr r1, =HW_STEP
bfo_read:                       ; the sequencer's task may run in between
    ldr r5, [r0]
    ldr r6, [r1]
    ldr r2, [r0]
    cmp r2, r5
    bne bfo_read
    ldrb r8, [r10, #BLD_SEL]
    ldr r0, [r4, #FO_ON]
    cmp r0, #FOLLOW_WAITS
    bne bfo_runs
    cmp r5, #1
    cmpne r6, #4
    bhs bfo_waits
    rsb r5, r5, #96
    add r6, r6, r6, lsl #1
    add r6, r5, r6, lsl #5
    str r7, [r4, #FO_T1]
    str r6, [r4, #FO_P1]
    mov r0, #FOLLOW_RUNS
    str r0, [r4, #FO_ON]
    b bfo_keep
bfo_waits:
    mov r0, #0
    pop {r4-r8, pc}
bfo_runs:
    rsb r5, r5, #96
    mov r0, #1
    bl bld_frames
    mov r1, r0
    ldr r2, [r4, #FO_T2]
    sub r2, r7, r2
    ldr r0, =48*96
    mul r0, r2, r0
    bl bld_divide
    ldr r6, [r4, #FO_P2]
    add r6, r6, r0              ; about here, and SEQ_DOWN tells where exactly
    sub r0, r5, r6
    add r0, r0, #96*1024
    add r0, r0, #48
    mov r1, #96
    bl bld_divide
    add r6, r6, r1
    sub r6, r6, #48
bfo_keep:
    str r7, [r4, #FO_T2]
    str r6, [r4, #FO_P2]
    add r0, r8, r8, lsl #1
    mov r0, r0, lsl #5
    add r0, r0, #OUTSIDE_AHEAD
    cmp r6, r0
    blo bfo_waits
    mov r0, #FOLLOW_OVER
    str r0, [r4, #FO_ON]
    ldr r5, [r4, #FO_P1]
    subs r1, r6, r5
    beq bfo_nominal
    ldr r2, [r4, #FO_T1]
    sub r2, r7, r2
    mov r0, #48*96*8
    mul r0, r2, r0
    bl bld_divide
    b bfo_length
bfo_nominal:                    ; over at the first look: the tempo of the last pulse
    mov r0, #8
    bl bld_frames
bfo_length:
    mov r6, r0                  ; eighths of a frame in a step
    mul r0, r6, r8
    add r0, r0, #7
    mov r0, r0, lsr #3
    str r0, [r10, #BLD_FRAMES]
    mul r0, r6, r5
    mov r1, #96*8
    bl bld_divide
    ldr r1, [r4, #FO_T1]
    add r1, r1, r1, lsl #1
    rsb r0, r0, r1, lsl #4
    cmp r0, #0
    movlt r0, #0
    add r0, r0, #TAKE_LEAD
    str r0, [r4, #FO_LEAD]
    mov r0, #1
    pop {r4-r8, pc}
.pool

bld_st_take_read:
    push {lr}
    bl bld_result
    cmp r0, #1
    poplo {pc}
    moveq r0, #0
    beq btd_verdict
    cmp r0, #2
    moveq r0, #NT_FAILED
    movne r0, #NT_RESTART
btd_verdict:
    strb r0, [r10, #BLD_VERDICT]
    mov r0, #ST_TAKE_WINDOW
    bl bld_go
    pop {pc}
.pool

; The firmware's sampling window opens a frame or two after the stop. EXIT on it drops slot T and gives its memory back.
bld_st_take_window:
    push {lr}
    bl bld_screen
    cmp r1, #0
    bne btw_press
    mov r0, #25
    bl bld_waited
    poplo {pc}
btw_press:
    bl bld_free_dsp_end
    bl bld_press_exit
    mov r0, #ST_TAKE_CLOSE
    bl bld_go
    pop {pc}

; Clobbers r0 to r3 and r12.
bld_press_exit:
    push {lr}
    mov r0, #1
    strb r0, [r10, #BLD_PRESS]
    mov r0, #BLD_K_EXIT
    bl script_press_key_glue
    pop {pc}

bld_st_take_close:
    push {lr}
    bl bld_screen
    cmp r1, #0
    bne btc_wait
    ldr r0, =HW_TRANSPORT
    ldr r0, [r0]
    sub r0, r0, #TW_RECORDS
    cmp r0, #TW_DONE-TW_RECORDS
    bls btc_wait
    mov r0, #0
    strb r0, [r10, #BLD_PRESS]
    ldrb r0, [r10, #BLD_VERDICT]
    cmp r0, #0
    beq btc_shape
    cmp r0, #NT_RESTART
    beq btc_abort
    bl bld_take_refused
    pop {pc}
btc_abort:
    mov r0, #WHY_LOCKED
    bl bld_abort
    pop {pc}
btc_shape:
    bl bld_shape_begin
    mov r0, #ST_SCAN
    bl bld_go
    pop {pc}
btc_wait:
    mov r0, #50
    bl bld_waited
    bhs btc_lost
    cmp r1, #25
    bleq bld_press_exit
    pop {pc}
btc_lost:                       ; no window to close: the row of T goes on its own
    mov r0, #0
    strb r0, [r10, #BLD_PRESS]
    ldrh r0, [r10, #BLD_SLOT_T]
    strh r0, [r10, #BLD_OSLOT]
    mov r0, #3
    bl bld_post
    mov r0, #ST_TAKE_LOST
    bl bld_go
    pop {pc}

; The take is in the lease since bld_st_take_read. While the firmware's window is open its own pattern is the live one, so
; nothing goes on before it is closed.
bld_st_take_lost:
    push {lr}
    bl bld_result
    cmp r0, #0
    popeq {pc}
    bl bld_screen
    cmp r1, #0
    movne r0, #ST_TAKE_WINDOW
    blne bld_go
    popne {pc}
    ldrb r0, [r10, #BLD_VERDICT]
    cmp r0, #0
    beq btc_shape
    cmp r0, #NT_RESTART
    beq btc_abort
    bl bld_take_refused
    pop {pc}
.pool

; ---- the take's shape: where it starts and ends, how loud it is, its fade. In the lease, at most 10 ms a frame.
bld_shape_begin:
    ldr r0, =BLD_FOLLOW
    ldr r0, [r0, #FO_LEAD]
    str r0, [r10, #BLD_PPOS]
    mov r0, #0
    str r0, [r10, #BLD_PPEAK]
    str r0, [r10, #BLD_PLAST]
    mvn r0, #0
    str r0, [r10, #BLD_PFIRST]
    bx lr

; -> r0 the end of the selection in the take, in frames; r1 = 2 mono or 4 stereo, the bytes of a frame. Clobbers r2, r3.
bld_shape_end:
    push {lr}
    ldrb r1, [r10, #BLD_SET]
    tst r1, #1
    moveq r1, #2
    movne r1, #4
    ldr r0, [r10, #BLD_TPCM]
    mov r0, r0, lsr #1
    movne r0, r0, lsr #1
    ldr r2, [r10, #BLD_FRAMES]
    ldr r3, =BLD_FOLLOW
    ldr r3, [r3, #FO_LEAD]
    add r2, r2, r3
    cmp r0, r2
    movhi r0, r2
    pop {pc}

; The peak and the first and last frame that is not silent.
bld_st_scan:
    push {lr}
    bl bld_shape_end
    mov r6, r0
    mov r5, r1
    ldr r4, [r10, #BLD_TAKE]
    add r4, r4, #TAKE_HEAD
    ldr r7, [r10, #BLD_PPOS]
    ldr r8, [r10, #BLD_PPEAK]
    ldr r9, [r10, #BLD_PFIRST]
    ldr r11, [r10, #BLD_PLAST]
    mul r0, r7, r5
    add r4, r4, r0
    ldr r12, =LM_OS_TICKS
    ldr r12, [r12]
bsn_block:
    mov r3, #256
bsn_frame:
    cmp r7, r6
    bhs bsn_end
    ldrsh r0, [r4]
    cmp r0, #0
    rsblt r0, r0, #0
    cmp r5, #2
    beq bsn_loudness
    ldrsh r1, [r4, #2]
    cmp r1, #0
    rsblt r1, r1, #0
    cmp r1, r0
    movhi r0, r1
bsn_loudness:
    add r4, r4, r5
    cmp r0, r8
    movhi r8, r0
    cmp r0, #TAKE_SILENCE
    blo bsn_next
    cmn r9, #1
    moveq r9, r7
    add r11, r7, #1
bsn_next:
    add r7, r7, #1
    subs r3, r3, #1
    bne bsn_frame
    ldr r0, =LM_OS_TICKS
    ldr r0, [r0]
    sub r0, r0, r12
    cmp r0, #10
    blo bsn_block
bsn_end:
    str r7, [r10, #BLD_PPOS]
    str r8, [r10, #BLD_PPEAK]
    str r9, [r10, #BLD_PFIRST]
    str r11, [r10, #BLD_PLAST]
    cmp r7, r6
    poplo {pc}
    bl bld_shape_points
    mov r0, #ST_SHAPE
    bl bld_go
    pop {pc}
.pool

; The points of the sample go into the descriptor and into the step's row. r6 the end of the selection, r5 bytes a frame.
bld_shape_points:
    push {r4, r7-r9, lr}
    ldr r7, =BLD_FOLLOW
    ldr r7, [r7, #FO_LEAD]
    mov r8, r6
    ldrb r0, [r10, #BLD_SET]
    ldr r1, [r10, #BLD_PFIRST]
    cmn r1, #1
    beq bsp_loop                ; a silent take keeps its length
    tst r0, #4
    movne r7, r1
    tst r0, #8
    ldrne r8, [r10, #BLD_PLAST]
bsp_loop:
    ldr r9, [r10, #BLD_LOOP]
    cmn r9, #1
    beq bsp_one_shot
    ldr r0, =BLD_FOLLOW
    ldr r0, [r0, #FO_LEAD]
    add r9, r9, r0
    cmp r7, r9
    movhi r7, r9
    add r0, r9, #48             ; at least a millisecond of loop is left
    cmp r8, r0
    movlo r8, r6
    mov r4, #0
    b bsp_store
bsp_one_shot:
    mov r9, r8
    mov r4, #1
bsp_store:
    ldrh r0, [r10, #BLD_STEP]
    bl bld_row
    str r7, [r0, #ROW_START]
    str r8, [r0, #ROW_END]
    str r9, [r0, #ROW_LOOP_AT]
    ldr r0, [r10, #BLD_TAKE]
    mul r1, r7, r5
    str r1, [r0, #0x28]
    sub r2, r8, #1              ; the last frame
    sub r2, r2, r7
    mul r1, r2, r5
    str r1, [r0, #0x30]
    cmp r4, #1
    subne r2, r9, r7
    mul r1, r2, r5
    str r1, [r0, #0x2C]
    strb r4, [r0, #0x34]
    str r7, [r10, #BLD_PPOS]
    pop {r4, r7-r9, pc}

; Level and fade, from the start point to the end.
bld_st_shape:
    push {lr}
    bl bld_shape_end
    mov r5, r1
    ldrh r0, [r10, #BLD_STEP]
    bl bld_row
    ldr r6, [r0, #ROW_END]
    ldr r4, [r0, #ROW_START]
    ldrb r2, [r10, #BLD_FADE]
    ldr r1, [r10, #BLD_LOOP]
    cmn r1, #1
    movne r2, #0
    add r2, r2, r2, lsl #1
    mov r2, r2, lsl #4          ; milliseconds to frames
    sub r3, r6, r4
    cmp r2, r3
    movhi r2, r3
    sub r9, r6, r2              ; the first frame of the fade
    mov r11, #0
    cmp r2, #0
    beq bfd_gain
    mov r1, r2
    mov r0, #0x1000000
    bl bld_divide
    mov r11, r0                 ; what the level loses with each frame, 1.0 = 1 << 24
bfd_gain:
    ldr r7, [r10, #BLD_PPOS]
    mov r8, #0x10000
    ldrb r0, [r10, #BLD_SET]
    tst r0, #2
    beq bfd_no_gain
    ldr r1, [r10, #BLD_PPEAK]
    cmp r1, #0
    beq bfd_no_gain
    ldr r0, =TAKE_PEAK*0x10000
    bl bld_divide
    mov r8, r0
    b bfd_begin
bfd_no_gain:
    cmp r7, r9
    movlo r7, r9
bfd_begin:
    ldr r4, [r10, #BLD_TAKE]
    add r4, r4, #TAKE_HEAD
    mul r0, r7, r5
    add r4, r4, r0
    ldr r12, =LM_OS_TICKS
    ldr r12, [r12]
bfd_block:
    mov r3, #256
bfd_frame:
    cmp r7, r6
    bhs bfd_end
    mov r2, r5
    push {r3}
    mov r3, #0x10000
    cmp r7, r9
    blo bfd_sample
    sub r0, r6, r7
    sub r0, r0, #1
    mul r3, r0, r11
    mov r3, r3, lsr #8
bfd_sample:
    ldrsh r0, [r4]
    mul r1, r0, r8
    mov r1, r1, asr #16
    cmp r3, #0x10000
    beq bfd_put
    mul r0, r1, r3
    mov r1, r0, asr #16
bfd_put:
    strh r1, [r4]
    add r4, r4, #2
    subs r2, r2, #2
    bne bfd_sample
    pop {r3}
    add r7, r7, #1
    subs r3, r3, #1
    bne bfd_frame
    ldr r0, =LM_OS_TICKS
    ldr r0, [r0]
    sub r0, r0, r12
    cmp r0, #10
    blo bfd_block
bfd_end:
    str r7, [r10, #BLD_PPOS]
    cmp r7, r6
    poplo {pc}
    ldr r0, [r10, #BLD_ACTIVE]
    cmp r0, #3
    moveq r0, #ST_CHAIN_PLACE
    bleq bld_go
    popeq {pc}
    ldrh r0, [r10, #BLD_STEP]
    bl bld_row
    ldr r1, [r10, #BLD_TAKE]
    str r1, [r0, #ROW_ENTRY]
    ldr r1, [r10, #BLD_TPCM]
    str r1, [r0, #ROW_PCM]
    ldr r1, [r10, #BLD_TALLOC]
    str r1, [r0, #ROW_ROOM]
    mov r1, #0
    str r1, [r0, #ROW_FLAGS]
    ldrh r0, [r10, #BLD_STEP]
    add r0, r0, #1
    bl bld_input_of
    mov r1, #ST_TAKEN
    bl bld_put
    pop {pc}
.pool

; ---- behind a take: go on, save or drop it
bld_st_taken:
    push {lr}
    mov r0, #4
    str r0, [r10, #BLD_ACTIVE]
    bl bld_put_verdict
bld_ask_continue:
    mov r0, #1
    strb r0, [r10, #BLD_CHOICE]
    mov r0, #PR_CONTINUE
    bl bld_ask
    pop {pc}

; The note of a result that did not reach W, and back to the keys. Clobbers r0, r1.
bld_put_verdict:
    push {lr}
    ldrb r0, [r10, #BLD_VERDICT]
    cmp r0, #0
    blne bld_note
    bl bld_idle
    pop {pc}

; EXIT on a question, r5 which one.
bld_answer_exit:
    cmp r5, #PR_PRESET
    bhs bld_preset_no
    push {lr}
    cmp r5, #PR_NAME
    beq bld_ask_continue
    cmp r5, #PR_CLEAR
    beq bae_clear
    bl bld_hear_end             ; CONTINUE?: the take goes and the step stays open
    mov r0, #0
    strb r0, [r10, #BLD_PROMPT]
    ldrh r0, [r10, #BLD_STEP]
    bl bld_row
    mov r1, #0
    str r1, [r0, #ROW_ENTRY]
    ldrh r0, [r10, #BLD_STEP]
    bl bld_input_of
    mov r1, #ST_DROPPED
    bl bld_put
    pop {pc}
bae_clear:
    ldrb r1, [r10, #BLD_CONFIRM]
    mov r0, #0xFF
    strb r0, [r10, #BLD_CONFIRM]
    cmp r1, #2
    beq bld_ask_continue
    mov r0, #0
    strb r0, [r10, #BLD_PROMPT]
    pop {pc}

bld_st_dropped:
    push {lr}
    mov r0, #1
    str r0, [r10, #BLD_ACTIVE]
    bl bld_put_verdict
    pop {pc}

; WRITE on a question, MENU too on CLEAR HISTORY. r5 which one.
bld_answer_write:
    cmp r5, #PR_PRESET
    bhs bld_preset_yes
    push {lr}
    cmp r5, #PR_NAME
    beq baw_save
    cmp r5, #PR_CLEAR
    beq baw_clear
    ldrb r0, [r10, #BLD_CHOICE]
    cmp r0, #0
    beq baw_name
    bl bld_hear_end
    bl bld_continue
    pop {pc}
baw_name:
    mov r0, #2                  ; a name that is free
    str r0, [r10, #BLD_OENTRY]
    mov r0, #8
    bl bld_post
    mov r0, #0
    strb r0, [r10, #BLD_CURSOR]
    mov r0, #ST_NAME
    bl bld_go
    pop {pc}
baw_save:
    ldrb r0, [r10, #BLD_NAME]
    cmp r0, #0
    cmpne r0, #32
    popeq {pc}                  ; a sample needs a name that begins with a letter
    bl bld_hear_end
    mov r0, #1
    strb r0, [r10, #BLD_BUSY]
    mov r0, #0
    strb r0, [r10, #BLD_PROMPT]
    mov r0, #ST_SAVE
    bl bld_go
    pop {pc}
baw_clear:
    mov r0, #0
    strb r0, [r10, #BLD_PROMPT]
    bl bld_clear
    pop {pc}

; ---- hearing the result
; Once per frame: while CONTINUE? or the name stands, every pad plays slot W, as in SAMPLE EDIT. The firmware keeps the live
; pattern meanwhile, so whoever touches it calls bld_hear_end first. Keeps r10 only.
bld_hear:
    ldrb r0, [r10, #BLD_HEAR]
    cmp r0, #1
    bxeq lr
    ldr r0, [r10, #BLD_ACTIVE]
    cmp r0, #4
    bxne lr
    ldrb r0, [r10, #BLD_PROMPT]
    cmp r0, #PR_CONTINUE
    cmpne r0, #PR_NAME
    ldreq r0, =HW_TRANSPORT
    ldreq r0, [r0]
    cmpeq r0, #0
    ldrbeq r0, [r10, #BLD_WSTEP]
    cmpeq r0, #0xFF
    bxne lr
    ldrb r0, [r10, #BLD_INW]    ; the result could not be loaded: slot W is empty
    cmp r0, #0xFF
    bxeq lr
    push {r4, r5, lr}
    mov r0, #1
    strb r0, [r10, #BLD_HEAR]
    ldr r5, =BLD_FOLLOW
    ldr r0, =BLD_SELECTION
    ldr r0, [r0]
    ldrb r0, [r0, #0x14]
    str r0, [r5, #HE_PART]
    ldr r12, =BLD_PADS_OBJECT
    blx r12
    mov r4, r0
    ldr r0, [r4, #0x308]
    str r0, [r5, #HE_PAD_MODE]
    ldr r12, =BLD_SOURCE_MANAGER
    blx r12
    ldr r1, [r0, #0x3FC]
    strh r1, [r10, #BLD_EDITSLOT]
    ldrh r1, [r10, #BLD_SLOT_W]
    ldr r12, =BLD_BIND_PADS
    blx r12
    mov r0, r4
    mov r1, #13
    ldr r12, =BLD_PAD_MODE
    blx r12
    pop {r4, r5, pc}

; The pads play the pattern again, and it is the live one again. Nothing to do when bld_hear did not run. Keeps r4 to r11.
bld_hear_end:
    ldrb r0, [r10, #BLD_HEAR]
    cmp r0, #1
    bxne lr
    push {r4, r5, lr}
    mov r0, #0
    strb r0, [r10, #BLD_HEAR]
    ldr r5, =BLD_FOLLOW
    bl bld_stop_transport
    mov r0, #0
    mov r1, #0
    mov r2, #0
    mov r3, #1
    ldr r12, =BLD_PLAY_PAD
    blx r12
    ldr r0, =BLD_SELECTION
    ldr r0, [r0]
    ldr r1, [r5, #HE_PART]
    ldr r12, =BLD_SELECT_PART
    blx r12
    ldr r12, =BLD_SOURCE_MANAGER
    blx r12
    mov r4, r0
    ldr r12, =BLD_UNBIND_PADS
    blx r12
    ldrh r0, [r10, #BLD_EDITSLOT]
    str r0, [r4, #0x3FC]
    ldr r12, =BLD_PADS_OBJECT
    blx r12
    ldr r1, [r5, #HE_PAD_MODE]
    ldr r12, =BLD_PAD_MODE
    blx r12
    pop {r4, r5, pc}
.pool

; ---- the next step
; CONTINUE? yes: the live pattern and the options stay in the step's row, and a new step opens on an empty pattern.
bld_continue:
    push {r4, r5, lr}
    ldrh r0, [r10, #BLD_STEP]
    bl bld_row
    mov r4, r0
    bl bld_keep_options
    bl bld_keep_live
    bl bld_take_size
    mov r1, r0
    ldr r5, [r4, #ROW_ENTRY]
    sub r5, r5, #BLD_PATTERN_BYTES
    mov r0, r5
    ldrh r2, [r10, #BLD_COUNT]
    add r2, r2, #1
    bl bld_fits
    cmp r0, #2
    bne bco_open
    mov r0, #2
    strb r0, [r10, #BLD_CONFIRM]
    mov r0, #PR_CLEAR
    bl bld_ask
    pop {r4, r5, pc}
bco_open:
    ldrh r0, [r10, #BLD_COUNT]
    add r0, r0, #1
    strh r0, [r10, #BLD_COUNT]
    add r0, r0, #1
    mov r1, r5
    bl bld_open_step
    bl bld_new_pattern
    pop {r4, r5, pc}

; The open step begins: an empty pattern of four bars at the tempo and beat of the last one, slot W on step 1 of part 1.
; Clobbers r0 to r3 and r12.
bld_new_pattern:
    push {r4-r6, lr}
    ldr r4, =SC_PATPTR
    ldr r4, [r4]
    ldrh r5, [r4, #4+34]
    ldrb r6, [r4, #4+38]
    ldrh r0, [r10, #BLD_STEP]
    bl bld_row
    ldr r4, [r0, #ROW_PATTERN]
    mov r0, r4
    bl bld_blank_pattern
    strh r5, [r4, #34]
    strb r6, [r4, #38]
    ldr r1, =W_PART_MUTE
    mov r0, #0
    strb r0, [r4, r1]
    ldr r1, =W_PART_SAMPLE
    add r1, r4, r1
    ldrh r0, [r10, #BLD_SLOT_W]
    strh r0, [r1]
    ldr r1, =W_STEP_NOTE
    add r1, r4, r1
    mov r0, #1
    strb r0, [r1]
    strb r0, [r1, #3]
    mov r0, #W_NOTE_PLUS_1
    strb r0, [r1, #4]
    mov r0, r4
    bl bld_load_live
    ldr r0, =SC_PATPTR
    ldr r0, [r0]
    mov r1, #3                  ; four bars
    mov r2, #1
    ldr r12, =BLD_SET_LENGTH
    blx r12
    bl bld_keep_live
    bl bld_live_sum
    ldr r1, =BLD_PRESET
    str r0, [r1, #PS_SUM]
    mov r0, #0
    strb r0, [r10, #BLD_PROMPT]
    mov r0, #1
    str r0, [r10, #BLD_ACTIVE]
    mov r0, #0
    bl bld_page_go
    pop {r4-r6, pc}
.pool

; ---- CLEAR HISTORY
; The last result becomes the base below everything and the steps start at 1 again. CONFIRM says where it was asked: 1 at
; WRITE, the open step keeps its pattern and is recorded then; 2 at CONTINUE?, a new step opens.
bld_clear:
    push {r4, lr}
    ldrb r1, [r10, #BLD_CONFIRM]
    ldrh r0, [r10, #BLD_COUNT]  ; the last step with a result: the one asked about has not been counted yet
    cmp r1, #2
    addeq r0, r0, #1
    bl bld_input_of
    mov r4, r0
    strb r0, [r10, #BLD_PUTROW]
    bl bld_row_at
    ldr r1, [r0, #ROW_ENTRY]
    ldr r2, [r0, #ROW_PCM]
    ldr r3, [r0, #ROW_ROOM]
    ldr r0, =BLD_ROWS
    sub r0, r0, r3
    ldr r3, =TAKE_HEAD+31
    add r2, r2, r3
    bic r2, r2, #31
    bl bld_move
    mov r0, #1
    strb r0, [r10, #BLD_BUSY]
    mov r0, #ST_CLEAR
    bl bld_go
    pop {r4, pc}

bld_st_clear:
    push {lr}
    bl bld_move_on
    cmp r0, #0
    popeq {pc}
    ldrb r0, [r10, #BLD_PUTROW]
    bl bld_row_at
    ldr r4, =BLD_ROWS
    mov r1, #0
bcl_word:
    ldr r2, [r0, r1]
    str r2, [r4, r1]
    add r1, r1, #4
    cmp r1, #BLD_ROW_BYTES
    blo bcl_word
    ldr r5, [r10, #BLD_MDST]
    str r5, [r4, #ROW_ENTRY]
    mov r0, #0
    str r0, [r4, #ROW_PATTERN]
    str r0, [r4, #ROW_FLAGS]
    strh r0, [r10, #BLD_COUNT]
    mov r0, #1
    strb r0, [r10, #BLD_HASBASE]
    ldrb r0, [r10, #BLD_PUTROW]
    ldrb r1, [r10, #BLD_INW]
    add r0, r0, #1
    cmp r0, r1
    moveq r0, #1
    movne r0, #0xFF
    strb r0, [r10, #BLD_INW]
    mov r0, #1
    sub r1, r5, #BLD_PATTERN_BYTES
    bl bld_open_step
    bl bld_idle
    ldrb r4, [r10, #BLD_CONFIRM]
    mov r0, #0xFF
    strb r0, [r10, #BLD_CONFIRM]
    cmp r4, #2
    beq bcl_new
    bl bld_keep_live
    bl bld_record
    pop {pc}
bcl_new:
    bl bld_new_pattern
    pop {pc}
.pool

; r0 to, r1 from, r2 bytes (a multiple of 32): what bld_move_on copies, overlapping or not.
bld_move:
    str r0, [r10, #BLD_MDST]
    str r1, [r10, #BLD_MSRC]
    str r2, [r10, #BLD_MLEN]
    mov r3, #0
    str r3, [r10, #BLD_MDONE]
    bx lr

; Moves for at most 10 ms. -> r0 = 1 when all of it is there. Clobbers r1 to r9, r11, r12.
bld_move_on:
    ldr r4, [r10, #BLD_MDST]
    ldr r5, [r10, #BLD_MSRC]
    ldr r6, [r10, #BLD_MLEN]
    ldr r7, [r10, #BLD_MDONE]
    ldr r8, =LM_OS_TICKS
    ldr r9, [r8]
    cmp r4, r5
    beq bmv_all
    bhi bmv_down
    add r4, r4, r7
    add r5, r5, r7
bmv_up_block:
    mov r11, #128
bmv_up:
    cmp r7, r6
    bhs bmv_all
    mov r12, #4
bmv_up_pair:
    ldr r0, [r5], #4
    ldr r1, [r5], #4
    str r0, [r4], #4
    str r1, [r4], #4
    subs r12, r12, #1
    bne bmv_up_pair
    add r7, r7, #32
    subs r11, r11, #1
    bne bmv_up
    ldr r0, [r8]
    sub r0, r0, r9
    cmp r0, #10
    blo bmv_up_block
    b bmv_later
bmv_down:                       ; to a higher place: from the end
    sub r0, r6, r7
    add r4, r4, r0
    add r5, r5, r0
bmv_down_block:
    mov r11, #128
bmv_down_next:
    cmp r7, r6
    bhs bmv_all
    mov r12, #4
bmv_down_pair:
    ldr r0, [r5, #-4]!
    ldr r1, [r5, #-4]!
    str r0, [r4, #-4]!
    str r1, [r4, #-4]!
    subs r12, r12, #1
    bne bmv_down_pair
    add r7, r7, #32
    subs r11, r11, #1
    bne bmv_down_next
    ldr r0, [r8]
    sub r0, r0, r9
    cmp r0, #10
    blo bmv_down_block
bmv_later:
    str r7, [r10, #BLD_MDONE]
    mov r0, #0
    bx lr
bmv_all:
    str r6, [r10, #BLD_MDONE]
    mov r0, #1
    bx lr
.pool

; ---- going through the steps
; r0 = the clicks: the step shown changes at once, its pattern comes when the dial has rested for a third of a second.
bld_browse:
    push {lr}
    ldrh r1, [r10, #BLD_STEP]
    add r0, r0, r1
    ldrh r2, [r10, #BLD_COUNT]
    add r2, r2, #1
    cmp r0, r2
    movgt r0, r2
    cmp r0, #1
    movlt r0, #1
    cmp r0, r1
    strhne r0, [r10, #BLD_STEP]
    movne r0, #8
    strbne r0, [r10, #BLD_REST]
    pop {pc}

; Once per frame.
bld_browse_tick:
    ldrb r0, [r10, #BLD_REST]
    subs r0, r0, #1
    bxmi lr
    strb r0, [r10, #BLD_REST]
    bxne lr

; The shown step's pattern and options are the live ones, now; what was live goes back into its row, marked when it changed.
; Clobbers r0 to r3 and r12.
bld_settle_step:
    push {r4, r5, lr}
    mov r0, #0
    strb r0, [r10, #BLD_REST]
    ldrh r4, [r10, #BLD_STEP]
    ldrh r0, [r10, #BLD_LIVESTEP]
    cmp r0, r4
    beq bse_marks
    bl bld_store_live
    mov r0, r4
    bl bld_show_step
bse_marks:
    bl bld_mark_input
    pop {r4, r5, pc}

; r0 a step -> it is live, with its options. Clobbers r0 to r3 and r12.
bld_show_step:
    push {r4, lr}
    strh r0, [r10, #BLD_LIVESTEP]
    bl bld_row
    mov r4, r0
    ldrb r0, [r4, #ROW_SEL]
    strb r0, [r10, #BLD_SEL]
    ldrb r0, [r4, #ROW_SET]
    strb r0, [r10, #BLD_SET]
    ldrb r0, [r4, #ROW_FADE]
    strb r0, [r10, #BLD_FADE]
    ldr r0, [r4, #ROW_LOOP]
    str r0, [r10, #BLD_LOOP]
    ldr r0, [r4, #ROW_PATTERN]
    bl bld_load_live
    pop {r4, pc}

; The live pattern and the options go into the row of LIVESTEP; the row is marked when they differ. Clobbers r0 to r3, r12.
bld_store_live:
    push {r4-r7, lr}
    ldrh r0, [r10, #BLD_LIVESTEP]
    bl bld_row
    mov r4, r0
    mov r7, #0
    ldrb r0, [r4, #ROW_SEL]
    ldrb r1, [r10, #BLD_SEL]
    cmp r0, r1
    movne r7, #1
    ldrb r0, [r4, #ROW_SET]
    ldrb r1, [r10, #BLD_SET]
    cmp r0, r1
    movne r7, #1
    ldrb r0, [r4, #ROW_FADE]
    ldrb r1, [r10, #BLD_FADE]
    cmp r0, r1
    movne r7, #1
    ldr r0, [r4, #ROW_LOOP]
    ldr r1, [r10, #BLD_LOOP]
    cmp r0, r1
    movne r7, #1
    ldr r5, [r4, #ROW_PATTERN]
    ldr r6, =SC_PATPTR
    ldr r6, [r6]
    add r6, r6, #4
    ldr r2, =BLD_PATTERN_BYTES-4
bkl_word:
    ldr r0, [r5, r2]
    ldr r1, [r6, r2]
    eor r0, r0, r1
    cmp r2, #0x3C               ; its bytes 0, 2 and 3 are the firmware's own, 0x10 to 0x1F the name Build Mode writes
    andeq r0, r0, #0xFF00
    cmp r0, #0
    beq bkl_same
    sub r1, r2, #0x10
    cmp r1, #0x0C
    movhi r7, #1
bkl_same:
    subs r2, r2, #4
    bpl bkl_word
    ldr r0, [r4, #ROW_FLAGS]
    orr r0, r0, r7
    str r0, [r4, #ROW_FLAGS]
    mov r0, r4
    bl bld_keep_options
    bl bld_keep_live
    pop {r4-r7, pc}

; FLAGS bit 0: a step before the shown one has a result that is older than its pattern. Clobbers r0 to r3.
bld_mark_input:
    push {r4, lr}
    ldrb r4, [r10, #BLD_FLAGS]
    bic r4, r4, #1
    mov r0, #1
    bl bld_row
    ldrh r2, [r10, #BLD_STEP]
bmi_row:
    subs r2, r2, #1
    beq bmi_done
    ldr r1, [r0, #ROW_FLAGS]
    cmp r1, #0
    orrne r4, r4, #1
    add r0, r0, #BLD_ROW_BYTES
    b bmi_row
bmi_done:
    strb r4, [r10, #BLD_FLAGS]
    pop {r4, pc}

; MENU: what the shown step plays on part 1 goes to W, unless it is there. With AFTERLOAD a take follows.
bld_load_shown_step:
    push {lr}
    bl bld_settle_step
    bl bld_input_loaded
    popeq {pc}
    ldrh r0, [r10, #BLD_STEP]
    bl bld_input_of
    mov r1, #ST_SHOWN
    bl bld_put
    pop {pc}

bld_st_shown:
    push {lr}
    bl bld_put_verdict
    ldrb r2, [r10, #BLD_AFTERLOAD]
    mov r0, #0
    strb r0, [r10, #BLD_AFTERLOAD]
    ldrb r0, [r10, #BLD_VERDICT]
    cmp r0, #0
    popne {pc}
    cmp r2, #1
    bleq bld_record
    pop {pc}
.pool

; ---- recording steps again: from the first changed one to the shown one, each from the result before it
bld_chain:
    push {r4, lr}
    bl bld_store_live
    ldrb r0, [r10, #BLD_FLAGS]
    tst r0, #1
    ldrh r4, [r10, #BLD_STEP]
    strb r4, [r10, #BLD_RRTO]
    movne r4, #1
    strb r4, [r10, #BLD_RRFROM]
    bne bch_go
    mov r0, r4                  ; an older step on its own, changed or not
    bl bld_row
    ldr r1, [r0, #ROW_FLAGS]
    orr r1, r1, #1
    str r1, [r0, #ROW_FLAGS]
bch_go:
    mov r0, #3
    str r0, [r10, #BLD_ACTIVE]
    mov r0, #1
    strb r0, [r10, #BLD_BUSY]
    bl bld_forget_keys
    mov r0, #ST_CHAIN
    bl bld_go
    pop {r4, pc}

bld_st_chain:
    push {lr}
    bl bld_called_off
    bne bcn_end
bcn_step:
    ldrb r4, [r10, #BLD_RRFROM]
    ldrb r0, [r10, #BLD_RRTO]
    cmp r4, r0
    bhi bcn_end
    mov r0, r4
    bl bld_row
    ldr r1, [r0, #ROW_ENTRY]
    cmp r1, #0
    ldrne r1, [r0, #ROW_FLAGS]
    cmpne r1, #0
    bne bcn_found
    add r4, r4, #1
    strb r4, [r10, #BLD_RRFROM]
    b bcn_step
bcn_found:
    strh r4, [r10, #BLD_STEP]
    bl bld_input_loaded
    mov r0, #0
    strbeq r0, [r10, #BLD_VERDICT]
    moveq r0, #ST_CHAIN_LOADED
    bleq bld_go
    popeq {pc}
    mov r0, r4
    bl bld_input_of
    mov r1, #ST_CHAIN_LOADED
    bl bld_put
    pop {pc}
bcn_end:
    mov r0, #ST_CHAIN_END
    bl bld_go
    pop {pc}

bld_st_chain_loaded:
    push {lr}
    ldrb r0, [r10, #BLD_VERDICT]
    cmp r0, #0
    bne bcd_failed
    ldrh r0, [r10, #BLD_STEP]
    bl bld_show_step
    mov r0, #0
    strb r0, [r10, #BLD_PPHASE]
    bl bld_load_samples
    pop {pc}
bcd_failed:
    bl bld_take_refused
    pop {pc}

; The new result is as long as it is: the steps below the old one move by the difference, then it takes the old one's place.
bld_st_chain_place:
    push {lr}
    ldrh r0, [r10, #BLD_STEP]
    bl bld_row
    mov r4, r0
    bl bld_lowest
    ldr r1, [r4, #ROW_ROOM]
    ldr r2, [r10, #BLD_TALLOC]
    sub r3, r2, r1
    mov r1, r0
    sub r0, r1, r3
    ldr r2, [r4, #ROW_ENTRY]
    sub r2, r2, r1
    bl bld_move
    mov r0, #ST_CHAIN_MOVED
    bl bld_go
    pop {pc}

bld_st_chain_moved:
    push {lr}
    bl bld_move_on
    cmp r0, #0
    popeq {pc}
    ldr r5, [r10, #BLD_MSRC]
    ldr r0, [r10, #BLD_MDST]
    sub r5, r0, r5              ; what is added to every address below the old result
    ldrh r4, [r10, #BLD_STEP]
    mov r0, r4
    bl bld_row
    ldr r1, [r0, #ROW_ENTRY]
    add r1, r1, r5
    str r1, [r0, #ROW_ENTRY]
    ldr r2, [r10, #BLD_TALLOC]
    str r2, [r0, #ROW_ROOM]
    ldr r2, [r10, #BLD_TPCM]
    str r2, [r0, #ROW_PCM]
    ldrh r3, [r10, #BLD_COUNT]
    add r3, r3, #1
bcm_row:
    cmp r4, r3
    bhs bcm_take
    add r4, r4, #1
    add r0, r0, #BLD_ROW_BYTES
    ldr r2, [r0, #ROW_ENTRY]
    cmp r2, #0
    addne r2, r2, r5
    strne r2, [r0, #ROW_ENTRY]
    ldr r2, [r0, #ROW_PATTERN]
    add r2, r2, r5
    str r2, [r0, #ROW_PATTERN]
    b bcm_row
bcm_take:
    mov r0, r1
    ldr r1, [r10, #BLD_TAKE]
    ldr r2, [r10, #BLD_TPCM]
    ldr r3, =TAKE_HEAD+31
    add r2, r2, r3
    bic r2, r2, #31
    bl bld_move
    mov r0, #ST_CHAIN_PLACED
    bl bld_go
    pop {pc}

bld_st_chain_placed:
    push {lr}
    bl bld_move_on
    cmp r0, #0
    popeq {pc}
    ldrh r4, [r10, #BLD_STEP]
    mov r0, r4
    bl bld_row
    mov r1, #0
    str r1, [r0, #ROW_FLAGS]
    ldrh r1, [r10, #BLD_COUNT]
    cmp r4, r1
    movlo r1, #2                ; the next step's result was made with the old one
    strlo r1, [r0, #BLD_ROW_BYTES+ROW_FLAGS]
    add r0, r4, #1
    strb r0, [r10, #BLD_RRFROM]
    bl bld_input_of
    ldrb r1, [r10, #BLD_INW]
    cmp r0, r1
    moveq r1, #0xFF
    strbeq r1, [r10, #BLD_INW]
    mov r0, #ST_CHAIN
    bl bld_go
    pop {pc}
.pool

; However it ended: the step it was asked for is live again, with its input on W.
bld_st_chain_end:
    push {lr}
    ldrb r0, [r10, #BLD_RRTO]
    strh r0, [r10, #BLD_STEP]
    bl bld_show_step
    bl bld_input_loaded
    mov r0, #0
    strbeq r0, [r10, #BLD_VERDICT]
    moveq r0, #ST_CHAIN_DONE
    bleq bld_go
    popeq {pc}
    ldrh r0, [r10, #BLD_STEP]
    bl bld_input_of
    mov r1, #ST_CHAIN_DONE
    bl bld_put
    pop {pc}

bld_st_chain_done:
    push {lr}
    mov r0, #1
    str r0, [r10, #BLD_ACTIVE]
    mov r0, #0xFF
    strb r0, [r10, #BLD_RRFROM]
    bl bld_mark_input
    bl bld_forget_keys
    bl bld_put_verdict
    pop {pc}

; ---- the name and the number of the sample
bld_st_name:
    push {lr}
    bl bld_result
    cmp r0, #0
    popeq {pc}
    ldr r0, =500                ; the first of the user's
    mov r1, #0
bld_find_slot:                  ; r0 where to look from, r1 = 1 downwards
    strh r0, [r10, #BLD_OSLOT]
    str r1, [r10, #BLD_OENTRY]
    mov r0, #8
    bl bld_post
    mov r0, #ST_NAME_SLOT
    bl bld_go
    pop {pc}

bld_st_name_slot:
    push {lr}
    bl bld_result
    cmp r0, #0
    popeq {pc}
    ldrh r0, [r10, #BLD_OSLOT]
    ldr r1, =0xFFFF
    cmp r0, r1
    strhne r0, [r10, #BLD_TARGET]
    beq bns_none
bns_page:
    bl bld_idle
    mov r0, #PR_NAME
    bl bld_ask
    pop {pc}
bns_none:                       ; on the dial: the last one stays; at first: there is no free number
    ldrb r0, [r10, #BLD_CURSOR]
    cmp r0, #16
    beq bns_page
    mov r0, #NT_SLOT
    bl bld_note
    bl bld_idle
    pop {pc}

; r0 = -1 or 1: the place in the name, behind its 16 letters the number.
bld_name_cursor:
    cmp r5, #PR_PRESET          ; a preset has no number behind its name
    movne r2, #16
    moveq r2, #15
    ldrb r1, [r10, #BLD_CURSOR]
    adds r0, r0, r1
    movmi r0, r2
    cmp r0, r2
    movhi r0, #0
    strb r0, [r10, #BLD_CURSOR]
    bx lr

; r0 = the clicks.
bld_name_wheel:
    push {r4, lr}
    mov r4, r0
    ldrb r2, [r10, #BLD_CURSOR]
    cmp r2, #16
    beq bnw_slot
    add r3, r10, r2
    ldrb r0, [r3, #BLD_NAME]
    ldr r2, =bld_name_letters
    mov r1, #0
bnw_find:
    ldrb r12, [r2, r1]
    cmp r12, r0
    beq bnw_found
    add r1, r1, #1
    cmp r1, #BLD_LETTERS
    blo bnw_find
    mov r1, #0
bnw_found:
    add r1, r1, r4
bnw_low:
    cmp r1, #0
    addlt r1, r1, #BLD_LETTERS
    blt bnw_low
bnw_high:
    cmp r1, #BLD_LETTERS
    subge r1, r1, #BLD_LETTERS
    bge bnw_high
    ldrb r0, [r2, r1]
    strb r0, [r3, #BLD_NAME]
    sub r1, r10, #1             ; no end inside the name
bnw_gap:
    sub r3, r3, #1
    cmp r3, r1
    bls bnw_done
    ldrb r0, [r3, #BLD_NAME]
    cmp r0, #0
    moveq r0, #32
    strbeq r0, [r3, #BLD_NAME]
    b bnw_gap
bnw_done:
    pop {r4, pc}
bnw_slot:
    ldrh r0, [r10, #BLD_TARGET]
    cmp r4, #0
    addgt r0, r0, #1
    suble r0, r0, #1
    movgt r1, #0
    movle r1, #1
    pop {r4}
    b bld_find_slot
bld_name_letters:
    .ascii " ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-"
.equ BLD_LETTERS, 38
.align 4
.pool

bld_draw_name:
    push {lr}
    ldrb r0, [r10, #BLD_PROMPT]
    cmp r0, #PR_PRESET
    ldreq r4, =str_build_presave
    ldrne r4, =str_build_save
    mov r6, #16
    bl bld_draw_line
    mov r1, #0
bdn_letter:
    add r0, r10, r1
    ldrb r0, [r0, #BLD_NAME]
    cmp r0, #0
    moveq r0, #32
    strb r0, [r8, r1]
    add r1, r1, #1
    cmp r1, #16
    blo bdn_letter
    mov r0, #0
    strb r0, [r8, r1]
    mov r4, r8
    mov r6, #31
    bl bld_draw_line
    ldrb r0, [r10, #BLD_PROMPT]
    cmp r0, #PR_PRESET
    beq bdn_cursor
    mov r7, r8
    ldr r1, =str_build_number
    bl bld_put_text
    ldrh r0, [r10, #BLD_TARGET]
    add r0, r0, #1
    bl bld_put_number
    mov r0, #0
    strb r0, [r7]
    mov r4, r8
    mov r6, #47
    bl bld_draw_line
bdn_cursor:
    ldrb r4, [r10, #BLD_CURSOR] ; a line below what the dial changes
    cmp r4, #16
    addne r4, r4, r4, lsl #1
    addne r4, r4, r4
    addne r4, r4, #4
    movne r5, #5
    movne r6, #40
    moveq r4, #4
    moveq r5, #60
    moveq r6, #56
bdn_line:
    mov r0, r4
    mov r1, r6
    mov r2, #1
    bl display_set_pixel
    add r4, r4, #1
    subs r5, r5, #1
    bne bdn_line
    pop {pc}
.pool

; ---- saving: W's memory first, then the sample at its own number, then the card. A failure brings W back.
bld_st_save:
    push {lr}
    bl bld_halted
    cmp r0, #1
    poplo {pc}
    bhi bsv_failed
    ldrh r0, [r10, #BLD_SLOT_W]
    strh r0, [r10, #BLD_OSLOT]
    mov r0, #0xFF
    strb r0, [r10, #BLD_INW]
    mov r0, #3
    bl bld_post
    mov r0, #ST_SAVE_ROOM
    bl bld_go
    pop {pc}
bsv_failed:
    ldrh r0, [r10, #BLD_STEP]
    add r0, r0, #1
    bl bld_input_of
    mov r1, #ST_SAVE_BACK
    bl bld_put
    pop {pc}

bld_st_save_room:
    push {lr}
    bl bld_result
    cmp r0, #1
    poplo {pc}
    bhi bsv_lost
    ldrh r0, [r10, #BLD_STEP]
    add r0, r0, #1
    bl bld_input_of
    strb r0, [r10, #BLD_PUTROW]
    bl bld_put_order
    ldrh r0, [r10, #BLD_TARGET]
    strh r0, [r10, #BLD_OSLOT]
    mov r0, #ST_SAVE_INSTALLED
    bl bld_go
    pop {pc}
bsv_lost:
    cmp r0, #3
    bne bsv_failed
    mov r0, #WHY_LOCKED
    bl bld_abort
    pop {pc}

bld_st_save_installed:
    push {lr}
    bl bld_result
    cmp r0, #1
    poplo {pc}
    bhi bsi_failed
    bl bld_trim_name
    mov r0, #4
    bl bld_post
    mov r0, #ST_SAVE_WRITTEN
    bl bld_go
    pop {pc}

bld_st_save_written:
    push {lr}
    bl bld_result
    cmp r0, #1
    poplo {pc}
    bhi bsi_failed
    mov r0, #NT_SAVED
    bl bld_note
    mov r0, #ST_LEAVE
    bl bld_go
    pop {pc}
bsi_failed:
    cmp r0, #3
    beq bsv_lost
    mov r0, #3                  ; OSLOT is still the sample's number
    bl bld_post
    mov r0, #ST_SAVE_UNDONE
    bl bld_go
    pop {pc}

bld_st_save_undone:
    push {lr}
    bl bld_result
    cmp r0, #0
    popeq {pc}
    b bsv_failed

bld_st_save_back:
    push {lr}
    bl bld_idle
    mov r0, #NT_SAVEFAILED
    bl bld_note
    mov r0, #PR_NAME
    bl bld_ask
    pop {pc}

; The blanks behind the name go. Clobbers r0 to r2.
bld_trim_name:
    mov r1, #15
    mov r2, #0
btn_letter:
    add r0, r10, r1
    ldrb r0, [r0, #BLD_NAME]
    cmp r0, #0
    cmpne r0, #32
    bxne lr
    add r0, r10, r1
    strb r2, [r0, #BLD_NAME]
    subs r1, r1, #1
    bpl btn_letter
    bx lr

; -> r0 how far the open order is in percent, 255 when it says nothing. Clobbers r1 to r3.
bld_progress:
    push {lr}
    ldrb r0, [r10, #BLD_ORDER]
    ldr r2, [r10, #BLD_ODONE]
    ldr r1, [r10, #BLD_TPCM]
    cmp r0, #1
    beq bpg_read
    cmp r0, #2
    bne bpg_none
    ldr r0, =BLD_SWAP
    ldr r3, [r0, #SW_J_STATE]
    cmp r3, #1
    ldreq r3, [r0, #SW_J_DONE]
    addeq r2, r2, r3
    b bpg_part
bpg_read:
    mov r2, r2, lsl #2          ; it counts halfwords, and the PCM is all there is
bpg_part:
    mov r0, #50
    mul r0, r2, r0
    cmp r1, #0
    beq bpg_none
    bl bld_divide
    cmp r0, #100
    movhi r0, #100
    pop {pc}
bpg_none:
    mov r0, #255
    pop {pc}
.pool
