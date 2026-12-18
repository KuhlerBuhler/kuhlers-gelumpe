# Idee 115: Freien Firmware-Sample-Slot belegen

Neben dem Ei-Sample (499) und dem geplanten malbaren Oszillator (498) bleibt oberhalb der Oszillator-Slots noch ein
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

- Welche Slot-Nummer genau frei bleibt (vermutlich 497, ungeprüft), und dass Sample Swap und EXPORT ALL SAMPLE ihn wie
  498 und 499 auslassen.
- Wie viel Datenplatz in der Firmware frei ist.
- Erst nach dem malbaren Oszillator.
