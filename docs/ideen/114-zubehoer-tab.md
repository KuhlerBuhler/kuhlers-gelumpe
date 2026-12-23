# Idee 114: Zubehör-Tab in der App

Die Seite "Electribe-Zubehör" in App, Website und Handy-App listet, was man rund um das Gerät braucht, jeweils mit einem
Satz, wofür es gut ist und worauf man achten muss. Die Einträge stehen in `data/accessories.mjs`, die Seite baut
`site/app/accessories.mjs`, die Texte sind Schlüssel `accessories.*` in den Sprachtabellen.

## Einträge und Belege

"Handbuch" ist Korgs Bedienungsanleitung der electribe und electribe sampler, "Datenblatt" Korgs Seite mit den
technischen Daten; beide gelten für rot und blau.

| Gruppe | Eintrag | Beleg |
|---|---|---|
| Handy und Rechner | USB-Datenkabel, USB-C auf Micro-USB | Buchse Micro-USB Typ B: Handbuch S. 7 und 19; Ladekabel ohne Daten: [FAQ](../faq.md) |
| Handy und Rechner | USB-C auf Klinke fürs Handy | Audio In 3,5 mm: Handbuch S. 7 und 19; Adapter mit Wandler (DAC): Android-Doku zum USB-Audio-Adapter |
| Audio | Klinkenkabel, Klinke auf Cinch | Zwei Buchsen 6,3 mm, nur L/MONO gesteckt gibt Mono: Handbuch S. 7 und 19 |
| Audio | Kabel für den Audio-Eingang | Stereo-Klinke 3,5 mm, AUDIO IN THRU: Handbuch S. 7 |
| Sync und MIDI | Sync-Kabel | SYNC IN und OUT, Polarität und Zyklus im Global-Menü: Handbuch S. 7; Mono-Kabel 3,5 mm: Korgs Produktseite SQ-CABLE-6 |
| Sync und MIDI | MIDI-Adapter, MIDI-Kabel | Zwei Adapter liegen bei: Handbuch S. 7 und 19; Typ A für Korg: Liste der MIDI Association (midi.org), von Korg selbst nicht belegt |
| Strom | Netzteil | 9 V, nur das beiliegende verwenden: Handbuch S. 7 und 8; Name KA350: Korgs Update-Anleitungen |
| Strom | Sechs AA-Akkus | Ni-MH oder Alkali, BATTERY TYPE, etwa 5 Stunden mit Ni-MH und Stromsparmodus: Handbuch S. 7 und 19 |
| Speicher | SD-Karte, Kartenleser | SD 512 MB bis 2 GB, SDHC bis 32 GB, kein SDXC, nur ausgeschaltet wechseln, Schreibschutz: Handbuch S. 8 und 19 |
| Sonstiges | Kopfhörer | Stereo-Klinke 3,5 mm: Handbuch S. 7 und 19 |
| Sonstiges | Tasche | Maße und Gewicht: Handbuch S. 19; DJ-GB-1: Datenblatt, Zubehör |

## Links

Jeder Eintrag hat in `data/accessories.mjs` das Feld `link`, überall `null`. Steht dort eine Adresse, zeigt die Karte
einen Knopf "Angebot ansehen (Werbung)" und die Seite oben den Partner-Hinweis. Vor dem ersten Link: Partnerkonto
anlegen, die App dort eintragen und die Bedingungen prüfen. Die Beschreibung steht vor dem Link, damit die Hilfe auch
funktioniert, wenn ein Angebot verschwindet.

## Offen

- OTG-Kabel: ob die Electribe per USB am Handy läuft, ist am Gerät zu testen.
- Ob die Electribe an einer Powerbank läuft, und eine Lösung für unterwegs.
- Welche SD-Karten wir als getestet nennen können.
- BLE-MIDI-Adapter: keiner getestet.
- Ersatz-Drehknöpfe: Maß der Achse unbekannt.
- Partner-Links ja oder nein.

Stand: gebaut, Aussehen wartet auf Pascals OK.
