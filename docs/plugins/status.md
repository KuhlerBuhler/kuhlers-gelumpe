# Teststand

Deutsche Version | [English version](status.en.md) | [Alle Seiten](../plugins.md)

Plugins werden auf drei Stufen geprüft. Diese Seite sagt, was wo gelaufen ist.

| Stufe | Was sie zeigt |
|---|---|
| Simulator | Der Code tut, was er soll. So prüft auch die Vorschau im Editor |
| Emulator | Die echte Firmware führt das Plugin aus, auf Hacktribe, rot und blau |
| Gerät | Es läuft auf einer echten Electribe |

## Am Gerät gelaufen

- Die Firmware mit der Plugin-Laufzeit, auf der roten Electribe.
- Das Menü BLECH mit CUSTOMIZATION, FEATURES, SPLASH IMPORT und SPLASH DRAW.
- Plugins an- und ausschalten, `e2sPlugin.all` lesen und schreiben.
- Gespeicherte Werte mit `korg.store`.
- LIVE RELOAD, RANDOM SLOT, Better Accent und Easy Slides, laut ihren Autoren.

## Nur im Emulator oder Simulator gelaufen

Alles andere. Steht bei einem Aufruf ein Link auf eine Messung, sagt sie, was wo geprüft ist.

## Am Gerät offen

- **Rechenzeit:** wie viel von den 5 ms je Rahmen ein Plugin am Gerät braucht.
- **Aussetzer:** ob Musik neben einem großen Plugin sauber läuft.
- **Karte:** wie lange Schreiben und Bilder lesen auf einer echten Karte dauern.
- **Display-Farbe und `korg.ledHold`** auf Batterie mit Power Save.
- **Touchpad:** ob `x` 0 bis 1023 über die ganze Fläche geht.
- **MANAGE PLUGINS und EXPORT ALL PLUGINS** in DATA UTILITY.
- **Apps:** Öffnen, Schließen und die Tasten der offenen App.

Ein Plugin, das bei dir am Gerät läuft oder nicht läuft, hilft weiter. Schreib es in ein
[Issue](https://github.com/KuhlerBuhler/kuhlers-gelumpe/issues), am besten mit Gerät und Version aus BLECH, VERSION. Die Schritte für einen eigenen Test
der Firmware stehen unter [Firmwaredatei](../geraetetests/blech-datei.md).

## Für Neugierige

Alle Prüfungen mit ihren Messungen und die offenen technischen Fragen stehen in der
[Technik der Plugins](../hintergrund/plugin-technik.md#im-emulator-geprüft).
