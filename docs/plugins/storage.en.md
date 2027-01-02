# Store values and files

[Deutsche Version](storage.md) | English version | [All pages](../plugins.en.md)

Every plugin has 16 places for numbers that survive switching off. This counter goes on after power-on:

```js
korg.app("Counter", "TOOLS");
korg.onEvent("open", () => { korg.display.number(korg.store[0], 4, 2); });
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  korg.store[0] += 1;
  korg.store.save();
});
```

## Good to know

- **Only what `korg.store.save()` asks for goes to the card.** Nothing is saved on its own at power-off.
- **Stored values are already there in the body.** `let speed = korg.store.get(0, 4);` takes 4 when nothing was ever stored there.
- **It is written at the earliest 2 seconds after the last time,** and only on the main screen and in the BLECH menu. Further calls before that
  stay one request.
- **Without a card** the value is lost at power-off. The plugin gets no message.
- **The values belong to the name of the plugin.** A new name starts empty.
- **In the editor** the values last until the page is loaded again.

## Files of your own

For more than 16 numbers every plugin has 16 files of 32768 bytes each. `korg.file.read` and `korg.file.write` work with arrays, one byte per slot,
the files are called 0 to 15. The runtime keeps only one file in memory: when you change the file, -1 comes back until the previous one is on the
card.

## Pictures from the card

- **`korg.file.count`, `korg.file.name`, `korg.file.picture`** read start images and loading animations from `KORG/blechtribe/Media/`. `kind` 0 is
  start images (`.bmp`), 1 loading animations (`.blla`). Call `count` first, it reads the folder and counts at most 64 files. `name` and
  `picture` work with that list.
- **`korg.file.frame`** reads pictures from `GIF00.E2G` to `GIF99.E2G` in `KORG/blechtribe/Gif/`.
- **Both fill an array of 1024 slots** that `korg.display.bitmap(array, 0, 0, 128)` draws as a whole display.
- **They work only on the main screen,** so in an open app too. Otherwise -1 comes back.

## Calls

<!-- reference -->

### `korg.store[0] = 5`

The stored value of slot 0 to 15, 0 if nothing is stored there yet. It goes to the card with `korg.store.save()`.

```js
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  korg.store[0] += 1;
  korg.store.save();
});
```

- `i`: 0 to 15
- Value: whole number

Reading: allowed everywhere. Setting: allowed everywhere. From API 2.

### `korg.store.get(slot, fallback)`

Reads the stored value from one of this plugin's 16 slots, or fallback if none was ever stored there.

```js
let speed = korg.store.get(0, 4);
```

- `slot`: 0 to 15
- `fallback`: whole number

Returns a whole number. Allowed everywhere. From API 2.

Use it instead of `korg.store[0]` when the first start needs a value other than 0.

### `korg.store.save()`

Schedules saving the set values to the card.

```js
let speed = korg.store.get(0, 4);
const page = korg.menu.add("Speed", 1, 16, speed);
korg.onEvent("menu", (id, value) => {
  if (id != page) return;
  speed = value;
  korg.store[0] = value;
  korg.store.save();
});
```

Allowed in every event, not in the body and not in `save`. From API 2.

### `korg.file.write(array, offset, file)`

Writes the low byte of each slot into the plugin's data file file (0 to 15) from offset (at most 32768 bytes). The card gets it on the main screen. Returns the bytes taken, -1 when not possible now.

```js
const notes = [48, 52, 55, 60];
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.file.write(notes, 0, 0);
});
```

- `array`: a global array
- `offset`: 0 to 32767
- `file`: 0 to 15

Returns a whole number. Allowed in every event, not in the body and not in `save`. From API 39.

A gap behind the old end reads as 0. It is written at the earliest 2 seconds after the last write to the card.

### `korg.file.read(array, offset, file)`

Reads the plugin's data file file (0 to 15) on the card from offset into the array, one byte per slot. Returns the bytes read, -1 when the card cannot be read now.

```js
const notes = new Array(4);
korg.onEvent("ready", () => {
  if (korg.file.read(notes, 0, 0) == 4) korg.led.TAP = 255;
});
```

- `array`: a global array
- `offset`: 0 to 32767
- `file`: 0 to 15

Returns a whole number. Allowed in every event, not in the body and not in `save`. From API 39.

0 means the file does not exist. -1 comes outside the main screen and the BLECH menu, without a readable card and while a file is still waiting to be
written. Source: [measurement](../messungen/2026-11-17-plugin-daten-heap.md) (German).

### `korg.file.count(kind)`

Reads KORG/blechtribe/Media/ anew and returns how many files of kind it holds (0 .bmp, 1 .blla), at most 64; -1 when the card cannot be read now.

```js
korg.app("Pictures", "TOOLS");
korg.onEvent("open", () => {
  korg.display.number(korg.file.count(0), 4, 2);
});
```

- `kind`: 0 to 1

Returns a whole number. Allowed in every event, not in the body and not in `save`. From API 38.

### `korg.file.name(array, kind, index)`

Writes the name of file index from the list of `korg.file.count(kind)` into the array without its ending, then a 0. Returns its length (up to 17), 0 past the last file.

```js
const name = new Array(18);
korg.app("Pictures", "TOOLS");
korg.onEvent("open", () => {
  if (korg.file.count(0) > 0 && korg.file.name(name, 0, 0) > 0) korg.display.chars(name, 4, 2, 17);
});
```

- `array`: a global array
- `kind`: 0 to 1
- `index`: 0 to 63

Returns a whole number. Allowed in every event, not in the body and not in `save`. From API 38.

A longer name is cut to 15 characters and "..".

### `korg.file.picture(array, kind, index, frame)`

Reads picture frame of file index from the list of `korg.file.count(kind)` into the array (1024 slots). Returns the pictures in the file, 0 past the last, -1 when missing or broken.

```js
const picture = new Array(1024);
korg.app("Pictures", "TOOLS");
korg.onEvent("open", () => {
  if (korg.file.count(0) > 0 && korg.file.picture(picture, 0, 0, 0) > 0) korg.display.bitmap(picture, 0, 0, 128);
});
```

- `array`: a global array
- `kind`: 0 to 1
- `index`: 0 to 63
- `frame`: 0 to 65535

Returns a whole number. Allowed in every event, not in the body and not in `save`. From API 38.

A `.bmp` has one picture, a `.blla` first the progress pictures, then the loop. With DISPLAY INVERT every bit comes flipped, so the picture looks as it does at the start
(measured in the emulator, [measurement](../messungen/2026-11-16-media-polaritaet.md), German).

### `korg.file.frame(array, file, index)`

Reads image index of the file GIFnn.E2G (nn = file) from the card into the array, one byte per slot. Returns the duration in ms, 0 after the last image, -1 without a file.

```js
const picture = new Array(1024);
let index = 0;
korg.app("Gif", "TOOLS");
korg.onEvent("open", () => { index = 0; });
korg.onEvent("frame", () => {
  if (korg.file.frame(picture, 0, index) <= 0) { index = 0; return; }
  korg.display.clear();
  korg.display.bitmap(picture, 0, 0, 128);
  index += 1;
});
```

- `array`: a global array
- `file`: 0 to 99
- `index`: 0 to 65535

Returns a whole number. Allowed in every event, not in the body and not in `save`. From API 7.

The file is under `KORG/blechtribe/Gif/`, the [editor](editor.en.md) makes it from a GIF. The array needs 1024 slots.

<!-- /reference -->

## Related

- Where the files are and how they are built is under [Card and file format](card.en.md).
- A value set on the device is a menu page: [Settings and menu pages](settings.en.md).
