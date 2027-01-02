# Pegel, Spektrum und Samples

Deutsche Version | [English version](audio.en.md) | [Alle Seiten](../plugins.md)

Ein Plugin sieht, wie laut es ist, wie der Ton eines Parts aussieht und welches Sample er spielt. Eine Pegelanzeige:

```js
korg.app("Meter", "TOOLS");
korg.onEvent("frame", () => {
  korg.display.clear();
  korg.display.rect(4, 20, 1 + korg.audio.level(0) / 3, 10);
});
```

## Spektrum und Wellenform

1. In `open` die Quelle anfordern: `korg.audio.capture(1)` nimmt Part 1, 17 bis 24 ein Paar von Parts, 25 den ganzen Mix.
2. In `frame` lesen: `korg.audio.spectrum`, `korg.audio.frequency` oder `korg.audio.wave` füllt ein Feld.
3. In `close` aufhören: `korg.audio.capture(0)`.

- **Alle vier Aufrufe geben einen Status zurück.** Nur bei 0 sind neue Werte im Feld:

| Status | Bedeutung |
|---|---|
| 0 | in Ordnung |
| 1 | aus |
| 2 | belegt, ein anderes Plugin nimmt auf |
| 3 | warten, die ersten Daten kommen gleich |
| 4 | Lücke in der Aufnahme |
| 5 | kein Speicher |
| 6 | auf dieser Electribe nicht vorhanden |

- **Wer 2 Sekunden nichts abfragt,** verliert die Aufnahme.
- **Es geht auf dem roten Sampler und mit Hacktribe,** auf dem blauen Synth kommt 6.
- **Das Spektrum rechnet die Firmware,** alle 50 ms neu. Es kostet das Plugin keine Rechenzeit.

Quelle: [Messung](../messungen/2026-11-12-plugin-api31-spektrum.md). Das Spektrum stammt aus Spettro von Luigi.

## Aufrufe

<!-- reference -->

### `korg.audio.level(channel)`

Der Ausgangspegel einer Seite der Pegelanzeige (Kanal 0 oder 1), 0 bis 254, so geglättet wie die unteren LEDs ihn zeigen.

```js
korg.app("Meter", "TOOLS");
korg.onEvent("frame", () => {
  korg.display.clear();
  korg.display.rect(4, 20, 1 + korg.audio.level(0) / 3, 10);
  korg.display.rect(4, 34, 1 + korg.audio.level(1) / 3, 10);
});
```

- `channel`: 0 bis 1

Gibt eine ganze Zahl zurück. Überall erlaubt. Ab API 31.

Welche Seite links ist, ist am Gerät nicht geprüft. Quelle: [Messung](../messungen/2026-11-11-plugin-api31-audio-level.md).

### `korg.audio.capture(source)`

Fordert Ton an: Part 1 bis 16, Paar 17 bis 24, 25 ganzer Mix, 0 stoppt; alle 2 s rufen. Gibt 0 ok, 1 aus, 2 belegt, 3 warten, 4 Lücke, 5 kein Speicher, 6 nicht hier. Aus Spettro von Luigi.

```js
let status = 0;
korg.app("Listen", "TOOLS");
korg.onEvent("open", () => { status = korg.audio.capture(1); });
korg.onEvent("frame", () => { status = korg.audio.capture(1); });
korg.onEvent("close", () => { korg.audio.capture(0); });
```

- `source`: -1 bis 25

Gibt eine ganze Zahl zurück. In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 31.

17 ist das Paar aus Part 1 und 2, 24 das aus Part 15 und 16. 25 ist alles zusammen, so wie RESAMPLING es aufnimmt (ab API Version 42). Auch `korg.audio.spectrum` und `korg.audio.wave` halten die Aufnahme am Laufen.

### `korg.audio.spectrum(array, bins, range)`

Füllt die ersten bins Plätze mit dem Spektrum, dB 0 bis 96 je Band, range 0 bis 20 kHz oder 1 bis 2 kHz. Gibt den Status wie `korg.audio.capture`, schreibt nur bei 0.

```js
const bands = new Array(32);
korg.app("Spectrum", "TOOLS");
korg.onEvent("open", () => { korg.audio.capture(1); });
korg.onEvent("frame", () => {
  if (korg.audio.spectrum(bands, 32, 0) != 0) return;
  korg.display.clear();
  for (let i = 0; i < 32; i++) korg.display.rect(i * 4, 63 - bands[i] / 2, 3, 1 + bands[i] / 2);
});
korg.onEvent("close", () => { korg.audio.capture(0); });
```

- `array`: ein globales Feld
- `bins`: 1 bis 128
- `range`: 0 bis 1

Gibt eine ganze Zahl zurück. In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 31.

Die Bänder sind logarithmisch geteilt, 96 ist ein Sinus mit voller Aussteuerung. Weniger `bins` fassen je das lauteste Band zusammen.

### `korg.audio.frequency(array, bins, range)`

Wie `korg.audio.spectrum`, aber mit der Frequenz: je Band die Hz seiner lautesten Stelle, 0 bei Stille. Gibt den Status wie `korg.audio.capture`, schreibt nur bei 0.

```js
const bands = new Array(32);
const hz = new Array(32);
korg.app("Loudest", "TOOLS");
korg.onEvent("open", () => { korg.audio.capture(25); });
korg.onEvent("frame", () => {
  if (korg.audio.spectrum(bands, 32, 0) != 0) return;
  korg.audio.frequency(hz, 32, 0);
  let top = 0;
  for (let i = 1; i < 32; i++) if (bands[i] > bands[top]) top = i;
  korg.display.clear();
  korg.display.textNumber("Hz ", hz[top], 4, 2);
});
korg.onEvent("close", () => { korg.audio.capture(0); });
```

- `array`: ein globales Feld
- `bins`: 1 bis 128
- `range`: 0 bis 1

Gibt eine ganze Zahl zurück. In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 42.

Nimmt dieselben Bänder wie `korg.audio.spectrum`. Ein einzelner Ton kommt im Emulator auf 1 Hz genau heraus.

### `korg.audio.wave(array)`

Füllt das Feld mit den neuesten Frames des aufgenommenen Tons, -128 bis 127, höchstens 256, der letzte Platz am neuesten. Gibt den Status wie `korg.audio.capture`.

```js
const wave = new Array(128);
korg.app("Scope", "TOOLS");
korg.onEvent("open", () => { korg.audio.capture(1); });
korg.onEvent("frame", () => {
  if (korg.audio.wave(wave) != 0) return;
  korg.display.clear();
  for (let i = 0; i < 128; i++) korg.display.pixel(i, 32 - wave[i] / 5, 1);
});
korg.onEvent("close", () => { korg.audio.capture(0); });
```

- `array`: ein globales Feld

Gibt eine ganze Zahl zurück. In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 31.

### `korg.read.sampleName(array, slot)`

Liest den Namen des Samples in slot (0 bis 997) ins Feld, ein Zeichen je Platz. Gibt die Zeichen zurück, 0 für einen leeren Slot, -1 auf dem blauen Synth.

```js
const name = new Array(16);
korg.app("Sample", "TOOLS");
korg.onEvent("open", () => {
  korg.read.sampleName(name, korg.parts[0].sample);
  korg.display.chars(name, 4, 2, 16);
});
```

- `array`: ein globales Feld
- `slot`: 0 bis 997

Gibt eine ganze Zahl zurück. Überall erlaubt. Ab API 33.

`slot` ist die Nummer am Display minus 1, wie der Wert `sample` eines Parts. Quelle: [Messung](../messungen/2026-11-11-plugin-api33-samples.md).

### `korg.read.sampleInfo(slot, field)`

Ein Wert des Samples in slot: 0 Start, 1 Ende, 2 Loop, 3 Tune, 4 Stereo, 5 Länge in Byte, 6 One-Shot, 7 Samplerate. -1 auf dem blauen Synth.

```js
korg.app("Rate", "TOOLS");
korg.onEvent("open", () => {
  korg.display.textNumber("Hz ", korg.read.sampleInfo(korg.parts[0].sample, 7), 4, 2);
});
```

- `slot`: 0 bis 997
- `field`: 0 bis 7

Gibt eine ganze Zahl zurück. Überall erlaubt. Ab API 33.

Start, Ende und Loop sind die Rohwerte der Sample-Datei, ihre Einheit ist nicht gemessen. Tune geht von -128 bis 127. Ein leerer Slot gibt 0.

<!-- /reference -->

## Verwandt

- Welches Sample ein Part spielt, steht in `korg.parts[i].sample`, siehe [Pattern, Parts und Transport](patterns.md).
