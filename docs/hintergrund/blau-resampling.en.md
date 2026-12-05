# Resampling on the blue

Korg's blue Electribe 2 (Synth 2.02) has no RESAMPLING: its DSP does not know the red's commands `0x3A`/`0x3B`. BLECH gets
its own recording into the DSP's sample memory for it, operated as on the red. This page holds the numbers the way rests
on. German: [blau-resampling.md](blau-resampling.md).

## How to use it

Built for 1.5, checked in the emulator, not yet on a blue Electribe:

1. SHIFT + REC opens RESAMPLING in the BLECH menu. The line shows "press PLAY" and the free time.
2. PLAY starts the pattern and the recording, the display shows "Now Sampling!" and the length.
3. STOP ends the recording and the pattern, REC only the recording. When the memory is full, the recording stops there
   by itself.
4. The dial picks the slot `[User] n`: the next free number, or a used one, which is then replaced.
5. WRITE saves the recording as `RESnnnn` in `Sample/e2sSample.all`, and it is back after a restart. EXIT throws it away
   and frees the memory.

It records the master output in mono, without the metronome. Without the patches `user-samples` and
`blue-resampling-dsp`, SHIFT + REC does what Korg's firmware does.

## Model: resampling on the red

Measured in the emulator (Hacktribe 2.02 with BLECH), source: measurement (emulator):

- SHIFT+REC opens the sampling window. Pages: "Sampling Mode" (Mono/Stereo), "Sampling Source" (Audio In/Resampling),
  "Memory" (free memory). The dial changes the value.
- With source Resampling, PLAY starts the pattern and the recording together; the display shows "Now Sampling!".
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

## How long a recording can be

The room for own samples on the blue lies between the end of the factory waves and `0x1365AE0`. With the factory bank
rebuilt from the WAVs, the factory waves end at `0xE03E60` and 5,643,392 bytes are free, source: measurement (emulator).
That is 58.8 s mono at 48 kHz and 16 bits. The real factory bank is about 100 KB larger (estimated), so about 57.7 s.
Every own sample imported shortens it.
