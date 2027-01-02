# Der Editor

Deutsche Version | [English version](editor.en.md) | [Alle Seiten](../plugins.md)

Der Editor sitzt in der App unter Plugins. Du schreibst nichts als Text, die Vorschau zeigt das Ergebnis auf einer gezeichneten Electribe.

## Die Seiten unter Plugins

- **Katalog:** fertige Plugins. Ein Klick auf eine Karte zeigt Beschreibung, Vorschau und Code. „Als eigenes Plugin öffnen“ legt eine Kopie an, die du ändern kannst.
- **Meine Plugins:** deine eigenen. „Alle speichern“ schreibt alle in eine `e2sPlugin.all`.
- **Editor:** hier schreibst du.
- **Dokumentation:** diese Seiten, mit Suche und auch ohne Internet.

Eigene Plugins liegen im Speicher der App oder des Browsers und verlassen ihn nicht. Sichere sie mit „Herunterladen“.

## Ein Plugin anlegen

„Neues Plugin“ fragt nach dem Namen und nach der Art: App in GAMES, App in TOOLS oder Hintergrund. Du bekommst ein kurzes Plugin, das schon läuft. Der Name
beginnt mit einem Buchstaben, hat höchstens 15 Zeichen und keine Umlaute.

## Beim Schreiben

- **Vorschläge:** tippe `korg.` und wähle aus der Liste. Enter setzt den Aufruf mit seinen Werten ein, Tab springt zum nächsten Wert. Strg+Leertaste
  öffnet die Liste von Hand, Escape schließt sie.
- **Erklärung:** fahr mit der Maus über einen Namen oder setz den Cursor in einen Aufruf. Du siehst, was er tut und welche Werte gehen.
- **Fehler** sind im Text unterstrichen und stehen unter dem Editor. Ein Klick darauf setzt den Cursor an die Stelle.
- **Tasten:** Strg+] und Strg+[ rücken ein und aus, Strg+Z macht rückgängig. Am Mac nimmst du Cmd. Tab verlässt das Textfeld, wenn keine Vorschläge offen
  sind.

## Vorschau

Die Vorschau führt das Plugin auf einer nachgebauten Electribe aus. Tasten, Pads, Regler und Touchpad lassen sich anklicken. Hat das Plugin eine App, ist sie schon
offen, EXIT schließt sie.

Zwei Dinge sind anders als am Gerät: die Schrift auf dem Display, und zu langsame Plugins fallen nicht auf. Die Firmware selbst läuft im
[Emulator](../glossary.md#emulator).

## Proben

Bevor ein Plugin aufs Gerät geht, muss es eine Probe bestehen. „Proben“ startet es frisch, spielt es durch und prüft, welche Zeilen gelaufen sind.

- **Grün** ist gelaufen, **gelb** noch nie, **rot** hat einen Fehler gemacht.
- **Eingaben aufnehmen** merkt sich, was du in der Vorschau drückst. Die nächste Probe spielt es ab, so laufen auch die Zeilen für Tasten und Pads.
- **Bleiben gelbe Zeilen,** fragt die App vor dem Speichern einmal nach.
- **Ein Fehler** sperrt das Speichern. Jede Änderung am Text braucht eine neue Probe.

## Die Konsole

Die Konsole steht links unter Emulator. `run("name")` startet eines deiner Plugins oder eines aus dem Katalog. Eine Zeile mit `korg.` läuft sofort einmal, zum Beispiel
`korg.display.text("Hi", 0, 0)`.

Alles andere ist JavaScript für den Emulator, zum Beispiel `start`. Mit „An echtes Gerät weiterleiten“ geht ein Skript nach bestandener Probe an die verbundene
Electribe. Ist der Emulator aus und eine Electribe verbunden, wirken Tasten, Regler und Pads direkt am Gerät. Befehle, die ins Gerät schreiben, lehnt die Konsole dann
ab.

## Ein Plugin in den Katalog bringen

Ein neues Plugin kommt mit einem Pull Request auf GitHub in den Katalog, als Eintrag in `data/script/presets.mjs`. Wie der Editor gebaut ist, steht in der
[Technik der Plugins](../hintergrund/plugin-technik.md#der-editor).
