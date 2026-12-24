# DATA UTILITY: Gruppen in BLECHTRIBE 1.5

**Am Gerät geprüft:** die Gruppen auf rot und blau (Rückmeldungen aus dem Betatest). **Offen:** EXPORT PCM auf der blauen
und das Protokoll der einzelnen Schritte unten.

Dieser Durchgang prüft die Navigation auf einer roten Electribe 2 Sampler mit Korgs 2.02 oder
[Hacktribe](../glossary.md#hacktribe) und auf einer blauen Electribe 2 mit Korgs 2.02. Jede Farbe getrennt protokollieren.
Die Gruppierung ist Teil der BLECHTRIBE-[Firmware](../glossary.md#firmware), kein Plugin und kein abschaltbares Feature.

## Vorher und Rückweg

Die geprüfte eigene [VSB](../glossary.md#vsb) aufspielen wie in [BLECH-Datei](blech-datei.md), mit Netzteil und vorheriger
Sicherung von Karte, Patterns und Einstellungen. Keine Werkseinstellungen auslösen und keine Karte mit benötigten
Daten formatieren. Für die Funktionsproben reichen Dateiauswahl und Sicherheitsabfrage; dort EXIT drücken.

Der Rückweg bei einer falschen Navigation: ausschalten, EXIT halten und einschalten. Das BLECH-Menü bleibt aus,
DATA UTILITY zeigt Korgs flache Liste. Dort lässt sich mit SOFTWARE UPDATE die gesicherte eigene Firmware aufspielen.
Die Gruppen verändern nicht, was CARD FORMAT, FACTORY RESET oder SOFTWARE UPDATE nach dem Bestätigen tun.
Korgs Unterseiten behalten auch ihre Rückwege: EXIT führt nicht in jeder Funktion sofort zur Funktionsseite zurück.

## Gruppen und Einträge

Mit eingelegter Karte und voller Funktionsliste öffnet MENU auf der Ringseite DATA UTILITY die Gruppenliste. Erwartet: Schild "Data Util", Gruppenname als Titel,
`press  [ Enter ]`, Zähler 1/5 bis 5/5. EDIT links/rechts und das Hauptrad laufen in beiden Richtungen im Kreis.
Die Liste öffnet auf der zuletzt benutzten Gruppe; beim ersten Öffnen auf PATTERN.

| Gruppe | Rot und Hacktribe | Blau | Zähler der Einträge |
|---|---|---|---|
| PATTERN | EXPORT PATTERN, EXPORT ALL PATTERN, IMPORT PATTERN, IMPORT ALL PATTERN, INITIALIZE PATTERN, SET INIT PATTERN | gleich | 1/6 bis 6/6; ohne init-pattern nur 1/5 bis 5/5 |
| AUDIO | EXPORT AUDIO, EXPORT P.SET AUDIO, EXPORT CHAIN AUDIO | gleich | 1/3 bis 3/3 |
| SAMPLE | IMPORT SAMPLE, EXPORT SAMPLE, EXPORT ALL SAMPLE | IMPORT SAMPLE, SAMPLE EDIT, EXPORT PCM | 1/3 bis 3/3 |
| BLECH | EXPORT ALL CUSTOM, EXPORT ALL PLUGINS, EXPORT ALL EFFECTS | gleich | 1/3 bis 3/3 |
| SYSTEM | CARD FORMAT, FACTORY RESET, SOFTWARE UPDATE | gleich | 1/3 bis 3/3 |

"EXPORT ALL CUSTOM" ist der gekürzte Displaytitel von EXPORT ALL CUSTOMIZATIONS.

## Bedienung prüfen

| Schritt | Erwartung | Ergebnis |
|---|---|---|
| Jede Gruppe mit ENTER (Taste MENU) öffnen, jeden Eintrag einmal mit EDIT erreichen | Titel und Zähler wie oben; keine Funktion fehlt | offen |
| Auf dem letzten Eintrag EDIT rechts, auf dem ersten EDIT links | erster bzw. letzter Eintrag derselben Gruppe | offen |
| In PATTERN zu SET INIT PATTERN und zurück zu INITIALIZE PATTERN blättern | Übergang zwischen BLECH- und Korg-Seite ohne Sprung aus PATTERN, Zähler 6/6 bzw. 5/6 | offen |
| Auf einem Eintrag EXIT, nochmals EXIT | erst Gruppenliste auf derselben Gruppe, dann Ringseite DATA UTILITY | offen |
| Jede Gruppe auf einem anderen Eintrag verlassen, erneut öffnen | zuletzt benutzter Eintrag dieser Gruppe; Gruppenliste merkt sich zuletzt benutzte Gruppe | offen |
| IMPORT PATTERN öffnen, in SELECT SOURCE mit EDIT umschalten, EXIT | Auswahl bleibt in der Funktion; EXIT zurück zu IMPORT PATTERN mit 3/6 | offen |
| SYSTEM öffnen, SOFTWARE UPDATE (3/3) mit ENTER bis "Are You Sure ?" öffnen, EXIT | Abfrage gehört weiter zu SOFTWARE UPDATE (3/3), Abbruch ohne Update; Korgs nativer Rückweg bleibt erhalten, auch wenn ein Update-Unterbildschirm zur Ringseite zurückführt | offen |
| CARD FORMAT (1/3) mit ENTER öffnen, EXIT | Sicherheitsabfrage ohne Formatieren; EXIT zurück zu CARD FORMAT (1/3) | offen |
| Rot/Hacktribe: SAMPLE, IMPORT SAMPLE mit ENTER öffnen, EXIT | Korgs Dateibrowser, EXIT zurück zu IMPORT SAMPLE (1/3) | offen |
| Blau: SAMPLE, IMPORT SAMPLE mit ENTER öffnen, EXIT | WAV-Dateibrowser, EXIT zurück zu IMPORT SAMPLE (1/3) | offen |
| Blau: SAMPLE EDIT mit ENTER öffnen, EXIT | Sample-Edit-Seiten; EXIT zurück zu SAMPLE EDIT (2/3), weiteres EXIT zur Gruppenliste | offen |
| Blau: SAMPLE, EXPORT PCM (3/3) mit ENTER ausführen, eigene Testkarte | "exported", die Datei `KORG/blechtribe/PCM/PCM.VSB` hat 8388864 Byte | offen |
| EXPORT PATTERN und die drei BLECH-Exporte mit eigener Testkarte ausführen | Dateien entstehen wie bisher; bei Rückkehr zur Funktion stimmen Gruppe und Zähler | offen |
| AUDIO, EXPORT AUDIO mit ENTER öffnen, EXIT | SELECT TYPE öffnen und ohne Export abbrechen; Korgs EXIT führt zur Ringseite DATA UTILITY, der Gruppenkontext endet dort | offen |
| Mit SHIFT + EDIT> zwischen Menügruppen wechseln, danach DATA UTILITY öffnen | Ringnavigation bleibt bedienbar, MENU auf DATA UTILITY öffnet die Gruppenliste | offen |
| Sequencer laufen lassen, MENU auf DATA UTILITY, die Abfrage `Stop Sequencer. OK?` zuerst mit EXIT abbrechen, danach mit MENU bestätigen | Abbruch lässt Sequencer und Ringseite stehen; Bestätigen stoppt den Sequencer und öffnet die Gruppenliste | offen |
| Ohne Karte neu starten, DATA UTILITY öffnen | trotz aktivem BLECH-Menü Korgs eingeschränkte flache Liste: IMPORT PATTERN, INITIALIZE PATTERN, FACTORY RESET; Data Util 1/3 bis 3/3, keine Gruppen | offen |
| Ohne Karte mit LPF + HPF beim Einschalten starten | BLECH-Menü aus, flache Liste IMPORT PATTERN, INITIALIZE PATTERN, FACTORY RESET; Data Util 1/3 bis 3/3, keine Gruppen | offen |
| Mit Karte und LPF + HPF beim Einschalten starten | nativer SOFTWARE-UPDATE-Startweg, BLECH-Menü aus; kein Einstieg in die Gruppen | offen |
| Mit EXIT beim Einschalten starten, DATA UTILITY öffnen | Korgs flache Liste: rot/Hacktribe 14 Funktionen, blau 11, keine BLECH-Gruppen oder eigenen Seiten | offen |

## Ergebnis melden

Firmwarebasis, BLECHTRIBE-Version, Farbe, Karte eingesetzt ja/nein sowie je Zeile bestanden oder den beobachteten Titel
und Zähler melden. Ein Bild bei einer Abweichung hilft. Keine Firmware-, Sample- oder Pattern-Dateien veröffentlichen.
