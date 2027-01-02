# Idee 115: Freien Firmware-Sample-Slot belegen

Neben dem Ei-Sample (500) und DRAWN WAVE (499) bleibt oberhalb der Oszillator-Slots noch ein
Platz frei, den kein Nutzer-Sample belegt. Er könnte einen fest eingebauten Sound oder eine weitere Spezialfunktion aus
der Firmware bekommen.

Status: Idee, Inhalt offen. Marker: **gemessen**, **hergeleitet**, **ungeprüft**.
Zurück zu den [Ideen](../ideen.md).

## Warum

- Kostet keinen Platz im Sample-Speicher der Nutzer und ist auf jedem Gerät da.
- Gleicher Einbauweg wie Ei und Oszillator: die Firmware lädt beim Start, der Slot wird im Voice-Lookup freigegeben.
  (hergeleitet)

## Dagegen

- Ein Sample aus der Firmware kostet Platz im Code- oder Datenbereich der Firmware.

## Vor einer Entscheidung klären

- Welche Slot-Nummer genau frei bleibt (vermutlich 498, ungeprüft), und dass Sample Swap und EXPORT ALL SAMPLE ihn wie
  499 und 500 auslassen.
- Wie viel Datenplatz in der Firmware frei ist.
