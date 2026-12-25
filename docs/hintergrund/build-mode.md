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
   sie durch und EXIT führt zurück. STEPS sagt, wie viele Steps aufgenommen werden (1 bis 64, am Anfang 4).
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

Der Arbeitsbereich ist kein Pattern des Speichers: CHAIN TO und Program Change über MIDI wechseln ihn nicht.

## Aufbau

- **Oberfläche:** `script_build.s` und `script_build_take.s` in der Laufzeit. Die Tasten nimmt `build_input` an, alles andere tut
  `build_frame`, einmal je Bild.
- **Sample-Speicher:** Nur der Schritt des [Sample-Swap](sample-swap.md) fasst ihn an. Die Oberfläche schreibt dafür einen Auftrag
  in den Block bei `0xC018FCD0`, `build_orders.py` führt ihn aus: lesen, einsetzen, löschen, speichern, entladen, Speicher leihen
  und zurückgeben, freien Platz suchen.
- **Zwischenschritte:** `0xC27A0000..0xC3FFD000`, ein Teil des oberen Caches, den der Swap für die Zeit in Build Mode abgibt. Dort
  liegen das vorige Pattern, je Schritt ein Pattern und ein Ergebnis und eine Tabelle dazu. Die Karte bekommt nur das Sample, das
  man speichert.
- **Anhören:** `bld_hear` nimmt Korgs Weg aus SAMPLE EDIT, wie das Vorhören im [IMPORT SAMPLE](sample-swap.md): `0xC007F2B4` sichert
  das Pattern und legt das Ergebnis auf alle 16 Parts, `0xC007F130` holt das Pattern zurück (gelesen).
- **Korgs Menüs:** Das Pattern-Menü (Bildschirm 3) und das Part-Menü (7) zeigen die Seite, die sich ihr eigenes Objekt gemerkt hat.
  Die Seite in der Nachricht von `0xC0083D28` zählt nicht. Build Mode setzt sie vorher mit `0xC007D3C0` und `0xC007BFD0`
  (gemessen im Emulator, Fall `pages`).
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
