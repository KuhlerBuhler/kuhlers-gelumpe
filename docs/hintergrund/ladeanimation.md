# Eigene Ladeanimation: das Dateiformat

Die Ladeanimation ist das Bild, das die Firmware beim Laden der Samples zeigt (zuerst [Blechy](../glossary.md#blechy), die eigene
Figur des Projekts). Gebaut sind Kodieren, Dekodieren, Prüfen
(`src/loading-anim.mjs`), der Dekoder in Python für die Emulator-Fälle (`tools/patch/loading_anim.py`), ein GIF-Dekoder für
den Import (`src/gif.mjs`) und das Abspielen in der Firmware (`tools/patch/load_bar.py`, Hacktribe, rot und blau). Die Datei liegt
auf der Karte, `KORG/blechtribe/Media/loading.blla`, die Firmware liest sie bei jedem Start (siehe unten). Die App
macht die Datei im Bereich Design und schreibt sie auf die Karte oder als Download.

## Bilder

Ein Bild ist der Frame-Buffer, wie ihn der Ladebalken heute zeichnet (`tools/patch/load_bar.py`): 8 Seiten zu 128 Byte,
Bit 0 ist die oberste Zeile einer Seite, ein gesetztes Bit leuchtet auf dem invertierten Display (DISPLAY INVERT ON).
Ist DISPLAY INVERT (BLECH-Menü, Display umkehren) aus, invertiert der Patch das Bild selbst, wie heute.

`pixelsToFrame` wandelt Pixel in der Form des Startbilds (Zeile für Zeile, 1 = gezeichnet, also dunkel, wie `toMono`
sie liefert) in so ein Bild: Bits gespiegelt und invertiert gegenüber `pixelsToSplash`.

## Aufbau

Alle Zahlen little endian.

| Offset | Größe | Inhalt |
|---|---|---|
| 0 | 4 | `BLLA` |
| 4 | 1 | Version, 1 |
| 5 | 1 | Schleife ab Prozent: 0 heißt, sie spielt, wenn der Fortschritt steht; 1 bis 100 heißt, ab diesem Prozent |
| 6 | 2 | N, Fortschritts-Bilder (mindestens 1, Bild 0 mitgezählt) |
| 8 | 2 | M, Schleifen-Bilder |
| 10 | 2 | Offset der Listentabelle (heute 1040) |
| 12 | 2 | Größe der Datei |
| 14 | 1 | Einstellungen: Bit 0 keine Schleife, Bit 1 aus (das Fenster der Firmware), Bit 2 Blechy statt der Datei |
| 15 | 1 | nur für die [Ausschaltanimation](#ausschaltanimation): Dauer in Zehntelsekunden, 1 bis 30; 0 oder mehr als 30 heißt 3 Sekunden. In der Ladeanimation 0 |
| 16 | 1024 | Bild 0, voll |
| Tabelle | 2 je Liste | N - 1 + M Offsets ab Dateianfang: erst Fortschritt 1 bis N - 1, dann Schleife 0 bis M - 1 |

Eine Liste ist ein u16 mit der Anzahl Läufe, danach die Läufe. Ein Lauf ist ein u16-Kopf (Bits 0 bis 9 Offset im Bild,
Bits 10 bis 15 Länge minus 1, also 1 bis 64 Byte), danach die neuen Bytes. Läufe und Listen liegen ohne Ausrichtung,
gelesen wird byteweise (`ldrb`).

## Was die Listen bedeuten

- Fortschritts-Bild k ist Bild k - 1 mit Liste k darübergeschrieben. Die Firmware geht nur vorwärts: vom zuletzt
  gezeigten Bild bis zum Ziel wendet sie die Listen nacheinander an.
- Schleifen-Bild j ist das gerade gezeigte Fortschritts-Bild mit Schleifen-Liste j darübergeschrieben. Schleifen-Listen
  sind gegen Bild 0 gerechnet (bei Schleife ab Prozent P gegen das Fortschritts-Bild von P) und bauen nicht aufeinander auf. Die Firmware kopiert in jedem Rahmen ihren
  Fortschritts-Puffer ins Display und schreibt die Schleifen-Liste darüber; der Puffer selbst bleibt unberührt. So
  braucht die Schleife keinen zweiten Puffer, kann an jedem Fortschritts-Bild beginnen und zurück zum Fortschritt geht
  ohne Rest. Folge: Bytes, die im Schleifen-Bild gleich Bild 0 sind, zeigen das aktuelle Fortschritts-Bild.

## Warum Läufe statt Paaren

Ein Paar (Offset u16, Wert u8) kostet 3 Byte je geändertem Byte. Animationen ändern meist zusammenhängende Spalten einer
Seite, ein Lauf kostet dort 2 Byte Kopf plus 1 Byte je Wert. Ein einzelnes gleiches Byte zwischen zwei Änderungen
schreibt der Encoder mit (1 Byte statt 2 für einen neuen Kopf). Ein voll invertiertes Bild kostet so 16 Läufe zu
66 Byte, 1058 Byte mit Zähler, statt 3074. Das Dekodieren in ARM bleibt kurz: zwei `ldrb`, `orr`, Länge per `lsr #10`,
Offset per `bic`, dann eine Kopierschleife. 10 Bit Offset heißt: ein Offset über 1023 lässt sich gar nicht schreiben,
geprüft wird nur, dass der Lauf nicht über Byte 1023 hinaus schreibt.

## Welches Bild wann

Der Fortschritt läuft in Promille p (0 bis 999, 1000 erst wenn der Loader fertig ist). Das Ziel ist Fortschritts-Bild
p * (N - 1) / 1000, abgerundet (`progressIndex`, `loading_anim.progress_index`): das letzte Bild also erst am Ende.
Gezeigt wird höchstens ein Bild weiter als das letzte, ein neues Bild höchstens alle 50 ms (`load_bar.FRAME_MS`). Das
Bild springt also nie, auch nicht, wenn das Laden springt: Sample Swap lädt beim Start nur die Samples des Patterns,
dann ist der Loader nach wenigen Prozent fertig und die Animation läuft ihm hinterher. Die Zahl im Bild ist Teil des
Bildes und folgt damit auch dem gezeigten Bild, nicht dem echten Wert. Ein Durchlauf von Blechy (101 Bilder) dauert so
mindestens rund 5 Sekunden.

Die Schleife spielt nach Zeit, ein Bild alle 96 ms, und beginnt jedes Mal bei ihrem ersten Bild: mit Byte 5 = P, sobald
der Fortschritt und das gezeigte Bild bei P Prozent sind, und beim Fertig; mit Byte 5 = 0, wenn der Fortschritt und das
gezeigte Bild 500 ms standen (`load_bar.STALL_MS`).

Ist das Laden fertig, bevor die Animation durch ist, bleibt sie über dem Hauptbildschirm stehen und läuft bis zum letzten
Fortschritts-Bild weiter, im selben Takt wie beim Laden. Nach dem Laden geht sie je Schritt bis zu (N + 98) / 100 Bilder
weiter, abgerundet: bei Blechy (N = 101) eines, bei 301 Bildern drei, so sind es höchstens 100 Schritte. Der Hauptbildschirm
kommt, wenn das letzte Fortschritts-Bild stand: 50 ms ohne Schluss-Schleife, 1 Sekunde (`load_bar.END_MS`), wenn die Datei
eine Schleife ab P Prozent hat (das Finale), die dann über dem letzten Bild spielt. Eine Schleife beim Warten (Byte 5 = 0)
ist keine Schluss-Schleife. Das Laden selbst wartet nicht, nur der Wechsel des Bildes. Länger als 12 Sekunden nach dem
Laden hält die Animation den Hauptbildschirm nie (`load_bar.HOLD_MS`), dann kommt er, auch wenn noch Bilder fehlen. Endet
der Loader mit einem Fehler (Kartenfehler), geht die Animation, sobald der Hauptbildschirm kommt. EXIT beim Einschalten und
das Boot-Menü bleiben, wie sie sind.

Solange die Animation spielt, auch über dem Hauptbildschirm, tun Tasten, Rad, Regler, Pads und Touchpad nichts: der
Eingangsfilter der Script-Laufzeit fragt `lb_input` (Eintrag +12), sobald die Fragen des Starts (Boot-Menü, Ordner
übernehmen, SAVE TO FLASH?) die Nachricht nicht genommen haben. So öffnet sich kein Menü unter der Animation. Eine Taste oder
ein Pad, das unter der Animation gedrückt wurde, bleibt danach ohne Wirkung, bis es losgelassen ist; das Touchpad ebenso,
solange die Berührung dauert. MIDI über DIN und USB tut in der Zeit nichts (`lb_midi`, im MIDI-Task an `0xC002B28C`, auf der blauen `0xC00283F8`, vor der
Verarbeitung einer Nachricht), nur SysEx geht weiter: über SysEx spricht die App mit dem Gerät, es öffnet keinen Bildschirm.
Die Ein/Aus-Taste ist ausgenommen: beim Laden schaltet sie nach 7 Sekunden Halten aus, ab dem Hauptbildschirm schaltet die
Firmware selbst aus und speichert dabei die Global-Werte. Quelle: Messung (Emulator, `loadbar_cases.case_input_locked`), am
Gerät nicht gemessen.

Zeiten mit Blechy auf Hacktribe, Quelle: Messung (Emulator, `loadbar_cases.case_paced`), am Gerät nicht gemessen: ein Bild
alle 80 ms (der Frame kommt alle 40 ms, ein neues Bild höchstens alle 50 ms). Mit Sample Swap (16 von 200 Samples) ist
das Laden nach 2,5 s fertig, bei Bild 25; der Hauptbildschirm kommt bei 2,6 s, die Animation läuft bis Bild 100 (8,4 s),
das Finale spielt 1,04 s darüber, bei 9,5 s ist der Hauptbildschirm zu sehen. Bei langsamem Laden (16 Samples zu 40 s)
hält das Finale den Hauptbildschirm 1,03 s auf.

## Ohne Karte und auf der blauen

Ohne Karte oder ohne `e2sSample.all` lädt Korgs rote Firmware ihre Samples aus dem Flash, die blaue lädt ihre Wellen immer
aus dem Flash, mit und ohne Karte, und ihre eigenen Samples aus `e2sSample.all` mitten in diesem Laden. Beides läuft vor dem
Scheduler, also bevor die Oberfläche ihre Rahmen zeichnet. Die Animation spielt dort nach denselben Regeln wie oben: das
Startbild steht noch 80 ms nach dem Beginn des Ladens (`START_MS`), dann kommt das erste Bild, ein neues Bild höchstens alle 50 ms, Schluss-Schleife, Halten über dem Hauptbildschirm,
EXIT beim Einschalten lässt alles wie bei Korg. Hacktribe lädt ohne `e2sSample.all` nichts aus dem Flash, dort gibt es
nichts zu zeigen.

Wie: `bar_load` ersetzt den Aufruf des Flash-Laders im Start (rot `0xC002AE90`, blau `0xC0028080`). Korgs eigener Balken
meldet seinen Fortschritt über zwei Starts (0 bis 50 und 50 bis 100 Prozent) und seine Schritte; diese vier Aufrufe gehen
an `bar_init` und `bar_step`, die daraus Promille machen und statt des Balkens das Bild der Animation senden, alle 10 ms
höchstens einmal. Die Zeit vor dem Scheduler kommt aus dem Timer 64P3 (TIM12, `0x01F0D010`, 150 Zählschritte je
Mikrosekunde), denn der Tick des Betriebssystems steht dort noch; nach dem Laden läuft dieselbe Uhr mit dem Tick weiter
(`C_OFF`). Auf der blauen zählen die eigenen Samples mit: der Fortschritt teilt durch das Gewicht des Flash-Ladens plus die
Größe von `e2sSample.all`, die `user_samples` nach jedem Block meldet (`bar_progress`, Einsprung am Anfang des Abschnitts).
Quelle: Messung im Emulator; am Gerät nicht gemessen, ob der Timer vor dem Scheduler genauso läuft (abgeleitet: die
Firmware wartet beim Laden selbst über ihn, `0xC0011FF8`).

Auf der roten liest der Start ohne `e2sSample.all` die Karte nicht vor dem Scheduler (dort hängt das Lesen, siehe unten),
also spielt dann Blechy, auch wenn `Media/loading.blla` auf der Karte liegt. Die blaue liest die Datei am Beginn des
Flash-Ladens (`bar_card`, rund 26 ms mit dem Einbinden der Karte, Quelle: Messung im Emulator). Während der Start
dabei auf die Karte wartet, hält die Oberfläche ihren ersten Bildschirm zurück, bis das Flash-Laden durch ist (`ui_gate` an
`0xC00282E0`), wie in Korgs Ablauf: so zeigen die LEDs des Parts, etwa MFX SEND, das Pattern, das der Start danach
einsetzt (Quelle: Messung im Emulator, `plugin_api23:mfxSend_like_the_key`). Das Fenster der blauen für ein
übersprungenes eigenes Sample wartet deshalb, bis die Bildschirme der Oberfläche stehen (`ui_built` an `0xC0028324`),
und geht dann auf (Quelle: Messung im Emulator, `user_samples_cases`, Fälle `window_*`).

Zeiten im Emulator (Quelle: Messung, `loadbar_cases.case_no_card`, `loadbar_synth_cases`, `splash_cases`): dort ist das
Flash-Laden nach etwa 1 ms durch, das erste Bild kommt deshalb erst mit den Rahmen der Oberfläche. Rot ohne Karte steht das
Startbild von 91 bis 433 ms, Hauptbildschirm nach 634 ms, mit 350 Wellen im Flash nach 3,2 s; blau ohne Karte erstes Bild
nach 312 ms, mit Karte nach 352 ms. Mit Karte und `e2sSample.all` steht das Startbild auf der roten bis 482 ms. Wie lange
das Flash-Laden am Gerät dauert, ist nicht gemessen.

Nach dem Wechsel auf den Hauptbildschirm zeigt der Emulator 40 bis 100 ms lang Mischbilder, Quelle: Messung (Emulator,
PR #859), am Gerät nicht gemessen. `loadbar_cases.py` lässt dafür bis 150 ms nach dem Hauptbildschirm Bilder zu, die
keines der Animation sind.

## Prüfung vor dem ersten Bild

Was die Firmware prüft (`validateAnimation`, `loading_anim.validate`), jede Abweichung heißt Standard-Blechy:

1. Magic `BLLA`.
2. Version 1, Schleife ab höchstens 100 Prozent.
3. Größe höchstens 16384 Byte (`MAX_BYTES`, Vorschlag, nicht gemessen).
4. N mindestens 1, die Tabelle liegt hinter Bild 0 und innerhalb der Datei.
5. Jede Liste und jeder Lauf liegt innerhalb der Datei, kein Lauf schreibt über Byte 1023 hinaus.

Die Prüfung läuft einmal über alle Listen, ihre Kosten wachsen höchstens mit der Dateigröße.

## In der Firmware

Der Bereich `0xC01A6000` bis `0xC01ADF00` ist `FF` in allen drei Abbildern (Sample Swap nutzt ihn nicht) und gehört auf allen
der Ladeanimation, auf der blauen an denselben Adressen (`load-bar-synth`, gebaut mit `load_bar.py --build synth`):

| Bereich | Inhalt |
|---|---|
| `0xC01A6000` bis `0xC01AA000` | RAM: die Datei von der Karte, 16384 Byte, beim Start gelesen; `FF` im Abbild |
| `0xC01AA000` bis `0xC01ABF00` | Standard-Blechy `assets/blechy/loading.blla` (7918 Byte), vom Patch geschrieben |
| `0xC01ABF00` bis `0xC01AC620` | Code: Prüfen, Abspielen, Zählen der Lesevorgänge (dahinter liegt ein Teil des Easter-Egg-Samples) |
| `0xC01AC800` + 0x40 | RAM: welche Animation, gezeigtes Bild, gelesene Bytes, Rate, gezeigter Fortschritt |
| `0xC01ACC00` + 0x400 | RAM: das Fortschritts-Bild auf dem Schirm |
| `0xC0181F00` + 0x60 | RAM: Zustand der Animation und ihrer Uhr |
| `0xC01D8000` bis `0xC01D8800` | Code für alle Builds: die Rahmen, die Uhr, das Laden aus dem Flash (`bar_load`, `bar_init`, `bar_step`, `bar_progress`), die Sperre der Eingaben (`lb_input`) und von MIDI (`lb_midi`); Einträge +0 `bar_progress`, +4 `validate`, +8 `apply` (die letzten beiden ruft die Ausschaltanimation) |
| `0xC01AD000` bis `0xC01AD200` | Code: die Datei von der Karte lesen, Byte 14 für das BLECH-Menü lesen und schreiben (Einträge +0, +4, +8), der Sprung zu `lb_input` für die Eingaben während der Animation (Eintrag +12), dazu `list_at` aus Platzgründen; ab `0xC01AD200` liegt das Easter-Egg-Sample |

## Von der Karte

`media_load` läuft im Start-Haken der Script-Laufzeit (`0xC0038D34`, vor dem Sample-Lader; vorher hängt das Lesen der
Karte), nur wenn ein Laden kommt. Es liest `Media/loading.blla` in den Slot. Ohne Datei spielt Blechy, eine ungültige Datei
heißt ebenfalls Blechy. Byte 14 entscheidet danach: Bit 2 spielt Blechy, Bit 1 lässt das Fenster der Firmware stehen,
Bit 0 lässt die Schleife weg. Das BLECH-Menü zeigt unter `CUSTOMIZATION -> SPLASH` die Zeilen `LOADING ANIM` (CARD,
BLECHY, OFF) und `ANIM LOOP` (ON, OFF); eine Änderung schreibt sofort Byte 14 der Datei (`media_set`, öffnen, `f_lseek` auf
14, ein Byte schreiben), sonst bleibt die Datei, wie sie ist. Ohne gültige Datei beim Start zeigt das Menü `NO FILE`.
Emulator-Fälle: `tools/emu/loadbar_cases.py` (`case_media`: Karte, ohne Datei, ungültig, Flags) und `tools/emu/menu_cases.py`
(`media_menu_cases`).

Geprüft wird einmal, wenn der Start fragt, ob `e2sSample.all` da ist (`lb_stat`), vor dem ersten Bild. Der Fortschritt
kommt aus den Lesevorgängen des Sample-Parsers (`0xC00362FC` und `0xC003635C`, je bis 64 KiB): Position und Größe der
Datei stehen im Dateiobjekt von FatFs (+8, +12). Während ein Lesevorgang läuft, rechnet die Firmware mit der Rate der
bisherigen Lesevorgänge dieses Ladens hoch, nie über das Ende dieses Lesevorgangs hinaus und nie rückwärts. Die Zeit dafür
ist der Tick des Betriebssystems; im Emulator zählt er beim Lesen von einer Karte mit 32-KiB-Clustern nur rund 10 Prozent
(gemessen 28.10.), dort ist die Hochrechnung zu schnell und hält am Ende des Lesevorgangs an.

Standard-Blechy ist ein Fortschritts-Bild je Prozent 0 bis 99 mit der Zahl darin, dazu das Bild beim Fertig (N = 101), und
das Finale als Schleife ab 95 Prozent (8 Bilder). `tools/art/loading/firmware_assets.py` baut die Datei aus den Teilen in
`assets/blechy/loading.bin` und vergleicht jedes Bild mit dem Renderer.

## Ausschaltanimation

`KORG/blechtribe/Media/poweroff.blla` hat dasselbe Format und läuft einmal, wenn die Ein/Aus-Taste die Electribe ausschaltet,
auf Hacktribe, rot und blau. Ohne gültige Datei, ohne Karte und mit Bit 2 in Byte 14 winkt Blechy eine Sekunde, mit Bit 1
steht dort das Fenster "Power Off" der Firmware.

- **Dauer:** Byte 15, höchstens 3 Sekunden (`power_off.PLAY_MAX_MS`). Die Fortschritts-Bilder teilen sich die Zeit gleichmäßig,
  Schleifen-Bilder spielen nicht. Danach ist das Display dunkel, die Firmware speichert die Global-Werte und lässt die
  Stromhaltung los, wie bei Blechy.
- **Lesen:** beim Ausschalten liest die Firmware nichts von der Karte. `poweroff_frame` (`tools/patch/script_poweroff.s`, im
  Rahmen der Oberfläche) liest und prüft die Datei vorher, sobald die Ladeanimation vorbei ist: nach dem Start, nach dem
  Stecken einer Karte und rund 0,6 s, nachdem eine Datei per USB in den Ordner Media kam. Karte gezogen heißt Blechy.
  Steht auf Hacktribe und rot das Fenster "Card Error" (hier Blechys Kartenbild), liest sie nicht: jedes Öffnen auf einer toten
  Karte dauert 4 s, und so lange nähme das Fenster kein EXIT an. Dann winkt Blechy bis zur nächsten Karte.
  Auf der blauen merkt sich das Fenster keinen Fehlercode, dort fehlt diese Abfrage (`script_card_error_none.s`): fällt die Karte
  zwischen Laden und Hauptbildschirm aus, kann das Display einmal rund 4 s stehen (hergeleitet).
- **Speicher:** die Datei liegt im selben Platz wie die Ladeanimation (`0xC01A6000`, 16 KiB), das Bild auf dem Schirm bei
  `0xC01ACC00`. Wer ausschaltet, solange die Ladeanimation noch spielt, sieht deshalb Blechy. Der Zustand steht in den Wörtern ab
  `0xC01A5BF0`, der Code zum Abspielen bei `0xC01DE000` bis `0xC01DE200` (`tools/patch/power_off.py`).
- **Notweg:** die Ein/Aus-Taste 8 s halten und EXIT beim Einschalten wirken unabhängig von der Datei.

![Display im Emulator, eigene Ausschaltanimation](../images/power-off-display.png)

Zeiten von der Taste bis zum Loslassen der Stromhaltung, Quelle: Messung (Emulator, `power_off_cases.OWN_RUNS`), am Gerät nicht
gemessen: 3,07 s mit 3 Sekunden Dauer, 1,07 s mit 1 Sekunde. Was die Firmware dabei in den Flash schreibt, ist mit und ohne eigene Datei
gleich.

## Im Image Viewer

Das Katalog-Plugin Image Viewer liest dieselbe Datei: unter ANIMATIONS steht jede `.blla` aus
`KORG/blechtribe/Media/`, also auch `loading.blla`. `korg.file.picture` (Art 1, `tools/patch/script_media.s`) gibt Bild 0
bis N-1 als Fortschritt und N bis N+M-1 als Schleife (Schleifenbild j ist das Basisbild nach `loopBase` mit der
Schleifenliste j), wie `decodeAnimation` sie liefert. Die ganze Datei wird einmal geprüft, wenn die Datei wechselt; eine
kaputte Liste irgendwo heißt -1 für jedes Bild. Ein gezeichneter Punkt ist dort dunkel wie beim Laden, auch auf Blau, wo
der Ladebalken-Code fehlt. Der Viewer spielt alle N+M Bilder und fängt danach bei Bild 0 an, die Schleife allein spielt
er nicht. Zeiten im Emulator: [Messung](../messungen/2026-11-16-image-viewer-timing.md); Format der Aufrufe:
[Plugins, Karte und Dateiformat](../plugins.md#karte-und-dateiformat).

## Größe

Bild 0 kostet 1024 Byte, der Kopf 16, jedes weitere Bild 2 Byte Tabelle, 2 Byte Zähler und seine Läufe.
`costPerFrame` nennt die Kosten je Bild, damit die App die teuersten zeigen kann. `thinAnimation` lässt jedes zweite
Fortschritts-Bild weg (0, 2, 4 ... bleiben, das letzte immer), die Schleife bleibt. Bei Bildern, deren Änderungen sich
nicht überdecken, halbiert das die Listen ungefähr (Test: 41 Bilder, Faktor 0,45 bis 0,65 der Datei).

## GIF-Import

`decodeGif` in `src/gif.mjs` liest GIF87a und GIF89a: globale und lokale Farbtabellen, LZW, Interlace, Transparenz,
Disposal 0 bis 3, Verzögerung in ms. Jedes Bild kommt fertig zusammengesetzt in Leinwandgröße als RGBA, die Leinwand
beginnt transparent (wie im Browser). Geprüft gegen das bekannte 10 x 10 Beispielbild und eine mit ffmpeg erzeugte Datei
(`test/fixtures/gif/ffmpeg-moving.gif`), dazu im Test gebaute Dateien für Transparenz, Disposal und Interlace.

## Tests

`test/loading-anim.test.mjs`, `test/gif.test.mjs`, `tools/patch/test_loading_anim.py` (Python gegen eine Datei aus dem
JS-Encoder, braucht node; dazu Standard-Blechy Bild für Bild gegen `load_bar.compose_reference`). Die Emulator-Fälle
stehen in `tools/emu/loadbar_cases.py` (`case_smooth`, `case_custom`, `case_paced`: schneller Start mit Sample Swap zeigt
jedes Bild bis zum letzten der Reihe nach und hält den Hauptbildschirm, bis das Finale 1 Sekunde über dem letzten Bild gespielt
hat; langsamer Start: dasselbe Finale nach dem Laden; `case_input_locked`: Taste, Rad, Regler, Pad, Touchpad und MIDI über
DIN und USB ändern unter der Animation nichts, SysEx bekommt Antwort, eine über das Ende gehaltene Taste wirkt nicht, danach
geht alles sofort; `case_no_card`: rot ohne Karte und ohne `e2sSample.all`) und für die blaue in
`tools/emu/loadbar_synth_cases.py` (mit Karte, ohne Karte, ohne Datei, EXIT, eigene Datei, gesperrte Eingaben).

## In der App

`Design your Device -> Animationen -> Loading`:

- **Galerie:** 100 Plätze, Platz n für n % (die App schreibt immer 100 Fortschrittsbilder, `progressIndex(100, ...)`), immer ein
  Platz zu sehen, mit Pfeilen, Regler und Abspielen. Ein leerer Platz zeigt ein Plus, nimmt ein einzelnes Bild per Ziehen oder
  Auswahl und kostet in der Datei nur seine leere Liste, weil er das Bild davor stehen lässt. Platz 0 leer heißt leeres Display.
- **Import:** ein GIF oder mehrere Einzelbilder (sortiert nach Namen) oben ersetzen die Galerie, nach einer Rückfrage, wenn
  schon Bilder drin sind. Weniger als 100 Bilder: "Strecken" verteilt sie gleichmäßig (Bild j auf Platz floor(j * 100 / k),
  die Plätze dazwischen bleiben leer), "Wiederholen" gibt Platz n das Bild n % k. Mehr als 100 werden gleichmäßig ausgedünnt
  (`slotSource` in `src/loading-anim.mjs`). Gewandelt wird wie das Startbild (`pixelsOf` in `site/app/splash.mjs`);
  "Umkehren" gilt für die ganze Animation.
- **Editor:** der Stift oben rechts öffnet Stift und Radierer auf den 128 x 64 Pixeln des Platzes.
- **Vorschau:** läuft ständig im Display-Look des Emulators (`drawDisplay`, gesetzte Bits hell), bei reduzierter Bewegung zeigt
  sie den Platz der Galerie.
- **Warte-Schleife:** "Schleife ab ... %" (1 bis 99, Standard 95) macht die belegten Plätze ab da zu Schleifenbildern, der
  Fortschritt hält dort das Bild davor (`slotsToAnimation`); geladen kommen die Schleifenbilder ohne Lücken ab dem Prozent
  zurück (`animationToSlots`). Eine ältere Datei mit 0 in Byte 5 zeigt 95 und wird mit 95 geschrieben, eine mit anderer
  Bildzahl wird auf die Plätze gestreckt.
- **Größe:** steht als "x von 16 KB"; zu groß heißt gesperrt, mit den drei teuersten Bildern im Hinweis und dem Knopf
  Ausdünnen (leert jedes zweite belegte Bild vor der Schleife).
- **Beim Start** (Diese Animation, Blechy, Aus) setzt Byte 14.
- **Ausgabe:** "Auf die Karte schreiben" fragt nach dem Ordner der Karte und legt `loading.blla` nach `KORG/blechtribe/Media`
  (`writeMedia` in `site/app/card-access.mjs`, in der App über den Befehl `card_write`, der nur in diesen Ordner schreibt);
  kann der Browser nicht in Ordner schreiben, kommt die Datei als Download. "Herunterladen" gibt sie direkt. Beides merkt sich
  die Datei im Browser, damit die Seite sie beim nächsten Mal wieder zeigt. "Leeren" leert die Seite und vergisst die Datei,
  die Datei auf der Karte bleibt.
- **Über USB:** ist eine Electribe mit BLECHTRIBE am Kabel (INFO-Flag `0x8000`), steht daneben "Per USB auf die
  Electribe"; auf der blauen nur, wenn ihre Firmware die Ladeanimation hat (die App liest beim Verbinden das erste Wort bei
  `0xC01D8000`, ein Sprung heißt ja). Die App schreibt `loading.blla` blockweise nach `KORG/blechtribe/Media/` (PLUGIN BEGIN mit Bit 30 und 29,
  [SysEx](../messungen/2026-10-15-blech-sysex.md)), jeder Block wird von der Karte zurückgelesen, danach vergleicht sie die
  Größe über FOLDER LIST und löscht die Datei bei einem Fehler wieder (`storeMediaFile` in `src/usb-update.mjs`). Die Seite
  Startbild hat denselben Knopf für ein Startbild (`<Name>.bmp`). Gemessen im Emulator, am Gerät offen.

Der Tab Ausschaltanimation daneben hat dieselbe Galerie und denselben Editor, eine eigene Datei im Browser, statt der
Warte-Schleife die Dauer (1, 2 oder 3 s, Standard 3) und schreibt `poweroff.blla`.
Oben steht die Wahl **Beim Ausschalten** (Diese Animation, Blechy, Aus). Blechy und Aus brauchen keine Bilder: die Seite zeigt
dann nur die Vorschau und die Knöpfe, die Datei hat ein leeres Bild und das Bit in Byte 14. Die Vorschau zeigt, was das Gerät
zeigt: Blechys Bilder aus `data/blechy-off.mjs` (`tools/blechy-off-art.mjs` schreibt sie aus `power_off.sequence`) oder den Kasten
"Power Off", dessen Schrift nur nachempfunden ist.

![App, Design -> Ausschaltanimation](../images/power-off-app.png)

Tests: `test/loading-anim.test.mjs`, `test/e2e/loading-anim.e2e.mjs`.
