# ESX-1: Wortsumme, Ausgleichswort und Start-Haken der .BSS

**gemessen im Emulator, offline, hergeleitet.** Stand 2026-12-06. Gemessen im
[ESX-1-Emulator](../esx-emulator.md) an eigenen Kopien von Korgs [Firmware](../glossary.md#firmware) der
[ESX-1](../glossary.md#esx-1) ([Bootloader](../glossary.md#bootloader) 1.01, OS 1.02, [DSP](../glossary.md#dsp)-Programm
1.02), gelesen mit Capstone 5.0.7 (SH-3, Big Endian). Kein Gerät. Zeiten sind Gerätezeit des Emulators. Hier stehen nur
Adressen, Zahlen und Ergebnisse, kein Byte der Firmware.

Die Frage: Die 32-Bit-Wörter einer `.BSS` ergeben zusammen 0, und ein Patch ändert diese Summe. Welches Wort kann der
Patcher danach so setzen, dass sie wieder 0 ist, ohne dass das OS es je liest oder schreibt? Das ist das
[Ausgleichswort](../glossary.md#compensation-word). Ergebnis: das letzte Wort der Datei, `0x1FFFFC`, im RAM
`0x0C27FFDC`. `src/patch.mjs` schreibt es, `data/patch-ram-esx.mjs` (`SUM_WORD`) hält es fest; was das für die Patches
heißt, steht in [Patcher der ESX-1](../esx-patcher.md). Dazu stehen hier die Teile des Abbilds im RAM und die Stelle,
an der ein Patch in den Start einhakt (`data/hooks-esx.mjs`).

## Wie gemessen

- **Lesen:** Der Kern markiert im Fenster des OS-Abbilds (`0x0C080000` bis `0x0C280000`) jedes Byte, das ein
  Lesezugriff nimmt (`sh3.Core.watch`), wie für die [Startphase](../glossary.md#startphase)
  ([Startphase der ESX-1](2026-12-02-esx-startphase.md)). Bei den Startwegen markiert er bis zur Hauptschleife
  (`bootmap.Probe`), im Betrieb ab ihr über den ganzen Lauf.
- **Schreiben:** Eine Schreibmaske hat der Kern nicht. Das Wort wird darum beim Sprung ins OS (bei den Startwegen) oder
  auf dem Hauptbild (im Betrieb) im SDRAM auf einen anderen Wert gesetzt ("vergiftet") und am Ende verglichen, je
  einmal mit und einmal ohne Gift. Jede Übertragung per DMA geht durch `Machine.dma_transfer` und wird dort gegen das
  Wort geprüft.
- **Abbild nach dem Start:** Beim normalen Start von einem neuen NAND vergleicht ein Lauf das RAM von `0x0C0ED9F0` bis
  `0x0C27FFDC` Wort für Wort mit der geladenen Datei, bei der Hauptschleife und noch einmal 5 s später, ohne Eingaben;
  er zählt nur.
- **Gleiches Verhalten:** Mit vergiftetem Wort müssen die Ereignisse eines Startwegs (Startmodus, Sprung ins OS,
  erste Daten am Display, Recovery, Start des DSP, Hauptschleife) auf die Zehntelmillisekunde gleich bleiben, im Betrieb
  das Protokoll des Displays, die Schreibbefehle an NAND und Karte und das, was MIDI hinausgeht.
- Die Läufe bauen auf `bootmap.py` und `machine.py` auf; ein eigenes Werkzeug im Repository dafür gibt es nicht
  (**offen**).

## Das Abbild im RAM

Der Bootloader lädt die 2 MiB der `.BSS` nach `0x0C080000`, den Inhalt zuerst und den 32-Byte-Kopf dahinter
([Start von Bootloader und OS](2026-11-29-esx-start.md#das-interne-nand-und-die-karte)). Ein Dateioffset f liegt also
bei `f - 0x20 + 0x0C080000`, der Kopf bei `0x0C27FFE0`.

| RAM, Ende exklusiv | Datei | Was | Marker |
|---|---|---|---|
| `0x0C080000` bis `0x0C0ED9F0` | `0x20` bis `0x6DA10` | Code und Daten des OS | offline |
| `0x0C0ED9F0` bis `0x0C17A3AF` | `0x6DA10` bis `0xFA3CF` | Der erste Aufruf des OS (`0x0C081004` ruft `0x0C0CC4EC`) löscht `0x0C0ED9F0` bis `0x0C179B74` und `0x0C179B74` bis `0x0C17A3AF` Byte für Byte mit 0: RAM des OS | offline |
| `0x0C17A3B0` bis `0x0C1AA3B0` | `0xFA3D0` bis `0x12A3D0` | Speicherpool des Kernels: der Anfang steht im Wort `0x0C0E0760`, die Größe `0x30000` im Wort `0x0C0E0738`, gelesen ab `0x0C0CC902`; die zwei Wörter davor (`0x0C0E075C`, `0x0C0E0758`) sind 0 | offline |
| `0x0C1AA3B0` bis `0x0C27FFDC` | `0x12A3D0` bis `0x1FFFFC` | Korgs übrige Bytes: alle 256 Bytewerte, kein Wert mehr als dreimal hintereinander, also kein gelöschter Lauf | offline; ob das OS sie benutzt, ist **offen** |
| `0x0C27FFDC` bis `0x0C27FFE0` | `0x1FFFFC` bis `0x200000` | das letzte Wort der Datei: das Ausgleichswort | gemessen im Emulator (unten) |
| `0x0C27FFE0` bis `0x0C280000` | `0x0` bis `0x20` | der Kopf | hergeleitet |

Auf kein Byte von `0x0C0ED9F0` bis `0x0C1AA3B0` (Datei `0x6DA10` bis `0x12A3D0`) kann sich ein Patch verlassen: Den
ersten Teil löscht das OS beim Start, den Pool vergibt es im Betrieb. Nach dem Start, Hauptschleife bei 2237,2 ms:

| RAM, Ende exklusiv | Byte | wie in der Datei bei der Hauptschleife | 5 s später | Marker |
|---|---|---|---|---|
| `0x0C0ED9F0` bis `0x0C17A3AF` (gelöscht) | 575 935 | kein Wort | kein Wort | gemessen im Emulator |
| `0x0C17A3B0` bis `0x0C1AA3B0` (Pool) | 196 608 | 164 180 Byte, am Stück höchstens 102 408 | 162 356 Byte | gemessen im Emulator |
| `0x0C1AA3B0` bis `0x0C27FFDC` | 875 564 | alle | alle | gemessen im Emulator |

Beim Start ändert das OS also nur einen Teil des Pools, im Betrieb mehr davon. Was ein Patch dort ablegt, kann jede
Vergabe des Kernels überschreiben (hergeleitet).

## Kein Startweg liest oder schreibt das Wort

Alle Wege von `bootmap.scenarios()` außer `kill_switch`: 23 Starts von einem neuen NAND, 24 vom NAND nach "All Init" (mit dem Start von
einem neuen NAND dazu), je bis zur Hauptschleife oder 2,5 s; die Tasten 0,3 s gehalten. Dazu "All Init" mit seiner
Bestätigung (WRITE und SOLO beim Einschalten, PLAY bei 0,5 s) und SHIFT beim Einschalten mit einer Karte, auf der die
`.BDS` als `DSP.BDS` liegt (die Karte nur im Speicher).

| Was | Ergebnis | Marker |
|---|---|---|
| gelesene Byte des Worts `0x0C27FFDC`, über alle 49 Starts | 0 | gemessen im Emulator |
| gelesene Byte von `0x0C270000` bis `0x0C27FFE0` (die letzten 64 KiB des Abbilds ohne den Kopf) | 0 | gemessen im Emulator |
| Wege, die ins OS springen | 15: der normale Start (als `normal` und als Weg `normal` von `startmodes.py`), SHIFT, PATTERN+SAMPLE, REC+PartEdit und SysVerUp, je mit beiden NAND, dazu `normal_blank`, "All Init" mit Bestätigung (Hauptschleife bei 4697,5 ms) und SHIFT mit Karte (2146,1 ms) | gemessen im Emulator |
| das Wort beim Sprung ins OS | auf allen 15 der Wert der Datei | gemessen im Emulator |
| das Wort bei der Hauptschleife, ohne und mit Gift | auf allen 15 unverändert | gemessen im Emulator |
| Ereignisse mit vergiftetem Wort | auf allen 15 dieselben, auf die Zehntelmillisekunde | gemessen im Emulator |
| Übertragungen per DMA über das Wort | keine | gemessen im Emulator |

Die übrigen Wege bleiben im Bootloader ([Startphase der ESX-1](2026-12-02-esx-startphase.md#startwege)); auch sie lesen
das Wort nicht. Mit SHIFT und Karte startet der DSP nicht; welchen Namen das OS auf der Karte sucht, ist **offen**.

## Auch im Betrieb nicht

Vom NAND nach "All Init", mit einer Karte (eine erfundene Datei `A.ESX`), 44,4 s Gerätezeit ab der Hauptschleife:
Part- und Step-Tasten, PLAY, dabei MIDI hinein (Noten, Controller, Pitch Bend, Program Change), Regler, Drehgeber und
Effect-Schalter, STOP, KEYBOARD mit Step-Tasten, PART EDIT mit vier Seiten und dem Drehgeber, STEP EDIT, SONG mit PLAY
und STOP, SAMPLE, SHIFT und Step 1 (`LastStep`), das Global-Menü über 14 Seiten mit dem Drehgeber (`Metronom`,
`AudioIn` und weiter), `MIDIUtil`, im `CardMenu` `Load` (die Liste der Karte) und `Save` (`USER.ESX` geschrieben),
zweimal WRITE, danach MIDI hinein (Program Change, Controller, Start, Clock, Stop). Die Menüs sind die aus
[Bedienfeld](2026-12-02-esx-front.md).

| Was | ohne Gift | mit Gift im Wort | Marker |
|---|---|---|---|
| gelesene Byte des Worts | 0 | 0 | gemessen im Emulator |
| gelesene Byte von `0x0C270000` bis `0x0C27FFE0` | 0 | 0 | gemessen im Emulator |
| das Wort am Ende | unverändert | unverändert | gemessen im Emulator |
| Übertragungen per DMA über das Wort | keine | keine | gemessen im Emulator |
| Wechsel des Displays | 560 | 560, dasselbe Protokoll | gemessen im Emulator |
| Programmier- und Löschbefehle an NAND / Karte | 33 / 4867 | 33 / 4867 | gemessen im Emulator |
| MIDI-Nachrichten hinaus | 2152 | 2152 | gemessen im Emulator |

Auch beim Laden von der Karte, bei den Dumps in `MIDIUtil`, beim Sampling und auf den Startwegen mit einer Karte, die
Updates des Bootloaders eingeschlossen, liest und schreibt das OS das Wort nicht
([Freier Platz für Patches](2026-12-06-esx-ram-frei.md#das-abbild-hinter-dem-pool), gemessen im Emulator).

## ND VerUp nimmt eine Kopie, die im letzten Wort ausgeglichen ist

Eine Kopie der eigenen `.BSS`, nur im Speicher: ein Byte geändert bei Datei `0x150000` (RAM `0x0C1CFFE0`), die
Wortsumme im letzten Wort ausgeglichen oder nicht. Sie liegt als einzige `.BSS` (`SYSTEM.BSS`) auf einer Karte;
PATTERN und StepEdit beim Einschalten, 6 s. Die fünf letzten Zeilen ändern die Karte, wie sie sagen.

| Kopie | Display am Ende | Programmier- und Löschbefehle ans NAND | nächster Start von diesem NAND | Marker |
|---|---|---|---|---|
| Korgs Datei unverändert | `Turn OFF` `Please` | 4224 | Hauptschleife bei 2236,2 ms, im OS-Abbild steht die Datei | gemessen im Emulator |
| ein Byte geändert, im letzten Wort ausgeglichen | `Turn OFF` `Please` | 4224 | Hauptschleife bei 2236,2 ms, im OS-Abbild steht genau die Kopie | gemessen im Emulator |
| ein Byte geändert, nicht ausgeglichen | `FileLdEr` `IPLMod` | 0 | | gemessen im Emulator |
| Korgs Datei als `SYSTEM.BSS` und noch einmal als `OTHER.BSS` | `FileLdEr` `IPLMod` | 0 | | gemessen im Emulator |
| keine `.BSS` auf der Karte, nur eine Textdatei | `FileLdEr` `IPLMod` | 0 | | gemessen im Emulator |
| Korgs Datei allein unter einem anderen Namen, `FOO.BSS` | `Turn OFF` `Please` | 4224 | | gemessen im Emulator |
| Korgs Datei als `SYSTEM.BSS` und ein `OTHER.BSS` von 4 KiB (Nullen), in beiden Reihenfolgen im Ordner | `Turn OFF` `Please` | 4224 | | gemessen im Emulator |
| Korgs Datei als `SYSTEM.BSS` und ein `._SYSTEM.BSS` von 4 KiB, wie macOS es neben eine Datei legt (Kopf `00 05 16 07`, langer Name, kurzer Name `_SYSTE~1.BSS`, nicht versteckt) | `Turn OFF` `Please` | 4224 | | gemessen im Emulator |

Der Bootloader prüft die Wortsumme der Datei also, bevor er etwas schreibt: Eine Kopie ohne Ausgleich kommt nicht ins
NAND. **Offline:** Sein Lader für die Datei von der Karte (`0x0C00835E`) ruft bei `0x0C0083B6` die Prüfung der
Wortsumme `0x0C00808A` ([Start von Bootloader und OS](2026-11-29-esx-start.md#das-interne-nand-und-die-karte)), wenn sein
Merker auf dem Stack (`@(36,r15)`) gesetzt ist; dass ND VerUp ihn so ruft, ist aus der Messung oben hergeleitet.
Zwei ganze Kopien im Hauptordner nimmt er nicht, wie zwei `.BUS` bei "USRVerUp"
([Start von Bootloader und OS](2026-11-29-esx-start.md#tasten-und-startmodi)); eine zweite `.BSS` von 4 KiB stört ihn
nicht (unten). Der [Dienst](../esx-emulator.md#der-dienst) legt die Kopie darum nur in einen Kartenordner ohne andere
`.BSS`, gleich welcher Größe (`POST /sd/system`). Die Zeile mit `OTHER.BSS`, mit den beiden Dateien in
`<sm-dir>/card/`:

```sh
tools/emu/.venv/bin/python tools/esx/emu/machine.py --fw-dir /pfad/zur/firmware --sm-dir /pfad/zum/sm-ordner --seconds 6 --keys 9,5+10,5@0 --keys @0.3
```

Die fünf letzten Zeilen für die Anleitung der Seite Patcher ([Das OS auf die ESX-1](../esx-patcher.md#das-os-auf-die-esx-1)):
`startmodes.py --card` mit einer Karte von `fat12.py new` (32 MiB), nur der Weg ND VerUp, 6 s, vom NAND aus der
Firmware. Mit Korgs Datei allein zeigt derselbe Lauf (10 s) erst `ND VerUp` mit `1/3`, `2/3` und `3/3`, dann
`Complete` `UpDate` und `Turn OFF` `Please` im Wechsel, 4224 Befehle wie oben; mit `FOO.BSS` und mit einer zweiten
`.BSS` von 4 KiB zeigt das Display dieselbe Folge. Eine zweite `.BSS` von 4 KiB stört ND VerUp also nicht, eine zweite
Kopie von Korgs Datei schon; andere Größen und Inhalte sind nicht gemessen. Der lange Name `._SYSTEM.BSS` ist ein
Eintrag mit den Attributen `0x0F` vor dem kurzen, von Hand in den Hauptordner geschrieben, in der Form, die FAT für
lange Namen hat; ob macOS auf einer echten Karte genau so schreibt, ist **offen**. Ohne Karte steht `SMInitEr` `IPLMod` da
([Tasten und Startmodi](2026-11-29-esx-start.md#tasten-und-startmodi)).

## Kein Wort des OS zeigt darauf

**Offline**, im Inhalt des OS (Datei `0x20` bis `0x6DA10`):

- Die 32-Bit-Wörter der ganzen `.BSS` ergeben 0.
- Kein Wort hat einen Wert von `0x0C270000` bis `0x0C280000`, weder auf Wortgrenzen noch an einer anderen geraden
  Stelle; also auch keines den Wert `0x0C27FFDC`.
- Auf `0x0C1AA3B0` bis `0x0C280000` zeigen 33 Wörter auf Wortgrenzen, 64, zählt man jede gerade Stelle; was sie
  sind, ist **offen**.

## Das erste Wort des RAM des OS taugt nicht

Die andere Wahl wäre das erste Wort des RAM des OS, `0x0C0ED9F0` (Datei `0x6DA10`), das das OS vor dem ersten Lesen
löscht.
**Gemessen im Emulator:** Alle 15 Wege ins OS lesen es (4 Byte), und es ändert sich auf jedem (das Löschen); im Betrieb
liest das OS es wieder. **Offline:** 4 Wörter des OS nennen die Adresse. Die Prüfung vor dem Export zählt jedes
gelesene Byte mit, auch eines, das das OS vorher geschrieben hat; sie kennt keine Schreibzugriffe
([Startphase der ESX-1](2026-12-02-esx-startphase.md#startphase-als-adressbereiche)). Jede Kopie bräuchte dort eine
Ausnahme. Das letzte Wort braucht keine.

## Die Stelle des Start-Hakens

Die Init-Folge des OS ruft die Initialisierung der Tasten `0x0C0CA89A` über ein Wort im Literal-Pool. Ersetzt ein Patch
dieses Wort, hakt er sich dort in den Start ein (Kette `start`, Stufe `key-init` in `data/hooks-esx.mjs`).

| Was | Ergebnis | Marker |
|---|---|---|
| das Wort | `0x0C0CB69C` (Datei `0x4B6BC`), es enthält `0x0C0CA89A` | offline |
| wo es geladen wird | nur bei `0x0C0CB60E`; der Befehl danach ist `jsr @r2` | offline |
| wer die Adresse des Worts nennt | kein Wort des OS | offline |
| wann der Ladebefehl läuft | einmal je Start, mit neuem NAND bei 2237,1 ms, kurz vor der Hauptschleife (2237,2 ms); in 5 s danach nicht mehr | gemessen im Emulator |
| Startphase | der Ladebefehl läuft in ihr, die 4 Byte des Worts werden in ihr gelesen | gemessen im Emulator |

## Offen

- Am Gerät ist nichts davon geprüft.
- Resampling und weitere Wege mit Dateien von der Karte sind **offen**
  ([Offen](2026-12-06-esx-ram-frei.md#offen)).
