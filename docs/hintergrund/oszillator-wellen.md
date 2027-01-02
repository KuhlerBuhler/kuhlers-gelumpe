# Wellen der Oszillatoren

Welche Welle der [DSP](../glossary.md#dsp) je Oszillator rechnet und was OSC EDIT daran ändert. Gilt für die Plätze 1 bis 16 und die Wellen von
Hacktribe auf der roten und für die Oszillatoren der blauen: beide Firmwares geben dem DSP dieselben Nummern. Der Patch
`sample-wave` zeichnet nach diesen Formeln das Bild beim Drehen von OSC EDIT (`tools/patch/wave_osc.s`).

## Eintrag eines Platzes

32 Byte je Platz, auf der roten ab `0xC047B08C`, auf der blauen zeigt `0xC0086DA4` auf die Tabelle.

| Lage | Inhalt |
|---|---|
| `+0x00` | Name, 16 Byte |
| `+0x12` | Nummer der Welle, `u16`. Ab 50 ist es ein Sample |
| `+0x16`, `+0x17` | Wert bei OSC EDIT 0 und bei 127, `s8` |
| `+0x18`, `+0x19` | fester Wert; OSC EDIT ändert ihn, wenn das zweite Byte nicht 0 ist |
| `+0x1C`, `+0x1D` | dasselbe für den zweiten Wert (X: Tonabstand, VPM: Vielfaches) |

Der Wert ist `unten + ((2 * EDIT + 1) * (oben - unten + 1) >> 8)`. Quelle: Firmware der blauen gelesen (`0xC0086CF8`, `0xC0086A78`,
`0xC0082E28`); die Tabellen darunter liegen in beiden Firmwares mit denselben Zahlen.

## Formeln

`p` ist die Phase in Schwingungen, `v` der Wert, `e = v / 127` (unter 0 zählt als 0). `T(v)` ist die Tabelle für OSC PITCH in Halbtönen (rot
`0xC00E8F9A`, blau `0xC00CD4DC`, 128 Werte zu 1/256 Halbton, `T(48) = 12`, `T(63) = 24`), `r = 2^(T(v) / 12)`.

| Nummer | Wellen | Formel |
|---|---|---|
| 1 | SAW | `(saw(p) + saw(p + e/2)) / 2` |
| 2 | PULSE | Rechteck, der untere Teil ist `(1 - e) / 2` breit |
| 3 | TRIANGLE | Dreieck, `1 + 2e` mal so hoch und an den Grenzen gefaltet |
| 4 | SINE | `sin(p + e² * sin(p + 1/2))` |
| 5 bis 8 | LOFI, LPF, HPF, RES NOISE | Rauschen: gehalten (1 bis 512 Frames), durch Tiefpass, Hochpass, Bandpass auf der Tonhöhe |
| 9 bis 12 | DUAL, OCT | `f(p) + f(r * p)` |
| 13 bis 16 | UNI | fünf verstimmte Stimmen, deren Abstände laufend wandern |
| 17 bis 20 | SYNC | `f(p * 2^(v/32))`, mit jeder Schwingung neu gestartet |
| 21 | RING-SAW | `-saw(p) * saw(r * p)` |
| 22 bis 24 | RING-SQU, -TRI, -SINE | `f(p/2) * f(r * p/2)` |
| 25 bis 28 | X | `f(p + 30 * e² / q * sin(q * p))`, `q = 2^(T(zweiter Wert) / 12)` |
| 29 bis 32 | VPM | dieselbe Formel, `q` ist der zweite Wert selbst: 0 zählt als 1/2, höchstens 32 |
| 33 | CHIP-NOISE | zufällige Rechtecke, Haltezeit aus einer Tabelle (rot `0xC00E7604`, blau `0xC00CD214`, 1/128 Frame) |
| 34 | CHIP-PULSE | Rechteck, der obere Teil ist `(v + 1) / 16` breit, bei 8 drei Viertel |
| 35 | CHIP-TRI 1 | Dreieck mit wenigen Stufen, OSC EDIT löscht Bits; bei 127 ein Rechteck |
| 36 | CHIP-TRI 2 | `dreieck(p) + dreieck(v * p) / v` |
| 45 | Audio In | der Eingang, keine Welle |

33 bis 35 laufen durch einen Hochpass (Faktor 0,9901 je Frame), der die Ecken abrundet.

Quelle: Messung im Emulator mit Korgs DSP-Programm (Hacktribe-Basis, Note 36, OSC EDIT 0, 32, 64, 96, 127) gegen das Bild des Patches: SAW,
PULSE, TRIANGLE, SINE, SYNC und CHIP stimmen zu 90 bis 100 % überein (Korrelation), X und VPM bei gleicher Tonhöhe beider
Stimmen zu 73 bis 100 %, am wenigsten bei hohen Werten. Bei DUAL, RING, UNI und anderen Verhältnissen von X und VPM läuft die Phase der Stimmen im DSP frei, das Bild
zeigt einen Moment davon. Die blaue ist nur gelesen, ihre Wellen sind nicht aufgenommen.
