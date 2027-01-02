# Technik des Menüs BLECH

Wie das [Menü BLECH](../plugins/blech-menu.md) in der Firmware sitzt, wie es seine Einstellungen speichert und wie Blechy gebaut ist. Was die
Seiten tun, steht dort. Quelle ist, wo nichts anderes steht, der Emulator mit Hacktribe, rot und blau.

## Platz im Ring und in den Menüs

Der Bildschirm BLECH hat die Nummer 0x2D und liegt am Ende des EDIT-Rings hinter Event.

- **Im Ring** ist BLECH eine einzige Seite ("BLECH 33/34") hinter Event, danach kommt als letzte Seite
  [Blechy](#blechy) (34/34), dann wieder das Pattern Menü. Eine dritte Seite des Patches steht
  mitten im Ring: SYNC GROUP (16/34, eine Einstellung des Patterns) gleich hinter CHAIN REPEAT, der letzten Seite
  des Pattern Menüs, und vor der ersten Seite des Part Menüs, das damit bei 17 beginnt. Hinter der letzten Seite des Part
  Menüs (24) kommen CUT (25) und CUT BY (26), danach STEP EDIT. Deshalb zählt der Ring bis 34 statt
  bis 29; auf der blauen bis 33 statt bis 28 (SYNC GROUP 16/33, BLECH 32/33, Blechy 33/33, die blaue hat kein Sample Menü).
  EDIT links und rechts blättern durch den Ring. Mit EXIT beim Einschalten ist der Bildschirm nicht da und der Ring ist der
  der Firmware.
- **In GLOBAL PARAMETERS** steht hinter XY CALIBRATION die Seite PLUGIN RUNTIME ("Global 21/21").
- **DATA UTILITY** öffnet mit MENU die Gruppen PATTERN, AUDIO, SAMPLE, BLECH und SYSTEM. EDIT und das Hauptrad
  wählen die Gruppe, ENTER (Taste MENU) öffnet sie. EDIT blättert innerhalb der Gruppe im Kreis, EXIT führt zur
  Gruppenliste auf derselben Gruppe, ein weiteres EXIT zur Ringseite DATA UTILITY. Die Liste öffnet auf der zuletzt
  benutzten Gruppe; jede Gruppe merkt sich ihre zuletzt benutzte Funktion bis zum Ausschalten.
  Das Schild bleibt "Data Util", der Zähler zählt in der Gruppenliste bis 5, in einer Gruppe nur deren Einträge.
  Korgs Dateibrowser, Abfragen und Fortschrittsseiten behalten ihre Rückwege: IMPORT PATTERN kehrt zur Funktion zurück,
  EXPORT AUDIO mit EXIT aus SELECT TYPE zur Ringseite DATA UTILITY.
  SET INIT PATTERN gehört zu PATTERN, die drei Exporte der Anpassungen, Plugins und Effekte zu BLECH.
  Auf der blauen enthält SAMPLE IMPORT SAMPLE, SAMPLE EDIT und EXPORT PCM, auf der roten und mit Hacktribe IMPORT SAMPLE,
  EXPORT SAMPLE und EXPORT ALL SAMPLE. SYSTEM enthält CARD FORMAT (1/3), FACTORY RESET (2/3) und SOFTWARE UPDATE (3/3).
  Die Gruppen gelten bei aktivem BLECH-Menü und voller Funktionsliste. Ohne Karte bleibt Korgs eingeschränkte
  flache Liste mit IMPORT PATTERN, INITIALIZE PATTERN und FACTORY RESET (1/3 bis 3/3), auch bei aktivem BLECH-Menü. Mit EXIT beim Einschalten bleibt Korgs flache Liste;
  LPF + HPF beim Einschalten öffnet ohne Karte die eingeschränkte Dreierliste ohne Gruppen, mit Karte Korgs
  Update-Startweg. Das BLECH-Menü bleibt bei diesem Startmodus aus. Die Gruppen ändern Korgs Funktionen nicht.

Die dritte Zeile der
Firmware (die Einheit hinter einem Wert) beginnt bei jedem Bildschirm in Spalte 28 der
Wertzeile: jeder Wert, der breiter ist als ein oder zwei Zeichen, läuft hinein. Das Menü
benutzt sie deshalb nie. Was eine Seite sagt, steht im Wert, der rund 14 Zeichen fasst, der
Titel rund 18.

## Die Liste der Plugins

Die Liste zeigt zuerst die geladenen Plugins, dann die `*.blech`-Dateien aus `KORG/blechtribe/Plugin/`, die nicht geladen sind. Ein Plugin mit
gleichem Namen im Kopf der Datei und im geladenen Block steht einmal da ([Browser](../messungen/2026-11-08-plugin-liste-browser.md),
[Rad](../messungen/2026-11-09-menue-liste-rad.md), [64 Dateien und REMOVE](../messungen/2026-10-30-plugin-liste-64-entfernen.md)).

- **ACTIVE OFF** hält das Plugin an und schreibt `e2sPlugin.all` ohne es neu, die `*.blech` bleibt. Gibt es keine `*.blech`, hält es nur an.
- **ACTIVE ON** lädt es aus der Datei, startet es und schreibt `e2sPlugin.all` mit ihm neu. Ein kaputter Block meldet "rejected", bei PLUGIN RUNTIME
  OFF kommt "runtime off".
- **REMOVE** nimmt es aus `e2sPlugin.all` und löscht die `*.blech` mit `f_unlink`. Die blaue Firmware hat kein `f_unlink`. Hat sich der Ordner seit dem
  Öffnen der Liste geändert, wird nichts gelöscht ("folder changed").

Die Liste der Plugins dauert mit der Zahl der Dateien im Ordner `Plugin` gleichmäßig länger: den Kopf jeder Datei liest die Firmware an ihrem Eintrag im Ordner, ohne den Pfad noch einmal zu suchen (im Emulator 1, 10, 30, 60 Dateien: 5, 23, 46, 90 gelesene Blöcke, 20, 38, 60, 106 ms; Quelle: Messung im Emulator, ohne Wartezeit der Karte).

## Die Einstellungsdatei

WRITE und AUTO SAVE speichern im Flash des Geräts (zwei Sektoren `0x7FD000` und `0x7FE000` im Wechsel, nur wenn sich die Werte
unterscheiden) und, wenn eine Karte steckt, in `KORG/blechtribe/settings.a.bin` und `settings.b.bin`, die sich mit einer
Generationsnummer abwechseln ([Messung](../messungen/2026-11-13-einstellungen-flash.md)). Beide Stellen tragen denselben Satz. Aufbau, 24 bis 280 Byte:

- Kennung `GSET`, Version, Anzahl der erlaubten Prüfsummen, Generation, Schalter, das Wort für die Anpassung, die Prüfsummen der
  erlaubten fremden Blöcke, CRC-32. Ein Byte trägt METER LOUD RAINBOW in Bit 0 (ein BLECHTRIBE vor 1.3 verwirft eine Datei, in der
  es gesetzt ist).
- Version 3 ist die Grundform. Version 4 wird geschrieben, wenn LOAD METER, GLIDE CHAIN, GLIDE SWITCH oder TUBE ON ist oder IDLE SAVE oder BATTERY % OFF
  (Byte 7 ist dann ein zweites Byte mit Schaltern, die Anzahl steht allein in Byte 6), Version 5, wenn TUBE ASYM von seiner Vorgabe
  abweicht, Version 6 mit IDLE SAVE BATTERY ONLY (Bit 7 von Byte 6, die Anzahl steht dann in den Bits 0 bis 6; BLECHTRIBE vor 1.5 liest sie nicht, 1.4.10 liest bis Version 5). Die Versionen 7 bis 19 haben die Form von Version 6, die Nummer selbst trägt TOUCH BPM SYNC und USB AUDIO (Tabelle unten). Eine Version über 19 (bis 31) liest BLECHTRIBE wie Version 6 und übergeht, was sie mehr enthält; Länge und CRC müssen stimmen. Ein BLECHTRIBE, das die Version nicht liest, nimmt die andere Kopie oder die Standardwerte.
- Die Liste der Prüfsummen hat höchstens 64 Einträge. Für jedes ausgeschaltete Plugin steht seine Prüfsumme invertiert darin, ein
  älteres BLECHTRIBE liest sie als Prüfsumme, die nie passt ([Messung](../messungen/2026-10-18-plugin-bleibt-aus.md)). Ist die Liste
  voll, fliegt zuerst der älteste Eintrag raus, der zu keinem geladenen Plugin gehört (ein Plugin, das nicht mehr auf der Karte
  liegt, oder eine ältere Fassung davon), sonst bei einer Zustimmung der älteste überhaupt; eine Markierung, für die dann kein
  Platz bleibt, fehlt, und das Plugin läuft nach dem Neustart wieder.
- Dateien der Version 2 (höchstens 16 Einträge) und der Version 1 ohne das Wort werden weiter gelesen und beim nächsten WRITE in
  der neuen Form geschrieben.

Ohne Karte, ohne Datei und bei beschädigter Datei gilt beim Start die Kopie im Flash, ohne sie gelten die Vorgaben. Eine gültige Datei auf der Karte
gewinnt gegen den Flash, außer sie ist nur veraltet. Gemeldet wird "saved", "no card", "card protected", "folder missing" oder
"write error".

### Bits der Einstellungen

| Seite | Stelle in der Datei | Messung |
|---|---|---|
| PATTERN CONFIRM OFF | Flags, Bit 2 | [Ansicht](../messungen/2026-10-25-pattern-ansicht.md), [Pads](../messungen/2026-10-29-vorschau-pads.md), [Part holen](../messungen/2026-10-30-vorschau-part-reinholen.md) |
| TAP MOTION OFF, ONCE | Flags, Bit 3 und Bit 5, Bit 3 gewinnt | [Effekte](effekte.md#tap-motion-einmal-abspielen-once) |
| NOTE ASSIST OFF | Flags, Bit 4 | [Noten](../messungen/2026-10-15-note-assistant.md), [Helligkeit](../messungen/2026-10-19-notenassistent-helligkeit.md) |
| METER STILL OFF | Byte 5, Bit 1 | `tools/patch/script_menu.s` |
| STEREO 1 PAD OFF | Byte 5, Bit 2 | [Messung](../messungen/2026-10-29-stereo-ein-pad.md) |
| LAST PATTERN OFF | Byte 5, Bit 3 | [Messung](../messungen/2026-10-29-letztes-pattern-schalter.md) |
| KEY PADS OFF | Byte 5, Bit 4 | [Einbau](../messungen/2026-11-07-key-pads-eingebaut.md), [Belegung](../messungen/2026-11-08-key-pads-chromatisch.md) |
| FILTER TOGGLE OFF | Byte 5, Bit 5 | [Messung](../messungen/2026-11-08-filter-toggle-eingebaut.md) |
| KNOB LEDS OFF | Byte 5, Bit 6 | [Messung](../messungen/2026-11-12-knopf-leds.md) |
| AUTO SAVE OFF | Byte 5, Bit 7, ein BLECHTRIBE vor 1.5 verwirft die Datei | [Messung](../messungen/2026-11-09-auto-save.md) |
| LOAD METER ON | Byte 7, ab Version 4 | [Messung](../messungen/2026-11-14-energie-befunde.md) |
| GLIDE CHAIN ON, GLIDE SWITCH ON | Byte 7, Bit 2 und Bit 3, ab Version 4 | [Messung](../messungen/2026-11-15-bpm-glide.md) |
| BATTERY % OFF | Byte 7, ab Version 4 | [Messung](../messungen/2026-11-16-batterie-prozent.md) |
| IDLE SAVE OFF, BATTERY ONLY | Byte 7 ab Version 4, Byte 6 Bit 7 ab Version 6 | [Messung](../messungen/2026-11-14-energie-befunde.md) |
| TUBE, TUBE DRIVE | Byte 7, Bits 5 bis 7: 0 OFF, 1 bis 7 ON mit dieser TUBE DRIVE | [Messung](../messungen/2026-11-20-roehrenkurve.md) |
| TUBE ASYM | Byte 4, Bits 5 bis 7: TUBE ASYM xor 4, ab Version 5 | [Messung](../messungen/2026-11-20-roehrenkurve.md) |
| TOUCH BPM SYNC, USB AUDIO ON | die Version: 7 nur USB AUDIO, 8 bis 13 TOUCH BPM SYNC 1/1 bis 1/16, 14 bis 19 beides | [Effekte](effekte.md#touch-im-takt) |
| SET INIT PATTERN | Global-Byte 247, nicht in dieser Datei | [Messung](../messungen/2026-10-28-init-pattern.md) |
| LOADING ANIM, ANIM LOOP | Byte 14 von `Media/loading.blla`, nicht in dieser Datei | [Ladeanimation](ladeanimation.md) |

`e2sCustom.all` ist derselbe Satz ohne die Liste der Prüfsummen.

## Anzeige und LEDs

- **Farben:** HUE läuft in 96 Schritten um den Farbkreis, 16 je Abschnitt zwischen Rot, Gelb, Grün, Cyan, Blau und Magenta. Gespeichert sind Rot, Grün und Blau mit je 0 bis 15. Ein Schritt,
  der dieselbe Farbe ergäbe, springt zum nächsten, der sie ändert.
- **Beim Einschalten** leuchtet ein Farbkanal, wenn er mindestens halb so stark ist wie der stärkste, auf der roten schon vor dem Startbild
  ([Messung](../messungen/2026-10-29-hintergrundlicht-beim-start.md)).
- **DISPLAY INVERT** sendet `0xA7` an den Display-Baustein, `0xA6` stellt zurück. Eine Einstellungsdatei aus 1.2 ohne das Bit bleibt bei OFF.
- **LOAD METER** zeigt den Anteil der Zeit, in der der Hauptprozessor nicht in seiner Leerlaufschleife schläft, einmal je Sekunde.
- **BATTERY %** rechnet mit einer am Gerät gemessenen Entladekurve (Alkali, POWER SAVE an). Ein Stück in der Mitte ist geschätzt.
- **RAINBOW** braucht bei METER STILL rund 3,5 s für eine Runde, bei METER LOUD einen Takt (bei 128 BPM rund 1,9 s).
- **Pad-Farben:** [Farben](../messungen/2026-10-17-pad-farben.md), [Akkorde](../messungen/2026-10-19-poly-pads-pink.md).
- **TUBE** ersetzt den festen Soft-Clipper am Master-Ausgang durch die Kurve eines 12AX7-Differenzpaars, mit einem Tiefpass von 16 bis 8 kHz je nach TUBE
  DRIVE. Die Gitterspannung bei Vollaussteuerung geht von 0,05 bis 0,8 V. TUBE ASYM 7 schwächt die positive Halbwelle um 31,5 %. OFF ist Korgs Clipper Bit für
  Bit. Geprüft im Emulator und im QEMU-DSP-Kern, am Gerät nicht.

Die Farben der Firmware sind der Vorgabewert. Gespeichert sind sie als alle Pegel 0 (die Datei
braucht dafür kein eigenes Bit), die Seiten zeigen diesen Zustand aber als 15 mit dem
Zusatz "stock", denn das Gerät leuchtet dann voll: der Wert, der "nichts eingestellt" heißt, ist die hellste Stufe.
Das Hauptrad geht von dort nach unten (15 für alle drei, dann der gewählte Kanal tiefer), nach oben ändert es nichts; stellt
man den letzten Kanal auf 0 zurück, ist wieder der Zustand der Firmware da und die Seiten zeigen wieder 15 "stock". Eine Datei
mit eigenen Werten zeigt diese Werte, auch 0. Die Einstellungen gelten ab dem Befehl, der die `e2sSample.all` lädt, also schon
vor dem Laden der Samples und nicht erst danach ([Zeitlinie](../messungen/2026-10-16-blech-look-frueh.md)). Messungen und Grenzen:
[Anpassung](../messungen/2026-10-14-blech-anpassung.md).

Einen Schalter für das Startbild gibt es nicht: es wird rund 290 ms gezeichnet, bevor die Karte lesbar ist.

## PATTERN CONFIRM bei ungespeicherten Änderungen

Gemessen im Emulator (`pswitch:unsaved_*`, Hacktribe mit BLECH), am Gerät nicht geprüft.

- "Ungespeichert" heißt: das Pattern im RAM (Zeiger `0xC033E6A4`, ab `+4`, 0x4000 Byte) unterscheidet sich von seinem
  Platz in der RAM-Bank (`0xC08B2940 + Nummer * 0x4000`, blau `0xC0783D00`). Gemessen: nach dem Start sind beide gleich, ein
  Dreh an einem Regler ändert ein Byte (`+2072`), nach WRITE sind beide wieder gleich. Keine falschen Treffer nach Start,
  Abspielen, Stoppen, Raddrehen ohne Änderung, Pad spielen und TOUCH SCALE.
- Das Rad setzt die gewählte Nummer und das Vormerk-Flag (`+0x318`, `+0x341`) und meldet es der Anzeige wie `SET_NUMBER`
  beim Spielen (`0xC0070688`), lädt aber nichts. STOP und PLAY laden nicht, weil der Neulade-Zweig von `SET_NUMBER` die
  Änderung verwerfen würde.
- Im Stand lädt `0xC0081E18` (blau `0xC0072810`) laufend die gewählte Nummer, wenn sie nicht die laufende ist (gemessen:
  ohne Haken 50 ms nach dem Drehen geladen, Schreiber der laufenden Nummer `0xC0079ACC`, gerufen von `0xC0081E54`). Der Haken
  der Kette `stopped-sync` lässt sie während des Blätterns nichts tun. Die Funktion ist ein Beobachter, den die Firmware über
  einen Methodenzeiger (Literal `0xC00821F0`) oft und schon beim Start ruft.
- Falle: ein Haken an dieser Stelle darf nur sein eigenes Wort lesen und nur `r12` berühren. Eine Fassung, die bei jedem
  Aufruf die Ein-Prüfung des Patches rief, verschluckte im Emulator die Antwort auf ein BLECH READ nach einem großen WRITE
  (`sysex:write_random`, Blöcke 6 und 42). Warum genau, ist nicht verfolgt.

## Sync Group und BEAT 8

- **Sync Group:** [Grundlage](../messungen/2026-10-19-sync-groups.md), [Menüs](../messungen/2026-10-22-sync-und-menues.md), [blau](../messungen/2026-10-24-blau-sync-group.md),
  [ungespeicherte Änderungen](../messungen/2026-10-25-sync-ungespeichert.md).
- **BEAT:** im Pattern bleiben Korgs Zahlen (0 16, 1 32, 2 8 Tri, 3 16 Tri), 4 ist 8. Mit externer Clock sind es 12 Pulse je Step. Gate Arp, Export und Slices
  folgen dem Step. Auf Korgs Firmware ohne BLECHTRIBE läuft so ein Pattern mit einem Step alle 2 ms.

## Blechy

Blechy steht auf der letzten Seite des Rings. Der teuerste Rahmen braucht im Emulator 0,40 ms ([Messung](../messungen/2026-10-15-blechy.md)).

- **Er winkt.** Landet man auf der Seite, steht er da. Etwa eine Sekunde später winkt er einmal: die Hand schwingt
  alle 220 ms hin und her, 1,76 s lang (vier volle Schwünge), dann steht er wieder. Einmal je Landung: wer weg- und
  zurückblättert, wird wieder begrüßt. Die Sekunde ist eine Wahl, keine Messung am Gerät: kurz genug, dass es
  wie ein Gruß wirkt, lang genug, dass er nicht schon beim Bildschirmwechsel mitten in der Bewegung ist und man ihn
  erst als stehendes Bild sieht. Tippt man ihn in der Wartezeit an, kommt zuerst der Ärger und der Gruß danach.
  Die zwei Winkbilder (`blechy-wave-1.png`, `blechy-wave-2.png`) sind aus der ruhigen Pose abgeleitet, nur der rechte
  Arm und die Hand sind anders (`tools/art/make_blechy.py`).
- **Er geht.** Nach dem Winken läuft er langsam über das Display, ein Pixel alle 120 ms (rund 10 s von einem Rand zum
  anderen) und zurück, mit dem Gehbild (`blechy-walk.png`); an jedem Rand bleibt er eine Sekunde stehen und kehrt um.
  Beim Gehen senkt er sich alle zwei Pixel um eine Zeile, mehr Schritt gibt das eine Gehbild nicht her. Wo er gerade steht,
  gilt auch das Antippen (wütend) und das Streicheln (froh); danach geht er weiter.
- **Er redet.** Hin und wieder, wenn er einen Rand erreicht hat, bleibt er 3,5 s stehen und sagt etwas in einer Sprechblase,
  auf der Seite, auf der Platz ist: am linken Rand rechts von ihm, am rechten links. Die erste Blase kommt nach gut 12 s,
  danach alle 20 s oder 30 s (8 s plus 0 bis 8 s Zufall nach der letzten, dazu der Weg zum nächsten Rand). Die Zeilen kommen
  der Reihe nach: "yo, na du?", das Lieblingstempo (das am häufigsten gespielte, je Beat gezählt; solange noch nichts
  gespielt wurde, die feste Zeile "mein Tempo ist 150 bpm"), seit wann es läuft ("Spielt seit n min" seit dem ersten PLAY,
  sonst "Läuft seit" seit dem Einschalten, unter einer Minute in Sekunden), "Blech ist mein Ding",
  "bisschen mehr Bass?", "nicht so doll tippen", "Schranz ist Liebe". Alles in der eigenen Schrift (5 mal 7, ASCII und ä, ö,
  ü). Die Wartezeiten, das Tempo des Gehens und die Texte sind eine Wahl, am Gerät nicht erprobt.
- **PLAY.** Drückt man PLAY, geht er zügig (zwei Pixel alle 70 ms) in die Mitte, ein Stück links davon, damit neben ihm Platz
  für die Blase bleibt, sagt "ich hör mir das kurz an" (2,8 s), steht noch und tanzt dann, solange das Pattern spielt, ein Bild
  je Achtel. STOP beendet den Tanz, er geht wieder.
- **Kein Plugin der Karte:** er steht weder unter GAMES noch unter PLUGINS, wird nicht gezählt, nicht von EXPORT ALL PLUGINS
  geschrieben und lässt sich nicht ausschalten. Er braucht keine Karte und keine Datei `e2sPlugin.all` und läuft auch mit
  der Einstellung PLUGIN RUNTIME auf OFF. Mit EXIT beim Einschalten fehlt er (und mit ihm die Seite): der Ring ist der der Firmware.
- **Eingaben:** auf seiner Seite sehen die Plugins der Karte nur das Touchpad (die Taste und die Lage), alles andere geht
  allein an die Firmware, und ein Plugin kann dort keine Taste abfangen: EDIT und EXIT funktionieren immer.
- **Eingebaut heißt:** sein Block (9940 Byte, ein ganz normaler Plugin-Block der API 6, vom Editor übersetzt und im
  Browser geprüft, `tools/blechy-build.mjs`) steht im Abbild der Firmware bei `0xC0184000` und bleibt dort. Der Lader
  legt für ihn nur den Eintrag und seine Variablen in den Pool, den Block nicht. Beim Start
  lädt BLECHTRIBE ihn vor der Karte, meldet ihn als verborgene App an (Eintrag 0 der Tabelle, in einer Gruppe, die kein Menü
  zeigt) und lässt seinen Rumpf laufen. Öffnen und Schließen folgt der Seite: sobald die Firmware sie zeigt, bekommt er `open`
  und das Display, wenn sie etwas anderes zeigt, `close`. Die Quelle bleibt `data/script/blechy-source.mjs`.
