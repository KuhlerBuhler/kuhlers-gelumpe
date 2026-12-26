# Die Samples in einer `.esx`-Datei

So liegen die Samples in einer Datei der ESX-1 oder EMX-1. `src/esx-file.mjs` liest sie. Alle Zahlen sind Big-Endian.

Quelle: Messung an sieben Dateien mit zusammen 1178 Samples (**offline**, 25.12.2026). Bei allen passen Anfang
und Ende zu den Marken vor dem Ton. Bei vier nennt der Kopf ein Frame mehr, als Ton da ist.

| Stelle | Inhalt |
|---|---|
| `0x000000` | `KORG`, ab Byte 8 `ESX` und eine 0 |
| `0x1B0020` | Zahl der Mono-Samples, dann der Stereo-Samples (je 32 Bit) |
| `0x1B0100` | 256 Köpfe für Mono, je 40 Byte |
| `0x1B2900` | 128 Köpfe für Stereo, je 44 Byte |
| `0x250000` | der Ton |

## Ein Kopf

| Feld | Mono | Stereo |
|---|---|---|
| Name, 8 Zeichen | 0 | 0 |
| Anfang und Ende des Tons ab `0x250000`, je Kanal zwei Zahlen | 8 | 8 und 16 |
| Start, in Frames | 16 | 24 |
| letztes Frame | 20 | 28 |
| Loop-Start | 24 | fehlt |
| Samplerate der Aufnahme | 28 | 32 |
| Stimmung: Halbtöne (Bit 7: tiefer), dann Cent | 32 | 36 |

- Ein freier Platz hat `0xFFFFFFFF` als Anfang.
- Vor dem Ton jedes Kanals stehen 16 Byte: `80 00 7F FF`, sein Anfang, sein Ende und seine Nummer. Danach kommt 16-Bit-PCM.
- Liegt der Loop-Start auf dem letzten Frame, spielt das Sample einmal.
- Das Gerät spielt mit 44100 Hz mal der Stimmung (**hergeleitet**: ein Sample mit 32000 Hz trägt -5,55 Halbtöne, eins mit 48000 Hz
  +1,47, und genau das ergibt 44100 Hz als Bezug).

Beim Übernehmen bekommt ein Sample seine Rate aus der Stimmung. Was über 48000 Hz läge, bekommt den Rest als TUNE.
