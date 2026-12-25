# Apps und das Display

Deutsche Version | [English version](display.en.md) | [Alle Seiten](../plugins.md)

Das Display gehört der Firmware. Ein Plugin bekommt es am einfachsten als [App](../glossary.md#app): sie steht im Menü BLECH unter GAMES oder TOOLS, MENU
öffnet sie, EXIT schließt sie.

```js
korg.app("Hello", "TOOLS");
korg.onEvent("open", () => {
  korg.display.clear();
  korg.display.text("Hello", 4, 2);
});
```

## Drei Wege aufs Display

1. **App:** der normale Weg für alles mit eigenem Bildschirm. `korg.app` steht einmal ganz oben im Plugin.
2. **Fenster:** ein Hintergrund-Plugin zeigt kurz etwas an, das Fenster geht von selbst wieder zu. Das sind die Aufrufe
   `korg.display.popup`.
3. **Display nehmen:** ein Plugin ohne App nimmt mit `korg.display.take()` das ganze Display. Nimm das sparsam: das Display ist
   belegt, bis das Plugin es zurückgibt oder jemand EXIT drückt.

Wer das Display nicht hat und trotzdem zeichnet, wird übergangen. Es gibt keinen Fehler.

## Gut zu wissen

- **EXIT schließt immer.** Kein Plugin kann die Taste abfangen. Danach steht das Menü BLECH auf dem Eintrag der App.
- **Bei offener App gehören die Tasten ihr.** Die Firmware sieht nur PLAY, STOP und REC, die App bekommt diese drei auch. Pads, Regler, Encoder
  und Touchpad spielen normal weiter. Beides lässt sich ändern, siehe [Tasten, Regler und Pads](controls.md).
- **Eine App läuft auch geschlossen.** Ihre Handler reagieren also auf Tasten, wenn sie gar nicht zu sehen ist. Merk dir mit `open` und
  `close`, ob sie offen ist, wenn das stört.
- **Das Bild bleibt stehen.** Gezeichnet wird auf das vorhandene Bild, `korg.display.clear()` räumt auf.
- **Der Rand:** Text hält 4 Pixel Abstand links und rechts und 2 oben und unten, wie die Menüs der Firmware. Die erste Zeile liegt bei
  `y = 2`, die letzte bei `y = 55`. Ein Spielfeld oder Bild darf bis an den Rand.
- **Verlässt die Firmware den Hauptbildschirm,** schließt die App ebenfalls.
- **Nicht im Rumpf zeichnen:** dort gibt es kein Display.

## Bilder als Feld

`korg.display.bitmap` zeichnet ein Bild aus einem Feld. Ein Platz hält 8 Pixel einer Spalte, das niedrigste Bit ist oben. `width` Plätze
nebeneinander sind ein Streifen von 8 Pixeln Höhe, der nächste Streifen folgt darunter. So sieht ein Gesicht mit 8 mal 8 Pixeln aus:

```js
const face = [0x3C, 0x42, 0xA5, 0x81, 0xA5, 0x99, 0x42, 0x3C];
korg.app("Smile", "TOOLS");
korg.onEvent("open", () => { korg.display.bitmap(face, 60, 28, 8); });
```

Es muss ein Feld sein, das ganz oben im Plugin steht. Fertige Bilder von der Karte liest `korg.file.picture`, siehe
[Werte und Dateien speichern](storage.md).

## Aufrufe

<!-- reference -->

### `korg.app(name, group)`

Meldet das Plugin als App im Menü BLECH an und gibt ihre Nummer zurück. Steht einmal ganz oben im Code, name hat höchstens 15 Zeichen.

```js
korg.app("Hello", "TOOLS");
korg.onEvent("open", () => { korg.display.text("Hello", 4, 2); });
```

- `name`: Text, höchstens 31 Zeichen
- `group`: Text, höchstens 31 Zeichen

Gibt eine ganze Zahl zurück. Erlaubt nur im Rumpf. Ab API 5.

`group` ist `"GAMES"` oder `"TOOLS"`, der Name hat 1 bis 15 Zeichen ohne Umlaute. Es passen 16 Apps ins Menü. Sind alle Plätze belegt, ist
das Ergebnis -1: das Plugin läuft und steht in der Plugin-Liste, hat aber keinen Eintrag unter GAMES oder TOOLS.

### `korg.display.clear()`

Löscht das Display. Zeichnen darf nur die offene App, oder ein Plugin, das das Display mit `korg.display.take` genommen hat.

```js
korg.app("Beat", "TOOLS");
korg.onEvent("beat", () => {
  korg.display.clear();
  korg.display.number(korg.parts[0].step, 4, 2);
});
```

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`.

### `korg.display.text(text, x, y)`

Schreibt einen Text mit der linken oberen Ecke bei x und y, höchstens 31 Zeichen.

```js
korg.app("Hello", "TOOLS");
korg.onEvent("open", () => { korg.display.text("Hello", 4, 2); });
```

- `text`: Text, höchstens 31 Zeichen
- `x`: 0 bis 127
- `y`: 0 bis 63

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`.

Ein Zeichen ist 5 Pixel breit und 7 hoch, das nächste beginnt 6 Pixel weiter. Was über den Rand reicht, wird abgeschnitten.

### `korg.display.number(value, x, y)`

Schreibt eine Zahl dezimal mit der linken oberen Ecke bei x und y.

```js
korg.app("Tempo", "TOOLS");
korg.onEvent("open", () => { korg.display.number(korg.tempo / 10, 4, 2); });
```

- `value`: ganze Zahl
- `x`: 0 bis 127
- `y`: 0 bis 63

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`.

### `korg.display.textNumber(text, value, x, y)`

Schreibt einen Text und gleich dahinter eine Zahl dezimal, mit der linken oberen Ecke bei x und y. Der Text darf höchstens 31 Zeichen haben.

```js
korg.app("Tempo", "TOOLS");
korg.onEvent("open", () => { korg.display.textNumber("BPM ", korg.tempo / 10, 4, 2); });
```

- `text`: Text, höchstens 31 Zeichen
- `value`: ganze Zahl
- `x`: 0 bis 127
- `y`: 0 bis 63

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 6.

### `korg.display.chars(array, x, y, count)`

Schreibt das untere Byte jedes Platzes des Felds als Zeichen ab x und y, höchstens count (bis 31) Zeichen, bis zum Ende des Felds oder einer 0.

```js
const name = new Array(16);
korg.app("Name", "TOOLS");
korg.onEvent("open", () => {
  korg.read.patternName(name, -1);
  korg.display.chars(name, 4, 2, 16);
});
```

- `array`: ein globales Feld
- `x`: 0 bis 127
- `y`: 0 bis 63
- `count`: 0 bis 31

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 29.

Damit zeigt man Texte, die das Plugin liest, etwa den Namen eines Patterns oder eines Samples.

### `korg.display.pixel(x, y, on)`

Setzt oder löscht einen Pixel: on 1 setzt ihn, on 0 löscht ihn.

```js
korg.app("Scope", "TOOLS");
let x = 0;
korg.onEvent("frame", () => {
  korg.display.pixel(x, 63 - korg.audio.level(0) / 4, 1);
  x = (x + 1) % 128;
});
```

- `x`: 0 bis 127
- `y`: 0 bis 63
- `on`: 0 bis 1

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`.

### `korg.display.rect(x, y, width, height)`

Zeichnet ein gefülltes Rechteck, links oben bei x und y.

```js
korg.app("Meter", "TOOLS");
korg.onEvent("frame", () => {
  korg.display.clear();
  korg.display.rect(4, 20, 1 + korg.audio.level(0) / 3, 10);
});
```

- `x`: 0 bis 127
- `y`: 0 bis 63
- `width`: 1 bis 128
- `height`: 1 bis 64

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`.

### `korg.display.clearRect(x, y, width, height)`

Löscht ein Rechteck, links oben bei x und y.

```js
korg.app("Meter", "TOOLS");
korg.onEvent("frame", () => {
  korg.display.clearRect(4, 20, 86, 10);
  korg.display.rect(4, 20, 1 + korg.audio.level(0) / 3, 10);
});
```

- `x`: 0 bis 127
- `y`: 0 bis 63
- `width`: 1 bis 128
- `height`: 1 bis 64

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`.

### `korg.display.bitmap(array, x, y, width)`

Zeichnet ein Bild aus einem Feld, links oben bei x und y. Ein Platz hält die 8 Pixel einer Spalte, das niedrigste Bit oben; width Plätze sind ein Streifen. Nur gesetzte Pixel.

```js
const face = [0x3C, 0x42, 0xA5, 0x81, 0xA5, 0x99, 0x42, 0x3C];
korg.app("Smile", "TOOLS");
korg.onEvent("open", () => { korg.display.bitmap(face, 10, 5, 8); });
```

- `array`: ein globales Feld
- `x`: -128 bis 127
- `y`: -64 bis 63
- `width`: 1 bis 128

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 6.

Ist das Feld länger als `width`, folgt unter dem ersten Streifen der nächste, jeder 8 Pixel hoch. Gelöscht wird nichts, dafür ruft man vorher
`korg.display.clearRect`. Ein Aufruf kostet 15 Einheiten und 3 für jeden Platz des Felds, siehe [Grenzen](language.md#grenzen).

### `korg.display.take()`

Nimmt das Display für ein Plugin, das keine App ist. Gibt 1 zurück, wenn es geklappt hat, sonst 0. EXIT gibt es wieder frei.

```js
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.PLAY && korg.display.take()) korg.display.text("PLAY", 4, 2);
});
korg.onEvent("buttonRelease", (key) => {
  if (key == korg.key.PLAY) korg.display.release();
});
```

Gibt eine ganze Zahl zurück. In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 5.

Es klappt nur auf dem Hauptbildschirm und solange niemand sonst das Display hat. Eine App ruft es nicht, sie bekommt das Display beim Öffnen. Eine
Taste, die dabei gehalten ist, bleibt bei der Firmware, ihr Loslassen kommt dort an (gemessen im Emulator auf Hacktribe, rot und blau).

### `korg.display.release()`

Gibt das mit `korg.display.take` genommene Display zurück an die Firmware.

```js
korg.onEvent("beat", () => {
  if (korg.display.take()) korg.display.text("BEAT", 4, 2);
  korg.after(200, () => { korg.display.release(); });
});
```

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 5.

`korg.passKeys` und `korg.padHold` bleiben dabei, wie sie sind. EXIT dagegen setzt beide zurück.

### `korg.display.popup.begin()`

Bereitet ein Popup für ein Hintergrund-Plugin vor. Zeichnen verwendet absolute Display-Koordinaten und wird am Popup-Inhalt abgeschnitten.

```js
korg.onEvent("tempo", (tenthsBpm) => {
  korg.display.popup.begin();
  korg.display.textNumber("Tempo ", tenthsBpm / 10, 6, 26);
  korg.display.popup.show();
});
```

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 40.

Nur für Plugins ohne App. Sichtbar ist der Bereich x 2 bis 125 und y 14 bis 47, was außerhalb liegt, fällt weg.

### `korg.display.popup.timeout(ms)`

Setzt die Anzeigedauer dieses Popups in Millisekunden (Standard 2000; 0 schaltet den Timer aus).

```js
korg.onEvent("stop", () => {
  korg.display.popup.begin();
  korg.display.popup.timeout(5000);
  korg.display.text("Stopped", 6, 26);
  korg.display.popup.show();
});
```

- `ms`: 0 bis 86400000

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 40.

### `korg.display.popup.show()`

Zeigt das vorbereitete Popup und ersetzt ein Firmware- oder Plugin-Popup. EXIT schließt es.

```js
korg.onEvent("rec", () => {
  korg.display.popup.begin();
  korg.display.text("Recording", 6, 26);
  korg.display.popup.show();
});
```

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 40.

Es gibt immer nur ein Fenster: ein neues ersetzt das alte, egal ob es von der Firmware oder einem anderen Plugin kam.

### `korg.display.popups = 0`

1, wenn die Schreibaufrufe dieses Plugins das Parameterfenster öffnen wie ein Regler, 0, wenn es zu bleibt.

```js
korg.onEvent("ready", () => { korg.display.popups = 0; });
korg.onEvent("step", (step) => { korg.parts[korg.selectedPart % 16].cutoff = step * 2; });
```

- Wert: 0 bis 1

Lesen: überall erlaubt. Setzen: in jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 24.

Es gilt für das Parameterfenster beim Setzen von Part-Werten und für das Schreibfenster von `korg.pattern.write()`, und nur für die Aufrufe dieses Plugins.
`korg.knob` öffnet das Fenster weiter, weil es den Regler selbst spielt.

### `korg.backlight(red, green, blue)`

Schaltet die drei Farben des Display-Lichts ein (1) oder aus (0).

```js
korg.onEvent("play", () => { korg.backlight(1, 0, 0); });
korg.onEvent("stop", () => { korg.backlight(1, 1, 1); });
```

- `red`: 0 bis 1
- `green`: 0 bis 1
- `blue`: 0 bis 1

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 3.

Die Firmware überschreibt die Farbe laufend, wenn sie auf Batterie mit POWER SAVE MODE Auto dimmt oder wenn im Menü eine Mischfarbe eingestellt ist. Eine feste Farbe setzt
man über [die Einstellungen](settings.md).

<!-- /reference -->

## Verwandt

- Farbe und Helligkeit des Displays stehen unter [Einstellungen und Menüseiten](settings.md).
- Wie Bild und Fenster in der Firmware liegen, steht in der [Technik der Plugins](../hintergrund/plugin-technik.md#display-fenster-und-touchpad).
