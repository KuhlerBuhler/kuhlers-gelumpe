# Das Menü BLECH

Deutsche Version | [English version](blech-menu.en.md) | [Alle Seiten](../plugins.md)

Mit BLECHTRIBE hat die Electribe ein eigenes Menü. Dort schaltest du Plugins und Funktionen, öffnest Apps und stellst Farben ein. Ein
Plugin erreicht dieselben Einstellungen über `korg.menu.blech`, siehe [Einstellungen und Menüseiten](settings.md).

## Hinkommen und bedienen

1. MENU drücken und mit EDIT blättern, bis BLECH erscheint. Es liegt hinter den Seiten von Event.
2. MENU öffnet die Liste der Gruppen, EDIT blättert, MENU öffnet eine Gruppe. MENU wirkt hier als ENTER.
3. Das große Rad ändert den Wert. Fast alles gilt sofort.
4. WRITE speichert. Ist AUTO SAVE an, reicht es, das Menü zu verlassen.
5. EXIT geht eine Ebene zurück. MENU auf dem Hauptbildschirm führt dorthin, wo du aufgehört hast.

| Gruppe | Was darin ist |
|---|---|
| FEATURES | Funktionen von BLECHTRIBE an und aus |
| PLUGINS | Die Plugins auf der Karte |
| CUSTOMIZATION | Display, LEDs, Pad-Farben, Energiesparen, Startbild |
| GAMES, TOOLS | Die [Apps](display.md), sobald eine da ist |
| VERSION | Version von BLECHTRIBE, darunter die Firmware |

Solange das Menü offen ist, bekommen Plugins keine Eingaben. So kann keines das Menü sperren. Wer beim Einschalten EXIT hält, startet
ohne das Menü, ohne Plugins und mit den Einstellungen der Firmware.

Dauert etwas länger, zeigt das Display „Working...“. Meldungen wie „saved“ oder „no card“ stehen an der Stelle des Werts, bis du drehst
oder blätterst.

Die Einstellungen speichert die Electribe in sich selbst und, wenn eine Karte steckt, auch auf der Karte. Ohne Karte steht dann „saved in flash“ da.
Beim Einschalten gilt die Karte. Tauschst du sie danach gegen eine mit anderen Einstellungen, gelten diese sofort und das Display fragt
„SAVE TO FLASH?“: MENU behält sie, EXIT nimmt sie nur für jetzt ([Messung](../messungen/2026-11-13-einstellungen-flash.md) im Emulator).

## PLUGINS

PLUGINS öffnet die Liste aller Plugins. Ein Blatt mit zwei Linien heißt an, ein leeres Blatt aus. Rad und EDIT blättern, MENU öffnet das
Plugin mit seinen Seiten:

| Seite | Was sie tut |
|---|---|
| ACTIVE | Das Rad schaltet das Plugin an und aus, auch für den nächsten Start |
| DESCRIPTION | Zeigt seine Beschreibung, das Rad scrollt |
| Eigene Seiten | Was das Plugin mit `korg.menu.add` anlegt |
| REMOVE | Zweimal MENU löscht es von der Karte |

- **WRITE=ALLOW** steht bei einem Plugin, das der Editor nicht geprobt hat. Es startet erst, wenn du mit WRITE zustimmst.
- **`DIV_ZERO L3`** oder Ähnliches heißt: das Plugin hat in dieser Zeile einen Fehler gemacht und ist aus. Die Fehler stehen unter
  [Sprache und Aufbau](language.md#wenn-etwas-schiefgeht).
- **„LIST FULL“** kommt, wenn mehr als 64 Plugin-Dateien auf der Karte liegen. Die Liste zeigt 64.
- **Auf der blauen Electribe** bleibt die Datei bei REMOVE auf der Karte („file stays on card“).
- **Ein Plugin, zu dem es keine `.blech` gibt,** steht nur in `e2sPlugin.all`. Schaltest du es aus, bleibt es nach WRITE auch beim nächsten Start aus.
- **Alle Plugins auf einmal** schaltet PLUGIN RUNTIME ab dem nächsten Start aus, die letzte Seite von GLOBAL PARAMETERS.

## FEATURES

| Seite | Werte | Wirkung |
|---|---|---|
| MFX 2 | ON, OFF | Zweiter Master-Effekt auf TOUCH SCALE, ab dem nächsten Start |
| PATTERN CONFIRM | ON, OFF | Ein neues Pattern wartet auf MENU, siehe unten |
| TAP MOTION | OFF, ON, ONCE | TAP schaltet die Motion Sequence des gewählten Parts, siehe unten |
| NOTE ASSIST | ON, OFF | Die Pads zeigen, welche Noten und Akkorde passen |
| LAST PATTERN | ON, OFF | Startet mit dem Pattern, das zuletzt gewählt war |
| STEREO 1 PAD | ON, OFF | Ein Stereo-Sample belegt nur sein eigenes Pad (nur rot) |
| GLIDE CHAIN | ON, OFF | Das Tempo gleitet in einer Kette zum Tempo des nächsten Patterns |
| GLIDE SWITCH | ON, OFF | Das Tempo gleitet zum Pattern, das du mit MENU bestätigt hast |
| TOUCH BPM SYNC | OFF, 1/1 bis 1/16 | Der Master-Effekt startet erst auf dem nächsten Teil des Takts, siehe unten |
| TUBE | ON, OFF | Röhrenklang am Ausgang, auch auf der Aufnahme |
| TUBE DRIVE | 1 bis 7 | Wie kräftig die Röhre angetrieben wird, die Höhen werden dabei weicher |
| TUBE ASYM | 0 bis 7 | Wie ungleich die Röhre verzerrt, 0 ist symmetrisch |
| KEY PADS | ON, OFF | KEYBOARD halten und ein Pad drücken setzt die Tonart, siehe unten |
| FILTER TOGGLE | ON, OFF | SHIFT + LPF, HPF oder BPF schaltet das Filter des Parts aus und wieder an |
| AUTO SAVE | ON, OFF | Geänderte Einstellungen werden beim Verlassen des Menüs gespeichert |
| USB AUDIO | ON, OFF | Schickt den Ton über USB an die App, ab dem nächsten Start, siehe [USB AUDIO](../hintergrund/usb.md#usb-audio) |
| BUILD MODE | MENU öffnet ihn | Baut einen Klang Schicht für Schicht durch Aufnehmen (nur rot), siehe [Build Mode](../hintergrund/build-mode.md) |

Eine Seite fehlt, wenn die Funktion in deiner Firmware nicht enthalten ist. TUBE, KEY PADS und FILTER TOGGLE sind im Emulator geprüft, am
Gerät nicht.

### MFX 2

Mit MFX 2 spielt TOUCH SCALE den zweiten Master-Effekt. SHIFT + TOUCH SCALE schaltet auf ihn und öffnet MFX TYPE, dort wählt das große Rad den
Effekt. GATE ARP gibt Gate Arp mit Touch Scale, noch einmal gedrückt Touch Scale allein. Im Emulator gemessen
([Messung](../messungen/2026-10-10-mfx-umschalter.md)).

### PATTERN CONFIRM

Beim Spielen zeigt das Rad ein anderes Pattern erst nur an: unten steht `VIEW:`, die Taste MENU blinkt. MENU bestätigt, dann steht dort
`NEXT:`, und die Electribe wechselt am Ende des Patterns.

- **Vorschau:** Pads und Info-Texte zeigen schon das andere Pattern. PART MUTE stellt seine Mutes ein, bevor es spielt.
- **Einen Part holen:** ein Druck auf ein Pad kopiert diesen Part sofort ins laufende Pattern, ohne Wechsel. Das Pad schaltet ihn danach stumm
  und wieder an.
- **Gestoppt mit ungespeicherten Änderungen** wartet das Rad ebenso auf MENU. EXIT bringt dich zu deinem Pattern zurück, die Änderungen bleiben.
  STOP und PLAY beenden das Blättern ohne zu laden. Die Pads und MIDI Program Change wechseln weiter direkt.
- **OFF** verhält sich wie die Firmware ohne BLECHTRIBE.

### TAP MOTION

- **ON:** TAP schaltet die Motion Sequence des gewählten Parts um. Hältst du TAP länger als 0,3 Sekunden, gilt es nur, solange du hältst.
- **ONCE:** die Bewegung spielt bis zum Ende des Patterns und geht dann aus.
- **OFF:** TAP ist das Tap-Tempo.

### NOTE ASSIST

Im Modus KEYBOARD leuchten nach einer Note die Pads der passenden Noten rosa, je besser sie passen, desto heller. Beim Spielen blenden sie aus,
gestoppt bleiben sie stehen. Im Modus CHORD zeigen die Pads ebenso, welche Akkorde gut folgen, bei Skalen mit sieben Tönen.

### TOUCH BPM SYNC

Berührst du das Touchpad, während das Pattern läuft, wartet der Master-Effekt auf den nächsten Teil des Takts und startet genau dort. So sitzt
er, auch wenn du etwas zu früh drückst.

| Wert | Der Effekt startet |
|---|---|
| OFF | sofort, ab Werk |
| 1/1, 1/2, 1/4 | alle 16, 8 oder 4 Steps |
| 1/8, 1/16 | alle 2 Steps oder auf jedem Step |
| 1/12 | auf Achteltriolen, drei je Schlag |

Loslassen wirkt immer sofort. Bei gestopptem oder pausiertem Pattern startet der Effekt ohne Warten. Der Effekt Reverse aus dem
Effekt-Katalog läuft auch bei OFF im Takt. Im Emulator geprüft, am Gerät nicht.

### KEY PADS

KEYBOARD halten und Pad 1 bis 12 drücken setzt die Tonart von C bis B. Pad 13 bis 16 verschieben die Oktave um -1, 0, +1 oder +2, für die Tastatur
und für Parts mit SCALE MODE ON.

## CUSTOMIZATION

Du siehst jede Änderung sofort am Gerät. Steht STOCK da, gilt die Farbe der Firmware.

### DISPLAY

| Seite | Werte | Wirkung |
|---|---|---|
| BACKLIGHT HUE, SAT, BRIGHT | 0 bis 95, 0 bis 15, 0 bis 15 | Farbton, Sättigung und Helligkeit der Displayfarbe, nach WRITE auch beim Einschalten |
| INTENSITY | 0 bis 15 | Helligkeit des Lichts, 0 ist aus |
| DISPLAY INVERT | ON, OFF | Helle und dunkle Punkte tauschen, ON ist die Vorgabe |
| LOAD METER | ON, OFF | Last des Prozessors in Prozent auf dem Hauptbildschirm, `OL` heißt überlastet |
| BATTERY % | ON, OFF | Ladestand in Prozent neben dem Batteriesymbol, nur mit Alkali-Batterien |

Für BATTERY % muss in GLOBAL PARAMETERS bei BATTERY TYPE Alkali stehen. Am Netzteil erscheint die Zahl nicht. Beim Einschalten zeigt das Display
eine grobe Fassung der Farbe, bis das Menü geladen ist ([Messung](../messungen/2026-10-29-hintergrundlicht-beim-start.md)).

### LED

| Seite | Werte | Wirkung |
|---|---|---|
| BOTTOM LEDS | METER, COLOR, OFF | Die vier LEDs unten: Pegelanzeige, feste Farbe oder dunkel |
| LED HUE, SAT, BRIGHT | 0 bis 95, 0 bis 15, 0 bis 15 | Ihre Farbe |
| METER STILL, LOW, MID, LOUD | STOCK, sieben Farben | Farbe der Pegelanzeige je nach Lautstärke |
| KNOB LEDS | ON, OFF | Die LEDs hinter VALUE, SAMPLE/OSC, CUTOFF, MOD TYPE und IFX TYPE |

METER STILL (kein Pegel) und METER LOUD können auch RAINBOW. Bei LOUD läuft der Regenbogen einmal je Takt durch. METER STILL kann außerdem OFF.

### PAD COLOR

- **PAD COLOR** ist die Farbe leuchtender Pads, **SELECT COLOR** die des gewählten Parts: RED, BLUE oder PINK. Beide sind nie gleich.
- **OVERLAP** ist die Farbe eines Pads, das leuchtet und gewählt ist. AUTO nimmt die dritte Farbe.

Im Modus SEQUENCER zeigt der gewählte Part seine Steps so: leer in SELECT COLOR, eine Note in OVERLAP, ein Akkord in PAD COLOR.

### POWER SAVE

| Seite | Werte | Wirkung |
|---|---|---|
| DISPLAY LIGHT | STOCK, 1 bis 15 | Licht im Energiesparmodus der Firmware |
| LED DIMMING | 0 bis 5 | Helligkeit der LEDs im Energiesparmodus, 5 ist voll, 0 aus |
| IDLE SAVE | BATTERY ONLY, ON, OFF | Dimmt ohne Bedienung nach 2, 3 und 4 Minuten und schaltet Licht und LEDs nach 5 Minuten ab |

DISPLAY LIGHT und LED DIMMING wirken nur auf Batterie. Aus dem gedimmten Zustand weckt die erste Taste, das erste Pad oder der erste Griff ans
Touchpad nur, sonst passiert nichts. Ein Regler wirkt sofort. MIDI-Noten, Controller, PLAY und Aufnahme halten die Electribe wach, die MIDI Clock nicht.

### SPLASH

- **SPLASH IMPORT** nimmt eine `.bmp` aus `KORG/blechtribe/Media/` als Startbild: 128 mal 64 Pixel, 1 Bit, unkomprimiert.
- **SPLASH DRAW** öffnet einen kleinen Zeichner. Das Rad bewegt den Cursor waagerecht, mit SHIFT senkrecht. MENU schaltet den Punkt um, gehalten malt
  es. WRITE speichert, EXIT verlässt ihn.
- **SPLASH RESET** holt das Startbild der Firmware zurück.
- **LOADING ANIM** wählt, was beim Laden zu sehen ist: CARD die Animation auf der Karte, BLECHY oder OFF.
- **ANIM LOOP** mit ON wiederholt die Schleife am Ende der Animation, bis alles geladen ist.

LOADING ANIM und ANIM LOOP stehen in `KORG/blechtribe/Media/loading.blla` und gelten ohne WRITE. Fehlt die Datei, steht dort „no file“. Mehr unter
[Ladeanimation](../hintergrund/ladeanimation.md).

## Seiten in anderen Menüs

### SYNC GROUP

Die Seite liegt hinter CHAIN REPEAT im Pattern-Menü: OFF oder 1 bis 999. Patterns derselben Gruppe spielen wie eines: das Rad startet das nächste am
Sequenzende ohne MENU. Mutes, Klang der Parts, Tempo, Swing, Lautstärke und das MFX-Pad gehen mit. Steps, Motion, Länge, Beat, Tonart, Skala, Chord Set und die Effekttypen bleiben
die des neuen Patterns.
Die Gruppe wird mit dem Pattern gespeichert ([Messung](../messungen/2026-10-19-sync-groups.md)).

### CUT und CUT BY

Zwei Seiten hinter dem Part-Menü, OFF oder 1 bis 16 je Part. Spielt ein Part mit CUT 3, verstummen alle anderen mit CUT BY 3. So schneidet eine
geschlossene Hi-Hat die offene ab. Die Note kann vom Sequencer, vom Pad, von Gate Arp oder über MIDI kommen, und ein Part schneidet sich nie selbst.
Beide Werte werden mit dem Pattern gespeichert ([Messung](../messungen/2026-12-07-cut-gruppen.md)).

### BEAT 8

BEAT im Pattern-Menü hat zusätzlich den Wert 8: jeder Step ist eine Achtel, das Pattern läuft doppelt so lang. MIDI Clock und TAP-LED bleiben beim
echten Tempo. Auf einer Firmware ohne BLECHTRIBE läuft so ein Pattern viel zu schnell ([Messung](../messungen/2026-10-29-beat-achtel.md)).

### DATA UTILITY

DATA UTILITY ist in Gruppen geordnet: PATTERN, AUDIO, SAMPLE, BLECH und SYSTEM. MENU öffnet eine Gruppe, EXIT führt zurück. Ohne Karte zeigt die
Firmware ihre kurze Liste. BLECHTRIBE bringt diese Seiten mit:

| Seite | Wirkung |
|---|---|
| PATTERN, SET INIT PATTERN | Welches Pattern INITIALIZE PATTERN als Vorlage nimmt, bleibt ohne WRITE |
| BLECH, EXPORT ALL CUSTOM | Schreibt die Anpassung nach `KORG/blechtribe/e2sCustom.all` |
| BLECH, EXPORT ALL PLUGINS | Schreibt alle geladenen Plugins in `e2sPlugin.all` und speichert die Einstellungen |
| BLECH, EXPORT ALL EFFECTS | Schreibt die Effekte im Gerät nach `KORG/blechtribe/Presets/e2sFx.all` |
| SAMPLE, EXPORT PCM | Schreibt die Klänge der blauen Electribe nach `KORG/blechtribe/PCM/PCM.VSB` (nur blau) |
| SAMPLE, IMPORT SAMPLE | Lädt eine `.wav` als eigenes Sample (auf der roten hat Korg die Seite schon) |
| SAMPLE, SAMPLE EDIT | Schneidet ein eigenes Sample (auf der roten hat Korg die Seite schon) |

`e2sCustom.all` liest die Electribe beim Start nicht. Kopierst du sie über `KORG/blechtribe/settings.a.bin`, ist die Anpassung zurück. Die Datei
`PCM.VSB` braucht das [Boot-Menü](../glossary.md#boot-menü) der roten, um eine blaue Firmware zu starten.

## Blechy

Auf der letzten Seite, noch hinter BLECH, wohnt Blechy. Er gehört zu BLECHTRIBE und ist kein Plugin der Karte.

- Er winkt, wenn du ankommst, läuft über das Display und sagt ab und zu etwas, zum Beispiel dein Lieblingstempo.
- Tippst du ihn auf dem Touchpad an, wird er wütend. Streicheln macht ihn froh.
- Bei PLAY hört er kurz zu und tanzt dann, bis du STOP drückst.
- EDIT und EXIT führen weg wie auf jeder anderen Seite.

## Für Neugierige

Wie die Einstellungsdatei aufgebaut ist, wie das Menü in der Firmware sitzt und wie Blechy gebaut ist, steht in der
[Technik des Menüs BLECH](../hintergrund/blech-menue.md).
