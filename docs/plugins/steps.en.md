# Steps and motion

[Deutsche Version](steps.md) | English version | [All pages](../plugins.en.md)

A plugin reads and writes the steps of the playing pattern. The sequencer plays them on the next round, even in the middle of playing. Here
TAP writes an arpeggio into the selected part, in the key of the pattern and as long as the pattern:

```js
const chord = [0, 4, 7, 12];
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  let part = korg.selectedPart;
  if (part > 15) return;
  korg.seq.clearPart(part);
  for (let step = 0; step < korg.pattern.current.length * 16; step += 2) {
    let note = 48 + korg.pattern.current.key + chord[(step / 2) % 4];
    korg.seq.setStep(part, step, note, step % 8 == 0 ? 110 : 80);
    korg.seq.setGate(part, step, 40);
  }
});
```

## Good to know

- **Steps count from 0 to 63,** a bar has 16. A step behind the end of the pattern or behind LAST STEP is written but not played.
- **Notes are MIDI notes.** 48 is the C the key of the pattern builds on.
- **Only the pattern in memory is written.** WRITE saves it. UNDO on the device (SHIFT and Edit left) takes nothing back.
- **The pads show new steps at once** while the main screen is open.
- **An arpeggiator that runs along** writes the step that comes next in the event `step`.
- **All 64 steps fit into one handler.**

The sequencer plays written steps in the emulator ([measurement](../messungen/2026-10-26-plugin-steps.md), German); nobody has listened to it on the device.

## Fetching a part from another pattern

The easiest way is `korg.part.copy`, see [Patterns, parts and transport](patterns.en.md). This plugin copies only the steps and chosen
values, here part 1 of pattern 5:

```js
const steps = new Array(768);
const fields = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 14, 15, 16, 18];
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  const part = korg.selectedPart;
  if (part > 15) return;
  korg.read.patternBytes(steps, 4, 2048 + 48);
  korg.seq.writeSteps(steps, part, 0);
  for (let i = 0; i < 15; i++) korg.seq.setPartValue(part, fields[i], korg.read.patternValue(4, 0, fields[i]));
});
```

In the emulator the part copied this way is the same byte for byte after WRITE and a pattern change.

## Motion

A movement recorded with REC lies on one of 24 lanes of the pattern. A lane belongs to a part or to the master effect and has a destination, for
example Amp Level. A plugin reads and changes the values of every lane in use. Only the firmware creates a new lane.

## Calls

<!-- reference -->

### `korg.seq.setStep(part, step, note, velocity)`

Writes a step into the playing pattern: note 0 to 127 with a velocity turns it on, note -1 or velocity 0 turns it off. The gate stays.

```js
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  for (let step = 0; step < 16; step += 4) korg.seq.setStep(0, step, 48, 100);
});
```

- `part`: 0 to 15
- `step`: 0 to 63
- `note`: -1 to 127
- `velocity`: 0 to 127

Allowed in every event, not in the body and not in `save`. From API 9.

The note goes to the first of the four note slots, the others become empty. When the step before has a TIE, the note sounds on instead of starting
again ([measurement](../messungen/2026-11-06-step-trigger.md), German). So set the gate of the step before first.

### `korg.seq.setGate(part, step, gate)`

Sets the gate of a step in the playing pattern, 0 to 127; 127 ties to the next note.

```js
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  korg.seq.setStep(0, 0, 48, 100);
  korg.seq.setGate(0, 0, 127);
});
```

- `part`: 0 to 15
- `step`: 0 to 63
- `gate`: 0 to 127

Allowed in every event, not in the body and not in `save`. From API 9.

96 is a whole step, every value above it is a TIE.

### `korg.seq.clearPart(part)`

Turns off all 64 steps of a part in the playing pattern.

```js
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP && korg.selectedPart < 16) korg.seq.clearPart(korg.selectedPart);
});
```

- `part`: 0 to 15

Allowed in every event, not in the body and not in `save`. From API 9.

Notes, gates and velocity stay, only no step is on any more.

### `korg.seq.getOn(part, step)`

Returns 1 if the step is on in the playing pattern, otherwise 0.

```js
korg.onEvent("step", (step) => {
  korg.led.TAP = korg.seq.getOn(0, step) ? 255 : 0;
});
```

- `part`: 0 to 15
- `step`: 0 to 63

Returns a whole number. Allowed everywhere. From API 22.

### `korg.seq.getNote(part, step, slot)`

Returns the note in note slot slot (0 to 3) of the step, 0 to 127, or -1 if the slot is empty.

```js
korg.onEvent("step", (step) => {
  if (korg.seq.getOn(0, step)) korg.led.TAP = korg.seq.getNote(0, step, 0) * 2;
});
```

- `part`: 0 to 15
- `step`: 0 to 63
- `slot`: 0 to 3

Returns a whole number. Allowed everywhere. From API 22.

### `korg.seq.getGate(part, step)`

Returns the gate byte of the step as it is in the pattern: 0 to 96, the firmware's step edit sets 127 for TIE, other values such as 255 occur in patterns.

```js
korg.onEvent("step", (step) => {
  korg.led.TAP = korg.seq.getGate(0, step) > 96 ? 255 : 0;
});
```

- `part`: 0 to 15
- `step`: 0 to 63

Returns a whole number. Allowed everywhere. From API 22.

The sequencer plays every value above 96 as a TIE.

### `korg.seq.getVelocity(part, step)`

Returns the velocity of the step as it is in the pattern.

```js
korg.onEvent("step", (step) => {
  korg.led.TAP = korg.seq.getVelocity(0, step) * 2;
});
```

- `part`: 0 to 15
- `step`: 0 to 63

Returns a whole number. Allowed everywhere. From API 22.

### `korg.seq.writeSteps(array, part, first)`

Writes step records of 12 slots each (on, gate, velocity, trigger, 4 notes, 4 not written) into part part from step first, clamped. Returns the steps written.

```js
const steps = new Array(192);
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  for (let i = 0; i < 16; i++) {
    steps[i * 12] = i % 4 == 0;
    steps[i * 12 + 1] = 48;
    steps[i * 12 + 2] = 100;
    steps[i * 12 + 3] = 1;
    steps[i * 12 + 4] = 49;
  }
  korg.seq.writeSteps(steps, 0, 0);
});
```

- `array`: a global array
- `part`: 0 to 15
- `first`: 0 to 63

Returns a whole number. Allowed in every event, not in the body and not in `save`. From API 14.

The four note slots hold the MIDI note plus 1, 0 is empty. It writes as many whole steps as the array holds, at most up to step 63.

### `korg.read.patternBytes(array, pattern, offset)`

Reads bytes of the pattern (-1 the one in RAM, 0 to 249 the bank) from offset into the array, one byte per slot. Returns how many.

```js
const steps = new Array(768);
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  korg.read.patternBytes(steps, 4, 2048 + 48);
  korg.seq.writeSteps(steps, 0, 0);
});
```

- `array`: a global array
- `pattern`: -1 to 249
- `offset`: 0 to 16383

Returns a whole number. Allowed in every event, not in the body and not in `save`. From API 14.

A pattern has 16384 bytes. Part `p` starts at 2048 + 816 × `p`, its step `s` 48 + 12 × `s` behind that. Every place is in
`data/map/pattern.mjs`.

### `korg.motion.enabled`

1 when the selected part plays its motion sequence, 0 when it is off. Setting it presses TAP once if the patch tap-motion is on and the value differs; without the patch nothing changes.

```js
korg.onEvent("beat", () => { korg.led.TAP = korg.motion.enabled * 255; });
```

- Value: whole number

Reading: allowed everywhere. Setting: allowed in every event, not in the body and not in `save`. From API 28.

For each part on its own there is `korg.parts[i].motionMode`, also without the patch.

### `korg.motion.lane(lane)`

Who owns motion lane lane (0 to 23) of the pattern being edited: 0 none, 1 to 16 part 1 to 16, 17 the master effect.

```js
let used = 0;
korg.onEvent("patternChange", (index) => {
  used = 0;
  for (let i = 0; i < 24; i++) if (korg.motion.lane(i) > 0) used += 1;
});
```

- `lane`: 0 to 23

Returns a whole number. Allowed everywhere. From API 28.

At REC the firmware takes the next free lane. Source: [measurement](../messungen/2026-11-11-plugin-api28-motion.md) in the emulator on Hacktribe, red and blue (German).

### `korg.motion.destination(lane)`

The destination the firmware recorded for motion lane lane (0 to 23), as in the Korg list (10 Amp Level, 15 and 16 Master FX X and Y, 19 MFX pad on/off).

```js
let levelLane = -1;
korg.onEvent("patternChange", (index) => {
  levelLane = -1;
  for (let i = 0; i < 24; i++) if (korg.motion.lane(i) == 1 && korg.motion.destination(i) == 10) levelLane = i;
});
```

- `lane`: 0 to 23

Returns a whole number. Allowed everywhere. From API 28.

### `korg.motion.value(lane, step)`

The recorded value of motion lane lane (0 to 23) at step step (0 to 63), 0 to 127, -1 for no entry.

```js
korg.onEvent("step", (step) => {
  const value = korg.motion.value(0, step);
  if (value >= 0) korg.led.TAP = value * 2;
});
```

- `lane`: 0 to 23
- `step`: 0 to 63

Returns a whole number. Allowed everywhere. From API 28.

The firmware keeps knobs halved: a knob at 200 reads as 100.

### `korg.motion.setValue(lane, step, value)`

Records value (0 to 127) at step step of motion lane lane, -1 empties the step. Only on a lane that has an owner.

```js
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP || korg.motion.lane(0) == 0) return;
  for (let step = 0; step < 64; step++) korg.motion.setValue(0, step, step * 2);
});
```

- `lane`: 0 to 23
- `step`: 0 to 63
- `value`: -1 to 127

Allowed in every event, not in the body and not in `save`. From API 28.

### `korg.motion.output(lane)`

What the motion engine sends now for lane lane (0 to 23), 0 to 127, -1 when silent.

```js
korg.onEvent("frame", () => {
  const now = korg.motion.output(0);
  korg.led.TAP = now < 0 ? 0 : now * 2;
});
```

- `lane`: 0 to 23

Returns a whole number. Allowed everywhere. From API 28.

### `korg.motion.clearLane(lane)`

Clears motion lane lane (0 to 23) as the firmware does: the lane is free again and stops playing.

```js
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.motion.clearLane(0);
});
```

- `lane`: 0 to 23

Allowed in every event, not in the body and not in `save`. From API 28.

### `korg.motion.clearPart(part)`

Clears every motion lane of part part (0 to 15), like Part Util CLEAR MOTION.

```js
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP && korg.selectedPart < 16) korg.motion.clearPart(korg.selectedPart);
});
```

- `part`: 0 to 15

Allowed in every event, not in the body and not in `save`. From API 28.

### `korg.motion.clearMfx()`

Clears every motion lane of the master effect, like CLEAR MFX MOTION in the Pattern menu.

```js
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.motion.clearMfx();
});
```

Allowed in every event, not in the body and not in `save`. From API 28.

<!-- /reference -->

## Related

- `korg.parts[i].lastStep`, `motionMode` and the other values are under [Patterns, parts and transport](patterns.en.md).
