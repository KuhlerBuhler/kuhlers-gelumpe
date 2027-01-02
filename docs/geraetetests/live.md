# Gerätetest: Patternwechsel, Ladebalken, eigenes Startbild, TAP Motion, Notenassistent

Stand 2026-10-15. Für die Firmware mit dem BLECH-Satz, nachdem [blech-datei.md](blech-datei.md) durchgespielt ist.
Alles hier ist im Emulator gemessen ([Patternwechsel](../messungen/2026-10-15-patternwechsel.md),
[Ladebalken](../messungen/2026-10-15-ladebalken.md), [Startbild-Editor](../hintergrund/startbild-editor.md)),
was am Gerät schon bestätigt ist, steht im Abschnitt dazu. Du veränderst nichts an der Firmware, nur die Karte bekommt zwei Dateien
(der Startbild-Editor in den Flash-Sektor `0x7F0000`), und das nur, wenn du im Editor WRITE drückst.

**Notausgang:** EXIT beim Einschalten halten. Dann läuft die Firmware ohne alles davon (Patternwechsel, Ladebalken, Startbild
von der Karte), das Startbild ist das der VSB. Bleibt trotzdem etwas hängen, ist der Weg zurück derselbe wie in
[blech-datei.md](blech-datei.md): das Original-Update von der Karte.

## 1. Ladebalken

Karte mit einer `e2sSample.all` in `KORG/blechtribe/Sample/` (am besten mit vielen Samples, damit das Laden einige Sekunden dauert).

1. Einschalten, ohne etwas zu halten. **Erwartet:** das BLECH-Startbild bleibt stehen, solange geladen wird; der Strich unter BLECH
   füllt sich von links nach rechts, die Augen wandern, am linken und rechten Rand blenden kleine Gesichter kurz ein und aus; "Loading nnn%" erscheint nicht. Der Balken ist am Ende voll.
2. Die Startzeit mit der Stoppuhr gegen den Start mit EXIT gehalten vergleichen (dort fehlen auch die Plugins, wenn welche auf der Karte
   liegen: nimm eine Karte ohne `Plugin/`). **Erwartet:** gleich lang, höchstens ein paar Zehntel Sekunden Unterschied.
3. Ohne Karte einschalten. **Erwartet:** das Startbild wie bisher, kein Balken, normaler Start.
4. Mit EXIT gehalten einschalten. **Erwartet:** das Startbild der VSB, danach das Fenster "Loading nnn%" wie in der Firmware.

## 2. Eigenes Startbild ab dem ersten Bild

1. `Menü -> BLECH -> CUSTOMIZATION -> SPLASH -> SPLASH DRAW`, ein paar Pixel ändern, WRITE. **Erwartet:** das Fenster "Working" erscheint kurz, danach ist
   das geänderte Bild wieder da.
2. Neu starten. **Erwartet:** das geänderte Bild steht vom ersten Moment an, ohne weiße Phase davor.
3. Mit EXIT gehalten einschalten. **Erwartet:** das Startbild der VSB.

## 3. Patternwechsel mit Bestätigung

Ein Pattern spielen lassen (PLAY), am besten eins mit vier Takten.

1. Das Rad drehen. **Erwartet:** unten steht `VIEW:` mit der gewählten Nummer, das laufende Pattern spielt weiter, auch über mehrere
   Durchläufe. Ein angeschlossenes MIDI-Gerät bekommt dabei **kein** Program Change.
   Dabei zeigen die Pads (im SEQUENCER-Modus die Steps, in PART MUTE die Mutes) das gewählte Pattern, nicht das laufende. EDIT drücken: die
   Zeile zeigt `OSC:`, `Pitch:` und die übrigen Werte des gewählten Patterns; ein Dreh auf ein anderes Pattern bringt `VIEW:` zurück.
2. MENU drücken. **Erwartet:** unten steht `NEXT:`, jetzt geht Bank Select und Program Change raus, und das Pattern wechselt am nächsten
   Sequenzende (wie die Firmware es sonst tut).
3. Wieder drehen und EXIT drücken. **Erwartet:** die Anzeige springt auf das laufende Pattern zurück, es wechselt nichts, und die Pads zeigen wieder dessen Steps und Mutes.
4. Drehen, MENU, dann EXIT vor dem Sequenzende. **Erwartet:** die Bestätigung ist weg (ein Program Change für das laufende Pattern geht raus),
   es wechselt nichts.
5. Drehen, dann STOP. **Erwartet:** das Pattern bleibt das alte (die Firmware würde das gewählte anwenden).
6. Im Stillstand drehen. **Erwartet:** ohne ungespeicherte Änderungen wird das Pattern sofort geladen; mit ungespeicherten wartet der Wechsel auf MENU.
7. PATTERN SET und ein Pad während des Spielens. **Erwartet:** wie immer, das gewählte Pattern startet am Sequenzende.
8. Mit EXIT beim Einschalten: Drehen beim Spielen sendet wieder bei jedem Klick ein Program Change und merkt das Pattern vor (die Firmware ohne den Patch).

9. Menü BLECH, Gruppe FEATURES, Seite PATTERN CONFIRM: Hauptrad auf OFF, WRITE, aus- und einschalten, Pattern beim Spielen drehen. **Erwartet:** wie Punkt 8, die Firmware ohne den Patch (jeder Klick sendet ein Program Change). Wieder ON, WRITE, neu starten: Punkt 1 bis 7 gelten. Die Einstellung steht im Flash und gilt auch ohne Karte.

## 4. TAP Motion

Im Emulator gemessen ([Messung](../messungen/2026-10-15-tap-motion-patch.md)); am Gerät lief TAP mit MFX 2 und TOUCH SCALE (dort beschrieben), die Schritte hier sind am Gerät offen. Ein Pattern mit einem Part, Part 1 gewählt.
Der Patch ersetzt das Tap-Tempo der TAP-Taste; SHIFT + TAP (Seite BPM) bleibt.

1. REC, PLAY, einen Regler (zum Beispiel FILTER oder LEVEL) im Takt hin und her drehen, STOP. Danach PLAY. **Erwartet:** die Bewegung spielt wie immer
   (Motion Sequence Smooth ist die Vorgabe), die TAP-Lampe leuchtet dauernd und blinkt nicht mehr im Takt.
2. Beim Spielen TAP drücken. **Erwartet:** die Lampe geht aus, die Bewegung ist ab dem nächsten Schritt weg, nicht erst beim
   nächsten Takt. Noch einmal TAP: Lampe an, die Bewegung spielt sofort wieder. **Melde, was du hörst:** springt der Klang beim Aus- und Einschalten,
   geht der Regler beim Ausschalten auf den Wert der Hand zurück oder bleibt er, und ob Trigger Hold (Menü Part, Seite MOTION SEQ) anders klingt als Smooth (TAP merkt sich den Modus).
3. Part wechseln (Part-Tasten). **Erwartet:** die Lampe zeigt den Zustand des gewählten Parts, jeder Part hat sein eigenes Ein und Aus. Das Menü Part, MOTION SEQ zeigt dieselbe Einstellung (Off bei aus).
4. TAP aus, dann REC und noch einmal einen Regler aufnehmen. **Erwartet:** die Aufnahme klappt, TAP an spielt sie. WRITE sichert den Zustand, den das Byte beim WRITE hat; ohne WRITE kommt beim Patternwechsel der alte Zustand zurück.
5. Touchpad im Modus MASTER FX aufnehmen (REC, PLAY, Finger auf das Pad, STOP). Danach MASTER FX halten und TAP drücken. **Erwartet:** solange MASTER FX gehalten ist, zeigt die TAP-Lampe die Master-FX-Bewegung, TAP
   schaltet nur sie (der Effekt geht aus, wenn die Geste gerade lief), der Part bleibt unberührt. **Beachte:** MASTER FX stellt das Pad auf Master FX um, das bleibt nach dem Loslassen so.
6. SHIFT + TAP. **Erwartet:** Pattern-Menü auf der Seite BPM, wie immer, die Bewegung bleibt, wie sie ist.
7. Menü BLECH, Gruppe FEATURES, Seite TAP MOTION (OFF, ON, ONCE): Hauptrad auf OFF, WRITE, neu starten. **Erwartet:** TAP ist wieder das Tap-Tempo, die Lampe blinkt im Takt, nichts schaltet. Wieder ON, WRITE: Punkt 1 bis 6.
8. Mit EXIT beim Einschalten: wie Punkt 7, die Firmware ohne den Patch.
9. Eine App aus dem BLECH-Menü öffnen und TAP drücken. **Erwartet:** die App bekommt TAP, die Bewegung schaltet nicht.

## 5. Notenassistent

Im Emulator gemessen ([Messung](../messungen/2026-10-19-notenassistent-helligkeit.md)). Am Gerät bestätigt ist, dass die Hinweise rosa erscheinen. Je besser eine Note passt, desto heller ist ihr Pad (sechs Stufen). Gestoppt oder pausiert bleiben die Hinweise stehen, beim Spielen blenden sie aus, die hellsten nach rund 2,6 s, die dunkelsten nach rund 1 s (gerechnet). Ein Pattern mit Tonart und Tonleiter, die du kennst (zum Beispiel C, Dorian),
Part 1 gewählt. Der Patch rührt nichts an, was du spielst; er schaltet nur LEDs der Pads.

1. KEYBOARD drücken, ein Pad antippen. **Erwartet:** sofort leuchten mehrere Pads rosa und bleiben stehen, bei laufendem Pattern blenden sie aus; die anderen bleiben dunkel. Das Pad des gewählten Parts ist solange wie jedes andere (rosa, wenn seine Note passt, sonst dunkel) und leuchtet danach wieder blau.
   Bei C Dorian und dem Pad der Note F (Pad 4) leuchten die Pads auf C, D, F, A, Bb und C, dunkel bleiben die auf Es und G (Sekunde und kleine Septime; das C auf Pad 1 ist das Part-Pad und zeigt solange ebenfalls rosa, danach wieder blau).
   **Melde, was du siehst:** sind die Stufen zu unterscheiden, und ist die am besten passende Note die hellste? Ist das Rosa zu schwach, zu hell, zu bläulich oder zu rötlich?
   Die Werte stehen in `tools/patch/note_assist.py`, ein Wechsel ist ein neuer Build.
2. Ein anderes Pad antippen. **Erwartet:** die Hinweise wechseln sofort auf die zur neuen Note (andere Pads). Bei gehaltenem Pad erscheinen sie auch; das gehaltene Pad bleibt rot, wie die Firmware es zeigt.
3. Key und Scale im Pattern-Menü ändern (zum Beispiel Major Penta in D). **Erwartet:** die Pads sind die Töne der neuen Tonleiter, die alten Hinweise sind weg, neue gibt es mit der nächsten Note.
4. BAR 4 oder BAR 1 (Oktave) drücken. **Erwartet:** die Hinweise gehen weg und kommen mit der nächsten Note wieder.
5. TRIGGER, SEQUENCER, CHORD oder STEP JUMP wählen, solange Hinweise da sind. **Erwartet:** sie gehen weg; in diesen Modi und mit MENU und in jedem anderen Bildschirm als dem Hauptbild erscheint nichts.
6. Ein Part, der selbst Noten spielt (PLAY): **Erwartet:** das Pad jeder Sequencer-Note leuchtet wie immer (das Licht der Firmware gewinnt); die Hinweise der letzten Pad-Note blenden daneben aus.
7. Menü BLECH, Gruppe FEATURES, Seite NOTE ASSIST: Hauptrad auf OFF, WRITE, neu starten. **Erwartet:** keine Hinweise mehr, die Pads wie in der Firmware. Wieder ON, WRITE: Punkt 1 bis 6. Mit EXIT beim Einschalten: wie OFF.

## Was du melden sollst

Pro Punkt: wie erwartet, oder was du statt dessen gesehen hast. Besonders: die Startzeit mit und ohne EXIT (Ladebalken), ob das Display beim Laden
irgendwann das Fenster "Loading" zeigt, ob WRITE im Editor am Gerät eine Datei anlegt, ob MENU im letzten Takt vor dem Sequenzende einen Wechsel verpasst. Bei TAP Motion: was du beim Ein- und Ausschalten hörst (Punkt 2), und ob die TAP-Lampe jedes Mal stimmt. Beim Notenassistenten: wie die Hinweise aussehen (Punkt 5.1), ob sie im richtigen Tempo ausblenden, und ob sie je mit dem Licht der Firmware kollidieren.
