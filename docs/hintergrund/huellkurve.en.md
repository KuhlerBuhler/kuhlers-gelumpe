# Envelope: ATTACK, DECAY/RELEASE and AMP EG

How the Sampler (2.02, stock and Hacktribe) applies the ATTACK and DECAY/RELEASE knobs and the AMP EG key. The ARM
computes the envelope, not the DSP: the ARM sends the DSP only the finished level per part (part value `+0x23`, see
`tools/emu/dsp_model.py`).

## Structure

Each part has two envelopes in the part's sound object, one unit of `0x18` bytes each:

| Unit | Offset | Attack | Decay |
|---|---|---|---|
| Filter EG | `+0x40` | always ATTACK | always DECAY |
| Amp EG | `+0x58` | ATTACK only with AMP EG on | see below |

A unit has a phase counter (`+0x00`, 0 to `0xFFFFFF`), a rate (`+0x08`) and a stage (`+0x14`). A stage runs until the
counter is full, then the next one follows. Stages of the amp EG: 0 attack, 1 decay, 2 hold, 3 release, 6 fast fade.
The knob value is part byte 20 (ATTACK) or 21 (DECAY/RELEASE) plus the Motion Sequence offset, clamped to 0 to 127
(getters `0xC0095F80`, `0xC0095FA8`). At note start the amp EG copies the AMP EG key (part byte 26) into its field
`+0x8A` (`0xC0096EB8`). Source: firmware read, stages measured in the emulator 2026-12-04.

## AMP EG on

- Attack from 0 to full at the attack rate, then decay towards 0 at the decay rate. The decay also runs while the key is
  held: there is no sustain.
- On release the amp EG enters the release stage. Its rate comes from a getter of its own (`0xC0095FD0`) that reads the
  same part byte 21 as the decay getter; the two functions are identical instruction by instruction. That is why the knob
  is called DECAY/RELEASE.

## AMP EG off

- Attack with the fixed value 2 (about 4 ms); ATTACK then only acts on the filter EG (`0xC009664C`).
- **Looped sample:** the amp EG holds full level while the note is on. On release it fades with the fixed value 2 (stage
  6, about 8 ms). DECAY does not act on the volume. Measured in the emulator.
- **One-shot sample** (LOOP START on END POINT, [sample file](sample-datei.md)): the hold stage runs at the decay rate,
  then the release stage follows with the fixed value 2. At DECAY 127 it stops and the sample plays out. So DECAY sets the
  length of the note (`0xC00968A4`, `0xC0096664`; whether a sample is one-shot sits in `+0x38`, set at note start in
  `0xC0099E40`). Measured in the emulator: the note ends at most 1 ms from attack plus decay stage.
  The time depends only on the value, not on the length of the sample: at DECAY 32 the note ends after 0.42 s with samples of
  0.5, 1 and 2 s, at 64 only the one of 2 s is cut, after 1.6 s (measured in the emulator with Korg's DSP program, note 60).

## Times

Two tables of 128 rates (`u32`): attack `0xC00E8370`, decay and release `0xC00E89E0` (read through `0xC0096704`, which
clamps the rate to `0x8B` to `0x5B6DB6`). The counter advances by the rate 2000 times per second, so a stage takes
`0xFFFFFF / (rate * 2000)` seconds. For every value the decay rate is exactly half the attack rate, decay takes twice as
long. Measured in the emulator (stage length at 32 and 64 within 1 ms of the computed one, 2026-12-04).

| Value | Attack (s) | Decay/release, whole stage (s) | Decay to -60 dB (s) |
|---|---|---|---|
| 0 | 0.001 | 0.001 | 0.001 |
| 8 | 0.036 | 0.072 | 0.047 |
| 16 | 0.076 | 0.152 | 0.10 |
| 24 | 0.128 | 0.256 | 0.17 |
| 32 | 0.200 | 0.400 | 0.26 |
| 48 | 0.444 | 0.888 | 0.58 |
| 64 | 0.796 | 1.592 | 1.04 |
| 80 | 1.148 | 2.296 | 1.50 |
| 96 | 1.920 | 3.841 | 2.52 |
| 112 | 4.903 | 9.811 | 6.43 |
| 127 | 30.07 | 60.35 | 39.5 |

The level does not follow the phase in a straight line: in the decay it falls exponentially, about 8.5 dB per tenth of
the stage (measured at 32 and 64: -20 dB after a quarter, -40 dB after 46 %, -60 dB after 65 % of the stage). The last
column is derived from that. In the attack the level rises slowly at first and reaches 90 % after three quarters of the
stage.

The earlier measurement (2026-09-17, [envelope](../messungen/2026-09-17-envelope-time.md)) found the same curve for attack
and decay and 5.3 s at 127. That does not match the code; the sample was probably shorter than the envelope.
The app no longer uses it: `envAttack` and `envDecay` in `src/map/convert.mjs` compute the times from the rate table
above (whole stage), and the local factory check `env-rate-table` compares that table with the firmware.

## Separating decay and release

The firmware already has its own release getter (`0xC0095FD0`); it only reads the same byte as decay. Reading a byte of
its own separates decay and release: with AMP EG on attack, decay, release; with AMP EG off release could replace the
fixed fade. Open are where the value is stored in the pattern, the control (for example SHIFT + DECAY like SHIFT + PITCH
for GLIDE) and the Motion Sequence. Derived, not built.
