# Patterns-Ordner: Export, Import-Browser (14.11.)

Zu `tools/patch/script_patterns.s` (Release 1.5, rot und [Hacktribe](../glossary.md#hacktribe)). Alles hier ist
**gemessen im [Emulator](../glossary.md#emulator)** (eigene Dateien Hacktribe und Korg rot 2.02), nicht am Gerät, wo nicht anders gesagt.

## Datei

| Teil | Offset | Größe |
|---|---|---|
| Kopf, `KORG` an 0 | 0 | 0x100 |
| Globals (`GLST` bis `GLED`, dann Füllung) | 0x100 | 0x10000 |
| 250 Patterns, je `PTST` an 0 und `PTED` an 15356 | 0x10100 | je 0x4000 |

Ganze Datei 0x3F8100 Byte (4 161 792). Eine `.e2spat` ist 0x4100 Byte, Kopf und ein Pattern, ohne Globals.

## Start

Der Start lädt keine Pattern-Datei von der Karte. Ein Laden der Sicherung `Patterns/electribe_sampler_allpattern.e2sallpat`
beim Start war gebaut und ist wieder entfernt: eine alte Sicherung auf der Karte überschrieb nach einem Update neuere
Patterns im Flash. Zurück kommt eine Sicherung nur über DATA UTILITY > IMPORT ALL PATTERN. Gemessen aus der Zeit des
Ladens:

- Die Firmware liest alle 250 Patterns bei etwa 80 ms aus dem Flash in den RAM (`0xC08B2940`, je 0x4000).
- Korgs Pattern-Schreiben `0xC004C28C` schreibt den Platz im RAM und 16 KiB im Flash.
- 4 MiB lesen dauerten im Emulator rund 9 s Emulatorzeit, je geändertes Pattern etwa 0,4 s dazu.

## Globals

Korgs IMPORT ALL PATTERN übernimmt die Globals der Datei: im Emulator nahmen der Globals-Bereich (`0xC08A2940`) und die
laufenden Globals (Zeiger `0xC0691324`, Block um 4 verschoben) die 5 geänderten Bytes, dazu wechselte das laufende Byte
`+0xF8` von 1 auf 0. Geschrieben wird nur einmal, `0xC002A0C4` mit der Pattern-Bank. Der Gegenlauf ohne Import änderte
nichts.

## Import-Browser

- Korgs Datei-Browser ist ein Objekt (`[0xC03405CC]`, vtable `0xC00A7F30`), sein Ordner ein `std::string` an `+0x18`, der
  von Import zu Import bleibt. Der Browser-Schritt `0xC00313B8` öffnet den Ordner (`0xC003D978`, darin `f_opendir`
  `0xC009E660`) beim Start des Imports und nach jedem MENU auf einem Ordner oder Upper Folder.
- `pat_browse_hook` sitzt auf `ldr r0, [r6]` bei `0xC0031400` davor: ist der Ordner noch der des letzten Öffnens (gleicher
  String, gleiche Länge, gemerkt in `KNOB_HOLD+4`/`+8`), beginnt ein neuer Import und der Ordner wird
  `SD:/KORG/blechtribe/Patterns`.
- Fehlt der Ordner, gibt `f_opendir` `FR_NO_PATH` und Korgs Browser geht von selbst nach `SD:`.
- Upper Folder geht von `Patterns` nach `SD:`, nicht eine Ebene hoch: Korgs Browser zählt seine Ebenen selbst mit.
- IMPORT SAMPLE teilt auch den Schritt `0xC00313B8`. Die Umleitung gilt nur für IMPORT PATTERN (Bildschirm 17) und
  IMPORT ALL PATTERN (43). IMPORT SAMPLE behält seinen eigenen Ordnerzustand
  ([Pfadzustand des Sample-Browsers](2026-12-09-import-browser-pfad.md)).
- Den Pfad der gewählten Datei baut der Import nicht aus dem Browser-Ordner (#590, 16.11.): er hat einen eigenen
  Ordner-String `0xC0691224` (`SD:` aus `0xC0060FE0`, je Ordner `/` und Name in `0xC0061110`) und kopiert ihn in den Ordner
  seiner Dateiliste (`0xC0345ECC+0x318` = `0xC03461E4`). Deren `0xC003CA08` setzt Ordner + `/` + Name zusammen, das geht über
  `0xC0340588` an `f_open` (`0xC009DB60`, Aufruf `0xC002E41C`). Nur mit dem Browser-Ordner öffneten IMPORT PATTERN und
  IMPORT ALL PATTERN `SD:/<Name>`, `f_open` gab `FR_NO_FILE`. Der Hook ruft beim neuen Import das Öffnen jetzt selbst auf
  und kopiert danach den Browser-Ordner in beide Strings, also `Patterns` oder das `SD:` einer Karte ohne den Ordner.
  Gleiche Adressen auf rot und Hacktribe. Gemessen im Emulator: Datei in `Patterns` und Datei in `SD:` ohne den Ordner
  werden beide mit dem richtigen Pfad geöffnet (`patterns_cases.py`, `import_*_reads_*`).

## Datum

Gerätedateien tragen immer den 01.01.2014, die Electribe hat keine Uhr ([Pattern-Export](2026-10-28-pattern-export.md)).
