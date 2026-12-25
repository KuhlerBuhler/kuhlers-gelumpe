# Pattern, Parts und Transport

Deutsche Version | [English version](patterns.en.md) | [Alle Seiten](../plugins.md)

Was die Electribe gerade spielt, liest und setzt ein Plugin wie eine Variable:

```js
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  korg.tempo += 10;
  korg.parts[3].muted = 1;
  korg.parts[0].cutoff = 64;
});
```

## Gut zu wissen

- **Gezählt wird ab 0:** Part 1 ist `korg.parts[0]`, Pattern 1 ist `korg.patterns[0]`.
- **Das Tempo steht in Zehntel BPM:** 1280 ist 128,0.
- **`korg.pattern.current` ist das laufende Pattern** mit allem, was noch nicht gespeichert ist. `korg.patterns[i]` ist ein gespeichertes und lässt
  sich nur lesen.
- **Änderungen bleiben erst mit WRITE,** am Gerät oder mit `korg.pattern.write()`. Ohne das sind sie nach dem Laden eines anderen Patterns weg.
- **Setzen geht in jedem Ereignis,** nicht im Rumpf und nicht in `save`. Lesen geht überall.
- **`korg.selectedPart` kann 16 sein,** das heißt alle Parts. Prüf das, bevor du es als Index nimmst.

## Alle Motion Sequences aus und wieder an

TAP schaltet die [Motion Sequence](../glossary.md#motion-sequence) aller Parts aus und beim nächsten Mal wieder so ein, wie sie war:

```js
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

## Aufrufe und Werte

<!-- reference -->

### `korg.tempo`

Tempo in Zehntel BPM, 1280 ist 128,0. Setzen wechselt das Tempo (100 bis 3000).

```js
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.tempo += 10;
});
```

- Wert: 100 bis 3000

Lesen: überall erlaubt. Setzen: in jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 3.

### `korg.transport`

0 Stop, 1 Play, 2 Pause, 3 REC bereit, 4 Aufnahme. Starten und Anhalten mit `korg.play()` und `korg.stop()`.

```js
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP && korg.transport == 1) korg.led.TAP = 255;
});
```

Nur lesbar. Überall erlaubt. Ab API 3.

### `korg.play()`

Drückt PLAY, wie die Taste am Gerät.

```js
korg.onEvent("pad", (index, down, velocity) => {
  if (index == 0 && down) korg.play();
});
```

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 3.

### `korg.stop()`

Drückt STOP, wie die Taste am Gerät.

```js
korg.onEvent("pad", (index, down, velocity) => {
  if (index == 1 && down) korg.stop();
});
```

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 3.

### `korg.selectedPattern`

Das gewählte Pattern, 0 bis 249. Setzen wählt ein anderes.

```js
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.selectedPattern = (korg.selectedPattern + 1) % 250;
});
```

- Wert: 0 bis 249

Lesen: überall erlaubt. Setzen: in jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 3.

### `korg.viewedPattern`

Das Pattern, das das Display zeigt, 0 bis 249. Solange das Rad ein anderes durchblättert, weicht es vom spielenden ab. Nur lesbar.

```js
const name = new Array(16);
korg.app("Viewed", "TOOLS");
korg.onEvent("open", () => {
  korg.read.patternName(name, korg.viewedPattern);
  korg.display.chars(name, 4, 2, 16);
});
```

Nur lesbar. Überall erlaubt. Ab API 18.

### `korg.nextPattern`

Das bestätigte nächste Pattern, 0 bis 249, das am Ende der Sequenz startet; -1, wenn keins wartet. Nur lesbar.

```js
korg.onEvent("beat", () => {
  korg.led.TAP = korg.nextPattern >= 0 ? 255 : 0;
});
```

Nur lesbar. Überall erlaubt. Ab API 18.

Blättern allein zählt nicht, erst MENU bestätigt. Ist PATTERN CONFIRM aus, bleibt der Wert -1.

### `korg.selectedPart`

Der gewählte Part, 0 bis 15, 16 heißt alle. Setzen wählt einen Part (0 bis 15).

```js
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.selectedPart = (korg.selectedPart + 1) % 16;
});
```

- Wert: 0 bis 15

Lesen: überall erlaubt. Setzen: in jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 3.

### `korg.parts[i].step`

Der Schrittzähler des Parts, 0 bis 63.

```js
korg.onEvent("step", () => {
  korg.led.TAP = korg.parts[3].step == 0 ? 255 : 0;
});
```

- `i`: 0 bis 15

Nur lesbar. Überall erlaubt. Ab API 3.

### `korg.parts[i].muted`

1, wenn der Part stumm ist. Setzen schaltet ihn stumm (1) oder wieder an (0).

```js
korg.onEvent("step", (step) => {
  korg.parts[3].muted = step >= 32 ? 1 : 0;
});
```

- `i`: 0 bis 15
- Wert: 0 bis 1

Lesen: überall erlaubt. Setzen: in jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 3.

### `korg.parts[i].cutoff`

```js
korg.onEvent("step", (step) => {
  korg.parts[0].cutoff = step * 2;
  korg.parts[0].pan = step % 2 ? 40 : -40;
});
```

| Name | Nummer | Bedeutung | Setzen | Ab API |
|---|---|---|---|---|
| `sample` | 0 | Sample, die Slot-Nummer. | 0 bis 999 | 8, setzen 23 |
| `filterType` | 1 | Filtertyp, 0 bis 16. | 0 bis 16 | 8, setzen 14 |
| `cutoff` | 2 | Cutoff, 0 bis 127. | 0 bis 127 | 8, setzen 14 |
| `resonance` | 3 | Resonanz, 0 bis 127. | 0 bis 127 | 8, setzen 14 |
| `egInt` | 4 | Filter EG Int, -63 bis 63. | -63 bis 63 | 8, setzen 14 |
| `modType` | 5 | Modulation, ihr Platz in der Liste. | 0 bis 71 | 8, setzen 14 |
| `modSpeed` | 6 | Mod Speed, 0 bis 127. | 0 bis 127 | 8, setzen 14 |
| `modDepth` | 7 | Mod Depth, 0 bis 127. | 0 bis 127 | 8, setzen 14 |
| `attack` | 8 | Attack, 0 bis 127. | 0 bis 127 | 8, setzen 14 |
| `decay` | 9 | Decay/Release, 0 bis 127. | 0 bis 127 | 8, setzen 14 |
| `level` | 10 | Amp Level, 0 bis 127. | 0 bis 127 | 8, setzen 14 |
| `pan` | 11 | Panorama, -63 links bis 63 rechts. | -63 bis 63 | 8, setzen 14 |
| `ifxOn` | 12 | 1, wenn der Insert-Effekt an ist. | 0 bis 1 | 8, setzen 23 |
| `ifxType` | 13 | Insert-Effekt, sein Platz im Insert-Menü. | 0 bis 127 | 8, setzen 23 |
| `ifxEdit` | 14 | IFX Edit, 0 bis 127. | 0 bis 127 | 8, setzen 14 |
| `pitch` | 15 | Osc Pitch, -63 bis 63. | -63 bis 63 | 8, setzen 14 |
| `glide` | 16 | Glide, 0 bis 127. | 0 bis 127 | 8, setzen 14 |
| `voiceAssign` | 17 | Voice Assign, 0 bis 3. | 0 bis 3 | 8, setzen 21 |
| `oscEdit` | 18 | Osc Edit, 0 bis 127. | 0 bis 127 | 8, setzen 14 |
| `mfxSend` | 19 | 1, wenn der Part an den Master-Effekt geht. | 0 bis 1 | 8, setzen 21 |
| `ampEg` | 20 | 1, wenn beim Part die AMP EG (Lautstärke-Hüllkurve) an ist. | 0 bis 1 | 23 |
| `lastStep` | 21 | Last Step: letzter Step des Parts, 0 bis 15 (am Gerät 1 bis 16). | 0 bis 15 | 24 |
| `motionMode` | 22 | Motion Sequence: 0 aus, 1 smooth, 2 trigger hold. | 0 bis 2 | 24 |
| `padVelocity` | 23 | 1, wenn die Pads des Parts die Anschlagstärke nutzen. | 0 bis 1 | 24 |
| `scaleMode` | 24 | 1, wenn Scale Mode beim Part an ist. | 0 bis 1 | 24 |
| `priority` | 25 | Part-Priorität: 0 normal, 1 hoch. | 0 bis 1 | 24 |
| `grooveType` | 26 | Groove-Typ des Parts, 0 bis zur Groove-Anzahl der Firmware. | 0 bis 127 | 24 |
| `grooveDepth` | 27 | Groove-Tiefe des Parts, 0 bis 127. | 0 bis 127 | 24 |

Gelesen und gesetzt wird der Part im Pattern, das gerade läuft, `i` geht von 0 bis 15. Ein gesetzter Wert geht denselben Weg wie das Bedienelement:
Klang, LEDs und der MIDI-CC folgen, und beim gewählten Part öffnet sich das Fenster, solange `korg.display.popups` 1 ist. Ein Wert außerhalb
des Bereichs wird auf die nächste Grenze gesetzt.

- `sample`: nur ein Slot, bei dem auch der Regler SAMPLE stehen bleibt. Auf der blauen Electribe gibt es keine Samples, dort ändert sich nichts.
- `ifxType` und `mfxType`: wie viele Effekte es gibt, steht in `korg.system.limits.ifxTypes` und `korg.system.limits.mfxTypes`.
- `motionMode` auf 0 schaltet die Motion Sequence des Parts aus, die Aufnahme bleibt. Der alte Wert schaltet sie wieder ein.

Im Emulator geprüft auf Hacktribe, rot und blau, am Gerät nicht: [API 21](../messungen/2026-11-06-plugin-api21-pattern-parts.md),
[API 23](../messungen/2026-11-07-plugin-api23-part-writes.md), [API 24](../messungen/2026-11-08-plugin-api24-part-cc.md),
[Klangerzeugung](../messungen/2026-11-09-plugin-part-dsp.md).

### `korg.pattern.current.level`

```js
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.pattern.current.level = 100;
});
```

| Name | Nummer | Bedeutung | Setzen | Ab API |
|---|---|---|---|---|
| `tempo` | 0 | Tempo in Zehntel BPM, 1280 ist 128,0. | 200 bis 3000 | 8, setzen 15 |
| `swing` | 1 | Swing, -48 bis 48. | -48 bis 48 | 8, setzen 15 |
| `length` | 2 | Länge in Takten, 1 bis 4. | 1 bis 4 | 8, setzen 15 |
| `beat` | 3 | Beat: 0 16tel, 1 32tel, 2 8tel-Triolen, 3 16tel-Triolen, 4 8tel (nur mit BLECHTRIBE). | 0 bis 4 | 8, setzen 15 |
| `key` | 4 | Tonart, 0 C bis 11 H. | 0 bis 11 | 8, setzen 15 |
| `scale` | 5 | Tonleiter, 0 bis 34 in der Reihenfolge des Pattern-Menüs. | 0 bis 34 | 8, setzen 15 |
| `chordSet` | 6 | Chord Set, 0 bis 4. | 0 bis 4 | 8, setzen 15 |
| `level` | 7 | Lautstärke des Patterns, 0 bis 127. | 0 bis 127 | 8, setzen 15 |
| `mfxType` | 8 | Master-Effekt, sein Platz im Master-Menü. | 0 bis 39 | 8, setzen 15 |
| `chainTo` | 9 | Chain To: das nächste Pattern, 0 bis 249, -1 ohne Kette. | -1 bis 249 | 8, setzen 15 |
| `chainRepeat` | 10 | Chain Repeat: wie oft das Pattern spielt, bevor die Kette weitergeht, mindestens 1. | 0 bis 127 | 8, setzen 15 |
| `gateArp` | 11 | Gate Arp: Muster des Gate Arp, 0 bis 49, wie die Seite GATE ARP im Pattern-Menü. | 0 bis 49 | 8, setzen 15 |
| `syncGroup` | 12 | Sync Group: Sync-Gruppe des Patterns, 0 (aus) bis 999, wie die Seite SYNC GROUP im Pattern-Menü. | 0 bis 999 | 21 |
| `alternate1314` | 13 | Alternate 13-14: 1, wenn die Pads 13 und 14 sich abwechseln, wie die Seite im Pattern-Menü. | 0 bis 1 | 24 |
| `alternate1516` | 14 | Alternate 15-16: 1, wenn die Pads 15 und 16 sich abwechseln, wie die Seite im Pattern-Menü. | 0 bis 1 | 24 |
| `mfxHold` | 15 | 1, wenn der Master-Effekt gehalten wird, wie mit der Taste MFX HOLD. | 0 bis 1 | 24 |
| `mfxPadX` | 16 | X des Touchpads für den Master-Effekt, 0 bis 127. | 0 bis 127 | 24 |
| `mfxPadY` | 17 | Y des Touchpads für den Master-Effekt, 0 bis 127. | 0 bis 127 | 24 |
| `mfx2Type` | 18 | MFX-2-Typ des Patterns, 0 bis 99 (Anzeigenummer minus 1), 6, wenn das Pattern keinen hat. -1 ohne den Patch mfx-switch. | 0 bis 39 | 27 |

Das ist das Pattern, das gerade läuft, mit ungespeicherten Änderungen. `korg.pattern.current` gibt es ab API 21. Ein gesetzter Wert steht danach so im
Pattern, wie ihn das Menü schreibt, und bleibt mit WRITE.

- `mfxHold` drückt die Taste MFX HOLD, wenn der Wert sich ändert. Er steht erst nach dem nächsten Bild im Pattern.
- `mfxPadX` und `mfxPadY` senden auch den MIDI-CC des Touchpads auf dem globalen Kanal.
- `mfx2Type` lässt sich nur setzen, wenn MFX 2 im Menü an ist.
- `mfxType` geht auf der blauen Electribe nur bis 31.

Im Emulator geprüft auf Hacktribe, rot und blau, am Gerät nicht: [Messung](../messungen/2026-11-03-plugin-api15.md).

### `korg.patterns[i].tempo`

Das Pattern 0 bis 249, so wie es gespeichert ist. Tempo in Zehntel BPM, 1280 ist 128,0.

```js
korg.app("Tempos", "TOOLS");
korg.onEvent("open", () => {
  for (let i = 0; i < 6; i++) korg.display.number(korg.patterns[i].tempo / 10, 4, 2 + i * 10);
});
```

- `i`: -1 bis 249

Nur lesbar. Überall erlaubt. Ab API 8.

Alle Namen aus der Liste oben gehen auch hier: `korg.patterns[i].key`, `korg.patterns[i].chainTo`. Gelesen wird das Pattern, wie es gespeichert ist.

### `korg.read.patternName(array, pattern)`

Liest die 16 Bytes des Pattern-Namens (-1 das im RAM, 0 bis 249 die Bank) ins Feld, ein Byte je Platz. Gibt zurück, wie viele.

```js
const name = new Array(16);
korg.app("Name", "TOOLS");
korg.onEvent("open", () => {
  korg.read.patternName(name, -1);
  korg.display.chars(name, 4, 2, 16);
});
```

- `array`: ein globales Feld
- `pattern`: -1 bis 249

Gibt eine ganze Zahl zurück. In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 29.

### `korg.pattern.write()`

Speichert das laufende Pattern an seinen Platz, wie EXIT + WRITE. Gibt 1 zurück, wenn es speichert, 0 außerhalb des Hauptbilds.

```js
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  korg.display.popups = 0;
  korg.pattern.write();
});
```

Gibt eine ganze Zahl zurück. In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 33.

Mit `korg.display.popups = 0` speichert es ohne das Fenster der Firmware. Es gibt 0 zurück, solange das vorige Speichern noch läuft.

### `korg.part.copy(pattern, from, to)`

Kopiert Part from aus pattern auf Part to des laufenden Patterns, wie Part Util COPY PART: Klang, Steps und Motion.

```js
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.part.copy(4, 0, korg.selectedPart % 16);
});
```

- `pattern`: 0 bis 249
- `from`: 0 bis 15
- `to`: 0 bis 15

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 33.

Ist `pattern` das gewählte Pattern, kommt der Part mit seinen ungespeicherten Änderungen. Im Emulator gemessen
([Messung](../messungen/2026-10-30-vorschau-part-reinholen.md)).

### `korg.read.patternValue(pattern, part, field)`

Liest einen Wert eines Patterns. Einfacher sind die Namen `korg.pattern.current.tempo`, `korg.patterns[i].tempo` und `korg.parts[i].cutoff`.

```js
const saved = new Array(28);
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  for (let i = 0; i < 28; i++) saved[i] = korg.read.patternValue(-1, 0, i);
});
```

- `pattern`: -1 bis 249
- `part`: -1 bis 15
- `field`: 0 bis 31

Gibt eine ganze Zahl zurück. Überall erlaubt. Ab API 8.

Für Schleifen über viele Werte. `field` ist die Nummer aus den Listen oben. Mit `part` -1 liest es einen Wert des Patterns, mit `pattern` -1 das laufende.

### `korg.seq.setPartValue(part, field, value)`

Schreibt den Wert field (die Nummer wie bei `korg.read.patternValue`) von Part part wie ein Regler, auf seinen Bereich geklemmt. Einfacher ist `korg.parts[i].cutoff = 64;`

```js
const fields = [2, 3, 8, 9];
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  for (let i = 0; i < 4; i++) korg.seq.setPartValue(1, fields[i], korg.read.patternValue(-1, 0, fields[i]));
});
```

- `part`: 0 bis 15
- `field`: 0 bis 31
- `value`: ganze Zahl

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 14.

### `korg.seq.setPatternValue(field, value)`

Schreibt den Wert field (die Nummer wie bei `korg.read.patternValue` mit part -1) des laufenden Patterns, auf seinen Bereich geklemmt. Einfacher ist `korg.pattern.current.level = 100;`

```js
const fields = [1, 4, 5];
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  for (let i = 0; i < 3; i++) korg.seq.setPatternValue(fields[i], korg.read.patternValue(0, -1, fields[i]));
});
```

- `field`: 0 bis 31
- `value`: ganze Zahl

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 15.

<!-- /reference -->

## Verwandt

- Einzelne Steps und aufgenommene Bewegungen stehen unter [Steps und Motion](steps.md).
- `play`, `patternChange`, `mute` und `tempo` melden Änderungen, siehe [Ereignisse](events.md).
