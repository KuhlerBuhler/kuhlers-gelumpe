# Waves of the oscillators

Which wave the [DSP](../glossary.en.md#dsp) calculates for each oscillator and what OSC EDIT changes in it. It holds for slots 1 to 16 and
Hacktribe's waves on the red, and for the oscillators of the blue: both firmwares give the DSP the same numbers. The patch `sample-wave` draws the
picture shown while OSC EDIT is turned from these formulas (`tools/patch/wave_osc.s`).

## Entry of a slot

32 bytes per slot, on the red from `0xC047B08C`, on the blue `0xC0086DA4` points to the table.

| Offset | Content |
|---|---|
| `+0x00` | name, 16 bytes |
| `+0x12` | number of the wave, `u16`. From 50 on it is a sample |
| `+0x16`, `+0x17` | value at OSC EDIT 0 and at 127, `s8` |
| `+0x18`, `+0x19` | fixed value; OSC EDIT changes it when the second byte is not 0 |
| `+0x1C`, `+0x1D` | the same for the second value (X: interval, VPM: multiple) |

The value is `low + ((2 * EDIT + 1) * (high - low + 1) >> 8)`. Source: the blue's firmware, read (`0xC0086CF8`, `0xC0086A78`, `0xC0082E28`);
the tables below hold the same numbers in both firmwares.

## Formulas

`p` is the phase in periods, `v` the value, `e = v / 127` (below 0 counts as 0). `T(v)` is the table of OSC PITCH in semitones (red `0xC00E8F9A`,
blue `0xC00CD4DC`, 128 values of 1/256 semitone, `T(48) = 12`, `T(63) = 24`), `r = 2^(T(v) / 12)`.

| Number | Waves | Formula |
|---|---|---|
| 1 | SAW | `(saw(p) + saw(p + e/2)) / 2` |
| 2 | PULSE | square, its lower part is `(1 - e) / 2` wide |
| 3 | TRIANGLE | triangle, `1 + 2e` times as high and folded at the limits |
| 4 | SINE | `sin(p + e² * sin(p + 1/2))` |
| 5 to 8 | LOFI, LPF, HPF, RES NOISE | noise: held (1 to 512 frames), through a low pass, a high pass, a band pass at the pitch |
| 9 to 12 | DUAL, OCT | `f(p) + f(r * p)` |
| 13 to 16 | UNI | five detuned voices whose distances keep moving |
| 17 to 20 | SYNC | `f(p * 2^(v/32))`, started again with every period |
| 21 | RING-SAW | `-saw(p) * saw(r * p)` |
| 22 to 24 | RING-SQU, -TRI, -SINE | `f(p/2) * f(r * p/2)` |
| 25 to 28 | X | `f(p + 30 * e² / q * sin(q * p))`, `q = 2^(T(second value) / 12)` |
| 29 to 32 | VPM | the same formula, `q` is the second value itself: 0 counts as 1/2, at most 32 |
| 33 | CHIP-NOISE | random squares, hold time from a table (red `0xC00E7604`, blue `0xC00CD214`, 1/128 frame) |
| 34 | CHIP-PULSE | square, its upper part is `(v + 1) / 16` wide, three quarters at 8 |
| 35 | CHIP-TRI 1 | triangle with few steps, OSC EDIT clears bits; a square at 127 |
| 36 | CHIP-TRI 2 | `triangle(p) + triangle(v * p) / v` |
| 45 | Audio In | the input, no wave |

33 to 35 go through a high pass (factor 0.9901 per frame), which rounds the corners.

Source: measured in the emulator with Korg's DSP program (Hacktribe base, note 36, OSC EDIT 0, 32, 64, 96, 127) against the patch's picture:
SAW, PULSE, TRIANGLE, SINE, SYNC and CHIP agree by 90 to 100 % (correlation), X and VPM by 73 to 100 % when both voices
have the same pitch, least at high values. In DUAL, RING, UNI and at other ratios of X and VPM the phase of the voices runs freely in the DSP, the picture shows a moment of
it. The blue was only read, its waves were not recorded.
