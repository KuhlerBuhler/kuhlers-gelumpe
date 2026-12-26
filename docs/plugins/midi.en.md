# MIDI

[Deutsche Version](midi.md) | English version | [All pages](../plugins.en.md)

A plugin sends notes, controllers and program changes and gets everything that comes in. Here the pads play a drum kit on channel 10:

```js
korg.onEvent("pad", (index, down, velocity) => {
  if (down) korg.midi.noteOn(9, 36 + index, velocity);
  else korg.midi.noteOff(9, 36 + index);
});
```

## Good to know

- **It sends over DIN and USB at once,** the same way as the firmware's messages.
- **`channel` counts from 0:** 0 is channel 1. -1 is the channel from GLOBAL PARAMETERS.
- **The MIDI SEND FILTER covers plugins too.** With Short or Short + Program notes and controllers do not go out, with Short + Program program
  changes do not either. The call then returns 0.
- **Receiving** works with the event `midiIn`, see [Events](events.en.md). The type is `status & 0xF0`, the channel `status & 0x0F`.

Source: [measurement](../messungen/2026-11-11-plugin-api30-midi.md) in the emulator (German).

## Calls

<!-- reference -->

### `korg.midi.cc(channel, cc, value)`

Sends a CC over DIN and USB as the firmware sends its own (channel 0 to 15, -1 the global MIDI channel). Returns 1, 0 when the MIDI SEND FILTER keeps it in.

```js
korg.onEvent("knob", (index, value) => {
  if (index == korg.knobs.LEVEL) korg.midi.cc(-1, 74, value / 2);
});
```

- `channel`: -1 to 15
- `cc`: 0 to 127
- `value`: 0 to 127

Returns a whole number. Allowed in every event, not in the body and not in `save`. From API 30.

### `korg.midi.noteOn(channel, note, velocity)`

Sends a note on (channel 0 to 15, -1 the global channel). Returns 1, 0 when the MIDI SEND FILTER keeps it in.

```js
korg.onEvent("pad", (index, down, velocity) => {
  if (down) korg.midi.noteOn(9, 36 + index, velocity);
  else korg.midi.noteOff(9, 36 + index);
});
```

- `channel`: -1 to 15
- `note`: 0 to 127
- `velocity`: 1 to 127

Returns a whole number. Allowed in every event, not in the body and not in `save`. From API 30.

### `korg.midi.noteOff(channel, note)`

Sends a note off with velocity 64, as the firmware's pads do. Returns 1, 0 when the MIDI SEND FILTER keeps it in.

```js
korg.onEvent("beat", () => {
  korg.midi.noteOn(0, 60, 100);
  korg.after(120, () => { korg.midi.noteOff(0, 60); });
});
```

- `channel`: -1 to 15
- `note`: 0 to 127

Returns a whole number. Allowed in every event, not in the body and not in `save`. From API 30.

### `korg.midi.program(channel, program)`

Sends a program change. Only MIDI SEND FILTER Short+Program keeps it in. Returns 1, 0 when kept in.

```js
korg.onEvent("patternChange", (index) => { korg.midi.program(0, index % 128); });
```

- `channel`: -1 to 15
- `program`: 0 to 127

Returns a whole number. Allowed in every event, not in the body and not in `save`. From API 30.

### `korg.midi.hold(type, on)`

Keeps a message type from the firmware (0 note off, 1 note on, 2 poly pressure, 3 CC, 4 program, 5 channel pressure, 6 pitch bend); the plugins still get midiIn. 0 gives it back.

```js
korg.onEvent("ready", () => { korg.midi.hold(3, 1); });
korg.onEvent("midiIn", (status, data1, data2) => {
  if ((status & 0xF0) == 0xB0 && data1 == 1) korg.parts[0].cutoff = data2;
});
```

- `type`: 0 to 6
- `on`: 0 to 1

Allowed in every event, not in the body and not in `save`. From API 30.

A type stays held as long as any running plugin holds it. A plugin that ends gives its types back.

<!-- /reference -->

## Related

- Channel, filters and clock are set with `korg.global`, see [Settings and menu pages](settings.en.md).
