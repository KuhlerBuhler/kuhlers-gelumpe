# Sprache und Aufbau

Deutsche Version | [English version](language.en.md) | [Alle Seiten](../plugins.md)

Ein Plugin ist JavaScript mit weniger Teilen. Ganz oben stehen Variablen und Handler, danach reagiert es auf Ereignisse:

```js
korg.app("Counter", "TOOLS");
let count = 0;

function show() {
  korg.display.clear();
  korg.display.number(count, 4, 2);
}

korg.onEvent("open", show);
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.TAP) { count += 1; show(); }
});
```

## Aufbau

- **Der Rumpf** ist alles, was außerhalb von Funktionen steht. Er läuft einmal beim Start: Variablen anlegen, gespeicherte Werte holen,
  Handler und Menüseiten anmelden. LEDs und Display gibt es dort nicht, dafür ist `ready` da.
- **Handler** meldet `korg.onEvent("Ereignis", Handler)` ganz oben an, einen je Ereignis. Der Handler ist ein Pfeil oder der Name einer
  Funktion und darf weniger Werte nehmen, als das Ereignis liefert. Alle stehen unter [Ereignisse](events.md).
- **Handler gelten erst,** wenn der Rumpf ohne Fehler zu Ende ist.
- **`korg`** ist die Electribe. Was sich lesen oder setzen lässt, sieht aus wie eine Variable: `korg.tempo = 1280;`,
  `korg.parts[3].muted = 1;`. Was etwas tut, ist ein Aufruf: `korg.play()`, `korg.display.clear()`. Bei allem, was sich lesen und setzen
  lässt, gehen auch `+=`, `-=`, `++` und die anderen Kurzformen. Der Index in den Klammern darf dabei keinen Aufruf enthalten.

## Zahlen und Text

- **Zahlen** sind ganze 32-Bit-Zahlen von `-2147483648` bis `2147483647`, Hex geht bis `0xFFFFFFFF`. `true` ist 1, `false` ist 0.
- **Text** steht in Anführungszeichen, höchstens 31 Zeichen aus ASCII und ä, ö, ü. Man kann ihn in einer Variablen halten, mit `==` und
  `!=` vergleichen und an `korg` übergeben. Verbinden und zerlegen geht nicht: eine Zahl hinter einem Text zeigt
  `korg.display.textNumber`.
- **Kommazahlen gibt es nicht.** Rechne in kleineren Einheiten, so wie `korg.tempo` in Zehntel BPM.

## Variablen und Felder

- **`let` und `const`** legen Variablen an. Eine `const` mit festem Wert braucht keinen Speicher.
- **Felder** stehen nur ganz oben und haben eine feste Länge von 1 bis 65535: `const a = new Array(16);` oder `const a = [1, 2, 3];`.
  Sie halten Zahlen. Es gehen `a[i]`, `a[i] = x`, `a[i] += x` und `a.length`.
- **Ein Index außerhalb des Felds** beendet das Plugin mit einem Fehler.
- **Bilder als Feld sind billig:** hat die Liste nur Werte von 0 bis 255, liegt sie als Bytes im Plugin und kostet keinen Code.

## Rechnen

`+ - * / %`, `& | ^ << >> ~`, `== != === !== < <= > >=`, `&& || !` und `? :`. Alles rechnet mit 32 Bit und läuft über.

- `/` teilt ganzzahlig und schneidet gegen null ab: `7 / 2` ist 3, `-7 / 2` ist -3.
- `%` hat das Vorzeichen der ersten Zahl.
- `>>` behält das Vorzeichen. Beim Schieben zählen die unteren 5 Bit der zweiten Zahl.
- `&&` und `||` liefern wie in JavaScript einen der beiden Werte.

## Anweisungen und Funktionen

- **Anweisungen:** Zuweisung (`=`, `+=`, `-=`, `*=`, `/=`, `%=`, `&=`, `|=`, `^=`, `<<=`, `>>=`), `++` und `--` für sich allein, `if` und `else`,
  `while`, `for`, `break`, `continue`, `return` und Blöcke. Jede endet mit `;`.
- **Funktionen:** `function name(a, b) { ... }` ganz oben, mit Zahlen als Werten und Ergebnis. Ohne `return` kommt 0 heraus.
- **Eine Funktion sieht** die Variablen ganz oben und ihre eigenen, sonst nichts.
- **Eine Funktion ruft sich nicht selbst auf,** auch nicht über eine andere.
- **Nicht dabei** sind eigene Objekte, `var`, `switch`, `do`, `try`, Vorlagentexte, `null` und eine Zuweisung mitten in einem Ausdruck.

## Wenn etwas schiefgeht

Beim Schreiben unterstreicht der Editor den Fehler und nennt Zeile, Spalte und was zu tun ist. Vor dem Laden prüft die Electribe das
Plugin noch einmal.

Läuft ein Plugin und macht einen Fehler, schaltet die Electribe nur dieses eine ab. Die anderen laufen weiter. Der Fehler steht mit
seiner Zeile beim Plugin im Menü BLECH, etwa `DIV_ZERO L3`. Hatte das Plugin gerade das Display, steht er dort.

| Meldung | Was passiert ist |
|---|---|
| `DIV_ZERO` | Durch 0 geteilt |
| `BOUNDS` | Index außerhalb eines Felds |
| `API_ARG` | Ein Wert außerhalb des erlaubten Bereichs, etwa `korg.led.TAP = 300` |
| `FUEL` | Eine Schleife hört nicht auf |
| `TIME` | Alle Handler eines Rahmens zusammen brauchten zu lange, siehe [Zeit im Rahmen](events.md#zeit-im-rahmen) |
| `POOL_BUDGET` | Der Speicher aller Plugins ist voll |

Alle Fehler stehen in `data/script/contract.mjs`.

## Grenzen

| Was | Grenze |
|---|---|
| Speicher aller Plugins zusammen | 128 KiB, eine feste Zahl an Plugins gibt es nicht |
| Speicher je Plugin | sein Code, 460 Byte Verwaltung und 4 Byte je Variable und Feldplatz |
| Code | 16 KiB |
| Ein Feld | 1 bis 65535 Plätze |
| Verschiedene Texte | 64, je 31 Zeichen |
| Verschiedene Zahlen über 255 oder unter 0 | 256 |
| Werte in einem Ausdruck | 32 |
| Aufrufe ineinander | 8 |
| Rechnen je Handler | 20000 Einheiten, eine einfache Operation kostet wenige |
| Apps im Menü | 16 |

Ein abgeschaltetes Plugin behält seinen Speicher. Der Quelltext in der Datei zählt nicht dazu.

## Für Neugierige

Der Editor übersetzt das Plugin in [Bytecode](../glossary.md#bytecode), den eine kleine [VM](../glossary.md#vm) in der Firmware ausführt. Aufbau,
Speicher und Kosten stehen in der [Technik der Plugins](../hintergrund/plugin-technik.md).
