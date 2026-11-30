# ESX-1-Emulator

Ein Emulator für die Korg Electribe [ESX-1](glossary.md#esx-1). Er soll Korgs eigene Firmware der ESX-1
(Bootloader, OS und DSP-Programm, drei Dateien) ohne Gerät ausführen, so wie der [Emulator](emulator.md) es
für die Electribe 2 tut. Code und Werkzeuge liegen in `tools/esx/`.

**Stand:** Korgs Bootloader startet vom Reset, erkennt das nachgebildete NAND und lädt das OS. Das OS zeigt nach
0,27 s Gerätezeit das KORG-Logo mit dem Lauftext "ELECTRIBE SX" (er läuft, solange das OS lädt), lädt das DSP-Programm in den DSP-Briefkasten und zeigt das Hauptbild mit Pattern
A.01. Ist der Nutzerbereich des NAND leer, läuft vorher eine "Recovery" (Hauptbild nach 2,24 s); nach "All Init"
startet das OS ohne sie und zeigt das Hauptbild nach 0,74 s. Das NAND lässt sich als Datei behalten. Eine
[SmartMedia](glossary.md#smartmedia)-Karte mit eigenen Dateien steckt als Datei im Schacht; von ihr laufen Korgs Updates für OS und
DSP-Programm durch. Alle 22 Startwege lassen sich in einem Lauf prüfen. Im Hauptbild arbeitet das Bedienfeld:
Tasten, Regler, Ribbon, Effect-Schalter und Drehgeber; die LEDs lassen sich an den Pins ablesen. MIDI geht in
beide Richtungen: Regler senden ihre Controller, Program Change wählt das Pattern, Start und Clock von außen
starten den Sequencer, sobald Clock im Global-Menü auf Ext oder Auto steht (die Vorgabe des OS ist Int). Die
globalen Einstellungen kommen aus den eigenen Vorgaben des OS, weil Korgs Werksdaten in keiner der drei Dateien
stehen. Klang fehlt noch, Bedienung gibt es nur nach Zeitplan (siehe
[Grenzen](#grenzen)). Was der Emulator dabei über die Firmware gelernt hat,
steht in [Start von Bootloader und OS](messungen/2026-11-29-esx-start.md).

## Aufbau

Die ESX-1 hat ihre eigenen Ordner, in derselben Form wie die Werkzeuge der Electribe 2:

| Pfad | Inhalt | Gegenstück bei der Electribe 2 |
|---|---|---|
| `tools/esx/emu/` | der SH-3-Kern (`sh3.c`), seine Python-Anbindung (`sh3.py`), der Bauhelfer (`native.py`), die Maschine (`machine.py`) mit Chip (`sh7709s.py`), Display (`lcd.py`), NAND (`nand.py`, `ssfdc.py`) und Firmware (`firmware.py`), der Lauf über alle Startwege (`startmodes.py`), Karten-Abbilder mit FAT12 (`fat12.py`), Tests | `tools/emu/`, dort `bootmap.py` für die Startwege |
| `tools/esx/patch/` | der Assembler `sh.py` für Firmware-Patches, Tests | `tools/patch/` mit `arm.py` |
| `test/esx-emu.test.mjs` | bindet die Python-Tests an `npm test` an | `test/emu-service.test.mjs` |

Die Firmware-Dateien (`*.BFS`, `*.BSS`, `*.BDS`) liegen nie im Repository: `.gitignore` hält sie heraus,
und der Korg-Daten-Wächter (`tools/korg-guard.mjs`) lehnt sie an Name und Dateikopf ab, Ausschnitte daraus an
gekürzten SHA-256-Werten einzelner 64-Byte-Fenster (`data/korg-fingerprints.bin`).

## Der SH-3-Kern

Die ESX-1 rechnet mit einem Hitachi SH7709S, einem [SH-3](glossary.md#sh-3) in Big Endian ohne FPU.
[Unicorn](glossary.md#unicorn) kennt keinen SH-3, darum hat der Emulator einen eigenen Interpreter in C. Er kennt
den Prozessor und nichts von der ESX-1:

- Speicher, den der Kern selbst liest und schreibt (Flash, SDRAM), gibt der Aufrufer als Puffer an einer
  physischen Adresse herein. Jeder andere Zugriff, auch auf die Register auf dem Chip, geht an einen Rückruf in
  Python. Nur TRA, EXPEVT und INTEVT (`0xFFFFFFD0`, `0xFFFFFFD4`, `0xFFFFFFD8`) hält der Kern selbst, weil
  Ausnahmen sie schreiben.
- Die MMU ist aus: P0 bis P3 zeigen auf dieselbe 29 Bit breite physische Adresse, P4 sind Register.
- Ausnahmen (Adressfehler, ungültiger Befehl, `trapa`) und Interrupts nimmt der Kern wie die CPU: SPC und SSR
  sichern, privilegierter Modus, Bank 1, BL gesetzt, IMASK bleibt. Ein Interrupt kommt über `irq_level` und
  `irq_intevt` herein; welcher Baustein ihn meldet, entscheidet das Modell in Python. Mit `stop_on` hält der
  Kern bei einem Fehler an, statt den Handler der Firmware anzuspringen.
- Ein Lauf endet nach einer Zahl von Befehlen, an einer Ausstiegsadresse, bei `sleep`, bei einem Fehler oder
  wenn der Rückruf ihn beendet. Der Kern zählt Befehle, Verzögerungsslots mitgezählt. Ein Zeitmodell gehört in
  die Maschine, nicht in den Kern.
- Die Register liegen als ctypes-Struktur über dem Speicher des Kerns, Lesen und Schreiben kostet keinen Aufruf.
  Die letzten 256 Befehlsadressen hält ein Ringpuffer (`Core.trace()`).

Eine Regel nimmt der Kern aus der Firmware: Ein PC-relativer Ladebefehl in einem
[Verzögerungsslot](glossary.md#delay-slot) rechnet von der Adresse des Slot-Befehls aus, wie außerhalb eines
Slots (hergeleitet, [SH-3-Kern der ESX-1](messungen/2026-11-29-esx-sh3-kern.md)).

### Bauen

`native.py` baut `sh3.c` beim ersten Gebrauch und legt die Bibliothek im temporären Ordner ab, benannt nach
Quelle und Rechner; eine geänderte Quelle wird neu gebaut. Der Compiler ist `CC`, wenn gesetzt, sonst `cc` unter
Linux und macOS. Unter Windows ist es `cl` aus dem PATH, sonst das neueste Visual Studio mit den C++-Werkzeugen
(gefunden über `vswhere`), sonst `gcc`. Weitere Abhängigkeiten gibt es nicht, Python 3.10 oder neuer genügt.

```python
import sh3
core = sh3.Core(mmio)                 # mmio(addr, value, size, write) liefert den Wert eines Lesezugriffs
ram = core.map(0x0C000000, 32 << 20)  # das SDRAM der ESX-1
core.reset()                          # PC 0xA0000000, privilegiert, Bank 1, BL gesetzt
stop = core.run(1_000_000)            # einer der sh3.STOP_*-Werte
```

## Der Assembler

`tools/esx/patch/sh.py` übersetzt SH-3-Code in der Schreibweise von GNU as, so wie Capstone ihn ausgibt. Er ist
das Gegenstück zu `arm.py`, kennt dieselben Direktiven (`.org`, `.equ`, `.long`, `.byte`, `.ascii`, `.asciz`,
`.space`, `.align n` auf n Byte, `.pool`) und `mov.l =wert,rn` mit Literal-Pool. `.word` ist wie bei GNU as
für SH 16 Bit breit. Kommentare beginnen mit `!` oder `;`. Was der SH-3 nicht kann, etwa `mov.l r2,@(4,gbr)`
(mit GBR bewegt nur R0), lehnt er mit Zeilennummer ab.

```python
from sh import assemble
code = assemble("mov.l =0x0C002CDE,r2\njsr @r2\nnop", origin=0x0C0B0000)
code.bytes                             # die Befehle, dann der Literal-Pool
```

## Die Maschine

`machine.py` baut die Platine um den Kern, so wie die Firmware sie anspricht (hergeleitet, Einzelheiten in
[Start von Bootloader und OS](messungen/2026-11-29-esx-start.md)):

| Teil | Nachbildung |
|---|---|
| Flash | 512 KiB ab `0x00000000` (`0xA0000000`), die eigene `.BFS` so, wie das Update des Bootloaders sie schreibt: `0x7BFE0` Byte Inhalt, bei `0x7BFE0` der Dateikopf, dahinter Flash-Sektor 10 (16 KiB) für den Röhrenabgleich, hier gelöscht |
| SDRAM | 32 MiB ab `0x0C000000` |
| Chip | `sh7709s.py`: Ports mit Richtung je Pin, Interrupt-Controller mit Prioritäten und INTEVT2, drei Zeitgeber, SCIF, A/D-Wandler, Watchdog; alle übrigen Register wie Speicher, der erste Zugriff wird mit PC notiert |
| Display | `lcd.py`: [HD44780](glossary.md#hd44780) an SC0-SC3, SC5, SC6 und PE2, mit Busy-Flag, CGRAM und den zwei Zeilen der ESX-1 (8 und 6 Zeichen) |
| Tasten | Matrix auf PJ7-PJ4 und Port G, gedrückt liest 0; der feste Kontakt in Zeile 6, Spalte 0 ist geschlossen |
| Lötbrücken | PH4 liest 0 (ESX-1), PG6 liest 1 |
| internes NAND | `nand.py` und `ssfdc.py`: ein SmartMedia-Chip mit 64 MiB, CIS, Blockadressen und ECC; darin das OS ab Sektor 0 (Inhalt, dann Kopf) und das DSP-Programm ab Sektor `0x1000` (die `.BDS` unverändert), der [Globalblock](#der-globalblock) ab Sektor `0x17E0` mit den Vorgaben des OS. Die übrigen Blöcke schreibt das OS selbst |
| Karte | ein zweiter SmartMedia-Chip an CE# PE3 und R/B# PF2; steckt eine Karte, liest PF0 0 |
| LEDs | 13 Zeilen zu 8 im Multiplex: Zeile r über PD3-PD0 = r + 3 gewählt, ihre LEDs auf PC7-PC0. `Machine.leds()` misst an den Pins, welche LED seit dem letzten Aufruf mindestens ein Viertel ihres Zeitanteils getrieben war |
| DMA | vier Kanäle mit SAR, DAR, DMATCR, CHCR und DMAOR. Ein eingeschalteter Kanal endet nach 0,5 µs je Einheit, setzt dann TE und meldet DEI, wenn IE gesetzt ist; die Daten bewegt die Platine (SDRAM als Block, der DSP-Port als Wörter des Briefkastens) |
| Regler | 4 Gruppen zu 4 an AN0-AN3, die Gruppe über PD7 (Bit 0) und PD5 (Bit 1) gewählt: 12 Drehregler, Slider und Ribbon (`machine.KNOBS`), (3,2) und (3,3) sind unbelegt. `Machine.knobs[(Gruppe, Kanal)]` mit 10 Bit; ungesetzt steht ein Regler in der Mitte (`0x200`), das Ribbon losgelassen (`0x3FF`) |
| Effect | ein 16-stufiger Drehschalter auf Tastenzeile 14, sein Code auf den Spalten 0, 1, 4 und 5; `Machine.effect` ist der FX-Typ 0 bis 15, den das OS lesen soll (die Code-Tabelle `0x0C0E046A` liest der Emulator aus der eigenen OS-Datei). Beim Einschalten steht er auf 0 (keine Spalte geschlossen); das OS wirkt nur auf einen Wechsel |
| Drehgeber | PH5 (Bit 0) und PH6 (Bit 1), in Ruhe beide 1. `Machine.dial` ist der Zustand; ein Schritt nach oben läuft 1, 0, 2, 3, nach unten 2, 0, 1, 3, je 4 ms, mit 60 ms Pause |
| MIDI | SCIF-Kanal 2: Was das OS sendet, landet in `Machine.chip.tx`. Der Sender braucht keine Zeit, sein FIFO ist immer leer, also läuft TXI2, solange TIE gesetzt ist |
| Bus | was kein Modell bedient, liest sich als 0; die ersten 64 Adressen werden mit PC notiert, die übrigen Zugriffe gezählt |
| DSP | ein Briefkasten am Port `0xA8000000`: Wörter werden gezählt, Daten lesen sich als 0, der Status als `0x0040`, PD6 meldet immer bereit; sobald das OS PH3 auf IRQ3 schaltet, kommt dort der Rahmen-Interrupt des DSP |

Die Zeit sind ganze CPU-Takte: ein Befehl ist ein Takt, ein Zählschritt der Zeitgeber sind vier Takte mal Teiler,
eine schlafende CPU springt bis zum nächsten Ereignis. Eine Scheibe endet vor dem nächsten Interrupt; schreibt die
Firmware einen Zeitgeber oder schaltet sie PH3 um, endet die Scheibe nach diesem Befehl und die Maschine plant neu.
Liest die Firmware einen Zeitgeber, sieht sie den Takt ihres Befehls. So kommt jeder Interrupt genau an seinem
Takt, und wo ein Lauf geteilt oder angehalten wird, ändert nichts (`test_esx_firmware`).

**Takte** (hergeleitet, Belege in [Start von Bootloader und OS](messungen/2026-11-29-esx-start.md#takte)):
Peripherietakt 24 MHz, Bus 48 MHz, CPU 96 MHz. FRQCR `0x0112` stellt CPU : Bus : Peripherie = 4 : 2 : 1 ein, und
nur 24 MHz ergeben die runden Werte der Firmware: 31250 Baud für MIDI, 1 ms je Kernel-Takt, 96 Tempo-Schritte je
Viertel.

**Modellannahmen:** ein Befehl je CPU-Takt; das NAND ist nie beschäftigt;
Flash-Sektor 10 ist gelöscht (kein Röhrenabgleich, der TubeGain-Modus zeigt "None"); der Globalblock hat die Vorgaben
des OS;
PHCR beginnt mit allen Pins als Eingang; ein Wortzugriff auf ADDRxH des A/D-Wandlers liefert H im oberen und L im
unteren Byte (das OS liest so, `0x0C0814D8`); ein Regler, den niemand gesetzt hat, steht in der Mitte, das Ribbon losgelassen; eine DMA-Einheit dauert 0,5 µs, damit beide Übertragungen
an den DSP in einen Rahmen passen (wie schnell der DSP sie abnimmt, ist nicht bekannt). Der DSP-Briefkasten meldet im Status Bit 6 gesetzt (fertig) und Bit 2
gelöscht (kein Fehler), weil der Lader `0x0C08819A` auf das eine wartet und beim anderen endgültig anhält; den
Rahmen-Interrupt gibt er alle 64 Abtastwerte bei 44,1 kHz, der echte Abstand ist nicht bekannt. Die Größe des
internen NAND ist geschätzt.

```sh
tools/emu/.venv/bin/python tools/esx/emu/machine.py --fw-dir /pfad/zur/firmware --seconds 3
```

Der Lauf druckt jede Änderung des Displays mit Gerätezeit (eigene Zeichen als `{n}`), dazu Register und
Busadressen, die kein Modell bedient, und die Zahl der Wörter an den DSP. Ohne `--fw-dir` nimmt er `ESX_FW_DIR`.

Ohne `--nand` entsteht das NAND bei jedem Start neu im Speicher, aus OS und DSP-Programm. Mit `--nand DATEI` liest
der Lauf das Abbild aus der Datei, wenn es sie gibt, und schreibt es danach zurück: 528 Byte je Seite, wie ein
SmartMedia-Chip sie hält. **Die Datei enthält die Firmware.** Sie gehört nicht ins Repo; `*.nand` ist
gitignoriert, und der [Korg-Datenschutz](../tools/korg-guard.mjs) weist ein solches Abbild auch unter anderem
Namen ab.

`--keys T=ZEILE,SPALTE[+ZEILE,SPALTE]` hält ab `T` Sekunden genau diese Tasten (Scan-Zeile, Spalte 0 bis 5),
`T=` lässt alle los; die Option lässt sich wiederholen. "All Init" und danach ein gewöhnlicher Start:

```sh
tools/emu/.venv/bin/python tools/esx/emu/machine.py --nand ~/esx.nand --seconds 5.2 --keys 0=9,0+11,3 --keys 0.3= --keys 0.5=9,2 --keys 0.8=
tools/emu/.venv/bin/python tools/esx/emu/machine.py --nand ~/esx.nand --seconds 1
```

WRITE und SOLO (Zeile 9, Spalte 0 und Zeile 11, Spalte 3) beim Einschalten wählen "All Init", die Taste in Zeile
9, Spalte 2 (PLAY) bestätigt das "Sure?".

`--knob T=GRUPPE,KANAL,WERT` stellt ab `T` Sekunden einen Regler (Gruppe und Kanal 0 bis 3, Wert 0 bis 1023),
`--midi T=BYTES` lässt zur Zeit `T` Bytes am MIDI-Eingang ankommen (hexadezimal, etwa `2.6=C005` für Program Change),
`--dial T=SCHRITTE` dreht den Drehgeber (`3=+1`, `3=-2`), `--effect T=N` stellt den Effect-Schalter auf FX-Typ `N`
(er beginnt bei 0, eine 0 wirkt also erst nach einem anderen Typ);
alle lassen sich wiederholen. Welcher Kanal welcher Regler ist, steht in [Start von Bootloader und
OS](messungen/2026-11-29-esx-start.md#bedienfeld-und-midi).

### Der Globalblock

Das OS lädt seine globalen Einstellungen bei jedem Start aus dem NAND-Sektor `0x17E0`, ohne zu prüfen, was es
liest: die MIDI-Kanäle, die Controller-Nummern der Regler, den MIDI-Filter, Clock, AudioIn, ArpCntrl und weitere.
Ein Werksgerät hat dort Korgs Werksdaten (hergeleitet: das OS lädt den Sektor ungeprüft, und "USRVerUp" schreibt
ihn). Die stehen in keiner der drei Dateien, und weder "All Init" noch die Recovery schreiben den Sektor. Der
Emulator legt dort darum die eigenen Vorgaben des OS ab (`0xC0` Byte ab `0x0C0DADAC`), gelesen aus der eigenen
OS-Datei; im Repository steht nichts davon, in einem mit `--nand` behaltenen Abbild steht der Sektor wie OS und
DSP-Programm. Der 32-Byte-Kopf bleibt `0xFF`. Das ist eine
**Modellannahme**: Ob Korgs Werksdaten diesen Vorgaben gleichen, ist **offen**. Mit den Vorgaben laufen Part 10 und
Program Change auf MIDI-Kanal 1, Part 11 auf Kanal 2, die übrigen Parts auf Kanal 10; Clock steht auf Int.

```sh
tools/emu/.venv/bin/python tools/esx/emu/machine.py --seconds 3 --midi 2.6=C005          # Program Change C0 05 auf Kanal 1: Pattern A.06
tools/emu/.venv/bin/python tools/esx/emu/machine.py --seconds 3 --blank-globals          # ohne Globalblock, wie ein gelöschtes Gerät
tools/emu/.venv/bin/python tools/esx/emu/machine.py --nand ~/alt.nand --seed-globals     # Vorgaben in ein Abbild ohne Globalblock
```

`--blank-globals` gilt nur für ein neues NAND, `--seed-globals` nur für ein vorhandenes Abbild. Ohne Globalblock
liest das OS lauter `0xFF`: Regler senden Controller `0xFF` auf Kanal 16, Noten gehen mit dem
Status-Byte `0xFF` hinaus, und jeder Kanalbefehl am Eingang wird verworfen. Ein Gerät mit gelöschtem Sektor täte
dasselbe (hergeleitet).

### Die Karte

`--card DATEI` steckt ein Karten-Abbild in den Schacht und schreibt es nach dem Lauf zurück. `fat12.py` macht
eines aus eigenen Dateien (16, 32 oder 64 MiB) und listet, was darauf liegt:

```sh
tools/emu/.venv/bin/python tools/esx/emu/fat12.py new ~/karte.nand --size 32 /pfad/zur/firmware/ESX0102N.BSS
tools/emu/.venv/bin/python tools/esx/emu/fat12.py list ~/karte.nand
tools/emu/.venv/bin/python tools/esx/emu/machine.py --card ~/karte.nand --seconds 6 --keys 0=9,5+10,5 --keys 0.3=
```

Der letzte Lauf ist "ND VerUp" (PATTERN + StepEdit): Der Bootloader lädt das OS von der Karte ins interne NAND
und meldet "Complete UpDate". Das Abbild hat das Format der SmartMedia-Karte: eine Partitionstabelle, eine
FAT12-Partition, der Datenbereich auf einer Blockgrenze, 32 Sektoren je Cluster, nur der Hauptordner. Ob Korgs
eigene Formatierung genauso aussieht, ist **offen**; der Bootloader liest dieses Format. **Ein Karten-Abbild
enthält, was man darauflegt**, mit Korgs Dateien also die Firmware: Es fällt unter dieselben Regeln wie das NAND
(`*.nand`, [Korg-Datenschutz](../tools/korg-guard.mjs)).

### Alle Startwege

`startmodes.py` startet die eigene Firmware auf jedem Weg, den der Bootloader kennt: normal, jeder Startmodus über
gehaltene Tasten und die zwei Werksmodi über den offenen Kontakt in Zeile 6. Jeder Weg läuft in einem eigenen
Prozess auf einer eigenen Kopie des NAND. Der Bericht ist JSON auf stdout, je Weg mit dem Startmodus, den der
Bootloader gewählt hat, den Bildschirmen, die mindestens 10 ms standen, dem letzten Bild, dem Ende des Laufs und
der Zahl der NAND-Schreibzugriffe. Er enthält keine Firmwarebytes, nur die Versionen der Dateien. Exitcode 0 nur,
wenn jeder Weg seinen Modus gewählt hat und keiner abgestürzt ist.

```sh
tools/emu/.venv/bin/python tools/esx/emu/startmodes.py --fw-dir /pfad/zur/firmware --seconds 2
tools/emu/.venv/bin/python tools/esx/emu/startmodes.py --nand ~/esx.nand --only "normal,USERVer.,PCM Ver."
```

`--nand` und `--card` lesen eigene Abbilder und schreiben sie nicht zurück. Die Tasten der Wege und was das Display
im Emulator zeigt, stehen in [Start von Bootloader und OS](messungen/2026-11-29-esx-start.md#tasten-und-startmodi).

## Tests

```sh
npm test                                          # auch tools/esx, über test/esx-emu.test.mjs
ESX_FW_DIR=/pfad ESX_EMU_REQUIRED=1 node --test test/esx-emu.test.mjs   # dazu die eigene Firmware
cd tools/esx/emu && ../../emu/.venv/bin/python -m unittest test_sh3   # der Kern
cd tools/esx/emu && ../../emu/.venv/bin/python -m unittest test_ssfdc test_nand test_lcd test_fat12 test_sh7709s test_startmodes test_panel   # die Modelle
ESX_FW_DIR=/pfad ../../emu/.venv/bin/python -m unittest test_esx_firmware   # mit der eigenen Firmware
cd tools/esx/patch && ../../emu/.venv/bin/python -m unittest test_sh  # der Assembler
```

Jedes eigenständige Modul hat seine Testdatei: `test_ssfdc` (Format und ECC), `test_nand` (der Chip),
`test_lcd` (Display), `test_fat12` (Karten-Abbilder), `test_sh7709s` (Peripherie des Chips) und
`test_startmodes` (der Bericht der Startwege). Die Platine aus `machine.py` wird nach Thema geprüft: `test_panel`
ist das Bedienfeld, also die Zeitpläne der Optionen und Tasten, Regler, Ribbon, Effect-Schalter, Drehgeber und
LEDs an den Pins. Keiner davon braucht Firmware.

`test_esx_firmware` braucht die eigene Firmware in `ESX_FW_DIR` und wird ohne sie übersprungen, mit
`ESX_EMU_REQUIRED=1` ist das ein Fehler. `npm test` überspringt ihn auch mit gesetztem `ESX_FW_DIR`; er läuft in
`npm run test:emu` und `test:local`, wenn `ESX_FW_DIR` gesetzt ist, und `npm run test:all` macht ihn mit
`ESX_FW_DIR` zur Pflicht. Er prüft die ECC gegen Korgs eigene Routine, die Startmodi über gehaltene
Tasten, jeden Startweg von `startmodes.py`, den Start bis zum Logo und bis zum Hauptbild, "All Init" mit dem
gewöhnlichen Start danach und dort den Austausch mit dem DSP per DMA, den Lauftext, MIDI-Start von außen, Tasten, LEDs, einen Regler, den
Globalblock mit Controllern, Program Change, Menü, Drehgeber, Effect-Schalter und Ribbon und die
MIDI-Clock, die Updates von OS und DSP-Programm von einer Karte (sie müssen genau das Layout
schreiben, das der Emulator selbst anlegt) und dass ein geteilter Lauf genau so endet wie ein ganzer. Jeder Fall
läuft in einem eigenen Prozess, nebeneinander: zusammen rund vier Minuten Rechenzeit, der längste ("All Init") gut
eine Minute.

Die Tests des Kerns (`test_sh3`) brauchen keine Firmware, ihre Programme übersetzt der Assembler. Sie prüfen jede Befehlsgruppe gegen
das Handbuch: Flags, Division mit `div1`, MAC mit Sättigung, Bänke, Ausnahmen, Interrupts, Verzögerungsslots
und den Weg zum Rückruf. Ein Test vergleicht über alle 65536 Opcodes, welche Befehle der Kern ausführt und welche
der Assembler erzeugen kann; die beiden Dekoder sind getrennt geschrieben. Ist Capstone installiert, gleicht ein
weiterer Test jede Befehlsform des Assemblers mit Capstone ab.

Ohne C-Compiler überspringt `npm test` die Kern-Tests auf dem eigenen Rechner. In der CI (`CI=true`) und mit
`ESX_EMU_REQUIRED=1` ist ein fehlender Compiler ein Fehler.

<a id="grenzen"></a>

## Grenzen

- **Kein Werkszustand.** Ein Werksgerät hat ab Sektor `0x17E0` Korgs Nutzerdaten, Globalblock und Patterns
  (hergeleitet). "USRVerUp" schreibt dort `0x1420` Sektoren aus einer `.BUS`-Datei (offline); ob das Werk diesen
  Weg nimmt, ist **offen**. Der Emulator hat nur die Vorgaben des OS im Globalblock, keine Werkspatterns und keine
  Samples. Zeile 1 des Hauptbilds zeigt keinen Patternnamen (nach der Recovery `--------`, nach All Init leer).
- **Der Lauftext ist kurz.** Den Lauftext "ELECTRIBE SX" unter dem Logo zeigt das OS, solange es beim Start lädt.
  Im Emulator dauert das nach All Init 0,35 s, das reicht nur für das leere erste Bild; mit neuem NAND hält die
  Startprüfung ihn schon nach 0,2 s an. Erst eine längere Ladephase zeigt ihn (`test_esx_firmware`, mit einer
  Pause im Start).
- **Flash ist nur lesbar.** Schreibt der Bootloader sein Flash, ändert sich nichts. Das Bootloader-Update
  ("FlsVerUp") endet darum mit "FlsWrErr SysBrk"; auf dem Emulator ist das ungefährlich, ein Gerät berührt er nie.
- **Nicht nachgebildet:** der DSP (nur der Briefkasten: was er per DMA liefert, sind Nullen), die Zeit
  der MIDI-Übertragung (31250 Baud), Ausschalten, der Schreibschutz der Karte. Am MIDI-Eingang sind Start und Clock (mit
  Clock auf Auto) und Program Change auf Kanal 1 geprüft, Bank Select nur von Hand. Welche LED und welche Taste auf der Front sitzt, ist **offen**;
  der Emulator nennt sie nach Zeile und Spalte. `fat12.py` macht nur Karten mit 16, 32 und 64 MiB; ob
  das Modell kleinere abbildet (SmartMedia unter 16 MiB hat kleinere Blöcke), ist ungeprüft. Tasten gibt es nur als Zeitplan (`--keys`, `Machine.keys`), die Karte steckt vom
  Einschalten an. Hinter den 32 MiB SDRAM liest sich der Bus als 0; ob das SDRAM dort gespiegelt erscheint, ist
  **offen**.
- **Keine MMU und kein Cache.** Schreibt die Firmware die MMU an, merkt der Kern das nicht; der Cache ist für ihn
  immer kohärent.
- **Keine Taktzyklen je Befehl.** Der Kern zählt Befehle, die Maschine rechnet einen Befehl als einen CPU-Takt.
  Zeiten, die an Befehlen hängen (Logo, Kopieren, Warteschleifen), sind darum untere Grenzen; Zeiten der
  Zeitgeber (Kernel-Takt, Tempo, Lauftext) stimmen mit den hergeleiteten Takten. Wartezyklen
  von Speicher und Bus und genommene Sprünge kosten nichts extra.
- **Am Gerät nicht geprüft.** Die Semantik folgt Hitachis Programmierhandbuch des SH-3. Die Sättigung von `mac.w`
  und `mac.l` bei gesetztem S-Bit und einige Fälle der Befehle mit Registerbänken sind an keinem Gerät gemessen.

## Lizenz

`tools/esx/` steht als Ganzes unter GPL-2.0-only, siehe [tools/esx/LICENSE](../tools/esx/LICENSE) und
[NOTICE](../NOTICE). Der Assembler gehört dazu, weil die Tests des Emulators ihn laden.
