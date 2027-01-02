# Ereignisse

Deutsche Version | [English version](events.en.md) | [Alle Seiten](../plugins.md)

Ein Ereignis sagt dem Plugin, dass etwas passiert ist: eine Taste, ein Schritt, ein Patternwechsel. Das Plugin meldet dafür einen Handler
an:

```js
korg.onEvent("pad", (index, down, velocity) => {
  if (down) korg.led.TAP = velocity * 2;
});
```

## Gut zu wissen

- **Ein Handler je Ereignis.** Er steht ganz oben im Plugin, nicht in einer Funktion.
- **Ein Plugin sieht auch, was es selbst auslöst:** setzt es `korg.tempo`, kommt danach `tempo`. Was es mit `korg.keyDown` oder
  `korg.padDown` drückt, bekommt es nicht.
- **Hintergrund-Plugins laufen immer.** Auch die Handler einer App laufen bei geschlossener App, nur `frame` kommt erst, wenn sie
  offen ist.
- **Solange das Menü BLECH offen ist,** bekommen Plugins keine Tasten, Pads und Regler. In allen anderen Menüs schon.

## Zeit im Rahmen

Die Laufzeit arbeitet in Rahmen von 40 ms, 25 Mal je Sekunde.

- **Der Sequencer wird einmal je Rahmen gelesen.** Bei 300 BPM kommt noch jeder Step. Was zwischen zwei Rahmen mehrmals wechselt, sieht ein
  Plugin als eine Änderung.
- **Reihenfolge:** erst `ready` für neue Plugins, dann die Eingaben und Änderungen, zuletzt `frame`.
- **Alle Handler eines Rahmens haben zusammen 5 ms.** Das Plugin, das darüber kommt, wird abgeschaltet. Ab 0,5 ms für einen Handler gibt es eine
  Warnung.
- **Kartenzugriffe zählen nicht mit,** bis zu 50 ms je Rahmen. Das gilt für alle Aufrufe `korg.file`.
- **Die Zeit der Firmware zählt nicht mit,** bis zu 20 ms je Rahmen für alle Plugins zusammen. Gemeint sind Aufrufe, die ein Bedienelement
  nachspielen oder einen Wert der Electribe setzen, etwa `korg.knob`, `korg.play`, `korg.parts[i].cutoff = 64` und
  `korg.part.copy`. Im Emulator dauert jeder höchstens 1 ms.
- **64 Ereignisse warten höchstens.** Ist die Schlange voll, geht das neue verloren.

## Liste

<!-- reference -->

### `ready`

Einmal, im ersten Rahmen nach dem Start.

```js
korg.onEvent("ready", () => { korg.led.TAP = 255; });
```

### `frame`

25 Mal je Sekunde. Eine App bekommt es nur, solange sie offen ist.

```js
let level = 0;
korg.onEvent("frame", () => {
  level = (level + 8) % 256;
  korg.led.TAP = level;
});
```

### `buttonPress`

Eine Taste wurde gedrückt.

```js
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.led.TAP = 255;
});
```

- `key`: Der Tastencode, zum Vergleichen mit einem Namen wie `korg.key.TAP`.

Die Namen aller Tasten stehen unter [Alle Namen](names.md).

### `buttonRelease`

Eine Taste wurde losgelassen.

```js
korg.onEvent("buttonRelease", (key) => {
  if (key == korg.key.TAP) korg.led.TAP = 0;
});
```

- `key`: Der Tastencode, zum Vergleichen mit einem Namen wie `korg.key.TAP`.

### `knob`

Ein Regler wurde bewegt.

```js
korg.onEvent("knob", (index, value) => {
  if (index == korg.knobs.LEVEL) korg.led.TAP = value;
});
```

- `index`: Die Nummer des Reglers.
- `value`: Der neue Wert, 0 bis 255.

Dreht jemand schnell, bleibt vom selben Regler nur der letzte Wert im Rahmen übrig.

### `encoder`

Ein Encoder wurde gedreht.

```js
korg.onEvent("encoder", (index, delta) => {
  if (index == 0) korg.led.TAP = delta > 0 ? 255 : 0;
});
```

- `index`: Die Nummer des Encoders.
- `delta`: Die Drehung, positiv nach rechts, negativ nach links.

0 VALUE, 1 SAMPLE/OSC, 2 CUTOFF, 3 MOD TYPE, 4 IFX TYPE.

### `pad`

Ein Pad wurde gedrückt oder losgelassen.

```js
korg.onEvent("pad", (index, down, velocity) => {
  if (index == 0 && down) korg.led.TAP = velocity * 2;
});
```

- `index`: Die Nummer des Pads.
- `down`: 1 beim Drücken, 0 beim Loslassen.
- `velocity`: Die Anschlagstärke.

### `touch`

Das Touchpad wurde berührt oder der Finger darauf bewegt.

```js
let startX = 0;
korg.onEvent("touch", (x, y, first) => {
  if (first) startX = x;
  korg.led.TAP = x > startX ? 255 : 0;
});
```

- `x`: Die waagerechte Stelle der Berührung, 0 bis 1023.
- `y`: Die senkrechte Stelle der Berührung, 0 bis 1023.
- `first`: 1 bei der ersten Stelle einer Berührung, also dort, wo der Finger aufsetzt, sonst 0. Ab API 6.

`y` wächst nach oben. Die Taste `korg.key.TOUCHPAD` meldet nur, dass ein Finger aufsetzt; die Stelle kommt mit dem `touch` danach.
Im Editor und im Emulator geprüft, am Gerät nicht.

### `step`

Der Sequencer ist einen Schritt (16tel) weitergelaufen.

```js
korg.onEvent("step", (step) => {
  korg.led.TAP = step % 4 == 0 ? 255 : 0;
});
```

- `step`: Der Schritt von Part 0, 0 bis 63.

### `beat`

Ein Viertel ist vorbei, bei jedem vierten Schritt; mit BEAT 8 eine halbe Note.

```js
let beats = 0;
korg.onEvent("beat", () => { beats += 1; });
```

### `play`

Der Transport läuft an.

```js
korg.onEvent("play", () => { korg.led.TAP = 255; });
```

### `stop`

Der Transport steht.

```js
korg.onEvent("stop", () => { korg.led.TAP = 0; });
```

### `rec`

Die Aufnahme beginnt.

```js
korg.onEvent("rec", () => { korg.led.TAP = 80; });
```

### `patternChange`

Es wurde ein anderes Pattern gewählt.

```js
let changes = 0;
korg.onEvent("patternChange", (index) => { changes += 1; });
```

- `index`: Die Nummer des neuen Patterns, 0 bis 249.

Das Ereignis folgt der am Rad gewählten Nummer. Es kommt deshalb auch, wenn jemand nur blättert oder mit EXIT zurückgeht und das
spielende Pattern dasselbe bleibt. Was als Nächstes spielt, steht in `korg.nextPattern`.

### `partChange`

Es wurde ein anderer Part gewählt.

```js
korg.onEvent("partChange", (part) => {
  korg.led.TAP = part == 0 ? 255 : 0;
});
```

- `part`: Die Nummer des neuen Parts.

### `mute`

Ein Part wurde stumm geschaltet oder wieder freigegeben.

```js
korg.onEvent("mute", (part, muted) => {
  if (part == 0) korg.led.TAP = muted ? 0 : 255;
});
```

- `part`: Die Nummer des Parts.
- `muted`: 1, wenn der Part jetzt stumm ist, sonst 0.

### `tempo`

Das Tempo hat sich geändert.

```js
korg.onEvent("tempo", (tenthsBpm) => {
  korg.led.TAP = tenthsBpm > 1400 ? 255 : 0;
});
```

- `tenthsBpm`: Das neue Tempo in Zehntel BPM.

Es kommt auch, wenn ein Pattern sein eigenes Tempo mitbringt oder ein Plugin `korg.tempo` setzt.

### `touchpadMode`

Der Touchpad-Modus hat sich geändert.

```js
korg.onEvent("touchpadMode", (mode) => {
  korg.led.TAP = mode == 2 ? 255 : 0;
});
```

- `mode`: Der neue Modus, wie `korg.touchpad.mode` ihn liest: 0 Gate Arp, 1 Touch Scale, 2 Master FX, 3 Gate Arp + Touch Scale, 4 MFX 2.

Ab API 27.

### `padMode`

Der Pad-Modus hat sich geändert.

```js
korg.onEvent("padMode", (mode) => {
  korg.led.TAP = mode == 4 ? 255 : 0;
});
```

- `mode`: Der neue Modus, wie `korg.pads.mode` ihn liest: 0 PART MUTE, 2 PART ERASE, 3 TRIGGER, 4 SEQUENCER, 5 KEYBOARD, 6 CHORD, 7 STEP JUMP, 9 PATTERN SET.

Ab API 29.

### `screen`

Ein anderer Bildschirm der Firmware ist offen.

```js
korg.onEvent("screen", (number) => {
  korg.led.TAP = number == 1 ? 0 : 255;
});
```

- `number`: Die Nummer des neuen Bildschirms, wie `korg.screen` sie liest.

Ab API 29.

### `write`

Ein Pattern wird in die Bank geschrieben (WRITE).

```js
let lastSaved = -1;
korg.onEvent("write", (pattern) => { lastSaved = pattern; });
```

- `pattern`: Der Platz des Patterns, 0 bis 249.

Ab API 29.

Es kommt, bevor die Firmware schreibt, auch bei EXIT + WRITE und bei `korg.pattern.write()`.

### `midiIn`

Die Firmware hat eine Kanalnachricht über MIDI empfangen.

```js
korg.onEvent("midiIn", (status, data1, data2) => {
  if ((status & 0xF0) == 0x90 && data2 > 0) korg.led.TAP = data2 * 2;
});
```

- `status`: Statusbyte, 128 bis 239: Typ und Kanal.
- `data1`: Erstes Datenbyte, 0 bis 127.
- `data2`: Zweites Datenbyte, 0 bis 127 (0 bei Program und Channel Pressure).

Ab API 30.

Kommt über DIN und USB, auf jedem Kanal und vor dem MIDI RECEIVE FILTER. Die Firmware bekommt die Nachricht danach auch, außer ein Plugin
hält ihren Typ mit `korg.midi.hold`. Clock, SysEx und Echtzeitnachrichten kommen nicht.

### `idle`

Die Stufe von IDLE SAVE hat sich geändert, auch beim Aufwachen.

```js
let awake = 1;
korg.onEvent("idle", (stage) => { awake = stage == 0; });
```

- `stage`: Die neue Stufe, wie `korg.system.idle` sie liest: 0 wach, 1 bis 3 gedimmt, 4 dunkel.

Ab API 37.

### `save`

Die Einstellungen werden geschrieben, zum Beispiel beim Ausschalten.

```js
let saves = 0;
korg.onEvent("save", () => { saves += 1; });
```

Kommt bei WRITE in GLOBAL PARAMETERS und beim Ausschalten. Ein Plugin kann hier nichts anzeigen und nichts mehr auf die Karte schreiben. Werte, die
bleiben sollen, speichert man mit `korg.store.save()` in einem anderen Ereignis.

### `menu`

Am Hauptrad wurde eine Seite gedreht, die das Plugin mit `korg.menu.add` angelegt hat.

```js
let speed = 4;
const page = korg.menu.add("Speed", 1, 16, speed);
korg.onEvent("menu", (id, value) => {
  if (id == page) speed = value;
});
```

- `id`: Die Nummer der Seite, wie `korg.menu.add` sie zurückgab.
- `value`: Der neue Wert der Seite.

### `open`

Nur für Apps: der Nutzer hat die App im Menü BLECH geöffnet. Ab jetzt gehört ihr das Display.

```js
korg.app("Hello", "TOOLS");
korg.onEvent("open", () => { korg.display.text("Hello", 4, 2); });
```

### `close`

Nur für Apps: EXIT hat die App geschlossen, das Display gehört wieder der Firmware.

```js
korg.app("Hello", "TOOLS");
korg.onEvent("open", () => { korg.ledHold(1); });
korg.onEvent("close", () => { korg.ledHold(0); });
```

Ein Plugin, das das Display mit `korg.display.take()` genommen hat, bekommt `close` ebenfalls, wenn EXIT es ihm nimmt.

<!-- /reference -->

## Verwandt

- Zeit, die ein Plugin selbst bestimmt, steht unter [Zeit und Timer](timers.md).
- Wie man Tasten und Pads von der Firmware fernhält, steht unter [Tasten, Regler und Pads](controls.md).
