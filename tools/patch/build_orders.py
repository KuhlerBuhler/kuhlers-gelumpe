# SPDX-License-Identifier: GPL-2.0-or-later
"""Build Mode's orders to the sample memory (docs/hintergrund/build-mode.md), assembled with the sample swap.

The UI task (script_build.s) writes one order at a time into the block of build_mode.py; the command task runs it here, in the
sample swap's own step, because only that step may touch the sample rows, the DSP memory and the swap's buffers.

  1 READ     the take OSLOT -> the lease entry OENTRY (descriptor, PCM, zeros up to 32 bytes)
  2 INSTALL  the entry OENTRY with TPCM bytes of PCM -> the slot OSLOT
  3 DELETE   the row of OSLOT, in the sample memory only
  4 SAVE     the slot OSLOT under NAME to the card
  5 UNLOAD   every sample nothing plays; with OENTRY bit 0 the live pattern's stay
  6 LEASE    stops the swap's jobs, takes the lease, finds the slots W and T
  7 RETURN   gives the lease and the slots back
  8 FIND     the next free slot from OSLOT on (OENTRY bit 0: downwards), with bit 1 a free default name instead

RESULT is 1 done, 2 failed, 3 the DSP transport is locked until a restart. An order that ends, or is given up because the UI
task set CANCEL, publishes ACKSEQ and then QUIET: from then on nothing here reads or writes the lease.
"""
import re

import build_mode
import card_gate

READ, INSTALL, DELETE, SAVE, UNLOAD, TAKE_LEASE, RETURN_LEASE, FIND = range(1, 9)
TRIES = 50                      # steps an order waits for a lock or a busy port before it fails: two seconds
READ_WORDS = 32768              # the bounded transport's largest call
SUM_BYTES = 0x10000
DESCRIPTOR = 0x4A0
EXPORT = 0xC004EBD4             # (slot, descriptor, &DSP start, &PCM bytes, 0 on the stack) -> 1
RENAME = 0xC004E8C8             # (slot, name)

SOURCE = r"""
; Command task, once per round before the swap's step, also while the swap is off: the orders that need no swap job.
bld_orders:
    push {r4-r11, lr}
    ldr r11, =ST
    ldr r10, =BLD
    ldrb r4, [r10, #BLD_ORDER]
    sub r0, r4, #1
    cmp r0, #7
    bhi bo_out
    ldrb r0, [r10, #BLD_RESULT]
    cmp r0, #0
    bne bo_out
    strb r0, [r10, #BLD_QUIET]
    ldrb r9, [r10, #BLD_OSEQ]
    ldr r0, [r11, #TSTATE]      ; FF before its first use, 0 free, 1 a transfer, above that locked
    add r0, r0, #1
    cmp r0, #2
    movhi r0, #3
    bhi bo_locked
    ldrh r5, [r10, #BLD_OSLOT]
    ldrb r0, [r10, #BLD_CANCEL]
    cmp r0, #1
    beq bo_cancel
    ldr r0, =TIMER
    ldr r0, [r0, #0x10]
    str r0, [r11, #T0]
    ldr r6, [r10, #BLD_OENTRY]
    cmp r4, #3
    blo bo_read_or_install
    beq bo_delete
    cmp r4, #5
    blo bo_save
    beq bo_out
    cmp r4, #7
    blo bo_lease
    beq bo_return
    b bo_find
bo_read_or_install:
    cmp r4, #1
    beq bo_read
bo_out:
    pop {r4-r11, pc}

; The transport may still move words: the result says so and QUIET stays 0, which keeps the lease until a restart.
bo_locked:
    strb r0, [r10, #BLD_RESULT]
    b bo_out

bo_cancel:
    ldr r0, [r11, #J_STATE]
    cmp r0, #1
    ldreq r0, [r11, #J_SLOT]
    cmpeq r0, r5
    cmpeq r4, #2
    bleq pause_jobs
    cmp r4, #2
    bleq bld_forget_entry
    mov r0, #2
    bl bld_finish
    b bo_out

bo_retry:
    ldrb r0, [r10, #BLD_TRIES]
    add r0, r0, #1
    strb r0, [r10, #BLD_TRIES]
    cmp r0, #BLD_TRY_LIMIT
    blo bo_out
bo_failed:
    mov r0, #2
    b bo_finish
bo_done:
    mov r0, #1
bo_finish:
    bl bld_finish
    b bo_out
.pool

; r0 the result of order r4 with the number r9: published only while that order is still the open one. r10 the block.
bld_finish:
    .word 0xE10FC000            ; mrs r12, cpsr
    orr r1, r12, #0x80
    .word 0xE121F001            ; msr cpsr_c, r1
    ldrb r1, [r10, #BLD_ORDER]
    cmp r1, r4
    ldrbeq r1, [r10, #BLD_OSEQ]
    cmpeq r1, r9
    bne bf_stale
    strb r9, [r10, #BLD_ACKSEQ]
    mov r1, #1
    strb r1, [r10, #BLD_QUIET]
    strb r0, [r10, #BLD_RESULT]
bf_stale:
    .word 0xE121F00C            ; msr cpsr_c, r12
    bx lr

; r5 slot: its cache record no longer points into the lease.
bld_forget_entry:
    ldr r0, =DIR
    add r0, r0, r5, lsl #4
    mov r1, #0
    str r1, [r0]
    str r1, [r0, #4]
    str r1, [r0, #8]
    str r1, [r0, #12]
    bx lr

; ---- 1: the take into the lease, after the recording ended and before its window is closed
bo_read:
    ldr r7, [r10, #BLD_ODONE]
    cmp r7, #0
    bne bo_read_go
    mov r0, r5
    bl persist_enter
    cmp r0, #0
    bne bo_retry
    sub sp, sp, #8
    str r0, [sp]
    mov r0, r5
    mov r1, r6
    ldr r2, =BLD + BLD_TSTART
    ldr r3, =BLD + BLD_TPCM
    bl BLD_EXPORT
    add sp, sp, #8
    mov r8, r0
    bl sample_leave
    cmp r8, #1
    bne bo_failed
    ldr r0, [r10, #BLD_TSTART]
    ldr r1, [r10, #BLD_TPCM]
    orr r2, r0, r1
    tst r2, #1
    bne bo_failed
    ldr r2, =DSP_MIN
    cmp r0, r2
    blo bo_failed
    subs r2, r1, #0
    beq bo_failed
    adds r0, r0, r1
    bcs bo_failed
    ldr r2, =CURSOR
    ldr r2, [r2]
    cmp r0, r2
    bhi bo_failed
    add r1, r1, #BLD_DESCRIPTOR
    ldr r2, [r10, #BLD_TALLOC]
    cmp r1, r2
    bhi bo_failed
bo_read_go:
    mov r0, #FILE_READ
    bl owner_acquire
    cmp r0, #0
    bne bo_retry
    mov r8, r1
bo_read_chunk:
    ldr r7, [r10, #BLD_ODONE]
    ldr r3, [r10, #BLD_TPCM]
    rsb r3, r7, r3, lsr #1
    cmp r3, #BLD_READ_WORDS
    movhi r3, #BLD_READ_WORDS
    add r1, r6, r7, lsl #1
    add r1, r1, #BLD_DESCRIPTOR
    ldr r2, [r10, #BLD_TSTART]
    add r2, r2, r7, lsl #1
    add r7, r7, r3
    mov r0, #0
    bl transfer
    cmp r0, #BUSY
    beq bo_read_busy
    cmp r0, #0
    bne bo_read_bad
    str r7, [r10, #BLD_ODONE]
    mov r0, #0
    strb r0, [r10, #BLD_TRIES]
    ldr r3, [r10, #BLD_TPCM]
    cmp r7, r3, lsr #1
    bhs bo_read_all
    ldrb r0, [r10, #BLD_CANCEL]
    cmp r0, #1
    beq bo_read_pause
    bl step_spent
    cmp r0, #0
    beq bo_read_chunk
bo_read_pause:
    mov r0, r8
    bl owner_release
    b bo_out
bo_read_busy:
    mov r0, r8
    bl owner_release
    b bo_retry
bo_read_bad:
    mov r0, r8
    bl owner_release
    ldr r0, [r11, #TSTATE]
    cmp r0, #1
    movhi r0, #3
    bhi bo_locked
    b bo_failed
bo_read_all:
    mov r0, r8
    bl owner_release
    ldr r3, [r10, #BLD_TPCM]
    add r1, r6, #BLD_DESCRIPTOR
    add r1, r1, r3
    mov r0, #0
bo_read_pad:
    tst r1, #31
    beq bo_done
    strh r0, [r1]
    add r1, r1, #2
    b bo_read_pad
.pool

; ---- 3: only the row in the sample memory; the card never saw it
bo_delete:
    mov r0, r5
    bl resident
    cmp r0, #0
    beq bo_done
    mov r0, r5
    bl bld_drop_row
    cmp r0, #0
    bne bo_retry
    mov r0, r5
    bl resident
    cmp r0, #0
    beq bo_done
    b bo_failed

; r0 a slot with a row. The firmware's delete lowers the cursor only for a row that ends exactly there, but the swap rounds the
; cursor up to 32 bytes: without the second look the room of every other length stays lost for recordings. -> r0 as bld_delete_row
bld_drop_row:
    push {r4-r6, lr}
    mov r4, r0
    bl 0xC004E2F0
    ldr r1, =0x45C
    mul r2, r0, r1
    ldr r1, =META
    add r1, r1, r2
    ldr r5, [r1]
    ldr r6, [r1, #4]
    add r6, r5, r6
    add r6, r6, #31
    bic r6, r6, #31
    mov r0, r4
    bl bld_delete_row
    cmp r0, #0
    popne {r4-r6, pc}
    .word 0xE10FC000            ; mrs r12, cpsr
    orr r2, r12, #0x80
    .word 0xE121F002            ; msr cpsr_c, r2
    ldr r2, =CURSOR
    ldr r3, [r2]
    cmp r3, r6
    streq r5, [r2]
    .word 0xE121F00C
    pop {r4-r6, pc}
.pool

; persist_delete_row (native_sample_persistence.py) ends persist_delete's frame, so this opens the same one.
bld_delete_row:
    push {r4-r10, r11, r12, lr}
    mov r4, r0
    bl persist_enter
    cmp r0, #0
    popne {r4-r10, r11, r12, pc}
    mov r5, #0
    b persist_delete_row

; ---- 4: persist_enter first, alone: a refused lock is worth another try, a refused card is not
bo_save:
    ldr r0, =BLD_SD_INPUT       ; without a card the swap would give up on its file and stay off until a restart
    ldr r0, [r0]
    tst r0, #2
    bne bo_failed
    mov r0, r5
    bl persist_enter
    cmp r0, #0
    bne bo_retry
    mov r0, r5
    ldr r1, =BLD + BLD_NAME
    bl BLD_RENAME
    bl sample_leave
    mov r0, r5
    bl persist_save
    cmp r0, #0
    bne bo_failed
    mov r0, r5
    bl no_save_clear
    b bo_done

; ---- 6 and 7: the lease
bo_lease:
    ldr r0, [r11, #MODE]
    cmp r0, #1
    bne bo_failed
    bl bld_stop_jobs
    ldr r0, =BLD_LEASE
    str r0, [r10, #BLD_LOW]
    mvn r0, #0
    str r0, [r10, #BLD_SLOT_W]  ; W and T in one word
    ldr r0, =LAST_USER
    mvn r1, #0
    bl bld_free_slot
    cmn r0, #1
    beq bo_no_slot
    strh r0, [r10, #BLD_SLOT_W]
    mvn r1, #0
    bl bld_free_slot
    cmn r0, #1
    beq bo_no_slot
    strh r0, [r10, #BLD_SLOT_T]
    bl bld_no_save_set
    ldrh r0, [r10, #BLD_SLOT_W]
    bl bld_no_save_set
    b bo_done
bo_no_slot:
    mvn r0, #0
    str r0, [r10, #BLD_SLOT_W]
    str r0, [r10, #BLD_LOW]
    b bo_failed

bo_return:
    ldrh r5, [r10, #BLD_SLOT_W]
    bl bld_release_slot
    ldrh r5, [r10, #BLD_SLOT_T]
    bl bld_release_slot
    bl bld_stop_jobs
    mvn r0, #0
    str r0, [r10, #BLD_SLOT_W]
    str r0, [r10, #BLD_LOW]
    b bo_done

; r5 slot: its save lock goes when nothing is on it; a sample left on it keeps the lock until the swap moves it out.
bld_release_slot:
    push {r4, lr}
    ldr r0, =LAST_USER
    cmp r5, r0
    pophi {r4, pc}
    mov r0, r5
    bl resident
    cmp r0, #0
    moveq r0, r5
    bleq no_save_clear
    pop {r4, pc}

; A new cache generation: every job and every cache record from before is void.
bld_stop_jobs:
    .word 0xE10FC000
    orr r1, r12, #0x80
    .word 0xE121F001
    ldr r0, [r11, #GEN]
    add r0, r0, #1
    str r0, [r11, #GEN]
    mov r0, #0
    str r0, [r11, #J_STATE]
    str r0, [r11, #J_STAGED]
    str r0, [r11, #SESSION]
    str r0, [r11, #CFILL]
    .word 0xE121F00C
    bx lr

; r0 slot: the automatic saving leaves it alone (sample_swap.py:save_requested).
bld_no_save_set:
    mov r1, r0, lsr #5
    and r0, r0, #31
    ldr r2, =AUX + A_NOSAVE
    add r2, r2, r1, lsl #2
    mov r3, #1
    .word 0xE10FC000
    orr r1, r12, #0x80
    .word 0xE121F001
    ldr r1, [r2]
    orr r1, r1, r3, lsl r0
    str r1, [r2]
    .word 0xE121F00C
    bx lr
.pool

; r0 the first slot to look at, r1 1 or -1 -> r0 the first one that neither the file, a row, another slot's mapping nor
; Build Mode uses, -1 when there is none.
bld_free_slot:
    push {r4-r8, r10, r11, lr}
    ldr r11, =ST
    ldr r10, =BLD
    mov r4, r0
    mov r5, r1
    ldr r0, =FILE_OWNER + 8
    ldr r0, [r0]
    cmp r0, #0
    bne bs_none
    ldr r0, =HDR
    ldr r0, [r0]
    ldr r1, =HDR_MAGIC
    subs r6, r0, r1
    movne r6, #0
    moveq r6, #1
bs_slot:
    sub r0, r4, #500
    ldr r1, =LAST_USER - 500
    cmp r0, r1
    bhi bs_none
    ldrh r0, [r10, #BLD_SLOT_W]
    cmp r0, r4
    ldrhne r0, [r10, #BLD_SLOT_T]
    cmpne r0, r4
    beq bs_next
    cmp r6, #0
    ldrne r0, =HDR + 16
    ldrne r0, [r0, r4, lsl #2]
    cmpne r0, #0
    bne bs_next
    ldr r0, =META + 11
    ldr r1, =0x45C
    mla r0, r1, r4, r0
    ldrb r0, [r0]
    cmp r0, #0
    bne bs_next
    mov r0, r4
    mov r1, r6
    bl persist_mapping_owner
    cmp r0, #1
    bhi bs_none
    beq bs_next
    mov r0, r4
    bl resident
    cmp r0, #0
    moveq r0, r4
    popeq {r4-r8, r10, r11, pc}
bs_next:
    add r4, r4, r5
    b bs_slot
bs_none:
    mvn r0, #0
    pop {r4-r8, r10, r11, pc}
.pool

; ---- 8
bo_find:
    tst r6, #2
    bne bo_name
    tst r6, #1
    moveq r1, #1
    mvnne r1, #0
    mov r0, r5
    bl bld_free_slot
    strh r0, [r10, #BLD_OSLOT]
    b bo_done

; NAME = SAMPLE001 or the next number no sample of the file or the memory has.
bo_name:
    mov r7, #0
bn_number:
    add r7, r7, #1
    ldr r0, =999
    cmp r7, r0
    bhi bo_failed
    mov r0, r7
    mov r2, #0
bn_hundreds:
    subs r0, r0, #100
    addpl r2, r2, #1
    bpl bn_hundreds
    add r0, r0, #100
    mov r3, #0
bn_tens:
    subs r0, r0, #10
    addpl r3, r3, #1
    bpl bn_tens
    add r0, r0, #10
    ldr r1, =0x3030454C         ; "LE00"
    add r1, r1, r2, lsl #16
    add r5, r1, r3, lsl #24
    add r6, r0, #0x30
    ldr r8, =0x504D4153         ; "SAMP"
    ldr r0, =NAMES + 12
    ldr r3, =LAST_USER
bn_slot:
    ldr r1, [r0]
    cmp r1, r8
    ldreq r1, [r0, #4]
    cmpeq r1, r5
    ldrbeq r1, [r0, #8]
    cmpeq r1, r6
    beq bn_number
    add r0, r0, #32
    subs r3, r3, #1
    bpl bn_slot
    str r8, [r10, #BLD_NAME]
    str r5, [r10, #BLD_NAME + 4]
    str r6, [r10, #BLD_NAME + 8]
    mov r0, #0
    str r0, [r10, #BLD_NAME + 12]
    b bo_done
.pool

; ------------------------------------------------------------- in the swap's step (r11 ST), in place of pick
; No job runs. -> r0 = 0 ends the step, 1 goes on while there is time.
bld_pick:
    ldr r2, =BLD
    ldrb r0, [r2, #BLD_ORDER]
    cmp r0, #2
    cmpne r0, #5
    bne bp_none
    ldrb r1, [r2, #BLD_RESULT]
    cmp r1, #0
    ldrbeq r1, [r2, #BLD_CANCEL]
    cmpeq r1, #0
    beq bp_order
bp_none:
    ldrb r0, [r2, #BLD_BUSY]    ; Build Mode is between two orders: nothing may load into the memory it is making room in
    cmp r0, #1
    bne pick
    mov r0, #0
    bx lr

; pick found nothing to load for the live pattern: what it lacks is not on the card, failed or has no room. Build Mode waiting
; for that (BUSY 2) reads it in SETTLED, and no other pattern is read ahead. -> r0 = 0 to read ahead. Clobbers r2.
bld_scanned:
    ldr r2, =BLD
    ldrb r0, [r2, #BLD_BUSY]
    cmp r0, #2
    ldrne r0, [r11, #PFULL]
    moveq r0, #1
    strbeq r0, [r2, #BLD_SETTLED]
    bx lr
bp_order:
    push {r4-r10, lr}
    mov r10, r2
    mov r4, r0
    ldrb r9, [r10, #BLD_OSEQ]
    cmp r4, #5
    beq bp_unload
    ldrh r5, [r10, #BLD_OSLOT]
    ldr r6, [r10, #BLD_OENTRY]
    ldr r7, [r10, #BLD_TPCM]
    ldrb r0, [r10, #BLD_OPHASE]
    cmp r0, #1
    beq bp_start
    bhi bp_ended
    add r1, r7, #31
    bic r1, r1, #31
    ldr r2, [r10, #BLD_ODONE]
    subs r1, r1, r2
    beq bp_summed
    cmp r1, #BLD_SUM_BYTES
    movhi r1, #BLD_SUM_BYTES
    add r0, r6, #BLD_DESCRIPTOR
    add r0, r0, r2
    add r8, r2, r1
    bl sum32
    ldr r1, [r10, #BLD_OSUM]
    add r1, r1, r0
    str r1, [r10, #BLD_OSUM]
    str r8, [r10, #BLD_ODONE]
    b bp_more
bp_summed:
    mov r0, #1
    strb r0, [r10, #BLD_OPHASE]
bp_start:
    strh r5, [r6]
    strh r5, [r6, #78]
    ldr r0, =NAMES + 30
    add r0, r0, r5, lsl #5
    ldrh r0, [r0]
    strh r0, [r6, #20]
    mov r0, r6
    mov r1, #BLD_DESCRIPTOR
    bl sum32
    ldr r1, [r10, #BLD_OSUM]
    add r2, r0, r1
    ldr r3, [r11, #GEN]
    ldr r0, =DIR
    add r0, r0, r5, lsl #4
    str r6, [r0]
    str r7, [r0, #4]
    str r2, [r0, #8]
    str r3, [r0, #12]
    mov r0, r5
    bl bld_no_save_set
    mov r0, r5
    bl start_install
    cmp r0, #0
    beq bp_wait
    ldr r0, [r11, #J_STATE]
    cmp r0, #1
    ldreq r0, [r11, #J_SLOT]
    cmpeq r0, r5
    bne bp_failed
    mov r0, #2
    strb r0, [r10, #BLD_OPHASE]
bp_more:
    mov r0, #1
    pop {r4-r10, pc}
bp_wait:
    mov r0, #0
    pop {r4-r10, pc}

; The job is over: installed, or dropped without a word because a new generation began while it ran.
bp_ended:
    mov r0, r5
    bl resident
    cmp r0, #0
    bne bp_done
    ldr r0, =DIR + 12
    ldr r0, [r0, r5, lsl #4]
    ldr r1, [r11, #GEN]
    cmp r0, r1
    beq bp_failed
    ldrb r0, [r10, #BLD_TRIES]
    add r0, r0, #1
    strb r0, [r10, #BLD_TRIES]
    cmp r0, #BLD_TRY_LIMIT
    bhs bp_failed
    mov r0, #1
    strb r0, [r10, #BLD_OPHASE]
    b bp_wait
bp_failed:
    mov r8, #2
    b bp_close
bp_done:
    mov r8, #1
bp_close:
    cmp r4, #2
    bleq bld_forget_entry
    mov r0, r8
    bl bld_finish
    b bp_wait

; ODONE the slot to look at, OSUM what this pass moved out. A pass that moves nothing out ends the order.
bp_unload:
    ldr r5, [r10, #BLD_ODONE]
    ldr r0, =LAST_USER
    cmp r5, r0
    bhi bp_pass
    ldr r0, =499
    cmp r5, r0
    beq bp_next
    mov r0, r5
    bl resident
    cmp r0, #0
    beq bp_next
    bl protection_scan
    cmp r0, #0
    beq bp_wait
    mov r0, r5
    bl evict_prepared
    mov r0, r5
    bl resident
    cmp r0, #0
    ldreq r0, [r10, #BLD_OSUM]
    addeq r0, r0, #1
    streq r0, [r10, #BLD_OSUM]
bp_next:
    add r5, r5, #1
    str r5, [r10, #BLD_ODONE]
    b bp_more
bp_pass:
    ldr r0, [r10, #BLD_OSUM]
    cmp r0, #0
    beq bp_done
    mov r0, #0
    str r0, [r10, #BLD_OSUM]
    str r0, [r10, #BLD_ODONE]
    b bp_more
.pool

; ------------------------------------------------------------- the swap's rules while the lease is out
; r1 = the end of the upper cache (start_prepare). Keeps the rest.
bld_arena_end:
    push {r0, lr}
    ldr r0, =BLD
    ldr r0, [r0, #BLD_LOW]
    ldr r1, =ARENA_U_END
    cmn r0, #1
    movne r1, r0
    pop {r0, pc}

; swap_slot for can_evict_prepared: W and T stay where they are.
bld_swap_slot:
    ldr r2, =BLD
    ldr r1, [r2, #BLD_LOW]
    cmn r1, #1
    beq swap_slot
    ldrh r1, [r2, #BLD_SLOT_W]
    cmp r1, r0
    ldrhne r1, [r2, #BLD_SLOT_T]
    cmpne r1, r0
    bne swap_slot
    mov r0, #0
    bx lr

; r6 = the 32 slots the patterns need (can_evict_prepared). The unloading on the way in needs none: PROT is still the list of
; the pattern that was open before.
bld_kept_slots:
    ldr r1, =BLD
    ldrb r0, [r1, #BLD_ORDER]
    cmp r0, #5
    ldreq r0, [r1, #BLD_OENTRY]
    addne r6, r11, #PROT
    bxne lr
    tst r0, #1
    addne r6, r11, #PROT
    ldreq r6, =bld_no_slots
    bx lr
bld_no_slots:
    .word 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF
    .word 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF

; IMPORT SAMPLE while the lease is out: refused like a second import (native_sample_import.py:ni_refuse).
bld_wav_import:
    ldr r12, =BLD
    ldr r12, [r12, #BLD_LOW]
    cmn r12, #1
    beq native_wav_import
    mov r0, #4
    bx lr
.pool
"""


def source():
    """The orders behind the block's constants, for sample_swap.py:source, whose halfword() needs the offsets as numbers."""
    code = re.sub(r"(?<=#)BLD_(\w+)(?=\])", lambda m: f"{build_mode.WORDS[m.group(1)][0]:#x}", SOURCE)
    return (build_mode.constants()
            + f".equ BLD_TRY_LIMIT, {TRIES}\n.equ BLD_READ_WORDS, {READ_WORDS}\n.equ BLD_SUM_BYTES, {SUM_BYTES:#x}\n"
            + f".equ BLD_DESCRIPTOR, {DESCRIPTOR:#x}\n.equ BLD_EXPORT, {EXPORT:#x}\n.equ BLD_RENAME, {RENAME:#x}\n"
            + f".equ BLD_SD_INPUT, {card_gate.SD_INPUT:#x}\n" + code)
