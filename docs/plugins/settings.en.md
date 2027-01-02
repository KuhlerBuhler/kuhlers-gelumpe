# Settings and menu pages

[Deutsche Version](settings.md) | English version | [All pages](../plugins.en.md)

A plugin can put a page of its own into the BLECH menu and read and change the settings of the Electribe. Here a page sets the speed of a
blinker:

```js
let speed = korg.store.get(0, 4);
const page = korg.menu.add("Blink Speed", 1, 16, speed);
korg.onEvent("menu", (id, value) => {
  if (id != page) return;
  speed = value;
  korg.store[0] = value;
  korg.store.save();
});
korg.onEvent("step", (step) => { korg.led.TAP = step % speed == 0 ? 255 : 0; });
```

On the device the page is with the plugin: BLECH, PLUGINS, open the plugin and page with EDIT. The big dial changes the value.

## Good to know

- **A value that is set works at once,** as with the dial in the menu. Only MFX 2 waits until the next power-on.
- **A value outside its range** is set to the nearest limit and counted in `korg.system.repairs`. If it is fixed in the code, the editor already
  reports it.
- **Put back what is meant to be temporary.** Remember the old value in `open` and set it in `close`.
- **When your firmware lacks a function,** setting it changes nothing, for example TUBE or KNOB LEDS.

## What stays after power-off

- **`korg.menu.blech`** stays when someone presses WRITE on a page of the BLECH menu or the plugin calls `korg.menu.blech.write()`. With AUTO SAVE,
  leaving the menu after a change is enough. `initPattern` is the exception: it always stays.
- **`korg.global`** is saved by the firmware at power-off and with WRITE in GLOBAL PARAMETERS. So a value a plugin sets stays, even when the
  plugin no longer runs.
- **A foreign plugin** starts only once you agree on the device with WRITE. That also allows it to change settings for good.

## Colours

The pages in the menu show colours as hue, saturation and brightness. Stored, and readable here, are red, green and blue with 0 to 15 each. When all
three are 0, the firmware's colours apply.

## Calls and values

<!-- reference -->

### `korg.menu.add(label, min, max, value)`

Adds a page to the BLECH menu and returns its number, -1 if all slots are taken. When the user turns it, the event menu arrives.

```js
let speed = 4;
const page = korg.menu.add("Speed", 1, 16, speed);
korg.onEvent("menu", (id, value) => {
  if (id == page) speed = value;
});
```

- `label`: text, at most 31 characters
- `min`: -1000000 to 1000000
- `max`: -1000000 to 1000000
- `value`: -1000000 to 1000000

Returns a whole number. Allowed only in the body and in `ready`. From API 4.

The name has at most 15 characters, all plugins together have 12 pages. The same name from the same plugin is the same page.

### `korg.menu.blech.write()`

Writes the settings of the menu BLECH to the card like WRITE on a page, a moment later and only while the main screen or BLECH is open. Without it the values stay in RAM.

```js
korg.app("Invert", "TOOLS");
korg.onEvent("open", () => {
  korg.menu.blech.customizations.display.invert = 1 - korg.menu.blech.customizations.display.invert;
  korg.menu.blech.write();
});
```

Allowed in every event, not in the body and not in `save`. From API 17.

It is written at the earliest 2 seconds after the last time. Call it sparingly, for instance when a value is meant to stay.

### `korg.menu.blech.customizations.display`

```js
let light = 15;
korg.app("Dark", "TOOLS");
korg.onEvent("open", () => {
  light = korg.menu.blech.customizations.display.intensity;
  korg.menu.blech.customizations.display.intensity = 0;
});
korg.onEvent("close", () => { korg.menu.blech.customizations.display.intensity = light; });
```

| Name | Meaning | Range | Setting | From API |
|---|---|---|---|---|
| `korg.menu.blech.customizations.display.intensity` | Brightness of the display light, 0 (off) to 15 (full), like the page INTENSITY; WRITE in the menu keeps it. | 0 to 15 | yes | 10 |
| `korg.menu.blech.customizations.display.red` | Red level of the display light, 0 to 15. All three at 0 is the stock white. The pages BACKLIGHT HUE, SAT and BRIGHT show the color as hue, saturation and brightness. | 0 to 15 | yes | 17 |
| `korg.menu.blech.customizations.display.green` | Green level of the display light, 0 to 15. All three at 0 is the stock white. The pages BACKLIGHT HUE, SAT and BRIGHT show the color as hue, saturation and brightness. | 0 to 15 | yes | 17 |
| `korg.menu.blech.customizations.display.blue` | Blue level of the display light, 0 to 15. All three at 0 is the stock white. The pages BACKLIGHT HUE, SAT and BRIGHT show the color as hue, saturation and brightness. | 0 to 15 | yes | 17 |
| `korg.menu.blech.customizations.display.invert` | Whether the display is inverted (1) or not (0), like the page DISPLAY INVERT. | 0 to 1 | yes | 17 |
| `korg.menu.blech.customizations.display.loadMeter` | LOAD METER: whether the processor's load shows on the main screen (1) or not (0). Acts at once. | 0 to 1 | yes | 37 |

### `korg.menu.blech.customizations.led`

```js
korg.onEvent("play", () => {
  korg.menu.blech.customizations.led.mode = 1;
  korg.menu.blech.customizations.led.red = 15;
});
```

| Name | Meaning | Range | Setting | From API |
|---|---|---|---|---|
| `korg.menu.blech.customizations.led.mode` | The bottom LEDs: 0 meter, 1 color, 2 off, like the page BOTTOM LEDS. | 0 to 2 | yes | 17 |
| `korg.menu.blech.customizations.led.red` | Red level of the bottom LEDs, 0 to 15. All three at 0 is the stock colors. The pages LED HUE, SAT and BRIGHT show the color as hue, saturation and brightness. | 0 to 15 | yes | 17 |
| `korg.menu.blech.customizations.led.green` | Green level of the bottom LEDs, 0 to 15. All three at 0 is the stock colors. The pages LED HUE, SAT and BRIGHT show the color as hue, saturation and brightness. | 0 to 15 | yes | 17 |
| `korg.menu.blech.customizations.led.blue` | Blue level of the bottom LEDs, 0 to 15. All three at 0 is the stock colors. The pages LED HUE, SAT and BRIGHT show the color as hue, saturation and brightness. | 0 to 15 | yes | 17 |
| `korg.menu.blech.customizations.led.meter.still` | Color of METER STILL, the meter at rest: 0 stock, 1 to 7 white, red, green, blue, yellow, cyan, pink, 8 rainbow, 9 off. | 0 to 9 | yes | 17 |
| `korg.menu.blech.customizations.led.meter.low` | Color of METER LOW: 0 stock, 1 to 7 white, red, green, blue, yellow, cyan, pink. | 0 to 7 | yes | 17 |
| `korg.menu.blech.customizations.led.meter.mid` | Color of METER MID: 0 stock, 1 to 7 white, red, green, blue, yellow, cyan, pink. | 0 to 7 | yes | 17 |
| `korg.menu.blech.customizations.led.meter.loud` | Color of METER LOUD: 0 stock, 1 to 7 white, red, green, blue, yellow, cyan, pink, 8 rainbow. | 0 to 8 | yes | 17 |
| `korg.menu.blech.customizations.led.knobLeds` | KNOB LEDS: 1 the LEDs behind the five knobs light as the firmware wants, 0 they stay dark. Acts at once. | 0 to 1 | yes | 36 |

### `korg.menu.blech.customizations.padColor`

```js
korg.onEvent("rec", () => { korg.menu.blech.customizations.padColor.part = 0; });
```

| Name | Meaning | Range | Setting | From API |
|---|---|---|---|---|
| `korg.menu.blech.customizations.padColor.part` | PAD COLOR, the color of the lit pads: 0 red, 1 blue, 2 pink. It is never the same as SELECT COLOR: a write that would make them equal swaps the two. | 0 to 2 | yes | 17 |
| `korg.menu.blech.customizations.padColor.select` | SELECT COLOR, the color of the selected pad: 0 red, 1 blue, 2 pink. It is never the same as PAD COLOR: a write that would make them equal swaps the two. | 0 to 2 | yes | 17 |
| `korg.menu.blech.customizations.padColor.overlap` | OVERLAP, the color of a pad that is lit and selected: 0 the color that is left, 1 red, 2 blue, 3 pink. | 0 to 3 | yes | 17 |

### `korg.menu.blech.customizations.powerSave`

```js
korg.onEvent("ready", () => { korg.menu.blech.customizations.powerSave.idleSave = 2; });
```

| Name | Meaning | Range | Setting | From API |
|---|---|---|---|---|
| `korg.menu.blech.customizations.powerSave.displayLight` | DISPLAY LIGHT in power save: 0 the firmware's own dim, 1 to 15 the light at that intensity. | 0 to 15 | yes | 17 |
| `korg.menu.blech.customizations.powerSave.ledDimming` | LED DIMMING in power save as a brightness stage, 0 to 5: 5 not dimmed, 1 darkest, 0 off. | 0 to 5 | yes | 17 |
| `korg.menu.blech.customizations.powerSave.idleSave` | IDLE SAVE: 0 off, 1 on (the light and the LEDs dim without a touch, on the adapter too), 2 battery only (the default). 0 wakes a dimmed device, so does 2 on the adapter; every write starts the time again. | 0 to 2 | yes | 37 |

Every time `idleSave` is set, the time until dimming and until power-off starts again. So do not set it on every beat.

### `korg.menu.blech.features`

```js
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.menu.blech.features.noteAssist = 1 - korg.menu.blech.features.noteAssist;
});
```

| Name | Meaning | Range | Setting | From API |
|---|---|---|---|---|
| `korg.menu.blech.features.mfx2` | MFX 2 on (1) or off (0). It takes effect at the next start, the page says so. | 0 to 1 | yes | 17 |
| `korg.menu.blech.features.patternConfirm` | PATTERN CONFIRM: whether a pattern change waits for a second press (1) or not (0). Acts at once. | 0 to 1 | yes | 17 |
| `korg.menu.blech.features.tapMotion` | TAP MOTION: 0 off, 1 on, 2 once. Acts at once. | 0 to 2 | yes | 17 |
| `korg.menu.blech.features.noteAssist` | NOTE ASSIST: whether the pads show the notes that fit (1) or not (0). Acts at once. | 0 to 1 | yes | 17 |
| `korg.menu.blech.features.lastPattern` | LAST PATTERN: whether the device opens the pattern selected last at power-on (1) or not (0). | 0 to 1 | yes | 17 |
| `korg.menu.blech.features.stereo1Pad` | STEREO 1 PAD: whether a stereo sample takes only its own pad (1) or not (0). | 0 to 1 | yes | 17 |
| `korg.menu.blech.features.initPattern` | SET INIT PATTERN: the pattern INITIALIZE PATTERN copies, 0 the firmware's template, 1 to 250 a pattern as the page counts it. | 0 to 250 | yes | 17 |
| `korg.menu.blech.features.glideChain` | GLIDE CHAIN: whether the tempo glides to the next pattern in the chain (1) or not (0). | 0 to 1 | yes | 37 |
| `korg.menu.blech.features.glideSwitch` | GLIDE SWITCH: whether the tempo glides to a pattern MENU confirmed (1) or not (0). | 0 to 1 | yes | 37 |
| `korg.menu.blech.features.tube` | TUBE: 1 the tube sound at the output is on (with TUBE DRIVE), 0 off. Without the tube curve in the firmware 0, a write then changes nothing. | 0 to 1 | yes | 41 |
| `korg.menu.blech.features.tubeDrive` | TUBE DRIVE: how hard the tube is driven, 1 to 7. Heard at once with TUBE on, else at the next switch on. | 1 to 7 | yes | 41 |
| `korg.menu.blech.features.tubeAsym` | TUBE ASYM: how unevenly the two halves of the wave are rounded, 0 to 7, more sounds warmer. Heard at once with TUBE on. | 0 to 7 | yes | 41 |

### `korg.global`

```js
let before = 0;
korg.app("Metronome", "TOOLS");
korg.onEvent("open", () => {
  before = korg.global.metronome;
  korg.global.metronome = 4;
});
korg.onEvent("close", () => { korg.global.metronome = before; });
```

| Name | Meaning | Range | Setting | From API |
|---|---|---|---|---|
| `korg.global.triggerMode` | TRIGGER MODE: 0 Normal, 1 Seq 1st, 2 Seq Play | 0 to 2 | yes | 20 |
| `korg.global.velocityCurve` | VELOCITY CURVE: 0 Heavy, 1 Normal, 2 Light, 3 Const96 | 0 to 3 | yes | 20 |
| `korg.global.clockMode` | CLOCK MODE: 0 Internal, 1 Auto, 2 External USB, 3 External MIDI, 4 External Sync | 0 to 4 | yes | 20 |
| `korg.global.midiChannel` | GLOBAL MIDI CH.: 0 to 15 for channel 1 to 16 | 0 to 15 | yes | 20 |
| `korg.global.receiveFilter` | MIDI RECEIVE FILTER: 0 Off, 1 Short, 2 Short + Program | 0 to 2 | yes | 20 |
| `korg.global.sendFilter` | MIDI SEND FILTER: 0 Off, 1 Short, 2 Short + Program | 0 to 2 | yes | 20 |
| `korg.global.syncPolarity` | SYNC POLARITY: 0 Hi, 1 Lo | 0 to 1 | yes | 20 |
| `korg.global.syncResolution` | SYNC UNIT: 0 1 Step, 1 2 Steps | 0 to 1 | yes | 20 |
| `korg.global.metronome` | METRONOME: 0 Off, 1 Rec 0, 2 Rec 1, 3 Rec 2, 4 On | 0 to 4 | yes | 20 |
| `korg.global.tempoLock` | TEMPO LOCK: 0 Off, 1 On | 0 to 1 | yes | 20 |
| `korg.global.knobMode` | KNOB MODE: 0 Jump, 1 Catch, 2 Value Scale | 0 to 2 | yes | 20 |
| `korg.global.touchScaleRange` | TOUCH SCALE RANGE: octaves, 0 plays the root note only | 0 to 4 | yes | 20 |
| `korg.global.lcdContrast` | LCD CONTRAST: 18 to 42, the display shows 1 to 25 | 18 to 42 | yes | 20 |
| `korg.global.audioInThru` | AUDIO IN THRU: 0 Off, 1 On | 0 to 1 | yes | 20 |
| `korg.global.batteryType` | BATTERY TYPE: 0 Ni-MH, 1 alkaline | 0 to 1 | yes | 20 |
| `korg.global.autoPowerOff` | AUTO POWER OFF: 0 Disable, 1 4 hours | 0 to 1 | yes | 20 |
| `korg.global.powerSave` | POWER SAVE MODE: 0 Disable, 1 Auto, 2 Enable | 0 to 2 | yes | 20 |
| `korg.global.patternChangeLock` | PTN. CHANGE LOCK: 0 Off, 1 On | 0 to 1 | yes | 20 |
| `korg.global.chainMode` | CHAIN MODE: 0 Off, 1 On | 0 to 1 | yes | 20 |

Setting calls the same function as the menu, the value works at once. Only `clockMode` is refused by the firmware, as in the menu, while the transport is in its state 6 to 9.
Measured in the emulator on Hacktribe, red and blue, not on the device ([measurement](../messungen/2026-11-05-plugin-api20-globals.md), German).

### `korg.system`

```js
korg.app("Battery", "TOOLS");
korg.onEvent("open", () => {
  if (korg.system.power == 1) korg.display.text("Mains", 4, 2);
  else korg.display.textNumber("Battery ", korg.system.battery, 4, 2);
});
```

| Name | Meaning | Range | Setting | From API |
|---|---|---|---|---|
| `korg.system.repairs` | How many values were outside their range since start and were clamped or reset. | 0 to 2147483647 | no | 10 |
| `korg.system.testMode` | Whether the test mode is on (1): display, light and every LED dark, Auto Power Off held. Switched over USB only. | 0 to 1 | no | 10 |
| `korg.system.device` | The device the plugin runs on: 0 Hacktribe, 1 red Sampler (Korg), 2 blue Synth (Korg). | 0 to 2 | no | 26 |
| `korg.system.version` | Version of the BLECHTRIBE set as a number, 1.5.0 is 10500; 0 when the set carries no version. | 0 to 999999 | no | 26 |
| `korg.system.limits.ifxTypes` | How many insert effects the firmware has, types 0 to count minus 1; an fx catalog raises it. | 0 to 255 | no | 26 |
| `korg.system.limits.mfxTypes` | How many master effects the firmware has, types 0 to count minus 1; an fx catalog raises it. | 0 to 255 | no | 26 |
| `korg.system.limits.samples` | How many sample slots a part can choose, 1000 on the red Sampler, 0 on the blue Synth. | 0 to 1000 | no | 26 |
| `korg.system.power` | Power source as shown top right on the display: 1 adapter, 0 battery. Read only. | 0 to 1 | no | 34 |
| `korg.system.battery` | Battery level as the symbol top right shows it: 4 full, 3, 2, 1 low, 0 empty. No meaning on the adapter. Read only. | 0 to 4 | no | 34 |
| `korg.system.powerSave` | 1 while the firmware dims the light and the LEDs for its power save, else 0. Read only. | 0 to 1 | no | 37 |
| `korg.system.idle` | Stage of IDLE SAVE: 0 awake, 1 to 3 dimmed (after 2, 3, 4 minutes), 4 dark (after 5 minutes). Read only. | 0 to 4 | no | 37 |

`powerSave` is always 0 on mains power. Low, as the symbol shows it, is `battery` 1. Only the computer switches the [test mode](../test-modus.md) (German), over USB, so that no plugin can keep the device
dark at every start. Measurements (German): [power source and battery](../messungen/2026-11-11-plugin-api34-system.md), [power saving](../messungen/2026-11-15-plugin-api37-energie.md).

### `korg.system.keepAwake()`

Starts the 4 hours of Auto Power Off again, as a key on the device does.

```js
korg.onEvent("midiIn", (status, data1, data2) => { korg.system.keepAwake(); });
```

Allowed in every event, not in the body and not in `save`. From API 10.

It also starts the time of IDLE SAVE again and wakes a dimmed device. Calls such as `korg.pressKey` and `korg.padDown` keep it awake as well.

<!-- /reference -->

## Related

- The pages on the device in full detail are under [The BLECH menu](blech-menu.en.md).
- Values of the pattern and the parts are under [Patterns, parts and transport](patterns.en.md).
