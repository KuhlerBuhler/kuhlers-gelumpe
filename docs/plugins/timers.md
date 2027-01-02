# Zeit und Timer

Deutsche Version | [English version](timers.en.md) | [Alle Seiten](../plugins.md)

Ein Plugin kann nicht warten, es würde das Gerät anhalten. Stattdessen übergibt es eine Funktion, die später läuft:

```js
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  korg.led.TAP = 255;
  korg.after(1000, () => { korg.led.TAP = 0; });
});
```

## Gut zu wissen

- **Die Funktion** ist ein Pfeil ohne Werte oder der Name einer Funktion ohne Werte. Sie sieht nur die Variablen ganz oben, nicht die
  der Stelle, an der der Timer gesetzt wurde.
- **Jedes Plugin hat 8 Timer.** Sind alle belegt, kommt -1 zurück und nichts passiert. Ein einmaliger Timer gibt seinen Platz frei, sobald er
  gelaufen ist.
- **Ein Timer kommt höchstens 40 ms zu spät,** nie zu früh: die Laufzeit prüft ihn am Anfang jedes Rahmens.
- **Für einen festen Takt nimm `korg.every`.** Wer in der Funktion immer wieder `korg.after` setzt, verschiebt sich je Runde um bis zu 40 ms.
- **Timer laufen auch bei geschlossener App.** Setzen darf man sie überall außer in `save`, auch im Rumpf.

Im Emulator gemessen ([Messung](../messungen/2026-10-29-plugin-timer.md)), am Gerät nicht geprüft.

## Aufrufe

<!-- reference -->

### `korg.after(ms, callback)`

Ruft die Funktion einmal auf, sobald ms Millisekunden vergangen sind (im Raster der Rahmen, höchstens 40 ms später). Gibt die Nummer des Timers zurück, -1 wenn alle 8 Plätze belegt sind.

```js
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  korg.led.TAP = 255;
  korg.after(1000, () => { korg.led.TAP = 0; });
});
```

- `ms`: 0 bis 86400000
- `callback`: 0 bis 255

Gibt eine ganze Zahl zurück. Überall erlaubt außer in `save`. Ab API 11.

### `korg.every(ms, callback)`

Ruft die Funktion alle ms Millisekunden auf, bis `korg.cancel` sie stoppt. Gibt die Nummer des Timers zurück, -1 wenn alle 8 Plätze belegt sind.

```js
let on = 0;
function blink() {
  on = 1 - on;
  korg.led.TAP = on * 255;
}
korg.onEvent("ready", () => { korg.every(500, blink); });
```

- `ms`: 1 bis 86400000
- `callback`: 0 bis 255

Gibt eine ganze Zahl zurück. Überall erlaubt außer in `save`. Ab API 11.

Der Abstand bleibt fest: läuft ein Aufruf einen Rahmen später, verschiebt das den nächsten nicht.

### `korg.afterSteps(steps, callback)`

Ruft die Funktion einmal auf, wenn der Sequencer steps Schritte (16tel) weiter ist; steht bei STOP und folgt dem Tempo. Gibt die Nummer des Timers zurück, -1 wenn alle 8 Plätze belegt sind.

```js
korg.onEvent("play", () => {
  korg.afterSteps(16, () => { korg.parts[0].muted = 1; });
});
```

- `steps`: 1 bis 65535
- `callback`: 0 bis 255

Gibt eine ganze Zahl zurück. Überall erlaubt außer in `save`. Ab API 11.

Bei STOP steht der Zähler, bei PLAY zählt er weiter. Die Funktion läuft im selben Rahmen wie das Ereignis `step`, direkt danach.

### `korg.cancel(timer)`

Stoppt den Timer mit dieser Nummer. Eine Nummer, deren Timer schon gelaufen ist, und -1 tun nichts.

```js
let timer = -1;
korg.onEvent("play", () => { timer = korg.afterSteps(16, () => { korg.parts[0].muted = 1; }); });
korg.onEvent("stop", () => { korg.cancel(timer); });
```

- `timer`: -1 bis 255

Überall erlaubt außer in `save`. Ab API 11.

### `korg.millis()`

Gibt die Millisekunden seit dem ersten Aufruf zurück.

```js
let last = 0;
korg.onEvent("buttonPress", (key) => {
  if (key != korg.key.TAP) return;
  const now = korg.millis();
  if (now - last < 300) korg.led.TAP = 255;
  last = now;
});
```

Gibt eine ganze Zahl zurück. Überall erlaubt.

<!-- /reference -->

## Verwandt

- Im Takt der Musik arbeiten auch die Ereignisse `step` und `beat`, siehe [Ereignisse](events.md).
