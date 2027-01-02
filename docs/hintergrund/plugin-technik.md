# Technik der Plugins

Wie die Laufzeit der [Plugins](../plugins.md) Ereignisse sammelt, zeichnet, Speicher verteilt und Dateien liest, für alle, die am Code arbeiten. Wer ein
Plugin schreibt, braucht das nicht. Die Untersuchung der Firmware dazu steht in der
[Recherche zur Laufzeit](skript-laufzeit.md).

## Ereignisse

Die Sequencer-Ereignisse (`step`, `beat`, `play`, `stop`, `rec`, `patternChange`,
`partChange`, `mute`, `tempo`) entstehen auf dem Gerät nicht in der SeqTask: der
[Rahmenhaken](../glossary.md#rahmenhaken) vergleicht einmal je Rahmen die Zustandswörter der Firmware (Transport,
Tempo, Pattern, Part, Schritt von Part 0, Mutes) mit denen des vorigen Rahmens und
legt für jede Änderung ein Ereignis in den Ring. Das Raster ist damit 40 ms: bei
höchstem Tempo (300 BPM, 20 Schritte je Sekunde) kommt noch jeder Schritt, was
zwischen zwei Rahmen mehrfach wechselt, sieht ein Plugin als eine Änderung. Das
erste Lesen nach dem Scharfschalten gilt als Ausgangszustand und löst nichts aus.
`step` trägt den Schrittzähler von Part 0 (0 bis 63), `beat` kommt bei jedem vierten
Schritt (mit BEAT 8 also jede halbe Note des echten Tempos), `play` bei Transport 1, `stop` bei 0 oder 2, `rec` beim Übergang in 3 oder 4,
`mute` je geänderten Part mit dem neuen Zustand. Ein Plugin sieht auch, was es
selbst ausgelöst hat (`korg.tempo` löst `tempo` aus). Ein Patternwechsel setzt das
Tempo des neuen Patterns, `tempo` folgt ihm dann. `save` kommt aus einem Haken am
Eingang der Einstellungs-Schreibfunktion `0xC004C1B4` (CommandTask), die nur den
Ring beschreibt. Beim Ausschalten läuft die Laufzeit noch rund eine Sekunde, doch
`korg.store` schreibt dann nicht mehr, weil das Fenster "Power Off" offen ist.

Die Ereignisse außer `ready` und `frame` kommen über einen Ring mit 64
Plätzen. Ist er voll, geht das neue Ereignis verloren und wird gezählt. Ein
Regler, der sofort wieder gedreht wird, behält nur seinen letzten Wert.
Die Handler eines Rahmens laufen zusammen höchstens 5 ms; wer darüber
kommt, wird abgeschaltet. Ein einzelner Handler über 0,5 ms ist eine Warnung.
Die Zeit, die `korg.file.frame`, `read`, `write`, `count`, `name` und `picture` auf der Karte lesen, zählt
weder für die 5 ms noch für die Warnung, höchstens 50 ms davon je Rahmen; was darüber geht, zählt wieder
(im Emulator gemessen: 9 ms für ein Bild je Rahmen, das Plugin bleibt an).
Ebenso zählt die Zeit nicht, die die Firmware in ihrem eigenen Weg eines Bedienelements verbringt, bei `korg.knob`, `korg.play`,
`korg.stop`, `korg.pattern`, `korg.tempo`, `korg.part`, `korg.mute`, `korg.seq.setPartValue`, `korg.seq.setPatternValue`, `korg.set`,
`korg.motion.clearLane`, `clearPart`, `clearMfx`, `korg.pattern.write` und `korg.part.copy`, höchstens 20 ms davon je Rahmen. Die 20 ms
teilen sich alle Plugins, wie die 50 ms der Karte. Was darüber geht, zählt wieder gegen die 5 ms: brauchen die Schreibaufrufe eines Rahmens
mehr als 20 ms, wird das Plugin abgeschaltet, darunter nicht (im Emulator mit leerem Pattern gemessen: höchstens 1 ms je Aufruf,
`korg.part.copy` 0,96 ms, `korg.knob` 0,32 ms).
Der Status hält die höchsten Kosten und den höchsten Zeitverbrauch getrennt
für jeden Handler. In der JS Referenzlaufzeit nennt `maxMs` diese Zeiten in
Millisekunden; der ARM Eintrag hält [Timer3](../glossary.md#timer3) Ticks je Ereignis.

Die Laufzeit verwendet einen gemeinsamen Rahmenanfang für alle Handler.
Die VM prüft die Zeit vor dem ersten Befehl, bei erfolgreichem Ende und alle
256 Operationen. Damit fallen auch viele kurze Handler unter das gemeinsame
Budget. Genau 5 ms sind erlaubt; erst darüber entsteht `TIME`. Ein solcher
Fehler schaltet nur das gerade laufende Plugin ab. Die übrigen Plugins des
aktuellen Ereignisses, danach die weiteren Eingaben und der Rahmenhandler
laufen im nächsten Rahmen weiter, ohne bereits gelieferte Ereignisse zu
wiederholen. Noch nicht begonnene Handler werden bei abgelaufener Zeit
verschoben und bleiben eingeschaltet.

Ein Zyklus liefert zunächst einmal `ready` je Plugin, erfasst danach die
wartenden Eingaben und liefert zuletzt `frame`. Später eintreffende Eingaben
bleiben bis zum nächsten Zyklus im Ring. Neue Plugins erhalten `ready`, wenn
die verbliebene Folge des vorherigen Zyklus abgeschlossen ist. Die JS
Referenzlaufzeit kann vor dem ersten Hauptbildschirm mit
`frame({ ready: false })` warten. Nach dem ersten freigegebenen Rahmen bleibt
diese Freigabe bestehen; `frame()` gibt sie standardmäßig frei. Das ist die
Abbildung des Hauptbildschirmmerkers der ARM Laufzeit.

## Display, Fenster und Touchpad

**Display auf dem Gerät** (`tools/patch/script_display.s`): Die Laufzeit hält ein
eigenes Bild von 1024 Byte (8 Seiten zu 128 Spalten, Bit 0 die oberste Zeile) und
zeichnet nur dort hinein, Koordinaten über dem Rand werden abgeschnitten, nie
umgebrochen. Vollbild-Zeichnen darf nur der Besitzer des Displays (die offene App,
oder ein Plugin, das es nahm): die Aufrufe jedes anderen Plugins tun nichts. Solange
es einen Besitzer gibt, kopiert der Rahmenhaken das Bild in jedem Rahmen über das
Display RAM der Firmware (`0xC031B310`, nach dem Zeichnen ihrer Widgets), aber nur,
solange der Hauptbildschirm offen ist. Ohne Besitzer rührt die Laufzeit das Display
nicht an. Menüs und Fenster zeigt die Firmware wie gewohnt, ein Plugin sieht sie nicht.
Die Schrift ist eine eigene 5 mal 7 Schrift mit 6 Pixel Zeichenabstand
(`data/script/font.mjs`), dieselbe Tabelle in Browser und Laufzeit; die Ausgabe
ist Pixel für Pixel gleich dem Browsermodell (`src/script/display.mjs`, geprüft in
`tools/patch/test_script_display.py`). Texte sind höchstens 31 Zeichen
(ein Textplatz), Zahlen werden dezimal gezeichnet.

**Popups für Hintergrund-Plugins** (`korg.display.popup.*`): `begin()` bereitet
den Zeichenpuffer vor, die bestehenden Text-, Zahlen- und Pixelaufrufe zeichnen mit
absoluten Display-Koordinaten hinein, `show()` zeigt ihn. Der Inhalt ist auf
`x = 2..125`, `y = 14..47` beschnitten; Zeichnen außerhalb dieses Bereichs ist
wirkungslos. Der Firmware-Rahmen liegt bei `x = 1..126`, `y = 12..49`: obere Linie
bei `y = 13`, Seiten bei `x = 1` und `x = 126`, untere Linie bei `y = 48`, dazu der
gepunktete Schatten bei `y = 49`. Es gibt genau ein gemeinsames Popup; `show()`
ersetzt das vorherige, egal ob es von der Firmware oder einem anderen Plugin kam.
Ein offenes Firmware-Popup wird dabei mit EXIT geschlossen. EXIT schließt auch das
Plugin-Popup vorzeitig. Ist dabei kein Firmware-Fenster offen, ruft die Laufzeit
denselben nativen Schließpfad wie die Firmware auf, damit die Hauptseite am Gerät
neu gezeichnet wird. Ein EXIT zum Ersetzen eines Firmware-Popups bleibt dem
Firmware-Pfad überlassen. Apps können diese Aufrufe nicht verwenden. Die
Standarddauer beträgt zwei Sekunden, `timeout(0)` schaltet den Timer aus.

**Bilder aus Feldern** (`korg.display.bitmap`): ein Platz des Felds hält die 8 Pixel einer Spalte,
das niedrigste Bit ist das oberste Pixel (nur die unteren 8 Bit zählen); das ist der Aufbau des
Display RAMs und der gängigen Bitmaps für OLED-Anzeigen. Ein Streifen sind `breite` Plätze, von
links nach rechts, die Streifen folgen von oben nach unten. Die Höhe ist 8 mal die Zahl ganzer
Streifen (Länge des Felds geteilt durch `breite`, Rest ungelesen); die Breite geht bis 128. Es werden
nur gesetzte Pixel gezeichnet, nichts gelöscht, `clearRect` davor löscht. `y` muss kein Vielfaches
von 8 sein, dann teilt jeder Platz sich auf zwei Seiten des Display RAMs.

Als Feld kommt nur der Name eines globalen Felds in Frage (`const bild = [...]` oder
`new Array(n)`). Der Übersetzer reicht es als ein Wert weiter (erster Platz in den unteren 16 Bit,
Länge in den oberen 16) und prüft, wenn `breite` eine feste Zahl ist, dass mindestens ein Streifen
im Feld liegt; die VM prüft bei jedem Aufruf, dass das Feld im Variablenbereich liegt (sonst
`BAD_VAR`). Nullen im Feldliteral kosten keinen Code, weil die Laufzeit jeden Variablenplatz beim
Laden löscht. Ein Aufruf kostet 15 Einheiten und 3 für jeden Platz des Felds (ein Bild von 41 mal
56 Pixeln mit 287 Plätzen also 876). Der Wert ist an den ARM Befehlszahlen gemessen: 68 Befehle für den
Aufruf, höchstens 28 für einen gesetzten Platz, bei Bildern von einem Platz Breite rund 20 mehr für
jeden Streifen, zu 10 Befehlen je Einheit (`tools/patch/test_script_display.py` prüft die Zahlen).
Leere Plätze und Plätze außerhalb des Displays kosten weniger, als berechnet wird.
`textNumber` kostet wie `text` die Obergrenze von 250: der echte Aufwand liegt darüber (rund 4900
Befehle für 5 Zeichen und 3 Ziffern), die 5 ms des Rahmens bleiben die Grenze.

**Berührung mit Lage:** Das Panel schickt `05 xh xl yh yl`; der Eingangsfilter macht daraus
`x = xh * 256 + xl` und `y = yh * 256 + yl`, ohne zu begrenzen (im Emulator mit der Firmware
gemessen: `01 23 03 FF` ergibt 291 und 1023, `FF FF FF FE` ergibt 65535 und 65534). Die Taste 34
(`0x22`) kommt für sich, ohne Lage, und löst kein `touch` aus. Der Filter merkt sich je Berührung, ob die
erste Lage schon da war: Aufsetzen (Taste 34 gedrückt) setzt es zurück, die erste Lage danach ist
`first` = 1, auch ohne vorherigen Tastendruck, Loslassen setzt es zurück. Läuft der Ring voll, geht
auch ein erstes `touch` verloren. Wie das Pad zum Display liegt, ist nicht gemessen: der Editor und
der Emulator senden 0 bis 1023 über das ganze Pad, `y` nach oben; Blechy rechnet angenommen
`x / 8` zur Display-Spalte. Am Gerät offen.

**Fehlermeldung am Display:** Schaltet ein Fehler das Plugin ab, das das Display
besitzt (die offene App), ersetzt die Laufzeit das Bild durch drei Zeilen: den
Plugin-Namen, `Line` mit der Quellzeile und den Namen des Fehlers (`DIV_ZERO`). Der
Fehler jedes anderen Plugins steht im Menü BLECH auf seiner Seite (`DIV_ZERO L3`),
das Display bleibt unberührt. Die Firmware bleibt bedienbar, andere Plugins laufen
weiter.

## LEDs

LED Aufträge werden im Hostmodell `src/script/led.mjs` gesammelt. Die letzte
Anforderung je LED zählt, auch der Wert null ist eine ausdrückliche
Anforderung. Gleiche Aufträge werden innerhalb desselben Rahmens
zusammengefasst. Je Rahmen werden höchstens 16 Pakete angenommen, auch bei
mehreren Aufrufen des Sendeschritts. Der Rahmenbesitzer prüft vor jedem
Paket sein verbleibendes Zeitbudget. Ohne Budget, bei voller Warteschlange
oder bei abgelehntem Transport bleibt der Auftrag ausstehend.

Ein Paket braucht fünf Byte. Nach seiner Annahme müssen noch mindestens
256 Byte in der Firmwarewarteschlange frei bleiben. Die Begrenzung ist eine
hergeleitete Vorgabe: 16 Pakete bei 25 Hz ergeben maximal 400 Plugin-Pakete
je Sekunde, kein am Gerät gemessener Durchsatz. Freier Platz allein beweist
keine Annahme; der Transport muss sie atomar bestätigen. Es gibt keine
Warteschleife auf freien Platz.

Die Firmware darf LEDs weiter ändern. Der Anfang eines neuen Rahmens
verwirft deshalb das Wissen über die zuletzt angenommene Ausgabe, ohne
automatisch alte Anforderungen erneut zu senden. Ein Plugin, das einen Wert
in jedem Rahmen haben möchte, fordert ihn in `frame` erneut an. Eine feste
Übernahme der RGB LEDs und das Sperren von Firmwarewegen sind damit nicht
vorausgesetzt. Das eigenständige Hostmodell wird ausdrücklich über
`ScriptRuntime` und dessen `api["korg.led"]` verbunden; es gibt keine
versteckte globale Warteschlange.

## Angezeigtes und nächstes Pattern

Gemessen im Emulator (Hacktribe, rot und blau mit BLECH, `tools/emu/plugin_api18_cases.py`), am Gerät nicht.

- `korg.read.viewedPattern()` liest die Zeigerzelle der Pad-LEDs (`0xC0691388`, blau `0xC056B624`), bei `+4` des
  Zugriffsobjekts das Pattern. Liegt der Zeiger im Bankbereich, ist die Nummer `(Zeiger + 4 - Bank) >> 14`, sonst die Nummer
  des laufenden Patterns (`+0x318`). Ohne den Patch des Patternwechsels steht in der Zelle `FFFFFFFF` (hergeleitet), dann
  gibt `korg.read.nextPattern()` -1 und `korg.read.viewedPattern()` das laufende Pattern.
- `korg.read.nextPattern()` liest den Zustand des Patternwechsels in eigenem RAM, auf allen drei Firmwares gleich:
  `0xC0180F04` bestätigt (1), `0xC0180F08` die Nummer, dazu das Wartend-Flag der Auswahl bei `+0x341` (`0xC06B2108`, blau
  `0xC0582F78`, dasselbe Objekt, dessen `+0x318` `korg.read.pattern()` liest).

## Speicher

Die Laufzeit rechnet je Plugin die auf 4 Byte ausgerichtete Blockgröße
`totalSize`, vier Byte je Variablenplatz und einen Plugin-Eintrag zusammen.
Der Eintrag braucht derzeit 460 Byte: 48 Byte feste Felder einschließlich
des `ready` Merkers, je vier Byte für die höchsten Kosten und Zeiten der
29 Ereignisse (der Rumpf `start` zählt mit), 68 Byte für die dauerhaften
Werte (Maske und 16 Plätze), 96 Byte für die 8 Timer und 16 Byte für die
Masken der gehaltenen Eingaben. Sein Aufbau steht im gemeinsamen
Vertrag `SCRIPT_ENTRY`, aus dem auch die ARM Konstanten entstehen. Stapel,
Prüfpuffer, globaler Status und Ereignisring liegen außerhalb des [Pools](../glossary.md#pool).
Abgeschaltete Plugins behalten ihren Speicher und Fehlerstatus.

Reicht der gemeinsame Speicher nicht, lehnt die Laufzeit den Block vor dem
Anlegen der Variablen und vor dem Rumpf ab („Plugin-Budget aller Plugins reicht
nicht“, Code `POOL_BUDGET`). Dabei bleiben der belegte Speicher und die
geladenen Plugins unverändert. `ScriptRuntime.status().memory` nennt die
belegten Bytes und das Budget. Der Quelltextanhang einer `.blech` liegt hinter
`totalSize`, wird auf dem Gerät nicht geladen und kostet keinen Poolplatz.

Der Compiler prüft mit `slotsAvailable` vorab nur die Variablenzahl an ihrer
Deklaration. Sein Standard von 32768 Plätzen ist aus 128 KiB geteilt durch
vier hergeleitet; Block und Eintrag brauchen zusätzlich Platz. Ein erfolgreich
übersetzter Block kann deshalb beim Laden noch `POOL_BUDGET` auslösen.
Ein ausdrücklich kleineres `varSlots` der Referenzlaufzeit bleibt eine
zusätzliche Grenze mit `VARS_BUDGET`, unabhängig vom gemeinsamen Pool.
Die 65536 Plätze und 65535 Feldplätze bleiben Formatgrenzen für Prüfer und VM,
kein Versprechen, dass so große Bereiche in den Gerätpool passen.

Der Pool liegt im RAM über dem Abbild, von `0xC276F000` bis `0xC278F000`
(131072 Byte), zwischen den Puffern des Sample-Swaps und seinem oberen Cache.
Die Firmware fasst diesen Bereich auf keiner Farbe an (siehe
[Patcher](../patcher.md#ram-der-patches)). Nach dem Einschalten steht dort
beliebiger Inhalt; die Laufzeit braucht keinen Startwert, weil sie jeden
Eintrag und alle Variablen eines Plugins beim Laden mit Null füllt. Die
Speicherbilanz des Bereichs steht in der
[Recherche zur Laufzeit](skript-laufzeit.md), Abschnitt 3.

## Format 2 und die Kosten

Blockformat 2 ist das einzige Format. `LOAD`, `STORE`, `ALOAD` und `ASTORE` tragen ihre Operanden (Platz, Feldanfang,
Feldlänge) mit 16 Bit, der Kopf ist 52 Byte groß und nennt die Variablenzahl mit 32 Bit (ein voller Bereich von 65536 Plätzen
passt nicht in 16 Bit). Die Länge eines Felds ist ein 16-Bit-Operand und kann daher höchstens 65535 sein; Feldanfang plus
Länge muss in den Bereich des Plugins passen, und jeder Zugriff wird gegen die Länge geprüft (Prüfer und VM, Fehlercodes
`BAD_VAR` und `BOUNDS`).

Kosten, **hergeleitet** und nicht gemessen: ein 16-Bit-Operand liegt hinter dem Opcode auf einer ungeraden Adresse, ein `ldrh`
geht dort nicht; die VM liest zwei Bytes und fügt sie zusammen, das sind 2 Befehle mehr je Operand. `LOAD` und `STORE` kosten
damit 11 Befehle (Dispatch inklusive, Messwert 9 für die 8-Bit-Form aus der
[Recherche](skript-laufzeit.md), Abschnitt 2.3), `ALOAD` und `ASTORE` mit zwei Operanden 4 mehr. Die Kosteneinheiten
im Vertrag sind Schätzungen und bleiben davon unberührt. Die Zeit je Operation am Gerät ist **offen**; wird der Aufschlag dort zu
teuer, ist eine Kurzform mit 8-Bit-Platz für die ersten 256 Variablen ein Zusatz-Opcode und kein Formatbruch.

## Dateien auf der Karte

- `e2sPlugin.all` ist die Sammeldatei, die das Gerät beim Start liest. Kopf, 16
  Byte, little endian: Kennung `GSAL`, Dateiversion 1 (u16), Anzahl Blöcke
  (u16), Gesamtgröße (u32), CRC-32 über alles ab Byte 16 (u32). Danach die
  Blöcke im Format 2 unverändert hintereinander (jeder hat seine eigene Größe
  und CRC; eine Blockgröße ist durch 4 teilbar, es gibt kein Auffüllen).
  Ein Block darf höchstens 32752 Byte haben (Puffer des Laders).
- `<name>.blech` ist ein Block mit angehängter Beschreibung und angehängtem
  Quelltext: nach dem Block die Kennung `GDSC`, die Länge (u32) und die
  Beschreibung in ASCII, Zeilen von höchstens 20 Zeichen mit `\n` am Ende
  (höchstens 2047 Byte); dann die Kennung `GSRC`, die Länge (u32) und der Text
  in UTF-8. Die Beschreibung sind die `//`-Zeilen ganz oben im Plugin-Code
  (eine leere `//`-Zeile beginnt einen neuen Absatz, Umlaute werden zu ae, oe,
  ue, ss); ohne solche Zeilen fehlt der Anhang `GDSC`. Das Gerät lädt den
  Block und zeigt die Beschreibung auf der Seite DESCRIPTION des Plugins, der Editor liest den
  Quelltext, um das Plugin wieder zu öffnen.

Der Lader läuft einmal beim Start direkt nach dem Laden der [`e2sSample.all`](../glossary.md#e2ssampleall)
(Einhängestelle `0xC0038D68`, Kette `start`). Mit EXIT beim Einschalten, ohne
Karte oder ohne Datei tut er nichts und die Electribe startet wie ohne ihn.
Eine Datei mit falschem Kopf, falscher Prüfsumme oder abgeschnittenem Inhalt
wird ganz abgelehnt. Ein einzelner Block, der nicht lädt (Prüfsumme, Budget,
ungültiger Code), wird übersprungen, die übrigen laufen. Danach läuft der Rumpf
(`start`) jedes geladenen Plugins, dann ist die Laufzeit scharf; `ready` kommt
mit dem ersten Rahmen nach dem Hauptbildschirm. Was der Lader gemacht hat, steht
im Kontrollblock der Laufzeit (`cardStatus`, `cardLoaded`, `cardRejected`,
`cardFirstError` bei 164 bis 176 Byte hinter dem Laufzeitanfang).

Dateien schreibt und liest `src/script/archive.mjs` (`packAll`, `parseAll`, `packBlech`, `parseBlech`).

**Das Kennzeichen "geprobt".** Der Kopf eines Blocks hat ein Feld `flags` (Byte 34,
u16). Bit 0 heißt PROBED: der Editor setzt es beim Export, nachdem er den Text
geprobt hat (`markProbed` in `src/script/blob.mjs`, die Prüfsumme wird neu
gerechnet). Alle anderen Bits sind verboten, Browser und Gerät lehnen den Block
dann ab. Ein Block ohne das Bit ist fremd: das Gerät lädt ihn, startet ihn aber
erst, wenn am Gerät einmal zugestimmt wurde (siehe [Das Menü BLECH](../plugins/blech-menu.md#plugins)). Das Bit ist
ein Hinweis, kein Schutz, jeder kann es setzen.

**Bilddateien** (`korg.file.frame`): `KORG/blechtribe/Gif/GIF00.E2G` bis `GIF99.E2G`, little endian:
Kennung `GGIF`, Version 1 (u16), Zahl der Bilder (u16), dann je Bild die Dauer in ms (u16), zwei Nullbytes und 1024
Byte Displayspeicher (Byte `(y / 8) * 128 + x`, Bit `y % 8`). `tools/gif/gif2e2g.py` macht so eine Datei aus einem GIF
(Pillow), aus mehreren Bildern (etwa BMPs) eine Datei mit einem Bild je Eingabe in der genannten Reihenfolge, `src/script/gif.mjs` liest sie im Browser. Ein Aufruf öffnet die Datei, springt zum Bild, liest es und schließt
sie wieder, über die [FatFs](../glossary.md#fatfs)-Funktionen der Firmware (auch `f_lseek`, `0xC009E404`, in Blau `0xC008AF5C`) und mit dem
Dateiobjekt des Kartenladers. Er liest nur bei offenem Hauptbildschirm. Wie lange das
Lesen von 1 KiB am Gerät dauert, ist nicht gemessen; im Emulator sind es 7,5 ms, die nicht für das Rahmenbudget zählen.

**Startbilder und Ladeanimationen** (`korg.file.count`, `korg.file.name`, `korg.file.picture`, ab API Version 38): gesucht wird
nur in `KORG/blechtribe/Media/` (Ordnername in beliebiger Schreibung), nicht in Unterordnern und nicht in `KORG/blechtribe/`.
Es zählt jede Datei mit der Endung `.bmp` (Art 0) oder `.blla` (Art 1), Endung in beliebiger Schreibung, Name höchstens 31
Zeichen, nicht mit einem Punkt am Anfang. Die Reihenfolge ist die, in der FatFs den Ordner liefert, also meist die, in der die
Dateien auf die Karte kamen, nicht alphabetisch. Je Art kommen höchstens 64 Dateien in die Liste (`SCRIPT_MEDIA.maxFiles`),
der Rest fehlt. `korg.file.count` liest den Ordner neu, 0 ohne den Ordner, -1 wenn die Karte nicht lesbar ist (die Liste ist dann leer)
oder außerhalb des Hauptbildschirms (die alte Liste bleibt). `korg.file.name` und `korg.file.picture` lesen nur diese Liste, kein
Ordnerlauf je Encoder-Schritt; vor dem ersten `count` geben sie 0 und -1. Geöffnet wird über den Kurznamen (8.3). Ist eine Datei
nach dem `count` weg oder wurde die Karte gewechselt, gibt `picture` -1 bis zum nächsten `count`.
Namen: der lange Name ohne Endung, länger als 17 Zeichen auf 15 und ".." gekürzt; jedes Byte ab 0x80 wird "?" (die FatFs der
Firmware liefert lange Namen in Codepage 932, ein Name mit Umlauten kann am Gerät darum anders lang sein).
Ein `.bmp` muss sein wie die Startbilder von SPLASH IMPORT und der App: `BM`, 128 x 64 Pixel (Höhe 64 oder -64), eine Ebene,
1 Bit ohne Kompression, Pixel ab Byte 54 bis 0x200 hinter Kopf und Palette, alle 1024 Pixelbyte da; gezeichnet ist die
dunklere Palettenfarbe. Ein `.blla` hat das Format aus [Ladeanimation](ladeanimation.md); bei einem Wechsel der
Datei wird sie einmal ganz geprüft, eine kaputte Liste irgendwo heißt -1 für jedes Bild der Datei.
Polarität: ein gezeichneter Punkt ist ein gesetztes Bit; ist das Menü BLECH scharf und DISPLAY INVERT ON, kommen alle Bits
umgedreht. So ist ein gezeichneter Punkt dunkel wie beim Startbild und der Ladeanimation
([Messung](../messungen/2026-11-16-media-polaritaet.md)). Im Browser nimmt der Simulator den Werkswert ON.
Zeiten im Emulator ([Messung](../messungen/2026-11-16-image-viewer-timing.md)), am Gerät nicht gemessen: `count` mit 5 Dateien
3,9 bis 4,1 ms, mit 64 gelisteten 20,1 ms; ein `.bmp` 9,2 bis 9,4 ms; `.blla` erstes Bild nach dem Dateiwechsel 24,1 bis
24,9 ms, ein Bild weiter 6,6 bis 7,0 ms, Sprung aufs letzte Bild 21,3 ms. Diese Zeit zählt wie bei `korg.file.frame` nicht
fürs Rahmenbudget, höchstens 50 ms je Rahmen.

### Dauerhafte Werte

Die Werte liegen in `KORG/blechtribe/Plugin/store.a.bin` und `store.b.bin`. Sie
wechseln sich ab: jeder Schreibvorgang bringt die nächste Generation in die andere
Datei, beim Start gilt die neuere gültige, eine beschädigte oder fehlende Datei
fällt auf die andere zurück, ohne Datei gelten die Vorgaben von `get`. Aufbau (little
endian, `STORE` im Vertrag): 16 Byte Kopf (`GSST`, Version 1, Anzahl der Einträge,
Generation, CRC-32 ab Byte 16), je Plugin 84 Byte: Name (16 Byte), Maske der
belegten Plätze (u32), 16 Werte (i32). Einträge von Plugins, die gerade nicht auf
der Karte liegen, bleiben beim Schreiben erhalten (höchstens 194 Einträge).
`src/script/store.mjs` baut und liest die Datei im Browser.

Geschrieben wird frühestens 50 Rahmen (2 Sekunden) nach dem letzten Schreiben und
nur, solange der Hauptbildschirm oder das Menü BLECH offen ist (dort liegen die Seiten von
`korg.menu.add`); ein weiterer `save()` davor bleibt
vorgemerkt. Ein Fehlschlag (keine Karte, Karte voll) zählt im Kontrollblock
(`storeErrors`) und wiederholt sich nicht von selbst. Im Lauf im Browser halten die
Werte bis zum Neuladen der Seite.

### Datendatei

Jedes Plugin hat einen eigenen Ordner mit bis zu 16 Dateien für eigene Bytes, `KORG/blechtribe/Plugin/Data/<name>/00.bin` bis
`15.bin`: `<name>` ist der Plugin-Name, jedes Zeichen außer A bis Z, a bis z, 0 bis 9 und `-` als `_` (`dataFileName` im
Vertrag). Das letzte Argument von `korg.file.read` und `korg.file.write` wählt die Datei, einen anderen Pfad erreicht ein
Plugin nicht. Jede Datei ist höchstens 32768 Byte groß (`SCRIPT_DATA_FILE.files` und `.maxBytes`). Beide Aufrufe arbeiten auf
einer Kopie im RAM: die Laufzeit hält eine Datei zur Zeit in einem Block vom Heap der Firmware (32788 Byte, beim ersten Aufruf
genommen, bis zum Ausschalten behalten; [Messung](../messungen/2026-11-17-plugin-daten-heap.md)). Eine andere Datei, eigene oder die eines anderen Plugins, kommt erst in
den Block, wenn die vorige auf der Karte steht; bis dahin geben die Aufrufe -1. Was ein Plugin schreibt, bevor die Datei auf
der Karte steht, geht beim Ausschalten verloren.

## Kosten der Katalog-Plugins

Die Kosten sind der teuerste Handler in Kosteneinheiten, gezählt in einem Lauf mit Eingaben
(Tetris 3000 Rahmen, Mandelbrot mit vollständigen Bildern und Randansichten, Set-Timer 90 Sekunden). Die Zeit daneben ist **hergeleitet**: der Snake-Rahmen
mit 542 Einheiten brauchte im Emulator 0,103 ms ([Messung](../messungen/2026-10-14-skript-snake.md)), die Warnschwelle von
0,5 ms liegt also bei rund 2630 Einheiten. GIF Player und Image Viewer liegen mit ihren ganzen Bildern darüber, jede andere App bleibt darunter, die Tests prüfen es. Am Gerät kann die Zeit je
Einheit anders sein.

| App | Block | Teuerster Handler |
|---|---|---|
| BLECH Clicker | 740 Byte | 1062 Einheiten, 0,20 ms |
| Set-Timer | 1920 Byte | 2434 Einheiten, 0,46 ms (Bildaufbau); ohne Änderung 201, geschlossen nichts je Rahmen |
| Snake | 1468 Byte | 2306 Einheiten, 0,44 ms (der Rahmen, in dem das Spiel neu beginnt), das Öffnen 2219 |
| Tetris | 3772 Byte | 2305 Einheiten, 0,44 ms |
| Game of Life | 2944 Byte | 2457 Einheiten, 0,47 ms |
| Pong | 2240 Byte | 1224 Einheiten, 0,23 ms |
| Simon | 2268 Byte | Rahmen höchstens 1673 Einheiten (Spielende), das Öffnen 1644 |
| Mandelbrot | 3452 Byte | 2441 Einheiten, 0,46 ms |
| GIF Player | 972 Byte | Rahmen 3762 Einheiten, rund 0,72 ms (Bild allein 3086), über der Warnschwelle von 0,5 ms |
| Image Viewer | 2260 Byte | Rahmen beim Spielen 4620 Einheiten, Tastendruck 4697 (davon das ganze Bild 3086), hergeleitet über der Warnschwelle; im Emulator gemessen höchstens 0,35 ms (Sprung auf Bild 255 einer `.blla`), die Kartenzeit zählt nicht |

**Game of Life** rechnet eine Zeile des Felds (32 Zellen) als eine 32-Bit-Zahl und die nächste Generation für alle 32
Zellen einer Zeile gleichzeitig mit Bitoperationen. Wenige Änderungen werden als einzelne Zellen gezeichnet, dichte
Doppelzeilen als Bitmap. Berechnen und Zeichnen teilen sich das Rahmenbudget; die nächste Generation wird erst
nach dem vollständigen Bild übernommen ([Messung](../messungen/2026-10-19-pong-life.md)).

**Mandelbrot** rechnet mit 14 Nachkommabits (1,0 ist 16384). Eine Arbeitsliste enthält offene Rechtecke.
Nachweislich innenliegende Rechtecke werden einmal gefüllt; unklare Rechtecke werden geteilt, bis ihre Pixel
berechnet werden. Die Ausgabe hat von Anfang an die Zielauflösung 128 mal 64. Ein angefangener Pixel läuft im nächsten Rahmen weiter.
Die Liste wird bei jeder Ansichtsänderung neu aufgebaut; Ergebnisse anderer Ansichten werden nicht gespeichert.

In der gemessenen Gesamtansicht erscheint der weiße Mittelpunkt nach sieben Rahmen, das ganze Bild
braucht 2594. Eine vollständig innenliegende Zoomansicht wird in einem Rahmen gefüllt.
Das sind Messungen der JavaScript-Referenz, keine Gerätezeiten. Die Arbeitsreihenfolge kann einzelne Randdetails
später sichtbar machen ([Messung](../messungen/2026-10-19-mandelbrot-arbeitsliste.md)). Die Zoomstufe geht bis 7,
tiefer reichen die 14 Bit nicht.

## Katalog-Plugins im Einzelnen

Die Apps laufen im Simulator der Plugin-Laufzeit, `test/script-plugins.test.mjs` spielt jede mit Eingaben durch.

**Set-Timer** ist für den Einsatz im Set gedacht. Die Uhr ist `korg.millis()`, die die Laufzeit in jedem Rahmen
nachführt, auch wenn die App geschlossen ist. Er abonniert nur `play`, die Tasten und `open` und `close`: geschlossen
kostet er je Taste ein paar Operationen und je Rahmen nichts (`frame` bekommt eine App nur, solange sie offen ist), offen
zeichnet er nur die Ziffern neu, die sich geändert haben. Das erste PLAY (der Übergang des Transports auf Play) startet
ihn, danach zählt er einfach weiter: PLAY und STOP ändern nichts, er ruft nie `korg.play`, `korg.stop` oder
`korg.led` und liest die Pads nicht. Die Tasten 1 und 4 gelten nur bei offener App. Nach dem Zurücksetzen wartet er
wieder auf ein PLAY, das ein STOP davor braucht (das Ereignis kommt beim Übergang). Er kennt keinen Speicher: nach dem
Ausschalten und im Menü auf OFF gestellt zählt er nicht, ein Neustart beginnt bei 0.

**BPM Glide** braucht API 18 und läuft im Hintergrund.
Es gleitet das Tempo zum gespeicherten Tempo des Patterns, das als nächstes kommt, so dass der Wechsel nicht springt. Zwei
Seiten im Menü BLECH schalten die beiden Wege an (1) und aus (0), beide sind an, `korg.store` behält die Einstellung.
GLIDE CHAIN: kettet das laufende Pattern weiter (Chain To, CHAIN MODE an), gleitet das Tempo vom Tempo beim Start zum
gespeicherten Tempo des nächsten Patterns, verteilt über Länge mal Chain Repeat; der letzte Schritt erreicht das neue Tempo.
Es liest die Kette beim ersten Schritt nach PLAY oder einem Patternwechsel, weil die Firmware das neue Pattern erst dann im
RAM hat. STOP setzt das Tempo zurück, mit dem das Pattern gestartet ist. GLIDE SWITCH: bestätigt MENU beim Spielen ein
Pattern, das am Rad gewählt ist (unten `NEXT:`), gleitet das Tempo vom Tempo in diesem Moment zum gespeicherten Tempo dieses
Patterns, verteilt über den Schritt der Bestätigung und die Schritte bis zum Sequenzende, wo die Firmware wechselt: bei
Schritt 1 bestätigt über das ganze Pattern, in der Mitte über die zweite Hälfte. Das Plugin sieht die Bestätigung über
`korg.nextPattern` (API 18) bei jedem Schritt; Blättern allein (`VIEW:`) zählt nicht, mit PATTERN CONFIRM OFF gibt es
nichts zu sehen. Ein bestätigtes Pattern gewinnt über die Kette, wie bei der Firmware. Nimmt EXIT die Bestätigung zurück,
gleitet die Kette weiter, ohne Kette geht das Tempo auf den Stand vor der Bestätigung zurück. Eine neue Bestätigung startet
von vorn vom Tempo in dem Moment. STOP wendet ein bestätigtes Pattern wie die Firmware gleich an, mit seinem Tempo. Weil
`korg.tempo` das Tempo des Patterns im RAM setzt, gilt es bis STOP als ungespeicherte Änderung. Im Simulator geprüft
(`test/script-bpm-glide.test.mjs`), am Gerät nicht.
In BLECHTRIBE 1.5 ist BPM Glide eingebaut: BLECH > FEATURES > GLIDE CHAIN und GLIDE SWITCH (Vorgabe OFF, gespeichert mit den
BLECH-Einstellungen), gleiche Regeln, nur das Pattern zählt, das wirklich spielt. Das Plugin bleibt im Katalog für ältere
Firmware; auf 1.5 nicht zusätzlich laufen lassen, sonst setzen beide das Tempo.

**Momentary Mute** (nach dem Vorbild des Korg ESX) braucht
API 15 und läuft im Hintergrund. Mutes ändern sich nur, solange PART MUTE gehalten wird: PART MUTE gehalten, schaltet ein
Pad seinen Part stumm oder wieder an, und die Pads zeigen die Mutes. PART MUTE losgelassen, spielen die Pads wie im Modus
TRIGGER und zeigen, was TRIGGER zeigt. Das macht alles die Firmware: PART MUTE schaltet ihren Pad-Modus schon beim Druck
um und hält ihn nach dem Loslassen (im Emulator gemessen). Das Plugin drückt beim Loslassen von PART MUTE mit
`korg.pressKey` TRIGGER für die Firmware, mehr nicht; es hält weder Tasten noch Pads. Die Taste TRIGGER leuchtet danach,
weil die Firmware im Modus TRIGGER ist. SHIFT + PART MUTE bleibt bei der Firmware, und wer bei gehaltenem PART MUTE eine
andere Modus-Taste drückt, bleibt in deren Modus. Die Seite MOMENT MUTE im Menü BLECH schaltet es an (1) und aus (0: PART
MUTE bleibt ein Modus wie ohne das Plugin), `korg.store` behält die Einstellung. Im Simulator
(`test/script-moment-mute.test.mjs`) und im Emulator (`tools/emu/plugin_catalog15_cases.py`, Hacktribe, rot, blau)
geprüft, am Gerät nicht.

**Gate Hold** braucht API 15 und läuft im Hintergrund. Im Modus Gate Arp
bleibt die Note dort, wo der Finger das Touchpad zuerst berührt: `korg.touchLockX` hält das X fest, das die Firmware sieht,
Y bleibt das des Fingers. Bewegt sich der Finger danach, wählt X von links nach rechts den Gate-Arp-Rhythmus des Patterns
(die Seite GATE ARP im Pattern-Menü, 0 bis 49) mit `korg.seq.setPatternValue`. Finger weg setzt den Rhythmus zurück, den
das Pattern hatte, ein Patternwechsel mit Finger auf dem Pad merkt sich den des neuen Patterns. Den Touchpad-Modus führt
die Firmware, bis eine andere Modus-Taste kommt (im Emulator gemessen, [Messung](../messungen/2026-11-03-plugin-api15.md)):
GATE ARP schaltet Gate Arp ein, MASTER FX und TOUCH SCALE beenden es, SHIFT + GATE ARP und SHIFT + MASTER FX öffnen nur
ihre Menüseite. Das Plugin folgt diesen Tasten; in Master FX und Touch Scale bleibt das Touchpad unberührt. Die Seite
GATE HOLD im Menü BLECH schaltet es an (1) und aus (0). Plugins laufen einmal je Bild (40 ms): bewegt sich der Finger
in den ersten 40 ms nach dem Aufsetzen, kann die Firmware diese Bewegung noch sehen (hergeleitet). Im Simulator
(`test/script-gate-hold.test.mjs`) und im Emulator (`tools/emu/plugin_catalog15_cases.py`, Hacktribe, rot, blau) geprüft,
am Gerät nicht.

**Step Copy** braucht API 15 und läuft im Hintergrund. Es kopiert die Steps eines Takts (16 Steps) des Patterns, das läuft,
in einen anderen Takt, damit eine Figur nicht noch einmal eingespielt werden muss. Ein Pattern ist 1 bis 4 Takte lang. Drei
Seiten im Menü BLECH: STEP COPY FROM (Quelltakt, 1 bis 4), STEP COPY TO (Zieltakt 1 bis 4, 0 ist jeder Takt nach der Quelle
bis zur Länge des Patterns) und STEP COPY (1 kopiert den gewählten Part, 2 alle 16 Parts, 0 nichts). Kopiert wird, wenn das
Rad 0,6 s auf 1 oder 2 geruht hat, die Werte beim Drehen dazwischen kopieren nichts; zum erneuten Kopieren auf 0 und zurück
drehen. Kopiert wird je Step: an oder aus, die vier Notenplätze (also auch Akkorde), Velocity, Gate und Trigger, mit
`korg.read.patternBytes` und `korg.seq.writeSteps`. Ein Zieltakt hinter der Länge verlängert das Pattern bis dorthin
(`korg.seq.setPatternValue`, der Setter von LENGTH im Pattern-Menü), "jeder Takt danach" bleibt in der Länge. Ein Quelltakt
hinter der Länge oder derselbe Takt als Quelle und Ziel kopiert nichts. **Nicht kopiert:** die Motion Sequence (die API
liest Motion-Bytes, hat aber keinen Aufruf, der sie schreibt) und die Werte des Parts. Gespeichert wird nichts: WRITE
sichert das Pattern wie immer. Firmware: die hier gemessene Seitenliste ([Tastenkombinationen](../tastenkombinationen.md))
kennt COPY PART (Part Util 1/4) und CLEAR SEQUENCE, aber kein Kopieren eines Takts innerhalb eines Patterns. Im Simulator
(`test/script-step-copy.test.mjs`) und im Emulator (`tools/emu/plugin_catalog15_cases.py`, Hacktribe, rot, blau) geprüft,
am Gerät nicht.

**303Pattern** (aus der Community) ist eine App unter TOOLS. Sie erzeugt aus einer von 14 Skalen ein zufälliges
16-Schritt-Pattern mit Accent-, Slide- und Tie-Steps (der Algorithmus des Pattern303 VST), leuchtet die Pads der Steps mit Note
und schreibt das Pattern in den Sequencer. Steps lassen sich sperren, ein neues Pattern lässt sie dann in Ruhe; der Regler setzt
die Gate-Länge, ein Menü in der App hält Skala, Grundton, Dichte, Slide, Tie und Accent. Im Simulator durch Kompilieren geprüft, nicht am Gerät.

**EUCLID FLOW** (aus der Community) ist eine App unter TOOLS, ein euklidischer Rhythmusgenerator: Er verteilt
eine Zahl von Schlägen so gleichmäßig wie möglich auf die Steps des Patterns (16 bis 64, nach seiner Länge), verschiebt sie um
die Rotation und schreibt sie mit TAP in den gewählten Part, auf dem Grundton des Patterns mit Velocity 100 und Gate 96. Vorher
schaltet er alle Steps des Parts aus. Im Katalog reagieren die Tasten nur bei offener App: die Handler einer App laufen vom Start
an, und TAP bei geschlossener App hätte sonst den Part überschrieben. Im Simulator geprüft (`test/script-community-catalog.test.mjs`), nicht am Gerät.

**LIVE RELOAD** (aus der Community) ist eine App unter TOOLS. SHIFT + 1 setzt die Klangwerte aller 16 Parts
auf den gespeicherten Stand des Patterns zurück, ohne die Wiedergabe anzuhalten, SHIFT + 2 blendet die Regler-Werte (Cutoff,
Resonance, EG Int, Attack, Decay, Level, Pan) in drei Stufen dorthin. Gelesen wird mit `korg.read.patternValue`, geschrieben mit
`korg.seq.setPartValue`. Sample, IFX an und Typ, Voice Assign und MFX Send bleiben, wie sie sind. Ein Patternwechsel bricht ab.
Im Simulator geprüft, laut Autor am Gerät.

**RANDOM SLOT** (aus der Community) ist eine App unter TOOLS: ein Zufallsgenerator mit Spielautomat für einen
Part. Die Pads wählen den Part (`korg.padHold`, solange die App offen ist), 1 würfelt Klangwerte, 2 eine Melodie über 64 Steps,
3 und 4 ändern Klang oder Steps ein wenig. PART MUTE schaltet den Part solo und stellt die Mutes danach wieder her. Gespeichert
wird nichts. Im Simulator geprüft, laut Autor am Gerät.

**Better Accent** (aus der Community, nach dem TD-3-MO) läuft im Hintergrund unter TOOLS. Ein Step mit
Velocity über 96 ist ein Accent: beim `step` schreibt es für diesen Part die Accent-Werte von EG INT, DECAY und LEVEL, beim
nächsten Step ohne Accent die normalen. SHIFT + EG INT, DECAY oder LEVEL setzt die Accent-Werte des gewählten Parts und zeigt sie
in einem Fenster (`korg.knobHold` hält die drei Regler dann von der Firmware fern). STOP stellt die normalen Werte wieder her. Es
wirkt auf alle 16 Parts, schreibt nur am Anfang und am Ende eines Accents und lässt Parts ohne gesetzten Accent-Wert in Ruhe. Die
normalen Werte liest es am Anfang jedes Accents, weil `patternChange` schon bei der Wahl kommt und das Pattern erst später lädt. Ein WRITE während eines Accents speichert die Accent-Werte. Im Simulator geprüft, laut Autor am Gerät.

**Easy Slides** (aus der Community) läuft im Hintergrund unter TOOLS: ein TIE-Step (Gate über 96) und der
Step danach bekommen 35 mehr Glide, die zwei Noten gleiten ineinander. SHIFT + PITCH/GLIDE setzt das Grund-Glide des
gewählten Parts, STOP stellt es wieder her. Im Katalog wirkt es nur auf die Parts 1 bis 8, deren Glide es sich beim Start und
bei einem Patternwechsel merkt (`maxParts = 8`). Im Simulator geprüft (`test/script-community-catalog.test.mjs`), laut Autor am Gerät.

**Pad Finger** (aus der Community, als Touch Pad Tester) ist eine App unter TOOLS und braucht
API 15. Solange sie offen ist, zeigt sie oben links X und Y des Touchpads (Rohwerte 0 bis 1023) und ein Fadenkreuz, wo der
Finger liegt. TAP schaltet zwischen LOCK (Vorgabe) und FREE, oben rechts angezeigt: mit LOCK hält `korg.touchLockX` das X,
das die Firmware sieht, dort, wo der Finger aufsetzt, Y bleibt das des Fingers; Finger heben, FREE oder die App schließen
lässt los. Im Simulator geprüft (`test/script-community-catalog.test.mjs`), nicht am Gerät.

**Blechy Run** ist eine App unter GAMES und braucht API 6: ein Endlos-Läufer mit Blechy, dem Maskottchen, als kleines
Bild (20 x 24 Pixel, aus den Sprites calm und walk in `assets/blechy/sprites`, beim Treffer mit Kreuzen als Augen). Von rechts
kommen Blöcke in drei Größen, jede Taste außer PLAY, STOP und REC, ein Pad oder das Touchpad lässt ihn springen. Alle 2 s wird
es etwas schneller, bis zum Höchsttempo nach gut einer Minute. Ein Treffer zeigt GAME OVER und den Punktestand; der beste
bleibt mit `korg.store` (Platz 0) auf der Karte und steht oben links als HI. Nach einer kurzen Pause starten dieselben Tasten
den nächsten Lauf, EXIT verlässt das Spiel. Die Pads spielen dabei weiter die Electribe. Im Simulator geprüft
(`test/script-community-catalog.test.mjs`), nicht am Gerät.

**System Info** ist eine App unter TOOLS: sie zeigt, auf welcher Electribe das Plugin läuft, die BLECHTRIBE-Version, wie viele
Insert- und Master-Effekte und Sample-Slots die Firmware hat und ob das Gerät am Netzteil oder auf Batterie läuft, mit dem
Ladestand wie das Symbol oben rechts. Alle Werte kommen aus dem Objektbaum (`korg.system.device`, `korg.system.version`, `korg.system.power`); das Bild wird einmal je Sekunde neu gezeichnet.

**VU Meter** ist eine App unter TOOLS: zwei Balken zeigen den Ausgangspegel wie die Pegel-LEDs (`korg.audio.level`, alle 40 ms
neu), jeder mit einer Marke, die seinen Spitzenwert eine Sekunde hält. Welche Seite links ist, ist am Gerät nicht geprüft, die
Balken heißen darum 1 und 2.

**Spettro** ist eine App unter TOOLS: das Spektrum des gewählten Parts oder nach MENU von allem zusammen (ALL, bleibt
gespeichert), 64 Balken von 20 Hz bis 20 kHz (EDIT>: 20 Hz bis 2 kHz), 0 bis 96 dB, über `korg.audio.capture`, `korg.audio.spectrum` und
`korg.audio.frequency`. An den bis zu vier lautesten Spitzen steht die Frequenz in Hz. Die Punkte über den Balken fallen langsam, die Zahlen
gehören zu ihnen. EDIT< hält das Bild. Pads, Regler und alle Tasten außer MENU, WRITE, SHIFT und EDIT gehen weiter an die Firmware. Nur auf dem
Sampler: auf der blauen Electribe sagt die App das.

**MIDI Echo** läuft im Hintergrund: jeder Pad-Anschlag geht auch als MIDI-Note auf einem eigenen Kanal hinaus, Pad 1 als Note 36
bis Pad 16 als Note 51, mit der Velocity des Pads, beim Loslassen folgt ein Note Off auf dem Kanal des Note On. Die Seite MIDI
ECHO CH im Menü BLECH wählt den Kanal 1 bis 16, 0 schaltet es aus. Der MIDI SEND FILTER gilt wie für die Noten der Firmware.

**Motion Clear** läuft im Hintergrund: löscht die Motion Sequence des gewählten Parts (bei allen Parts die aller Parts) mit
`korg.motion.clearPart`, wie Part Util CLEAR MOTION. Die Seite CLEAR MOTION im Menü BLECH bestätigt beim Drehen auf 3, unter 3
ist sie wieder scharf. Es ändert nur das Pattern im RAM, WRITE behält es.

**STOP-Takt** braucht API 11 und läuft im Hintergrund. Solange der Sequencer läuft, blinkt die STOP-LED im Tempo des
Patterns: das Ereignis `beat` macht sie auf jeder Viertel an, `korg.afterSteps(1, ...)` einen Schritt später aus, mit
BEAT 8 also auf jeder halben Note kurz. Bei STOP und in der Pause ist sie aus; `korg.cancel` räumt dann den Timer ab. Die
PLAY-LED fasst das Plugin nicht an, sie zeigt wie in der Firmware Spielen und Pause. Die Firmware schreibt die STOP-LED im
Emulator nie. Die Kennung im Katalog bleibt `playtakt`. Es ist
zugleich das Beispiel des Katalogs für die Timer. Im Simulator (`test/script-play-takt.test.mjs`) und im Emulator
(`tools/emu/timer_cases.py`, Hacktribe, Rot und Blau, gegen denselben Ablauf ohne Plugin) geprüft, am Gerät nicht.

## Der Editor

Der Editor ist CodeMirror 6 (`site/app/script-editor.mjs`). Das Paket liegt fertig gebaut in `site/vendor/codemirror.mjs`, die Seite lädt nichts aus dem
Netz. Neu bauen: `npm install`, dann `npm run build:codemirror` (`tools/build-codemirror.mjs`; esbuild und die CodeMirror-Pakete sind
Entwicklungsabhängigkeiten, die Lizenztexte liegen in `site/vendor/codemirror.LICENSE.txt`, siehe NOTICE). Die Farben kommen aus
`src/script/highlight.mjs`, einem kleinen Tokenizer, der knapp 100 KiB kleiner ist als die JavaScript-Grammatik.

**Woher die Texte kommen:** die Funktionen, Ereignisse und Werte stehen in
`data/script/contract.mjs`, ihre deutschen Beschreibungen in `data/script/describe.mjs`,
die Namen der Tasten und LEDs in `data/script/names.mjs`, der Objektbaum in `data/script/objects.mjs`. `src/script/editor-model.mjs` macht daraus
Vervollständigung, Hinweis und Hover als reine Funktionen von Text und Cursor
(`test/script-editor-model.test.mjs`). `test/script-describe.test.mjs` schlägt fehl, wenn
eine Funktion oder ein Ereignis des Vertrags keine Beschreibung hat: wer einen Eintrag
in den Vertrag aufnimmt, schreibt den Satz dazu. Ein neues Blatt des Objektbaums steht ohne weiteres in der
Vervollständigung; ein Test geht jedes Blatt Punkt für Punkt ab.

Die Vorlagen für neue Plugins stehen in `data/script/templates.mjs`, die Vorschau in `src/script/sim.mjs`, die Sperre des Exports in
`src/script/gate.mjs`.

## Im Emulator geprüft

Alles hier lief in der echten Firmware (2.02 mit Hacktribe) im Emulator mit virtueller Karte oder in [Unicorn](../glossary.md#unicorn) ohne Firmware.

- Compiler, Prüfer und Referenz-VM in JavaScript (`src/script/`), die Seite
  Plugins mit Lauf, Probe und Export (`site/app/scripts.mjs`), Tests in
  `test/script-*.test.mjs`. Blockformat 2, API Version 42
  (`data/script/contract.mjs`).
- ARM-VM (`tools/patch/script_vm.s`): alle 34 Opcodes, die Vergleichsfälle gegen
  die JS-VM stimmen ([Messung](../messungen/2026-10-14-skript-arm-vm.md)).
- Eingangsfilter (`0xC002837C`) und Rahmenhaken (`0xC00836FC`,
  `tools/patch/script_hooks.s`): Ring mit 64 Plätzen, 25 Hz, gemeinsames Budget von
  5 ms, ein Fehler schaltet nur das auslösende Plugin ab, die Firmware bleibt
  bedienbar ([Messung](../messungen/2026-10-14-skript-haken.md)).
- `korg.led` (`tools/patch/script_led.s`): im Firmwarelauf sendet `ready` den
  Nullwert einmal, ein Tastendruck 255 und 0 je ein Paket, alle 88 LEDs auf einmal
  ergeben 88 Pakete ([Messung](../messungen/2026-10-14-skript-led.md)).
- Display (`tools/patch/script_display.s`): die Fälle Byte für Byte gleich dem
  Browsermodell, auch das Fehlerbild, Menüs der Firmware bleiben sichtbar
  ([Messung](../messungen/2026-10-14-skript-display.md)).
- Kartenlader (`tools/patch/script_card.s`): eine Datei mit zwei Blöcken lädt und
  läuft, ein einzelner kaputter Block wird übersprungen. Falsche Prüfsumme, falsche
  Kennung, eine abgeschnittene Datei und EXIT beim Einschalten lassen die Firmware
  wie im Original starten ([Messung](../messungen/2026-10-14-skript-karte.md)).
- Dauerhafte Werte (`tools/patch/script_store.s`): ein Zählerstand übersteht Aus-
  und Einschalten über die virtuelle Karte
  ([Messung](../messungen/2026-10-14-skript-speicher.md)).
- Steps schreiben (`tools/patch/script_seq.s`): ein Plugin schreibt Steps in Part 1, während das Pattern läuft, und der
  Sequencer spielt sie (MIDI-Ausgang des Emulators: die Noten in der Reihenfolge der Steps), die Bytes im Pattern sind die
  des Browsermodells, die Pads zeigen danach die geschriebenen Steps; am Gerät nicht gehört
  ([Messung](../messungen/2026-10-26-plugin-steps.md)). Geschrieben werden dieselben Bytes im Step wie beim Würfeln mit SHIFT + PART ERASE
  ([Messung](../messungen/2026-10-16-wuerfeln.md)).
- Steps lesen (`korg.seq.getOn`, `getGate`, `getNote`): auf Hacktribe, rot und blau
  ([Messung](../messungen/2026-11-06-plugin-api22-step-getters.md)).
- Uhr, Lesen, Handeln, Sequencer-Ereignisse, Hintergrundlicht und LED-Sperre
  (`tools/patch/script_hw.s`, `tools/patch/script_events.s`). Befund: die Firmware
  kennt für Mute nur Umschalten, `korg.mute` liest darum den Zustand zuerst
  ([Messung](../messungen/2026-10-14-skript-hardware.md)).
- Snake läuft als App aus dem Menü: 150 Rahmen in der Firmware, das Display-RAM ist
  danach Byte für Byte gleich dem Browsermodell, `frame` braucht höchstens 0,103 ms
  ([Messung](../messungen/2026-10-14-skript-snake.md), [Apps](../messungen/2026-10-14-plugin-apps.md)).
- Apps und Display (`tools/patch/script_app.s`, [Messung](../messungen/2026-10-14-plugin-apps.md)):
  das Laden ändert das Display nicht, eine App öffnet im Menü unter GAMES oder TOOLS und
  zeichnet erst dann, EXIT schließt sie und zeigt das Menü BLECH auf ihrem Eintrag (ENTER öffnet sie wieder), ein
  zweites EXIT den Hauptbildschirm, Pixel für Pixel der eines Geräts ohne App, EXIT lässt sich nicht abfangen (App und `korg.display.take()`),
  ein Plugin ohne Display zeichnet nichts.
- Blechy ist in BLECHTRIBE eingebaut, die letzte Seite des Rings: im Emulator ohne Karte geladen, winkt nach etwa einer
  Sekunde einmal je Landung, geht dann über das Display, redet an den Rändern, antippen, streicheln, bei PLAY in die Mitte,
  zuhören und Schranz, EDIT und EXIT blättern weg, mit EXIT beim Einschalten fehlt er; der teuerste Rahmen braucht 0,40 ms
  ([Messung](../messungen/2026-10-15-blechy.md)).
- Menü BLECH (`tools/patch/script_menu.s`): zwei Ebenen mit Gruppen, Zähler und Schild je
  Gruppe, EXIT geht eine Ebene zurück, WRITE, MENU als ENTER, Einstellungen, Plugin-Seiten,
  Apps, EXPORT ALL PLUGINS und SET INIT PATTERN in DATA UTILITY, PLUGIN RUNTIME in GLOBAL PARAMETERS, SYNC GROUP
  hinter CHAIN REPEAT, die Liste in MANAGE PLUGINS, fremde Plugins, `korg.menu.add`; jede Seite ist ohne dritte
  Zeile gezeichnet, ein Fall prüft alle auf Überlappung
  ([Messung](../messungen/2026-10-14-blech-menue.md)).
- Firmwaredatei: das Patch-Set `data/patches/blech.json` (Startbild-Editor, MFX 2,
  Plugin-Laufzeit mit Menü, Kartenordner `blechtribe`, Blech-Startbild) ist gebaut
  und im Emulator geprüft ([Gerätedatei](../geraetetests/blech-datei.md)).

Der Platz im Abbild: VM und aller Code der Laufzeit ab `0xC0150300`, Laufzeit ab `0xC01AE000`,
alles in dem Bereich, der in den eigenen Abbildern FF ist (offline gemessen). Der Pool liegt
außerhalb des Abbilds bei `0xC276F000` bis `0xC278F000`. Der Block von Blechy liegt außerhalb davon bei `0xC0184000`
(9940 Byte), im FF-Lauf `0xC01720B0` bis `0xC01A0000`, in dem auch der Patternwechsel und
der Ladebalken liegen; dort ist am Gerät noch nichts geprüft.

## Am Gerät gelaufen

Die Firmwaredatei mit der Laufzeit läuft am eigenen Gerät. Das Menü BLECH, das Laden von
Plugins, EXPORT ALL PLUGINS und `korg.store` haben dort Dateien auf der Karte gelesen und geschrieben
(`e2sPlugin.all`, `store.a.bin`, `store.b.bin`), die Anpassung, die Seiten von FEATURES und
SPLASH IMPORT und DRAW sind am Gerät bedient; die Anordnung mit MANAGE PLUGINS und EXPORT ALL PLUGINS in DATA UTILITY ist am Gerät **offen**. Die Wünsche aus diesen Tests stehen in den Messungen ([Plugin bleibt aus](../messungen/2026-10-18-plugin-bleibt-aus.md),
[Importliste](../messungen/2026-10-19-plugin-import-liste.md),
[Sync und Menüs](../messungen/2026-10-22-sync-und-menues.md)). Was eine Messung nur im Emulator
gespielt hat, sagt sie selbst. Die Schrittliste für einen eigenen Test:
[Firmwaredatei](../geraetetests/blech-datei.md).

## Offene Fragen

- **Am Gerät nicht eigens gemessen:** die Zeit je Rahmen gegen das Budget von 5 ms
  (hergeleitet etwa 0,17 ms je Snake-Rahmen), ein Hörtest auf Aussetzer bei Musik und
  Snake, das Hintergrundlicht auf Batterie mit Power Save "Auto", die LED-Sperre.
- **Timer3:** die Periode von einer Sekunde ist im Emulator gemessen, am Gerät nicht
  gelesen.
- **Haken `save`:** im Emulator eingehängt, dort aber nicht ausgelöst (WRITE auf
  Global schreibt Flash). Die Wirkung ist nur im Unit-Test geprüft.
- **Karte:** ein Schreibvorgang auf einer echten Karte kann länger als ein Rahmen
  dauern, gemessen ist das nicht. Gegen gleichzeitigen Kartenzugriff der Firmware
  schützt nur der offene Hauptbildschirm. Was die Firmware tut, wenn
  `KORG/blechtribe/` auf der Karte fehlt, ist im Emulator nicht gespielt.
- **Echte `e2sSample.all`:** der Kartenlader wird im Test nicht mit einer echten
  Datei gespielt, weil keine Korg-Daten im Repository liegen dürfen. Der Haken sitzt
  an der Stelle, die die [Recherche zur virtuellen SD](virtuelle-sd.md) beschreibt.
- **LEDs:** die Grenze von 400 Paketen je Sekunde gilt nur bei etwa 25 Hz Aufrufen
  des Rahmens, ein dauerhaft abgelehnter Index blockiert die übrigen LEDs ohne
  Meldung, und das Ausschalten der Interrupts setzt einen privilegierten Modus
  voraus ([Messung](../messungen/2026-10-14-skript-led.md)).
- **Menü:** kein Schalter für das Startbild, lange Namen werden abgeschnitten, die Liste
  von MANAGE PLUGINS zeigt höchstens 64 Plugin-Dateien und sagt mit LIST FULL, wenn es mehr gibt
  ([Messung](../messungen/2026-10-14-blech-menue.md), [64 Dateien](../messungen/2026-10-30-plugin-liste-64-entfernen.md)); wie lange das Öffnen mit vielen Dateien
  am Gerät dauert, ist offen (im Emulator 0,9 s bei 64).
- **Seiten in GLOBAL PARAMETERS und DATA UTILITY:** unsere Seiten gehören zum Bildschirm BLECH. DATA UTILITY
  ordnet sie und Korgs Funktionen über Gruppentabellen; Korgs Funktionsliste behält ihre Zustandsmaschine
  (`0xC0061A24`, auf der roten 40 Zustände). Die Tabellen und Unterzustände der Korg-Funktionen bleiben unberührt
  ([Messung](../messungen/2026-10-14-blech-menue.md), Abschnitt "DATA UTILITY").
  `e2sCustom.all` von EXPORT ALL CUSTOM liest beim Start noch nichts; einen Lader dafür gibt es nicht.
- **Apps am Gerät:** das Öffnen und Schließen, der Neuzeichner des Hauptbildschirms
  (Byte `[SCREEN_MANAGER] + 0x10 + 0x4C`, der Bildschirm-Manager hinter `0xC03404C0`; eine feste Adresse geht nicht, weil die
  Heap-Objekte mit dem Flash-Inhalt wandern, auf einer fremden roten um 0x3320) und die Tasten der offenen App sind nur im
  Emulator gespielt.
- **Start-Haken auf einem fremden Gerät:** ein Fremdbericht (Laufzeit 1.4.0 in fremden ROMs, gemessen auf einem roten
  Sampler per Stub-Peek, nicht von uns) sah `script_early_hook` (`0xC0038D34`) und `script_card_hook` (`0xC0038D68`) nie
  laufen, Rahmen-, Eingangs- und Licht-Haken schon: kein `menu_arm`, kein BLECH im Ring, keine Plugins. `0xC0038D34` ist
  Slot 2 der Klasse mit Vtable `0xC00A7B38`, gerufen aus der Nachrichtenpumpe der Bildschirmverwaltung (`0xC002D79C`), also
  ein Nachrichten-Handler des Lade-Bildschirms, kein fester Startbefehl. Gemessen wurde nur beim Start über DFU und GDB,
  nicht beim Kaltstart. Auf unserem roten Gerät laufen die Plugins nach dem Kaltstart (hergeleitet: betrifft uns
  wahrscheinlich nicht). Der vorgeschlagene Ausweg `late_arm` (im Rahmen-Haken nach 100 Rahmen scharf schalten, wenn der
  Hauptbildschirm steht, nie nach EXIT beim Start) ist nicht übernommen; sein Patch setzt auf 1.4.5 auf und belegt
  `0xC019F800`, das kein Patch anmeldet. Quelle: Messung 2026-11-01/omnitribe-laufzeit-1.4.0
- **Format 2:** der Aufschlag der 16-Bit-Operanden ist hergeleitet (Abschnitt
  [Format 2 und die Kosten](#format-2-und-die-kosten)), in den genannten Messungen nicht gesondert
  nachgemessen.

## Namen im Quelltext

Im Quelltext und in den Tests heißen die Plugins `script`: `src/script/`, `data/script/`, `site/app/scripts.mjs`, `tools/patch/script_*.s`. Messungen tragen
`skript` im Dateinamen (`docs/messungen/2026-10-14-skript-*.md`).
