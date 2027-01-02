# ESX-1-Emulator

Ein Emulator für die Korg Electribe [ESX-1](glossary.md#esx-1). Er soll Korgs eigene Firmware der ESX-1
(Bootloader, OS und DSP-Programm, drei Dateien) ohne Gerät ausführen, so wie der [Emulator](emulator.md) es
für die Electribe 2 tut. Code und Werkzeuge liegen in `tools/esx/`.

**Stand:** Korgs Bootloader startet vom Reset, erkennt das nachgebildete NAND und lädt das OS. Das OS zeigt nach
0,27 s Gerätezeit das KORG-Logo mit dem Lauftext "ELECTRIBE SX" (er läuft, solange das OS lädt), lädt das DSP-Programm in den DSP-Briefkasten und zeigt das Hauptbild mit Pattern
A.01. Ist der Nutzerbereich des NAND leer, läuft vorher eine "Recovery" (Hauptbild nach 2,24 s); nach "All Init"
startet das OS ohne sie und zeigt das Hauptbild nach 0,74 s, im Dienst nach 5,1 s, weil er die Ladephase für den Lauftext verlängert. Das NAND lässt sich als Datei behalten, auch an einem
festen Ort wie der Flash der Electribe 2. Eine [SmartMedia](glossary.md#smartmedia)-Karte steckt als Abbild oder als
Ordner mit eigenen Dateien im Schacht und lässt sich auch im Betrieb einlegen und ziehen; das OS listet, schreibt und
formatiert sie in seinem Kartenmenü, und von ihr laufen Korgs Updates für OS und DSP-Programm durch. Alle 22
Startwege lassen sich in einem Lauf prüfen, und gleiche Starts kommen wie bei der Electribe 2 aus
[Boot-Snapshots](#boot-snapshots). Ein geändertes OS prüft der Emulator vor dem Export wie bei der Electribe 2 auf
allen Startwegen und gegen seine [Startphase](glossary.md#startphase) ([Check und Tests](#check-und-tests)). Im
Hauptbild arbeitet das Bedienfeld:
Tasten, Regler, Ribbon, Effect-Schalter und Drehgeber; die LEDs lassen sich an den Pins ablesen. MIDI geht in
beide Richtungen: Regler senden ihre Controller, Program Change wählt das Pattern, Start und Clock von außen
starten den Sequencer, sobald Clock im Global-Menü auf Ext oder Auto steht (die Vorgabe des OS ist Int). Die
globalen Einstellungen kommen aus den eigenen Vorgaben des OS, weil Korgs Werksdaten in keiner der drei Dateien
stehen. Ein [Dienst](#start) führt die Firmware in Gerätezeit aus und nimmt Firmware, Tasten, Regler, Drehgeber,
Effect-Schalter und Karte über HTTP an, wie der der Electribe 2. In der Seite des Editors läuft sie wie die Electribe
2, mit `npm start`, in der App und im Container ([Installation](#installation)): oben "ESX-1" wählen (zuerst zeigt
die Seite die Electribe 2), die drei Dateien auf das Display ziehen, einschalten, und die Front der ESX-1 lässt sich
bedienen, mit Display, Symbolen und LEDs
([Bedienung](#bedienung)). Klang fehlt noch (siehe [Grenzen](#grenzen)). Was der Emulator dabei
über die Firmware gelernt hat, steht in [Start von Bootloader und OS](messungen/2026-11-29-esx-start.md), welche
Taste, LED und welcher Punkt des Displays was ist, in [Bedienfeld](messungen/2026-12-02-esx-front.md).

## Aufbau

Die ESX-1 hat ihre eigenen Ordner, in derselben Form wie die Werkzeuge der Electribe 2:

| Pfad | Inhalt | Gegenstück bei der Electribe 2 |
|---|---|---|
| `tools/esx/emu/` | der SH-3-Kern (`sh3.c`), seine Python-Anbindung (`sh3.py`), der Bauhelfer (`native.py`), die Maschine (`machine.py`) mit Chip (`sh7709s.py`), Display (`lcd.py`), NAND (`nand.py`, `ssfdc.py`) und Firmware mit ihrem Profil (`firmware.py`), der Lauf über alle Startwege (`startmodes.py`), der Prüflauf (`runner.py`), die Startphase (`bootmap.py`), die Prüfung vor dem Export (`check.py`) mit dem Zuhörer am DSP (`dsp_model.py`, `dsp_cases.py`), die Fälle des Notschalters (`kill_switch_cases.py`), die Wache über die RAM-Einträge (`ramwatch.py`), Karten-Abbilder mit FAT12 (`fat12.py`), der Kartenordner (`cardstore.py`), die Boot-Snapshots (`bootcache.py`), der Dienst (`server.py`), Tests | `tools/emu/`, dort `bootmap.py` für Startwege und Startphase, `check.py`, `dsp_model.py` und `dsp_cases.py` für die Prüfung vor dem Export, `fat32.py` und `cardstore.py` für die SD-Karte, `bootcache.py` für ihre Boot-Snapshots, `server.py` für den Dienst |
| `tools/esx/patch/` | der Assembler `sh.py` für Firmware-Patches, `ramdecl.py` für die RAM-Einträge der Patches, `kill_switch.py` für den Notschalter ([Patcher der ESX-1](esx-patcher.md)), Tests | `tools/patch/` mit `arm.py` und `ramdecl.py` |
| `test/esx-emu.test.mjs` | bindet die Python-Tests an `npm test` an | `test/emu-service.test.mjs` |
| `test/esx-emulator.test.mjs` | Prüflauf, Start und die Prüfung einer Kopie mit der eigenen Firmware, in `npm run test:emu` | `test/emulator.test.mjs` |
| `test/esx-emulator-service.test.mjs` | der Dienst mit der eigenen Firmware, in `npm run test:emu` | `test/emulator-session.test.mjs`, `test/emulator-flash.test.mjs` |
| `test/esx-emulator-update.test.mjs` | die Probe eines Updates über den Dienst mit der eigenen Firmware, in `npm run test:emu` | `test/emulator-update.test.mjs` |
| `site/app/panel-esx.mjs` | die Front der ESX-1 in der Seite, die Seite selbst in `site/app/emulator.mjs` | `site/app/panel.mjs` |
| `site/app/esx-layout.mjs` | wo auf der Zeichnung was sitzt, für die Front und für `esx-art.mjs` | die Zahlen in `site/app/panel.mjs` |
| `site/app/esx-art.mjs` | die ESX-1 in Linien für die Wahl des Geräts im Patcher | `site/app/e2-art.mjs` |
| `data/panel-esx.mjs` | Tasten, LEDs, Regler und Symbole des Displays mit ihren Belegen | `data/panel.mjs` |
| `test/panel-esx.test.mjs`, `test/e2e/emulator-esx.e2e.mjs` | die Tabelle der Front, die Seite gegen einen nachgestellten Dienst | `test/panel.test.mjs`, `test/e2e/support/emulator-suite.mjs` |
| `site/app/patcher-esx.mjs`, `test/e2e/patcher-esx.e2e.mjs` | der Weg der ESX-1 auf der Seite Patcher ([Die Seite Patcher](esx-patcher.md#die-seite-patcher)) und sein Test gegen die nachgestellten Dienste | `site/app/patcher.mjs`, `test/e2e/patcher.e2e.mjs` |
| `.github/workflows/esx-firmware-check.yml`, `.github/actions/esx-firmware-input/` | die Prüfung in der CI, Job `verify-esx` im Workflow "Verify patches": die drei Dateien aus Secrets, `check.py` und die Tests mit Firmware ([Tests](#tests)) | `.github/workflows/firmware-check.yml`, `.github/actions/firmware-input/` |

Neun Bausteine nehmen die Werkzeuge aus `tools/emu`, das sie hinter ihren eigenen Ordner in den Suchpfad hängen:
`lifetime.py` (ein Werkzeug endet mit dem Prozess, der es gestartet hat), `parallel.py` (Läufe nebeneinander in
Arbeitsprozessen, `GELUMPE_JOBS`), `flashstore.py` (die [NAND-Datei](#nand-als-datei), wie der Flash der Electribe 2),
`cachefiles.py` (Ort, Schlüssel, Lesen, Schreiben und Aufräumen der [Boot-Snapshots](#boot-snapshots), in
denselben Ordnern wie bei der Electribe 2), `http_service.py` (die Hälfte des [Dienstes](#der-dienst), die kein Gerät
kennt: Schlüssel, erlaubte Seiten, Antworten, Ereignisstrom, `service.json` und der Weg hinaus) und für die
[Prüfung vor dem Export](#startphase-und-prüfung-vor-dem-export) `taskcache.py` (das Ergebnis jedes Tasks mit den
Dateien, die er benutzt hat), `progress.py` (der Fortschritt), `check_shards.py` (die Prüfung in Teilen) und
`shard_weights.py` (die Gewichte der Teile). `parallel.py` lädt dort `fat32.py` mit, das ungenutzt bleibt;
`taskcache.py` nimmt seine Dateien aus `cachefiles.py`. `cardstore.py`, `bootcache.py`, `server.py`, `bootmap.py`,
`check.py`, `dsp_model.py` und `dsp_cases.py` gibt es in beiden Ordnern; die Werkzeuge der ESX-1 finden ihre eigenen,
weil ihr Ordner im Suchpfad vorn steht. Alle stehen wie `tools/esx/` unter GPL-2.0-only.

Die Firmware-Dateien (`*.BFS`, `*.BSS`, `*.BDS`) liegen nie im Repository: `.gitignore` hält sie heraus,
und der Korg-Daten-Wächter (`tools/korg-guard.mjs`) lehnt sie an Name und Dateikopf ab, Ausschnitte daraus an
gekürzten SHA-256-Werten einzelner 64-Byte-Fenster (`data/korg-fingerprints.bin`).

## Der SH-3-Kern

Die ESX-1 rechnet mit einem Hitachi SH7709S, einem [SH-3](glossary.md#sh-3) in Big Endian ohne FPU.
[Unicorn](glossary.md#unicorn) kennt keinen SH-3, darum hat der Emulator einen eigenen Interpreter in C. Er kennt
den Prozessor und nichts von der ESX-1:

- Speicher, den der Kern selbst liest und schreibt (Flash, SDRAM), gibt der Aufrufer als Puffer an einer
  physischen Adresse herein; zwei Puffer dürfen sich nicht überlappen. Jeder andere Zugriff, auch auf die Register
  auf dem Chip, geht an einen Rückruf in Python. Der ruft selbst den Handler des Bereichs auf, in dem die Adresse
  liegt (`Core.mmio_map`, in ganzen Bereichen zu 64 MiB, eine physische Adresse über P0 bis P3, dazu P4), so wie
  `mmio_map` beim [Emulator der Electribe 2](emulator.md#tempo-des-emulators). Nur TRA, EXPEVT und INTEVT
  (`0xFFFFFFD0`, `0xFFFFFFD4`, `0xFFFFFFD8`) hält der Kern selbst, weil Ausnahmen sie schreiben.
- Die MMU ist aus: P0 bis P3 zeigen auf dieselbe 29 Bit breite physische Adresse, P4 sind Register.
- Ausnahmen (Adressfehler, ungültiger Befehl, `trapa`) und Interrupts nimmt der Kern wie die CPU: SPC und SSR
  sichern, privilegierter Modus, Bank 1, BL gesetzt, IMASK bleibt. Ein Interrupt kommt über `irq_level` und
  `irq_intevt` herein; welcher Baustein ihn meldet, entscheidet das Modell in Python. Mit `stop_on` hält der
  Kern bei einem Fehler an, statt den Handler der Firmware anzuspringen.
- Ein Lauf endet nach einer Zahl von Befehlen, an einer Ausstiegsadresse, bei `sleep`, bei einem Fehler oder
  wenn der Rückruf ihn beendet. Der Kern zählt Befehle, Verzögerungsslots mitgezählt. Ein Zeitmodell gehört in
  die Maschine, nicht in den Kern.
- Die Register liegen als ctypes-Struktur über dem Speicher des Kerns, Lesen und Schreiben kostet keinen Aufruf.
  Die letzten 256 Befehlsadressen hält ein Ringpuffer (`Core.trace()`).
- In einem Fenster des Speichers markiert der Kern auf Wunsch, welche Byte laufen und welche gelesen werden
  (`Core.watch`, je Byte des Fensters ein Byte 0 oder 1, nach physischer Adresse): beide Byte jedes Befehls, den er
  holt, auch im Verzögerungsslot, und jedes Byte eines Lesezugriffs auf den Speicher, ein PC-relatives Literal mit;
  ein Befehlsabruf, `mova` und Zugriffe über den Rückruf zählen nicht. Die Marken setzt eine eigene Kopie der Handler,
  des Verzögerungsslots und des Lesezugriffs; `sh3_run` nimmt sie, wenn beim Beginn des Laufs ein Fenster gesetzt ist,
  sonst die Kopie ohne Marken, die dafür nichts prüft. Ein Fenster, das der Rückruf in einem Lauf ohne Fenster setzt,
  gilt darum erst ab dem nächsten Lauf. Befehle und Takte sind mit und ohne Fenster dieselben ([Tempo des
  Emulators](#tempo-des-emulators)). Das braucht die [Startphase](#startphase-und-prüfung-vor-dem-export).
- Durchläufe einer Schleife, die er schon kennt, rechnet der Kern nicht noch einmal. Die Hauptschleife des OS fragt
  zwischen zwei Interrupts immer wieder dieselben Warteschlangen ab, ein Durchlauf sind rund 970 Befehle, und zwei
  Zähler darin laufen im Kreis (15 und 14 Schritte), also kommt derselbe Zustand nach 210 Durchläufen wieder
  (**gemessen**). Der Kern merkt sich bis zu 256 Durchläufe: die Register am Anfang, jedes Byte, das der Durchlauf las,
  bevor er es schrieb (sein Code zählt mit), was er schrieb und wie viele Befehle er brauchte. Sind Register und Bytes
  am Anfang der Schleife wieder dieselben, übernimmt er das Ergebnis samt Befehlszahl und Ringpuffer. Den Anfang findet
  er selbst, er kennt keine Adresse der Firmware. Immer gerechnet wird ein Durchlauf mit einem Zugriff über den
  Rückruf, einem Interrupt, einer Ausnahme, einem Wechsel der Registerbank oder `sleep`, einer, der über das Ende des
  Laufs ginge, und jeder, solange ein Interrupt ansteht oder ein Fenster gesetzt ist. `Core.replay(False)` schaltet es
  ab, `Core.replayed` zählt die übernommenen Befehle. Register, Ringpuffer und der ganze Speicher sind mit und ohne
  dieselben (**gemessen** mit Korgs Firmware bis 8,5 s Gerätezeit, mit PLAY, in Läufen verschiedener Länge).

Eine Regel nimmt der Kern aus der Firmware: Ein PC-relativer Ladebefehl in einem
[Verzögerungsslot](glossary.md#delay-slot) rechnet von der Adresse des Slot-Befehls aus, wie außerhalb eines
Slots (hergeleitet, [SH-3-Kern der ESX-1](messungen/2026-11-29-esx-sh3-kern.md)).

### Bauen

`native.py` baut `sh3.c` beim ersten Gebrauch und legt die Bibliothek im temporären Ordner ab, benannt nach
Quelle, Rechner, `CC` und den Schaltern beider Arten von Compiler; eine geänderte Quelle oder ein geänderter Schalter
wird neu gebaut, nie eine alte Bibliothek geladen. Der Compiler ist `CC`, wenn gesetzt, sonst `cc` unter
Linux und macOS. Unter Windows ist es `cl` aus dem PATH, sonst das neueste Visual Studio mit den C++-Werkzeugen
(gefunden über `vswhere`), sonst `gcc`. `cl` baut mit `/O2 /GS- /Ob3 /Oi`, gcc und clang mit `-O2` (warum, steht
in [Tempo des Emulators](#tempo-des-emulators)). Weitere Abhängigkeiten gibt es nicht, Python 3.10 oder neuer genügt.

Eine vorab gebaute Bibliothek geht vor: Liegt neben `sh3.c` eine Datei
`sh3-<Hash>-<System>-<Prozessor>.<Endung>` (`native.prebuilt_name`; der Hash ist der Anfang des SHA-256 der Quelle mit
LF-Zeilenenden wie bei `sh3.core_id`, dahinter etwa `win32-amd64`, `linux-x86_64` oder `darwin-arm64`), lädt
`native.py` sie und baut nichts, auch ohne Compiler. Im eingefrorenen Dienst der App sucht er sie im Wurzelordner des
Bündels, wo auch `sh3.c` liegt. Eine geänderte Quelle oder ein anderes System hat einen anderen Namen, den nichts lädt.
So bringen die [App](development.md#die-app) und der [Container](development.md#im-container) ihren Kern mit:
`tools/emu/build-sidecar.mjs` und das `Dockerfile` bauen ihn mit `native.prebuild`. Eine solche Datei gehört nie ins
Repository (`.gitignore`). In der Android-App heißt der Kern `libgelumpe_sh3.so` und liegt in der APK
(`GELUMPE_NATIVE_DIR`, gebaut von `tools/emu/build-android.mjs`); `native.py` nimmt ihn nur, wenn der SHA-256 darin der
der Quelle ist.

```python
import sh3
core = sh3.Core(mmio)                 # mmio(addr, value, size, write) liefert den Wert eines Lesezugriffs
ram = core.map(0x0C000000, 32 << 20)  # das SDRAM der ESX-1
core.mmio_map(0x14000000, sh3.AREA, port)   # Bereich 5 an einen eigenen Handler, über P0 bis P3
core.reset()                          # PC 0xA0000000, privilegiert, Bank 1, BL gesetzt
ran, read = core.watch(0x0C080000, 2 << 20)   # Marken für Code und Lesezugriffe dort; core.watch() schaltet ab
stop = core.run(1_000_000)            # einer der sh3.STOP_*-Werte
```

## Der Assembler

`tools/esx/patch/sh.py` übersetzt SH-3-Code in der Schreibweise von GNU as, so wie Capstone ihn ausgibt. Er ist
das Gegenstück zu `arm.py`, kennt dieselben Direktiven (`.org`, `.equ`, `.long`, `.byte`, `.ascii`, `.asciz`,
`.space`, `.align n` auf n Byte, `.pool`) und `mov.l =wert,rn` mit Literal-Pool. `.word` ist wie bei GNU as
für SH 16 Bit breit. Kommentare beginnen mit `!` oder `;`. Was der SH-3 nicht kann, etwa `mov.l r2,@(4,gbr)`
(mit GBR bewegt nur R0), lehnt er mit Zeilennummer ab.

Im [Verzögerungsslot](glossary.md#delay-slot) eines Sprungs lehnt er mit Zeilennummer ab, was den PC ändert (`bra`,
`bsr`, `braf`, `bsrf`, `jmp`, `jsr`, `rts`, `rte`, `bt`, `bf`, `bt/s`, `bf/s`, `trapa`): Die CPU nimmt das als Slot
Illegal Instruction, eine Ausnahme statt des Befehls. Ebenso einen Ladebefehl relativ zum PC (`mov.w` und `mov.l` von
einer Marke, mit `@(disp,PC)` oder `=wert`, `mova`): Von welcher Adresse er im Slot rechnet, ist für den SH-3 nur
hergeleitet ([SH-3-Kern der ESX-1](messungen/2026-11-29-esx-sh3-kern.md)), und ein Patch kann immer vor dem Sprung
laden. Jeder andere Befehl steht im Slot wie überall. Mit der eigenen `.BSS` (`ESX_FW_DIR`) und Capstone übersetzt ein
Test jeden Befehl des OS, den Capstone liest, an seiner Adresse neu und vergleicht ihn mit dem Original, wie
`test_arm.py` es mit der Firmware der Electribe 2 tut: 198 841 Befehle der Datei von `0x20` bis `0x6DA10`, keiner weicht
ab (offline). 261 Stellen liest Capstone als Formen, die der SH-3 nicht hat; dort stehen Daten, die wie Code aussehen
(hergeleitet).

```python
from sh import assemble
code = assemble("mov.l =0x0C002CDE,r2\njsr @r2\nnop", origin=0x0C0B0000)
code.bytes                             # die Befehle, dann der Literal-Pool
```

## Firmware

Die Firmware der ESX-1 sind drei Dateien: Bootloader (`.BFS`), OS (`.BSS`) und DSP-Programm (`.BDS`), jede ein
32-Byte-Kopf (`KORG`, Modell `0x71`, Typ, Version) und ihr Inhalt, deren 32-Bit-Wörter zusammen 0 ergeben (offline,
[Start von Bootloader und OS](messungen/2026-11-29-esx-start.md#dateien)). `firmware.py` liest sie aus einem Ordner
(bei Maschine, Startwegen und Prüflauf `--fw-dir`, ohne Vorgabe aus der Umgebung; ein leerer Name ist kein Ordner)
oder als Bytes und weist eine Datei, die keine Systemdatei der ESX-1 ist, mit einer deutschen Meldung ab. Der
Emulator behält nichts davon.

### Profil: wo die Stellen sitzen

Die Adressen der Stellen, die der Emulator anhängt, allein laufen lässt oder als Tabelle liest, sind kein Wissen
des Emulators, sondern Tatsachen eines Builds. `tools/esx/emu/firmware.py` schlägt sie beim Laden nach (`identify`,
Ergebnis `Profile`), wie es der [Emulator der Electribe 2](emulator.md#profil-wo-die-stellen-sitzen) tut:

| Stelle | Datei | Adresse (Bootloader 1.01, OS 1.02) | Was der Emulator damit tut |
|---|---|---|---|
| `copies` | `.BFS` | `0xA0002008` | die Kopierroutine des Bootloaders; aus ihrem Code liest das Profil die Kopiertabelle (sechs Kopien ins SDRAM) |
| `os_start` | `.BFS` | `0xA000230E` | der normale Start; das Profil liest daraus, wohin das OS geladen wird (`0x0C080000`) und wo es beginnt (`0x0C081000`) |
| `after_mode` | `.BFS` | `0xA000218C` | gleich nach der Wahl des Startmodus, r0 ist der Modus (`startmodes.py`) |
| `ecc_page` | `.BFS`, läuft im SDRAM | `0x0C0010EC` | liest eine NAND-Seite mit ihrer ECC (Prüflauf) |
| `word_sum` | `.BFS`, läuft im SDRAM | `0x0C0080B2` | speichert das Wort, das eine Summe zu 0 macht (Prüflauf) |
| `global_defaults` | `.BSS` | `0x0C0B1354`, Tabelle `0x0C0DADAC` | die Vorgaben des [Globalblocks](#der-globalblock) |
| `rotary` | `.BSS` | `0x0C0CA70C`, Tabelle `0x0C0E046A` | die Code-Tabelle des Effect-Schalters |
| `dsp_halt` | `.BSS` | `0x0C0881C4` | die Endlosschleife des DSP-Laders: ein Assert, der Lauf endet |
| `main_loop` | `.BSS` | `0x0C0CBCEA` | die Init-Folge kehrt in die Hauptschleife zurück: der Start ist fertig (`booted`) |
| `recovery` | `.BSS` | `0x0C0C719E` | die Recovery, wenn der Nutzerbereich ungültig ist (nur in den Tests) |
| `all_init` | `.BSS` | `0x0C0BCBB6` | die Routine von "All Init": löscht den Speicher der Patterns (Füllroutine `0x0C02CA1C`), macht Patterns, Songs und den Kopf der Samples und speichert sie ([Patterns beim Start](#nand-als-datei)) |
| `save_patterns` | `.BSS` | `0x0C0B8F48` | speichert die Patterns; das Profil liest daraus, wo sie ihren Puffer holt (`0x0C0CEFB8`) |
| `save_pair` | `.BSS` | `0x0C0B8FAA` | die Schleife darin, zwei Patterns je 32 Sektoren; daraus liest das Profil, wo sie schreibt (`0x0C004AA4`) und den Puffer zurückgibt (`0x0C0CF114`) |
| `bss_clear` | `.BSS` | `0x0C0CC4EC` | der erste Aufruf des OS löscht sein RAM; das Profil liest daraus die zwei Bereiche (`0x0C0ED9F0` bis `0x0C17A3AF`) |
| `kernel_pool` | `.BSS` | `0x0C0CC902` | der Kernel lädt hier, wo sein Speicherpool beginnt und wie groß er ist (`0x0C17A3B0` bis `0x0C1AA3B0`) |
| `key_init` | `.BSS` | `0x0C0CB60E` | die Init-Folge lädt die Tasteninitialisierung `0x0C0CA89A` aus dem Wort `0x0C0CB69C` und ruft sie |

Belege in [Start von Bootloader und OS](messungen/2026-11-29-esx-start.md); die letzten drei braucht der Emulator nicht,
sondern das Patch-System (`os_ram`; [Das Abbild im RAM](messungen/2026-12-06-esx-ausgleichswort.md#das-abbild-im-ram),
[Patcher der ESX-1](esx-patcher.md#speicherorte)), und eine Fassung ohne sie läuft. Gefunden wird eine Stelle an ihrem Code,
nicht an einer Tabelle von Dateihashes. Verglichen werden 32 Befehle (64 Byte), ausgeblendet ist, was vom Ort
abhängt: die Sprungweite von `bra`, `bsr`, `bt`, `bf`, `bt/s` und `bf/s` und der Abstand von `mov.w @(disp,PC)`,
`mov.l @(disp,PC)` und `mova`. Im Repository steht je Stelle nur ein Hash dieser Befehle, ebenso für die zwei
Formen der Blöcke in der Kopierroutine des Bootloaders, nichts von der Firmware. Stimmt die Stelle an der üblichen
Adresse, kostet das nichts; sonst wird die Datei durchsucht (ein bis zwei Sekunden für das OS) und die verschobene
Stelle in `Profile.moved` gemeldet. Fehlt eine nötige Stelle, verweigert der Emulator die Firmware mit ihrem Namen
("Das ist keine ESX-1-Firmware, die der Emulator kennt: main_loop fehlt."), statt an einer falschen Adresse zu haken.
Geprüft ist das Profil nur an Bootloader 1.01 und OS 1.02, jede Stelle sitzt dort genau einmal (`test_firmware`).
Eine andere Fassung läuft, wenn jede nötige Stelle in ihr zu finden ist. Das DSP-Programm sieht das Profil nicht an.

Routinen des Bootloaders laufen aus Kopien im SDRAM, die er beim Start anlegt. Ihre Stellen sind darum
RAM-Adressen, und `identify` findet ihren Code in der `.BFS` über die Kopiertabelle. Das OS läuft dort, wohin der
Bootloader es lädt. Code im SDRAM kann überschrieben werden: Eine Stelle, die die Maschine anhängt, zählt beim
Treffer nur, wenn ihr Code dort noch der des Profils ist.

```sh
tools/emu/.venv/bin/python tools/esx/emu/firmware.py /pfad/zur/firmware                        # das Profil als JSON
tools/emu/.venv/bin/python tools/esx/emu/firmware.py /pfad/zur/firmware --sign bss 0x0C0CBCE4   # Signatur einer neuen Stelle
```

Das JSON hat die Schlüssel der Electribe 2: `build` (die Versionen von Bootloader, OS und DSP-Programm, `1.01/1.02/1.02`),
`moved`, `missing`, `sites` und `values` (darin auch die Kopiertabelle), dazu `os_ram`: die zwei Bereiche, die das OS
löscht, sein Pool und das Wort der Tasteninitialisierung. Den SHA-256 der Dateien nennen die Berichte von Maschine und
Prüflauf.

## Die Maschine

`machine.py` baut die Platine um den Kern, so wie die Firmware sie anspricht (hergeleitet, Einzelheiten in
[Start von Bootloader und OS](messungen/2026-11-29-esx-start.md)):

| Teil | Nachbildung |
|---|---|
| Flash | 512 KiB ab `0x00000000` (`0xA0000000`), die eigene `.BFS` so, wie das Update des Bootloaders sie schreibt: `0x7BFE0` Byte Inhalt, bei `0x7BFE0` der Dateikopf, dahinter Flash-Sektor 10 (16 KiB) für den Röhrenabgleich, hier gelöscht |
| SDRAM | 32 MiB ab `0x0C000000` |
| Chip | `sh7709s.py`: Ports mit Richtung je Pin, Interrupt-Controller mit Prioritäten und INTEVT2, drei Zeitgeber, SCIF, A/D-Wandler, Watchdog; alle übrigen Register wie Speicher, der erste Zugriff wird mit PC notiert |
| Display | `lcd.py`: [HD44780](glossary.md#hd44780) an SC0-SC3, SC5, SC6 und PE2, mit Busy-Flag, CGRAM und den zwei Zeilen der ESX-1 (8 und 6 Zeichen) |
| Tasten | Matrix auf PJ7-PJ4 und Port G, gedrückt liest 0; der feste Kontakt in Zeile 6, Spalte 0 ist geschlossen |
| Lötbrücken | PH4 liest 0 (ESX-1), PG6 liest 1 |
| internes NAND | `nand.py` und `ssfdc.py`: ein SmartMedia-Chip mit 64 MiB, CIS, Blockadressen und ECC; darin das OS ab Sektor 0 (Inhalt, dann Kopf) und das DSP-Programm ab Sektor `0x1000` (die `.BDS` unverändert), der [Globalblock](#der-globalblock) ab Sektor `0x17E0` mit den Vorgaben des OS. Die übrigen Blöcke schreibt das OS selbst |
| Karte | ein zweiter SmartMedia-Chip an CE# PE3 und R/B# PF2; steckt eine Karte, liest PF0 0. `insert_card` und `eject_card` wechseln sie auch im Betrieb ([SmartMedia-Karte](#smartmedia-karte)) |
| LEDs | 13 Zeilen zu 8 im Multiplex: Zeile r über PD3-PD0 = r + 3 gewählt, ihre LEDs auf PC7-PC0. `Machine.leds()` misst an den Pins, welche LED seit dem letzten Aufruf mindestens ein Viertel ihres Zeitanteils getrieben war |
| DMA | vier Kanäle mit SAR, DAR, DMATCR, CHCR und DMAOR. Ein eingeschalteter Kanal endet nach 0,5 µs je Einheit, setzt dann TE und meldet DEI, wenn IE gesetzt ist; die Daten bewegt die Platine (SDRAM als Block, der DSP-Port als Wörter des Briefkastens) |
| Regler | 4 Gruppen zu 4 an AN0-AN3, die Gruppe über PD7 (Bit 0) und PD5 (Bit 1) gewählt: 12 Drehregler, Slider und Ribbon (`machine.KNOBS`), (3,2) und (3,3) sind unbelegt. `Machine.knobs[(Gruppe, Kanal)]` mit 10 Bit; ungesetzt steht ein Regler in der Mitte (`0x200`), das Ribbon losgelassen (`0x3FF`) |
| Effect | ein 16-stufiger Drehschalter auf Tastenzeile 14, sein Code auf den Spalten 0, 1, 4 und 5; `Machine.effect(n)` stellt den FX-Typ 0 bis 15 ein, den das OS lesen soll (die Code-Tabelle `rotary_table` des Profils liest der Emulator aus der eigenen OS-Datei). Beim Einschalten steht er auf 0 (keine Spalte geschlossen); das OS wirkt nur auf einen Wechsel |
| Drehgeber | PH5 (Bit 0) und PH6 (Bit 1), in Ruhe beide 1. `Machine.dial_pins` ist der Zustand; ein Schritt nach oben läuft 1, 0, 2, 3, nach unten 2, 0, 1, 3, je 4 ms, mit 60 ms Pause |
| MIDI | SCIF-Kanal 2: Was das OS sendet, landet in `Machine.chip.tx`, `Machine.midi_out()` holt es als ganze Nachrichten ab. Der Sender braucht keine Zeit, sein FIFO ist immer leer, also läuft TXI2, solange TIE gesetzt ist |
| Bus | was kein Modell bedient, liest sich als 0; die ersten 64 Adressen werden mit PC notiert, die übrigen Zugriffe gezählt |
| DSP | ein Briefkasten am Port `0xA8000000`: Wörter werden gezählt, Daten lesen sich als 0, der Status als `0x0040`, PD6 meldet immer bereit; sobald das OS PH3 auf IRQ3 schaltet, kommt dort der Rahmen-Interrupt des DSP |

Wie die Maschine die Zeit rechnet und wie schnell sie läuft, steht in [Zeit und Takt](#zeit-und-takt).

**Modellannahmen:** ein Befehl je CPU-Takt; das NAND ist nie beschäftigt;
Flash-Sektor 10 ist gelöscht (kein Röhrenabgleich, der TubeGain-Modus zeigt "None"); der Globalblock hat die Vorgaben
des OS;
PHCR beginnt mit allen Pins als Eingang; ein Wortzugriff auf ADDRxH des A/D-Wandlers liefert H im oberen und L im
unteren Byte (das OS liest so, `0x0C0814D8`); ein Regler, den niemand gesetzt hat, steht in der Mitte, das Ribbon losgelassen; eine DMA-Einheit dauert 0,5 µs, damit beide Übertragungen
an den DSP in einen Rahmen passen (wie schnell der DSP sie abnimmt, ist nicht bekannt). Der DSP-Briefkasten meldet im Status Bit 6 gesetzt (fertig) und Bit 2
gelöscht (kein Fehler), weil der Lader `0x0C08819A` auf das eine wartet und beim anderen endgültig anhält; den
Rahmen-Interrupt gibt er alle 64 Abtastwerte bei 44,1 kHz, der echte Abstand ist nicht bekannt. Die Größe des
internen NAND ist geschätzt.

`Machine.run_until(s)` läuft bis zur Gerätezeit `s`, auf den nächsten ganzen CPU-Takt (einen später, wenn das ein
Verzögerungsslot ist: den nimmt die CPU mit seinem Sprung, ohne Interrupt dazwischen); `run(s)` läuft `s` Sekunden ab
jetzt, `time_ns` ist die Gerätezeit in ganzen Nanosekunden.

**Gestartet** (`Machine.booted`, im Bericht `booted_ms`) ist die ESX-1, wenn die Init-Folge des OS in seine
Hauptschleife zurückkehrt (die Stelle `main_loop` des Profils). Das ist ein Ausstieg des Kerns, also auf den Takt
genau: mit neuem NAND bei 2237,2 ms, nach "All Init" bei 739,3 ms; der erste Durchgang der Schleife schreibt das
Hauptbild in den 0,6 ms danach (gemessen im Emulator). Die Maschine der Electribe 2 sieht alle 100 ms Gerätezeit und
am Ende eines `run_until` nach, ob das Hauptbild steht; dort ist `booted_ms` grob.

**Asserts** heißen wie bei der Electribe 2, meinen aber, was die ESX-1 anhält: einen Fehler der CPU (`fault`:
Adressfehler, ungültiger Befehl, mit Code, PC und Adresse; `double`: ein Fehler, während BL gesetzt ist, auf dem Gerät
ein Reset) und das Anhalten der Firmware (`halt`): die Endlosschleife des DSP-Laders (`dsp_halt`), mit PR als `addr`;
das ist dort die Adresse hinter dem letzten Aufruf, den der Lader selbst macht, nicht die seines Aufrufers. Danach
läuft die Maschine nicht weiter.

Zwischen zwei Läufen nimmt die Maschine Eingaben an. `press((Zeile, Spalte), down)`, `knob((Gruppe, Kanal), Wert)`
und `effect(n)` gelten ab sofort. `dial(Schritte)` legt die Pin-Zustände des Drehgebers in Gerätezeit an, hinter den
Schritten, die noch laufen, und der Ruhe nach dem letzten (sein Halten und die Pause); der Lauf plant seine Scheiben
so, dass jeder Zustand auf seinen Takt kommt. `midi(Bytes)` gibt MIDI an den Eingang; vor dem Start verwirft die
Maschine es und zählt es (`midi_dropped`), wie bei der Electribe 2, wo eine Nachricht so früh in einer Assertion endet (**Modellannahme**: an der ESX-1 nicht gemessen). `midi_out()` holt die
gesendeten Nachrichten ganz aus `chip.tx`, eine Clock zwischendurch als eigene Nachricht, ein Running Status
ausgeschrieben; so bleibt `chip.tx` klein. `add_exit(Adresse)` hält einen Lauf vor einem Befehl an, `clear_exits()`
nimmt diese Ausstiege wieder weg, die eigenen der Maschine bleiben.

```sh
tools/emu/.venv/bin/python tools/esx/emu/machine.py --fw-dir /pfad/zur/firmware --seconds 3
```

Der Lauf druckt eine Zeile JSON mit sortierten Schlüsseln, im Aufbau der Electribe 2: `schema` 1, `suite` `boot`,
`core` (der Kern: `sh3-` und der Anfang des SHA-256 von `sh3.c` mit LF als Zeilenende), `hardware_contact` false,
`firmware_sha256` (der `.BSS`), `firmware` (die Versionen der drei Dateien), `build` `esx`, `device_ms`,
`instructions`, `asserts`, `screens` (eine Zahl: alle 100 ms Gerätezeit sieht die Maschine den Text an und zählt ihn,
wenn er ein anderer ist als beim letzten Blick, den ersten Blick mit, wie bei der Electribe 2), `display_sha256` (über
die Zeichencodes beider Zeilen und das CGRAM), `lines` (die beiden Zeilen als Text, eigene Zeichen als `{n}`),
`leds_on` (die LEDs, die in den letzten 100 ms leuchteten, als Zeile mal 8 plus Bit), `nand_writes`, `interrupts`
(die INTEVT2-Codes als Zahlen, die der Interrupt-Controller durchlässt, weil die Firmware ihrer Quelle eine Priorität
gab, wie die freigegebenen Kanäle der Electribe 2; Quellen mit einem gemeinsamen Prioritätsfeld, etwa DEI0 bis DEI3,
stehen zusammen darin), `midi_out` (die gesendeten Nachrichten, hexadezimal), `midi_dropped`, `booted_ms`,
`dsp_words`, `unknown_chip` und `unknown_bus` (Register und Busadressen, die kein Modell bedient). Er enthält keine
Firmwarebytes. Jede Änderung des Texts mit ihrer Gerätezeit hält `Machine.screen_log` (für Startwege und Tests). Nach
einem Assert ist der Exitcode 1. Ein Fehler druckt `Emulation failed: ...` auf stderr, Exitcode 1; fehlt der
C-Compiler für den Kern, sagt er das auf Deutsch. `--fw-dir` ist Pflicht, wie `--vsb` bei der Electribe 2.

Ohne `--nand` und `--nand-dir` entsteht das NAND bei jedem Start neu im Speicher, aus OS und DSP-Programm; ohne
`--card` und `--sm-dir` ist der Schacht leer. Wie das NAND als Datei bleibt und wie eine Karte als Abbild oder Ordner
in den Schacht kommt, steht in [NAND als Datei](#nand-als-datei) und [SmartMedia-Karte](#smartmedia-karte).

Eingaben auf der Kommandozeile haben die Form `WERT@SEKUNDEN` wie bei der Electribe 2 und sind ein Zeitplan über die Aufrufe
der Maschine. `--keys ZEILE,SPALTE[+ZEILE,SPALTE]@T` hält ab `T` Sekunden genau diese Tasten (Scan-Zeile, Spalte 0
bis 5), `--keys @T` lässt alle los; die Option lässt sich wiederholen. Eingaben ab dem Ende des Laufs fallen weg.
"All Init" und danach ein gewöhnlicher Start:

```sh
tools/emu/.venv/bin/python tools/esx/emu/machine.py --fw-dir /pfad/zur/firmware --nand ~/esx.nand --seconds 5.2 \
  --keys 9,0+11,3@0 --keys @0.3 --keys 9,2@0.5 --keys @0.8
tools/emu/.venv/bin/python tools/esx/emu/machine.py --fw-dir /pfad/zur/firmware --nand ~/esx.nand --seconds 1
```

WRITE und SOLO (Zeile 9, Spalte 0 und Zeile 11, Spalte 3) beim Einschalten wählen "All Init", die Taste in Zeile
9, Spalte 2 (PLAY) bestätigt das "Sure?".

`--knob GRUPPE,KANAL,WERT@T` stellt ab `T` Sekunden einen Regler (Gruppe und Kanal 0 bis 3, Wert 0 bis 1023),
`--midi BYTES@T` lässt zur Zeit `T` Bytes am MIDI-Eingang ankommen (hexadezimal, etwa `C005@2.6` für Program Change;
vor dem Start verworfen), `--dial SCHRITTE@T` dreht den Drehgeber (`+1@3`, `-2@3`), `--effect N@T` stellt den
Effect-Schalter auf FX-Typ `N` (er beginnt bei 0, eine 0 wirkt also erst nach einem anderen Typ);
alle lassen sich wiederholen. Welcher Kanal welcher Regler ist, steht in [Start von Bootloader und
OS](messungen/2026-11-29-esx-start.md#bedienfeld-und-midi).

### Der Globalblock

Das OS lädt seine globalen Einstellungen bei jedem Start aus dem NAND-Sektor `0x17E0`, ohne zu prüfen, was es
liest: die MIDI-Kanäle, die Controller-Nummern der Regler, den MIDI-Filter, Clock, AudioIn, ArpCntrl und weitere.
Ein Werksgerät hat dort Korgs Werksdaten (hergeleitet: das OS lädt den Sektor ungeprüft, und "USRVerUp" schreibt
ihn). Die stehen in keiner der drei Dateien, und weder "All Init" noch die Recovery schreiben den Sektor. Der
Emulator legt dort darum die eigenen Vorgaben des OS ab (`0xC0` Byte ab `0x0C0DADAC`, die Stelle `global_defaults` des
Profils), gelesen aus der eigenen
OS-Datei; im Repository steht nichts davon, in einem mit `--nand` behaltenen Abbild steht der Sektor wie OS und
DSP-Programm. Der 32-Byte-Kopf bleibt `0xFF`. Das ist eine
**Modellannahme**: Ob Korgs Werksdaten diesen Vorgaben gleichen, ist **offen**. Mit den Vorgaben laufen Part 10 und
Program Change auf MIDI-Kanal 1, Part 11 auf Kanal 2, die übrigen Parts auf Kanal 10; Clock steht auf Int.

```sh
tools/emu/.venv/bin/python tools/esx/emu/machine.py --fw-dir /pfad/zur/firmware --seconds 3 --midi C005@2.6        # Program Change C0 05 auf Kanal 1: Pattern A.06
tools/emu/.venv/bin/python tools/esx/emu/machine.py --fw-dir /pfad/zur/firmware --seconds 3 --blank-globals        # ohne Globalblock, wie ein gelöschtes Gerät
tools/emu/.venv/bin/python tools/esx/emu/machine.py --fw-dir /pfad/zur/firmware --nand ~/alt.nand --seed-globals   # Vorgaben in ein Abbild ohne Globalblock
```

`--blank-globals` gilt nur für ein neues NAND, `--seed-globals` nur für ein vorhandenes Abbild. Ohne Globalblock
liest das OS lauter `0xFF`: Regler senden Controller `0xFF` auf Kanal 16, Noten gehen mit dem
Status-Byte `0xFF` hinaus, und jeder Kanalbefehl am Eingang wird verworfen. Ein Gerät mit gelöschtem Sektor täte
dasselbe (hergeleitet).

### Alle Startwege

`startmodes.py` startet die eigene Firmware auf jedem Weg, den der Bootloader kennt: normal, jeder Startmodus über
gehaltene Tasten und die zwei Werksmodi über den offenen Kontakt in Zeile 6. Die Wege laufen nebeneinander in
Arbeitsprozessen (`parallel.py`; wie viele, sagt `GELUMPE_JOBS`, sonst alle Kerne bis auf einen), die die Dateien je
einmal bekommen; jeder Weg startet auf einer eigenen Kopie des NAND. Der Startmodus ist r0 an der Stelle `after_mode`
des Profils. Der Bericht ist JSON auf stdout mit `schema` 1, dem SHA-256 der `.BSS`, den Versionen der Dateien und
der Gerätezeit je Weg in ms, je Weg mit dem Startmodus, den Bildschirmen, die mindestens 10 ms standen, dem letzten
Bild, dem Ende des Laufs (`device_ms`, `asserts`, `booted_ms`) und der Zahl der NAND-Schreibzugriffe. Er enthält keine
Firmwarebytes. Exitcode 0 nur, wenn jeder Weg seinen Modus gewählt hat und keiner mit einem Assert (Fehler oder
Halt) endete. Mit vier
Arbeitsprozessen brauchen alle 22 Wege zu 2 s rund 11 s ([Tempo der Prüfungen](#tempo-der-prüfungen)).

```sh
tools/emu/.venv/bin/python tools/esx/emu/startmodes.py --fw-dir /pfad/zur/firmware --seconds 2
GELUMPE_JOBS=4 tools/emu/.venv/bin/python tools/esx/emu/startmodes.py --fw-dir /pfad/zur/firmware --nand ~/esx.nand --only "normal,USERVer.,PCM Ver."
```

`--nand` und `--card` lesen eigene Abbilder und schreiben sie nicht zurück. Die Tasten der Wege und was das Display
im Emulator zeigt, stehen in [Start von Bootloader und OS](messungen/2026-11-29-esx-start.md#tasten-und-startmodi).

## Installation

Der Emulator der ESX-1 nimmt dieselbe Python-Umgebung wie der der [Electribe 2](emulator.md#installation), Python
3.10 oder neuer; Unicorn braucht er nicht. Den SH-3-Kern baut er selbst mit einem C-Compiler, beim ersten Start
([Bauen](#bauen)).

```sh
npm run setup:emu   # einmalig: tools/emu/.venv
```

In der [Desktop-App](development.md#die-app) läuft der Dienst als eigenes [Sidecar](glossary.md#sidecar)
(`Gelumpe ESX Emulator`) neben dem der Electribe 2: Die App startet beide, gibt der Seite beide Links und schreibt
seine Ausgabe nach `~/.gelumpe/esx-emu.log`. Den Kern bringt das Sidecar vorab gebaut mit und lädt ihn beim Start, ein
Compiler ist dort nicht nötig. Für die Prüfung (`POST /check`) startet es seine Arbeitsprozesse aus derselben Datei wie
das der Electribe 2 (`multiprocessing.freeze_support()` in `server.py`), und `tools/emu/build-sidecar.mjs` gibt dem
Bündel `check.py` und die Module mit, die die Arbeitsprozesse nach Namen laden (`test/sidecar-build.test.mjs`;
hergeleitet: im eingefrorenen Bündel lief die Prüfung noch nicht).

In der [Android-App](development.md#android-entwurf) läuft derselbe Dienst in einem eigenen Prozess (`:esx`,
`EmulatorService.kt`), gestartet von der Ein-Taste der gezeichneten ESX-1. Mit `GELUMPE_EMBEDDED=1` prüft er beim Start
seinen Kern mit einem Befehl (`selftest` in `/status`), schreibt den Schlüssel in kein Protokoll und keine Datei, endet
60 s nach der letzten Nutzung und hält die laufende ESX-1 während einer Prüfung an, das NAND vorher gesichert.

Im [Container](development.md#im-container) (`mkdir SD SM`, dann `docker compose up --build`) hört er auf Port 8741,
die Karte ist der Ordner `SM` neben `docker-compose.yaml` (die Dateien unter `SM/card/`), das NAND liegt im Volume
`gelumpe`. Das `Dockerfile` baut den Kern in einer eigenen Stufe mit gcc; das Abbild hat ihn, aber keinen Compiler und
keine Firmware.

## Start

```sh
npm start           # Seite und beide Emulatoren zusammen; Strg+C beendet alles
npm run emu:esx     # nur der Dienst der ESX-1, auf 127.0.0.1:8741
```

Der Emulator der ESX-1 läuft als eigener Dienst neben dem der Electribe 2, mit eigenem Port, eigenem Schlüssel und
eigenen Ordnern. `npm start` startet die Seite und beide Dienste und gibt der Seite unter `/emu.json` beide Ports und
Schlüssel (`esx` ist der der ESX-1); wie bei der Electribe 2 startet es einen Dienst, der von selbst endet, auf
demselben Port neu, und ein Stoppsignal beendet beide. Anderer Port: `ESX_EMU_PORT=9002 npm start`. Einzeln:
`npm run serve` und `npm run emu:esx`, dann den Link öffnen, den der Dienst ausgibt; `tools/emu/start.mjs --esx`
startet `tools/esx/emu/server.py` mit
`E2_EMU_PYTHON`, sonst der venv in `tools/emu/.venv`, sonst `python3` (unter Windows
`tools/emu/.venv/Scripts/python.exe`).

In der Seite (`http://127.0.0.1:8737/`, Bereich "Emulator") wählt das Zahnrad-Menü oben rechts das Gerät,
zuerst die Electribe 2. "ESX-1" zeigt ihre Front auch ohne ihre Dateien: Das Display bietet dann `.BFS .BSS .BDS`
an, und der Ein/Aus-Taster zeigt einige Sekunden "NO FILES", wie die Electribe 2 ohne VSB "NO FIRMWARE". Davor öffnet
sich bei beiden ein Dialog (`site/app/firmware-dialog.mjs`): Er nimmt eine eigene Datei oder Korgs Zip und schaltet das
Gerät damit ein, und er öffnet Korgs Support-Seite, auf der man das Zip herunterlädt. "Emulator zurücksetzen" im selben
Menü löscht nach einer Rückfrage Patterns, Songs und Samples im Emulator, die SmartMedia-Karte bleibt. Die drei
Dateien `.BFS`, `.BSS` und `.BDS` zusammen auf das Display ziehen oder es antippen und sie wählen, in beliebiger
Reihenfolge: Die Seite prüft jede an ihrem Kopf (Typ, Modell `0x71`, Wortsumme; `src/firmware.mjs`, `esxPart`),
behält sie in diesem Browser (IndexedDB) und zeigt die Front der ESX-1, auch wenn dort die Electribe 2
gewählt war; die Wahl folgt. Der Ein/Aus-Taster der Zeichnung schickt sie in der Reihenfolge `.BFS`, `.BSS`, `.BDS` an den Dienst
und schaltet sie ein; bis der Dienst geantwortet hat, bleibt die Wahl gesperrt. Eine VSB bringt die Electribe 2 zurück;
jedes Gerät behält seine Dateien, und nach einem Neuladen zeigt die Seite die ESX-1 wieder, wenn sie zuletzt gezeigt
war. Ein eigenes Fenster des Emulators folgt der Wahl. Eine Datei, die keines von beiden ist, ändert an der gezeigten ESX-1
nichts. Die Dateien gehen nur an den Dienst auf diesem Rechner. Hängt an der Seite eine echte Electribe 2, zeigt die
Zeichnung der Electribe 2 sie; die Front der ESX-1 bleibt die des Emulators.

### Der Dienst

`tools/esx/emu/server.py` hört nur auf `127.0.0.1:8741` (der [Dienst der Electribe 2](emulator.md#der-dienst) auf
8740) und gibt beim Start aus, wo er läuft, welcher Ordner die Karte und welche Datei das NAND ist, zuletzt einen Link
wie `http://127.0.0.1:8737/#esx=8741:<Schlüssel>`: Neben dem `emu=` der Electribe 2 ist `esx=` der Dienst der ESX-1,
beide zusammen `#emu=8740:<Schlüssel>&esx=8741:<Schlüssel>`. Unter `npm start` gibt jeder Dienst seinen eigenen Link
aus; die Seite nimmt den Teil aus dem Link und holt den anderen aus `/emu.json` (`findLink` in
`site/app/emulator.mjs`). Der Schlüssel kommt aus `ESX_EMU_TOKEN`,
sonst ist er neu und zufällig. Andere Seite oder anderer Port: `--page http://127.0.0.1:9000 --port 8742`; eine
weitere erlaubte Seite mit `--allow-origin`, eine andere Adresse mit `--host` oder `GELUMPE_HOST`.

Was nicht vom Gerät abhängt, teilt er mit dem Dienst der Electribe 2 (`tools/emu/http_service.py`): Er nimmt nur
Anfragen mit dem Schlüssel (`X-Emu-Token` oder `?token=`), von einer erlaubten Seite (`Origin`) und an seinen eigenen
Host an, denn jede Webseite im Browser kann `127.0.0.1` erreichen. Jede Antwort ist JSON, ein Fehler
`{"error": "<deutscher Satz>"}`: 400 für eine falsche Eingabe, 409 für einen Wunsch zur falschen Zeit, 413 für einen zu
großen Körper, 500, wenn die Maschine nicht startet.

| Route | Wirkung | bei der Electribe 2 |
|---|---|---|
| `GET /status` | der Status: `state` (`empty`, `loaded`, `running`, `stopped`, `crashed` oder `off`), `booted` (die Hauptschleife des OS begann, `Machine.booted`), `speed`, `device_ms`, `error`, `card` (`{"name": "SmartMedia-Karte"}` oder `null`), `firmware` | gleich |
| `GET /events` | der Ereignisstrom (Server-Sent Events): `status`, `display`, `leds`, `sd`, `nand`; alle 15 s ein Lebenszeichen | `flash` statt `nand`, dazu `shade`, `backlight`, `ledtrace`, `midi` |
| `POST /firmware` | die drei Dateien der Firmware hintereinander (unten) | eine VSB |
| `POST /nand` | ein NAND-Abbild, 69.206.016 Byte, für Tests und Werkzeuge; mit NAND-Datei wird es ihr Inhalt | `POST /flash` |
| `POST /start`, `POST /stop` | die ESX-1 einschalten (auch neu), anhalten; `POST /start` mit Tasten, die beim Einschalten gehalten sind (unten) | gleich, ohne gehaltene Tasten |
| `POST /input` | ein Bedienelement ([Bedienung](#bedienung)) | gleich |
| `POST /check`, `GET /check/progress` | die [Prüfung vor dem Export](#startphase-und-prüfung-vor-dem-export) einer Kopie der `.BSS` und ihr Stand (unten) | gleich, dazu `hardware` |
| `GET /sd`, `POST /sd/insert`, `/sd/eject`, `/sd/open`, `/sd/system` | die [SmartMedia-Karte](#smartmedia-karte) | dazu `/sd/card` |

**`POST /firmware`** nimmt einen Körper aus `.BFS` (524.288 Byte), `.BSS` (2.097.152 Byte) und `.BDS` (983.040 Byte),
in dieser Reihenfolge, jede Datei, wie sie ist: zusammen 3.604.480 Byte, wie eine VSB bei der Electribe 2 eine feste
Größe hat. Jeder Teil wird als eigene Datei gelesen (`firmware.read_part`: Korgs Kopf, der Typ, den er nennt, die
Wortsumme), die drei zusammen als Firmware der ESX-1. Ein kürzerer Körper, eine vertauschte Reihenfolge ("Die
.BFS-Datei ist eine BSS-Datei, keine BFS-Datei.") oder eine beschädigte Datei kommt mit 400 und einem deutschen Satz
zurück, ein längerer mit 413. Die Größen sind die von Bootloader 1.01, OS 1.02 und DSP-Programm 1.02: Der Bootloader
füllt den Flash von 512 KiB, OS und DSP-Programm füllen ihre Bereiche im NAND (`Firmware.os_sectors`, `dsp_sectors`). Eine
Firmware, deren Stellen das [Profil](#profil-wo-die-stellen-sitzen) nicht findet, lädt er und nennt den Grund;
starten lässt sie sich nicht. `firmware` im Status ist `build` (`esx`, oder `null` mit dem Grund in `reason`),
`versions` (`bootloader`, `os`, `dsp`) und `sha256` (dieselben Schlüssel, der SHA-256 jeder Datei). Die hochgeladenen
Dateien legt der Dienst nicht ab; OS und DSP-Programm stehen nach dem ersten Start in der NAND-Datei ([Dateien des
Dienstes](#dateien-des-dienstes)).

**`POST /start`** nimmt einen leeren Körper oder `{}` und startet dann ohne gehaltene Tasten. Mit
`{"held": [[Zeile, Spalte], ...]}` hält der Dienst diese Tasten vom Einschalten an, wie `startmodes.py` sie hält, und
lässt sie nach 0,3 s Gerätezeit los (`startmodes.HOLD_S`); lässt die Seite eine davon vorher mit `POST /input` los,
gehört sie von da an der Seite. Jede Taste
wird geprüft wie bei `POST /input` ("button: row muss zwischen 0 und 15 liegen."), eine falsche kommt mit 400 zurück,
und nichts startet. So erreicht die Seite die Startmodi des Bootloaders ([Alle Startwege](#alle-startwege)), etwa ND
VerUp mit PATTERN und StepEdit, `{"held": [[9, 5], [10, 5]]}`. Die Electribe 2 braucht das nicht: Ihr Update läuft aus
dem Menü.

Mit `{"controls": [...]}` stehen die Regler und der Effect-Schalter ab dem Einschalten, jede Eingabe wie bei `POST /input`,
nur `knob` und `effect`. Die Seite schickt so die Stellungen ihrer Zeichnung mit (`start` in `data/panel-esx.mjs`); ohne sie
stehen die Regler in der Mitte.

**`POST /check`** ist die [Prüfung vor dem Export](#startphase-und-prüfung-vor-dem-export) im Dienst, wie bei der
Electribe 2 ([Startphase und Prüfung vor dem Export](emulator.md#startphase-und-prüfung-vor-dem-export)): Der Körper
sind das Original und die Kopie hintereinander, jedes wie `POST /firmware` es nimmt (`.BFS`, `.BSS`, `.BDS`), zusammen
7.208.960 Byte. Nur die `.BSS` darf sich unterscheiden; eine andere Größe, eine andere `.BFS` oder `.BDS` in der Kopie
oder ein Original, das sich nicht als Firmware lesen lässt, kommt mit 400 zurück. Die `.BSS` der Kopie liest erst
`check.py`: Stimmt ihre Wortsumme nicht, scheitert dort `header`. `?allow=Stelle:Länge,...` und
`allowCode=Stelle:Länge,...` (Dateioffsets in der `.BSS`) gehen als `--allow` und `--allow-code` an `check.py`,
`quick=1` als `--quick`, `foreign=1` als `--foreign`. Die Startwege booten von dem NAND, von dem auch die ESX-1 des
Dienstes startet (die [NAND-Datei](#nand-als-datei), sonst ein hochgeladenes, sonst ein neues), die Fälle
(Notschalter und DSP-Schnittstelle) auf einem neuen NAND aus der Kopie, wie in CI; die Datei bleibt, wie sie ist. Es
läuft eine Prüfung zugleich, eine zweite kommt mit 400 ("Es läuft schon eine Prüfung.") zurück, wie bei der
Electribe 2. Die Antwort ist das Ergebnis von `check.py`, `{ok, checks, changed}`; lässt sich der Kern nicht bauen,
kommt 500 mit demselben Satz wie bei `POST /start`. Während sie läuft, liefert `GET /check/progress` den Stand in der
Form der Electribe 2 (`state` `idle`, `running`, `done` oder `failed`, dazu `total`, `done`, `ok`, `fail` und je Gruppe
Name, Zustand und Zähler; `tools/emu/progress.py`, die Gruppen "Start", "Notschalter" und "DSP-Schnittstelle"). Im
eingefrorenen Dienst der App merkt sich `check.py` das ganze Ergebnis für dieselben Dateien und dasselbe NAND
(`bootcache.cached_result`, [Startphase und Prüfung vor dem Export](#startphase-und-prüfung-vor-dem-export)); ein
gemerktes Ergebnis meldet keinen Fortschritt, wie bei der Electribe 2. `hardware` nimmt die Route nicht: Es gibt eine
ESX-1, ihr NAND ist das des Dienstes.

**Ereignisse.** `display` ist, was das Display zeigt, als Base64: die Zeichencodes der beiden Zeilen (8 und 6 Byte),
dahinter die 64 Bytes des CGRAM mit den eigenen Zeichen des [HD44780](glossary.md#hd44780); ein ausgeschaltetes Display
zeigt Leerzeichen. `leds` sind die LEDs, die in einem Schritt von 20 ms Gerätezeit leuchteten (`Machine.leds`), als
`{Zeile * 8 + Bit: 255}`, gezählt wie `leds_on` im Bericht von `machine.py`. `sd` ist `{written, busy}`: die
Programmier- und Löschbefehle des Kartenchips und ob die Firmware gerade auf die Karte schreibt; gelesene Seiten zählt
der Kartenchip nicht. `nand` ist `{"loaded": true}` nach `POST /nand`.

Die Firmware läuft in Gerätezeit, nie schneller als das Gerät; hängt der Dienst hinterher, läuft er von dort in
Echtzeit weiter, ohne aufzuholen. Der Status nennt jede Sekunde das Tempo (`speed`, Gerätezeit je Sekunde Wanduhr).
`--unthrottled` (nur für Tests) lässt ihn so schnell laufen, wie der Rechner kann, und meldet dann alle 20 ms
Gerätezeit `device_ms`. Das NAND schreibt er wie den Flash der Electribe 2 zurück: jede Sekunde, solange die Firmware
oder der Start es geändert hat, und wenn die Maschine anhält. Den Cache der [Boot-Snapshots](#boot-snapshots) nimmt
er nicht, jeder Start läuft vom Einschalten, wie im Dienst der Electribe 2.

**Gemessen** auf einem AMD Ryzen 7 3800X unter Windows 11 mit `cl` ([ESX-1-Emulator:
Tempo](messungen/2026-11-30-esx-tempo.md#der-dienst)): Der erste Start mit neuem NAND (Recovery, Hauptschleife bei
2,24 s Gerätezeit) meldet `booted` nach 4,35 s Wanduhr, mit `--unthrottled` nach 3,55 s, gezählt ab `POST /start`
(Median aus drei, auf sonst ruhiger Maschine). Im Hauptbild meldet der Status dann `speed` 1,00, also Echtzeit. Rechnen
daneben andere Programme, sinkt es, weil der Kern auf diesem Rechner im Hauptbild nur rund 12 % schneller als das Gerät
ist ([Tempo des Emulators](#tempo-des-emulators)): gemessen 0,51 bis 1,02 mit dem Kern vom 2026-11-30, der im Hauptbild
bis auf rund 1 % so schnell war ([Mit anderer Last](messungen/2026-11-30-esx-tempo.md#der-dienst)); dass es mit dem
Kern im Code ebenso sinkt, ist **hergeleitet**. Beim Start mit neuem NAND ist es kleiner, wie die Fenster dort: 0,17
in der ersten Sekunde (der Bootloader liest das OS Byte für Byte), 0,53 in der zweiten, 1,0 in der Recovery und 0,5,
während das OS den Nutzerbereich schreibt und das DSP-Programm lädt.

Ohne C-Compiler startet der Dienst trotzdem; fehlen Compiler und gebauter Kern, sagt er es beim Start auf stderr (ein
`CC`, das kein Programm nennt, zählt als fehlender Compiler). Einen vorab gebauten Kern, wie ihn App und Container
mitbringen ([Bauen](#bauen)), lädt er beim Start, so wie der Dienst der Electribe 2 beim Start Unicorn lädt; lässt er
sich nicht laden (für einen anderen Prozessor gebaut, eine Funktion von `sh3.c` fehlt), steht das ebenso auf stderr
("Der SH-3-Kern `sh3-<Hash>-<System>-<Prozessor>.<Endung>` lässt sich nicht laden:" und was das System sagt). Sonst
baut erst `POST /start` den Kern (`native.py`, [Bauen](#bauen)). Fehlt der Compiler, antwortet der Dienst mit 500
und dem Satz, den auch `machine.py` dann sagt ("Der SH-3-Kern lässt sich nicht bauen: einen C-Compiler installieren
oder CC setzen", mit dem Verweis auf den Abschnitt "Bauen"), und der Status trägt ihn als `error`, wie der Dienst der
Electribe 2 ein fehlendes Unicorn meldet. Scheitert der Bau selbst, nennt der Satz den Compiler ("Der SH-3-Kern ließ
sich nicht bauen: cl failed for sh3.c."), wie der Dienst der Electribe 2 ein anderes fehlendes Modul nennt. Was der
Compiler sagte, steht auf stderr.

**Was der Dienst nicht hat, und warum:**

- `POST /midi` und das Ereignis `midi`: Keine Seite nimmt MIDI der ESX-1, der Editor spricht nur die
  [SysEx](glossary.md#sysex) der Electribe 2. Was das OS am MIDI-Ausgang sendet, holt der Dienst nach jedem Schritt ab
  (`Machine.midi_out`), damit `chip.tx` klein bleibt, und verwirft es. MIDI hinein bleibt bei `machine.py --midi`.
- `POST /sd/card`: Bei der Electribe 2 stellt die Route Schreibschutz und Fehlerfälle der Karte im Schacht; der
  Emulator der ESX-1 bildet beides nicht nach.
- `shade`, `backlight` und `ledtrace`: Das Display hat Zeichen statt Pixel, sein Licht ist nicht nachgebildet, und die
  LEDs misst die Maschine als Anteil an der Zeit, nicht als einzelne Wechsel.
- Den Zustand `hung`: Kein Zähler der ESX-1 ist als Lebenszeichen belegt (ihre CPU schläft nie), darum meldet der
  Dienst nie einen Hänger, wie der der Electribe 2 bei einer Maschine ohne diesen Zähler.

Der Dienst endet mit dem Prozess, der ihn gestartet hat (`--parent-pid`, mehrfach möglich), und auf SIGTERM und SIGHUP
auf demselben Weg wie mit Strg+C: Er hält die Maschine an, schreibt NAND und Karte zurück und nimmt `service.json` weg.
Hängt dieser Weg länger als 10 Sekunden, beendet er sich hart. `--ephemeral` (nur für Tests) löscht am Ende Karten-
und NAND-Ordner, verlangt `--sm-dir` unterhalb des temporären Ordners und legt das NAND dann nach `<sm-dir>/nand`.
Seine Tests laufen ohne Firmware und ohne C-Compiler (`test_server`, auch in `npm test`; die Prüfung dort mit einem
nachgestellten `check.py`). Mit der eigenen Firmware fahren `test/esx-emulator-service.test.mjs` und
`test/esx-emulator-update.test.mjs` ihn über HTTP, der zweite die Probe eines Updates wie
`test/emulator-update.test.mjs` bei der Electribe 2 (unter [SmartMedia-Karte](#smartmedia-karte)).

### Dateien des Dienstes

| Pfad | Inhalt | Anderer Ort |
|---|---|---|
| `~/.gelumpe/nand/esx.nand` | internes NAND der ESX-1, 69.206.016 Byte | `GELUMPE_NAND_DIR` oder `--nand-dir` |
| `~/.gelumpe/sm/card/` | Ordner der SmartMedia-Karte | `GELUMPE_SM_DIR` oder `--sm-dir /pfad` (die Karte ist dann `<pfad>/card/`) |

Beide enthalten Firmware oder Nutzerdaten und gehören nie ins Repository. Neben dem Kartenordner liegen `service.json`
(Port, Schlüssel, Prozessnummer und App-Version; unter Linux und macOS nur für den Besitzer lesbar; weg, wenn der Dienst
endet) und `.lock`, wie bei der Electribe 2. Die App liest diese `service.json` wie die der Electribe 2 und nimmt einen
laufenden Dienst ihrer Version, statt einen zweiten zu starten ([Die App](development.md#die-app)).

### Bedienung

`POST /input` nimmt ein Bedienelement als JSON, in der Form der Electribe 2, so weit die ESX-1 es hat:

| `kind` | Felder | Wirkung |
|---|---|---|
| `button` | `row` 0 bis 15, `column` 0 bis 5, `down` | hält die Taste der Scan-Zeile und Spalte oder lässt sie los (`Machine.press`) |
| `knob` | `index` 0 bis 13 (Gruppe mal 4 plus Kanal), `value` 0 bis 1023 | stellt einen Regler, den Slider oder das Ribbon auf den Wert des 10-Bit-Wandlers (`Machine.knob`); (3,2) und (3,3) sind unbelegt |
| `encoder` | `index` 0, `delta` -16 bis 16 | dreht den Drehgeber um so viele Schritte (`Machine.dial`) |
| `effect` | `value` 0 bis 15 | stellt den Effect-Schalter auf den FX-Typ (`Machine.effect`) |
| `power` | `down` | Ein/Aus (unten) |

Welche Taste, welcher Regler und welche LED was ist, steht in [Start von Bootloader und
OS](messungen/2026-11-29-esx-start.md#bedienfeld-und-midi). Ein Wert außerhalb seines Bereichs kommt mit 400 und einem
deutschen Satz zurück ("knob: value muss zwischen 0 und 1023 liegen."), ebenso jede Eingabe, solange die ESX-1 nicht
läuft; nur das Loslassen von Ein/Aus geht immer. Eine Eingabe gilt ab dem nächsten Schritt von 20 ms Gerätezeit, in
ihrer Reihenfolge. Eine Taste behält dabei jeden Zustand mindestens 0,1 s Gerätezeit (`KEY_HOLD_NS`, **Modellannahme**:
ein kurzer Druck mit dem Finger): Kommt ihr Loslassen früher, etwa mit dem Drücken zusammen von einem Klick, warten
das Loslassen und alle Eingaben danach. Im selben Schritt gedrückt und losgelassen sähe das OS die Taste nie (**gemessen im
Emulator**: ab 0,5 ms gedrückt nimmt es sie, [Bedienfeld](messungen/2026-12-02-esx-front.md#tasten)). Die Zustände des
Drehgebers legt die Maschine in Gerätezeit hintereinander (je 4 ms, dazu 60 ms Pause je Schritt), schnelles Drehen
stapelt sich also.

**In der Seite** liegt unter dem Display die Front der ESX-1 (`site/app/panel-esx.mjs`), eine eigene schematische
Zeichnung in den Farben der Seite, kein Bild des Geräts; Tasten, Abschnitte und Lage folgen der Abbildung der Front
im Handbuch ([Lage auf der Front](messungen/2026-12-02-esx-front.md#lage-auf-der-front)). Tasten und Ein/Aus mit Maus
oder Enter/Leertaste halten, ein Klick ist ein kurzer Druck. Solange die ESX-1 aus ist, geht keine Taste an den Dienst:
Ein Klick (oder Enter, Leertaste) hält sie für den nächsten Start, gezeichnet mit einem Rahmen in der Akzentfarbe und
mit `aria-pressed`, ein zweiter Klick lässt sie los. Ein/Aus startet dann mit ihnen gehalten (`POST /start` mit `held`,
die Tasten als Zeile und Spalte wie in `data/panel-esx.mjs`); so wählt die Seite einen Startmodus des Bootloaders, etwa
ND VerUp mit PATTERN und STEP EDIT ([Alle Startwege](#alle-startwege)). Läuft die ESX-1, sind sie wieder los. SHIFT
rastet mit einem kurzen Klick ein wie bei der Electribe 2, ebenso PART MUTE, SOLO und PATTERN SET, die am Gerät gehalten
werden, während ein Part oder ein Step dazukommt (eine Maus hält nur eine Taste); ein zweiter Klick löst sie, länger
gehalten wirken sie wie am Gerät. Die
zwölf Drehregler mit Mausrad, Ziehen oder Pfeiltasten (die Seite zeigt 0 bis 127 und schickt 0 bis 1023), ein Klick öffnet das Feld für den Wert; der Slider
genauso, als Schieber gezeichnet; das Ribbon mit Ziehen oder Leertaste plus Pfeiltasten (berührt unten 0 bis oben
832, losgelassen 1023); der Effect-Schalter in 16 Stellungen, die Namen der Effekte stehen um ihn herum, der gewählte hell; der Drehgeber endlos, ein
Schritt je Rastung. MASTER VOLUME, TUBE GAIN und AUDIO IN LEVEL sind gezeichnet und schicken nichts: Keine Firmware
liest sie. Die beiden Röhren im Fenster oben sind nur gezeichnet. Welche Zahl zu welchem Bedienelement gehört, steht in `data/panel-esx.mjs`. Die Seite schickt jedes
Drücken und Loslassen in seiner Reihenfolge und verlängert nichts, wie bei der Electribe 2; dass ein Klick lang genug
gedrückt ist, macht der Dienst (oben). **Gemessen im Emulator** über die Seite: ein Klick auf GLOBAL öffnet `Metronom`,
PART MUTE eingerastet plus ein Part schaltet dessen Balken im Display um.

**Ein/Aus** (`power` mit `down: true`): Läuft die ESX-1, ist sie sofort aus, Display und LEDs werden dunkel (auch für
eine Seite, die sich danach verbindet), NAND und Karte werden zurückgeschrieben, der Zustand ist `off`; ist sie aus,
startet ein Druck sie neu. Loslassen tut nichts, auch nicht nach dem Ausschalten. Die Antwort auf `POST /input` trägt
den Zustand von vor der Eingabe; das Aus kommt als Ereignis `status`, und die Seite nimmt den Zustand einer Antwort
nicht, wenn seit der Eingabe ein Ereignis `status` kam. **Modellannahme:** Der Schalter trennt die Versorgung sofort; ob die
Firmware beim Ausschalten noch etwas tut, ist **offen**.

Tasten, die beim Einschalten gehalten werden ([Alle Startwege](#alle-startwege)), erreichen den Bootloader nur, wenn
sie gleich nach `POST /start` kommen: Eingaben nimmt der Dienst erst bei laufender ESX-1 an, eine Eingabe gilt ab dem
nächsten Schritt von 20 ms, und der Bootloader liest die Tasten, bevor er seinen Modus zeigt, im Schritt von 20 bis
40 ms Gerätezeit (**gemessen im Emulator**: WRITE und SOLO direkt nach der Antwort auf `POST /start` geben "All
Init", im Takt 0,05 s später nicht mehr, mit `--unthrottled` 0,1 s später nicht mehr; der Start läuft dann wie ohne
Tasten; [Der Dienst](messungen/2026-11-30-esx-tempo.md#der-dienst)). Verlässlich hält sie `POST /start` mit `held`
([Der Dienst](#der-dienst)), auf der Kommandozeile `machine.py` und `startmodes.py`; die Seite schickt gehaltene Tasten
darum gleich mit `POST /start`.

### Editor und MIDI

Der Editor ist für die Electribe 2: Keine seiner Seiten nimmt die Dateien der ESX-1. Solange die Seite die ESX-1 zeigt,
gibt der Emulator keine Firmware heraus (`emulator.firmware` ist nur die VSB), sein MIDI-Port gilt nicht als laufend
und schickt nichts, und `lack()` nennt für jede Funktion den Grund aus `src/firmware.mjs` (`lackOf("esx")`, Build
`esx` in `FEATURES`, jede Funktion bis auf `patches` aus): Presets, Modulationen, Samples, das Terminal und die Probe des Effekt-Editors
bekommen die Dateien nie, die Seiten Presets und Modulationen sind zu, mit "Nicht mit der ESX-1" als Hinweis
(`test/firmware.test.mjs`, `test/e2e/emulator-esx.e2e.mjs`). Die Patches gehen auf die ESX-1 nur über ihren eigenen
Weg auf der Seite Patcher ([Die Seite Patcher](esx-patcher.md#die-seite-patcher)).
MIDI der ESX-1 nimmt die Seite nicht, der Dienst hat dafür keine Route ([Der Dienst](#der-dienst)).

Die Karte im Zahnrad-Menü ist die des gezeigten Geräts: bei der ESX-1 ihre SmartMedia-Karte, über die Routen `/sd`
ihres Dienstes ([SmartMedia-Karte](#smartmedia-karte)). Das Fenster des Emulators (eigenes Fenster) trägt beide Links
und zeigt dasselbe Gerät.

## SmartMedia-Karte

Der Kartenschacht der ESX-1 ist nachgebildet: ein zweiter SmartMedia-Chip (`nand.py`, `ssfdc.py`) an CE# PE3, und PF0
liest 0, solange eine Karte steckt. Sein Medium ist ein Abbild mit FAT12 (`fat12.py`): eine Partitionstabelle, eine
FAT12-Partition, der Datenbereich auf einer Blockgrenze, 32 Sektoren je Cluster, nur der Hauptordner mit 8.3-Namen.
Der Bootloader liest die Karte beim Start (die Updates von OS und DSP-Programm, [Alle Startwege](#alle-startwege)),
das OS in seinem Kartenmenü: GLOBAL, dann SHIFT gehalten und die Taste in Zeile 7, Spalte 4 öffnet `CardMenu` mit
`Load`, `Save`, `Format` und `Delete`; der Drehgeber wählt, dieselbe Taste ohne SHIFT nimmt die Wahl. Ohne Karte steht
dort `No Card` `Error`. `Load`, `All` listet die `.ESX`-Dateien der Karte mit ihrem Namen ohne Endung, `Save`, `All`,
`USER` schreibt `USER.ESX`, `Format` fragt `Sure?` und formatiert nach `Yes` (**gemessen im Emulator**,
[Start von Bootloader und OS](messungen/2026-11-29-esx-start.md#das-interne-nand-und-die-karte)). Zeile 7, Spalte 4
ist Step 16, über dem CARD steht ([Bedienfeld](messungen/2026-12-02-esx-front.md)).

**Die Karte ist ein Ordner.** `~/.gelumpe/sm/card/`, nie im Repository, denn die Karte kann Korgs Dateien enthalten.
Anderer Ort: `GELUMPE_SM_DIR` oder `machine.py --sm-dir /pfad` (die Karte ist dann `<pfad>/card/`); `--sm-dir` ohne
Pfad nimmt den festen Ort. Ein zweiter Emulator auf demselben Ordner wird abgelehnt (über `.lock` daneben, wo es
`flock` gibt; unter Windows nicht).

**Einlegen.** `CardStore.insert()` (`cardstore.py`) kopiert die Dateien des Ordners in ein FAT12-Abbild im Speicher
(64 MiB, die größte Karte, die `fat12.py` anlegt) und schützt den Ordner vor Schreiben (Dateien 0444, der Ordner 0555;
Windows kennt keine schreibgeschützten Ordner, dort nur die Dateien), solange die Karte drin ist. Das Abbild ist das
Medium des Kartenchips. Nur der Hauptordner kommt auf die Karte: Ein Unterordner bleibt im Ordner, unberührt. Ein Name,
der kein 8.3-Name ist, steht auf der Karte in Großbuchstaben und gekürzt, andere Zeichen als `_` (`song one.esx`
wird `SONG_ONE.ESX`), der Ordner behält ihn; zwei Namen, die so gleich werden, kommen einmal auf die Karte. Versteckte
Dateien und Verknüpfungen werden nicht kopiert. Was die Firmware auf der Karte ändert, wird eine Sekunde nach dem
letzten Schreiben (spätestens nach einer Minute Dauerschreiben) und beim Ziehen in den Ordner übernommen: neue und
geänderte Dateien werden geschrieben, Dateien, die die Firmware gelöscht hat, verschwinden. Gelöscht oder überschrieben
wird nur, was beim Einlegen auf der Karte war: Legt die Firmware eine Datei an, deren Name im Ordner schon eine Datei
trägt, die nicht auf der Karte war (eine, die wegen eines doppelten 8.3-Namens draußen blieb, oder eine, die unter
Windows trotz Schutz in den Ordner kam), bleibt die Datei im Ordner, wie sie ist, und `sync_error` nennt sie. Ob eine
Datei sich geändert hat, entscheidet ihr Inhalt, nicht Größe, Cluster und Datum: Das OS liest keine Uhr, es schreibt
`USER.ESX` mit dem 01.01.2003, 0:00 Uhr, gleich wann es sichert, und fasst die Uhr des Chips nicht an (**gemessen im
Emulator**, [Start von Bootloader und OS](messungen/2026-11-29-esx-start.md#das-interne-nand-und-die-karte)). Passen
die Dateien nicht in 64 MiB oder sind es mehr als 256, wird das Einlegen abgelehnt.

**Formatieren** geschieht an der Firmware (`CardMenu`, `Format`). Korgs Formatierung schreibt dieselbe
Partitionstabelle, denselben Startsektor bis auf seine erweiterten Felder (Byte 38 ist 0, keine
Datenträgerbezeichnung), dieselben FATs und einen leeren Hauptordner wie `fat12.py`, auf Karten mit 32 und 64 MiB
(**gemessen im Emulator**, [Start von Bootloader und
OS](messungen/2026-11-29-esx-start.md#das-interne-nand-und-die-karte)); `fat12.py` liest sie, und der Ordner wird
entsprechend geleert: Was beim Einlegen auf der Karte war, verschwindet. Liest sich eine Karte nicht als dieses Format,
etwa eine gelöschte, übernimmt der Emulator nichts in den Ordner und nennt den Grund in `sync_error`; gelöscht wird
dann nichts.

**Einlegen und Ziehen im Betrieb:** `Machine.insert_card(abbild)` und `eject_card()` wirken zwischen zwei Läufen, auch
während das OS läuft. Das OS fragt PF0 im Hauptbild nicht ab, sondern jedes Mal, wenn es zur Karte geht
(die Routine des Bootloaders `0x0C00608C`, entprellt in `0x0C007604`); es bemerkt den Wechsel also beim nächsten Blick,
im Kartenmenü (**gemessen im Emulator**, [Start von Bootloader und
OS](messungen/2026-11-29-esx-start.md#das-interne-nand-und-die-karte)). Beim Ziehen wird übernommen, was die Firmware
bis dahin geschrieben hat; ein halb geschriebener Stand bleibt so halb, wie er war, wie bei einer gezogenen Karte. Ein
Lauf, der mit eingelegter Karte abbricht, hinterlässt den Ordner schreibgeschützt; der nächste gibt ihn wieder frei.

**Im [Dienst](#der-dienst)** steckt eine eingelegte Karte vom Einschalten an und lässt sich im Betrieb einlegen und
ziehen; beim Anhalten wird sie zurückgeschrieben. Die Routen, mit Schlüssel und Herkunft wie die übrigen, sind die der
Electribe 2, so weit die Karte der ESX-1 sie braucht:

| Route | Wirkung |
|---|---|
| `GET /sd` | Ordner, eingelegt, läuft die ESX-1, schreibt die Firmware gerade (`busy`), letzter Übernahmefehler (`error`), die Karte (`{"mib": 64}`), die Programmier- und Löschbefehle ihres Chips (`stats`) |
| `POST /sd/insert`, `POST /sd/eject` | Karte einlegen (Körper leer oder `{}`, die Karte hat keine Optionen), ziehen |
| `POST /sd/open` | Ordner im Dateimanager zeigen |
| `POST /sd/system` | Körper: eine `.BSS` der ESX-1, 2.097.152 Byte. Legt sie als `SYSTEM.BSS` in den Hauptordner und die Karte ein (eine eingelegte wird dafür kurz gezogen); die Antwort ist die von `GET /sd` mit `system`, dem Namen der Datei. So probt die Seite ein Update |

**Ein Update proben.** Die Kopie liegt dann dort, wo ND VerUp (PATTERN und StepEdit beim Einschalten) sie sucht: als
einzige `.BSS` im Hauptordner. Zwei ganze Kopien nimmt der Bootloader nicht, er meldet `FileLdEr` `IPLMod` und schreibt
nichts; eine zweite `.BSS` von 4 KiB stört ihn nicht (**gemessen im Emulator**, [ND
VerUp](messungen/2026-12-06-esx-ausgleichswort.md#nd-verup-nimmt-eine-kopie-die-im-letzten-wort-ausgeglichen-ist)).
Liegt darum im Ordner schon eine andere Datei, die auf der Karte eine `.BSS` wird (gleich welcher Größe, nach ihrem
8.3-Namen, also auch `esx0102n.bss` oder `OLD.BSS1`), lehnt der Dienst mit 400 ab und nennt sie, bevor er die Karte
zieht; er verschiebt und löscht keine Datei des Nutzers. Eine `SYSTEM.BSS`, die schon da ist und sich unterscheidet,
behält er im Unterordner `vorher/` als `SYSTEM-vorher.BSS`, die nächste als `SYSTEM-vorher-2.BSS` und so fort, nie
überschrieben, wie `SYSTEM-vorher.VSB` bei der Electribe 2; ein Unterordner kommt nicht auf die Karte. Der Körper muss
sich als `.BSS` der ESX-1 lesen lassen (`firmware.read_part`: Korgs Kopf, der Typ, die Wortsumme; dazu das Modell `0x71`
wie bei `POST /firmware`), sonst 400; ohne Kartenordner antworten alle Routen unter `/sd` mit 404. Dann `POST /start`
mit `{"held": [[9, 5], [10, 5]]}`: Der Bootloader schreibt das OS ins NAND und zeigt `Complete` `UpDate` und `Turn OFF`
`Please` im Wechsel (**gemessen im Emulator**, [Start von Bootloader und
OS](messungen/2026-11-29-esx-start.md#tasten-und-startmodi)); aus und wieder ein startet die ESX-1 von dem NAND und der
Status nennt die Kopie ([NAND als Datei](#nand-als-datei)). Das fährt `test/esx-emulator-update.test.mjs` mit der
eigenen Firmware (**gemessen im Emulator**): eine Kopie mit einer Änderung im freien Platz hinter dem Speicherpool,
gebaut im Test mit `applyPatches`, auf die Karte, ND VerUp, aus und ein, dann das Original denselben Weg zurück; das
NAND hält danach wieder Korgs OS.

**Auf der Kommandozeile** steckt die Karte vom Einschalten an. `--sm-dir` legt den Ordner ein und nach dem Lauf wieder
heraus; was nicht auf die Karte kam, nennt der Lauf auf stderr, und scheitert das Übernehmen (auch für eine Datei, die
er nicht überschreibt), sagt er das dort und endet mit Exitcode 1. `--card DATEI` steckt statt des Ordners ein Abbild als Datei in den Schacht und schreibt es nach dem
Lauf zurück. `fat12.py` macht eines aus eigenen Dateien (16, 32 oder 64 MiB), listet es, prüft seine Tabellen und gibt
eine Datei aus, wie `fat32.py` bei der Electribe 2:

```sh
tools/emu/.venv/bin/python tools/esx/emu/fat12.py new ~/karte.nand --size 32 /pfad/zur/firmware/ESX0102N.BSS
tools/emu/.venv/bin/python tools/esx/emu/fat12.py ls ~/karte.nand
tools/emu/.venv/bin/python tools/esx/emu/fat12.py check ~/karte.nand      # "ok", wenn die Tabellen stimmen
tools/emu/.venv/bin/python tools/esx/emu/fat12.py cat ~/karte.nand ESX0102N.BSS | sha256sum   # die Datei, wie sie hineinkam
tools/emu/.venv/bin/python tools/esx/emu/machine.py --fw-dir /pfad/zur/firmware --card ~/karte.nand --seconds 6 --keys 9,5+10,5@0 --keys @0.3
tools/emu/.venv/bin/python tools/esx/emu/machine.py --fw-dir /pfad/zur/firmware --sm-dir --seconds 3
```

Der fünfte Lauf ist "ND VerUp" (PATTERN + StepEdit): Der Bootloader lädt das OS von der Karte ins interne NAND und
meldet "Complete UpDate". **Ein Karten-Abbild enthält, was man darauflegt**, mit Korgs Dateien also die Firmware: Es
fällt unter dieselben Regeln wie das NAND (`*.nand`, [Korg-Datenschutz](../tools/korg-guard.mjs)).

Tests: `test_fat12` (Abbilder, Schreiben, Ersetzen, Löschen, die Prüfung der Tabellen, der Startsektor von Korgs
Formatierung, die Kommandozeile), `test_cardstore` (Einlegen, Schutz, Übernahme in den Ordner, 8.3-Namen, eine Datei,
die nicht auf der Karte war und nicht überschrieben wird, eine formatierte Karte, eine Karte, die sich nicht lesen
lässt, `SYSTEM.BSS` für ein Update mit der früheren in `vorher/`, eine andere `.BSS` nach ihrem 8.3-Namen, die abgelehnt
und nicht bewegt wird, ein Update, das sich nicht schreiben lässt, ohne Rest im Ordner) und `test_media` (der Schacht im Betrieb und `--sm-dir` auf der Kommandozeile, auf einer Platine mit erfundenem
Bootloader) laufen ohne Firmware in `npm test`. `test_esx_firmware` fährt die Strecke mit der eigenen Firmware: den
Ordner im Betrieb einlegen, das Kartenmenü, `Load` listet die Dateien, `Save` schreibt `USER.ESX` mit seinem Datum in
den Ordner, Ziehen.

## NAND als Datei

Das interne NAND der ESX-1 ist eine Datei, die einen Lauf überlebt, wie der Chip im Gerät:
`~/.gelumpe/nand/esx.nand` (das rohe Abbild, 528 Byte je Seite, 69.206.016 Byte für 64 MiB; neben dem Kartenordner;
anderer Ort: `GELUMPE_NAND_DIR` oder `--nand-dir /pfad`). `machine.py --nand-dir` nimmt sie, ohne Pfad vom festen Ort.
Sie enthält OS, DSP-Programm und Nutzerdaten und gehört nie ins Repository (`*.nand` ist gitignoriert, der
[Korg-Datenschutz](../tools/korg-guard.mjs) weist ein solches Abbild auch unter anderem Namen ab). Ohne Datei entsteht
ein neues NAND aus OS und DSP-Programm, mit den Vorgaben im [Globalblock](#der-globalblock). Schreibt die Firmware ins
NAND (eine Seite programmieren oder einen Block löschen) oder legt der Start OS und DSP-Programm neu hinein (unten),
wird es nach dem Lauf zurückgeschrieben (temporäre Datei, `fsync`, umbenannt); sonst bleibt die Datei, wie sie war.
Lesen und Schreiben übernimmt derselbe Baustein wie bei der Electribe 2 (`tools/emu/flashstore.py`, [Flash als
Datei](emulator.md#flash-als-datei)). Eine Datei anderer Größe wird nicht angefasst: Der Lauf endet mit Exitcode 1 und
sagt, dass ohne sie ein neues NAND aus OS und DSP-Programm entsteht. Eine Sperre für den NAND-Ordner gibt es nicht:
Zwei Läufe, die gleichzeitig dieselbe Datei nehmen, überschreiben sich, der zuletzt endende gewinnt. Gesperrt wird nur
der SmartMedia-Ordner (`.lock`), wie bei der Electribe 2 der Kartenordner; dort benutzt nur der Dienst die Flash-Datei,
und er hält die Sperre des Kartenordners.

**OS und DSP-Programm im NAND sind die der geladenen Dateien.** Weichen ihre Sektoren von der `.BSS` und der `.BDS`
ab, schreibt der Emulator sie beim Start neu (und sagt das auf stderr), wie die Maschine der Electribe 2 ihre VSB in
ihren Flash legt, und die Datei behält sie nach dem Lauf, auch wenn die Firmware nichts schreibt; der nächste Start
findet sie also gleich. Sonst schreibt er nichts, ein gewöhnlicher Start verschiebt also keinen Block
(`Machine.put_firmware`). Auf der Kommandozeile gilt ein ND VerUp im Emulator mit einer anderen `.BSS` darum nur bis zum
nächsten Start. Der [Dienst](#der-dienst) startet dagegen neu, was das NAND hält, wie der der Electribe 2 nach einem
Update: Hat ein Update von der Karte im letzten Lauf das OS (ND VerUp) oder das DSP-Programm (DSPVerUp) durch eine
Datei ersetzt, die der Emulator kennt (das OS mit allen nötigen Stellen des Profils, das DSP-Programm mit Kopf und
Wortsumme), ist sie die Firmware des nächsten Starts; der Status nennt ihre Version und ihren SHA-256, und
`put_firmware` schreibt nichts darüber. Ein halb geschriebenes Update zählt nicht. Das gilt, bis wieder Dateien geladen
werden (`POST /firmware`); der Bootloader bleibt der geladene, sein Flash wird nicht geschrieben.

**Was ein Start aus der Datei zeigt** (**gemessen im Emulator**, [Start von Bootloader und
OS](messungen/2026-11-29-esx-start.md#im-emulator)): Der erste Lauf auf einem leeren Ordner geht über die Recovery
(`booted_ms` 2237,2, 1312 Schreibzugriffe) und legt die Datei an. Die Recovery schreibt den Kopf des Nutzerbereichs
nicht, darum läuft sie bei jedem weiteren Start aus der Datei wieder, eine Millisekunde früher (`booted_ms` 2236,2,
1320 Schreibzugriffe). Erst "All Init" macht den Nutzerbereich gültig (Hauptschleife bei 4697,5 ms, 5856
Schreibzugriffe); danach startet das OS aus der Datei ohne Recovery und schreibt nichts, die Hauptschleife beginnt bei
739,3 ms.

**Der Dienst startet mit Patterns.** Sind Patterns und Songs im NAND ganz gelöscht (Sektoren `0x1800` bis `0x2FFF`,
alles `0xFF`), macht er sie vor dem Start (`machine.with_patterns`); die NAND-Datei behält sie. Dafür läuft nur die
Routine von "All Init" aus dem eigenen OS (`all_init` im [Profil](#profil-wo-die-stellen-sitzen)), auf einer CPU ohne
Gerät darum: Füllen, Schreiben auf das NAND, den Puffer vom Kernel und die Wortsumme übernimmt Python. Das sind 5,9
Millionen Befehle und auf einem Mac rund 0,13 s (**gemessen**). So entstehen 256 leere Patterns, die Songs und der Kopf
der Samples, und im Repository steht nichts davon. Der Inhalt ist der eines ganzen Laufs von "All Init", bis auf die
Prüfsumme im Kopf der Samples (Byte 12), die auch über fremden Speicher geht, und den Rest des Puffers hinter jedem
Pattern (ein Test vergleicht beides). Das gilt auch für eine Datei, die nur die Recovery kennt. Steht dort schon etwas,
oder kommt ein OS nicht durch die Routine, bleibt das NAND, wie es ist. `machine.py`, die Startwege und die Prüfung
nehmen weiter ein NAND ohne Patterns, solange sie kein anderes bekommen.

```sh
tools/emu/.venv/bin/python tools/esx/emu/machine.py --fw-dir /pfad/zur/firmware --nand-dir --seconds 5.2 \
  --keys 9,0+11,3@0 --keys @0.3 --keys 9,2@0.5 --keys @0.8      # All Init, in ~/.gelumpe/nand/esx.nand
tools/emu/.venv/bin/python tools/esx/emu/machine.py --fw-dir /pfad/zur/firmware --nand-dir --seconds 1   # Hauptbild nach 0,74 s
```

`--nand DATEI` bleibt für ein eigenes Abbild: Der Lauf liest es, wenn es die Datei gibt, und schreibt es danach
immer zurück, OS und DSP-Programm darin so, wie sie sind (ein ND VerUp darin bleibt also). `--nand` und `--nand-dir`
schließen sich aus. Ohne beide entsteht das NAND bei jedem Start neu im Speicher; ohne `--nand-dir` und `--sm-dir`
fasst `machine.py` `~/.gelumpe` nicht an.

| Pfad | Inhalt | Anderer Ort |
|---|---|---|
| `~/.gelumpe/nand/esx.nand` | internes NAND der ESX-1, 69.206.016 Byte | `GELUMPE_NAND_DIR` oder `--nand-dir /pfad` |
| `~/.gelumpe/sm/card/` | Ordner der SmartMedia-Karte | `GELUMPE_SM_DIR` oder `--sm-dir /pfad` (die Karte ist dann `<pfad>/card/`) |

Beide enthalten Firmware oder Nutzerdaten und gehören nie ins Repository.

Tests: `test_media` (Größe und Ort der Datei, `put_firmware` auf erfundenen Sektoren; auf der Kommandozeile eine
Datei mit anderem OS, die es einmal bekommt und behält, eine Datei anderer Größe und was `machine.py` ablehnt),
`test_flashstore` in `tools/emu` (ein Speicher anderer Größe), `test_esx_firmware` (ein leerer Ordner, die Recovery,
der zweite Start aus der Datei), `test/esx-emulator.test.mjs` ("All Init" über `--nand-dir` und der Start danach),
`test_server` (die Datei im Dienst: jede Sekunde und beim Anhalten zurückgeschrieben, das OS der geladenen Dateien
einmal hinein, eine Datei anderer Größe, ein Update, das bleibt) und `test/esx-emulator-service.test.mjs` (Anhalten und
wieder Starten im Dienst: Der zweite Start bootet aus der Datei und schreibt nichts, ein dritter ohne sie schreibt
dieselben Bytes wie der erste).

## Display

Das Display der ESX-1 hat Zeichen statt Pixel: ein [HD44780](glossary.md#hd44780) mit zwei Zeilen zu 8 und 6 Zeichen,
dazu Symbole auf dem Glas. Das Ereignis `display` des Dienstes trägt die Codes beider Zeilen und die 64 Bytes des
CGRAM, die eigenen Zeichen des Controllers ([Der Dienst](#der-dienst)). Die Seite zeichnet daraus jede Zeichenzelle
aus fünf mal acht Punkten (`drawCharacters` in `site/app/emulator.mjs`): Die Codes 0 bis 15 sind die eigenen Zeichen
aus dem CGRAM, die druckbaren Codes kommen aus der eigenen Schrift der Seite (`data/script/font.mjs`), nicht aus dem
Zeichen-ROM des Controllers (**Modellannahme**: wie das ROM der ESX-1 sie zeichnet, ist nicht nachgebildet), andere
Codes bleiben leer. Ein Punkt, der aus ist, scheint schwach durch, wie auf dem Glas. Die Farben sind die der
LCD-Tokens wie beim Display der Electribe 2. Die beiden Zeilen stehen als Text für Screenreader daneben.

**Symbole.** Das OS legt seine eigenen Zeichen 0 und 1 in die zwei Zellen hinter Zeile 2, die auf dem Glas keine
Zeichen sind: Ihre 75 Punkte sind die Symbole (**gemessen im Emulator**, Zuordnung zum Aufdruck **hergeleitet**,
[Bedienfeld](messungen/2026-12-02-esx-front.md#display)). Die Seite liest sie aus den Bytes 0 bis 14 des CGRAM
(`SYMBOLS` und `PART_BARS` in `data/panel-esx.mjs`) und zeigt PATTERN, SONG, SAMPLE, die Karte, das Reglersymbol, den
gespeicherten Wert, PLAY, SWING, ACCENT, OUTPUT L/R und die 15 Balken der Parts (im Hauptbild an, solange der Part
nicht stumm ist; nach dem ersten Start aus neuem NAND sind zuerst alle aus, bis SOLO oder ein Part sie ändert,
**gemessen im Emulator**). Pegel und CLIP des Audio-Eingangs
zeichnet sie nicht: Welche Punkte es sind, ist **offen**, und der Emulator hat keinen Audio-Eingang.

## LEDs

Die LEDs der ESX-1 sind 13 Zeilen zu 8 im Multiplex an Port C und D ([Die Maschine](#die-maschine)); die Maschine misst
an den Pins, welche in einem Schritt von 20 ms Gerätezeit mindestens ein Viertel ihres Zeitanteils getrieben war, und
der Dienst schickt sie als Ereignis `leds`, `{Zeile * 8 + Bit: 255}`. Die Seite zeigt jede der 97 LEDs, die das OS
schaltet: die in den Tasten als leuchtende Taste (PLAY hat drei, die Taste leuchtet, sobald eine an ist), die übrigen
als Punkt neben ihrer Taste mit dem Aufdruck daneben. Die obere Reihe über den Step-Tasten ist grün, die untere rot
(Handbuch S. 12, **hergeleitet**); alle übrigen zeichnet die Seite rot (**Modellannahme**: ihre Farbe nennt das
Handbuch nicht). Was im Ereignis fehlt, ist aus. Eine eigene Logik zum Blinken hat die Seite
nicht: Wo die Firmware eine LED blinken lässt (PATTERN SET, WRITE, PLAY in REC-Bereitschaft, BEAT), schaltet sie sie
an und aus, und die Seite folgt dem Ereignis. Welche LED was ist, steht in `data/panel-esx.mjs` mit den Belegen in
[Bedienfeld](messungen/2026-12-02-esx-front.md).

## Boot-Snapshots

Ein Start kostet mit neuem NAND 3,6 s Rechenzeit bis 2,5 s Gerätezeit (mit der Recovery, Hauptbild bei 2,24 s), mit dem
NAND nach "All Init" 3,4 s bis 0,8 s, und die Tests und `machine.py` starten dieselbe Firmware mit demselben NAND immer
wieder. Darum merkt sich der Emulator solche Starts, wie der Emulator der Electribe 2 seine Boots
([development.md](development.md#laufzeit-der-tests)), in `tools/esx/emu/bootcache.py`:

- **Snapshot.** `Machine.snapshot` hält die Register der CPU, die SDRAM-Seiten, die nicht leer sind, und den Zustand des
  Modells: Chip mit Ports, Zeitgebern, DMA und SCIF, Display, Eingaben, NAND- und Kartenchip, ohne die Rückrufe, die der
  Konstruktor neu bindet. Vom internen NAND hält er nur die Seiten, die sein Chip programmiert oder gelöscht hat, und den
  SHA-256 des Abbilds, mit dem die Maschine gebaut wurde, nie das ganze Abbild mit seinen 69 MB; vom Flash den SHA-256
  und den ganzen Flash nur, wenn der Rechner ihn beschrieben hat; von der Firmware den SHA-256 jeder der drei Dateien.
  Eine Karte im Schacht hält er als die Seiten, die sich von der Karte beim Einlegen (`card_base`) oder von einer
  gelöschten unterscheiden, mit dem SHA-256 dieser Karte; eine Karte aus dem Kartenordner gehört dem Rechner und lässt
  sich nicht festhalten. `Machine.from_snapshot` und `restore` stellen das bitgleich wieder her (`test_snapshot`) und
  lassen dem Aufrufer seine Objekte: Maschine, Chips, Abbilder, Listen und Mengen. Eine Maschine mit anderer Firmware,
  anderem NAND, einer anderen Karte (auch einer gleich großen mit anderem Inhalt) oder einem Lauf hinter sich weisen sie
  ab.
- **Gemerkte Starts.** `bootcache.booted` startet einmal je Firmware (der SHA-256 jeder der drei Dateien), internem NAND
  (sein SHA-256, oder aus der Firmware gemacht, mit oder ohne Globalblock), Karte, gehaltenen Tasten und Gerätezeit und
  nimmt danach den Snapshot, aus dem Speicher des Prozesses oder aus seiner Datei. `bootcache.power_on` tut dasselbe für
  eine Maschine, die noch nicht gelaufen ist, so wie der Aufrufer sie gebaut hat: Firmware und Profil, Zustand des
  Modells, SDRAM, Flash, NAND und Karte gehen in den Schlüssel. Ein Lauf mit Assert wird nicht gemerkt, ebenso wenig
  einer, an dessen Bus oder Maschine jemand einen eigenen Handler oder eine Methode gehängt hat.
- **Schlüssel.** Dazu gehört der Quelltext des Modells: `bootcache.py`, `machine.py` und alles, was sie aus dem
  Repository laden, auch aus `tools/emu`, außer `lifetime.py`, das zum Prozess gehört (es hält die Prozessnummer dessen,
  der ihn gestartet hat), und der Kern über seinen Quelltext (`sh3.core_id`). Eine Änderung daran macht die alten Dateien
  unerreichbar. Der [Dienst](#der-dienst) merkt sich keine Starts; `bootcache.py` lädt er erst mit seiner Prüfung
  (`POST /check`), die im eingefrorenen Dienst der App ihr ganzes Ergebnis merkt (`bootcache.cached_result`, unter
  `result/`). Eingefroren gibt es keinen Quelltext zu lesen: Dort nimmt `bootcache.source_hash` den Stempel des Builds
  (`source-hash.txt`, über die Module und `sh3.c` in `tools/esx/emu` und über `tools/esx/patch`, gemacht von
  `tools/emu/build-sidecar.mjs` wie der Stempel der Electribe 2), und `model_hash` nimmt ihn mit dem Kern statt der
  Module. Dazu kommen die Werte dieser Module, wie sie im Prozess stehen (ein Test kann eine Konstante setzen), in
  einer Form, die in jedem Prozess gleich ist: die Module nach ihrem Namen, eine `frozenset` nach ihren Elementen
  geordnet, ohne die Namen, die nur sagen, woher ein Modul geladen wurde (`__file__` und die anderen `__x__`), ohne
  `__main__` (`machine.py` auf der Kommandozeile ist dort ein zweites Mal geladen) und ohne den Vermerk, den `pickle` an
  eine Klasse hängt. **Gemessen:** Ein anderer Prozess findet denselben Schlüssel, auch wenn er andere Module zuerst lädt,
  den Ordner mit Schrägstrichen schreibt oder `machine.py` von der Kommandozeile startet (`test_bootcache`).
- **Kommandozeile.** `machine.py` nimmt den Start bis zur ersten Eingabe aus dem Cache, mit demselben Bericht wie ein
  Lauf vom Einschalten (`test/esx-emulator.test.mjs` vergleicht ihn ganz, mit `GELUMPE_CACHE=off`). Gemerkt wird bei 0,8 s
  und 2,5 s Gerätezeit (`BOOT_STEPS`): nach dem Beginn der Hauptschleife nach All Init (0,74 s) und nach der Recovery
  (2,24 s), und vor dem Fenster der LEDs eines Laufs von 1 s und 3 s, dessen Beginn 0,1 s vor dem Ende als Eingabe zählt.
  Eine NAND-Datei (`--nand`, `--nand-dir`) und ein Kartenabbild (`--card`) gehen mit ihrem Inhalt in den Schlüssel; mit
  dem Kartenordner (`--sm-dir`) startet jeder Lauf vom Einschalten.

**Tempo** (**gemessen**, Ryzen 7 3800X): `restore` braucht 0,06 s, `from_snapshot` mit dem Bau der Maschine 0,22 s
(Median aus fünf). `booted` aus der Datei braucht mit neuem NAND bei 2,5 s 0,23 s, mit dem NAND nach All Init bei 0,8 s
0,12 s (Median aus fünf); von Grund auf braucht der Start 3,6 s und 3,4 s (Median aus drei). Ein Snapshot nach 2,5 s mit
neuem NAND hat 1,8 MB, nach 0,8 s vom NAND nach All Init 1,5 MB. `machine.py --seconds 3` mit neuem NAND braucht beim
ersten Mal 4,5 s, aus der Datei 1,0 s (Median aus drei). Quelle: Messung 2026-11-30/esx-tempo,
[ESX-1-Emulator: Tempo](messungen/2026-11-30-esx-tempo.md#boot-snapshots) und
[Stand vom 2026-12-06](messungen/2026-11-30-esx-tempo.md#stand-vom-2026-12-06).

| Pfad | Inhalt | Anderer Ort |
|---|---|---|
| `~/.cache/gelumpe/boot/`, `~/.cache/gelumpe/power-on/` | Snapshots der Starts, neben denen der Electribe 2 | `GELUMPE_CACHE_DIR` |

Die Dateien halten das RAM der Firmware und Seiten des NAND mit dem OS. Sie gehören wie die Firmware dem Nutzer: nie ins
Repository, nie weitergeben. Gelesen, geschrieben und aufgeräumt werden sie mit demselben Code wie bei der Electribe 2
(`tools/emu/cachefiles.py`), unter denselben Arten; die Schlüssel beider treffen sich nie, und das Aufräumen geht nach
dem Alter, gleich welcher Art. **Alles frisch:** `GELUMPE_CACHE=off` schaltet Dateien und Speicher ab. `check.py` löscht
wie das der Electribe 2 höchstens einmal am Tag Dateien, die 7 Tage weder geschrieben noch gelesen wurden
(`GELUMPE_CACHE_DAYS`, 0 behält alles); `machine.py` räumt nicht auf.

Die Tests nehmen den Cache des Nutzers wie die Emulator-Tests der Electribe 2: `test_esx_firmware` merkt sich den Start
mit neuem NAND bei 2,5 s, auch ohne Globalblock, und den vom NAND nach All Init bei 0,8 s, und `machine.py` in
`test/esx-emulator.test.mjs` dieselben. Die Fälle über den Cache selbst nehmen einen temporären Ordner: `test_bootcache`
(ohne Firmware: die geteilten Dateien, jeder Teil des Schlüssels, derselbe Schlüssel in anderen Prozessen, auch wie
`machine.py` auf der Kommandozeile ihn bildet, eingefroren der Stempel des Builds statt der Quelle,
`GELUMPE_CACHE=off`, das Aufräumen, ein Schreiben, das scheitert und
nichts liegen lässt), `test_snapshot` (auf einer erfundenen Platine, die Seiten beider NAND-Chips
programmiert, einen Zeitgeber laufen lässt und MIDI sendet: Snapshot und Wiederherstellen, auch mit Karte und mit
`power_on`, was der Aufrufer behält, was abgewiesen wird; mit der eigenen Firmware ein Lauf, der bei T wiederhergestellt
bis T + 1 s läuft und genau wie ein Lauf vom Einschalten endet, mit neuem NAND, nach All Init und mit Karte) und der
Vergleich der Berichte in `test/esx-emulator.test.mjs`.

## Zeit und Takt

Die Zeit sind ganze CPU-Takte: ein Befehl ist ein Takt, ein Zählschritt der Zeitgeber sind vier Takte mal Teiler,
eine schlafende CPU springt bis zum nächsten Ereignis. Die Maschine rechnet in Scheiben: Eine Scheibe endet vor dem
nächsten Interrupt (Zeitgeber, Ende einer DMA-Übertragung, Rahmen-Interrupt des DSP), vor dem nächsten Zustand des
Drehgebers und vor dem nächsten Blick auf das Display. Schreibt die Firmware einen Zeitgeber, startet sie eine
DMA-Übertragung, die vor allen laufenden endet, oder schaltet sie PH3 um, endet die Scheibe nach diesem Befehl und
die Maschine plant neu; ein Ausstieg gleich dahinter gilt trotzdem (`test_timer`). Liest die Firmware einen
Zeitgeber, sieht sie den Takt ihres Befehls. So kommt jeder Interrupt genau an seinem Takt, und wo ein Lauf geteilt
oder angehalten wird, ändert nichts (`test_esx_firmware`).

### Gerätetakt

**Takte** (hergeleitet, Belege in [Start von Bootloader und OS](messungen/2026-11-29-esx-start.md#takte)):
Peripherietakt 24 MHz, Bus 48 MHz, CPU 96 MHz. FRQCR `0x0112` stellt CPU : Bus : Peripherie = 4 : 2 : 1 ein, und
nur 24 MHz ergeben die runden Werte der Firmware: 31250 Baud für MIDI, 1 ms je Kernel-Takt, 96 Tempo-Schritte je
Viertel.

Ein Befehl ist ein CPU-Takt (**Modellannahme**). Wartezyklen von Speicher und Bus und genommene Sprünge kosten nichts
extra, darum sind Zeiten, die an Befehlen hängen (Logo, Kopieren, Warteschleifen), untere Grenzen; Zeiten der
Zeitgeber (Kernel-Takt, Tempo, Lauftext) stimmen mit den hergeleiteten Takten. Gegen ein Gerät gemessen ist der Takt
nicht (**offen**); am Gerät ist nur grob beobachtet, dass der Lauftext beim Einschalten etwa alle 0,3 s um ein
Zeichen weiterrückt, wie im Emulator.

### Tempo der Prüfungen

Die Tests der ESX-1 haben [Boot-Snapshots](#boot-snapshots), aber keine gemerkten Ergebnisse wie die der Electribe 2
([development.md](development.md#laufzeit-der-tests)); nur die [Prüfung vor dem
Export](#startphase-und-prüfung-vor-dem-export) merkt sich wie dort das Ergebnis jedes Tasks. Fälle, die gleich starten,
nehmen den Start aus dem Cache (neues NAND bis 2,5 s, das NAND nach All Init bis 0,8 s), alle anderen starten die
Firmware vom Reset, "All Init" über 5,2 s. Darum laufen sie nebeneinander: `test/esx-emu.test.mjs` startet jeden Fall
von `test_esx_firmware`, `test_snapshot`, `test_check` und `test_start_phase_end` in einem eigenen Prozess,
`startmodes.py`, `bootmap.py` und `check.py` verteilen ihre Wege über `parallel.py` (`GELUMPE_JOBS`). Gemessen auf einem
Ryzen 7 3800X, Median aus drei, kalt mit leerem Cache und warm mit dem des Laufs davor, `GELUMPE_JOBS` nicht gesetzt
(bis zu acht Python-Läufe je Testdatei nebeneinander, `slots` in `test/support/spawn.mjs`, dazu die Arbeitsprozesse von
`check.py`, alle Kerne bis auf einen): `node --test` mit den vier Dateien des zweiten Befehls unter [Tests](#tests) und
`ESX_FW_DIR` kalt 97 s, warm 96 s (die drei Läufe kalt 97 s bis 98 s, warm 96 s bis 97 s). Den Lauf bestimmt
`test/esx-emu.test.mjs` mit 85 Prozessen (zusammen kalt 631 s, warm 624 s). Die 14 Fälle von `test_esx_firmware`
brauchen darin kalt 254 s, warm 246 s (Summe der Wanduhr, nebeneinander), jeder allein nacheinander zusammen kalt 124 s,
warm 114 s; der längste ("All Init" mit dem Start danach) nebeneinander kalt 51 s, warm 52 s. Die vier Fälle von
`test_check` mit der eigenen Firmware brauchen zusammen kalt 143 s, warm 142 s, der längste (das OS als eigene Kopie und
seine zwei Teile, die er aus dem Cache der Tasks nimmt) 51 s; die fünf Fälle von `test_snapshot` mit der eigenen
Firmware kalt und warm 75 s, und sie lassen sich nicht merken, sie prüfen das Merken; `test_start_phase_end` 13 s.
Allein braucht `test/esx-emulator-update.test.mjs` 19 s, `test/esx-emulator-service.test.mjs` 12 s. Die 22 Startwege zu
2 s brauchen mit vier Arbeitsprozessen 11 s, `bootmap.py` 18 s und `check.py` 21 s bis 28 s, mit denselben Dateien ein
zweites Mal unter 1 s, ohne die Stichprobe der Auslastung von 2 s, die `check.py` vor jedem Lauf nimmt
([Startphase](#startphase-und-prüfung-vor-dem-export)); `POST /check` des Dienstes aus dem Quelltext (alle Kerne bis
auf einen, hier 15 Arbeitsprozesse) auf der Kopie mit dem Notschalter kurz 12 s, voll 15 s, ein zweites Mal rund 0,5 s. Im Sidecar der App ist das **offen** (dort lief die Prüfung noch nicht, ohne PyInstaller
nicht gebaut). Ohne Firmware braucht `node --test test/esx-emu.test.mjs` 17,9 s, seine Prozesse zusammen 118 s; am
längsten braucht dort `test_server` mit seiner längsten Klasse (`ServiceTest`, 10,3 s; die Klassen laufen je in einem
Prozess, weil ihre Fälle in Echtzeit warten, zusammen 31 s), dann `test_bootcache` mit 7,3 s (vier Prozesse müssen
denselben Schlüssel finden) und `test_cardstore` mit 6,5 s, weil jede seiner Karten 64 MiB hat. Quelle: Messung
2026-11-30/esx-tempo, [Stand vom 2026-12-06](messungen/2026-11-30-esx-tempo.md#stand-vom-2026-12-06) und [Der
Dienst](messungen/2026-11-30-esx-tempo.md#der-dienst).

### Tempo des Emulators

Auf einem Ryzen 7 3800X mit `cl` läuft das Hauptbild schneller als das Gerät: 0,88 s Wanduhr je Sekunde Gerätezeit,
die Recovery 0,48 s. `machine.py --seconds 3` mit neuem NAND braucht 4,43 s vom Einschalten (`GELUMPE_CACHE=off`), aus
dem gemerkten Start 1,02 s ([Boot-Snapshots](#boot-snapshots)). Der Aufbau der Maschine braucht 0,15 s, davon 0,12 s
das Formatieren des internen NAND mit ECC; `ssfdc.ecc` rechnet dafür mit Tabellen und Bitzählung über die ganze halbe
Seite, gleiche Bytes wie die Schleife über jedes Byte. Am langsamsten ist der Anfang: In den ersten 0,25 s liest der
Bootloader das OS Byte für Byte aus dem NAND, 6,07 s je Gerätesekunde.

**Warum der Emulator langsam war (gemessen).**

- Der Bootloader liest das OS über den NAND-Datenport, 8,9 Mio. Zugriffe je Gerätesekunde. Jeder ging durch sieben
  Python-Frames (Rückruf, `machine.mmio`, vier für die Auswahl des Chips über die Pegel von Port E, `Nand.read`), rund 2 µs
  je Zugriff; ein Rückruf über ctypes allein kostet 0,26 µs.
- Auf dem Hauptbild schläft die CPU nie, 96 Mio. Befehle je Gerätesekunde, und der Kern verlor in seinen
  verschachtelten Weichen: ein gemischter Strom aus vielen Routinen, rund 14 % Sprünge mit Verzögerungsslot.
- Jeder Schreibzugriff auf ein DMA-Register beendete die Scheibe: 12729 Scheiben je Gerätesekunde statt 5839.

**Was das Tempo bringt (Stand im Code).** Der Rückruf des Kerns ruft den Handler des Adressbereichs selbst auf
(`Core.mmio_map`, eine Tabelle über die 64 Bereiche zu 64 MiB), ein Python-Frame je Zugriff für das Modell, wie
`mmio_map` beim [Emulator der Electribe 2](emulator.md#tempo-des-emulators). Was der NAND-Datenport erreicht, hält die
Maschine bei jedem Schreibzugriff auf Port E fest, `Nand.read` liest ab dem Anfang der Seite im Abbild. Die Ausgänge
eines Ports hält der Chip je Schreibzugriff auf sein Steuerregister fest, den Takt eines Zeitgebers je
Schreibzugriff auf TCR. Ein DMA-Schreibzugriff plant nur neu, wenn danach eine Übertragung früher endet als jede, die
schon lief. Im Kern sucht `find` zuerst im Speicherbereich des letzten Treffers (je für Abruf, Lesen und Schreiben;
14 % auf dem Hauptbild), und eine Tabelle zeigt von jedem der 65536 Opcodes auf einen von 361 Handlern; die Handler
rufen den einen Dekoder mit Konstanten auf, so dass der Compiler seine Weichen wegfaltet (die Bedingung dafür war
mindestens 5 % Gewinn auf dem Hauptbild, es sind 22 %). Auf dem Hauptbild übernimmt der Kern über 80 % der
Befehle aus bekannten Durchläufen der Hauptschleife ([SH-3-Kern](#der-sh-3-kern)): auf einem Mac mit M5 0,31 s statt
0,67 s CPU-Zeit je Gerätesekunde, nach PLAY 0,33 s statt 0,66 s (**gemessen** im Wechsel, Median aus fünf, andere
Programme rechneten daneben). Die Zahlen vom Ryzen auf dieser Seite sind ohne das gemessen. `cl` baut mit
`/O2 /GS- /Ob3 /Oi` (20 % auf dem Hauptbild),
gcc und clang bleiben bei `-O2`. Anzeige, Bericht, NAND, MIDI, DSP-Wörter und Gerätezeit bleiben dabei gleich, Takt
für Takt: verglichen über 3 s mit neuem NAND und über "All Init" mit einem Zeitplan aus Tasten, Reglern, Drehgeber,
Effect-Schalter und MIDI danach. Nicht übernommen: die Befehlsschleife außerhalb der Funktion mit `setjmp` (kein
Gewinn). Was bleibt, ist im ersten Viertel der Rückruf über ctypes und die Python-Frames darunter (rund 0,6 µs je
Zugriff), auf dem Hauptbild der Kern: rund 0,80 s je Gerätesekunde mit seinen 47000 Rückrufen, 0,08 s in den Handlern,
0,04 s im Planen der Scheiben (mit einer Uhr um jeden Handler, die den Lauf auf 0,91 s bremst). Für `Core.watch`
([Startphase](#startphase-und-prüfung-vor-dem-export)) hat der Kern die Handler, den Verzögerungsslot und den
Lesezugriff zweimal, ohne und mit den Marken; `sh3_run` nimmt die Kopie mit den Marken nur, wenn beim Beginn des Laufs
ein Fenster gesetzt ist ([SH-3-Kern](#der-sh-3-kern)). Ohne Marken ist er so schnell wie ein Kern ohne `Core.watch`,
bis auf rund 1 % (im Wechsel gemessen, eigene Läufe: das Hauptbild 0,89 s gegen 0,88 s je Gerätesekunde, die Recovery
gleich). Ein Lauf mit Marken läuft in der Kopie mit den Marken: Der Start mit neuem NAND bis zur Hauptschleife braucht mit Marken (`bootmap.run`) 3,7 s, ohne
3,4 s. Die Zahlen unter Linux und macOS mit gcc und clang sind **offen**. Quelle: Messung 2026-11-30/esx-tempo,
[ESX-1-Emulator: Tempo](messungen/2026-11-30-esx-tempo.md) und [Stand vom
2026-12-06](messungen/2026-11-30-esx-tempo.md#stand-vom-2026-12-06).

## Check und Tests

Die Seite prüfen Tests ohne Firmware: `test/panel-esx.test.mjs` (jede Taste, LED, jeder Regler und jedes Symbol hat
einen Beleg mit Datei in `docs/messungen/`, jede der 69 Tasten und der 97 LEDs, die das OS benutzt, steht genau einmal
in der Tabelle, die Zeichnung setzt jede), `test/firmware.test.mjs` (die drei Dateien an ihrem Kopf, `lack()` weist
sie für jede Funktion bis auf die Patches ab, mit erfundenen Dateien aus `test/helpers.mjs`), `test/emu-link.test.mjs` (`esx=`),
`test/serve-emu.test.mjs` (`/emu.json` mit `esx` und der Weg hinter einem Reverse Proxy) und im Browser
`test/e2e/emulator-esx.e2e.mjs` gegen einen nachgestellten Dienst (`test/e2e/support/fake-emu.mjs`): der Link, die
drei Dateien in beliebiger Reihenfolge und als `.BFS`, `.BSS`, `.BDS` an den Dienst, das Display aus Codes und CGRAM
mit seinen Symbolen, Tasten, Regler, Drehgeber, Effect-Schalter und Ribbon, LEDs und Ein/Aus (die Antwort auf das
Ausschalten kommt dort wie beim Dienst nach dem Ereignis `status`), PART MUTE, SOLO und PATTERN SET eingerastet mit
einem Part oder Step, Tasten, die bei ausgeschalteter ESX-1 für den Start gehalten werden (`held`, SHIFT und die
einrastenden Tasten bleiben danach Schalter mit `aria-pressed`), eine fehlende, beschädigte oder falsche Datei, die geschlossenen Seiten des Editors, die
SmartMedia-Karte im Zahnrad-Menü, das Neuladen, ein Link mit nur einem der beiden Dienste und eine angeschlossene
Electribe 2; dazu `test/e2e/patcher-esx.e2e.mjs`, die ESX-1 auf der Seite
Patcher ([Die Seite Patcher](esx-patcher.md#die-seite-patcher)). Dass ein Klick das OS erreicht und das Loslassen von
Ein/Aus nie scheitert, prüft `tools/esx/emu/test_server.py`.

### Prüflauf

`runner.py` führt einzelne Routinen des Bootloaders auf dem Kern aus, ohne die Firmware zu starten. Er gibt nur
JSON auf stdout aus, Fehler auf stderr, Exitcode 0 ausschließlich bei erfolgreichen Prüfergebnissen:

```sh
tools/emu/.venv/bin/python tools/esx/emu/runner.py --fw-dir /pfad/zur/firmware
```

Die Routinen und ihre Adressen kommen aus dem Profil: das Lesen einer NAND-Seite mit ECC (`ecc_page`, acht erzeugte
Seiten; die Routine muss die Seite weitergeben und die ECC so ablegen, wie Korg sie speichert, die beiden
Zeilenparitäts-Bytes vertauscht gegen `ssfdc.ecc`) und die Wortsumme (`word_sum`, fünf Fälle mit erzeugten Wörtern:
keine Wörter, das Ziel außerhalb, das Ziel zwischen den Wörtern, das dann nicht mitzählt, und ein Anfang, der nicht
auf einem Wort liegt, mit Wörtern und ohne). Der Bericht enthält `schema`, `suite` (`ecc-and-word-sum`), `core`, den
SHA-256 der `.BFS`, deren Routinen laufen, `hardware_contact` false, `stubs` (leer), `initial_state` und die Fälle
mit ihren Ergebnissen. Er enthält keine Firmwarebytes und keine Speicherinhalte. Je Aufruf gelten 200.000 Befehle.
Nach jedem Lauf muss PC die Rückkehradresse erreicht haben; ein Limit allein ist kein erfolgreicher Test. Eine
Firmware, die das Profil nicht kennt, weist er mit dem Namen der fehlenden Stelle ab. Ein Lauf liefert einen
JSON-Bericht oder Exitcode 1 mit Fehlertext.

### Speicheraufbau des Prüflaufs

Der Prüflauf liest die eigenen Dateien aus dem Ordner. Gebraucht werden die `.BFS` und, nur für das Profil, die
`.BSS`; eine `.BDS` daneben prüft er wie die anderen, benutzt sie aber nicht. Die RAM-Teile des Bootloaders legt er so
ins SDRAM, wie dessen Kopierroutine es tut: jede Kopie aus der Kopiertabelle des Profils an ihre Adresse, dazwischen
Nullen. Kein Start, kein NAND-Modell, kein Display, keine Peripherie. Dass diese RAM-Teile die sind, die der
Bootloader beim Start selbst anlegt, prüft `test_esx_firmware`.

| Gemapptes Intervall, Ende exklusiv | Inhalt / Berechtigung |
|---|---|
| `[0x0C000000, 0x0C02F000)` | die Kopien des Bootloaders (Code und Daten, sechs Bereiche bis `0x0C02EEB4`), Nullen dazwischen; Lesen/Ausführen |
| `[0x10000000, 0x1000F000)` | künstlicher Emulator-Arbeitsraum, nicht auf dem Gerät: ab `0x10002000` die erzeugten Eingaben, ab `0x10004000` das Ergebnis; nur Lesen |
| `[0x1000F000, 0x10010000)` | der Stack des Prüflaufs, Lesen/Schreiben |

Null zwischen den Kopien ist **Modellannahme**: Die Kopierroutine löscht nur drei Bereiche, der Rest des SDRAM ist auf
dem Gerät beliebig. Für jeden Fall ein neuer Kern: privilegiert, Bank 0, Interrupts gesperrt (SR = MD und IMASK),
R4 bis R6 die Argumente, R15 = `0x10010000`, PR = `0x10001000`, die Rückkehradresse, ein Ausstieg, der nicht ausgeführt
wird. Jeder Schreibzugriff außerhalb des Stacks geht an den Prüflauf, der ihn nur im Ergebnisbereich des Falls
annimmt (die Seite und ihre drei ECC-Bytes, das eine Zielwort der Wortsumme) und jeden anderen abweist, ebenso jeden
Lesezugriff außerhalb der gemappten Bereiche bis auf den NAND-Datenport `0xB4000000`, aus dem die Seitenroutine die
erzeugte Seite liest, Byte für Byte, bis sie ganz gelesen ist. Diese Grenzen prüft `test_runner` ohne Firmware.

### Startphase und Prüfung vor dem Export

`bootmap.py` startet die eigene Firmware auf allen Startwegen: normal, von einem neuen NAND (`normal_blank`, nur mit
einem eigenen NAND; ohne ist der normale Start schon einer von einem neuen), auf jedem der 22 Wege von
`startmodes.py` (`start_mode:<Weg>`, die Tasten 0,3 s gehalten) und mit dem [Notschalter](glossary.md#notschalter)
(`kill_switch`: STOP/CANCEL gehalten bis zur Hauptschleife, [Die Taste des Notschalters](messungen/2026-12-06-esx-notschalter.md)). Dabei markiert der Kern im Fenster des OS-Abbilds
(`Core.watch`, `0x0C080000` bis `0x0C280000`, wohin der Bootloader die 2 MiB des OS lädt; der Bootloader selbst läuft
aus seinen Kopien darunter), welcher Code läuft und welche Byte gelesen werden, bis die Hauptschleife beginnt (die
Stelle `main_loop` des Profils). Dort endet die [Startphase](glossary.md#startphase), auf den Takt genau, weil die
Hauptschleife ein Ausstieg des Kerns ist: Wie lang die Zeitscheibe ist, nach der `bootmap.py` nachsieht (`SLICE_S`,
2 ms), ändert nichts. Ein Weg, der die Hauptschleife nicht erreicht, zählt bis 2,5 s Gerätezeit ganz; mit neuem NAND
beginnt sie nach der Recovery bei 2,24 s. Je Weg hält er die Zeitpunkte fest (`events_ms`: `start_mode`, `os_entry`,
`first_display_data`, `recovery`, `dsp_upload`, `main_screen`), den Startmodus, die Starts des DSP und, wo die
Hauptschleife beginnt, was das Wort des Notschalters sagt (`panel.kill`: `armed`, `held` für 0 oder `other`), nie seinen
Wert: Ohne den Notschalter in der Kopie hält es Korgs Bytes. Das Ergebnis enthält nur Masken, Bereiche, Namen und Zeiten,
kein SDRAM und keinen Inhalt des NAND.

```sh
tools/emu/.venv/bin/python tools/esx/emu/bootmap.py --fw-dir /pfad/zur/firmware [--nand eigenes.nand] [--out map.json]
```

`--out` schreibt JSON mit `schema` 1, dem SHA-256 der `.BSS`, `nand` (ob ein eigenes NAND dabei war), den Bereichen
(`code` und `data`, je `[Anfang, Ende)` als RAM-Adressen) und dem Bericht je Weg. Exitcode 1, wenn ein Weg mit einem
Assert endete. Ein Lauf dauert auf einem Ryzen 7 3800X mit vier Arbeitsprozessen (`GELUMPE_JOBS=4`) rund 18 s, mit
und ohne `--nand`. Zeitachse, Startwege und Zahlen: [Startphase der ESX-1](messungen/2026-12-02-esx-startphase.md).

`check.py` macht daraus die Prüfung für ein geändertes OS, in der Form der Electribe 2
([Startphase und Prüfung vor dem Export](emulator.md#startphase-und-prüfung-vor-dem-export)). Gebootet wird nur die
Kopie, mit dem Bootloader und dem DSP-Programm aus `--fw-dir` (eine `.BSS` dort nimmt `check.py` nicht, die Kopie darf
neben dem Original liegen); ein geändertes Byte, das den Start ändert, läuft oder
wird gelesen und liegt so in ihrer Startphase. Ein eigenes NAND (`--nand`, nur für die Startwege `--boot-nand`) bekommt
vorher OS und DSP-Programm der Kopie, wie eine [NAND-Datei](#nand-als-datei) beim Start (`Machine.put_firmware`); die
Datei selbst bleibt, wie sie ist. Ein Lauf dauert auf einem Ryzen 7 3800X mit vier Arbeitsprozessen rund 21 s, mit dem
Notschalter in der Kopie und seinen Fällen rund 27 s, mit `--quick` beide Male rund 21 s. Mit denselben Dateien braucht
ein zweiter Lauf unter 1 s, er nimmt jeden Task aus dem Cache ([Prüfung vor dem
Export](messungen/2026-12-02-esx-startphase.md#prüfung-vor-dem-export)). Dazu kommt vor jedem Lauf die Stichprobe der
Auslastung von 2 s ([Tests](development.md#tests), `GELUMPE_LOAD_GATE=off` lässt sie aus).

```sh
tools/emu/.venv/bin/python tools/esx/emu/check.py --base ESX0102N.BSS --patched NEU.BSS --fw-dir /pfad/zur/firmware
```

| Prüfung | besteht, wenn |
|---|---|
| `header` | der 32-Byte-Kopf der Kopie der des Originals ist und ihre 32-Bit-Wörter 0 ergeben. Lässt sich die Kopie so nicht laden (die Wortsumme, ein Profil ohne nötige Stelle), scheitert dazu `boot:normal` mit dem Grund, und es läuft kein Start |
| `boot:normal`, `boot:normal_blank` | der normale Start und der von einem neuen NAND die Hauptschleife erreichen, ohne Assert |
| `start_mode:<Weg>` | jeder Weg von `startmodes.py` seinen Startmodus wählt, ohne Assert; die Wege mit den Modi 0, 4, 9 und 17 erreichen die Hauptschleife, die übrigen springen nicht ins OS (`check.OS_MODES`, gemessen im Emulator) |
| `kill_switch` | der Start mit STOP/CANCEL gehalten Modus 0 wählt und ohne Assert die Hauptschleife erreicht; mit dem Notschalter in der Kopie (`kill_switch_cases.has_hooks`) hält sein Wort dann 0, den Wert, den er für die gehaltene Taste schreibt |
| `dsp_boot_once` | jeder Weg ins OS den DSP genau einmal startet und keiner, der im Bootloader bleibt. Mit SHIFT beim Einschalten will das OS das DSP-Programm von der Karte; ohne Karte startet es keinen DSP (gemessen im Emulator), so wird es erwartet |
| `start_phase`, `start_phase_exceptions` | kein geändertes Byte in Code oder Daten der Startphase liegt: im Code außer dem, was `--allow-code` erlaubt, in den Daten außer dem, was `--allow` oder `--allow-code` erlaubt (Dateioffset und Länge in der `.BSS`). Jede Ausnahme steht im Ergebnis. Mit `--foreign` fehlen beide |
| `killswitch:armed`, `killswitch:held`, `killswitch:release`, `killswitch:next_start` | nur mit dem Notschalter in der Kopie und nicht mit `--quick`: ohne Taste ist sein Wort scharf, mit STOP/CANCEL 0 und die Hauptschleife gleich, Loslassen ändert nichts, der nächste Start ist wieder scharf (`kill_switch_cases.py`) |
| `dsp:start_reaches_the_dsp`, `dsp:transfers_are_well_formed` | der DSP einmal ganz startet, der Start die Hauptschleife erreicht und jeder Rahmen 402 Wörter hinein, `0xAAAA` und 1000 Wörter hinaus bekommt, ohne dass der Zähler des OS für zu späte Übertragungen wächst (`dsp_cases.py`) |
| `quick`, `partial` | Hinweise: `--quick` (oder ein leeres `--cases`) lief, oder nur ein Teil der Fälle |

Das Ergebnis ist JSON auf stdout, `{ok, checks: [{id, ok, detail}], changed}` mit deutschen Angaben, Exitcode 0 nur
bei `ok`. Jeder volle Bericht hat `header`, `boot:normal`, `kill_switch`, `dsp_boot_once` und `start_phase` (`check.CORE`,
das Gegenstück zu `CORE` in `tools/patch/check_sets.mjs`). `--foreign` ist für einen Patch, der nicht unserer ist (IPS,
[bsdiff](glossary.md#bsdiff)), wie bei der Electribe 2: Er ändert Code der Startphase von Natur aus und sagt nichts dazu, darum fehlt die
Prüfung der Startphase ganz; alles andere, die Starts eingeschlossen, bleibt. Der Bericht sagt das nicht eigens, wie
bei der Electribe 2: Ihm fehlen `start_phase` und `start_phase_exceptions`. Im [Dienst](#der-dienst) ist es
`POST /check?foreign=1`. `--cases` nimmt die Fall-Module von `check.CASE_MODULES`
(bisher `kill_switch_cases`); ihre Fälle laufen zuerst und kommen in der Reihenfolge der Tasks zurück. Während es läuft,
schreibt `check.py` wie das der Electribe 2 je fertigem Task eine Zeile `{"progress": ...}` nach stderr
(`tools/emu/progress.py`, die Gruppen "Start", "Notschalter" und "DSP-Schnittstelle") und Zeilen mit `metrics`. `--shard I/N` rechnet einen Teil, `--join` führt alle Teile zusammen und
prüft, dass sie zu denselben Dateien, derselben Konfiguration und demselben Quellstand gehören; verteilt werden die
Tasks nach dem Profil `tools/esx/emu/shard-weights.json` ([Entwicklung](development.md)). Das Ergebnis jedes Tasks
merkt sich `tools/emu/taskcache.py` mit den Dateien, die er benutzt hat, unter `GELUMPE_CACHE_DIR` neben denen der
Electribe 2; es enthält keine Firmware. Wo dieser Cache aus ist, im eingefrorenen Dienst der App, merkt sich `check.py`
wie das der Electribe 2 das ganze Ergebnis je Dateien, NAND und Art der Prüfung (`--quick`, `--cases`, `--foreign`) und
Stempel des Builds (`bootcache.cached_result`). `--report DATEI` schreibt das Ergebnis mit dem SHA-256 der Kopie dazu.

`dsp_model.py` hört dem [Host-Port](glossary.md#host-port) des DSP und dem DMA je Rahmen zu, wie das der Electribe 2
ihrem Host-Port: der Reset des DSP an PH7, sein Start mit der Zahl der Befehle, dem Wort für HST und zwei Wörtern je
Befehl, die Wörter für das gestartete Programm und die Rahmen. Was der DSP so nicht nähme (ein Wort vor dem Kopf, ein
Reset mitten im Start, ein Rahmen ohne `0xAAAA`), notiert es als Fehler. Es beantwortet nichts, das bleibt der
Briefkasten der Maschine, und neben einer Nachbildung des DSP selbst arbeitet es nicht.

Anders als bei der Electribe 2 fehlen: `--flash` und `--hardware` (eine ESX-1; ihr NAND ist `--nand`), `dsp_stream` (das DSP-Programm ist
eine eigene Datei, die `.BDS`, eine `.BSS` enthält keines), die Update-Abfrage und das Panel-Update (das sind hier die
Startmodi ND VerUp und Pannel). Den Notschalter hat die Firmware der ESX-1 nicht von sich aus; ihn bringt ein Patch des
Patch-Systems, `kill-switch` ([Patcher der ESX-1](esx-patcher.md#notschalter)).
Geprüft ist das an Bootloader 1.01, OS 1.02 und DSP-Programm 1.02.

### Fälle von Hand starten

```sh
tools/emu/.venv/bin/python tools/esx/emu/dsp_cases.py --fw-dir /pfad/zur/firmware [--nand eigenes.nand]
```

`dsp_cases.py` startet die Firmware einmal und gibt die Fälle der DSP-Schnittstelle als JSON aus, Exitcode 0 nur, wenn
alle bestehen. Was dabei wie ein Fehler aussieht:

- **Die Fälle laufen auf `--nand`, nicht auf `--boot-nand`.** Ohne `--nand` startet der DSP-Fall von einem neuen NAND,
  über die Recovery; erst bei 2,24 s beginnt die Hauptschleife.
- **SHIFT ohne Karte startet keinen DSP.** Ein eigener Lauf, der die Starts des DSP zählt, findet auf diesem Weg keinen;
  `dsp_boot_once` erwartet es so.
- **Die Wortsumme gehört in die Kopie.** Eine `.BSS`, deren 32-Bit-Wörter nicht 0 ergeben, lädt der Emulator nicht. Ein
  Patch gleicht die Summe in einem Wort außerhalb der Startphase aus: dem letzten Wort der Datei, dem
  [Ausgleichswort](glossary.md#compensation-word), das `applyPatches` schreibt ([Patcher der ESX-1](esx-patcher.md);
  `test_check` nimmt dasselbe Wort).
- **Gemerkte Ergebnisse.** Mit denselben Dateien nimmt `check.py` die Ergebnisse des letzten Laufs;
  `GELUMPE_CACHE=off` rechnet alles neu.

Die Fälle des Notschalters laufen auf einer Kopie mit ihm:

```sh
tools/emu/.venv/bin/python tools/esx/emu/kill_switch_cases.py --fw-dir /pfad/zur/firmware --bss NEU.BSS [--nand eigenes.nand]
```

Welche Teile des RAM das OS liest, ausführt und schreibt, auf allen Startwegen (ohne und mit einer Karte, die Updates des
Bootloaders eingeschlossen) und in den Phasen eines Laufs (Spielen, Menüs, Karte, MIDI-Dumps, Sampling), zeigt
`ramwatch.py`, das Gegenstück zu `tools/emu/ramwatch.py` und `tools/emu/highram_watch.py` der Electribe 2
([Freier Platz für Patches](messungen/2026-12-06-esx-ram-frei.md)). Die Karte der Startwege entsteht beim Lauf und bleibt
im Speicher: `USER.ESX`, wie das OS es schreibt, und die eigene `.BFS`, `.BSS` und `.BDS`. `--canary` legt statt Nullen
das Muster der Electribe 2 hinter das Abbild (Adresse XOR `0x5A5AA5A5`, wie `tools/device/canary.py`).

```sh
tools/emu/.venv/bin/python tools/esx/emu/ramwatch.py --fw-dir /pfad/zur/firmware [--only starts|run] [--canary] [--report ohne.json]
tools/emu/.venv/bin/python tools/esx/emu/ramwatch.py --fw-dir /pfad/zur/firmware --poison [START:ENDE ...] --against ohne.json
```

### Tests

```sh
npm test                                          # auch tools/esx, über test/esx-emu.test.mjs
ESX_FW_DIR=/pfad ESX_EMU_REQUIRED=1 node --test test/esx-emu.test.mjs test/esx-emulator.test.mjs test/esx-emulator-service.test.mjs test/esx-emulator-update.test.mjs   # dazu die eigene Firmware
cd tools/esx/emu && ../../emu/.venv/bin/python -m unittest test_sh3   # der Kern
cd tools/esx/emu && ../../emu/.venv/bin/python -m unittest test_ssfdc test_nand test_lcd test_fat12 test_cardstore test_firmware test_sh7709s test_startmodes test_runner test_native test_panel test_timer test_media test_snapshot test_bootcache test_server test_bootmap test_dsp_model test_check test_ramwatch   # Modelle, Prüflauf, Bau, Snapshots, Dienst, Startphase, Prüfung, RAM-Wache
ESX_FW_DIR=/pfad ../../emu/.venv/bin/python -m unittest test_esx_firmware test_firmware test_snapshot test_check test_start_phase_end   # mit der eigenen Firmware
cd tools/esx/patch && ../../emu/.venv/bin/python -m unittest test_sh test_ramdecl test_kill_switch  # Assembler, RAM-Einträge, Notschalter; mit ESX_FW_DIR auch gegen das OS (test_sh dazu mit Capstone)
```

Jedes eigenständige Modul hat seine Testdatei: `test_ssfdc` (Format und ECC), `test_nand` (der Chip),
`test_lcd` (Display), `test_fat12` (Karten-Abbilder), `test_cardstore` (der Kartenordner), `test_firmware` (Dateien, Signaturen und Profil, auf
erfundenem Code aus dem Assembler), `test_sh7709s` (Peripherie des Chips), `test_startmodes` (der Bericht der
Startwege), `test_bootcache` (der Cache der Starts, [Boot-Snapshots](#boot-snapshots)), `test_native` (Name, Ort
und Compile-Zeile der Bibliothek des Kerns, ein `CC` ohne Programm, ohne Compiler; die vorab gebaute Bibliothek,
eingefroren aus dem Bündel, und dass ein Name einer anderen Quelle oder eines anderen Systems nicht zählt, mit einer
Kopie des echten Kerns; unter Windows der Prozessor des Pythons, nicht der des PCs), `test_server` (der Dienst mit
einer erfundenen Maschine, ohne Firmware und ohne Kern: Routen, Schlüssel, Herkunft und Host, Grenzen der Körper,
der Ereignisstrom, die Eingaben mit ihren Bereichen und deutschen Sätzen, Tasten, die beim Einschalten gehalten sind,
Ein/Aus, die Karte, das NAND als Datei, ein Update von der Karte und `POST /sd/system` mit seinen Ablehnungen, die
Prüfung mit einem nachgestellten `check.py`, ihr Stand unter `/check/progress` und eine Prüfung zugleich, das Tempo, ein
fehlender Compiler und ein gescheiterter Bau, auch in der Prüfung, ein vorab gebauter Kern, der sich nicht laden lässt,
der Dienst als eigener Prozess mit `service.json` und der Warnung beim Start) und
`test_runner` (die Grenzen des Prüflaufs, auf Routinen aus dem Assembler: wohin eine Routine schreiben darf,
wie weit sie den NAND-Port liest, dass sie zurückkehren muss), `test_bootmap` (die Startphase: Sie endet an der
Hauptschleife, nicht am Ende einer Zeitscheibe, gehaltene Tasten gehen genau nach 0,3 s los, auf einem erfundenen
Bootloader und OS aus dem Assembler der Code, der lief, und die Byte, die gelesen wurden, nichts mehr nach der
Hauptschleife, und die Startwege aus `startmodes.py` mit dem Notschalter), `test_dsp_model` (der Zuhörer am Host-Port des DSP auf einer
erfundenen Platine: Start, Wörter für das Programm, Rahmen und was der DSP nicht nähme, ohne einen geschriebenen Wert im
Ergebnis) und `test_check` (Kopf und Wortsumme, die Startphase mit ihren Ausnahmen, die Startwege bis zur Hauptschleife
oder im Bootloader, der Notschalter mit und ohne seinen Patch in der Kopie, seine Fälle zuerst und in der Reihenfolge
der Tasks zurück, der DSP genau einmal, eine Kopie, die sich nicht laden lässt, Teile, die zum ganzen Lauf
zusammenkommen, ein Profil der Gewichte mit jedem Task, `--foreign` ohne Startphase, das ganze Ergebnis gemerkt, wo der
Cache der Tasks aus ist, auf erfundenen Ergebnissen der Tasks, und `--fw-dir` mit zwei `.BSS` oder ohne `.BFS`),
`test_ramwatch` (die RAM-Wache auf einem Kern mit Code aus dem Assembler: gelesene,
ausgeführte und geschriebene Byte je Seite und je benanntem Bereich, das erste Byte ab einer Grenze, die geschriebenen
Adressen eines Bereichs, Phasen, DMA, Gift, das Muster, ein Vergleich zweier Läufe, der auch die Seiten der
Schreibbefehle unterscheidet, Wörter mit einer Adresse) und in
`tools/esx/patch` `test_kill_switch` (der Builder des Notschalters auf einer erfundenen `.BSS` mit seinen Ablehnungen, sein
Code auf dem Kern, mit `ESX_FW_DIR` ein neuer Bau gleich `data/patches/kill-switch-esx.json`). Die Platine aus `machine.py` wird nach Thema
geprüft: `test_panel` ist das Bedienfeld, also die Zeitpläne der Optionen, die Eingaben zwischen zwei Läufen, MIDI
hinein und hinaus und Tasten, Regler, Ribbon, Effect-Schalter, Drehgeber und LEDs an den Pins; `test_timer` ist die
Zeit: wo ein Lauf endet, der Start auf den Takt, Halt und Fehler als Assert, eine Stelle im SDRAM, deren Code
überschrieben ist, ein Ausstieg gleich nach dem Schreiben eines Zeitgebers, die Zustände des Drehgebers auf ihren
Takt, ein Schritt, der die Ruhe des vorigen abwartet, und der Bericht mit `screens` und `interrupts`; `test_media` sind
die Medien: eine Karte, die zwischen zwei Läufen in den Schacht kommt und wieder heraus, das NAND als Datei und beide
auf der Kommandozeile (`machine.main` auf der erfundenen Platine, mit Dateien in einem temporären Ordner);
`test_snapshot` sind die Snapshots der Platine. Keiner davon braucht Firmware; `test_firmware`, `test_snapshot` und
`test_check` haben dazu einen Teil mit der eigenen.

`test_esx_firmware` und die Teile von `test_firmware` (jede Stelle des Profils genau einmal an ihrer Adresse, eine
Firmware mit einer geänderten Stelle abgewiesen) und `test_snapshot` (ein Lauf, der wiederhergestellt genau wie einer vom
Einschalten endet) und `test_check` (das OS als seine eigene Kopie besteht, und seine zwei Teile ergeben dasselbe; ein
geändertes Byte im ersten Befehl des OS lässt `start_phase` scheitern und nennt es; eine falsche Wortsumme lässt
`header` scheitern, ohne Start; das "R" von "Recovery" klein besteht mit `--allow`, die Ergebnisse der Tasks in einem
temporären Ordner) und `test_start_phase_end` (eine Zeitscheibe von 0,1 s misst dieselbe Startphase wie eine von
0,002 s, die Hauptschleife beginnt mit den Marken bei 2237,2 ms auf demselben Takt wie ohne, danach wird nichts mehr
markiert) mit der eigenen Firmware brauchen sie in
`ESX_FW_DIR`
und werden ohne sie übersprungen, mit `ESX_EMU_REQUIRED=1` ist das ein Fehler. `npm test` überspringt sie auch mit
gesetztem `ESX_FW_DIR`; sie laufen in `npm run test:emu` und `test:local`, wenn `ESX_FW_DIR` gesetzt ist, und
`npm run test:all` macht sie mit `ESX_FW_DIR` zur Pflicht. `test_esx_firmware` prüft die ECC gegen Korgs eigene
Routine (aus den RAM-Teilen, die der Bootloader selbst anlegt, wie der Prüflauf), die Startmodi über gehaltene
Tasten, jeden Startweg von `startmodes.py`, den Start bis zum Logo und bis zum Hauptbild mit `booted_ms`, das
Anhalten des DSP-Laders, "All Init" mit dem gewöhnlichen Start danach und dort den Austausch mit dem DSP per DMA, den
Lauftext, MIDI-Start von außen, Tasten, LEDs, einen Regler, den Globalblock mit Controllern, Program Change, Menü,
Drehgeber, Effect-Schalter und Ribbon und die MIDI-Clock, die Updates von OS und DSP-Programm von einer Karte (sie
müssen genau das Layout schreiben, das der Emulator selbst anlegt), dass ein geteilter Lauf genau so endet wie
ein ganzer, auch mit Regler, Drehgeber und Effect-Schalter unterwegs und Schnitten zwischen den Zuständen des
Drehgebers, das NAND als Datei mit der Recovery und dem zweiten Start daraus und den Kartenordner, im Betrieb
eingelegt, mit Kartenmenü, `Load` und `Save`. Jeder Fall dieser vier Dateien läuft in einem eigenen Prozess,
nebeneinander. Gemessen auf einem Ryzen 7 3800X, kalt mit leerem Cache (warm ähnlich, siehe [Tempo der
Prüfungen](#tempo-der-prüfungen)): die Fälle von `test_esx_firmware` zusammen rund 254 s nach der Wanduhr, der längste
("All Init") rund 51 s, die vier Fälle von `test_check` mit der eigenen Firmware rund 143 s, der ganze Lauf der vier
Dateien des zweiten Befehls oben rund 97 s.

`test/esx-emulator.test.mjs` läuft in `npm run test:emu` und `test:local` mit gesetztem `ESX_FW_DIR` und mit
`ESX_EMU_REQUIRED=1`: der Prüflauf mit seinen Ergebnissen, der Start aus `machine.py --seconds 3` mit dem Vertrag
seines Berichts, ein Lauf aus dem gemerkten Start mit demselben Bericht wie vom Einschalten, Program Change von außen,
ein Ordner, der fehlt oder leer angegeben ist, "All Init" über `--nand-dir` in einen temporären Ordner
(`GELUMPE_NAND_DIR`) mit dem Start danach und `check.py` mit der eigenen `.BSS` als Original und Kopie: alle Prüfungen
bestehen, jeder Weg von `startmodes.py` ist dabei, und die Zeilen für Fortschritt und `metrics` stehen auf stderr wie
bei der Electribe 2 (die Ergebnisse der Tasks in einem temporären Ordner). `test/esx-emulator-service.test.mjs` läuft ebenso und startet den
[Dienst](#der-dienst) mit `--unthrottled` und `--ephemeral` in temporären Ordnern: die drei Dateien und ein Start bis zum
Hauptbild mit `booted` bei rund 2,24 s Gerätezeit, das Display als Ereignis, Tasten, Drehgeber, Regler und
Effect-Schalter mit dem, was das Display danach zeigt, Werte außerhalb ihres Bereichs mit 400, das NAND über ein
Anhalten und einen Start hinweg und ein Start ohne C-Compiler (`CC` zeigt ins Leere).

Die Tests des Kerns (`test_sh3`) brauchen keine Firmware, ihre Programme übersetzt der Assembler; den Sprung und den
PC-relativen Ladebefehl im Verzögerungsslot, die der Assembler dort ablehnt, schreiben ihre zwei Tests als Wort. Sie
prüfen jede Befehlsgruppe gegen
das Handbuch: Flags, Division mit `div1`, MAC mit Sättigung, Bänke, Ausnahmen, Interrupts, Verzögerungsslots
und den Weg zum Rückruf mit den Handlern der Bereiche, dazu die Marken von `Core.watch` (welche Byte laufen und
gelesen werden, ein Fenster nach physischer Adresse, mit und ohne Marken derselbe Lauf). Ein Test vergleicht über alle 65536 Opcodes, welche Befehle
der Kern über seine Tabelle der Handler ausführt und welche der Assembler erzeugen kann; die beiden Dekoder sind
getrennt geschrieben. Ist Capstone installiert, gleicht ein
weiterer Test jede Befehlsform des Assemblers mit Capstone ab, mit `ESX_FW_DIR` dazu jeden Befehl des eigenen OS
([Der Assembler](#der-assembler)). `test_ramdecl` hält die Form der RAM-Einträge der Patches fest.

Ohne C-Compiler überspringt `npm test` die Kern-Tests auf dem eigenen Rechner, nicht aber `test_server`, der keinen
Kern braucht. In der CI (`CI=true`) und mit `ESX_EMU_REQUIRED=1` ist ein fehlender Compiler ein Fehler.

In GitHub laufen die drei Testdateien mit Firmware (der zweite Befehl oben) und `check.py` mit Korgs OS als eigener
Kopie im Workflow "Verify patches", Job `verify-esx` (`.github/workflows/esx-firmware-check.yml`), wie die Prüfung der
Electribe 2 in `firmware-check.yml`: bei jedem Pull Request, der etwas ändert, woraus diese Prüfung besteht
(`ESX_PATHS` in `tools/ci/verify-scope.mjs`, mit den Bausteinen aus `tools/emu`, die ihre Werkzeuge laden), bei einem
Push nach `develop`, dessen Pull Request nicht schon dieselben Dateien geprüft hat, und vor jedem Release ([Entwicklung](development.md#release)). Die drei
Dateien lädt er über die Secrets `ESX_BFS_URL`, `ESX_BSS_URL` und `ESX_BDS_URL` und prüft sie gegen ihre SHA-256 in
`tools/ci/firmware-matrix.mjs` (Bootloader 1.01, OS 1.02, DSP-Programm 1.02); in ein Artefakt oder einen Cache geht
keine. Ohne die drei Secrets scheitert der Job mit "firmware download secret is
not set" und mit ihm der Check `patches` jedes solchen Pull Requests und Pushes, und jedes Release scheitert, auch
eines nur für die Electribe 2. Ein Pull Request mit weniger als 3000 Dateien, der keine aus `ESX_PATHS` ändert,
braucht sie nicht.

<a id="grenzen"></a>

## Grenzen

- **Kein Werkszustand.** Ein Werksgerät hat ab Sektor `0x17E0` Korgs Nutzerdaten, Globalblock und Patterns
  (hergeleitet). "USRVerUp" schreibt dort `0x1420` Sektoren aus einer `.BUS`-Datei (offline); ob das Werk diesen
  Weg nimmt, ist **offen**. Der Emulator hat nur die Vorgaben des OS im Globalblock, keine Werkspatterns und keine
  Samples. Zeile 1 des Hauptbilds zeigt keinen Patternnamen (nach der Recovery `--------`, nach All Init leer).
  Der [Dienst](#nand-als-datei) startet darum mit den leeren Patterns von All Init.
  Ohne All Init liest das OS die Patterns aus dem gelöschten Nutzerbereich: Tempo 300,0, Length 8, Beat 16Tri. Bei
  einem Beat mit Triolen ist der letzte Step 12, und die Step-Tasten 13 bis 16 tun nichts, wie es das Owner's Manual
  der ESX-1 für das Gerät beschreibt. Nach All Init haben alle Patterns Tempo 120,0, Length 1, Beat 16 und Last Step
  16 (**gemessen im Emulator**).
- **Der Lauftext braucht eine längere Ladephase.** Den Lauftext "ELECTRIBE SX" unter dem Logo zeigt das OS, solange es
  beim Start lädt. Im Emulator dauert das nach All Init 0,35 s, das reicht nur für das leere erste Bild; mit neuem NAND
  hält die Startprüfung ihn schon nach 0,2 s an. Das Gerät lädt länger, vermutlich weil es die Werkssamples aus dem NAND
  liest (hergeleitet). Der Dienst hält das OS darum im echten Tempo 4,4 s an seinem letzten Ladeschritt fest
  (`LOADING_S`, `Machine.lengthen_loading`, **Modellannahme**), dann ist "ELECTRIBE" einmal durchgelaufen. Mit
  `--unthrottled`, in der Prüfung und in `machine.py` bleibt der Start kurz.
- **Flash ist nur lesbar.** Schreibt der Bootloader sein Flash, ändert sich nichts. Das Bootloader-Update
  ("FlsVerUp") endet darum mit "FlsWrErr SysBrk"; auf dem Emulator ist das ungefährlich, ein Gerät berührt er nie.
- **Nicht nachgebildet:** der DSP (nur der Briefkasten: was er per DMA liefert, sind Nullen; er gehört wohl zur
  Familie uPD7721x von NEC, [hergeleitet](messungen/2026-12-02-esx-startphase.md), einen fertigen Emulator dafür haben wir
  nicht gefunden, ihre Befehle beschreibt [ghidra-upd77016-lang](https://github.com/Pokechu22/ghidra-upd77016-lang) (Apache-2.0),
  an Korgs DSP-Programm ungeprüft), die Zeit
  der MIDI-Übertragung (31250 Baud), was die Firmware beim Ausschalten tut, der Schreibschutz der Karte. Am MIDI-Eingang sind Start und Clock (mit
  Clock auf Auto) und Program Change auf Kanal 1 geprüft, Bank Select nur von Hand. Welche Taste und welche LED was ist,
  ist im Emulator gemessen und nach Handbuch und Besitzer benannt ([Bedienfeld](messungen/2026-12-02-esx-front.md)); der
  Emulator nennt sie nach Zeile und Spalte, die Seite nach dem Aufdruck. `fat12.py` macht nur Karten mit 16, 32 und 64 MiB; ob
  das Modell kleinere abbildet (SmartMedia unter 16 MiB hat kleinere Blöcke), ist ungeprüft; der Kartenordner nimmt
  64 MiB, nur den Hauptordner und 8.3-Namen. Tasten und Regler gibt
  es über die Aufrufe der Maschine, als Zeitplan der Kommandozeile, über den [Dienst](#bedienung) und in der Seite;
  auf der Kommandozeile steckt die Karte vom Einschalten an, im Betrieb wechselt sie über die Aufrufe der
  Maschine, im Dienst und in der Seite. Pegel und CLIP des Audio-Eingangs im Display sind nicht zugeordnet
  ([Display](#display)). Tasten, die beim Einschalten gehalten werden, nehmen verlässlich die Kommandozeile und
  `POST /start` mit `held`, über `POST /input` nur gleich nach dem Start ([Bedienung](#bedienung)). Hinter den 32 MiB SDRAM liest sich der Bus als 0; ob das SDRAM dort gespiegelt erscheint, ist
  **offen**.
- **Startphase ohne Schreibmaske.** Das OS hält seinen RAM im Fenster des Abbilds. Was es dort erst schreibt und dann
  liest, zählt die [Prüfung vor dem Export](#startphase-und-prüfung-vor-dem-export) als gelesene Daten der Startphase
  mit, beim normalen Start mit neuem NAND 41 074 der 53 232 gelesenen Byte (gemessen im Emulator). Sie meldet darum eher
  zu viel als zu wenig; ob sie Schreibzugriffe kennen soll, ist **offen**. Fälle eines Patches hat sie bisher nur die
  des Notschalters.
- **Keine MMU und kein Cache.** Schreibt die Firmware die MMU an, merkt der Kern das nicht; der Cache ist für ihn
  immer kohärent.
- **Keine Taktzyklen je Befehl.** Der Kern zählt Befehle, die Maschine rechnet einen Befehl als einen CPU-Takt;
  Zeiten, die an Befehlen hängen, sind darum untere Grenzen ([Gerätetakt](#gerätetakt)).
- **Ein Build.** Geprüft ist das Profil nur an Bootloader 1.01 und OS 1.02. Eine andere Fassung läuft, wenn jede
  nötige Stelle in ihr zu finden ist; sonst wird sie mit dem Namen der fehlenden Stelle abgewiesen. Das DSP-Programm
  sieht das Profil nicht an.
- **Am Gerät nicht geprüft.** Die Semantik folgt Hitachis Programmierhandbuch des SH-3. Die Sättigung von `mac.w`
  und `mac.l` bei gesetztem S-Bit und einige Fälle der Befehle mit Registerbänken sind an keinem Gerät gemessen.

## Lizenz

`tools/esx/` steht als Ganzes unter GPL-2.0-only, siehe [tools/esx/LICENSE](../tools/esx/LICENSE) und
[NOTICE](../NOTICE). Der Assembler gehört dazu, weil die Tests des Emulators ihn laden. Das Sidecar der App und das
Abbild des Containers tragen dieses Programm mit dem vorab gebauten Kern.
