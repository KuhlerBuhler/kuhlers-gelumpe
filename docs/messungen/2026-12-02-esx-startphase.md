# ESX-1: Startphase, Startwege und der Start des DSP im Emulator

**gemessen im Emulator, hergeleitet.** Stand 2026-12-02, die Prüfung vor dem Export und die Laufzeiten 2026-12-06.
Gemessen mit `tools/esx/emu/bootmap.py`, `check.py` und `dsp_cases.py` des [ESX-1-Emulators](../esx-emulator.md) an
eigenen Kopien von Korgs [Firmware](../glossary.md#firmware) der [ESX-1](../glossary.md#esx-1)
([Bootloader](../glossary.md#bootloader) 1.01, OS 1.02, [DSP](../glossary.md#dsp)-Programm 1.02), einmal mit neuem NAND
aus der Firmware, einmal mit dem NAND nach "All Init". Kein Gerät. Zeiten sind Gerätezeit des Emulators, wo nicht
Wanduhr dabeisteht, ein Befehl je CPU-Takt ([Gerätetakt](../esx-emulator.md#gerätetakt)): Die Reihenfolge gilt, die
Millisekunden sind untere Grenzen. Das Gegenstück der Electribe 2 ist [Startphase, Startmodi und
Notschalter-Taste](2026-10-10-startphase.md); was die [Startphase](../glossary.md#startphase) bei der ESX-1 ist, steht
unten.

## Zeitachse beim Einschalten

Die Ereignisse, die `bootmap.py` je Startweg festhält (`events_ms`), für den normalen Start:

| Gerätezeit in ms, neues NAND | nach "All Init" | Was |
|---:|---:|---|
| 37,9 | 38,0 | Der Bootloader hat seinen Startmodus gewählt (die Stelle `after_mode` des Profils, `0xA000218C`, r0 ist der Modus) |
| 250,2 | 250,3 | Sprung ins OS (`os_entry`, `0x0C081000`) |
| 274,5 | 274,6 | erste Daten ans Display: das KORG-Logo |
| 471,9 | nicht | Recovery (`0x0C0C719E`), weil der Nutzerbereich leer ist |
| 2123,4 | 625,5 | Start des DSP: das OS lässt seinen Reset los und schickt den Kopf des Programms (siehe "Der Start des DSP") |
| 2237,2 | 739,3 | Die Hauptschleife beginnt (`main_loop`, `0x0C0CBCEA`): Ende der Startphase |

Der Bootloader zeigt auf dem normalen Weg nichts; die ersten Daten am Display schreibt das OS.

## Startwege

Alle 22 Wege von `startmodes.py` (Tasten 0,3 s gehalten, dann losgelassen; Tasten und Bedeutung in
[Start von Bootloader und OS](2026-11-29-esx-start.md#tasten-und-startmodi)), je bis zur Hauptschleife oder 2,5 s.
"Code" ist, was vom OS-Abbild bis dahin lief, in Byte:

| Weg | Modus | ins OS | DSP-Starts | Hauptschleife in ms, neues NAND | nach "All Init" | Code | erste Daten ans Display in ms |
|---|---:|---|---:|---:|---:|---:|---:|
| normal | 0 | ja | 1 | 2237,2 | 739,3 | 56094 | 274,5 |
| SHIFT | 0 | ja | 0 | 2200,1 | 703,2 | 46040 | 274,5 |
| FlsVerUp | 1 | nein | 0 | nicht | nicht | 0 | 51,3 |
| ND VerUp | 2 | nein | 0 | nicht | nicht | 0 | 51,3 |
| USRVerUp | 3 | nein | 0 | nicht | nicht | 0 | 51,3 |
| PATTERN+SAMPLE | 4 | ja | 1 | 2237,2 | 739,3 | 56094 | 274,5 |
| DSPVerUp | 5 | nein | 0 | nicht | nicht | 0 | 51,3 |
| NAND Fmt | 6 | nein | 0 | nicht | nicht | 0 | 37,9 |
| mode 7 | 7 | nein | 0 | nicht | nicht | 0 | 37,9 |
| ESX->EMX | 8 | nein | 0 | nicht | nicht | 0 | 51,3 |
| REC+PartEdit | 9 | ja | 1 | 2237,2 | 739,3 | 56094 | 274,5 |
| Pannel | 10 | nein | 0 | nicht | nicht | 0 | 37,9 |
| Fls Ver. | 11 | nein | 0 | nicht | nicht | 0 | 37,9 |
| NANDVer. | 12 | nein | 0 | nicht | nicht | 0 | 38,0 |
| USERVer. | 13 | nein | 0 | nicht | nicht | 0 | 38,0 |
| PCM Ver. | 14 | nein | 0 | nicht | nicht | 0 | 37,9 |
| DSP Ver. | 15 | nein | 0 | nicht | nicht | 0 | 38,0 |
| All Init | 16 | nein | 0 | nicht | nicht | 0 | 37,9 |
| SysVerUp | 17 | ja | 1 | 2250,6 | 752,7 | 56094 | 287,9 |
| TubeGain | 20 | nein | 0 | nicht | nicht | 0 | 37,9 |
| factory 18 | 18 | nein | 0 | nicht | nicht | 0 | 51,3 |
| factory 19 | 19 | nein | 0 | nicht | nicht | 0 | 37,9 |

- **Gemessen im Emulator:** Jeder Weg wählt seinen Modus, keiner endet mit einem Assert. Fünf Wege gehen ins OS
  (normal, SHIFT, PATTERN+SAMPLE, REC+PartEdit, SysVerUp), die übrigen 17 bleiben im Bootloader und führen keinen Code
  des OS aus. SysVerUp geht 13,4 ms später ins OS als der normale Start und läuft sonst wie er.
- **Gemessen im Emulator:** Mit SHIFT beim Einschalten (Modus 0 mit dem Merker `0x0C01FBC4`) will das OS das
  DSP-Programm von der Karte. Ohne Karte startet es den DSP gar nicht: kein Reset losgelassen, kein Wort am Port, kein
  Rahmen-Interrupt, und die Hauptschleife beginnt mit neuem NAND 37,1 ms früher, auch noch 4 s danach ohne DSP. Auf dem Gerät wäre das
  ein Start ohne Klang (hergeleitet).
- Jeder Weg ins OS startet den DSP genau einmal, bis auf SHIFT ohne Karte; kein Weg im Bootloader startet ihn. Das ist
  die Prüfung `dsp_boot_once` von `check.py`. Dass die Wege mit den Modi 0, 4, 9 und 17 die Hauptschleife erreichen
  und die übrigen nicht ins OS springen, prüft dort `start_mode:<Weg>` (`check.OS_MODES`).

## Startphase als Adressbereiche

`bootmap.py` lässt jeden Weg laufen und lässt den Kern markieren, welche Byte im Fenster des OS-Abbilds laufen und
welche gelesen werden (`sh3.Core.watch`): `0x0C080000` bis `0x0C280000`, wohin der Bootloader die 2 MiB des OS lädt,
Inhalt der `.BSS` und dahinter ihr Kopf. Ein Befehl zählt mit beiden Byte, auch im
[Verzögerungsslot](../glossary.md#delay-slot); ein Lesezugriff
auf den Speicher zählt mit jedem Byte, ein PC-relatives Literal ebenso, ein Befehlsabruf und `mova` nicht. Der Code des
Bootloaders läuft aus seinen Kopien unter `0x0C080000` und gehört nicht zum OS. Das Markieren endet am ersten Befehl der
Hauptschleife, einem Ausstieg des Kerns: Eine Zeitscheibe von 0,1 s misst genau dasselbe wie eine von 0,002 s, die
Hauptschleife beginnt mit Markieren auf demselben Takt wie ohne (214 770 431 Takte), und was danach läuft, markiert
der Kern nicht mehr (`test_start_phase_end`).

- **Gemessen im Emulator, neues NAND:** Über alle Wege laufen 56 144 Byte Code in 1339 Bereichen, gelesen werden
  53 240 Byte in 1719 Bereichen. Der normale Start allein: 56 094 Byte Code in 1338 Bereichen, 53 232 gelesene Byte in
  1718 Bereichen. Der Code liegt zwischen `0x0C080600` und `0x0C19B9EE`.
- **Gemessen im Emulator, NAND nach "All Init":** Über alle Wege, mit dem Start von einem neuen NAND dazu
  (`normal_blank`), 57 974 Byte Code in 1360 Bereichen und 55 003 gelesene Byte in 1745 Bereichen. Der normale Start
  allein, ohne Recovery: 52 602 Byte Code in 1372 Bereichen, 52 235 gelesene Byte in 1683 Bereichen.
- **Gemessen im Emulator:** Das OS hält seinen RAM im Fenster des Abbilds. Von den 53 232 Byte, die der normale Start
  mit neuem NAND liest, stehen 41 074 bei Beginn der Hauptschleife nicht mehr so da wie in der Datei, von seinem Code 37
  Byte. Die Prüfung zählt sie trotzdem mit: Sie kennt keine Schreibzugriffe. Ob sie eine Schreibmaske bekommen soll, ist
  **offen**; ohne sie meldet sie eher zu viel als zu wenig.
- **Gemessen** (Wanduhr, am 2026-12-06 auf Stand `79e3423e`, Rechner wie unter [Prüfung vor dem
  Export](#prüfung-vor-dem-export), Median aus drei): `bootmap.py` braucht mit `GELUMPE_JOBS=4` für die 24 Wege 18,0 s,
  mit `--nand` für 25 ebenso 18,0 s. Ein Start mit Marken (`bootmap.run`, neues NAND bis zur Hauptschleife) braucht
  3,7 s, derselbe ohne (`Machine(fw).run_until(2.24)`) 3,4 s: Mit Marken nimmt der Kern seine Kopie der Handler mit
  den Marken ([Tempo des Emulators](../esx-emulator.md#tempo-des-emulators)).

## Der Start des DSP

Was das OS an den [Host-Port](../glossary.md#host-port) des DSP (Daten `0xA8000000`, Status `0xA8000002`) schickt, gezählt mit
`tools/esx/emu/dsp_model.py`, mit neuem NAND. Die Stellen und das Lesen des Status zählt `dsp_model.py` nicht mit: Sie
sind der letzte Eintrag von `sh3.Core.trace()` bei jedem Zugriff auf den Port und bei jedem Schreiben von Port H
(`chip.ports.changed`), in einem Lauf wie dem von `dsp_cases.py`:

| Gerätezeit in ms | Was | Stelle |
|---:|---|---|
| 0,024 | Der Bootloader zieht PH7, den Reset des DSP, auf 0 | `0xA000105E` |
| 2122,4 bis 2123,4 | Das OS schreibt PH7 noch einmal mit 0, dann mit 1: Der DSP läuft an | `0x0C087C44`, `0x0C087C6E` |
| 2123,4 | zwei Byte an die Daten: die Zahl der Befehle, 5562 | `0x0C088A8C`, `0x0C088A96` |
| 2133,4 | zwei Byte an die Daten: das Wort für HST, `0x0C00` | dieselben |
| 2143,4 | zwei Byte vom Status gelesen | `0x0C088B64`, `0x0C088B68` |
| ab 2153,4 | 11 124 Wörter, zwei je Befehl | `0x0C088AEE` |
| bis 2183,6 | 28 678 Wörter mehr, für das gestartete Programm | `0x0C088AEE` |
| ab 2185,2 | je Rahmen 402 Wörter vom DSP per DMA-Kanal 0, `0xAAAA`, 1000 Wörter per Kanal 1 hin | `0x0C088478`, `0x0C08858C` |

- **Gemessen im Emulator:** Alle 39 802 Wörter und die vier Byte des Kopfs schreibt die CPU selbst, keines kommt per
  DMA; die Stellen sind die der Befehle. In 3 s Gerätezeit kommen 562 Rahmen, jeder mit 402 Wörtern hinein, `0xAAAA`
  und 1000 Wörtern hinaus. Das Wort bei `0x0C0E0998` steht ab dem ersten Rahmen auf 1 und wächst danach nicht.
- **Offline:** `0x0C0E0998` zählt die Rahmen, bei deren Beginn die Übertragung zum DSP noch nicht fertig war: Die
  Audio-Aufgabe (`0x0C088478`) liest bei `0x0C088486` CHCR1 (`0xA400003C`), das Steuerwort von DMA-Kanal 1, und zählt
  bei `0x0C088492` bis `0x0C088498` um 1 hoch, wenn dessen TE-Bit noch 0 ist. Beim ersten Rahmen lief noch keine
  Übertragung, daher die 1 (hergeleitet).
- **Hergeleitet:** Die Folge ist der Host-Start der DSP-Familie uPD7721x von NEC: nach dem Reset im 8-Bit-Betrieb die
  Zahl der Befehle und HST, je unteres Byte zuerst, dann jeder Befehl als zwei 16-Bit-Wörter, Bits 15 bis 0 zuerst. Die
  Wörter danach nimmt das gestartete Programm selbst an; was sie bedeuten, ist **offen**.
- `dsp_model.py` hört dem Port so zu, `dsp_cases.py` prüft damit auf jeder Kopie, dass der DSP einmal ganz startet und
  jeder Rahmen so aussieht. Beantwortet wird der Port weiter vom Briefkasten der Maschine.

## Prüfung vor dem Export

`check.py` mit der `.BSS` als Original und als Kopie, ohne eigenes NAND: alle 29 Prüfungen bestehen (Kopf, Start bis zur
Hauptschleife, 22 Startmodi, [Notschalter](../glossary.md#notschalter), `dsp_boot_once`, Startphase, zwei Fälle der
DSP-Schnittstelle); mit dem NAND nach "All Init" als `--nand` 30, mit dem Start vom neuen NAND (**gemessen im
Emulator**).

**Gemessen** am 2026-12-06 auf Stand `79e3423e`, auf einem AMD Ryzen 7 3800X (8 Kerne, 16 Threads) unter Windows 11
mit Python 3.15.0 und `cl` 19.51, mit `GELUMPE_JOBS=4` und `GELUMPE_LOAD_GATE=off` (ohne die Stichprobe der Auslastung
von 2 s, die `check.py` sonst vor dem Lauf nimmt), je der Median aus drei Läufen mit einem neuen, leeren
`GELUMPE_CACHE_DIR` (kalt): Ein Lauf dauert 20,9 s, mit `--quick` 21,0 s, mit `--nand` (das NAND nach "All Init", 25
Startwege statt 24) 21,9 s und 21,9 s. Mit dem Notschalter in der Kopie (`node tools/patch/apply.mjs --bss` mit
`data/patches/kill-switch-esx.json`, dazu `--allow-code 0x4b6bc:4 --allow-code 0x12a420:48` aus seinen
`startPhase`-Einträgen) kommen seine vier Fälle in zwei Tasks zu je rund 11 s und `start_phase_exceptions` (die
erlaubten Stellen der Startphase) dazu: 27,3 s, mit `--quick` 20,9 s, mit `--nand` 27,7 s und 22,3 s; alle 34
Prüfungen bestehen, mit `--nand` 35. Zusammengezählt brauchen die Tasks in ihren Arbeitsprozessen 67 s, mit den Fällen
des Notschalters 89 s bis 91 s. Die Startwege laufen mit den Marken von `Core.watch` bis zur Hauptschleife, darum hängt
ein Lauf kaum daran, wie schnell der Kern ohne Marken ist (**hergeleitet**). Ein zweiter Lauf mit denselben Dateien und
demselben Cache (warm) nimmt jeden Task aus dem Cache (`cache_hits` gleich der Zahl der Tasks) und gibt denselben
Bericht in 0,85 s bis 0,99 s.

In `test_check` (mit `ESX_FW_DIR`):

- Ein geändertes Byte im ersten Befehl des OS (`0x0C081000`, Dateioffset `0x1020`), die Wortsumme im letzten Wort der
  Datei ausgeglichen: `start_phase` scheitert und nennt `0x1020` mit Länge 1.
- Das "R" von "Recovery" klein, mit `--allow` über die acht Zeichen: alles besteht; der Text liegt in den gelesenen
  Bereichen, ohne `--allow` scheitert `start_phase`.
- Ein Byte geändert, ohne die Wortsumme auszugleichen: `header` scheitert, und die Kopie startet gar nicht erst, weil
  der Emulator eine Datei mit falscher Wortsumme nicht lädt.
- Zwei Teile (`--shard 1/2`, `2/2`) zusammengeführt (`--join`) ergeben dasselbe wie ein Lauf am Stück.
