# Events

[Deutsche Version](events.md) | English version | [All pages](../plugins.en.md)

An event tells the plugin that something happened: a key, a step, a pattern change. The plugin registers a handler for it:

```js
korg.onEvent("pad", (index, down, velocity) => {
  if (down) korg.led.TAP = velocity * 2;
});
```

## Good to know

- **One handler per event.** It stands at the top of the plugin, not inside a function.
- **A plugin also sees what it triggers itself:** when it sets `korg.tempo`, `tempo` follows. What it presses with `korg.keyDown` or
  `korg.padDown` it does not get.
- **Background plugins always run.** The handlers of an app run while the app is closed too, only `frame` waits until it is open.
- **While the BLECH menu is open,** plugins get no keys, pads and knobs. In every other menu they do.

## Time in a frame

The runtime works in frames of 40 ms, 25 times a second.

- **The sequencer is read once per frame.** At 300 BPM every step still arrives. What changes several times between two frames is one change
  to a plugin.
- **Order:** first `ready` for new plugins, then the inputs and changes, `frame` last.
- **All handlers of a frame share 5 ms.** The plugin that goes over is switched off. From 0.5 ms for one handler there is a warning.
- **Card access does not count,** up to 50 ms per frame. That holds for every `korg.file` call.
- **The firmware's time does not count,** up to 20 ms per frame for all plugins together. That means calls that play a control or set a value
  of the Electribe, such as `korg.knob`, `korg.play`, `korg.parts[i].cutoff = 64` and `korg.part.copy`. In the emulator each takes at most
  1 ms.
- **At most 64 events wait.** When the queue is full, the new one is lost.

## List

<!-- reference -->

### `ready`

Once, in the first frame after start.

```js
korg.onEvent("ready", () => { korg.led.TAP = 255; });
```

### `frame`

25 times per second. An app only gets it while it is open.

```js
let level = 0;
korg.onEvent("frame", () => {
  level = (level + 8) % 256;
  korg.led.TAP = level;
});
```

### `buttonPress`

A key was pressed.

```js
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.led.TAP = 255;
});
```

- `key`: The key code, to compare with a name like `korg.key.TAP`.

The names of all keys are under [All names](names.en.md).

### `buttonRelease`

A key was released.

```js
korg.onEvent("buttonRelease", (key) => {
  if (key == korg.key.TAP) korg.led.TAP = 0;
});
```

- `key`: The key code, to compare with a name like `korg.key.TAP`.

### `knob`

A knob was moved.

```js
korg.onEvent("knob", (index, value) => {
  if (index == korg.knobs.LEVEL) korg.led.TAP = value;
});
```

- `index`: The number of the knob.
- `value`: The new value, 0 to 255.

When someone turns fast, only the last value of the same knob is left in a frame.

### `encoder`

An encoder was turned.

```js
korg.onEvent("encoder", (index, delta) => {
  if (index == 0) korg.led.TAP = delta > 0 ? 255 : 0;
});
```

- `index`: The number of the encoder.
- `delta`: The rotation, positive to the right, negative to the left.

0 VALUE, 1 SAMPLE/OSC, 2 CUTOFF, 3 MOD TYPE, 4 IFX TYPE.

### `pad`

A pad was pressed or released.

```js
korg.onEvent("pad", (index, down, velocity) => {
  if (index == 0 && down) korg.led.TAP = velocity * 2;
});
```

- `index`: The number of the pad.
- `down`: 1 when pressed, 0 when released.
- `velocity`: The velocity.

### `touch`

The touchpad was touched or the finger on it was moved.

```js
let startX = 0;
korg.onEvent("touch", (x, y, first) => {
  if (first) startX = x;
  korg.led.TAP = x > startX ? 255 : 0;
});
```

- `x`: The horizontal position of the touch, 0 to 1023.
- `y`: The vertical position of the touch, 0 to 1023.
- `first`: 1 at the first point of a touch, that is, where the finger lands, otherwise 0. From API 6.

`y` grows upwards. The key `korg.key.TOUCHPAD` only tells that a finger landed; the position comes with the `touch` after it.
Checked in the editor and the emulator, not on the device.

### `step`

The sequencer moved on one step (16th).

```js
korg.onEvent("step", (step) => {
  korg.led.TAP = step % 4 == 0 ? 255 : 0;
});
```

- `step`: The step of part 0, 0 to 63.

### `beat`

A quarter note has passed, on every fourth step; with BEAT 8 a half note.

```js
let beats = 0;
korg.onEvent("beat", () => { beats += 1; });
```

### `play`

The transport starts.

```js
korg.onEvent("play", () => { korg.led.TAP = 255; });
```

### `stop`

The transport stops.

```js
korg.onEvent("stop", () => { korg.led.TAP = 0; });
```

### `rec`

Recording starts.

```js
korg.onEvent("rec", () => { korg.led.TAP = 80; });
```

### `patternChange`

A different pattern was selected.

```js
let changes = 0;
korg.onEvent("patternChange", (index) => { changes += 1; });
```

- `index`: The number of the new pattern, 0 to 249.

The event follows the number selected with the dial. It therefore also comes when someone only browses, or goes back with EXIT, while
the playing pattern stays the same. What plays next is in `korg.nextPattern`.

### `partChange`

A different part was selected.

```js
korg.onEvent("partChange", (part) => {
  korg.led.TAP = part == 0 ? 255 : 0;
});
```

- `part`: The number of the new part.

### `mute`

A part was muted or unmuted.

```js
korg.onEvent("mute", (part, muted) => {
  if (part == 0) korg.led.TAP = muted ? 0 : 255;
});
```

- `part`: The number of the part.
- `muted`: 1 if the part is muted now, otherwise 0.

### `tempo`

The tempo has changed.

```js
korg.onEvent("tempo", (tenthsBpm) => {
  korg.led.TAP = tenthsBpm > 1400 ? 255 : 0;
});
```

- `tenthsBpm`: The new tempo in tenths of BPM.

It also comes when a pattern brings its own tempo or a plugin sets `korg.tempo`.

### `touchpadMode`

The touch pad mode has changed.

```js
korg.onEvent("touchpadMode", (mode) => {
  korg.led.TAP = mode == 2 ? 255 : 0;
});
```

- `mode`: The new mode, as `korg.touchpad.mode` reads it: 0 Gate Arp, 1 Touch Scale, 2 Master FX, 3 Gate Arp + Touch Scale, 4 MFX 2.

From API 27.

### `padMode`

The pad mode has changed.

```js
korg.onEvent("padMode", (mode) => {
  korg.led.TAP = mode == 4 ? 255 : 0;
});
```

- `mode`: The new mode, as `korg.pads.mode` reads it: 0 PART MUTE, 2 PART ERASE, 3 TRIGGER, 4 SEQUENCER, 5 KEYBOARD, 6 CHORD, 7 STEP JUMP, 9 PATTERN SET.

From API 29.

### `screen`

Another firmware screen is open.

```js
korg.onEvent("screen", (number) => {
  korg.led.TAP = number == 1 ? 0 : 255;
});
```

- `number`: The number of the new screen, as `korg.screen` reads it.

From API 29.

### `write`

A pattern is written to the bank (WRITE).

```js
let lastSaved = -1;
korg.onEvent("write", (pattern) => { lastSaved = pattern; });
```

- `pattern`: The pattern's place, 0 to 249.

From API 29.

It comes before the firmware writes, also with EXIT + WRITE and with `korg.pattern.write()`.

### `midiIn`

The firmware received a channel message over MIDI.

```js
korg.onEvent("midiIn", (status, data1, data2) => {
  if ((status & 0xF0) == 0x90 && data2 > 0) korg.led.TAP = data2 * 2;
});
```

- `status`: Status byte, 128 to 239: type and channel.
- `data1`: First data byte, 0 to 127.
- `data2`: Second data byte, 0 to 127 (0 for program and channel pressure).

From API 30.

Comes over DIN and USB, on every channel and before the MIDI RECEIVE FILTER. The firmware gets the message afterwards too, unless a plugin
holds its type with `korg.midi.hold`. Clock, SysEx and realtime messages do not come.

### `idle`

The stage of IDLE SAVE changed, also on waking.

```js
let awake = 1;
korg.onEvent("idle", (stage) => { awake = stage == 0; });
```

- `stage`: The new stage, as `korg.system.idle` reads it: 0 awake, 1 to 3 dimmed, 4 dark.

From API 37.

### `save`

The settings are being written, for example at power-off.

```js
let saves = 0;
korg.onEvent("save", () => { saves += 1; });
```

Comes with WRITE in GLOBAL PARAMETERS and at power-off. A plugin can show nothing here and write nothing to the card. Values that are meant to stay
are saved with `korg.store.save()` in another event.

### `menu`

A page that the plugin created with `korg.menu.add` was turned on the main dial.

```js
let speed = 4;
const page = korg.menu.add("Speed", 1, 16, speed);
korg.onEvent("menu", (id, value) => {
  if (id == page) speed = value;
});
```

- `id`: The number of the page, as `korg.menu.add` returned it.
- `value`: The new value of the page.

### `open`

Apps only: the user opened the app in the BLECH menu. From now on the display belongs to it.

```js
korg.app("Hello", "TOOLS");
korg.onEvent("open", () => { korg.display.text("Hello", 4, 2); });
```

### `close`

Apps only: EXIT closed the app, the display belongs to the firmware again.

```js
korg.app("Hello", "TOOLS");
korg.onEvent("open", () => { korg.ledHold(1); });
korg.onEvent("close", () => { korg.ledHold(0); });
```

A plugin that took the display with `korg.display.take()` gets `close` as well when EXIT takes it away.

<!-- /reference -->

## Related

- Time the plugin decides itself is under [Time and timers](timers.en.md).
- How to keep keys and pads from the firmware is under [Keys, knobs and pads](controls.en.md).
