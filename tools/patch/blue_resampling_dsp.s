.text
/* Resampling and the native recording on the blue (Korg's synth 2.02). Its DSP has no linear sampling command, so these
   taps write a resampling take themselves; the recording takes the mono value at STATE + 8, which every frame leaves
   there, through Korg's own capture command 0x37 (recording_reader.s). Two redirects in the audio loop
   (blue_resampling_dsp.py): after THRU's right channel the sum of both channels, after the output gain the take's mono
   value.

   The control words sit at 0x01F12100, which the DSP's data CPLB table makes write-through cacheable: a word the ARM
   writes over the host port does not reach a line the DSP holds, so the tap invalidates the line before it reads it.
   The take itself goes below 0x01E00000, which is not data-cacheable: the voices and the ARM see each value at once.

   Registers: at both sites the original code sets R4, R5 and R6 right behind the redirect, P0 and P1 are loaded
   again before their next use (read from the disassembly of 0xFFA0185A..0xFFA01970). */
after_input:
    R1 = (A0 += A1);
    P1.H = 0x01f1; P1.L = 0x2100;
    [P1] = R0; [P1 + 4] = R1;
    R2 = [P0++]; R3 = [P0++]; R7 = [P0++];
    P1.H = INPUT_RETURN; P1.L = INPUT_RETURN;
    JUMP (P1);

.org 0x80
/* The mono value with the smoothed output gain, (L >> 1) + (R >> 1); its upper 16 bits go to [POS] while POS < END,
   then POS moves on by two. END 0 stops the take; the ARM never moves POS backwards while END is above it. */
after_gain:
    P1.H = 0x01f1; P1.L = 0x2100;
    R5 = R0; R6 = R1;
    R0 = [P1]; R1 = [P1 + 4];
    A1 = R4.H * R0.L (M), A0 = R4.H * R0.H;
    A1 = A1 >>> 15;
    R0 = (A0 += A1);
    A1 = R4.H * R1.L (M), A0 = R4.H * R1.H;
    A1 = A1 >>> 15;
    R1 = (A0 += A1);
    R0 >>>= 1; R1 >>>= 1;
    R0 = R0 + R1;
    [P1 + 8] = R0;
    FLUSHINV [P1];
    R4 = [P1 + 20];
    R1 = [P1 + 24];
    CC = R4 < R1 (IU);
    IF !CC JUMP 1f;
    P0 = R4;
    R0 >>>= 16;
    W[P0++] = R0;
    R4 = P0;
    [P1 + 20] = R4;
1:
    R0 = R5; R1 = R6;
    R4.H = 0; R4.L = 1;
    R5 = R0 | R4;
    P1.H = GAIN_RETURN; P1.L = GAIN_RETURN;
    JUMP (P1);

.org 0x100
/* left, right, the mono value, the word the recording's reader writes (the taps never read it), the marker of the
   resampling "BRES", POS, END, the marker of the recording "NREC": one cache line */
state:
    .long 0, 0, 0, 0, 0x53455242, 0, 0, 0x4345524e
