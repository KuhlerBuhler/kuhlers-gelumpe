# Keys, knobs and pads

[Deutsche Version](controls.md) | English version | [All pages](../plugins.en.md)

A plugin gets every key, knob, pad and the touchpad as an [event](events.en.md). It can take them away from the firmware and operate them
itself. Here the TAP key does only what the plugin wants:

```js
korg.onEvent("ready", () => { korg.keyHold(korg.key.TAP, 1); });
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.parts[0].muted = 1 - korg.parts[0].muted;
});
```

## Taking something from the firmware

`korg.keyHold` and `korg.keyMask` take keys, `korg.padHold` the pads, `korg.knobHold` a knob. The plugin still gets the event.

- **Say it beforehand.** When the handler runs, the firmware already has the key. So hold it in `ready` or `open`, not in the handler.
- **Several plugins:** all of them get the input. The firmware does not get it as long as any running plugin holds it.
- **When a plugin ends,** it gives back everything only it was holding.
- **When an app closes,** the pads go back to the firmware. Keys and knobs stay held.
- **The release follows the press:** if the firmware did not see the press, it does not see the release either.
- **EXIT cannot be held.** Trying it ends the plugin with an error.

## Operating like a finger

`korg.pressKey`, `korg.keyDown`, `korg.padDown`, `korg.encoder` and `korg.touch` send the firmware the same message as the panel. What the hand can do
on the device, a plugin can do with them.

- **No plugin gets them as an event,** and no hold stops them. So a plugin can hold the pads and still play with `korg.padDown`.
- **Press and release belong together.** A second press of the same key sends nothing. When the plugin ends, the runtime lets go of
  everything.
- **EXIT** first closes an open app and then goes to the firmware.
- **They arrive one frame later** than a real input.

Holding and operating are measured in the emulator on Hacktribe, red and blue
([measurement](../messungen/2026-11-08-plugin-api25-panel-calls.md), German), not on the device.

## Calls

<!-- reference -->

### `korg.knobs.LEVEL`

The last value of the knob, 0 until it was moved. The knob by name: `korg.knobs.LEVEL`.

```js
korg.onEvent("step", () => { korg.led.TAP = korg.knobs.LEVEL; });
```

- `i`: 0 to 19

Read only. Allowed everywhere. From API 3.

A name reads one particular knob, `korg.knobs[i]` one whose number the plugin works out. The names are under [All names](names.en.md).

### `korg.keyHold(key, on)`

1 keeps key key (0 to 33, not EXIT) from the firmware, also without an app; the plugin still gets the key. 0 gives it back. Ends when the plugin stops.

```js
korg.onEvent("ready", () => { korg.keyHold(korg.key.TAP, 1); });
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.led.TAP = 255;
});
```

- `key`: 0 to 33
- `on`: 0 to 1

Allowed in every event, not in the body and not in `save`. From API 15.

### `korg.keyMask(low, high)`

Keeps the keys of this plugin's mask from the firmware: bit n of low is key n (0 to 31), bit n of high key 32 + n. Its other keys are given back. EXIT is an error.

```js
korg.onEvent("ready", () => {
  korg.keyMask((1 << korg.key.TAP) | (1 << korg.key.PLAY), 0);
});
```

- `low`: whole number
- `high`: 0 to 3

Allowed in every event, not in the body and not in `save`. From API 19.

One call sets every key of this plugin at once. Other plugins are not touched.

### `korg.passKeys(key, on)`

While an app is open, 1 lets key key (0 to 33) reach the firmware as well, 0 keeps it from the firmware. REC, STOP and PLAY pass by default; closing the app resets all keys.

```js
korg.app("Mixer", "TOOLS");
korg.onEvent("open", () => { korg.passKeys(korg.key.PART_MUTE, 1); });
```

- `key`: 0 to 33
- `on`: 0 to 1

Allowed in every event, not in the body and not in `save`. From API 14.

The plugin gets the key in both cases. EXIT always closes the app. In Build Mode MENU and WRITE never reach the firmware.

### `korg.padHold(on)`

1 keeps pad presses from the firmware (no sound, no step edit) while the plugin still gets pad, 0 gives the pads back.

```js
korg.app("Drums", "GAMES");
korg.onEvent("open", () => { korg.padHold(1); });
korg.onEvent("pad", (index, down, velocity) => {
  if (down) korg.display.number(index + 1, 4, 2);
});
```

- `on`: 0 to 1

Allowed in every event, not in the body and not in `save`. From API 12.

When an app closes, the runtime gives back the pads of every plugin.

### `korg.knobHold(index, on)`

1 keeps the moves of knob index from the firmware while the plugin still gets knob, 0 gives it back.

```js
korg.onEvent("ready", () => { korg.knobHold(korg.knobs.LEVEL, 1); });
korg.onEvent("knob", (index, value) => {
  if (index == korg.knobs.LEVEL) korg.knob(index, value / 2);
});
```

- `index`: 0 to 10
- `on`: 0 to 1

Allowed in every event, not in the body and not in `save`. From API 13.

The parameter stays where it is, the plugin still gets `knob`. When an app closes, its knobs stay held until it gives them back.

### `korg.remapKey(from, to)`

The key from arrives at the firmware and the plugins as the key to, as long as the plugin runs. Same keys cancel it, EXIT doesn't work.

```js
korg.remapKey(korg.key.PART_ERASE, korg.key.TAP);
```

- `from`: 0 to 33
- `to`: 0 to 33

Allowed only in the body and in `ready`. From API 8.

One mapping per key holds for all plugins, the last one counts.

### `korg.touchLockX(x)`

Holds the touchpad X the firmware sees at x (0 to 127, in steps of 2), -1 lets go. The plugin keeps getting the real touch. Ends when the plugin stops.

```js
korg.onEvent("ready", () => { korg.touchLockX(64); });
```

- `x`: -1 to 127

Allowed in every event, not in the body and not in `save`. From API 15.

In Master FX and Touch Scale the firmware works in steps of 2 and rounds `x` down to even, in Gate Arp it holds exactly. A touch `r` becomes
`x = r >> 3`. It applies from the next touch and outside the BLECH menu. Measured in the emulator on Hacktribe, red and blue; not on the device.

### `korg.touchLockY(y)`

Holds the touchpad Y the firmware sees at y (0 to 127, in steps of 2 in Master FX), -1 lets go. The plugin keeps getting the real touch. Ends when the plugin stops.

```js
korg.onEvent("ready", () => { korg.touchLockY(100); });
```

- `y`: -1 to 127

Allowed in every event, not in the body and not in `save`. From API 35.

In Master FX the firmware rounds `y` down to even, in Touch Scale and Gate Arp it holds exactly. Together with `korg.touchLockX` both are fixed.

### `korg.pressKey(key)`

Passes a short press of key key (0 to 33) to the firmware: pressed now, released in the next frame. EXIT first closes an open app. Plugins do not get it as an event.

```js
korg.onEvent("rec", () => {
  korg.pressKey(korg.key.TAP);
});
```

- `key`: 0 to 33

Allowed in every event, not in the body and not in `save`. From API 15.

A second press before the release has gone out is dropped.

### `korg.keyDown(key)`

Presses key key (0 to 33) for the firmware until `korg.keyUp` lets go, like a finger. EXIT first closes an open app. Plugins do not get it as an event.

```js
korg.onEvent("beat", () => {
  korg.keyDown(korg.key.SHIFT);
  korg.pressKey(korg.key.TAP);
  korg.after(80, () => { korg.keyUp(korg.key.SHIFT); });
});
```

- `key`: 0 to 33

Allowed in every event, not in the body and not in `save`. From API 25.

### `korg.keyUp(key)`

Lets go of key key that `korg.keyDown` pressed.

```js
korg.onEvent("play", () => { korg.keyDown(korg.key.SHIFT); });
korg.onEvent("stop", () => { korg.keyUp(korg.key.SHIFT); });
```

- `key`: 0 to 33

Allowed in every event, not in the body and not in `save`. From API 25.

### `korg.padDown(pad, velocity)`

Hits pad pad (0 to 15) with velocity (1 to 127) for the firmware, like a finger, until `korg.padUp` lets go. No padHold keeps it.

```js
korg.onEvent("beat", () => {
  korg.padDown(0, 100);
  korg.after(80, () => { korg.padUp(0); });
});
```

- `pad`: 0 to 15
- `velocity`: 1 to 127

Allowed in every event, not in the body and not in `save`. From API 25.

As with a finger, what the pad does depends on the pad mode: TRIGGER plays and selects the part, SEQUENCER switches the step, KEYBOARD and CHORD play notes.

### `korg.padUp(pad)`

Lets go of pad pad that `korg.padDown` hit.

```js
korg.onEvent("play", () => { korg.padDown(3, 127); });
korg.onEvent("stop", () => { korg.padUp(3); });
```

- `pad`: 0 to 15

Allowed in every event, not in the body and not in `save`. From API 25.

### `korg.knob(index, value)`

Gives the firmware the value 0 to 255 as if knob index (0 to 10) had sent it.

```js
korg.onEvent("step", (step) => {
  korg.knob(korg.knobs.RESONANCE, step * 4);
});
```

- `index`: 0 to 10
- `value`: 0 to 255

Allowed in every event, not in the body and not in `save`. From API 13.

Pattern, display, LEDs and MIDI change as with the real knob (measured in the emulator on Hacktribe, red and blue,
[measurement](../messungen/2026-11-08-plugin-api25-panel-calls.md), German). `korg.knobs` still shows where the real knob is.

### `korg.encoder(index, delta)`

Turns encoder index (0 to 4) by delta detents (-127 to 127, negative to the left) for the firmware.

```js
korg.onEvent("beat", () => { korg.encoder(2, 1); });
```

- `index`: 0 to 4
- `delta`: -127 to 127

Allowed in every event, not in the body and not in `save`. From API 25.

0 VALUE, 1 SAMPLE/OSC, 2 CUTOFF, 3 MOD TYPE, 4 IFX TYPE. With SHIFT pressed it acts like SHIFT and turning.

### `korg.touch(x, y)`

Puts a finger on the touchpad at x and y (0 to 1023) or moves it there. x = -1 lifts it.

```js
korg.onEvent("step", (step) => { korg.touch(step * 16, 512); });
korg.onEvent("stop", () => { korg.touch(-1, 0); });
```

- `x`: -1 to 1023
- `y`: 0 to 1023

Allowed in every event, not in the body and not in `save`. From API 25.

The first call puts the finger down, each further one moves it. No plugin gets `touch` for it.

### `korg.touchpad.mode`

Touch pad mode: 0 Gate Arp, 1 Touch Scale, 2 Master FX, 3 Gate Arp + Touch Scale, 4 MFX 2. Setting it presses the key that leads there.

```js
korg.onEvent("play", () => { korg.touchpad.mode = 2; });
```

- Value: whole number

Reading: allowed everywhere. Setting: allowed in every event, not in the body and not in `save`. From API 27.

With MFX 2 on, GATE ARP gives 3, TOUCH SCALE 4, MASTER FX 2 and SHIFT + TOUCH SCALE 1, 0 cannot be reached then. A mode no press can reach
leaves everything as it is.

### `korg.pads.mode`

The firmware's pad mode: 0 PART MUTE, 2 PART ERASE, 3 TRIGGER, 4 SEQUENCER, 5 KEYBOARD, 6 CHORD, 7 STEP JUMP, 9 PATTERN SET. Read only.

```js
korg.onEvent("beat", () => {
  korg.led.TAP = korg.pads.mode == 4 ? 255 : 0;
});
```

Read only. Allowed everywhere. From API 29.

### `korg.pads.bar`

Which bar the pads show, 0 to 3 (bar 1 to 4 of a longer pattern). Read only.

```js
korg.onEvent("pad", (index, down, velocity) => {
  if (down && korg.pads.mode == 4) korg.led.TAP = (korg.pads.bar * 16 + index) * 4;
});
```

Read only. Allowed everywhere. From API 29.

### `korg.screen`

Number of the firmware screen that is open: 1 main screen, 3 Pattern menu, 7 Part Edit, 8 Global, 19 Step Edit. Read only.

```js
korg.onEvent("beat", () => {
  korg.led.TAP = korg.screen == 1 ? 255 : 0;
});
```

Read only. Allowed everywhere. From API 29.

More numbers: 21 Part Util, 37 Sample. All of them are in the [measurement](../messungen/2026-11-11-plugin-api29-state-events.md) (German).

<!-- /reference -->

## Related

- The names of all keys, LEDs and knobs are under [All names](names.en.md).
- A sound value is set directly with `korg.parts[i].cutoff`, see [Patterns, parts and transport](patterns.en.md).
