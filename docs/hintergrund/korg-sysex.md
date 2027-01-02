# Korgs SysEx-Befehle

Welche [SysEx](../glossary.md#sysex)-Nachrichten Korgs eigene Firmware 2.02 annimmt und beantwortet, was sie mitbringen
und wo die Daten landen. Es geht nur um Korgs vorgesehenen Befehlssatz, ohne [BLECH](../glossary.md#blech) und ohne
Hacktribes eigene Befehle. Die Frage dahinter: Kommt man mit Korgs Firmware allein über USB an die Karte, etwa von einem
Telefon ohne Kartenschacht? Wie das Gerät am USB aussieht, steht in [USB](usb.md); BLECHs eigene Befehle, die Dateien
auf die Karte schreiben, in [development.md](../development.md).

Markierungen: **offline gelesen** (Code im Abbild gelesen), **im Emulator** (Nachricht an die emulierte Firmware
geschickt, Antwort, Flash und Karte verglichen), **hergeleitet**, **offen**.

## Kurz

Kein Befehl von Korg schreibt eine Datei auf die Karte oder öffnet überhaupt eine. Patterns landen im RAM (aktuelles
Pattern) oder im Flash (Pattern-Bank, Global-Sektor). Von dort kann man am Gerät nur Pattern-Dateien exportieren
(`DATA UTILITY`, EXPORT PATTERN), mit festem Namen und festem Format. Eine Firmware-Datei für SOFTWARE UPDATE kommt so
nicht auf die Karte. Die erste Installation braucht also eine Karte, die ein Rechner oder ein Kartenleser beschrieben
hat; erst mit BLECH auf dem Gerät gehen Dateien über USB.

## Rahmen

| Teil | Bytes |
|---|---|
| Korg-Nachricht | `F0 42 3n 00 01 mm ff … F7`: `n` der globale MIDI-Kanal, `mm` das Modell (`24` roter Sampler, `23` blaue Electribe 2), `ff` die Funktion |
| Nutzdaten | 7-Bit gepackt wie in jeder Electribe-Nachricht: je ein Byte mit den oberen Bits, dann sieben Bytes ([Gerätekarte](../geraetekarte.md)) |
| Pattern-Nummer | zwei Bytes, die unteren und die oberen sieben Bit, ab 0 gezählt (Pattern 1 ist `00 00`) |

Der Kanal kommt aus der Antwort auf die Gerätesuche; wer Kanal 1 annimmt, bekommt auf einem anders eingestellten Gerät
keine Antwort ([Messung](../messungen/2026-09-14-sysex-channel.md)).

Der Parser ist ein Zustandsautomat ab `0xC0027088` (rot), der beim Funktionsbyte `0xC0026A8C` fragt, wie viele
Nutzdaten folgen und wohin. Fertige Nachrichten führt `0xC0026418` in der CommandTask aus. **offline gelesen**

## Die Befehle

| Funktion | Richtung | Nutzdaten | Wohin, was passiert | Antwort | Stand |
|---|---|---|---|---|---|
| Gerätesuche `F0 42 50 00 00 F7` | zum Gerät | keine | nichts | `F0 42 50 01 0n 00 24 01 00 00 02 02 00 00 F7`: Kanal, Modell, Version 2.02 | im Emulator |
| Identity Request `F0 7E 7F 06 01 F7` (MIDI-Norm) | zum Gerät | keine | nichts | `F0 7E 0n 06 02 42 24 01 00 00 02 02 00 00 F7` | im Emulator |
| `0x10` Current Pattern Data Dump Request | zum Gerät | keine | nichts | `0x40` mit dem Pattern, das gerade spielt | im Emulator |
| `0x1C` Pattern Data Dump Request | zum Gerät | Pattern-Nummer | nichts | `0x4C` mit Nummer und dem gespeicherten Pattern aus dem Flash | im Emulator |
| `0x0E` Global Data Dump Request | zum Gerät | keine | nichts | `0x51` mit den Globals | im Emulator |
| `0x40` Current Pattern Data Dump | beide | 16384 Byte (18733 Byte auf der Leitung) | ins aktuelle Pattern im RAM; der Flash bleibt gleich, gespeichert wird erst mit WRITE am Gerät oder `0x11` | `0x23` geladen; `0x24`, wenn die Daten kein Pattern sind (16384 Nullbytes) | im Emulator |
| `0x4C` Pattern Data Dump | beide | Pattern-Nummer und 16384 Byte | direkt in den Platz der Pattern-Bank im Flash (`0x240000` + Nummer × `0x4000`) | `0x23` | im Emulator |
| `0x51` Global Data Dump | beide | 256 Byte (301 auf der Leitung) | in den Global-Sektor des Flash bei `0x230000` | `0x23` | im Emulator |
| `0x11` Pattern Write Request | zum Gerät | Pattern-Nummer | schreibt das aktuelle Pattern in diesen Platz der Pattern-Bank | `0x21` geschrieben | im Emulator |
| `0x41` | zum Gerät | sieben Byte: eine 14-Bit-Nummer, zwei Bytes, ein 21-Bit-Wert | an einen Parameter-Empfänger (`0xC0048460`); was er ändert, ist offen. Mit acht Bytes kommt `0x26` | keine | offline gelesen, Antwort im Emulator |
| `0x21` bis `0x26` | vom Gerät | keine | Rückmeldungen: `21` geschrieben, `23` geladen, `24` Daten nicht ladbar, `26` Format falsch (Länge passt nicht); `22` und `25` kamen in keinem Lauf | | im Emulator |
| Master Volume `F0 7F 7F 04 01 ll mm F7` (MIDI-Norm) | zum Gerät | 14-Bit-Wert | an `0xC0079438`; ob es die Lautstärke ändert, ist nicht geprüft | keine | offline gelesen |

Alle 128 Funktionsbytes einzeln ohne Nutzdaten an Korgs rote 2.02 geschickt: Daten kommen nur auf `0x0E` und `0x10`
zurück, `0x40` und `0x51` ohne Daten melden `0x26`, alle anderen bleiben stumm. Kein Flash geändert, keine Datei
geöffnet. Ein Funktionsbyte, das der Parser nicht kennt, verwirft er bis zum `F7`. **im
Emulator**

Der Parser kennt noch ein zweites Modellbyte (`18`) mit den Funktionen `0x40` (320 Byte) und `0x41`; wofür, ist
**offen**. Die Zustände nach `F0 7E` und `F0 7F` nehmen außer den beiden Nachrichten oben weitere Folgen an, die hier
nicht verfolgt sind. **offline gelesen**

Start, Stop und Continue (`FA`, `FB`, `FC`) und Clock gehen durch denselben Ausführer, sind aber keine SysEx-Nachrichten.

### Die ganze Pattern-Bank mit `0x1C`

Die Seite Backups der App holt damit alle 250 Patterns (`src/backup.mjs`). **im Emulator**, über USB, mit BLECH auf Hacktribe rot und auf
Korgs blauer, dazu mit Korgs roter und blauer 2.02 ohne BLECH:

- Die Antworten sind Byte für Byte die Blöcke, die EXPORT ALL PATTERN danach in die Datei schreibt, geprüft an 24 verschiedenen
  Patterns auf Hacktribe rot, Korg rot und BLECH blau, darunter 1 und 250.
- Die Datei besteht aus 256 Byte Kopf (`KORG`, ab `0x10` `e2sampler` oder `electribe`, ab `0x20` das Wort 1, ab `0x24` nur `FF`), dem
  Global-Block bei `0x100`, `FF` bis `0x10100` und den 250 Blöcken. Der Global-Block ist der von `0x0E`. Mit BLECH auf der roten wich
  ein Byte ab (244): dort steht das zuletzt gewählte Pattern (LAST PATTERN), die Datei hat den Stand aus dem Flash.
- Bei laufendem Sequencer bleiben `0x10` und `0x1C` ohne Antwort, `0x0E` und die Gerätesuche antworten weiter. Nach STOP kommen die
  Patterns wieder. Rot, blau und Korg rot gleich.
- Ein Pattern braucht 55 bis 85 ms Gerätezeit, alle 250 etwa 14 s. Am Gerät ist die Zeit nicht gemessen.

## Hacktribe und die blaue Electribe 2

Hacktribe lässt Korgs Befehle wie sie sind und hängt eigene an (`0x52` bis `0x58`: RAM lesen und schreiben, Flash
lesen und schreiben, Code ausführen, [Speicherbereiche](../speicherbereiche.md),
[Flash-Schreiben](../messungen/2026-10-24-hacktribe-flash.md)). Das sind keine Befehle von Korg und kein Weg über die
Karte; diese Seite behandelt sie nicht weiter.

Dieselben Nachrichten wie oben an Hacktribe 2.02 und an Korgs blaue 2.02 geschickt: gleiche Antworten, gleiche Längen,
gleiche Flash-Seiten (`0x4C` auf Pattern 5 schreibt `0x250000` bis `0x253FFF`, `0x51` den Sektor `0x230000`, `0x11` auf
Pattern 6 schreibt `0x254000` bis `0x257FFF`), keine Datei. Hacktribe meldet sich weiter als Modell `24`; die blaue
antwortet in allen Nachrichten mit Modell `23`. **im Emulator**

## Was das für eine Installation ohne Kartenleser heißt

- **Keine Datei:** In keinem der Läufe oben ruft die Firmware `f_open` (`0xC009DB60`, rot), und das Abbild der Karte
  bleibt Byte für Byte gleich. **im Emulator**
- **Flash ja, für Nutzerdaten:** `0x4C`, `0x51` und `0x11` schreiben in die Pattern-Bank und den Global-Sektor
  (gemessen für Pattern 5 und 6 und die Globals; die Bereiche stehen in [Speicherbereiche](../speicherbereiche.md)).
  **im Emulator**
- **Export am Gerät:** EXPORT PATTERN und EXPORT ALL PATTERN schreiben ein Pattern oder die ganze Bank als
  `.e2spat`/`.e2sallpat` auf die Karte ([Pattern-Export](../messungen/2026-10-28-pattern-export.md)). Name und Format
  legt die Firmware fest; SOFTWARE UPDATE sucht eine `SYSTEM.VSB`. **hergeleitet**
- **Folge:** Die erste Installation von BLECH braucht eine Karte, auf die ein Rechner, ein Kartenleser oder ein
  Telefon mit Kartenschacht die Firmware-Datei gelegt hat. Ab dann schreibt BLECHs eigener Befehl FILE BEGIN über
  USB auf die Karte, auch Updates. **hergeleitet**

## Wie gemessen

Emulator (`tools/emu`) mit Korgs roter 2.02, Hacktribe 2.02 und Korgs blauer 2.02, jeweils ohne BLECH, mit einer leeren
FAT32-Karte im Schacht. Jede Nachricht ging über die emulierte DIN-Leitung; danach wurden die Antworten mitgeschnitten,
der Flash in 4-KiB-Seiten und das ganze Kartenabbild vor und nach der Nachricht verglichen und jeder Aufruf von `f_open`
mit Pfad notiert. Gesendet wurden die Anfragen, die Dumps mit den Daten, die das Gerät selbst geliefert hatte (Pattern 5,
Globals), und `0x11` auf Pattern 6. Kein Gerät.

## Offen

- Was `0x41` und das Modellbyte `18` tun.
- Ob Master Volume am Gerät die Lautstärke ändert.
- Korgs eigene Beschreibung der Befehle (MIDI Implementation des electribe sampler) liegt nicht im Repo; die Namen in der
  Tabelle folgen der Bedeutung, die der Emulator zeigt.
