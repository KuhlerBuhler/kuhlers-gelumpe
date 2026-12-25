# Plugins for the Electribe

[Deutsche Version](plugins.md) | English version | [Français](plugins.fr.md)

A plugin gives the Electribe a new function, such as a running light, a game on the display or a menu page of its own. You write it
in a subset of JavaScript, put it on the device with the SD card or over USB, and it runs there on its own when the device is
switched on. When a plugin makes an error, the Electribe switches it off, shows a message in the BLECH menu and keeps running.

## Your first plugin

1. In the app, open **Plugins** on the left and then **Editor**, create a **New plugin**, give it a name and choose **App in TOOLS**.
2. Replace the text in the editor with this:

```js
korg.app("Hello", "TOOLS");
let count = 0;

function draw() {
  korg.display.clear();
  korg.display.text("Hello!", 4, 8);
  korg.display.textNumber("Pads: ", count, 4, 24);
}

korg.onEvent("open", draw);
korg.onEvent("pad", (index, down) => {
  if (down) { count += 1; draw(); }
});
```

3. Press **Preview**. The drawn Electribe shows the text, and every click on a pad counts up by one.
4. Press **Test run** in the preview. It plays the plugin through once and names lines that did not run, here the
   one with the pads. After that the plugin can be saved, the app asks once because of that line.
5. Connect the Electribe over USB and press **To device**. When the SD card is in the computer instead, the button is called
   **To card**.
6. On the device press MENU, go to BLECH and there to PLUGINS, open the plugin with MENU and switch it on with the big wheel on the page
   ACTIVE. "Hello" is then in the BLECH menu under TOOLS. MENU opens it, EXIT closes it.

What happens in the text:

- `korg.app` at the top turns the plugin into an [app](glossary.en.md#app): a plugin with a screen of its own.
- `korg.onEvent` says when something happens: `open` when it is opened, `pad` whenever a pad is hit or released.
- `korg.display` draws. The point 0, 0 is the top left corner, the display has 128 by 64 points.

A plugin without `korg.app` runs in the background and needs no menu step.

## Recipes

### An LED blinks on the beat

The TAP LED goes on at every beat and off two steps later.

```js
korg.onEvent("beat", () => { korg.led.TAP = 255; });
korg.onEvent("step", (step) => { if (step % 4 == 2) korg.led.TAP = 0; });
```

More under [LEDs](plugins/leds.en.md).

### A key gets a new job

TAP mutes part 1 and unmutes it again. `korg.keyHold` keeps the key from the firmware meanwhile.

```js
korg.onEvent("ready", () => { korg.keyHold(korg.key.TAP, 1); });
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.parts[0].muted = korg.parts[0].muted ? 0 : 1;
});
```

More under [Keys, knobs and pads](plugins/controls.en.md).

### The display shows a value

An app shows the tempo of the Electribe.

```js
korg.app("Tempo", "TOOLS");
korg.onEvent("frame", () => {
  korg.display.clear();
  korg.display.textNumber("BPM ", korg.tempo / 10, 40, 28);
});
```

More under [Apps and the display](plugins/display.en.md).

### A pattern gets notes

TAP puts a note on every fourth step of the selected part.

```js
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP || korg.selectedPart > 15) return;
  for (let step = 0; step < 16; step += 4) korg.seq.setStep(korg.selectedPart, step, 60, 100);
});
```

More under [Steps and motion](plugins/steps.en.md).

## All pages

<!-- pages -->

**Getting started**

- [Language and structure](plugins/language.en.md): What a plugin may contain, its limits and what happens on an error.

**Look up**

- [Events](plugins/events.en.md): When a plugin acts: keys, knobs, pads, beat, pattern, MIDI.
- [Time and timers](plugins/timers.en.md): Do something later or again and again.
- [Apps and the display](plugins/display.en.md): Register an app, draw text and pictures, popups, display light.
- [LEDs](plugins/leds.en.md): Set LEDs, read them and keep them for the plugin.
- [Keys, knobs and pads](plugins/controls.en.md): Read inputs, keep them from the firmware and trigger them yourself.
- [All names](plugins/names.en.md): Keys, LEDs and knobs with name and number.
- [Patterns, parts and transport](plugins/patterns.en.md): Tempo, play and stop, choose pattern and part, read and set sound values.
- [Steps and motion](plugins/steps.en.md): Read and write notes in the pattern, edit motion lanes.
- [MIDI](plugins/midi.en.md): Send and receive notes, CC and program change.
- [Level, spectrum and samples](plugins/audio.en.md): Measure the sound and read sample data.
- [Store values and files](plugins/storage.en.md): Keep values, data files and pictures on the card.
- [Settings and menu pages](plugins/settings.en.md): Global menu, BLECH settings and your own menu pages.
- [What a plugin reaches](plugins/coverage.en.md): Every part of the Electribe with the call that reads or sets it.
- [Old plugins](plugins/old-calls.en.md): Older ways of writing and what stands for them today.

**On the device**

- [The BLECH menu](plugins/blech-menu.en.md): Switch plugins on at the device and all pages of the menu.
- [Card and file format](plugins/card.en.md): Folders and files on the SD card.

**More**

- [The editor](plugins/editor.en.md): Write, preview, probe and export.
- [The plugins in the catalog](plugins/examples.en.md): Use and technique of the finished plugins.
- [Test status](plugins/status.en.md): What is checked in the emulator and what on the device.

<!-- /pages -->
