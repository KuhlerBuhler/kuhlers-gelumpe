# Time and timers

[Deutsche Version](timers.md) | English version | [All pages](../plugins.en.md)

A plugin cannot wait, that would stop the device. Instead it hands over a function that runs later:

```js
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  korg.led.TAP = 255;
  korg.after(1000, () => { korg.led.TAP = 0; });
});
```

## Good to know

- **The function** is an arrow without values or the name of a function without values. It sees only the variables at the top, not those of
  the place where the timer was set.
- **Every plugin has 8 timers.** When all are taken the result is -1 and nothing happens. A one-off timer gives its place back once it has run.
- **A timer comes at most 40 ms late,** never early: the runtime checks it at the start of every frame.
- **For a steady beat use `korg.every`.** Setting `korg.after` again inside the function drifts by up to 40 ms each round.
- **Timers run while an app is closed too.** They can be set everywhere except in `save`, also in the body.

Measured in the emulator ([measurement](../messungen/2026-10-29-plugin-timer.md), German), not checked on the device.

## Calls

<!-- reference -->

### `korg.after(ms, callback)`

Calls the function once, as soon as ms milliseconds have passed (on the grid of the frames, at most 40 ms later). Returns the number of the timer, -1 if all 8 slots are taken.

```js
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  korg.led.TAP = 255;
  korg.after(1000, () => { korg.led.TAP = 0; });
});
```

- `ms`: 0 to 86400000
- `callback`: 0 to 255

Returns a whole number. Allowed everywhere except in `save`. From API 11.

### `korg.every(ms, callback)`

Calls the function every ms milliseconds until `korg.cancel` stops it. Returns the number of the timer, -1 if all 8 slots are taken.

```js
let on = 0;
function blink() {
  on = 1 - on;
  korg.led.TAP = on * 255;
}
korg.onEvent("ready", () => { korg.every(500, blink); });
```

- `ms`: 1 to 86400000
- `callback`: 0 to 255

Returns a whole number. Allowed everywhere except in `save`. From API 11.

The spacing stays fixed: a call that runs one frame late does not move the next one.

### `korg.afterSteps(steps, callback)`

Calls the function once when the sequencer is steps steps (16ths) further; stands still on STOP and follows the tempo. Returns the number of the timer, -1 if all 8 slots are taken.

```js
korg.onEvent("play", () => {
  korg.afterSteps(16, () => { korg.parts[0].muted = 1; });
});
```

- `steps`: 1 to 65535
- `callback`: 0 to 255

Returns a whole number. Allowed everywhere except in `save`. From API 11.

At STOP the counter stands still, at PLAY it counts on. The function runs in the same frame as the event `step`, right after it.

### `korg.cancel(timer)`

Stops the timer with this number. A number whose timer already ran, and -1, do nothing.

```js
let timer = -1;
korg.onEvent("play", () => { timer = korg.afterSteps(16, () => { korg.parts[0].muted = 1; }); });
korg.onEvent("stop", () => { korg.cancel(timer); });
```

- `timer`: -1 to 255

Allowed everywhere except in `save`. From API 11.

### `korg.millis()`

Returns the milliseconds since the first call.

```js
let last = 0;
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  const now = korg.millis();
  if (now - last < 300) korg.led.TAP = 255;
  last = now;
});
```

Returns a whole number. Allowed everywhere.

<!-- /reference -->

## Related

- The events `step` and `beat` follow the music too, see [Events](events.en.md).
