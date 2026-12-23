# ESX-1: Freier Platz für Patches der .BSS

**gemessen im Emulator, offline, hergeleitet.** Stand 2026-12-06. Gemessen im
[ESX-1-Emulator](../esx-emulator.md) an eigenen Kopien von Korgs [Firmware](../glossary.md#firmware) der
[ESX-1](../glossary.md#esx-1) ([Bootloader](../glossary.md#bootloader) 1.01, OS 1.02, [DSP](../glossary.md#dsp)-Programm
1.02), gelesen mit Capstone 5.0.7 (SH-3, Big Endian). Kein Gerät. Zeiten sind Gerätezeit des Emulators. Hier stehen nur
Adressen, Zahlen und Ergebnisse, kein Byte der Firmware.

Die Frage: Wo kann ein [Patch](../glossary.md#patch) der `.BSS` seinen Code und sein RAM ablegen, ohne dass das OS es je
liest, ausführt oder schreibt? Im Abbild der Electribe 2 sind das gelöschte Läufe (`FF`, [Speicherorte](../patcher.md#speicherorte));
die `.BSS` hat hinter dem Speicherpool des Kernels keine
([Das Abbild im RAM](2026-12-06-esx-ausgleichswort.md#das-abbild-im-ram)). Frei ist dort nur, was eine Messung so zeigt.
Ergebnis: das Abbild hinter dem Pool bis zum [Ausgleichswort](../glossary.md#compensation-word), `0x0C1AA3B0` bis
`0x0C27FFDC`, und hinter dem Abbild `0x0C280000` bis `0x0C2CFFE0`. Sie stehen als `FREE_RUNS` und `HIGH_RUNS` in
`data/patch-ram-esx.mjs`; was das für die Patches heißt, steht in [Patcher der ESX-1](../esx-patcher.md#speicherorte).

## Wie gemessen

`tools/esx/emu/ramwatch.py`, in der Form von `tools/emu/ramwatch.py` und `tools/emu/highram_watch.py` der Electribe 2:

```sh
tools/emu/.venv/bin/python tools/esx/emu/ramwatch.py --fw-dir /pfad/zur/firmware --report ohne.json
tools/emu/.venv/bin/python tools/esx/emu/ramwatch.py --fw-dir /pfad/zur/firmware \
    --poison 0x0C1AA3B0:0x0C27FFE0 0x0C280000:0x0C2D0000 --against ohne.json --report gift.json
tools/emu/.venv/bin/python tools/esx/emu/ramwatch.py --fw-dir /pfad/zur/firmware --only starts --canary --report muster.json
```

- **Lesen und Ausführen:** Der Kern markiert vom Einschalten an jedes Byte von `0x0C080000` bis `0x0E000000` (das
  Abbild und das ganze SDRAM dahinter), das ein Lesezugriff nimmt oder das als Befehl läuft (`sh3.Core.watch`).
- **Schreiben:** Eine Schreibmaske hat der Kern nicht. Am Ende jeder Phase vergleicht das Werkzeug das Fenster mit dem
  Stand am Ende der vorigen; ein geändertes Byte zählt als geschrieben. Ein Schreibzugriff mit dem Wert, der schon dort
  steht, fällt so nicht auf; darum läuft alles zweimal, einmal so und einmal "vergiftet": Beim Sprung ins OS werden
  alle Byte der Bereiche oben umgedreht (`--poison`). Was das OS dort schreibt, weicht in einem der beiden Läufe ab.
  Je Phase nennt der Bericht dazu das erste Byte hinter dem Abbild, das gelesen, ausgeführt oder geschrieben wurde
  (`first_behind`), und ab dem Sprung ins OS die Adressen der Byte, die sich in Code und Daten des OS ändern
  (`written_at`).
- **DMA:** Jede Übertragung geht durch `Machine.dma_transfer` und wird dort mit ihren Adressen festgehalten.
- **Phasen:** der Bootloader (Einschalten bis zum Sprung ins OS), der Start des OS (bis zur Hauptschleife), danach die
  Phasen des Laufs. Der Sprung ins OS und die Hauptschleife sind Ausstiege des Kerns, auf den Takt genau.
- **Gleiches Verhalten:** Mit Gift müssen je Weg die Zeit des Sprungs ins OS und der Hauptschleife, das Protokoll des
  Displays, die Programmier- und Löschbefehle an NAND und Karte (Befehl und Seite, in ihrer Reihenfolge), was MIDI
  hinausgeht und die Asserts gleich bleiben (`--against`), im Lauf dazu der Stand am Ende jeder Phase.
- **Wer zugreift:** Der Kern markiert Byte, keine Befehlszähler. Welcher Code einen Bereich erreicht, sucht das Werkzeug
  offline: die Wörter des OS mit einem Wert in ihm und die pc-relativen Ladebefehle, die eines davon nehmen.
- Das SDRAM hinter dem Abbild beginnt mit Nullen, wie es der Emulator anlegt (Modellannahme). Mit dem Muster der
  Electribe 2 dort (`--canary`: jedes Wort seine Adresse XOR `0x5A5AA5A5`, wie `tools/device/canary.py` es auf der
  Electribe 2 legt) bleiben die 9 Starts ins OS, die ein neues NAND in die Recovery führt (die 7 Wege ins OS von einem
  neuen NAND und `normal_blank` ohne und mit Karte), bei `Recovery` `Wait.` stehen, bis ihre Zeit um ist (2,5 s, mit
  Karte 8 s), und schreiben nichts ins NAND; mit Nullen sind es 1312 Programmier- und Löschbefehle. Die übrigen 67
  Starts, "All Init" mit Bestätigung eingeschlossen, gehen wie mit Nullen (gemessen im Emulator). Was das OS dort liest,
  bevor es schreibt, ist **offen**.
- Auf der Karte des Laufs liegt nichts von Korg: `fat12.py` legt sie leer an, `USER.ESX` schreibt das OS selbst. Die
  Karte der Startwege entsteht beim Lauf und bleibt im Speicher: `USER.ESX`, vom OS mit `Save` `All` vom NAND nach
  "All Init" geschrieben, und die eigene `.BFS`, `.BSS` und `.BDS` als `SYSTEM.BFS`, `SYSTEM.BSS` und `SYSTEM.BDS`.

## Wege und Phasen

**Startwege**, je bis zur Hauptschleife oder 2,5 s: alle Wege von `bootmap.scenarios()` von einem neuen NAND (24) und
vom NAND nach "All Init" (25, mit dem Start von einem neuen NAND), dazu "All Init" mit seiner Bestätigung von einem neuen
NAND. Dann alle 25 Wege noch einmal vom NAND nach "All Init" mit der Karte im Schacht, je bis zur Hauptschleife oder 8 s,
dazu SysVerUp mit der Karte und seinem `Sure?`, mit PLAY bei 0,5 s bestätigt: zusammen 76 Starts. 23 davon springen ins
OS. Ohne Karte sind es der normale Start (als `normal` und als Weg `normal`), SHIFT, PATTERN+SAMPLE, REC+PartEdit,
SysVerUp und der [Notschalter](../glossary.md#notschalter) (`kill_switch`, STOP/CANCEL gehalten), je mit beiden NAND,
dazu `normal_blank` und "All Init" (Hauptschleife bei 4697,5 ms); mit Karte der normale Start (als `normal` und als Weg
`normal`, Hauptschleife bei 744,3 ms), `normal_blank` (2241,2 ms), SHIFT (648,2 ms), PATTERN+SAMPLE, REC+PartEdit und
der Notschalter. Die übrigen 53 bleiben im Bootloader und starten das OS nicht. Mit der Karte tun diese Wege das:

| Weg mit Karte | Display am Ende | Programmier- und Löschbefehle ans NAND | Marker |
|---|---|---|---|
| FlsVerUp | `Service` `Sector`: Der Emulator lässt das Flash nicht schreiben | 0 | gemessen im Emulator |
| ND VerUp | `Complete` `UpDate` | 4224 | gemessen im Emulator |
| DSPVerUp | `Turn OFF` `Please` | 1980 | gemessen im Emulator |
| NAND Fmt, Modus 7 | `Turn OFF` `Please` | 6204 | gemessen im Emulator |
| factory 18 | `AllFl Ld` `Error` | 6204 | gemessen im Emulator |
| SysVerUp | `SysVerUp` `Sure?`; bestätigt `SameVer.` `NoUpDt`: Auf der Karte liegt dieselbe Version wie im NAND, er aktualisiert nichts | 0 | gemessen im Emulator |
| USRVerUp | `FileLdEr` `IPLMod`: Auf der Karte liegt keine `.BUS` | 0 | gemessen im Emulator |
| ESX->EMX | `FlLoadEr` `CkCard`: Die Dateien der EMX-1 fehlen | 0 | gemessen im Emulator |
| die übrigen 9: Pannel, die fünf Versionen, All Init, TubeGain, factory 19 | wie ohne Karte | 0 | gemessen im Emulator |

**Der Lauf**: vom NAND nach "All Init", mit einer Karte, Hauptschleife bei 743,3 ms, dann diese Phasen (Stand am Ende,
gezählt ab dem Einschalten):

| Phase | Ende (s) | NAND | Karte | MIDI hinaus |
|---|---|---|---|---|
| Hauptbild, ruhig | 1,75 | 0 | 0 | 49 |
| Spielen: Parts, Steps, PLAY, Noten und Controller über MIDI hinein, Regler, Drehgeber, Effect-Schalter | 9,15 | 0 | 0 | 450 |
| Patternwechsel beim Spielen und gestoppt, Program Change hinein | 13,1 | 0 | 0 | 647 |
| Menüs: KEYBOARD, PART EDIT, STEP EDIT, SONG, SAMPLE, SHIFT-Funktionen, 14 Seiten des Global-Menüs, `MIDIUtil` | 35,7 | 0 | 0 | 1697 |
| Karte: `CardMenu`, `Save`, `All`, `USER.ESX` geschrieben | 41,85 | 0 | 4867 | 1992 |
| Karte: `CardMenu`, `Load`, `All`, `USER.ESX`, `Sure?` `Yes` | 52,85 | 6072 | 4867 | 2520 |
| MIDI-Dump hinaus: `MIDIUtil`, `Dump`, `PtBnkB`, `Transmit`, PLAY; eine [SysEx](../glossary.md#sysex)-Nachricht mit 313 059 Byte | 58,0 | 6072 | 4867 | 2724 |
| MIDI-Dump hinein: dieselbe Nachricht zurück, 3125 Byte je 0,1 s; das Display zeigt `Receive` | 70,1 | 8184 | 4867 | 2863 |
| Sampling: SAMPLE, SHIFT + REC (`SmplMode` `Mono`, dann `Stereo`), REC, PLAY, 2 s, STOP (`NewSmpl`) | 82,5 | 8184 | 4867 | 2947 |
| WRITE, dann MIDI hinein: Start, Clock, Stop | 85,7 | 8217 | 4867 | 3100 |

## Das Abbild hinter dem Pool

| RAM, Ende exklusiv | Was | Ergebnis | Marker |
|---|---|---|---|
| `0x0C1AA3B0` bis `0x0C27FFDC` (875 564 Byte) | gelesen, ausgeführt, nach dem Sprung ins OS geschrieben, per DMA bewegt | auf allen 76 Starts und in allen Phasen des Laufs nichts, ohne und mit Gift | gemessen im Emulator |
| dasselbe | beim Sprung ins OS | auf allen 23 Wegen ins OS und im Lauf Byte für Byte wie in der Datei | gemessen im Emulator |
| `0x0C27FFDC` bis `0x0C27FFE0` (das Ausgleichswort) | wie oben | nichts | gemessen im Emulator |
| `0x0C27FFE0` bis `0x0C280000` (der Kopf) | wie oben, nach dem Sprung ins OS | nichts | gemessen im Emulator |
| die 76 Starts und der Lauf mit Gift | Verhalten | wie ohne Gift, alle 77 gleich | gemessen im Emulator |

Damit gilt das Ergebnis von [Wortsumme, Ausgleichswort und Start-Haken](2026-12-06-esx-ausgleichswort.md) auch für die
Wege, die dort fehlten: Laden von der Karte, die Dumps in `MIDIUtil`, Sampling und die Startwege mit der Karte.

## Hinter dem Abbild

Ohne Karte fasst der Bootloader auf keinem Start etwas hinter dem Abbild an. Mit der Karte lädt er bei FlsVerUp, ND
VerUp, NAND Fmt, Modus 7 und factory 18 die Datei ab `0x0C2CFFE0`, bei DSPVerUp ab `0x0C800000`; SysVerUp liest und
schreibt ab `0x0C2D0000` (gemessen im Emulator, je das erste Byte hinter dem Abbild, das ein Weg liest oder schreibt).
Bootloader und OS zusammen:

| RAM, Ende exklusiv | Wer | Marker |
|---|---|---|
| `0x0C280000` bis `0x0C2CFFE0` | niemand: gelesen, ausgeführt, geschrieben, DMA nichts, auf allen 76 Starts, die Updates des Bootloaders eingeschlossen, und in allen Phasen des Laufs, ohne und mit Gift | gemessen im Emulator |
| `0x0C2CFFE0` bis `0x0C2D0000` | der Bootloader lädt bei seinen Updates von der Karte die Datei hierher, ihren Kopf zuerst: Er liest und schreibt ab genau `0x0C2CFFE0`. Die Adresse laden `0x0C0084CC`, `0x0C00857C`, `0x0C008704`, `0x0C0087B2` und `0x0C0099E8` | gemessen im Emulator, die Ladebefehle offline |
| `0x0C2D0000` bis `0x0C3DC000`, `0x0C400000` bis `0x0C430000`, `0x0C480000` bis `0x0C505000` | der Start des OS liest und schreibt dort (der Globalblock ab `0x0C2D0000`); `Save` liest bis `0x0C409000` und ab `0x0C42F000` bis `0x0C524000`, `Load` schreibt in `0x0C2D0000` bis `0x0C2D1000` | gemessen im Emulator |
| `0x0C520000` bis `0x0DD20000` | der Start von einem neuen NAND und "All Init" schreiben und lesen ihn ganz, Sampling schreibt in `0x0C520000` bis `0x0C521000` | gemessen im Emulator |
| `0x0DD80000` bis `0x0DF00000` | beim Spielen und auf dem Hauptbild liest das OS dort | gemessen im Emulator |
| `0x0C480000` bis `0x0E000000` | "All Init" liest beim Start bis zum Ende des SDRAM | gemessen im Emulator |

Frei bleibt hinter dem Abbild nur `0x0C280000` bis `0x0C2CFFE0`. Den Puffer dahinter benutzen nur die Updates des
Bootloaders, die das OS nicht starten; ein Patch bleibt trotzdem davor. Was hinter dem Puffer liegt, nennt
`data/patch-ram-esx.mjs` als Regionen `update-buffer` und `os-sdram`.

## Code und Daten des OS

Ab dem Sprung ins OS ändert das OS in seinem Code und seinen Daten (`0x0C080000` bis `0x0C0ED9F0`) Byte, nie per DMA:
auf jedem Startweg ins OS 18 bis 44, im Lauf ab der Hauptschleife je Phase 4 bis 18, über alle Wege und Phasen 61
verschiedene, alle in `0x0C0E08EB` bis `0x0C0E0EB8` (gemessen im Emulator, ohne und mit Gift dieselben). Ein Schreibzugriff mit dem Wert, der dort schon steht,
fällt nicht auf, weil dieser Bereich nicht vergiftet wird; welche Byte das OS dort sonst schreibt und was sie sind, ist
**offen**. Ein Patch, der dort Bytes ändert, darf keines davon treffen ([Patcher der ESX-1](../esx-patcher.md#speicherorte)).

## Die Wörter des OS, die dorthin zeigen

**Offline**, im Code und den Daten des OS (Datei `0x20` bis `0x6DA10`), Wörter auf Wortgrenzen; die Spalten danach
**gemessen im Emulator**, über alle Läufe oben:

| Wert im 64-KiB-Block | Wörter | von einem pc-relativen Befehl geladen | liefen als Befehle | als Daten gelesen |
|---|---|---|---|---|
| `0x0C200000` | 1 | 0 | 0 | 0 |
| `0x0C240000` | 7 | 0 | 1 | 0 |
| `0x0C250000` | 13 | 0 | 6 | 0 |
| `0x0C260000` | 12 | 0 | 8 | 0 |
| `0x0C290000` | 2 | 0 | 0 | 0 |
| `0x0C2C0000` | 1 | 0 | 0 | 0 |

Die 33 Wörter, die auf das Abbild hinter dem Pool zeigen, und die 3, die auf den freien Lauf hinter dem Abbild zeigen,
lädt kein Befehl pc-relativ; 15 von ihnen liefen als Befehle, deren Bytes nur zufällig wie eine Adresse aussehen, und
keines wurde als Daten gelesen. Was die übrigen 21 sind, ist **offen**; auf den gemessenen Wegen griff über keines etwas
auf die Bereiche zu (die Tabellen oben).

## Ergebnis

- `FREE_RUNS`: `0x0C1AA3B0` bis `0x0C27FFDC`, Code und RAM von Patches (gemessen im Emulator).
- `HIGH_RUNS`: `0x0C280000` bis `0x0C2CFFE0`, Puffer von Patches (gemessen im Emulator, das Ende mit den Updates des
  Bootloaders).
- Bytes, die ein Patch dort ablegt, sind Korgs übrige Bytes der Datei, kein `FF`: Das `expect` einer Änderung dort ist
  der Hash der Bytes der eigenen `.BSS`.

## Offen

- Am Gerät ist nichts davon geprüft.
- Nicht gelaufen: das Ausschalten (der Emulator trennt die Versorgung sofort, Modellannahme), Resampling (`SmplMode`
  bietet nur `Mono` und `Stereo`; wie die ESX-1 resampelt, ist offen), Sampling mit einem echten Signal (der Briefkasten
  des DSP liefert Nullen), SHIFT beim Einschalten mit einem DSP-Programm von der Karte (welchen Namen das OS dort sucht,
  ist offen), USRVerUp mit einer Datei (unter den eigenen Dateien ist keine `.BUS`),
  SysVerUp mit einer anderen Version auf der Karte (mit derselben aktualisiert er nichts), das Schreiben des Flash bei
  FlsVerUp (der Emulator lässt es nicht zu), ESX->EMX (die Dateien der EMX-1 gibt es hier nicht), Samples und andere
  Dateien von der Karte, Song-Wiedergabe über längere Zeit, der Audio-In-Part.
- Was das OS beim Start hinter dem Abbild liest, bevor es dort schreibt (oben, Wie gemessen).
- Was die 21 Wörter sind, die auf die freien Bereiche zeigen und nie liefen.
- Welche Byte das OS in seinem Code und seinen Daten sonst schreibt (oben, Code und Daten des OS).
