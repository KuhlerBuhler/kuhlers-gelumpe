# Werte und Dateien speichern

Deutsche Version | [English version](storage.en.md) | [Alle Seiten](../plugins.md)

Jedes Plugin hat 16 Plätze für Zahlen, die über das Ausschalten bleiben. Dieser Zähler macht nach dem Einschalten weiter:

```js
korg.app("Counter", "TOOLS");
korg.onEvent("open", () => { korg.display.number(korg.store[0], 4, 2); });
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  korg.store[0] += 1;
  korg.store.save();
});
```

## Gut zu wissen

- **Auf die Karte kommt nur, was `korg.store.save()` anfordert.** Beim Ausschalten speichert nichts von selbst.
- **Gespeicherte Werte sind schon im Rumpf da.** `let speed = korg.store.get(0, 4);` nimmt 4, wenn dort noch nie etwas gespeichert wurde.
- **Geschrieben wird frühestens 2 Sekunden nach dem letzten Mal,** und nur auf dem Hauptbildschirm und im Menü BLECH. Weitere Aufrufe davor
  bleiben eine Anfrage.
- **Ohne Karte** geht der Wert beim Ausschalten verloren. Das Plugin bekommt keine Meldung.
- **Die Werte gehören zum Namen des Plugins.** Ein neuer Name fängt leer an.
- **Im Editor** halten die Werte bis zum Neuladen der Seite.

## Eigene Dateien

Für mehr als 16 Zahlen hat jedes Plugin 16 Dateien mit je 32768 Byte. `korg.file.read` und `korg.file.write` arbeiten mit Feldern, ein Byte je
Platz, die Dateien heißen 0 bis 15. Die Laufzeit hält immer nur eine Datei im Speicher: wechselst du die Datei, kommt -1, bis die vorige auf
der Karte ist.

## Bilder von der Karte

- **`korg.file.count`, `korg.file.name`, `korg.file.picture`** lesen Startbilder und Ladeanimationen aus `KORG/blechtribe/Media/`. `kind` 0 sind
  Startbilder (`.bmp`), 1 Ladeanimationen (`.blla`). Rufe erst `count` auf, es liest den Ordner und zählt höchstens 64 Dateien. `name` und
  `picture` arbeiten mit dieser Liste.
- **`korg.file.frame`** liest Bilder aus `GIF00.E2G` bis `GIF99.E2G` in `KORG/blechtribe/Gif/`.
- **Beide füllen ein Feld mit 1024 Plätzen,** das `korg.display.bitmap(feld, 0, 0, 128)` als ganzes Display zeichnet.
- **Sie arbeiten nur auf dem Hauptbildschirm,** also auch in einer offenen App. Sonst kommt -1.

## Aufrufe

<!-- reference -->

### `korg.store[0] = 5`

Der gespeicherte Wert des Platzes 0 bis 15, 0 wenn dort noch nichts steht. Auf die Karte kommt er mit `korg.store.save()`.

```js
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  korg.store[0] += 1;
  korg.store.save();
});
```

- `i`: 0 bis 15
- Wert: ganze Zahl

Lesen: überall erlaubt. Setzen: überall erlaubt. Ab API 2.

### `korg.store.get(slot, fallback)`

Liest den gespeicherten Wert aus einem der 16 Plätze dieses Plugins, oder fallback, wenn dort nie einer gespeichert wurde.

```js
let speed = korg.store.get(0, 4);
```

- `slot`: 0 bis 15
- `fallback`: ganze Zahl

Gibt eine ganze Zahl zurück. Überall erlaubt. Ab API 2.

Nimm es statt `korg.store[0]`, wenn der erste Start einen anderen Wert als 0 braucht.

### `korg.store.save()`

Merkt das Speichern der gesetzten Werte auf der Karte vor.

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

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 2.

### `korg.file.write(array, offset, file)`

Schreibt das untere Byte jedes Platzes ab offset in die Datendatei file (0 bis 15) des Plugins, höchstens 32768 Bytes, im Hauptbild auf die Karte. Gibt die Bytes zurück, sonst -1.

```js
const notes = [48, 52, 55, 60];
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) korg.file.write(notes, 0, 0);
});
```

- `array`: ein globales Feld
- `offset`: 0 bis 32767
- `file`: 0 bis 15

Gibt eine ganze Zahl zurück. In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 39.

Eine Lücke hinter dem alten Ende liest sich als 0. Geschrieben wird frühestens 2 Sekunden nach dem letzten Schreiben auf die Karte.

### `korg.file.read(array, offset, file)`

Liest die Datendatei file (0 bis 15) des Plugins ab offset von der Karte ins Feld, ein Byte je Platz. Gibt die gelesenen Bytes zurück, -1 wenn die Karte gerade nicht lesbar ist.

```js
const notes = new Array(4);
korg.onEvent("ready", () => {
  if (korg.file.read(notes, 0, 0) == 4) korg.led.TAP = 255;
});
```

- `array`: ein globales Feld
- `offset`: 0 bis 32767
- `file`: 0 bis 15

Gibt eine ganze Zahl zurück. In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 39.

0 heißt: die Datei gibt es nicht. -1 kommt außerhalb des Hauptbildschirms und des Menüs BLECH, ohne lesbare Karte und solange noch eine Datei auf das Schreiben
wartet. Quelle: [Messung](../messungen/2026-11-17-plugin-daten-heap.md).

### `korg.file.count(kind)`

Liest KORG/blechtribe/Media/ neu und gibt die Zahl der Dateien der Art kind zurück (0 .bmp, 1 .blla), höchstens 64; -1 wenn die Karte nicht lesbar ist.

```js
korg.app("Pictures", "TOOLS");
korg.onEvent("open", () => {
  korg.display.number(korg.file.count(0), 4, 2);
});
```

- `kind`: 0 bis 1

Gibt eine ganze Zahl zurück. In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 38.

### `korg.file.name(array, kind, index)`

Schreibt den Namen der Datei index aus der Liste von `korg.file.count(kind)` ohne Endung ins Feld, dann eine 0. Gibt die Länge zurück (bis 17), 0 hinter der letzten Datei.

```js
const name = new Array(18);
korg.app("Pictures", "TOOLS");
korg.onEvent("open", () => {
  if (korg.file.count(0) > 0 && korg.file.name(name, 0, 0) > 0) korg.display.chars(name, 4, 2, 17);
});
```

- `array`: ein globales Feld
- `kind`: 0 bis 1
- `index`: 0 bis 63

Gibt eine ganze Zahl zurück. In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 38.

Ein längerer Name wird auf 15 Zeichen und ".." gekürzt.

### `korg.file.picture(array, kind, index, frame)`

Liest Bild frame der Datei index aus der Liste von `korg.file.count(kind)` ins Feld (1024 Plätze). Gibt die Zahl der Bilder zurück, 0 hinter dem letzten, -1 wenn sie fehlt oder kaputt ist.

```js
const picture = new Array(1024);
korg.app("Pictures", "TOOLS");
korg.onEvent("open", () => {
  if (korg.file.count(0) > 0 && korg.file.picture(picture, 0, 0, 0) > 0) korg.display.bitmap(picture, 0, 0, 128);
});
```

- `array`: ein globales Feld
- `kind`: 0 bis 1
- `index`: 0 bis 63
- `frame`: 0 bis 65535

Gibt eine ganze Zahl zurück. In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 38.

Eine `.bmp` hat ein Bild, eine `.blla` erst die Fortschrittsbilder, dann die Schleife. Mit DISPLAY INVERT kommen alle Bits umgedreht, damit das Bild wie beim Start aussieht
(im Emulator gemessen, [Messung](../messungen/2026-11-16-media-polaritaet.md)).

### `korg.file.frame(array, file, index)`

Liest Bild index der Datei GIFnn.E2G (nn = file) von der Karte ins Feld, ein Byte je Platz. Gibt die Dauer in ms zurück, 0 hinter dem letzten Bild, -1 ohne Datei.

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

- `array`: ein globales Feld
- `file`: 0 bis 99
- `index`: 0 bis 65535

Gibt eine ganze Zahl zurück. In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 7.

Die Datei liegt unter `KORG/blechtribe/Gif/`, der [Editor](editor.md) macht sie aus einem GIF. Das Feld braucht 1024 Plätze.

<!-- /reference -->

## Verwandt

- Wo die Dateien liegen und wie sie aufgebaut sind, steht unter [Karte und Dateiformat](card.md).
- Ein Wert, den man am Gerät einstellt, ist eine Menüseite: [Einstellungen und Menüseiten](settings.md).
