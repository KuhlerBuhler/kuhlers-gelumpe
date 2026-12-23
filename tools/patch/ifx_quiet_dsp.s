.equ STATE, 0x01f1a000
.equ VOICES, 0xff900eac

// STATE + 0x14 is the mask the limits below were last built from, STATE + 0x34 the ARM's current mask.
// STATE + 0x100 + 4 * part counts the part's silent samples, STATE + 0x180 + 4 * part caps it:
// 240000 while the part's bit is set, 0 otherwise, so a part outside the mask always reads 0.
// STATE + 0x20 is the background entry; it stays 0 until the first mask change or dry part, so the idle poll never enters
// code the ARM has not loaded yet.
// No ASTAT is saved at either hook: both sites only write CC before they read it again (the effect site runs a
// field call next, the mixer site sets CC at the loop's next compare).

.section .text
.global payload_start
payload_start:
    .long effect_gate
    .long monitor_sync

// Entered from monitor_dispatch with R1 = the new mask, R2 = the old one. Only R1-R3, P0 and P1 are free.
// A newly set bit restarts its counter; the caps follow the mask. Then the per-part step runs again.
monitor_sync:
    P0.L = 0xa000;
    P0.H = 0x01f1;
    [P0 + 0x14] = R1;
    R2 = ~R2;
    R2 = R1 & R2;
    CC = R2 == 0;
    IF CC JUMP monitor_sync_caps;
monitor_sync_new:
    R3 = -R2;
    R3 = R2 & R3;
    R2 = R2 ^ R3;
    // R3 holds one bit below 16, so SIGNBITS gives 30 - part and leaves the high half zero.
    R3.L = SIGNBITS R3;
    R3 = -R3;
    R3 += 30;
    P1 = R3;
    P1 = P0 + (P1 << 2);
    R3 = 0;
    [P1 + 0x100] = R3;
    CC = R2 == 0;
    IF !CC JUMP monitor_sync_new;
monitor_sync_caps:
    P1 = 0;
    CC = R1 == 0;
    IF CC JUMP monitor_sync_none;
    R2.L = 0xa980;
    R2.H = 3;
    .irp part, 0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15
    R3 = P1;
    CC = BITTST(R1, \part);
    IF CC R3 = R2;
    [P0 + (0x180 + 4 * \part)] = R3;
    .endr
    JUMP monitor_sync_out;
monitor_sync_none:
    .irp part, 0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15
    [P0 + (0x180 + 4 * \part)] = P1;
    .endr
monitor_sync_out:
    R2.L = background;
    R2.H = background;
    [P0 + 0x20] = R2;
    P0.L = monitor_dispatch;
    P0.H = monitor_dispatch;
    JUMP (P0);

// Per part and sample: R0 is the mixed signal, LC0 = 16 - part. Silence counts up to the part's cap, sound resets.
.section .monitor,"ax"
.global monitor_dispatch
monitor_dispatch:
    P1.L = 0xa104;
    P1.H = 0x01f1;
    R1 = [P1 - 0xd0];
    R2 = [P1 - 0xf0];
    CC = R1 == R2;
    IF !CC JUMP monitor_changed;
    P0 = LC0;
    P0 = P0 << 2;
    P1 -= P0;
    R1 = [P1 + 0x3c];
    R2 = [P1 + 0xbc];
    R1 += 1;
    R1 = MIN(R1, R2);
    R2 = 0;
    CC = R0 == 0;
    IF !CC R1 = R2;
    [P1 + 0x3c] = R1;
    P0 = 0xa8;
    RTS;
monitor_changed:
    // The ARM sends a nonzero mask only after it wrote and verified the entry words.
    P0 = [P1 - 0x100];
monitor_jump:
    JUMP (P0);
// P1 = STATE. The DSP's CPLB table makes STATE write-through cacheable and the audio loop reads it every sample, so a word
// the ARM writes over the host port stays unseen until its line is dropped. The entry words' line goes first: the ARM
// writes them before it arms.
poll_state:
    P0 = [P1 + 0x20];
    CC = P0 == 0;
    IF !CC JUMP monitor_jump;
    FLUSHINV [P1++];
    FLUSHINV [P1];
    // JUMP.S to YIELD, encoded by hand: the assembler takes no absolute target.
poll_yield:
    .short 0x2000 | (((YIELD - (MONITOR_CAVE + (poll_yield - monitor_dispatch))) >> 1) & 0xfff)

.section .effect,"ax"
.global effect_dispatch
// A part marked off (STATE + 0x1C) always goes to the gate: a trigger sets word 93 to its target in one step, so the gain
// says nothing about whether the field is clean. Otherwise the fields run unless IFX ON (word 92) and its gain (word 93)
// are 0 and the ARM armed the gate. The gate finds the part's off bit in bit 16 of R1.
effect_dispatch:
    P0.L = 0xa01c;
    P0.H = 0x01f1;
    R0 = [P2 + 0xc4];
    R1 = [P0];
    CC = R1 == 0;
    IF !CC JUMP effect_some_off;
effect_not_off:
    CC = R0 == 0;
    IF CC JUMP effect_dispatch_dry;
effect_original:
    R0 = P1;
    P0 = [P2++];
    RTS;
effect_dispatch_dry:
    R0 = [P2 + 0xc8];
    CC = R0 == 0;
    IF !CC JUMP effect_original;
    R0 = W[P0 + 0x14] (Z);
    CC = R0 == 0;
    IF CC JUMP effect_original;
effect_gate_entry:
    P0 = [P0 - 0x1c];
    JUMP (P0);
effect_some_off:
    R2 = LC0;
    R1 = LSHIFT R1 BY R2.L;
    CC = BITTST(R1, 16);
    IF !CC JUMP effect_not_off;
    JUMP.S effect_gate_entry;

// Runs on every pass of the DSP's main loop, in place of its call to YIELD. The loader task is no place for the reset:
// the main loop calls it only while an effect load is requested.
.global idle_poll
idle_poll:
    P1.L = 0xa000;
    P1.H = 0x01f1;
    JUMP.L poll_state;

.section .text
// Entered from effect_dispatch with P2 = part + 0xAC, LC0 = 16 - part and the part's off bit in bit 16 of R1.
// The original call clobbers R0-R3 and P0 here, so only those are used; P1 is saved, P2 kept.
// Words: 92 (P2 + 0xC4) IFX ON target, 93 (+0xC8) its running gain, 94 (+0xCC) the dry gain next to it,
// 104 (+0xF4) the dry gain's value while word 93 is 0.
effect_gate:
    CC = BITTST(R1, 16);
    IF !CC JUMP gate_not_off;
    R0 = [P2 + 0xc4];
    CC = R0 == 0;
    IF !CC JUMP gate_on;
    R0 = [P2 + 0xc8];
    CC = R0 == 0;
    IF !CC JUMP gate_hold;
gate_leave_dry:
    R0 = 0;
    P0 = 0x20;
    P2 = P2 + P0;
    P0.L = MIX_JOIN & 0xffff;
    P0.H = MIX_JOIN >> 16;
    JUMP (P0);
gate_on:
    P0.L = 0xa000;
    P0.H = 0x01f1;
    R0 = [P0 + 0x18];
    R2 = LC0;
    R0 = LSHIFT R0 BY R2.L;
    CC = BITTST(R0, 16);
    IF CC JUMP gate_hold;
    R3 = 0;
    BITSET(R3, 16);
    R2 = -R2;
    R3 = LSHIFT R3 BY R2.L;
    R3 = ~R3;
    R0 = [P0 + 0x1c];
    R0 = R0 & R3;
    [P0 + 0x1c] = R0;
gate_original:
    R0 = P1;
    P0 = [P2++];
    RTS;
gate_hold:
    // Hold the IFX off gains until the background reset is done, so the ramp starts on a clean field.
    R0 = 0;
    [P2 + 0xc8] = R0;
    R0 = [P2 + 0xf4];
    [P2 + 0xcc] = R0;
    JUMP gate_leave_dry;
gate_not_off:
    [--SP] = P1;
    R2 = LC0;
    R3 = 16;
    R2 = R3 - R2;
    R3 = 1;
    R3 = LSHIFT R3 BY R2.L;
    P1.L = 0xa000;
    P1.H = 0x01f1;
    // Only the primary field owns the complete reset window.
    P0.L = UNIT_BASE & 0xffff;
    P0.H = UNIT_BASE >> 16;
    R0 = P0;
    R1 = R2 << 1;
    R0 = R0 + R1;
    P0 = R0;
    R0 = B[P0 + 1] (Z);
    CC = R0 == 0;
    IF CC JUMP second_empty;
    R1 = 4;
    CC = R0 == R1;
    IF !CC JUMP gate_unsupported;
second_empty:
    R0 = B[P0] (Z);
    R1 = 25;
    CC = R0 < R1 (IU);
    IF !CC JUMP gate_unsupported;
    R1.L = 0x87de;
    R1.H = 0x017f;
    R0 = -R0;
    R1 = LSHIFT R1 BY R0.L;
    CC = BITTST(R1, 0);
    IF !CC JUMP gate_unsupported;
    R0 = [P1 + 0x1c];
    R0 = R0 | R3;
    [P1 + 0x1c] = R0;
    R0 = [P1 + 0x18];
    R0 = R0 | R3;
    [P1 + 0x18] = R0;
    R0.L = background;
    R0.H = background;
    [P1 + 0x20] = R0;
    P1 = [SP++];
    JUMP gate_leave_dry;
gate_unsupported:
    P1 = [SP++];
    JUMP gate_original;

// Entered from idle_poll with P1 = STATE, in the task that also runs the loader, so the two never interleave inside a step.
background:
    // The audio loop pays for every dropped line with an SDRAM read, so only every 256th pass drops them.
    R0 = [P1 + 0x24];
    R0 += 1;
    [P1 + 0x24] = R0;
    R0 <<= 24;
    CC = R0 == 0;
    IF !CC JUMP background_fresh;
    P0 = P1;
    FLUSHINV [P0++];
    FLUSHINV [P0];
background_fresh:
    R0 = W[P1 + 0x30] (Z);
    CC = R0 == 1;
    IF !CC JUMP background_yield;
    R0 = [P1 + 0x18];
    CC = R0 == 0;
    IF CC JUMP background_yield;
    // The loader task's block: +0 busy, +2 requested, +0xC phase (1 = idle).
    P0.L = LOADER_STATE & 0xffff;
    P0.H = LOADER_STATE >> 16;
    R0 = B[P0] (Z);
    CC = R0 == 0;
    IF !CC JUMP background_yield;
    R0 = B[P0 + 2] (Z);
    CC = R0 == 0;
    IF !CC JUMP background_yield;
    R0 = W[P0 + 0xc] (Z);
    CC = R0 == 1;
    IF !CC JUMP background_yield;
    [--SP] = RETS;
    [--SP] = (R7:4, P5:3);
    SP += -12;
    P5 = P1;
    // The firmware's effect routines read the running task's block from here; its main loop sets it before every task call.
    P1.L = 0x14;
    P1.H = 0xff90;
    [P1] = P0;
    P4 = 0x200;
    P4 = P5 + P4;
    R0 = [P4];
    CC = R0 == 0;
    IF CC JUMP background_choose;
    R6 = [P4 + 4];
    P0.L = 0x7cc;
    P0.H = 0xff90;
    R0 = R6 << 1;
    P1 = R0;
    P0 = P0 + P1;
    R0 = B[P0++] (Z);
    R1 = [P4 + 0x10];
    CC = R0 == R1;
    IF !CC JUMP background_cancel;
    R0 = B[P0] (Z);
    CC = R0 == 0;
    IF CC JUMP background_validate;
    R1 = 4;
    CC = R0 == R1;
    IF !CC JUMP background_cancel;
background_validate:
    P3 = [P4 + 0x30];
    R0 = [P3 + 0xa8];
    R1 = [P4 + 8];
    CC = R0 == R1;
    IF !CC JUMP background_cancel;
    R0 = [P3 + 0xac];
    R1 = [P4 + 0xc];
    CC = R0 == R1;
    IF !CC JUMP background_cancel;
    R0 = [P4];
    CC = R0 == 1;
    IF CC JUMP background_clear_delay;
    CC = R0 == 2;
    IF CC JUMP background_init;
    JUMP background_parameter;
background_choose:
    R0 = [P5 + 0x18];
    R6 = 0;
    R7 = 1;
background_find:
    R1 = R0 & R7;
    CC = R1 == 0;
    IF !CC JUMP background_found;
    R7 <<= 1;
    R6 += 1;
    JUMP background_find;
background_found:
    [P4 + 4] = R6;
    P0.L = 0x7cc;
    P0.H = 0xff90;
    R0 = R6 << 1;
    P1 = R0;
    P0 = P0 + P1;
    R5 = B[P0++] (Z);
    R0 = B[P0] (Z);
    CC = R0 == 0;
    IF CC JUMP background_unit;
    R1 = 4;
    CC = R0 == R1;
    IF !CC JUMP background_cancel;
background_unit:
    R0 = 25;
    CC = R5 < R0 (IU);
    IF !CC JUMP background_cancel;
    R0.L = 0x87de;
    R0.H = 0x017f;
    R1 = -R5;
    R0 = LSHIFT R0 BY R1.L;
    CC = BITTST(R0, 0);
    IF !CC JUMP background_cancel;
    [P4 + 0x10] = R5;
    R0 = 0x1b4;
    R0 = R6.L * R0.L (FU);
    P3 = R0;
    P0.L = PART_BASE & 0xffff;
    P0.H = PART_BASE >> 16;
    P3 = P3 + P0;
    [P4 + 0x30] = P3;
    R0 = [P3 + 0xa8];
    [P4 + 8] = R0;
    R0 = [P3 + 0xac];
    [P4 + 0xc] = R0;
    R0 = R5;
    P1 = R0;
    P0.L = DESCRIPTORS & 0xffff;
    P0.H = DESCRIPTORS >> 16;
    P1 = P0 + (P1 << 2);
    P1 = [P1];
    R0 = [P1 + 0x18];
    R1 = [P3 + 0xac];
    CC = R0 == R1;
    IF !CC JUMP background_cancel;
    R0 = B[P1 + 4] (Z);
    R1 = 25;
    CC = R0 < R1 (IU);
    IF !CC JUMP background_cancel;
    [P4 + 0x28] = R0;
    R0 = [P1 + 0x20];
    [P4 + 0x2c] = R0;
    CC = R5 == 0;
    IF CC JUMP background_finish;
    R0 = 4;
    CC = R5 == R0;
    IF CC JUMP background_finish;
    R0 = B[P1 + 5] (Z);
    R1 = B[P1 + 6] (Z);
    R0 = R0 | R1;
    CC = R0 == 0;
    IF CC JUMP background_no_delay;
    P0 = [P4 + 8];
    R0 = [P0 + 0xc];
    [P4 + 0x18] = R0;
    R1.L = 0xee00;
    R1.H = 2;
    [P4 + 0x1c] = R1;
    R0 = 1;
    [P4] = R0;
    JUMP background_out;
background_no_delay:
    R0 = 2;
    [P4] = R0;
    JUMP background_out;
background_clear_delay:
    P0 = [P4 + 0x18];
    R0 = 0;
    R1 = 16;
background_delay_words:
    [P0++] = R0;
    R1 += -1;
    CC = R1 == 0;
    IF !CC JUMP background_delay_words;
    [P4 + 0x18] = P0;
    R0 = [P4 + 0x1c];
    R1 = 64;
    R0 = R0 - R1;
    [P4 + 0x1c] = R0;
    CC = R0 == 0;
    IF !CC JUMP background_out;
    R0 = 2;
    [P4] = R0;
    JUMP background_out;
background_init:
    P3 = [P4 + 8];
    P0 = [P3];
    R0 = 0;
    R1 = 64;
background_clear_private:
    [P0++] = R0;
    R1 += -1;
    CC = R1 == 0;
    IF !CC JUMP background_clear_private;
    P0 = [P3 + 8];
    R1 = 40;
background_clear_coef:
    [P0++] = R0;
    R1 += -1;
    CC = R1 == 0;
    IF !CC JUMP background_clear_coef;
    P0 = [P4 + 0x2c];
    R0 = P3;
    R1 = 1;
    CALL (P0);
    R0 = 0;
    [P4 + 0x20] = R0;
    R0 = 3;
    [P4] = R0;
    JUMP background_out;
background_parameter:
    R4 = [P4 + 0x20];
    R1 = [P4 + 0x28];
    CC = R4 < R1 (IU);
    R7 = R4;
    IF CC JUMP background_apply;
    R0 = R4 - R1;
    CC = R0 < 2 (IU);
    IF !CC JUMP background_finish;
    R7 = 24;
    R7 = R7 + R0;
background_apply:
    R0 = [P4 + 4];
    R0 <<= 1;
    R1 = 0x34;
    R2 = R0.L * R1.L (FU);
    P1 = R2;
    P0.L = 0x118;
    P0.H = 0xff90;
    P1 = P1 + P0;
    R1 = R7 << 1;
    P0 = R1;
    P1 = P1 + P0;
    R2 = W[P1] (Z);
    R1 = R7;
    P0.L = PARAMETER & 0xffff;
    P0.H = PARAMETER >> 16;
    CALL (P0);
    P0.L = COMMIT & 0xffff;
    P0.H = COMMIT >> 16;
    CALL (P0);
    P0.L = DRAIN & 0xffff;
    P0.H = DRAIN >> 16;
    CALL (P0);
    R4 += 1;
    [P4 + 0x20] = R4;
    JUMP background_out;
background_finish:
    R0 = [P4 + 4];
    R1 = 1;
    R1 = LSHIFT R1 BY R0.L;
    R1 = ~R1;
    // The audio gate writes the same masks; no sample may run between this read and write.
    CLI R3;
    R0 = [P5 + 0x18];
    R0 = R0 & R1;
    [P5 + 0x18] = R0;
    STI R3;
    R0 = 0;
    [P4] = R0;
    JUMP background_out;
background_cancel:
    R0 = [P4 + 4];
    R1 = 1;
    R1 = LSHIFT R1 BY R0.L;
    R1 = ~R1;
    CLI R3;
    R0 = [P5 + 0x18];
    R0 = R0 & R1;
    [P5 + 0x18] = R0;
    R0 = [P5 + 0x1c];
    R0 = R0 & R1;
    [P5 + 0x1c] = R0;
    STI R3;
    R0 = 0;
    [P4] = R0;
background_out:
    SP += 12;
    (R7:4, P5:3) = [SP++];
    RETS = [SP++];
background_yield:
    P0.L = YIELD & 0xffff;
    P0.H = YIELD >> 16;
    JUMP (P0);

.section .metadata,"a"
    .long idle_poll
    .long background
