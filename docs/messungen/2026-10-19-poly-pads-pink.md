# Poly-Steps mit mehreren Noten in Pink

Hat ein Part Voice Assign Poly und spielt ein Step mehr als eine Note, leuchtet sein Pad pink statt rot, damit man sieht, wo
2 oder mehr Noten laufen und wo eine.

## Was die Firmware zeigt ([Hacktribe](../glossary.md#hacktribe) 2.02, [Emulator](../glossary.md#emulator))

- **SEQUENCER-Modus**: die Pads sind die 16 Steps des gewählten Parts im gezeigten Taktabschnitt. Rot (LED `0x2C + 2n`) heißt
  Step an, Blau (`0x2D + 2n`) ist die Abspielposition. Beim Abspielen schickt die Firmware bei jedem Step alle roten Pads neu.
- TRIGGER-Modus: beim Abspielen leuchtet kein Pad rot (gemessen, 1,5 s Wiedergabe). Pink gilt darum nur im SEQUENCER-Modus.
- Pad-Modus `[0xC0345A1C] + 0xB58` (4 SEQUENCER), gewählter Part `+0xB60`, gezeigter Taktabschnitt `[0xC0348884] + 0x344`
  (Tasten 1 bis 4 setzen 0 bis 3; folgt beim Abspielen nicht der Position). Voice Assign ist Byte 2 des Parts
  (0 Mono 1, 1 Mono 2, 2 Poly 1, 3 Poly 2), die vier Noten eines Steps die Bytes 4 bis 7 (0 leer).

## Der [Patch](../glossary.md#patch) (`tools/patch/pad_colors.py`)

Am Sender der LED-Nachrichten, wo die Pad-Farben schon umgerechnet werden: im SEQUENCER-Modus, bei einem Poly-Part und einem
Step, auf dem 2 oder mehr Noten anfangen, nimmt das Pad Pink als Part-Farbe. Eine Note, die per TIE vom Step davor
weiterklingt, zählt nicht mit: legato auf einem Poly-Part gespielt steht sie mit der neuen Note im selben Step, das Pad blieb
bis 1.4.10 trotzdem pink (Nutzer-Meldung zu 1.4.10, Emulator-Fall `chord_counts_only_started_notes`). Ist Part- oder Select-Farbe selbst Pink, die übrige Farbe. Fällt
der Cursor auf so einen Step, gilt die Überlappung wie sonst (mit Rot und Blau: Rot). Mit den Farben der Firmware gehen die
Pads auch durch die Umrechnung, alle anderen Pads bekommen dabei genau die Werte der Firmware. Nicht mit EXIT beim
Einschalten, nicht auf der blauen (dort nicht gemessen).

## Emulator (`tools/emu/menu_cases.py`, `pad_colour_cases`, Hacktribe mit [BLECH](../glossary.md#blech), am Netzteil)

| Fall | Ergebnis |
|---|---|
| Poly 1, Akkorde auf Step 5, 9, 13, eine Note auf 3, 7, 11, 15 | Pad 5, 9, 13 pink, 3, 7, 11, 15 rot |
| dasselbe mit Mono 1 | alle sieben rot |
| Poly 1 mit EXIT beim Einschalten | alle sieben rot |
| Poly 1, Note per TIE in den nächsten Step, dort eine neue Note dazu | rot (bis 1.4.10 pink); mit zwei neuen Noten pink |
| Poly 1, Akkorde auf Step 1 bis 8, Step 8, dann 7 aus | beide Pads dunkel (bis 1.4.10 blieb das Blau des zuletzt ausgeschalteten Steps an: volles Blau galt als "noch nichts geschickt") |
| die übrigen Pad-Farben-Fälle (Seiten, Überlappung, Datei, Power Save) | unverändert bestanden |

Der Fix für das stehengebliebene Blau nimmt die Ausnahme für `0xFF` ("noch nichts geschickt") heraus. Dafür schickt jedes Pad
beim Start einmal seine zweite LED mit: 658 statt 642 LED-Nachrichten in den ersten 6 s, Quelle: Messung (Emulator, PR #897).

Der blasse Schweif einer per TIE gehaltenen Note leuchtet auf Mono- und Poly-Parts gleich; nur das Akkord-Pink gilt allein
für Poly (gelesen in `pad_colors.py`: die Prüfung auf Voice Assign steht nur vor dem Zählen der Akkordnoten).

## Offen

- Am Gerät nicht geprüft.
- Im Stand schickt die Firmware ein Pad nur bei einer Änderung neu. Kommt die zweite Note eines Steps über STEP EDIT dazu,
  ohne dass das Pad neu geschickt wird, wird es erst beim nächsten Neuschicken pink.
- Dieselbe Note zweimal in einem Step zählt als Akkord und zeigt Pink: `pch_starts` zählt jede belegte Notenstelle, die
  nicht per TIE weiterklingt, gleiche Notennummern werden nicht zusammengefasst (gelesen).
