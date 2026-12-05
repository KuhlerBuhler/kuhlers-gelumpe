# Resampling auf der blauen

Korgs blaue Electribe 2 (Synth 2.02) hat kein RESAMPLING: ihr DSP kennt die Befehle `0x3A`/`0x3B` der roten nicht. BLECH
bekommt dafür eine eigene Aufnahme in den Sample-Speicher des DSP, bedient wie auf der roten. Hier stehen die Zahlen, auf
denen der Weg beruht. Englisch: [blau-resampling.en.md](blau-resampling.en.md).

## Bedienung

Gebaut für 1.5, im Emulator geprüft, noch nicht an einer blauen Electribe:

1. SHIFT + REC öffnet RESAMPLING im BLECH-Menü. Die Zeile zeigt "press PLAY" und die freie Zeit.
2. PLAY startet das Pattern und die Aufnahme, die Anzeige zeigt "Now Sampling!" und die Länge.
3. STOP beendet Aufnahme und Pattern, REC nur die Aufnahme. Ist der Speicher voll, hält die Aufnahme dort selbst an.
4. Das Drehrad wählt den Platz `[User] n`: die nächste freie Nummer oder eine belegte, die dann ersetzt wird.
5. WRITE speichert die Aufnahme als `RESnnnn` in `Sample/e2sSample.all`, sie ist nach dem Neustart wieder da. EXIT
   verwirft sie und gibt den Speicher frei.

Aufgenommen wird der Master-Ausgang mono, ohne Metronom. Ohne die Patches `user-samples` und `blue-resampling-dsp` macht
SHIFT + REC, was Korgs Firmware macht.

## Vorbild: Resampling der roten

Gemessen im Emulator (Hacktribe 2.02 mit BLECH), Quelle: Messung (Emulator):

- SHIFT+REC öffnet das Sampling-Fenster. Seiten: "Sampling Mode" (Mono/Stereo), "Sampling Source" (Audio In/Resampling),
  "Memory" (freier Speicher). Das Drehrad ändert den Wert.
- Mit Quelle Resampling startet PLAY Pattern und Aufnahme zugleich, die Anzeige zeigt "Now Sampling!".
- REC vor dem Start schließt das Fenster. STOP beendet die Aufnahme und zeigt "New Sample" mit dem nächsten freien Platz.
- WRITE speichert, EXIT verwirft ("Working...") und gibt den Speicher wieder frei.
- Der DSP schreibt jedes Sample selbst linear an ein Ziel bis zu einem Ende, das die CPU setzt (gelesen, Befehl `0x3B`).

## Weg: der DSP schreibt selbst

Zwei Wege wurden gemessen, Quelle: Messung (Emulator mit Gerätekosten, Blackfin-Worker):

| Weg | DSP je Sample | ARM |
|---|---:|---:|
| Abgriff wie gebaut (Mono-Summe ins Erfassungswort) | 18 Zyklen | 0 |
| Abgriff plus 32-Bit-Ring (was `0x37` je Sample tut) | 23 Zyklen | Ring lesen und zurückschreiben: 5,1 + 1,1 ms je 100 ms, rund 6 % |
| Abgriff plus lineares 16-Bit-Schreiben bis zum Ende | 28 Zyklen | nur Position abfragen |

Budget sind 10 752 Zyklen je Sample (516 MHz, 48 kHz, hergeleitet). Lineares Schreiben kostet also 0,26 % davon. Der
Simulator rechnet nur den Kern; der Schreibzugriff ins SDRAM kommt am Gerät dazu (ein Wort je Sample über den
Schreibpuffer, nicht gemessen). Der Weg über den Ring braucht zusätzlich einen Leser, der alle 100 ms drankommt; auf der
roten riss genau diese Frist am Gerät. Darum schreibt der DSP selbst. Damit der DSP Werte sieht, die die CPU über den
Host-Port schreibt, macht der Abgriff die Zeile vorher ungültig (`FLUSHINV`), weil `0x01F00000` im DSP cachebar ist.

Werkzeug: `PYTHONPATH=tools/emu tools/emu/.venv/bin/python -m tools.dsp.tap_cycles`.

## Wie lang eine Aufnahme sein kann

Der Platz für eigene Samples auf der blauen liegt zwischen dem Ende der Werkswellen und `0x1365AE0`. Mit der aus den WAVs
nachgebauten Werksbank enden die Werkswellen bei `0xE03E60`, frei sind 5 643 392 Byte, Quelle: Messung (Emulator). Das sind
58,8 s mono mit 48 kHz und 16 Bit. Die echte Werksbank ist etwa 100 KB größer (geschätzt), also rund 57,7 s. Jedes
importierte eigene Sample verkürzt das.
