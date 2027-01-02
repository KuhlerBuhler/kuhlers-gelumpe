# Idee 116: WAV-Dateien der Karte in der App

Die App listet alle WAV-Dateien auf der SD-Karte im Gerät. Jede Zeile hat einen Play-Knopf, der das Sample in der App
abspielt, und einen Import-Knopf, der es direkt in `e2sSample.all` lädt. Die Karte muss dafür nicht aus dem Gerät.

Status: teilweise gebaut. Marker: **gemessen**, **hergeleitet**, **ungeprüft**.
Zurück zu den [Ideen](../ideen.md).

## Was es heute gibt

- Die Seite SD-Karte der App listet alle Ordner und Dateien der Karte über USB und lädt sie herunter; am Rechner öffnet
  sich eine Datei im eigenen Programm.
- `e2sSample.all` lässt sich über USB lesen, ändern und zurückschreiben; die App kann Samples daraus als WAV holen.

## Was fehlt

- Play in der App direkt in der Dateiliste.
- Import einer WAV der Karte direkt in `e2sSample.all`.

## Offen

- Lesetempo über USB für größere Dateien.
- Blau: eigener Kartenweg, getrennt prüfen.
