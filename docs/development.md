# Entwicklung

Bauen, testen, den Emulator und den Patcher benutzen, die App bauen, ein Release
anlegen. Was der Editor tut und wie er prüft, steht in
[architektur.md](architektur.md).

Voraussetzung ist Node.js 20 oder neuer. Kern, Unit-Tests und Server haben keine
Abhängigkeiten. Die Browsertests brauchen Playwright mit dem installierten Chrome, der
[Emulator](glossary.md#emulator) Python 3.10 oder neuer mit Unicorn. Die Desktop-App verwendet auf macOS und Linux
einen nativen MIDI-Dienst. Beim Start mit `npm start` ist Chrome oder Edge auf einem
Desktopcomputer nötig (Web MIDI mit [SysEx](glossary.md#sysex), Safari kann das nicht). Unter Windows bleibt
die App vorerst bei Web MIDI.

Agenten arbeiten nach [AGENTS.md](../AGENTS.md), dort stehen die harten Regeln des Repos.

## Befehle

```bash
npm start            # Seite und beide Emulatoren (Electribe 2 und ESX-1) zusammen, der Link öffnet den Editor verbunden
npm run serve        # nur die Seite unter http://127.0.0.1:8737/
npm run emu          # nur den Emulator-Dienst starten
npm run emu:esx      # nur den Dienst der ESX-1 starten (docs/esx-emulator.md)
npm run setup:emu    # einmalig: Python-Umgebung mit Unicorn für den Emulator
npm run build:site   # dist/ für die App erzeugen
npm run build:codemirror   # site/vendor/codemirror.mjs neu bauen, nur nach einer Änderung an tools/codemirror-entry.mjs
npm run build:blech-patch   # BLECH-Patchdateien für ein Release bauen (siehe unten)
npm run build:sidecar   # beide Emulator-Dienste für die App einfrieren (siehe "Die App")
npm run verify:patches -- VSB...   # die Kopien des Patchers einmal prüfen, ihre Prüfsummen nach data/patches/verified.json (siehe unten)

npm test             # alle Tests, die ohne Hardware und ohne Korg-Daten laufen (Einheitstests)
npm run test:ci      # was die CI als Einheits- und Browserprüfung startet, siehe tools/test-runner.mjs
npm run test:e2e     # die Seite in Chrome gegen das simulierte Gerät
npm run test:emu     # Emulator-Tests, brauchen E2_VSB
npm run test:local   # Werksprüfungen mit eigenen Dateien, brauchen E2_VSB und E2_PATTERNS
npm run test:all     # Unit- und Browsertests nebeneinander, mit E2_VSB auch Emulator, mit ESX_FW_DIR auch ESX-1-Emulator
npm run app:dev      # die Desktop-App im Entwicklungsmodus (siehe "Die App")
npm run app:build    # die Desktop-App bauen
npm run release      # ein Release anlegen (siehe "Release")
```

In VS Code startet F5 `npm start` und öffnet den Editor unter http://127.0.0.1:8737 in Chrome
(`.vscode/launch.json`, `.vscode/tasks.json`).

## Auf Android (Termux)

Seite, Emulator und Tests laufen auch auf einem Android-Handy in [Termux](https://termux.dev). Gemessen auf einem
Galaxy S26 Ultra (arm64).

```bash
pkg install nodejs python cmake clang make   # Unicorn hat für Android kein fertiges Paket, das Setup baut es
pkg install x11-repo && pkg install chromium # nur für die Browsertests
npm ci
npm run setup:emu
npm start
```

- Termux im Vordergrund lassen: im Hintergrund und bei ausgeschaltetem Bildschirm gibt Android nur gedrosselte Kerne
  frei. Der Start der Firmware lief im Vordergrund mit 0,36 der Gerätezeit, im Hintergrund mit 0,07. Ein Wakelock
  hält das Handy wach, hebt die Drosselung aber nicht auf.
- Android beendet Termux, wenn zu viele Prozesse laufen ("signal 9"). In den Entwickleroptionen lässt sich die
  Einschränkung für untergeordnete Prozesse abschalten.
- Android zeigt die CPU-Last nicht. Die Lastprüfung vor den Tests achtet dort nur auf den freien Speicher.
- Die Browsertests nehmen Termux' Chromium, `E2E_CHANNEL` gibt es dort nicht.

## Im Container

`docker compose up --build` baut die Seite und beide Emulatoren in ein Abbild und
veröffentlicht sie auf der Schleife. Danach liegt der Editor unter
http://localhost:8737/ und verbindet sich selbst mit den Emulatoren auf 8740 (Electribe 2)
und 8741 ([ESX-1](glossary.md#esx-1)). Die drei Ports behalten ihre Zahlen, sonst findet die
Seite die Emulatoren nicht.
Das Abbild setzt `GELUMPE_HOST=0.0.0.0`, weil ein veröffentlichter Port den
Container an seiner eigenen Adresse erreicht und nie an 127.0.0.1 darin; ohne
die Variable lauschen die Dienste nur auf 127.0.0.1. Die Karte des Emulators liegt
im Ordner `SD` neben `docker-compose.yaml` (im Container `/SD`, die Dateien unter
`SD/card/KORG/...`), der Flash im Volume `gelumpe`; ein neuer Container behält beide.
Ebenso liegt die [SmartMedia](glossary.md#smartmedia)-Karte der ESX-1 im Ordner `SM` (im Container
`/SM`, die Dateien unter `SM/card/`) und ihr NAND im Volume `gelumpe`.
Beide Ordner vor dem ersten Start selbst anlegen (`mkdir SD SM`): legt Docker sie an,
gehören sie root, und die Emulatoren im Container (Nutzer `node`, UID 1000) können nicht
hineinschreiben. Wer den Container schon ohne die ESX-1 betrieben hat, legt `SM` vor dem
nächsten `docker compose up` an; hat Docker den Ordner schon angelegt, gibt `sudo chown 1000:1000 SM`
ihn dem Nutzer des Containers. Sonst endet der Dienst der ESX-1 gleich nach dem Start
("Kartenordner: ...") und wird immer wieder neu gestartet (`tools/start.mjs`). Den
[SH-3](glossary.md#sh-3)-Kern der ESX-1 baut das `Dockerfile` in einer eigenen Stufe mit gcc und
legt nur die Bibliothek neben `sh3.c` ([Bauen](esx-emulator.md#bauen)); das Abbild hat keinen
Compiler und keine Firmware. Der Editor hat keine
Anmeldung, deshalb bleiben alle drei Ports auf 127.0.0.1. Ohne Docker gilt `npm start`
wie oben.

Den Zustand zeigt `docker compose ps`: das Abbild hat einen Healthcheck auf die
Seite (`Dockerfile`), gesund heißt also, dass die Seite unter Port 8737 antwortet.
Die Emulatoren gehören nicht dazu, sie laufen erst, wenn jemand am Editor ein Gerät
einschaltet.

Ein Release legt dasselbe Abbild auch in GitHubs Paketregister ab, für linux/amd64
und linux/arm64 (`.github/workflows/docker-image.yml`, von `release.yml`
aufgerufen): `ghcr.io/kuhlerbuhler/kuhlers-gelumpe:X.Y.Z` und dazu `:latest`. Den Namen
trägt `docker-compose.yaml` schon bei `image`, deshalb reichen
`docker compose pull` und danach `docker compose up`, ohne dass du selbst baust.
`docker compose up --build` baut auch dann aus diesem Ordner, wenn das Abbild
schon liegt; ein selbst gebautes trägt denselben Namen, ein späteres `pull`
ersetzt es. Die Ordner `SD` und `SM` bleiben in beiden Fällen nötig, denn die Karten liegen in
keinem Abbild.

Eine bestimmte Version statt `:latest` nimmt `GELUMPE_IMAGE`, etwa
`GELUMPE_IMAGE=ghcr.io/kuhlerbuhler/kuhlers-gelumpe:X.Y.Z docker compose pull`. Die
Variable gilt für `pull` und `up`; in einer `.env` neben `docker-compose.yaml`
steht sie für beide. Von Hand (Actions, "Container image", mit einem Tag) lässt
sich ein Abbild neu bauen; `:latest` wandert dabei nur mit, wenn "latest"
angehakt ist.

## Hinter einem Proxy

Ein Reverse Proxy auf demselben Rechner (Caddy, nginx, Traefik) erreicht den
Container unter 127.0.0.1:8737. Setz `GELUMPE_PUBLIC_ORIGIN` auf die Adresse,
unter der er die Seite ausliefert, etwa `https://blech.example`, und leite dort
alles an 127.0.0.1:8737 weiter, mit dem `Host`-Kopf der Anfrage. Dann liegt der
Emulator unter demselben Ursprung wie die Seite, im Pfad `/emu-service`, und der
Browser braucht nur diesen einen Port. Ohne die Variable spricht die Seite den
Emulator weiter unter 127.0.0.1:8740 an, was nur auf dem eigenen Rechner geht,
und `/emu-service` gibt es nicht. Der Dienst der ESX-1, den `npm start` daneben
startet, liegt ebenso unter `/esx-service` (ohne die Variable unter
127.0.0.1:8741), und `/emu.json` trägt seinen Schlüssel als `esx`.

Beide Pfade nehmen nur Anfragen der Seite unter `GELUMPE_PUBLIC_ORIGIN` an: ein
`Origin` von einer anderen Adresse bekommt 403. Bei Aufrufen, die der Browser
ohne `Origin` schickt, also den Lesezugriffen und dem Bildschirmstrom, gilt das
Gleiche für einen Aufruf von einer anderen Website.

Trotzdem gilt: wer die Seite erreicht, bekommt über `/emu.json` die Schlüssel
und damit beide Emulatoren, denn weder Editor noch Emulatoren haben eine Anmeldung.
Ein Passwort oder eine Regel auf Adresse oder Netz im Proxy ist deshalb Pflicht,
bevor die Seite von außen erreichbar ist.

Läuft der Proxy in einem eigenen Container, gib den Port gar nicht erst nach
außen: er landet im gemeinsamen Docker-Netz, erreicht den Dienst dort als
`gelumpe:8737`, und im Netz bleibt es bei `GELUMPE_HOST=0.0.0.0`. Eine
Veröffentlichung wie `8737:8737` legt den Editor ohne Anmeldung auf alle
Schnittstellen.

Für die Electribe am USB-Kabel braucht die Seite einen sicheren Ursprung, also
HTTPS oder localhost: über `http://blech.example:8737` bietet der Browser kein
Web MIDI an. Patcher und Prüfsummen gehen auch dort, `src/firmware.mjs` rechnet
SHA-256 dann selbst. Das Zertifikat für die Adresse besorgt der Proxy.

Die Seite auf einem Handy im selben WLAN ansehen:
`GELUMPE_HOST=<Adresse des Rechners> node tools/serve.mjs 8760`, dann am Handy
`http://<Adresse des Rechners>:8760/` öffnen. Der Emulator läuft so nicht mit.

## Tests

Es liegen nie Korg-Daten im Repo. Alle Testdaten werden gebaut (`test/helpers.mjs`):
`makeImage()` baut ein leeres Firmware-Abbild in Originalgröße mit Records an den echten
Adressen, `makeRecord()` einen FX-Record mit Füllbytes überall, wo nichts verstanden ist,
damit unberührte Bytes auffallen, dazu Backup-Datei und Pattern-Puffer.

| Ebene | Gegen | Befehl |
|---|---|---|
| Einheit, Karte, Umrechnungen, Regeln, Patcher, Plugin-Compiler | gebaute Testdaten | `npm test` |
| Oberfläche bis zum Senden | statische Seite mit Web-MIDI-Ersatz, Playwright | `npm run test:e2e` |
| Emulator, Patches, virtuelle Karte | eigene Firmware, eine [VSB](glossary.md#vsb) (`E2_VSB`) | `npm run test:emu` |
| ESX-1-Emulator mit Firmware | eigene Firmware der [ESX-1](glossary.md#esx-1), ihre drei Dateien (`ESX_FW_DIR`) | `ESX_EMU_REQUIRED=1 node --test test/esx-emu.test.mjs test/esx-emulator.test.mjs test/esx-emulator-service.test.mjs test/esx-emulator-update.test.mjs` |
| Werksprüfungen | eigene Dateien (`E2_VSB`, `E2_PATTERNS`) | `npm run test:local` |
| am Gerät | Anleitungen in [geraetetests/](geraetetests/README.md) | von Hand |

Alles außer den letzten vier Zeilen läuft in CI (`.github/workflows/test.yml`): die Einheitstests
in zwei, die Browsertests in vier Teilen nebeneinander (`--test-shard`), die Prüfungen `unit` und
`browser` fassen die Teile zusammen. Ändert ein Pull Request nur Markdown oder andere
Workflows, laufen nur die Einheitstests, die Dokumente lesen, und keine Browsertests (ausgenommen
`DESIGN.md`, `docs/plugins*.md` und `third_party/`, die die Seite und die Tests lesen).
Die Zeile "ESX-1-Emulator mit Firmware" läuft dazu im Workflow "Verify patches" (Job `verify-esx`), mit Korgs drei
Dateien der ESX-1 aus Secrets: bei einem Pull Request, der etwas ändert, woraus diese Prüfung besteht, bei einem Push
nach `develop`, dessen Pull Request nicht schon dieselben Dateien geprüft hat, und vor jedem Release (unter [Release](#release), "Geprüfte Kopien").
Ein Browserteil startet über `tools/ci/e2e-retry.mjs`: fehlgeschlagene Tests laufen im selben Job
einmal neu. Besteht ein Test dann, bleibt der Job grün und eine Warnung nennt ihn; scheitert er
zweimal, ist der Job rot. Mehr als fünf Fehler laufen nicht neu.

`npm run test:e2e` startet die Testdateien nacheinander, damit nicht
für jeden CPU-Kern eine eigene Chrome-Instanz um denselben Rechner konkurriert.

Jeder lokale Testlauf (`npm test`, `test:e2e`, `test:all`, `test:emu`, `test:local`, `verify:patches`, `check.py`, `menu_cases.py` und die übrigen `*_cases.py`) prüft zuerst die Auslastung (`tools/load-gate.mjs`) und startet nicht, solange die CPUs über eine Stichprobe von 2 s zu mindestens 80 % ausgelastet sind oder weniger als 10 % Speicher frei sind. Er meldet das in einer Zeile, prüft alle 15 s neu und bricht nach 20 Minuten mit Fehlercode ab. `GELUMPE_LOAD_GATE=off` überspringt die Prüfung, `GELUMPE_LOAD_MAX` (Anteil der CPU-Zeit, 0,8; ab 1 sperrt sie nie), `GELUMPE_LOAD_WAIT` (Sekunden) und `GELUMPE_LOAD_POLL` (Sekunden) stellen sie ein. In CI (`CI` gesetzt) entfällt sie, und verschachtelte Läufe warten nicht doppelt (`GELUMPE_LOAD_GATE_PASSED`). Direkt gestartetes `node --test` ist nicht abgesichert, dafür `node tools/load-gate.mjs node --test ...` voranstellen. Ebenso ungeschützt sind `cases()` eines Fallmoduls, aus Python aufgerufen (die Prüfung steht nur in seinem `main()`), und `python -m unittest tools/patch/test_*.py`: vorher die CPU-Auslastung ansehen oder `node tools/load-gate.mjs` voranstellen.

Auf macOS zählt das Lastmittel auch wartende Threads und kann hoch sein, obwohl `top` viel freie CPU zeigt. Darum misst die Prüfung die CPU-Zeit (`os.cpus()`). Für Zeitmessungen die freie CPU aus `top` ansehen (über etwa 70 %),
den Wert zum Lauf notieren und dann `GELUMPE_LOAD_GATE=off` setzen. Lange Läufe brauchen einen wachen Rechner: schläft der Mac
(Deckel zu), laufen Zeitgrenzen über die Schlafzeit ab und der Lauf bricht ohne Fehler im Code ab (gemessen, Ruhezustand im
`pmset -g log`). Deckel offen lassen oder `caffeinate -i` voranstellen.

Bei hoher Rechnerlast die Testdateien einzeln und die Python-Läufe begrenzt starten:

```bash
GELUMPE_JOBS=2 node --test --test-concurrency=1 "test/*.test.mjs"
node --test --test-concurrency=1 --test-timeout=300000 "test/e2e/*.e2e.mjs"
```

Die Befehle nacheinander ausführen. `GELUMPE_JOBS` setzt sowohl die Python-Läufe je
Testdatei als auch die Worker eines Emulator-Pools. Mit `1` laufen sie jeweils einzeln;
ohne gültige positive ganze Zahl nutzt der Node-Teststarter die Hälfte der CPU-Kerne,
mindestens zwei.

Eine geöffnete Seite gleitet erst an ihren Platz. Ein Browsertest, der auf Koordinaten klickt oder zeichnet, schaltet die
Bewegung vorher ab: `page.emulateMedia({ reducedMotion: "reduce" })`. Zu warten, bis ein Element stillsteht, reicht nicht (gemessen).

`--test-timeout` gilt je Datei: `patcher.e2e.mjs` allein braucht in CI rund 160 s, deshalb 300 s.

Die nativen Python-Tests bauen die Laufzeit einmal je Prozess (`hook_runtime()` in
`tools/patch/test_script_hooks.py` ist gecacht). Ein Bau dauert rund 5 s; ein Test, der sie je
Methode neu baut, bringt `script-runtime*.test.mjs` in CI über die 300 s je Datei.

Scheitert ein `verify`-Teil in CI schon beim Herunterladen der Firmware-Originale
(Zeitüberschreitung), ist das kein Fehler im Code: erst den Job neu starten, dann suchen.
Dasselbe gilt, wenn `native-midi (macos-latest)` nach rund 30 s ohne Fehlerzeile hängen bleibt.

Die Python-Tests unter `tools/patch/` sind `unittest`, `pytest` ist nicht in der Umgebung:

```bash
cd tools/patch && PYTHONPATH=. ../emu/.venv/bin/python -m unittest test_script_hooks test_script_objects test_card_gate test_script_card
```

Die Unit-VM dieser Tests hat nur Code und RAM, keine GPIO-Seite und keinen Flash. Ruft die Laufzeit beim Start
Firmware-Funktionen oder Register (Kartenschalter, `FLASH_GET` `0xC0029A40`, `FLASH_READ` `0xC0029A74`), braucht der
Test eine gemappte Seite oder einen Stub (Beispiel `test_script_card.py`).

Eigene Dateien:

```bash
E2_VSB=/pfad/SYSTEM.VSB E2_PATTERNS=/pfad/backup.e2sallpat npm run test:local
```

Ohne die Variablen werden die Tests mit eigenen Dateien in `npm test` übersprungen.
`npm run test:local` schlägt ohne sie fehl, damit ein Kriterium, das sich darauf stützt,
nicht mit null ausgeführten Tests besteht. `npm run test:emu` braucht nur `E2_VSB`; mit
`E2_STOCK_VSB` (Korgs eigene `SYSTEM.VSB` 2.02) laufen auch die Tests für die Original-Firmware, ohne
sie werden diese übersprungen; ebenso `E2_BLUE_VSB` (die blaue Electribe 2) für `test/emulator-blue.test.mjs` und
`ESX_FW_DIR` (ein Ordner mit den eigenen `.BFS`, `.BSS` und `.BDS`) für die Firmware-Tests des
[ESX-1-Emulators](esx-emulator.md#tests); `ESX_EMU_REQUIRED=1` macht sie zur Pflicht, `test:all` setzt es mit
`ESX_FW_DIR`. Für
Tests, die auf einem echten Flash-Abbild aufsetzen, gibt es `E2_FLASH`. In CI stellt
`E2_ARM_REQUIRED` sicher, dass die ARM-Prüfungen laufen, und `.github/workflows/esx-firmware-check.yml` setzt
`ESX_FW_DIR` (der Ordner `$RUNNER_TEMP/esx` mit den drei Dateien aus den Secrets) und `ESX_EMU_REQUIRED=1`.

`test/script-runtime.test.mjs` wendet die Laufzeit der Hacktribe auf `E2_VSB` an. Zeigt `E2_VSB` auf die rote oder
blaue Datei, schlägt sein erster Test fehl; das ist kein Regress. Dafür `E2_VSB` auf die Hacktribe-Datei stellen und
`E2_STOCK_VSB` und `E2_BLUE_VSB` für die anderen nehmen.

Den Firmware-Test dieser Datei (`fault-status`, er startet `tools/emu/script_cases.py`) führt kein CI-Job aus: `unit` setzt
kein `E2_EMU_REQUIRED`, `npm run test:emu` nimmt die Datei nicht mit, und `firmware-check.yml` startet nur die Tests der
Effektsammlung, der Startphase und des Boot-Menüs. `npm run test:local` nimmt ihn mit. Allein je Firmware starten (rund 4 Minuten je
Firmware, gemessen an Hacktribe, rot und blau):

```bash
E2_EMU_REQUIRED=1 E2_VSB=<original> node --test --test-name-pattern fault-status test/script-runtime.test.mjs
```

Anders als der erste Test der Datei nimmt dieser jede der drei 2.02 als `E2_VSB` (gemessen).

Browsertests mit Animation oder Hänger-Wächter (`test/e2e/background.e2e.mjs`, `discord.e2e.mjs`) pausieren die Uhr:
`page.clock.install({ time })` allein lässt die Zeit real weiterlaufen, und auf einem ausgelasteten Rechner löst ein
echtes spätes Bild den Wächter aus. Mit `page.clock.pauseAt(...)` steht die Uhr zwischen den Schritten, `runFor` und
`fastForward` bewegen sie. Chrome auf macOS gibt halbtransparente Pixel eines Canvas nach dem ersten Auslesen um einen Wert
verschoben zurück, wenn der Kontext nicht `willReadFrequently` trägt (`site/design/bg.js` setzt es).

Zwei Dokumentations-Tests halten das Repo sauber: `test/docs.test.mjs` prüft tote
Links, absolute Benutzerpfade, Namen und Gedankenstriche in `README*`, `AGENTS.md` und
`docs/`. `test/map.test.mjs` prüft die Belege der Gerätekarte, auch dass jede Messung,
auf die ein Eintrag zeigt, als Datei in `docs/messungen/` liegt.

Zwei Tests zählen die Änderungen des Runtime-Patches fest: `test_public_patch_manifest` in
`tools/patch/test_script_hooks.py` prüft die Zahl der Einträge in `startPhase`, und
`test/script-runtime.test.mjs` prüft `runtime.changes.length` samt Kommentar. Jede neue
Hakenstelle ändert beide Zahlen; sie gehören in denselben PR, sonst wird die Unit-CI rot.
Liest BLECH-Code ein neues Hardware-Register, braucht `tools/patch/test_script_vm.py`
dessen Seite in der Speicherliste (so wie `0x01C40000` für die MMC), sonst stürzen die
nativen VM-Tests beim Lesen ab.
Läuft eine neue Routine schon in der Startphase (wie `card_call`), braucht sie dazu ein Paar
in der Liste der Spannen in `test_public_patch_manifest`. Der Plugin-Pool liegt über dem
Abbild (`0xC276F000`); Testmaschinen, die die Laufzeit ausführen, mappen ihn selbst (etwa
`tools/patch/test_script_hooks.py`). Zieht der Pool um, zieht die Abbildung mit.

Kommt ein BLECH-SysEx-Befehl oder ein INFO-Flag dazu, gehören die Zahl der belegten Bytes
und die Liste der Konstanten in `test/blech-sysex.test.mjs` in denselben PR, sonst wird die
Unit-CI rot. `data/patches/sample-swap.json` ist aus `tools/patch/sample_swap.py` gebaut und
eingecheckt: nach jeder Änderung dort neu bauen
(`python3 tools/patch/sample_swap.py --vsb SYSTEM.VSB --out data/patches/sample-swap.json`),
`test/sample-swap.test.mjs` vergleicht den Neubau mit der Datei.

Verschiebt eine Änderung den Code der Laufzeit, können in `tools/emu/dev_mode_cases.py` die Fälle
`hot_text_on` und `hot_text_off_refused` rot werden, oft nur auf Korg rot: ein Menütext liegt dann in einem
Bereich, den `data/dev-closed.mjs` sperrt. Die Liste kommt aus aufgezeichneten Spuren eines älteren Baus, und
`sysex_trace.py closed --check` vergleicht sie nur mit diesen Spuren, nicht mit dem neuen Bau. Vor dem Push
`dev_mode_cases.py cases --patched <VSB> --only 2` auf Korg rot und Hacktribe laufen lassen. Ist es rot, mit
`tools/emu/sysex_trace.py` die Spuren `sysex` und `flash` für beide neu aufnehmen, dann `sysex_trace.py closed`,
die `blech-sysex`-Patches neu bauen und `node tools/patch-layout.mjs --write`.

### Prozesse und Ordner eines Testlaufs

Nach einem Testlauf bleibt nichts zurück, auch wenn er abgebrochen wird. Die Tests tragen
jeden Kindprozess und jeden temporären Ordner in `test/support/lifetime.mjs` ein und
räumen beides beim Beenden auf, auch bei SIGINT, SIGTERM, SIGHUP und einem Timeout mitten
im Start. SIGKILL fängt Node nicht ab, deshalb beobachtet die Python-Seite ihren
Elternprozess (`tools/emu/lifetime.py`) und endet innerhalb einer Sekunde nach ihm: der
Dienst über `--parent-pid`, Werkzeuge wie `check.py` über `GELUMPE_PARENT_PID`,
Pool-Worker über den Prozess, der den Pool gestartet hat. Der Ordner, den der Dienst
für einen Test selbst anlegt, läuft mit `--ephemeral` und verschwindet dann ebenfalls.
`test/orphans.test.mjs` hält das fest, ohne Firmware und ohne Unicorn.

### Laufzeit der Tests

Ein kompletter Lauf mit eigener Firmware (`test:local`) dauert kalt einige Minuten, warm unter einer Minute. Das tragen diese Mechanismen:

- **Boot-Snapshot.** Ein Boot der Firmware bis zum Hauptbild kostet rund 2 CPU-Sekunden. `Machine.snapshot` und `from_snapshot`
  (`tools/emu/bootcache.py`) halten CPU-Kontext, nicht leere RAM-Seiten und Modellzustand und stellen ihn in 0,06 s wieder her,
  bit-identisch (`test_snapshot.py`). Der Schlüssel besteht aus Firmware, Flash, gehaltenen Tasten, Gerätezeit und dem Quelltext
  des Modells (`machine.py` und was es importiert, nicht die Fälle). Die ESX-1 merkt sich ihre Starts genauso
  (`tools/esx/emu/bootcache.py`, [esx-emulator.md](esx-emulator.md#boot-snapshots)), in denselben Ordnern (`boot/`,
  `power-on/` unter `GELUMPE_CACHE_DIR`); Ort, Lesen, Schreiben und Aufräumen teilen sich beide in `tools/emu/cachefiles.py`.
- **Snapshot mit Karte.** `bootcache.power_on` merkt sich den ersten Lauf ab dem Einschalten samt Karte, Netzteil und allem,
  was der Fall vorher gesetzt hat, und startet jeden gleichen Lauf daraus. Ein Fall, der vorher einen Haken setzt oder eine
  Methode umhängt, läuft frisch. Damit eine Karte bei jedem Lauf gleich aussieht, steht die Uhr, mit der `fat32` Dateien und
  Volume-ID datiert, während eines Tasks auf dem 1. Januar 2026 (`parallel.CARD_CLOCK`).
- **Nebeneinander.** `tools/emu/parallel.py` verteilt unabhängige Boots auf Prozesse. Standard: Kerne minus einer (mindestens 1),
  2 bei einem Lastmittel über der Kernzahl, 1 bei über der doppelten Kernzahl. `GELUMPE_JOBS` überschreibt das.
  In der Android-App sind es Interpreter im Prozess des Dienstes statt eigener Prozesse. Starten die Helfer nicht, läuft alles
  nacheinander in einem Prozess, und das Protokoll sagt es. Die Emulator-Tests starten ihre Python-Läufe über `test/support/spawn.mjs`, ohne den
  Event-Loop zu blockieren.
- **Gemerkte Ergebnisse je Task.** `check.py` und `menu_cases.py cases` merken sich das Ergebnis jedes Tasks (eine Gruppe von
  Fällen oder ein Boot) mit den Dateien, die er benutzt hat (`tools/emu/taskcache.py`): den Quelltext jedes geladenen Moduls und
  jede geöffnete Datei, auch `data/synth-map/*.json`. Ein späterer Lauf nimmt es nur bei gleicher Firmware, gleichem Flash und
  gleicher Basis und solange jede dieser Dateien noch denselben Inhalt hat. Eine geänderte Firmware ist eine andere Eingabe,
  dann läuft alles. Die längsten Tasks starten zuerst (Dauer vom letzten Lauf). **Das ändert, was ein grüner Lauf bedeutet:** für
  unveränderte Eingaben und Dateien wird die Antwort des letzten echten Laufs wiederverwendet. `mfx_cases.py` und
  `splash_cases.py` merken sich ihr Ergebnis je Eingabedateien und Quelltext aller `.py`-Dateien in `tools/emu` und
  `tools/patch`. Die Dateien liegen in `~/.cache/gelumpe` (`GELUMPE_CACHE_DIR`), enthalten Firmware-RAM und nie im Repo.
  Die Prüfung der ESX-1 (`tools/esx/emu/check.py`, [esx-emulator.md](esx-emulator.md#startphase-und-prüfung-vor-dem-export))
  merkt sich ihre Tasks mit demselben `taskcache.py`; die Variablen `ESX_*` gehen wie `E2_*` in den Schlüssel.
  **Alles frisch:** `GELUMPE_CACHE=off` schaltet Snapshots und gemerkte Ergebnisse ab. `check.py` löscht höchstens einmal am Tag
  Dateien, die 7 Tage weder geschrieben noch gelesen wurden (`GELUMPE_CACHE_DAYS`, 0 behält alles).
- **Dienst ohne Echtzeit-Bremse** nur für Tests (`server.py --unthrottled`). Die Tests warten in Gerätezeit statt in
  Wanduhrzeit (`settle(ms)` in `test/support/emu.mjs`).
- **Browsertests und Rettungsfälle** laufen als je drei dünne Dateien um dieselbe Suite nebeneinander.

Die normalen Testbefehle benutzen `tools/test-runner.mjs`. Es laufen höchstens zwei Testdateien gleichzeitig; Python-Prozesse und
deren Worker teilen sich den verfügbaren Kernanteil. Ein ausdrücklich gesetztes `GELUMPE_JOBS=1` bleibt bei einem Prozess. Höhere
Werte werden auf das Budget begrenzt. `test:all` teilt das Budget zwischen Unit- und Browserprüfungen und führt sie auf einem
Rechner mit nur einem Kern nacheinander aus.

Der volle Check einer BLECHTRIBE-Kopie (`check.py` ohne `--quick`) ist mit Abstand der längste Lauf. Die längste Gruppe darin
ist `sysex_cases` mit den Dateien und Samples über die DIN-Leitung (Gerätezeit bei 3,1 KB/s).

## Emulator

Der optionale ARM-Emulator ist ein eigenes Python-Werkzeug (`tools/emu/`, GPL-2.0, siehe
[NOTICE](../NOTICE)). Installation, Dienst, Karte und Flash stehen in
[emulator.md](emulator.md). Warum er schnell genug läuft und wie der DSP-Worker beschleunigt wird:
[Tempo des Emulators](emulator.md#tempo-des-emulators). Befunde zum DSP-Worker: [Blackfin](hintergrund/blackfin.md).
Der Emulator der ESX-1 mit eigenem [SH-3](glossary.md#sh-3)-Kern liegt in `tools/esx/` und steht in [esx-emulator.md](esx-emulator.md).
Sein Dienst (`tools/esx/emu/server.py`) hört auf Port 8741 und nimmt seinen Schlüssel aus `ESX_EMU_TOKEN`, wie der der
Electribe 2 auf 8740 mit `E2_EMU_TOKEN`; was bei beiden nicht vom Gerät abhängt, steht in `tools/emu/http_service.py`
([Der Dienst](esx-emulator.md#der-dienst)). In der Seite läuft er mit `npm start`, allein startet ihn `npm run emu:esx`
([Start](esx-emulator.md#start)); die App und der Container starten ihn neben dem der Electribe 2 ([Die App](#die-app),
[Im Container](#im-container)).

Code in einem Haken verschiebt die Phase aller späteren Bilder. Ein zeitkritischer Fall kann deshalb auf nur einem Build
rot werden. Erst den Build ohne die Änderung prüfen: ist der grün und reicht eine etwas längere Wartezeit, die Wartezeit
erweitern und begründen. LEDs, die sich bewegen (Regenbogen-Meter), mit `steady_leds()` lesen, nie mit einem einzelnen
`leds()`.

## Patcher

Der Patcher baut aus Patch-Dateien eine geänderte SYSTEM.VSB. Format, Haken, Prüfungen und
Notschalter stehen in [patcher.md](patcher.md). Von der Befehlszeile:

```bash
node tools/patch/apply.mjs --vsb SYSTEM.VSB --patch BLECH.patch --out BLECH.VSB
```

Der eigene Assembler `tools/patch/arm.py` (der [Patcher](glossary.md#patcher) baut damit die Patches) kennt bei Speicherzugriffen nur `ldr`, `ldrb`, `str` und `strb`, kein
`ldrh`/`strh`: Zustandsfelder der Laufzeit daher als Wort oder Byte anlegen. Zeichenliterale kennt er nicht: `#'0'`
wird ohne Fehler zur Zahl 0 (`#'7'` zu 7), nicht zum ASCII-Code; `#0x30` schreiben. Auch `.hword` fehlt, dafür `.word`
oder `.byte`.

## Werkzeuge nach Ordner

| Ordner | Inhalt |
|---|---|
| `bin/` | Befehlszeile `e2` ([linter.md](linter.md)) |
| `src/` | Kern: Karte, Pattern, Protokoll, Planer, Sender, Sitzung, Linter, Simulation, Patcher; läuft im Browser (außer `node.mjs`) |
| `data/` | Karte (`map/`), Befunde, Gerätefreigabe, Patches, Plugin-Vertrag |
| `site/` | die Seite (`app/`), das Design (`design/`), der gebaute Editor CodeMirror (`vendor/`, [NOTICE](../NOTICE)) |
| `tools/emu/` | Emulator: Maschine, Dienst, virtuelle SD, Prüfläufe |
| `tools/patch/` | Patches (ARM-Code, Haken, Plugin-VM) und ihre Python-Tests |
| `tools/esx/` | ESX-1: Emulator mit SH-3-Kern, Dienst, Startphase und Prüfung vor dem Export (`emu/`), Assembler (`patch/`) und ihre Python-Tests ([esx-emulator.md](esx-emulator.md)) |
| `tools/device/` | Werkzeuge am echten Gerät: Flash lesen, LEDs, Bildschirm, FatFs-Sonde |
| `tools/release*.mjs`, `tools/set-version.mjs` | Release |
| `tools/alsa-sysex.*` | Linux-Sender für große SysEx-Nachrichten ([alsa-sysex.md](../tools/alsa-sysex.md)) |
| `src-tauri/` | die Desktop-App |
| `assets/` | App-Icon, BLECHTRIBE-Startbild und -Klänge ([README](../assets/blechy/README.md)) |

Browser-Regel: alles in `src/` außer `node.mjs` läuft im Browser. Keine `node:`-Importe
außerhalb von `src/node.mjs`, `bin/`, `tools/` und `test/`.

## Startseite

`site/app/start.mjs` entscheidet, welche der zwei Ansichten aus `index.html` die Startseite zeigt. Beide stehen
fest im HTML (mit `data-i18n`) und werden per `hidden` umgeschaltet. Darüber steht in beiden der Hero
(`#cee-start-hero`): Titel, ein Satz und zwei Knöpfe ("Was ist das hier?" gleitet zu den Karten, ohne den Hash zu
ändern, und gibt es nur im Willkommen; der zweite holt die App oder führt zum Patcher), daneben die schräge
Emulator-Electribe (`img/start/electribe.webp`), auf deren Display Blechy tanzt; ihre Power-Taste schaltet ihn aus und
wieder an.

Der Titel hat mehrere kurze Sätze (`start.title.*`). Beim Öffnen der App zeigt er immer "Wir bauen die Electribe 3.
Gemeinsam.", bei jedem weiteren Besuch der Startseite den nächsten (`titleTurns` in `site/app/start-hero.mjs`). Nur
der gezeigte Satz nimmt Platz ein, der Text darunter schließt direkt an. Jeder Satz kommt in Teilen herein: der Text
steigt auf, der blaue Teil (`<em class="cee-start-hl">`) leuchtet auf. Ein Satzzeichen direkt hinter dem blauen Teil
gehört mit ins `<em>`, sonst kann es allein in die nächste Zeile rutschen. Screenreader hören nur den ersten Satz
(`aria-label` der Überschrift, `start.title.label`), die anderen sind `aria-hidden`. Mit wenig Bewegung
(`html[data-motion="reduce"]`) steht der Satz sofort da.

`site/app/start-hero.mjs` bewegt Blechy: er steht am Ende des Satzes, fährt beim Scrollen mit, bis er die
Bildschirmmitte erreicht, fällt dann drehend auf die erste Karte unter ihm (im Willkommen eine Feature-Karte, in der
Schaltzentrale die Karte des Geräts) und bleibt dort stehen. Er hängt am `body` und verschwindet,
sobald die Seite versteckt ist. Mit wenig Bewegung laufen keine Animationen, Blechy fällt ohne Drehung.

- **Willkommen** (`#cee-start-welcome`) für einen ersten Besuch: unter dem Hero die Karten "Das steckt im GELUMPE"
  und "Zukünftige Ideen", die Installationsschritte, Hilfe. Hängt eine Electribe ohne BLECHTRIBE dran, sagt eine
  Zeile im Hero das (rot oder blau, Korg-Version).
- **Schaltzentrale** (`#cee-start-hub`), sobald BLECHTRIBE auf dem Gerät ist, eine Firmware im Emulator liegt oder
  der Merker `cee.start.done` in `localStorage` steht. Der Patcher setzt ihn beim Speichern oder Senden. Beim ersten
  Start ohne Merker zählen Spuren aus 1.4.x einmal mit (`cee.area` außer `start`, `cee.changelog.seen`,
  `cee.scripts.v1`).

Oben in der Schaltzentrale stehen "Dein Gerät" und "Probier mal" (`site/app/start-try.mjs`): bei jedem Öffnen der
Startseite abwechselnd ein Plugin aus `data/script/presets.mjs` und ein Effekt aus `data/fx/catalog.mjs`, der letzte
Eintrag steht in `localStorage` (`cee.start.try`). Ein Klick öffnet die Seite des Plugins oder Effekts. Ein Plugin
zeigt sein Display, ein Effekt ein gezeichnetes Bild nach seinem ersten Baustein; ein Effekt mit einem neuen Baustein
braucht einen Eintrag in `SHAPES`, sonst wird `test/start-try.test.mjs` rot.

Die Schaltzentrale liest vom Gerät nur: erst die BLECHTRIBE-Version (16 Bytes RAM an `0xC014FCF0`, Patch
`blech-version`), dann rot oder blau (Flash). Jeder Lesevorgang wartet höchstens `READ_WAIT` (8 s), danach steht
"Version unbekannt". Die Version wird mit `RELEASE_NOTES[0].version` verglichen: älter gibt den Update-Hinweis und
die Update-Karte zuerst, gleich "Aktuell", neuer "Neuer als diese App". "Neu in dieser Version" sind die ersten drei
Punkte aus `RELEASE_NOTES[0]`. Die Installationsschritte gibt es nur einmal im DOM: in der Schaltzentrale wandern sie
in die eingeklappte "Installationsanleitung".

Tests: `test/start-view.test.mjs` (Entscheidung, Versionen, Merker), `test/start-try.test.mjs` (Probier mal), `test/start-hero.test.mjs` (Blechys Fall,
Reihenfolge der Titelsätze), `test/e2e/start.e2e.mjs` (beide Ansichten mit dem Hero, Titelwechsel und wenig
Bewegung, Blechy und der Knopf zu den Karten, Gerät mit älterer, gleicher und neuerer Version).

## Die App

Eine Desktop-App (Tauri v2) um dieselbe Seite. Sie startet beide Emulator-Dienste selbst, den der
Electribe 2 und den der [ESX-1](esx-emulator.md#der-dienst), jeden mit freiem Port, frischem Token und
einem Wächter, der ihn nach einem Ende auf demselben Port neu startet, und beendet sie beim Schließen.
Die Seite bekommt beide Links in der Adresse (`#emu=<Port>:<Schlüssel>&esx=<Port>:<Schlüssel>`).
Karte und Flash, SmartMedia-Karte und NAND bleiben in `~/.gelumpe`; was ein Dienst ausgibt, steht in
`~/.gelumpe/emu.log` und `~/.gelumpe/esx-emu.log`. Einen Dienst, der schon läuft und sich in der
`service.json` neben seinem Kartenordner meldet (`~/.gelumpe/sd`, `~/.gelumpe/sm`), nimmt die App, wenn
er ihre Version hat; einen einer anderen Version beendet sie und startet ihren eigenen. Kommt einer der
beiden Dienste nicht hoch, öffnet die App nicht, auch nicht für das andere Gerät: Sie sagt, warum (hat sich der
Dienst beendet, mit den letzten Zeilen seines Logs), und beendet den der Electribe 2 wieder, wenn sie ihn gerade
gestartet hat. Gebaut wird für macOS (Apple Silicon und Intel), Windows x64 und Linux x64.

Aus den Quellen: einmal `npm run setup:emu` und `cargo install tauri-cli --version "^2" --locked`,
dann `npm run app:dev` (nimmt das Python der venv, kein gebautes [Sidecar](glossary.md#sidecar) nötig). Läuft schon ein
Emulator auf `~/.gelumpe/sd` oder einer der ESX-1 auf `~/.gelumpe/sm`, weigert sich der zweite.

**Bauen** auf dem eigenen Rechner: `npm run app:build -- --bundles <Format>`. Das baut die Seite,
friert beide Dienste per PyInstaller zu je einem Sidecar ein, `Gelumpe Emulator` und
`Gelumpe ESX Emulator` (`npm run build:sidecar` allein geht auch), und packt die App nach
`src-tauri/target/release/bundle/`. Den SH-3-Kern der ESX-1 baut es dabei mit dem C-Compiler des Ziels
vorab und legt ihn mit `sh3.c` ins Sidecar ([Bauen](esx-emulator.md#bauen)): Wer die App benutzt, braucht
keinen Compiler. PyInstaller kann nicht quer bauen: jedes
Ziel wird auf seinem eigenen System gebaut, mit der Version aus `npm run release -- prepare`.
`node tools/emu/sidecar-smoke.mjs` startet die gebauten Sidecars. Das der Electribe 2 bekommt eine
Kurzprüfung mit zwei leeren Dateien: eine 400 heißt, `check.py` und alle Fälle sind mit eingefroren, eine 500
nennt das fehlende Modul. Dazu verlangt es den Selbsttest des Dienstes und die Emulator-Schleife aus der
mitgelieferten C-Bibliothek. Das der ESX-1 läuft ohne Compiler (`CC` nennt kein Programm) und lädt beim Start
den vorab gebauten Kern aus dem Bündel, wie der Dienst der Electribe 2 beim Start Unicorn lädt; eine Warnung
über den Kern ("Achtung: Der SH-3-Kern ...") hieße, dass er im Sidecar fehlt oder sich dort nicht laden lässt.
Dann bekommt es eine selbst gebaute Firmware ohne ein Byte von Korg: zwei eigene Befehle am Resetvektor unter
den drei Köpfen, die `firmware.py` liest, Wortsumme 0. Der Dienst nimmt sie an (200, `loaded`), der Start
scheitert am [Profil](esx-emulator.md#profil-wo-die-stellen-sitzen) mit 400. Weiter kommt keine selbst gebaute
Firmware, denn das Profil erkennt die Stellen an Hashes von Korgs Code. Mit `tools/emu/server.py` und
`tools/esx/emu/server.py` statt der Binärdateien läuft dieselbe Prüfung ungefroren mit dem Python der venv, ohne
die Teile über die C-Bibliothek und den vorab gebauten Kern (die Dienste bauen sie dann wie sonst). CI macht das nach jedem Sidecar-Build.

Eingefroren liegen alle Module flach im temporären Ordner `sys._MEIPASS` (unter Windows in `%LOCALAPPDATA%\Temp\_MEI...`).
`Path(__file__).resolve().parents[2]` zeigt dort nicht aufs Repository, eine Datei aus `data/` oder `assets/` fehlt dann (so
geschehen in Issue #782 mit `fx-catalog.json`). Ein Modul, das der Dienst lädt, sucht seine Daten deshalb über
`ROOT = Path(getattr(sys, "_MEIPASS", "") or Path(__file__).resolve().parents[2])`, und jede solche Datei steht unter `data`
in `tools/emu/bundle-files.json`. `tools/emu/test_frozen_bundle.py` baut die Anordnung ohne PyInstaller nach (Module flach kopiert,
`sys.frozen` und `sys._MEIPASS` gesetzt) und liest die Daten der Fälle, `test/sidecar-build.test.mjs` prüft die Modulordner, die
Datendateien und jede Stelle, die `data/` oder `assets/` von `__file__` aus baut. Ausgenommen ist `tools/device/remote_press.py`, das nur die
Kommandozeile am Gerät benutzt.

Einmalig überall: Node 20+, Rust (`rustup`), `cargo install tauri-cli --version "^2" --locked`,
Python 3.10+ (die venv und PyInstaller legt der Build selbst an) und ein C-Compiler (`cc` oder `gcc`, sonst der aus `CC`) für die
Schleife des Emulators ([Tempo des Emulators](emulator.md#tempo-des-emulators)) und den SH-3-Kern der ESX-1, wie ihn
Rust ohnehin braucht (Xcode Command Line Tools, Visual Studio mit den C++-Werkzeugen, gcc).

| System | Zusätzlich einmalig | Befehl | Datei |
|---|---|---|---|
| macOS Apple Silicon | Xcode Command Line Tools | `npm run app:build -- --bundles dmg` | `bundle/dmg/*_aarch64.dmg` |
| macOS Intel (auf Apple Silicon) | siehe unten | `GELUMPE_X64_PYTHON=<x86_64-python> npm run app:build -- --target x86_64-apple-darwin --bundles dmg` | `target/x86_64-apple-darwin/release/bundle/dmg/*_x64.dmg` |
| Windows x64 | siehe unten | `npm run app:build -- --bundles nsis` | `bundle/nsis/*_x64-setup.exe` |
| Linux x64 | `sudo apt install libwebkit2gtk-4.1-dev libgtk-3-dev libayatana-appindicator3-dev librsvg2-dev libssl-dev libxdo-dev patchelf python3-venv libasound2-dev libdbus-1-dev` | `npm run app:build -- --bundles appimage,deb` | `bundle/appimage/*.AppImage`, `bundle/deb/*.deb` |

Pfade ab `src-tauri/target/release/`, außer wo `target/<Triple>/` steht. Die fertigen Dateien
kommen alle in den Ordner `dist-release/` im Repo auf dem Rechner, der das Release anlegt (in
`.gitignore`), von den anderen Systemen per Kopie.

Auf GitHub baut der Workflow "Build apps" (von Hand starten, mit der Version) Windows, Linux und,
wenn angehakt, macOS Apple Silicon und Intel (Runner `macos-15-intel`) gleichzeitig, daneben laufen `cargo test` und `cargo clippy` je
System. Die Dateien liegen danach als Artefakte am Lauf; schlägt ein Build oder ein Test fehl, löscht der
letzte Job sie wieder, damit aus einem roten Lauf nichts veröffentlicht wird. Rust-Abhängigkeiten und die eingefrorenen
Sidecars kommen aus dem Cache von GitHub, solange sich ihre Quellen nicht geändert haben; ein Cache, der
sieben Tage nicht benutzt wurde, ist weg, dann dauert der nächste Lauf länger.
Gespeichert werden die Caches für Rust, Sidecars und Android nur von Läufen auf `develop` und `main`; ein Pull Request liest sie,
speichert aber keinen eigenen. Der Job `check` von "Build apps" und `native-midi` in "Test" teilen sich den Rust-Cache
(`shared-key: tauri`). Ein neues `Cargo.lock` oder eine neue Toolchain legt einen neuen Cache an; der Job `prune-caches`
in "Test" (`tools/ci/cache-prune.mjs`) löscht nach jedem Push auf `develop` und `main` die ersetzten, damit GitHubs Grenze
von 10 GB nicht die neuesten verdrängt.

Die Checks eines Pull Requests starten "Build apps" nicht. Einen Branch damit prüfen:
`gh workflow run build-apps.yml --ref <branch> -f version=<X.Y.Z> -f macos=false` (Version `X.Y.Z` oder `X.Y.Z-beta.N`,
siehe `tools/set-version.mjs`).

Für MIDI braucht das Linux-Paket zur Laufzeit ALSA (`libasound.so.2`, auf Debian und Ubuntu
das Paket `libasound2` beziehungsweise `libasound2t64`). Das deb-Paket nennt die Abhängigkeit;
beim AppImage muss sie auf dem Rechner vorhanden sein.

Die dauerhafte Konto-Anmeldung verwendet auf Linux den D-Bus Secret Service, zum Beispiel GNOME
Keyring oder KWallet mit eingeschalteter Secret-Service-Schnittstelle. Der Tresor muss für den
angemeldeten Benutzer erreichbar und entsperrt sein. Ohne diesen Dienst funktioniert die Speicherung
nicht; die App legt keine ungeschützte Ersatzdatei an. Zum Bauen werden die D-Bus-Header benötigt
(`libdbus-1-dev` auf Debian/Ubuntu). Die nativen Kontotests verwenden einen simulierten Tresor.

Die nativen MIDI-Tests laufen ohne Gerät und ohne Korg-Daten:

```bash
npm run build:site
npm run build:sidecar
cargo test --manifest-path src-tauri/Cargo.toml
cargo clippy --manifest-path src-tauri/Cargo.toml --all-targets -- -D warnings
```

Die gesonderte Prüfung mit virtuellen MIDI-Ports wird ausdrücklich gestartet:

```bash
cargo test --manifest-path src-tauri/Cargo.toml --lib midi::backend::tests::virtual_ports -- --ignored --nocapture
cargo run --manifest-path src-tauri/Cargo.toml --example midi-smoke
```

Das Beispiel startet eine verborgene echte WebKit-Ansicht mit dem gebauten Editor und
prüft den Adapter, die Tauri-Aufrufe, den Rückkanal und eigene virtuelle Ports zusammen.
Es gehört nicht zur ausgelieferten Oberfläche. Beide Prüfungen verwenden
nur eigens erzeugte Testports, keine angeschlossene Electribe. Native Prüfungen unter Windows
ersetzen keinen Funktionstest; die native Anbindung bleibt dort bis zur Abnahme ausgeschaltet.

Vor einer Freigabe werden die installierten Pakete getrennt geprüft: macOS auf Apple Silicon
und Intel, Linux als deb und AppImage sowie Windows. Zu jedem Ergebnis gehören System,
Paketarchitektur, Senden, Empfangen, Trennen und Neuverbinden über eigene Testports. Ein
Compilerlauf ist kein Nachweis für ein gestartetes Paket.

Ein nativer Funktionstest unter Windows braucht einen vorher eingerichteten Loopback-Provider
mit ausdrücklich benannten virtuellen Ports. Provider, Version und Einrichtung gehören ins
Prüfprotokoll. Diese Testvoraussetzung wird nicht mit der App ausgeliefert. Ohne diesen Nachweis
bleibt die native Windows-Anbindung ausgeschaltet.

**macOS Intel** baut ein Apple-Silicon-Mac unter Rosetta: `rustup target add x86_64-apple-darwin`
und ein x86_64-Python 3.10+ (zum Beispiel `uv python install cpython-3.12-macos-x86_64`, Pfad mit
`uv python find cpython-3.12-macos-x86_64`). Die Sidecars werden mit diesem Python in einer eigenen
venv (`tools/emu/.venv-x64`) eingefroren und unter Rosetta ausgeführt; den SH-3-Kern baut dabei der Compiler,
den dieses Python unter Rosetta aufruft. Dass der Kern so für x86_64 entsteht, ist offen (auf keinem Mac
geprüft); die Intel-Dateien eines Release baut CI auf einem Intel-Runner.

Die App prüft beim Start und alle paar Stunden das neueste Release und zeigt oben "Neue Version
verfügbar". Ein Klick aktualisiert die App an Ort und Stelle (`src-tauri/src/update.rs`, `tauri-plugin-updater`): sie
lädt die signierte Datei aus `latest.json` des neuesten Releases, prüft die Signatur, ersetzt sich und startet neu.
Das geht auf dem Mac (App-Bundle), unter Windows (NSIS-Setup, läuft passiv mit Fortschrittsbalken und startet die App
neu) und unter Linux als AppImage und als `.deb` (dort über `pkexec` oder `sudo`, das System fragt nach dem Passwort).
Unter Windows beendet das Plugin die App hart, damit der Installer laufen kann; die App hält deshalb vorher den
Emulator-Dienst an, sonst kann der Installer dessen Datei nicht ersetzen.
Hat das Release kein `latest.json` oder keinen Eintrag für das System (Windows auf ARM, eine von Hand gebaute App), lädt
die App wie früher den Installer in den Downloads-Ordner und startet ihn. Scheitert beides, öffnet die Seite die
Release-Seite. Wie die Update-Dateien signiert werden, steht unter "Release". Auf Android lädt dieselbe Zeile die APK, siehe
"Android (Beta)".

### Von App zu App

Der Abschnitt "Dateien senden" der Einstellungen (`site/app/nearby.mjs`) schickt eine Datei an eine andere GELUMPE-App. Im Menü "Einstellungen" der Seite Emulator
steht dazu das Steuern vom Handy: am Computer der Schalter, am Handy der Knopf. Der Rust-Teil liegt in `src-tauri/src/nearby/`; die Seite liest nur `nearby_state` und zeichnet, was dort steht.

| Datei | Aufgabe |
|---|---|
| `radio.rs`, `radio/` | Finden und Verbinden über Bluetooth Low Energy. macOS und Linux über `blew`, Android über `NearbyPlugin.kt`, Windows über WinRT |
| `radio/gatt.rs` | Die Leitung über GATT-Werte, von und zu Windows |
| `secure.rs` | Verschlüsselung (Noise XX, `snow`) und die sechs Ziffern |
| `session.rs` | Ablauf: Vorstellen, Ziffern, Angebot, Übertragung, SHA-256 |
| `lan.rs` | Zweiter Weg für die Bytes im gemeinsamen WLAN, an die Bluetooth-Verbindung gebunden |
| `steer.rs` | Steuern vom Handy: einmal erlauben, dann Texte in beide Richtungen, Lebenszeichen alle 2 s |
| `inbox.rs` | Namen von der Gegenseite säubern, Teildatei, nichts überschreiben |
| `commands.rs` | Befehle für die Seite |
| `terminal.rs` | Eine Datei vom Terminal aus senden |

Wer empfängt, meldet einen Dienst; wer sendet, liest dort die Kanalnummer und öffnet den Kanal. Eine Kopplung im System gibt es nicht.
Wer sich einmal mit den Ziffern bestätigt hat, steht in `nearby.json` im Datenordner der App, der eigene Schlüssel in `nearby.key`.

Vom Terminal aus geht es ohne Klick, auf dem Mac so:

```bash
"/Applications/Kuhlers GELUMPE.app/Contents/MacOS/kuhlers-gelumpe" senden SYSTEM.VSB "Galaxy"
```

Der Name des Geräts darf ein Teil davon sein und fehlt, wenn nur eines in Reichweite ist. Das Gerät muss sich schon einmal mit den
Ziffern bestätigt haben, und die Frage dort bleibt. Der Befehl endet mit 0, wenn die Datei angekommen ist. Das Senden übernimmt die
App, denn das Recht für Bluetooth hat sie und nicht das Terminal; läuft sie nicht, startet der Befehl sie.

Windows gibt Programmen kein L2CAP. Eine Leitung von oder zu Windows läuft deshalb über zwei GATT-Merkmale: `UP` (Schreiben ohne
Antwort, vom Anrufer) und `DOWN` (Mitteilungen, zum Anrufer). Die Kanalnummer 0 in der Karte heißt "nur so", und jeder Empfänger bietet
beide Merkmale an. Jeder Wert trägt eine laufende Nummer, nach der der Empfänger sie ordnet; fehlt einer länger als 5 s, endet die Leitung. Verschlüsselung und Ablauf sind dieselben.

Gemessen am 25.12.2026, MacBook und Galaxy S26 Ultra (Android 17). Mit der App, 2 MB, ein Lauf je Weg, der Sender öffnet die
Verbindung: Mac zum Handy etwa 50 KB/s, Handy zum Mac 54 KB/s. Im gemeinsamen WLAN 20 MB vom Mac zum Handy in 6 s,
etwa 3 MB/s. Mit einem Versuchsprogramm, etwa -50 dBm, ein bis zwei Läufe je Weg:

| Verbindung öffnet | Mac zum Handy | Handy zum Mac |
|---|---|---|
| Mac | 29 KB/s | 25 KB/s |
| Handy (hohe Priorität, 2M PHY) | 56 KB/s | 45 KB/s |

Gemessen am 1.1.2027 mit einem Versuchsprogramm, MacBook und Windows 10 (19045) mit TP-Link-USB-Adapter, etwa -56 dBm, 60 bis 300 KB je Lauf:

| Verbindung öffnet | Verbindungsaufbau | Datei zum anderen | Hin und zurück, ohne Inhalt (Mitte, 95 %) |
|---|---|---|---|
| Mac | 1,2 bis 1,6 s | 16 bis 27 KB/s | 48 ms, 78 ms |
| Windows | 1,4 bis 7 s | 1,6 bis 2,3 KB/s | 82 ms, 143 ms |

Öffnet der Mac und antwortet Windows mit 250, 500 oder 1000 Byte, dauert es hin und zurück 111, 170 oder 347 ms. Mehrere Mitteilungen
zugleich ändern daran nichts. Ein gepacktes Bild des Displays hat 300 bis 650 Byte.

Beim Steuern folgt der Computer seiner eigenen Zeichnung (`follow` und `input` in `site/app/emulator.mjs`), egal ob sie den Emulator oder die
Electribe am Kabel zeigt; `site/app/steer.mjs` packt Display, LEDs und Regler ein und spielt die Eingaben ab. Der Rust-Teil reicht die Texte
nur durch. Das nächste Bild geht erst, wenn das Handy das letzte gezeichnet hat. Von den Eingaben kommen nur Tasten, Pads, Regler und
Touchpad an, die Ein-Taste nicht. Reißt die Verbindung ab, lässt der Computer los, was am Handy noch gedrückt war.
Damit das auch bei verdecktem Fenster läuft, ist die Drosselung des WebViews abgeschaltet (macOS ab 14, Windows). Den Mac hält `caffeinate`
wach, Windows `SetThreadExecutionState`.

Alles außer dem Funk läuft ohne Geräte in den Rust-Tests (`src-tauri/src/nearby/tests.rs`), die Seite in `test/e2e/nearby.e2e.mjs`,
`test/e2e/steer.e2e.mjs` und `test/steer.test.mjs`.

### Stem Extractor und Sample Generator

Beide Seiten gibt es nur in der App (`inApp()` in `site/app/open-file.mjs`), am Computer und auf Android. Der Installer enthält weder ein Modell noch
Python. `src-tauri/src/ai.rs` lädt, was in `data/ai-models.json` steht, prüft Größe und SHA-256, entpackt Python und die Pakete in
den Datenordner der App und startet für jeden Auftrag `tools/ai/worker.py`. Die Datei schreibt `node tools/ai/lock.mjs`; nach einer
neuen Version dort einmal ausführen. Was zu einem Rechner passt, entscheidet `src/ai-fit.mjs`. `tools/ai/requirements.txt` braucht
nur `test/ai-worker.test.mjs`. Die Browser-Tests (`test/e2e/ai.e2e.mjs`) laden kein Modell: `test/e2e/support/ai-app.mjs` spielt die
App. Den ganzen Weg mit einem echten Modell geht der Rust-Test `a_real_model_works` in `src-tauri/src/ai/job.rs`; er ist ausgenommen und
wird von Hand gestartet, der Aufruf steht darüber. Auf Android läuft kein Python: `src-tauri/src/ai/spleeter.rs` macht aus Deezers Modell
die ONNX-Dateien und `src-tauri/src/ai/splitter.rs` trennt damit in der App, wie `spleeter.py` und `splitter.py`; wer die einen ändert,
ändert die anderen mit. Geladen wird dafür nur `libonnxruntime.so` aus dem Paket auf Maven Central, als Ausschnitt (`offset` in
`data/ai-models.json`). Mit einem echten Modell läuft das am Mac über den ausgenommenen Test `a_real_song_is_split`. Samples macht dort
`src-tauri/src/ai/generator.rs` mit `libLiteRt.so` (`litert.rs`), wie `generator.py`; `tokenizer.rs` zerlegt die Beschreibung. Das
Text-Modell packt sonst sein ganzes Wörterbuch aus (1,6 GB Spitze). `short_encoder` legt eine Kopie an, in der nur die Wörter der
Beschreibung stehen (0,06 GB); die Stellen in der Datei gelten nur für die Fassung mit dem Hash aus `data/ai-models.json`. Der
ausgenommene Test `a_real_sample_is_that_of_the_computer` vergleicht den Sound mit dem von Python. Bedienung, Größen und Lizenzen stehen in [ki-werkzeuge.md](ki-werkzeuge.md).

### Android (Beta)

Dieselbe Seite als APK. Den Emulator startet die Ein-Taste des gezeichneten Geräts über `emulator_start`
(`src-tauri/src/emulator.rs`, `EmulatorService.kt`); endet er, sagt `emulator_ended`, warum. Die Electribe 2 und die
ESX-1 haben je einen Dienst in einem eigenen Prozess (`:emu`, `:esx`) mit eigenem Ordner für Karte, Speicher und
Protokoll (`EmulatedDevice` in `EmulatorService.kt`); die Befehle nennen das Gerät (`device`: `e2` oder `esx`).
Im Hintergrund läuft er weiter; wer die App aus der Übersicht wischt, beendet ihn, Karte und Flash sichert er vorher. Sein
Protokoll leert er ab 1 MB, das des Starts davor bleibt liegen; "Protokoll teilen" in den Einstellungen gibt die beider Geräte an
eine andere App. Unverschlüsseltes HTTP
erlaubt `network_security_config.xml` nur zu 127.0.0.1. Die SD-Karte und die SmartMedia-Karte der ESX-1 zeigt
`CardProvider.kt` in der Dateien-App des Handys, nur lesbar, solange sie eingelegt sind. Der Rust-Teil startet dort aus der
Bibliothek (`src-tauri/src/mobile.rs`), die Desktop-App bleibt das Binary (`src-tauri/src/desktop.rs`).
Die Seite erkennt die App an `window.__GELUMPE_MOBILE`: MIDI läuft über das Web MIDI des
WebViews (wry gibt SysEx ohne Rückfrage frei; mit der Electribe am Handy noch nicht gemessen), Speichern geht
über den Speichern-Dialog des Systems (`file_save`, Plugin fs für die content-URI). Den Ton der Electribe über USB beschreibt
[usb.md](hintergrund/usb.md#usb-audio-app). Zu einer echten SD-Karte im Handy gibt Android
keinen Pfad: Einmal öffnet der Nutzer ihren Ordner KORG in der Auswahl des Systems (`card_add`), `CardPlugin.kt` behält die Erlaubnis und
findet die Karte danach selbst. Was gelesen und geschrieben werden darf, prüft `src-tauri/src/card_tree.rs`; die Befehle in
`card_android.rs` heißen wie die der Desktop-App. Alle Ordner und Dateien der Karte, die die Seite SD-Karte zeigt, liest und
ändert `src-tauri/src/card_folder.rs`, am Rechner und am Handy. Das Android-Projekt
liegt in `src-tauri/gen/android/`, `src-tauri/tauri.android.conf.json` lässt die Sidecars weg.

Bauen: Android SDK und NDK (zum Beispiel per Homebrew `android-commandlinetools`), JDK 17,
`rustup target add aarch64-linux-android`, dann mit `ANDROID_HOME`, `NDK_HOME` und `JAVA_HOME`:

```bash
cargo tauri android build --debug --apk --target aarch64
```

Die APK liegt unter `src-tauri/gen/android/app/build/outputs/apk/universal/debug/`. Auf GitHub baut
der Workflow "Build Android" (von Hand und in PRs an App oder Emulator) dieselbe Debug-APK als Artefakt. Er läuft auch
nach einem Push auf `develop`, der `src-tauri/` oder `tools/emu/build-android.mjs` ändert, und füllt dabei die Caches, die die
Pull Requests lesen: Rust, die Teile des Emulators und die Downloads von Gradle (`~/.gradle/caches/modules-2`).

Die Dateien des Emulators legt `NDK_HOME=... node tools/emu/build-android.mjs` vor dem Bauen ins Android-Projekt:
Python von python.org, Unicorn, die C-Helfer und den Emulator selbst, Versionen und Prüfsummen stehen im Skript.
Was vom Emulator mitkommt, steht für Desktop und Android in `tools/emu/bundle-files.json`; `androidModules` sind die Module der ESX-1, die der Desktop
als eigenes Programm einfriert. Die C-Helfer tragen
den SHA-256 ihrer Quelle; passt er nicht, nehmen `native_build.py` und das `native.py` der ESX-1 sie nicht. Ohne diesen Schritt baut die APK
ohne Emulator.

In einem virtuellen Android lässt sich die Debug-APK über das DevTools-Protokoll des WebViews bedienen: `adb forward` auf
`localabstract:webview_devtools_remote_<PID>`, dann direkt per WebSocket, Playwright verbindet sich dort nicht. Die Tasten des
gezeichneten Geräts brauchen `Input.dispatchTouchEvent`, ein `click()` aus dem Skript reicht nicht. Die Frage nach
Mitteilungen beim ersten Start des Emulators hält die Seite an, bis sie beantwortet ist. Das virtuelle Gerät braucht die GPU des
Rechners: mit Software-Grafik fehlte beim Abspielen ein Teil der ESX-1-Front (alles gemessen). Große Canvas-Flächen wie die
Wellenformen zeigte es auch mit `-gpu host` nicht, obwohl sie gezeichnet waren (Android 15, WebView 124, gemessen).

Signieren für ein Release: ein eigener Keystore, der nie ins Repo kommt. Der Build liest
`src-tauri/gen/android/keystore.properties` (in `.gitignore`) mit `storeFile`, `keyAlias` und
`password`. Der Keystore ist eine PKCS12-Datei mit dem Alias `gelumpe`, Store und Schlüssel haben
dasselbe Passwort. In CI liegen er (Base64) und das Passwort in den Secrets `ANDROID_KEYSTORE_BASE64`
und `ANDROID_KEYSTORE_PASSWORD`. Geht der Keystore verloren, nimmt kein Handy eine neue APK als Update
der installierten an; er braucht deshalb eine Sicherung außerhalb von GitHub.

Der Workflow "Android APK" (`.github/workflows/android-apk.yml`) baut daraus die signierte APK
`Kuhlers.GELUMPE_<Version>_arm64.apk` mit Emulator. Er prüft, dass sie signiert ist, höchstens
95.000.000 Bytes hat, der Emulator vollständig ist und `tools/korg-guard.mjs` darin nichts von Korg findet. Zwei Workflows rufen ihn auf:

- "Release" (`release.yml`) legt die APK zu den Dateien des Release. Fehlt sie, erscheint kein Release
  (`tools/release-lib.mjs`, `TARGETS`).
- "Android beta" (`.github/workflows/android-beta.yml`) hängt sie an die Beta. Er startet, wenn "Beta" auf develop
  veröffentlicht hat, und baut den Commit und die Version dieser Beta. GitHub startet so einen
  Workflow nur aus der Datei auf `main`; bis sie dort ist, startet man ihn nach einer Beta von Hand auf
  develop. Ein Pull Request, der eine der beiden Dateien ändert, baut dieselbe APK nur als Artefakt.

**Update auf dem Handy.** "Neue Version verfügbar" und "Beta-Versionen installieren" gibt es wie am Rechner
(`site/app/update.mjs`). Ein Release zählt dort erst, wenn die APK genau seiner Version dabei ist (`hasApk`), denn die Beta
bekommt ihre später als die anderen Dateien. Ein Tipp lädt die APK in den Zwischenspeicher der App (`update/`,
`src-tauri/src/update.rs`), beendet einen laufenden Emulator, damit er Karte und Flash sichert, und öffnet den
Installationsdialog von Android (`install` in `EmulatorPlugin.kt`, über den FileProvider). Darf die App noch nichts installieren,
führt Android selbst zu dieser Einstellung. Wer den Dialog abbricht, bekommt ihn beim nächsten Tipp ohne neuen Download; beim
nächsten Start löscht die App die APK. Android nimmt sie nur mit derselben Signatur und Anwendungs-ID an, eine Debug-APK ersetzt
sie also nicht. Auf einem Handy ist dieser Weg noch nicht getestet.

Den `versionCode` rechnet die Tauri-CLI aus der Version: Major x 1.000.000 + Minor x 1.000 + Patch, `-beta.N` zählt nicht mit
(`generate_tauri_properties` in der CLI 2.12.4, gelesen). Jede 1.5.0-beta.N und die 1.5.0 haben also 1005000. Android lehnt nur einen
kleineren Code ab, damit gehen Beta auf neuere Beta und Beta auf fertige Version (hergeleitet, nicht gemessen).

Die Zurück-Geste fragt zuerst die Seite (`MainActivity.kt` ruft `back()` aus `site/app/back.mjs`): Sie schließt ein offenes Fenster
oder Menü, geht einen Schritt oder eine Seite zurück, und erst von der Startseite aus verlässt man die App.

## Release

**Der normale Weg läuft in GitHub** (Workflow "Release", `.github/workflows/release.yml`):

1. Auf `develop` per Pull Request: `node tools/set-version.mjs X.Y.Z` (schreibt die vier Versionsdateien, `data/app-version.mjs`, aus dem die App ihre Version zeigt, und die
   zwei Dateien des Patches `blech-version`, aus denen das Gerät unter BLECH > VERSION die Version zeigt) und die
   Notizen als `release-notes/X.Y.Z.md` (Format unten). Sie sind das, was im Release und im Discord steht. Danach
   `node tools/release-notes.mjs build`: es schreibt `data/release-notes.mjs`, daraus zeigt die App unter Changelogs
   auch die Versionen, deren Release auf GitHub schon gelöscht ist (ohne Downloads, nur Neu, Geändert, Behoben). Ein
   Der Workflow "Test" baut die Datei in jedem Pull-Request neu und pusht sie als eigenen Commit von Blechy, der Test
   schlägt nur fehl, wenn das nicht gelingt (Fork, Branch inzwischen weiter). Die Datei `release-notes/X.Y.Z.md` gehört erst in
   diesen Release-PR: `tools/release-notes.mjs build` nimmt jede Datei im Ordner, mit einer Datei in einem Feature-PR
   zeigt die App unter Changelogs eine Version, die es noch nicht gibt. Bis dahin steht der Notiztext im PR-Text.
2. Pull Request `develop` -> `main` mergen. Den Release-PR `release/X.Y.Z` -> `main` merged der Workflow "Release
   merge" selbst, sobald jemand mit Schreibrecht ihn freigegeben hat und alle Checks grün sind (siehe unten).
3. Der Merge startet den Workflow. Steht in `package.json` eine Version ohne Tag und gibt es ihre Notizen, baut er die
   Apps auf allen Systemen (`build-apps.yml`) und die APK für Android (`android-apk.yml`), prüft den BLECHTRIBE-Satz im Emulator auf Hacktribes, Korgs roter und blauer
   2.02 und auf Hacktribe für die blaue (`npm run verify:patches`, je ein Job), daneben die ESX-1 auf ihren drei Dateien
   (`esx-firmware-check.yml`), baut `BLECH.patch` und die `.bsdiff`, veröffentlicht das Release mit
   `tools/release.mjs --ci` (älteres Release gelöscht, Tags bleiben) und postet es im Discord. Jeder andere Push auf
   `main` endet nach dem ersten Schritt.

**Update in der App.** Der Build signiert die Update-Dateien mit einem eigenen Schlüssel (minisign, nicht Apple oder
Microsoft): je eine `.sig` neben Setup `.exe`, `.AppImage` und `.deb`, und für beide Macs ein `.app.tar.gz` mit `.sig`
(`build-apps.yml` gibt ihm Version und Architektur im Namen). `tools/release.mjs` lädt sie hoch und baut daraus
`latest.json` (`darwin-aarch64`, `darwin-x86_64`, `windows-x86_64`, `linux-x86_64` = AppImage, `linux-x86_64-deb`). Die
App liest `https://github.com/KuhlerBuhler/kuhlers-gelumpe/releases/latest/download/latest.json` und prüft jede Datei
gegen den öffentlichen Schlüssel in `src-tauri/tauri.conf.json` (`plugins.updater.pubkey`).

- Der private Schlüssel liegt außerhalb des Repos in `~/.tauri/gelumpe-updater.key`, sein Passwort in
  `~/.tauri/gelumpe-updater.key.password`. In GitHub stehen beide als Secrets `TAURI_SIGNING_PRIVATE_KEY` (Inhalt der
  Schlüsseldatei) und `TAURI_SIGNING_PRIVATE_KEY_PASSWORD`. Beides gehört in eine Sicherung (Passwortmanager): ohne den
  Schlüssel nimmt keine installierte App mehr ein Update an, ein neuer Schlüssel heißt, dass alle einmal von Hand
  installieren.
- Ohne den Schlüssel (Pull Requests, Forks, eigener Rechner) baut `npm run app:build` (`tools/app-build.mjs`) ohne
  Update-Dateien. Ein Release ohne sie geht trotzdem raus; die Apps nehmen dann den Installer wie früher.
- Die erste Version mit dem Updater (1.5) muss jeder einmal von Hand installieren. Erst ab ihr aktualisiert sich die
  App selbst.
- Die Windows-Signatur (SignPath, geplant) muss die `.exe` im Build signieren (`bundle.windows.signCommand`), bevor die
  `.sig` entsteht: die `.sig` gilt für genau die fertigen Bytes, eine spätere Signatur macht das Update kaputt.
- Lokal signieren: `TAURI_SIGNING_PRIVATE_KEY="$(cat ~/.tauri/gelumpe-updater.key)"
  TAURI_SIGNING_PRIVATE_KEY_PASSWORD="$(cat ~/.tauri/gelumpe-updater.key.password)" npm run app:build -- --bundles ...`

**Beta.** Der Workflow "Beta" (`.github/workflows/beta.yml`) läuft nur von Hand: Actions > Beta > Run workflow auf
`develop`. Ein Merge startet ihn nicht, damit nicht jeder Merge eine Beta, ein App-Update und einen Discord-Post
auslöst. Er baut die Apps auf allen
Systemen wie ein Release und ersetzt mit `tools/beta-release.mjs` das eine Prerelease mit dem Tag `beta` (neue Dateien
hoch, dann `latest.json`, dann die Dateien der Beta davor löschen). Die Version ist die nächste Minor-Version nach dem
neuesten Release-Tag, oder eine Version mit Notizen in `release-notes/`, die darüber liegt, dazu `-beta.` und die
Laufnummer, etwa `1.5.0-beta.12`. Damit ist jede Beta neuer als alle Releases davor und älter als das Release, auf das
sie zuläuft. `tools/set-version.mjs` schreibt sie in die App-Dateien (auch `data/app-version.mjs`, daraus zeigt der Patcher die Version) und gibt BLECH > VERSION den Beta-Text
(`blech_version.mjs`). Nichts davon wird committet.

- Das Prerelease wird nie "latest": `releases/latest` (Updater ohne Beta, `site/app/update.mjs`, Download-Links der
  Website) zeigt weiter auf das letzte Release, das Skript prüft das nach jeder Beta. Ein Release mit dem Token des
  Workflows startet keinen anderen Workflow, Discord-Post und Container-Image laufen also nicht; beide überspringen
  Prereleases zusätzlich. Changelogs in der App blendet die Beta aus, die SEO-Seiten kommen aus `release-notes/`.
- In der App schaltet Einstellungen > "Beta-Versionen installieren" sie ein. Dann fragt `update.mjs` Release und Beta
  (Name = Version) ab und nimmt die neuere; für die Beta setzt `src-tauri/src/update.rs` den Endpunkt des Updaters zur
  Laufzeit auf `releases/download/beta/latest.json`. Auf Android zählt sie, sobald ihre APK dabei ist.
- Ein Pull Request, der `beta.yml` oder `tools/beta-release.mjs` ändert, baut als Trockenlauf und veröffentlicht nichts,
  ebenso ein Start von Hand auf einem anderen Zweig als `develop`.
- `tools/release.mjs` löscht beim Release die älteren Releases, die Beta nicht.

**Checkliste je Release.** Was mit jeder Version mitgezogen wird. "Automatisch" heißt: ein Skript schreibt es oder
ein Test schlägt fehl, wenn es fehlt.

| Was | Wie | Automatisch |
|-----|-----|-------------|
| Version in `package.json`, `tauri.conf.json`, `Cargo.toml`, `Cargo.lock`, `data/app-version.mjs`, `blech-version` | `node tools/set-version.mjs X.Y.Z` | Skript, Test `blech-version` |
| Notizen `release-notes/X.Y.Z.md` und `data/release-notes.mjs` | von Hand; `data/release-notes.mjs` baut der Workflow "Test" im PR nach (lokal: `node tools/release-notes.mjs build`) | Test, Prüfschritt "due" |
| "Neueste Version von BLECHTRIBE" im Patcher | kommt aus den neuesten Notizen | ja, Test `blech-version` |
| `data/patches/verified.json` | der Workflow "Verify patches" committet sie | ja |
| Neuigkeiten nach dem Update (`data/news.mjs`, Schlüssel `news.vXYZ.*` in allen Sprachen) | von Hand, nur bei Versionen mit Neuem für Nutzer | nein |
| Funktionslisten in `README.md` und `README.en.md` (Plugins, Fallstricke, Rettung) | von Hand | nein |
| [Fahrplan](fahrplan.md): zuletzt erschienene Version und "In Arbeit" nachziehen | von Hand | nein |
| Neue Plugin-Funktionen in `data/plugin-docs/reference.mjs`, dann `node tools/plugin-reference.mjs` | mit dem Feature-PR | nein, ein Test hält es fest |

**Format der Notizen** (`release-notes/X.Y.Z.md`): eine Datei, erst Deutsch, dann eine Zeile `## English` und darunter
dieselben Notizen auf Englisch. Die Datei enthält nur die Notizen, keinen Download-Abschnitt und keine "Ohne App
patchen"-Zeile: `tools/release.mjs` setzt oben in jede Sprache einen Block (ein Link je System, Mac-Chip-Hinweis,
`xattr`-Zeile, "Die vielen Dateien unter Assets brauchst du nicht", `BLECH.patch`/`.bsdiff`) und baut ihn aus den
Dateien, die wirklich hochgeladen werden, mit GitHubs Namen (`Kuhlers.GELUMPE_X.Y.Z_x64-setup.exe`, ...). Ein System
ohne Datei bekommt keinen Link. Der Prüfschritt "due" in `release.yml` (`node tools/release-notes.mjs check Datei`)
startet kein Release, wenn der deutsche oder der englische Teil fehlt oder leer ist. Das Release und der
Discord-Post tragen beide Sprachen, Deutsch zuerst; der englische Teil beginnt im Discord eine eigene Nachricht, jede
Nachricht hat höchstens 4000 Zeichen, der @everyone-Ping steht nur in der ersten. Vorlage:

```markdown
BLECH X.Y.Z und die App X.Y.Z.

**Neu**
- ...

**Behoben**
- ...

Spenden: https://www.paypal.me/kuhlerbuhler

## English

BLECH X.Y.Z and the app X.Y.Z.

**New**
- ...

**Fixed**
- ...

Donations: https://www.paypal.me/kuhlerbuhler
```

Korgs drei 2.02 kommen nie ins Repo. Der Workflow lädt sie über die Links in den Secrets `E2_VSB_URL` (Hacktribe),
`E2_VSB_STOCK_URL` (rot) und `E2_VSB_SYNTH_URL` (blau) und bricht ab, wenn eine Datei nicht die erwartete SHA-256 hat.
Hacktribe für die blaue macht er selbst aus der Hacktribe-Datei: Byte `0x12` auf `0x00`, `0x2E` auf `0x23`, danach
SHA-256 `2b2e1c2f…`. Fehlt in `data/patches/verified.json` das Paar einer der vier, warnt der Lauf: die App prüft diese Datei dann vor dem
Patchen selbst im Emulator.

Ebenso kommen die drei Dateien der [ESX-1](glossary.md#esx-1) (Bootloader 1.01, OS 1.02, DSP-Programm 1.02) nie ins
Repo. Ihre Prüfung (`.github/workflows/esx-firmware-check.yml`) lädt sie über die Secrets `ESX_BFS_URL`, `ESX_BSS_URL`
und `ESX_BDS_URL` in einen leeren Ordner `$RUNNER_TEMP/esx` und bricht ab, wenn eine Datei nicht die SHA-256 aus
`ESX_FIRMWARE` in `tools/ci/firmware-matrix.mjs` hat; in ein Artefakt oder einen Cache geht keine. Ohne die drei
Secrets scheitert der Job `verify-esx` mit
"firmware download secret is not set (ESX_BFS_URL)" (oder dem Namen des fehlenden) und mit ihm der Check `patches`:
bei jedem Pull Request, der eine Datei aus `ESX_PATHS` (`tools/ci/verify-scope.mjs`) ändert, auch nur einen der
Bausteine aus `tools/emu`, die beide Geräte laden (etwa `progress.py`, `parallel.py`, `taskcache.py`),
`tools/emu/requirements.txt`, `tools/ci/firmware-matrix.mjs` oder `verify-patches.yml`; bei einem Pull Request, dessen
Dateien GitHub nicht alle nennt (3000 und mehr); bei einem Push nach `develop`, dessen Pull Request nicht schon
dieselben Dateien geprüft hat; und bei jedem Release, auch einem nur für die Electribe 2. Ein Pull Request mit weniger als 3000 Dateien, der keine aus `ESX_PATHS`
ändert, braucht sie nicht.

**Öffentliche Beta:** Eine Beta wird aus `develop` gebaut, wo noch die Version des letzten Releases steht. Vor dem Bauen
der BLECH.patch `node tools/patch/blech_version.mjs X.Y.Z --beta` aufrufen: BLECH > VERSION zeigt dann zum Beispiel
"BLECH 1.5 BETA", und die App liest daraus 1.5.0. Die zwei geänderten Dateien von `blech-version` nicht committen, der
Test `blech-version` hält `develop` auf der Version aus `package.json`.

**Von Hand** geht es weiter so, etwa wenn GitHubs Runner ausfallen:

`npm run release` (`tools/release.mjs`). Auf jedem System vor dem Bauen setzt
`npm run release -- prepare` (oder `node tools/set-version.mjs <Version>` mit der Version vom
Release-Rechner) die nächste Version in `package.json`, `tauri.conf.json`, `Cargo.toml`,
`Cargo.lock` und die zwei Dateien von `blech-version`: erste Version 1.0.0, danach der letzte Tag `vX.Y.Z` mit Patch plus eins, `--minor` oder
`--major` hebt stattdessen den Teil (bei `prepare` und beim Release gleich angeben). `prepare`
verlangt, dass `HEAD` auf `origin/develop` steht, und committet nichts.

Wenn alle fünf Dateien (zwei `.dmg` für Apple Silicon und Intel, Setup-`.exe`, `.AppImage`, `.deb`) in `dist-release/` liegen:

```bash
npm run release              # Trockenlauf: prüft alles, zeigt die Schritte
npm run release -- --yes     # wirklich
```

Mit `--yes` passiert der Reihe nach: Version in die Dateien schreiben, die vier Dateien als "Release
vX.Y.Z" committen (nur diese), den Commit nach `origin/develop` pushen, das Release anlegen (der Tag liegt
auf diesem Commit, das Release wird als neuestes markiert) mit den fünf Dateien, dann alle älteren
Releases samt Dateien löschen, die Tags bleiben. Steht die Version schon in `HEAD`, entfallen Commit und
Push. Nur das neueste Release liegt also auf GitHub.

`main` ist geschützt, deshalb geht der Versions-Commit nach `develop` und erreicht `main` mit dem einen
Pull Request `develop` -> `main`, den du danach öffnest (`gh pr create --base main --head develop`). Ein
eigener Bump-PR ist nicht nötig. Der Workflow "Sync develop" holt den Merge-Commit danach nach `develop`
zurück.

Was die Workflows pushen, als Pull Request öffnen oder mergen, läuft über die GitHub App Blechy (Secrets
`BLECHY_APP_ID` und `BLECHY_APP_KEY`; Rechte: Contents, Pull requests und Workflows schreiben, Actions und Checks
lesen). Anders als mit `github.token` starten ihre Pushes und Pull Requests die Workflows, und sie tragen keinen
Personennamen. In den Regeln für `develop` und `main` darf die App Pull Requests an den Regeln vorbei mergen
(`--admin`), direkt pushen darf sie dort nicht.

Nach jedem Push auf `main` oder einen `release/`-Branch holt der Workflow "Update pull requests" diesen Branch in
**einen** offenen Pull Request, der auf ihm aufbaut und hinterherhängt: den nächsten in der Reihe, also den ältesten
hinterherhängenden, Entwürfe ausgenommen (GitHubs "Update branch", mit dem Token der App Blechy, damit die Checks neu laufen).
Welcher das ist, sagt `tools/ci/pr-queue.mjs`. So startet ein Merge nicht die vollen Checks aller offenen PRs auf
einmal: der PR, der landet, lief gegen den Stand mit allen Merges davor, und sein Merge startet den Workflow erneut
für den nächsten. Wer mehr als einen auf einmal nachziehen will, startet den Workflow von Hand mit `all`
(`gh workflow run update-prs.yml -f base=release/1.4.5 -f all=true`). Ausgenommen sind PRs aus Forks und solche,
deren Kopf selbst ein Basis-Branch ist; bei einem Konflikt bleibt der PR, wie er ist, der Lauf geht zum nächsten und
zeigt eine Warnung.

Bei `develop` fasst derselbe Workflow keinen PR an. Es gibt dort nichts zu reparieren: die Runtime-Patches
(`data/patches/script-runtime*.json`) liegen nicht mehr im Repository, sie entstehen aus `tools/patch/script_*.s`
und den Python-Buildern. Wer sie braucht, baut sie (`tools/patch/ensure-runtime.mjs`; `npm test`, `npm start`,
`npm run serve` und `node tools/build-site.mjs` tun das von selbst). Ein Konflikt mit `develop` ist damit ein
Konflikt wie jeder andere und braucht einen Menschen. Ein PR, der sauber mergt, bleibt, wie er ist: er muss nicht
auf dem Stand von `develop` sein, sonst liefen nach jedem Merge die Checks aller offenen PRs neu. Was zwei PRs erst
zusammen kaputt machen, zeigen die Läufe auf `develop` selbst ("Test" und "Verify patches" laufen nach jedem Merge).

**Feature-PRs mergen sich selbst** (Workflow "Automerge", `.github/workflows/automerge.yml`): ein PR nach `develop`
oder nach einem `feat/`-Sammelbranch (etwa `feat/native-recording-1.6`) mit dem Label `automerge` wird gemerged, sobald auf seinem Kopf-Commit `unit`, `browser`, `guard` und `patches` da
und grün sind und kein anderer Check fehlgeschlagen ist. Ein abgeschlossener Prüfworkflow auf dem Branch eines PRs nach `develop` oder `feat/*`, ein neuer Push oder
ein neues Label löst eine kurze Entscheidung aus (Läufe auf `main`, `develop`, `release/*`, Tags und Branches ohne
PR nach `develop` oder `feat/*` starten nichts). Noch laufende oder fehlende Prüfungen lassen den PR offen;
das nächste Ereignis prüft erneut. Dabei bleibt kein Runner wartend belegt. Gemerged wird mit dem Token von Blechy,
`--admin` und `--match-head-commit`. Ohne Label bleibt der PR offen, etwa wenn er auf einen Test am Gerät wartet;
Label wieder abnehmen hält den Merge an. Drafts und PRs aus Forks werden nicht angefasst. Damit braucht es weder
Watcher-Skripte noch eine Session, die auf die CI wartet: `gh pr create ... --label automerge` reicht.

Die Entscheidung liest den Code von `develop`, nicht vom PR: dort liegt nur gemergter Code, und es ist der Stand,
in den die PRs gemergt werden. Die Auslöser `workflow_run` und `check_run` nehmen die Workflow-Datei vom Standardbranch `main`, `pull_request` die vom PR. Läuft auf `main` eine ältere Fassung der Datei, entscheidet nur `pull_request` (neuer Push, neues Label); der kommt meist, bevor die Prüfungen fertig sind, und der PR bleibt dann offen.

**Gemergte Branches verschwinden** (Workflow "Delete merged branch", `.github/workflows/branch-autodelete.yml`): nach
dem Merge eines PRs aus diesem Repo löscht der Workflow dessen Branch. Nie gelöscht werden `main`, `develop`,
`release/*` und ein Branch, auf den noch ein offener PR zielt (etwa `feature/sample-swap`, solange PRs darauf offen
sind); über die API gelöscht würde GitHub diese PRs schließen statt umzuhängen. Ein ohne Merge geschlossener PR behält
seinen Branch. Der Auslöser nimmt die Datei vom Ziel-Branch des PRs: für PRs nach `main` gilt er erst ab dem Release,
das ihn dorthin bringt.

**Firmware-PRs nacheinander.** Mehrere offene PRs, die dieselben Patches ändern (`data/patches/`,
`tools/patch/`, `tools/emu/*_cases.py`), kollidieren bei jedem Merge miteinander und laufen dann kalt neu. Die
Runtime-Patches sind davon ausgenommen: sie sind gebaut, nicht committet, und kollidieren deshalb nicht. Deshalb:
App-Themen dürfen parallel laufen, Firmware-Themen, die dieselben Patches anfassen, kommen nacheinander oder als ein PR.

**Release-PR mergt sich selbst** (Workflow "Release merge", `.github/workflows/release-merge.yml`,
`tools/release-merge.mjs`): ein offener PR `release/X.Y.Z` -> `main` aus diesem Repo wird gemerged, wenn alles
zutrifft:

- kein Entwurf (Draft). Als Draft markieren hält den Merge an;
- jemand mit Schreibrecht hat ihn freigegeben (Approve), und seit dem freigegebenen Commit hat sich nur
  `data/patches/verified.json` geändert (der Commit von "Verify patches"). Jeder andere neue Commit braucht eine
  neue Freigabe. Steht bei jemandem mit Schreibrecht als letztes "Changes requested", wird nicht gemerged;
- jeder Workflow-Lauf auf dem Kopf-Commit ist fertig, der neueste Lauf jedes Workflows und jeder Check sind grün
  (oder übersprungen), `unit`, `browser` und `guard` sind dabei. Läuft noch etwas, etwa ein `verify (*)`, das
  danach eine neue `verified.json` pusht, wird gewartet: der Push startet neue Checks, und erst wenn die auch durch
  sind, wird gemerged.

Geprüft wird jedes Mal, wenn ein Workflow auf einem `release/*`-Branch fertig wird oder ein Review kommt (Läufe auf
anderen Branches starten nichts); von Hand mit
`gh workflow run release-merge.yml`. Gemerged wird mit dem Token von Blechy und `--match-head-commit`, also nur der Commit,
der geprüft wurde; mit dem eigenen Token des Workflows würde der Merge kein Release starten. Ohne die Secrets der App wird
nichts gemerged. Was fehlt, steht im Log des Laufs. Lokal ohne Merge: `GITHUB_REPOSITORY=KuhlerBuhler/kuhlers-gelumpe
node tools/release-merge.mjs --dry-run`. Der Auslöser `workflow_run` nimmt die Datei, wie sie auf `main` liegt: der
Workflow merged also erst ab dem Release, das ihn nach `main` bringt.
Jeder Workflow, der auf Pull Requests läuft, muss in der Liste `workflows:` von `release-merge.yml` stehen; sonst
schlägt `test/release-merge.test.mjs` fehl.

`--notes=Datei.md` nimmt die Release-Notizen aus der Datei (zweisprachig, mit Download-Blöcken, siehe "Format der Notizen") statt GitHubs erzeugter Liste der PRs. Sobald
das Release veröffentlicht ist, postet der Workflow "Discord release" es über den Webhook im Secret
`DISCORD_WEBHOOK` (`tools/discord-release.mjs`): Titel "BLECHTRIBE X.Y.Z ist da" mit Link und einem Ping an @everyone, darunter die
Notizen, lange in mehreren Nachrichten, zum Schluss eine Nachricht nur mit dem Link zum Release. Notizen erst danach geändert: den Workflow von Hand mit dem Tag
starten, er postet das Release noch einmal. Jede Beta (`.github/workflows/beta.yml`, nach dem Veröffentlichen, nie im Trockenlauf)
geht mit demselben Skript in den Beta-Kanal hinter dem Secret `DISCORD_BETA_WEBHOOK`: Titel "Beta X.Y.Z-beta.N" mit Link und den
Notizen, ohne @everyone und ohne jede Erwähnung. Fehlt das Secret, wird nichts gepostet.

Geprüft wird vorher: alle fünf Ziele da, genau eine Datei je Ziel, alle mit der fälligen Version, `gh`
angemeldet, das Release gibt es noch nicht, `HEAD` ist `origin/develop`. Scheitert der Push, liegt der
Commit lokal: beheben und `git push origin HEAD:develop`, dann `npm run release -- --yes` erneut, es läuft
nur noch das Release.

**BLECHTRIBE-Patch zum Release** (optional): `E2_VSB=<SYSTEM.VSB aus Hacktribes Paket> npm run
build:blech-patch` baut zwei Dateien nach `dist-release/`. `BLECH.patch` ist der ganze Patch-Satz im
eigenen Format (`node tools/patch/apply.mjs --vsb SYSTEM.VSB --patch BLECH.patch --out BLECH.VSB`) und
passt auf jede Hacktribe 2.02 mit unverändertem Code, auch mit eigenen FX-Presets, Menülängen oder
Startbild. `BLECH-for-7cb4825c.bsdiff` (`bspatch SYSTEM.VSB BLECH.VSB BLECH-for-7cb4825c.bsdiff`, ohne die
App) passt nur auf genau die Hacktribe-Datei mit diesem sha256-Anfang. Liegen sie im Ordner, lädt
`npm run release` sie mit hoch, `BLECH.patch` muss für die fällige Version gebaut sein
(`-- --version X.Y.Z`). Beide enthalten keine Firmware, nur eigenen Code und Prüfsummen. Format, Beleg
und Grenzen: [patcher.md](patcher.md), "Patch-Datei und bsdiff". Die der ESX-1 (`--esx`, Arbeitsname `BLECH-ESX`)
gehen ebenso mit hoch: [esx-patcher.md](esx-patcher.md#release-dateien).

**Geprüfte Kopien** (vor jedem Release mit geändertem Patch-Satz): `data/patches/verified.json` hält die SHA-256 von
Eingabe und Ergebnis jeder Kopie, die den ganzen Check im Emulator (`tools/emu/check.py`) bestanden hat. Der Patcher
überspringt die Prüfung für genau diese Kopien, auf langsamen Rechnern dauert sie über eine Stunde. Hacktribe für die
blaue steht mit `"hardware": "blue"` darin: ihre Kopie ist dieselbe wie die von Hacktribe, dort laufen alle Cases. Auf dem
Flash der blauen laufen nur die Startszenarien, denn nur der Start ist anders (andere Kennung und damit andere
Kartenordner, keine rote Sample-Bank). Jede andere Datei
wird weiter ganz geprüft; eine Liste von einem alten Patch-Satz trifft nichts mehr und kostet nur die Zeit.

Neu geschrieben wird sie in GitHub vom Workflow "Verify patches" (`.github/workflows/verify-patches.yml`). Er prüft den
Patch-Satz eines Branches auf Korgs drei 2.02 und auf Hacktribe mit blauem Kopf (dieselben Secrets wie das Release),
jede Datei in einem eigenen Job nebeneinander, und schreibt die Einträge in eine `verified.json` (`verify-patches.mjs
--results`). Stehen alle Paare schon drin, bleibt alles, wie es war. Ersetzt werden dabei nur die Einträge der
Electribe 2; die der ESX-1 bleiben ([esx-patcher.md](esx-patcher.md#geprüfte-kopien)).

Er startet bei jedem Pull Request, damit der Check `patches` immer erscheint und "Automerge" auf ihn warten kann.
Geprüft wird nur, wenn der PR den Patch-Satz (`data/patches/`), etwas, das `verify-patches.mjs` lädt, `tools/patch/`
oder `tools/emu/` ändert (die Pfade unter `push:` im Workflow, ohne die, aus denen nur die Prüfung der ESX-1 besteht,
siehe unten); sonst ist `patches` nach dem ersten Job grün. Ein Entwurf (Draft) wird nie geprüft, auch dort ist
`patches` nach dem ersten Job grün (Schritt `draft`). Die Prüfung läuft, sobald der PR als bereit markiert ist
(`gh pr ready <n>`). Was dann läuft, hängt von der Basis ab:

- **Pull Request nach `develop` oder `release/*`** (Feature-Branches): auf allen vier Dateien die Startszenarien (`check.py --quick`), auf Hacktribe, rot und blau
  dazu die Case-Module, die zu den geänderten Dateien gehören (`verify-patches.mjs --cases`, an `check.py --cases`
  weitergereicht). Welche das sind, sagt `tools/ci/verify-scope.mjs` mit einer festen Tabelle: `tools/emu/<x>_cases.py`
  ist `<x>_cases` (plus die Module, die daraus importieren), Assembler und Patch-JSON gehen an die Cases, die sie
  testen (etwa `script_remote.s` an `remote_cases`, `data/patches/dice*.json` an `dice_cases`). Der gemeinsame Kern
  (`script_vm.s`, `script_hooks.s`, `src/patch.mjs`, `src/hooks.mjs`, `machine.py`, `bootmap.py`, `check.py`) und jede
  Datei, die nicht in der Tabelle steht, heißt alle Case-Module. Geschrieben oder committet wird dabei nichts: ein
  Eintrag in `verified.json` heißt "ganz geprüft". Der Preis: bricht ein Case außerhalb der zugeordneten Module,
  sieht man das erst am Release-PR nach `main` oder beim vollständigen Freigabelauf. Die Tabelle hält
  `test/verify-scope.test.mjs` mit `check.py` in Einklang.
- **Pull Request nach `main`** (der Release-PR aus `release/X.Y.Z` oder `develop`) und jede andere Basis: der ganze
  Check, danach committet der letzte Job die neue `verified.json` auf den Branch des Pull Requests.
- **Push auf `develop`** (ein gemergter PR, der die Pfade ändert): alle Case-Module auf Hacktribe, rot und blau mit den
  gespeicherten Task-Ergebnissen, geschrieben wird nichts. Der Lauf hält den Task-Cache von `develop` aktuell. Jeder
  gezielte PR-Lauf nach `develop` oder `release/*` lädt den neuesten Cache von `develop` und seinen eigenen und nimmt beide zusammen: ein neuer PR startet
  nicht kalt, und nach einem Merge von `develop` in den PR fehlen die neuen Ergebnisse von `develop` nicht. Gerechnet
  werden nur die Tasks, deren Eingaben oder benutzte Dateien sich geändert haben. Ein neuer develop-Stand
  ersetzt die noch laufenden Teilläufe des alten; der neueste Stand prüft wieder alle Fallmodule.

Daneben prüft derselbe Workflow die [ESX-1](esx-emulator.md#check-und-tests) (Job `verify-esx`,
`.github/workflows/esx-firmware-check.yml` mit der Action `.github/actions/esx-firmware-input`, in der Form von
`firmware-check.yml`): `tools/esx/emu/check.py` mit Korgs OS als eigener Kopie und die drei Testdateien mit ihrer
Firmware (`test/esx-emu.test.mjs`, `test/esx-emulator.test.mjs`, `test/esx-emulator-service.test.mjs` mit `ESX_FW_DIR`
und `ESX_EMU_REQUIRED=1`), je in einem Job, ohne Teile und ohne Case-Module, denn für die ESX-1 gibt es noch keinen
Patch. Bei einem Pull Request läuft sie, wenn er etwas ändert, woraus sie besteht (`ESX_PATHS` in
`tools/ci/verify-scope.mjs`): `tools/esx/`, `test/esx-*.test.mjs`, ihre Action und ihr Workflow, die Bausteine aus
`tools/emu`, die ihre Werkzeuge laden, die Python-Umgebung (`tools/emu/requirements.txt`), die SHA-256 ihrer Dateien
in `tools/ci/firmware-matrix.mjs` und `verify-patches.yml`, das sie aufruft. Diese Pfade stehen auch unter `push:`.
Eine Datei, aus der nur die Prüfung der ESX-1 besteht, startet weder ein Case-Modul noch allein die Prüfung der
Electribe 2; was beide laden (etwa `tools/emu/parallel.py`), startet beide. Der Patch-Kern der ESX-1
(`data/hooks-esx.mjs`, `data/patch-ram-esx.mjs`) und ihre Patches (`data/patches/*-esx.json`) starten bei der
Electribe 2 nur die Startszenarien: `src/hooks.mjs` und `src/patch.mjs` laden sie, kein Case-Modul prüft sie. Kennt
der erste Job die Dateien nicht (3000 und mehr), laufen beide. Bei einem Push nach `develop` laufen beide, außer der
Pull Request dazu hat schon dieselben Dateien geprüft: dann läuft keine. `patches` ist grün, wenn jede Prüfung, die die Änderung braucht, bestanden hat; eine, die sie nicht braucht,
wird übersprungen und zählt nicht. Ein Pull Request mit weniger als 3000 Dateien, der keine aus `ESX_PATHS` ändert,
wird also nie wegen der ESX-1 rot; jeder andere braucht ihre drei Secrets (oben unter [Release](#release)): ohne sie
scheitert `verify-esx` beim Herunterladen.

Gepusht wird mit dem Token von Blechy, damit der neue Commit seine Tests bekommt; ein Lauf auf diesem Commit endet nach dem
ersten Schritt. Ein neuer Push bricht den laufenden Check eines PRs ab. Die Liste der Pfade hält `test/verify-patches.test.mjs` vollständig.

**Pull Requests aus Forks** haben keine Secrets, ihr eigener Check `patches` wird rot. Nach dem Lesen des ganzen Diffs
setzt ein Maintainer das Label `safe-to-test`. Der Workflow "Fork firmware check" (`.github/workflows/fork-check.yml`,
`pull_request_target` in der Fassung der Basis) prüft dann genau den Head-Commit, auf dem das Label gesetzt wurde: wie ein
PR nach `develop` (Startszenarien und die Case-Module aus `verify-scope.mjs`, die Prüfung der ESX-1, wenn er ihre Pfade
ändert), mit nur den Firmware-Downloads als Secrets (drei für die Electribe 2, drei für die ESX-1; jede Prüfung bekommt
nur ihre) und ohne Cache zu schreiben. Das Ergebnis steht als neuer Check `patches` auf diesem Commit, grün, wenn jede
Prüfung, die er braucht, bestanden hat. Ein neuer Push
entfernt das Label und bricht den laufenden Check ab; für den neuen Stand braucht es das Label wieder. Nicht gestartet
wird bei einem Label von jemandem ohne Schreibrecht und bei einem PR, der `.github/` ändert (dessen Actions bekämen die
Downloads): der wird von Hand geprüft. Der Code des Forks läuft dabei neben Korgs Firmware und hat Netz: das Label
setzt nur, wer den Code auch so laufen lassen würde. Gemergt werden Fork-PRs weiter von Hand, "Automerge" nimmt keine.
Kommt ein Fork-PR als Branch in dieses Repository, braucht der Branch einen anderen Namen und einen eigenen Commit obendrauf:
"Test" und "Build Android" gruppieren ihre Läufe nach dem Branchnamen und brechen sich sonst gegenseitig ab, und der rote Check
`patches` des Forks zählt am selben Commit mit.

*English:* a fork pull request gets the firmware check when a maintainer, after reading the whole diff, adds the label
`safe-to-test`. "Fork firmware check" then checks exactly the labelled head commit with only the firmware downloads
(three for the Electribe 2; three for the ESX-1, whose check runs when the pull request touches its paths; each check
gets only its own), writes no cache and reports the check `patches` on that commit, passed when every check it needs
passed. A new push removes the label. Pull requests that change `.github/` are not run; they are checked by hand. The
ESX-1's check needs the secrets `ESX_BFS_URL`, `ESX_BSS_URL` and `ESX_BDS_URL`. Without
them, `patches` fails on every pull request that touches `ESX_PATHS` in `tools/ci/verify-scope.mjs` (the
modules of `tools/emu` both devices load included) and on every push to `develop` whose pull request did not already
check the same files, and every release fails, also one for the Electribe 2 alone.

Von Hand, für einen beliebigen Branch:

```bash
gh workflow run verify-patches.yml --ref release/X.Y.Z -f branch=release/X.Y.Z
```

`--ref` wählt die [Fassung des Workflows](https://cli.github.com/manual/gh_workflow_run),
`branch` den zu prüfenden Branch. Für einen vollständigen Lauf auf develop also beide auf
`develop` setzen. Die Prüfung der ESX-1 läuft dabei nicht: der Lauf ist für den Patch-Satz und die `verified.json` der
Electribe 2 da, und die ESX-1 hat keine. Ohne `--ref` stammt die Workflowfassung vom Standardbranch main,
auch wenn `branch` einen anderen Quellstand nennt. Die lokal eingebundene gemeinsame
[Firmwareprüfung](https://docs.github.com/en/actions/how-tos/reuse-automations/reuse-workflows#calling-a-reusable-workflow)
kommt aus derselben Workflowrevision.

Er pusht dann auf diesen Branch; für `main` und `develop`, oder wenn der Push scheitert, öffnet er stattdessen einen
Pull Request hinein. Dieser Ausweg kann scheitern: ein Branch `verified/...`, dessen Verlauf eine Workflow-Datei neu
anlegt, wird mit dem eigenen Token des Workflows (`github.token`) abgelehnt, deshalb nimmt der Workflow das Token
von Blechy (Recht Workflows: write) und nur ohne die Secrets der App `github.token`; dann kann der Pull Request
ausbleiben. Von Hand starten lässt er sich erst, wenn die Datei auf `main` liegt. Auch der Lauf des
Release-Workflows hängt seinen frischen Eintrag je Datei als Artefakt `verified-<name>` an.
Der gewählte Branch muss die gemeinsame Firmwareprüfung und ihre Werkzeuge enthalten. Ältere Releasebranches
bekommen diese Dateien vor einer Prüfung über den neuen Workflow als eigenen Backport; der Lauf überlagert
ihre Quellen nicht mit neueren Werkzeugen.

Lokal: `npm run verify:patches -- <Korgs rote 2.02> <Korgs blaue 2.02> <Hacktribe 2.02> <Hacktribe 2.02 mit blauem
Kopf>`: patcht jede
Datei wie die Seite, prüft sie und schreibt die Liste nur, wenn alle bestehen. Ohne Option ersetzt der Lauf die Liste;
`--merge` behält die Einträge der anderen Eingaben und ersetzt nur die der geprüften Dateien, so kann man eine Datei
nach der anderen prüfen. Ein Paar, das schon mit demselben Satz drinsteht, behält sein altes Datum. `--cases
menu_cases,remote_cases` prüft nur die Startszenarien und diese Case-Module (leer: nur die Startszenarien, `all`: alle)
und schreibt nichts.

### Verteilte Firmwareprüfung

Die Workflows für Prüfung und Veröffentlichung benutzen gemeinsam
`.github/workflows/firmware-check.yml`. Hacktribe, rot und blau werden standardmäßig in je
acht Teile aufgeteilt, Hacktribe für die blaue ist ein einzelner Job (`quick hacktribe-blue`). Alle Jobs laufen auf den ARM-Runnern von GitHub (`ubuntu-24.04-arm`): dieselben Fälle brauchten
dort 2:43, 4:34 und 4:38 min, auf x64 4:53, 5:34 und 5:58 min (gemessen). Die Runner sind verschieden schnell, viele
kleine Teile halten den langsamsten kurz. Die Repositoryvariable `FIRMWARE_SHARDS` ändert diese Zahl;
`FIRMWARE_MAX_PARALLEL` legt eine ausdrückliche Obergrenze für die gleichzeitig laufenden
Rechenjobs fest. Ohne diese Vorgabe laufen bis zu 32 Teile parallel, also alle 24 Teile
gleichzeitig.
Ein neuer automatischer Lauf von `Verify patches` beendet den älteren Lauf derselben PR
beziehungsweise desselben Push-Branches. PR- und Push-Ereignisse haben getrennte Gruppen.
Andere PRs, manuell gestartete Prüfungen und manuell wiederholte Läufe bleiben unabhängig.
Der aufrufende Workflow steuert den Abbruch des gesamten Laufs; die gemeinsamen
Firmwarejobs haben keine zusätzlichen Abbruchgruppen.
Pro Rechenjob gelten vier Python-Worker. Die besondere Startprüfung läuft daneben auf drei
eigenen Jobs für Hacktribe, rot und blau. Die Editor-Effektsammlung bekommt zwei weitere Jobs
für Hacktribe und rot, wenn sie zur gewählten Fallauswahl gehört. Zwei weitere Jobs (`boot-chain`)
laden zu Hacktribe oder rot auch das blaue Original und starten im Boot-Menü die blaue von der roten und die rote von der
blauen, wenn `boot_menu_cases` zur Auswahl gehört. So warten diese Prüfungen
weder auf die Hauptprüfung noch aufeinander.

Die Aufgaben werden nach ihrer geschätzten Dauer absteigend sortiert und jeweils dem bisher
leichtesten Teil zugeordnet. Das versionierte Profil `tools/emu/shard-weights.json` enthält
Medianzeiten eigener Testaufgaben in ganzen Millisekunden. Neue Aufgaben erhalten zunächst
die längste bekannte Schätzung. Gleichstände werden über Aufgabenindex, Aufgabenanzahl und
Teilenummer entschieden. Aufgaben, deren Ergebnis der Ergebniscache schon hält, zählen nur
1 ms, damit sich die Aufgaben, die wirklich laufen, auf alle Teile verteilen. Dafür lädt der Job
`task-cache` den Cache einmal je Variante und gibt allen Teilen dieselbe Kopie; jeder Teil nennt
in seinem Ergebnis die Aufgaben, die er als gemerkt gezählt hat, und der Abschluss verlangt bei
allen Teilen dieselbe Liste. Der Job `task-cache-save` legt danach die Ergebnisse aller Teile in
den Cache für den nächsten Lauf. Ein fehlendes oder ungültiges Profil bricht die geteilte Prüfung ab.
Ungeteilte Prüfungen benötigen das Profil nicht.

Nach einem Merge fragt der Push-Lauf auf develop mit `tools/ci/pr-results.mjs` nach dem Lauf der PR. Hat die PR dieselben
Dateien schon mit allen Fallmodulen bestanden, entfällt die Prüfung. Sonst übernimmt der Job `adopt` ihre
Aufgabenergebnisse in den Cache von develop, und nur Aufgaben ohne passendes Ergebnis laufen. Die Artefakte dafür
bleiben 14 Tage. Findet sich kein Lauf der PR, läuft die Prüfung wie sonst.

Jede Aufgabe gehört genau einem Teil. Alle Teile müssen zur selben Firmware,
Gerätevariante, Konfiguration, Laufzeitversion und demselben Quellstand gehören. Der Abschluss
bindet auch Algorithmus und Laufzeitgewichte an die Identität, plant die erwarteten Aufgaben
aus den echten Eingaben erneut, verlangt jeden Teil genau einmal
und wertet Start- und Ausschaltprüfungen gemeinsam aus. Erst ein vollständiges bestandenes
Ergebnis darf einen Eintrag für `verified.json` ergeben. `--cases` schreibt weiterhin keinen.

Lokal, mit einer eigenen Firmwaredatei und einem vorhandenen Ausgabeordner:

```bash
mkdir -p resultate
for teil in 1 2 3 4; do
  npm run -s verify:patches -- --shard "$teil/4" --output "resultate/$teil.json" SYSTEM.VSB
done
npm run -s verify:patches -- --join-shards resultate SYSTEM.VSB
```

Die Schleife läuft absichtlich nacheinander auf demselben Rechner. In der CI rechnet jeder Teil
auf einem eigenen Runner. Währenddessen die Quellen nicht bearbeiten: ein anderer Quellstand
beim Abschluss wird abgewiesen. Bei einer Teilprüfung dieselbe `--cases`-Auswahl an jeden
Aufruf einschließlich Abschluss geben.

Die Teilresultate enthalten Prüfergebnisse, Kennungen und Zeitmessungen, keine Firmware oder
RAM-Snapshots. Die Originaldatei wird pro Job erneut aus dem Secret geladen und über die feste
Prüfsumme geprüft. Die besondere Startprüfung behält einen Worker und ihren abgeschalteten
Cache. Vollständige Freigabeläufe laden keinen Ergebniscache.
Ein roter Teil nennt im Log nur die Zahl der Fehler je Modul (etwa "1 fail in menu_cases") und lädt kein
Artefakt hoch. Den Fall findet man, indem man die Aufgaben dieses Teils lokal auf demselben Original laufen lässt,
ein Modul nach dem anderen mit `PYTHONPATH=tools/patch`, nach dem Blick auf die Last.
Die Artefaktnamen enthalten auch die Teilezahl. Ein erneuter Lauf mit einer anderen Teilezahl
liest dadurch keine übrig gebliebenen Ergebnisse des vorherigen Plans.

`check.py` schreibt zusätzlich zu den Fortschrittsmeldungen JSON-Zeilen mit `metrics` nach
stderr: CPU-Zahl, tatsächliche Worker, Cachetreffer und Dauer jeder Aufgabe. In den Teilergebnissen
stehen diese Werte ebenfalls. Damit lassen sich einzelne lange Gruppen und Wartezeiten getrennt
von der reinen Testarbeit untersuchen. Die Teilmetrik `partition` nennt zusätzlich die geschätzte
Gesamtdauer der zugeteilten Aufgaben. Die tatsächlich gemessene Dauer kann davon abweichen.

Das Profil lässt sich aus den `metrics`-Zeilen kalter Referenzläufe neu erzeugen. `QUELLSTAND`
bezeichnet dabei die Revision, mit der die Messungen entstanden sind:

```bash
tools/emu/.venv/bin/python tools/emu/shard_weights.py --source "$QUELLSTAND" \
  --output tools/emu/shard-weights.json messung/*/ordinary.stderr.log
```

Das Werkzeug ignoriert Cachetreffer, verwendet den Median je Modul, Funktion und Argumenten
und schreibt die Einträge in fester Reihenfolge. Eine Profiländerung gehört wie eine Änderung
der Verteilung in die Prüfung. Sie ändert keine Testauswahl und keine bestehenden Task-Ergebnisse.

Die Prüfung der ESX-1 (`tools/esx/emu/check.py --shard`, `--join`) teilt ihre Tasks ebenso, nach ihrem eigenen Profil
`tools/esx/emu/shard-weights.json`. Es entsteht mit demselben Werkzeug aus den `metrics`-Zeilen ihrer kalten Läufe, mit
neuem NAND und mit einem eigenen (`--nand`), damit auch der Start von einem neuen NAND gemessen ist:

```bash
tools/emu/.venv/bin/python tools/emu/shard_weights.py --source "$QUELLSTAND" \
  --output tools/esx/emu/shard-weights.json messung/esx-neu.stderr.log messung/esx-eigen.stderr.log
```

In der CI läuft sie ungeteilt, in einem Job (`esx-firmware-check.yml`, Job `check`, [oben](#release)).

## Öffentliche Seite

`.github/workflows/pages.yml` baut die Seite mit `npm run build:site` und veröffentlicht sie auf GitHub Pages unter
`gelumpe.morgenschiss.de` (die `CNAME` setzt der Workflow, sie liegt nicht in `site/` und geht nicht mit der App). Er läuft
nur bei einem Push auf `main` (oder von Hand): Änderungen an der Seite, etwa Texte für Suchmaschinen oder den
Emulator-Bereich, gehen erst mit dem nächsten Release auf `main` live, nicht beim Merge nach `develop`.

`npm run build:site` schreibt dabei auch `robots.txt`, `sitemap.xml`, `llms.txt` und statische Seiten ohne Skript für
Features und Changelog, Deutsch unter `/features/` und `/changelog/`, Englisch unter `/en/...` (`tools/site-seo.mjs`, aus
`FEATURES`, den Übersetzungstabellen und `data/release-notes.mjs`). Ihre Texte sind Schlüssel `seo.*` in allen
Übersetzungstabellen; `tools/site-seo.mjs` steht in der Liste `KEYED` von `test/i18n.test.mjs`, fest geschriebener Text
dort lässt den Test fehlschlagen. Die Seiten binden `design/colors.min.css` und `design/root.min.css` ein und nutzen nur
Tokens, mit Klassen `cee-seo-*`. Die Bereiche der App bleiben im URL-Hash, Suchmaschinen sehen davon nur die Startseite.
