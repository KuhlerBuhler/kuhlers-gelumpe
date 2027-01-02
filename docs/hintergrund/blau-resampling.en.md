# Resampling on the blue

Korg's blue Electribe 2 (Synth 2.02) has no RESAMPLING: its DSP does not know the red's commands `0x3A`/`0x3B`. BLECH gets
its own recording into the DSP's sample memory for it, operated as on the red. This page holds the numbers the way rests
on. German: [blau-resampling.md](blau-resampling.md).

## How to use it

Built for 1.5, checked in the emulator, not yet on a blue Electribe:

1. SHIFT + REC opens RESAMPLING in the BLECH menu, the line shows "PRESS PLAY". REC and PLAY blink as in the red's sampling window. The EDIT keys turn to a second page "Memory": the room of the `[User]` samples used and all of it in MB, for example `0.4/9.4 [MB]` (the red's unit), from the start of the first `[User]` sample to where a recording stops.
2. PLAY starts the pattern and the recording, the display shows "Now Sampling!", under it the length and how much room
   the recording had when it began, such as `2.3s/10.8s`. The second number does not count down. PLAY and REC are lit, as on the red.
3. STOP ends the recording and the pattern, REC only the recording. After 10.88 s or when the memory is full, the recording
   stops there by itself.
4. The dial picks the slot from 501 to 999 as on the red, the line shows it and the name there, such as `501:RES0501`, or `502:(new)`
   for a free one. The first free number is suggested, a used one is replaced.
5. WRITE saves the recording as `RESnnnn` in `Sample/e2sSample.all`, and it is back after a restart. EXIT throws it away
   and frees the memory. After that MENU opens the menu that was open before SHIFT + REC again, not RESAMPLING.

It records the master output in mono, without the metronome. Without the patches `user-samples` and
`blue-resampling-dsp`, SHIFT + REC does what Korg's firmware does.

## Model: resampling on the red

Measured in the emulator (Hacktribe 2.02 with BLECH), source: measurement (emulator):

- SHIFT+REC opens the sampling window. Pages: "Sampling Mode" (Mono/Stereo), "Sampling Source" (Audio In/Resampling),
  "Memory" (free memory). The dial changes the value.
- With source Resampling, PLAY starts the pattern and the recording together; the display shows "Now Sampling!".
- LEDs (Korg's `0xC008939C`, the transport state): with the window open (state 10) REC and PLAY blink in turn, about
  120 ms on and 120 ms off; while sampling (state 11) both are lit. The blue has no such states (its `0xC0079064` knows
  0 to 9) and sets its state 5 while recording (PLAY on, REC blinks); RESAMPLING then lights REC as well.
- The window is no menu that MENU goes back to.
- REC before the start closes the window. STOP ends the recording and shows "New Sample" with the next free slot.
- WRITE saves, EXIT discards ("Working...") and frees the memory again.
- The DSP writes every sample itself, linearly to a target up to an end the CPU sets (read, command `0x3B`).

## Way: the DSP writes itself

Two ways were measured, source: measurement (emulator with device costs, Blackfin worker):

| Way | DSP per sample | ARM |
|---|---:|---:|
| Tap as built (mono sum into the capture word) | 18 cycles | 0 |
| Tap plus 32-bit ring (what `0x37` does per sample) | 23 cycles | read the ring and write it back: 5.1 + 1.1 ms per 100 ms, about 6 % |
| Tap plus linear 16-bit write up to the end | 28 cycles | only poll the position |

The budget is 10,752 cycles per sample (516 MHz, 48 kHz, derived), so the linear write costs 0.26 % of it. The simulator
counts the core only; the write into SDRAM comes on top on the device (one word per sample through the write buffer, not
measured). The ring way also needs a reader that runs every 100 ms; on the red exactly this deadline was missed on the
device. So the DSP writes itself. To see words the CPU writes over the host port, the tap invalidates the line first
(`FLUSHINV`), because `0x01F00000` is cacheable on the DSP.

Tool: `PYTHONPATH=tools/emu tools/emu/.venv/bin/python -m tools.dsp.tap_cycles`.

## Tap and control line

Read in `tools/patch/blue_resampling_dsp.py`, `blue_resampling_dsp.s` and `tools/patch/user_samples.py`:

- Two redirects in the audio loop, 10 bytes each (`P1.H`, `P1.L`, `JUMP (P1)`): `0xFFA0185A` after the input (the own code
  runs `R1 = (A0 += A1)` and the loads through `[P0++]` itself) and `0xFFA018BA` after the output gain (then
  `R4 = 1; R5 = R0 | R4`). The code sits from `0x01F12000`, as an own DSP boot block behind the last one of the stream.
- The control line is one cache line at `0x01F12100`: `+8` the mono value, `+16` the marker `BRES` (the DSP code is
  loaded), `+20` the position, `+24` the end. The DSP writes while the position is below the end; an end of 0 stops the
  take at once.
- The DSP's CPLB table makes the control line write-through cacheable, hence `FLUSHINV` before the read. The take itself
  goes below `0x01E00000`, where the DSP caches no data: the voices and the ARM see each value at once.
- A take ends at `0x1CFFF80` at the latest, the window's end minus `0x80`: its zeros and the next sample's 32-byte start
  still fit the window.

## Room for own samples

Own samples, imports and recordings share `0x01382000` to `0x01D00000` in the DSP's memory (`user_samples.py` `USER_PCM`,
`PCM_END`): 9,953,280 bytes, 103.7 s in total in mono at 48 kHz and 16 bits. At most 64 samples.

| Area in the blue's DSP | Content | Evidence |
|---|---|---|
| `0x365AE0` to `0x1301DA0` | Korg's factory bank | measured: the flash of a blue, started in the emulator |
| `0x1301DA0` to `0x1365AE0` | rest of Korg's 16 MiB window, 408,896 bytes or 4.26 s | measured, likewise |
| `0x1365AE0` to `0x1381354` | effect buffers and effect code | read: [DSP SDRAM](../messungen/2026-11-20-dsp-sdram-freiraum.md) (German) |
| `0x1382000` to `0x1D00000` | own samples | measured (emulator): all 74 insert and 45 master effects with up to 24 voices never access it, a test pattern stays unchanged |
| from `0x1D00000` | the DSP's two heaps, then its program | read, same page |

The factory bank fills Korg's window except for 4.26 s, so own samples have an area of their own. The DSP caches no data there, as in
Korg's window (read, CPLB table), and a voice takes any start address. `data/dsp-ram.mjs` reserves the area for the patch
`user-samples`.

At power-on the Electribe loads all own samples from the card. The emulator does about 550 KiB per second (measured), so
completely full memory takes about 18 s (derived).

## Listening with the pads

After STOP the recording waits for WRITE or EXIT. While the sequencer stands, all 16 parts play the recording in that time:
every pad sounds with it, through the other settings of its part. Before, the pads in the view played their part's
oscillator, source: measurement (emulator).

How it works (read in Korg's synth 2.02): a note takes the oscillator from the sound engine's part object (`+0x34`, note
start `0xC00858D4`), not from the pattern. BLECH puts the recording's number there the way Korg's setter `0xC0086EF8` sets
the pattern's oscillator (with the oscillator block to the DSP through `0xC00828C4` and the one-shot flag through
`0xC0086F20`). The pattern stays unchanged. WRITE, EXIT, leaving the view and PLAY give every part its oscillator back
through `0xC0086EF8`, which reads it from the pattern; only then does PLAY go to the firmware.

A PCM voice of the blue sounds only with a loop longer than its step: Korg's DSP holds the step under the loop's length
(`0xFFA071E8`), a loop of 0 bytes makes the step -1 and ends the voice at once, silent. A one-shot voice (SMPR flag bit 16)
ends at the loop's first turn. So a one-shot in [User] (an import without a loop, ONE SHOT ON, every recording) loops the last
min_loop bytes before its end in the SMPR record and plays once to its end; the file keeps loop = end. With loop = end these
samples stayed silent, source: measurement (emulator with Korg's DSP code in the QEMU worker; the case
`blueresampling:pad_sounds` listens to the recording). The emulator's synthetic factory bank writes every wave with loop =
end, so its factory waves stay silent there.

The loop's length comes from the red: Korg's Sampler 2.02 keeps every loop at least as long as a table per key
(`0xC00E9234`, 6 bytes per key, the first halfword; picked at `0xC0099738` by the pitch word over 256). The value is a
voice's step at key 128 in whole frames, `2 * ceil(2^((128 - key) / 12))` bytes, 102 bytes at key 60 (48 kHz without
TUNE). Source: read (the red's firmware, all 128 values match the formula). The blue does not have this table, the patch
carries it (`user_samples.py:min_loop`) and takes the key from the pitch word with TUNE, so TUNE writes the SMPR record
again. In the DSP the step and the loop length are in the same unit (bytes times 4096), the DSP caps the step at the
length less 1. With 64 bytes the pitch stopped at 64 bytes a frame from key 120 on, with Korg's value it is right up to key
127 (95.89 bytes a frame), mono and stereo, source: measurement (emulator with Korg's DSP code, cases
`blueresampling:high_key_mono` and `high_key_stereo`).

## How long a sample can be

A voice plays at most `0xFF000` bytes of a sample (`user_samples.py` `VOICE_MAX`), 10.88 s at 48 kHz mono. Its place in the
sample is a 32-bit number of 1/8192 frames. Korg's DSP code reads it as signed, which ends a voice after 0x80000 bytes (5.46 s).
The patch `blue-long-samples` reads it as unsigned in five places, which reaches 0x100000 bytes. The gap of 4096 bytes takes
up the largest step of a voice (3251 bytes, derived).

The limit counts values, not time: a sample at 24 kHz may be twice as long (21.7 s) and takes half the room per second. Korg's
factory sounds stay far below it. The longest has 265,932 bytes, source: measurement (the flash of a blue, the `SMPR` table after the
start, 522 entries). They sound longer through their loop or a low note.

- The place keeps its 13 bits behind the point, so the pitch is as exact as in Korg's code (read).
- The instructions sit in Korg's place with the same length and need no extra DSP time (read).
- The four places in the playing code give the same sound as Korg's code, bit for bit. The fifth holds a voice's step under the
  length of its loop; for loops under 0x80000 bytes it gives the same value as Korg's code (measured on 306 pairs of values, emulator).

A sample of almost 10.88 s sounds as stored at its start, across 5.46 s and at its end, as a one-shot and with a loop, source:
measurement (emulator with Korg's DSP code, cases `blueresampling:long_*`). An 8 s sample plays to its end without a break, at its own
pitch, an octave lower, a fifth higher and an octave higher (measured, emulator). Without the patch it ends after 5.46 s of the sample at
all four pitches. A recording ends at 10.88 s
(`blueresampling:take_ends_at_voice_max`), IMPORT SAMPLE refuses longer WAVs with "memory full". A longer sample in
`e2sSample.all` plays its first 10.88 s (`usersamples:full_room_long_sample`).
