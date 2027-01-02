# Pfadzustand von IMPORT SAMPLE (09.12.)

**Gemessen im [Emulator](../glossary.md#emulator)** mit selbst erzeugten WAV-Dateien und Sample-Sammlungen,
auf Korg rot 2.02 und [Hacktribe](../glossary.md#hacktribe). Kein Zugriff auf ein Gerät.

## Gemeinsamer Browser, eigene Ordner

| Zustand oder Aufruf | Adresse auf beiden roten Builds |
| --- | --- |
| Gemeinsames Browserobjekt, Ordnerstring bei `+0x18` | `[0xC03405CC]` |
| Gemeinsamer Schritt zum Öffnen des Browsers | `0xC00313B8`, Hook bei `0xC0031400` |
| Ordnerstring des Pattern-Imports | `0xC0691224` |
| Ordnerstring des Sample-Imports | `0xC0691298` |
| Ordnerstring der Dateiliste | `0xC03461E4` |
| Zusammengesetzter Dateipfad | `0xC003CA08` |
| `f_opendir` | `0xC009E660` |

Der gemeinsame Schritt läuft auch bei IMPORT SAMPLE, Bildschirm 39. Die Auswahl des Patterns-Ordners gehört
zu IMPORT PATTERN (17) und IMPORT ALL PATTERN (43). Andere Importe verwenden den nativen Schritt.
Der Sample-Import führt seinen Ordnerstring selbst; die Pattern-Umleitung schreibt ihn nicht.

## Nachstellung

Die Folge läuft über den nativen Dateibrowser: `OUTSIDE/DEEP/TARGET.WAV` auswählen, mit einem Pad vorhören,
MENU, einen freien Zielplatz wählen, MENU zum Import, MENU nach der Erfolgsmeldung, zurück zur Kartenwurzel,
KORG öffnen. Das Lesen der WAV und der Import sind erfolgreich.

Mit der Umleitung im Sample-Browser öffnet die Importbestätigung den Patterns-Ordner erneut. Fehlt dieser,
fällt das gemeinsame Browserobjekt auf `SD:` zurück, der Sample-Ordner bleibt `SD:/OUTSIDE/DEEP`.
Die Liste zeigt die Wurzel, der nächste Versuch öffnet `SD:/OUTSIDE/DEEP/KORG`. `f_opendir` liefert 5
(`FR_NO_PATH`). Zehn Versuche hängen jeweils ein weiteres `/KORG` an; KORG bleibt unzugänglich.
Es wurde kein Kartenfehler eingespeist. Vorhören allein hat diese Folge nicht ausgelöst.

`patterns_cases.case_sample_browser` prüft das Vorhören, den abgeschlossenen Import und zehn anschließende
KORG-Aufrufe. Es gehört zur bestehenden Gruppe `migrate_cases`. Die Gegenprobe erhält die Umleitung
für die beiden Pattern-Importe. Die blaue Firmware enthält `script_patterns.s` und diesen Hook nicht.

Ein anderer Importer macht den gemerkten Pattern-Browser ungültig. Beim nächsten Pattern-Import werden
der gemeinsame Browser und beide Pattern-Pfade zusammen auf Patterns gesetzt. `case_browser_owner`
prüft die Folge Pattern -> Sample-Unterordner -> Pattern anhand des Dateinamens und beider Pfadstrings.

Die Beta-Gegenläufe auf beiden roten Builds scheitern an `sample_browser_starts_at_root` und
`sample_import_keeps_korg_accessible`; Vorhören und Import bestehen. Der genaue Ablauf auf dem gemeldeten
Gerät, insbesondere eine Importbestätigung nach dem Vorhören, ist damit noch nicht belegt.

Auf den gebauten Gegenläufen bestehen Vorhören, Import und zehn KORG-Aufrufe auf beiden roten Builds.
Der zusätzliche Importerwechsel besteht auf beiden roten Builds; die reine Bildschirmbegrenzung ohne ungültigen
Pattern-Merker scheitert an unterschiedlichen Ordnerstrings.
