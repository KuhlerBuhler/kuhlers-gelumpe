# Idee 116: WAV-Dateien der Karte in der App

Die App listet alle WAV-Dateien auf der SD-Karte im Gerät. Jede Zeile hat einen Play-Knopf, der das Sample in der App
abspielt, und einen Import-Knopf, der es direkt in `e2sSample.all` lädt. Die Karte muss dafür nicht aus dem Gerät.

Status: Idee. Marker: **gemessen**, **hergeleitet**, **ungeprüft**.
Zurück zu den [Ideen](../ideen.md).

## Was es heute gibt

- Über USB liest und schreibt die Firmware nur eine feste Liste von Dateien (SYSTEM.VSB, ORIGINAL.BIN, e2sFx.all,
  e2sSample.all, Aufnahmen). Lose WAV-Dateien in Ordnern sind nicht erreichbar.
- `e2sSample.all` lässt sich über USB lesen, ändern und zurückschreiben; die App kann Samples daraus als WAV holen.

## Was fehlt

- Ein Firmware-Befehl, der einen Ordner der Karte auflistet und eine WAV-Datei liest, mit fester Grenze auf erlaubte
  Ordner (kein freier Pfad).
- Die Seite in der App: Liste, Play, Import (Import nutzt den bestehenden Weg über `e2sSample.all`).

## Offen

- Welche Ordner erlaubt sind (Sample-Ordner, Recordings).
- Lesetempo über USB für größere Dateien.
- Blau: eigener Kartenweg, getrennt prüfen.
