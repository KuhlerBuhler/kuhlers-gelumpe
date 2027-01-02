# Die Sample-Datei `e2sSample.all` und die Seite Samples

Die Datei [`e2sSample.all`](../glossary.md#e2ssampleall) sammelt alle Samples der Karte. Das Format ist aus dem Export der Firmware und aus eigenen Dateien im Emulator belegt
([virtuelle-sd.md](virtuelle-sd.md), [Sample-Fehler](../messungen/2026-10-15-sample-fehler.md),
[Metadaten](../messungen/2026-10-07-sample-metadaten-ram.md)). Die Samples in den Tests sind eine Formel, kein Korg-Sample.
Der Code dazu steht in `src/sample-file.mjs` (Datei) und `src/sample-edits.mjs` (vorgemerkte Änderungen), die Seite in `site/app/sampleset.mjs`: die Liste eines offenen Katalogs unter `Sample Manager -> Katalog`, dort liest `Von der Electribe lesen` die Datei vom Gerät.

## Das Format (gemessen)

| Teil | Inhalt |
|---|---|
| Kopf, 4096 Byte | 16 Byte `e2s sample all`, `0x1A`, `0`; danach 1020 Offsets (32 Bit, little endian), einer je Platz, 0 heißt leer |
| Plätze | 0 bis 499 sind Werks-Plätze, 500 bis 998 Nutzerplätze (am Gerät je eins höher). Die Datei kann beide enthalten, ein Werks-Platz trägt dann die Importnummer der Firmware (siehe [Sample-Swap](sample-swap.md#werks-plätze-aus-der-datei)) |
| Eintrag | eine RIFF/WAVE-Datei je Sample: `fmt `, `data` und `korg` |
| `korg` | `esli` und der 1172 Byte lange Satz der Firmware: Platz (Byte 0 und 78), Name (Byte 2, 16 Byte), Kategorie (Byte 18), Loop (Byte 44), Ende (Byte 48), One-Shot (Byte 52), +12 dB (Byte 66), Rate (Byte 72), Tune (Byte 77, mit Vorzeichen, Halbtöne), Slices |

Die Länge eines Eintrags steht nicht im Kopf, sie ist die RIFF-Größe plus 8. Ein Eintrag, den der Lader nicht nehmen kann (kein PCM, nicht 16
oder 24 Bit, mehr als zwei Kanäle, Platz belegt), wird übersprungen, wenn BLECHTRIBE den Patch `sample-errors` hat.

## Was die Seite tut

- Liest die Datei und zeigt sie als Tabelle: eine Zeile je Platz mit Wellenform, Platz, Name, Kategorie,
  Tune, +12 dB, One Shot, Format, Länge und Größe. Freie Plätze ab 501 sind eigene Zeilen, lange Lücken zusammengefasst. Ein Eintrag, den sie nicht
  lesen kann, steht mit dem Grund da und lässt sich entfernen. Suche, Kategorie und Sortierung gelten nur für die Anzeige.
- Der Balken zeigt, was die Samples als 16 Bit im Speicher brauchen, für die rote gegen 25 MB (`SAMPLE_MAX`), mit einer blauen gegen ihren eigenen Platz.
- **Werte ändern** geht in der Zeile oder in einem Fenster, das ein Klick auf die Wellenform öffnet; auf dem Handy nur im Fenster, dort öffnet es ein Tipp auf die Zeile. Name, Kategorie, Tune, +12 dB und One Shot stehen in den ersten 80 Byte des `esli`-Satzes, über USB
  wird nur dieses Stück geschrieben (`planChange`, `edit`). One Shot stellt den Loop-Anfang auf das Ende, aus stellt ihn auf den Anfang, wie SAMPLE EDIT auf der roten.
- **Der Loop-Anfang** lässt sich im Fenster in der Wellenform setzen. Er steht in Byte 44 des Satzes, das Ende in Byte 48, beide zählen ab dem Start in Byte 40 (`editRecord`,
  `playedPart`). Ein Loop-Anfang hinter dem Ende landet auf dem Ende.
- **Anhören** spielt das Sample mit seinem Tune. Über USB lädt die Seite den Ton eines Samples erst dann, die Wellenform erscheint danach.
- **Hinzufügen** nimmt eine WAV (PCM, 16 oder 24 Bit, ein oder zwei Kanäle) und legt sie auf den freien Platz, dessen Plus man drückt oder auf den man sie zieht. Mehrere
  Dateien füllen die freien Plätze dahinter.
  Hat die WAV einen eigenen `esli`-Satz, bleibt er und bekommt nur Platz, Importnummer (Platz + 50) und Name. Sonst baut die Seite den Satz, den
  `tools/emu/sampleset.py` baut. Aus 24 Bit wird 16 Bit (die oberen 16, `to16Bit`): mehr behält auch der Lader der roten nicht, und die blaue
  überspringt 24 Bit. Stereo bleibt Stereo. Stereo lädt der Lader im Emulator, am Gerät ist das **nicht geprüft**.
- **Entfernen** lässt keine Lücke: die Einträge dahinter rücken auf, der Kopf bekommt die neuen Offsets, die Datei endet beim
  letzten Eintrag. Es gibt keinen Knopf zum Aufräumen. Ein neuer Eintrag kommt ans Ende.
- **Mehrere auswählen**: eine Zeile gedrückt halten, danach nimmt Antippen weitere dazu oder heraus. Am Computer gehen auch die Kästchen vorn.
- **Verschieben**: die Zeile am Griff auf einen anderen Platz ziehen oder die Platznummer ändern, 501 bis 999. Ist der Platz belegt, tauschen die beiden. Ein Sample von unter 501 braucht einen freien Platz. So kommt auch ein Sample von
  einem Platz unter 501 auf die blaue. Der Ton bleibt, wo er in der Datei liegt: neu sind die Offsets im Kopf und im `esli`-Satz der Platz
  (Byte 0 und 78) und die Importnummer (Byte 20, Platz + 50 wie in den Dateien einer roten, siehe [Sample-Swap](sample-swap.md#werks-plätze-aus-der-datei)).
  Patterns behalten ihre Nummer, die Seite sagt es nach dem Verschieben. Ein Eintrag ohne `esli`-Satz lässt sich nicht verschieben.
- **Als WAV speichern** gibt den Eintrag mit seinem `esli`-Satz heraus, die Einstellungen kommen beim Hinzufügen also zurück. Mehrere Samples kommen als eine Zip-Datei.
- **Speicher halbieren** rechnet ein Sample auf die halbe Länge um und stellt Tune um 12 tiefer (`src/sample-optimize.mjs`).
- Änderungen sind erst vorgemerkt, Rückgängig und Wiederholen gehen Schritt für Schritt. **Speichern** schreibt alles auf einmal.
  Über USB vergleicht die App vorher Größe und Kopf der Datei mit dem eingelesenen Stand: hat die Electribe sie inzwischen geändert (Aufnahme,
  TURN MONO, SAMPLE EDIT), schreibt sie nichts und bittet, neu einzulesen.
- Die Electribe liest `e2sSample.all` nur beim Start. Die Seite sagt es, solange keine Datei offen ist, und im Hinweis nach dem Speichern.
- **Als Datei speichern** holt die ganze Datei der Karte über USB auf den Rechner, mit Audio, als Sicherung oder zum Bearbeiten
  ohne Gerät. Jeder Block kommt mit seinem CRC-32, die Größe wird am Ende nochmal gefragt, und die Bytes müssen sich als Sample-Datei
  lesen lassen. Abbrechen geht zwischen zwei Stücken von 256 KiB. Eine volle Datei (26,8 MB) dauert rund zwei Minuten
  ([Messung](../messungen/2026-10-26-sample-datei-sysex.md#am-gerät-lesegeschwindigkeit)).

## Für die blaue Electribe 2

Mit dem Patch `user-samples-synth.json` (im BLECHTRIBE-Satz der blauen) lädt die blaue dieselbe Datei aus ihrem Ordner
(`KORG/blechtribe/Sample/` mit dem Satz) bei jedem Start als Oszillatoren der Gruppe `[User]`
([Messung](../messungen/2026-11-12-blau-sample-import.md)). Die Datei ist für beide dieselbe, und die Seite sieht für beide gleich
aus. Der Lader der blauen nimmt weniger als der der roten: ist eine blaue verbunden (Modellbyte `0x23`), sagt die Seite, was sie nicht lädt.

**Die Nummer ist der Platz:** die App, das BLECH-Menü und die Seite OSC TYPE der blauen zeigen dieselbe Nummer wie auf der roten, 501 bis 999
(`script_menu.s` `menu_us_pick`, `user_samples.py` `page_number`). In der Firmware ist Platz 500 + n der Oszillator `[User]` n. Ein Pattern spielt also dasselbe Sample, solange es auf seinem Platz liegt. Ein leerer Platz hat keinen Namen und
ist still, der OSC-Regler und die Gruppenwahl gehen an ihm vorbei. Quelle: Messung (Emulator), `tools/emu/user_samples_cases.py`
`case_fixed`, `case_knob`.

- Stereo mittelt der Lader der blauen beim Start zu mono. **Speicher halbieren** gibt es mit einer verbundenen blauen nicht; eine schon
  hinzugefügte WAV wird dann ohne neu gebaut.
- Die Liste sagt, was die blaue beim nächsten Start nicht lädt (`blueLoad`, derselbe Gang wie der Lader: Plätze aufsteigend):
  Platz unter 501; kein 16 Bit oder anders aufgebaut als `fmt`, `data`, `korg`; kein Platz mehr hinter den Werkswellen; mehr als
  64. Was die blaue nicht lädt, ändert keine andere Nummer; sein Platz gilt am Gerät als belegt und zeigt "not loaded"
  (`case_limit`). Der Grund steht beim Sample und mit der Anzahl über der Liste. Zwei Gründe behebt dort ein Knopf: Samples von unter 501 kommen auf die ersten freien Plätze, ein falsches Format wird aus dem Ton des Samples neu gebaut.
- Eine Zeile über der Liste zeigt, wie viele Samples sie lädt und wie viel Platz in MB frei bleibt. Der Platz ist **geschätzt**: Fensterende
  `0x1365AE0` minus `0xE03E60`, wo die Werkswellen im Emulator enden (5 643 392 Byte). Am Gerät rechnet der Lader ihn aus den
  eigenen Tabellen. Ein Sample braucht seine Werte, 64 Byte Nullen und das auf 32 Byte aufgerundet.
- Samples aus der App spielt die blaue erst nach einem Neustart, wie die rote. Ein Import am Gerät (unten) spielt sofort.

### IMPORT SAMPLE und SAMPLE EDIT am Gerät (blau, ab 1.5)

Die Laufzeit des Patches liegt an `0xC013A000` mit einem festen Sprungvektor, den das BLECH-Menü ruft: `+0` `us_import(Pfad, k)`,
`+4` `us_set(k, Feld, Wert)`, `+8` `us_store(k)`, `+12` die Marke `BLUS`, `+16` `us_info(k)`, `+20` die Adresse des Ordners,
den der Browser von IMPORT SAMPLE zeigt (`0xC013FA00`: 0x80 Bytes Ordner, dahinter 0x80 Bytes Pfad der gewählten Zeile). Fehlt die Marke, zeigt DATA UTILITY
die beiden Seiten nicht. Die Seiten zeigt nur das Profil synth; rot und Hacktribe bauen sich byte-gleich wie vorher.

- **IMPORT SAMPLE** zeigt zuerst "press  [ Enter ]" wie Korgs Seite, ENTER öffnet den Browser, EXIT schließt ihn wieder. Er zeigt die Karte wie Korgs Dateibrowser: beim ersten Mal die Kartenwurzel (`SD:`), oben Upper Folder (nicht in
  der Wurzel), dann die Ordner, dann die `.wav` ohne Endung, jeweils in der Reihenfolge des Ordners. Andere Dateien, versteckte
  Ordner und Namen über 31 Zeichen fehlen. ENTER auf einem Ordner öffnet ihn mit dem Cursor auf Upper Folder, ENTER auf Upper
  Folder geht eine Ebene hoch. Der Ordner bleibt bis zum Ausschalten; lässt er sich nicht mehr öffnen (andere Karte), zeigt der
  Browser die Wurzel. Ein Ordner mit mehr als 95 Zeichen Pfad öffnet nicht. Die Icons sind die Glyphen der Firmware wie in Korgs
  Liste: 7 Upper Folder (Pfeil), 9 Ordner (ein Pixel tiefer als die Datei), 8 Datei (Quelle: Messung, Korgs Liste der roten bei
  `0xC0085BB4` gelesen und im Emulator gezeichnet, `tools/emu/user_samples_cases.py` `import_folders_*`). ENTER auf einer WAV,
  dann wählt das Rad den Platz 501 bis 999; vorgeschlagen ist der erste freie (`501:(new)`). Ein vorhandenes Sample wird ersetzt, sonst kommt ein neues dazu. Die WAV wird wie in der App 16 Bit
  mono (`fmt` darf hinter `LIST` stehen, 24 Bit behält die oberen 16, Stereo gemittelt), der Eintrag kommt mit einem frischen
  `esli`-Satz ans Ende der Datei, der Kopf bekommt den Offset. Eine WAV, die als 16 Bit mono länger als 0x80000 Byte wäre (5,46 s bei 48 kHz), lehnt der Import mit
  "memory full" ab, ohne die Karte anzufassen: mehr spielt eine Stimme der blauen nicht (gemessen im Emulator, `case_voice_max`). Der alte Eintrag bleibt als toter Platz, bis die App die Datei das
  nächste Mal schreibt. Die Datei wird nur mit Lesen/Schreiben geöffnet, nie mit `FA_CREATE_ALWAYS` (das kürzt auf 0); fehlt sie,
  legt der Import Datei und Ordner an. Danach gehen PCM und Tabellen sofort in den DSP und den RAM.
- **Vorhören:** im Browser von IMPORT SAMPLE spielen die Pads die gewählte WAV. Der erste Pad-Druck auf einer WAV lädt sie hinter
  die Samples in den DSP (er selbst spielt noch nichts), danach spielt jeder Pad sie über seinen Part. Der Cursor auf einer anderen
  Zeile, EXIT, ENTER und SHIFT+REC werfen sie weg, die Parts spielen wieder ihre Oszillatoren; die Nummer für ENTER bleibt die hinter
  den Samples. Eine zu lange WAV zeigt "memory full" unter den Zeilen und die Pads bleiben bei ihren Oszillatoren. Die rote hat das
  Vorhören seit PR #833, mit Pad-LEDs; die blaue hat keine (gemessen im Emulator, `case_preview`, `case_preview_menu`).
- **SAMPLE EDIT** hat 10 Seiten: SELECT SAMPLE, START POINT, LOOP START, END POINT, SAMPLE TUNE (-63 bis 63), PLAY LEVEL
  (`+0dB`/`+12dB`), ONE SHOT (OFF/ON), REVERSE (OFF/ON), DECLICK (OFF/ON, Abschnitt "DECLICK auf der blauen"), DELETE SAMPLE
  (Abschnitt "DELETE SAMPLE auf der blauen"). Punkte stehen in Werten (Byte / 2) wie auf der roten. Punkte und TUNE gehen in die
  RAM-Tabellen und wirken ab der nächsten Note; in den `esli`-Satz kommen sie mit EXIT oder beim Wechsel auf ein anderes Sample.
  PLAY LEVEL und REVERSE schreiben den Satz sofort und laden das Sample an seinem Platz neu.
- **REVERSE** ist `esli[54]` Bit 0. Die Punkte bleiben vorwärts gespeichert; der Lader schreibt die PCM umgedreht in den DSP, die
  Punkte spiegelt er nicht: sie zählen auf der umgedrehten PCM. Die rote liest Byte 54 nicht und spielt vorwärts; ihr EXPORT ALL SAMPLE schreibt das Byte als 0 (gemessen
  im Emulator). Byte 76 wäre frei gewesen, die rote schickt es aber bei jeder Note an den DSP, deshalb nicht.
- **ONE SHOT** ist `esli[52]` wie auf der roten. Die blaue behält den gespeicherten LOOP START und setzt nur im DSP-Satz den Loop
  auf das Ende (Flag `0x10000`), OFF gibt den alten Loop zurück. Die Seite schreibt den Satz sofort, der Lader liest das Byte beim
  Start (gemessen im Emulator, `tools/emu/user_samples_cases.py` `edit_menu_one_shot`).
- **TUNE** ist eine Stufe pro Halbton auf dem Pitch-Wort der Stimme (hergeleitet, nicht am Gerät gehört).
- **REVERSE auf der roten** hat ein eigenes Bit (Byte 53 Bit 1, siehe unten). Die rote schreibt die PCM umgedreht in die Datei, die
  blaue spielt so ein Sample also auch rückwärts (ihre Seite REVERSE zeigt OFF). Ein Sample mit REVERSE von der blauen spielt die
  rote vorwärts, dort liegt die PCM vorwärts in der Datei (hergeleitet aus beiden Ladern).
- Die App behält den ganzen `esli`-Satz, also auch REVERSE, PLAY LEVEL und TUNE, wenn sie die Datei neu schreibt
  (`test/sample-file.test.mjs`).

### ONE SHOT in SAMPLE EDIT (rot und Hacktribe, ab 1.5)

SAMPLE EDIT hat hinter PLAY LEVEL eine Seite ONE SHOT, dazu die Seite CATEGORY hinter RENAME, REVERSE und DECLICK hinter ONE SHOT,
also 14 Seiten (ONE SHOT 11/14). Quelle: Messung im
Emulator (`tools/emu/sample_category_cases.py` `case_one_shot`).

- Korgs One-Shot ist kein eigenes Feld, das man setzt: die Firmware nennt ein Sample one-shot, wenn sein LOOP START auf dem END
  POINT steht (Spieltabelle `0xC0362EE8` + Index × 16, Byte 14; Getter `0xC004EA38`). Im `esli` ist es Byte 52, Loop und Ende
  stehen dann gleich (Byte 44 und 48, in Byte, also Frames × 2 bei mono).
- ON stellt LOOP START über Korgs eigene Funktion (`0xC007F630`) auf END POINT, OFF auf START POINT. Den Loop von vorher merkt
  sich die rote nicht, anders als die blaue.
- Wie bei Korgs eigenen Seiten ist das erst eine Vorschau. WRITE gibt Kommando `0x25` aus (nicht, solange `0xC0345EC4` belegt
  ist), die dritte Zeile zeigt `saved`. EXIT ohne WRITE holt die alten Werte aus der Sicherung `0xC0345A2C` zurück. Für 1 bis 3 s
  nach WRITE nimmt die Firmware keine Tasten.
- START POINT und LOOP START kommen nie über END POINT. Stehen alle drei auf 0, geht zuerst nur END POINT wieder hoch. Das
  automatische Speichern des Sample-Swaps lässt die PCM auch dann ganz: nach WRITE und einem Neustart reicht END POINT wieder bis
  zum Sampleende (gemessen im Emulator, Hacktribe, 2026-12-25; ein Sample mit 76800 Frames).
- Das Gate (Note hält, solange das Pad gedrückt ist) folgt der Änderung erst, wenn SAMPLE EDIT verlassen ist. Innerhalb von SAMPLE
  EDIT verhält sich Korgs eigener LOOP START genauso.
- Oszillatoren und leere Plätze zeigen `---`. Auf die Karte kommt ONE SHOT wie die Punkte mit WRITE (gemeinsamer Schreibweg des Sample-Swaps).

### TURN MONO in SAMPLE EDIT (rot und Hacktribe, ab 1.5)

Ein Stereo-Sample hat hinter DECLICK eine Seite TURN MONO (Zähler 14/15, DELETE 15/15), ein Mono-Sample hat sie
nicht. Quelle: Messung im Emulator (`tools/emu/sample_category_cases.py` `case_turn_mono`, rot und Hacktribe).

- Der Wert zeigt `Stereo` oder `Mono` (Korgs eigene Texte `0xC00A733C` und `0xC00A7337`). ENTER oder WRITE fragt mit Korgs
  `Are You Sure ?` (`0xC00A5A8B`), ein zweites ENTER oder WRITE wandelt um, EXIT nimmt die Frage zurück.
- Die Wandlung läuft im DSP-Speicher: Blöcke bis `0x10000` Byte lesen (`0xC004EDDC`), je Frame (L + R) / 2 abgerundet, ohne
  Clipping, in die erste Hälfte des Samples zurückschreiben (`0xC004EF28`). Puffer ist Korgs Arbeitspuffer (`0xC00369F0`, frei
  mit `0xC0036A08`). 20000 Frames: 0 von 20000 weichen von (L + R) / 2 ab.
- Danach Metadaten (`0xC036AD88` + Zeile × `0x45C`): Byte 4 halbe Länge, Byte 9 = 0 (mono). Die Spieltabelle (`0xC0362EE8` +
  Zeile × 16) bekommt Start, Loop und Ende in Byte halbiert, die Punkte bleiben auf demselben Frame.
- Liegt das Sample als letztes im DSP-Speicher (Ende = Zeiger `0xC00F9C80`), rückt der Zeiger um die halbe Länge zurück, so wie
  DELETE ihn zurücksetzt. Sonst bleibt die zweite Hälfte bis zum nächsten Start ungenutzt.
- Danach wird der Schnappschuss neu genommen (`0xC0039514`), sonst holte EXIT ohne WRITE die alten Stereo-Werte zurück. Mono
  bleibt also auch ohne WRITE. Der Seitenring zählt danach wieder 14.
- Solange der Sequencer läuft (`0xC06BC318` ungleich 0), wandelt ENTER nicht und die Seite zeigt `stop PLAY`. Solange
  `0xC0345EC4` belegt ist, auch nicht.
- Die Bestätigung ist das WRITE der Seite: danach schreibt das automatische Speichern des Sample-Swaps das Sample auf die Karte, ein Mono-WAV mit
  halber Datenlänge und der ganzen PCM, START steht im Satz wie im DSP, Loop und Ende zählen ab START (gemessen im Emulator,
  `samplecat:turn_mono_saved_mono`). Mit EXIT beim Einschalten ist der Swap aus, dann schreibt nur Korgs EXPORT ALL SAMPLE; der
  schneidet jedes Sample auf START POINT bis END POINT zu, START steht im Satz dann auf 0.
- Grenze: eine Stimme, die das Sample gerade spielt (Pad in SAMPLE EDIT gedrückt), wird nicht vorher beendet. Sie kann für die
  Dauer der Wandlung Fremdes spielen. Nur im Emulator geprüft, am Gerät offen (`docs/geraetetests/offene-geraetetests.md` 3.3).
- Die blaue braucht die Seite nicht: ihr IMPORT SAMPLE und die App (`src/sample-file.mjs` `entryFromWav` mit `blue`) schreiben
  mono, und Stereo-Daten in der Datei mittelt ihr Lader beim Start. Im DSP liegt dort jedes Sample schon mono.

### DECLICK in SAMPLE EDIT (rot und Hacktribe, ab 1.5)

SAMPLE EDIT hat hinter REVERSE eine Seite DECLICK (13/14 mono, 13/15 stereo), Wert OFF oder ON. Mit ON spielt das Sample von
START POINT, LOOP START und END POINT, die zur nächsten ruhigen Stelle verschoben sind. Nichts am Sample wird geändert. Quelle:
Messung im Emulator (`tools/emu/sample_category_cases.py` `case_declick`, rot und Hacktribe).

- Gespeichert wird ein Bit: Bit 0 von Byte 15 der Spieltabelle (`0xC0362EE8` + Zeile × 16), im `esli` Byte 53. Korg kopiert das
  Byte durch (Import `0xC004EDF0`, Export `0xC004EBD4`, Sicherung von SAMPLE EDIT `+0x35` bei `0xC004EFF4`), Werksdaten haben
  0. Korgs Parser der Sample-Datei (`0xC0035B10`) überträgt aus dem `esli` nur Byte 52 in den Kopf für den Import; Byte 53
  (DECLICK und REVERSE) setzt der Haken des Sample-Swaps bei `0xC003621C` (`ss_parse`, Kopf `+0x35`). Die Aufnahme (`0xC004F128`) schreibt es nicht. Die Seite wirkt wie ONE SHOT: WRITE gibt `0x25` aus (`saved`), EXIT ohne WRITE
  holt den alten Wert zurück. Dazu setzt die Seite bei jeder Änderung Korgs Byte `0xC0345A20` ("geändert"). Korgs EXIT auf den
  eigenen SAMPLE-EDIT-Seiten ruft `0xC0039420`, das bei gesetztem Byte aus der Sicherung zurückholt (`0xC004EFF4`); EXIT auf den
  BLECH-Seiten (CATEGORY, ONE SHOT, DECLICK, TURN MONO) ruft es jetzt genauso, vorher sprang es nur auf Bildschirm 37 und ließ
  ungeschriebene Änderungen stehen. CATEGORY bleibt dabei ohne WRITE bis zum nächsten Start im RAM stehen, die Karte behält die
  alte Kategorie; WRITE auf CATEGORY gibt wie die anderen Seiten `0x25` aus und schreibt das Sample samt Kategorie auf die Karte, dazu
  schreibt das automatische Speichern des Sample-Swaps das Sample in `e2sSample.all`. `0xC0039420` gibt außerdem Part 1 seinen
  eigenen Oszillator zurück, über den SAMPLE EDIT das Sample abspielt. Auf die Karte kommt es mit WRITE; EXPORT ALL SAMPLE ist
  gesperrt, solange der Swap an ist.
- Ruhige Stelle: im Fenster von 128 Frames vor und hinter dem Punkt der nächste Frame, an dem alle Kanäle die Null kreuzen (Wert
  0 oder Vorzeichenwechsel zum Frame davor). Haben links und rechts dort keinen gemeinsamen Nulldurchgang, der Frame mit dem
  kleinsten |L| + |R|, bei Gleichstand der nähere. Keine Blende, auch bei Stereo nicht.
- START bleibt zwischen Samplebeginn und END, END zwischen neuem START und Samplende, LOOP zwischen beiden. Steht LOOP auf START
  oder END (Korgs One-Shot), folgt er dem verschobenen Punkt, damit ONE SHOT bleibt.
- Die verschobenen Punkte rechnet der UI-Takt (`declick_frame` im Frame-Haken, bis 256 Zeilen je Frame, ein Sample je Frame) über
  Korgs DSP-Lesen (`0xC004EDDC`, mit Sperre wie das Schreiben der Note) in einen eigenen Puffer, nicht in Korgs Arbeitspuffer. Sie
  stehen in einer Tabelle für 64 Samples in der Laufzeitreserve `0xC018E9D0` (3104 Byte, nur Sampler-Builds). Ein Eintrag gilt,
  solange Start, Loop, Ende und PCM-Länge noch passen. Wer einen Punkt auf Korgs Seiten verschiebt, TURN MONO oder ein anderes
  Sample in den Platz lädt, hört bis zur neuen Rechnung die gespeicherten Punkte. REVERSE löscht den Eintrag des Samples, die
  nächste Rechnung nimmt die umgedrehte PCM.
- Gespielt wird über einen Haken im Stimmenstart (`0xC0099A40`, Stelle `0xC0099BC8`): Start, Loop und Ende aus der Spieltabelle
  werden für diese Note durch die verschobenen ersetzt. Korgs Seiten zeigen und exportieren weiter die gespeicherten Punkte, OFF
  spielt sie wieder. Slices (Modus 1 und 2) verschiebt DECLICK nicht.
- Grenze: mehr als 64 Samples mit ON spielen ab dem 65. die gespeicherten Punkte. Oszillatoren und leere Plätze zeigen `---`.
- Nur im Emulator geprüft, am Gerät offen (`docs/geraetetests/offene-geraetetests.md` 3.4).

### DECLICK auf der blauen (ab 1.5)

Dieselbe Regel wie auf der roten, in der Laufzeit des Patches `user-samples` (`tools/patch/user_samples.py`). Die blaue hat
nur Mono im DSP, also zählt der eine Kanal. Quelle: Messung im Emulator (`tools/emu/user_samples_cases.py` `case_declick`, mit
dem DSP-Modell; die Punkte gegen eine Rechnung in Python aus der PCM im DSP).

- Gespeichert wird `esli[53]` Bit 0 wie auf der roten, im RAM das Byte `+0x30` des Satzes je geladenem Sample (`0xC013E000`, 64 × 64 Byte;
  welcher Satz zu einer Nummer gehört, steht in `MAP`, `0xC0130400` + n). Die Seite DECLICK ist Seite 9 von SAMPLE EDIT und schreibt den Satz sofort, wie ONE SHOT (`us_set` Feld 7).
- Die verschobenen Punkte kommen nur in den SMPR-Satz, den die Stimme spielt (`smpr_put`); der Satz je Sample, die Anzeige und
  die Datei behalten die eingestellten. Gerechnet wird beim Laden (nach dem Schreiben der PCM, über Korgs DSP-Lesen am Port des
  Laders, `0xC00103B8`), bei jeder Änderung eines Punkts und beim Umschalten (zur Laufzeit unter Korgs Sperre, `0xC000FAB4`,
  dem Gegenstück der roten `0xC00141F8`). REVERSE und PLAY LEVEL laden das Sample neu, die Punkte werden dann auf den neuen
  Werten gerechnet. Fenster im RAM: `0xC013FB00`, 0x300 Bytes.
- Ohne Nulldurchgang im Fenster der Frame mit dem kleinsten |Wert|, bei Gleichstand der nähere (gemessen mit einer Welle, die nie
  die Null kreuzt).
- Keine Grenze bei 64 wie auf der roten: jedes `[User]`-Sample hat seinen Satz.
- Nur im Emulator geprüft, am Gerät offen (`docs/geraetetests/offene-geraetetests.md` 3.1, Schritt 7).

### DELETE SAMPLE auf der blauen (ab 1.5)

Die letzte Seite von SAMPLE EDIT (10/10) leert den Platz des Samples, das SELECT SAMPLE gewählt hat. Alle anderen Samples behalten ihre Nummer. In `e2sSample.all` wird es
nur als gelöscht markiert: sein Offset im Kopf wird 0, ein einziger Schreibvorgang von 4 Byte. Die Bytes des Eintrags bleiben als
toter Platz in der Datei, bis die App sie das nächste Mal schreibt; die App packt die Einträge dabei zusammen (`src/sample-file.mjs`
`planChange`), wie schon beim Platz, den IMPORT SAMPLE beim Ersetzen hinterlässt. Quelle: Messung (Emulator),
`tools/emu/user_samples_cases.py` `case_delete`, `case_delete_cut`, `case_delete_menu`, `case_delete_pattern`.

- Bedienung wie Korgs DELETE SAMPLE der roten: die Seite zeigt den Platz und den Namen (`501:KICK`), ENTER oder WRITE fragt mit Korgs eigenem
  `Are You Sure ?` (über Korgs Zeigerwort `0xC0058774`, mit `lang-de` steht dort "Ganz sicher?"), ein zweites ENTER oder WRITE löscht, EXIT oder das Rad nimmt
  die Frage zurück. Danach steht "deleted" da und die Seite zeigt das nächste Sample; war es das einzige, geht es zurück auf die Seite SAMPLE EDIT von DATA UTILITY.
- In der Datei: nur das Wort des Samples im Kopf ändert sich (auf 0), alles andere bleibt Byte für Byte. Der Lader überspringt einen
  Kopfeintrag 0 wie einen leeren Platz.
- Im RAM wird der Oszillatorsatz der Nummer sofort leer: ohne Name, mit Korgs stiller Welle 0. Welle 0 gibt im Emulator mit Korgs
  DSP-Programm keinen Ton, auch nach einer klingenden Note (gemessen); eine Wellennummer, die es nicht gibt (`0xFFFF`), bringt den
  DSP zum Absturz (gemessen). Die Werte des gelöschten Samples bleiben bis zum Neustart im DSP. Weitere Löschungen, IMPORT SAMPLE und SAMPLE EDIT gehen ohne Neustart. Nach jedem einzelnen Löschen eines von drei
  Samples und nach dem Löschen aller drei gemessen: die Liste nach einem Neustart ist dieselbe.
- Pattern speichern die Oszillatornummer. Ein Pattern auf dem gelöschten Sample ist still, bis auf der Nummer wieder ein Sample
  liegt; jedes andere spielt dasselbe Sample wie vor dem Löschen, auch nach einem Neustart. Das gilt genauso, wenn die App ein
  Sample entfernt. Pattern werden nicht umgeschrieben (das wären Schreibvorgänge in den Flash).
- Abgelehnt, ohne die Karte anzufassen: eine Aufnahme, die noch nicht in der Datei ist, eine laufende Aufnahme, und ein Kopf, der
  nicht dorthin zeigt, wo der Lader das Sample gefunden hat ("bad sample file"). Lässt sich die Datei nicht schreiben, steht
  "card error" da und die Liste bleibt.
- Eine Tauschdatei `e2sSample.del` aus einer älteren 1.5-Testfirmware macht der Lader beim Start weiter fertig (`del_recover`), neue
  legt DELETE nicht mehr an.
- Nur im Emulator geprüft, am Gerät offen (`docs/geraetetests/offene-geraetetests.md` 3.1, Schritte 10 bis 13).

### REVERSE in SAMPLE EDIT (rot und Hacktribe, ab 1.5)

SAMPLE EDIT hat hinter ONE SHOT eine Seite REVERSE (12/14 mono, 12/15 stereo), Wert OFF oder ON. ON dreht die PCM des Samples im
DSP-Speicher um, OFF dreht sie zurück. Quelle: Messung im Emulator (`tools/emu/sample_category_cases.py` `case_reverse`, rot und
Hacktribe).

- Gespeichert wird Bit 1 von Byte 15 der Spieltabelle (`0xC0362EE8` + Zeile × 16), im `esli` Byte 53, dasselbe Byte wie DECLICK
  (Bit 0). Das Bit heißt: die PCM liegt umgedreht. Korgs Lader liest die PCM so, wie sie in der Datei steht, ein Neustart spielt
  also weiter rückwärts, ohne eigenen Code im Lader.
- Die Umkehr läuft wie TURN MONO im DSP-Speicher über Korgs Lesen (`0xC004EDDC`) und Schreiben (`0xC004EF28`) mit Korgs
  Arbeitspuffer (`0xC00369F0`), in Blöcken bis `0x10000` Byte: je ein Block vom Anfang und vom Ende werden gelesen, frameweise
  umgedreht und vertauscht zurückgeschrieben, der Rest in der Mitte in einem Stück. Ein Stereo-Frame behält L vor R. OFF ergibt
  die PCM Bit für Bit wie vorher (70001 Frames mono, 40001 Frames stereo).
- Die Punkte bleiben stehen und zählen auf der umgedrehten PCM, wie auf der blauen. Wer genau den alten Abschnitt rückwärts hören
  will, stellt die Punkte danach neu.
- Die Seite wirkt sofort, auch ohne WRITE: Korgs Sicherung von SAMPLE EDIT (`0xC0345A2C`, Byte 15 bei `0xC0345A61`) bekommt das
  neue Bit mit, sonst holte EXIT ohne WRITE das alte Bit zur umgedrehten PCM zurück. Auf die Karte kommt es mit WRITE auf
  REVERSE: die umgedrehte PCM und das Bit; EXIT ohne WRITE lässt die Karte wie sie war, nach dem Neustart ist das Sample wieder
  vorwärts (gemessen im Emulator, `samplecat:reverse_saved_pcm_and_bit`, `samplecat:reverse_not_saved_without_write`).
- Solange `0xC0345EC4` belegt ist, dreht die Seite nicht. Oszillatoren und leere Plätze zeigen `---`.
- Grenze wie bei TURN MONO: eine Stimme, die das Sample gerade spielt, wird nicht vorher beendet. Nur im Emulator geprüft, am Gerät
  offen (`docs/geraetetests/offene-geraetetests.md` 3.5).

## Der Plan einer Änderung

`planChange` gibt zurück, was die Datei ändert, so wenig wie nötig: den neuen Kopf, die Einträge, die bleiben und wohin sie
rücken (aufsteigend, jeder nur nach unten, also liest ein einfaches Kopieren nie schon überschriebene Bytes), und die neuen Einträge
am Ende. Übertragen werden müssen nur der Kopf und die neuen Samples, das Verschieben macht der Besitzer der Datei. Aus dem
Kartenleser läuft der Plan im Speicher (`applyPlan`).

## Der Weg übers Kabel (SysEx)

**gemessen im Emulator** ([Messung](../messungen/2026-10-26-sample-datei-sysex.md)), am Gerät **nicht** gemessen. Die Seite erreicht
die Datei über BLECHs [SysEx](../glossary.md#sysex)-Befehle (`tools/patch/blech_sysex.py`). `0x65` FILE READ und `0x66` FILE BEGIN
erreichen `SYSTEM.VSB` und `ORIGINAL.BIN` im Ordner der Firmware (Bit 31 des Offsets wählt), `0x67` PLUGIN BEGIN eine
Plugin-Datei, mit Offset plus Länge bis `0x200100`. Für die Sample-Datei gelten diese Erweiterungen:

| Befehl | Was er tut |
|---|---|
| Bit 30 im Offset von FILE READ und FILE BEGIN | `KORG/<Ordner>/Sample/e2sSample.all`; mit Bit 31 dazu die Tauschdatei `e2sSample.tmp` daneben. Der Ordner ist der, den das Update nimmt (die eigene Funktion der Firmware), Offset plus Länge bis 256 MiB |
| Bit 29 im Offset von FILE READ und FILE BEGIN | nur zusammen mit Bit 30: `e2sFx.all`. Allein, mit Bit 31 oder mit beiden nennt es keine Datei: Status 3 |
| `0x71` FILE COPY, Antwort `0x79` | Quelle, Ziel (je Selektor und Offset, die zwei Sample-Dateien, nicht dieselbe) und Länge 1 bis 256 KiB: kopiert auf der Karte in Stücken von 16 KiB, beide Dateien offen. Antwort: Status, kopierte Bytes, CRC-32 davon. Ist die Quelle kürzer als verlangt, wird abgelehnt, bevor das Ziel angelegt wird |
| `0x72` FILE DELETE, Antwort `0x7A` | löscht eine der beiden Sample-Dateien mit `f_unlink` der Firmware. SYSTEM.VSB, ORIGINAL.BIN und Plugins sind abgelehnt |
| `0x73` FILE CRC, Antwort `0x7B` | liest bis 256 KiB einer Sample-Datei von der Karte und schickt nur Status, Offset, Länge und CRC-32 |

Ein Block bei Offset 0 schneidet `e2sSample.all` nicht ab (er schreibt den Kopf an Ort und Stelle, `FA_OPEN_ALWAYS`), bei der Tauschdatei
macht er sie neu. INFO meldet Bit 7 der Flags, wenn die Befehle da sind, und Bit 8, wenn FILE READ das Bit 29 kennt (die blaue Electribe 2 meldet Bit 8 nicht). Auf der blauen Electribe 2 fehlt `f_unlink` im Abbild, dort
macht DELETE die Datei neu und schließt sie, sie bleibt also leer (Größe 0, die die Seite wie eine fehlende liest); der Tausch unten
läuft so auch auf der blauen, nur bleibt eine leere `e2sSample.tmp` liegen. Der Code liegt in einem zweiten Abschnitt bei `0xC017B950` (1116 Byte), weil der
erste bis `0xC0173000` reicht, wo der Puffer der Sync Group anfängt.

### Warum die Datei über eine Tauschdatei kleiner wird

Das FatFs in der Firmware hat kein `f_truncate` und kein `f_rename` (**offline** gelesen: `f_getfree` `0xC009E85C` steht direkt vor
`f_unlink` `0xC009E9B8`, `follow_path` `0xC009CF2C` wird nur von `f_open`, `f_opendir`, `f_stat`, `f_unlink` und `f_mkdir` gerufen). Eine
Datei lässt sich also nicht kürzen und nicht umbenennen. Eigene Eingriffe in die FAT-Kette kommen nicht in Frage: ein Absturz darf Daten
kosten, die Karte darf er nicht beschädigen. Entfernen geht deshalb so, und die Seite macht es von selbst:

1. Kopf und neue Samples der neuen Datei kommen als Tauschdatei auf die Karte; was bleibt, kopiert die Electribe auf der Karte
   (FILE COPY, aneinanderliegende Samples in einem Zug).
2. Die Seite prüft die Tauschdatei: Größe und CRC-32, den das Gerät selbst von der Karte liest (FILE CRC), gegen die Teil-CRCs der
   Antworten (`src/crc-combine.mjs`).
3. Erst dann wird die alte Datei gelöscht, die Tauschdatei zurückkopiert, wieder geprüft und die Tauschdatei gelöscht.

Bis zum Löschen der alten Datei ist an ihr nichts verändert, ein Fehler davor löscht nur die Tauschdatei. Bricht es danach ab (Kabel
gezogen, Strom aus), liegt die fertige Tauschdatei auf der Karte; beim nächsten Lesen über USB bietet die Seite an, sie fertigzustellen,
oder sie zu löschen, wenn ihr Kopf nicht zu ihrer Größe passt. Fehlt `e2sSample.all` dazwischen, lädt die Electribe beim Start keine
Samples, die Karte ist heil. Eine Wiederherstellung beim Einschalten, ohne die App, gibt es **nicht**.

Nur Hinzufügen braucht das nicht: die neuen Samples kommen hinter die alten, der Kopf zuletzt, ein Abbruch dazwischen lässt Samples
zurück, die niemand listet, nie einen Kopf ohne seine Samples.

### Wie die Seite listet

Sie liest den Kopf und von jedem Sample die ersten 44 Byte und den Namen im Satz hinter dem Audio, nicht das Audio. Ein Eintrag mit
anderem Aufbau als fmt, data, korg steht mit seiner Länge aus dem RIFF-Kopf und dem Vermerk `Aufbau nicht erkannt` da und lässt sich
entfernen. Fehlt die Datei, ist die Liste leer, und ein erstes Sample legt sie an.

Mehr zu Speicher, Schreibwegen, Dateibesitz und Journal der Sample-Datei auf der Karte: [sample-speicher.md](sample-speicher.md).
