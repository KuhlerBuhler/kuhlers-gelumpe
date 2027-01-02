# LEDs

[Deutsche Version](leds.md) | English version | [All pages](../plugins.en.md)

A plugin sets every LED of the Electribe to a brightness from 0 (off) to 255 (full): the keys, the encoders, the pads.
Here the TAP LED blinks on the beat:

```js
korg.onEvent("beat", () => { korg.led.TAP = 255; });
korg.onEvent("step", (step) => { if (step % 4 == 2) korg.led.TAP = 0; });
```

## Good to know

- **There are no LEDs in the body.** The firmware overwrites them at start. The earliest place is the event `ready`.
- **The firmware keeps setting its LEDs.** For an LED that belongs to the plugin all the time, set it again and again in `frame`, or
  take all LEDs with `korg.ledHold(1)`.
- **Up to 16 LEDs go out per frame,** and a frame lasts 40 ms. When a plugin sets more at once, the rest follows in the next frames.
  When it sets the same LED several times, the last value counts.
- **A pad has two LEDs.** `korg.led.PAD_1_RED` is the red one, `korg.led.PAD_1_BLUE` the blue one that shows the selected part.
  The red ones are two numbers apart: `korg.led.PAD_1_RED + 2` is `korg.led.PAD_2_RED`.

## Calls

<!-- reference -->

### `korg.led.TAP = 255`

Set the brightness of an LED, 0 to 255. By name: `korg.led.TAP = 255;`

```js
korg.onEvent("pad", (index, down, velocity) => {
  korg.led.TAP = down ? 255 : 0;
  korg.leds[korg.led.PAD_1_RED + index * 2] = velocity * 2;
});
```

- `i`: 0 to 87
- Value: 0 to 255

Set only. Allowed in every event, not in the body and not in `save`.

`korg.led.NAME` sets one particular LED, `korg.leds[i]` an LED whose number the plugin works out. On the right of the
equals sign and inside the brackets, `korg.led.NAME` is the number of the LED. The list is under
[All names](names.en.md).

### `korg.ledHold(on)`

1 stops the firmware from rewriting the panel LEDs, 0 gives them back.

```js
korg.app("Lights", "TOOLS");
korg.onEvent("open", () => { korg.ledHold(1); korg.led.PLAY = 255; });
korg.onEvent("close", () => { korg.ledHold(0); });
```

- `on`: 0 to 1

Allowed in every event, not in the body and not in `save`. From API 3.

With 1 the pads, keys and bottom LEDs stay the way the plugin sets them. With 0 the firmware sends every LED again. When no
plugin is running any more, the runtime gives the LEDs back on its own.

### `korg.read.led(index)`

Brightness the firmware last sent to LED index, 0 to 255. LEDs a plugin sets with `korg.led` do not count.

```js
korg.onEvent("beat", () => {
  korg.led.TAP = korg.read.led(korg.led.PLAY);
});
```

- `index`: 0 to 87

Returns a whole number. Allowed everywhere. From API 34.

Source: [measurement in the memory](../messungen/2026-10-14-led-zustand-ram.md) (German).

<!-- /reference -->

## Related

- Colour and brightness of the bottom LEDs and the pads are under [Settings and menu pages](settings.en.md).
- The light behind the display is under [Apps and the display](display.en.md).
