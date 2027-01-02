# Tasten, Regler und Pads

Deutsche Version | [English version](controls.en.md) | [Alle Seiten](../plugins.md)

Ein Plugin bekommt jede Taste, jeden Regler, jedes Pad und das Touchpad als [Ereignis](events.md). Es kann sie der Firmware wegnehmen und
sie selbst bedienen. Hier macht die Taste TAP nur noch, was das Plugin will:

```js
korg.onEvent("ready", () => { korg.keyHold(korg.key.TAP, 1); });
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.parts[0].muted = 1 - korg.parts[0].muted;
});
```

## Der Firmware etwas wegnehmen

`korg.keyHold` und `korg.keyMask` nehmen Tasten, `korg.padHold` die Pads, `korg.knobHold` einen Regler. Das Plugin bekommt das Ereignis
trotzdem.

- **Sag es vorher.** Wenn der Handler läuft, hat die Firmware die Taste schon bekommen. Deshalb hält man sie in `ready` oder `open`, nicht erst im
  Handler.
- **Mehrere Plugins:** alle bekommen die Eingabe. Die Firmware bekommt sie nicht, solange irgendein laufendes Plugin sie hält.
- **Endet ein Plugin,** gibt es alles zurück, was nur es gehalten hat.
- **Schließt eine App,** gehen die Pads zurück an die Firmware. Tasten und Regler bleiben gehalten.
- **Loslassen folgt dem Drücken:** hat die Firmware das Drücken nicht gesehen, sieht sie auch das Loslassen nicht.
- **EXIT lässt sich nicht halten.** Der Versuch beendet das Plugin mit einem Fehler.

## Bedienen wie ein Finger

`korg.pressKey`, `korg.keyDown`, `korg.padDown`, `korg.encoder` und `korg.touch` schicken der Firmware dieselbe Nachricht wie das Bedienfeld.
Was am Gerät mit der Hand geht, geht damit aus einem Plugin.

- **Kein Plugin bekommt sie als Ereignis,** und kein Halten hält sie auf. Ein Plugin kann also die Pads halten und trotzdem mit `korg.padDown`
  spielen.
- **Drücken und Loslassen gehören zusammen.** Ein zweites Drücken derselben Taste sendet nichts. Endet das Plugin, lässt die Laufzeit alles
  los.
- **EXIT** schließt erst eine offene App und geht dann an die Firmware.
- **Sie kommen einen Rahmen später an** als eine echte Eingabe.

Halten und Bedienen sind im Emulator auf Hacktribe, rot und blau gemessen
([Messung](../messungen/2026-11-08-plugin-api25-panel-calls.md)), am Gerät nicht.

## Aufrufe

<!-- reference -->

### `korg.knobs.LEVEL`

Der letzte Wert des Reglers, bis er bewegt wurde 0. Der Regler mit Namen: `korg.knobs.LEVEL`.

```js
korg.onEvent("step", () => { korg.led.TAP = korg.knobs.LEVEL; });
```

- `i`: 0 bis 19

Nur lesbar. Überall erlaubt. Ab API 3.

Mit Namen liest man einen bestimmten Regler, mit `korg.knobs[i]` einen, dessen Nummer das Plugin ausrechnet. Die Namen stehen unter [Alle Namen](names.md).

### `korg.keyHold(key, on)`

1 hält die Taste key (0 bis 33, nicht EXIT) von der Firmware fern, auch ohne App; das Plugin bekommt die Taste weiter. 0 gibt sie zurück. Endet, wenn das Plugin aufhört.

```js
korg.onEvent("ready", () => { korg.keyHold(korg.key.TAP, 1); });
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.led.TAP = 255;
});
```

- `key`: 0 bis 33
- `on`: 0 bis 1

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 15.

### `korg.keyMask(low, high)`

Hält die Tasten der Maske dieses Plugins von der Firmware fern: Bit n von low ist Taste n (0 bis 31), Bit n von high Taste 32 + n. Die übrigen gibt es zurück. EXIT ist ein Fehler.

```js
korg.onEvent("ready", () => {
  korg.keyMask((1 << korg.key.TAP) | (1 << korg.key.PLAY), 0);
});
```

- `low`: ganze Zahl
- `high`: 0 bis 3

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 19.

Ein Aufruf setzt alle Tasten dieses Plugins auf einmal. Andere Plugins bleiben unberührt.

### `korg.passKeys(key, on)`

Solange eine App offen ist, lässt 1 die Taste key (0 bis 33) auch zur Firmware, 0 hält sie fern. REC, STOP und PLAY gehen von sich aus durch; schließt die App, gilt wieder alles wie vorher.

```js
korg.app("Mixer", "TOOLS");
korg.onEvent("open", () => { korg.passKeys(korg.key.PART_MUTE, 1); });
```

- `key`: 0 bis 33
- `on`: 0 bis 1

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 14.

Das Plugin bekommt die Taste in beiden Fällen. EXIT schließt die App immer. In Build Mode erreichen MENU und WRITE die Firmware nie.

### `korg.padHold(on)`

1 hält Pad-Anschläge von der Firmware fern (kein Klang, keine Step-Änderung), das Plugin bekommt pad weiter, 0 gibt die Pads zurück.

```js
korg.app("Drums", "GAMES");
korg.onEvent("open", () => { korg.padHold(1); });
korg.onEvent("pad", (index, down, velocity) => {
  if (down) korg.display.number(index + 1, 4, 2);
});
```

- `on`: 0 bis 1

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 12.

Schließt eine App, gibt die Laufzeit die Pads aller Plugins zurück.

### `korg.knobHold(index, on)`

1 hält die Bewegungen des Reglers index von der Firmware fern, das Plugin bekommt knob weiter, 0 gibt ihn zurück.

```js
korg.onEvent("ready", () => { korg.knobHold(korg.knobs.LEVEL, 1); });
korg.onEvent("knob", (index, value) => {
  if (index == korg.knobs.LEVEL) korg.knob(index, value / 2);
});
```

- `index`: 0 bis 10
- `on`: 0 bis 1

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 13.

Der Parameter bleibt stehen, das Plugin bekommt `knob` weiter. Schließt eine App, bleiben ihre Regler gehalten, bis sie sie zurückgibt.

### `korg.remapKey(from, to)`

Die Taste from kommt bei der Firmware und den Plugins als Taste to an, solange das Plugin läuft. Gleiche Tasten heben es auf, EXIT geht nicht.

```js
korg.remapKey(korg.key.PART_ERASE, korg.key.TAP);
```

- `from`: 0 bis 33
- `to`: 0 bis 33

Erlaubt nur im Rumpf und in `ready`. Ab API 8.

Es gilt eine Umlegung je Taste für alle Plugins, die letzte zählt.

### `korg.touchLockX(x)`

Hält das X des Touchpads, das die Firmware sieht, auf x (0 bis 127, in Schritten von 2), -1 lässt los. Das Plugin bekommt weiter die echte Berührung. Endet, wenn das Plugin aufhört.

```js
korg.onEvent("ready", () => { korg.touchLockX(64); });
```

- `x`: -1 bis 127

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 15.

In Master FX und Touch Scale rechnet die Firmware in Schritten von 2 und rundet `x` auf gerade ab, in Gate Arp gilt es genau. Aus einer Berührung `r`
wird `x = r >> 3`. Gilt ab der nächsten Berührung und außerhalb des Menüs BLECH. Im Emulator gemessen auf Hacktribe, rot und blau; am Gerät nicht.

### `korg.touchLockY(y)`

Hält das Y des Touchpads, das die Firmware sieht, auf y (0 bis 127, in Master FX in Schritten von 2), -1 lässt los. Das Plugin bekommt die echte Berührung. Endet mit dem Plugin.

```js
korg.onEvent("ready", () => { korg.touchLockY(100); });
```

- `y`: -1 bis 127

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 35.

In Master FX rundet die Firmware `y` auf gerade ab, in Touch Scale und Gate Arp gilt es genau. Mit `korg.touchLockX` zusammen sind beide fest.

### `korg.pressKey(key)`

Gibt der Firmware einen kurzen Druck der Taste key (0 bis 33): jetzt gedrückt, im nächsten Rahmen losgelassen. EXIT schließt erst eine offene App. Plugins bekommen ihn nicht als Ereignis.

```js
korg.onEvent("rec", () => {
  korg.pressKey(korg.key.TAP);
});
```

- `key`: 0 bis 33

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 15.

Ein zweiter Druck, bevor das Loslassen hinaus ist, entfällt.

### `korg.keyDown(key)`

Drückt die Taste key (0 bis 33) für die Firmware, bis `korg.keyUp` sie loslässt, wie ein Finger. EXIT schließt erst eine offene App. Plugins bekommen es nicht als Ereignis.

```js
korg.onEvent("beat", () => {
  korg.keyDown(korg.key.SHIFT);
  korg.pressKey(korg.key.TAP);
  korg.after(80, () => { korg.keyUp(korg.key.SHIFT); });
});
```

- `key`: 0 bis 33

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 25.

### `korg.keyUp(key)`

Lässt die Taste key los, die `korg.keyDown` gedrückt hat.

```js
korg.onEvent("play", () => { korg.keyDown(korg.key.SHIFT); });
korg.onEvent("stop", () => { korg.keyUp(korg.key.SHIFT); });
```

- `key`: 0 bis 33

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 25.

### `korg.padDown(pad, velocity)`

Schlägt Pad pad (0 bis 15) mit velocity (1 bis 127) für die Firmware an, wie ein Finger, bis `korg.padUp` es loslässt. Kein padHold hält es fest.

```js
korg.onEvent("beat", () => {
  korg.padDown(0, 100);
  korg.after(80, () => { korg.padUp(0); });
});
```

- `pad`: 0 bis 15
- `velocity`: 1 bis 127

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 25.

Was das Pad tut, hängt wie beim Finger vom Pad-Modus ab: TRIGGER spielt und wählt den Part, SEQUENCER schaltet den Step, KEYBOARD und CHORD spielen Noten.

### `korg.padUp(pad)`

Lässt das Pad pad los, das `korg.padDown` angeschlagen hat.

```js
korg.onEvent("play", () => { korg.padDown(3, 127); });
korg.onEvent("stop", () => { korg.padUp(3); });
```

- `pad`: 0 bis 15

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 25.

### `korg.knob(index, value)`

Gibt der Firmware den Wert 0 bis 255, als hätte ihn der Regler index (0 bis 10) gesendet.

```js
korg.onEvent("step", (step) => {
  korg.knob(korg.knobs.RESONANCE, step * 4);
});
```

- `index`: 0 bis 10
- `value`: 0 bis 255

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 13.

Pattern, Anzeige, LEDs und MIDI ändern sich wie beim echten Regler (im Emulator gemessen auf Hacktribe, rot und blau,
[Messung](../messungen/2026-11-08-plugin-api25-panel-calls.md)). `korg.knobs` zeigt weiter die Stellung des echten Reglers.

### `korg.encoder(index, delta)`

Dreht Encoder index (0 bis 4) um delta Rasten (-127 bis 127, negativ nach links) für die Firmware.

```js
korg.onEvent("beat", () => { korg.encoder(2, 1); });
```

- `index`: 0 bis 4
- `delta`: -127 bis 127

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 25.

0 VALUE, 1 SAMPLE/OSC, 2 CUTOFF, 3 MOD TYPE, 4 IFX TYPE. Mit gedrücktem SHIFT wirkt er wie SHIFT und Drehen.

### `korg.touch(x, y)`

Legt einen Finger auf das Touchpad bei x und y (0 bis 1023) oder bewegt ihn dorthin. x = -1 hebt ihn ab.

```js
korg.onEvent("step", (step) => { korg.touch(step * 16, 512); });
korg.onEvent("stop", () => { korg.touch(-1, 0); });
```

- `x`: -1 bis 1023
- `y`: 0 bis 1023

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 25.

Der erste Aufruf setzt den Finger auf, jeder weitere bewegt ihn. Kein Plugin bekommt dafür `touch`.

### `korg.touchpad.mode`

Touchpad-Modus: 0 Gate Arp, 1 Touch Scale, 2 Master FX, 3 Gate Arp + Touch Scale, 4 MFX 2. Setzen drückt die Taste, die dorthin führt.

```js
korg.onEvent("play", () => { korg.touchpad.mode = 2; });
```

- Wert: ganze Zahl

Lesen: überall erlaubt. Setzen: in jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 27.

Mit MFX 2 an gibt GATE ARP den Wert 3, noch einmal gedrückt 1, TOUCH SCALE 4 und MASTER FX 2, 0 ist dann nicht erreichbar. Ein Modus, den kein
Druck erreicht, bleibt, wie er ist.

### `korg.pads.mode`

Pad-Modus der Firmware: 0 PART MUTE, 2 PART ERASE, 3 TRIGGER, 4 SEQUENCER, 5 KEYBOARD, 6 CHORD, 7 STEP JUMP, 9 PATTERN SET. Nur lesen.

```js
korg.onEvent("beat", () => {
  korg.led.TAP = korg.pads.mode == 4 ? 255 : 0;
});
```

Nur lesbar. Überall erlaubt. Ab API 29.

### `korg.pads.bar`

Welcher Takt auf den Pads liegt, 0 bis 3 (Takt 1 bis 4 eines längeren Patterns). Nur lesen.

```js
korg.onEvent("pad", (index, down, velocity) => {
  if (down && korg.pads.mode == 4) korg.led.TAP = (korg.pads.bar * 16 + index) * 4;
});
```

Nur lesbar. Überall erlaubt. Ab API 29.

### `korg.screen`

Nummer des offenen Bildschirms der Firmware: 1 Hauptbildschirm, 3 Pattern-Menü, 7 Part Edit, 8 Global, 19 Step Edit. Nur lesen.

```js
korg.onEvent("beat", () => {
  korg.led.TAP = korg.screen == 1 ? 255 : 0;
});
```

Nur lesbar. Überall erlaubt. Ab API 29.

Weitere Nummern: 21 Part Util, 37 Sample. Alle stehen in der [Messung](../messungen/2026-11-11-plugin-api29-state-events.md).

<!-- /reference -->

## Verwandt

- Die Namen aller Tasten, LEDs und Regler stehen unter [Alle Namen](names.md).
- Einen Klangwert setzt man direkt mit `korg.parts[i].cutoff`, siehe [Pattern, Parts und Transport](patterns.md).
