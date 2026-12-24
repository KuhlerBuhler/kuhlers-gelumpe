# Native Aufnahme für 1.6

**Offline geprüft:** Die Aufnahme läuft im DSP-Simulator und im ARM-Emulator auf beiden Sampler-Builds,
Korg 2.02 und Hacktribe, sowie auf Korgs blauer Electribe 2 als Mono-Aufnahme. **Offen:** Geräteabnahme,
Kartenschreibzeiten und lange Sets. Ein Tester für die blaue Electribe ist vorhanden; sein Bericht steht aus.
Dieser Stand ist noch keine Freigabe für das Gerät.
Auf der blauen teilen sich die Aufnahme und das [Resampling](hintergrund/blau-resampling.md) einen Block im DSP
(`blue-resampling-dsp`). Mit Korgs DSP-Code im Emulator geprüft: Aufnahme, Resampling danach und noch eine Aufnahme,
jede mit dem Ton des Ausgangs.

## Passender App-Prüfer

Ein Aufnahme-Patch verändert das DSP-Programm absichtlich. Der Prüfer einer älteren installierten GELUMPE-App
kennt diesen Abgriff noch nicht und meldet deshalb einen Fehler bei „DSP-Programm unverändert“.
Die Dateiendung `.patch` oder `.bsdiff` ändert daran nichts: Import und Emulatorprüfung sind getrennte Schritte.
Für diesen Teststand braucht die Desktop-App auch den aktuellen gebündelten Emulator mit dem kanonischen
Aufnahme-DSP-Prüfer. Ein bloßes Laden der Patch-Datei aktualisiert ihn nicht. Die DSP-Prüfung bleibt eingeschaltet.

## Aufnehmen

Die Aufnahme ist immer da, sobald der Patch-Satz ihren DSP-Abgriff enthält.

1. SHIFT+REC öffnet beim Sampler die Sampling-Ansicht. Mit EDIT rechts zur Quelle wechseln und RECORD wählen.
   Auf Korgs blauer Electribe öffnet SHIFT+REC das Resampling im BLECH-Menü. EDIT blättert auf "Sampling Source", das
   Drehrad wechselt dort zwischen Resampling und RECORD. SHIFT+REC öffnet danach die zuletzt gewählte Quelle.
2. PLAY startet das Pattern und die Aufnahme. Die Ansicht schließt sich, Korgs eigenes Sampling startet nicht.
3. STOP beendet das Pattern und die Aufnahme und schließt die WAV. Vor dem Herausnehmen der Karte den Abschluss abwarten.

Pause (PLAY während das Pattern läuft) und REC während der Aufnahme lassen sie weiterlaufen. REC bleibt dabei die normale
Pattern- und Motion-Aufnahme, die REC-LED gehört ihr: die Aufnahme lässt die LED aus, ihr Zeichen ist der Punkt auf dem
Bildschirm. REC in der Ansicht startet keine Aufnahme. Ohne laufende Aufnahme schließt REC die Ansicht wie bei Korg, mit
laufender Aufnahme beendet REC in der Ansicht sie. PLAY in der Ansicht startet keine zweite Aufnahme.
REC und PLAY außerhalb dieser Ansicht bleiben die normalen Tasten.

Außerhalb der Ansicht blinkt während der Aufnahme ein Punkt oben auf dem Hauptbildschirm zwischen BPM und LOAD METER
(Spalten 78 bis 82). Nach dem Abschluss verschwindet er. Im Emulator geprüft, am Gerät noch nicht.

## Was in der Datei steht

Die Sampler schreiben Stereo-WAV, Korgs blaue Electribe Mono-WAV mit 48 kHz und 16 Bit nach
`Recordings/REC0001.WAV` auf der SD-Karte. Mono bildet den Mittelwert beider Ausgangskanäle; auch rechts
gepannte Klänge werden erfasst. Hacktribe auf blauer Hardware verwendet weiterhin den Sampler-Code mit Stereo.
Weitere Namen steigen bis `REC9999.WAV`; vorhandene Dateien werden nicht überschrieben. Kurz vor 4 GiB beginnt
eine Folgedatei. Name und Dauer in der Anzeige gehören zur aktuellen Datei.

Aufgenommen wird der Mastermix nach MFX und dem vorhandenen Soft-Clipper, einschließlich AUDIO IN/THRU. Das Metronom bleibt hörbar,
steht aber nicht auf der Aufnahme. Der Signalweg ist im DSP-Simulator geprüft, noch nicht am Gerät abgenommen.

Während der Aufnahme sind SAMPLING, RESAMPLING und Apps mit eigener Audioerfassung wie Spettro gesperrt.
Gepufferte Plugin-Daten und Einstellungen warten bis zum Abschluss. Dateiaktionen wie Plugin-Import und -Export
zeigen währenddessen `recording`; ein wartendes Speichern zeigt `after recording`.

## Eine WAV abspielen

Der electribe sampler (Korgs rote Firmware und Hacktribe) spielt eine WAV aus `Recordings` neben dem Pattern ab: im
BLECH-Menü die Zeile **PLAY WAV**, vor DEV MODE. Das Pattern läuft dabei weiter.

1. ENTER auf PLAY WAV zeigt die WAV-Dateien aus `Recordings`. Mit dem Drehrad eine wählen, ENTER startet sie.
2. Das Display zeigt den Namen, die gespielte und die restliche Zeit. ENTER stoppt, ENTER nochmal startet von vorn.
3. Das Drehrad stellt LEVEL von 0 bis 100. Bei 100 kommt die Datei unverändert dazu.
4. EXIT führt zurück zu den Dateien und aus dem Menü. Die WAV spielt weiter; ENTER auf PLAY WAV zeigt sie wieder.

Die Datei braucht 48 kHz und 16 Bit, mono oder stereo, so wie die eigenen Aufnahmen. Sie kommt nach MFX und Röhre dazu, MFX und
Röhre verändern sie also nicht. Eine Aufnahme, die gleichzeitig läuft, enthält Pattern und WAV zusammen. Beim Öffnen von DATA UTILITY
endet die Wiedergabe.

| Anzeige | Bedeutung |
|---|---|
| No card | Es steckt keine Karte. |
| Card error | Das Lesen ist fehlgeschlagen oder die Karte wurde gezogen. Die Wiedergabe endet; nach dem Ziehen erscheint die Meldung nach etwa 4 Sekunden. |
| Not a WAV | Die Datei hat keinen gültigen WAV-Kopf. |
| 48 kHz only, 16 bit only, Mono/stereo | Das Format passt nicht. Die Datei am Rechner umwandeln. |
| Empty file | In der Datei steht kein Ton. |
| No memory | Es war kein Speicherblock frei. |
| No DSP player | Der DSP hat den Player nicht geladen. |

Der electribe synth (blau) hat PLAY WAV nicht: sein DSP-Block `blue-resampling-dsp` enthält keinen Mischer für eine WAV, und im
DSP-Speicher ist dafür kein Ring belegt.

So arbeitet der Player: der CommandTask liest die Datei in Blöcken von 16 KiB und füllt damit einen Ring von 384 KiB (2 Sekunden)
im DSP-Speicher (`tools/patch/player.s`). Der DSP addiert daraus bei jedem Sample ein Stereo-Wort zum Ausgang, vor dem Abgriff der
Aufnahme (`tools/patch/recording_dsp.s`). Kommt der Nachschub zu spät, spielt er Stille, bis wieder Daten da sind.

Im Emulator geprüft (`tools/emu/player_cases.py`), am Gerät noch nicht.

## Wenn etwas abbricht

| Anzeige | Bedeutung |
|---|---|
| No card | Es steckt keine Karte. Die Aufnahme startet nicht. |
| Card full | Die Karte ist voll. Hat die Aufnahme bereits begonnen, bleibt ihr gültiger Anfang als WAV erhalten. |
| Card error | Ein Kartenzugriff ist fehlgeschlagen oder die Karte wurde entfernt. Bricht die Aufnahme dabei ab, wird die Datei mit den bis dahin geschriebenen Daten abgeschlossen; ist die Karte weg, ist die Datei ungültig. |
| `REC 00:01:23 #2` | Zweimal kam der Ton nicht rechtzeitig vom DSP. Die fehlende Zeit ist als Stille in der Datei, die Aufnahme läuft weiter. Die Zahl bleibt nach dem Speichern stehen (`Saved 00:01:30 #2`). |
| Capture gap, Capture lost, Ring full | Die Erfassung konnte nicht fortgesetzt werden. Die Aufnahme stoppt mit sichtbarem Zähler und einem benannten cue-Punkt am Ende des gültigen PCM-Anfangs. |
| No memory | Für den Aufnahmering war kein ausreichender Speicherblock frei; die Aufnahme hat nicht begonnen. |

Bricht eine Aufnahme ab, bevor sie ein Sample geschrieben hat, löscht der Sampler die leere WAV wieder und vergibt ihre
Nummer neu. Der electribe sampler kann das; der electribe synth hat in seiner Firmware kein Löschen, dort bleibt die
leere Datei liegen. Für die Fehlersuche hält der Zustand der Aufnahme den ersten Abbruch seit dem Einschalten und den
letzten fest: welche Prüfung des Lesers fehlschlug, die DSP-Werte, die er dabei sah, und den Zeitpunkt
(`recording_runtime.py`, Felder ab `FAULTS`). Ein einfaches READ liest sie aus.

Der Schreiber hängt während der Aufnahme nur Daten an. Die Längen im WAV-Kopf schreibt er einmal beim Stop (auch bei
Stop-Timeout, Überlauf, Fehler und beim Dateiwechsel an der 4-GiB-Grenze), danach schließt er die Datei. Fällt der Strom
mitten in der Aufnahme aus oder wird die Karte gezogen, ist die Datei ungültig. Kommt der Ton zu spät vom DSP, steht die fehlende Zeit als Stille in der Datei und der
Zähler hinter `#` zeigt es an; die Stille verdeckt den Fehler also nicht.

## Was noch fehlt

Die endgültige Ringwahl wartet auf die Schreib- und Laufzeitmessungen am Gerät. Der Schreiber schreibt in Stücken von
8 KiB, und neben dem CommandTask liest auch der UI-Frame den DSP-Ring; im Emulator übersteht eine Aufnahme so eine Karte,
die 400 ms hängt (`native_stall_*`). Korgs Kartentreiber schläft dabei, statt die CPU zu belegen, sonst bliebe die Sperre des DSP
bei einer angehaltenen Task liegen und beide Leser warteten auf sie
([SDCardDriverTask](hintergrund/skript-laufzeit.md), "Warten auf die Karte"). Am Gerät ist das noch nicht geprüft. Die Kartenzugriffe von Sample Swap werden nach
dessen Integration geprüft. Plugins lesen den Stand der Aufnahme über `korg.record` (läuft, Sekunden, Lücken, API 42);
starten oder stoppen können sie sie nicht. Den Player können sie weder lesen noch steuern. Die geplante neue Röhrenkurve ist ebenfalls noch nicht enthalten.

Belege und offene Messwerte: [native Aufnahme](messungen/2026-11-17-native-aufnahme.md).

## Geräteprüfung auf der blauen Electribe

Nur nach eigener Freigabe des Teststands am Gerät prüfen. Die bisherigen Fälle verwenden die eigene Originaldatei
im Emulator. Sie belegen weder Schreibzeiten der Karte noch die tatsächliche DSP- und Task-Laufzeit.

1. Mit SHIFT+REC, EDIT und dem Drehrad die Quelle RECORD wählen. REC allein darf keine WAV erzeugen.
2. Mit PLAY starten, links und rechts gepannte Klänge sowie AUDIO IN/THRU spielen. Die REC-LED bleibt aus. Mit STOP
   beenden; SHIFT+REC zeigt dann `Saved`.
3. Die WAV am Rechner prüfen: ein Kanal, 48 kHz, 16 Bit, hörbare linke und rechte Klänge, kein Metronom.
4. Bei laufender Aufnahme PLAY (Pause), REC und EXIT verwenden. Die Aufnahme muss weiterlaufen. Mit STOP beenden.
5. Mit dem Drehrad zurück auf Resampling, eine Aufnahme machen und mit EXIT verwerfen, dann wieder RECORD wählen und
   aufnehmen. Beide müssen klingen.
6. Gerätetyp, Firmware, Karte, Aufnahmedauer, angezeigte Fehler und hörbare Aussetzer in der
   [Messdatei](messungen/2026-11-17-native-aufnahme.md) festhalten. Einen langen Lauf erst nach den offenen
   Schreib- und Leserzeitmessungen bewerten.
