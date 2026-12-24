# Resampling on the blue

Korg's blue Electribe 2 (Synth 2.02) has no RESAMPLING: its DSP does not know the red's commands `0x3A`/`0x3B`. BLECH gets
its own recording into the DSP's sample memory for it, operated as on the red. This page holds the numbers the way rests
on. German: [blau-resampling.md](blau-resampling.md).

## How to use it

Built for 1.5, checked in the emulator, not yet on a blue Electribe:

1. SHIFT + REC opens RESAMPLING in the BLECH menu, the line shows "PRESS PLAY". REC and PLAY blink as in the red's sampling window. The EDIT keys turn to "Sampling Source" and to "Memory": the room of the `[User]` samples used and all of it in MB, for example `0.4/5.3 [MB]` (the red's unit), from the start of the first `[User]` sample to where a recording stops. On "Sampling Source" the dial changes between Resampling and RECORD, the [native recording](../native-aufnahme.md) to the card (page in German). SHIFT + REC opens the source chosen last. While one of them runs, the other cannot be chosen.
2. PLAY starts the pattern and the recording, the display shows "Now Sampling!", under it the length and how much room
   the recording had when it began, such as `2.3s/5.4s`. The second number does not count down. PLAY and REC are lit, as on the red.
3. STOP ends the recording and the pattern, REC only the recording. After 5.46 s or when the memory is full, the recording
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

The whole detour through the own block, with its jumps and the replaced original code, costs 63 cycles per sample when idle
and during the native recording and 60 while resampling (Korg's section 57, with the block 120 and 117), about 0.6 % of
the budget. While recording, Korg's command `0x37` adds 14 cycles, source: measurement (QEMU worker).

Tool: `PYTHONPATH=tools/emu tools/emu/.venv/bin/python -m tools.dsp.tap_cycles`.

## Tap and control line

Read in `tools/patch/blue_resampling_dsp.py`, `blue_resampling_dsp.s` and `tools/patch/user_samples.py`:

- Two redirects in the audio loop, 10 bytes each (`P1.H`, `P1.L`, `JUMP (P1)`): `0xFFA0185A` after the input (the own code
  runs `R1 = (A0 += A1)` and the loads through `[P0++]` itself) and `0xFFA018BA` after the output gain (then
  `R4 = 1; R5 = R0 | R4`). The code sits from `0x01F12000`, as an own DSP boot block behind the last one of the stream.
- The control line is one cache line at `0x01F12100`: `+8` the mono value, `+16` the marker `BRES` (the DSP code is
  loaded), `+20` the position, `+24` the end, `+28` the marker `NREC` of the native recording. The recording reads the
  mono value through Korg's command `0x37` and writes only `+0` to `+15`, resampling only the position and the end. The DSP writes while the position is below the end; an end of 0 stops the
  take at once.
- The DSP's CPLB table makes the control line write-through cacheable, hence `FLUSHINV` before the read. The take itself
  goes below `0x01E00000`, where the DSP caches no data: the voices and the ARM see each value at once.
- A take ends at `0x1365A60` at the latest, the window's end minus `0x80`: its zeros and the next sample's 32-byte start
  still fit the window.

## How long a recording can be

The room for own samples on the blue lies between the end of the factory waves and `0x1365AE0`. With the factory bank
rebuilt from the WAVs, the factory waves end at `0xE03E60` and 5,643,392 bytes are free, source: measurement (emulator).
That is 58.8 s mono at 48 kHz and 16 bits. The real factory bank is about 100 KB larger (estimated), so about 57.7 s.
Every own sample imported shortens it.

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

A voice plays at most 0x80000 bytes of a sample (5.46 s at 48 kHz mono): the DSP works the address out of the phase with a
signed shift, at 0x80000000 the voice ends, source: measurement (emulator, an 8 s one-shot ends after 5.46 s). So a recording
ends there (`us_rec_start` sets its end to at most start plus 0x80000, case `blueresampling:take_ends_at_voice_max`), and
IMPORT SAMPLE refuses longer WAVs with "memory full". The Memory page still shows all the room.
