# Apps and the display

[Deutsche Version](display.md) | English version | [All pages](../plugins.en.md)

The display belongs to the firmware. The easiest way for a plugin to get it is as an [app](../glossary.en.md#app): it stands in the BLECH menu under GAMES or
TOOLS, MENU opens it, EXIT closes it.

```js
korg.app("Hello", "TOOLS");
korg.onEvent("open", () => {
  korg.display.clear();
  korg.display.text("Hello", 4, 2);
});
```

## Three ways to the display

1. **App:** the normal way for everything with a screen of its own. `korg.app` stands once at the top of the plugin.
2. **Window:** a background plugin shows something briefly, the window closes on its own. These are the `korg.display.popup` calls.
3. **Taking the display:** a plugin without an app takes the whole display with `korg.display.take()`. Use it sparingly: the display is
   taken until the plugin gives it back or someone presses EXIT.

Whoever draws without having the display is passed over. There is no error.

## Good to know

- **EXIT always closes.** No plugin can catch the key. The BLECH menu then stands on the entry of the app.
- **While an app is open the keys are its own.** The firmware sees only PLAY, STOP and REC, the app gets these three as well. Pads, knobs, encoders
  and touchpad keep playing normally. Both can be changed, see [Keys, knobs and pads](controls.en.md).
- **An app runs while closed too.** Its handlers react to keys when nobody can see it. Remember with `open` and `close` whether it is open if
  that gets in the way.
- **The picture stays.** Drawing goes on top of the picture that is there, `korg.display.clear()` tidies up.
- **The margin:** text keeps 4 pixels left and right and 2 at the top and bottom, like the firmware's menus. The first line is at `y = 2`, the
  last at `y = 55`. A playing field or picture may reach the edge.
- **When the firmware leaves the main screen,** the app closes as well.
- **Do not draw in the body:** there is no display there.

## Pictures as an array

`korg.display.bitmap` draws a picture from an array. One slot holds 8 pixels of a column, the lowest bit is on top. `width` slots side by side
are a strip 8 pixels high, the next strip follows below. This is a face of 8 by 8 pixels:

```js
const face = [0x3C, 0x42, 0xA5, 0x81, 0xA5, 0x99, 0x42, 0x3C];
korg.app("Smile", "TOOLS");
korg.onEvent("open", () => { korg.display.bitmap(face, 60, 28, 8); });
```

It has to be an array at the top of the plugin. `korg.file.picture` reads finished pictures from the card, see
[Store values and files](storage.en.md).

## Calls

<!-- reference -->

### `korg.app(name, group)`

Registers the plugin as an app in the BLECH menu and returns its number. Goes once at the very top of the code, name has at most 15 characters.

```js
korg.app("Hello", "TOOLS");
korg.onEvent("open", () => { korg.display.text("Hello", 4, 2); });
```

- `name`: text, at most 31 characters
- `group`: text, at most 31 characters

Returns a whole number. Allowed only in the body. From API 5.

`group` is `"GAMES"` or `"TOOLS"`, the name has 1 to 15 plain ASCII characters. The menu holds 16 apps. When every place is taken the
result is -1: the plugin runs and is in the plugin list but has no entry under GAMES or TOOLS.

### `korg.display.clear()`

Clears the display. Only the open app may draw, or a plugin that took the display with `korg.display.take`.

```js
korg.app("Beat", "TOOLS");
korg.onEvent("beat", () => {
  korg.display.clear();
  korg.display.number(korg.parts[0].step, 4, 2);
});
```

Allowed in every event, not in the body and not in `save`.

### `korg.display.text(text, x, y)`

Writes a text with its top left corner at x and y, at most 31 characters.

```js
korg.app("Hello", "TOOLS");
korg.onEvent("open", () => { korg.display.text("Hello", 4, 2); });
```

- `text`: text, at most 31 characters
- `x`: 0 to 127
- `y`: 0 to 63

Allowed in every event, not in the body and not in `save`.

A character is 5 pixels wide and 7 high, the next one starts 6 pixels further on. What reaches past the edge is cut off.

### `korg.display.number(value, x, y)`

Writes a number in decimal with its top left corner at x and y.

```js
korg.app("Tempo", "TOOLS");
korg.onEvent("open", () => { korg.display.number(korg.tempo / 10, 4, 2); });
```

- `value`: whole number
- `x`: 0 to 127
- `y`: 0 to 63

Allowed in every event, not in the body and not in `save`.

### `korg.display.textNumber(text, value, x, y)`

Writes a text and right behind it a number in decimal, with its top left corner at x and y. The text may have at most 31 characters.

```js
korg.app("Tempo", "TOOLS");
korg.onEvent("open", () => { korg.display.textNumber("BPM ", korg.tempo / 10, 4, 2); });
```

- `text`: text, at most 31 characters
- `value`: whole number
- `x`: 0 to 127
- `y`: 0 to 63

Allowed in every event, not in the body and not in `save`. From API 6.

### `korg.display.chars(array, x, y, count)`

Writes the low byte of each slot of the array as a character from x and y, at most count (up to 31) characters, up to the end of the array or a 0.

```js
const name = new Array(16);
korg.app("Name", "TOOLS");
korg.onEvent("open", () => {
  korg.read.patternName(name, -1);
  korg.display.chars(name, 4, 2, 16);
});
```

- `array`: a global array
- `x`: 0 to 127
- `y`: 0 to 63
- `count`: 0 to 31

Allowed in every event, not in the body and not in `save`. From API 29.

It shows texts the plugin reads, such as the name of a pattern or a sample.

### `korg.display.pixel(x, y, on)`

Sets or clears a pixel: on 1 sets it, on 0 clears it.

```js
korg.app("Scope", "TOOLS");
let x = 0;
korg.onEvent("frame", () => {
  korg.display.pixel(x, 63 - korg.audio.level(0) / 4, 1);
  x = (x + 1) % 128;
});
```

- `x`: 0 to 127
- `y`: 0 to 63
- `on`: 0 to 1

Allowed in every event, not in the body and not in `save`.

### `korg.display.rect(x, y, width, height)`

Draws a filled rectangle, top left at x and y.

```js
korg.app("Meter", "TOOLS");
korg.onEvent("frame", () => {
  korg.display.clear();
  korg.display.rect(4, 20, 1 + korg.audio.level(0) / 3, 10);
});
```

- `x`: 0 to 127
- `y`: 0 to 63
- `width`: 1 to 128
- `height`: 1 to 64

Allowed in every event, not in the body and not in `save`.

### `korg.display.clearRect(x, y, width, height)`

Clears a rectangle, top left at x and y.

```js
korg.app("Meter", "TOOLS");
korg.onEvent("frame", () => {
  korg.display.clearRect(4, 20, 86, 10);
  korg.display.rect(4, 20, 1 + korg.audio.level(0) / 3, 10);
});
```

- `x`: 0 to 127
- `y`: 0 to 63
- `width`: 1 to 128
- `height`: 1 to 64

Allowed in every event, not in the body and not in `save`.

### `korg.display.bitmap(array, x, y, width)`

Draws an image from an array, top left at x and y. One slot holds the 8 pixels of a column, lowest bit on top; width slots make a strip. Set pixels only.

```js
const face = [0x3C, 0x42, 0xA5, 0x81, 0xA5, 0x99, 0x42, 0x3C];
korg.app("Smile", "TOOLS");
korg.onEvent("open", () => { korg.display.bitmap(face, 10, 5, 8); });
```

- `array`: a global array
- `x`: -128 to 127
- `y`: -64 to 63
- `width`: 1 to 128

Allowed in every event, not in the body and not in `save`. From API 6.

When the array is longer than `width`, the next strip follows below the first, each 8 pixels high. Nothing is cleared, for that call
`korg.display.clearRect` first. A call costs 15 units and 3 for each slot of the array, see [Limits](language.en.md#limits).

### `korg.display.take()`

Takes the display for a plugin that is not an app. Returns 1 if it worked, otherwise 0. EXIT releases it again.

```js
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.PLAY && korg.display.take()) korg.display.text("PLAY", 4, 2);
});
korg.onEvent("buttonRelease", (key) => {
  if (key == korg.key.PLAY) korg.display.release();
});
```

Returns a whole number. Allowed in every event, not in the body and not in `save`. From API 5.

It works only on the main screen and while nobody else has the display. An app does not call it, it gets the display when it opens. A key that
is held at that moment stays with the firmware, its release arrives there (measured in the emulator on Hacktribe, red and blue).

### `korg.display.release()`

Gives the display taken with `korg.display.take` back to the firmware.

```js
korg.onEvent("beat", () => {
  if (korg.display.take()) korg.display.text("BEAT", 4, 2);
  korg.after(200, () => { korg.display.release(); });
});
```

Allowed in every event, not in the body and not in `save`. From API 5.

`korg.passKeys` and `korg.padHold` stay the way they are. EXIT, in contrast, resets both.

### `korg.display.popup.begin()`

Begins a popup for a background plugin. Drawing uses absolute display coordinates and is clipped to the popup.

```js
korg.onEvent("tempo", (tenthsBpm) => {
  korg.display.popup.begin();
  korg.display.textNumber("Tempo ", tenthsBpm / 10, 6, 26);
  korg.display.popup.show();
});
```

Allowed in every event, not in the body and not in `save`. From API 40.

Only for plugins without an app. The area x 2 to 125 and y 14 to 47 is visible, anything outside is dropped.

### `korg.display.popup.timeout(ms)`

Sets this popup's lifetime in milliseconds (default 2000; 0 disables the timer).

```js
korg.onEvent("stop", () => {
  korg.display.popup.begin();
  korg.display.popup.timeout(5000);
  korg.display.text("Stopped", 6, 26);
  korg.display.popup.show();
});
```

- `ms`: 0 to 86400000

Allowed in every event, not in the body and not in `save`. From API 40.

### `korg.display.popup.show()`

Shows the prepared popup, replacing any firmware or plugin popup. EXIT closes it.

```js
korg.onEvent("rec", () => {
  korg.display.popup.begin();
  korg.display.text("Recording", 6, 26);
  korg.display.popup.show();
});
```

Allowed in every event, not in the body and not in `save`. From API 40.

There is only ever one window: a new one replaces the old one, whether it came from the firmware or another plugin.

### `korg.display.popups = 0`

1 if this plugin's writes open the parameter window as a knob does, 0 if it stays shut.

```js
korg.onEvent("ready", () => { korg.display.popups = 0; });
korg.onEvent("step", (step) => { korg.parts[korg.selectedPart % 16].cutoff = step * 2; });
```

- Value: 0 to 1

Reading: allowed everywhere. Setting: allowed in every event, not in the body and not in `save`. From API 24.

It covers the parameter window when part values are set and the write window of `korg.pattern.write()`, and only the calls of this plugin.
`korg.knob` still opens the window because it plays the knob itself.

### `korg.backlight(red, green, blue)`

Switches the three colors of the display light on (1) or off (0).

```js
korg.onEvent("play", () => { korg.backlight(1, 0, 0); });
korg.onEvent("stop", () => { korg.backlight(1, 1, 1); });
```

- `red`: 0 to 1
- `green`: 0 to 1
- `blue`: 0 to 1

Allowed in every event, not in the body and not in `save`. From API 3.

The firmware keeps overwriting the colour while it dims on battery with POWER SAVE MODE Auto, or when a mixed colour is set in the menu. A lasting colour is set
through [the settings](settings.en.md).

<!-- /reference -->

## Related

- Colour and brightness of the display are under [Settings and menu pages](settings.en.md).
- How picture and window sit in the firmware is in the [technology of the plugins](../hintergrund/plugin-technik.md#display-fenster-und-touchpad) (German).
