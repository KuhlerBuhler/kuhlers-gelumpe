# Patterns, parts and transport

[Deutsche Version](patterns.md) | English version | [All pages](../plugins.en.md)

What the Electribe is playing is read and set by a plugin like a variable:

```js
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  korg.tempo += 10;
  korg.parts[3].muted = 1;
  korg.parts[0].cutoff = 64;
});
```

## Good to know

- **Counting starts at 0:** part 1 is `korg.parts[0]`, pattern 1 is `korg.patterns[0]`.
- **The tempo is in tenths of a BPM:** 1280 is 128.0.
- **`korg.pattern.current` is the playing pattern** with everything that is not saved yet. `korg.patterns[i]` is a saved one and can only be read.
- **Changes stay only with WRITE,** on the device or with `korg.pattern.write()`. Without it they are gone once another pattern is loaded.
- **Setting works in every event,** not in the body and not in `save`. Reading works everywhere.
- **`korg.selectedPart` can be 16,** which means all parts. Check that before you use it as an index.

## All motion sequences off and on again

TAP switches the [motion sequence](../glossary.en.md#motion-sequence) of every part off, and next time back on the way it was:

```js
const saved = new Array(16);
let off = 0;
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  for (let i = 0; i < 16; i++) {
    if (off == 0) {
      saved[i] = korg.parts[i].motionMode;
      korg.parts[i].motionMode = 0;
    } else {
      korg.parts[i].motionMode = saved[i];
    }
  }
  off = 1 - off;
});
```

## Calls and values

<!-- reference -->

### `korg.tempo`

Tempo in tenths of BPM, 1280 is 128.0. Setting it changes the tempo (100 to 3000).

```js
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.tempo += 10;
});
```

- Value: 100 to 3000

Reading: allowed everywhere. Setting: allowed in every event, not in the body and not in `save`. From API 3.

### `korg.transport`

0 stop, 1 play, 2 pause, 3 REC ready, 4 recording. Start and stop with `korg.play()` and `korg.stop()`.

```js
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP && korg.transport == 1) korg.led.TAP = 255;
});
```

Read only. Allowed everywhere. From API 3.

### `korg.play()`

Presses PLAY, like the key on the device.

```js
korg.onEvent("pad", (index, down, velocity) => {
  if (index == 0 && down) korg.play();
});
```

Allowed in every event, not in the body and not in `save`. From API 3.

### `korg.stop()`

Presses STOP, like the key on the device.

```js
korg.onEvent("pad", (index, down, velocity) => {
  if (index == 1 && down) korg.stop();
});
```

Allowed in every event, not in the body and not in `save`. From API 3.

### `korg.selectedPattern`

The selected pattern, 0 to 249. Setting it selects another one.

```js
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.selectedPattern = (korg.selectedPattern + 1) % 250;
});
```

- Value: 0 to 249

Reading: allowed everywhere. Setting: allowed in every event, not in the body and not in `save`. From API 3.

### `korg.viewedPattern`

The pattern the display shows, 0 to 249. While the wheel browses another pattern it differs from the playing one. Read only.

```js
const name = new Array(16);
korg.app("Viewed", "TOOLS");
korg.onEvent("open", () => {
  korg.read.patternName(name, korg.viewedPattern);
  korg.display.chars(name, 4, 2, 16);
});
```

Read only. Allowed everywhere. From API 18.

### `korg.nextPattern`

The confirmed next pattern, 0 to 249, which starts at the end of the sequence; -1 if none is waiting. Read only.

```js
korg.onEvent("beat", () => {
  korg.led.TAP = korg.nextPattern >= 0 ? 255 : 0;
});
```

Read only. Allowed everywhere. From API 18.

Browsing alone does not count, MENU confirms. With PATTERN CONFIRM off the value stays -1.

### `korg.selectedPart`

The selected part, 0 to 15, 16 means all. Setting it selects a part (0 to 15).

```js
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.selectedPart = (korg.selectedPart + 1) % 16;
});
```

- Value: 0 to 15

Reading: allowed everywhere. Setting: allowed in every event, not in the body and not in `save`. From API 3.

### `korg.parts[i].step`

The step counter of the part, 0 to 63.

```js
korg.onEvent("step", () => {
  korg.led.TAP = korg.parts[3].step == 0 ? 255 : 0;
});
```

- `i`: 0 to 15

Read only. Allowed everywhere. From API 3.

### `korg.parts[i].muted`

1 if the part is muted. Setting it mutes it (1) or turns it back on (0).

```js
korg.onEvent("step", (step) => {
  korg.parts[3].muted = step >= 32 ? 1 : 0;
});
```

- `i`: 0 to 15
- Value: 0 to 1

Reading: allowed everywhere. Setting: allowed in every event, not in the body and not in `save`. From API 3.

### `korg.parts[i].cutoff`

```js
korg.onEvent("step", (step) => {
  korg.parts[0].cutoff = step * 2;
  korg.parts[0].pan = step % 2 ? 40 : -40;
});
```

| Name | Number | Meaning | Setting | From API |
|---|---|---|---|---|
| `sample` | 0 | Sample, the slot number. | 0 to 999 | 8, setting 23 |
| `filterType` | 1 | Filter type, 0 to 16. | 0 to 16 | 8, setting 14 |
| `cutoff` | 2 | Cutoff, 0 to 127. | 0 to 127 | 8, setting 14 |
| `resonance` | 3 | Resonance, 0 to 127. | 0 to 127 | 8, setting 14 |
| `egInt` | 4 | Filter EG Int, -63 to 63. | -63 to 63 | 8, setting 14 |
| `modType` | 5 | Modulation, its place in the list. | 0 to 71 | 8, setting 14 |
| `modSpeed` | 6 | Mod Speed, 0 to 127. | 0 to 127 | 8, setting 14 |
| `modDepth` | 7 | Mod Depth, 0 to 127. | 0 to 127 | 8, setting 14 |
| `attack` | 8 | Attack, 0 to 127. | 0 to 127 | 8, setting 14 |
| `decay` | 9 | Decay/Release, 0 to 127. | 0 to 127 | 8, setting 14 |
| `level` | 10 | Amp Level, 0 to 127. | 0 to 127 | 8, setting 14 |
| `pan` | 11 | Pan, -63 left to 63 right. | -63 to 63 | 8, setting 14 |
| `ifxOn` | 12 | 1 if the insert effect is on. | 0 to 1 | 8, setting 23 |
| `ifxType` | 13 | Insert effect, its place in the insert menu. | 0 to 127 | 8, setting 23 |
| `ifxEdit` | 14 | IFX Edit, 0 to 127. | 0 to 127 | 8, setting 14 |
| `pitch` | 15 | Osc Pitch, -63 to 63. | -63 to 63 | 8, setting 14 |
| `glide` | 16 | Glide, 0 to 127. | 0 to 127 | 8, setting 14 |
| `voiceAssign` | 17 | Voice Assign, 0 to 3. | 0 to 3 | 8, setting 21 |
| `oscEdit` | 18 | Osc Edit, 0 to 127. | 0 to 127 | 8, setting 14 |
| `mfxSend` | 19 | 1 if the part goes to the master effect. | 0 to 1 | 8, setting 21 |
| `ampEg` | 20 | 1 if the part's AMP EG (volume envelope) is on. | 0 to 1 | 23 |
| `lastStep` | 21 | Last Step: last step of the part, 0 to 15 (1 to 16 on the device). | 0 to 15 | 24 |
| `motionMode` | 22 | Motion Sequence: 0 off, 1 smooth, 2 trigger hold. | 0 to 2 | 24 |
| `padVelocity` | 23 | 1 if the part's pads use velocity. | 0 to 1 | 24 |
| `scaleMode` | 24 | 1 if Scale Mode is on for the part. | 0 to 1 | 24 |
| `priority` | 25 | Part priority: 0 normal, 1 high. | 0 to 1 | 24 |
| `grooveType` | 26 | Groove type of the part, 0 up to the firmware's groove count. | 0 to 127 | 24 |
| `grooveDepth` | 27 | Groove depth of the part, 0 to 127. | 0 to 127 | 24 |

The part in the pattern that is playing is read and set, `i` goes from 0 to 15. A value that is set takes the same way as the control:
sound, LEDs and the MIDI CC follow, and for the selected part the window opens while `korg.display.popups` is 1. A value outside its
range is set to the nearest limit.

- `sample`: only a slot the SAMPLE knob stops on as well. The blue Electribe has no samples, nothing changes there.
- `ifxType` and `mfxType`: how many effects there are is in `korg.system.limits.ifxTypes` and `korg.system.limits.mfxTypes`.
- `motionMode` at 0 switches the motion sequence of the part off, the recording stays. The old value switches it on again.

Checked in the emulator on Hacktribe, red and blue, not on the device: [API 21](../messungen/2026-11-06-plugin-api21-pattern-parts.md),
[API 23](../messungen/2026-11-07-plugin-api23-part-writes.md), [API 24](../messungen/2026-11-08-plugin-api24-part-cc.md),
[sound engine](../messungen/2026-11-09-plugin-part-dsp.md) (German).

### `korg.pattern.current.level`

```js
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.pattern.current.level = 100;
});
```

| Name | Number | Meaning | Setting | From API |
|---|---|---|---|---|
| `tempo` | 0 | Tempo in tenths of BPM, 1280 is 128.0. | 200 to 3000 | 8, setting 15 |
| `swing` | 1 | Swing, -48 to 48. | -48 to 48 | 8, setting 15 |
| `length` | 2 | Length in bars, 1 to 4. | 1 to 4 | 8, setting 15 |
| `beat` | 3 | Beat: 0 16th, 1 32nd, 2 8th triplets, 3 16th triplets, 4 8ths (BLECHTRIBE only). | 0 to 4 | 8, setting 15 |
| `key` | 4 | Key, 0 C to 11 B. | 0 to 11 | 8, setting 15 |
| `scale` | 5 | Scale, 0 to 34 in the order of the pattern menu. | 0 to 34 | 8, setting 15 |
| `chordSet` | 6 | Chord Set, 0 to 4. | 0 to 4 | 8, setting 15 |
| `level` | 7 | Volume of the pattern, 0 to 127. | 0 to 127 | 8, setting 15 |
| `mfxType` | 8 | Master effect, its place in the master menu. | 0 to 39 | 8, setting 15 |
| `chainTo` | 9 | Chain To: the next pattern, 0 to 249, -1 for no chain. | -1 to 249 | 8, setting 15 |
| `chainRepeat` | 10 | Chain Repeat: how often the pattern plays before the chain moves on, at least 1. | 0 to 127 | 8, setting 15 |
| `gateArp` | 11 | Gate Arp: pattern of the Gate Arp, 0 to 49, as the GATE ARP page of the Pattern menu. | 0 to 49 | 8, setting 15 |
| `syncGroup` | 12 | Sync Group: sync group of the pattern, 0 (off) to 999, as the SYNC GROUP page of the Pattern menu. | 0 to 999 | 21 |
| `alternate1314` | 13 | Alternate 13-14: 1 if pads 13 and 14 alternate, as the page of the Pattern menu. | 0 to 1 | 24 |
| `alternate1516` | 14 | Alternate 15-16: 1 if pads 15 and 16 alternate, as the page of the Pattern menu. | 0 to 1 | 24 |
| `mfxHold` | 15 | 1 if the master effect is held, as with the MFX HOLD key. | 0 to 1 | 24 |
| `mfxPadX` | 16 | X of the touchpad for the master effect, 0 to 127. | 0 to 127 | 24 |
| `mfxPadY` | 17 | Y of the touchpad for the master effect, 0 to 127. | 0 to 127 | 24 |
| `mfx2Type` | 18 | MFX 2 type of the pattern, 0 to 99 (display number minus 1), 6 when the pattern has none. -1 without the patch mfx-switch. | 0 to 39 | 27 |

This is the pattern that is playing, with unsaved changes. `korg.pattern.current` exists from API 21. A value that is set is then in the pattern the way
the menu writes it, and WRITE keeps it.

- `mfxHold` presses the MFX HOLD key when the value changes. It is in the pattern only after the next picture.
- `mfxPadX` and `mfxPadY` also send the touchpad's MIDI CC on the global channel.
- `mfx2Type` can be set only while MFX 2 is on in the menu.
- `mfxType` goes only up to 31 on the blue Electribe.

Checked in the emulator on Hacktribe, red and blue, not on the device: [measurement](../messungen/2026-11-03-plugin-api15.md) (German).

### `korg.patterns[i].tempo`

The pattern 0 to 249, as it is saved. Tempo in tenths of BPM, 1280 is 128.0.

```js
korg.app("Tempos", "TOOLS");
korg.onEvent("open", () => {
  for (let i = 0; i < 6; i++) korg.display.number(korg.patterns[i].tempo / 10, 4, 2 + i * 10);
});
```

- `i`: -1 to 249

Read only. Allowed everywhere. From API 8.

Every name of the list above works here too: `korg.patterns[i].key`, `korg.patterns[i].chainTo`. The pattern is read as it is saved.

### `korg.read.patternName(array, pattern)`

Reads the 16 bytes of the pattern name (-1 the one in RAM, 0 to 249 the bank) into the array, one byte per slot. Returns how many.

```js
const name = new Array(16);
korg.app("Name", "TOOLS");
korg.onEvent("open", () => {
  korg.read.patternName(name, -1);
  korg.display.chars(name, 4, 2, 16);
});
```

- `array`: a global array
- `pattern`: -1 to 249

Returns a whole number. Allowed in every event, not in the body and not in `save`. From API 29.

### `korg.pattern.write()`

Saves the running pattern into its place, as EXIT + WRITE. Returns 1 when it saves, 0 off the main screen.

```js
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  korg.display.popups = 0;
  korg.pattern.write();
});
```

Returns a whole number. Allowed in every event, not in the body and not in `save`. From API 33.

With `korg.display.popups = 0` it saves without the firmware's window. It returns 0 while the previous save is still running.

### `korg.part.copy(pattern, from, to)`

Copies part from of pattern onto part to of the running pattern, as Part Util COPY PART: sound, steps and motion.

```js
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.part.copy(4, 0, korg.selectedPart % 16);
});
```

- `pattern`: 0 to 249
- `from`: 0 to 15
- `to`: 0 to 15

Allowed in every event, not in the body and not in `save`. From API 33.

When `pattern` is the selected pattern, the part comes with its unsaved changes. Measured in the emulator
([measurement](../messungen/2026-10-30-vorschau-part-reinholen.md), German).

### `korg.read.patternValue(pattern, part, field)`

Reads a value of a pattern. The names `korg.pattern.current.tempo`, `korg.patterns[i].tempo` and `korg.parts[i].cutoff` are easier.

```js
const saved = new Array(28);
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  for (let i = 0; i < 28; i++) saved[i] = korg.read.patternValue(-1, 0, i);
});
```

- `pattern`: -1 to 249
- `part`: -1 to 15
- `field`: 0 to 31

Returns a whole number. Allowed everywhere. From API 8.

For loops over many values. `field` is the number from the lists above. With `part` -1 it reads a value of the pattern, with `pattern` -1 the playing one.

### `korg.seq.setPartValue(part, field, value)`

Writes value field (the number as in `korg.read.patternValue`) of part part like a knob edit, clamped to its range. `korg.parts[i].cutoff = 64;` is easier.

```js
const fields = [2, 3, 8, 9];
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  for (let i = 0; i < 4; i++) korg.seq.setPartValue(1, fields[i], korg.read.patternValue(-1, 0, fields[i]));
});
```

- `part`: 0 to 15
- `field`: 0 to 31
- `value`: whole number

Allowed in every event, not in the body and not in `save`. From API 14.

### `korg.seq.setPatternValue(field, value)`

Writes value field (the number as in `korg.read.patternValue` with part -1) of the pattern that plays, clamped to its range. `korg.pattern.current.level = 100;` is easier.

```js
const fields = [1, 4, 5];
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  for (let i = 0; i < 3; i++) korg.seq.setPatternValue(fields[i], korg.read.patternValue(0, -1, fields[i]));
});
```

- `field`: 0 to 31
- `value`: whole number

Allowed in every event, not in the body and not in `save`. From API 15.

<!-- /reference -->

## Related

- Single steps and recorded movements are under [Steps and motion](steps.en.md).
- `play`, `patternChange`, `mute` and `tempo` report changes, see [Events](events.en.md).
