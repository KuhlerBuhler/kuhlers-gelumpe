# IFX-Last im DSP: Zyklen je Part-Zustand, im Simulator

Alles lief im GNU-Blackfin-Simulator (Worker aus `tools/emu/blackfin_backend.py`).
Kein Gerät wurde angesprochen. Firmware: Hacktribe auf 2.02. Begriffe für die
Part-Wörter wie im [DSP-Modell](2026-11-12-dsp-modell.md).

## Aufbau

- Stand: DSP-Speicher nach 3 s Modellzeit gekoppeltem Lauf (ARM + DSP, Eingang
  Stille), ohne Hauptbildschirm. Der gekoppelte Lauf erreicht den Hauptbildschirm
  nicht (ARM wartet bei `0xC001462C` auf den DSP), darum sind die Part-Werte nicht
  vom ARM gesetzt, sondern bis auf die unten genannten Wörter null.
- Die Scratchpad-Tabellen ab `0xFFB00000` (u. a. Filtertabelle `0xFFB000E0`) baut
  die Boot-Init `0x01F0BD20` und `0x01F0BD48`. Beide wurden vor der Messung von
  Hand aufgerufen, ohne sie stürzt der Rahmen mit Part an ab.
- IFX-Typ: Feldparameter wie der FIFO-Handler `0x17FF8` sie schreibt (`B[0xFF900008]`
  = Typ, `B[0xFF900009]` = Ziel, `B[0xFF803CFA]` = 1), dann der Lader `0x1859C`
  8000 mal von Hand. Delay- und Mod-Typen (Chorus, Flanger, Ring Mod, Short Delay)
  brauchen rund 3100 Aufrufe, weil Zustand 4 je Aufruf nur 0x40 Byte Puffer löscht.
- Gemessen wird der Audio-Block: 4 mal Rahmenfunktion `0xFFA0141A`
  (R0 = `0xFF900EAC`, R1 = `0xFF800748`) plus Aufschubschreiber `0x01F0E48C`.
  Ein Block sind 4 Samples. Zyklen aus `CYCLES` vor und nach jedem Aufruf.
- Part an: Wort 0 = 1. IFX ON: Wort 92 (`+0x5C`) = `0x7FFF0000`, aus = 0.
- Eingang null, keine Stimme spielt, Master-FX nicht eingestellt. Die Zyklen sind
  über alle Blöcke konstant (50 Blöcke, min = max).

Takt: 516096000 Hz ist hergeleitet, nicht am Gerät gemessen. Das DSP-Programm stellt die PLL auf MSEL 21
([Ton im Emulator](../ideen/52-ton-im-emulator.md), Punkt 3). Mit einem Audio-Quarz von 24,576 MHz ergibt das
516 MHz, mit 25 MHz wären es 525 MHz. Welcher Quarz verbaut ist, ist offen. Der ARM ist ein eigener Chip mit eigenem Takt. Bei 48 kHz
ergibt das 10752 Zyklen je Sample, 43008 je Block.

## Gemessen

Rahmen = ein Sample, Block = 4 Rahmen plus Aufschub. Anteil am Block-Budget 43008.

| Zustand | Rahmen | Block | Anteil |
|---|---:|---:|---:|
| alle Parts aus (Leerlauf) | 1368 | 5525 | 12,8 % |
| Part 1 an, Punch | 1621 | 6537 | 15,2 % |
| Part 1 an, Punch, IFX ON = 0 | 1621 | 6537 | 15,2 % |
| Part 1 an, Ring Mod | 1819 | 7329 | 17,0 % |
| Part 1 an, Ring Mod, IFX ON = 0 | 1819 | 7329 | 17,0 % |
| Part 1 an, Flanger | 1792 | 7221 | 16,8 % |
| Part 1 an, Distortion | 1787 | 7201 | 16,7 % |
| Part 1 an, Phaser | 1786 | 7197 | 16,7 % |
| Part 1 Schalter 0 (IFX geladen) | 1368 | 5525 | 12,8 % |
| 16 Parts an, Punch | 5416 | 21717 | 50,5 % |
| 16 Parts an, Ring Mod | 8584 | 34389 | 80,0 % |
| 16 Parts an, Flanger | 8152 | 32661 | 75,9 % |
| 16 Parts an, Distortion | 8072 | 32341 | 75,2 % |
| 16 Parts an, Phaser | 8056 | 32277 | 75,0 % |
| 16 Parts an, je Typ, IFX ON = 0 | gleich wie an | gleich wie an | |

Zusatzfall, beide Effektfelder je Part geladen (Feld 2p und 2p+1). Ob die Firmware
das im Betrieb so belegt, ist offen, darum nur als obere Grenze:

| Zustand | Rahmen | Block | Anteil |
|---|---:|---:|---:|
| 16 Parts, Ring Mod, beide Felder | 11752 | 47061 | 109,4 % |
| 16 Parts, Distortion, beide Felder | 10728 | 42965 | 99,9 % |
| 16 Parts, Phaser, beide Felder | 10696 | 42837 | 99,6 % |
| 16 Parts, Punch, beide Felder | 5416 | 21717 | 50,5 % |
| 16 Parts, Flanger, beide Felder | Worker stürzt ab (Status 2) | | |

Prozessfunktion des Typs allein, indirekter Aufruf mit Messrahmen (ein leerer
`RTS`-Aufruf kostet im Rahmen 14):

| Typ | Funktion | Zyklen |
|---|---|---:|
| Punch / No Effect | `0xFFA01348` | 41 |
| Cheap Comp | `0xFFA08D98` | 72 |
| Acid Driver | `0xFFA08E7C` | 91 |
| Level Mod | `0xFFA0777C` | 128 |
| 2Band EQ | `0xFFA08508` | 135 |
| Filter | `0xFFA075D0` | 135 |
| Tremolo | `0xFFA00FE4` | 140 |
| SR1 Comp / Limiter | `0xFFA00AD0` | 164 |
| mKP2 Comp | `0xFFA078D8` | 173 |
| Chorus | `0xFFA002B8` | 188 |
| Exciter | `0xFFA08B84` | 194 |
| Decimator | `0xFFA00C80` | 196 |
| Short Delay | `0xFFA08998` | 196 |
| 4Band EQ | `0xFFA086A8` | 199 |
| Phaser | `0xFFA08F48` | 206 |
| Distortion | `0xFFA09138` | 207 |
| Flanger | `0xFFA0048C` | 212 |
| Ring Mod | `0xFFA007D0` | 239 |

Befehle (Skripte liegen außerhalb des Repos):

```
python3 -I bench_worker.py SNAP.z CASE.json tools/emu
UNITS=4,22,18,15,19 BLOCKS=50 LOADCALLS=8000 python3 -I run_cases.py SNAP.z OUT tools/emu frames
UNITS=0,...,24 python3 -I run_cases.py SNAP.z OUT tools/emu units
```

## Offline: die Part-Schleife `0xFFA019DE`

Disassembliert aus dem DSP-Code der Firmware:

- Schleife über `LC0 = [0xFF9030A4 + 0xE8]` = 16 Parts, `P2` = Part-Block ab
  `0xFF800B08`, Abstand `0x1B4`.
- Nur zwei bedingte Sprünge im Rumpf: `0xFFA01A06` und `0xFFA01CB6` (Rampe).
- `0xFFA01A06` prüft Wort 0 (Schalter). Bei 0: `P2 += 0x1A4`, 6 Ausgangswörter
  löschen, Sprung nach `0xFFA01DC8` an allen drei Aufrufen vorbei.
- Sonst laufen drei Aufrufe ohne Bedingung: `CALL (P1)` bei `0xFFA01A72`
  (Part-Filter aus Tabelle `0xFFB000E0`, Index Wort 10), `CALL (P0)` bei
  `0xFFA01B26` (Effektfeld 2p), `CALL (P0)` bei `0xFFA01B74` (Effektfeld 2p+1).
- Wort 92 (IFX ON) steuert keinen Sprung in der Schleife.

## Hergeleitet

- **Schalter 0 überspringt den IFX:** ja. Offline der Sprung `0xFFA01A06`, gemessen
  gleiche Zyklen wie Leerlauf (1368 je Rahmen) mit geladenem Ring Mod.
- **IFX ON = 0 rechnet weiter:** ja. Kein Sprung auf Wort 92, gemessen in allen
  Fällen gleiche Zyklen wie IFX an.
- **Ersparnis Part aus statt IFX aus:** Part aus spart je Part 253 Zyklen je Rahmen
  mit Punch, 451 mit Ring Mod (1012 bzw. 1804 je Block). IFX ON = 0 spart 0.
  Prüfung: 1368 + 16 × 253 = 5416 und 1368 + 16 × 451 = 8584, beides wie gemessen.
- **16 Parts gegen 48 kHz:** mit einem Effektfeld je Part bleibt der schwerste Typ
  (Ring Mod) bei 80 % des Budgets beim gewählten Takt. Mit beiden Feldern liegen
  Ring Mod über, Distortion und Phaser knapp unter dem Budget.

## Grenzen

- Simulator-Zyklen, nicht Gerätezyklen. Cache- und SDRAM-Wartezeiten modelliert
  der GNU-Simulator nicht wie das Gerät.
- Keine Stimme spielt, Eingang null, Part-Parameter außer Schalter, IFX ON und
  Lader-Wörtern null. Andere Tasks (Sequenzer, Master-FX, Postfach) sind nicht im
  Block enthalten.
- Der Takt 516096000 ist gewählt. Ist das Gerät langsamer, steigen alle Anteile.
- Lader und Scratchpad-Init wurden von Hand getrieben, nicht vom ARM ausgelöst.
- Offen: warum der gekoppelte Lauf den Hauptbildschirm nicht erreicht, und warum
  Flanger mit beiden Feldern den Worker beendet.

## Nachtrag 1. Dezember: Vorprüfung für IFX-Ruhe

Die folgenden Ergebnisse stammen aus dem QEMU-Worker und dem ARM-Emulator,
ohne Gerätezugriff. Referenzen waren die drei bekannten Originale, keine schon
gepatchte Kopie. Die ursprünglichen GNU-Zahlen oben bleiben eine eigene Messung.

### Signal und Zustand

Der Effekt verarbeitet einen eigenen Puffer: das erste Wort des Feldkontexts
zeigt darauf, Eingang bei `+0`, Ausgang bei `+8`. Die Part-Schleife mischt den
Effektausgang mit dem trockenen Signal. Wort 92 ist der Zielwert des IFX-Schalters,
Wort 93 sein laufender Wert und Wort 94 die Trockenverstärkung daneben: nach der
Mischung aus Wort 38 (nass) und 39 (trocken) rechnet die Schleife
`93 · Mischung + 94 · trocken`. Wort 38 und 39 folgen Wort 37, nicht dem Schalter.
Ein Bypass darf erst greifen, wenn **Wort 92 und Wort 93 null sind**, damit die
vorhandene Rampe ausklingen kann. Mit IFX ON aus erreicht Wort 93 nach 141
Rahmen null, im selben Rahmen steht Wort 94 auf seinem Endwert `0x7FB90000`
(Quelle: Messung, QEMU-Worker, HT und blau).

Auf Hacktribe wurden für alle 18 Insert-Prozessfunktionen jeweils 32
Zufallseingänge vor der Feldverarbeitung eingesetzt. Mit Wort 92 und Wort 38
null war das Signal vor dem Part-Pegel beim Überspringen beider
Feldaufrufe immer bitgleich. Das ist ein Bypass-Spike, noch kein Nachweis eines
fertigen Patches. Der gemessene Ausschnitt kostete mit Punch 131 statt 67,
mit Ring Mod 329 statt 67 QEMU-Zyklen. Die Differenz enthält die Aufrufkosten;
sie ist keine Nettoersparnis einer neuen Routine.

Die Init-Adresse steht im Deskriptor bei `+0x20`, die Prozessfunktion bei
`+0x18`; `+0x1C` ist das exklusive Ende des Prozesscodes. Die Init löscht nicht
den vollständigen Delay-Puffer und verändert bei vielen Typen auch die
Koeffizienten. Ein Reset muss die eingestellten Koeffizienten erhalten und
große Puffer über mehrere Samples leeren. Ein bloßer Init-Aufruf beim
Wiedereinschalten wäre daher unzureichend. Noch offen bleiben der Nachweis
eines solchen Resets und sein Zeitbudget bei kurzem Aus- und Einschalten.

### Noten, Mute und Stimmen

Auf HT, Rot und Blau senden MIDI, Pads und Sequenzer auch bei stummem Part
weiter Noten an den DSP. Der normale Notenweg schaltet den Part wieder an;
Entstummen ohne neue Note tut das nicht. Der Abschaltaufruf lässt offene
Stimmen bestehen. Ruhe darf deshalb zusätzlich nur ohne aktive DSP-Stimme
erkannt werden. Die Stimmenschleife spart durch den Part-Schalter selbst
keine weitere Arbeit.

| Stelle | HT und Rot | Blau |
|---|---|---|
| Noten-Setup | `0xC0098604` | `0xC0085B80` |
| Part einschalten | `0xC0093988` | `0xC0081650` |
| Part ausschalten | `0xC0093A20` | `0xC0081680` |
| DSP-Rahmen | `0xFFA0141A` | `0xFFA01406` |
| Part-Basis, Abstand `0x1B4` | `0xFF800B08` | `0xFF800AA0` |
| Filteraufruf | `0xFFA01A72` | `0xFFA019EE` |
| Feldaufrufe | `0xFFA01B26`, `0xFFA01B74` | `0xFFA01AA2`, `0xFFA01AF0` |
| Gemischtes Signal vor Part-Pegel | `0xFFA01BB6` | `0xFFA01B32` |
| Deskriptortabelle | `0x4C30` | `0x4C74` |

Die 24 DSP-Stimmen beginnen bei `0xFF900EAC`, Abstand `0x68`: Wort 0
entscheidet, ob der Generator läuft; Wort 25 ist das Routing, zweimal die
Partnummer. Ein Monitor muss vor dem Mute-Pegel messen und aktive Stimmen
ausschließen. Bei Sampler-Stereopaaren müssen beide Parts die Ruhebedingungen
erfüllen; abgeschaltet wird über den Eigentümer mit gesetztem Paarargument.

### Platz und Start

Die beiden unreferenzierten Bibliotheks-Wrapper `0xFFA0A470..0xFFA0A4B8`
und `0xFFA0B89C..0xFFA0B8E4`, blau jeweils `-0x218`, blieben im gekoppelten
Start mit laufendem Audio-Leerlauf unberührt: an beiden Eintritten gesetzte
Ausnahmen wurden in drei Sekunden Modellzeit auf keinem Build ausgeführt.
Das ist ein begrenzter Startnachweis, kein Beleg für sämtliche Betriebsarten.

Der gemeinsame [SDRAM-Kandidat](2026-11-20-dsp-sdram-freiraum.md) ab
`0x01F12000` bietet Platz für eigenen Code und Zustand. Ein neuer Ladeweg
kann die vorhandenen Dateioffsets des DSP-Stroms erhalten: dessen großer
Null-Füllblock vor den oberen Codeblöcken wird bis zum Ende des eigenen Bereichs erweitert (heute `0x01F1B000`: Code ab `0x01F18000`, Zustand ab `0x01F1A000`, hinter dem blauen Resampling-Abgriff ab `0x01F12000`).
Alle späteren Originalblöcke werden danach unverändert geladen. Im nativen
Start mit dieser Füllgrenze und den beiden Ausnahmen erreichten alle drei
Builds den Hauptbildschirm, ohne ARM-Assertion oder DSP-Ausnahme; der neue
Zustandsbereich blieb null. Kleine Dispatcher können so bis zum vollständig
geprüften ARM-Upload des eigenen Codes den Originalpfad benutzen.

Ein zunächst untersuchtes Fenster in Datenbank A war trotz fehlender direkter
Referenzen nach dem Start beschrieben und wurde verworfen. Unbeschriebene
Bytes allein sind kein hinreichender Freiraumnachweis.

Der Host-Schreibweg `0xC0014284` (blau `0xC000FB44`) überträgt nichts, wenn
weniger als 16 Halbwörter geschrieben werden: sein Kern `0xC0014C34` (blau
`0xC00104F0`) kehrt bei `count <= 15` ohne Transfer zurück. Erst der gekoppelte
Start mit ARM und QEMU-DSP zeigte das: die Laufzeit lud den Code korrekt hoch,
der Kopf mit 4 Halbwörtern kam aber nie an, die Aktivierung scheiterte auf
allen drei Builds. Die Laufzeit schreibt deshalb nur ganze 16-Halbwort-Blöcke:
den Kopf bei `STATE` (Einsprünge, danach Nullen) und ihren eigenen Block bei
`STATE + 0x30` (Scharf-Halbwort, Schlafmaske bei `+0x34`). Danach meldeten
alle drei Builds im gekoppelten Start Laufzeit bereit, DSP scharf, Code und
Einsprünge korrekt, ohne Assertion. Quelle: Messung (Disassembly und
gekoppelter Emulatorstart, kein Gerät).

## Nachtrag 2. Dezember: IFX aus im QEMU-Worker

Die Budget-Zahlen und den Ablauf im Dispatcher ersetzt der Nachtrag vom 23. Dezember.

Alle Werte aus dem QEMU-Worker, kein Gerät; Budget 516096000 / 48000 = 10752
Zyklen je Sample. Quelle: Messung (`tools/dsp/ifx_quiet_qemu.py`).

Ein Part mit IFX ON aus kostet nach der Rampe von Wort 93 für alle 18
Insert-Typen gleich viel: HT und Rot 1531 Zyklen statt 1551 (Typ 4) bis 1749
(Typ 22), Blau 1515 statt 1535 bis 1731. Mit IFX an bleibt das Signal
bit-gleich zum Original, ebenso beim Abschalten, Rampen und Kaltstart (je 18
Typen, HT und Blau).

16 Parts mit Typ 22, alle IFX an, alle 16 Ruhezähler gesättigt:

| | HT/Rot | Blau |
|---|---|---|
| Original | 9444 | 9336 |
| gepatcht, Dauerzustand | 10468 | 10360 |
| gepatcht, Einschaltrampe, Ruhezähler kommen einzeln dazu | bis 10745 | bis 10637 |
| alle Ruhezähler aus (Maske 0) | 10116 | 10008 |
| alle IFX aus | 6308 bis 7460 | 6232 bis 7384 |
| während des Effekt-Resets im Hintergrund | bis 10325 | bis 10219 |
| nach dem Reset | bis 10551 | bis 10443 |

Der Effekt-Dispatcher prüft im Dauerzustand nur Wort 93 im L1 des Parts. Ist
es unter `0x08000000`, also in den ersten zwei Samples einer Einschaltrampe,
liest er zusätzlich Wort 92 und das Aus-Wort in `STATE + 0x1c`. Der Monitor
kostet je Part einen Zähler-Schritt; ein Part, der neu in die Maske kommt,
kostet zusätzlich einen Speicherzugriff. Kamen alle 16 im selben Sample wie
die Rampe dazu, lag dieses Sample auf HT bei 10820 Zyklen, also über dem Budget.
Deshalb gibt die ARM-Seite je Tick (40 ms) höchstens einen neuen Part frei
(`IQ_NEW_BITS` in `tools/patch/script_ifx_quiet.s`); alle 16 ruhen dann 640 ms
nach Ablauf der 5 s. Der Budget-Lauf setzt die Maske genauso schrittweise,
jeweils ein Sample auseinander, was enger ist als am Gerät. Der Abstand zum
Budget bleibt mit 7 Zyklen knapp.

Wort 93 schreibt nur der Glätter der Firmware (`0xFFA01D5A` auf HT/Rot,
`0xFFA01CCA` auf Blau): ein Watch auf Wort 93 von Part 0 über alle 18
Insert-Typen, mit IFX an und aus vor dem Laden, Umschalten und
Hintergrund-Aufrufen, sah keinen anderen Schreiber. Am Gerät springt das Wort
beim Antriggern trotzdem auf den Zielwert (siehe unten, "Reset in der
Hauptschleife"). Der Schreiber bei DSP
`0x13114` (aufgerufen von `0x134f6`) schreibt eine andere Struktur.

Der Effekt-Reset nach dem Wiedereinschalten liefert für die Hall- und
Delay-Typen 17, 18 und 24 über 4096 Null-Samples und 256 Signal-Samples
dieselbe Ausgabe wie ein frisch geladener Effekt, ohne Rest-Echo (HT und
Blau, je rund 3020 Hintergrund-Aufrufe). Längere Beobachtungen scheitern im
Worker schon am unveränderten Programm: mit Typ 17 erreicht dessen
Rahmenaufruf nach rund 5170 Null-Samples den Eingangs-Haltepunkt nicht mehr.

## Nachtrag 23. Dezember: kürzerer Pfad je Part und Sample

Alle Werte aus dem QEMU-Worker, kein Gerät, mit der BLECH-Röhrenkurve
(`tube-curve.json`, blau `tube-curve-synth.json`), 16 Parts mit Typ 22.
Quelle: Messung (`tools/dsp/ifx_quiet_qemu.py`, Budget-Ablauf).

| | HT/Rot | Blau |
|---|---|---|
| Original | 9454 | 9346 |
| gepatcht, Dauerzustand | 10174 | 10066 |
| gepatcht, ungünstigstes Sample (Rampe zurück nach dem Reset) | 10523 | 10415 |
| Maskenwechsel | bis 10297 | bis 10189 |
| alle 16 IFX blenden gleichzeitig aus | bis 10478 | bis 10370 |
| während des Effekt-Resets | bis 10251 | bis 10145 |
| alle IFX aus | bis 6794 | bis 6718 |

Der Monitor läuft ganz im L1-Code: ein Vergleich der ARM-Maske mit der
zuletzt übernommenen, dann ein Zählerschritt gegen eine Obergrenze je Part
(`STATE + 0x180`, 240000 bei gesetztem Bit, sonst 0). Nur ein Maskenwechsel
springt in den SDRAM-Code, der neue Zähler zurücksetzt und die Obergrenzen
neu schreibt. Beide Einsprünge sichern ASTAT nicht: an beiden Stellen
schreibt der Originalcode CC, bevor er es wieder liest. Der Effekt-Dispatcher
liest im L1 das Aus-Wort `STATE + 0x1c` und Wort 92; erst wenn Wort 92 auf 0
steht, auch Wort 93. Das ungünstigste Sample bleibt 229 Zyklen (HT/Rot) und
337 Zyklen (Blau) unter dem Budget von 10752.

**Welche Effekte entfallen (gelesen, `unit_skips` in `tools/patch/ifx_quiet_dsp.s`):** nur einstufige ohne eigenen LFO. Das zweite
Feld ist leer (Unit 0 oder 4), und die Unit des ersten Felds steht in der Maske `SKIP_UNITS` (`0x010187DE`: 1 bis 4, 6 bis 10, 15,
16, 24). Der Reset löscht nur das erste Feld, deshalb laufen zweistufige Effekte und der Limiter (Unit 5) auch bei IFX ON aus weiter.
Die Units mit LFO behandelt der Nachtrag vom 31. Dezember.

## Nachtrag 23. Dezember: Daten-Cache des DSP

Am Gerät (rot, Hacktribe mit BLECH, gelesen über den Host-Port) stand die
Schlafmaske `0xFF7F` bei `STATE + 0x34`, die zuletzt übernommene Maske bei
`STATE + 0x14` und alle 16 Obergrenzen aber dauerhaft auf 0. Die Dispatcher
in `0xFFA0A470` und `0xFFA0B89C` und ihre Einsprünge waren geladen.

Die CPLB-Tabelle des DSP bei `0xFF803794` führt die Seite `0x01F00000` mit
`0x2501D`, also write-through gecacht. Die Audio-Schleife liest die Zeilen
`STATE` und `STATE + 0x20` bei jedem Sample, deshalb bleiben sie im Cache, und
Worte, die der ARM über den Host-Port schreibt, sieht der DSP nicht. Der
QEMU-Worker bildet keinen Daten-Cache nach.

Die Hauptschleife des DSP verwirft beide Zeilen deshalb selbst (`FLUSHINV`),
zuerst die mit den Einsprüngen: bei jedem Durchlauf, solange `STATE + 0x20`
leer ist, danach bei jedem 256. Durchlauf. Jede verworfene Zeile kostet die
Audio-Schleife einmal einen SDRAM-Zugriff; diese Zeit rechnet der QEMU-Worker
nicht mit. Quelle: Messung (Gerät für den Zustand; CPLB-Tabelle am Gerät
gelesen).

## Nachtrag 23. Dezember: Reset in der Hauptschleife

Am Gerät (rot, Hacktribe mit BLECH) kam nach IFX ON aus, kurz warten, IFX ON
an und neuem Antriggern das alte Echo zurück. Gelesen über den Host-Port:
die Parts 8 und 12 waren zum Löschen vorgemerkt (`STATE + 0x18` = `0x880`),
der Lösch-Auftrag bei `STATE + 0x200` stand aber auf 0, und Part 8 lief schon
wieder mit voller Verstärkung.

- **Aufruf:** Der Reset hing an der Ladeaufgabe `0x1859C`. Die Hauptschleife
  `0x1F0E6D2..0x1F0E75E` ruft sie nur auf, solange ein Effekt geladen werden
  soll (Aufgabenblock `0xFF803CF8`: Byte 0 beschäftigt, Byte 2 angefordert),
  und setzt vorher Byte 0. Ohne Ladevorgang lief der Reset nie, und während
  eines Ladevorgangs lehnte er sich selbst ab.
- **Verstärkung:** Wort 93 stand am Gerät auf `0x7FED01EA`. Das ist der
  Endwert des Glätters, wenn er bei `0x7FFF0000` beginnt; von 0 aus endet er
  bei `0x7FDCF57E` (hergeleitet aus seinen Koeffizienten in den Wörtern 102
  und 103). Beim Antriggern springt die Verstärkung also auf den Zielwert.
  Der schreibende Code ist nicht gefunden.

Der Reset läuft jetzt in der Hauptschleife: sie lädt an `0x1F0E6D2` (blau
`0x1F0E636`) die Adresse von `idle_poll` statt der des Abgebens (`0xFFA0B94C`,
blau `0xFFA0B734`), und `idle_poll` springt am Ende dorthin. Pro Durchlauf
macht er einen Schritt und wartet, solange die Ladeaufgabe beschäftigt oder
angefordert ist. Ein als aus vorgemerkter Part geht unabhängig von Wort 93 in
das Gate und bleibt trocken, bis sein Effekt gelöscht ist.

Im QEMU-Worker blieb mit dem alten Stand nach 200 Durchläufen der
Hauptschleife der Auftrag auf 0 und das Trigger-Sample lief ungelöscht durch.
Mit dem neuen Stand startet der Reset im ersten Durchlauf und braucht für
Hall und Delay rund 3020 Durchläufe; im gekoppelten Start von ARM und DSP
löscht die laufende Hauptschleife einen ausgeschalteten Part innerhalb einer
Sekunde. Am Gerät (rot, Hacktribe mit BLECH) kommt das alte Echo mit dem
neuen Stand nicht mehr zurück. Ein volles Pattern mit schweren
Insert-Effekten lief dort rund eine Minute ohne hörbare Aussetzer.
Parts, die mindestens 6 s stumm waren, kommen mit vollständigem erstem Ton zurück.
Die blaue Firmware ist nur im Emulator geprüft.

## Nachtrag 31. Dezember: Effekte mit eigenem LFO bleiben im Takt

Chorus, Flanger, Phaser, Tremolo, Level Mod und Ring Mod (Units 17 bis 22) führen einen eigenen LFO, den nur die
Prozessfunktion des Effekts weiterzählt. Korgs Programm ruft sie auch bei IFX ON aus auf, der LFO bleibt deshalb am Takt.
Wird sie übersprungen, steht er, und der Reset beginnt ihn neu: nach dem Einschalten liegt der Pumper neben dem Takt, bis
das Pattern neu startet (am Gerät gehört).

- **Nachweis:** Original und gepatchtes Programm durchlaufen dieselben Schritte (IFX aus, 3000 Rahmen, IFX an; dazu
  Effektwechsel bei IFX aus), danach 256 Samples Effektausgang im Vergleich. Mit übersprungenen LFO-Units wichen alle
  sechs beim Umschalten ab, mit weiterlaufenden ist die Ausgabe bitgleich (HT und Blau, je 12 Fälle). Quelle: Messung
  (`tools/dsp/ifx_quiet_qemu.py --beat`, Fall `ifx-native:beat`), QEMU-Worker, kein Gerät.
- **Wer ruhen darf, entscheidet die Hauptschleife des DSP** (`background`): sie prüft je Durchlauf einen Part und merkt
  ihn in `STATE + 0x1C` vor, wenn Wort 92 und 93 null sind und die Unit in der Maske steht. Ein Part, der weiterlaufen
  muss, kostet die Audio-Schleife damit keine Prüfung. Mit der Prüfung je Sample lagen 16 Parts mit Ring Mod und IFX aus bei
  11076 Zyklen, also über dem Budget.
- **Stumme Parts:** ein ruhender Part hält den LFO ebenso an. Die ARM-Seite liest die Units aller Parts (`0xFF9007CC`, zwei
  Bytes je Part), lässt Parts mit LFO an und schaltet ruhende Parts bei einem Patternwechsel oder einem neuen Effekt mit
  LFO wieder ein. Das geschieht im 40-ms-Takt, bis dahin steht der LFO eines ruhenden Parts.

Budget mit der ganzen BLECH-Firmware, 16 Parts, höchster gemessener Wert (Budget 10752). Quelle: Messung (Fall
`ifx-native:budget`).

| | HT/Rot | Blau |
|---|---|---|
| Ring Mod, Original | 9454 | 9409 |
| Ring Mod, IFX an, Maske kommt schrittweise dazu | 10310 | 10265 |
| Ring Mod, alle IFX aus | 10190 | 10145 |
| Distortion, alle IFX aus | 6142 | 6129 |
| Distortion, Rampe zurück nach dem Reset | 9938 | 9925 |
