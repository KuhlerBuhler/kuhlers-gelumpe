.equ STATE, 0x01f14000
.equ VOICES, 0xff900eac

.section .text
.global payload_start
payload_start:
    .long effect_gate
    .long monitor

// Entered from monitor_dispatch with the caller's ASTAT on the stack, R1 = the nonzero mask and LC0 = 16 - part.
// The common case (bit set and seen) runs without a taken branch; the counter saturates with MIN.
monitor:
    P0.L = 0x4100;
    P0.H = 0x01f1;
    R2 = LC0;
    R3 = 16;
    R2 = R3 - R2;
    P1 = R2;
    P1 = P0 + (P1 << 2);
    R3 = 1;
    R3 = LSHIFT R3 BY R2.L;
    R1 = R1 & R3;
    CC = R1 == 0;
    IF CC JUMP mask_off;
    R1 = [P0 - 0xec];
    R2 = R1 & R3;
    CC = R2 == 0;
    IF CC JUMP mask_new;
mask_same:
    R1 = [P1];
    R1 += 1;
    R2.L = 0xa980;
    R2.H = 3;
    R1 = MIN(R1, R2);
    R2 = 0;
    CC = R0 == 0;
    IF !CC R1 = R2;
    [P1] = R1;
    ASTAT = [SP++];
    P0 = 0xa8;
    RTS;
mask_new:
    // A newly enabled part starts counting at this sample.
    R1 = R1 | R3;
    [P0 - 0xec] = R1;
    R1 = 1;
    R2 = 0;
    CC = R0 == 0;
    IF !CC R1 = R2;
    [P1] = R1;
    ASTAT = [SP++];
    P0 = 0xa8;
    RTS;
mask_off:
    R1 = [P0 - 0xec];
    R3 = ~R3;
    R1 = R1 & R3;
    [P0 - 0xec] = R1;
    R1 = 0;
    [P1] = R1;
    ASTAT = [SP++];
    P0 = 0xa8;
    RTS;

.section .monitor,"ax"
.global monitor_dispatch
monitor_dispatch:
    [--SP] = ASTAT;
    P1.L = 0x4000;
    P1.H = 0x01f1;
    R1 = [P1 + 0x34];
    CC = R1 == 0;
    IF CC JUMP monitor_idle;
    P1 = [P1 + 4];
    JUMP (P1);
monitor_idle:
    [P1 + 0x14] = R1;
monitor_return:
    ASTAT = [SP++];
    P0 = 0xa8;
    RTS;
.global loader_dispatch
loader_dispatch:
    P0.L = 0x4000;
    P0.H = 0x01f1;
    R0 = W[P0 + 0x30] (Z);
    CC = R0 == 0;
    IF CC JUMP loader_unarmed;
    P0.L = background;
    P0.H = background;
    JUMP (P0);
loader_unarmed:
    .if SYNTH
    LINK 0x10;
    .else
    LINK 0x18;
    .endif
    // A pc-relative JUMP.L cannot reach the low loader from L1 (the linker does not wrap the address space).
    P0.L = (LOADER + 4) & 0xffff;
    P0.H = (LOADER + 4) >> 16;
    JUMP (P0);

.section .effect,"ax"
.global effect_dispatch
// Word 93 at or above 0x08000000 skips the STATE loads: while a part's off or dirty bit is set the gate pins word 93
// to 0, and the firmware raises it by one ramp step (0x0728F1AE) a frame after the effect call. Below that, IFX ON
// without a pending bit still runs the original without the gate.
effect_dispatch:
    [--SP] = ASTAT;
    R0 = [P2 + 0xc8];
    R0 >>= 27;
    CC = R0 == 0;
    IF CC JUMP effect_dispatch_ramp;
effect_original:
    ASTAT = [SP++];
    R0 = P1;
    P0 = [P2++];
    RTS;
effect_dispatch_ramp:
    R0 = [P2 + 0xc4];
    CC = R0 == 0;
    P0.L = 0x4000;
    P0.H = 0x01f1;
    IF CC JUMP effect_dispatch_slow;
    // A dirty bit (STATE + 0x18) is only ever set together with the part's off bit and cleared before it.
    R0 = [P0 + 0x1c];
    CC = R0 == 0;
    IF !CC JUMP effect_dispatch_slow;
    ASTAT = [SP++];
    R0 = P1;
    P0 = [P2++];
    RTS;
effect_dispatch_slow:
    R0 = W[P0 + 0x30] (Z);
    CC = R0 == 1;
    IF !CC JUMP effect_original;
    P0 = [P0];
    JUMP (P0);

.section .text
// Entered from effect_dispatch with the caller's ASTAT on the stack, P2 = part + 0xAC and LC0 = 16 - part.
// The original call clobbers R0-R3 and P0 here, so only those are used; P1 is saved, P2 kept.
// Words: 92 (P2 + 0xC4) IFX ON target, 93 (+0xC8) its running gain, 94 (+0xCC) the dry gain next to it.
// STATE + 0x300 + 4 * LC0 mirrors the part's bit in STATE + 0x1C, so a dry field skips with one load.
effect_gate:
    R0 = [P2 + 0xc4];
    CC = R0 == 0;
    IF !CC JUMP gate_slow;
    R0 = [P2 + 0xc8];
    CC = R0 == 0;
    IF !CC JUMP gate_slow;
    R1 = LC0;
    R1 <<= 2;
    R0.L = 0x4300;
    R0.H = 0x01f1;
    R0 = R0 + R1;
    P0 = R0;
    R0 = [P0];
    CC = R0 == 0;
    IF CC JUMP gate_slow;
    ASTAT = [SP++];
    JUMP gate_leave_dry;
gate_slow:
    [--SP] = P1;
    R2 = LC0;
    R3 = 16;
    R2 = R3 - R2;
    R3 = 1;
    R3 = LSHIFT R3 BY R2.L;
    P1.L = 0x4000;
    P1.H = 0x01f1;
    R0 = [P2 + 0xc4];
    CC = R0 == 0;
    IF !CC JUMP gate_on;
    R0 = [P2 + 0xc8];
    CC = R0 == 0;
    IF !CC JUMP gate_original;
    // A field that went dry stays dry; a type loaded meanwhile comes clean from the original loader.
    R0 = [P1 + 0x1c];
    R1 = R0 & R3;
    CC = R1 == 0;
    IF !CC JUMP gate_dry;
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
    // First dry sample: word 94 has reached its off value together with word 93.
    R1 = 1;
    R0 = LC0;
    R0 <<= 2;
    P0 = R0;
    P0 = P1 + P0;
    [P0 + 0x300] = R1;
    R0 = [P1 + 0x1c];
    R0 = R0 | R3;
    [P1 + 0x1c] = R0;
    R0 = [P1 + 0x18];
    R0 = R0 | R3;
    [P1 + 0x18] = R0;
    R0 = R2 << 2;
    R1 = P1;
    R0 = R0 + R1;
    P0 = R0;
    R0 = [P2 + 0xcc];
    [P0 + 0x140] = R0;
    JUMP gate_dry;
gate_on:
    R0 = [P1 + 0x18];
    R0 = R0 & R3;
    CC = R0 == 0;
    IF !CC JUMP gate_wait;
    R1 = 0;
    R0 = LC0;
    R0 <<= 2;
    P0 = R0;
    P0 = P1 + P0;
    [P0 + 0x300] = R1;
    R0 = [P1 + 0x1c];
    R3 = ~R3;
    R0 = R0 & R3;
    [P1 + 0x1c] = R0;
    JUMP gate_original;
gate_wait:
    // Hold the IFX off gains until the background reset is done, so the ramp starts on a clean field.
    R0 = 0;
    [P2 + 0xc8] = R0;
    R0 = R2 << 2;
    R1 = P1;
    R0 = R0 + R1;
    P0 = R0;
    R0 = [P0 + 0x140];
    [P2 + 0xcc] = R0;
gate_dry:
    P1 = [SP++];
    ASTAT = [SP++];
gate_leave_dry:
    R0 = 0;
    P0 = 0x20;
    P2 = P2 + P0;
    P0.L = MIX_JOIN & 0xffff;
    P0.H = MIX_JOIN >> 16;
    JUMP (P0);
gate_unsupported:
    R1 = 0;
    R0 = LC0;
    R0 <<= 2;
    P0 = R0;
    P0 = P1 + P0;
    [P0 + 0x300] = R1;
    R3 = ~R3;
    R0 = [P1 + 0x18];
    R0 = R0 & R3;
    [P1 + 0x18] = R0;
    R0 = [P1 + 0x1c];
    R0 = R0 & R3;
    [P1 + 0x1c] = R0;
gate_original:
    P1 = [SP++];
    ASTAT = [SP++];
    R0 = P1;
    P0 = [P2++];
    RTS;

background:
    [--SP] = RETS;
    [--SP] = (R7:4, P5:3);
    SP += -12;
    P5.L = 0x4000;
    P5.H = 0x01f1;
    R0 = W[P5 + 0x30] (Z);
    CC = R0 == 1;
    IF !CC JUMP background_out;
    R0 = [P5 + 0x18];
    CC = R0 == 0;
    IF CC JUMP background_out;
    P0.L = 0x14;
    P0.H = 0xff90;
    P0 = [P0];
    R0 = P0;
    CC = R0 == 0;
    IF CC JUMP background_out;
    R0 = B[P0] (Z);
    CC = R0 == 0;
    IF !CC JUMP background_out;
    R0 = W[P0 + 0xc] (Z);
    CC = R0 == 1;
    IF !CC JUMP background_out;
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
    R2 = 16;
    R2 = R2 - R0;
    R2 <<= 2;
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
    R0 = P5;
    R0 = R0 + R2;
    P0 = R0;
    R0 = 0;
    [P0 + 0x300] = R0;
    STI R3;
    R0 = 0;
    [P4] = R0;
background_out:
    SP += 12;
    (R7:4, P5:3) = [SP++];
    RETS = [SP++];
background_original:
    .if SYNTH
    LINK 0x10;
    .else
    LINK 0x18;
    .endif
    P0.L = (LOADER + 4) & 0xffff;
    P0.H = (LOADER + 4) >> 16;
    JUMP (P0);

.section .metadata,"a"
    .long loader_dispatch
    .long background
