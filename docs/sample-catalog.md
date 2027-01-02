# Katalog

Deutsche Version | [English version](sample-catalog.en.md)

Ein Katalog ist eine Sammlung von Samples für deine Electribe, mit Plätzen, Namen und Werten, dazu auf Wunsch die passenden Patterns.
Auf der Seite Katalog im Bereich Sample Manager legst du so viele an, wie du willst, zum Beispiel einen pro Liveset. Die Kataloge
liegen auf diesem Gerät und werden nirgends hochgeladen.

## Einen Katalog anlegen

"Neuer Katalog" nimmt:

| Quelle | Was im Katalog liegt |
|---|---|
| Sample-Datei der Electribe 2 (`.all`) | jedes Sample mit Namen, Werten und Platz |
| Pattern-Datei dazu (`.e2sallpat`, `.e2allpat`) | alle Patterns, die zu den Samples gehören |
| Datei einer ESX-1 oder EMX-1 (`.esx`) | jedes Sample mit Namen, Tonhöhe und Loop |
| WAVs, auch ein ganzer Ordner | die Sounds |
| Electribe, Karte oder Emulator | die Samples, die dort liegen |
| Leerer Katalog | noch nichts |

Mehrere Dateien auf einmal ergeben mehrere Kataloge. Du kannst Dateien auch auf die Seite ziehen. Hinter den drei Punkten eines Katalogs
benennst du ihn um, duplizierst ihn, speicherst ihn als Sample-Datei, legst eine Pattern-Datei dazu oder löschst ihn.

## Samples hinzufügen und ändern

Ein Klick auf einen Katalog öffnet seine Samples. "Hinzufügen" nimmt Dateien, einen Ordner oder Samples aus deinen anderen Katalogen.
Dort stehen nur Samples, die hier noch fehlen, jedes einmal. Ein Sample erkennt die App am Ton, auch unter einem anderen Namen.

In der App stehen dort auch die Sounds aus dem Sample Generator und die Spuren aus dem Stem Extractor. Ist eine Spur zu lang für ein Sample
(in Stereo rund 2,5 Minuten), hat sie statt des Hakens eine Schere: damit schneidest du dir im Editor ein Stück heraus.

Name, Platz, Kategorie, Tune, +12 dB und One Shot änderst du direkt in der Liste. Die Suche findet Namen, Platz, Tempo und Tonart, zum
Beispiel "kick" oder "125 bpm". Hinter den drei Punkten eines Samples ersetzt du es oder speicherst es als WAV. Für mehrere Samples
zugleich setzt du die Haken, auf dem Handy mit langem Druck. "Speichern" übernimmt die Änderungen in den Katalog. Der Filter "Nur neue"
zeigt, was zuletzt dazukam.

"Nach Kategorie ordnen" gibt den Samples neue Plätze, eine Kategorie nach der anderen. Die Patterns im Katalog ziehen mit und spielen weiter
ihre Samples. Liegt keine Pattern-Datei im Katalog, fragt die App vorher, denn deine Patterns spielen danach andere Samples.

Der Editor, der Stem Extractor und der Sample Generator speichern in einen Katalog deiner Wahl.

## Ein Sample bearbeiten

Ein Klick auf die Wellenform öffnet das Sample in einem Fenster, auf dem Handy ein Tipp auf den Namen. Das geht mit deinen eigenen
Samples ab Platz 501. Die Wellenform bleibt oben stehen, darunter sind vier Reiter:

| Reiter | Was du dort machst |
|---|---|
| Schneiden | ein Stück herausschneiden, nur das Stück behalten, kopieren, einfügen, stumm schalten, Stille vorn und hinten abschneiden, den Loop-Punkt setzen |
| Tempo | das Tempo prüfen und ein neues eingeben, von 60 bis 300 BPM; die Tonhöhe bleibt gleich oder geht mit |
| Klang | lauter, leiser, ein- und ausblenden, Lautheit angleichen, umdrehen, EQ |
| Details | Name, Platz, Kategorie, Tune und +12 dB |

Für ein Stück ziehst du über die Wellenform. Ohne Auswahl wirkt alles auf das ganze Sample. Der Magnet oben rechts setzt die Auswahl auf
den nächsten Schlag. Hinter den drei Punkten zerlegst du das Sample in der App im [Stem Extractor](ki-werkzeuge.md#stem-extractor).

Mit "Loop-Punkt" wiederholt die Electribe das Sample, solange die Note klingt. Zieh die Fahne in der Wellenform dahin, wo die Wiederholung
beginnt. Sie läuft von dort bis zum Ende des Samples. Ohne Loop-Punkt ist One Shot an, das Sample spielt
einmal durch.

"Speichern" legt das Sample auf denselben Platz zurück. Waren in der Liste schon Änderungen offen, speicherst du die danach zusammen.
Hast du den Sound geändert und noch nicht gespeichert, fragt die App beim Schließen.

## Patterns dazu

Mit einer Pattern-Datei zeigt der Katalog bei jedem Sample, wie viele Patterns es spielen, und filtert nach benutzten und unbenutzten.
Bevor ein benutztes Sample seinen Platz verliert, fragt die App. Spielen Patterns leere Plätze, stehen die Nummern über der Liste.
"Fehlende holen" füllt sie aus einer Sample-Datei oder einem anderen Katalog.

## Mehrere Loops auf ein Tempo bringen

Setz die Haken bei den Loops und wähl "Tempo ändern". Gib das neue Tempo ein und hör es dir vorher an. Die Tonhöhe bleibt gleich oder
geht mit dem Tempo mit. Es entstehen neue Samples mit dem Tempo im Namen, die alten bleiben.

## Auf die Electribe schreiben

1. "Aufs Gerät schreiben" zeigt, was da ist: die Electribe am USB-Kabel, ihre Karte im Computer, der Emulator.
2. Der Katalog ersetzt dort alle eigenen Samples. Mit dem Haken bei "Jetzigen Stand vorher als Katalog sichern" bleibt der alte Stand als
   eigener Katalog erhalten.
3. Schalte die Electribe aus und wieder an, sie lädt Samples nur beim Start.
4. Gehört eine Pattern-Datei dazu, liegt sie jetzt auf der Karte im Ordner `KORG/blechtribe/Patterns`. Hol sie am Gerät mit IMPORT ALL
   PATTERN. Das ersetzt alle Patterns auf dem Gerät. Die rote öffnet den Ordner selbst, auf der blauen gehst du von der Karte aus hinein.

Patterns einer blauen Electribe passen nur auf eine blaue, die einer roten nur auf eine rote. Passt die Datei nicht, bleibt sie im
Katalog.

Die blaue Electribe lädt höchstens 64 eigene Samples. Hat der Katalog mehr, sagt das Fenster es vor dem Schreiben.

## Direkt auf der Electribe arbeiten

"Von der Electribe lesen" öffnet die Samples der verbundenen Electribe in derselben Liste. "Auf die Karte schreiben" überträgt nur deine
Änderungen.
