# Level, spectrum and samples

[Deutsche Version](audio.md) | English version | [All pages](../plugins.en.md)

A plugin sees how loud it is, what the sound of a part looks like and which sample it plays. A level meter:

```js
korg.app("Meter", "TOOLS");
korg.onEvent("frame", () => {
  korg.display.clear();
  korg.display.rect(4, 20, 1 + korg.audio.level(0) / 3, 10);
});
```

## Spectrum and waveform

1. Ask for the source in `open`: `korg.audio.capture(1)` takes part 1, 17 to 24 a pair of parts, 25 the whole mix.
2. Read in `frame`: `korg.audio.spectrum`, `korg.audio.frequency` or `korg.audio.wave` fills an array.
3. Stop in `close`: `korg.audio.capture(0)`.

- **All four calls return a status.** Only with 0 are there new values in the array:

| Status | Meaning |
|---|---|
| 0 | fine |
| 1 | off |
| 2 | taken, another plugin is capturing |
| 3 | wait, the first data is on its way |
| 4 | gap in the capture |
| 5 | no memory |
| 6 | not available on this Electribe |

- **Asking for nothing for 2 seconds** loses the capture.
- **It works on the red Sampler and with Hacktribe,** the blue Synth returns 6.
- **The firmware computes the spectrum,** every 50 ms. It costs the plugin no computing time.

Source: [measurement](../messungen/2026-11-12-plugin-api31-spektrum.md) (German). The spectrum comes from Spettro by Luigi.

## Calls

<!-- reference -->

### `korg.audio.level(channel)`

The output level of one side of the level meter (channel 0 or 1), 0 to 254, smoothed as the bottom LEDs show it.

```js
korg.app("Meter", "TOOLS");
korg.onEvent("frame", () => {
  korg.display.clear();
  korg.display.rect(4, 20, 1 + korg.audio.level(0) / 3, 10);
  korg.display.rect(4, 34, 1 + korg.audio.level(1) / 3, 10);
});
```

- `channel`: 0 to 1

Returns a whole number. Allowed everywhere. From API 31.

Which side is left is not checked on the device. Source: [measurement](../messungen/2026-11-11-plugin-api31-audio-level.md) (German).

### `korg.audio.capture(source)`

Asks for the audio of part 1 to 16, pair 17 to 24 or 25 the whole mix, 0 stops; call at least every 2 s. Returns 0 ok, 1 off, 2 busy, 3 wait, 4 gap, 5 no memory, 6 not here. From Spettro by Luigi.

```js
let status = 0;
korg.app("Listen", "TOOLS");
korg.onEvent("open", () => { status = korg.audio.capture(1); });
korg.onEvent("frame", () => { status = korg.audio.capture(1); });
korg.onEvent("close", () => { korg.audio.capture(0); });
```

- `source`: -1 to 25

Returns a whole number. Allowed in every event, not in the body and not in `save`. From API 31.

17 is the pair of parts 1 and 2, 24 that of parts 15 and 16. 25 is everything together, as RESAMPLING records it (from API version 42). `korg.audio.spectrum` and `korg.audio.wave` keep the capture running too.

### `korg.audio.spectrum(array, bins, range)`

Fills the first bins slots with the spectrum, dB 0 to 96 per band, range 0 up to 20 kHz or 1 up to 2 kHz. Returns the status as `korg.audio.capture`, writes only with 0.

```js
const bands = new Array(32);
korg.app("Spectrum", "TOOLS");
korg.onEvent("open", () => { korg.audio.capture(1); });
korg.onEvent("frame", () => {
  if (korg.audio.spectrum(bands, 32, 0) != 0) return;
  korg.display.clear();
  for (let i = 0; i < 32; i++) korg.display.rect(i * 4, 63 - bands[i] / 2, 3, 1 + bands[i] / 2);
});
korg.onEvent("close", () => { korg.audio.capture(0); });
```

- `array`: a global array
- `bins`: 1 to 128
- `range`: 0 to 1

Returns a whole number. Allowed in every event, not in the body and not in `save`. From API 31.

The bands are spaced logarithmically, 96 is a sine at full level. Fewer `bins` each take the loudest band.

### `korg.audio.frequency(array, bins, range)`

Like `korg.audio.spectrum`, but with the frequency: per band the Hz of its loudest point, 0 when silent. Returns the status as `korg.audio.capture`, writes only with 0.

```js
const bands = new Array(32);
const hz = new Array(32);
korg.app("Loudest", "TOOLS");
korg.onEvent("open", () => { korg.audio.capture(25); });
korg.onEvent("frame", () => {
  if (korg.audio.spectrum(bands, 32, 0) != 0) return;
  korg.audio.frequency(hz, 32, 0);
  let top = 0;
  for (let i = 1; i < 32; i++) if (bands[i] > bands[top]) top = i;
  korg.display.clear();
  korg.display.textNumber("Hz ", hz[top], 4, 2);
});
korg.onEvent("close", () => { korg.audio.capture(0); });
```

- `array`: a global array
- `bins`: 1 to 128
- `range`: 0 to 1

Returns a whole number. Allowed in every event, not in the body and not in `save`. From API 42.

Takes the same bands as `korg.audio.spectrum`. A single tone comes out to within 1 Hz in the emulator.

### `korg.audio.wave(array)`

Fills the array with the newest frames of the captured audio, -128 to 127, at most 256, the last slot newest. Returns the status as `korg.audio.capture`.

```js
const wave = new Array(128);
korg.app("Scope", "TOOLS");
korg.onEvent("open", () => { korg.audio.capture(1); });
korg.onEvent("frame", () => {
  if (korg.audio.wave(wave) != 0) return;
  korg.display.clear();
  for (let i = 0; i < 128; i++) korg.display.pixel(i, 32 - wave[i] / 5, 1);
});
korg.onEvent("close", () => { korg.audio.capture(0); });
```

- `array`: a global array

Returns a whole number. Allowed in every event, not in the body and not in `save`. From API 31.

### `korg.read.sampleName(array, slot)`

Reads the name of the sample in slot (0 to 997) into the array, one character per slot. Returns the characters, 0 for an empty slot, -1 on the blue synth.

```js
const name = new Array(16);
korg.app("Sample", "TOOLS");
korg.onEvent("open", () => {
  korg.read.sampleName(name, korg.parts[0].sample);
  korg.display.chars(name, 4, 2, 16);
});
```

- `array`: a global array
- `slot`: 0 to 997

Returns a whole number. Allowed everywhere. From API 33.

`slot` is the number on the display minus 1, like the value `sample` of a part. Source: [measurement](../messungen/2026-11-11-plugin-api33-samples.md) (German).

### `korg.read.sampleInfo(slot, field)`

A value of the sample in slot: 0 start, 1 end, 2 loop, 3 tune, 4 stereo, 5 length in bytes, 6 one shot, 7 sample rate. -1 on the blue synth.

```js
korg.app("Rate", "TOOLS");
korg.onEvent("open", () => {
  korg.display.textNumber("Hz ", korg.read.sampleInfo(korg.parts[0].sample, 7), 4, 2);
});
```

- `slot`: 0 to 997
- `field`: 0 to 7

Returns a whole number. Allowed everywhere. From API 33.

Start, end and loop are the raw values of the sample file, their unit is not measured. Tune goes from -128 to 127. An empty slot gives 0.

<!-- /reference -->

## Related

- Which sample a part plays is in `korg.parts[i].sample`, see [Patterns, parts and transport](patterns.en.md).
