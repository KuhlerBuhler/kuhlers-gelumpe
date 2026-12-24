.text
/* THRU has finished its right channel; the click starts at the return address.
   The taps run every frame and never read a word the ARM writes: 0x01F00000 is write-through cacheable in the DSP's
   data CPLB table, so a host-port write there stays hidden behind the cached line, and a gate on the control word
   at +12 read 0 for good (silent takes on the device, 2026-11-24). */
record_after_input:
    R1 = (A0 += A1);
/* WAV player: adds one frame of the ring the ARM fills (tools/patch/player.s). The control word is in uncached SDRAM, so
   what the host port writes is seen: high half the level as a negative fraction (0x8000 is 1.0, so a sample passes bit
   for bit; 0 and above is off), low half the end of the valid frames, (address >> 5) & 0xFFFF. Off costs that one load.
   The read pointer and the count of empty frames are the DSP's own words. */
    P1.H = PLAYER_CONTROL; P1.L = PLAYER_CONTROL;
    R2 = [P1];
    P1.H = 0x01f1; P1.L = 0x2100;
    CC = R2 < 0;
    IF CC JUMP player_on;
    R3.H = PLAYER_RING; R3.L = PLAYER_RING;
player_moved:
    [P1 + 20] = R3;
player_mixed:
    [P1] = R0; [P1 + 4] = R1;
    R2 = [P0++]; R3 = [P0++]; R7 = [P0++];
    P1.H = RECORD_INPUT_RETURN; P1.L = RECORD_INPUT_RETURN;
    JUMP (P1);
player_on:
    R3 = [P1 + 20];
    R4 = R3 >> 5;
    R4 = R4 ^ R2;
    R4 = R4.L (Z);
    CC = R4 == 0;
    IF CC JUMP player_empty;
    P1 = R3;
    R4 = [P1++];
    R3 = P1;
    CC = BITTST (R3, 20);
    IF !CC JUMP player_mix;
    R3.H = PLAYER_RING;
player_mix:
    A0 = R0; A1 = R1;
    R1 = (A1 -= R4.H * R2.H), R0 = (A0 -= R4.L * R2.H);
    P1.H = 0x01f1; P1.L = 0x2100;
    JUMP player_moved;
player_empty:
    R4 = [P1 + 24];
    R4 += 1;
    [P1 + 24] = R4;
    JUMP player_mixed;

.org 0x90
/* The capture word uses the same smoothed output gain, with no click added. */
record_after_gain:
    P1.H = 0x01f1; P1.L = 0x2100;
    R5 = R0; R6 = R1;
    R0 = [P1]; R1 = [P1 + 4];
    A1 = R4.H * R0.L (M), A0 = R4.H * R0.H;
    A1 = A1 >>> 15;
    R0 = (A0 += A1);
    A1 = R4.H * R1.L (M), A0 = R4.H * R1.H;
    A1 = A1 >>> 15;
    R1 = (A0 += A1);
.if RECORD_CHANNELS == 1
    R0 >>>= 1; R1 >>>= 1;
    R0 = R0 + R1;
.else
    R0.L = 0;
    R1 = R1 >> 16;
    R1.H = 0;
    R0 = R0 | R1;
.endif
    [P1 + 8] = R0;
    R0 = R5; R1 = R6;
    R4.H = 0; R4.L = 1;
    R5 = R0 | R4;
    P1.H = RECORD_GAIN_RETURN; P1.L = RECORD_GAIN_RETURN;
    JUMP (P1);

.org 0x100
record_state:
    .long 0, 0, 0, 0, 0x4345524e
    .long PLAYER_RING, 0
