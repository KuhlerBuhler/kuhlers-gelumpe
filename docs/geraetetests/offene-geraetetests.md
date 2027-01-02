# Offene Gerätetests

Geräteschritte, die vorbereitet, aber am Gerät noch nicht gelaufen sind. Jeder Abschnitt nennt, was er klären soll,
woher die Erwartung kommt, und die Schritte. Die Messnotizen, aus denen sie stammen, sind in der Git-Geschichte lesbar
(`git show 03c7827adc7b:docs/messungen/<datei>`).

Für alle gilt [Was für alle Tests gilt](README.md#was-für-alle-tests-gilt): Netzteil, vorher sichern, Ergebnis je
Schritt als "ok", "anders" oder "nicht gelaufen". Schritte, die den RAM schreiben (Abschnitt 2), sind eine Änderung am
laufenden Gerät und brauchen vorher eine ausdrückliche Freigabe.

## 1. MFX 2: GATE ARP, laufende Sequenz, MFX HOLD

Die Schritte 1 bis 6 des MFX-2-Tests liefen am 13.10. am Gerät ([blech-datei.md](blech-datei.md), Abschnitt 8). Diese
drei fehlen. Voraussetzung: Firmware mit dem BLECH-Satz, MFX 2 an (BLECH > FEATURES > MFX 2), ein Pattern mit eigenem
Master-Effekt.

1. GATE ARP drücken, einmal aus Master FX, einmal aus MFX 2, einmal aus Touch Scale. **Erwartet:** nur die
   GATE-ARP-LED leuchtet, TOUCH SCALE und MASTER FX sind dunkel. Ein kurzes Aufblitzen der TOUCH-SCALE-LED beim Druck
   ist ein Befund (der Patch löscht sie im selben Tastenereignis). Bei laufender Sequenz ein Trigger-Pad halten und das
   Touchpad berühren: das Pad wird je Schritt ausgelöst, dazu ein Skalenton, wie bei Gate Arp + Touch Scale der
   Firmware. MFX 2 geht mit GATE ARP aus, der eigene Effekt kommt zurück. Noch einmal GATE ARP: Touch Scale allein
   (TOUCH-SCALE-LED an). SHIFT + TOUCH SCALE: MFX 2 ist an, die Seite MFX TYPE geht auf, VALUE wählt dort MFX 2.
2. Alles aus Schritt 1 und das Umschalten zwischen MASTER FX und TOUCH SCALE bei laufender Sequenz, auf Knackser
   hören. MFX HOLD bei MFX 2 ausprobieren.
3. Wenn etwas hängt: ausschalten, EXIT beim Einschalten halten, Original zurück ([blech-datei.md](blech-datei.md),
   Abschnitt 5).

Im Emulator gemessen: bei GATE ARP unterscheidet sich nur das LED-Byte `0x1b` von der Firmware, die MIDI-Bytes sind
gleich. Ob es knackt, zeigt nur das Gerät.

Quelle: Messung 2026-10-10/mfx-umschalter

## 2. Effekt-Bausteine im DSP (Hörproben)

Alle Schritte setzen einen Effekt-Record im RAM und hören auf einem Part mit Ton. Grundlage sind die gelesenen
DSP-Deskriptoren und der Lader ([Effekt-Katalog](../effekt-katalog.md)). Nach jedem Absturz neu starten, nichts mit
WRITE speichern. Einige dieser Fragen kann ein späterer Sweep schon beantwortet haben (Messung 2026-09-21/stage2-sweep);
das vor dem Test nachsehen.

### 2.1 Lücke in der Insert-Liste ist ein Durchreicher

Hergeleitet: die Nummern `0x0B` bis `0x0E` und `0x17` zeigen im DSP auf denselben Deskriptor wie `0x00` ("[I]
NoFx(Thru)"). Ob der ARM sie annimmt, ist nicht gelesen.

1. Einen Insert-Record im RAM auf `0x0B` setzen, auf einem Part mit Ton hören.

**Erwartet:** klingt wie `0x00`, kein Absturz. Ein Ausfall widerlegt die Herleitung.

### 2.2 Stufe 2: die sechs ungemessenen Bausteine

Gemessen sind 13 von 19 Insert-Bausteinen in Stufe 2. Offen: `0x0F` Distortion, `0x11` Chorus, `0x12` Flanger, `0x13`
Phaser, `0x14` Tremolo, `0x15` Level Mod. Hergeleitet aus dem Lader: Stufe 2 bekommt keinen Platzspeicher, also fallen
`0x11` und `0x12` wahrscheinlich aus.

1. Stufe 1 fest auf Filter `0x0A`.
2. Stufe 2 nacheinander auf `0x0F`, `0x13`, `0x14`, `0x15`, zuletzt `0x11` und `0x12` (die wahrscheinlich hängenden).
3. Je Kette drei Sekunden Rauschen, Pegel aufnehmen.

### 2.3 Decimator mit zweiter Stufe

Gemessen: `0x09 -> 0x0A` und `0x0A -> 0x09` stürzen ab. Der Decimator braucht keinen Platzspeicher, die Ursache ist
offen.

1. `0x09 -> 0x10` und `0x09 -> 0x06` (die beiden Stufe-2-Bausteine, die Korg selbst nutzt).
2. `0x09 -> 0x04` (Punch, im DSP ein Durchreicher).

**Erwartet (Deutung):** läuft Punch nicht, stört die Anwesenheit einer zweiten Stufe, nicht deren Rechnung.

### 2.4 Stufe 1 durchprobieren

Gemessen: `0x15 -> 0x0A` läuft, `0x02 -> 0x10` läuft, `0x15 -> 0x18` hängt, `0x09 -> 0x0A` stürzt ab, `0x16 -> alles`
ist stumm.

1. Stufe 2 fest auf Filter `0x0A`.
2. Stufe 1 nacheinander auf die 19 Bausteine, je drei Sekunden Rauschen, das Gefährliche zuletzt: `0x01` bis `0x08`,
   `0x0F`, `0x10` bis `0x15`, dann `0x16`, `0x18`, `0x09`.

### 2.5 Drei Kompressoren

Hergeleitet: `0x01` mKP2 Comp, `0x02` SR1 Comp und `0x03` Cheap Comp sind drei getrennte Algorithmen mit nicht
vergleichbaren Reglern. Offen ist die Parameterzahl von Cheap Comp (4 oder 6).

1. Ein Loop aus Kick und Hihat.
2. Nacheinander `0x01`, `0x02`, `0x03` mit Vorgaben, Ausgangspegel auf gleiche Lautheit, nach Gehör vergleichen.
3. Bei `0x03` die Regler 5 und 6 (Sens, Output) bewegen.

**Erwartet (Deutung):** reagiert bei Schritt 3 etwas, hat der Baustein 6 Parameter.

### 2.6 `lfo_reset`

Hergeleitet: `lfo_reset` ist im DSP ein Einmal-Auslöser, 1 setzt die Phase auf 0, 2 und 3 lesen Zeiger neben der
Tabelle und verschieben die Phase einmal. Der ARM sendet nur geänderte Parameter.

1. Level Mod `0x15`, Sync an, Note 1/4, ein Part mit gleichmäßigem Ton.
2. `lfo_reset` im RAM nacheinander auf 0, 1, 0, 2, 0, 3 schreiben (jedes Mal zurück auf 0, sonst ist es keine
   Änderung und der ARM sendet nichts).
3. `lfo_speed` verändern.

**Erwartet:** bei 1 springt das Pumpen auf den Beginn, bei 2 und 3 ein einmaliger Sprung auf einen anderen Stand,
danach läuft es durch. Bei Schritt 3 hören, ob das Pumpen aus dem Takt gerät.

### 2.7 Sync-Notenwerte

Hergeleitet: alle LFO-Bausteine teilen eine Tabelle bei DSP `0x97A0`, Index 6 ist 1/4, Index 8 ist 1/16. Offen ist,
ob die Einheit eine ganze Note oder eine Viertel ist (Faktor 4).

1. Tremolo `0x14` oder Level Mod `0x15`, Sync an, Tempo 120.
2. `SyncNote` auf 6, dann auf 8.
3. Tempo mit der Stoppuhr oder per Aufnahme auszählen.

**Erwartet:** bei 6 Viertel (2 Schläge je Sekunde), bei 8 Sechzehntel.

Quelle: Messung 2026-10-14/offene-fragen

## 3. Rote Electribe mit blauer Firmware

Die rote läuft mit Korgs blauer 2.02, um die Firmware der blauen ohne blaues Gerät zu prüfen (Hintergrund:
[Die blaue Electribe](../hintergrund/blau.md)). Getestet werden nur Effekte und Menüs. Im Emulator gemessen
(`red_as_blue_probe.py`), am Gerät nicht gelaufen.

### Go oder No-Go

**Go** nur, wenn alles steht:

- die Sicherungen unten liegen auf dem Rechner, und die Flash-Sicherung hat beide Durchgänge bestanden;
- die blaue Datei trägt das Wort und den Sampler-Kopf und ist vorher mit dem eigenen Flash-Dump durch
  `red_as_blue_probe.py` gelaufen (Ergebnis 0);
- auf der blauen wird nichts gespeichert, was bleiben soll (WRITE, GLOBAL, FACTORY RESET, PCM-Update).

**No-Go** für alles darüber hinaus: die Datei nicht weitergeben (sie enthält Korgs Firmware), kein Knopf im Patcher
daraus, keine Tests, die Patterns auf der blauen speichern müssen.

### Vorher sichern

1. **Ganzer Flash**, solange BLECH läuft:
   `python3 tools/device/blech_flash_dump.py --out ~/electribe-flash-vor-blau.bin` (nur Lesen, außerhalb jedes
   Repositorys). Nur diese Sicherung bringt Patterns und Globals Byte für Byte zurück.
2. **Alle Patterns** als `.e2sallpat`: DATA UTILITY, EXPORT ALL PATTERN, Datei vom Gerät kopieren.
3. **Alle Samples**: `KORG/blechtribe/Sample/e2sSample.all`.
4. **Die ganze Karte**, besonders `KORG/blechtribe/` (Einstellungen, Plugins, `ORIGINAL.BIN`).
5. **Die Dateien für den Rückweg** fertig auf dem Rechner: BLECH auf der eigenen Hacktribe (Prüfsumme der
   `ORIGINAL.BIN` vergleichen), einmal mit Sampler-Kopf und einmal mit blauem Kopf.

### Die blaue Datei bauen

Korgs blaue 2.02, das Wort an `0xC0027114` (Datei `0x27214`) auf `0x059F000C`, dazu der Sampler-Kopf (`0x12 = 0x53`,
`0x2E = 0x24`). `red_as_blue_probe.mark_fix` und `hacktribe_blue_probe.with_head` machen genau das. Vorher mit
`red_as_blue_probe.py` und dem eigenen Flash-Dump im Emulator laufen lassen:

```
node tools/patch/apply.mjs --vsb HACKTRIBE-163d1d8d.VSB --set data/patches/blech.json --out BLECH.VSB
tools/emu/.venv/bin/python tools/emu/red_as_blue_probe.py --blech BLECH.VSB --korg-blue BLAU.VSB --flash FLASH-ROT.bin --shots BILDER/
```

### Hin

1. Netzteil dran. Die blaue Datei als `KORG/blechtribe/System/SYSTEM.VSB`, sonst keine `.VSB` in dem Ordner.
2. DATA UTILITY, SOFTWARE UPDATE, durchlaufen lassen, aus und wieder an.
3. **Erwartet:** Hauptbild der blauen mit "001" und den Pattern-Namen der roten.
4. Testen: Pattern wechseln, spielen, IFX und MFX laden. **Kein WRITE** auf einem Pattern, das bleiben soll (wenn
   nötig auf einem freien Platz), **kein GLOBAL ändern**, **kein FACTORY RESET**, **kein PCM-, USER- oder
   BOOT-Update**.

### Zurück

1. BLECH mit blauem Kopf als `KORG/electribe/System/SYSTEM.VSB`, sonst keine `.VSB` darin.
2. DATA UTILITY, SOFTWARE UPDATE, durchlaufen lassen, aus und wieder an.
3. **Erwartet:** BLECH startet.
4. Patterns zurück: die Datei aus Sicherung 2 nach `KORG/blechtribe/`, DATA UTILITY, IMPORT ALL PATTERN, Datei wählen,
   durchlaufen lassen. Im Emulator stehen danach alle 250 Patterns wie in der Datei.
5. Samples zurück: `e2sSample.all` aus Sicherung 3 nach `KORG/blechtribe/Sample/`, aus und an. BLECH lädt sie beim
   Start.

### Wenn etwas nicht wie erwartet ist

- **"SOFTWARE UPDATE / press ENTER" beim Start der blauen** (Datei ohne das Wort): BLECH mit Sampler-Kopf als
  `KORG/electribe sampler/System/SYSTEM.VSB`, ENTER, durchlaufen lassen, aus und an. Im Emulator gemessen.
- **"Error / Invalid File" auf dem Rückweg:** falscher Kopf. Die blaue nimmt nur den blauen Kopf, der Updater lehnt vor
  dem ersten Schreibbefehl ab, es ist nichts kaputt.
- **Patterns nach dem Import falsch:** Import wiederholen. Globals und alles andere bringt nur die Flash-Sicherung 1
  zurück, und für das Zurückschreiben gibt es im Editor keinen Weg (kein Flash-Schreibbefehl).
- Alles Weitere nach [Rettung](../rettung.md).

### Was der Test klären soll

Ob das DSP-Programm der blauen auf der roten Platine läuft und klingt, wie die Werks-Samples als Oszillatoren klingen
(die blaue nimmt die Werks-Samplebank der roten, ihre 361 PCM-Oszillatoren spielen dann Werks-Samples), ob das
Hintergrundlicht stimmt, und ob die Patterns nach dem Rückweg am Gerät so sind wie im Emulator.

Quelle: Messung 2026-11-08/rot-als-blau

### 3.1 IMPORT SAMPLE und SAMPLE EDIT der blauen auf der roten

Dieselbe Reise wie oben, aber mit BLECHTRIBE der blauen statt Korgs blauer, um IMPORT SAMPLE und SAMPLE EDIT der blauen
ohne blaues Gerät zu prüfen. Am Gerät nicht gelaufen. Jeder Schritt, der schreibt (Datei auf die Karte, SOFTWARE UPDATE),
nur mit OK des Gerätebesitzers.

**Was im Emulator gemessen ist** (BLECHTRIBE blau mit dem Wort, eigener Flash-Dump vom 9.10., `user_samples_cases.py`
Gruppen 0, 6, 7, 8 mit 14 s Start):

- Die blaue startet mit der Werksbank der roten länger: der Lader der `[User]`-Samples läuft erst nach etwa 10 s
  (Emulator), auf der blauen nach etwa 4 s. gemessen
- Die eigenen Samples haben im DSP einen eigenen Bereich (`0x1382000` bis `0x1D00000`): zusammen 103,7 Sekunden mono bei
  48 kHz. Mit der Werksbank der blauen gemessen, mit der der roten hergeleitet (die Grenzen sind fest)
- Laden beim Start, IMPORT SAMPLE (neu, ersetzen, neue Datei mit Ordner, abgelehnte Nummer und fehlende Datei),
  SAMPLE EDIT (Punkte und TUNE live und gespeichert, REVERSE und PLAY LEVEL über einen Neustart) verhalten sich wie auf
  dem blauen Flash. gemessen
- Ob ein Pad dann das `[User]`-Sample spielt, prüft der Fall nur ab einem neuen Pattern (Oszillator SAW); mit Pattern 001
  der roten trifft er einen anderen Oszillator. Am Gerät einen `[User]`-Oszillator im Part von Hand wählen. hergeleitet

**Die Sample-Datei auf der Karte:** die blaue liest und schreibt dieselbe `KORG/blechtribe/Sample/e2sSample.all` wie
BLECH auf der roten. Mit der eigenen großen Datei lädt sie höchstens 64 Samples und 103,7 Sekunden, und ein Import hängt an diese
Datei an (hergeleitet, mit der eigenen Datei nicht gemessen). Deshalb die eigene Datei für den Test wegnehmen:

1. Sicherungen 1 bis 5 aus Abschnitt 3, dazu `KORG/blechtribe/Sample/e2sSample.all` ein zweites Mal extra.
2. Den Ordner `KORG/blechtribe/Sample/` auf der Karte umbenennen (zum Beispiel `Sample-rot`). Ein Import legt dann eine
   neue, kleine Datei an (gemessen).
3. Zwei bis drei kurze WAV (unter 1 s, mono oder stereo, 16 oder 24 Bit) in einen neuen Ordner `KORG/blechtribe/Sample/`,
   eine weitere WAV direkt in die Kartenwurzel.

**Die Testdatei bauen:** BLECHTRIBE der blauen auf Korgs blauer 2.02 (`data/patches/blech-synth.json`), dann das Wort und
der Sampler-Kopf wie oben (`red_as_blue_probe.mark_fix`, `hacktribe_blue_probe.with_head`). Die Datei enthält Korgs
Firmware und wird nicht weitergegeben. Vorher im Emulator mit dem eigenen Flash-Dump starten lassen.

**Schritte am Gerät** (nach "Hin" aus Abschnitt 3, mit dieser Datei):

1. DATA UTILITY bis IMPORT SAMPLE, ENTER: die Liste zeigt die Kartenwurzel, erst die Ordner mit Ordner-Icon, dann die WAV aus
   der Wurzel ohne `.wav`. `KORG`, `blechtribe`, `Sample` je mit ENTER öffnen: oben steht Upper Folder mit Pfeil, darunter die
   WAV aus Schritt 3. ENTER auf Upper Folder geht eine Ebene hoch.
2. Eine wählen, ENTER: `501:(new)`, die erste freie Nummer. ENTER: "imported". Im Part den Oszillator auf `501` stellen, Pad: das
   Sample klingt, ohne Neustart.
3. Noch eine WAV auf `502`, dann eine dritte auf `501` (ersetzt): beide klingen richtig. Die WAV aus der Wurzel auf
   `503`: klingt, der Name stimmt.
4. DATA UTILITY bis SAMPLE EDIT, ENTER: Seite SELECT SAMPLE zeigt `501:` und den Namen. Mit den Seitentasten START POINT,
   LOOP START, END POINT, SAMPLE TUNE ändern, nach jeder Änderung Pad: hörbar ab der nächsten Note.
5. PLAY LEVEL `+12dB`: lauter. REVERSE ON: rückwärts. Wieder OFF: vorwärts.
6. ONE SHOT ON: Pad kurz antippen, das Sample spielt bis zum Ende. Wieder OFF: es endet mit dem Loslassen des Pads.
7. START POINT mitten in die Welle, bis es am Anfang knackt. Seite DECLICK (9/10) ON: das Knacken ist weg oder leiser, START
   POINT zeigt denselben Wert. Wieder OFF: das Knacken ist wieder da.
8. EXIT, aus und wieder an: alle Werte aus 4 bis 7 sind noch da.
9. Ohne Karte starten, dann mit EXIT beim Einschalten: keine `[User]`-Samples, nichts hängt.
10. Vorher die Größe von `KORG/blechtribe/Sample/e2sSample.all` notieren (App, `Sample Manager -> Katalog`, oder Kartenleser).
    SAMPLE EDIT, SELECT SAMPLE auf `502`, Seite DELETE SAMPLE (10/10): zeigt `502:` und den Namen. ENTER: "Are You Sure ?".
    EXIT: die Frage ist weg, nichts gelöscht.
11. Vorher ein Pattern mit Part 1 auf `503` speichern. ENTER, dann WRITE: sofort "deleted" (unter einer Sekunde), die Seite
    zeigt das nächste Sample, `503:` und seinen Namen. Pad auf `501` und `503`: klingen wie vorher. Der OSC-Regler geht von
    `501` direkt auf `503`, `502` kommt nicht mehr vor.
12. Aus und wieder an: dieselben Samples auf denselben Nummern 501 und 503, das Pattern aus Schritt 11 spielt dasselbe Sample. Die Datei ist so groß wie vorher (das Sample ist nur als gelöscht
    markiert). Die Datei in der App öffnen und speichern: jetzt ist sie um die Größe des Samples kleiner, die Electribe lädt
    danach dieselben Samples.
13. Ein Pattern mit Part 1 auf dem letzten `[User]`-Sample speichern, dieses Sample löschen, Neustart: das Pattern lädt, Part 1
    ist still, nichts hängt. IMPORT SAMPLE auf `520`, Neustart: das Sample ist wieder `520`, IMPORT SAMPLE schlägt die
    erste freie Nummer vor.
14. IMPORT SAMPLE, ENTER, in den Ordner mit den WAVs, Cursor auf eine kurze WAV. Einen Pad drücken: noch kein Ton. Nochmal und
    andere Pads: die WAV spielt. Cursor eine Zeile weiter: die Pads spielen wieder ihre eigenen Klänge. EXIT: ebenso.
15. Eine WAV länger als 11 s wählen: ein Pad zeigt "memory full", ENTER und Import zeigen ebenfalls "memory full", die Liste
    bleibt wie sie war.
16. RESAMPLING: SHIFT + REC zeigt "PRESS PLAY", REC und PLAY blinken. EDIT rechts: "Memory" zeigt belegt/ganz in MB, ganz ist
    `9.4`. PLAY: PLAY und REC leuchten, die Aufnahme hört bei 10,8 s von selbst auf. EXIT, dann MENU: Korgs Menü kommt, nicht RESAMPLING.
17. Langes Sample: eine WAV von 10 s mit zehn steigenden Tönen von je 1 s (mono, 48 kHz, 16 Bit) auf einen freien Platz importieren,
    Oszillator darauf stellen, ONE SHOT ON, Pad kurz antippen und mitzählen. Richtig: zehn Töne, ohne Knacken, jeder höher als der
    davor. Endet es im sechsten Ton, zählt die Stimme nur bis 5,46 s. Dann eine Oktave tiefer: zehn Töne von je 2 s. Zuletzt ONE SHOT
    OFF, LOOP START am Anfang, Pad halten: nach dem zehnten Ton beginnt wieder der erste.
18. Voller Speicher: in der App zehn Samples von je 10 s in die Datei legen, aus und an. Zeit bis zum Hauptbildschirm notieren
    (erwartet: rund 18 s länger als ohne Samples). Das erste und das zehnte klingen wie am Rechner.
19. Mit diesem vollen Speicher ein Pattern mit 16 Parts, Insert-Effekten und Master-Effekt mehrere Minuten laufen lassen, dabei
    Effekte und Patterns wechseln. Danach das erste und das zehnte Sample noch einmal: kein Rauschen, kein Knacken, die
    Werksklänge und Effekte klingen wie sonst.

**Zurück:** wie in Abschnitt 3, dann den Test-Ordner `KORG/blechtribe/Sample/` löschen und `Sample-rot` wieder
`Sample` nennen (oder die Datei aus Sicherung 3 zurück). BLECH der roten (auf `ORIGINAL.BIN`, Hacktribe `163d1d8d`)
lädt die eigene Datei beim nächsten Start wie vorher.

Quelle: Messung 2026-11-27 (Emulator, `user_samples_cases.py` mit eigenem Flash-Dump)

### 3.2 ONE SHOT in SAMPLE EDIT der roten

BLECHTRIBE der roten (Hacktribe-Basis `ORIGINAL.BIN`), am Gerät nicht gelaufen. Ändert nur RAM bis zu WRITE, WRITE speichert
das Sample auf die Karte. Trotzdem vorher Patterns und Karte sichern (Abschnitt 3).

1. Ein Sample mit Loop wählen (Werksbank), SAMPLE EDIT, ENTER, mit EDIT rechts bis hinter PLAY LEVEL: Seite
   ONE SHOT, Zähler 11/14, Wert OFF.
2. Rad hoch: ON, WRITE: dritte Zeile `saved`. EXIT bis zum Part, Pad kurz antippen: spielt bis zum Ende.
3. Zurück zu ONE SHOT, Rad runter: OFF, EXIT ohne WRITE: der Wert ist wieder ON.
4. OFF, WRITE, EXIT: das Sample endet mit dem Loslassen des Pads, LOOP START steht auf START POINT.
5. Ein Oszillator (Wave bis 49): ONE SHOT zeigt `---`, das Rad ändert nichts.

Quelle: Messung 2026-11-27 (Emulator, `sample_category_cases.py` `case_one_shot`)

### 3.3 TURN MONO in SAMPLE EDIT der roten

BLECHTRIBE der roten (Hacktribe-Basis `ORIGINAL.BIN`), am Gerät nicht gelaufen. Ändert das Sample im DSP-Speicher, nach EXIT
aus SAMPLE EDIT speichert die Firmware es selbst auf die Karte. Trotzdem vorher Patterns und Karte sichern
(Abschnitt 3).

1. Ein Mono-Sample wählen, SAMPLE EDIT, ENTER, mit EDIT links von SELECT SAMPLE: DELETE 14/14, keine Seite TURN
   MONO.
2. Ein eigenes Stereo-Sample wählen: EDIT links zeigt DELETE 15/15, dann TURN MONO 14/15 mit Wert `Stereo`.
3. PLAY starten, ENTER: `stop PLAY`, nichts ändert sich. PLAY stoppen.
4. ENTER: `Are You Sure ?`, EXIT: wieder `Stereo`.
5. ENTER, ENTER: `Mono`. Pad: klingt wie vorher, nur ohne Stereobild, kein Knacken, Start, Loop und Ende an derselben Stelle.
6. EXIT ohne WRITE, Pad: bleibt mono. SAMPLE EDIT wieder öffnen: DELETE 14/14, keine Seite TURN MONO mehr.
7. Aus und an: das Sample ist mono.
8. Pad in SAMPLE EDIT gedrückt halten und dabei umwandeln: hört man etwas Fremdes?

Quelle: Messung 2026-11-27 (Emulator, `sample_category_cases.py` `case_turn_mono`)

### 3.4 DECLICK in SAMPLE EDIT der roten

BLECHTRIBE der roten (Hacktribe-Basis `ORIGINAL.BIN`), am Gerät nicht gelaufen. Ändert kein Sample, nur ein Bit, WRITE speichert
es auf die Karte. Trotzdem vorher Patterns und Karte sichern (Abschnitt 3).

1. Ein eigenes Sample, das am Anfang oder Ende knackt (START POINT mitten in die Welle), SAMPLE EDIT, ENTER, mit
   EDIT rechts bis hinter REVERSE: DECLICK, Zähler 13/14 (stereo 13/15), Wert OFF.
2. Rad hoch: ON, WRITE: `saved`. EXIT bis zum Part, Pad: das Knacken am Anfang ist weg oder leiser, Länge fast gleich.
3. Zurück zu SAMPLE EDIT: START POINT zeigt denselben Wert wie vorher (der Punkt wird nur beim Spielen verschoben).
4. Ein geloopter Klang mit Knacken am Loop: mit ON knackt der Loop weniger.
5. Ein Stereo-Sample mit ON: klingt sauber, kein Aussetzer, kein Doppelanschlag.
6. OFF, WRITE: das Knacken ist wieder da.
7. ON, EXIT ohne WRITE: wieder OFF.
8. ON, WRITE, aus und an: DECLICK steht weiter auf ON.

Quelle: Messung 2026-11-27 (Emulator, `sample_category_cases.py` `case_declick`)

#### ORIG auf CATEGORY, ONE SHOT und DECLICK

Rote Electribe, zwei eigene Samples A und B mit verschiedener CATEGORY, bei B ist DECLICK mit WRITE auf ON gespeichert.

1. SAMPLE EDIT bei A öffnen, mit SELECT SAMPLE auf B wechseln, dann CATEGORY, ONE SHOT und DECLICK ansehen. **Erwartet:** auf
   jeder Seite steht ORIG.
2. Auf jeder der drei Seiten das Rad um eins drehen und zurück. **Erwartet:** ORIG geht weg und kommt wieder.
3. Dasselbe mit einem Sample, das kein Part des Patterns nutzt (der Sample Swap lädt es nach). **Erwartet:** wie in 1 und 2, auch
   auf START POINT steht ORIG.

Quelle: Emulator 2026-12-24 (`sample_category_cases.py` `case_orig_other_sample`)

### 3.5 REVERSE in SAMPLE EDIT der roten

BLECHTRIBE der roten (Hacktribe-Basis `ORIGINAL.BIN`), am Gerät nicht gelaufen. Dreht das Sample im DSP-Speicher um, nach EXIT
aus SAMPLE EDIT speichert die Firmware es selbst auf die Karte. Trotzdem vorher Patterns und Karte sichern (Abschnitt 3).

1. Ein eigenes Sample mit deutlichem Anschlag, SAMPLE EDIT, ENTER, mit EDIT rechts bis hinter ONE SHOT: REVERSE,
   Zähler 12/14 (stereo 12/15), Wert OFF.
2. Rad hoch: ON. Pad: spielt rückwärts, der Anschlag kommt am Ende. Kein Knacken, kein Aussetzer.
3. Ein Stereo-Sample: rückwärts, links und rechts nicht vertauscht.
4. Rad runter: OFF. Pad: wieder vorwärts, klingt genau wie vorher.
5. ON, EXIT ohne WRITE, Pad: bleibt rückwärts. SAMPLE EDIT wieder öffnen: REVERSE zeigt ON.
6. EXIT, aus und an: spielt rückwärts, REVERSE zeigt ON. OFF, EXIT, aus und an: wieder vorwärts.
7. Ein langes Sample (über 10 s): wie lange zeigt die Seite nichts an, bevor ON steht?
8. Ein Oszillator (Wave bis 49): REVERSE zeigt `---`, das Rad ändert nichts.

Quelle: Messung 2026-11-27 (Emulator, `sample_category_cases.py` `case_reverse`)

### 3.6 Wellenform beim Schneiden auf der roten

BLECHTRIBE der roten (Hacktribe-Basis `ORIGINAL.BIN`), am Gerät offen: am 24.12.2026 ist die rote beim Drehen von START POINT
abgestürzt (Firmware ead3cb43), im Emulator nicht nachgestellt, Ursache offen. Am 25.12.2026 gehen START POINT, END POINT und
LOOP START am Gerät, mit Bildfehlern (Stand vor dem stillstehenden Bild). Vorher Patterns und Karte sichern (Abschnitt 3).

1. Ein eigenes Sample mit mehreren Schlägen, SAMPLE EDIT, mit EDIT rechts bis START POINT: die ganze Wellenform steht sofort da,
   ohne grobe Blöcke, START ist die durchgezogene Linie.
2. START POINT eine Minute lang drehen, auch schnell und mit ENTER und EDIT an einzelnen Stellen: die Welle steht still, nur Linie
   und Zahl laufen mit, ab und zu zoomt das Bild eine Stufe. Nichts flackert, das Gerät bleibt bedienbar. Bleibt es stehen:
   aufschreiben, ob das Display noch reagiert und welches Sample offen war.
3. END POINT weit nach vorn drehen, bis kurz vor START: das Bild zoomt auf den Teil zwischen START und END, die Welle ist immer eine
   durchgehende Linie und springt nach dem Loslassen nicht um. Wieder ans Ende: das ganze Sample.
4. LOOP START POINT: die Linie steht dort, wo die Schleife hörbar beginnt.
5. Ein sehr kurzes, ein sehr langes und ein Stereo-Sample: jedes Bild passt zum Klang.
6. WRITE: "Working..." ist ganz zu lesen, danach stehen die Punkte wie eingestellt, auch nach dem Neustart.
7. Hauptbildschirm, ein Part mit diesem Sample, OSC EDIT drehen: das Fenster SAMPLE START zeigt die Wellenform, die Linie
   steht, wo das Sample einsetzt. Rechts der Mitte spielt es rückwärts und das ganze Bild ist gespiegelt: der Ton läuft im Bild von
   der Linie nach rechts.
8. Dasselbe, während ein volles Pattern spielt: kein Aussetzer, kein Knacken.
9. Mit EXIT einschalten: SAMPLE EDIT sieht aus wie bei Korg.

Quelle: Emulator 2026-12-24 (`tools/emu/sample_wave_cases.py`)

### 3.7 Bild beim Drehen von DECAY/RELEASE

Rot (BLECHTRIBE auf Hacktribe-Basis) und blau (über das Boot-Menü der roten, Abschnitt 6), am Gerät nicht gelaufen. Schreibt nichts.

Rot, ein Part mit einem Sample von etwa einer Sekunde:

1. ONE SHOT an, AMP EG aus, DECAY/RELEASE drehen: das Fenster "Gate Time:" zeigt die Welle, die Linie wandert mit. Pad: der Ton endet
   dort, wo die Linie steht. Kleine Werte zoomen in zwei Stufen hinein, höchstens bis zur Hälfte des Samples. Ab dem Wert, bei dem das
   Gate länger ist als das Sample, füllt das Sample das Fenster und die Linie ist weg.
2. AMP EG an: die Welle wird nach rechts leiser, beim Aufdrehen weniger, dahinter steht gepunktet die Welle in voller Lautstärke. Pad:
   der Ton klingt so aus wie im Bild. Dasselbe mit einem kurzen Kick bei 1, 13, 30, 61 und 99: die Form ist immer zu erkennen.
3. OSC EDIT ganz nach rechts (rückwärts), dann 1 und 2 noch einmal: das Bild ist gespiegelt und passt zum Ton.
4. AMP EG an, OSC EDIT drehen: im Fenster SAMPLE START wird die Welle ab der Linie leiser, so wie im Fenster DECAY RELEASE, vorwärts
   und rückwärts. Mit AMP EG aus bleibt sie gleich laut.
5. Ein Oszillator mit AMP EG an: ein Block, der ausklingt. Mit AMP EG aus bleibt das Fenster der Firmware.
6. Ein volles Pattern spielt, DECAY/RELEASE eine Minute lang schnell drehen: kein Aussetzer, kein Knacken, alles bleibt bedienbar.
7. Rechts neben dem Wert steht der Titel: GATE TIME ohne AMP EG, DECAY RELEASE mit AMP EG, SAMPLE START beim Regler OSC EDIT.
8. Die Electribe hängt per USB am Rechner, in der App ist die Seite des Geräts mit dem Display offen. OSC EDIT und DECAY/RELEASE
   drehen: das Bild in der App läuft mit und blinkt nicht.

Blau: Schritt 5 und 6, dazu die Titel DECAY RELEASE und OSC EDIT.

Quelle: Emulator 2026-12-24 (`tools/emu/sample_wave_cases.py`)

### 3.8 Bild beim Drehen von OSC EDIT an einer Welle

Rot (BLECHTRIBE auf Hacktribe-Basis) und blau (über das Boot-Menü der roten, Abschnitt 6), am Gerät nicht gelaufen. Schreibt nichts.

1. Ein Part mit SAW, OSC EDIT langsam drehen: das Fenster zeigt zwei Schwingungen, die zweite Zacke wandert, ganz rechts sind es doppelt
   so viele Zacken. Das Bild folgt ohne Verzögerung.
2. PULSE: der Ausschlag nach unten wird schmaler. SINE: der Sinus verbiegt sich. SYNC-SAW: immer mehr Zacken.
3. Auf der roten eine Welle von Hacktribe (CHIP, RING, X, VPM), auf der blauen dieselben Namen: das Bild ändert sich mit dem Wert.
4. Ein Rauschen (LPF NOISE): links eine ruhige Linie, rechts dicht.
5. Audio In: das Fenster der Firmware ohne Bild.
6. Ein volles Pattern spielt, OSC EDIT an UNI-SINE eine Minute lang schnell drehen: kein Aussetzer, kein Knacken, alles bleibt bedienbar.

Quelle: Emulator 2026-12-24 (`tools/emu/sample_wave_cases.py`, `case_osc_wave`)

## 4. Gerätename über USB

Der Patch `usb-name` ändert den USB-Gerätenamen auf "Electribe 3" (nicht im BLECH-Satz, ein Häkchen im Patcher). Im
Emulator prüft noch kein Fall die Namen, die der Rechner bei der Anmeldung liest, geprüft sind nur die Bytes (`test/usb-name.test.mjs`). Rot und blau:

1. Den Namen ansehen: unter Linux `amidi -l` und `aconnect -l`, unter macOS im Audio-MIDI-Setup, unter Windows mit dem
   Klassentreiber und mit Korgs Treiber.
2. Die App verbindet sich, SysEx geht in beide Richtungen.
3. Korgs Editoren finden das Gerät.
4. Windows: zeigt es nach dem Umstecken den neuen Namen, oder erst nach dem Entfernen im Geräte-Manager?

Quelle: Idee 69

## 5. Anzeige TRANSFER beim Schreiben über USB

Emulator grün auf Hacktribe, Korg rot und blau (`tools/emu/transfer_cases.py`). Rot und blau, jeweils:

1. In der App ein Startbild per USB senden: Der Kasten mit `TRANSFER:` und `<Name>.bmp` füllt das ganze Display, der Balken füllt sich, der Kasten geht zu.
2. Eine große Datei senden (rot `e2sSample.all` oder ein Firmware-Update, blau ein Firmware-Update): Die Prozent laufen gleichmäßig
   bis 100. Danach ist der vorige Bildschirm wieder ganz da, auch Tempo, Karten- und Akkusymbol.
3. Währenddessen MENU, EXIT, Pads und Regler bewegen: nichts passiert, auch nicht nach dem Ende.
4. Ein zweites Mal senden und in der App abbrechen: Der Kasten geht sofort zu.
5. Ein drittes Mal senden und das USB-Kabel ziehen: Der Kasten geht nach etwa 6 s zu, die Tasten gehen wieder.
6. POWER während des Sendens eines Startbilds: Das Gerät schaltet aus.
7. PLAY, dann ein Startbild senden: Das Pattern stoppt, wenn der Kasten kommt, und bleibt danach gestoppt. PLAY startet es wieder.
8. Dasselbe mit einer laufenden Aufnahme (REC und PLAY) und mit laufendem RESAMPLING: Beides endet wie mit STOP, die
   RESAMPLING-Aufnahme bleibt.
9. CLOCK MODE auf externe Clock, am Sender START, dann eine Datei senden und am Sender noch einmal START: Das Gerät bleibt gestoppt,
   bis nach dem Kasten ein neuer START kommt.
10. Zeit von `usbfile.py put` eines SYSTEM.VSB mit und ohne Kasten vergleichen.

Lesen, rot und blau, jeweils:

11. In der App auf der Seite SD-Karte eine Datei von 1 bis 5 MB herunterladen: Der Kasten zeigt `READING:` und ihren Namen, die
    Prozent laufen bis 100, danach ist der vorige Bildschirm wieder da.
12. Ordner öffnen und eine kleine Datei (unter 32 KB) herunterladen: Es kommt kein Kasten.
13. PLAY, dann dieselbe große Datei herunterladen: Das Pattern spielt im Takt weiter, keine Note fehlt. Dasselbe mit einem
    vollen Pattern (viele Parts, Akkorde, Motion) und mit einem Gerät, das der MIDI-Clock am DIN-Ausgang folgt. STOP und PLAY während des Lesens gehen, MENU, Pads und Regler tun nichts.
14. Noch einmal herunterladen und in der App abbrechen: Der Kasten geht sofort zu.
15. Noch einmal herunterladen und das USB-Kabel ziehen: Der Kasten geht nach etwa 6 s zu, die Tasten gehen wieder.
16. Zeit von `usbfile.py get` eines SYSTEM.VSB mit und ohne Kasten vergleichen.

Quelle: Emulator 2026-12-23 und 2026-12-25

## 6. Blaue Firmware aus dem Boot-Menü der roten

Klärt, was der Emulator nicht zeigt: Klang, Ladezeit und Bedienung der blauen auf der roten Hardware. Erwartung aus
[Boot-Menü, Die blaue auf der roten](../hintergrund/boot-menue.md#blau-auf-rot).

Vorher auf die Karte: eine blaue Firmware als `KORG/blechtribe/System/BLUE.VSB` und die Klänge der blauen als
`KORG/blechtribe/PCM/PCM.VSB`. Auf der roten läuft eine BLECHTRIBE mit diesem Boot-Menü.

1. Auf der blauen: DATA UTILITY, SAMPLE, EXPORT PCM. Es erscheint "exported", die Datei hat 8388864 Byte. Zeit notieren.
2. Rote mit gehaltenem MENU einschalten, BLUE wählen, bestätigen: `LOADING...`, dann der Hauptbildschirm der blauen. Zeit notieren.
3. Mehrere Oszillatoren aus verschiedenen Gruppen spielen: Sie klingen wie auf der blauen.
4. Pads, Regler, Touchpad und PLAY probieren.
5. Ein Pattern ändern, WRITE: "Unknown Error".
6. Aus- und ohne MENU wieder einschalten: Die rote startet, ihre Patterns sind unverändert.
7. `PCM.VSB` umbenennen und BLUE noch einmal wählen: `NO PCM.VSB ON CARD`, danach startet die rote.

## 7. Eigene Ausschaltanimation

Emulator grün auf Hacktribe, Korg rot und blau (`tools/emu/power_off_cases.py`). Rot und blau, jeweils:

1. In der App unter `Design your Device -> Animationen`, "Beim Ausschalten", Bilder oder ein GIF laden, 3 s wählen, auf die Karte schreiben. Karte in die Electribe,
   einschalten, warten, bis der Hauptbildschirm da ist, ausschalten: die eigene Animation läuft einmal, dann ist das Display dunkel
   und die Electribe aus.
2. Vorher einen Wert in GLOBAL PARAMETERS ändern (ohne WRITE), ausschalten, einschalten: der Wert ist noch da.
3. DISPLAY INVERT umstellen und wieder ausschalten: helle Zeichnung auf dunklem Grund, wie vorher.
4. Karte im Betrieb ziehen, ausschalten: Blechy winkt. Karte im Betrieb wieder stecken, ausschalten: die eigene Animation.
5. Mit der App am USB-Kabel eine andere Animation senden, ohne Neustart ausschalten: die neue läuft.
6. Ausschalten, solange die Ladeanimation noch spielt: Blechy winkt, die Electribe geht aus.
7. Mit Batterien statt Netzteil ausschalten: die Animation läuft bis zum Ende.
8. Gefallen 3 Sekunden, oder ist das zu lang?

Quelle: Emulator 2026-12-23

## 8. Aufnahme über eine Kette

Emulator: `tools/emu/rec_chain_cases.py`, Hacktribe, Korg rot und blau. Rot und blau, jeweils mit Patterns, die man verlieren darf
(vorher sichern):

1. Drei Patterns nebeneinander wählen, etwa 201 bis 203. In allen SYNC GROUP auf 5, CHAIN TO bei 201 auf 202, bei 202 auf 203, bei 203 auf
   201, jedes mit WRITE speichern.
2. 201 wählen, REC und PLAY, eine Melodie über alle drei Patterns auf den Pads spielen. **Erwartet:** am Ende jedes Patterns wechselt es, REC
   bleibt an, kein Aussetzer. Danach STOP und PLAY: die Melodie läuft über alle drei.
3. Dabei auch genau auf die Eins des nächsten Patterns spielen und eine Note über den Wechsel halten. **Erwartet:** die Note auf der Eins
   steht im neuen Pattern auf Step 1, keine Note hängt.
4. Noch einmal REC und PLAY, in jedem Pattern an CUTOFF drehen. **Erwartet:** jedes Pattern hat danach seine eigene Bewegung.
5. Nach STOP: die WRITE-Taste atmet, auch in einem anderen Pattern. Einmal WRITE drücken und bestätigen: danach ist sie dunkel. Aus-
   und einschalten: alle drei Patterns sind noch da.
6. Bei 201 CHAIN TO an lassen und SYNC GROUP auf OFF stellen, aufnehmen. **Erwartet:** die Aufnahme bleibt in 201.
7. Schritt 2 mit Samples aus dem Sample Swap (nur rot) und mit vollen Patterns: kein Knacksen und kein Stottern beim Wechsel.

Quelle: Emulator 2026-12-24

## 9. Build Mode

Klärt, was der Emulator nicht zeigt: Klang, Wartezeiten und Bedienung. Erwartung aus [Build Mode](../hintergrund/build-mode.md). Rote
Electribe, Karte mit eigenen Samples. Die Reihenfolge ist wichtig: 1 bis 8 entscheiden, ob Build Mode in 1.5 kommt.

**Zuerst sichern:** Karte in den Computer, den Ordner `KORG` komplett kopieren. Darin liegt `Sample/e2sSample.all` mit allen Samples.

1. Build Mode noch nicht öffnen. Fünf Minuten wie immer spielen: Patterns wechseln, eine Kette laufen lassen, Samples mit dem OSC-Regler
   wählen. Alles klingt und lädt wie vorher.
2. An einem Pattern mit eigenen Samples etwas ändern, ohne WRITE. `BLECH > FEATURES > BUILD MODE`: Ein leeres Pattern öffnet sich. Zeit bis dahin
   notieren. EXIT, `LEAVE BUILD` bestätigen: Das Pattern ist samt Änderung wieder da und klingt wie vorher.
3. Wieder hinein, einen kurzen Klang auf 4 Steps bauen, PLAY, dann WRITE. Die Aufnahme endet von selbst, `CONTINUE?` erscheint, jedes Pad
   spielt den Klang. Er beginnt ohne Pause und ohne abgeschnittenen Anschlag.
4. YES. Einem Part ein großes Sample geben, das noch nicht geladen ist, und sofort WRITE: `WORKING...`, dann die Aufnahme, und das Sample
   ist darin zu hören. Dauer notieren.
5. YES, eine dritte Schicht aufnehmen, dann noch einmal YES. Drehrad auf Schritt 1: MENU blinkt. MENU drücken: Der Klang von Schritt 1 spielt,
   das Blinken hört auf.
6. In Schritt 1 etwas ändern, zurück zum letzten Schritt: `RESAMPLE NEEDED`, WRITE blinkt. WRITE nimmt die Schritte neu auf, die Änderung ist
   zu hören, und keine Schicht fehlt.
7. WRITE, `CONTINUE?` mit NO, Namen und Platz wählen, WRITE. Aus- und einschalten: Das Sample ist auf der Karte, genau eines mehr als vorher, und
   die anderen Samples klingen wie vorher.
8. Danach Patterns wechseln und Korgs RESAMPLING (SHIFT + REC) länger als die letzte Build-Aufnahme laufen lassen: Die Patterns laden wie
   immer, die Aufnahme hält nicht von selbst an.

Danach, wenn 1 bis 8 gehen:

9. Während einer Aufnahme STOP, danach dasselbe mit EXIT: Die Aufnahme ist weg, der Schritt bleibt offen, die nächste Aufnahme geht.
10. GLOBAL PARAMETERS, METRONOME an, aufnehmen: Der Klick ist in der Aufnahme nicht zu hören.
11. Eine Kick auf Step 1 aufnehmen, dann mindestens acht Schichten darüber bauen, die letzte mit einer Hi-Hat auf Step 1: Kick und
    Hi-Hat klingen zusammen, die Kick kommt nicht hörbar zu spät.
12. In Build Mode die Karte ziehen und speichern: eine Meldung, kein Hänger. Karte stecken, noch einmal speichern.
13. In Build Mode SHIFT + Pad 13 (COPY PART), MENU: Unter "Select Pattern" steht `BUILD MODE`, beim Weiterdrehen kommen die Patterns.
    Bei `BUILD MODE` MENU, ein Pad mit Klang drücken, dann ein leeres Pad: Es klingt genauso und spielt dieselben Schritte. Noch einmal
    mit dem Pattern gleich hinter `BUILD MODE` als Quelle: Das Pad klingt wie in dem Pattern, aus dem Build Mode geöffnet wurde.
14. Auf der Seite BUILD dreimal EDIT◄: `SAVE PRESET`. MENU, Namen eingeben, WRITE. Aus- und einschalten, Build Mode öffnen, zweimal EDIT◄:
    `LOAD PRESET`. MENU: Pads, Klänge und STEPS sind wie gespeichert. Dauer von Speichern und Laden notieren.
15. Mit Spettro auf der Karte: Pattern spielen lassen, auf der Seite BUILD einmal EDIT◄: `PLUGINS`. Spettro wählen, MENU: Das Spektrum bewegt
    sich, ein Druck auf ein anderes Pad zeigt dessen Spektrum, noch einmal MENU zeigt mit `ALL` alles zusammen. Mit offener App Pads spielen und
    mit SEQUENCER einen Step setzen. EXIT zweimal, sofort WRITE: Die Aufnahme klingt wie sonst.

Quelle: Emulator 2026-12-25 (`tools/emu/build_mode_cases.py`), Klang und Wartezeiten hergeleitet

## 10. SD-Karte in der App

Emulator auf Hacktribe, Korg rot und blau (`tools/emu/card_file_cases.py`). Vorher die Karte am Rechner komplett sichern. Rot und blau,
jeweils mit der App am USB-Kabel, Seite `Gerät -> SD-Karte`:

1. Seite öffnen: Die Ordner der Karte erscheinen als Kacheln, darüber steht der freie Platz. Mit der Karte am Rechner vergleichen: gleiche
   Dateien, gleiche Größen.
2. Eine WAV herunterladen und abspielen. Bei 10 MB und mehr die Zeit notieren.
3. Über `Neu` einen Ordner anlegen, hineingehen, eine Textdatei anlegen, speichern, wieder öffnen, ändern, speichern. Am Rechner geht die
   Datei im Textprogramm auf und die App fragt nach dem Speichern, ob die Änderung auf die Karte soll. Auf dem Handy ist der Editor in der App.
   Am Rechner auch eine WAV, ein Bild und eine Datei ohne passendes Programm öffnen, einmal auf Mac, Windows und Linux.
   `e2sSample.all` öffnen: Die Seite für Samples geht auf und zeigt die Samples der Karte.
   Eine Kopie davon in einem anderen Ordner öffnen, ein Sample entfernen, schreiben: Nur die Kopie ist geändert.
4. Eine Datei von 1 bis 5 MB hochladen: Auf dem Gerät steht der Kasten TRANSFER mit ihrem Namen, die Prozent laufen bis 100. Zeit notieren.
   Danach herunterladen und mit dem Original vergleichen.
5. Dieselbe Datei noch einmal hochladen und bei der Hälfte abbrechen: Die alte Datei ist noch da und ganz, `upload.tmp` ist weg.
6. Noch einmal hochladen und bei der Hälfte das USB-Kabel ziehen: Nach dem Einstecken ist die alte Datei noch da und ganz.
7. Datei (Kachel antippen) und Ordner (drei Punkte) umbenennen, Datei löschen, vollen Ordner löschen (die App sagt, dass noch etwas darin liegt), leeren Ordner löschen.
8. Am Gerät ein Pattern laden und speichern, dann in `KORG/blechtribe` nachsehen, ob alles da ist. Rot: ein Pattern mit
   nachgeladenen Samples spielen und dabei den Ordner neu einlesen.
9. Karte herausnehmen und neu einlesen: Die App meldet einen Kartenfehler, das Gerät läuft weiter. Karte einstecken, neu einlesen: Die Liste ist wieder da.
10. Zum Schluss die Karte am Rechner prüfen (Datenträgerprüfung): keine Fehler, keine verlorenen Cluster.

Quelle: Emulator 2026-12-24

## 11. Start am Netzteil mit Samples auf der Karte

Ohne den Patch `event-queue` kann der Start im Startbild stehen bleiben: der Balken ist durch, der Hauptbildschirm kommt nicht, und
der Ausschalter reagiert nicht. Im Emulator trat das am Netzteil mit Samples auf der Karte auf, mit Batterien oder ohne
Karte nicht. Rot und blau:

1. Netzteil dran, Karte mit eigenen Samples in `e2sSample.all`. Zehnmal ein- und ausschalten, nach dem Ausschalten jeweils ein paar
   Sekunden warten. **Erwartet:** jedes Mal kommt der Hauptbildschirm.
2. Dasselbe dreimal mit Batterien ohne Netzteil und dreimal am Netzteil ohne Karte. **Erwartet:** wie in 1.
3. Bleibt es doch stehen: aufschreiben, der wievielte Start es war und was das Display zeigt, dann das Netzteil ziehen (und die Batterien
   herausnehmen). Mit gehaltenem EXIT einschalten.

Quelle: Emulator 2026-12-24

## 12. Backups in der App

Emulator auf Hacktribe rot, Korg rot und blau, das Lesen der Patterns über USB ([Korgs SysEx](../hintergrund/korg-sysex.md)). Die App
liest dabei nur. Rot und blau, jeweils mit der App am USB-Kabel, Seite `Gerät -> Backups`, das Gerät steht:

1. "Backup machen": Der Balken zählt die Patterns bis 250, dann kommen die Samples, am Ende stehen Name und Ordner da. Zeit für die
   Patterns und für die Samples notieren, dazu die Größe von `e2sSample.all`.
2. Am Gerät EXPORT ALL PATTERN, die Datei über `Gerät -> SD-Karte` herunterladen und mit der aus dem Backup vergleichen: gleich bis auf
   höchstens Byte `0x1F4` (LAST PATTERN).
3. PLAY, dann "Backup machen": Die App zeigt "Drück STOP". Nach STOP läuft es von selbst weiter und das Backup ist vollständig.
4. Mitten in den Patterns PLAY drücken, dann STOP: wie in 3. Am Gerät darf nichts hängen oder aussetzen.
5. Mitten im Backup abbrechen, dann mitten im Backup das USB-Kabel ziehen: Es wird nichts gespeichert, das Gerät spielt normal weiter,
   nach dem Einstecken klappt ein neues Backup.
6. Karte aus dem Gerät nehmen und ein Backup machen: Die Patterns sind da, bei den Samples steht, warum sie fehlen.
7. Rot: ein Sample am Gerät ändern und mit WRITE speichern, dann ein Backup: `e2sSample.all` daraus in der App unter `Sample Manager -> Katalog` öffnen, die
   Änderung ist drin. Blau dasselbe mit einem `[User]`-Sample.
8. Backup zurückspielen: Zip auspacken, Pattern-Datei auf die Karte, am Gerät IMPORT ALL PATTERN. **Vorher** die Patterns sichern, der Import
   ersetzt alle 250. Die Patterns sind wie vorher.
9. Kabel ab, Karte in den Kartenleser am Rechner: Die Seite nennt die Karte, "Backup machen" speichert beide Dateien. Einmal auf Mac, Windows
   und Linux.
10. Android: 1 und 3 am Handy. Beim Speichern einmal abbrechen: Das Backup bleibt da, "Speichern" fragt noch einmal nach dem Ort. Ohne
    Electribe die Dateien von einer Karte am Handy auswählen.

Quelle: Emulator 2026-12-25

## 13. Spettro: alles zusammen, Hz und freie Tasten

Rote Electribe, Spettro aus dem Katalog auf der Karte, ein Pattern mit mindestens vier Parts läuft:

1. BLECH > TOOLS > Spettro: `PART` und die Nummer des gewählten Parts, Balken im Takt. MENU: `ALL`, die Balken zeigen alle Parts zusammen.
2. Einen Part mit einem reinen Ton spielen (Sinus-Welle, tiefe und hohe Note): Die Zahl über dem Balken stimmt auf 1 Hz mit einem
   Stimmgerät am Rechner überein, ab 1 kHz auf die gezeigte Stelle.
3. Mit offener App: Pads spielen, SEQUENCER und einen Step setzen, PART MUTE, CUTOFF drehen, BAR drücken. Alles wirkt wie ohne App.
4. Fünf Minuten laufen lassen, dabei zehnmal MENU drücken: kein Aussetzer im Klang, die App bleibt offen, im Menü BLECH steht kein Fehler.
5. EXIT, dann sofort eine Aufnahme mit RESAMPLING: Sie klingt wie sonst.

Quelle: Emulator 2026-12-26 mit ausgeführtem DSP-Code, Klang am Gerät hergeleitet

## 14. Reverse und TOUCH BPM SYNC

Ein Pattern mit durchgehender Kick läuft, bei Kick und Bass ist MFX SEND an, Reverse liegt auf einem Platz der Master-Effekte:

1. Reverse wählen und das Touchpad irgendwann berühren und halten: Jeder Kick-Schlag läuft rückwärts, genau im Takt. Loslassen: sofort
   wieder normal. An mehreren Stellen des Pads und bei einem langsamen Pattern (unter 120 BPM) wiederholen.
2. `Menü -> BLECH -> FEATURES -> TOUCH BPM SYNC` auf 1/4, einen anderen Master-Effekt wählen (Looper oder Filter) und etwas vor dem Schlag
   drücken: Der Effekt beginnt auf dem Schlag. Loslassen wirkt sofort.
3. Dasselbe mit 1/1 und 1/16. Mit gestopptem Pattern wirkt der Effekt ohne Warten.
4. WRITE, aus- und einschalten: Der Wert steht noch da.
5. OFF: Der Effekt kommt sofort beim Drücken.

Quelle: Emulator 2027-01-02 mit ausgeführtem DSP-Code, Klang am Gerät offen
