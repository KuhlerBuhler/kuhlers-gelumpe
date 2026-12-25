# Die Plugins im Katalog

Deutsche Version | [English version](examples.en.md) | [Alle Seiten](../plugins.md)

Am schnellsten lernst du an einem fertigen Plugin. Öffne es in der App unter Plugins, Katalog, und mach mit „Als eigenes Plugin öffnen“ eine Kopie zum
Ändern.

## Womit anfangen

| Du willst | Schau in |
|---|---|
| LEDs im Takt | STOP-Takt, Lauflicht |
| Ein einfaches Spiel | BLECH Clicker, Snake |
| Eine Zahl dauerhaft speichern | BLECH Clicker, Blechy Run |
| Einen Klang verändern | LIVE RELOAD, Better Accent |
| Steps schreiben | EUCLID FLOW, Step Copy |
| Tasten von der Firmware fernhalten | RANDOM SLOT, Better Accent |
| MIDI senden | MIDI Echo |
| Pegel und Spektrum | VU Meter, Spettro |
| Bilder von der Karte | Image Viewer, GIF Player |
| Das Touchpad | Pad Finger, Pong |

Der kürzeste Anfang ist wenige Zeilen lang:

```js
korg.onEvent("beat", () => {
  korg.led.TAP = 255;
  korg.afterSteps(1, () => { korg.led.TAP = 0; });
});
```

## Alle Plugins

<!-- catalog -->

### Spiele

- **BLECH Clicker**: App in GAMES: ein Kristall in der Mitte, jeder Pad-Druck zählt eins hoch, der Stand bleibt über das Ausschalten.
  - Pad: zählt eins hoch
- **Snake**: App in GAMES: das Spiel auf dem Display. Tippe aufs Touchpad oben, unten, links oder rechts, dorthin läuft die Schlange; PART < und > drehen sie nach links und rechts. Sie wird mit jedem vierten Futter schneller.
  - Touchpad oben, unten, links, rechts: dorthin läuft die Schlange
  - ◄ PART und PART ►: dreht nach links und rechts
- **Tetris**: App in GAMES: fallende Blöcke auf einem Feld von 10 mal 16. [◄ PART] und [PART ►] bewegen, [EDIT ►] dreht, [◄ EDIT] gehalten lässt schneller fallen.
  - ◄ PART und PART ►: bewegen
  - EDIT ►: drehen
  - ◄ EDIT gehalten: schneller fallen lassen
- **Game of Life**: App in GAMES: das Touchpad zeichnet Zellen. [1] Start und Pause, [2] ein Schritt, [3] löschen, [4] zufällig füllen.
  - Touchpad: Zellen zeichnen
  - [1]: Start und Pause
  - [2]: ein Schritt
  - [3]: löschen
  - [4]: zufällig füllen
- **Pong**: App in GAMES: Pong gegen den Bot bis 9. Das Paddel folgt dem Finger auf dem Touchpad, oder [◄ PART] hoch und [PART ►] runter.
  - Touchpad: das Paddel folgt dem Finger
  - ◄ PART hoch, PART ► runter
- **Simon**: App in GAMES: die 16 Pads leuchten eine Folge vor, du spielst sie nach, jede Runde wird sie länger. [TAP] startet neu.
  - Pads: die Folge nachspielen
  - TAP: neu starten
- **Mandelbrot**: App in GAMES: rechnet die Mandelbrot-Menge Stück für Stück. Touchpad verschiebt, [PART ►] zoomt hinein, [◄ PART] hinaus, [1] und [2] stellen die Iterationen, [TAP] setzt zurück.
  - Touchpad: verschieben
  - PART ►: hinein zoomen, ◄ PART: hinaus
  - [1] und [2]: Iterationen
  - TAP: zurücksetzen
- **Blechy Run**: Endlos-Läufer mit Blechy, dem BLECH-Maskottchen: von rechts kommen Blöcke, über die er springt. Es wird mit der Zeit schneller; ein Treffer beendet den Lauf mit GAME OVER und dem Punktestand, der beste bleibt auf der Karte.
  - Jede Taste (nicht PLAY, STOP, REC), ein Pad oder das Touchpad: springen und den nächsten Lauf starten
  - EXIT: Spiel verlassen

### Werkzeuge

- **Set-Timer**: App in TOOLS: große Uhr für die Länge des Sets. Startet mit dem ersten PLAY oder [1], zählt auch bei geschlossener App weiter, [4] zweimal setzt zurück.
  - PLAY oder [1]: startet die Uhr
  - [4] zweimal: setzt zurück
- **GIF Player**: App in TOOLS: spielt Bilddateien GIF00.E2G bis GIF99.E2G von der Karte ab, der Encoder wählt die Datei, Part links und rechts das Tempo, TAP hält an.
  - Encoder: Datei wählen
  - ◄ PART und PART ►: Tempo
  - TAP: anhalten
- **Image Viewer**: App in TOOLS: zeigt die Startbilder (.bmp) und Ladeanimationen (.blla) aus dem Ordner Media/ auf der Karte. Am Anfang stehen IMAGES und ANIMATIONS mit ihrer Anzahl, MENU öffnet eine Liste, eine Animation lässt sich Bild für Bild ansehen oder abspielen.
  - Encoder: IMAGES oder ANIMATIONS wählen, im Untermenü die Datei
  - ◄ PART und PART ►: Datei (IMAGES), Bild zurück und vor (ANIMATIONS), beim Abspielen langsamer und schneller
  - TAP: Name und Platz zeigen oder ausblenden (IMAGES), abspielen und anhalten (ANIMATIONS)
  - MENU: Untermenü öffnen, zurück zur Liste
- **BPM Glide** (von KrImZoR): Gleitet das Tempo zum gespeicherten Tempo des nächsten Patterns, damit der Wechsel nicht springt. CHAIN: über die Spielzeit eines verketteten Patterns (Chain To, CHAIN MODE an, Länge mal Chain Repeat). SWITCH: nach MENU auf einem beim Spielen gewählten Pattern (NEXT:) über die Schritte bis zum Wechsel, mittendrin bestätigt also in der halben Zeit. STOP holt das eigene Tempo zurück. Ab blechtribe 1.5 eingebaut (BLECH > FEATURES > GLIDE CHAIN/GLIDE SWITCH), das Plugin dann nicht zusätzlich laden; es bleibt für ältere Firmware.
  - Menü -> BLECH -> GLIDE CHAIN: 1 an, 0 aus
  - Menü -> BLECH -> GLIDE SWITCH: 1 an, 0 aus
- **Momentary Mute**: Mutes ändern sich nur, solange PART MUTE gehalten wird: dann schaltet ein Pad seinen Part stumm oder an, und die Pads zeigen die Mutes. Losgelassen spielen die Pads wie im Modus TRIGGER.
  - PART MUTE halten und Pad drücken: Part stumm oder an
  - Menü -> BLECH -> MOMENT MUTE: 1 an, 0 aus
- **Gate Hold**: Im Modus Gate Arp bleibt die Note dort, wo der Finger zuerst war, X wählt dann den Gate-Arp-Rhythmus. Loslassen holt den Rhythmus des Patterns zurück.
  - GATE ARP, dann berühren und schieben: X wählt den Rhythmus
  - Menü -> BLECH -> GATE HOLD: 1 an, 0 aus
- **Step Copy**: Kopiert die Steps eines Takts in einen anderen Takt des Patterns, damit du dieselben Steps nicht noch einmal einspielen musst. Die Seiten im Menü wählen den Quelltakt, den Zieltakt und den gewählten Part oder alle Parts.
  - Menü -> BLECH -> STEP COPY FROM und STEP COPY TO: die Takte (TO 0 = alle Takte danach)
  - Menü -> BLECH -> STEP COPY: 1 gewählter Part, 2 alle Parts, kopiert nach kurzer Ruhe, 0 nichts
- **303Pattern** (von Crank): Erzeugt aus einer von 14 Skalen ein 16-Schritt-Pattern mit Accent-, Slide- und Tie-Steps (der Algorithmus des Pattern303 VST), leuchtet die Pads der Steps mit Note und schreibt es in den Sequencer. Steps lassen sich sperren, der Regler setzt die Gate-Länge, ein Menü in der App hält Skala, Grundton, Dichte, Slide, Tie und Accent.
  - TAP: neues Pattern. 1 und 2: Dichte -10 und +10. 3: in den Sequencer schreiben. 4: neue Noten, gleicher Rhythmus
  - Part links und rechts: Skala. Edit links und rechts: Grundton. Menu: Menü in der App, ein leuchtendes Pad antippen sperrt den Step
- **EUCLID FLOW** (von SLTK023): Euklidischer Rhythmusgenerator: verteilt eine Zahl von Schlägen so gleichmäßig wie möglich auf die Steps des Patterns (16 bis 64, nach seiner Länge), verschiebt sie um die Rotation und schreibt sie in einen Part, auf dem Grundton des Patterns mit Velocity 100 und Gate 96.
  - Part links und rechts: Part. Edit links und rechts: Schläge. GATE ARP und MASTER FX: Rotation
  - TAP: Rhythmus in den Part schreiben (schaltet seine Steps vorher aus)
- **LIVE RELOAD** (von handst0n3): Setzt die Klangwerte aller 16 Parts auf den gespeicherten Stand des Patterns zurück, ohne die Wiedergabe anzuhalten: sofort oder als kurzer Übergang. Sample, IFX an und Typ und die neueren Part-Werte bleiben, wie sie sind.
  - SHIFT + 1: sofort zurücksetzen
  - SHIFT + 2: weich zu den gespeicherten Werten
- **RANDOM SLOT** (von handst0n3): Zufall wie am Spielautomaten für einen Part: die Walzen drehen sich, dann würfelt es neue Klangwerte, eine neue Melodie oder kleine Änderungen an Klang oder Steps. Gespeichert wird nichts, WRITE behält, was gefällt.
  - Pads: Part wählen. 1: Zufallsklang. 2: Zufallsmelodie. 3: kleine Klangänderung. 4: kleine Step-Änderung
  - PART MUTE: Part solo, noch einmal: die Mutes wie vorher
- **Better Accent** (von alarykko): Accents wie bei einer 303: ein Step mit Velocity über 96 spielt mit eigenem EG INT, DECAY und LEVEL, der Filter öffnet weiter. Wirkt auf alle 16 Parts, STOP stellt die normalen Werte wieder her.
  - SHIFT + EG INT, DECAY oder LEVEL: Accent-Wert des gewählten Parts
  - EG INT, DECAY und LEVEL ohne SHIFT: der normale Wert, wie bisher
- **Easy Slides** (von alarykko): Lässt TIE-Steps gleiten: ein TIE-Step und der Step danach bekommen mehr Glide, die zwei Noten gleiten ineinander. Wirkt auf die Parts 1 bis 8, STOP stellt das Glide wieder her.
  - TIE auf einem Step (Gate über 96): die Note gleitet in die nächste
  - SHIFT + PITCH/GLIDE: Grund-Glide des gewählten Parts
- **Pad Finger** (von nic0crank): Zeigt, wo der Finger auf dem Touchpad liegt: X und Y als Zahlen (0 bis 1023) und ein Fadenkreuz. Mit LOCK behält die Firmware das X, wo der Finger aufsetzt, Y folgt dem Finger; FREE lässt los.
  - Touchpad: X, Y und Fadenkreuz
  - TAP: LOCK (die Firmware behält das erste X) oder FREE
- **System Info**: App in TOOLS: zeigt, auf welcher Electribe das Plugin läuft, die BLECHTRIBE-Version, wie viele Insert- und Master-Effekte und Sample-Plätze die Firmware hat und ob das Gerät am Netzteil oder auf Batterie läuft, mit dem Ladestand.
  - App öffnen: die Werte stehen auf dem Display, Netzteil und Batterie jede Sekunde neu
- **VU Meter**: App in TOOLS: zwei Balken zeigen den Ausgangspegel wie die Pegel-LEDs, mit einer Marke, die die Spitze eine Sekunde hält.
  - App öffnen: Balken 1 und 2 sind die beiden Seiten der Pegelanzeige
- **Spettro** (von Luigi (reflectiveboi)): App in TOOLS: das Spektrum des gewählten Parts oder von allem zusammen als 64 Balken, mit den Hz der lautesten Spitzen. Aus dem Capture-Dienst der Firmware von Luigi (Spettro, PR #429). Nur Sampler.
  - App öffnen: die Balken folgen dem gewählten Part, MENU schaltet zwischen PART und ALL (alles zusammen)
  - EDIT< hält das Bild, EDIT> schaltet zwischen 20 kHz und 2 kHz
  - Pads, Regler und alle anderen Tasten gehen weiter
- **MIDI Echo**: Jeder Pad-Druck geht zusätzlich als MIDI-Note auf einem eigenen Kanal hinaus, Pad 1 als Note 36 bis Pad 16 als Note 51, mit der Velocity des Pads. So kann eine Drummachine oder eine DAW-Spur den Pads folgen.
  - Menü -> BLECH -> MIDI ECHO CH: Kanal 1 bis 16, 0 aus
  - Pads: Note an beim Drücken, Note aus beim Loslassen
- **Motion Clear**: Löscht die Motion Sequence des gewählten Parts aus dem Menü BLECH, wie Part Util CLEAR MOTION. Sind alle Parts gewählt, die aller Parts. Nur das Pattern im RAM ändert sich, WRITE speichert es.
  - Menü -> BLECH -> CLEAR MOTION: auf 3 drehen löscht, unter 3 und wieder auf 3 löscht noch einmal

### Licht

- **Lauflicht**: Ein Licht läuft über die Pads.
- **Pulsieren**: Alle roten Pad-LEDs werden heller und dunkler.
- **STOP-Takt**: Solange der Sequencer läuft, blinkt die STOP-LED kurz im Tempo des Patterns, bei STOP und in der Pause ist sie aus. Die PLAY-LED bleibt der Firmware. Beispiel für die Timer.

<!-- /catalog -->

## Gut zu wissen

- **Geprüft** sind die Plugins im Simulator, die wenigsten am Gerät. Was am Gerät läuft, steht unter [Teststand](status.md).
- **BPM Glide** ist für ältere Firmware. Seit BLECHTRIBE 1.5 macht das die Firmware selbst: FEATURES, GLIDE CHAIN und GLIDE SWITCH. Lass nicht beides
  zugleich laufen.
- **LIVE RELOAD, RANDOM SLOT, Better Accent und EUCLID FLOW** ändern das laufende Pattern. Es bleibt nur, wenn du WRITE drückst.

Rechenzeit, Größe und Einzelheiten stehen in der
[Technik der Plugins](../hintergrund/plugin-technik.md#katalog-plugins-im-einzelnen).
