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

## Produkte und Links

Jeder Eintrag hat in `data/accessories.mjs` die Felder `product` und `link`: ein passendes Produkt bei Thomann und seine
Seite. Es sind normale Links ohne Provision. Die Adresse mit `/intl/` führt in den Shop des Landes, aus dem jemand kommt.
Geprüft auf den Produktseiten am 24.12.2026:

| Eintrag | Produkt | Angabe auf der Produktseite |
|---|---|---|
| USB-Kabel | the sssnake USB 2.0 Cable Type A/Micro | USB A auf Micro B, USB 2.0, 2 m |
| USB-C auf Micro-USB | the sssnake USB 2.0 Typ C/Micro B Cable | USB C auf Micro B, USB 2.0, 1 m |
| Klinkenkabel für den Ausgang | the sssnake IPP1030, zwei Stück für Stereo | 6,3 mm mono auf 6,3 mm mono, 3 m |
| Klinke auf Cinch | the sssnake SPR2015 | 2 x 6,3 mm Klinke auf 2 x Cinch, 1,5 m |
| Kabel für den Audio-Eingang | the sssnake 3,5 mm TRS Cable | beidseitig 3,5 mm Stereo-Klinke, 2,5 m |
| Sync-Kabel | the sssnake DD1060 | 3,5 mm mono auf 3,5 mm mono, 60 cm, 6 Kabel |
| MIDI-Adapter | Befaco TRS-MIDI Cable A | 3,5 mm Klinke auf runden Stecker, Typ A, nennt Korg, 1,5 m, 3 Kabel |
| MIDI-Kabel | the sssnake SK366-2 | 5-polig auf 5-polig, 2 m |
| Netzteil | Korg KA-350 | 9 V, 1700 mA; Korgs Produktseite führt die electribe |
| Akkus | Ansmann maxE AA 2100 mAh, drei Packungen | Ni-MH, 2 Stück pro Packung |
| SD-Karte | Thomann SD Card 32 GB Class 10 | SDHC, 32 GB |
| Kopfhörer | Superlux HD-681 | 3,5 mm Stereo-Klinke |
| Tasche | UDG Creator Korg Electribe Hardcase | für die Korg Electribe, außen 393 x 243 x 55 mm |

Ohne Produkt: der Kartenleser (Thomann führt keinen passenden) und USB-C auf Klinke (die Produktseite nennt nur
Apple-Geräte).

## Bilder

`image` in `data/accessories.mjs` ist die Adresse des Produktbilds auf Thomanns Bildserver. Sie steht auf der Produktseite
im Feld zum Teilen (BB-Code, Klasse `js-social-share-bb`). Die Seite bindet das Bild von dort ein, im Repository und in den
Downloads liegt keins. Unter jedem Bild steht "Bild: Thomann".
Ein Bild haben das Sync-Kabel und der MIDI-Adapter. Bei den anderen Produkten ist die Adresse noch nicht geprüft, dort ist
`image` leer (`null`).

- Die Bilder laden erst, wenn die Zubehörseite offen ist. Thomann erhält dabei die IP-Adresse, das steht in der
  [Datenschutzerklärung](../../site/analytics-privacy.html).
- Der Abruf nennt keine Herkunftsseite (`referrerpolicy="no-referrer"`) und nimmt keine Cookies mit oder an
  (`crossorigin="anonymous"`).
- Ohne Internet, bei einem Ladefehler und bei Einträgen ohne Produkt steht das Symbol des Eintrags an der Stelle des Bilds.
  Die Karte bleibt gleich hoch.

## Partner-Links

Für Partner-Links: Partnerkonto anlegen, die App dort eintragen, die Bedingungen prüfen, die Adressen in `link` tauschen
und `PARTNER_LINKS` auf `true` setzen. Dann heißt jeder Knopf "Angebot ansehen (Werbung)" und oben steht der Hinweis. Die
Beschreibung steht vor dem Link, damit die Hilfe auch funktioniert, wenn ein Angebot verschwindet.

## Offen

- OTG-Kabel: ob die Electribe per USB am Handy läuft, ist am Gerät zu testen.
- Ob die Electribe an einer Powerbank läuft, und eine Lösung für unterwegs.
- BLE-MIDI-Adapter: keiner getestet.
- Ersatz-Drehknöpfe: Maß der Achse unbekannt.
- Partner-Links: zurückgestellt. Vorher braucht die Website ein Impressum, und Thomann muss sagen, ob die Links auch auf der
  Website und in der App erlaubt sind.

Stand: gebaut.
