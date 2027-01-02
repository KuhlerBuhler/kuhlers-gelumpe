# LEDs

Deutsche Version | [English version](leds.en.md) | [Alle Seiten](../plugins.md)

Ein Plugin setzt jede LED der Electribe auf eine Helligkeit von 0 (aus) bis 255 (voll): die Tasten, die Encoder, die Pads.
Hier blinkt die TAP-LED im Takt:

```js
korg.onEvent("beat", () => { korg.led.TAP = 255; });
korg.onEvent("step", (step) => { if (step % 4 == 2) korg.led.TAP = 0; });
```

## Gut zu wissen

- **Im Rumpf gibt es keine LEDs.** Beim Start überschreibt die Firmware sie. Der früheste Platz ist das Ereignis `ready`.
- **Die Firmware setzt ihre LEDs weiter.** Soll eine LED dauerhaft dem Plugin gehören, setzt man sie in `frame` immer wieder oder
  nimmt alle LEDs mit `korg.ledHold(1)`.
- **Je Rahmen gehen bis zu 16 LEDs hinaus,** ein Rahmen dauert 40 ms. Setzt ein Plugin mehr auf einmal, folgt der Rest in den
  nächsten Rahmen. Setzt es dieselbe LED mehrmals, zählt der letzte Wert.
- **Ein Pad hat zwei LEDs.** `korg.led.PAD_1_RED` ist die rote, `korg.led.PAD_1_BLUE` die blaue, die den gewählten Part zeigt.
  Die roten liegen zwei Nummern auseinander: `korg.led.PAD_1_RED + 2` ist `korg.led.PAD_2_RED`.

## Aufrufe

<!-- reference -->

### `korg.led.TAP = 255`

Helligkeit einer LED setzen, 0 bis 255. Mit Namen: `korg.led.TAP = 255;`

```js
korg.onEvent("pad", (index, down, velocity) => {
  korg.led.TAP = down ? 255 : 0;
  korg.leds[korg.led.PAD_1_RED + index * 2] = velocity * 2;
});
```

- `i`: 0 bis 87
- Wert: 0 bis 255

Nur setzbar. In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`.

Mit `korg.led.NAME` setzt man eine bestimmte LED, mit `korg.leds[i]` eine LED, deren Nummer das Plugin ausrechnet.
Rechts vom Gleichheitszeichen und in den Klammern ist `korg.led.NAME` die Nummer der LED. Die Liste steht unter
[Alle Namen](names.md).

### `korg.ledHold(on)`

1 hält die Firmware davon ab, die Panel-LEDs neu zu schreiben, 0 gibt sie zurück.

```js
korg.app("Lights", "TOOLS");
korg.onEvent("open", () => { korg.ledHold(1); korg.led.PLAY = 255; });
korg.onEvent("close", () => { korg.ledHold(0); });
```

- `on`: 0 bis 1

In jedem Ereignis erlaubt, nicht im Rumpf und nicht in `save`. Ab API 3.

Mit 1 bleiben Pads, Tasten und die unteren LEDs so, wie das Plugin sie setzt. Mit 0 sendet die Firmware alle LEDs neu. Läuft kein
Plugin mehr, gibt die Laufzeit die LEDs von selbst zurück.

### `korg.read.led(index)`

Helligkeit, die die Firmware zuletzt an LED index geschickt hat, 0 bis 255. LEDs, die ein Plugin mit `korg.led` setzt, zählen nicht.

```js
korg.onEvent("beat", () => {
  korg.led.TAP = korg.read.led(korg.led.PLAY);
});
```

- `index`: 0 bis 87

Gibt eine ganze Zahl zurück. Überall erlaubt. Ab API 34.

Quelle: [Messung am Arbeitsspeicher](../messungen/2026-10-14-led-zustand-ram.md).

<!-- /reference -->

## Verwandt

- Farbe und Helligkeit der unteren LEDs und der Pads stehen unter [Einstellungen und Menüseiten](settings.md).
- Das Licht hinter dem Display steht unter [Apps und das Display](display.md).
