# Emulator

Für Sampler 2.02, mit dem untersuchten
[Hacktribe](glossary.md#hacktribe)-Build und mit Korgs Original (siehe
[Original-Firmware und Hacktribe](#original-firmware-und-hacktribe)); die
blaue Electribe 2 läuft ebenfalls ([Synth](#die-blaue-electribe-2-synth)). Code und Werkzeuge
liegen in `tools/emu/`, die Seite dazu in `site/app/`.

**Emuliert** heißt Ausführung von ARM-Code (die Electribe hat einen ARM-Prozessor und einen [DSP](glossary.md#dsp) für den Klang). **Modellannahme** heißt: im
Emulator gesetzter Zustand oder ersetztes Verhalten. Das ist kein Nachweis am
Gerät und keine zusätzliche Schreibfreigabe.

## Zweck und Grenzen

Ein ausdrücklich gewählter Blackfin-Prüfprototyp kann zusätzlich echte
DSP-Instruktionen ausführen und deren Speicher über den Host-Port lesen.
Mit ausdrücklich gesetztem SPORT-Prüftakt erreicht die rote Originalfirmware
ihre native Audioverarbeitung. Aufbau und Grenzen:
[Blackfin: SPORT0 und der native Audiotakt](messungen/2026-11-14-blackfin-sport0.md).
Ein eigener [HOSTDP-FIFO-Prüfpfad](messungen/2026-11-14-blackfin-host-fifo.md)
überträgt Daten über DMA1 und die originalen DSP-Interrupt-Handler.
Die ausdrücklich gewählte [gemeinsame Modellzeit mit GPIO-Kopplung](messungen/2026-11-14-blackfin-modellzeit.md)
verbindet diesen Pfad mit dem ARM-Verkehr. Ohne ausdrückliche Wahl läuft die Kompatibilitätsauswahl.

Der Emulator ist ein eigenständiges Python-Programm. Er führt die Firmware der
Electribe, also eine eigene `SYSTEM.VSB` (die [VSB](glossary.md#vsb)), mit Unicorn aus und bildet dazu
Display, Panel, MIDI, Flash und SD-Karte nach. Damit lässt sich:

- die Firmware in Gerätezeit starten und das Display live in der Seite sehen,
- die Electribe in der Seite bedienen,
- der Editor mit der laufenden Firmware verbinden wie mit einem echten Gerät,
- eine gepatchte VSB vor dem Export auf ihren Startweg prüfen (`check.py`),
- ohne Hardware testen.

Was er nicht ist:

- **Kein Klang.** Die Firmware läuft ohne Audio. Am Audio-Eingang steckt
  nichts, der Emulator meldet dort 0. Der DSP ist nicht nachgebildet: Der
  Host-Port wird als Briefkasten bedient, nicht modellierte DSP-Wörter lesen
  sich als 0, damit die CPU nicht wartet. Wie das im Einzelnen aussieht, steht
  in [Firmware im Emulator booten](messungen/2026-10-08-emulator-boot.md).
- **Keine Garantie für ARM und DSP am Gerät.** Ein sauberer Lauf im Emulator
  sagt nicht, dass sich Gerät und DSP genauso verhalten. Die Gerätezeit ist
  geschätzt (5 ns je Instruktion). Größenprüfung allein identifiziert keine
  Firmwareversion; abweichende Funktionsergebnisse, Speicherfehler und
  ausbleibende Rückkehr führen zum Fehler. Das ist keine Freigabe für
  Gerätezugriffe.
- **Nicht nachgebildet:** an der SD-Karte Karten über 1 GiB und exFAT (CRC,
  Schreibschutz, Fehlerfälle und SDSC siehe Virtuelle SD-Karte); an USB nur EP0, EP1 und
  das Senden auf EP2 (USB AUDIO), wie die Firmware sie nutzt (siehe "USB" unten);
  der Batteriestand in der Seite (das Symbol zeigt dort immer das Netzteil). Der Dienst steckt
  immer am Netzteil (Panel-Nachricht 7); nur beim Ausschalten meldet er Batterie, weil die
  Firmware am Netzteil nicht ausgeht. Ein Fall kann beides selbst setzen (`Machine.battery()`,
  `Machine.power_source()`).
- **Keine ESX-1.** Die [ESX-1](glossary.md#esx-1) hat einen eigenen Emulator mit eigenem Kern:
  [ESX-1-Emulator](esx-emulator.md).
- Keine eingebauten Firmwaredaten und keine Hardwareverbindung. Der Emulator
  braucht keine Node-Laufzeit, nur Python. Was einige Fälle aus dem
  JavaScript des Repositorys brauchen (übersetzte Plugins, Feldlisten,
  Presets), steht vorberechnet in `data/emu/node-results.json` und geht mit
  in die App. Nach einer Änderung an Compiler, Vertrag, Presets oder Karte,
  und für jedes neue Test-Plugin in einem Fall, die Datei neu schreiben: `tools/emu/.venv/bin/python
  tools/emu/node_results.py`. `test/node-results.test.mjs` schlägt fehl,
  solange sie veraltet ist, und die Verify-Jobs auch.
- Unicorn merkt sich übersetzte Code-Blöcke. Ein Code-Hook, der für schon
  gelaufenen Code nachträglich gesetzt wird, greift erst nach
  `uc.ctl_remove_cache(start, end)` für diesen Bereich (gemessen).

Die Messungen tragen die Marker **gemessen** (am Gerät), **hergeleitet**,
**offen**, **offline** (im Emulator am Originalcode beobachtet) und
**Modellannahme**. Die Tabellen der Messung zum Boot sagen je Teil, was davon
nachgebildet und was nur angenommen ist.

## Installation

Benötigt wird Python 3.10 oder neuer und die offizielle Python-Bindung
`unicorn==2.1.4`. Daneben wird nur die Standardbibliothek verwendet. Die
Version steht fest in `tools/emu/requirements.txt` und wird zur Laufzeit
geprüft.

Vom Repository-Verzeichnis aus, einmalig:

```sh
npm run setup:emu   # legt tools/emu/.venv an, mit unicorn==2.1.4
```

Von Hand ist es dasselbe:

```sh
python3 -m venv tools/emu/.venv
tools/emu/.venv/bin/python -m pip install -r tools/emu/requirements.txt
```

Android (Termux): vorher `cmake`, `clang` und `make` installieren, siehe
[Entwicklung](development.md#auf-android-termux).

Windows: `py -3 -m venv tools/emu/.venv`, anschließend
`tools/emu/.venv/Scripts/python.exe -m pip install -r tools/emu/requirements.txt`.
In PowerShell `$env:E2_VSB = 'C:\pfad\SYSTEM.VSB'` setzen; das bestehende
npm-Skript verwendet POSIX-Umgebungszuweisungen und benötigt dort eine
entsprechende Shell. Alternativ direkt:
`$env:E2_LOCAL_REQUIRED = '1'; node --test 'test/*.test.mjs'`.

Ein vorhandenes Python mit Unicorn lässt sich über `E2_EMU_PYTHON` wählen.
Ohne lokale venv fällt die Testanbindung auf `python3` zurück; eine fehlende
oder falsche Unicorn-Version lässt einen aktivierten Test scheitern. Fehlt
Unicorn, sagt der Dienst das beim Start und die Seite beim Starten der
Firmware.

## Start

```sh
npm start           # Seite und Emulator zusammen; Strg+C beendet beides
```

Mit `npm start` findet die Seite den Emulator von selbst: einfach
`http://127.0.0.1:8737/` öffnen, der Bereich "Emulator" ist dann verbunden
und vorne. Der Seitenserver gibt Port und Schlüssel dafür unter `/emu.json`
aus, nur an Anfragen für seinen eigenen Host. Andere Ports:
`PORT=9000 EMU_PORT=9001 npm start`.

Ohne `/emu.json` (statischer Host wie GitHub Pages, dort 404) zeigt der Bereich "Emulator" statt der Gerätezeichnung einen
Satz und den Link zum App-Download (`releases/latest`), und der Umschalter zwischen Electribe 2 und ESX-1 fehlt. Das gilt nur ohne Desktop-App, ohne Android-App und ohne
`#emu=`-Link; `npm start` und docker-compose antworten immer auf `/emu.json` und behalten die Zeichnung, auch ohne
laufenden Emulator. Hängt ein echtes Gerät am Kabel, bleibt die Zeichnung ("Echtes Gerät"); ihre Bedienelemente gehen dann
an das Gerät ([Fernbedienung](test-modus.md#fernbedienung)). Code: `served()` in
`site/app/emulator.mjs`, Tests in `test/e2e/nav.e2e.mjs`. Ein e2e-Test, der `/emu.json` auf 404 lenkt, muss den
404-Fehler des Browsers in der Konsole ausnehmen und auf die Antwort von `/emu.json` warten.

Einzeln geht es mit `npm run serve` (Seite unter `http://127.0.0.1:8737/`)
und `npm run emu` (Emulator-Dienst).

`npm start` startet daneben den Dienst der [ESX-1](esx-emulator.md#start) auf 8741 (`ESX_EMU_PORT`). Der Umschalter
über der Zeichnung wechselt zwischen Electribe 2 (zuerst) und ESX-1, und ihre drei Dateien gehen auf dasselbe Display.

### Der Dienst

`npm run emu` startet `tools/emu/server.py` mit `E2_EMU_PYTHON`, sonst der
venv in `tools/emu/.venv`, sonst `python3`. Der Dienst hört nur auf
`127.0.0.1:8740` (andere Adresse, etwa im Container: `--host` oder `GELUMPE_HOST`) und gibt einen Link wie
`http://127.0.0.1:8737/#emu=8740:<Schlüssel>` aus. Der Link öffnet den
Bereich "Emulator" verbunden; der Schlüssel bleibt nur in diesem Tab. Dort die
VSB wählen und die Electribe einschalten: Die Firmware läuft in Gerätezeit,
nie schneller als das Gerät, und das Display erscheint live. Der Start sieht aus wie am roten Gerät (am 23.12.
beobachtet, geschätzt): rund 2 s leuchtet das Display weiß und leer (`BOOTLOADER_S` in `server.py`), dann steht 1 bis 2 s
das Startbild, dann kommt die Ladeanimation. In der weißen Zeit rechnet der Dienst die ersten 0,6 s Gerätezeit voraus
(`START_S`), auf einem ausgelasteten Rechner dauert sie länger. Das Startbild hält er 1,2 s fest
(`START_IMAGE_HOLD_S`), weil die Firmware im Emulator schon nach 0,3 s weiter ist; worauf sie am Gerät wartet, ist offen. Andere Seite oder
anderer Port: `npm run emu -- --page http://127.0.0.1:9000 --port 9001`.

Der Dienst nimmt nur Anfragen mit dem Schlüssel und von der Editor-Seite an,
denn jede Webseite im Browser kann `127.0.0.1` erreichen. Diese Prüfung, die
Antworten, der Ereignisstrom und der Weg nach draußen stehen in
`tools/emu/http_service.py`, den der [Dienst der ESX-1](esx-emulator.md#der-dienst)
mitbenutzt. Die Tests des Dienstes der Electribe 2 laufen ohne Firmware und ohne
Unicorn (`tools/emu/test_server.py`, auch in `npm test`).

Der Dienst endet mit dem Prozess, der ihn gestartet hat, auch wenn der hart beendet
wird: `--parent-pid <pid>` (mehrfach möglich) wird einmal pro Sekunde geprüft, danach
läuft der normale Weg über SIGTERM, der Karte und Flash speichert. `npm run emu`,
`npm start`, die App und die Tests geben ihre eigene pid mit. Hängt der Weg nach
draußen länger als 10 Sekunden, beendet sich der Dienst hart. `--ephemeral` (nur für
Tests) löscht am Ende Karten- und Flash-Ordner, verlangt `--sd-dir` unterhalb des
temporären Ordners und legt den Flash dann nach `<sd-dir>/flash`.

### Dateien des Dienstes

| Pfad | Inhalt | Anderer Ort |
|---|---|---|
| `~/.gelumpe/flash/flash.bin` | Flash der emulierten Electribe, 16 MiB | `GELUMPE_FLASH_DIR` oder `--flash-dir` |
| `~/.gelumpe/sd/card/` | Ordner der virtuellen SD-Karte | `GELUMPE_SD_DIR` oder `--sd-dir /pfad` (die Karte ist dann `<pfad>/card/`) |
| `~/.cache/gelumpe` | Snapshots und gemerkte Prüfergebnisse | `GELUMPE_CACHE_DIR` |

Alle drei enthalten Nutzerdaten oder Firmware-RAM und gehören nie ins
Repository.

### Bedienung

Unter dem Display liegt die Electribe zum Bedienen: Tasten, Pads und
Ein/Aus mit Maus oder Enter/Leertaste halten, Regler und Drehgeber mit
Mausrad, Ziehen oder Pfeiltasten, das Touchpad mit Ziehen oder Leertaste
plus Pfeiltasten. Jede Eingabe geht als Panel-Nachricht an `POST /input`,
die LEDs kommen über den Ereignisstrom zurück. Welche Nummer zu welchem
Bedienelement gehört, steht in `data/panel.mjs`, gemessen in
[Bedienfeld](messungen/2026-10-08-panel-bedienung.md). Ein/Aus schaltet die
Electribe aus wie am Gerät; ein weiterer Druck startet sie neu.

"Emulator zurücksetzen" im Zahnrad-Menü löscht nach einer Rückfrage den Flash der gewählten Electribe (`POST /reset`):
Patterns und Global-Einstellungen sind weg, die SD-Karte bleibt. Die alte Flash-Datei bleibt als Sicherung liegen.

### Editor und MIDI

Läuft die Firmware, verbindet "Mit Emulator verbinden" im Bereich "Gerät"
den Editor mit ihr wie mit einer echten Electribe: Gerätesuche, RAM lesen
und schreiben, [Türsteher](glossary.md#tuersteher) und Rücklesen laufen über die emulierte DIN-MIDI
(`POST /midi`, Antworten als Ereignis `midi`). Das braucht kein Web MIDI.
Gemessen in [DIN-MIDI und SysEx](messungen/2026-10-09-din-sysex.md).

MIDI (auch [SysEx](glossary.md#sysex)), das ankommt, bevor die Firmware den Hauptbildschirm gezeigt hat, wird
verworfen, nicht aufgehoben: am Gerät kann vor dem Start niemand etwas senden,
und die Firmware bricht darauf mit der Assertion in `MidiHandler.cpp` Zeile 85
ab (gemessen: SysEx bei 40 ms Gerätezeit; der Hauptbildschirm kommt bei rund
0,35 s). "Gestartet" ist `Machine.booted`: Bildschirmnummer 1, alle 100 ms
Gerätezeit und am Ende jedes `run_until` gelesen. Der Dienst meldet es im
Status als `booted`; `POST /midi` antwortet davor mit 200 und dem Status
(`booted: false`), und die Seite sendet erst bei `booted`. Der Bericht von
`machine.py` nennt `booted_ms` und `midi_dropped`.

Läuft die Firmware, liest die Seite einmal pro Sekunde, welcher Bildschirm, welche
Menüseite und welcher Part gerade offen sind, und gibt das als Text für
Screenreader aus (`site/app/follow.mjs`). Steht das Menü Pattern auf MFX TYPE oder ist das Fenster
IFX TYPE offen, öffnet der Schalter "Folgt dem Gerät" im Bereich "Presets"
diesen Effekt dort. Woher die Seite das
weiß: [Menüzustand](messungen/2026-10-09-menuezustand.md).

### USB

`Machine.usb_connect()` steckt das USB-Kabel an einen Rechner: der meldet das Gerät an, sobald die Firmware SOFTCONN
setzt, danach nehmen `usb_midi()` und `usb_midi_out()` MIDI und SysEx über USB wie `midi()` und `midi_out()` über DIN.
Der Treiber der Firmware läuft dabei selbst, Paket für Paket ([USB](hintergrund/usb.md), "Im Emulator"). Ohne
`usb_connect()` läuft eine Maschine wie zuvor. `tools/emu/usb_link.py` gibt Werkzeugen wie `tools/device/usbfile.py`
ihre Ports über USB oder DIN, gewartet wird in Gerätezeit.

Für Tests ohne Seite nimmt `machine.py` Panel-Nachrichten und SysEx mit
Gerätezeit: `--send 0009010000@3 --send 0009000000@3.15` drückt MENU nach
3 s, `--midi f042500000f7@3` schickt die Gerätesuche; die Antworten stehen
im Bericht unter `midi_out`.

## Virtuelle SD-Karte

Der Kartenschacht der Electribe ist nachgebildet: ein SD-Controller (MMC0,
`sdcard.py`) und eine SDHC-Karte, deren Medium eine Abbilddatei ist. Die
Firmware erkennt sie (Kartensymbol), mountet sie, liest und schreibt Dateien.
[DATA UTILITY](glossary.md#data-utility) funktioniert damit: IMPORT SAMPLE liest eine WAV von der Karte,
EXPORT SAMPLE schreibt `KORG/hacktribe/Sample/<Slot>_<Name>.wav`, EXPORT ALL
SAMPLE die `e2sSample.all` in denselben Ordner, EXPORT ALL PATTERN die Datei
`KORG/hacktribe/electribe_sampler_allpattern.e2sallpat`. Beim Start lädt die
Firmware nur die `e2sSample.all`, keine einzelnen WAVs. Gemessen in
[virtuelle SD-Karte](hintergrund/virtuelle-sd.md).

Mit BLECH ([BLECHTRIBE](glossary.md#blechtribe), die Firmware-Erweiterung) öffnet MENU die Seite Pattern (1/34); DATA UTILITY (31/34) liegt vier Seiten links davon, dahinter Event, BLECH
und Blechys Seite. Korgs ungepatchte Firmware braucht zwei. Tests, die den Weg fest drücken, brechen, sobald eine Menüseite
dazukommt (`toDataUtility` in `test/emulator-card.test.mjs`).

**Die Karte ist ein Ordner.** `~/.gelumpe/sd/card/`, nie im Repository, denn
die Karte kann Korg-Samples enthalten. Anderer Ort: `GELUMPE_SD_DIR` oder
`npm run emu -- --sd-dir /pfad` (die Karte ist dann `<pfad>/card/`). Der Ordner
ist frisch leer, aber im Aufbau, den die Firmware erwartet: `KORG/<Ordner>/Sample`
und `KORG/<Ordner>/System`. Den Ordnernamen bestimmt die geladene Firmware: es
ist das Pfadliteral `KORG/.../`, das direkt vor `e2sSample.all` in der VSB steht
(`hacktribe`, nach dem Umbenennen `blechtribe`; `card_folder()` in
`cardstore.py`). Ein leeres Gerüst für eine andere Firmware wird wieder
entfernt, ein Ordner mit Dateien bleibt. `GET /sd` nennt ihn als `korg`. Die
Samples, die beim Start geladen werden, liegen in
`KORG/<Ordner>/Sample/e2sSample.all`.

**Einlegen.** `POST /sd/insert` kopiert den Ordner in ein FAT32-Abbild im
Speicher (1 GiB, so groß, dass CARD FORMAT der Firmware die Karte annimmt) und
schützt den Ordner vor Schreiben (Dateien 0444, Ordner 0555), solange die Karte
drin ist. Speicher belegen nur die Teile des Abbilds, in denen etwas steht: Mit einer kleinen Karte wächst der Dienst um etwa 1 MB
(gemessen am 25.12.2026 auf dem Mac). Das Abbild ist das Medium der Firmware. Was sie darauf ändert, wird
eine Sekunde nach dem letzten Schreiben (spätestens nach einer Minute
Dauerschreiben), beim Anhalten und beim Ziehen in den Ordner übernommen: neue
und geänderte Dateien werden geschrieben, Dateien, die die Firmware gelöscht hat,
verschwinden. Welche Dateien geändert sind, sagen Größe, Datum und die Sektoren, die die Firmware beschrieben hat. Gelöscht wird nur, was beim Einlegen auf der Karte war; versteckte
Dateien, Verknüpfungen und Dateien über 4 GiB werden nicht kopiert und bleiben
unberührt. Unzulässige Zeichen im Namen werden auf der Karte zu `_`, der Ordner
behält den Namen. Passt der Ordner nicht in 1 GiB, wird das Einlegen abgelehnt.
`POST /sd/eject` übernimmt den letzten Stand und gibt den Ordner wieder frei.

**Formatieren** geschieht an der Firmware (DATA UTILITY, CARD FORMAT), nicht in
der Seite. Sie legt FAT16 an; der Dienst liest das (`Fat16Volume` in `fat32.py`,
nur lesen) und leert den Ordner entsprechend. Meldet er, dass er das Abbild
nicht lesen kann, steht der Grund in `GET /sd` unter `error`, und der Ordner
bleibt, wie er war.

**Beim Dienststart ist keine Karte eingelegt.** Ein Dienst, der mit
eingelegter Karte gestorben ist, hinterlässt den Ordner schreibgeschützt; der
nächste Start gibt ihn wieder frei. Was zwischen dem letzten Übernehmen und dem
Absturz geschrieben wurde, ist verloren. Ein zweiter Dienst auf demselben
Ordner wird abgelehnt.

**Einlegen und Ziehen im Betrieb** geht wie am Gerät. Die Firmware liest den
Karten-Eingang (GPIO 4.1, aktiv low) im Polling und bemerkt den Wechsel selbst:
das Kartensymbol links vom Batteriesymbol erscheint und verschwindet, DATA UTILITY
listet die Karte (gemessen, `test/emulator-card.test.mjs`). Der Dienst schaltet den
Eingang und den Controller zwischen zwei Schritten der Maschine um. Beim Ziehen
wird übernommen, was die Firmware bis dahin geschrieben hat; ein halb
geschriebener Stand bleibt so halb, wie er war, wie bei einer gezogenen Karte.

**Öffnen.** `POST /sd/open` zeigt den Ordner im Dateimanager des Rechners
(`open`, `xdg-open`, `explorer`). Das geht nur im Dienst, den die Seite im
Browser nicht ersetzen kann. Dort sieht, ändert und löscht man Dateien; bei
eingelegter Karte geht das nicht, weil der Ordner schreibgeschützt ist (das
hält ein Dateimanager ein, ein Root-Zugriff nicht).

**Dateien in der App.** Die Seite SD-Karte zeigt die Karte vom Emulator als "Im Emulator" neben der Karte in der Electribe und denen
im Rechner oder im Handy, solange der Dienst der Electribe 2 läuft (`site/app/emulator-card.mjs`). Bei mehreren Karten steht jede als
Ordner auf der Seite; eine einzige öffnet sich von selbst. Jeder Pfad geht durch dieselbe
Prüfung (`_place` in `cardstore.py`): nur Ordner und Dateien der Karte, keine Verknüpfung, kein versteckter Name. Eine eingelegte Karte
zieht der Dienst für die Änderung und legt sie wieder ein. Sie bleibt 1 s Gerätezeit draußen: Bis etwa 0,3 s liest die Firmware
danach nur die Hälfte der Sektoren eines frischen Einlegens, ab etwa 0,6 s alle (gemessen am 25.12.2026 mit Hacktribe). Schreibt die
Firmware gerade, antwortet der Dienst mit 409, und nichts ändert sich.

Die eigenen Samples kommen als `e2sSample.all` in den Ordner `KORG/blechtribe/Sample` dieser Karte, über "Hochladen" auf derselben
Seite. Die Firmware lädt sie beim nächsten Einschalten im Emulator.

**Die eigene Karte im Emulator.** Steckt beim Einlegen eine SD-Karte im Rechner oder im Handy, fragt die Seite, welche in den Emulator
kommt (`site/app/card-copy.mjs`). Von der eigenen kopiert sie den Ordner KORG nach `~/.gelumpe/sd/copy/`; `card/` daneben bleibt, wie er
ist. Vorher rechnet sie nach, ob er in 1 GiB passt und keine Datei größer als 256 MiB ist. Solange `copy/` da ist, ist das die Karte vom
Emulator, auch nach einem Neustart. Eine halb fertige Kopie (`copy.part/`) verwirft der nächste Dienst. `copy.json` hält fest, von welcher Karte
die Kopie ist, was dort lag und welchen Inhalt jede Datei hatte.

Auf die eigene Karte schreibt der Emulator nie. Nach dem Ziehen vergleicht `GET /sd/copy` die Kopie mit ihrem Anfang. Ist alles gleich, fällt
sie weg. Sonst zeigt die Seite, was ersetzt wird, dazukommt und gelöscht wird, und schreibt nur das auf die Karte, über dieselben Befehle
wie die Seite SD-Karte. Liegt dort nicht mehr dasselbe wie beim Kopieren, steht das in der Frage; ist die Karte weg, lässt sich nur noch einmal suchen
oder verwerfen. Ändert der Dateimanager die Kopie, während die Frage offen ist, kommt die Frage noch einmal. Wer sie schließt oder das Speichern abbricht, behält die Kopie, und das nächste Einlegen nimmt sie wieder.

Routen, alle mit Schlüssel und Herkunft wie die übrigen:

| Route | Wirkung |
|---|---|
| `GET /sd` | Ordner, `korg`, eingelegt, läuft sie, schreibt die Firmware gerade, letzter Übernahmefehler, `size` und `cluster` des Abbilds, `copy` (von welcher Karte die Kopie ist, sonst `null`) |
| `POST /sd/insert`, `POST /sd/eject` | Karte einlegen, ziehen |
| `POST /sd/open` | Ordner im Dateimanager zeigen |
| `POST /sd/system` | Körper: eine VSB. Legt sie als `KORG/<korg>/System/SYSTEM.VSB` in den Ordner und die Karte ein (eine eingelegte wird dafür kurz gezogen); so testet die Seite ein Update |
| `GET /sd/files?path=` | was in einem Ordner liegt, dazu freier und ganzer Platz |
| `GET /sd/file?path=`, `POST /sd/file?path=` | Datei lesen, Datei schreiben (Körper: ihr Inhalt; über eine vorhandene nur mit `replace=1`) |
| `POST /sd/folder?path=`, `POST /sd/rename?path=&name=`, `POST /sd/delete?path=` | Ordner anlegen, umbenennen, Datei oder leeren Ordner löschen |
| `POST /sd/copy/begin`, `POST /sd/copy/folder?path=`, `POST /sd/copy/file?path=`, `POST /sd/copy/use` | eine Kopie beginnen, füllen und zur Karte machen (Körper von `use`: `root`, `volume`, `files` der eigenen Karte) |
| `GET /sd/copy`, `POST /sd/copy/drop` | was sich in der Kopie geändert hat, Kopie verwerfen |

Der Ereignisstrom meldet `sd` (gelesene und geschriebene Sektoren, schreibt die
Firmware gerade) und in `status` die eingelegte Karte. Die Seite dazu ist
`site/app/sdcard.mjs`: `sdcardPanel(root, emulator)`, ein Schalter "Karte
einlegen" und eine kurze Statuszeile. Die Dateien der Karte stehen auf der Seite SD-Karte. Die Karte der ESX-1 hat die Routen für Dateien
und Kopie nicht, für sie gibt es stattdessen den Knopf "SmartMedia-Karte öffnen".

Tempo: 64 Byte je Interrupt, rund 0,8 ms Gerätezeit je Sektor (etwa 640 KB/s,
**geschätzt**); eine große `e2sSample.all` verlängert den Start entsprechend.
Karten über 1 GiB und exFAT sind nicht nachgebildet. Was an Fehlerfällen
nachgebildet ist, steht im nächsten Abschnitt.

### Fehlerfälle der Karte

Die Karte verhält sich wie eine echte, auch im Fehlerfall, damit sich das ohne
Gerät testen lässt. Gewählt wird es beim Einlegen (`POST /sd/insert`, Körper
JSON) oder an der eingelegten Karte (`POST /sd/card`, ersetzt `faults` und
schaltet `writeProtect`, die Art bleibt); `GET /sd` nennt unter `card`, was
gilt und wie oft ein Fehler getroffen hat. In Python: `SDCard(medium, kind=...,
write_protect=..., never_ready=...)` und `card.fail(art, cmds=, lbas=, skip=,
count=)`, `card.heal()`.

| Option | Wirkung |
|---|---|
| `kind: "sdsc"` | alte Karte: keine Antwort auf CMD8, kein High-Capacity-Bit, CSD 1.0, Byteadressen |
| `writeProtect` | Schreibschutzschalter, die Firmware liest ihn an GPIO 4.0 (hoch = geschützt) |
| `neverReady` | das Hochfahren der Karte endet nie (ACMD41 bleibt busy) |
| Fehler `no_response` | der Befehl bekommt keine Antwort |
| `response_crc` | die Antwort kommt mit falscher CRC7 |
| `read_timeout`, `read_error` | Antwort ja, Daten kommen nie (`read_error` meldet im nächsten R1 ECC_FAILED) |
| `read_crc` | der Block kommt beschädigt, mit nicht passender CRC16 |
| `write_crc`, `write_error` | die Karte lehnt den Block ab und speichert ihn nicht |

`cmds` (Befehlsnummern) und `lbas` (Blöcke, als Liste oder `{"from","to"}`)
grenzen einen Fehler ein, `skip` lässt die ersten Treffer durch, `count` begrenzt
die Zahl der Treffer. CRC7 für Antworten und CRC16 für jeden Datenblock werden
von der Karte gebildet und vom Controller geprüft; ein Fehler dreht ein Bit auf
dem Weg.

**Was die Firmware tut** (Emulator, Hacktribe, Korgs rot und BLECH darauf;
`tools/emu/card_error_cases.py`, `test/emulator-card-errors.test.mjs`):

| Fall | Firmware | Status |
|---|---|---|
| Lesen der Sampledatei bleibt ohne Antwort oder die Daten kommen nie, nach dem Einhängen | Kasten "Card Error" (Code 4), nach 8 bis 17 s; BLECH macht keine Ordner, schreibt nichts | gemessen |
| Karte gesperrt, Start | kein Schreibbefehl, keine Ordner, das Gerät läuft normal | gemessen |
| Karte gesperrt, EXPORT ALL PATTERN | Kasten "Card Write Protected" (Code 3) sofort, nichts geschrieben; mit Schalter aus schreibt derselbe Export | gemessen |
| SDSC-Karte | hängt ein, liest und schreibt wie die SDHC (Byteadressen aus dem OCR abgeleitet), BLECH macht seine Ordner | gemessen |
| Lesen mit falscher CRC | kein Kartenfehler: die Treiberfunktionen werten die CRC-Bits nie aus (`CRCRD`, `CRCWR`, `TOUTRD`), die Firmware arbeitet mit den beschädigten Bytes; bei der Sampledatei kommt später ihr eigener Fehler (Stock "Format Error", BLECH "bad WAV file") | gemessen, Treiber offline gelesen |
| Schreiben mit falscher CRC oder abgelehnt | nichts im Treiber merkt es, FatFs findet die fehlenden Daten später: "Card Error" | gemessen |
| Schreiben ohne Antwort | "Card Error" nach etwa 15 s | gemessen |
| Zwei Tasks zugleich im Kartentreiber (der UI-Task liest 256 Blöcke, ein zweiter Task liest Block 1 oder ruft die Karteninit) | ohne Sperre hält der `SDCardDriverTask` mit der Assertion `SDCardDriver.cpp` Zeile 465 an (Zeile 205 am Gerät, blau); mit der Sperre (`tools/patch/script_card_lock.s`) wartet der zweite, bis die erste Anfrage durch ist, beide lesen die richtigen Blöcke; auf allen drei Firmwares | gemessen |

Nur die Laufwerksfunktion der Firmware wertet das Schreibschutz-Pin aus
(`disk_status` `0xC003FEB8` setzt STA_PROTECT, `chk_mounted` macht daraus
FR_WRITE_PROTECTED; **offline gelesen**).

**Modellannahmen** (nicht am Gerät gemessen):

- Die Fehler-Bits stehen so im Controller: `TOUTRD`, `CRCRD` (am Ende des
  Blocks, die Daten kommen trotzdem an), `CRCWR` (bei jedem Status-Token außer
  "ok") und `CRCRS` (statt `RSPDNE`). Ob die echte Karte oder der AM1802 das so
  meldet, ist offen. Die Firmware wertet `CRCRD` und `CRCWR` ohnehin nicht aus.
- Zeitüberschreitungen melden sich sofort, nicht erst nach `MMCTOD`.
- Die CRC16 ist eine über die 512 Byte; ein 4-Bit-Bus hat eine je Datenleitung.
- Eine SDSC-Adresse, die kein ganzer Block ist, gibt ADDRESS_ERROR und keine Daten.
- Ohne Antwort auf einen Lesebefehl **beim Einhängen** bleibt die Firmware im
  Treiber stehen (Startbild). Das ist am Gerät nicht gemessen.

**Karte, die sich nicht einhängen lässt** (ohne Dateisystem, oder sie antwortet auf
nichts): Mit BLECH kommt der Start im Emulator bis zum Hauptbildschirm, wie mit
gehaltenem EXIT, und schreibt nichts auf die Karte (`case_dead_card` in
`card_error_cases.py`).

Tests: `test_fat32.py` (FAT32-Schreiber und -Leser, mit `fsck_msdos` auf macOS),
`test_sdcard.py` (Controller über die Register, die Fehlerfälle), `test_cardstore.py`
(Einlegen, Schutz, Übernahme in den Ordner, FAT16, Ordnername) und der Teil
`CardServiceTest` in `test_server.py` laufen ohne Firmware in `npm test`.
`test/emulator-card.test.mjs` fährt die ganze Strecke mit der Firmware
(`npm run test:emu`): WAV in den Kartenordner, IMPORT SAMPLE, die Exporte im
Ordner, Ziehen, Neustart des Dienstes.
`test/emulator-sample-full.test.mjs` füllt die Nutzerplätze 501 bis 999 bis an die Grenze des
Samplespeichers (`tools/emu/sampleset.py` baut die `e2sSample.all` aus einer Formel) und prüft, dass die
Firmware nichts in das RAM von BLECHTRIBE schreibt ([Messung](messungen/2026-10-14-sample-speicher-voll.md)).
`test/emulator-sample-meta.test.mjs` liest die drei Sample-Tabellen der Firmware an den Adressen der
Gerätekarte und schreibt an einem unbenutzten Platz Name und Tune über Plan und Türsteher: gelesen,
zurückgelesen, zurückgenommen, kein anderes Byte der Einträge verändert
([Messung](messungen/2026-10-07-sample-metadaten-ram.md)). Ohne Karte trägt ein unbenutzter Platz den Namen
`SampleNNN` und 48000 Hz.

## Flash als Datei

Der Flash der emulierten Electribe ist eine Datei, die den Dienst überlebt, wie der
Chip im Gerät: `~/.gelumpe/flash/flash.bin` (16 MiB, neben dem Kartenordner; anderer
Ort: `GELUMPE_FLASH_DIR` oder `--flash-dir`). Sie enthält Nutzerdaten und gehört nie ins
Repository. Der Emulator bootet immer aus ihr, und jede Änderung der Firmware am Flash
(IMPORT ALL PATTERN, Pattern-WRITE, Globals) wird eine Sekunde später und beim Ausschalten
zurückgeschrieben (temporäre Datei, `fsync`, umbenannt). Ohne Datei startet ein gelöschter
Flash mit der Nutzerdaten-Kennung (`machine.blank_flash`), den die Firmware selbst
einrichtet: leere Patterns, Globals aus ihrer Vorgabe. Samples stehen nicht darin, sie
kommen aus der `e2sSample.all` der Karte. Bei `0x800000` trägt er eine kleine Werksbank
von uns (`tools/emu/factorybank.py`: der Aufbau der echten mit 411 Einträgen, Namen und
Zahlen aus Formeln, kein Audio, keine Korg-Daten), ohne die alle Werksplätze auf denselben
Eintrag zeigten und ein zweites Sample für einen Werksplatz als "Unknown Error." abgelehnt
wurde ([Messung](messungen/2026-10-15-sample-fehler.md)). Die Seite bietet keinen Flash-Import;
`POST /flash` ersetzt den Inhalt der Datei (Tests, Werkzeuge). Eine Datei falscher Größe
wird nicht angefasst, der Start meldet das. `Einstellungen -> Emulator zurücksetzen` (`POST /reset`) legt die Datei des
gezeigten Geräts als `flash.backup.bin` daneben, bei der blauen `flash-synth.backup.bin`, bei der ESX-1
`esx.backup.nand`; der nächste Start beginnt mit einem gelöschten Flash. Eine ältere Sicherung wird dabei ersetzt, die
Karte bleibt. Zurück geht es, wenn man die Sicherung bei geschlossener App wieder umbenennt. Test: `test/emulator-flash.test.mjs`
(`npm run test:emu`) importiert eine selbstgebaute Sicherung, startet den Dienst neu und
findet das Pattern im neuen Export.
Der Test wartet, bis alle 250 Patterns im Flash ab `0x240000` der Sicherung gleichen: eine gleich bleibende Dateigröße sagt nichts (die Datei hat immer 16 MiB).

Löschen und Seitenschreiben halten den Chip beschäftigt (Statusbit WIP), solange nimmt er nur das Lesen des Status an.
Die Zeiten (`FLASH_BUSY_NS` in `tools/emu/machine.py`: 45 ms je 4 KiB, 150 ms je 32 KiB, 200 ms je 64 KiB, 0,7 ms je
Seite) sind typische Datenblattwerte, nicht am Gerät gemessen.

Eine blaue Firmware (Synth) erkennt auf dem gelöschten Sampler-Flash (`machine.blank_flash()`
ohne Synth-Kennung) fremde Hardware und bleibt auf einem unbekannten Bildschirm stehen. Fälle für
die blaue nehmen deshalb `machine.hardware_flash("blue")` (so `flash_with` in
`tools/emu/splash_cases.py`).

Seiten aus `korg.menu.add` gibt es nur, wenn das Plugin beim Start von der Karte kam
(`edit.boot`). Die Seiten eines Plugins zählen 0 DESCRIPTION, 1 STATE, ab 2 die eigenen. Vor
Pad-Drücken das Menü BLECH verlassen (`menu_cases.leave_to_main`), dort bekommen Plugins keine
Eingaben (Beispiel: `tools/emu/plugin_catalog_api_cases.py`).

## Display

Die Firmware schaltet jeden Bildpunkt nur an oder aus; es gibt keinen Grau-Befehl
und kein Wechseln zwischen zwei Bildern. Was am Gerät gedimmt aussieht (etwa der
Name des wartenden Patterns, den die Firmware alle 280 ms ein- und ausblendet),
ist die Trägheit der Flüssigkristalle. `lcd.py` bildet sie nach, ein Verzögerungsglied
je Bildpunkt, getrennt für das Dunkelwerden (`TAU_ON`, 0,040 s, aus einem Zeitlupenvideo)
und das Hellwerden (`TAU_OFF`, 0,17 s, **geschätzt** nach Augenmaß am Gerät, keine Messung; die 0,028 s aus dem Video waren zu niedrig, siehe
[LCD-Helligkeit](messungen/2026-10-12-lcd-helligkeit.md)). Die Werte stehen nur in
`lcd.py`.

Überschreiben: `--lcd-tau-on SEKUNDEN` und `--lcd-tau-off SEKUNDEN` am Dienst
(`npm run emu -- --lcd-tau-on 0.12 --lcd-tau-off 0.30`), sonst die Umgebungsvariablen
`E2_LCD_TAU_ON` und `E2_LCD_TAU_OFF` (`E2_LCD_TAU_ON=0.12 E2_LCD_TAU_OFF=0.30 npm start`),
gültig 0 bis 10 s; der Dienst nennt die benutzten Werte beim Start. Wie sich die
Werte aus einem Video des Geräts bestimmen lassen, steht in der Messung.

Der Dienst schickt die 16 Stufen als Ereignis `shade` (ein Byte je Bildpunkt,
Zeile für Zeile, 0 hell bis 15 dunkel). Das Ereignis `display` (1 Bit, `m.fb`)
bleibt unverändert; die Seite zeichnet die Stufen zwischen den Farben
`--cee-lcd-off` und `--cee-lcd-on`. Test: `test_lcd.py`.

Nicht gesetzte Bildpunkte malt die Seite nicht, durch sie scheint die Farbe `--cee-lcd-back` hinter dem Canvas
(`site/app/emulator.mjs`, `backdrop`). Zurückgelesen sind sie `0,0,0,0`: Tests, die dunkle Bildpunkte zählen, müssen Alpha 0
überspringen, sonst zählt ein leerer Canvas als gezeichnet (wie `test/e2e/support/scripts-suite.mjs`).

Ein Fall, der prüft, ob ein Bild wirklich am Display ankommt, vergleicht das LCD mit dem Puffer, in den der Code gezeichnet hat,
statt nur gesetzte Bildpunkte zu zählen: auch das Startbild setzt Bildpunkte, eine Zählung bestünde also, obwohl das neue Bild nie
ankam. Beispiel: `shown` in `tools/emu/boot_menu_cases.py` vergleicht die oberste Zeile des LCD mit dem Displaypuffer der Firmware
`0xC031B310`. Nur die oberste Zeile, weil die Zeilen darunter ein Bild hinterher sein können.

### Displaylicht

Die Firmware treibt das Licht über drei GPIO-Pins, GPIO 6.3, 6.4 und 6.5 für
Rot, Grün und Blau (BLECH-Menü BACKLIGHT, Plugins mit `korg.backlight` und
`display.red/green/blue`; alles endet an diesen Pins). Stufe 0 oder 15
ist ein fester Pin, eine Stufe dazwischen eine Software-PWM aus 16 Takten zu
0,5 ms, also 8 ms je Periode (**offline**: Rot auf 5 steigt alle 8000 µs
und bleibt 2500 µs an). Energiesparen lässt Rot und Grün abwechselnd je einmal
in 27 ms aufleuchten. `backlight.py` rechnet je Pin den Anteil der Zeit, die er in
seiner letzten vollen Periode an war (von steigender Flanke zu steigender Flanke),
so wie das Auge den Mittelwert sieht; ein Pin, der sich 100 ms nicht ändert, ist
fest an oder aus. Ausschalten macht das Licht dunkel.

Der Dienst schickt das als Ereignis `backlight`, `[rot, grün, blau]` je 0 bis 255
(Rot auf 5 von 16 ist `[80, 0, 0]`), bei jeder Änderung und beim Verbinden. Bevor
die Firmware einen der Pins zum ersten Mal schreibt, ist es weiß (`[255, 255, 255]`) wie am Gerät, bei einer
Maschine ohne Licht-Modell `null`. Die Seite multipliziert beide LCD-Farben je Kanal
mit dem Licht: Weiß (Werkszustand) lässt die Theme-Farben, wie sie sind, ein
gedimmtes Rot färbt die hellen Bildpunkte dunkelrot, Licht aus macht das ganze
Display schwarz. Bei `null`, im Fake-Start ohne Firmware und beim Spiegeln eines
echten Geräts bleiben die Theme-Farben. Ausgeschaltet blendet die Seite das
Display ganz aus, dahinter liegt der dunkle Rahmen. Ob die Farben am Gerät genauso
aussehen (LED-Farbort, Helligkeitskurve), ist **offen**: die Seite nimmt das
Tastverhältnis linear. Tests: `test_backlight.py`, `test_server.py`
(`test_streams_the_display_light_colour`), `test/lcd-shade.test.mjs`, die
Emulator-Seite in `test/e2e/support/emulator-suite.mjs` und der Fall
`look_backlight_colour_reaches_the_page` in `menu_cases.py` an der Firmware.

## LEDs

Die Firmware schickt jede LED als Nachricht `00 LED Wert` über UART0 ans Bedienfeld. Der Emulator schreibt jede Änderung mit ihrer
Gerätezeit mit (`tools/emu/panel_leds.py`, `Machine.panel_leds`): wann das Panel das letzte Byte hatte und wann die LED danach
leuchtet. Eine Nachricht, die nur den alten Wert wiederholt, zählt dort mit, ist aber keine Änderung.

Kurze Wechsel gehen nicht verloren: Nach jedem Schritt von 20 ms Gerätezeit schickt der Dienst das Ereignis `ledtrace` mit allen Änderungen des Schritts, je
`[Gerätezeit µs, leuchtet ab µs, LED, Wert]`. Kommt eine Seite nicht hinterher und verliert ein Ereignis, bekommt sie vor dem
nächsten die ganze Tabelle (`leds`). Die Seite (`site/app/led-trace.mjs`) spielt die Änderungen 60 ms nach ihrer Gerätezeit in
den Abständen des Geräts ab. Jedes gezeichnete Bild zeigt eine LED als Mittel ihrer Werte über das Bild, so wie das Auge eine
PWM-LED sieht: 5 ms dunkel in einem Bild von 17 ms ist ein sichtbar dunkleres Bild. Pads zeigt die Seite gestuft wie die anderen LEDs
([Pad-LED-Stufen](messungen/2026-10-16-pad-led-stufen.md)).

Das Bedienfeld selbst, nach [Panel-Controller](hintergrund/panel-controller.md):

| Was | Wert | Marker |
|---|---|---|
| 88 LEDs in 8 Zeilen mal 11 Spalten, Spalten 0 bis 6 mit PWM, 7 bis 10 nur an oder aus | Tabelle `0x8460` im Panel-Code, `panel_mcu.py --leds` | hergeleitet |
| PWM rund 2 kHz (5000 Schritte bei 10 MHz), Takt des Panels 100 µs | Panel-Code | hergeleitet |
| Helligkeit linear: Wert mal Periode durch 255, auch die Pads; die 32 Tasten-LEDs ohne PWM (`LED_ON_OFF`) zeigt die Seite ab 1 voll | Panel-Code `0x4EBC` | hergeleitet |
| Eine Nachricht wirkt einen Takt nach ihrem letzten Byte, die Zeilen leuchten reihum je eine PWM-Periode, ein neuer Wert ab der nächsten Runde (4 ms) | | Modellannahme |
| Ein Wert, der vor seiner Runde schon ersetzt ist, leuchtet nie | folgt aus der Annahme darüber | Modellannahme |
| Die Seite zeigt den Tastgrad linear als Deckkraft; wie hell das Auge eine Stufe am Gerät sieht | nicht gemessen | Modellannahme |
| `02 b` von der Firmware wirkt auf die LEDs | offen, das Modell übergeht es | offen |

Power Save dimmt in der Firmware, nicht im Panel: BLECH schickt auf
Batterie die Stufe von LED DIMMING, eine Kurve für das Auge, weil das Panel linear dimmt ([Energiesparen](messungen/2026-10-18-energiesparen-leds.md)), das Modell bekommt also schon die gedimmten Werte.

### Pad-Flackern beim schnellen Drehen

`pswitch:pad_flicker_playing` und `pswitch:pad_flicker_stopped_unsaved` (`tools/emu/pswitch_cases.py`, `case_pad_flicker`): 20
Klicks am Rad im Abstand von 30 ms, abspielend und gestoppt mit ungespeicherter Änderung. Gezählt werden dunkle Lücken eines Pads bis
50 ms, so wie das Bedienfeld sie zeigt. Erlaubt sind die der Firmware (EXIT beim Einschalten) plus die zwei Neuzeichnungen, die
BLECH lässt: die erste sofort und die nach dem Stillstand.

Gemessen im Emulator (Hacktribe 2.02 mit dem BLECH-Satz):

| Stand | abspielend | gestoppt, ungespeichert |
|---|---|---|
| Firmware (EXIT gehalten) | 0 | 1 |
| BLECH-Satz | 2 | 2 |

Jede Neuzeichnung der Vorschau schickt die blaue LED von Pad 1 (`0x2d`) erst 0 und rund 14 ms später wieder 255; am Bedienfeld
sind das 11 bis 16,5 ms dunkel. Die zwei Neuzeichnungen, die BLECH lässt, flackern so noch je einmal (gemessen). Am Gerät nicht
geprüft.

## Zeit und Takt

Der Grundtakt ist ein ARM-Takt (3,33 ns, 300 MHz) je Befehl, dazu die Zuschläge aus [Gerätetakt](#gerätetakt);
`GELUMPE_PACE=flat` rechnet 5 ns je Befehl. Eine Scheibe endet vor dem nächsten
Timer-Takt oder UART-Byte (`slice_length`), ein wartender Prozessor springt bis
dorthin (`run_slice`); die Firmware bekommt so 1000 Timer-Interrupts und
25 Bildschirm-Takte je Sekunde Gerätezeit, egal wie lang `SLICE` ist.
`test_timer.py` prüft das (`E2_VSB`, ohne sie übersprungen, mit
`E2_EMU_REQUIRED=1` ein Fehler). Der Karten-Interrupt wird nur einmal je 100 µs
Gerätezeit angesehen (`MMC_IRQ_NS`), und er kommt einmal je 64-Byte-Stück, wie der
FIFO ihn auslöst: kam er für ein Stück, das die Firmware gerade noch abholt, ein
zweites Mal, dann landete er hinter dem nächsten Befehl, und der Handler nahm der
Abfrageschleife die Antwort weg (ST0 löscht beim Lesen, Assertion Zeile 228).
`migrate_cases.py` prüft das mit einem Blick alle 2 µs. Messung:
[Emulator-Takt](messungen/2026-10-12-emulator-takt.md).

Der 1-kHz-Timer (Leitung 21) und TIMER64P2 (Leitung 68) zählen beide ab Zeit 0, ihre Flanken fallen also immer
zusammen. Nach dem Handler von Leitung 68 läuft der Ausgang des Schedulers mit gesperrten IRQs. Eine lange Scheibe
von dort endet an der nächsten Flanke von Leitung 68, Leitung 21 kommt nie dran, der Timer-Task schläft und der
Bildschirm-Takt bleibt stehen. Darum ist eine Scheibe auch kurz (`ISR_STEP`), solange IRQs gesperrt sind und eine
freigegebene Leitung wartet (`slice_length`; Test `tools/emu/test_aintc_nesting.py`). Quelle: Messung (IRQ-Traces).

### Gerätetakt

Der ARM läuft mit 300 MHz (PLL0 24 MHz x 25 / 2, am Gerät gelesen), ein Takt sind 3,33 ns. Am Gerät gemessen
(`tools/device/timing_probe.py`, [Emulator-Zeit gegen Gerätezeit](messungen/2026-10-16-emulator-timing.md), und
Mikro-Benchmarks über EXEC am 25.11.2026): ein ALU-Befehl braucht einen Takt, ein genommener Sprung drei. Die
Rechenschleife aus drei ALU-Befehlen und einem Sprung kommt so auf 20,0 ns je Runde, gemessen 20,15. Ein abhängiges
Multiply kostet 6,7 ns mehr. Lesen kostet je Byte 0,91 ns mehr, wenn der Daten-Cache trifft, 7,09 ns bei einem Durchlauf
über mehr Speicher, als der Cache fasst, und 12,76 ns über den ungecachten Alias `0xC4000000` (hergeleitet aus denselben
Schleifen mit dem Takt als Grundwert). Quelle: Messung.

Mit diesen Zuschlägen rechnet der Emulator die Zeit jeder Scheibe (`devicetime.Pace`, `Machine.device_rate`).
Er sieht nicht jeden Speicherzugriff an, das wäre zu teuer, sondern nimmt eine Stichprobe: wo eine Scheibe
aufhört, liegt der Code, der gerade läuft. Diese Stelle wird einmal dekodiert, als ganze Schleife, wenn ein
Rücksprung sie umschließt, sonst bis zum Ende des Blocks, und ihr Preis je Befehl gilt für die nächste Scheibe.
So sehen Timer-Interrupts, Bildschirm-Takte, die Echtzeit-Bremse und alle Fälle die Gerätezeit. Ein Ladezugriff,
dessen Basisregister in einer Schleife durch den Speicher läuft, zählt als Cache-Fehlgriff, sobald zwei
Stichproben derselben Schleife kurz nacheinander mehr als 16 KiB auseinander liegen. Die vier Schleifen der
Messung kommen damit auf die Gerätewerte (`test_devicetime.py`). Sprünge: eine Schleife springt einmal je Runde zurück,
gerader Code springt einmal am Ende seines Blocks, die Blocklänge zählt vom letzten Sprung davor. `GELUMPE_PACE=flat`
schaltet zurück auf 5 ns für jeden Befehl.

**Caches und Sprünge in C (`devicetime.CacheSample`, `tools/emu/cache_sample.c`).** Wo ein C-Compiler da ist, ersetzt
dieses Modell `Pace`. Ein Block-Hook in C läuft immer mit: ein Block, der nicht dort anfängt, wo der vorige endete, kam
über einen genommenen Sprung (2 Takte mehr), und jede 32-Byte-Zeile des Blocks geht durch einen Befehls-Cache mit 16 KiB,
4 Wegen und zufälliger Ersetzung (237 ns je Fehlgriff). Die Datenseite ist eine Stichprobe: alle 997,3 ms Gerätezeit
öffnet sich für 10 ms ein Speicher-Hook. Die erste Millisekunde füllt nur den Daten-Cache (16 KiB, 4 Wege), danach kostet
jeder Zugriff einen Takt, ein Lese-Fehlgriff 254 ns für die Zeile, ein Lesen über den ungecachten Alias 196 ns, ein
Schreiben dorthin 75 ns (ein `ldm`/`stm` zahlt das nur für sein erstes Wort), ein abhängiges Multiply 6,7 ns. Diese Kosten
werden je 256-Byte-Codeseite gemerkt. Außerhalb der Fenster zahlt jeder Block den Schnitt seiner Seite je Befehl, eine
selten gesehene Seite den Schnitt aller Fenster. Quelle: Messung (EXEC-Mikro-Benchmarks am 25.11.2026: I-Zeile 237 ns,
D-Zeile 254 ns, ungecacht 196 ns Lesen und 75 ns Schreiben).

Warum so: ein Block-Hook in C kostet keine messbare Laufzeit, ein Speicher-Hook verdoppelt sie ungefähr, und jedes An- und
Abhängen braucht `ctl_flush_tb` (rund 6,5 ms). Mit den Fenstern liegt der Zuschlag beim Spielen innerhalb von 3 % von dem,
was ein Speicher-Hook auf jedem Zugriff ergibt (`test_devicetime.py`, `Cached`). Die Messschleifen von `timing_probe.py`
treffen das Gerät auf 4 %, nur der Durchlauf über 256 KiB kommt 19 % zu teuer heraus (das Gerät überlappt dort das
Füllen der nächsten Zeile). Quelle: Messung.

Laufzeit: Boot, 2 s Leerlauf und 2 s Play mit `devpattern.bin` brauchen 25,9 statt 22,7 s CPU-Zeit (+14 %, bestes von drei
Läufen; der Mac lief dabei unter Last 14 bis 16, die Zahl ist grob). Der Stand der Last gegen das Gerät steht in
[Skript-Laufzeit](hintergrund/skript-laufzeit.md#14-rechenlast-und-wie-lange-ein-handler-laufen-darf). Quelle: Messung.

Der Zustand beider Caches und der Seitentabellen gehört zum Snapshot. `GELUMPE_PACE=static` behält `Pace` auch mit
Compiler, `GELUMPE_PACE=flat` rechnet weiter 5 ns je Befehl. Ohne Compiler und in der App (dort liegt
`cache_sample.c` nicht bei) läuft `Pace`; der DSP-getaktete Modus (Blackfin-Kopplung) rechnet ohne diese Kosten.

**Modellannahmen**, nicht gemessen:

- Der Daten-Cache fasst 16 KiB (Datenblatt des AM1802). Gemessen ist nur: 4 KiB treffen, 256 KiB nicht.
- Der Zuschlag ist linear in den gelesenen Bytes, auch für einzelne Bytes und Halbwörter.
- Jedes Multiply kostet den Zuschlag, auch eins, dessen Ergebnis nicht gleich gebraucht wird.
- Ein bedingter Sprung nach vorn wird jedes zweite Mal genommen.
- Lesen anderer Peripherie (SPI, UART, Karte, Systemregister) kostet so viel wie GPIO, 197 ns.
- Mit `Pace` kosten Schreiben in den Speicher und der Befehls-Cache nichts extra. Thumb-Code zählt in beiden Modellen
  wie ARM-Code.
- `CacheSample`: ein Zugriff, der trifft, kostet einen Takt mehr als der Befehl; ein Schreib-Fehlgriff legt keine Zeile
  an, eine schmutzige Zeile kostet beim Verdrängen nichts extra.
- Der erste Blick auf einen Durchlauf zählt als Treffer. Eine Kopie, die kürzer als eine Scheibe läuft, rechnet
  der Emulator deshalb zu schnell. Ein Lauf über 256 KiB kommt auf 126 statt 143 ns je Runde.
- Ein Interrupt-Handler läuft im Preis des Codes, den er unterbricht. Seine Scheiben (`ISR_STEP`) enden jedes
  Mal an denselben Stellen und wären keine Stichprobe. `ISR_STEP = 256` ist Teil des Modells: ein Versuch, nur dann in
  256-Befehl-Scheiben zu laufen, wenn ein anderer Interrupt wartet, hätte rund 50 % der Scheiben gespart, aber die Firmware
  bleibt dann beim Boot hängen (26 Mio. Befehle, 108 Panel-Nachrichten; gemessen, verworfen). Quelle: Messung 2026-10-13/emulator-tempo.

Gegen die Plugin-VM geprüft ([Gerätetakt im Emulator](messungen/2026-11-10-emulator-geraetetakt.md)): am
Gerät 7 bis 8 ns je Emulator-Befehl, mit dem Modell 5,7 bis 6,1, flach 5. Das Modell rechnet also näher am
Gerät, aber noch zu schnell für einen Interpreter.

### Tempo der Prüfungen

Snapshots, gemerkte Ergebnisse, parallele Boots (`GELUMPE_JOBS`) und `GELUMPE_CACHE=off` stehen in [development.md](development.md#laufzeit-der-tests). `server.py --unthrottled` (nur für Tests) läuft ohne Echtzeit-Bremse und meldet die Gerätezeit alle 20 ms.

Ein Fall darf nicht an der genauen Millisekunde nach `ready` hängen. Verschiebt neuer Code das Layout, landet zum
Beispiel der DSP-Upload der Firmware beim Start ein paar ms später. Snapshots erst nach rund 0,5 s Pause nehmen, und
nur die zeitkritische Eingabe verzögern (etwa einen Knopf direkt nach dem Start eines Plugins), nicht den ganzen Fall.

### Tempo des Emulators

Der Karten-Import liest rund 1000 Sektoren je Gerätesekunde. Die ganze Datei (44000 Sektoren) braucht rund 44 s Gerätezeit; schneller
als diese 44 s wird es nur, wenn die Firmware weniger rechnet.

**Warum der Emulator langsam war (gemessen).**

- Code-Hooks mit Python-Rückruf (Assertion, Flash lesen, DSP laden, UART voll) ließen Unicorn für jeden Befehl den Hook-Verteiler
  aufrufen und den JIT-Schreibschutz umschalten (`pthread_jit_write_protect_np`): 24 ns je Befehl mit Hooks, 1,9 ns mit `count`
  allein, 0,5 ns mit beidem aus.
- Die Firmware greift beim Karten-Import rund 450000-mal je Gerätesekunde auf Register zu (128 Wörter je Sektor aus dem
  Karten-FIFO, dazu rund 260 Zeitgeber-Lesezugriffe je Sektor in Warteschleifen, 475 Zugriffe je Sektor insgesamt).
- Der SD-Kartenteil selbst kostet fast nichts (0,3 µs je Wort); Spiegeln und Bildschirm-Aufbereitung liegen unter 2 %.

**Was das Tempo bringt (Stand im Code).** Die vier Einsprungstellen sind Exit-Adressen (`ctl_set_exits`) statt Code-Hooks,
`Machine.service` erledigt das Modell und läuft weiter. Ein Python-Frame je Registerzugriff (eigener `mmio_map` über ctypes),
Zeitgeber-Zähler aus einer Tabelle, Prozessorregister direkt über `reg_read` (1,7 µs), Zeitgeber-Konfiguration zwischengespeichert.
Anzeige-Hash, Panel-Nachrichten, Flash-Befehle, DSP-Ladungen und Gerätezeit bleiben dabei gleich. Ein neuer Code-Hook (`Dev.call`)
braucht `ctl_flush_tb`, sonst feuert er nicht; mit gesetzten Exit-Adressen gilt `until` bei `uc.emu_start` nicht.
Ein Aufruf über `dev.call` lässt die Firmware erst bis zum nächsten Bildschirm-Tick laufen und ruft dann die Probe. In
dieser Zeit laufen die echten Tasks weiter, etwa der Swap. Darum Aufträge (etwa `J_STATE`) erst setzen, wenn die Probe
beginnt, nicht vor `dev.call`, und in Code-Hooks nur zählen, was die Probe selbst tut (eigener Task oder eigener Stack):
ein Firmware-Task, der gleichzeitig in `native_resource_take` wartet, zählt sonst mit (`swap_integrity_cases.py`,
`native_dsp_owner_cases.py`, PR #857).
Quelle: Messung 2026-10-13/emulator-tempo.

**Die Schleife in C (`tools/emu/arm_core.c`, `native_core.py`).** Scheiben, Interrupts, Zeitgeber, GPIO, der Host-Port des DSP
und die Leerlauf-Sprünge laufen in C, alles andere (Karte, USB, UART, Flash, Display) ruft die Python-Methoden von `machine.py`.
Die ganze Emulation läuft in einem Thread, sie kann also höchstens einen Kern auslasten: auf einem Rechner mit vier Kernen zeigt
die Anzeige dann rund 25 bis 30 %. Schneller wird sie nur, wenn sie je Gerätesekunde weniger rechnet.

- Die Schleife in C liefert denselben Zustand wie die in Python, bis auf das letzte Bit der Gerätezeit: `test_arm_core.py`
  vergleicht beide an zufälligen Registerzugriffen, ohne Firmware. Die Fälle in `check.py` nutzen diese genaue Fassung.
- Die Startwege in `check.py` laufen mit der Python-Schleife (`bootmap.Probe` ist eine Unterklasse). Welche Bytes des Abbilds sie
  lesen, merkt sich ein Haken in C (`arm_tick.c`); `GELUMPE_ARM_TICK=python` nimmt dafür und für die Befehlsuhr die Python-Fassung.
- Der Dienst der App (`server.py`) schaltet mit `Machine.slices_by_block()` auf Scheiben um, die zwischen zwei Code-Blöcken enden
  statt auf den Befehl genau. Berechnet wird die Zeit der Befehle, die wirklich liefen, ein Interrupt kommt höchstens einen Block später.
  Mit der genauen Fassung ist das nicht mehr bitgleich, zwei gleiche Läufe sind es untereinander.
- Die Python-Schleife läuft weiter in Unterklassen von `Machine`, mit dem DSP-Worker, mit `GELUMPE_PACE=flat`, ohne C-Compiler
  und mit `GELUMPE_CORE=python`. Wer `m.read`, `m.write` oder `m.run_slice` ersetzt, bekommt weiter jeden Aufruf.
- App und Android bringen die Bibliothek fertig gebaut mit. `/status` nennt unter `helpers`, ob `arm_core` `prebuilt`, `built`
  oder `python` ist.

CPU-Sekunden je Gerätesekunde auf einem Mac M5 mit BLECHTRIBE auf Hacktribe, `GELUMPE_PACE=static` wie in der App:

| | Python | C, genau | C, blockweise |
|---|---:|---:|---:|
| Start | 0,56 | 0,19 | 0,12 |
| Leerlauf | 0,54 | 0,15 | 0,07 |
| Play | 1,09 | 0,39 | 0,20 |

Der ganze Dienst mit Display-Strom braucht 0,13 statt 0,57 im Leerlauf und 0,27 statt 1,38 beim Spielen. Der Mac lief dabei unter
Last 8 bis 12, die Zahlen sind grob. Auf einem Telefon ist es nicht gemessen. Quelle: Messung.

**Poll-Vorlauf für den DSP-Worker.** Die Firmware wartet in `0xC001462C` auf den DSP und liest `DSP_CTRL` zweimal je Durchlauf.
Der Vorlauf (`POLL_READS = 4096`, `POLL_READS = 0` schaltet ihn ab) überspringt gleichförmige Durchläufe, Beschreibung in
[Blackfin](hintergrund/blackfin.md#die-beiden-simulatoren). Gemessen für 0,3 s Modellzeit ab Reset mit
`clock-blech-hacktribe.VSB` (DSP 516,096 MHz, Host-Port über FIFO, SPORT-Eingang Stille):

| Rechner | Vorlauf an | aus |
|---|---:|---:|
| Mac M5, Last um 44 | 7,3 s | 16,3 s |
| Linux x86, i7-10510U, `powersave`, Last um 1 | 14,9 s | 25,3 s |

Alle vier Läufe enden im selben Zustand: 55078105 ARM-Befehle, 123533003 DSP-Zyklen, 300000001 ns Modellzeit. Der Vorlauf überspringt
1374304 der rund 1,38 Mio. `DSP_CTRL`-Lesezugriffe; danach liegen etwa 5,8 der 7,3 s im DSP-Simulator, die ARM-Seite braucht rund 5 %.
Quelle: Messung 2026-11-16/dsp-sim-tempo.

**Gekoppelter Boot braucht Rauschen am Eingang.** Die zweite Mailbox-Nachricht des ARM beim Start (Befehl `0x21`) holt sich
im DSP einen Zufallswert aus dem linken ADC-Sample (`0xFF802870`) und wartet in `0xFFA050FC`, bis es ungleich 0 ist. Am Gerät
rauscht der Eingang immer. Mit SPORT-Eingang Stille bleibt das Sample genau 0: der DSP quittiert die Nachricht nie, `HOST_STATUS`
behält `HANDSHAKE` (0x19C) und der ARM wartet in `0xC001462C` ohne Ende, der Hauptbildschirm kommt nie. Darum ist `lcg` der
Standard von `blackfin_cases.py`; mit `lcg` ist der Hacktribe-Build nach 1,7 s Modellzeit gebootet.
Quelle: Messung 2026-11-26/dsp-boot-stille.

## Boot

### Die ganze Firmware starten

`machine.py` startet die ganze Firmware ab dem Reset-Vektor, ohne Klang,
und gibt das Display als Bild aus:

```sh
tools/emu/.venv/bin/python tools/emu/machine.py --vsb /pfad/SYSTEM.VSB \
  --flash /pfad/flash_0M_4M.bin /pfad/flash_4M_8M.bin /pfad/flash_8M_16M.bin \
  --seconds 6 --png display.png
```

`--flash` nimmt den eigenen Flash-Dump, eine Datei oder Teile in
Adressreihenfolge, zusammen 16 MiB. Ohne startet sie aus einem leeren
Flash mit leeren Patterns, ohne Samples und mit der Werksbank von `factorybank.py`. Am Audio-Eingang steckt nichts.
`--hold-power` hält die Ein/Aus-Taste gedrückt. Der JSON-Bericht nennt
Assertions der Firmware, Display-Wechsel, Panel-Nachrichten, LEDs und
Flash-Befehle; geschrieben wird nur in die Flash-Kopie im Speicher.
Für die Boot-Tests in `test:emu` die Flash-Teile in `E2_FLASH` angeben,
getrennt durch `:` (Windows `;`). Was der Emulator nachbildet und was
er nur annimmt: [Firmware im Emulator booten](messungen/2026-10-08-emulator-boot.md).

`--held 0x2000` hält beim Einschalten Tasten gedrückt (Bit n = Panel-Taste
n, hergeleitet). Welche Masken Startmodi wählen:
[Startphase](messungen/2026-10-10-startphase.md).

### Speicheraufbau des Prüflaufs

Der Prüflauf `tools/emu/runner.py` lädt ausschließlich die eigene VSB und
führt die unveränderte Heap-Wachstumsroutine sowie den Arbeitspuffergeber aus.
Fünf Grenzfälle, exakte Ergebnisse, erlaubte Schreibziele und Rückkehr werden
geprüft. Kein RAM-Snapshot, SD-Zugriff, DSP-Modell oder Hardwarepfad ist dafür
erforderlich.

VSB-Größe genau `0x200100`. Die ersten `0x100` Byte sind Dateikopf,
die folgenden `0x200000` Byte werden ab `0xC0000000` geladen:
`Dateioffset = Adresse - 0xC0000000 + 0x100`. SHA256 bezieht sich auf die
gesamte Eingabedatei; sie wird weder verändert noch kopiert.

| Gemapptes Intervall, Ende exklusiv | Inhalt / Berechtigung |
|---|---|
| `[0xC0000000, 0xC0200000)` | VSB-Nutzlast, ARM-Code und statische Daten, Lesen/Ausführen |
| `[0xC0200000, 0xC274F000)` | Unicorn initialisiert mit Null; Lesen/Schreiben, nicht ausführbar |
| `[0x10000000, 0x10010000)` | Künstlicher Emulator-Arbeitsraum, Null, Lesen/Schreiben; nicht auf dem Gerät |

In der zweiten Region liegen Task-Stacks, Kernel-/BSS-Daten, Heap,
Globals, Patterns, Sample-Info-Cache, der Arbeitspuffer und der IRQ-Stack.
Die Grenzen dazu stehen in [speicherbereiche.md](speicherbereiche.md).
Null ist hier **Modellannahme**, kein geladenes Pattern, kein initialisiertes
FILE, keine betriebsbereite Heapverwaltung und kein laufendes Betriebssystem.
Das Mapping ist auf 4-KiB-Seiten aufgerundet; Padding ist keine Gerätezuordnung.

Für jeden Heapfall neue CPU: Cursor bei `0xC03404AC` auf den angegebenen
Anfangswert setzen, R0 auf den Schritt. Rückgabe und Cursor danach prüfen.
Heap `[0xC06A2940, 0xC08A2940)` bleibt Null; die Wachstumsroutine benötigt
keine Nutzdaten oder Freilisten. Beim Puffergeber zeigt R0 auf `0x10000000`.
Emulator-SP `0x10010000`, LR/Stop `0x10001000`, CPSR `0xD3` (ARM, SVC,
IRQs/FIQs gesperrt). Die Stopadresse wird nicht ausgeführt. Schreiben darf
nur auf Cursor bzw. Ausgabegröße und die oberen 4 KiB des künstlichen Stacks
gehen. Firmware und Daten-RAM haben getrennte Ausführ-/Schreibrechte.

**Absichtlich ungemappt:** Flash, DSP-MMIO und Loader bei `0xFFFF0000`.
Unbekannte Zugriffe scheitern statt automatisch weitere Seiten anzulegen.
Dieses Profil kann keine ganze Firmware booten.

### Weitere Untersuchungen

Import, Export, Kernel, Cache und den DSP-Port haben einzelne Untersuchungen offline an Firmware-Einstiegen gemessen (Heap-Wachstum
`0xC002CEFC`, Arbeitspufferergeber `0xC00369F0`, Taskinitialisierung `0xC00003D8`, Patternresolver `0xC004A350`, Sample-Info-Cache
`0xC004F340`, DSP-Lesen und -Schreiben `0xC004EDDC` und `0xC004EF28`, WAV-Import `0xC0035B10`, WAV-Schreiben `0xC0039B2C`).
Aufrufkonventionen, Stubs und Ergebnisse stehen in den Messungen
[Systemspeicher](messungen/2026-10-08-systemspeicher-offline.md), [Boot und Patterns](messungen/2026-10-08-boot-pattern-speicher.md),
[DSP-Pfade](messungen/2026-10-08-dsp-audiopfade.md) und [USB-Sampleimport](messungen/2026-10-08-usb-sample-import-offline.md).
Sie sind keine Tests aus der VSB und keine Freigabe für Gerätezugriffe. Hilfsobjekte der Untersuchungen lagen im echten
Arbeitspuffer (ab `0xC1000000`, Stack `0xC2700000`); diese Adressen sind keine freigegebenen Helferadressen.

## Original-Firmware und Hacktribe

Der Emulator führt Korgs eigene `SYSTEM.VSB` 2.02 ("Original", im Code `stock`) aus wie die von
Hacktribe. Beide sind Sampler 2.02 und teilen fast allen Code; Hacktribe ist ein Satz kleiner Umbauten im
Code plus neuer Code und neue Tabellen in sonst gelöschten Bereichen. Messungen und Belege:
[Korgs Original-Firmware 2.02 im Emulator](messungen/2026-10-14-stock-emulator.md).

**Gemessen:** das Original bootet ohne Änderung am Emulator bis zum Hauptbild, auf allen Startwegen
wie Hacktribe, mit Tasten, LEDs, Display, MIDI nach dem Start und virtueller Karte. **Nicht übertragbar**
ist, was Hacktribe hinzufügt.

### Profil: wo die Stellen sitzen

Die Adressen der Stellen, die der Emulator ersetzt oder liest, sind kein Wissen des Emulators, sondern
Tatsachen eines Builds. `tools/emu/firmware.py` schlägt sie beim Laden nach (`identify`, Ergebnis `Profile`):

| Stelle | Adresse (beide Builds) | Was das Modell damit tut |
|---|---|---|
| `assert_handler` | `0xC00298BC` | der Lauf endet davor, die Meldung (Datei, Zeile) wird gemerkt |
| `flash_read` | `0xC001E4AC` | Treiberlesen, die Bytes werden in einem Zug kopiert |
| `dsp_upload` | `0xC0011AB8` | der DSP ist ein Platzhalter, das Programm geht nirgends hin |
| `tx_full` | `0xC0024CB4` | UART-Sendeschleife: das Byte passte nicht, die Scheibe endet |
| `screens` | Zeiger `0xC03404C0` | Bildschirm-Verwaltung, `+0x2C` ist die Nummer des Bildschirms |
| `panel` | Zeiger `0xC033E6F8` | Bedienfeld-Objekt, `+0x18` gehaltene Tasten, `+0x20` Startmodus (nur `bootmap.py`) |
| `user_check` | `0xC0029D78` | Prüfung der Nutzerdaten-Kennung (nur `bootmap.py`) |

Die Panel-Version `0x96` gehört dagegen nicht zum Profil: das Bedienfeld ist Hardware und meldet sie unabhängig davon, was die zu prüfende Firmware erwartet (sonst fände die Startprüfung eine geänderte Versionsprüfung nie).

Gefunden wird eine Stelle an ihrem Code, nicht an einer Tabelle von Dateihashes. Verglichen werden 16
Befehlswörter, wobei alles, was vom Ort abhängt (Sprungziele, pc-relative Ladeoffsets), ausgeblendet
ist. Im Repository steht je Stelle nur ein Hash dieser Wörter, nichts von der Firmware. Dadurch zählt
auch eine Hacktribe-Datei mit geänderten Presets, Menülängen oder Startbild, oder mit Patches im
übrigen Code, als dasselbe Build. Stimmt die Stelle an der üblichen Adresse, kostet das nichts; sonst
wird das ganze Abbild durchsucht (rund 2 s) und die verschobene Stelle in `Profile.moved` gemeldet.
Fehlt eine nötige Stelle, verweigert der Emulator die Datei mit ihrem Namen ("Das ist keine
Sampler-2.02-Fassung, die der Emulator kennt: flash_read fehlt."), statt an einer falschen Adresse zu
haken. `python tools/emu/firmware.py SYSTEM.VSB` zeigt das Profil, `--sign ADDR` erzeugt die Signatur
einer neuen Stelle.

Welches Build es ist, sagt ein Lauf, den nur Hacktribe füllt: Ab Nutzlast `0x170000` steht bei Hacktribe
Code, bei Korg 0xFF. Preset-, Menü- und Startbildänderungen berühren ihn nicht. Dieselbe Regel steht in
`src/firmware.mjs` (`buildOf`), damit die Seite vor dem Hochladen weiß, was sie vor sich hat. Der Dienst
meldet sie zusätzlich im Status (`firmware.build`, `firmware.folder`).

### Was nur Hacktribe hat

| Funktion | Original | Auf der Seite |
|---|---|---|
| SysEx `0x52` bis `0x57`: RAM lesen und schreiben, FX-Presets, Flash lesen | wird nicht beantwortet (die Gerätesuche schon); mit BLECHTRIBE gibt es dafür BLECHTRIBEs eigene Befehle `0x60` bis `0x63` ([Messung](messungen/2026-10-15-blech-sysex.md)), die auch hier gehen, aber weder Flash lesen noch Code ausführen | eine Zeile im Bereich Emulator sagt, was fehlt; ohne BLECHTRIBE zeigt die Seitenleiste den Grund und der Probe-Dienst und das Terminal lehnen ab, mit BLECHTRIBE gehen sie |
| Effekt-Presets an den Stellen der Gerätekarte | die Tabellen sind leer, Korg legt die Presets verstreut ab und findet sie über zwei Zeigerfelder ([Preset-Tabellen](messungen/2026-10-15-preset-tabellen.md)) | der Effekt-Editor liest sie über die Zeiger, mit dem Hinweis "Original-Firmware", schreibt in die Datei und, mit BLECHTRIBE, live ins RAM des Emulators ([Messung](messungen/2026-10-15-effekt-editor-original.md)) |
| Gruppen-Grooves bei `0x143C00` | fehlen | die Datei gilt nicht als bekannt (`known: false`) |
| BLECHTRIBE-Patches, Plugins | die Patches gehen auch auf das Original (Patcher: "BLECHTRIBE direkt"), mit eigener Fassung des Kartenordners; Plugins brauchen das BLECH-Menü ([BLECHTRIBE auf Korgs Original](messungen/2026-10-14-stock-blech.md)) | Plugin-Bereich zeigt einen Hinweis, Schreiben und Simulieren gehen weiter |
| Kartenordner | `KORG/electribe sampler/`, mit Leerzeichen | der Dienst liest den Ordner aus der Firmware (`card_folder`) |

`identify` in `src/firmware.mjs` kennt das Original als Datei (`build: "stock"`, `known: false` mit dem
Grund) und erkennt von Hacktribe nur die vermessene Fassung als `known`. Die Karte der Gerätewerte
(`data/map/`) beschreibt Hacktribes Tabellen und hat für das Original nichts.

### Grenzen

- Die Prüffälle der Patches (`splash_cases.py`, `mfx_cases.py`, `menu_cases.py`, `pswitch_cases.py`, `loadbar_cases.py`, `script_cases.py`) rechnen mit
  Adressen für Pattern, Sequenzer, Menü und Skripte, die an Hacktribe gemessen sind; ihre Konstanten sind keine
  Stellen des Profils. Auf einer mit BLECHTRIBE gepatchten Kopie von Korgs Original bestehen die Fälle von `check.py`
  (Zahlen in [BLECHTRIBE auf Korgs Original](messungen/2026-10-14-stock-blech.md)), `script_cases.py` ist dort nicht
  gelaufen.
- `check.py` prüft das Original unverändert (`--base` und `--patched` dieselbe Datei) mit allen Startwegen und
  eine gepatchte Kopie des Originals gegen das Original.
- Das Original braucht beim Hochfahren mehr Gerätezeit als Hacktribe: 600 gegen 400 ms bis zum Hauptbild mit
  leerem Flash, mit dem eigenen Flash rund 6 s, weil es dann seine Daten lädt und dabei einen Ladebalken über das
  Startbild zeichnet. Die Prüfläufe warten darauf (`Machine.loading`, `finish_boot`).

## Die blaue Electribe 2 (Synth)

Die `SYSTEM.VSB` 2.02 der blauen Electribe 2 läuft im Emulator, im Code `synth`, bis zum Hauptbild, mit Tasten,
Drehgeber, Display und LEDs (kein Klang, wie bei jeder Firmware). Sie ist derselbe Code wie der Sampler, jede Stelle
ist nur verschoben. Messung und Belege:
[Die blaue Electribe 2 im Emulator](messungen/2026-10-15-blaue-electribe.md).

- `firmware.py` hat für sie eine zweite Stellentabelle (`SYNTH_SITES`) und probiert sie, wenn die des Samplers nicht
  passt. `Profile.user_mark` ist die Kennung, die die Firmware im Flash bei `0x220000` prüft (`KORGelec2USR`, beim
  Sampler `KORGele2sUSR`); der leere Flash trägt sie.
- Der Dienst hält die Nutzerdaten des Synths in `flash-synth.bin` neben `flash.bin`. Der Kartenordner ist
  `electribe` (hergeleitet).
- Die Seite erkennt die Datei am Kopf und sagt das in einer Zeile. Patches, Plugins und
  eigene Samples gibt es auch für sie (Satz `data/patches/blech-synth.json`). Der Bereich "Presets" ist mit
  BLECHTRIBE offen (dort lassen sich nur die Effekt-Presets ändern), ohne BLECHTRIBE ist er zu, "Modulationen" immer.
- `check.py` und die Prüffälle des Synth-Satzes laufen gegen Korgs blaue 2.02 (Workflow "Verify patches", Job `blue`). Die Karte prüfen dabei unter anderem `user_samples_cases.py` und `loadbar_synth_cases.py`. Nicht geprüft: ein benutzter Flash.
- Wie der Synth seine PCM-Wellen lädt, wie die Oszillator-Tabelle auf sie zeigt, steht in
  [Samples auf der blauen Electribe 2](messungen/2026-10-15-synth-samples.md). Eigene Samples von der Karte stehen mit BLECHTRIBE
  als Gruppe `[User]` hinter `[Audio In]` ([Messung](messungen/2026-11-12-blau-sample-import.md)). Ein Flash mit der PCM-Bank aus den WAV-Dateien der blauen Electribe baut `tools/emu/synth_pcm_flash.py` (lokal, nie ins Repository; [Messung](messungen/2026-10-15-synth-pcm-flash.md)).
  `tools/emu/synth_probe.py` ist das Werkzeug dazu (Bank lesen, Oszillator-Tabelle, Start mit einer selbstgebauten Bank,
  Stimmennachrichten, Kartenfunktionen); seine Tests laufen mit `E2_BLUE_VSB` in `npm run test:emu`.

### Hacktribe auf der blauen

Hacktribe für die blaue ist Sampler-Code auf der blauen Hardware. Welche
Hardware der Emulator spielt, steht in der Kennung im Flash: die blaue `KORGelec2USR`, die rote `KORGele2sUSR`
(`firmware.HARDWARE_MARKS`).

- `machine.py --hardware blue` und `check.py --hardware blue` starten ohne `--flash` von einem leeren Flash der blauen,
  mit ihrer Kennung und ohne Sample-Bank. Der Fall `normal_blank` von `check.py` nimmt die Hardware des gegebenen Flashs.
- Der Dienst liest die Hardware aus dem Kopf der VSB (`E2` statt `E2S`): auch Hacktribe mit blauem Kopf läuft auf
  `flash-synth.bin` und, solange die fehlt, auf einem leeren Flash der blauen. Eine Prüfung (`POST /check`) nimmt den Flash
  der Hardware des Originals; `?hardware=blue` sagt es für eine Datei mit Sampler-Kopf, die auf der blauen laufen soll.
- `tools/emu/hacktribe_blue_probe.py` geht jeden Update-Weg auf der blauen durch (Korgs blaue, Hacktribe, BLECHTRIBE mit
  Hacktribe, der Weg zurück), mit beiden Köpfen; Messung:
  [BLECHTRIBE mit Hacktribe auf der blauen](messungen/2026-10-26-blech-hacktribe-blau.md).

## Check und Tests

### Prüflauf

`runner.py` gibt nur JSON auf stdout aus, Fehler auf stderr, Exitcode 0
ausschließlich bei erfolgreichen Prüfergebnissen:

```sh
tools/emu/.venv/bin/python tools/emu/runner.py --vsb /pfad/SYSTEM.VSB
```

Der Bericht enthält Firmware-SHA256, Version, Initialisierung, fünf
Heap-Grenzfälle und Arbeitspuffer-Kapazität. Er enthält keine Firmwarebytes und
keine Speicherinhalte. Im ARM-Lauf gelten 200.000 Instruktionen und zwei
Sekunden Unicorn-Zeitlimit pro Aufruf. Nach jedem Lauf muss PC die
Rückkehradresse erreicht haben; ein Limit allein ist kein erfolgreicher Test.
Node startet das Werkzeug mit `spawnSync`, Argumentliste ohne Shell und
20 Sekunden Prozesslimit. Ein Lauf liefert einen JSON-Bericht oder Exitcode 1
mit Fehlertext.

### Startphase und Prüfung vor dem Export

`bootmap.py` bootet eine VSB auf 16 Startwegen (normal, Update-Abfrage,
Panel-Update, jeder Startmodus, Notschalter) und listet den Code, der bis
zum ersten Hauptbildschirm läuft, und die Bytes des Abbilds, die dabei
gelesen werden. Die Startphase endet genau dort, wo die Firmware den
Hauptbildschirm setzt, nicht erst am Ende der 2-ms-Zeitscheibe, in der das
passiert: Code, der erst auf dem Hauptbildschirm läuft (etwa der Bildhaken der
Skript-Laufzeit hinter seinem Tor), zählt nicht mit, egal wie der Bildtakt zum
Hauptbildschirm liegt. `check.py` macht daraus die Prüfung für eine gepatchte
Kopie: alle Startwege müssen ankommen, ohne Absturz und ohne Neustart durch den Watchdog, und kein geändertes Byte darf in
Code oder Daten der Startphase liegen, außer Daten, die die Karte kennt
(`--allow`, etwa das Startbild). Ein Lauf dauert rund anderthalb Minuten.

```sh
tools/emu/.venv/bin/python tools/emu/check.py --base SYSTEM.VSB --patched NEU.VSB --allow 0xF9954:1024
```

Der Dienst bietet dasselbe als `POST /check` (Original und Kopie
hintereinander im Körper, `?allow=Stelle:Länge,...`, dazu `allowCode` für
Startphasen-Code, den ein Patch begründet ersetzt, wie `--allow-code`); die
Seite ruft es vor dem Download auf. Während es läuft, liefert `GET /check/progress`
den Stand (`state`, `total`, `done`, `ok`, `fail` und je Gruppe Name, Zustand und Zähler;
`progress.py`); `check.py` schreibt dieselben Schnappschüsse als JSON-Zeilen nach stderr.
Die Seite zeigt daraus Balken und Gruppenliste. Ein gemerktes Ergebnis (Cache) meldet keinen
Fortschritt.
`POST /check/cancel` beendet die Prüfung nach dem Teil, der gerade läuft: Das Ergebnis trägt dann `cancelled`, der Stand
`state: cancelled`. In der Android-App läuft die Prüfung im Prozess des Dienstes; die laufende Firmware steht so lange still.

Unterstützter Untersuchungsstand: Korgs 2.02 für die rote und die blaue Electribe und der
dokumentierte Hacktribe-Build; Hacktribe für die blaue prüft die CI nur im Start
(`tools/ci/firmware-matrix.mjs`). Größenprüfung allein identifiziert keine Firmwareversion;
abweichende Funktionsergebnisse, Speicherfehler und ausbleibende Rückkehr
führen zum Fehler. Das ist keine Freigabe für Gerätezugriffe.

### Fälle von Hand starten

Sieben Stolpersteine beim Starten und Schreiben von Fällen:

- **Die Fälle laufen auf einem leeren Flash.** `check.py` führt die Fälle der Patches auf einem leeren Flash aus
  (wie CI, `--hardware blue` für einen blauen), nicht auf dem eines Nutzers: sie erwarten die Init-Patterns eines leeren
  Flashs (ein Takt, keine Kette). Ein Flash mit gespeicherten Patterns lässt Fälle scheitern (gesehen bei
  `tap_motion_cases` Gruppe 5 mit `KeyError (0, 28)`, `pswitch_cases` Gruppe 14 und `dice_cases` Gruppe 3). Der eigene Flash
  eines Nutzers geht nur mit `--boot-flash` an die Startszenarien (die App macht es so, `server.py`). Ändert sich der eigene Flash, läuft wegen des Task-Caches
  jeder Task neu, nicht nur die Starts ([Entwicklung](development.md)).
- **Jedes Fallmodul mit eigenem `Dev` ruft `menu_cases.for_build(payload)`** (oder `menu_cases.boot`). Die Vorgaben von
  `menu_cases` sind die der Hacktribe (MENU 45, BASE_RING 29); ein Modul, das sein Gerät selbst baut und das nicht tut,
  steuert die blaue mit den Bildschirmnummern der roten an und stürzt ab (`UC_ERR_READ_UNMAPPED`). Beispiel: `power_off_cases.for_build`.
- **Eine Test-VSB, die vor einer Änderung gepatcht wurde, trägt die alte Laufzeit.** Ein Fallmodul, das man von Hand mit
  `cases --patched Datei.VSB` startet, nimmt genau diese Datei. Nach einer Änderung an `tools/patch/script_*.s` und
  `node tools/patch/script_runtime.mjs --build ...` bricht das Laden eines Plugins dann mit Fehlercode 19 ab, oder die Fälle
  stürzen ab. Die Datei neu patchen, dann stimmt es wieder. `tools/verify-patches.mjs` patcht immer frisch.
- **Ein Block, den ein Fall in die Pattern-Bank im RAM schreibt, ist noch nicht geladen.** Erst auf ein anderes Pattern und
  zurück wechseln und das laufende Pattern gegen die Bank prüfen (`RBox` in `tools/emu/rec_chain_cases.py`).
- **Auf der blauen lädt eine Testkarte höchstens 64 Samples.** Bei mehr steht nach dem Start das Fenster der übersprungenen
  Samples, und MENU öffnet kein Menü, solange es offen ist. Fälle, die Tasten drücken, nehmen darum höchstens 64
  (`USER_MAX`, Beispiel `tools/emu/loadbar_synth_cases.py`).
- **CHAIN MODE ist auf dem leeren Flash aus.** Ein Fall mit CHAIN TO schaltet es vorher ein (`CHAIN_MODE` in
  `tools/emu/build_mode_cases.py`). Sonst wird nie gekettet, und der Fall ist auch mit einem Fehler in der Firmware grün.
- **Jede Warteschleife braucht eine Obergrenze.** Ohne sie gibt es keinen roten Fall: der Prüfteil läuft in CI bis ins
  Zeitlimit, und der Bericht nennt den Fall nicht.

### Tests

`npm test` überspringt den Prüflauf auch mit gesetztem `E2_VSB` und braucht
keine Python-Installation (ohne Python werden die Python-Tests übersprungen);
keine Firmware wird für CI geladen oder hochgeladen.
`npm run test:emu` führt nur die Emulator-Tests aus und braucht nur `E2_VSB`;
ohne sie scheitert er:

```sh
E2_VSB=/pfad/SYSTEM.VSB npm run test:emu
```

Mit `E2_STOCK_VSB` (Korgs eigene `SYSTEM.VSB` 2.02) laufen zusätzlich die Tests für das Original:
Boot bis zum Hauptbild, alle Startwege, Bedienfeld, MIDI nach dem Start und die Karten-Tests mit
`KORG/electribe sampler/`. Ohne die Variable werden sie übersprungen, sie sind nie Pflicht.
Dasselbe gilt für `E2_BLUE_VSB` (die `SYSTEM.VSB` der blauen Electribe 2): Build, Stellen, Boot bis zum Hauptbild
und Bedienfeld.

`npm run test:local` führt sie mit den übrigen Prüfungen aus und braucht `E2_VSB`
und `E2_PATTERNS`. Für die Boot-Tests die Flash-Teile in `E2_FLASH` angeben
(siehe "Die ganze Firmware starten"). Die Python-Tests ohne Firmware
(`test_server.py`, `test_fat32.py`, `test_sdcard.py`, `test_cardstore.py`,
`test_lcd.py` und weitere) laufen in `npm test`; `test_timer.py` und
`test_snapshot.py` brauchen die Firmware.

### Blackfin-Worker: QEMU oder GNU

Die Blackfin-Prüfungen brauchen einen gebauten Worker außerhalb des
Repositorys. Es gibt zwei, beide sprechen dasselbe Protokoll (BFIN9) und nehmen
dieselben Argumente:

```sh
tools/emu/.venv/bin/python tools/dsp/build_qemu.py ~/gelumpe-dsp/worker    # QEMU-Kern: qemu-bfin-worker
tools/emu/.venv/bin/python tools/dsp/build_blackfin.py ~/gelumpe-dsp/gnu   # GNU-Simulator: blackfin-worker
```

Standard ist der QEMU-Worker. Gewählt wird an einer Stelle,
`tools/emu/blackfin_worker.py`:

1. ausdrücklich: `--worker` bei `blackfin_cases.py` und `blackfin_swap_cases.py`,
   sonst `BFIN_WORKER` (Tests `tools/emu/test_blackfin_*.py` und
   `tools/dsp/qemu_worker_tests.sh`), jeweils der Pfad eines Workers;
2. sonst `qemu-bfin-worker` unter `GELUMPE_DSP` (Vorgabe `~/gelumpe-dsp`) in
   `worker/`;
3. sonst der GNU-Worker in `gnu/`, mit der Meldung, dass kein QEMU-Build da ist.

Die Resampling-Fälle der blauen laufen ebenfalls mit dem Worker, auf einer gepatchten blauen Datei:

```sh
PYTHONPATH=.:tools/emu:tools/patch tools/emu/.venv/bin/python tools/emu/blue_resampling_cases.py cases --patched BLUE.VSB
```

Das Wurzelverzeichnis des Repositorys (`.`) gehört in `PYTHONPATH`, weil das Modul `tools.patch.script_hooks` und
`tools.dsp` importiert; ohne es bricht der Start mit `ModuleNotFoundError: No module named 'tools'` ab (geprüft).
`--worker` wählt auch hier einen Worker.

Der Upload ist vom DSP-Start getrennt: `0xC0011AB8` bestätigt nur die SPI-Übertragung, ein kaputter Strom oder Workerfehler
meldet keinen Upload-Erfolg, die Bereitschaft prüft eine eigene begrenzte Diagnose ([Blackfin](hintergrund/blackfin.md#start-des-dsp)).
Der Bau des GNU-Workers auf macOS braucht die portable `sed`-Schreibweise und die System-zlib (ebenda, "Die beiden Simulatoren").

Ohne Worker werden die Tests übersprungen. `npm test` sucht keinen Worker; die
Worker-Tests laufen mit `tools/dsp/qemu_worker_tests.sh alle`. In der CI macht das
der Job `dsp` in `test.yml`, bei jedem Push auf `main` und `develop` und bei einem
Pull Request, der `tools/dsp/**`, `tools/emu/blackfin_*.py`,
`tools/emu/test_blackfin_*.py` oder die Action `dsp-worker` ändert. Ein
übersprungener Test, den `tools/dsp/qemu_gnu_only.txt` nicht nennt, lässt den Job
scheitern.

Scheitert ein Worker-Test lokal mit Status 1, in der CI aber nicht, zuerst den
lokalen Worker neu bauen: ein Worker aus älteren Quellen in `tools/dsp/` kennt
neuere Modi nicht (gemessen: ein Worker ohne SPORT-Eingang aus Datei gab bei
`configure_sport(input='file')` Status 1, neu gebaut grün).

`check.py` nimmt die Fälle mit dem ausgeführten DSP-Code mit, sobald ein Worker
gefunden wird: `blackfin_swap_cases.py` und `paint_osc_dsp_cases.py` auf rot und
Hacktribe, `blue_resampling_cases.py` auf der blauen, `native_ifx_quiet_cases.py`
auf allen drei. Die CI baut den QEMU-Worker dafür einmal je Stand von `tools/dsp/`
(`.github/actions/dsp-worker`, im Cache) und gibt ihn jeder Firmware, von der ein
solcher Fall gewählt ist (`DSP_CASES` in `tools/ci/firmware-matrix.mjs`). Sie setzt
immer `GELUMPE_DSP_REQUIRED`: dann plant `check.py` die Fälle auch ohne Worker, und
sie schlagen fehl, statt zu fehlen.

Lokal läuft der Fall wie in der CI, also mit den Ausnahmen des Patches für die
Startphase:

```sh
GELUMPE_DSP_REQUIRED=1 node tools/verify-patches.mjs --shard 1/1 --cases blackfin_swap_cases --output /tmp/swap.json SYSTEM.VSB
```

`--output` geht nur mit `--shard`. Wer `check.py` direkt aufruft, nimmt den
Befehl, den `tools/patch/apply.mjs` ausgibt: ohne dessen `--allow` und
`--allow-code` meldet `start_phase` jede Änderung des Patches in der Startphase
als Fehler, auch wenn alle `dspswap:*`-Prüfungen grün sind. Der Befehl endet mit
dem Platzhalter `[--flash dump.bin]`: weglassen oder ohne Klammern mit einem echten
Flash-Dump angeben, die Klammern sind keine Shell-Syntax.
Die `--allow`-Liste nicht in einer Shell-Variable weiterreichen: zsh teilt eine Variable ohne Anführungszeichen nicht in Wörter,
`check.py` bekommt die ganze Liste dann als ein Argument (geprüft mit `zsh -c`). Den Befehl so übernehmen, wie er ausgegeben wird.

Der QEMU-Worker rechnet die Befehle mit QEMU und lässt Geräte, Interrupts und
Zeit beim GNU-Simulator. Er liefert in Registern, ASTAT, Speicher und Takten
dieselben Ergebnisse wie GNU und ist schneller (Messung und Grenzen:
[QEMU als DSP-Kern](messungen/2026-11-16-qemu-dsp-kern.md)). Der GNU-Worker
bleibt Referenz für Vergleiche und Rückfall: `BFIN_WORKER=~/gelumpe-dsp/gnu/blackfin-worker`.
Auf Windows läuft der GNU-Worker nur in WSL2; den QEMU-Worker dort hat noch
niemand gebaut.

Den Leerlauf des DSP überspringt der QEMU-Worker, ohne dass sich ein Ergebnis ändert (`BLECH_IDLE_ANCHOR=0` schaltet das ab).
Last und Tempo des Workers allein misst `tools/dsp/worker_load.py` (`record`, `profile`, `time`, je mit `--help`). Beschreibung
und Zahlen: [Blackfin](hintergrund/blackfin.md#last-des-dsp-und-leerlauf-sprung).

Emulatorergebnisse sind keine Messung am Gerät. Als Beleg für die Gerätekarte
taugt allenfalls `derived:` mit dokumentierter Herleitung, sichtbar als
Emulatorbefund benannt; Gerätetests bleiben `measure:`.

## Lizenz

Das Python-Programm in `tools/emu/` steht unter GPL-2.0-only, der vollständige
Text liegt in [tools/emu/LICENSE](../tools/emu/LICENSE). Node-Testanbindung und
Editor bleiben AGPL-3.0-only. Beide sprechen über Dateipfad und einen kleinen
Ergebnisbericht miteinander, ohne gemeinsam genutzte Laufzeitobjekte. Die
Desktop-App, die Android-App und das Container-Image liefern Unicorn mit, die
Webseite nicht; aus dem Repository installiert man es selbst. Die Lizenztexte
zeigt die App unter Einstellungen > Quellen und Lizenzen (`site/licences.txt`),
den Quellcode von Unicorn trägt jedes Release und jede Beta als
`unicorn-<Version>-source.tar.gz`. Was im Prozess des Emulators läuft, darf nicht
unter GPL-3.0 stehen, weil Teile von Unicorn nur unter GPL-2.0 stehen. Version,
Herkunft und Lizenzgrenze stehen in [NOTICE](../NOTICE).
