# Plugins for the Electribe

[Deutsche Version](plugins.md) | English version | [Français](plugins.fr.md)

This page is the English edition of [plugins.md](plugins.md). The German page is the
reference: it carries every measurement detail. This one keeps the facts a user needs and links to the
German page where a detail only matters to developers. The editor itself is in German, so its button
and menu labels appear here in German with a translation.

A plugin gives the Electribe a new function, such as a running light, a game on the display or a menu
page of your own. You put it on the device through the SD card, much like a plugin in music software. If
you want, you write your own: the plugin code is a subset of JavaScript.

The editor compiles a plugin into a block of [bytecode](glossary.en.md#bytecode) that a small [VM](glossary.en.md#vm) in the firmware runs. An error
switches the plugin off and shows a message in the BLECH menu. The Electribe keeps running.

All plugins are loaded at start and run at once: a plugin that only sets LEDs or remaps keys needs no
menu step. The **display** belongs to the device. A plugin with a screen of its own is an [**app**](glossary.en.md#app): it
appears in the BLECH menu under GAMES or TOOLS, ENTER opens it and EXIT always closes it and goes back to its entry in
the BLECH menu, where ENTER opens it again. If you really
want to draw on the display directly, take it with `korg.display.take()` and give it back with EXIT.
Loading a plugin never draws anything (section "Apps and the display").

The page has five parts: the language reference (structure, apps and display, language, events,
functions, limits), the card with its file format, the BLECH menu on the device, the Plugins page in the
editor, and the status section. What the language reference says holds for the language and its checks in
the browser and in the [emulator](glossary.en.md#emulator). On the device the BLECH menu and the plugins of the card run; what
exactly is tested there is in "Status".

## Language reference

### Structure

The statements at the very top are the body of the plugin. It runs once at start: create variables, set
values, register handlers. After that only the handlers run, each when its event happens.

```js
korg.app("Zaehler", "TOOLS");
let count = 0;

function show() {
  korg.display.clear();
  korg.display.number(count, 0, 16);
}

korg.onEvent("open", () => show());
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) { count += 1; show(); }
});
```

`korg.onEvent("event", handler)` is allowed only at the top, one handler per event and plugin. The
handler is an arrow function or the name of a function. It may take fewer values than the event
delivers. Handlers become active once the body has run to its end without an error.

### Apps and the display

The display belongs to the firmware. A plugin draws into it only when it owns the display, which can
happen in two ways. Both end with EXIT: the firmware handles EXIT in its [input filter](glossary.en.md#eingangsfilter) before a plugin
sees the key, so a plugin can neither catch nor swallow EXIT. A plugin that does not own the display and
draws anyway is ignored: the calls do nothing and report nothing. Loading or importing a plugin never
takes the display.

**Way 1, the app in the menu (the normal case).** The plugin registers itself at the very top of its code
with `korg.app("Name", "Group")`. The name has 1 to 15 characters (ASCII), the group is `"GAMES"` or
`"TOOLS"`, and the registration stands once, not inside a function. The plugin runs from start, the app
too: its handlers for keys, pads, tempo and everything else always run, only `frame` arrives while the
app is open. In the BLECH menu the app is listed under GAMES or TOOLS. ENTER (the MENU key) opens it: the
display is cleared, the firmware shows its main screen, the app gets `open` and from then on `frame` and
the display. While it is open it owns the keys: the firmware does not see them (encoders, knobs, pads and
touchpad stay with the firmware, so playing goes on). One exception: **PLAY, STOP and REC** also reach the
firmware while the app is open (the sequencer starts and stops), and the app gets `buttonPress` and
`buttonRelease` for them as well. All other keys, the Part keys included, change nothing in the firmware.
EXIT closes the app, it gets `close`, and the display is the firmware's again. If the firmware leaves the
main screen for another reason, the app closes in the same way.

```js
// Snake as an app: opens in the menu under GAMES, starts over each time it is opened.
korg.app("Snake", "GAMES");
// ... game state and functions as in the example plugin Snake ...
korg.onEvent("open", () => { reset(); frames = 0; draw(); });
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.PART_LEFT) dir = (dir + 3) % 4;
  if (key == korg.key.PART_RIGHT) dir = (dir + 1) % 4;
});
korg.onEvent("frame", () => { frames += 1; if (frames >= 3) { frames = 0; step(); } draw(); });
```

**Way 2, taking the display (use sparingly).** A plugin that is not an app can call
`korg.display.take()` in an event, as long as the firmware shows its main screen and nobody owns the
display. The function returns 1 on success, otherwise 0. Then the plugin draws until it calls
`korg.display.release()` or the user presses EXIT (the plugin then gets `close`). An app does not take the
display, it is opened from the menu. Not in the body: there is no display there.
A key held when `korg.display.take()` succeeds stays with the firmware: its release reaches the firmware
while the plugin owns the display, so SHIFT or PART MUTE held across a take does not stay stuck (measured in
the emulator on [Hacktribe](glossary.en.md#hacktribe), red and blue, `take_lets_key_releases_reach_the_firmware`). Unlike EXIT,
`korg.display.release()` does not put `korg.passKeys` and `korg.padHold` back to their defaults.

```js
// A note on the display while PLAY is held.
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.PLAY && korg.display.take()) korg.display.text("PLAY aktiv", 0, 0);
});
korg.onEvent("buttonRelease", (key) => {
  if (key == korg.key.PLAY) korg.display.release();
});
```

**Margin.** Text and hints keep away from the edge of the display, as the firmware's menus do: 4 pixels left and right,
2 pixels top and bottom (a line of text at the top at `y = 2`, at the bottom at `y = 55`, right-aligned it ends at `x = 123`).
A playing field or a picture may go up to the edge. The plugins in the catalog keep to this.

Use way 2 only when a menu entry does not fit: the display is then taken until someone presses EXIT, and
the keys belong to the plugin as long as it owns the display. A plugin that only needs LEDs or keys never
takes the display.

### Language

- **Values:** whole 32-bit numbers (`-2147483648` to `2147483647`, hex up to `0xFFFFFFFF`) and short text.
  `true` is 1, `false` is 0.
- **Text:** only a literal in quotes (ASCII and ä, ö, ü, at most 31 characters) or a variable that holds one. You can
  compare with `==` and `!=` and pass it to `korg.*`, nothing more: no joining, no splitting. Numbers are
  shown with `korg.display.number`.
- **Variables:** `let` and `const`. A `const` with a fixed value is a constant and takes no space. Every
  variable has a fixed slot (4 bytes) in the plugin's variable area. The area is as large as the plugin
  declares variables and arrays, so a plugin without arrays needs little. The block format allows up to
  65536 slots per plugin. On the device, blocks, variables and plugin entries share 128 KiB, see
  "Limits".
- **Arrays:** `const a = new Array(16);` or `const a = [1, 2, 3];`, only at the top, a fixed 1 to 65535
  slots, numbers. `a[i]`, `a[i] = x`, `a[i] += x`, `a.length`. An index outside the array ends the plugin
  with an error.
  An array literal with only values from 0 to 255 (a picture for `korg.display.bitmap`, say) is stored as
  bytes in the block and costs no code; otherwise the code stores every value except 0 one by one.
- **Arithmetic:** `+ - * / %`, `& | ^ << >> ~`, comparisons `== != === !== < <= > >=`, `&& || !`, `? :`.
  Everything computes in 32 bits and wraps around. `/` divides whole numbers and truncates toward zero
  (unlike JavaScript), `%` takes the sign of the dividend, a shift count uses its lower 5 bits, `>>` keeps
  the sign. `&&` and `||` return one of the two values, as in JavaScript.
- **Statements:** assignment (`= += -= *= /= %= &= |= ^= <<= >>=`), `++` and `--` as a statement of their
  own, `if` / `else`, `while`, `for`, `break`, `continue`, `return`, blocks. Every statement ends with `;`.
- **Functions:** `function name(a, b) { ... }` at the top, with numbers as arguments and result (`return;`
  or the end gives 0). A function sees the variables at the top and its own, nothing else: there are no
  closures. A function must not call itself, not even through others (recursion), because every variable
  has a fixed slot.
- **Not included:** fractions, objects of your own (the Electribe itself comes as objects, see
  "The Electribe as objects"), `var`, `switch`, `do`, exceptions, template strings, `null`,
  assignment inside an expression.

A compile error names line and column and says what to do. The wording is German for now.

### Events

| Event | Values | When |
|---|---|---|
| `ready` | | once, in the first frame after start |
| `frame` | | 25 times a second; an app gets it only while it is open |
| `buttonPress`, `buttonRelease` | `key` | key pressed, released; compare `key` with a name such as `korg.key.TAP`, see "Names for keys and LEDs" |
| `knob` | `index`, `value` | knob moved (raw value 0 to 255) |
| `encoder` | `index`, `delta` | encoder turned |
| `pad` | `index`, `down`, `velocity` | pad pressed or released |
| `touch` | `x`, `y`, `first` | touchpad touched, or the finger on it moved. `x` and `y` are the values of the panel message (0 to 1023, `y` pointing up, not tested on the device). `first` is 1 at the first position of a touch, where the finger lands, otherwise 0. `buttonPress` with `korg.key.TOUCHPAD` carries no position; the position comes with the `touch` right after, and that one carries `first`. A handler that takes only `x` and `y` stays version 1; taking `first` needs API version 6 |
| `step` | `step` | sequencer step (16th note) |
| `beat` | | quarter note |
| `play`, `stop`, `rec` | | transport |
| `patternChange` | `index` | pattern changed. The event follows `HW_PATTERN`, the number picked with the dial: turning the dial and EXIT also fire it while the playing pattern stays. For chains use `korg.read.nextPattern` or the playing pattern |
| `partChange` | `part` | part changed |
| `mute` | `part`, `muted` | part muted or not |
| `tempo` | `tenthsBpm` | tempo changed |
| `touchpadMode` | `mode` | touch pad mode changed, the new value of `korg.touchpad.mode` (0 to 4), whether a key or `korg.touchpad.mode` changed it; from API version 27 |
| `padMode` | `mode` | pad mode changed, the new value of `korg.pads.mode`; from API version 29 |
| `screen` | `number` | another firmware screen is open, the new value of `korg.screen`; from API version 29 |
| `write` | `pattern` | a pattern is written to the bank (WRITE, also the EXIT + WRITE shortcut), `pattern` its place 0 to 249, before the firmware writes it; from API version 29 |
| `midiIn` | `status`, `data1`, `data2` | the firmware received a channel message over MIDI (DIN or USB), status 128 to 239 (type and channel), the data bytes 0 to 127; on every channel and before the MIDI RECEIVE FILTER, the firmware gets it afterwards unless a plugin holds its type with `korg.midi.hold`. Clock, SysEx and real time messages do not come; since API version 30 |
| `idle` | `stage` | the stage of IDLE SAVE changed, the new value of `korg.system.idle` (0 awake, 1 to 3 dimmed, 4 dark), also on waking and when IDLE SAVE OFF, or BATTERY ONLY on the adapter, wakes the device; from API version 37 |
| `save` | | WRITE in Global, power off |
| `menu` | `id`, `value` | someone turned a page that the plugin created with `korg.menu.add` on the main dial |
| `open`, `close` | | only for apps and for a plugin that took the display: `open` when the user opens the app in the menu, `close` when EXIT closes it (or the firmware leaves the main screen). They go only to this plugin and never come from outside |

How the sequencer events arise: once per frame the firmware [hook](glossary.en.md#rahmenhaken) compares the firmware's state words
(transport, tempo, pattern, part, step of part 0, mutes) with those of the previous frame and queues one
event for each change. The grid is therefore 40 ms. At the top tempo (300 BPM, 20 steps a second) every
step still arrives. If something changes several times between two frames, a plugin sees one change. The
first reading after the runtime is armed counts as the starting state and triggers nothing. `step` carries
the step counter of part 0 (0 to 63), `beat` comes with every fourth step (with BEAT 8 every half note of the real tempo), `play` with transport 1, `stop`
with 0 or 2, `rec` on the change to 3 or 4, `mute` once per changed part with its new state. A plugin also
sees what it triggered itself (`korg.tempo` triggers `tempo`). A pattern change sets the tempo of the new
pattern, and `tempo` follows. `save` comes from a hook at the entry of the firmware's settings-write
function. When the device powers off, the runtime keeps running for about a second, but `korg.store` no
longer writes then, because the "Power Off" window is open. Details of the hooks:
[German page](plugins.md#ereignisse).

All events except `ready` and `frame` travel through a ring with 64 places. When it is full, the new event
is lost and counted. A knob that is turned again at once keeps only its last value. The handlers of one
frame may run 5 ms in total; a plugin that goes over is switched off. A single handler over 0.5 ms is a
warning. The time `korg.file.frame`, `read`, `write`, `count`, `name` and `picture` spend reading the card counts neither
against the 5 ms nor the warning, up to 50 ms of it per frame; beyond that it counts again (measured in the
emulator: 9 ms for one picture in every frame, the plugin stays on). Neither does the time the firmware spends in its own
path of a control in `korg.knob`, `korg.play`, `korg.stop`, `korg.pattern`, `korg.tempo`, `korg.part`, `korg.mute`,
`korg.seq.setPartValue`, `korg.seq.setPatternValue`, `korg.set`, `korg.motion.clearLane`, `clearPart`, `clearMfx`,
`korg.pattern.write` and `korg.part.copy`, up to 20 ms of it per frame. All plugins share these 20 ms, as they share the 50 ms of the card.
Beyond that the time counts against the 5 ms again: when the writes of one frame take more than 20 ms the plugin is switched
off, below that it is not (measured in the emulator with an empty pattern: at most 1 ms per call, `korg.part.copy` 0.96 ms,
`korg.knob` 0.32 ms). Only the plugin that runs over is switched off: the other plugins, the remaining inputs and the
frame handler carry on in the next frame, and events already delivered are not repeated. Handlers that
have not started yet when the time runs out are postponed and stay on.

One cycle delivers `ready` once per plugin first, then collects the waiting inputs, and delivers `frame`
last. Inputs that arrive later wait in the ring for the next cycle. New plugins get `ready` when the rest of
the previous cycle is done.

While the BLECH menu is open, pads, keys and encoders go straight to the
firmware and no plugin gets an event (only [Blechy](glossary.en.md#blechy)'s page gets the touchpad and
its key). In all firmware menus (Pattern, Global, Part Edit, Step Edit and the
rest) plugins get input as on the main screen.

### What a plugin reaches (API 41)

The table shows, for every control and state of the Electribe, how a plugin reads it, sets it and hears about it. "no"
means it cannot be done today; keys a plugin cannot set as a value it presses with `korg.keyDown` like a finger (API 25).
The table is made from `data/script/coverage.mjs` (`node tools/plugin-coverage.mjs`), a test fails when a call, an event
or a leaf of the object tree is missing.

<!-- coverage -->
| Part | Read | Set | Event |
|---|---|---|---|
| **Panel** | | | |
| Keys (REC to IFX ON) | no | `korg.pressKey`, `korg.keyDown`, `korg.keyUp`, `korg.remapKey`, `korg.keyHold`, `korg.keyMask`, `korg.passKeys` | `buttonPress`, `buttonRelease` |
| Knobs | `korg.read.knob` | `korg.knob`, `korg.knobHold` | `knob` |
| Encoders | no | `korg.encoder` | `encoder` |
| Pads | no | `korg.padDown`, `korg.padUp`, `korg.padHold` | `pad` |
| Touchpad | no | `korg.touch`, `korg.touchLockX`, `korg.touchLockY` | `touch` |
| Touchpad mode (Gate Arp, Touch Scale, Master FX, MFX 2) | `korg.touchpad.mode` | `korg.touchpad.mode` | `touchpadMode` |
| Pad mode (TRIGGER, SEQUENCER, KEYBOARD and the others) | `korg.pads.mode` | no | `padMode` |
| Bar on the pads (1 to 4) | `korg.pads.bar` | no | no |
| LEDs | `korg.read.led` | `korg.led`, `korg.ledHold` | no |
| Display (own picture, the firmware's windows) | `korg.read.popups` | `korg.display.*`, `korg.file.frame` | `open`, `close` |
| Display light | no | `korg.backlight` | no |
| Which screen or menu is open | `korg.screen` | no | `screen` |
| **Sequencer, pattern, part, step** | | | |
| Transport (PLAY, STOP, REC) | `korg.read.transport` | `korg.play`, `korg.stop` | `play`, `stop`, `rec` |
| Tempo | `korg.read.tempo` | `korg.tempo` | `tempo` |
| Selected, viewed and next pattern | `korg.read.pattern`, `korg.read.viewedPattern`, `korg.read.nextPattern` | `korg.pattern` | `patternChange` |
| Selected part, mute | `korg.read.part`, `korg.read.mute` | `korg.part`, `korg.mute` | `partChange`, `mute` |
| Step counter | `korg.read.step` | no | `step`, `beat` |
| Values of the pattern (tempo to MFX pad, chain, sync group) | `korg.read.patternValue`, `korg.read.chainMode` | `korg.seq.setPatternValue` | no |
| Values of a part (sample to groove, with motion seq on or off) | `korg.read.patternValue` | `korg.seq.setPartValue`, `korg.part.copy` | no |
| Steps (on, gate, velocity, notes) | `korg.seq.getOn`, `korg.seq.getGate`, `korg.seq.getNote`, `korg.seq.getVelocity`, `korg.read.patternBytes` | `korg.seq.setStep`, `korg.seq.setGate`, `korg.seq.clearPart`, `korg.seq.writeSteps` | no |
| Saving the pattern (WRITE) | no | `korg.pattern.write` | `write` |
| Name of the pattern | `korg.read.patternName` | no | no |
| Motion lanes and their playback | `korg.motion.lane`, `korg.motion.destination`, `korg.motion.value`, `korg.motion.output` | `korg.motion.setValue`, `korg.motion.clearLane`, `korg.motion.clearPart`, `korg.motion.clearMfx` | no |
| Motion of the selected part on or off (TAP with the patch tap-motion) | `korg.motion.enabled` | `korg.motion.enabled` | no |
| **Effects** | | | |
| MFX: type, pad, HOLD, MFX SEND | `korg.read.patternValue` | `korg.seq.setPatternValue`, `korg.seq.setPartValue` | no |
| MFX 2 type of the pattern | `korg.read.patternValue` | `korg.seq.setPatternValue` | no |
| IFX: on, type, edit | `korg.read.patternValue` | `korg.seq.setPartValue` | no |
| **Sound, MIDI, samples** | | | |
| Output level as the level meter | `korg.audio.level` | no | no |
| Spectrum, waveform | `korg.audio.capture`, `korg.audio.spectrum`, `korg.audio.wave` | no | no |
| State of the native recording | `korg.record.running`, `korg.record.seconds`, `korg.record.gaps` | no | no |
| Sending own MIDI messages, receiving MIDI | no | `korg.midi.cc`, `korg.midi.noteOn`, `korg.midi.noteOff`, `korg.midi.program`, `korg.midi.hold` | `midiIn` |
| Name and data of a sample | `korg.read.sampleName`, `korg.read.sampleInfo` | no | no |
| **System and settings** | | | |
| Device, version, number of effects and sample slots | `korg.system.device`, `korg.system.version`, `korg.system.limits.*` | no | no |
| Repairs, test mode, Auto Power Off | `korg.system.repairs`, `korg.system.testMode` | `korg.system.keepAwake` | no |
| GLOBAL PARAMETERS | `korg.global.*` | `korg.global.*` | no |
| Menu BLECH (CUSTOMIZATION, FEATURES) | `korg.menu.blech.*` | `korg.menu.blech.*` | no |
| Adapter or battery, charge | `korg.system.power`, `korg.system.battery` | no | no |
| Power saving (the firmware's POWER SAVE, IDLE SAVE) | `korg.system.powerSave`, `korg.system.idle` | no | `idle` |
| **Services for plugins** | | | |
| Own entries in the menu BLECH | no | `korg.menu.add` | `menu` |
| Apps | no | `korg.app` | `open`, `close` |
| Stored values | `korg.store.get` | `korg.store.set`, `korg.store.save` | `save` |
| Own files on the card (16 per plugin) | `korg.file.read` | `korg.file.write` | no |
| Start images and loading animations on the card (Media) | `korg.file.count`, `korg.file.name`, `korg.file.picture` | no | no |
| Time and timers | `korg.millis` | `korg.after`, `korg.every`, `korg.afterSteps`, `korg.cancel` | `ready`, `frame` |
<!-- /coverage -->

### The Electribe as objects

A plugin reads and sets what the Electribe is doing like a variable: `korg.tempo` is the tempo,
`korg.tempo = 1280;` changes it, `korg.parts[3].muted = 1;` mutes part 4. These are no objects of the
language that a variable could hold. The compiler turns every read and every assignment into the call
listed next to it in the table below, and the block is the same. A plugin written this way therefore runs
on every device those calls run on. The limits and events of the call apply:
like `korg.tempo(…)`, `korg.tempo = …` is not allowed in the body.

| Property | Read | Set | Same as |
|---|---|---|---|
| `korg.tempo` | tempo in tenths of a BPM, 1280 is 128.0 | 100 to 3000 | `korg.read.tempo()`, `korg.tempo(x)` |
| `korg.transport` | 0 stop, 1 play, 2 pause, 3 REC armed, 4 recording | no, use `korg.play()` and `korg.stop()` | `korg.read.transport()` |
| `korg.selectedPattern` | selected pattern, 0 to 249 | selects another one | `korg.read.pattern()`, `korg.pattern(x)` |
| `korg.viewedPattern` | pattern the display shows, 0 to 249 (from API version 18). While one plays, the wheel browses another and the display shows that one, the playing one goes on | no | `korg.read.viewedPattern()` |
| `korg.nextPattern` | next pattern the pattern switch has confirmed, which starts at the end of the sequence, 0 to 249; -1 when none waits (from API version 18) | no | `korg.read.nextPattern()` |
| `korg.selectedPart` | selected part, 0 to 15, 16 for all | 0 to 15 | `korg.read.part()`, `korg.part(x)` |
| `korg.parts[i].step` | step counter of the part, 0 to 63 | no | `korg.read.step(i)` |
| `korg.parts[i].muted` | 1 when the part is muted | 1 muted, 0 playing | `korg.read.mute(i)`, `korg.mute(i, x)` |
| `korg.knobs.LEVEL`, `korg.knobs[i]` | last value of the knob, 0 until it moved | no | `korg.read.knob(i)` |
| `korg.store[i]` | stored value of slot 0 to 15, otherwise 0 | yes, to the card with `korg.store.save()` | `korg.store.get(i, 0)`, `korg.store.set(i, x)` |
| `korg.led.TAP`, `korg.leds[i]` | no | brightness 0 to 255 | `korg.led(i, x)` |
| `korg.chainMode` | 1 when CHAIN MODE is on in the Global menu (only then does the firmware chain). **Deprecated since API 35**, use `korg.global.chainMode` | no | `korg.read.chainMode()` |
| `korg.pattern.current.tempo` (also `korg.current.tempo`, **deprecated since API 35**) and the other values below | the pattern that plays, with its unsaved changes | yes, through the firmware function of the Pattern menu (`korg.pattern.current` from API version 21, `korg.current` from 15) | `korg.read.patternValue(-1, -1, value)`, `korg.seq.setPatternValue(value, x)` |
| `korg.patterns[i].tempo` and the other values below | pattern `i` (0 to 249) as stored | no | `korg.read.patternValue(i, -1, value)` |
| `korg.parts[i].cutoff` and the other part values below | part `i` (0 to 15) in the pattern that plays | yes (from API version 14; `voiceAssign` and `mfxSend` from 21; `sample`, `ifxOn`, `ifxType` and `ampEg` from 23; `lastStep` to `grooveDepth` from 24) | `korg.read.patternValue(-1, i, value)`, `korg.seq.setPartValue(i, value, x)` |

**Values of a pattern** (`korg.pattern.current.…`, `korg.current.…`, `korg.patterns[i].…`): `tempo` (tenths of BPM), `swing` (-48 to 48), `length`
(bars, 1 to 4), `beat` (0 16ths, 1 32nds, 2 8th triplets, 3 16th triplets, 4 8ths with [BLECHTRIBE](glossary.en.md#blechtribe)), `key` (0 C to 11 B), `scale`, `chordSet`,
`level`, `mfxType`, `chainTo` (the next pattern, 0 to 249, -1 without a chain), `chainRepeat` (at least 1), `gateArp` (the GATE ARP page, 0 off), `syncGroup` (0 off, 1 to 999; from API version 21), from API version 24
`alternate1314` and `alternate1516` (1 on), `mfxHold` (1 on), `mfxPadX` and `mfxPadY` (the touchpad in MFX mode, 0 to 127), from API version 27 `mfx2Type` (the pattern's MFX 2 type from the patch
mfx-switch, 0 to 99 as the display minus 1, 6 when the pattern has none of its own, -1 without the patch). Setting it only works while MFX 2
is on in the BLECH menu, otherwise nothing changes; while MFX 2 is active the value goes through the same function as the MFX TYPE page,
otherwise into the patch's table. WRITE saves it.
**Values of a part** (`korg.parts[i].…`): `sample` (slot), `filterType`, `cutoff`, `resonance`, `egInt` (-63 to 63),
`modType`, `modSpeed`, `modDepth`, `attack`, `decay`, `level`, `pan` (-63 left to 63 right), `ifxOn`, `ifxType`,
`ifxEdit`, `pitch` (-63 to 63), `glide`, `voiceAssign`, `oscEdit`, `mfxSend`, `ampEg` (1 on; from API version 23), from API version 24 `lastStep` (1 to 15, 0 means 16), `motionMode` (0 off,
1 smooth, 2 trigger hold), `padVelocity` (1 on), `scaleMode` (1 on), `priority` (1 high), `grooveType`, `grooveDepth`. The values are in the device's units
(mostly 0 to 127). The values of the pattern that plays and of its parts can also be set, see
`korg.seq.setPatternValue` and `korg.seq.setPartValue` below; those of a stored pattern (`korg.patterns[i]`) are read only.
`sample`, `ifxOn`, `ifxType` and `ampEg` can be set from API version 23, the new values of API version 24 as well,
the details are under `korg.seq.setPartValue` and `korg.seq.setPatternValue`. The list and where each value comes from is in `data/script/contract.mjs` (`PATTERN_FIELDS`,
`PART_FIELDS`); the places are measured in the device map `data/map/pattern.mjs`. From API version 8.

**Motion sequence on and off**: `korg.parts[i].motionMode` is the MOTION SEQ page of the Part menu, 0 off, 1 smooth,
2 trigger hold (from API version 24). A plugin switches a part's [motion sequence](glossary.en.md#motion-sequence) off with it without erasing the recorded
movement; the old value plays it again.

```js
// TAP switches the motion sequence of all parts off and back on as it was.
const saved = new Array(16);
let off = 0;
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  for (let i = 0; i < 16; i++) {
    if (off == 0) {
      saved[i] = korg.parts[i].motionMode;
      korg.parts[i].motionMode = 0;
    } else {
      korg.parts[i].motionMode = saved[i];
    }
  }
  off = 1 - off;
});
```

`+=`, `-=` and the other compound assignments work on everything that can be read and set, and so do
`++` and `--`: `korg.tempo += 10;` reads the tempo and sets it 1.0 BPM higher. The index in the brackets
must not contain a function call there. `korg.led.TAP` on its own is still the number of the LED, as in
`korg.led(korg.led.TAP, 255)`; only on the left of an assignment does it set the LED.

The knobs carry the names of the panel table: `LEVEL`, `PAN`, `PITCH`, `RESONANCE`, `EG_INT`,
`MOD_DEPTH`, `ATTACK`, `IFX_EDIT`, `DECAY`, `OSC_EDIT` and `MOD_SPEED`, numbers 0 to 10 in this order.

```js
// From step 16 of part 1 on, part 4 is muted, anew in every bar.
korg.onEvent("step", (step) => {
  korg.parts[3].muted = korg.parts[0].step >= 15 ? 1 : 0;
});
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.tempo += 10;
  korg.led.TAP = korg.transport == 1 ? 255 : 0;
});
```

The calls in the table below stay valid, older plugins keep running unchanged. What is an action stays
a call: drawing, pressing PLAY, registering an app, saving.

### The Electribe as an object tree (from API 10)

From API 10 on, the settings of the Electribe and of the BLECH menu hang on long paths. A path reads and sets
like a property above; the compiler turns it into `korg.get` or `korg.set` with the number of the leaf, so long
names cost nothing on the device. A plugin that uses a path needs API 10 and does not run on older firmware
(it refuses the block).

A value outside the range is clamped to the nearest limit and counted (`korg.system.repairs`), the plugin keeps
running. When the value is known at compile time, the compiler reports it as an error. A misspelled path is a
compile error, the message names what exists at that point. The runtime checks the stored values at start,
wherever an invalid value comes from, and clamps it or resets it to the factory value; that counts in
`korg.system.repairs` as well.

| Path | Read | Set | Range |
|---|---|---|---|
| `korg.menu.blech.customizations.display.intensity` | brightness of the display light, like the page INTENSITY | yes, at once; WRITE in the menu keeps it | 0 (off) to 15 (full) |
| `korg.system.repairs` | how many values were clamped or reset since start | no | 0 to 2147483647 |
| `korg.system.testMode` | whether the test mode is on: display, light and every LED dark, Auto Power Off held | no, over USB only; RAM only, off after a restart | 0 (off) to 1 (on) |
| `korg.system.keepAwake()` | (a call, not a value) | starts the 4 hours of Auto Power Off again, as a key on the device does; it also starts the time of IDLE SAVE again and wakes a dimmed device; `korg.pressKey`, `korg.keyDown`, `korg.keyUp`, `korg.padDown`, `korg.padUp`, `korg.encoder` and `korg.touch` keep it awake too | |
| `korg.system.device` | the device the plugin runs on: 0 Hacktribe, 1 red Sampler (Korg), 2 blue Synth (Korg) (from API version 26) | no | 0 to 2 |
| `korg.system.version` | version of the BLECHTRIBE set as a number, x * 10000 + y * 100 + z, 1.5.0 is 10500; 0 when the set carries no version (0 in the editor's simulator) | no | 0 to 999999 |
| `korg.system.limits.ifxTypes` | how many insert effects the firmware has, `ifxType` runs from 0 to this value minus 1; the firmware counts them at the read, an fx catalog raises it | no | 0 to 255 |
| `korg.system.limits.mfxTypes` | how many master effects the firmware has, `mfxType` runs from 0 to this value minus 1; as above | no | 0 to 255 |
| `korg.system.limits.samples` | how many sample slots `sample` can choose: 1000 on the red Sampler, 0 on the blue Synth | no | 0 to 1000 |
| `korg.touchpad.mode` | touch pad mode: 0 Gate Arp, 1 Touch Scale, 2 Master FX, 3 Gate Arp + Touch Scale, 4 MFX 2 (Master FX with the MFX 2 type of the patch mfx-switch) (from API version 27) | yes: presses the one key that leads there from the current mode, so LEDs and effect end up as after the key. With MFX 2 on: GATE ARP gives 3, TOUCH SCALE 4, MASTER FX 2, SHIFT + TOUCH SCALE 1; 0 cannot be reached then. Without MFX 2 the firmware's keys; a mode no press reaches stays as it is | 0 to 4 |
| `korg.motion.enabled` | 1 when the selected part plays its motion sequence (mode Smooth or Trigger Hold), 0 when it is off (from API version 28) | yes: presses TAP once when the patch tap-motion is on and the value differs, like a hand; the patch remembers the mode. Without the patch nothing changes | 0 to 1 |
| `korg.pads.mode` | the firmware's pad mode: 0 PART MUTE, 2 PART ERASE, 3 TRIGGER, 4 SEQUENCER, 5 KEYBOARD, 6 CHORD, 7 STEP JUMP, 9 PATTERN SET (from API version 29) | no | 0 to 9 |
| `korg.pads.bar` | which bar of a pattern longer than 16 steps the pads show, 0 to 3 for bar 1 to 4 (from API version 29) | no | 0 to 3 |
| `korg.screen` | the number of the firmware screen that is open: 1 main screen, 3 Pattern menu, 7 Part Edit, 8 Global, 19 Step Edit, 21 Part Util, 37 Sample; the other numbers are in the [measurement](messungen/2026-11-11-plugin-api29-state-events.md) (from API version 29) | no | 0 to 255 |
| `korg.system.power` | power source as the firmware shows it top right: 1 adapter, 0 battery (panel message 7; from API version 34, [measurement](messungen/2026-11-11-plugin-api34-system.md), German) | no | 0 to 1 |
| `korg.system.battery` | battery level as the symbol top right: 4 full, 3, 2, 1 low (the firmware then warns about the battery), 0 empty; no meaning on the adapter (from API version 34) | no | 0 to 4 |
| `korg.system.powerSave` | 1 while the firmware dims the light and the LEDs for its power save (POWER SAVE MODE in GLOBAL PARAMETERS, only on batteries), else 0, so always 0 on the power adapter (from API version 37, [measurement](messungen/2026-11-15-plugin-api37-energie.md), German) | no | 0 to 1 |
| `korg.system.idle` | stage of IDLE SAVE: 0 awake, 1 to 3 dimmed (after 2, 3 and 4 minutes without a touch), 4 dark (after 5 minutes); always 0 with IDLE SAVE OFF, and with BATTERY ONLY on the adapter (from API version 37) | no | 0 to 4 |
| `korg.menu.blech.customizations.display.red` | Red level of the display light (the pages BACKLIGHT HUE, SAT and BRIGHT show it as hue, saturation, brightness); all three at 0 is the stock white | yes, acts at once like the page | 0 to 15 |
| `korg.menu.blech.customizations.display.green` | Green level of the display light | yes, acts at once like the page | 0 to 15 |
| `korg.menu.blech.customizations.display.blue` | Blue level of the display light | yes, acts at once like the page | 0 to 15 |
| `korg.menu.blech.customizations.display.invert` | display inverted (1), like the page DISPLAY INVERT | yes, acts at once like the page | 0 to 1 |
| `korg.menu.blech.customizations.display.loadMeter` | LOAD METER: the main processor's load on the main screen (1) (from API version 37) | yes, acts at once like the page | 0 to 1 |
| `korg.menu.blech.customizations.led.mode` | bottom LEDs: 0 meter, 1 color, 2 off (page BOTTOM LEDS) | yes, acts at once like the page | 0 to 2 |
| `korg.menu.blech.customizations.led.red` | Red level of the bottom LEDs (pages LED HUE, SAT, BRIGHT); all three at 0 are the stock colors | yes, acts at once like the page | 0 to 15 |
| `korg.menu.blech.customizations.led.green` | Green level of the bottom LEDs | yes, acts at once like the page | 0 to 15 |
| `korg.menu.blech.customizations.led.blue` | Blue level of the bottom LEDs | yes, acts at once like the page | 0 to 15 |
| `korg.menu.blech.customizations.led.meter.still` | color of METER STILL: 0 stock, 1 to 7 white, red, green, blue, yellow, cyan, pink, 8 rainbow, 9 off | yes, acts at once like the page | 0 to 9 |
| `korg.menu.blech.customizations.led.meter.low` | color of METER LOW: 0 stock, 1 to 7 as above | yes, acts at once like the page | 0 to 7 |
| `korg.menu.blech.customizations.led.meter.mid` | color of METER MID: 0 stock, 1 to 7 as above | yes, acts at once like the page | 0 to 7 |
| `korg.menu.blech.customizations.led.meter.loud` | color of METER LOUD: 0 stock, 1 to 7 as above, 8 rainbow | yes, acts at once like the page | 0 to 8 |
| `korg.menu.blech.customizations.led.knobLeds` | KNOB LEDS: 1 the LEDs behind VALUE, SAMPLE/OSC, CUTOFF, MOD TYPE and IFX TYPE light as in the firmware, 0 they stay dark; without the patch pad-colors in the set it reads 1 and a write does nothing (from API version 36, [measurement](messungen/2026-11-12-knopf-leds.md), German) | yes, acts at once like the page | 0 to 1 |
| `korg.menu.blech.customizations.padColor.part` | PAD COLOR: 0 red, 1 blue, 2 pink; never the same as SELECT COLOR, a write that would make them equal swaps the two | yes, acts at once like the page | 0 to 2 |
| `korg.menu.blech.customizations.padColor.select` | SELECT COLOR: 0 red, 1 blue, 2 pink; same rule as PAD COLOR | yes, acts at once like the page | 0 to 2 |
| `korg.menu.blech.customizations.padColor.overlap` | OVERLAP, color of a pad that is lit and selected: 0 the color that is left, 1 red, 2 blue, 3 pink | yes, acts at once like the page | 0 to 3 |
| `korg.menu.blech.customizations.powerSave.displayLight` | DISPLAY LIGHT in power save: 0 the firmware's own dim, 1 to 15 the light's intensity | yes, acts at once like the page | 0 to 15 |
| `korg.menu.blech.customizations.powerSave.ledDimming` | LED DIMMING in power save as a brightness stage: 5 not dimmed to 1 darkest, 0 off, default 2 | yes, acts at once like the page | 0 to 5 |
| `korg.menu.blech.customizations.powerSave.idleSave` | IDLE SAVE: 0 OFF, 1 ON (light and LEDs dim without a touch, on the adapter too), 2 BATTERY ONLY (they dim on battery only, the default without a settings file) (from API version 37) | yes, acts at once like the page, 0 wakes a dimmed device, so does 2 on the adapter; every write starts the time of IDLE SAVE and Auto Power Off again like a turn of the dial, so do not write it on every tick | 0 to 2 |
| `korg.menu.blech.features.mfx2` | MFX 2 on (1); takes effect at the next start, the page says so | yes | 0 to 1 |
| `korg.menu.blech.features.patternConfirm` | PATTERN CONFIRM: a pattern change waits for a second press (1) | yes, acts at once like the page | 0 to 1 |
| `korg.menu.blech.features.tapMotion` | TAP MOTION: 0 off, 1 on, 2 once | yes, acts at once like the page | 0 to 2 |
| `korg.menu.blech.features.noteAssist` | NOTE ASSIST: the pads show the notes that fit (1) | yes, acts at once like the page | 0 to 1 |
| `korg.menu.blech.features.lastPattern` | LAST PATTERN: open the pattern selected last at power-on (1) | yes, acts at once like the page | 0 to 1 |
| `korg.menu.blech.features.stereo1Pad` | STEREO 1 PAD: a stereo sample takes only its own pad (1) | yes, acts at once like the page | 0 to 1 |
| `korg.menu.blech.features.initPattern` | SET INIT PATTERN: the pattern INITIALIZE PATTERN copies; 0 the firmware's template | yes, acts at once like the page | 0 to 250 |
| `korg.menu.blech.features.glideChain` | GLIDE CHAIN: in the chain the tempo glides to the next pattern's tempo (1) (from API version 37) | yes, acts at once like the page | 0 to 1 |
| `korg.menu.blech.features.glideSwitch` | GLIDE SWITCH: the tempo glides to the tempo of a pattern MENU confirmed (1) (from API version 37) | yes, acts at once like the page | 0 to 1 |
| `korg.menu.blech.features.tube` | TUBE: the tube sound at the output is on (1); on takes the strength of TUBE DRIVE; without the patch tube-curve in the set it reads 0 and a write does nothing (from API version 41) | yes, acts at once like the page | 0 to 1 |
| `korg.menu.blech.features.tubeDrive` | TUBE DRIVE: strength of the tube sound, 1 soft to 7 hard, kept while TUBE is off (from API version 41) | yes, acts at once like the page | 1 to 7 |
| `korg.menu.blech.features.tubeAsym` | TUBE ASYM: how unevenly the curve shapes the two halves of the wave, 0 even to 7 the most uneven (from API version 41) | yes, acts at once like the page | 0 to 7 |
| `korg.record.running` | 1 while the native recording (SHIFT+REC, RECORD) runs or saves its file, else 0 (from API version 42) | no | 0 to 1 |
| `korg.record.seconds` | length of the running take in whole seconds; keeps the length of the last take until the next one starts (from API version 42) | no | 0 to 2147483647 |
| `korg.record.gaps` | how often the recording lost audio: each gap is filled with silence and the take goes on; 1 more when an error ended the take (from API version 42) | no | 0 to 2147483647 |
| `korg.menu.blech.write()` | (a call, not a value) | writes the settings of the menu BLECH to the card as WRITE does on a page, see below | |
| `korg.global.triggerMode` | page TRIGGER MODE of GLOBAL PARAMETERS: 0 Normal, 1 Seq 1st, 2 Seq Play | yes, as the menu does, through the firmware's own function | 0 to 2 |
| `korg.global.velocityCurve` | page VELOCITY CURVE of GLOBAL PARAMETERS: 0 Heavy, 1 Normal, 2 Light, 3 Const96 | yes, as the menu does, through the firmware's own function | 0 to 3 |
| `korg.global.clockMode` | page CLOCK MODE of GLOBAL PARAMETERS: 0 Internal, 1 Auto, 2 External USB, 3 External MIDI, 4 External Sync | yes, as the menu does, through the firmware's own function | 0 to 4 |
| `korg.global.midiChannel` | page GLOBAL MIDI CH. of GLOBAL PARAMETERS: 0 to 15 for channel 1 to 16 | yes, as the menu does, through the firmware's own function | 0 to 15 |
| `korg.global.receiveFilter` | page MIDI RECEIVE FILTER of GLOBAL PARAMETERS: 0 Off, 1 Short, 2 Short + Program | yes, as the menu does, through the firmware's own function | 0 to 2 |
| `korg.global.sendFilter` | page MIDI SEND FILTER of GLOBAL PARAMETERS: 0 Off, 1 Short, 2 Short + Program | yes, as the menu does, through the firmware's own function | 0 to 2 |
| `korg.global.syncPolarity` | page SYNC POLARITY of GLOBAL PARAMETERS: 0 Hi, 1 Lo | yes, as the menu does, through the firmware's own function | 0 to 1 |
| `korg.global.syncResolution` | page SYNC UNIT of GLOBAL PARAMETERS: 0 1 Step, 1 2 Steps | yes, as the menu does, through the firmware's own function | 0 to 1 |
| `korg.global.metronome` | page METRONOME of GLOBAL PARAMETERS: 0 Off, 1 Rec 0, 2 Rec 1, 3 Rec 2, 4 On | yes, as the menu does, through the firmware's own function | 0 to 4 |
| `korg.global.tempoLock` | page TEMPO LOCK of GLOBAL PARAMETERS: 0 Off, 1 On | yes, as the menu does, through the firmware's own function | 0 to 1 |
| `korg.global.knobMode` | page KNOB MODE of GLOBAL PARAMETERS: 0 Jump, 1 Catch, 2 Value Scale | yes, as the menu does, through the firmware's own function | 0 to 2 |
| `korg.global.touchScaleRange` | page TOUCH SCALE RANGE of GLOBAL PARAMETERS: octaves, 0 plays only the root | yes, as the menu does, through the firmware's own function | 0 to 4 |
| `korg.global.lcdContrast` | page LCD CONTRAST of GLOBAL PARAMETERS: 18 to 42, the display shows 1 to 25 | yes, as the menu does, through the firmware's own function | 18 to 42 |
| `korg.global.audioInThru` | page AUDIO IN THRU of GLOBAL PARAMETERS: 0 Off, 1 On | yes, as the menu does, through the firmware's own function | 0 to 1 |
| `korg.global.batteryType` | page BATTERY TYPE of GLOBAL PARAMETERS: 0 Ni-MH, 1 Alkali | yes, as the menu does, through the firmware's own function | 0 to 1 |
| `korg.global.autoPowerOff` | page AUTO POWER OFF of GLOBAL PARAMETERS: 0 Disable, 1 4 hours | yes, as the menu does, through the firmware's own function | 0 to 1 |
| `korg.global.powerSave` | page POWER SAVE MODE of GLOBAL PARAMETERS: 0 Disable, 1 Auto, 2 Enable | yes, as the menu does, through the firmware's own function | 0 to 2 |
| `korg.global.patternChangeLock` | page PTN. CHANGE LOCK of GLOBAL PARAMETERS: 0 Off, 1 On | yes, as the menu does, through the firmware's own function | 0 to 1 |
| `korg.global.chainMode` | page CHAIN MODE of GLOBAL PARAMETERS: 0 Off, 1 On | yes, as the menu does, through the firmware's own function | 0 to 1 |

```js
// Light off while the app is open, back as it was afterwards.
let light = 15;
korg.app("Dark", "TOOLS");
korg.onEvent("open", () => {
  light = korg.menu.blech.customizations.display.intensity;
  korg.menu.blech.customizations.display.intensity = 0;
});
korg.onEvent("close", () => {
  korg.menu.blech.customizations.display.intensity = light;
});
```

**The pages of BLECHTRIBE (API 17).** Every page of CUSTOMIZATION and FEATURES but TUBE, TUBE DRIVE and TUBE ASYM has a leaf, and so has SET INIT
PATTERN from DATA UTILITY. A leaf of this group needs API 17. Each write calls the apply function the page takes: the look
pages set light, LEDs and display again, PAD COLOR, SELECT COLOR, OVERLAP and LED DIMMING go through the patch of the pad
colors, PATTERN CONFIRM, TAP MOTION and NOTE ASSIST also set the word their patch reads. The page then shows the new value.
The pages show colors as hue, saturation and brightness; what is stored, and so what the leaves are, is red, green and blue
with 0 to 15 each. A word a patch never wrote (LAST PATTERN, STEREO 1 PAD) reads as the factory value, as the patch treats
it. Not a leaf: the actions of the pages (SPLASH IMPORT, DRAW and RESET, the exports), PLUGIN RUNTIME (a plugin that switches
its own runtime off would leave the device without plugins at the next start) and SYNC GROUP (a setting of the pattern).

**RAM only, until WRITE.** The values act at once but live in RAM only. They reach the card with WRITE on a page of the menu
BLECH (the file `settings.a.bin` or `settings.b.bin`), not before; after a restart the last written state applies. With AUTO SAVE,
leaving the menu BLECH writes the file too when the settings changed since it was opened. The
exception is SET INIT PATTERN: it lives in the firmware's Global settings, which the device saves at switch-off. Like the pages of GLOBAL PARAMETERS, the pages of BLECH show the ORIG badge while the value is
the stored one (the one in the settings file, the default without a file): it goes when you change the value, comes back when you turn
back and, after WRITE, belongs to the new value. Actions and lists (EXPORT, SPLASH, PLUGINS) have none.
`korg.menu.blech.write()` writes the settings file from a plugin, as WRITE does. It only asks: the write happens a moment
later, only while the main screen or BLECH is open, and at the earliest 2 seconds after the last write, further calls before
that stay one request. Without a card or on an error nothing more happens, as with WRITE in the menu. A plugin should call it
sparingly, for example once it has set a value the user should keep.

```js
// Invert the display when the app opens and keep the setting.
korg.app("Invert", "TOOLS");
korg.onEvent("open", () => {
  korg.menu.blech.customizations.display.invert = 1 - korg.menu.blech.customizations.display.invert;
  korg.menu.blech.write();
});
```

The test mode makes the device look switched off while it runs: display off, display light off, every LED at 0,
also when the firmware, Blechy or another plugin sets them, and Auto Power Off does not switch it off. The device
still takes keys, knobs and pads, and its picture can be read over USB. Only the computer switches it, over USB
([test mode](test-modus.md), German); a plugin only reads `korg.system.testMode`, so none can leave the device dark at
every start. When it ends, the light and the LEDs come back as they would be without the test mode; an LED a plugin
set meanwhile shows that plugin's value.

**The globals (`korg.global`, API 20).** Every known page of GLOBAL PARAMETERS has a leaf, named after the page in camelCase
and holding the values the device stores (`korg.global.midiChannel` 0 to 15 is channel 1 to 16). The ranges are the
menu's limits. Not in the tree are the markers at the start and end of the block, the bytes no menu changes, and the slots 247
to 249 that BLECHTRIBE's patches use. A plugin that names a leaf needs API 20.

Setting calls the same firmware function the page calls when you turn it in the menu: it writes the byte and tells the sound
engine, the display and the MIDI side (for `tempoLock` it then sets the tempo again). The value takes effect at once, without
a restart; the menu page shows it as soon as it is drawn again, that is when you open it. For `clockMode` the firmware
refuses to set while the transport is in its state 6 to 9, exactly as in the menu. A value outside the limits is clamped to
the nearest limit and counted, a stored value outside is repaired at start: to the nearest limit, without calling the
firmware function. Measured in the emulator on hacktribe, Korg red and Korg blue
([measurement](messungen/2026-11-05-plugin-api20-globals.md), German); not on the device.

**Saving.** There is no call for it. The firmware saves the globals when the device is switched off and on WRITE on the page
GLOBAL PARAMETERS, as it also keeps the last pattern. With BLECH > FEATURES > AUTO SAVE it also saves them when someone
leaves GLOBAL PARAMETERS and the values differ from the saved state ([measurement](messungen/2026-11-09-auto-save.md), German). A value a plugin set therefore stays over the next restart, even if the
plugin no longer runs then. A plugin that only wants to change the user's setting for a while sets it back, like the
brightness example above.

**Approval.** A plugin that sets globals needs no approval of its own. A foreign plugin (a block without the "probed" bit)
only runs after WRITE=ALLOW anyway; with that approval it may also change the globals for good. Whoever gives WRITE=ALLOW
allows that too.

```js
// Metronome on and contrast one step up while the app is open, back as it was afterwards.
let metro = 0;
let contrast = 0;
korg.app("Metronome", "TOOLS");
korg.onEvent("open", () => {
  metro = korg.global.metronome;
  contrast = korg.global.lcdContrast;
  korg.global.metronome = 4;
  korg.global.lcdContrast = contrast + 1;
});
korg.onEvent("close", () => {
  korg.global.metronome = metro;
  korg.global.lcdContrast = contrast;
});
```

`korg.pattern.current` is the name of the pattern that plays in the object tree; `korg.current` means the
same values but is deprecated since API 35 (see [Deprecated calls](#deprecated-calls-api-35)).

### Timers (from API 11)

A plugin cannot wait: all handlers of a frame have 5 ms together, a `wait(ms)` would stop the device. Timers do it
instead. You hand over a function, the runtime calls it later:

| Call | Effect |
|---|---|
| `korg.after(ms, fn)` | calls `fn` once, as soon as `ms` milliseconds have passed (0 to 86400000) |
| `korg.every(ms, fn)` | calls `fn` every `ms` milliseconds (1 to 86400000) until `korg.cancel` stops the timer |
| `korg.afterSteps(n, fn)` | calls `fn` once when the sequencer is `n` steps (16ths, 1 to 65535) further |
| `korg.cancel(number)` | stops the timer with this number |

`fn` is the name of a function without parameters or an arrow without values, `() => { ... }`. Like every function it
sees the global variables only, not the local ones of the place that set the timer. The three calls return the number
of the timer, which `korg.cancel` takes. Each plugin has 8 slots; when all are taken, -1 comes back and nothing
happens. A one-off timer frees its slot as soon as it ran. An old number whose timer already ran does not stop the timer
that has the slot by now, and `korg.cancel(-1)` does nothing, so the -1 of a full `korg.after` can be passed on safely.

The runtime checks the timers at the start of each frame, every 40 ms. A timer runs after `ms` at the earliest and one
frame later at the latest: `korg.after(1000, fn)` comes after 1000 to 1040 ms. `korg.every` keeps its grid, a late frame
does not move the next time. Setting `korg.after` again inside `fn` counts from the frame `fn` ran in instead, and moves
by up to 40 ms each round. Timers run for a closed app too, and they go only to the plugin that set them. They are
allowed everywhere except in `save`, the body included.

`korg.afterSteps` counts the `step` events while the sequencer runs: on STOP the count stands, on PLAY it goes on, and it
follows the tempo. The timer runs in the same frame as the `step` event that sets it off, right after it. When two steps
come in one frame at a very high tempo, the runtime sees only one (at 300 BPM steps are 50 ms apart, frames 40 ms).

```js
// The TAP LED blinks every 500 ms, after 2 seconds the display shows a message.
let on = 0;
function blink() {
  on = 1 - on;
  korg.led(korg.led.TAP, on * 255);
}
korg.onEvent("ready", () => {
  korg.every(500, blink);
  korg.after(2000, () => { korg.display.take(); korg.display.text("HELLO", 0, 0); });
});
```

```js
// One bar (16 steps) after PLAY part 1 goes mute; STOP before that and nothing happens.
let timer = -1;
korg.onEvent("play", () => { timer = korg.afterSteps(16, () => { korg.mute(0, 1); }); });
korg.onEvent("stop", () => { korg.cancel(timer); });
```

The clock behind the timers and `korg.millis()` is Timer3 (150 MHz), which the firmware lets wrap every second. The
runtime brings it up to date every frame; whole seconds lost between two calls (before the first frame after power-on)
it takes from the operating system's tick count, one per millisecond. Measured in the emulator
([measurement](messungen/2026-10-29-plugin-timer.md), German): after the start a frame comes every 40 ms, 46 ms at most,
also across a pattern change; the firmware loads the samples before the first frame, and a plugin on the card starts
only after that, so a timer from the body comes on time. Not yet checked on the device.

### Functions of the Electribe

All names begin with `korg.`. Numbers outside the range end the plugin with an error. "Allowed in" names
the places a call may be made from. "Like `korg.led`" means: in all events except the body and `save`.

| Call | Effect | Allowed in |
|---|---|---|
| `korg.led(index, level)` | queue an LED job, `index` 0 to 87 (best a name such as `korg.led.TAP`), `level` 0 to 255 | all events except the body and `save` |
| `korg.millis()` | milliseconds since the first call, from [Timer3](glossary.en.md#timer3) (150 MHz), which wraps every 150 million ticks; whole seconds between two calls from the operating system's tick count | everywhere |
| `korg.after(ms, fn)`, `korg.every(ms, fn)`, `korg.afterSteps(n, fn)`, `korg.cancel(number)` | timers, see above. From API version 11 | everywhere except `save` |
| `korg.app(name, group)` | registers the plugin as an app: `name` 1 to 15 characters, `group` `"GAMES"` or `"TOOLS"`. Returns the number of the app, -1 if all 16 places are taken (the device then says "max 16 apps" on import; the plugin still shows in the plugin list and runs). As a statement of its own at the top, once per plugin (the compiler checks this) | body only |
| `korg.file.frame(array, file, index)` | reads frame `index` (0 to 65535) of the file `GIFnn.E2G` (`file` 0 to 99 is nn) in `KORG/blechtribe/Gif/` into the array, one byte to a slot, which is exactly what `korg.display.bitmap(array, 0, 0, 128)` draws. The array needs at least 1024 slots. Returns the frame's delay in ms (at least 1), 0 past the last frame, -1 without a file, for a wrong or cut file and outside the main screen; after -1 the device may have changed the last quarter of the array. From API version 7 | like `korg.led` |
| `korg.file.count(kind)` | reads the folder `KORG/blechtribe/Media/` anew and returns how many files of `kind` it holds: 0 start images (`.bmp`), 1 loading animations (`.blla`), in the order of the folder, at most 64 (the rest is left out). -1 when the card cannot be read now or outside the main screen. No other folder counts. From API version 38 | like `korg.led` |
| `korg.file.name(array, kind, index)` | writes the name of file `index` (0 to 63) of the list the last `korg.file.count(kind)` read into the array without its ending, one character per slot, then a 0 when there is room; for `korg.display.chars`. A name longer than 17 characters is cut to 15 and "..". Returns its length, 0 past the last file. From API version 38 | like `korg.led` |
| `korg.file.picture(array, kind, index, frame)` | reads picture `frame` of file `index` of the same list into the array (at least 1024 slots), laid out as `korg.display.bitmap(array, 0, 0, 128)` takes it. A `.bmp` (128 x 64, 1 bit, as SPLASH IMPORT takes it) has one picture, the darker colour drawn; a `.blla` has its progress pictures first, then its loop pictures. Returns the number of pictures in the file, 0 past the last (the array stays), -1 when the index is not in the list, the file is missing or broken, and outside the main screen. A drawn pixel shows dark, as in the start image and the loading animation: with DISPLAY INVERT ON every bit comes turned (measured in the emulator). From API version 38 | like `korg.led` |
| `korg.display.take()` | take the display (way 2, see above); 1 on success, 0 if not (an app, another owner, not the main screen) | like `korg.led` |
| `korg.display.release()` | give the display back | like `korg.led` |
| `korg.display.popups = 0` | keeps the parameter window shut that `korg.seq.setPartValue` otherwise opens like the knob, and the write window of `korg.pattern.write`; only for this plugin's calls, 1 turns it back on. It is 1 after loading. `korg.knob` still opens the firmware's window, because it plays the knob itself. Read it with `korg.display.popups` or `korg.read.popups()`. From API version 24 | like `korg.led` |
| `korg.display.popup.begin()` | starts a popup drawing for a background plugin; existing display calls then draw into its buffer with absolute coordinates. Apps cannot open plugin popups. From API version 40 | like `korg.led` |
| `korg.display.popup.timeout(ms)` | sets the prepared popup's lifetime in milliseconds, 0 to 86400000. The default is 2000 ms; 0 leaves it open until EXIT or another popup. From API version 40 | like `korg.led` |
| `korg.display.popup.show()` | shows the prepared popup, replacing any previous firmware or plugin popup. EXIT closes it like a firmware popup. From API version 40 | like `korg.led` |
| `korg.display.clear()` | clear the display; the drawing calls only work for the owner of the display (the open app, or whoever took it) | like `korg.led` |
| `korg.display.text(text, x, y)` | text with its top left corner at `x`, `y` (0 to 127, 0 to 63) | like `korg.led` |
| `korg.display.number(value, x, y)` | a number | like `korg.led` |
| `korg.display.pixel(x, y, on)` | one pixel, `on` 0 or 1 | like `korg.led` |
| `korg.display.textNumber(text, value, x, y)` | text and right behind it the number, without the plugin counting digits; like `text` followed by `number`, the number starts at the character after the text (6 pixels per character). From API version 6 | like `korg.led` |
| `korg.display.chars(array, x, y, count)` | draws the low byte of each slot as a character, like `text` draws a text: at most `count` characters (up to 31), up to the end of the array or a slot whose low byte is 0. For texts a plugin reads, such as `korg.read.patternName`. From API version 29 | like `korg.led` |
| `korg.display.bitmap(array, x, y, width)` | draws an image from a global array, top left at `x` (-128 to 127), `y` (-64 to 63); whatever reaches past the edge is cut off. Layout and cost below. From API version 6 | like `korg.led` |
| `korg.display.rect(x, y, width, height)` | filled rectangle | like `korg.led` |
| `korg.display.clearRect(x, y, width, height)` | clear a rectangle | like `korg.led` |
| `korg.store.get(slot, default)` | the stored value of slot `slot` (0 to 15) of this plugin, or `default` if none was ever stored there | everywhere, also in the body |
| `korg.store.set(slot, value)` | set a value in RAM, not on the card yet | everywhere |
| `korg.store.save()` | queue a save | like `korg.led` |
| `korg.read.transport()` | transport state: 0 stop, 1 play, 2 pause, 3 REC ready, 4 recording | everywhere |
| `korg.read.tempo()` | tempo in tenths of a BPM (1600 is 160.0) | everywhere |
| `korg.read.pattern()` | selected pattern, 0 to 249 | everywhere |
| `korg.read.viewedPattern()` | pattern the display shows, 0 to 249: while browsing and after MENU the viewed one (from the bank), otherwise the playing one. It follows the pattern the pads and the info texts of the edit line show. From API version 18 | everywhere |
| `korg.read.nextPattern()` | the confirmed next pattern, 0 to 249, while the firmware holds it for the sequence end, otherwise -1. Browsing alone (`VIEW:`) does not count, MENU (`NEXT:`) does; with PATTERN CONFIRM off or EXIT held at power-on it stays -1. From API version 18 | everywhere |
| `korg.read.part()` | selected part 0 to 15, 16 for all | everywhere |
| `korg.read.step(part)` | step counter of the part, 0 to 63 | everywhere |
| `korg.read.mute(part)` | 1 if the part is muted | everywhere |
| `korg.read.knob(index)` | last raw value of knob `index` (0 to 19) that the runtime has seen, 0 until then | everywhere |
| `korg.read.chainMode()` | 1 when CHAIN MODE is on in the Global menu. From API version 8. **Deprecated since API 35**, use `korg.global.chainMode` | everywhere |
| `korg.read.patternValue(pattern, part, value)` | a value of a pattern: `pattern` -1 the one that plays, 0 to 249 a stored one; `part` -1 a value of the pattern, 0 to 15 one of the part; `value` the number in `PATTERN_FIELDS` or `PART_FIELDS`. Easier to read with the names above (`korg.current.tempo`). From API version 8 | everywhere |
| `korg.play()` | press and release PLAY, through the firmware's key path | like `korg.led` |
| `korg.stop()` | press and release STOP | like `korg.led` |
| `korg.pattern(index)` | select a pattern, 0 to 249 | like `korg.led` |
| `korg.tempo(tenthsBpm)` | set the tempo, 100 to 3000 | like `korg.led` |
| `korg.part(part)` | select a part, 0 to 15 | like `korg.led` |
| `korg.mute(part, muted)` | mute a part (1) or let it play (0); the firmware only knows toggling, so the runtime presses the pad only if the state is not already right | like `korg.led` |
| `korg.backlight(red, green, blue)` | switch the three colours of the display light on (1) or off (0), through the firmware's GPIO function; on battery with Power Save "Auto" the firmware's dimming routine keeps overwriting the colour; if the user chose a mixed colour with levels between 1 and 14 in the menu, its PWM overwrites the colour as well | like `korg.led` |
| `korg.menu.add(name, min, max, value)` | creates a page in the BLECH menu on the device and returns its number (-1 if all 12 places are taken). `name` at most 15 characters, the page shows `value` (clamped to `min` to `max`, magnitude up to 1000000) and the plugin name. When the main dial is turned, the plugin gets `menu`(number, value). The same name from the same plugin is the same page. `min` above `max` is an argument error | body and `ready` only |
| `korg.ledHold(on)` | 1 stops the firmware from rewriting the panel LEDs (pads, keys and lower RGB LEDs then show what the plugin set), 0 gives them back and makes the firmware resend all LEDs; if the last running plugin fails, the runtime gives them back itself | like `korg.led` |
| `korg.padHold(on)` | 1 keeps pad presses from the firmware: no sound, no change to the step, while the plugin still gets `pad`. The runtime sets the pad bit of the mask the input filter reads before the firmware. 0 takes back this plugin's hold; the pads go back to the firmware only when no running plugin holds them any more (section Keeping inputs from the firmware). The runtime also gives them back when an app closes, and a plugin that no longer runs holds nothing. A release always follows its press: when the press was kept from the firmware, so is the release, otherwise it reaches the firmware. From API version 12 | like `korg.led` |
| `korg.knobHold(index, on)` | 1 keeps the moves of knob `index` (0 to 10, the indexes are listed under Knobs, OSC EDIT is 9) from the firmware: the parameter stays where it is, the plugin still gets `knob` with the raw value. 0 takes back this plugin's hold; a knob stays hidden from the firmware while any running plugin holds it. A plugin that no longer runs holds nothing; an app closing does not give the knobs back, a filter runs without an app too. Works outside the BLECH menu. From API version 13 | like `korg.led` |
| `korg.passKeys(key, on)` | while an app is open, the input filter keeps the keys from the firmware, except REC, STOP, PLAY and EXIT. 1 lets the key `key` (0 to 33, best a name like `korg.key.PART_MUTE`) reach the firmware anyway, 0 keeps it from the firmware, REC, STOP and PLAY too. The plugin gets `buttonPress` and `buttonRelease` either way. A release follows its press as with `korg.padHold`. EXIT always closes the app. When the app closes, the defaults apply again. From API version 14 | like `korg.led` |
| `korg.touchLockX(x)` | holds the touchpad X the firmware sees at `x` (0 to 127), Y stays the finger's; -1 lets go. In Master FX and Touch Scale mode the firmware counts in steps of 2, so `x` is rounded down to even (127 is 126); in Gate Arp mode it sees `x` exactly. A finger at raw X `r` is `x = r >> 3`. The plugin keeps getting `touch` with the real X. Takes effect with the next touch message, outside the BLECH menu. The runtime also lets go by itself once the plugin no longer runs. Measured in the emulator on hacktribe, red and blue, in Master FX, Touch Scale and Gate Arp mode; not on the device. From API version 15 | like `korg.led` |
| `korg.touchLockY(y)` | holds the touchpad Y the firmware sees at `y` (0 to 127), X stays the finger's; -1 lets go. In Master FX mode the firmware counts in steps of 2, so `y` is rounded down to even (127 is 126); in Touch Scale and Gate Arp mode it sees `y` exactly. A finger at raw Y `r` is `y = r >> 3`. Together with `korg.touchLockX` both are fixed. The plugin keeps getting `touch` with the real Y. Takes effect with the next touch message, outside the BLECH menu. The runtime also lets go by itself once the plugin no longer runs. Measured in the emulator on hacktribe, red and blue, in Master FX, Touch Scale and Gate Arp mode; not on the device. From API version 35 | like `korg.led` |
| `korg.keyHold(key, on)` | 1 keeps the key `key` (0 to 33) from the firmware, also without an open app; the plugin keeps getting `buttonPress` and `buttonRelease`. 0 takes back this plugin's hold, another plugin may keep holding the key. A release follows its press as with `korg.passKeys`. EXIT stops the plugin with an error, apps stay closable. A plugin that no longer runs holds no key. Since API version 19 every plugin has its own mask (`korg.keyMask`), `korg.keyHold` changes one bit of it. Applies outside the BLECH menu. Measured in the emulator on hacktribe, red and blue; not on the device. From API version 15 | like `korg.led` |
| `korg.pressKey(key)` | gives the firmware a short press of the key `key` (0 to 33): the press goes into the panel queue at once, the release in the next frame, both the same way as the panel's keys. A mark lets both past remapping, `korg.keyHold`, the app and the plugins; no plugin gets them as `buttonPress`. A second press before the release went out is dropped, a full queue drops the press. EXIT first closes an open app and then goes to the firmware. Measured in the emulator on hacktribe, red and blue (PLAY starts, STOP stops); not on the device. From API version 15 | like `korg.led` |
| `korg.keyMask(low, high)` | sets this plugin's whole key mask: bit n of `low` is key n (0 to 31, `1 << korg.key.PLAY`), bit n of `high` key 32 + n (`high` 0 to 3). Every key in the mask is kept from the firmware like `korg.keyHold(key, 1)`, every other one is given back, other plugins are left alone. The plugin keeps getting `buttonPress` and `buttonRelease`. EXIT in the mask stops the plugin with an error. What happens with two plugins on the same key is in the section Keeping inputs from the firmware. Measured in the emulator on hacktribe, red and blue; not on the device. From API version 19 | like `korg.led` |
| `korg.keyDown(key)` | presses the key `key` (0 to 33) for the firmware and keeps it down until `korg.keyUp` lets go, like a finger: long presses and SHIFT combinations work this way. The message is the panel's own and goes into its queue; a mark lets it past remapping, `korg.keyHold`, `korg.passKeys`, the app, BLECHTRIBE's shortcuts and the plugins; no plugin gets it as `buttonPress`. A second `korg.keyDown` of the same key sends nothing. EXIT first closes an open app, then the firmware gets EXIT. See the section Working the device like a finger. Measured in the emulator on hacktribe, red and blue; not on the device. From API version 25 | like `korg.led` |
| `korg.keyUp(key)` | lets go of the key `key` that `korg.keyDown` pressed; for a key the plugin does not hold down it sends nothing. From API version 25 | like `korg.led` |
| `korg.padDown(pad, velocity)` | hits the pad `pad` (0 to 15) with `velocity` (1 to 127) for the firmware and keeps it down until `korg.padUp` lets go, in every pad mode like a finger: TRIGGER plays and selects the part, SEQUENCER toggles the step, KEYBOARD and CHORD play notes, with PART MUTE held it toggles the mute. `korg.padHold` does not keep it, and the plugin does not get its own pad as `pad`. Measured in the emulator on hacktribe, red and blue; not on the device. From API version 25 | like `korg.led` |
| `korg.padUp(pad)` | lets go of the pad `pad` that `korg.padDown` hit. From API version 25 | like `korg.led` |
| `korg.encoder(index, delta)` | turns the encoder `index` (0 VALUE, 1 SAMPLE/OSC, 2 CUTOFF, 3 MOD TYPE, 4 IFX TYPE) by `delta` detents (-127 to 127, negative to the left) for the firmware, with the panel's message. 0 sends nothing. With SHIFT down (`korg.keyDown(korg.key.SHIFT)`) it works like SHIFT and a turn. Measured in the emulator on hacktribe, red and blue; not on the device. From API version 25 | like `korg.led` |
| `korg.touch(x, y)` | puts a finger on the touchpad at `x` and `y` (raw values 0 to 1023 like the panel's): the first call presses the TOUCHPAD key and sends the position, every further call moves the finger, `x` = -1 lifts it. The plugin gets no `touch`, and `korg.touchLockX` and `korg.touchLockY` do not apply to this finger. Measured in the emulator on hacktribe, red and blue, in Master FX and Touch Scale; not on the device. From API version 25 | like `korg.led` |
| `korg.motion.lane(lane)` | reads who owns motion lane `lane` (0 to 23) of the pattern being edited: 0 nobody, 1 to 16 part 1 to 16, 17 the master effect. On REC the firmware takes the next free lane. Measured in the emulator on Hacktribe, red and blue ([measurement](messungen/2026-11-11-plugin-api28-motion.md)). From API version 28 | everywhere |
| `korg.motion.destination(lane)` | reads the lane's destination as the firmware recorded it, by the Korg list (10 Amp Level, so knob 0; 15 and 16 Master FX X and Y; 19 MFX pad on/off). From API version 28 | everywhere |
| `korg.motion.value(lane, step)` | reads the lane's value at step `step` (0 to 63), 0 to 127, -1 for no entry. The firmware keeps a knob halved, so a knob at 200 reads 100. From API version 28 | everywhere |
| `korg.motion.setValue(lane, step, value)` | writes `value` (0 to 127) into step `step` of the lane, -1 empties the step. Only on a lane that has an owner; on a free one nothing changes. From API version 28 | like `korg.led` |
| `korg.motion.clearLane(lane)` | clears the lane through the same firmware function CLEAR MOTION uses: the lane is free and its playback silent. The other lanes do not move up. From API version 28 | like `korg.led` |
| `korg.motion.clearPart(part)` | clears every lane of part `part` (0 to 15), like Part Util CLEAR MOTION. From API version 28 | like `korg.led` |
| `korg.motion.clearMfx()` | clears every lane of the master effect, like CLEAR MFX MOTION in the Pattern menu. From API version 28 | like `korg.led` |
| `korg.motion.output(lane)` | reads what the motion playback sends for the lane now, 0 to 127, -1 when silent (stopped, motion off or no entry). From API version 28 | everywhere |
| `korg.knob(index, value)` | gives the firmware the value `value` (0 to 255) for knob `index` (0 to 10), through its own knob handler, as if the knob had sent it. Together with `korg.knobHold` a plugin filters a knob that jumps. `korg.read.knob` keeps showing the panel's value. Measured in the emulator on hacktribe, red and blue: matches the knob's message in pattern, screen, LEDs and MIDI; not on the device. From API version 13 | like `korg.led` |
| `korg.remapKey(from, to)` | the key `from` reaches the firmware and the plugins as the key `to` (both 0 to 33, best names like `korg.key.PART_ERASE`) while the plugin runs: the input filter rewrites the code in the panel message before the firmware reads it, so the firmware does exactly what it does with `to`. One remap holds for all plugins, the last one counts; the same key twice takes it back. EXIT cannot be remapped. From API version 8 | only in the body and in `ready` |
| `korg.seq.setStep(part, step, note, velocity)` | writes step `step` (0 to 63) of part `part` (0 to 15) in the pattern that plays: `note` 0 to 127 with `velocity` 1 to 127 turns it on, with that note in the first note place (the other three empty); `note` -1 or `velocity` 0 turns it off. The gate stays as it is. The trigger is on, from API version 22 off when the step before is on with a TIE (gate above 96), as the firmware writes it when a TIE is set: then a tied chain of the same note sounds as one note instead of striking again on every step ([measurement](messungen/2026-11-06-step-trigger.md), German). Set the gate of the step before first. From API version 9 | like `korg.led` |
| `korg.seq.setGate(part, step, gate)` | sets the gate of the step, 0 to 127; 96 is a whole step, above 96 ties into the next note (the firmware treats every gate above 96 as a TIE; 127 and the 255 a pattern can hold behave the same). From API version 9 | like `korg.led` |
| `korg.seq.clearPart(part)` | turns all 64 steps of the part off; notes, gates and velocities stay. From API version 9 | like `korg.led` |
| `korg.seq.getOn(part, step)` | reads the on byte of step `step` (0 to 63) of part `part` (0 to 15) in the running pattern: 1 on, 0 off. Reads only, the pads are not redrawn for it. Checked in the emulator on Hacktribe, red and blue ([measurement](messungen/2026-11-06-plugin-api22-step-getters.md)). From API version 22 | everywhere |
| `korg.seq.getGate(part, step)` | reads the gate byte of the step as it is in the pattern, not converted: 0 to 96 is the length, the firmware's step edit writes 127 for TIE (the display shows TIE for any value above 96). Patterns also hold 255, which `getGate` returns as it is; the sequencer plays every gate above 96 as TIE, 127 and 255 alike (measured in the emulator on Hacktribe). From API version 22 | everywhere |
| `korg.seq.getNote(part, step, slot)` | the MIDI note in note place `slot` (0 to 3) of the step, -1 for an empty place (the pattern holds note + 1, 0 means empty). From API version 22 | everywhere |
| `korg.seq.getVelocity(part, step)` | reads the velocity byte of the step as it is in the pattern. From API version 22 | everywhere |
| `korg.seq.setPartValue(part, value, x)` | sets the value `value` (its number in `PART_FIELDS`, as for `korg.read.patternValue`) of part `part` to `x`, clamped to its range, through the firmware function the knobs use: the pattern in RAM and the sound change as when turning the knob. For the selected part the parameter window opens as with the knob. More readable as `korg.parts[i].cutoff = x`. Details below the table. From API version 14 | like `korg.led` |
| `korg.seq.setPatternValue(value, x)` | sets the value `value` (its number in `PATTERN_FIELDS`, as for `korg.read.patternValue` with `part` -1) of the pattern that plays to `x`, clamped to its range, through the firmware function the Pattern menu uses: the block then holds the same byte as after turning it in the menu. MFX TYPE only goes to 31 on blue. `syncGroup` (value 12, from API version 21) has no firmware function, the firmware does not know it; the call writes it into the block as the SYNC GROUP page does. From API version 24: `alternate1314` and `alternate1516` go through the function of the ALTERNATE pages; `mfxHold` presses the MFX HOLD key when the value changes, so LED, effect and touchpad end up as after the key (the block holds the value after the next frame); `mfxPadX` and `mfxPadY` set the touchpad's value and send the MIDI CC like the touchpad, on the global channel. The pattern name cannot be set. Checked in the emulator on hacktribe, red and blue ([measurement](messungen/2026-11-03-plugin-api15.md), German), not yet on the device. The table per firmware is in `tools/patch/script_hooks.py` (`PATTERN_SETTERS`). From API version 15 | like `korg.led` |
| `korg.read.patternBytes(array, pattern, offset)` | copies bytes of a pattern into the array, one byte per slot: `pattern` -1 the one in RAM, 0 to 249 a stored one, from `offset` (0 to 16383) in the block of 16384 bytes, as many as the array has slots and the block reaches. Returns the number of bytes. The places are in `data/map/pattern.mjs`: part `p` starts at 2048 + 816 × `p`, its step `s` at 48 + 12 × `s` within it. From API version 14 | like `korg.led` |
| `korg.read.patternName(array, pattern)` | copies the 16 bytes of the pattern name (offset 16 of the block) into the array, one byte per slot, as `korg.read.patternBytes(array, pattern, 16)` with at most 16 slots; `pattern` -1 the one in RAM, 0 to 249 a stored one. Returns the number of bytes. Draw it with `korg.display.chars`. From API version 29 | like `korg.led` |
| `korg.midi.cc(channel, cc, value)` | sends a control change over DIN and USB, through the send function the firmware's pads and knobs use: `channel` 0 to 15 for channel 1 to 16, -1 the global MIDI channel (`korg.global.midiChannel`), `cc` and `value` 0 to 127. The MIDI SEND FILTER applies as to the firmware's own messages: with Short or Short + Program nothing goes out. Returns 1 when sent, 0 when the filter kept it in. Since API version 30 ([measurement](messungen/2026-11-11-plugin-api30-midi.md)) | as `korg.led` |
| `korg.midi.noteOn(channel, note, velocity)` | sends a note on, `velocity` 1 to 127; channel and filter as `korg.midi.cc`. Since API version 30 | as `korg.led` |
| `korg.midi.noteOff(channel, note)` | sends a note off with velocity 64, as the firmware's pads do; channel and filter as `korg.midi.cc`. Since API version 30 | as `korg.led` |
| `korg.midi.program(channel, program)` | sends a program change, `program` 0 to 127; only the MIDI SEND FILTER Short + Program keeps it in, as it does the firmware's. Returns 1 or 0 as `korg.midi.cc`. Since API version 30 | as `korg.led` |
| `korg.midi.hold(type, on)` | keeps a type of received message from the firmware while `on` is 1: 0 note off, 1 note on, 2 poly pressure, 3 control change, 4 program change, 5 channel pressure, 6 pitch bend. The plugins still get `midiIn`. As with `korg.keyHold` a type is held while any running plugin holds it; a plugin that ends lets go of its own. Since API version 30 | as `korg.led` |
| `korg.audio.level(channel)` | the output level of one side of the level meter, `channel` 0 or 1, 0 to 254: the same smoothed value the bottom LEDs show (new every 40 ms), also while the meter is off or a plugin holds the LEDs. Which side is left is not yet checked on the device. Since API version 31 ([measurement](messungen/2026-11-11-plugin-api31-audio-level.md)) | everywhere |
| `korg.audio.capture(source)` | asks for the audio of a source: `source` 1 to 16 part 1 to 16, 17 to 24 the part pairs 1+2 to 15+16 (both sides), -1 or 0 stops. The firmware takes the audio of the source at the DSP and computes a spectrum every 50 ms (FFT over 4096 frames, 48 kHz), in its own task, not in the plugin. Returns the status (`AUDIO_STATUS` in the contract): 0 ok, 1 off, 2 busy, 3 wait (the first data is coming), 4 gap, 5 no memory, 6 not on this Electribe. A plugin that does not call `capture`, `spectrum` or `wave` at least every 2 s loses the capture. Sampler only (Hacktribe and red), 6 on the blue synth. `source` 25 is the Master, the mix the firmware sends to the output (since API version 42); while the native recording runs, Master shares the recording's capture and every other source returns 2 busy. Since API version 31 ([measurement](messungen/2026-11-12-plugin-api31-spektrum.md)) | like `korg.led` |
| `korg.audio.spectrum(array, bins, range)` | fills the first `bins` (1 to 128) slots of the array with the spectrum of the source, dB 0 to 96 per band, 96 is a full-scale sine; `range` 0 full 20 Hz to 20 kHz, 1 bass 20 Hz to 2 kHz, split logarithmically, per slot the loudest of the 128 bands in it. Returns the status as `korg.audio.capture`; the array is only written with 0. Since API version 31 | like `korg.led` |
| `korg.audio.wave(array)` | fills the array with the newest frames of the source, -128 to 127 (the top 8 bits), at most 256, the last slot newest; for a part pair the mean of both sides. Returns the status as `korg.audio.capture`. Since API version 31 | like `korg.led` |
| `korg.file.read(array, offset, file)` | reads the plugin's data file `file` (0 to 15, see [Data file](#data-file)) from byte `offset` (0 to 32767) into the array, one byte per slot, as many as the array has slots and the file holds. Returns the number of bytes (0 without a file), -1 outside the main screen and the BLECH menu, without a readable card or while another file, the plugin's own included, still waits to be written. A number outside 0 to 15 stops the plugin (`API_ARG`). Since API version 39 ([measurement](messungen/2026-11-17-plugin-daten-heap.md), German) | as `korg.led` |
| `korg.file.write(array, offset, file)` | writes the low byte of each slot into the plugin's data file `file` (0 to 15) from byte `offset`, up to the end of the array or the limit of 32768 bytes; a gap behind the old end reads as 0. As with `korg.store.save`, the file goes to the card only on the main screen or in the BLECH menu and at the earliest 2 s after the last write to the card. Returns the number of bytes, -1 as `korg.file.read`. Since API version 39 | as `korg.led` |
| `korg.read.sampleName(array, slot)` | reads the name of the sample in slot `slot` (0 to 997, the number on the display minus 1, as the part value `sample`) into the array, one character per slot, up to the first zero byte, 16 characters or the end of the array. Returns the number of characters (0 for an empty slot), -1 on the blue synth. Since API version 33 ([measurement](messungen/2026-11-11-plugin-api33-samples.md), German) | everywhere |
| `korg.read.sampleInfo(slot, value)` | a value of the sample in slot `slot` from the sampler's tables: `value` 0 start, 1 end, 2 loop (raw values as in the sample file, the unit is not measured), 3 tune (-128 to 127), 4 stereo (0 or 1), 5 length of the PCM data in bytes, 6 one shot (0 or 1), 7 sample rate in Hz (`SAMPLE_INFO.fields` in the contract). 0 for an empty slot, -1 on the blue synth. Since API version 33 | everywhere |
| `korg.pattern.write()` | saves the running pattern into its place in the bank, as EXIT + WRITE: presses WRITE, and the firmware's window gets its second WRITE in the next frame. With `korg.display.popups = 0` it saves without the window (it posts to the firmware what the window's second WRITE posts). Returns 1 when the save is under way, 0 off the main screen, while a save still waits for its window or for 1 s after a save without the window. The `write` event comes as with the key. Since API version 33 | as `korg.led` |
| `korg.part.copy(pattern, from, to)` | copies part `from` (0 to 15) of pattern `pattern` (0 to 249) onto part `to` of the running pattern, as Part Util COPY PART: sound, steps and motion, with the firmware's function. When `pattern` is the chosen pattern the part comes from the pattern in RAM (with unsaved changes), else from the bank. Since API version 33 ([measurement](messungen/2026-10-30-vorschau-part-reinholen.md), German) | as `korg.led` |
| `korg.read.led(index)` | the brightness the firmware last sent to LED `index` (0 to 87, numbers as for `korg.led`), 0 to 255, from the LED manager's copy. LEDs a plugin sets with `korg.led` are not in it. Since API version 34 ([measurement](messungen/2026-10-14-led-zustand-ram.md), German) | everywhere |
| `korg.seq.writeSteps(array, part, first)` | writes steps from the array into part `part` of the pattern that plays, from step `first` (0 to 63): 12 slots per step as in the pattern (on, gate, velocity, trigger, four note places, four places the runtime leaves alone), as many whole steps as the array holds and up to step 63. Each value is clamped (on and trigger 0 to 1, gate 0 to 127, velocity 1 to 127, notes 0 to 128); the on byte goes last. Returns the number of steps. From API version 14 | like `korg.led` |

**Details of `korg.seq.setPartValue`** (checked in the emulator on Hacktribe, red and blue, not on the device; [API 21](messungen/2026-11-06-plugin-api21-pattern-parts.md), [API 23](messungen/2026-11-07-plugin-api23-part-writes.md), [API 24](messungen/2026-11-08-plugin-api24-part-cc.md), [sound engine](messungen/2026-11-09-plugin-part-dsp.md), German):

- **`voiceAssign`, `mfxSend`** (from API version 21): through the firmware function the VOICE ASSIGN page of the Part menu and the MFX SEND key call, without the parameter window. They write the pattern and the sound engine's copy on all three firmwares. `mfxSend` lights its LED too; it only lights for the selected part, as with the key.
- **`ifxOn`, `ampEg`** (from API version 23): take the path of the IFX ON and AMP EG keys, so the pattern, the sound engine's copy and the key's LED end up as after the key.
- **`ifxType`** (from API version 23): goes through the part edit like the IFX encoder and shows the same window. It stops at the firmware's last number instead of wrapping around (58 on Hacktribe, 47 on red, 37 on blue with the BLECHTRIBE set; the call reads the limit from the firmware at run time, so an fx catalog with more types raises it).
- **`sample`** (from API version 23): takes the whole slot number (0 to 999) through the part edit like the SAMPLE knob, but only a slot the knob stops on; the call does not write an empty slot. Blue has no samples, there `sample` writes nothing. From API version 24 `sample` on a sliced sample also sets the slice like the SAMPLE knob turned up onto it (checked in the emulator with a faked sliced sample, the emulator's card has none).
- **LAST STEP to SCALE MODE and GROOVE** (from API version 24): go through those Part menu pages' function and end up as after turning them in the menu.
- **MIDI CC** (from API version 24): the call sends the same CC as the knob, the CUTOFF encoder or the key (IFX ON, MFX SEND), on the part's channel. On the blue Electribe it goes through the knobs' part edit since API version 24, with the window.
- **Sound engine:** every value also goes to the sound engine as from its control: the knob values and CUTOFF to the firmware's parameter set as the knob does, `sample`, `modType`, `ifxType` and `filterType` with the refresh the encoders and filter keys trigger, `mfxSend` with 127 instead of 1 as the key. `filterType` lights the LPF, HPF and BPF LEDs for the selected part as the key does, `modType` shows the window of the MOD encoder.

**Writing steps** (`tools/patch/script_seq.s`, from API version 9): `korg.seq.*` writes into the pattern in RAM, the
one that plays or is being edited, just like the dice roll with SHIFT + PART ERASE
([dice](messungen/2026-10-16-wuerfeln.md), German): the same bytes of the step, no detour through the panel. The sequencer
plays a written step on its next pass, also while it runs (measured in the emulator, see below). The pattern in RAM then differs
from its stored place and counts as unsaved, as after an edit by hand: only WRITE stores it, and without WRITE the change is
gone once another pattern is loaded. Flash and card stay untouched, and SHIFT + EDIT< undoes nothing. The pads show the steps of
the selected bar section; when a plugin wrote steps in a frame, the runtime tells the firmware once at the end of the frame and
the pads draw again (on the main screen only, otherwise in the next frame there). A step behind the length of the pattern or
behind the part's LAST STEP is written but not played. Notes are MIDI notes, as with the dice: 48 is the root C that the
pattern's key (`korg.current.key`) is added to.

```js
// TAP writes an arpeggio into the selected part: root, third, fifth and octave
// in the pattern's key, on every second 16th, as long as the pattern.
const chord = [0, 4, 7, 12];
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  let part = korg.selectedPart;
  if (part > 15) return;
  korg.seq.clearPart(part);
  for (let step = 0; step < korg.current.length * 16; step += 2) {
    let note = 48 + korg.current.key + chord[(step / 2) % 4];
    korg.seq.setStep(part, step, note, step % 8 == 0 ? 110 : 80);
    korg.seq.setGate(part, step, 40);
  }
});
```

An arpeggiator that follows along writes the step that comes next in the `step` event. A call costs little (`setStep` 6,
`setGate` 4, `clearPart` 30 units); a whole pattern of 64 steps fits easily into one frame.

**Copying patterns** (from API version 14): `korg.read.patternBytes` reads the steps of a stored pattern as they lie in the
block, `korg.seq.writeSteps` writes them into the pattern that plays, and `korg.seq.setPartValue` carries over the part's
values. Saving works as above: only WRITE stores the pattern. In the emulator such a plugin copies a part with all 64 steps
and its values, WRITE stores the pattern, and after switching to another pattern and back it is identical byte for byte
(`tools/emu/plugin_edit_cases.py`). The note places hold the MIDI note plus 1, 0 is empty. From API version 24 `setPartValue`
sends the same MIDI CC as the knob (checked in the emulator, [measurement](messungen/2026-11-08-plugin-api24-part-cc.md), German); whether it is recorded into the motion sequence is not measured.

```js
// TAP copies part 1 of pattern 5 into the selected part: steps and values.
const steps = new Array(768);
const fields = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 14, 15, 16, 18];
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  const part = korg.read.part();
  if (part > 15) return;
  korg.read.patternBytes(steps, 4, 2048 + 48);
  korg.seq.writeSteps(steps, part, 0);
  for (let i = 0; i < 15; i = i + 1) korg.seq.setPartValue(part, fields[i], korg.read.patternValue(4, 0, fields[i]));
});
```

**Display on the device:** the runtime keeps its own image of 1024 bytes (8 pages of 128 columns, bit 0 is
the top row) and draws only into that. Coordinates past the edge are cut off, never wrapped. Full-screen
drawing belongs to the owner of the display (the open app, or a plugin that took it); the calls of any other
plugin do nothing. While there is an owner, the frame hook copies the image over the firmware's display RAM
every frame, after the firmware has drawn its widgets, but only while the main screen is open. Without an owner
the runtime does not touch the display. Menus and windows are shown by the firmware as usual, a plugin
does not see them. The font is a 5 by 7 font of our own with 6 pixels per character; the same table is used
in the browser and on the device, and the output matches the browser model pixel for pixel (checked in
`tools/patch/test_script_display.py`). Text is at most 31 characters, numbers are drawn in decimal.

**Popups for background plugins** (`korg.display.popup.*`): `begin()` prepares the drawing buffer, the existing
text, number and pixel calls draw into it with absolute display coordinates, and `show()` displays it. The
content is clipped to `x = 2..125`, `y = 14..47`; drawing outside it has no effect. The firmware outline is
at `x = 1..126`, `y = 12..49`: top line at `y = 13`, sides at `x = 1` and `x = 126`, bottom line at `y = 48`,
and a dotted shadow at `y = 49`. There is one shared popup; `show()` replaces the previous one, whether it
came from firmware or another plugin. An open firmware popup is closed with EXIT first. EXIT also dismisses
the plugin popup early. If no firmware window is open, the runtime runs the same native close path as the
firmware so the main screen is redrawn on the device. An EXIT sent to replace a firmware popup stays with
the firmware path. Apps cannot use these calls. The default lifetime is two seconds; `timeout(0)` disables
the timer.

**Images from arrays** (`korg.display.bitmap`): one slot of the array holds the 8 pixels of a column, the
lowest bit is the top pixel (only the lower 8 bits count). This is the layout of the display RAM and of the
usual bitmaps for OLED displays. A strip is `width` slots, from left to right, and the strips follow from
top to bottom. The height is 8 times the number of whole strips (array length divided by `width`, any
remainder is ignored); the width goes up to 128. Only set pixels are drawn and nothing is cleared, so use
`clearRect` first if you need that. `y` does not have to be a multiple of 8; each slot then spreads over two
pages of the display RAM. Example, a smiley of 8 by 8 pixels:

    const gesicht = [0x3C, 0x42, 0xA5, 0x81, 0xA5, 0x99, 0x42, 0x3C];
    korg.display.bitmap(gesicht, 10, 5, 8);

Only the name of a global array can be passed (`const picture = [...]` or `new Array(n)`). If `width` is a
fixed number, the compiler checks that at least one strip fits into the array; the VM checks on every
call that the array lies inside the variable area (otherwise `BAD_VAR`). Zeros in an array literal cost no
code, because the runtime clears every variable slot on load. A call costs 15 units plus 3 for each slot
of the array (an image of 41 by 56 pixels with 287 slots costs 876). The value is based on ARM instruction
counts measured in the emulator. Empty slots and slots outside the display cost less than counted.
`textNumber` is counted like `text`, with the upper bound of 250: the real effort is higher (about 4900
instructions for 5 characters and 3 digits), and the 5 ms of the frame stay the limit.

**Touch with position:** the panel sends the position as two 16-bit values; the input filter takes them as
they are, without clamping (measured in the emulator with the firmware). Key 34 (`0x22`) comes on its own,
without a position, and triggers no `touch`. The filter remembers for each touch whether the first position
has arrived: landing (key 34 pressed) resets it, the first position after that is `first` = 1, even without
a key press before it, and lifting the finger resets it. If the ring runs full, a first `touch` can be lost
too. How the pad lines up with the display is not measured: the editor and the emulator send 0 to 1023
across the whole pad, `y` pointing up; Blechy assumes `x / 8` as the display column. **Open on the
device.**

**Error message on the display:** if an error switches off the plugin that owns the display (the open app),
the runtime replaces the image with three lines: the plugin name, `Line` with the source line, and
the name of the error (`DIV_ZERO`). The error of any other plugin appears in the BLECH menu on its page
(`DIV_ZERO L3`), and the display stays untouched. The firmware stays usable and other plugins keep running.

Nothing may be drawn in the body yet: the firmware overwrites LEDs at start, and there is no display there.
Output belongs in `ready`, `frame`, `open` or the input handlers.

**LED jobs:** the last request for each LED counts, and the value zero is an explicit request too. Equal
jobs within the same frame are merged. At most 16 packets per frame are accepted. A packet needs five
bytes, and after accepting it at least 256 bytes must remain free in the firmware's queue. The limit is a
derived default: 16 packets at 25 Hz make at most 400 plugin packets a second, not a throughput measured
on the device. The firmware may keep changing LEDs. A new frame therefore forgets what was last sent,
without resending old requests on its own. A plugin that wants a value in every frame requests it again in
`frame`. Detail: [German page](plugins.md#funktionen-der-electribe).

### Keeping inputs from the firmware (API 19)

A plugin takes keys, pads and knobs away from the firmware so that only the plugin gets them: `korg.keyMask` and
`korg.keyHold` for keys, `korg.padHold` for the pads, `korg.knobHold` for knobs. Every plugin has its own mask for this,
the calls change only the mask of the calling plugin. The runtime's input filter gives every input to all running
plugins that have a handler for it, and then decides whether the firmware sees it.

- **Two plugins, the same key:** both get the key, the firmware does not while **any** running plugin holds it. When one
  lets go, the other keeps holding. The same goes for pads and knobs.
- **A plugin stops** (switched off, ended with an error, removed): its masks stop counting at the end of the next frame.
  What only that plugin held goes back to the firmware.
- **An app closes:** it gives the pads of all plugins back; keys and knobs stay held.
- **A release follows its press:** a press kept from the firmware keeps its release from it as well, even when the hold
  ends in between; a press that went through lets its release through.
- **EXIT** cannot be held (`korg.keyHold` and `korg.keyMask` stop the plugin with an error), apps stay closable.
- **Measured:** in the emulator on hacktribe, red and blue with two plugins (`tools/emu/plugin_api19_cases.py`); not on
  the device. The example plugin Gate Hold keeps working unchanged.

Why masks and not a return value from the handler: a handler runs only in the next 40 ms frame, by then the firmware has
already processed the event. A return value "keep it from the firmware" would only work if the filter held back every
event until the handler decided. So a plugin says beforehand, with a mask, what it wants.

### Working the device like a finger (API 25)

`korg.keyDown` and `korg.keyUp`, `korg.padDown` and `korg.padUp`, `korg.encoder` and `korg.touch` give the firmware the
messages the panel itself sends, through its queue. Whatever works on the device with a key, pad, encoder or the touchpad
works from a plugin as well.

- **Past everything:** a mark lets these messages past remapping, `korg.keyHold`, `korg.keyMask`, `korg.passKeys`,
  `korg.padHold`, `korg.touchLockX`, `korg.touchLockY`, the open app and BLECHTRIBE's shortcuts. No plugin gets them as an event, the calling one
  neither. A plugin that holds the pads with `korg.padHold` and calls `korg.padDown` itself plays its own hits, the
  panel's hits stay with it.
- **Down and up belong together:** a second press of the same key or pad sends nothing, a release without a press neither.
  When the plugin stops (switched off, error, removed), the runtime lets go of everything it still holds down at the end
  of the frame, the finger on the touchpad too. The plugin that last pressed something counts.
- **A full queue** drops the message; the press does not count then.
- **One frame later:** the message goes out in the plugin's frame and arrives one frame after a panel message sent at the
  same time.
- **EXIT** works with `korg.keyDown` and `korg.pressKey` from API 25: an open app closes first, then the firmware gets
  EXIT. `korg.keyHold`, `korg.keyMask` and `korg.remapKey` still refuse EXIT.
- **Measured:** in the emulator on hacktribe, red and blue, each time against the same use of the panel; not on the device.

### Names for keys and LEDs

Instead of `key == 11` or `korg.led(20, 255)` you write what you mean:

```js
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.led(korg.led.TAP, 255);
  if (key == korg.key.PART_LEFT) korg.led(korg.led.PAD_1_RED, 255);
});
```

`korg.key.NAME` is the key code that `buttonPress` and `buttonRelease` deliver as `key`. `korg.led.NAME` is
the LED number for the first argument of `korg.led`. The names are constants of the language: the compiler
writes the number where the name stands. A block with names is therefore byte for byte the same as one with
numbers (`test/script-names.test.mjs` checks this on all example plugins), nothing changes on the device or
in the block size, and the block version stays. Numbers remain allowed. A name can be used like a number in
`const` and in expressions (`const BASE = korg.led.PAD_1_RED;`, `BASE + 2`). A name that does not exist is a
compile error and lists similar names. That `korg.led` is also the function does no harm: with parentheses
it is the call, with `.NAME` it is the constant.

The name is the label on the device in CAPITAL LETTERS with underscores: `GATE ARP` is `GATE_ARP`,
`◄ Part` and `Part ►` are `PART_LEFT` and `PART_RIGHT`, `◄ Edit` and `Edit ►` are `EDIT_LEFT` and
`EDIT_RIGHT`, the keys `1` to `4` are `BAR_1` to `BAR_4`. A second LED of the same key carries its colour in
the name (`PLAY_BLUE`, `BAR_1_BLUE`), and so do the pads: `PAD_1_RED`, `PAD_1_BLUE` up to `PAD_16_BLUE`.
The blue pad LED shows the selected part. The red pad LEDs are 2 apart, `PAD_1_RED + 2` is `PAD_2_RED`.
Where the numbers come from (measured, or derived from Freetribe) is noted in `data/panel.mjs`.

**Keys** (`korg.key`):

| Name | Number | Key |
|---|---|---|
| `korg.key.REC` | 0 | REC |
| `korg.key.STOP` | 1 | STOP |
| `korg.key.PLAY` | 2 | PLAY |
| `korg.key.TAP` | 3 | TAP |
| `korg.key.GATE_ARP` | 4 | GATE ARP |
| `korg.key.TOUCH_SCALE` | 5 | TOUCH SCALE |
| `korg.key.MASTER_FX` | 6 | MASTER FX |
| `korg.key.MFX_HOLD` | 7 | MFX HOLD |
| `korg.key.EDIT_LEFT` | 8 | ◄ Edit |
| `korg.key.MENU` | 9 | MENU |
| `korg.key.SHIFT` | 10 | SHIFT |
| `korg.key.PART_LEFT` | 11 | ◄ Part |
| `korg.key.EDIT_RIGHT` | 12 | Edit ► |
| `korg.key.EXIT` | 13 | EXIT |
| `korg.key.WRITE` | 14 | WRITE |
| `korg.key.PART_RIGHT` | 15 | Part ► |
| `korg.key.PART_MUTE` | 16 | PART MUTE |
| `korg.key.PART_ERASE` | 17 | PART ERASE |
| `korg.key.LPF` | 18 | LPF |
| `korg.key.TRIGGER` | 19 | TRIGGER |
| `korg.key.HPF` | 20 | HPF |
| `korg.key.SEQUENCER` | 21 | SEQUENCER |
| `korg.key.BPF` | 22 | BPF |
| `korg.key.KEYBOARD` | 23 | KEYBOARD |
| `korg.key.CHORD` | 24 | CHORD |
| `korg.key.STEP_JUMP` | 25 | STEP JUMP |
| `korg.key.MFX_SEND` | 26 | MFX SEND |
| `korg.key.PATTERN_SET` | 27 | PATTERN SET |
| `korg.key.BAR_1` | 28 | key 1 |
| `korg.key.BAR_2` | 29 | key 2 |
| `korg.key.BAR_3` | 30 | key 3 |
| `korg.key.BAR_4` | 31 | key 4 |
| `korg.key.AMP_EG` | 32 | AMP EG |
| `korg.key.IFX_ON` | 33 | IFX ON |
| `korg.key.TOUCHPAD` | 34 | touchpad touched |

The keys `1` to `4` and `TOUCHPAD` (touching the touchpad, with `touch` for the position) arrive as
`buttonPress` like any key. An encoder, a knob or a pad sends no `buttonPress`, but `encoder`, `knob` and
`pad` with their `index`.

**Knobs** (`index` of `knob`, `korg.read.knob(index)`, `korg.knobs.NAME`):

| Index | Name | Knob |
|---|---|---|
| 0 | `korg.knobs.LEVEL` | LEVEL |
| 1 | `korg.knobs.PAN` | PAN |
| 2 | `korg.knobs.PITCH` | PITCH / GLIDE |
| 3 | `korg.knobs.RESONANCE` | RESONANCE |
| 4 | `korg.knobs.EG_INT` | EG INT. |
| 5 | `korg.knobs.MOD_DEPTH` | MOD. DEPTH |
| 6 | `korg.knobs.ATTACK` | ATTACK |
| 7 | `korg.knobs.IFX_EDIT` | IFX EDIT |
| 8 | `korg.knobs.DECAY` | DECAY / RELEASE |
| 9 | `korg.knobs.OSC_EDIT` | OSC EDIT |
| 10 | `korg.knobs.MOD_SPEED` | MOD. SPEED |

Indices 11 to 19 belong to no knob and stay 0. CUTOFF is not a knob but an encoder.

**Encoders** (`index` of `encoder`):

| Index | Encoder |
|---|---|
| 0 | VALUE / PATTERN (the big wheel) |
| 1 | SAMPLE / OSC |
| 2 | CUTOFF |
| 3 | MOD. TYPE |
| 4 | IFX TYPE |

**Pads** (`index` of `pad`): 0 to 15 are pads 1 to 16.

The numbers come from `data/panel.mjs` (measured on the panel there).

**LEDs** (`korg.led`):

| Name | Number | LED |
|---|---|---|
| `korg.led.REC` | 18 | REC |
| `korg.led.STOP` | 19 | STOP |
| `korg.led.PLAY` | 9 | PLAY |
| `korg.led.PLAY_BLUE` | 21 | PLAY, blue LED |
| `korg.led.TAP` | 20 | TAP |
| `korg.led.GATE_ARP` | 26 | GATE ARP |
| `korg.led.TOUCH_SCALE` | 27 | TOUCH SCALE |
| `korg.led.MASTER_FX` | 28 | MASTER FX |
| `korg.led.MFX_HOLD` | 29 | MFX HOLD |
| `korg.led.EDIT_LEFT` | 5 | ◄ Edit |
| `korg.led.MENU` | 7 | MENU |
| `korg.led.SHIFT` | 10 | SHIFT |
| `korg.led.PART_LEFT` | 30 | ◄ Part |
| `korg.led.EDIT_RIGHT` | 6 | Edit ► |
| `korg.led.EXIT` | 8 | EXIT |
| `korg.led.WRITE` | 11 | WRITE |
| `korg.led.PART_RIGHT` | 31 | Part ► |
| `korg.led.PART_MUTE` | 32 | PART MUTE |
| `korg.led.PART_ERASE` | 33 | PART ERASE |
| `korg.led.LPF` | 12 | LPF |
| `korg.led.TRIGGER` | 34 | TRIGGER |
| `korg.led.HPF` | 13 | HPF |
| `korg.led.SEQUENCER` | 35 | SEQUENCER |
| `korg.led.BPF` | 14 | BPF |
| `korg.led.KEYBOARD` | 36 | KEYBOARD |
| `korg.led.CHORD` | 37 | CHORD |
| `korg.led.STEP_JUMP` | 38 | STEP JUMP |
| `korg.led.MFX_SEND` | 15 | MFX SEND |
| `korg.led.PATTERN_SET` | 39 | PATTERN SET |
| `korg.led.BAR_1` | 40 | key 1 |
| `korg.led.BAR_1_BLUE` | 22 | key 1, blue LED |
| `korg.led.BAR_2` | 41 | key 2 |
| `korg.led.BAR_2_BLUE` | 23 | key 2, blue LED |
| `korg.led.BAR_3` | 42 | key 3 |
| `korg.led.BAR_3_BLUE` | 24 | key 3, blue LED |
| `korg.led.BAR_4` | 43 | key 4 |
| `korg.led.BAR_4_BLUE` | 25 | key 4, blue LED |
| `korg.led.AMP_EG` | 16 | AMP EG |
| `korg.led.IFX_ON` | 17 | IFX ON |
| `korg.led.VALUE_PATTERN` | 0 | VALUE / PATTERN |
| `korg.led.SAMPLE_OSC` | 1 | SAMPLE / OSC |
| `korg.led.CUTOFF` | 2 | CUTOFF |
| `korg.led.MOD_TYPE` | 3 | MOD. TYPE |
| `korg.led.IFX_TYPE` | 4 | IFX TYPE |
| `korg.led.PAD_n_RED` | 44 + 2 (n - 1) | pad n, red LED (n = 1 to 16) |
| `korg.led.PAD_n_BLUE` | 45 + 2 (n - 1) | pad n, blue LED, shows the selected part (n = 1 to 16) |

The editor shows the same list below the code ("Namen der Tasten und LEDs", with a filter; a click inserts
the name at the cursor). If the cursor is in a number that looks like a key or an LED (`key == 11`,
`korg.led(20, ...)`), a line below the code says which key or LED it is, and after `korg.key.` or
`korg.led.` the editor's completion offers all names (see "The Plugins page in the editor").

### Deprecated calls (API 35)

A newer call or property replaces these. They keep working and the block stays the same. The editor marks
them as a warning and names the replacement in the problem list and in the tooltip. They go away in a later version at the
earliest, written in the release notes then. The list is in `data/script/contract.mjs` (`DEPRECATED`).

| Deprecated | Replacement | Replacement from API |
|---|---|---|
| `korg.read.chainMode()` | `korg.global.chainMode` | 20 |
| `korg.chainMode` | `korg.global.chainMode` | 20 |
| `korg.current.…` (every value of the pattern) | `korg.pattern.current.…` | 21 |

A plugin that also targets firmware before API 21 keeps the old form; the warning does not stop it.

### Limits

| | Limit |
|---|---|
| Variable area of one plugin | up to 65536 slots (4 bytes each), as large as declared |
| Blocks, variables and plugin entries together | 128 KiB |
| Number of plugins | no fixed limit, as long as the shared memory lasts |
| One array | 1 to 65535 slots |
| Different texts | 64, 31 characters each |
| Different numbers above 255 or negative | 256 |
| Code | 16 KiB |
| Stack (expressions) | 32 values |
| Nested calls | 8 |
| Compute budget per run | 20000 cost units |

Each plugin counts its block size (rounded up to 4 bytes), four bytes per variable slot and one plugin
entry. The entry currently takes 460 bytes. The stack, check buffers, global status and event ring lie
outside the shared pool. Plugins that were switched off keep their memory and their error state.

If the shared memory is not enough, the runtime rejects the block before creating its variables and before
running its body (message "Plugin-Budget aller Plugins reicht nicht", code `POOL_BUDGET`). Memory in use
and loaded plugins stay unchanged. The compiler only pre-checks the number of variables at their
declaration, with a default of 32768 slots (derived from 128 KiB divided by four). A block that compiled
successfully can therefore still trigger `POOL_BUDGET` on load. The 65536 slots and 65535 array slots are
format limits for the checker and the VM, not a promise that areas that large fit into the [pool](glossary.en.md#pool) on the
device.

The pool lies in RAM above the image, from `0xC276F000` to `0xC278F000` (131072 bytes), between the sample
swap's buffers and its upper cache. The firmware does not touch this area on any colour (see
[Patcher](patcher.en.md#ram-of-the-patches)). After power-on it holds random bytes; the runtime needs no start
value there, because it fills every entry and all variables of a plugin with zero when it loads it. The block of Blechy lies outside it,
at `0xC0184000` (9940 bytes), in the FF run `0xC01720B0` to `0xC01A0000` that also holds the pattern switch
and the loading bar; nothing is checked on the device there yet. Memory layout of the area and
cost of the block format 2 (16-bit operands, two more ARM instructions each,
derived and not measured): [German page](plugins.md#format-2-und-die-kosten).

### When something goes wrong

The block is checked before loading: jump targets, constants, variables, calls, stack height, call depth
and the functions allowed in each event. At run time the VM ends a plugin on an endless loop (compute
budget or time), an array index outside the array, division by zero and an argument outside its range.
The plugin is then off, the message names plugin, line and kind of error, and other plugins keep running.
The error codes are in `data/script/contract.mjs`.

## The card and the file format

### Files for the card

Plugins reach the device only through the SD card, never inside the [VSB](glossary.en.md#vsb). The folder is
`KORG/blechtribe/Plugin/` (singular, not "Plugins"; the same on the red and the blue Electribe), which the
firmware does not create itself. You create it. With the device connected, the Plugins page also writes a
plugin there over USB (button "Aufs Gerät", BLECHTRIBE [SysEx](glossary.en.md#sysex) command `0x67` PLUGIN BEGIN, a name of letters,
digits, `_` and `-`, at most 16 characters); then on the device BLECH, PLUGINS. With no device connected but the card in the
computer, the button reads "Auf die Karte" and writes the file straight into that folder on the card and creates the folder when it is missing:
the app finds the card itself (a drive with a `KORG` folder). With neither device nor card only Herunterladen stays; in the browser the button is there with the device only.

- `e2sPlugin.all` is the collection file that the device reads at start. Header, 16 bytes, little endian:
  the tag `GSAL`, file version 1 (u16), number of blocks (u16), total size (u32), CRC-32 over everything
  from byte 16 (u32). Then the blocks in format 2, unchanged, one after the other (each has its own size and
  CRC; a block size is divisible by 4, there is no padding). One block may have at most 32752 bytes (the
  loader's buffer).
- `<name>.blech` is one block with a description and the source text attached: after the block the tag
  `GDSC`, the length (u32) and the description in ASCII, lines of at most 20 characters ending in `\n` (at most
  2047 bytes); then the tag `GSRC`, the length (u32) and the text in UTF-8. The description is the `//` lines at
  the very top of the plugin code (an empty `//` line starts a new paragraph, umlauts become ae, oe, ue, ss);
  without such lines there is no `GDSC`. The device loads the block and shows the description on the plugin's page DESCRIPTION,
  the editor reads the source to open the plugin again.

The loader runs once at start, right after the device has loaded [`e2sSample.all`](glossary.en.md#e2ssampleall). With EXIT held at
power-on, without a card or without the file it does nothing, and the Electribe starts as it would without
it. A file with a wrong header, wrong checksum or truncated content is rejected as a whole. A single block
that does not load (checksum, budget, invalid code) is skipped, the others run. Then the body (`start`) of
every loaded plugin runs, and the runtime is armed; `ready` arrives with the first frame after the main
screen. What the loader did is in the runtime's control block (`cardStatus`, `cardLoaded`, `cardRejected`,
`cardFirstError`).

The editor writes the files (`src/script/archive.mjs`). A plugin that only lies on the card runs at the next
start; in MANAGE PLUGINS on the device (see below) it is listed as OFF and runs as soon as it is switched on there.

**The "probed" flag.** The header of a block has a `flags` field (byte 34, u16). Bit 0 is PROBED: the editor
sets it on export, after it has tried the text out (`markProbed` in `src/script/blob.mjs`, the checksum is
recomputed). All other bits are forbidden, and browser and device reject the block if one is set. A block
without the bit is foreign: the device loads it but starts it only after someone has agreed on the device
once (see "The BLECH menu on the device"). The bit is a hint, not protection, anyone can set it.

**Picture files** (`korg.file.frame`): `KORG/blechtribe/Gif/GIF00.E2G` to `GIF99.E2G`, little endian: tag `GGIF`,
version 1 (u16), number of frames (u16), then per frame its delay in ms (u16), two zero bytes and 1024 bytes of display
memory (byte `(y / 8) * 128 + x`, bit `y % 8`). `tools/gif/gif2e2g.py` makes one from a GIF (Pillow), from several pictures (BMPs, say) one file with one frame per input in the order given, `src/script/gif.mjs`
reads it in the browser. A call opens the file, seeks to the frame, reads it and closes the file again, through the
firmware's [FatFs](glossary.en.md#fatfs) functions (also `f_lseek`, `0xC009E404`, on blue `0xC008AF5C`) with the card loader's file object. It
reads only while the main screen is open. How long 1 KiB takes on the device is not
measured; in the emulator it is 7.5 ms, which do not count against the frame budget.

**Start images and loading animations** (`korg.file.count`, `korg.file.name`, `korg.file.picture`, from API version 38):
only `KORG/blechtribe/Media/` is searched (folder name in any case), not its subfolders and not `KORG/blechtribe/`. Every file
ending in `.bmp` (kind 0) or `.blla` (kind 1) counts, ending in any case, name at most 31 characters, not starting with a dot.
The order is the one FatFs walks the folder in, mostly the order the files came onto the card, not alphabetical. At most 64
files of a kind go into the list (`SCRIPT_MEDIA.maxFiles`), the rest is left out. `korg.file.count` reads the folder anew,
0 without the folder, -1 when the card cannot be read (the list is empty then) or outside the main screen (the old list stays).
`korg.file.name` and `korg.file.picture` read only that list, no folder walk per encoder step; before the first `count` they
give 0 and -1. A file is opened by its short name (8.3). When a file is gone after the `count` or the card was changed,
`picture` gives -1 until the next `count`.
Names: the long name without its ending, longer than 17 characters cut to 15 and ".."; every byte from 0x80 on becomes "?"
(the firmware's FatFs gives long names in code page 932, so a name with umlauts can have another length on the device).
A `.bmp` has to be like the start images of SPLASH IMPORT and the app: `BM`, 128 x 64 pixels (height 64 or -64), one plane,
1 bit without compression, pixels from byte 54 to 0x200 behind header and palette, all 1024 pixel bytes there; the darker
palette colour is drawn. A `.blla` has the format of [Loading animation](hintergrund/ladeanimation.md); when the file changes
it is checked once as a whole, a broken list anywhere means -1 for every picture of the file.
Polarity: a drawn pixel is a set bit; with the BLECH menu armed and DISPLAY INVERT ON every bit comes turned. So a drawn pixel
is dark as in the start image and the loading animation ([measurement](messungen/2026-11-16-media-polaritaet.md)). In the
browser the simulator takes the factory value ON.
Times in the emulator ([measurement](messungen/2026-11-16-image-viewer-timing.md)), not measured on the device: `count` with
5 files 3.9 to 4.1 ms, with 64 listed 20.1 ms; a `.bmp` 9.2 to 9.4 ms; `.blla` first picture after a change of file 24.1 to
24.9 ms, one picture on 6.6 to 7.0 ms, jump to the last picture 21.3 ms. Like `korg.file.frame` this time does not count
against the frame budget, at most 50 ms a frame (see above).

### Persistent values

Each plugin has 16 whole numbers as persistent slots, kept apart by plugin name. `korg.store.get` reads a
slot (in the body, before all handlers, the stored values are already there), `korg.store.set` changes it
in RAM. Only what `korg.store.save()` requests goes to the card; the runtime never writes on its own, not
even at power-off. A plugin that uses the functions carries API version 2 in its block; a plugin without
them stays at version 1.

The values live in `KORG/blechtribe/Plugin/store.a.bin` and `store.b.bin`. They take turns: each write puts
the next generation into the other file. At start the newer valid one counts; a damaged or missing file
falls back to the other, and without a file the defaults of `get` apply. File layout: 16 bytes of header,
then 84 bytes per plugin (name, mask of used slots, 16 values), at most 194 entries; entries of plugins
that are not on the card at the moment are kept when writing ([German page](plugins.md#dauerhafte-werte)).

Writing happens at the earliest 50 frames (2 seconds) after the last write and only while the main screen
or the BLECH menu is open (where the pages of `korg.menu.add` are); another `save()` before that stays queued. A failure (no card, card full) is counted in the control
block (`storeErrors`) and is not repeated on its own. When running in the browser, the values last until the
page is reloaded.

### Data file

Each plugin has a folder of its own with up to 16 files for its own bytes, `KORG/blechtribe/Plugin/Data/<name>/00.bin` to
`15.bin`: `<name>` is the plugin name with every character other than A to Z, a to z, 0 to 9 and `-` as `_` (`dataFileName` in
the contract). The last argument of `korg.file.read` and `korg.file.write` picks the file; a plugin reaches no other path. Each
file holds at most 32768 bytes (`SCRIPT_DATA_FILE.files` and `.maxBytes`). Both calls work on a copy in RAM: the runtime keeps
one file at a time in a block of the firmware heap (32788 bytes, taken at the first call, kept until power-off;
[measurement](messungen/2026-11-17-plugin-daten-heap.md), German). Another file, the plugin's own or another plugin's, gets the block only once the previous one is on
the card; until then the calls return -1. What a plugin writes before its file is on the card is lost at power-off.

## The BLECH menu on the device

With the BLECHTRIBE patch the Electribe has a screen of its own, "BLECH", at the end of the EDIT ring
after Event (screen 0x2D). It has three levels and looks like Data Util: same font, same places, the same
line `press  [ Enter ]`.

- **In the ring** BLECH is a single page ("BLECH 33/34") after Event, followed as the last page by
  [Blechy](#blechy-the-last-page-of-the-ring) (34/34), then the Pattern menu again. A third page of the patch sits in the
  middle of the ring: SYNC GROUP (16/34, a setting of the pattern, see below) right behind CHAIN REPEAT, the last page of
  the Pattern menu, and before the first page of the Part menu, which now starts at 17. Behind the Part menu's last page (24)
  come CUT (25) and CUT BY (26), then STEP EDIT. That is why the ring counts to 34
  instead of 29; on the blue one to 33 instead of 28 (SYNC GROUP 16/33, BLECH 32/33, Blechy 33/33, the blue one has no
  Sample menu). EDIT left and right page through the ring. With EXIT held at power-on the screen is not there and the
  ring is the firmware's own.
- **In GLOBAL PARAMETERS** PLUGIN RUNTIME follows XY CALIBRATION ("Global 21/21").
- **DATA UTILITY** opens the groups PATTERN, AUDIO, SAMPLE, BLECH and SYSTEM with MENU. EDIT and the main dial
  select a group, ENTER (the MENU key) opens it. EDIT wraps within the group; EXIT returns to that group in the
  group list, another EXIT to the DATA UTILITY ring page. The list opens on the last used group; each group remembers
  its last used function until power-off. The tag stays "Data Util", the counter counts to 5 in the group list and
  only the entries of the group inside it. Korg's file browsers, confirmations and progress pages keep their return routes:
  IMPORT PATTERN returns to its function; EXIT from EXPORT AUDIO's SELECT TYPE returns to the DATA UTILITY ring page. SET INIT PATTERN belongs to PATTERN, the three customization, plugin and
  effect exports to BLECH. On the blue, SAMPLE contains IMPORT SAMPLE, SAMPLE EDIT and EXPORT PCM; on red and Hacktribe it contains
  IMPORT SAMPLE, EXPORT SAMPLE and EXPORT ALL SAMPLE. SYSTEM contains CARD FORMAT (1/3), FACTORY RESET (2/3) and
  SOFTWARE UPDATE (3/3). Groups apply with an active BLECH menu and the full function list. Without a card, Korg's restricted flat list
  keeps IMPORT PATTERN, INITIALIZE PATTERN and FACTORY RESET (1/3 to 3/3), even with an active BLECH menu. EXIT held at power-on keeps Korg's
  flat list. LPF + HPF held at power-on opens the restricted three-function list without a card and Korg’s native
  update start path with a card. The BLECH menu stays inactive in this start mode. Groups do not change Korg's functions.
- **ENTER on the page BLECH** opens the list on the group last left, also after a trip through the other
  menus.
- **ENTER**, the MENU key, opens the list of groups. The tag at the top left says BLECH, the counter counts
  only the groups ("BLECH 2/3", up to 5 with apps), and EDIT pages through them in a circle.
- **ENTER on a group** shows its pages. The tag names the group ("Plugins 3/5"), the counter counts only its
  pages, EDIT pages through them in a circle, the main dial changes the value, WRITE executes or saves.
- **EXIT** always goes one level back (page of a group, list of groups, ring) and from the ring page to the
  main screen. MENU on the main screen returns to where you left the menu, also into a group.
- While the screen is open, plugins see no inputs, so that a plugin that catches keys cannot lock the menu.

The list of the first level holds groups, in this order: the built-in switches first, then the
plugins, then the customization, then the groups that plugins register themselves (`korg.app`), and as the last
page VERSION, which is no group:

| Entry | What is behind it |
|---|---|
| FEATURES | the switches of the built-in functions: MFX 2, PATTERN CONFIRM, TAP MOTION, NOTE ASSIST and, where the set has the patch last-pattern, LAST PATTERN, and where it has the patch stereo-pad (red), STEREO 1 PAD, and where it has the patch tube-curve, TUBE, TUBE DRIVE and TUBE ASYM, plus KEY PADS, FILTER TOGGLE and AUTO SAVE (table below) |
| PLUGINS | ENTER opens the list of the plugins (MANAGE PLUGINS) straight away; see below |
| CUSTOMIZATION | DISPLAY, LED, then PAD COLOR, POWER SAVE and SPLASH where the set has them; see below |
| GAMES | one page per app; appears only if a plugin has registered an app in the group |
| TOOLS | like GAMES |
| VERSION | no group: on top the version of the set the firmware was patched with (in the form `BLECH x.y.z`, from the patch `blech-version`), below it the firmware the menu is built for (HACKTRIBE, KORG RED, KORG BLUE). Behind the firmware it says what the start did with `KORG/blechtribe/Presets/e2sFx.all`: "FX" (loaded, and the IFX and MFX of the parts sent to the DSP again at once, so for example "HACKTRIBE FX"), "FX off" (skipped at the start), "FX fw?" (a file for another firmware) or "FX bad" (a broken file); nothing without a file. ENTER, WRITE and the dial change nothing |

The pages of FEATURES (the tag names the group "Feature"), each with the value ON or OFF, the main dial changes it:

| Page | Value |
|---|---|
| MFX 2 | ON, OFF: MFX 2 on TOUCH SCALE, applies from the next start (the value then shows "ON, RESTART") |
| PATTERN CONFIRM | ON, OFF (see below) |
| TAP MOTION | OFF, ON, ONCE (see below) |
| NOTE ASSIST | ON, OFF (see below) |
| LAST PATTERN | ON, OFF (see below) |
| STEREO 1 PAD | ON, OFF (see below, red only) |
| TUBE | ON, OFF (see below) |
| TUBE DRIVE | 1 to 7 (see below) |
| TUBE ASYM | 0 to 7 (see below) |
| KEY PADS | ON, OFF (see below) |
| FILTER TOGGLE | ON, OFF (see below) |



The pages of the groups:

| Group, page | Value | Effect |
|---|---|---|
| GLOBAL PARAMETERS, PLUGIN RUNTIME | ON, OFF | the plugins of the card on or off, applies from the next start ("OFF, RESTART" shows that it does not apply yet); Blechy is no plugin of the card and stays. Page 21/21 of GLOBAL PARAMETERS, WRITE saves the settings of the BLECH menu |
| PLUGINS, MANAGE PLUGINS | ENTER on PLUGINS leads here without a page in between; the page MANAGE PLUGINS itself (`press  [ Enter ]`) only shows with "No Plugin" when there is nothing to show, and after REMOVE with what it reports, ENTER there opens the list again | ENTER reads the folder `KORG/blechtribe/Plugin/` (up to 64 plugin files; with more, the page LIST FULL with "64 files shown" follows the last plugin, [measurement](messungen/2026-10-30-plugin-liste-64-entfernen.md)) and opens the list of all plugins, one page per plugin (the tag stays "Plugins", the counter counts them, EDIT pages through them in a circle like every other menu). The list looks like the file browser of DATA UTILITY: three rows in the big font with a file icon in front of the name, long names cut with "..", the triangle on the left at the plugin shown, the scroll bar on the right ([measurement](messungen/2026-11-08-plugin-liste-browser.md)). It opens on the plugin shown last; EXIT leads back to the row PLUGINS . The loaded plugins come first, then those of the `*.blech` files that are not loaded, each plugin once (the same name in the file's header and in the loaded block means: the same plugin). A plugin that is only in `e2sPlugin.all` and has no file is listed as loaded and has no description. Parts of the firmware (Blechy and what BLECHTRIBE brings itself) are no plugins and are never listed here, their switches are under FEATURES |
| a plugin of the list | its row: a page with two lines means ON, a blank page OFF (also not loaded or with an error); under the rows in small print `DIV_ZERO L3`, WRITE=ALLOW or what was done | the main dial moves through the list like the file browser of IMPORT SAMPLE and stops at the first and the last, EDIT too, in a circle ([measurement](messungen/2026-11-09-menue-liste-rad.md)). Switching is on the ACTIVE page, the plugin's first page: ENTER on the plugin opens it and the main dial switches right away, no ENTER and no EDIT needed. Down stops the plugin and takes it out of `e2sPlugin.all` (the file is written again without it, also empty when it was the last one), the `*.blech` in the folder stays: the page stays open and shows OFF, the plugin is listed as one not loaded. A plugin without a `*.blech` (only in `e2sPlugin.all`) is only stopped, it would be gone otherwise; WRITE keeps that state over a restart (it does not start then, switched on it runs its start). On an error the error shows with its line; a foreign plugin waits with WRITE=ALLOW for approval (only WRITE allows it, the dial does not). A plugin that is not loaded shows OFF like one switched off: the main dial up on ACTIVE loads it from its file, starts it and writes `e2sPlugin.all` again with it, so it also runs after a restart (a foreign one then waits for WRITE=ALLOW, a broken block reports "rejected", with the plugins of the runtime off "runtime off"), down does nothing. ENTER opens the plugin's pages: ACTIVE, DESCRIPTION, its own pages and REMOVE; EXIT leads back to the plugin in the list |
| Plugin, ACTIVE (the first page) | ON, OFF, `DIV_ZERO L3`, WRITE=ALLOW or what was done | the plugin's state as under its row in the list: the main dial switches it, WRITE saves the state or allows a foreign plugin, as described above |
| Plugin, DESCRIPTION | the plugin's state under the description | the description from the plugin's `*.blech` file (the `//` lines at the very top of the code), as a picture over the whole screen: the name on top, the lines below, the state at the bottom. The main dial scrolls line by line, `^` and `v` show that there is more; ENTER does nothing here. Without a file or without a description it says "no description" |
| Plugin, one page per `korg.menu.add` | the number | the settings of this plugin: the main dial changes it, the plugin gets `menu` |
| Plugin, REMOVE | `press  [ Enter ]` | ENTER asks ("Enter = remove"), a second ENTER takes it out of `e2sPlugin.all` like ACTIVE OFF and then deletes the plugin's `*.blech` from the card (the firmware's `f_unlink`): it is no longer listed, MANAGE PLUGINS reports "removed". For a plugin that is only a file only the file is deleted, for one only in `e2sPlugin.all` only that file is written again. The blue Electribe has no `f_unlink`: there the file stays and MANAGE PLUGINS reports "file stays on card". When the folder changed since the list was opened, nothing is deleted ("folder changed") ([measurement](messungen/2026-10-30-plugin-liste-64-entfernen.md)) |
| DATA UTILITY, BLECH, EXPORT ALL CUSTOMIZATIONS | (empty, `press  [ Enter ]`; the title reads "EXPORT ALL CUSTOM", the whole name does not fit the row) | ENTER or WRITE writes the customization as `KORG/blechtribe/e2sCustom.all`: the same record as the settings file, without the list of plugin checksums, and reports "exported". Nothing reads this file at start yet; copied over `settings.a.bin` the settings loader reads it and the customization is back |
| DATA UTILITY, BLECH, EXPORT ALL EFFECTS | (empty, `press  [ Enter ]`) | ENTER or WRITE writes the presets and modulation types as the firmware holds them in RAM now back into the collection `KORG/blechtribe/Presets/e2sFx.all` (IFX, MFX and modulation from the [Baukasten](glossary.en.md#baukasten)): every entry stays in its place with its `.e2fx` text, which the editor reads back; the checksum is made new. Without a collection file it makes one (entries without text, which the Baukasten skips on load). An existing file only when it was loaded at power-on: "bad e2sFx.all" when it is another or a broken one since, and then nothing is written. Red and blue (Korg's 2.02 with the BLECH set) |
| DATA UTILITY, BLECH, EXPORT ALL PLUGINS | (empty, `press  [ Enter ]`) | ENTER or WRITE writes all loaded plugins as `e2sPlugin.all`, byte for byte as the browser packs them, then saves the settings too (plugins switched off stay off) |
| DATA UTILITY, SAMPLE, EXPORT PCM (blue only) | (empty, `press  [ Enter ]`) | ENTER or WRITE writes the sounds of the blue from its flash as `KORG/blechtribe/PCM/PCM.VSB` (8 MiB) and reports "exported"; the [boot menu](glossary.en.md#boot-menu) of the red needs them to start a blue firmware. "no blue sounds" when the flash holds none |
| GAMES or TOOLS, one app per page | ENTER=OPEN | ENTER or WRITE opens the app ("Apps and the display"); if the plugin is OFF or has failed, the value shows OFF or FAULT |
| CUSTOMIZATION, DISPLAY | ENTER | opens the pages of the display light; EXIT goes back to DISPLAY |
| DISPLAY, BACKLIGHT HUE, SAT, BRIGHT | HUE 0 to 95, SAT and BRIGHT 0 to 15 | colour of the display light: HUE goes once round the colour wheel (16 steps to each of red, yellow, green, cyan, blue, magenta and the way between), SAT is the saturation, BRIGHT the brightness; what is stored stays red, green, blue at 0 to 15 each; with nothing set it shows STOCK (the firmware's white), full brightness without saturation is STOCK again; a step that would give the same colour jumps to the next one that changes it; applies at once; after WRITE the display lights in the channels of the colour at power-on (a channel is on when it is at least half as strong as the strongest one, so HUE 15, SAT 13, BRIGHT 14 starts yellow, not white), on the red unit before the start image, on the blue one shortly after it appears, the steps in between once the menu has loaded ([measurement](messungen/2026-10-29-hintergrundlicht-beim-start.md)) |
| DISPLAY, INTENSITY | 0 to 15 | brightness of the display light over all three colours, the mix stays; 0 is no light, 15 the full colour; applies at once |
| DISPLAY, DISPLAY INVERT | OFF, ON | inverts the display: light dots dark and dark dots light (command `0xA7` to the display chip, `0xA6` restores); applies at once; ON is the default (a light trail on a dark screen smears less than a dark one), a settings file from 1.2 without it keeps OFF |
| DISPLAY, LOAD METER | OFF, ON | shows the main processor's load in percent on the main screen, left of the card symbol (0 to 99, once a second): the share of time it does not sleep in its idle loop. If it does not sleep at all in that second, `OL` (overload) is shown instead of 100. Not in the menu, in the firmware's windows or with an app open; applies at once; OFF is the default. ON is kept in byte 7 of the settings file (version 4), [measurement](messungen/2026-11-14-energie-befunde.md), German |
| DISPLAY, BATTERY % | ON, OFF | shows the battery charge in whole percent with `%` (0 to 100 %) on the main screen, right before the battery symbol, only on battery and only with Global BATTERY TYPE Alkali; nothing on mains power or with Ni-MH. The value is smoothed, a short dip barely changes it. The mapping follows a discharge curve measured on a device (Alkali, POWER SAVE on; 100 % with fresh cells, a stretch in the middle is estimated). Not in the menu, in the firmware's windows or with an app open; applies at once; ON is the default. OFF is kept in byte 7 of the settings file (version 4). While the number is shown the card symbol moves left of it on the main screen (columns 94 to 99, LOAD METER before it); without the number (mains, Ni-MH, OFF) and in the menus it stays where it was, [measurement](messungen/2026-11-16-batterie-prozent.md), German |
| CUSTOMIZATION, POWER SAVE | ENTER | opens the pages for power save (DISPLAY LIGHT and LED DIMMING act on battery only, IDLE SAVE with ON on mains power too); EXIT goes back to POWER SAVE |
| POWER SAVE, DISPLAY LIGHT | STOCK, 1 to 15 | the display light in power save: STOCK is the firmware's dimming, 1 to 15 the own colour, 1 lights at 3 of 15, 15 full |
| POWER SAVE, LED DIMMING | 0 to 5 | how bright the pad, key and knob LEDs stay in power save: 5 not dimmed, 1 darkest (the LEDs still light), 0 off, each stage visibly brighter than the one below (a curve for the eye, not a linear scale), 2 is the default; the knob LEDs with KNOB LEDS ON like all others; applies at once, WRITE keeps it |
| POWER SAVE, IDLE SAVE | OFF, ON, BATTERY ONLY | with no touch the display light and the LEDs dim to 75, 50 and 25 % after 2, 3 and 4 minutes and go dark after 5: with ON on mains power and on battery, with BATTERY ONLY on battery only. With BATTERY ONLY the device stays awake on the adapter, plugging it in wakes a dimmed device at once, pulling it starts the 2 minutes again. Keys, pads, knobs, the encoder, the touchpad, the power key, MIDI notes and CCs (not the clock), PLAY and recording (not pause), remote commands, `korg.pressKey` and `korg.system.keepAwake()` keep the device awake. The first press of a key or pad, an encoder step or a touchpad touch while dimmed or dark only wakes it and is swallowed whole (press and release, the touchpad until it is let go); what was already held keeps reaching the firmware until it is let go. A knob wakes and acts at once as always (KNOB MODE decides). Never brighter than the firmware's power save, the test mode goes first. BATTERY ONLY is the default without a settings file, a file from before keeps its ON or OFF; OFF is kept in byte 7 of the settings file (version 4), BATTERY ONLY in bit 7 of byte 6 (version 6). [measurement](messungen/2026-11-14-energie-befunde.md), German |
| CUSTOMIZATION, LED | ENTER | opens the pages of the lower LEDs; EXIT goes back to LED |
| LED, BOTTOM LEDS | METER, COLOR, OFF | the four lower RGB LEDs: METER is the level meter, COLOR a fixed colour, OFF dark; applies at once |
| LED, LED HUE, SAT, BRIGHT | HUE 0 to 95, SAT and BRIGHT 0 to 15 | colour of the lower LEDs for COLOR, set like the display light; with METER the level sets the brightness of this colour while no meter colour is set; STOCK means the firmware's colours; applies at once |
| LED, METER STILL, LOW, MID, LOUD | STOCK, WHITE, RED, GREEN, BLUE, YELLOW, CYAN, PINK (STILL and LOUD: RAINBOW, STILL also OFF) | the colour of the level meter per zone, split as in the firmware: STILL without level, LOW, MID, LOUD; STOCK is the firmware's colour (white, blue, green, red); STILL and LOUD also have RAINBOW, the colour turns smoothly through red, green and blue: STILL once round in about 3.5 s, LOUD once a bar at the tempo of the pattern (about 1.9 s at 128 BPM); STILL OFF keeps the still meter dark |
| LED, KNOB LEDS | ON, OFF | the LEDs behind the knobs VALUE, SAMPLE/OSC, CUTOFF, MOD TYPE and IFX TYPE: ON as in the firmware, OFF keeps them dark, everything else stays; applies at once, WRITE keeps it (bit 6 of byte 5 of the settings file means OFF); ON without a file; EXIT at power on: as in the firmware; only where the set has the patch pad-colors; hacktribe, red and blue, checked in the emulator, not on the device ([measurement](messungen/2026-11-12-knopf-leds.md), German) |
| CUSTOMIZATION, PAD COLOR | ENTER | opens the pages of the pad colours; only where the set has the patch pad-colors |
| PAD COLOR, PAD COLOR | RED, BLUE, PINK | the colour the pads use for what the firmware shows in red (a part plays, a pad is held, a step); applies at once, WRITE keeps it; RED is the default. Only where the set has the patch pad-colors. A step that holds on the note of the step before it through TIE lights as in the firmware. |
| PAD COLOR, SELECT COLOR | RED, BLUE, PINK | the colour of the selected part, never the one of PAD COLOR; when both light, the pad shows the third colour; BLUE is the default. In SEQUENCER mode the pad of the selected part swaps the colours of its step: empty in SELECT COLOR, one note in the colour of OVERLAP, a chord in PAD COLOR |
| PAD COLOR, OVERLAP | AUTO, RED, BLUE, PINK | the colour of a pad that is lit and selected at once; AUTO is the third colour, neither PAD COLOR nor SELECT COLOR |
| CUSTOMIZATION, SPLASH | ENTER | opens the three pages of the start image; EXIT goes back to SPLASH. Only where the set has the splash editor |
| SPLASH, SPLASH IMPORT | ENTER, dial, ENTER, EXIT | first shows only the entry (`press  [ Enter ]`), like SPLASH RESET; ENTER opens the file browser, EXIT closes it and stays on SPLASH IMPORT. The browser shows the `.bmp` files in `KORG/blechtribe/Media/` except `splash.bmp` (the copy of the start image in use) like the file browser of IMPORT SAMPLE (three rows, the name without `.bmp`, a name of more than 11 characters cut to 11 with "..", the counter in the header counts the files, without a file it says NO .BMP FILE; no subfolders, no names starting with a dot like the `._` files of macOS), the dial steps through them in the order of the folder. ENTER reads the file shown (128 x 64 pixels, 1 bit per pixel, not compressed; the darker colour is drawn) and stores it as the start image like WRITE in the splash editor; shown from the next start; then the browser closes and the entry says "loaded". Says "loaded", "no .bmp file" or "not 128x64 1 bit" (then nothing changes). On the red and the blue Electribe |
| SPLASH, SPLASH DRAW | ENTER | opens the splash editor (a page of the Global screen that only this page reaches): the dial moves the cursor left and right, with SHIFT held up and down, MENU flips the pixel and, held, paints its new colour wherever the cursor goes, WRITE saves, EXIT leaves the editor. Only where the set has the splash editor |
| SPLASH, SPLASH RESET | ENTER | drops the stored start image (import or editor); from now on and at every later start the firmware's own start image comes back, the page says "original back". Only where the set has the splash editor |
| FEATURES, PATTERN CONFIRM | ON, OFF | ON: a pattern chosen with the dial while playing waits for MENU (ENTER) and starts at the end of the sequence; OFF: the firmware as without the pattern switch patch; applies at once, ON is the default (also without a file); OFF is bit 2 of the flags in the settings file The MENU key shows where to press: it blinks while a pattern is only viewed (VIEW:, also stopped with unsaved changes) and is lit once it is confirmed (NEXT:), up to the switch; then it is as the firmware had it. While a pattern is viewed or confirmed, the pads and, after EDIT, the info texts (OSC, Pitch and so on) show that pattern ([measurement](messungen/2026-10-25-pattern-ansicht.md)). The pads then belong to that pattern and have their own colour: PART MUTE switches its mutes, which it takes along at the switch ([measurement](messungen/2026-10-29-vorschau-pads.md)). The first press on a pad copies the part into the playing pattern with Copy Part, unmuted, without a switch; from then on its pad mutes it there ([measurement](messungen/2026-10-30-vorschau-part-reinholen.md)). |
| Ring, CUT and CUT BY | OFF, 1 to 16 | two pages behind the Part menu's last page (25/34 and 26/34, on the blue one 25/33 and 26/33), before STEP EDIT; the tag says "Part", the selected part shows at the bottom left as in the Part menu. Every part has its own CUT and CUT BY, the main dial sets the value of the selected part, you pick another part with its pad. When a part with CUT 3 plays a note, every other part with CUT BY 3 goes quiet, whether the note comes from the sequencer, a pad, Gate Arp or MIDI. That way a closed hi-hat cuts off the open one. A part never cuts itself; when the cut part plays on the same step, its own note still sounds. OFF (0) cuts nothing and is cut by nothing. Both values belong to the pattern: WRITE opens the pattern write, they stay after another pattern and after power-off. On both Electribes; with EXIT held at power-on the pages are not there and nothing is cut. Idea from [#858](https://github.com/KuhlerBuhler/kuhlers-gelumpe/issues/858), [measurement](messungen/2026-12-07-cut-gruppen.md) (German) |
| Ring, SYNC GROUP | OFF, 1 to 999 | a page of its own in the ring (16/34), right behind CHAIN REPEAT, the last page of the Pattern menu, and before the Part menu (EDIT right from there, EDIT left from the first page of the Part menu; the tag says "Pattern"), on both Electribes ([blue](messungen/2026-10-24-blau-sync-group.md)): the sync group of the pattern in RAM; the main dial changes it, WRITE opens the pattern write as on the Pattern menu's pages, it is saved with the pattern. While a pattern plays, another pattern of the same group chosen with the dial starts at the end of the sequence without MENU (NEXT: below), one outside the group waits for MENU as always; stopped, the dial loads a pattern of the group at once even when the pattern has unsaved changes ([measurement](messungen/2026-10-25-sync-ungespeichert.md)); switching between two patterns of one group carries the state of the pattern that played, changed or not: part mutes and part sound (sample, filter, modulation, pitch, amp, IFX and the other part values), tempo, swing, level, the MFX pad with HOLD, also back; the effect types MFX 1 and MFX 2 stay the new pattern's; the patterns of a group play as one (in RAM only). Steps, motion, length, beat, key, scale and chord set stay the new pattern's. OFF (0) is no group, nothing carried |
| Pattern menu, BEAT | 8, 16, 32, 8 Tri, 16 Tri | the wheel walks this order, the pattern keeps Korg's numbers (0 16, 1 32, 2 8 Tri, 3 16 Tri) and 4 for 8, old patterns keep their value; the new value `8` makes every step an eighth note: the pattern runs twice as long, at 160 BPM like BEAT 16 at 80 BPM, MIDI clock and the TAP LED stay at the real tempo, with an external clock 12 pulses per step; it is saved with the pattern; Gate Arp, export and slices follow the step; on Korg's firmware without BLECHTRIBE such a pattern runs one step every 2 ms; red and blue ([measurement](messungen/2026-10-29-beat-achtel.md)) |
| FEATURES, TAP MOTION | OFF, ON, ONCE | ON: TAP switches the recorded motion sequence of the selected part on and off, TAP held longer than 0.3 s switches only while held and back on letting go; ONCE: a motion TAP switched on plays to the end of the pattern and goes off; OFF: TAP is the firmware's tap tempo again; applies at once, ON is the default (also without a file); OFF is bit 3, ONCE bit 5 of the flags in the settings file (bit 3 wins) |
| FEATURES, NOTE ASSIST | ON, OFF | ON: in KEYBOARD mode the pads of the notes that fit light up faintly pink after a note, the better they fit the brighter (unison and fifth, then thirds, fourth and a step of the scale, then sixths); stopped or paused they stay, while the pattern plays they fade, the dim ones first; in CHORD mode (scales of seven notes) the pads show the same way which chords follow well; OFF: the pads as in the firmware; applies at once, ON is the default (also without a file); OFF is bit 4 of the flags in the settings file |
| FEATURES, LAST PATTERN | ON, OFF | ON: at power-on the Electribe opens the pattern that was selected before switching off; OFF: it starts with 001 as in the firmware, the kept number stays for a start with ON; applies from the next power-on, WRITE keeps it (bit 3 of byte 5 of the settings file means OFF); without a file ON; EXIT at power-on: 001; red and blue, where the set has the patch last-pattern |
| FEATURES, STEREO 1 PAD | ON, OFF | ON: a stereo sample takes only its own pad and plays there on one voice, the pad next to it plays its own sample; OFF: as in the firmware, a stereo sample on pad 1, 3, ... also takes the next pad; applies at once, WRITE keeps it (bit 2 of byte 5 of the settings file means OFF); ON without a file; EXIT held at power-on: as in the firmware; only where the set has the patch stereo-pad (red) ([measurement](messungen/2026-10-29-stereo-ein-pad.md)) |
| FEATURES, TUBE | ON, OFF | ON: a tube curve (a 12AX7 differential pair as in the Valve Force stage of the ESX/EMX, symmetric) replaces Korg's fixed soft clipper on the master output, with a gentle lowpass (softer highs, more at higher TUBE DRIVE: 16 to 8 kHz), also on the recording; OFF: Korg's clipper bit for bit; applies at once, WRITE keeps it (bits 5 to 7 of byte 7 of a version 4 settings file: 0 OFF, 1 to 7 ON at that TUBE DRIVE); OFF without a file; only where the set has the patch tube-curve (hacktribe, red, blue), checked in the emulator and the QEMU DSP core, not on the device ([measurement](messungen/2026-11-20-roehrenkurve.md), German) |
| FEATURES, TUBE DRIVE | 1 to 7 | how hard the output drives the curve (grid voltage at full scale 0.05 to 0.8 V), default 5; full scale stays full scale; applies at once; can be set while TUBE is OFF and applies at the next ON, it is saved only with TUBE ON |
| FEATURES, TUBE ASYM | 0 to 7 | how much softer the positive half meets the curve (0 symmetric, 7: 31.5 % less gain); like a real tube stage it adds even harmonics and a small signal-dependent DC offset; default 4; applies at once, audible with TUBE ON; WRITE keeps it in bits 5 to 7 of byte 4 of a version 5 settings file (TUBE ASYM xor 4, so the default 4 needs none), which BLECH up to 1.4.7 does not read |
| FEATURES, KEY PADS | ON, OFF | ON: KEYBOARD held + pad sets the KEY (chromatic in pad order: pad 1 C to pad 12 B, pads 13 to 16 transpose the parts with SCALE MODE ON and the keyboard by -1, 0, +1 or +2 octaves, pad 14 is no shift as after power-on), the firmware's value window shows it; OFF: the pads as in the firmware (KEYBOARD + pad 13 silently selects part 13); applies at once, WRITE keeps it (bit 4 of byte 5 of the settings file means OFF); ON without a file; hacktribe, red and blue, checked in the emulator, not on the device ([measurement](messungen/2026-11-07-key-pads-eingebaut.md), [layout](messungen/2026-11-08-key-pads-chromatisch.md), German) |
| FEATURES, FILTER TOGGLE | ON, OFF | ON: SHIFT + LPF, HPF or BPF turns the filter of the selected part off and on again, with the type the key had last; OFF: SHIFT + filter key as in the firmware; applies at once, WRITE keeps it (bit 5 of byte 5 of the settings file means OFF); ON without a file; hacktribe, red and blue, checked in the emulator, not on the device ([measurement](messungen/2026-11-08-filter-toggle-eingebaut.md), German) |
| FEATURES, AUTO SAVE | ON, OFF | ON: leaving GLOBAL PARAMETERS (or PLUGIN RUNTIME behind it) after changing a value there saves the Global values with the same request WRITE sends there (the firmware shows its "Writing..." window for about a second, as after WRITE); leaving the BLECH menu after changing a setting writes the settings file as WRITE does; nothing changed means nothing is written, patterns stay with WRITE; OFF: only WRITE saves, as in the firmware; acts at once, ON is the default (also without a file); OFF is bit 7 of byte 5 of the settings file, a BLECHTRIBE before 1.5 rejects a file with that bit; switching AUTO SAVE itself off is kept by WRITE only ([measurement](messungen/2026-11-09-auto-save.md), German) |
| DATA UTILITY, PATTERN, SET INIT PATTERN | FACTORY, 1 to 250 | the pattern DATA UTILITY > PATTERN > INITIALIZE PATTERN takes as its template; FACTORY is the firmware's template; applies at once and stays after switching off (Global byte 247, no WRITE needed); only where the set has the patch init-pattern (red) ([measurement](messungen/2026-10-28-init-pattern.md)) |

**Working...** What takes noticeable time in the BLECH menu shows the firmware's "Working..." window, like Korg's own save: opening the plugin list, ACTIVE ON and OFF, EXPORT ALL EFFECTS, WRITE, SPLASH IMPORT and SPLASH RESET, IMPORT SAMPLE on the blue, and reading the card after it is put in. The plugin list takes longer in proportion to the number of files in the `Plugin` folder: the firmware reads the header of each file at its entry in the folder, without looking up its path again (in the emulator 1, 10, 30, 60 files: 5, 23, 46, 90 blocks read, 20, 38, 60, 106 ms; source: emulator measurement, without card wait time).

**PATTERN CONFIRM, stopped with unsaved changes.** With PATTERN CONFIRM on, the pattern edited and not saved, and nothing
playing, the dial does not load at once but browses as during play: `VIEW:` blinks, MENU (ENTER) loads the chosen pattern
(with a MIDI program change), EXIT sets the number in RAM back and keeps the edit. STOP and PLAY end browsing without
loading, PLAY then plays the edited pattern. Pad select and MIDI program change still switch directly. While something is
pending the firmware ignores WRITE; after EXIT, WRITE saves the edit to its own slot. Without an edit one click loads at
once as in Korg's firmware, and so does PATTERN CONFIRM OFF. "Unsaved" means the pattern in RAM differs from its slot in
the RAM bank. Measured in the emulator, not on the device (details in the German page).

Feedback ("saved", "no card", "imported", "2 exported" and so on) replaces the value of the page until you
turn the main dial or change the page. The firmware's third line (the unit behind a value) starts in
column 28 of the value line on every screen, so any value wider than one or two characters runs into it.
The menu therefore never uses it. What a page says goes into the value, which holds about 14 characters;
the title holds about 18.

On the page PLUGIN RUNTIME, the pages of FEATURES, the pages of CUSTOMIZATION, and for the approval of foreign plugins, WRITE (with AUTO SAVE also leaving the menu after a change) saves the settings to `KORG/blechtribe/settings.a.bin` and `settings.b.bin`, which take turns with a generation number. Nothing is written to the flash. Layout, 24 to 280 bytes:

- Tag `GSET`, version, count of allowed checksums, generation, switches, the word for the customization, the checksums of the allowed foreign blocks, CRC-32. One byte carries METER LOUD RAINBOW in bit 0 (a BLECHTRIBE before 1.3 rejects a file in which it is set).
- Version 3 is the base form. Version 4 is written when LOAD METER is ON or IDLE SAVE or BATTERY % is OFF (byte 7 is then a second byte of switches and the count is byte 6 alone), version 5 when TUBE ASYM differs from its default, version 6 with IDLE SAVE BATTERY ONLY (bit 7 of byte 6, the count then is bits 0 to 6; BLECHTRIBE before 1.5 does not read it, 1.4.10 reads up to version 5). A version above 6 (up to 31) is read like version 6 and whatever it has more is ignored; length and CRC have to be right. A BLECHTRIBE that does not read the version takes the other copy or the defaults.
- The checksum list holds at most 64 entries. For every plugin switched off it holds the inverted checksum, which an older BLECHTRIBE reads as a checksum that never matches ([measurement](messungen/2026-10-18-plugin-bleibt-aus.md), German). When the list is full, the oldest entry that belongs to no loaded plugin drops out first (a plugin no longer on the card, or an older build of one), otherwise an approval drops the oldest entry of all; a marker that finds no room is missing and the plugin runs again after a restart.
- Files of version 2 (at most 16 entries) and version 1 without the word are still read and written in the new form at the next WRITE.

Without a file, without a card or with a damaged file the defaults apply (everything on, customization at
the firmware's values). The page reports "saved", "no card", "card protected", "folder missing" or "write
error". Nothing is written to the flash.

**Customization:** what is visible on the device applies as soon as you turn the dial, so the menu is the
preview; only WRITE remembers it for the next start. The firmware keeps its own switches: Power Save (lower
LEDs off, display light dimmed) stays as the firmware does it, a plugin that holds the LEDs (`korg.ledHold`)
keeps them, and with EXIT held at power-on everything is as in the original. The firmware's colours are the
default (all levels 0). Measurements and limits: [customization](messungen/2026-10-14-blech-anpassung.md)
(German).

The splash screen switch is missing on purpose: the splash screen is drawn for about 290 ms before the card
is readable, so a setting from the card can no longer change it.

## Blechy, the last page of the ring

Blechy, the run-down nose creature, is no plugin. He is built into BLECHTRIBE and has the **last page of the
firmware's EDIT ring**: after Event and BLECH, before the Pattern menu ("34/34"; on the blue one
"33/33"). From the Pattern menu you reach him with EDIT left on its first page. On the page he stands there at once, live: no submenu, no `press  [ Enter ]`,
the whole display is his (the page number is not visible).

- **Like any page of the ring:** EDIT left goes to BLECH, EDIT right to the Pattern menu, EXIT to the main
  screen. The main dial, MENU and WRITE change nothing on his page (the main dial does not page through the
  firmware's own ring pages either). Measured in the emulator ([measurement](messungen/2026-10-15-blechy.md),
  German).
- **He waves.** When you land on the page he stands there. About a second later he waves once: the hand swings
  back and forth every 220 ms for 1.76 s (four full swings), then he stands again. Once per landing: page away and
  back and he greets you again. The second is a choice, not a measurement on the device: short enough to read as
  a greeting, long enough that he is not already in mid-motion when the screen changes and you see him as a
  standing picture first. If you tap him during the wait, the anger comes first and the greeting after it. The two
  wave pictures (`blechy-wave-1.png`, `blechy-wave-2.png`) are derived from the calm pose, only the right arm and
  the hand differ (`tools/art/make_blechy.py`).
- **He walks.** After the wave he walks slowly across the display, one pixel every 120 ms (about 10 s from one edge to the
  other) and back, with the walking picture (`blechy-walk.png`); he stands for a second at each edge and turns round. While
  walking he sinks one row every two pixels, the one walking picture allows no more of a step. Where he stands, a tap
  (angry) and stroking (happy) work too, and he walks on afterwards.
- **He talks.** Now and then, when he has reached an edge, he stops for 3.5 s and says something in a speech bubble, on the side
  that has room: at the left edge to his right, at the right edge to his left. The first bubble comes after a little over
  12 s, then every 20 s or 30 s (8 s plus 0 to 8 s of chance after the last, plus the walk to the next edge). The lines come in
  turn: "yo, na du?", the favourite tempo (the most played one, counted per beat; until something was played, the fixed line
  "mein Tempo ist 150 bpm"), how long it has been going ("Spielt seit n min" since the first PLAY, otherwise "Läuft seit"
  since power-on, seconds under a minute), "Blech ist mein Ding", "bisschen mehr Bass?", "nicht so doll
  tippen", "Schranz ist Liebe". All in the own font (5 by 7, ASCII and ä, ö, ü). The waits, the walking speed
  and the texts are a choice, not tried on the device.
- **PLAY.** When you press PLAY he walks briskly (two pixels every 70 ms) to the middle, a little left of it so that there is room
  beside him for the bubble, says "ich hör mir das kurz an" (2.8 s), stands a moment and then dances as long as the pattern
  plays, one picture per eighth. STOP ends the dance and he walks again.
- **Tap and stroke:** a tap on the touchpad near him makes him angry, stroking makes him happy. The numbers (tempo, play
  time) live in RAM only and start again with every start.
- **No plugin of the card:** he is neither under GAMES nor under PLUGINS, not counted, not written by EXPORT ALL PLUGINS,
  and cannot be switched off. He needs no card and no `e2sPlugin.all`, and runs with the setting PLUGIN RUNTIME on OFF too.
  With EXIT held at power-on he is absent (and the page with him): the ring is the firmware's own.
- **Inputs:** on his page the plugins of the card see only the touchpad (the key and the position), everything else
  goes to the firmware alone, and a plugin cannot catch a key there: EDIT and EXIT always work.
- **Built in means:** his block (9940 bytes, an ordinary API 6 plugin block, compiled by the editor and checked in
  the browser, `tools/blechy-build.mjs`) lies in the firmware image at `0xC0184000` and stays there. The loader
  puts only his entry and his variables into the pool not the block. At start BLECHTRIBE loads
  him before the card, registers him as a hidden app (entry 0 of the table, in a group no menu lists) and runs his
  body. Opening and closing follow the page: as soon as the firmware shows it he gets `open` and the display, when
  it shows anything else, `close`. The source stays `data/script/blechy-source.mjs`, even though he is no example
  plugin any more. 

## The example plugins

The catalog of the Plugins page (source `data/script/presets.mjs`) holds apps and background plugins. The table shows the first ten apps, the others follow below it. They have run in the emulator of
the plugin runtime (browser VM), nothing of them is checked on the device. `test/script-plugins.test.mjs` plays each one
with input. The cost is the most expensive handler in cost units, counted in a run with input; the time next to it is
**derived**: the Snake frame with 542 units took 0.103 ms in the emulator, so the 0.5 ms warning line is about 2630
units. Every app stays below it, the tests check that. On the device the time per unit may differ.

| App | Group | Controls | Block | Most expensive handler |
|---|---|---|---|---|
| BLECH Clicker | GAMES | every pad press adds one, the crystal shakes; the count is kept with `korg.store` | 1720 bytes | 1041 units, 0.20 ms |
| Set-Timer | TOOLS | big mm:ss, h:mm:ss from one hour; key 1 starts, key 4 resets (press twice) | 1996 bytes | 2434 units, 0.46 ms (drawing the digits); 201 with no change, nothing per frame while closed |
| Snake | GAMES | Part left and right turn | 1180 bytes | 2215 units (opening), frame 537 |
| Tetris | GAMES | Part left and right move, Edit right turns, Edit left held drops faster, any key restarts after game over | 3772 bytes | 2305 units, 0.44 ms |
| Game of Life | GAMES | the touchpad sets cells, key 1 starts and pauses (LED), key 2 one step, key 3 clears, key 4 fills at random | 2184 bytes | 2484 units, 0.47 ms |
| Pong | GAMES | paddle by touchpad (height of the finger), Part left up, Part right down, encoder; first to 9 wins; ball and bot move on every second frame only, otherwise the slow display hardly shows the ball | 2120 bytes | 1221 units, 0.23 ms |
| Simon | GAMES | the 16 pads light a sequence (a step 0.72 s, a little shorter every fourth round, never below 0.4 s), you play it back, one more step each round; the display shows the round, the step and what to do; a wrong pad ends the game, TAP or a pad restarts | 2268 bytes | frame at most 1673 units (game over), opening 1644 |
| Mandelbrot | GAMES | a finger on the touchpad pans, Part right and the encoder zoom in, Part left out, keys 1 and 2 set the iterations (8 to 64), TAP resets | 2436 bytes | 2135 units, 0.41 ms |
| GIF Player | TOOLS | plays `GIF00.E2G` to `GIF99.E2G` from the card: the encoder picks the file, Part left and right halve and double the speed (25 to 400 %), TAP pauses; a missing file is said. For trying animations on the display, a frame stays at least one runtime frame (40 ms) | 972 bytes | frame 3762 units, about 0.72 ms (the picture alone 3086), above the warning line of 0.5 ms |
| Image Viewer | TOOLS | shows the start images (`.bmp`) and loading animations (`.blla`) in `KORG/blechtribe/Media/`. It starts with the list `IMAGES n` and `ANIMATIONS n`, the encoder or Part picks, MENU opens, MENU inside goes back. IMAGES: the encoder and Part page round, name and place stay at the top for two seconds, TAP keeps them. ANIMATIONS: the encoder picks the file, Part goes one picture on and back, TAP plays and pauses; playing shows a picture every 96 ms, Part halves and doubles that (48 to 384 ms), after the last picture comes the first. `NO IMAGES`, `NO ANIMATIONS`, `NO CARD`, a broken file shows its name and `BAD FILE` | 2260 bytes | frame while playing 4620 units, key press 4697 (the whole picture 3086 of it), derived above the warning line; measured in the emulator at most 0.35 ms (jump to picture 255 of a `.blla`), card time not counted |

**Set-Timer** is meant for use in a set. Its clock is `korg.millis()`, which the runtime keeps current every frame,
also while the app is closed. It subscribes only to `play`, the keys, `open` and `close`: closed it costs a few
operations per key and nothing per frame (an app only gets `frame` while it is open), open it redraws only the digits
that changed. The first PLAY (the transport going to play) starts it, after that it just counts: PLAY and STOP change
nothing, it never calls `korg.play`, `korg.stop` or `korg.led` and does not read the pads. Keys 1 and 4 only count while
the app is open. After a reset it waits for a PLAY again, which needs a STOP before it (the event comes with the
transition). It has no storage: it does not count while switched off or set to OFF in the menu, a restart begins at 0.

**Game of Life** keeps a row of the grid (32 cells) as one 32-bit number and computes the next generation of all 32 cells
of a row at once with bit operations. The picture is caught up cell by cell, the next generation only starts when it has
caught up, so every frame stays small. **Mandelbrot** uses 14 fractional bits (1.0 is 16384), the integer arithmetic of the
VM is enough, no floats needed; the picture comes in four passes of blocks 8, 4, 2 and 1 pixel wide, and a pixel that
needs more than the rest of a frame is continued in the next one. The first pictures are up after one to three seconds,
the full picture takes about 3400 frames (a little over two minutes, counted in the emulator); every input starts again at
the coarse pass. Zoom goes up to 7, deeper than that the 14 bits do not reach.

**BPM Glide** needs API 18 and runs in the background. It
glides the tempo to the stored tempo of the pattern that comes next, so the change does not jump. Two pages in the BLECH
menu switch the two ways on (1) and off (0), both are on, `korg.store` keeps the setting. GLIDE CHAIN: while the playing
pattern chains on (Chain To, CHAIN MODE on), the tempo glides from the tempo at the start to the stored tempo of the next
pattern, spread over length times Chain Repeat; the last step reaches the new tempo. It reads the chain at the first step
after PLAY or a pattern change, because only then does the firmware have the new pattern in RAM. STOP sets back the tempo
the pattern started with. GLIDE SWITCH: once MENU confirms a pattern picked on the dial while playing (`NEXT:` below), the
tempo glides from the tempo at that moment to that pattern's stored tempo, spread over the step of the confirmation and the
steps left until the sequence end, where the firmware switches: confirmed at step 1 over the whole pattern, at the half
over the second half. The plugin sees the confirmation through `korg.nextPattern` (API 18) at every step; browsing alone
(`VIEW:`) does not count, and with PATTERN CONFIRM OFF there is nothing to see. A confirmed pattern wins over the chain, as
in the firmware. When EXIT takes the confirmation back, the chain glides on; without a chain the tempo goes back to where it
was before the confirmation. A new confirmation starts again from the tempo at that moment. STOP applies a confirmed pattern
at once like the firmware, with its tempo. Because `korg.tempo` sets the tempo of the pattern in RAM, it counts as an
unsaved change until STOP. Checked in the simulator (`test/script-bpm-glide.test.mjs`), not on the device.
In BLECHTRIBE 1.5 BPM Glide is built in: BLECH > FEATURES > GLIDE CHAIN and GLIDE SWITCH (OFF by default, saved with the
BLECH settings), same rules, only the pattern that really plays counts. The plugin stays in the catalog for older firmware;
do not run it on 1.5 as well, or both set the tempo.

**Momentary Mute** (modelled on the Korg ESX) needs API 15
and runs in the background. Mutes change only while PART MUTE is held: with PART MUTE held, a pad switches its part off or
on again, and the pads show the mutes. With PART MUTE released, the pads play as in TRIGGER mode and show what TRIGGER
shows. The firmware does all of it: PART MUTE switches its pad mode on the press and keeps it after the release (measured
in the emulator). On the release of PART MUTE the plugin presses TRIGGER for the firmware with `korg.pressKey`, nothing
more; it holds no keys and no pads. The TRIGGER key lights afterwards, because the firmware is in TRIGGER mode. SHIFT +
PART MUTE stays the firmware's, and another mode key pressed while PART MUTE is held keeps its mode. The page MOMENT MUTE
in the BLECH menu switches it on (1) and off (0: PART MUTE stays a mode as without the plugin), `korg.store` keeps the
setting. Checked in the simulator (`test/script-moment-mute.test.mjs`) and in the emulator
(`tools/emu/plugin_catalog15_cases.py`, Hacktribe, red, blue), not on the device.



**Gate Hold** uses API 15 and runs in the background. In Gate Arp mode
the note stays where the finger first touched the touchpad: `korg.touchLockX` holds the X the firmware sees, Y stays the
finger's. When the finger moves on, X from left to right picks the pattern's Gate Arp rhythm (the GATE ARP page of the
Pattern menu, 0 to 49) with `korg.seq.setPatternValue`. Lifting the finger puts back the rhythm the pattern had; a pattern
change with the finger down remembers the new pattern's. The touchpad mode is the firmware's until another mode key comes
(measured in the emulator, [measurement](messungen/2026-11-03-plugin-api15.md), German): GATE ARP turns Gate Arp on,
MASTER FX and TOUCH SCALE end it, SHIFT + GATE ARP and SHIFT + MASTER FX only open their menu page. The plugin follows
those keys; in Master FX and Touch Scale the touchpad is left alone. The page GATE HOLD in the BLECH menu switches it on (1)
and off (0). Plugins run once per frame (40 ms): a finger move in the first 40 ms after touching down can still reach
the firmware (derived). Checked in the simulator (`test/script-gate-hold.test.mjs`) and in the emulator
(`tools/emu/plugin_catalog15_cases.py`, Hacktribe, red, blue), not on the device.



**Step Copy** uses API 15 and runs in the background. It copies the steps of one bar (16 steps) of the pattern that plays
into another bar, so a figure recorded once does not have to be played in again. A pattern is 1 to 4 bars long. Three pages
in the BLECH menu: STEP COPY FROM (source bar, 1 to 4), STEP COPY TO (target bar 1 to 4, 0 is every bar after the source up
to the pattern's length) and STEP COPY (1 copies the selected part, 2 all 16 parts, 0 nothing). The copy runs when the dial
has rested on 1 or 2 for 0.6 s, so the values passed on the way copy nothing; to copy again turn to 0 and back. What is
copied: per step on or off, note places (all four, so chords too), velocity, gate and trigger, with
`korg.read.patternBytes` and `korg.seq.writeSteps`. A target bar beyond the length lengthens the pattern to that bar
(`korg.seq.setPatternValue`, the Pattern menu's LENGTH setter); "every bar after" stays within the length. A source bar
beyond the length, or the same bar as source and target, copies nothing. **Not copied:** the motion sequence (the API reads
motion bytes but has no call that writes them) and the part values. Nothing is saved: WRITE stores the pattern as always.
Stock firmware: the page list measured in this project ([key combinations](tastenkombinationen.md), German) has COPY PART
(Part Util 1/4) and CLEAR SEQUENCE, but no copy of a bar inside a pattern. Checked in the simulator
(`test/script-step-copy.test.mjs`) and in the emulator (`tools/emu/plugin_catalog15_cases.py`, Hacktribe, red, blue), not on
the device.

**303Pattern** (from the community) is an app under TOOLS. It makes a random 16 step pattern from one of 14 scales
with accent, slide and tie steps (the algorithm of the Pattern303 VST), lights the pads of the steps with a note and writes
the pattern into the sequencer. Steps can be locked, so a new pattern leaves them alone; the knob sets the gate length, an
in-app menu holds scale, root, density, slide, tie and accent. Checked in the simulator by compiling, not on the device.

**EUCLID FLOW** (from the community) is an app under TOOLS, a Euclidean rhythm generator: it spreads a number of
hits as evenly as possible over the steps of the pattern (16 to 64, from its length), turns them by the rotation and with TAP
writes them into the selected part, on the pattern's key with velocity 100 and gate 96. It switches all steps of the part off
first. In the catalog the keys act only while the app is open: the handlers of an app run from the start, and TAP with the app
closed would otherwise have overwritten the part. Checked in the simulator (`test/script-community-catalog.test.mjs`), not on the device.

**LIVE RELOAD** (from the community) is an app under TOOLS. SHIFT + 1 brings the sound values of all 16 parts
back to how the pattern is saved without stopping playback, SHIFT + 2 blends the knob values (cutoff, resonance, EG int, attack,
decay, level, pan) there in three steps. It reads with `korg.read.patternValue` and writes with `korg.seq.setPartValue`. Sample,
IFX on and type, voice assign and MFX send stay as they are. A pattern change cancels it. Checked in the simulator, on the device
according to its author.

**RANDOM SLOT** (from the community) is an app under TOOLS: a slot machine randomizer for one part. The pads pick
the part (`korg.padHold` while the app is open), 1 rolls sound values, 2 a melody over 64 steps, 3 and 4 change the sound or the
steps a little. PART MUTE solos the part and brings the mutes back afterwards. Nothing is saved. Checked in the simulator, on the
device according to its author.

**Better Accent** (from the community, inspired by the TD-3-MO) runs in the background under TOOLS. A step with
velocity above 96 is an accent: on `step` it writes the accent values of EG INT, DECAY and LEVEL for that part, on a step below
the normal ones. SHIFT + EG INT, DECAY or LEVEL sets the accent values of the selected part (`korg.knobHold` keeps the three
knobs from the firmware then), without SHIFT it keeps track of the normal values. STOP puts the normal values back. It acts on
all 16 parts (`maxParts = 15`) and reads only step, on and velocity per part, so the step handler stays within the time budget. A WRITE during
an accent saves the accent values. Checked in the simulator, on the device according to its author.

**Easy Slides** (from the community) runs in the background under TOOLS: a TIE step (gate above 96) and the step
after it get 35 more glide, so the two notes slide into each other. SHIFT + PITCH/GLIDE sets the base glide of the selected part,
STOP puts it back. In the catalog it acts only on parts 1 to 8, whose glide it keeps at the start and on a pattern change
(`maxParts = 8`). Checked in the simulator
(`test/script-community-catalog.test.mjs`), on the device according to its author.

**Pad Finger** (from the community, as a touch pad tester) is an app under TOOLS and uses API 15.
While it is open it shows the raw touchpad X and Y (0 to 1023) top left and a crosshair where the finger is. TAP switches
between LOCK (the default) and FREE, shown top right: with LOCK, `korg.touchLockX` holds the X the firmware sees where the
finger landed, Y stays the finger's; lifting the finger, FREE or closing the app lets go. Checked in the
simulator (`test/script-community-catalog.test.mjs`), not on the device.

**Blechy Run** is an app under GAMES and uses API 6: an endless runner with Blechy, the mascot, as a small picture
(20 x 24 pixels, from the calm and walk sprites in `assets/blechy/sprites`, with crosses for eyes when hit). Blocks of three
sizes come in from the right, any key except PLAY, STOP and REC, a pad or the touchpad makes him jump. Every 2 s it gets a
little faster, up to the top speed after about a minute. A hit shows GAME OVER and the score; the best one stays on the card
with `korg.store` (slot 0) and shows top left as HI. After a short pause the same keys start the next run, EXIT leaves the
game. The pads keep playing the Electribe meanwhile. Checked in the simulator (`test/script-community-catalog.test.mjs`), not
on the device.

**System Info** is an app under TOOLS: it shows which Electribe the plugin runs on, the BLECHTRIBE version, how many insert and master effects and sample slots the firmware has, and whether the device runs on the adapter or on battery, with the battery level as the symbol top right shows it. All values come from the object tree (`korg.system.device`, `korg.system.version`, `korg.system.power`); the screen is drawn again once a second.

**VU Meter** is an app under TOOLS: two bars show the output level the way the level meter LEDs do (`korg.audio.level`, new every 40 ms), each with a mark that holds its peak for a second. Which side is left on the device is not checked yet, so the bars are named 1 and 2.

**Spettro** is an app under TOOLS: the spectrum of the selected part, 64 bars from 20 Hz to 20 kHz (BAR 2: 20 Hz to 2 kHz), 0 to 96 dB, through `korg.audio.capture` and `korg.audio.spectrum`. BAR 1 holds the picture. Sampler only: on the blue Electribe the app says so.

**MIDI Echo** runs in the background: every pad press also goes out as a MIDI note on a channel of its own, pad 1 as note 36 up to pad 16 as note 51, with the pad's velocity, and a note off on release to the channel its note on went to. The page MIDI ECHO CH in the BLECH menu picks the channel 1 to 16, 0 switches it off. The MIDI SEND FILTER applies as to the firmware's own notes.

**Motion Clear** runs in the background: it deletes the motion sequence of the selected part (with all parts selected, of every part) with `korg.motion.clearPart`, as Part Util CLEAR MOTION does. The page CLEAR MOTION in the BLECH menu confirms when turned up to 3 and is armed again below 3. Only the pattern in RAM changes, WRITE keeps it.

**STOP-Takt** uses API 11 and runs in the background. While the sequencer plays, the STOP LED blinks in the tempo of the
pattern: the event `beat` lights it on every quarter note, `korg.afterSteps(1, ...)` turns it off one step later, so with
BEAT 8 briefly on every half note. On STOP and in the pause it is off; `korg.cancel` clears the timer then. The plugin does
not touch the PLAY LED, it shows play and pause as in the firmware. The firmware never writes the STOP LED in the emulator.
The catalog id stays `playtakt` . It is also the catalog's
example of the timers. Checked in the simulator (`test/script-play-takt.test.mjs`) and in the emulator
(`tools/emu/timer_cases.py`, Hacktribe, red and blue, against the same steps without the plugin), not on the device.

## The Plugins page in the editor

The Plugins entry has four pages: Katalog (catalog), Meine Plugins (my plugins), Editor and Dokumentation
(documentation). The title in the breadcrumb always leads back to the catalog.

**Catalog:** the plugins of the app as cards (apps under GAMES and TOOLS and background plugins; source `data/script/presets.mjs`, the list is under "The example plugins"). Each card shows the plugin's display after a few frames, below it title, category,
description and maker. The whole card leads to the plugin's page: the picture top left, beside it title, description and details (category, maker, date, controls), with
download, to the device and "Als eigenes Plugin öffnen" (open as your own). Below, "Vorschau" (preview) and
"Code" switch between the plugin running on the drawing of the Electribe and its source. A new plugin enters
the catalog by pull request on GitHub, with its entry in `data/script/presets.mjs`.

**My plugins:** the plugins of this browser as cards like in the catalog, with Neues Plugin (new), Öffnen
(open) and Alle speichern (save all). A card opens the plugin in the editor.

**Editor:** the editor over the whole page, with line numbers and the result of compiling (errors with line
and column, a click puts the cursor there). Öffnen (open) and Speichern (save) sit top right in the bar; below
the editor are Vorschau, download and to the device. The preview lies over the darkened editor; a click beside
it or the X closes it. The console is an entry of its own under Gerät. Your own plugins
are kept in the browser (`localStorage`) and never leave it. A plugin name is the block name: ASCII, a
letter first, at most 15 characters.

**New plugin** ("Neues Plugin"): asks for the name and then for the kind. "App in GAMES" and "App in
TOOLS" create an app with `korg.app(name, group)`, "Hintergrund" (background) a plugin without display and
without a menu entry. The chosen name is also the name of the app in the BLECH menu. Each template is a
short, working plugin with the handlers `frame` and `buttonPress` (the apps also with `open`), names such
as `korg.key.TAP` and a few comments in German. The source is `data/script/templates.mjs`;
`test/script-templates.test.mjs` compiles every template, lets it pass the probe and checks that it
registers the name and the group.

**The editor** is CodeMirror 6 (`site/app/script-editor.mjs`). The bundle ships built in
`site/vendor/codemirror.mjs`; the page loads nothing from the network and also works offline in the app. To
rebuild it: `npm install`, then `npm run build:codemirror`. It offers:

- **Colours and line numbers:** JavaScript words, strings, numbers and comments, with `korg` and the names
  after `korg.key.` and `korg.led.` set apart. The line numbers show the probe: green ran, yellow never ran,
  red error. An example plugin is read-only: you can select and copy in it, and "Als eigenes Plugin öffnen"
  (open as own plugin) makes an editable copy.
- **Completion:** type `korg.disp` and the editor offers all functions that start so, each with its
  parameters, a sentence (in German), the allowed ranges and where it may be called. Enter inserts the call
  with its parameters as fields, Tab jumps to the next. After `korg.key.` and `korg.led.` it offers all
  names with number and label, inside `korg.onEvent("` all events with the values of their handler (Enter
  inserts the handler too), and in the second argument of `korg.app` the groups. In the object tree each dot
  offers the names that go on there: after `korg.menu.blech.` the branches below, at a leaf its range, whether
  it can be set and from which API version it exists. The timers (`korg.after`, `korg.every`,
  `korg.afterSteps`) insert an arrow `() => { }` to write into. Ctrl+Space opens the list by hand, Escape
  closes it.
- **Parameter hint and hover:** with the cursor inside a call, a hint above the cursor shows the syntax and
  the parameter you are typing, with its range. Hovering over a name, an event name or a handler value
  shows the same description; over a number that looks like a key or an LED it shows its name.
- **Errors in the text:** the compiler's error is underlined in the text (line and column), and below the
  editor it stays as a list; a click puts the cursor there. While typing this holds for the object tree too:
  a misspelt path, a leaf that cannot be set and a fixed value out of range (`...display.intensity = 300`)
  are red, with the same message as on compiling.
- **Keyboard:** Tab leaves the editor (it does not trap Tab, so nobody gets stuck in it), indent with Ctrl+]
  and Ctrl+[ (Cmd instead of Ctrl on a Mac), undo with Ctrl+Z. The editor is labelled "Plugin-Code", and the
  completion is a list that screen readers read out.

**Where the texts come from:** the functions, events and values are in `data/script/contract.mjs`, their
descriptions in `data/script/describe.mjs` (German), the names of keys and LEDs in `data/script/names.mjs`, the
object tree in `data/script/objects.mjs`.
`src/script/editor-model.mjs` turns them into completion, hint and hover. A test fails if a function or an
event of the contract has no description. A new leaf of the object tree is in the completion without more
work; a test walks every leaf dot by dot.

**Preview** ("Vorschau", `src/script/sim.mjs`): a simulated device on the reference VM with a display (128 by 64,
preview font, not the firmware's), an LED book and a millisecond clock, one frame every 40 ms. Keys, pads,
knobs, encoders and the touchpad send their events to the runtime. The display shows what the device would
show: the picture of the open app or of the plugin that took the display, otherwise nothing (on the device
the firmware's main screen is there). If the plugin has an app, the preview opens it as ENTER does in the menu;
below the display the apps are listed as in the BLECH menu ("GAMES > Snake: öffnen", that is "open"), with
an EXIT key that closes the app as on the device, before the plugin sees the key. This is not the firmware:
the preview does not show its timing (in the browser only the compute budget applies, no time limit). The
runtime inside the firmware runs in the emulator, see "Status".

**Inputs and probe:** "Eingaben aufnehmen" (record inputs) stores the inputs with their frame in the plugin.
"Proben" (probe) loads the block into a fresh simulated device, plays the recorded inputs back (at least 100
frames) and tells you which lines of code never ran. If the plugin has an app, the probe opens it first.
Without inputs only `ready`, `open` and `frame` run.

**Export:** "Als .blech speichern" (a plugin with its source) and "Alle speichern (e2sPlugin.all)" (all your
plugins) are available only after a probe of exactly this text (`src/script/gate.mjs`). Any change to the
text discards the probe. If lines remain that never ran, the page asks once and names them. An error in the
probe blocks the export.

**Console:** `run("name")` starts one of your plugins or one of the catalog in the preview. A line that
starts with `korg.` (for example `korg.display.text("Hi", 0, 0)`) runs there as plugin code at once, once,
as an app "einzeiler" in TOOLS that the preview opens. Anything else is plain JavaScript with `KORG` for the
emulator.

## Status

Markers as in the measurements: measured, derived, open.

### In the emulator

All of this ran in the real firmware (2.02 with Hacktribe) in the emulator with a virtual card, or in
[Unicorn](glossary.en.md#unicorn) without firmware, **not on the device**.

- Compiler, checker and reference VM in JavaScript (`src/script/`), the Plugins page with run, probe and
  export, tests in `test/script-*.test.mjs`. Block format 2, API version 41.
- ARM VM (`tools/patch/script_vm.s`): all 34 opcodes, the comparison cases against the JS VM agree
  ([measurement](messungen/2026-10-14-skript-arm-vm.md)).
- Input filter and frame hook (`tools/patch/script_hooks.s`): ring of 64 places, 25 Hz, a shared budget of
  5 ms, an error switches off only the triggering plugin, the firmware stays usable
  ([measurement](messungen/2026-10-14-skript-haken.md)).
- `korg.led`: in the firmware run `ready` sends the zero value once, a key press sends 255 and 0, one packet
  each, all 88 LEDs at once make 88 packets ([measurement](messungen/2026-10-14-skript-led.md)).
- Display: the cases byte for byte equal to the browser model, the error picture too, firmware menus stay
  visible ([measurement](messungen/2026-10-14-skript-display.md)).
- Card loader: a file with two blocks loads and runs, a single broken block is skipped. A wrong checksum, a
  wrong tag, a truncated file and EXIT at power-on all leave the firmware starting as the original
  ([measurement](messungen/2026-10-14-skript-karte.md)).
- Persistent values: a counter survives power off and on through the virtual card
  ([measurement](messungen/2026-10-14-skript-speicher.md)).
- Writing steps (`tools/patch/script_seq.s`): a plugin writes steps into part 1 while the pattern plays and the sequencer
  plays them (the emulator's MIDI output: the notes in the order of the steps), the bytes in the pattern are those of the
  browser model, the pads show the written steps afterwards; not heard on the device
  ([measurement](messungen/2026-10-26-plugin-steps.md), German).
- Clock, reading, acting, sequencer events, backlight and LED hold. Finding: the firmware only knows
  toggling for mute, so `korg.mute` reads the state first
  ([measurement](messungen/2026-10-14-skript-hardware.md)).
- Snake runs as an app from the menu: 150 frames in the firmware, the display RAM afterwards is byte for
  byte equal to the browser model, `frame` takes at most 0.103 ms
  ([measurement](messungen/2026-10-14-skript-snake.md), [apps](messungen/2026-10-14-plugin-apps.md)).
- Apps and display ([measurement](messungen/2026-10-14-plugin-apps.md)): loading does not change the
  display, an app opens in the menu under GAMES or TOOLS and draws only then, EXIT closes it and shows the BLECH menu
  at its entry (ENTER opens it again), a second EXIT the main screen, pixel for pixel that of a device without an app, EXIT cannot be caught (app and
  `korg.display.take()`), a plugin without the display draws nothing.
- Blechy is built into BLECHTRIBE, the last page of the ring: loaded without a card in the emulator, waves after about
  a second once per landing, tapping, stroking, dancing while playing, the speech bubble at STOP, EDIT and EXIT page
  away, absent with EXIT held at power-on; the most expensive frame takes 0.28 ms
  ([measurement](messungen/2026-10-15-blechy.md)).
- BLECH menu: two levels with groups, counter and tag per group, EXIT goes one level back, WRITE, MENU as
  ENTER, settings, plugin pages, apps, EXPORT ALL PLUGINS and SET INIT PATTERN in DATA UTILITY, PLUGIN RUNTIME in GLOBAL
  PARAMETERS, SYNC GROUP behind CHAIN REPEAT, the list in MANAGE PLUGINS, foreign plugins, `korg.menu.add`; every
  page is drawn without a third line, and one case checks all of them for overlap
  ([measurement](messungen/2026-10-14-blech-menue.md)).
- Firmware file: the patch set `data/patches/blech.json` (start image editor, MFX 2, plugin runtime with
  menu, card folder `blechtribe`, BLECHTRIBE start image) is built and checked in the emulator
  ([device file](geraetetests/blech-datei.md), German).

### On the device

The firmware file with the runtime runs on the own device. The BLECH menu, loading from PLUGIN EDIT, EXPORT ALL and
`korg.store` read and wrote files on the card there (`e2sPlugin.all`, `store.a.bin`, `store.b.bin`); the
customization, the FEATURES pages and SPLASH IMPORT and DRAW were used on the device; the layout with MANAGE PLUGINS and EXPORT ALL PLUGINS in DATA UTILITY is **open** on the device. The wishes from
these tests are in the measurements
([plugin stays off](messungen/2026-10-18-plugin-bleibt-aus.md),
[import list](messungen/2026-10-19-plugin-import-liste.md),
[sync and menus](messungen/2026-10-22-sync-und-menues.md), German). What a measurement only played in the
emulator, it says itself. Step list for an own test:
[firmware file](geraetetests/blech-datei.md) (German).

### Open

- **Not measured on its own on the device:** the time per frame against the 5 ms budget (derived: about
  0.17 ms for a Snake frame), a listening test for dropouts with music and Snake, the backlight on battery
  with Power Save "Auto", the LED hold.
- **Timer3:** the period of one second is measured in the emulator, not read on the device.
- **`save` hook:** hooked in the emulator but not triggered there (WRITE in Global writes flash). Its effect
  is tested only in a unit test.
- **Card:** a write on a real card can take longer than a frame; this is not measured. Only the open main
  screen protects against simultaneous card access by the firmware. What the firmware does when
  `KORG/blechtribe/` is missing on the card was not played in the emulator.
- **A real `e2sSample.all`:** the card loader is not tested with a real file, because no Korg data may live
  in the repository. The hook sits at the place that an earlier prototype measured with a real file
  ([research on the virtual SD](hintergrund/virtuelle-sd.md), German).
- **LEDs:** the limit of 400 packets a second holds only at about 25 Hz frame calls, an index that is
  rejected for good blocks the other LEDs without a message, and disabling interrupts presupposes a
  privileged mode ([measurement](messungen/2026-10-14-skript-led.md)).
- **Menu:** no switch for the splash screen, long names are cut off, the list of MANAGE PLUGINS shows at
  most 64 plugin files and says so with LIST FULL when there are more ([measurement](messungen/2026-10-14-blech-menue.md),
  [64 files](messungen/2026-10-30-plugin-liste-64-entfernen.md)); how long opening it with many files takes on the device is untested (0.9 s for 64 in the emulator).
- **Pages in GLOBAL PARAMETERS and DATA UTILITY:** our pages belong to the BLECH screen. DATA UTILITY groups them
  and Korg's functions through group tables; Korg's function list keeps its state machine
  (`0xC0061A24`, 40 states on the red). The tables and sub-states of Korg's functions remain unchanged
  ([measurement](messungen/2026-10-14-blech-menue.md), section "DATA UTILITY").
  Nothing reads the `e2sCustom.all` of EXPORT ALL CUSTOMIZATIONS at start yet; there is no loader for it.
- **Apps on the device:** opening and closing, the redraw of the main screen (byte `[SCREEN_MANAGER] + 0x10 + 0x4C`; no
  fixed address, heap objects move with the flash content) and the keys of the open app were played only in the emulator.
- **Start hooks on another device:** a third-party report (runtime 1.4.0 in other ROMs, started over DFU and GDB, not a cold
  start) saw the two start hooks never run, so no BLECH menu and no plugins. On our red device plugins run after a cold
  start. Details in the German page.
- **Format 2:** the extra cost of the 16-bit operands is derived, not measured separately.

### Source code

In the source and in the tests the whole thing is still called `script`: `src/script/`, `data/script/`,
`site/app/scripts.mjs`, `tools/patch/script_*.s`. `korg.*` is the interface. Measurements carry `skript` in
the file name (`docs/messungen/2026-10-14-skript-*.md`). On the device, in the editor and in the docs it
is called plugin.
