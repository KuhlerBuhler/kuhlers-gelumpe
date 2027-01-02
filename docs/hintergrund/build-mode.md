# Build Mode

Einen Klang Schicht für Schicht bauen: Die rote Electribe nimmt ein kurzes Pattern auf, legt das Ergebnis auf Part 1 eines leeren
Patterns, und darauf kommt die nächste Schicht. Das geschieht in einem Arbeitsbereich neben den 250 Patterns. Englisch:
[build-mode.en.md](build-mode.en.md).

Gebaut für 1.5, für Hacktribe und Korgs rote 2.02. Der Ablauf ist mit einem Modell (`tools/patch/test_script_build.py`) und
im Emulator (`tools/emu/build_mode_cases.py`) geprüft, der Lauf am Gerät ist **offen**.

## Bedienung

1. `BLECH > FEATURES > BUILD MODE` öffnet den Arbeitsbereich mit einem leeren Pattern. Vorher werden die Samples entladen, die
   gerade nicht spielen.
2. Die Seiten wechselt EDIT◄/►: BUILD, STEPS, LOOP START, LOOP FINE, MONO/STEREO, NORMALIZE, CUT SILENCE, FADE OUT, danach
   Korgs Seiten für Pattern und Part, STEP EDIT und PART UTILITY. In den letzten beiden öffnet MENU die Funktionen, EDIT◄/► blättert
   sie durch und EXIT führt zurück. Dahinter liegen SAVE PRESET, LOAD PRESET und PLUGINS; von BUILD aus sind sie mit EDIT◄
   am schnellsten erreicht. STEPS sagt, wie viele Steps aufgenommen werden (1 bis 64, am Anfang 4).
3. WRITE nimmt auf. Fehlen noch Samples des Patterns, steht dort `WORKING...`, bis sie geladen sind; EXIT bricht das ab. Ein Sample,
   das auf der Karte fehlt, hält nichts auf. Geht das Laden zehn Sekunden lang nicht voran, nimmt WRITE nichts auf und meldet
   `SAMPLES NOT LOADED`. Die Aufnahme endet nach den gewählten Steps, wird auf -0,3 dBFS gehoben und ausgeblendet und spielt dann auf Part 1.
   Solange `CONTINUE?` oder die Namensseite steht, spielt jedes Pad das Ergebnis.
4. `CONTINUE?` mit YES öffnet den nächsten Schritt: ein leeres Pattern, in dem Step 1 von Part 1 das Ergebnis spielt. Mit NO
   kommt die Namensseite, WRITE speichert dort ein einziges Sample auf die Karte und beendet Build Mode. EXIT verwirft die Aufnahme.
5. Auf der Seite BUILD geht das Drehrad durch die Schritte. MENU blinkt, bis es den Klang des gezeigten Schritts lädt.
6. Wer einen früheren Schritt ändert, sieht danach `RESAMPLE NEEDED`, und WRITE blinkt. Erst WRITE nimmt ihn und die Schritte danach
   neu auf.
7. EXIT auf der Seite BUILD fragt `LEAVE BUILD`. Danach ist das vorige Pattern wieder da.

Höchstens 16 Schritte. Reicht der Speicher nicht, fragt `CLEAR HISTORY`: Das letzte Ergebnis bleibt, die Schritte davor
verschwinden. `TOO LONG` heißt, dass die Aufnahme auch dann nicht passt.

Klappt eine Aufnahme nicht, steht dort `RECORDING FAILED` mit einer Zahl. Das Pattern und alle Schritte bleiben, WRITE versucht es
noch einmal. Die Zahl sagt, welcher Auftrag stecken blieb (`WHY` in `tools/patch/build_mode.py`).

- **SHIFT + Pad 13** (COPY PART) kopiert ein Pad mit Klang und Schritten auf ein anderes, wie außerhalb von Build Mode: MENU, unter
  "Select Pattern" die Quelle wählen, MENU, das Pad der Quelle drücken, dann das Pad des Ziels. Zuerst steht dort `BUILD MODE`, der
  offene Schritt; das Drehrad führt zu allen 250 Patterns. Gleich hinter `BUILD MODE` liegt das Pattern, aus dem Build Mode geöffnet
  wurde, mit den Änderungen, die darin noch nicht gespeichert sind.
- **SAVE PRESET** speichert das Pattern des offenen Schritts und die Aufnahme-Einstellungen unter einem Namen auf die Karte. MENU öffnet
  den Namen, WRITE speichert. Gibt es den Namen schon, fragt `REPLACE PRESET`. Pads, die das Ergebnis des vorigen Schritts spielen,
  sind im Preset leer, denn dieses Sample gibt es nur in Build Mode.
- **LOAD PRESET** zeigt die gespeicherten Presets, das Drehrad wählt, MENU lädt. Das Preset ersetzt das ganze Pattern, auch Part 1. Wurde am
  Pattern etwas geändert, fragt das Gerät vorher. Das Ergebnis des vorigen Schritts bleibt geladen: Es ist der letzte Eintrag am
  OSC-Regler, meist Sample 999.
- **PLUGINS** zeigt die Plugins, die im BLECH-Menü unter GAMES und TOOLS stehen, zum Beispiel Spettro mit dem Spektrum des gewählten Pads. Das
  Drehrad wählt, MENU öffnet, EXIT führt zu Build Mode zurück. Solange ein Plugin offen ist, spielen Pads, Regler, PLAY und STOP wie
  gewohnt. WRITE, MENU und das Drehrad bekommt nur das Plugin: Sie speichern kein Pattern und wechseln keines.

Presets liegen als Pattern-Dateien in `KORG/blechtribe/Build`. Build Mode zeigt bis zu 48.

Der Arbeitsbereich ist kein Pattern des Speichers: CHAIN TO und Program Change über MIDI wechseln ihn nicht.

## Aufbau

- **Oberfläche:** `script_build.s`, `script_build_take.s` und `script_build_preset.s` in der Laufzeit. Die Tasten nimmt `build_input` an, alles andere tut
  `build_frame`, einmal je Bild.
- **Sample-Speicher:** Nur der Schritt des [Sample-Swap](sample-swap.md) fasst ihn an. Die Oberfläche schreibt dafür einen Auftrag
  in den Block bei `0xC01F2F00`, `build_orders.py` führt ihn aus: lesen, einsetzen, löschen, speichern, entladen, Speicher leihen
  und zurückgeben, freien Platz suchen.
- **Zwischenschritte:** `0xC27A0000..0xC3FFD000`, ein Teil des oberen Caches, den der Swap für die Zeit in Build Mode abgibt. Dort
  liegen das vorige Pattern, je Schritt ein Pattern und ein Ergebnis und eine Tabelle dazu. Die Karte bekommt nur das Sample, das
  man speichert.
- **Anhören:** `bld_hear` nimmt Korgs Weg aus SAMPLE EDIT, wie das Vorhören im [IMPORT SAMPLE](sample-swap.md): `0xC007F2B4` sichert
  das Pattern und legt das Ergebnis auf alle 16 Parts, `0xC007F130` holt das Pattern zurück (gelesen).
- **Leeres Pattern:** Korgs Vorlage bei `0xC00CFF58` hat auf Part 9 einen Beat (gemessen: beide roten Firmwares). `bld_blank_pattern`
  schaltet alle Schritte aus.
- **Presets:** eine Datei wie bei EXPORT PATTERN, 0x100 Byte Kopf und das Pattern. Ab 0x24 im Kopf stehen `BLD1` und die
  Aufnahme-Einstellungen. Geladen wird erst, wenn die ganze Datei gelesen und geprüft ist.
- **Korgs Menüs:** Das Pattern-Menü (Bildschirm 3) und das Part-Menü (7) zeigen die Seite, die sich ihr eigenes Objekt gemerkt hat.
  Die Seite in der Nachricht von `0xC0083D28` zählt nicht. Build Mode setzt sie vorher mit `0xC007D3C0` und `0xC007BFD0`
  (gemessen im Emulator, Fall `pages`).
- **Name im Hauptbild:** Das Hauptbild zeigt eine eigene Kopie von Nummer und Name des Patterns; Neuzeichnen (`UI_REDRAW_AT`) frischt
  sie nicht auf. Sie wird neu gelesen, wenn der Player (`0xC002FAFC`) seinen Beobachtern über `0xC0070688` die Nachricht `0x7FFE` schickt,
  wie bei STOP. `bld_name_changed` macht das nach jedem geladenen Pattern. Quelle: Messung im Emulator.
- **Externe Clock:** Build Mode misst in der Aufnahme mit, wann der erste Step kam und wie weit der Sequencer ist. Danach richten sich
  Anfang und Ende des Samples.
- Der Patch braucht `sample-swap` und `pattern-switch`.

## Das Ende einer Aufnahme

Die Adresse, an der der DSP eine Aufnahme anhält, steht im DSP-Wort `0xFF903208`
([Aufnahme im DSP](../messungen/2026-11-17-native-aufnahme.md)).

- **Gemessen im Emulator** (Korgs DSP-Code ausgeführt, Hacktribe und Korgs rote 2.02): Steht dort Anfang + 19.200 Byte, hält die Aufnahme bei
  genau 19.200 Byte an. Die Aufnahme danach läuft normal, wenn das Wort vorher zurückgesetzt wurde.
- **Gemessen im Emulator:** Beim Start steht dort `0x1C65EBC`, also `[0xC004E238] - 4`. Über mehrere Aufnahmen bleibt das Wort
  stehen, die Firmware setzt es nicht neu.
- **Gelesen:** `0xC0014284` schreibt in den DSP-Speicher, kehrt aber ohne Schreiben zurück, wenn es weniger als 16 Halbwörter
  bekommt. Build Mode liest deshalb 16 Halbwörter, ändert das erste Wort und schreibt alle 16 zurück.

Nach jeder Aufnahme setzt Build Mode Korgs Ende wieder ein, sonst hielte Korgs RESAMPLING später zu früh an.

## Anfang und Metronom

- **Gemessen im Emulator** (Korgs DSP-Code ausgeführt, Hacktribe, 17 Aufnahmen): Hört ein Rechner über USB mit
  ([USB AUDIO](usb.md#usb-audio-ton)), pausiert sein Ton während der Aufnahme. Die Aufnahme unterscheidet sich dann nicht stärker als zwei
  Aufnahmen ohne USB: Bis Frame 823 schwankt der Tonanfang je nach Startzeitpunkt, danach sind alle gleich.
- **Gemessen im Emulator** (beide Firmwares): Der erste Step klingt 54 bis 106 Frames nach dem Start der Aufnahme. Build Mode
  schneidet vorn 48 Frames ab (`TAKE_LEAD`), davor bleiben also höchstens 58 Frames Stille, gut 1 ms.
- **Gemessen im Emulator** (beide Firmwares): Der Klick des Metronoms ist am Ausgang zu hören, die Aufnahme eines stillen Patterns
  bleibt dabei ganz still. Das gilt für die Einstellung On. Bei Rec 0, Rec 1 und Rec 2 klickt es beim Aufnehmen gar nicht, und es
  gibt keinen Vorzähler.

Quelle: Messung (`tools/emu/build_mode_probe.py`, `resample_bf`)

## Weiterbauen

Der neue Schritt spielt das Ergebnis des vorigen auf Part 1, Step 1, mit MIDI-Note 60 (im Pattern steht die Note plus 1, 0 heißt
ohne Note). Bei dieser Note behält eine Aufnahme mit 48 kHz ihre Tonhöhe.

- **Gemessen im Emulator**: Ein Schritt, der nur das Ergebnis des vorigen spielt, nimmt es in gleicher Tonhöhe wieder auf
  (Korrelation 0,997 auf Hacktribe, 0,9996 auf Korg rot), auf Hacktribe ohne Versatz, auf Korg rot 53 Frames später.
- **Hergeleitet** aus dem Anfang der Aufnahme: Jeder Schritt schiebt die älteren Ebenen um 6 bis 58 Frames nach hinten. Bei 16
  Schritten sind das höchstens rund 19 ms.

Quelle: Messung (`tools/emu/build_mode_probe.py`, `layers_bf`)
