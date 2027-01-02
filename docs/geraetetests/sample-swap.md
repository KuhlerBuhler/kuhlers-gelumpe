# Gerätetest: Sample Swap (Mehr Platz für Samples)

Stand 2026-11-30. Für die rote Electribe mit BLECHTRIBE, gebaut mit Kuhler's GELUMPE. Der Swap gehört auf der roten fest dazu.
Alles hier ist im Emulator gemessen ([Hintergrund](../hintergrund/sample-swap.md)), **am Gerät ist der Swap noch nicht
bestätigt**. Teil A ist der ausführliche Test, ein Schritt nach dem anderen, Teil B die kurze Fassung für Tester aus der Community.

**Wann der Swap läuft:** immer, egal wie groß `e2sSample.all` ist. Beim Start lädt die Electribe nur die Samples des
ersten Patterns, den Rest, wenn ein Pattern, ein Part oder der OSC-Regler ihn braucht. Neue und geänderte Samples
speichert sie selbst auf die Karte, EXPORT ALL SAMPLE braucht es nicht mehr.

**Notausgang:** EXIT beim Einschalten halten, dann startet die Firmware ohne Swap und ohne automatisches Speichern. Bleibt trotzdem etwas hängen, ist der
Weg zurück derselbe wie in [blech-datei.md](blech-datei.md), Abschnitt 5.

**Vorher:** die ganze SD-Karte auf den Rechner kopieren. Netzteil, keine Batterien.

## Teil A: ausführlicher Test

Vorbereitung: in der App unter `Sample Manager -> Katalog` "Von der Electribe lesen", so viele WAVs hinzufügen, dass die Datei über 30 MB groß ist, "Auf die Karte
schreiben". Vier Patterns anlegen, die jeweils andere eigene Samples (ab 501) benutzen: Pattern 1 bis 4. Pattern 3 und 4
als Chain (3 dann 4) einstellen.

Ergebnis je Schritt: "ok", "anders" (was genau) oder "nicht gelaufen".

1. **Start.** Einschalten, ohne etwas zu halten. **Erwartet:** normaler Start, deutlich kürzer als mit einer kleinen
   Datei gleicher Sampleanzahl. Pattern 1 spielt mit den richtigen Samples.
2. **Wechsel bei STOP.** Auf Pattern 2 wechseln, PLAY. **Erwartet:** Pattern 2 klingt richtig, kein falsches Sample auf
   einem Part.
3. **Wechsel bei PLAY.** Pattern 1 spielen, Pattern 2 wählen und mit MENU bestätigen. **Erwartet:** am Sequenzende
   (spätestens ein paar Durchläufe später) wechselt es, beide klingen richtig. Das laufende Pattern setzt nicht aus.
   Solange es wartet, zeigt die untere Zeile statt des Namens, wie viele Samples schon da sind, z. B. `NEXT:002 1/3`. Dieselbe Zahl (`1/3`) steht oben links neben dem Tempo, sie verschwindet, wenn alles geladen ist, und sie erscheint auch nach einem Wechsel bei STOP, solange die Samples des neuen Patterns noch laden. In einem Menü steht sie nicht.
4. **Hin und her.** Zehnmal zwischen 1 und 2 wechseln, bei PLAY. **Erwartet:** jeder Wechsel kommt, ab dem zweiten Mal
   schneller (die Samples liegen dann im Zwischenspeicher).
5. **Chain.** Pattern 3 spielen. **Erwartet:** die Chain läuft 3, 4, 3, 4 weiter, beide mit den richtigen Samples.
6. **Auswahl schlägt Chain.** Während die Chain läuft, Pattern 1 wählen und bestätigen. **Erwartet:** als nächstes kommt
   Pattern 1, nicht der nächste Chain-Schritt.
7. **OSC-Drehgeber.** Auf einem Part mit eigenem Sample den OSC-Regler drehen. **Erwartet:** die Namen der eigenen Samples
   erscheinen der Reihe nach, ein gewähltes Sample klingt nach kurzer Zeit. Kein Sample bleibt stumm.
8. **Menü bei PLAY.** Pattern 1 spielen, ein Menü öffnen (z. B. GLOBAL) und darin bleiben, Pattern 2 bestätigen.
   **Erwartet:** der Wechsel kommt im Menü genauso schnell wie in Schritt 4.
   Dann SAMPLE EDIT öffnen: dort lädt der Swap nicht, ein Wechsel wartet, bis SAMPLE EDIT wieder zu ist.
9. **Import.** Bei STOP ein kurzes WAV mit IMPORT SAMPLE holen: MENU, einen freien Platz ab 501 wählen, MENU.
   Neu starten. **Erwartet:** das Sample ist nach dem Neustart da und klingt.
10. **Löschen.** Ein eigenes Sample in SAMPLE EDIT löschen, das kein Pattern benutzt. Neu starten. **Erwartet:** es ist
    weg, alle anderen Samples klingen wie vorher. Dann ein Sample löschen, das Pattern 2 benutzt, Pattern 2 wählen.
    **Erwartet:** der Wechsel kommt, der Part ist stumm, alle anderen Parts klingen.
11. **Karte raus und rein.** Bei STOP die SD-Karte ziehen, zehn Sekunden warten, wieder stecken. Dann Schritt 10 mit
    einem anderen Sample. **Erwartet:** Löschen klappt ohne Fehlermeldung. Danach Pattern 2 wählen: es klingt richtig.
12. **Lange Sitzung.** Zehn Minuten spielen und Patterns wechseln, auch Pattern-Bänke weiter hinten. **Erwartet:** keine
    Hänger, kein Absturz, keine Fehlermeldung.
13. **Speichern mit WRITE.** Bei STOP ein eigenes Sample in SAMPLE EDIT öffnen, CATEGORY ändern, WRITE, EXIT.
    Bei einem Stereo-Sample TURN MONO mit Bestätigung, bei einem anderen REVERSE ändern und WRITE. Auf einem vierten
    CATEGORY ändern und EXIT ohne WRITE. Neu starten. **Erwartet:** die drei mit WRITE sind nach dem Neustart noch da, das
    vierte hat wieder seine alte Kategorie.
14. **Karte beim Speichern weg.** Wie Schritt 13 CATEGORY ändern, die Karte ziehen, dann WRITE und EXIT. Karte wieder stecken,
    zehn Sekunden warten, neu starten. **Erwartet:** die neue Kategorie ist da.
15. **EXPORT ALL SAMPLE.** In DATA UTILITY EXPORT ALL SAMPLE wählen. **Erwartet:** Fenster "Warning / Samples
    Auto-Saved", nichts wird geschrieben, alle Samples klingen nach einem Neustart wie vorher.
16. **Notausgang.** Mit EXIT gehalten einschalten. **Erwartet:** die Electribe startet ohne Swap und lädt die Samples,
    die in den Speicher passen. EXPORT ALL SAMPLE schreibt dann wie bei Korg. Danach ohne EXIT neu starten: Schritt 1
    gilt wieder.
17. **Kleine Sammlung.** Die Karte vorher sichern, dann in der App eine `e2sSample.all` mit nur fünf eigenen Samples
    (501 bis 505) schreiben. Pattern 1 benutzt nur 501, Pattern 2 nur 504 und 505. Einschalten. **Erwartet:** schneller
    Start, Pattern 1 klingt. Auf einem Part den OSC-Regler drehen: alle fünf Namen erscheinen, ein gewähltes Sample
    klingt nach kurzer Zeit, bis dahin spielt der Part das alte. Dann Pattern 2 wählen, bei PLAY: der Wechsel kommt,
    504 und 505 klingen. Danach die gesicherte Karte zurückspielen.
18. **Kein Platz.** Pattern 5 anlegen, dessen 16 Parts eigene Samples nutzen, die zusammen knapp 25 MB groß sind (zum Beispiel
    16 WAVs zu je 1,5 MB), dazu ein WAV mit 5 MB, das kein Pattern nutzt. Pattern 5 spielen, auf Part 1 mit dem OSC-Regler das
    5-MB-Sample wählen. **Erwartet:** kurz nach dem Wertefenster "Error / Not Enough Space", Part 1 spielt weiter sein altes
    Sample. EXIT, dann den OSC-Regler einmal antippen: angezeigt wird das alte Sample, nicht das 5-MB-Sample.
19. **SAMPLE EDIT blättern.** Bei STOP SAMPLE EDIT öffnen und auf der ersten Seite mit dem Rad durch die Samples drehen.
    **Erwartet:** jedes eigene Sample der Karte erscheint, nicht nur die des laufenden Patterns. Ein gewähltes klingt nach
    kurzer Zeit auf den Pads. Ein kaputtes Sample erscheint auch, klingt nicht und lässt sich auf DELETE SAMPLE löschen.

Im Emulator gemessen, am Gerät nicht machbar: ein einzelner Lesefehler der Karte sperrt danach keine Wechsel zu Patterns
mehr, deren Samples schon geladen sind; ein Sample, dessen Datensatz auf einen anderen Platz zeigt, wird nicht geladen.
Die interne Sperre gegen automatisches Speichern wird ebenfalls im Emulator geprüft: FF-RAM sperrt keinen Platz,
WRITE speichert trotz Sperre, Verdrängen und bestätigtes Löschen entfernen die Sperre. Dafür gibt es keine Bedienfunktion am Gerät.

## Teil B: Community

Danke fürs Testen. Bitte nur mit einer Kopie deiner SD-Karte auf dem Rechner. Wenn etwas schiefgeht: ausschalten, EXIT
gedrückt halten und wieder einschalten. Dann läuft die Electribe ohne die neue Funktion.

Melde bitte: Farbe der Electribe, was du gemacht hast, was passiert ist. Fotos vom Display helfen.

### Rote Electribe: viele Samples

1. In der App unter `Sample Manager -> Katalog` "Von der Electribe lesen", viele eigene WAVs hinzufügen, zusammen mehr als 30 MB, und "Auf die Karte
   schreiben".
2. Die Electribe neu starten. Startet sie normal?
3. Ein paar Patterns bauen, die verschiedene eigene Samples benutzen.
4. Zwischen den Patterns wechseln, im Stand und beim Spielen. Klingt jedes Pattern richtig? Kommt der Wechsel?
5. Den OSC-Regler auf einem Part drehen. Erscheinen deine Samples, klingen sie?
6. Ein Sample mit IMPORT SAMPLE holen und speichern. Ist es nach dem Neustart noch da?
7. In SAMPLE EDIT bei einem eigenen Sample CATEGORY oder REVERSE ändern, WRITE, EXIT, neu starten. Ist die Änderung noch da?
8. Mit wenigen eigenen Samples (zusammen unter 25 MB): neu starten. Startet sie schneller als vorher? Erscheinen beim
   Drehen des OSC-Reglers alle deine Samples, und klingt ein gewähltes nach kurzer Zeit?
8a. In SAMPLE EDIT auf der ersten Seite mit dem Rad durch die Samples drehen. Erscheinen alle deine Samples, und klingt ein
   gewähltes nach kurzer Zeit auf den Pads?
9. Einfach spielen, wie du sonst spielst. Alles, was komisch klingt oder hängt, ist für uns wichtig.

### Blaue Electribe: Samples importieren

Die blaue bekommt den Swap nicht. Für dich bitte nur das Importieren:

1. In der App unter `Sample Manager -> Katalog` "Von der Electribe lesen", ein paar eigene WAVs hinzufügen und "Auf die Karte schreiben".
2. Die Electribe neu starten. DATA UTILITY > SAMPLE > SAMPLE EDIT: zeigt SELECT SAMPLE deine Samples?
3. Auf einem Part den OSC-Regler hinter [Audio In] in die Gruppe [User] drehen. Erscheinen deine Samples, klingen sie?
4. Das Pattern speichern, neu starten. Spielt der Part dasselbe Sample?
