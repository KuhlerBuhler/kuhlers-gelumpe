# Dokumentation

Deutsche Version | [English version](README.en.md)

Einstieg in alles unter `docs/`. Fang mit dem [Glossar](glossary.md) an, wenn dir ein Begriff neu ist: Jede Seite verlinkt die Begriffe, die sie benutzt, bei der ersten Verwendung. Nutzer starten mit der [README](../README.md) ([English](../README.en.md)).

Sprache: Die meisten Seiten sind auf Deutsch, das Deutsche ist die Referenz. Englische Fassungen gibt es für [plugins](plugins.en.md), [patcher](patcher.en.md), [original-zurueck](original-zurueck.en.md), [ki-werkzeuge](ki-werkzeuge.en.md), [sample-editor](sample-editor.en.md), [sample-catalog](sample-catalog.en.md), [jtag-debrick](jtag-debrick.en.md), die Hintergrundseiten [blackfin](hintergrund/blackfin.en.md), [blau-resampling](hintergrund/blau-resampling.en.md), [build-mode](hintergrund/build-mode.en.md), [huellkurve](hintergrund/huellkurve.en.md) und [oszillator-wellen](hintergrund/oszillator-wellen.en.md), diesen Index ([README.en.md](README.en.md)) und das [Glossar](glossary.en.md). Die Plugins-Seite gibt es außerdem auf [Französisch](plugins.fr.md).

Alles Gemessene gilt für den Korg Electribe 2 Sampler mit Firmware 2.02, mit und ohne Hacktribe, sofern eine Seite nichts anderes sagt. Fakten tragen einen Marker: **gemessen**, **offline** (Code oder ein Dump wurde gelesen), **hergeleitet**, **offen**. Der Code in `tools/` hat eigene kurze READMEs: [tools/emu/README.md](../tools/emu/README.md) und [tools/alsa-sysex.md](../tools/alsa-sysex.md). Woher die mitgelieferten Teile stammen, steht in [NOTICE](../NOTICE), die Regeln für Agents und Mitwirkende in [AGENTS.md](../AGENTS.md).

## Firmware und App benutzen

| Seite | Inhalt |
|---|---|
| [faq.md](faq.md) | Häufige Fragen, von "geht mein Gerät dabei kaputt" bis "Error, No File" |
| [tastenkombinationen.md](tastenkombinationen.md) | Tastenkombinationen der Firmware: SHIFT, Halten und Einschalten |
| [test-modus.md](test-modus.md) | Test-Modus (das Gerät sieht ausgeschaltet aus) und Bedienung des Geräts über USB |
| [plugins.md](plugins.md) | Plugins: das erste eigene Plugin, Rezepte und die Liste aller Seiten in [plugins/](plugins/): jeder Aufruf mit Beispiel, das BLECH-Menü, Karte, Editor, Teststand ([English](plugins.en.md), [Französisch, nur der Einstieg](plugins.fr.md)) |
| [effekt-katalog.md](effekt-katalog.md) | Die Effekte und Modulationen des Studio-Katalogs und was ein Effekt nicht kann |
| [sample-editor.md](sample-editor.md) | Der Sample-Editor: schneiden, Loops finden, auf Electribe, Karte oder in den Katalog speichern ([English](sample-editor.en.md)) |
| [sample-catalog.md](sample-catalog.md) | Der Katalog: Samples und Patterns pro Liveset sammeln, ändern und auf die Electribe schreiben ([English](sample-catalog.en.md)) |
| [ki-werkzeuge.md](ki-werkzeuge.md) | Stem Extractor und Sample Generator: Modelle, was der Rechner braucht, wo die Dateien liegen, Lizenzen ([English](ki-werkzeuge.en.md)) |
| [original-zurueck.md](original-zurueck.md) | Zurück zu Korgs Original-Firmware, rot und blau ([English](original-zurueck.en.md)) |
| [rettung.md](rettung.md) | Die Blechy-Seite: der dokumentierte Rückweg, wenn ein Gerät nicht startet |
| [jtag-debrick.md](jtag-debrick.md) | Eine Electribe über JTAG wiederbeleben, wenn sie nicht mehr startet ([English](jtag-debrick.en.md)) |
| [geraetetests/](geraetetests/README.md) | Schritt-für-Schritt-Anleitungen, um BLECHTRIBE und die Kartenfunktionen am eigenen Gerät zu testen |

## Wie es gebaut ist

| Seite | Inhalt |
|---|---|
| [development.md](development.md) | Bauen, Testen, die Desktop-App bauen, Release |
| [konto.md](konto.md) | Discord-Konto: Anmeldung, Rollen, Abmelden, Löschen und Server-Einrichtung |
| [analytics.md](analytics.md) | Freiwillige App-Analyse: Umfang, Konfiguration und Prüfung vor Aktivierung |
| [datenschutz.md](datenschutz.md) | Datenschutzerklärung für Website und App |
| [impressum-entwurf.md](impressum-entwurf.md) | Auszufüllende Anbieterkennzeichnung und noch benötigte Betreiberangaben |
| [architektur.md](architektur.md) | Türsteher, Sendeweg, Probelauf, Terminal, Fehlerkatalog, Design |
| [patcher.md](patcher.md) | Die Firmware patchen: Patch-Format, Haken, Regeln, Notschalter, Patch-Tabelle ([English](patcher.en.md)) |
| [emulator.md](emulator.md) | Der Emulator: Installation, Dienst, Karte und Flash, Start, Prüfläufe |
| [esx-emulator.md](esx-emulator.md) | Der Emulator für die ESX-1: Stand, SH-3-Kern, Assembler, Firmware und ihr Profil, Maschine, Installation, Start, Dienst und Seite, Editor und MIDI, Karte und NAND als Datei, Display, LEDs, Tests und Prüflauf, Grenzen |
| [esx-patcher.md](esx-patcher.md) | Patches für das OS der ESX-1: Patch-Format, Wortsumme und Ausgleichswort, Haken-Register, RAM der Patches, Notschalter, die Seite Patcher und ND VerUp |
| [geraetekarte.md](geraetekarte.md) | Die Gerätekarte: Format, Belege, Umrechnungen, Expertenmodus |
| [linter.md](linter.md) | Der Linter, sein Wissen über Effekte, das simulierte Gerät, offene Punkte |
| [speicherbereiche.md](speicherbereiche.md) | Gemessene Speicherbereiche, Schreibgrenzen, noch offene Bereiche |
| [firmware-sprache.md](firmware-sprache.md) | Gerätemenüs auf Deutsch: Sprachdateien, Kürzungsregel, Umlaute |
| [barrierefreiheit.md](barrierefreiheit.md) | Barrierefreiheit: was gegen WCAG 2.2 AA getestet ist und was offen ist |
| [entscheidungen.md](entscheidungen.md) | Entscheidungen, die feststehen |
| [fahrplan.md](fahrplan.md) | Fahrplan: was veröffentlicht ist, was 1.5 bringt, was danach kommt |

## Hintergrund

Tiefere Erklärungen dazu, wie die Firmware arbeitet. Die Seiten oben stützen sich darauf.

| Seite | Inhalt |
|---|---|
| [hintergrund/skript-laufzeit.md](hintergrund/skript-laufzeit.md) | Firmware-Tasks, Haken und Speicher als Grundlage der Plugin-Laufzeit |
| [hintergrund/plugin-technik.md](hintergrund/plugin-technik.md) | Technik der Plugins: Ereignisring, Display, Speicher, Dateiformate, Kosten, Prüfungen im Emulator |
| [hintergrund/blech-menue.md](hintergrund/blech-menue.md) | Technik des Menüs BLECH: Platz im EDIT-Ring, Einstellungsdatei, Farben und LEDs |
| [hintergrund/virtuelle-sd.md](hintergrund/virtuelle-sd.md) | Dateifunktionen der Firmware, FatFs, der Sample-Lader, die virtuelle Karte |
| [hintergrund/huellkurve.md](hintergrund/huellkurve.md) | ATTACK, DECAY/RELEASE und AMP EG: Aufbau, Zeiten, Release trennen |
| [hintergrund/oszillator-wellen.md](hintergrund/oszillator-wellen.md) | Die Wellen der Oszillatoren als Formeln: was OSC EDIT an jeder ändert |
| [hintergrund/sample-datei.md](hintergrund/sample-datei.md) | Das Format `e2sSample.all` und die Übertragung über USB mit einer Swap-Datei |
| [hintergrund/esx-datei.md](hintergrund/esx-datei.md) | Wie die Samples in einer `.esx`-Datei der ESX-1 und EMX-1 liegen |
| [hintergrund/startbild-editor.md](hintergrund/startbild-editor.md) | Das Startbild im Flash und sein Editor |
| [hintergrund/ladeanimation.md](hintergrund/ladeanimation.md) | Das Dateiformat der Ladeanimation und der GIF-Import |
| [hintergrund/blech-theme.md](hintergrund/blech-theme.md) | Eigene Schriften und Symbole für das Display |
| [hintergrund/dsp-erster-blick.md](hintergrund/dsp-erster-blick.md) | Der DSP: Programm, Effekt-Umschaltung, Filter |
| [hintergrund/panel-controller.md](hintergrund/panel-controller.md) | Der Mikrocontroller hinter Tasten, Reglern und LEDs |
| [hintergrund/sequencer-timing.md](hintergrund/sequencer-timing.md) | Sequencer-Auflösung, MIDI-Clock, Tempo |
| [hintergrund/patternwechsel.md](hintergrund/patternwechsel.md) | Einen Pattern-Wechsel bestätigen und die Lücke, die ein Wechsel hat |
| [hintergrund/sample-swap.md](hintergrund/sample-swap.md) | Sample Swap: Stimmen, DSP-Anfragen, Verdrängen, Warten, Prüfungen |
| [hintergrund/build-mode.md](hintergrund/build-mode.md) | Build Mode: einen Klang in Schichten bauen, Bedienung, Aufbau, das Ende einer Aufnahme |
| [hintergrund/boot-menue.md](hintergrund/boot-menue.md) | Boot-Menü: eine Firmware von der Karte nur im RAM starten |
| [hintergrund/sample-speicher.md](hintergrund/sample-speicher.md) | Sample-Speicher: oberes RAM, Import, PCM-Schreibwege und Schutz, Dateibesitz, Journal |
| [hintergrund/usb.md](hintergrund/usb.md) | USB: Deskriptor, Endpoints, Treiber, Engpass SysEx |
| [hintergrund/korg-sysex.md](hintergrund/korg-sysex.md) | Korgs eigene SysEx-Befehle, wohin ihre Daten gehen, kein Weg auf die Karte |
| [hintergrund/blackfin.md](hintergrund/blackfin.md) | Der Blackfin-DSP: Boot, Speicherzugriffe, DMA, RTOS, QEMU und Simulator |
| [hintergrund/effekte.md](hintergrund/effekte.md) | Effekte: Effektdatei, Pegel, Röhrenkurve, TAP Motion, Glide, Synth-Start |
| [hintergrund/firmware-extras.md](hintergrund/firmware-extras.md) | Hacktribe-Extras auf rot: Grooves, Skalen, Akkorde, Easter Egg |
| [hintergrund/blau.md](hintergrund/blau.md) | Die blaue Electribe: Kennung, Update, Effekt-Port, rot als blau |
| [hintergrund/blau-resampling.md](hintergrund/blau-resampling.md) | Resampling auf der blauen: Vorbild rot, DSP-Zyklen, maximale Länge |
| [hintergrund/display.md](hintergrund/display.md) | Display und LEDs: Kalibrierung, Helligkeit, Meter, Energiesparen, Gerätename |
| [hintergrund/patch-effizienz.md](hintergrund/patch-effizienz.md) | Patch-Effizienz: Plugin-Prüfung, Decoder, Arbeitsbereiche, SysEx-Puffer |

## Messungen und Ideen

| Seite | Inhalt |
|---|---|
| [messungen/README.md](messungen/README.md) | Alle Messungen nach Thema. Sie sind der Beleg für die Gerätekarte, darum ändern sich ihre Pfade nie |
| [ideen.md](ideen.md) | Ideen, die noch offen sind, mit ihren Detailseiten in [ideen/](ideen/) |
| [glossary.md](glossary.md) | Begriffe und Namen aus diesem Repo ([English](glossary.en.md)) |
