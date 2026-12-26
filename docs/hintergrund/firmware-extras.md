# Hacktribe-Extras auf der roten Firmware und das Osterei

Hintergrund zu zwei Themen: Was Hacktribe gegenüber Korgs roter 2.02 zusätzlich mitbringt (Grooves, Touch-Skalen, Akkordtabellen,
Akkord-Sets) und ob sich das als Tabelleneinträge auf Korgs eigenem Code nachbauen lässt wie die Oszillatoren von `ht-osc`. Dazu das
Osterei auf der Seite VERSION und die Freischaltung im Flash. Die rohen Messnotizen stehen in der Git-Historie:
`git show 03c7827adc7b:docs/messungen/2026-11-10-hacktribe-extras-rot.md` und `...2026-11-09-osterei-version.md`.

Alle Adressen sind RAM-Adressen (Datei minus `0x100` plus `0xC0000000`). Grundlage: Emulator und Bytevergleich von Korgs Original
2.02 (rot), [Hacktribe](../glossary.md#hacktribe) 2.02 und Korgs blauer 2.02. Es ist nichts davon gebaut und **am Gerät nichts geprüft**
(Ausnahme: das Osterei und sein Sample 500 sind im Emulator gebaut und geprüft, am Gerät offen). Markierungen: **gemessen** (im Emulator ausgeführt oder in
den Dateien verglichen), **hergeleitet**, **offen**.

Die Insert- und Master-Effekte von Hacktribe sind der Teil, der schon gebaut ist, siehe [Effekt-Katalog](../effekt-katalog.md#gleiche-plätze-auf-korgs-202-und-hacktribe)
und [Messung Master](../messungen/2026-11-17-hacktribe-master-rot.md).

## Ergebnis

| Teil | Hacktribe fügt hinzu | Urteil rot |
|---|---|---|
| Grooves | 37 neue (25 auf 62) | braucht etwas ARM-Code (Kopierhaken beim Start) oder Korg-Daten im Repo, kein DSP-Code |
| Touch-Skalen | 35 neue (35 auf 70) | als Datenpatch machbar: Korgs 35 bleiben unverändert, 35 neue angehängt; eigene Akkordtabellen je neuer Skala (entschieden) brauchen eine gemeinsame Methode mit 3 Befehlen ARM-Code |
| Akkord-Sets (Nebenfund) | 2 neue (4 auf 6) | offen, nicht untersucht |

Keine DSP-Änderung nötig. Lizenz: Hacktribes Tabellen dürfen nicht kopiert werden (siehe unten), jeder Port braucht eigene Daten aus
einer Feldtabelle wie bei `ht-osc`.

## Absturz und Müll auf rot: Hacktribe-Pattern ohne Port

Ein Pattern mit neuer Skala oder neuem Groove ist auf rot ohne Port gefährlich. Das Pattern-Byte bleibt beim Anwenden erhalten, die
Firmware rechnet damit.

- **Skala über 34 stürzt ab (gemessen):** ein Pattern-Skalenbyte (Byte 40) über 34 stürzt auf rot beim Anwenden bei `0xC0055BD0` ab.
  36 und 69 gemessen. 35, 50 und 70 überleben nur, weil hinter der Zeigerliste zufällige Bytes stehen. Je Wert neu gestartet.
- **Groove 40 liest fremdes RAM (gemessen):** ein Groove-Byte 40 bleibt beim Anwenden 40. Die sechs Leser `0xC00479F4` bis `0xC0047ADC`
  klemmen nicht und lesen auf rot den Eintrag 40 bei `0xC068D23C`, fremdes RAM hinter der Tabelle, ohne Assert. Gemessen mit Groove 40,
  Tiefe 127, beim Abspielen. Ein Groove über 24 liest auf rot also schon heute fremdes RAM.
- Ob und was davon am Gerät passiert, ist offen.

Quelle: Messung 2026-11-10/hacktribe-extras-rot

## Grooves

- **Rot hat keine Groove-Tabelle im Image (gemessen):** die 25 GVST-Vorlagen (je `0x140` Byte) baut die Firmware beim Start mit
  Inline-`strb`-Code (um `0xC0052200` bis `0xC0052440`, Literal `0xC0052338`) in den RAM ab `0xC068A03C`. Im Image stehen die Bytes nicht
  als Tabelle. Ein Datenpatch müsste die 25 Werksvorlagen als Bytes ins Repo legen, das geht nicht.
- **Hacktribe hat eine Image-Tabelle mit 62 Einträgen** bei `0xC0143B00` (Datei `0x143C00`, Format siehe
  [Gerätekarte](../geraetekarte.md#groove-templates)) und lenkt 4 Literale dorthin: `0xC0047A28`, `0xC0047A88`, `0xC0047AE8` (Leser für
  Offset, Velocity und Gate bei `+0x30`, `+0x31`, `+0x32`, Länge `+0x22`) und `0xC0080AF8` (Namen). Der Setter `0xC0049DA4` hat die Grenze
  `cmp r2,#0x18` auf rot und `#0x3d` auf Hacktribe, darüber setzt er 0. Der Menüumlauf bei `0xC007BB88`, `0xC007BB90`, `0xC007BB94` läuft
  bei 25 (rot) und 62 (Hacktribe) um.
- Hacktribes Einträge 0 bis 24 sind Byte für Byte Korgs RAM-Tabelle. Die 37 neuen: Forward, Backward, Swing Plus, Swing Minus,
  Crescendo 64, Decrescendo 64, Drift Plus 64, Drift Minus 64 und 29 Song-Grooves (Alright 64 bis Tutu 64, Door 32).
- **Urteil (hergeleitet):** zwei Wege ohne DSP-Code. Weg 1: ein kleiner ARM-Haken nach dem Groove-Aufbau kopiert die 25 RAM-Vorlagen an
  den Anfang der neuen Tabelle, die 37 neuen stehen als eigene Daten dahinter. Weg 2: eine Feldtabelle, aus der der Patchbauer die 62
  Einträge zur Bauzeit aus der Nutzer-VSB zieht. Weg 2 geht nur für die 37 neuen, die 25 brauchen trotzdem Weg 1. Die 37 Vorlagen sind
  kreative Daten Hacktribes und nicht übernehmbar, eigene Grooves wären nötig.
- **Blau:** gleiche Bauweise, GVST-Code bei `0xC0049134`, Groove-Grenze 24, eigene Adressen nötig. Offen.

Quelle: Messung 2026-11-10/hacktribe-extras-rot

## Touch-Skalen

Hacktribe hat 70 Skalen statt 35 (rot: Index 0 bis 34). Die 35 neuen: Lydian Minor, Phrygian Dominant, Major Bebop, Minor Bebop,
Dominant Bebop, Gregorian Nr.4, Lydian Diminished, Aeolyptian, Superlocrian, Aeolian Pentatonic, Kokin-joshi, Scottish Pentatonic, Iwato,
Acoustic, Raga Kamalamanohari, Neapolitan Major, Neapolitan Minor, Enigmatic, Raga Shri Kalyan, Hungarian Romanian, Salimic, Epogimic,
Espla's Scale, Spanish Octamode, Ionidyllic, Epicryllic, MEXian, Katycryllic, Raga Sindhura Kafi, Chromatic Hypolydian, Ionogian,
Gycryllic, Chromatic Phrygian, Hamel, Moptygic (im Display auf 15 Zeichen gekürzt, gemessen). Viele Namen stammen aus Ian Rings
Skalenverzeichnis (hergeleitet). Die 35 neuen haben 5, 6, 7, 8 und 9 Stufen (5, 4, 14, 11 und 1 Skalen, gezählt in Hacktribes Stufentabelle).

Korgs Code liest nur Tabellen, vier davon lenkt Hacktribe per Literal um (gemessen, Bytevergleich):

| Tabelle | Rot | Hacktribe | Literal | Inhalt |
|---|---|---|---|---|
| Stufen | `0xC00DCF70` | `0xC013EC00` | `0xC005423C` | 13 Byte je Skala: Anzahl und 12 Stufen; die ersten 35 sind gleich |
| Snap | `0xC00DD148` | `0xC013F280` | `0xC0054508` | 12 vorzeichenbehaftete Byte je Skala; Hacktribe ändert 126 der ersten 420 Byte (01 zu ff) |
| Namen | `0xC00DD330` | `0xC013E000` | `0xC00545BC` | Zeigerliste, Namen bei Hacktribe ab `0xC013E400` |
| Akkordobjekt je Skala | `0xC00DDB18` | `0xC0140000` | `0xC0055360`, `0xC005537C`, `0xC00553BC` | Zeiger nach `0xC068C4xx` |

- **Grenzen:** Menü `0xC007CF24`/`0xC007CF28` (`0x22` rot gegen `0x45`), Setter `0xC004860C`/`0xC0048610` (`cmp/movge #0x23` gegen `#0x46`).
- **Skalenindex:** im Objekt `0xC068BF7C` bei `+0x304`, im Pattern Byte 40 (`pattern.scale`, Bereich 0 bis 34 im Repo).
- **Entschieden:** Hacktribe ändert auch die Snap-Richtung der 35 Werksskalen. Für blechtribe bleiben Korgs 35 Snap-Einträge unverändert,
  35 neue werden angehängt.
- **Urteil:** als Datenpatch machbar, im freien Gebiet `0xC013C0B0` bis `0xC014F000` (siehe unten), mit 4 Literalen und 2 Grenzen. Auch
  `pattern.scale` im Repo (Editor, Prüfungen) hängt an der Zahl der Skalen.
- **Blau:** 35 Skalen, Namensliste `0xC00C3B08` (genutzt bei `0xC004B3B0`). Stufen-, Snap- und Objekttabelle auf blau nicht gesucht. Offen.

Intervalle und Namen der Skalen sind allgemeines Musikwissen und frei als Feldtabelle schreibbar (hergeleitet). Die Snap-Werte müssten
selbst bestimmt werden.

Quelle: Messung 2026-11-10/hacktribe-extras-rot

## Akkordtabelle je Skala (Akkordspiel auf den Pads)

Das Objekt je Skala (Zeiger aus `0xC00DDB18`) ist die Akkordtabelle der Skala. Alles gemessen (Bytes, Disassembly), die Rolle ist
hergeleitet.

- **Objekt:** 12 Byte: Zeiger auf eine eigene Methodentabelle (`0xC00DD458 + 24 * Skala`), Anzahl Zeilen, Anzahl Varianten (8 oder 6).
  Gebaut beim Start von `0xC00553C4`. Getter `0xC0055364`, Aufrufer beim Spielen `0xC0056160`
  (`ldr r3,[r0]; ldr r3,[r3,#8]; blx r3`).
- **Dritte Methode** (zum Beispiel `0xC0054918` für Chromatic): `ldr r0,=Basis; add r0,r0,r1,lsl #6; bx lr`, also 64 Byte je Zeile und
  8 Byte je Variante. Die Basis steht als Literal in der Methode, nicht im Objekt.
- **Eintrag (8 Byte):** Byte 0 Akkordname (Index in 22 Namen, 0 = kein Zusatz, also Dur), Byte 1 oben Grundton des Akkords plus 1, unten
  Basston plus 1 bei einem Slash-Akkord (sonst 0), Byte 2 Notenzahl (2 bis 5), Byte 3 bis 7 Noten in Halbtönen ab dem Grundton der Skala,
  Rest `ff`. Leser: `0xC005489C` (Byte 1 oben), `0xC00548C8` (Byte 1 unten), `0xC00548B0` (Name), `0xC00548EC` (Notenzahl),
  `0xC00548DC` (Noten). Beispiel Ionian Zeile 6 Variante 6: M7b5, Akkord F, Bass B.
- **Namenliste** `0xC00DD3E0`, 22 Namen: (leer), M7, add9, 7, M79, m, m7, m9, m7b5, 7sus4, dim, M7b5, dim7, 7b9, 9, drone, mM7, m79, sus4,
  aug, quintal, octave.
- **Zeilen und Varianten je Skala:** Chromatic 12 Zeilen mit 8 Varianten (Zeile 1 Variante 1: C# F G#, Akkorde auf jedem Halbton),
  Ionian 7 mit 8 (Zeile 1 Variante 1: D F A, m, leitereigen), Raga 1 16 mit 6 (Drone-Akkorde: tiefes C und G plus eine Skalennote),
  Octave 12 mit 6. Major Penta hat 7 Zeilen mit denselben Akkorden wie Ionian, 4th Interval 3 Zeilen. Korgs Zeilenzahl folgt also nicht
  immer der Stufenzahl.
- **Varianten bei Ionian** (Skalenstufen ab Stufe r, gemessen, Zählung hergeleitet): 0 = r, r+2; 1 = Dreiklang r, r+2, r+4; 2 =
  Septakkord dazu r+6; 3 = Dreiklang mit Grundton oben (r+7); 4 = Dreiklang mit None (r+8); 5 = offen r, r+4, r+6, r+9; 6 =
  Slash-Akkord mit 5 Noten, von Hand gewählt; 7 = offen r, r+6, r+9, r+11. Stufen über der Oktave zählen plus 12. Variante 4 und 6
  weichen in einzelnen Zeilen ab (Zeile 2 Variante 4 `7` über E), Korg hat sie von Hand gesetzt.
- **Variante aus dem Pattern:** das Pattern-Byte 41 setzt sie beim Anwenden (`u32(0xC00DECE4)` plus `0x314`). Gemessen 0 zu 0, 2 zu 2,
  3 zu 4, 5 zu 6, 7 zu 6, auf rot und Hacktribe gleich.
- **Die 35 neuen Hacktribe-Skalen zeigen alle auf Chromatics Objekt** `0xC068C520` (Zeigerliste `0xC0140000`). Auf Hacktribe liefert der
  Getter bei Skala 40 Chromatics Objekt. **Folge (hergeleitet):** das Akkordspiel auf den neuen Skalen ist chromatisch, nicht
  leitereigen. Skala, Snap und Namen sind davon nicht berührt.
- **Offen:** welcher Pad welche Zeile spielt (nicht verfolgt). Ob Zeilenzahlen unter 7 (5- und 6-stufige Skalen) am Pad anders aussehen
  als bei Korg.

### Entscheidung 10.11.: eigene Akkordtabelle je neuer Skala (Weg 3)

Drei Wege waren möglich: (1) alle neuen Skalen auf Chromatics Objekt, wie Hacktribe (reine Daten, Akkordspiel chromatisch, ohne Assert
gemessen); (2) jede neue Skala auf das Objekt einer Werksskala mit gleicher Stufenzahl (reine Daten, die Akkorde passen nur, wo die
Stufen übereinstimmen, nicht gemessen); (3) eigene Akkordtabellen. **Entschieden: Weg 3.** Noch nicht gebaut.

- **Daten (hergeleitet, keine Hacktribe- und keine Korg-Bytes):** eine Feldtabelle je neuer Skala aus den Intervallen. Ein Generator im
  Patchbauer stapelt Terzen in Skalenstufen nach dem Variantenmuster oben (eine Zeile je Stufe), sucht den Namen aus den Intervallen
  gegen die 22 Namen (passt keiner: Name 0 oder `quintal`) und setzt Byte 1 aus den Tonklassen. Variante 6 als Slash-Akkord bleibt eine
  eigene Regel (Vorschlag: Dreiklang auf Stufe r+4 über Stufe r).
- **ARM-Code (gemessen im Emulator, nur im Speicher):** eine gemeinsame Methode mit 3 Befehlen, 12 Byte, statt einer Kopie je Skala.
  Korg ruft sie mit dem Objekt in `r0`, also kann sie die Basis aus dem Objekt lesen:

      ldr r0, [r0, #12]          ; e590000c  Basis der Tabelle aus dem Objekt
      add r0, r0, r1, lsl #6     ; e0800301  plus Zeile * 64
      bx lr                      ; e12fff1e

- Dazu eine Methodentabelle (24 Byte, Einträge 0 und 1 Korgs eigene von Ionian, Eintrag 2 die neue Methode) und je Skala ein Objekt von
  16 Byte (Methodentabelle, Zeilen, Varianten, Basis). Die Objekte liegen fest im Image, Korgs Aufbau beim Start (`0xC00553C4`) braucht
  es dafür nicht.
- **Probe (gemessen, nur im Speicher):** Ionians Zeiger auf ein solches Objekt mit einer Testtabelle bei `0xC013D000` umgelenkt, Pattern
  mit Skala 1 und Akkord-Set 0, 1, 3 angewendet: der Getter liefert das neue Objekt, die Methode die Testeinträge für Zeile 0, 1 und 6 und
  die gesetzte Variante, keine Asserts. Der Weg über Korgs Aufrufer beim Spielen auf den Pads ist nicht ausgeführt (offen).
- **Platz (hergeleitet):** 244 Zeilen mal 64 Byte = 15.616 Byte, 35 Objekte = 560 Byte, Methodentabelle und Methode 36 Byte, zusammen rund
  16,2 KB. Das freie Gebiet hat 77.648 Byte, die übrigen Skalentabellen (Stufen, Snap, Namen, Zeiger) brauchen davon rund 2 KB.

Quelle: Messung 2026-11-10/hacktribe-extras-rot

## Akkord-Sets

Hacktribe hebt die Grenze der Akkord-Sets von 4 auf 6 (`0xC007CE34`/`0xC007CE38`, gemessen, rot 4). Das Akkord-Set wählt die Variante in
der Akkordtabelle der Skala (Pattern-Byte 41, `+0x2d`, gemessen). Die Tabellen haben 6 oder 8 Varianten. Die zwei neuen Sets wären also
nur die Grenze, ohne neue Daten (hergeleitet). **Offen:** wie Set 5 und 6 auf Skalen mit 6 Varianten wirken.

Quelle: Messung 2026-11-10/hacktribe-extras-rot

## Lizenz

Hacktribes `LICENSE` ist AGPL-3.0. Das README sagt aber, dass der Inhalt des Ordners `patch` nicht Open Source ist und nicht unter die
GPL fällt (siehe auch [Patcher](../patcher.md)). Die Tabellen kommen nur über diesen Ordner (`patch/hacktribe-2.patch`). Gemessen (Dateien
gelesen). Daraus (hergeleitet):

- Hacktribes Bytes (Records, Groove-Vorlagen, Skalentabellen) dürfen nicht ins Repo und nicht in einen Patch kopiert werden.
- Effekt-Records lassen sich aus eigenen Feldern neu aufbauen, wie bei `fx-catalog`. Ob die Parameterwerte eines Hacktribe-Presets
  geschützt sind, ist eine Rechtsfrage. **Offen.**
- Skalen-Intervalle und -Namen sind Fakten, frei schreibbar. Die 37 Groove-Vorlagen sind kreative Daten und nicht übernehmbar.
- Ein Weg ohne Kopie wäre wie bei `ht-osc` ein Bauschritt, der die Werte aus der Hacktribe-VSB des Nutzers liest. Der Bauschritt in
  `ht_osc.py` prüft gegen die VSB, er kopiert nicht. Ob das Lesen zur Bauzeit lizenzrechtlich reicht, ist **offen**.

Quelle: Messung 2026-11-10/hacktribe-extras-rot

## Unterschiede zwischen Hacktribe und rot

- **Diff (gemessen, Wortvergleich der beiden VSB):** unterhalb `0xC00A0000` unterscheiden sich Hacktribe und rot an 69 Stellen. Alle
  Zählstellen der Teile oben liegen darunter. Die übrigen Änderungen springen in Hacktribes eigenen ARM-Code ab `0xC0170000` (Filter,
  SysEx und anderes), Aufrufer `0xC0026450`, `0xC00265B0`, `0xC0026B00`, `0xC002B098`, `0xC002B294`, `0xC005F144`, `0xC006EAD4`,
  `0xC00702C0`, `0xC008374C`. Für Grooves und Skalen ist dieser Code nicht nötig (hergeleitet).
- **Freier Platz rot:** im Satz `blech.json` ist `FF` von `0xC013C0B0` bis `0xC014F000` (`0x12F50` Byte). Kein Patch-`ram` liegt dort,
  `ht-osc` beginnt bei `0xC014F000`. Im Hacktribe-Satz liegen dort Hacktribes Tabellen, ein Port wäre also nur für rot.
- **Freier Platz blau:** ab `0xC01217F4` rund `0x2E40C` Byte.

Quelle: Messung 2026-11-10/hacktribe-extras-rot

## Osterei auf der Seite VERSION

Im Emulator gebaut und geprüft (Hacktribe, rot, blau mit dem BLECH-Satz), **am Gerät nichts geprüft**. Code: `tools/patch/script_egg.s`,
Fälle `tools/emu/egg_cases.py` (Teil von `menu_cases`). Ob das Osterei hier dokumentiert bleiben soll, ist eine Entscheidung des Besitzers.

### Was passiert

- BLECH, Liste, Zeile VERSION, fünfmal MENU hintereinander: die Show startet. Viermal tut nichts. Jede andere Taste dazwischen (EDIT, eine
  andere Zeile) zählt von vorn, MENU auf einer anderen Zeile zählt nicht.
- Alle LEDs der Tasten, Encoder und Pads blinken 200 ms an, 200 ms aus. Pads und die Tasten mit zwei LEDs (PLAY, die Takte 1 bis 4)
  wechseln bei jedem An die Farbe: rot, blau, lila (beide), rot und so weiter. Die unteren RGB-LEDs bleiben, wie sie sind.
- Das Display-Licht läuft durch das Farbrad: ein Schritt von 96 alle 40 ms, eine Runde in 3,84 s, volle Sättigung und Helligkeit, über
  den Weg der Seiten DISPLAY (`look_hsv_rgb`, `menu_look_apply`).
- Der Bildschirm zeigt im Sekundenwechsel AUTISM groß und das Startbild (Bild 13, also Blechys Augen oder das eigene Bild des
  Startbild-Editors).
- EXIT: zurück auf VERSION, Licht und LEDs wie vorher. Beim ersten Mal steht zuerst zwei Sekunden `NEW SAMPLE 500` / `Unlocked` im
  Seitentext, spätere Male kommt die Meldung nicht. Vor der Show lädt das Ei das Sample auf Platz 500 ([Sample 500](#sample-500)). Wechselt die Firmware selbst den Bildschirm (eine ihrer Tasten), endet die Show wie
  mit EXIT, ohne Meldung.

### Lichtgrenze

- **Hergeleitet:** 2,5 Blitze pro Sekunde (200 ms an, 200 ms aus) liegen unter der Grenze von höchstens 3 pro Sekunde (WCAG 2.3.1,
  Three Flashes). Das Display-Licht blitzt nicht, es wechselt nur langsam den Farbton bei voller Helligkeit.
- **Gemessen (Emulator):** REC blinkt mit 2,5 pro Sekunde (Fall `egg_leds_blink_at_most_3_a_second`, 4 s in 50-ms-Schritten).
- **Gemessen:** mit 200 ms und dem normalen Budget von 16 LEDs pro Frame kam die Welle über alle 76 LEDs nicht rechtzeitig an (REC blieb
  einzelne Schritte durchgehend an, Pad 1 übersprang Farben, Fall `egg_pads_red_blue_purple`). Während der Show schickt
  `script_led_flush` deshalb bis zu 32 LEDs pro Frame, danach wieder 16. 76 LEDs brauchen so 3 Frames pro Wechsel.
- **Offen:** am Gerät ansehen, ob die Welle über das Panel stört.

Siehe auch [Barrierefreiheit](../barrierefreiheit.md).

### Wo die Freischaltung liegt: Globals-Byte 251 (Flash `0x2300F7`)

- **offline:** die Freischaltung steht im Globals-Block bei `0x230000` (256 Byte, Marke `GLED` bei `+0xFC`). Die Firmware speichert ihn
  selbst über `0xC004C1B4`: ein Löschen und 16 Seiten des 4-KiB-Sektors, beim Ausschalten (`0xC0038B4C`), bei WRITE auf Global, bei SysEx
  `0x51` und bei Import All Pattern ([Globals](../messungen/2026-10-13-globals-zurueckgesetzt.md)). Laden prüft nur `GLED`.
- **offline:** BLECH schreibt selbst nichts in den Flash. Es setzt nur das Byte im RAM-Objekt hinter `*0xC0691324`, Byte 251 (im Flash
  Byte 247, `0x2300F7`). Der Wert `0x5A` heißt frei. Gleicher Weg wie Init-Pattern (247), letztes Pattern (248, 249) und Startlicht (250).
  Kein zusätzliches Löschen, kein zusätzlicher Schreibvorgang.
- **gemessen:** die Bytes 44 bis 251 ändert kein Menü der Firmware, die Vorgabe ist 0 ([Global-Felder](../messungen/2026-10-14-global-felder.md)).
- **gemessen:** SOFTWARE UPDATE schreibt nur `0x020000` bis `0x220000`, die Globals bleiben gleich: die Freischaltung überlebt ein Update.
- **gemessen (Emulator, alle drei Builds):** nach der Show und dem Ausschalten steht im Flash `0x2300F7 = 0x5A`, nach dem Neustart ist Byte
  251 wieder `0x5A` (Fälle `egg_unlock_kept_in_the_flash`, `egg_unlock_survives_a_restart`). Blau hat dieselbe Lage (für Byte 250 gemessen,
  [Startlicht](../messungen/2026-10-29-hintergrundlicht-beim-start.md)).
- **hergeleitet, Grenzen:** die Freischaltung landet erst beim Ausschalten oder bei WRITE auf Global im Flash. Strom weg ohne Ausschalten
  verliert sie. Import All Pattern, SysEx `0x51` und FACTORY RESET schreiben den ganzen Block neu, danach ist sie weg.
- **AUTO SAVE (offline):** AUTO SAVE schreibt beim Verlassen von GLOBAL PARAMETERS den ganzen Global-Block, wenn ein Byte vom
  gespeicherten Stand abweicht, Byte 251 gehört dazu. Ist das Ei schon freigeschaltet, landet die `0x5A` dadurch früher im Flash. Zurück
  auf 0 setzt AUTO SAVE das Byte nie. `autosave_leave` beendet eine laufende Show vorher, damit die Farbe der Show nie in die
  Einstellungsdatei kommt (Fall `egg_auto_save_keeps_the_show_out`, gemessen im Emulator).

### Sample 500

Jede Show lädt zuerst das Sample BLECH auf Platz 500 (Index 499), wenn es dort nicht schon liegt. Rot und Hacktribe, Patch
`egg-sample` (`tools/patch/egg_sample.py`), Fälle `egg_sample_*` in `tools/emu/egg_cases.py`. Blau bekommt kein Sample, das Ei schaltet
dort frei wie vorher.

- **Klang:** `data/egg/blech.wav`, eigene Aufnahme des Projekts (keine Korg-Daten, siehe `NOTICE`): mono, 32 kHz, 16 Bit, 1 s, 64.000
  Byte PCM. Im Image liegt es als 4-Bit-IMA-ADPCM, 16.000 Byte. Der Builder kodiert die WAV bei jedem Bau neu.
- **Platz im Image:** kein freier Bereich des Satzes ist groß genug, also verteilt der Builder die Bytes auf mehrere freie Bereiche. Eine
  Tabelle vor dem Code nennt jedes Stück (Adresse, Länge), der Decoder läuft sie der Reihe nach ab und nimmt seinen Zustand mit. Code,
  Tabelle und Sample-Kopf liegen bei `0xC01AD200` (beide Builds gleich, der Einsprung für die Laufzeit), auf Hacktribe 1056 Byte und 11
  Stücke in 11 Bereichen (`0xC01AD620`, `0xC014F000`, `0xC01A4080`, `0xC01A3220`, `0xC0181A50`, `0xC018BF90`, `0xC01AC840`, `0xC0183490`,
  `0xC01885D0`, `0xC018FF00`, `0xC01AC620`), auf rot 872 Byte und 2 Stücke (`0xC01AD568`, `0xC0145E40`). Den Bereich von lang-de
  (`0xC016DC00` bis `0xC0170000`) nimmt er nie. Alle Stücke sind Änderungen des Patches, die Überlappungsprüfung des Satzes
  (`test/patch-ram.test.mjs`) schlägt also an, sobald ein anderer Patch in eines hineinwächst.
- **Kein reservierter Speicher.** Beim Laden nimmt der Code den Arbeitspuffer der Firmware (`0xC00369F0`, wie TURN MONO), dekodiert
  hinein, legt dahinter einen Sample-Datensatz (1172 Byte, Felder wie beim Import einer WAV) an und ruft den Import der Firmware
  (`0xC004EDF0`) wie der Lader für eine Datei aus `e2sSample.all`. Danach schreibt der DSP-Schreiber (`0xC004EF28`) das PCM an die Adresse,
  die der Import vergeben hat. Name `BLECH`, Kategorie User (Hacktribe zeigt `[Wave]`), One Shot, 32.000 Hz.
- **Wann nicht geladen wird:** liegt auf 499 schon ein geladenes Sample (das vom letzten Mal oder eines aus `e2sSample.all`), lädt
  der Code nichts und die Show läuft. Läuft der Sequencer oder ist SAMPLE EDIT beschäftigt, steht `NEW SAMPLE 500` / `stop PLAY` auf der
  Seite. Hat der DSP-Speicher weniger als 64.000 Byte frei (`0xC004E218`), steht vier Sekunden `NOT ENOUGH STORAGE` / `free up space` /
  `and try again` (deutsch `ZU WENIG SPEICHER` / `Platz schaffen` / `und neu versuchen`). In beiden Fällen läuft keine Show, es wird nichts
  geladen und Byte 251 bleibt, wie es war. Fünfmal MENU auf VERSION versucht es erneut.
- **Abspielen:** die Stimme fragt den Platz über `0xC0099788` ab, dort geben 421 bis 499 nichts. Auf Hacktribe ersetzt `egg-sample` das
  `cmp r0, #0x1A4` bei `0xC00997A4` durch `egg_voice`, das 499 durchlässt. Auf rot sitzt dort schon `ho_voice` von `ht-osc`, das jetzt
  zusätzlich 499 durchlässt. Ein leerer Platz 499 gibt weiter nichts.
- **gemessen (Emulator, Hacktribe und rot):** kein Platz: Meldung, Byte 251 unverändert, Zeiger `0xC00F9C80` unverändert, nichts geladen,
  kein DSP-Schreiben, nach 4 s wieder VERSION (`egg_sample_no_room_message_and_stays_locked`, `egg_sample_no_room_message_ends`). Danach
  mit Platz: Name `BLECH`, geladen, 64.000 Byte, 32.000 Hz, Zeiger um 64.000 weiter, Byte 251 `0x5A` (`egg_sample_retry_loads_the_sample`).
  Das PCM im DSP (Bild des DSP-Modells) ist Wort für Wort das des Python-Referenzdecoders (`egg_sample_pcm_in_dsp_is_the_decoded_sample`),
  die Stimme findet 499, 498 bleibt leer (`egg_sample_voice_finds_slot_500`). Die nächste Show lädt nichts nochmal
  (`egg_sample_later_shows_load_nothing`).
- **gemessen (Unicorn):** der ARM-Decoder liefert in beiden Layouts dieselben 32.000 Werte wie der Python-Decoder
  (`tools/patch/test_egg_sample.py`).
- **Bei jedem Start:** ist das Ei freigeschaltet (Byte 251 = `0x5A`), lädt der Start BLECH wieder auf 499, gleich nach `e2sSample.all`
  und der BLECH-Bibliothek (`egg_sample_boot` in `tools/patch/script_egg_sample.s`, aufgerufen aus `script_card_hook` bei `0xC0038D68`).
  Reicht der Platz nicht, lässt der Start es still aus, ohne Meldung. Mit gehaltenem EXIT beim Einschalten lädt er nichts.
- **Nie in `e2sSample.all`:** das Sample steht nur im DSP-Speicher und kommt bei jedem Start neu aus dem Image, die Datei soll es nicht
  weitergeben. BLECHs automatisches Speichern und der Sample-Swap schreiben nur 500 bis 998, 499 gehört nicht dazu. EXPORT ALL SAMPLE fragt
  `0xC004EBD4` für jeden Platz zweimal, bei `0xC0039EE8` (Index der Datei) und bei `0xC003A020` (die Samples). Beide Aufrufe gehen über
  `egg_export`, das für 499 "nichts" antwortet, solange dort das Sample des Eis liegt (gleiche DSP-Adresse wie beim Laden in diesem Start).
  Ein eigenes Sample auf 499 exportiert die Firmware wie vorher. Die vorhandene Ausnahme für DSP-Einträge (Wellen-Nummer bis `0x31`)
  passt hier nicht, weil das Sample des Eis ein echter Import ist.
- **gemessen (Emulator, Hacktribe und rot):** gesperrter Start lädt nichts (`egg_sample_locked_start_loads_nothing`), Export lässt 499
  aus, Index von 499 ist 0 (`egg_sample_export_leaves_it_out`), freigeschalteter Start lädt BLECH, PCM gleich
  (`egg_sample_unlocked_start_loads_it`), voller Speicher beim Start: nichts geladen, keine Meldung
  (`egg_sample_full_start_skips_it_silently`). Mit BLECH-Bibliothek: 499 hinter der Bibliothek geladen
  (`egg_sample_unlocked_start_loads_it_behind_the_library`), Speichern von 502 lässt 499 aus (`egg_sample_saving_another_slot_leaves_it_out`).
- **offen:** am Gerät nicht gehört (Klang, Tonhöhe bei 32 kHz, Lautstärke). Nicht geprüft: WRITE und DELETE in SAMPLE EDIT auf Platz 500.
- **Blau (nicht gebaut):** keine Nutzer-Samples. Möglich wäre es über einen der elf doppelten Einträge der Oszillatorliste (409 Einträge
  zu 32 Byte bei `0xC00BEB48`, PCM ab Wellen-Nummer `0x32`), das PCM mit dem DSP-Schreiber `0xC00105A4` hinter das Ende der Bank, dazu
  die Tabellen MSVS, MSPR, MSRL und SMPR ([Synth-Samples](../messungen/2026-10-15-synth-samples.md)). Nur die ARM-Seite ist im Emulator
  gezeigt. Offen und nur am Gerät prüfbar: ob der DSP von dort spielt, wo sein Speicher endet, welche Tonhöhe.

Quelle: Messung 2026-11-29/egg-sample (Emulator, `egg_cases.py` und `test_egg_sample.py`)

Quelle: Messung 2026-11-09/osterei-version

## DRAW WAVE: Sample 499

Rot und Hacktribe mit dem BLECH-Satz, im Emulator gebaut und geprüft, **am Gerät nichts geprüft**. Code: `tools/patch/script_paint_osc.s`
(Start, Eingabe, Bild, LED), `tools/patch/script_paint_render.s` (Rechnung), Referenz `tools/patch/paint_osc.py`; in `egg_sample.py` der
Durchlass der Stimme, das Auslassen beim Export und der Sprung beim Import; Fälle `tools/emu/paint_osc_cases.py`.

- **Platz:** Index 498 (Anzeige 499), Name `DRAWN WAVE`, Kategorie User. Der Start lädt ihn direkt nach dem Sample des Ostereis über den
  Import der Firmware (`0xC004EDF0`), wie `egg_load`: 512 Samples (1024 Byte PCM) als Loop von 0 bis 1024, Periode `0x2A3C`, Grundton
  C bei Note 60. Kein Laden mit EXIT beim Einschalten, nicht ohne den Patch `egg-sample` (die Stimme findet 498 nur mit ihm), nicht wenn
  die beim Start geladenen Samples schon in den festen Platz reichen.
- **Fester Platz im DSP-Speicher:** die obersten 1024 Byte, `0x1C65AC0` bis `0x1C65EC0`. Korgs freier Speicher (`0xC004E218`) ist das
  Literal `0x1C65EC0` bei `0xC004E238` minus dem Zeiger `0xC00F9C80`, auf rot und Hacktribe gleich (Quelle: Messung im Image); die
  Laufzeit senkt das Literal um 1024. So kommt kein Import, keine Aufnahme und kein Lader dorthin, und DRAWN WAVE hängt nie hinter dem
  letzten Sample: ein gleich langer Import in das letzte Sample ersetzt es wieder an seiner Stelle (gemessen, Emulator: vorher landete er
  hinter DRAWN WAVE und ließ ein Loch). Der Sample-Swap hält den Platz frei, weil die Metadaten von 498 ihn als belegt führen.
- **Ein eigenes Sample auf 499 gewinnt:** liegt der Platz schon geladen, oder steht er im Kopf von `e2sSample.all`, den der Sample-Swap
  bei `0xC2768000` behält (Samples, die das erste Pattern nicht spielt, lädt der Swap erst später), lädt DRAW WAVE nichts und SHIFT +
  Touchpad bleibt der Firmware.
- **Die Welle steht im Pattern:** Byte `0x3B03` 1 heißt gemalt, die 128 Punkte (je ein Byte, 128 die Mitte) stehen ab `0x3B04` (0 bis 63)
  und ab `0x3B82` (64 bis 127, hinter der Sync Group bei `0x3B80`). Ein Pattern ohne gemalte Welle spielt den Sinus. WRITE speichert die
  Punkte mit dem Pattern. Jeden Frame vergleicht `paint_frame` die Punkte des laufenden Patterns mit den zuletzt gerechneten; bei einer
  Änderung (Malen, Patternwechsel) rechnet es den Loop neu und schreibt ihn mit `0xC004EF28` an seine DSP-Adresse.
- **Rechnung:** Harmonische 1 bis 32 der 128 Punkte (DFT mit Viertelwellen-Sinustabelle, 129 Werte), wieder über 512 Samples summiert,
  auf Spitze 32393 skaliert. Kein Gleichanteil, nichts über der 32. Harmonischen, also keine Aliasing-Kanten. Nur 32-Bit-Produkte.
- **Malen:** SHIFT halten, wenn der gewählte Part 499 spielt, zeigt auf dem Hauptbildschirm die Welle. Eine Berührung, die mit gehaltenem
  SHIFT beginnt, malt: X 0 bis 1023 durch 8 ist der Punkt, Y durch 4 der Wert, die Punkte zwischen zwei Positionen auf einer Geraden.
  Den Strich beginnt die Taste TOUCHPAD oder die erste Position, je nachdem, was zuerst kommt. Von der Berührung erreicht nichts die
  Firmware, weder die Taste noch X oder Y, und Master FX bleibt danach nicht berührt (gemessen, Emulator: das Berührt-Byte `+0x40` des Patterns,
  die Lage und die DSP-Übertragungen bleiben gleich, auch wenn eine Position vor der Taste kommt oder die Taste fehlt, Fall
  `case_touch_order`). Eine Berührung, die ohne SHIFT begann, bleibt bis zum Loslassen bei der Firmware, auch wenn SHIFT dazukommt; sie
  bekommt das Loslassen, Master FX lässt los. SHIFT los gibt den Bildschirm der Firmware zurück (`UI_REDRAW_AT`). Die SHIFT-LED blinkt,
  solange der gewählte Part 499 spielt. Spielt er etwas anderes oder ist SHIFT nicht gehalten, bleibt das Touchpad der Firmware.
- **Zufallswelle:** SHIFT halten + TAP, wenn der gewählte Part 499 spielt, würfelt 8 Stufen aus einem xorshift32, dessen Zustand von Druck zu
  Druck weiterläuft und bei jedem Druck den Zähler `0x01F0D010` (Timer3) aufnimmt, wie `dice.py`: auch zwei Drücke beim selben Stand
  des Zählers geben zwei Wellen (gemessen, Emulator, Fall `case_random`). Die Stufen verbindet es gerade über je 16 Punkte, der letzte
  Abschnitt zurück zur ersten Stufe, damit der Loop ohne Sprung schließt. Kopf `0x3B03` wird 1, WRITE speichert die Welle wie eine gemalte. TAP erreicht dabei die Firmware nicht, auch das
  Loslassen nicht. Spielt der Part etwas anderes, bleibt SHIFT + TAP die BPM-Seite der Firmware. Das Wellenbild nutzt die Zeilen 0 bis
  54 und schreibt darunter "TAP: RANDOM" (deutsch "TAP: ZUFALL").
- **OSC EDIT = Helligkeit:** spielt der gewählte Part 499, heißt das Wertefenster von OSC EDIT "WAVE BRIGHT" (deutsch "HELLIGKEIT") und
  zeigt 32 bis 1: `32 - OSC EDIT * 31 / 127` Harmonische bleiben, die darüber fallen weg (`paint_bright`, Referenz `paint_osc.bright`).
  Die Rechnung nimmt den Wert des gewählten Parts, sonst des ersten Parts auf 499. Der Wert steht wie immer im Part (Byte 11) und kommt mit
  WRITE ins Pattern. Die Firmware nutzt OSC EDIT bei Samples als Startpunkt, ab 65 rückwärts; auf 499 machte das den Loop ab 65 stumm
  (gemessen mit Korgs DSP-Code). `paint_frame` setzt darum im Namenseintrag von 498 Byte `0x19` auf 0: die Stimme nimmt dann Byte `0x18`
  (Start 0, vorwärts) statt OSC EDIT (`0xC00998E8`, gemessen: Byte `0x3E` der Stimme bleibt 0).
- **Anzeige:** ohne SHIFT zeichnet DRAW WAVE nichts, das Display zeigt den Bildschirm der Firmware wie immer. Nur solange SHIFT gehalten
  ist und der gewählte Part 499 spielt, steht dort die Welle. Mit SHIFT auf einem Part mit anderem Sample bleibt der Bildschirm der
  Firmware (gemessen: 0 Byte des Displays ändern sich, mit 499 589 Byte, nach SHIFT los wieder Byte für Byte der Bildschirm davor).
- **EXIT + Pad und Neuladen:** EXIT + Pad setzt nur die Klangbytes des Parts auf den gespeicherten Stand (Part-Bytes 2 bis `0x2F`,
  [EXIT-Shortcuts](../messungen/2026-10-19-exit-shortcuts.md)). Die Welle gehört dem Pattern, nicht einem Part, sie bleibt dabei wie
  gemalt. Lädt die Firmware das Pattern neu (gestoppt, PATTERN CONFIRM aus, Rad einen weg und zurück), kommt die mit WRITE gespeicherte Welle zurück, im Pattern und im
  DSP-Speicher (gemessen, Fall `case_reset`).
- **SAMPLE EDIT** zeigt 499 nicht, wie das Sample 500 des Eies: der Test der Firmware, ob ein Platz ein Sample hält (`0xC007DEAC`), sagt
  für 498 nein, solange DRAWN WAVE dort liegt (gemessen: die Firmware selbst sagt 1, mit dem Haken 0, Fall `case_sample_edit`). So kann
  niemand den Loop dort als eigenes Sample in `e2sSample.all` speichern.
- **Start:** `paint_boot` legt nur den stillen Loop an, gerechnet wird erst nach dem Hauptbildschirm. Gemessen (Emulator, rot): 32.327
  Befehle mit Import und DSP-Schreiben, der Hauptbildschirm kommt 0,14 ms später als ohne `paint_boot`.
- **gemessen (Emulator, `shift_touch_probe`):** SHIFT + Touchpad hat auf Hacktribe 2.02, rot 2.02 und beiden BLECH-Builds keine eigene
  Funktion: in Boot, MASTER FX, TOUCH SCALE und GATE ARP sind Pattern-Bytes, DSP-Transfers, Modus, MFX und Bildschirm mit und ohne SHIFT
  gleich (nur die WRITE-LED atmet anders). Solange SHIFT gehalten ist, zeichnet die Firmware nichts (0 Byte des Displays geändert,
  Bildschirm 1, keine LED). Grenze: Sequencer gestoppt, Startpattern, Hauptbildschirm; nicht mit laufendem Sequencer oder MFX HOLD.
- **gemessen (Emulator, `paint_osc_cases.py`, rot und Hacktribe):** Start lädt 498 mit dem Sinus der Referenz im DSP-Speicher, EXIT beim
  Einschalten lässt 498 leer, ein Nutzer-Sample auf 498 bleibt, Malen setzt die Punkte wie die Referenz und das Bild folgt, MFX-Bytes und
  DSP sehen nichts außer dem neuen Loop, SHIFT los zeigt wieder den alten Bildschirm, anderer Part oder ohne SHIFT geht zur Firmware, der
  gewählte Part zählt (`0xC06B2428`), die SHIFT-LED blinkt nur auf 499, WRITE und Neustart rendern die Punkte, IMPORT SAMPLE springt
  über 499 und 500 (in beide Richtungen und bei schnellem Drehen, `paint-osc:import-schneller-dreh`), EXPORT ALL SAMPLE schreibt 498 nicht (`ht_osc_cases.py`), das OSC-Rad hält auf 499.
- **gemessen (Unicorn, `test_paint_osc.py`):** die ARM-Rechnung ist bitgleich zur Referenz, 444.888 Befehle für den Sinus.
- **gemessen (Korgs DSP-Code im Blackfin-Worker, `paint_osc_dsp_cases.py`, rot und Hacktribe gleich):** Part 1 über das OSC-Rad auf
  499, Pad 1: die Stimme liest den Loop bei `0x1C65AC0`, der Ton ist 262,11 Hz. Die Stimme bekommt als Loop die Adresse des letzten
  Samples (`0x3FE` bei 1024 Byte) und spielt genau so viele Byte, also 511 der 512 Samples. Mit dem Schritt aus `0x2A3C`
  (2,7904 Samples je Frame bei Note 60) gibt das 48000 × 2,7904 / 511 = 262,11 Hz, 3,2 Cent über C4 (261,63 Hz); es bleibt C.
  Naht: nach einer Sinus-Anpassung bleiben -50 dB Rest, mit einem Sprung an der Naht -16 dB; größte zweite Differenz 0,013 der
  Amplitude gegen 0,74 mit Sprung, kein Klick. Das ausgelassene Sample 511 macht nur einen Phasenknick (Harmonische 2 um -50 dB).
  Live: bei gehaltener Note malt SHIFT + Strich eine Rechteckwelle, die Harmonischen des Ausgangs stimmen 30 ms nach dem letzten
  Punkt mit der Rechnung (3. -9,5 dB, 5. -14,1 dB, 7. -17,0 dB), der Pegel fällt dabei nicht ab. **SHIFT beendet die Note eines
  gehaltenen Pads**, auch in Korgs rot 2.02 ohne Patch, und SHIFT + Pad spielt nichts; eine Note per MIDI oder Sequencer läuft
  unter SHIFT weiter. Live hören beim Malen geht am Gerät also mit laufendem Sequencer oder MIDI, nicht mit gehaltenem Pad.
  Die Richtung der Y-Achse sagt der Emulator nicht: er nimmt die Rohwerte des Panels, wie sie kommen.
- **Code:** in der Laufzeit des Samplers, Rechnung 784 Byte (davon 260 Tabelle), Start 340, Frame mit Bild und LED 668, Eingabe mit
  Gerade 560, Datensatz 80. Code-Ende von MORE3 vorher `0xC0169DE4`, nachher `0xC016A7BC` (beide Builds, mit dem Test von SAMPLE EDIT).
  Dazu 1424 Byte RAM ab `0xC018F730`.
- **offen:** am Gerät: Richtung der Y-Achse, Blinken der SHIFT-LED, Bild beim Malen, ob SHIFT auch am Gerät die Note des Pads
  beendet. Tonhöhe, Naht und Klang beim Malen sind mit Korgs DSP-Code gemessen (oben).

Quelle: Messung 2026-11-29/draw-wave (Emulator, `paint_osc_cases.py`, `test_paint_osc.py`), 2026-12-10 DSP-Sim (`paint_osc_dsp_cases.py`)

## Offen am Gerät

- Klang der 11 Inserts und 4 Master auf rot (siehe Effekt-Katalog).
- Ein Hacktribe-Pattern mit Groove über 24 und Skala über 34 auf rot ohne Port: was passiert am Gerät.
- Akkordspiel der neuen Skalen mit Chromatics Akkordobjekt: welcher Pad welchen Akkord spielt.
- Osterei: Welle der LEDs am Panel, Verhalten der Freischaltung am Gerät.
- DRAW WAVE: Y-Richtung, SHIFT-LED, Bild beim Malen, SHIFT mit gehaltenem Pad (Tonhöhe, Naht und Klang im DSP-Sim gemessen).
