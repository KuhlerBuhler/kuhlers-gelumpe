# Patcher der ESX-1: Aufbau und Regeln

Wie [Patches](glossary.md#patch) auf das OS der [ESX-1](glossary.md#esx-1) gehen, in der Form des
[Patchers](patcher.md) der Electribe 2. Hier steht, was bei der ESX-1 anders ist; wo nichts steht, gilt die Regel
dort. Belege stehen in `docs/messungen/`; was nur hergeleitet ist, steht hier als solches da.

## Inhalt

- [Ziel](#ziel)
- [Patch-Format](#patch-format) und [Welche Patches passen](#welche-patches-passen)
- [Wortsumme und Ausgleichswort](#wortsumme-und-ausgleichswort)
- [Haken-Register](#haken-register)
- [Patch-Datei und bsdiff](#patch-datei-und-bsdiff), [Release-Dateien](#release-dateien) und
  [Geprüfte Kopien](#geprüfte-kopien)
- [Speicherorte](#speicherorte) und [RAM der Patches](#ram-der-patches)
- [Notschalter](#notschalter)
- [Die Seite Patcher](#die-seite-patcher)
- [Offen](#offen)

## Ziel

Dasselbe wie bei der Electribe 2: Änderungen an der eigenen [Firmware](glossary.md#firmware) als Patch auf eine Kopie
legen, im [ESX-1-Emulator](esx-emulator.md) prüfen und als Datei ausgeben. Verteilt wird nur der Patch, nie Firmware.
Ein Patch der ESX-1 geht auf ihr OS, die `.BSS`-Datei; der [Bootloader](glossary.md#bootloader) (`.BFS`) und das
[DSP](glossary.md#dsp)-Programm (`.BDS`) bleiben, wie sie sind.

Gebaut ist der Kern: das Patch-Format mit dem [Build](glossary.md#build) `esx`, die Wortsumme mit ihrem
[Ausgleichswort](glossary.md#compensation-word), das [Haken](glossary.md#haken)-Register und der RAM der Patches
(`src/patch.mjs`, `src/hooks.mjs`, `src/ramspans.mjs`, `data/hooks-esx.mjs`, `data/patch-ram-esx.mjs`), dazu die
Werkzeuge der Builder in `tools/esx/patch/`, der gemessene freie Platz, die Patch-Datei, fremde Patches,
`tools/patch/apply.mjs` für die `.BSS`, der [Notschalter](glossary.md#notschalter) mit seiner Prüfung,
[die Seite Patcher](#die-seite-patcher) und die Werkzeuge für die Release-Dateien und die Liste geprüfter Kopien. Was
fehlt, steht unter [Offen](#offen).

## Patch-Format

Das Format der Electribe 2 (`gelumpe-patch`, Version 1, [Patch-Format](patcher.md#patch-format)), mit diesen
Unterschieden:

- `builds: ["esx"]`: Korgs OS 1.02 der ESX-1, das einzige Build. Ein Patch, dessen `builds` die ESX-1 und ein Build
  der Electribe 2 nennt, wird abgelehnt: Offsets und Adressen gehören zu einem Gerät.
- `file` ist der Offset in der `.BSS`. Ihr 32-Byte-Kopf steht vorn in der Datei, im RAM hinter dem Inhalt: Die Adresse a
  liegt bei Datei `a - 0x0C080000 + 0x20`, der Kopf bei `0x0C27FFE0`
  ([Das Abbild im RAM](messungen/2026-12-06-esx-ausgleichswort.md#das-abbild-im-ram)).
- Rohe Änderungen und Kopier-Änderungen wie bei der Electribe 2, die Quelle einer Kopie im Inhalt, nicht im Kopf.
  Feld-Änderungen gibt es nicht: Für die ESX-1 gibt es keine [Gerätekarte](geraetekarte.md).
- Abgelehnt wird außerdem eine Änderung im Kopf (Datei `0x0` bis `0x20`) oder hinter `0x200000`, eine am
  Ausgleichswort (Datei `0x1FFFFC` bis `0x200000`) und eine im RAM des OS (Datei `0x6DA10` bis `0x12A3D0`, RAM
  `0x0C0ED9F0` bis `0x0C1AA3B0`). Auf kein Byte dort kann sich ein Patch verlassen: Den ersten Teil löscht der erste
  Aufruf des OS, den Speicherpool des Kernels dahinter vergibt das OS im Betrieb (offline). Im ersten Teil steht bei der
  Hauptschleife kein Wort mehr wie in der Datei; vom Pool sind dann noch 164 180 der 196 608 Byte wie in der Datei, 5 s
  später 162 356 (gemessen im Emulator,
  [Das Abbild im RAM](messungen/2026-12-06-esx-ausgleichswort.md#das-abbild-im-ram)). Die Prüfung vor dem Export sähe
  das nur, wenn das OS die Stelle schon in der [Startphase](glossary.md#startphase) liest; ein Patch, der sie erst im
  Betrieb braucht, bestünde sie und ginge danach schief. Die Electribe 2 braucht diese Regel nicht: Ihr Abbild hält
  kein RAM der Firmware.
- Ohne Patch bleibt die Datei Byte für Byte, wie sie ist. `patchesPresent` findet einen angewandten Patch der ESX-1
  wieder wie einen der Electribe 2.

Ein Builder für die ESX-1 gehört nach `tools/esx/patch/`, unter GPL-2.0-only wie alle Werkzeuge der ESX-1, und nimmt
nichts aus `tools/patch/`. Dort sind der Assembler `sh.py` ([Der Assembler](esx-emulator.md#der-assembler)) und
`ramdecl.py`, das die Einträge für `ram` und `shares` in derselben Form schreibt wie `tools/patch/ramdecl.py`. Ein
Builder rechnet nie das Ausgleichswort.

### Welche Patches passen

`identifyBase` in `src/firmware.mjs` nimmt eine `.BSS` als Basis (Build `esx`), wenn sie Korgs OS 1.02 der ESX-1 ist:
Typ `BSS`, Modell `0x71`, `0x200000` Byte (die 2 MiB, die der Bootloader lädt), Wortsumme 0 und Version 1.02. Jede
Abweichung hat ihren eigenen Grund. Eine `.BFS` oder `.BDS` lehnt sie mit dem Hinweis ab, dass die Patches auf die
`.BSS` gehen. Die Fassung wählt `selectFor` wie bei der Electribe 2 ([Welche Patches passen](patcher.md#welche-patches-passen)):
Ein Patch der Electribe 2 ist nicht für die `.BSS` gemacht, einer der ESX-1 nicht für eine [VSB](glossary.md#vsb).

## Wortsumme und Ausgleichswort

Die 32-Bit-Wörter (Big Endian) jeder Firmware-Datei der ESX-1 ergeben zusammen 0 (`esxPart` in `src/firmware.mjs`).
[ND VerUp](glossary.md#nd-verup), das Update des OS von der [SmartMedia](glossary.md#smartmedia)-Karte (PATTERN und
STEP EDIT beim Einschalten), prüft das, bevor es ins NAND schreibt: Eine Kopie mit einer anderen Summe meldet
`FileLdEr`, und nichts wird geschrieben (gemessen im Emulator). Die Werkzeuge des Emulators laden eine solche Datei
ebenfalls nicht.

Darum schreibt `applyPatches` nach allen Änderungen das Ausgleichswort: das letzte Wort der Datei, `0x1FFFFC` (RAM
`0x0C27FFDC`), so dass die Summe wieder 0 ist. Es meldet das Wort als letzten Span,
`{patch: "word-sum", file: 0x1FFFFC, length: 4}`, und nur, wenn ein Patch etwas geschrieben hat. `identifyBase` prüft
die Summe am Ergebnis noch einmal. Eine Änderung am Wort lehnt `applyPatches` ab (`src/patch.mjs`); als RAM eines
Patches sperrt es `RESERVED` in `data/patch-ram-esx.mjs`, wie bei der Electribe 2. Kein Builder rechnet es.

Warum das letzte Wort ([Wortsumme und Ausgleichswort](messungen/2026-12-06-esx-ausgleichswort.md)):

- **Gemessen im Emulator:** Kein Startweg und kein Lauf durch die Menüs liest es oder schreibt es; mit einem anderen
  Wert dort startet und läuft das OS genau gleich. ND VerUp nimmt eine Kopie, die dort ausgeglichen ist, und der
  nächste Start lädt genau sie.
- **Offline:** Kein Wort des OS zeigt auf die letzten 64 KiB des Abbilds (`0x0C270000` bis `0x0C280000`).
- Das erste Wort des RAM des OS (`0x0C0ED9F0`), die andere Wahl, liest jeder Start ins OS; die Prüfung vor dem Export
  bräuchte dafür bei jeder Kopie eine Ausnahme. Das letzte Wort liegt in keiner Startphase und braucht keine.

## Haken-Register

Gebaut in `src/hooks.mjs` wie bei der Electribe 2 ([Haken-Register](patcher.md#haken-register)). Für einen Patch
mit `builds: ["esx"]` gelten die Ketten aus `data/hooks-esx.mjs`, und seine Einhängestellen müssen im Code des OS
liegen (`0x0C080000` bis `0x0C0ED9F0`). Eine Stelle der Electribe 2, eine Stelle außerhalb dieses Codes und eine
Kette, die die Tabelle nicht kennt, werden abgelehnt; die Meldung zu Kette und Stufe nennt `data/hooks-esx.mjs`. Haken
der beiden Geräte vergleicht das Register nie miteinander, auch nicht in Ketten gleichen Namens: Beide Tabellen haben
eine Kette `start`.

Die Arten heißen wie bei der Electribe 2 und meinen [SH-3](glossary.md#sh-3)-Code (hergeleitet): Das OS ruft seine
Funktionen fast immer über ein Wort im Literal-Pool (`mov.l @(disp,PC),Rn`, dann `jsr @Rn`), ein Haken der Art
`literal` ersetzt dieses Wort. Ein Wort kann mehrere Ladebefehle speisen; der Builder nennt sie alle. Ein `bsr` reicht
nur 4 KiB weit, ein weiter Sprung (`instruction`) braucht `mov.l`, `jmp @Rn`, den
[Verzögerungsslot](glossary.md#delay-slot) und ein Literal und steht nie selbst in einem Slot.

| Kette | Stufe | Stelle | Was |
|---|---|---|---|
| `start` | `key-init` | `0x0C0CB69C` | das Wort im Literal-Pool, über das die Init-Folge des OS die Tasteninitialisierung `0x0C0CA89A` ruft |

**Offline:** Das Wort `0x0C0CB69C` (Datei `0x4B6BC`) enthält `0x0C0CA89A`, es wird nur bei `0x0C0CB60E` geladen,
der Befehl danach ist `jsr @r2`, und kein Wort des OS nennt seine Adresse. **Gemessen im Emulator:** Der Ladebefehl
läuft einmal je Start, kurz vor der Hauptschleife, also in der Startphase; ein Patch nennt den Haken unter `startPhase`
([Die Stelle des Start-Hakens](messungen/2026-12-06-esx-ausgleichswort.md#die-stelle-des-start-hakens)). Diesen Haken
setzt der [Notschalter](#notschalter); ein zweiter Patch an derselben Stelle wird abgelehnt. Weitere Ketten kommen mit
dem Patch, der sie braucht; `INCOMPATIBLE` ist leer.

## Patch-Datei und bsdiff

Die Patch-Datei der Electribe 2 ([Patch-Datei und bsdiff](patcher.md#patch-datei-und-bsdiff-release-dateien),
`src/patchfile.mjs`), Format 2, Merkmale 0, mit diesen Unterschieden:

- Die Nutzlast nennt `head: "esx"`: Die zwei [Fingerabdrücke](glossary.md#fingerabdruck) im Kopf gelten für Korgs OS 1.02 der ESX-1. Eine Datei ohne
  `head` ist eine der Electribe 2 (Hacktribe 2.02 im Kopf), wie jede ältere. Einen anderen Wert lehnt `parsePatchFile`
  ab. Eine ältere Fassung der App lehnt eine Datei der ESX-1 ebenfalls ab: Eine `.BSS` hat nicht die Größe einer VSB, und
  auf einer VSB passt der Fingerabdruck nicht (hergeleitet).
- `userData` ist leer: In einer `.BSS` gibt es nichts, was Nutzer ändern. Der Fingerabdruck ist der sha256 der ganzen
  Datei, vor und nach den Patches. `alternates` gibt es nicht.
- Eine Datei der ESX-1 auf einer VSB und eine der Electribe 2 auf einer `.BSS` werden abgelehnt, mit dem Namen der
  Firmware, für die sie nicht gebaut sind; eine andere `.BSS` mit dem Fingerabdruck, den sie hat.
- Die Datei anwenden ist `applyPatches` zwischen den zwei Fingerabdrücken; das Ergebnis trägt das Ausgleichswort als
  letzten Span, wie beim Satz selbst (`test/patch-file.test.mjs`).

**[bsdiff](glossary.md#bsdiff):** `tools/patch/bsdiff.mjs` baut die Datei aus den bekannten Änderungen wie bei der Electribe 2. Weil das
Ausgleichswort der letzte Span ist, paart `copyMatches` die Spans weiter Index für Index mit den Änderungen der Patches;
das Wort steht mit seinen 4 Byte im Extra-Block, der Diff-Block bleibt Nullen (`test/bsdiff-build.test.mjs`).

**Fremde Patches** (`src/anypatch.mjs`): Ein IPS- oder bsdiff-Patch auf einer `.BSS` muss eine Datei von `0x200000` Byte
ergeben, deren 32-Byte-Kopf (Art, Modell, Version) der des Originals ist, wie die Prüfung `header` von `check.py` ihn
will, und deren 32-Bit-Wörter 0 ergeben; sonst lehnt der Patcher ihn vor der Prüfung ab (`patcher.any.size.bss`,
`patcher.any.head.bss`, `patcher.any.sum`). Ein fremder Patch kennt das Ausgleichswort nicht, und ND VerUp nähme die
Datei nicht an. Ein
`gelumpe-patch` in JSON geht durch `applyPatches` und bekommt das Wort.

**`tools/patch/apply.mjs`** nimmt die `.BSS` mit `--bss` (oder `--vsb`; welches Abbild es ist, sagt ihr Kopf) und
schreibt `0x200000` Byte mit der Wortsumme 0. Danach nennt es die Prüfung der ESX-1 statt der der Electribe 2:

```sh
node tools/patch/apply.mjs --bss ESX0102N.BSS --patch data/patches/kill-switch-esx.json --out NEU.BSS
tools/emu/.venv/bin/python tools/esx/emu/check.py --base ESX0102N.BSS --patched NEU.BSS --fw-dir <Ordner der .BSS> \
    --allow-code 0x4b6bc:4 --allow-code 0x12a420:48 [--nand eigenes.nand]
```

## Release-Dateien

Wie bei der Electribe 2 ([Patch-Datei und bsdiff (Release-Dateien)](patcher.md#patch-datei-und-bsdiff-release-dateien))
baut `tools/build-blech-patch.mjs` die Dateien nach `dist-release/`, eingecheckt werden sie nie. Die Unterschiede:

```sh
npm run build:blech-patch -- --esx ESX0102N.BSS [--esx-set data/patches/blech-esx.json] [--version 1.0.1]
```

- Die Eingabe ist die eigene `.BSS` von Korgs OS 1.02. `--esx` geht allein oder zusammen mit `--vsb`; eine andere Datei
  lehnt das Werkzeug mit dem Grund aus `identifyBase` (`src/firmware.mjs`) ab.
- Der Satz ist `data/patches/blech-esx.json` oder der aus `--esx-set`. Den Satz gibt es noch nicht ([Offen](#offen)):
  Ohne ihn sagt das Werkzeug `No set for the ESX-1 (...)`, baut für die ESX-1 nichts und endet mit 0; die Dateien der
  Electribe 2 baut es trotzdem. Einen mit `--esx-set` genannten Satz, den es nicht gibt, überspringt es nicht: Es bricht
  ab, wie bei `--set` der Electribe 2.
- Es entstehen `BLECH-ESX.patch` (mit `head: "esx"`, [Patch-Datei und bsdiff](#patch-datei-und-bsdiff)) und
  `BLECH-ESX-for-<sha8>.bsdiff`; `<sha8>` ist der Anfang des sha256 der eingegebenen `.BSS`. Vor dem Schreiben wendet das
  Werkzeug beide wieder an (`applyPatchFile`, `applyBsdiff`); geben sie nicht dieselbe `.BSS` wie der Satz, schreibt es
  nichts (`test/release.test.mjs`, mit einem erfundenen Satz und einer erfundenen `.BSS`).
- `BLECH-ESX` ist ein Arbeitsname, bis die eigene Firmware der ESX-1 einen Namen hat. Ein Name ist hier nicht erfunden.
- `npm run release` lädt beide mit hoch, wenn sie im Ordner liegen (`OPTIONAL_ASSETS` in `tools/release-lib.mjs`), und
  prüft wie bei `BLECH.patch`, dass `BLECH-ESX.patch` für die fällige Version gebaut ist (`patchFileProblems`; der
  Hinweis nennt den Befehl mit `--esx ESX0102N.BSS`). Im Download-Block der Release-Notizen bekommt die ESX-1 unter
  "Ohne App patchen" eine eigene Zeile, die `.bsdiff` nennt sie nur, wenn die mit hochgeht. Ohne `BLECH-ESX.patch`
  bleibt der Block, wie er war.

| Datei | Anwenden |
|---|---|
| `BLECH-ESX.patch` | `node tools/patch/apply.mjs --bss ESX0102N.BSS --patch BLECH-ESX.patch --out NEU.BSS`, oder `applyPatchFile` in `src/patchfile.mjs` |
| `BLECH-ESX-for-<sha8>.bsdiff` | `bspatch ESX0102N.BSS NEU.BSS BLECH-ESX-for-<sha8>.bsdiff`, ohne die App, nur mit der `.BSS` mit diesem Hash |

Dass `bspatch` dieselben Bytes liefert wie der Satz, ist hergeleitet: Das Format ist das der Electribe 2, dort an der
Paket-VSB gemessen. Mit einer `.BSS` lief `bspatch` noch nicht, nur unser Leser `applyBsdiff`.

## Geprüfte Kopien

Wie bei der Electribe 2 ([Prüfumfang](patcher.md#prüfumfang), [Release](development.md#release)) schreibt
`tools/verify-patches.mjs` die Paare geprüfter Kopien nach `data/patches/verified.json`. Die Unterschiede:

```sh
npm run verify:patches -- <Ordner mit .BFS, .BSS und .BDS> [--esx-set data/patches/blech-esx.json] [--merge]
```

- Ein Ordner statt einer Datei ist der der ESX-1. In ihm liegt genau eine `.BFS`, eine `.BSS` und eine `.BDS`
  (Groß- und Kleinschreibung egal), sonst bricht der Lauf ab und nennt, was er fand. Ein Lauf kann Ordner und VSB-Dateien
  mischen.
- Gepatcht wird die `.BSS` mit dem Satz `data/patches/blech-esx.json` (oder `--esx-set`) über `applyPatches`, geprüft mit
  `tools/esx/emu/check.py --fw-dir <Ordner>` und den Spans des Satzes (`--allow`, `--allow-code`). Ein Ordner braucht
  damit so lange wie ein voller `check.py`, mit dem Notschalter als einzigem Patch auf einem Ryzen 7 3800X rund 15 s
  mit allen Kernen bis auf einen und rund 27 s mit vier Arbeitsprozessen (hergeleitet aus [Tempo der
  Prüfungen](esx-emulator.md#tempo-der-prüfungen); `verify:patches` selbst ist nicht gemessen, den Satz
  `blech-esx.json` gibt es noch nicht). `--cases`, `--shard`,
  `--join-shards`, `--results` und `--merge` wirken wie bei der Electribe 2; am eigenen Ordner lief davon bisher nur
  `--cases` (offen).
- Ohne `--merge` ersetzt ein Lauf nur die Einträge des Geräts, für das er Ergebnisse hat, und behält die des anderen
  (`joinResults`): Die Läufe des Workflows, ihr Zusammenführen mit `--results` eingeschlossen, behalten die Einträge der
  ESX-1, ein Lauf auf einem Ordner behält die der Electribe 2 (`test/verify-patches.test.mjs`). Ein Eintrag gehört der
  ESX-1, wenn die id seines Satzes auf `-esx` endet wie die Namen ihrer Dateien in `data/patches/`; einen Satz mit einer
  anderen id nimmt `verify-patches.mjs` für die ESX-1 nicht.
- Ein Eintrag ist `{ input, output, set: "blech-esx", checks, date }`. `input` und `output` sind die SHA-256 des ganzen
  Uploads, `.BFS`, `.BSS` und `.BDS` hintereinander, wie der [Dienst](esx-emulator.md#der-dienst) ihn nimmt, vor und nach
  dem Patch. Denn `check.py` startet die Kopie mit dem Bootloader und dem DSP-Programm aus dem Ordner; mit anderen wäre es
  ein anderer Lauf (hergeleitet). `hardware` gibt es nicht.
- Ohne Satz bekommt der Ordner einen Hinweis und keinen Eintrag. Hat der Lauf nichts geprüft, sagt er
  `nothing checked`, auch mit `--cases`, und `verified.json` bleibt, wie sie war (`test/verify-patches.test.mjs`). Ein
  mit `--esx-set` genannter Satz, den es nicht gibt, bricht den Lauf ab. Bis es den Satz gibt, steht keine Kopie der
  ESX-1 in der Liste.
- Der Workflow "Verify patches" prüft nur die Dateien der Electribe 2; Einträge der ESX-1 entstehen lokal.

## Speicherorte

Die `.BSS` bleibt immer `0x200000` Byte groß. Eigener Code und eigene Daten der Patches liegen in Läufen, die das OS nie
liest, ausführt oder schreibt, gemessen im Emulator mit `tools/esx/emu/ramwatch.py` auf allen Startwegen (auch mit einer
Karte und den Updates des Bootloaders) und in den Phasen eines Laufs (Spielen, Patternwechsel, Menüs, Speichern und Laden auf der Karte, MIDI-Dumps hinaus und hinein,
Sampling, WRITE), ohne und mit Gift ([Freier Platz für Patches](messungen/2026-12-06-esx-ram-frei.md)):

| RAM, Ende exklusiv | Datei | Was | Wofür |
|---|---|---|---|
| `0x0C080000` bis `0x0C0ED9F0` | `0x20` bis `0x6DA10` | Code und Daten des OS; im Betrieb schreibt das OS dort einzelne Byte, gemessen alle in `0x0C0E08EB` bis `0x0C0E0EB8` | Haken, geprüft vom Haken-Register; eine Änderung trifft kein Byte, das das OS schreibt |
| `0x0C0ED9F0` bis `0x0C1AA3B0` | `0x6DA10` bis `0x12A3D0` | RAM des OS: gelöscht beim Start, der Pool des Kernels | nichts, `applyPatches` lehnt jede Änderung ab |
| `0x0C1AA3B0` bis `0x0C27FFDC` | `0x12A3D0` bis `0x1FFFFC` | `FREE_RUNS`: Korgs übrige Bytes, vom Bootloader wie in der Datei geladen, vom OS nie angefasst | Code und RAM der Patches |
| `0x0C27FFDC` bis `0x0C280000` | `0x1FFFFC` bis `0x200000`, `0x0` bis `0x20` | Ausgleichswort und Kopf | nichts |
| `0x0C280000` bis `0x0C2CFFE0` | | `HIGH_RUNS`: SDRAM hinter dem Abbild, vom OS nie angefasst | Puffer der Patches (nicht in der Datei) |
| `0x0C2CFFE0` bis `0x0E000000` | | Puffer der Updates im Bootloader, Globalblock und RAM des OS | nichts |

Anders als bei der Electribe 2 sind die freien Läufe nicht `FF`: Das `expect` einer Änderung dort ist der Hash der Bytes
der eigenen `.BSS`, und was ein Patch dort nicht schreibt, bleibt Korgs Byte. Dass `firmware.py` die Grenzen von RAM und
Pool aus dem Code des eigenen OS liest wie `data/patch-ram-esx.mjs` sie nennt, prüft `test/patch-ram.test.mjs` mit
`ESX_FW_DIR`.

## RAM der Patches

`ram` und `shares` wie bei der Electribe 2 ([RAM der Patches](patcher.md#ram-der-patches)), geprüft von
`src/ramspans.mjs`. `writtenAreas` legt die Änderungen eines Patches der ESX-1 an ihre RAM-Adressen
(`Datei - 0x20 + 0x0C080000`). Die Daten der ESX-1 stehen in `data/patch-ram-esx.mjs`, je Eintrag mit `what` und
`evidence`: das Abbild, Code und Daten des OS, das RAM des OS im Abbild, das Ausgleichswort, das SDRAM als Fenster und
die Regionen, die `checkRamPlacement` in seiner Meldung nennt:

| RAM, Ende exklusiv | Region | Beleg |
|---|---|---|
| `0x0C000000` bis `0x0C02EEB4` | `bootloader-ram`: die Kopien des Bootloaders, die auch das OS ruft | [Start von Bootloader und OS](messungen/2026-11-29-esx-start.md#der-bootloader) |
| `0x0C080000` bis `0x0C0ED9F0` | `os-content`: Code und Daten des OS | [Das Abbild im RAM](messungen/2026-12-06-esx-ausgleichswort.md#das-abbild-im-ram) |
| `0x0C0ED9F0` bis `0x0C17A3AF` | `os-bss`: das RAM, das der erste Aufruf des OS löscht | ebenda |
| `0x0C17A3B0` bis `0x0C1AA3B0` | `kernel-pool`: der Speicherpool des Kernels, den das OS im Betrieb vergibt | ebenda |
| `0x0C27FFDC` bis `0x0C27FFE0` | `sum-word`: das Ausgleichswort | [Wortsumme und Ausgleichswort](messungen/2026-12-06-esx-ausgleichswort.md) |
| `0x0C27FFE0` bis `0x0C280000` | `os-head`: der Kopf der `.BSS` | [Start von Bootloader und OS](messungen/2026-11-29-esx-start.md#das-interne-nand-und-die-karte) |
| `0x0C2CFFE0` bis `0x0C2D0000` | `update-buffer`: der Kopf der Datei, die ein Update des Bootloaders von der Karte lädt | [Freier Platz für Patches](messungen/2026-12-06-esx-ram-frei.md#hinter-dem-abbild) |
| `0x0C2D0000` bis `0x0C2D0200` | `global-block`: der Sektor, den das OS bei jedem Start aus dem NAND lädt | [Start von Bootloader und OS](messungen/2026-11-29-esx-start.md#globalblock-und-midi-empfang) |
| `0x0C2D0200` bis `0x0E000000` | `os-sdram`: das übrige SDRAM, das das OS benutzt | [Freier Platz für Patches](messungen/2026-12-06-esx-ram-frei.md#hinter-dem-abbild) |

Ein `ram` eines Patches der ESX-1 muss ganz in einem freien Lauf liegen (`FREE_RUNS` oder `HIGH_RUNS`,
`freeRunsOf("esx")`, [Speicherorte](#speicherorte)); `checkRamPlacement` lehnt jedes andere ab und nennt die Region, die
es trifft (`test/patch-ram.test.mjs`). Builder schreiben die Einträge mit `tools/esx/patch/ramdecl.py`. Ein `shares` mit
dem Notschalter ist genau sein Wort ([Notschalter](#notschalter)); ein anderes lehnt `checkRam` ab.

## Notschalter

Wie bei der Electribe 2 ([Notschalter](patcher.md#notschalter)): Eine Taste beim Einschalten hält jeden eingehängten
Patch ab, das Gerät verhält sich wie die Firmware ohne Patches, nur für diesen Start. Die ESX-1 hat aber keine
EXIT-Taste, und ihr OS hält keine Taste vom Einschalten fest. Darum bringt das Patch-System den Merker selbst mit, als
Patch `kill-switch` (`tools/esx/patch/kill_switch.py`, `data/patches/kill-switch-esx.json`):

- **Auslösen:** STOP/CANCEL beim Einschalten halten, bis das Hauptbild erscheint (im Emulator vom NAND nach "All Init"
  0,74 s, von einem neuen NAND 2,24 s; am Gerät **offen**). Sie wählt keinen Startmodus, und gehalten und losgelassen tut sie im OS nichts; das gilt für
  67 der 69 Tasten, gemessen im Emulator ([Die Taste des Notschalters](messungen/2026-12-06-esx-notschalter.md)). Am
  Gerät ist das **offen**.
- **Wie:** Der Patch hakt am Wort der Tasteninitialisierung ein (Kette `start`, Stufe `key-init`, `0x0C0CB69C`,
  `after`). Sein Code ruft die Tasteninitialisierung, die die gehaltenen Tasten als Ruhezustand ablegt, und schreibt dann
  das Wort des Notschalters `0x0C1AA43C`: `0x4B534F4B` ("scharf"), wenn STOP/CANCEL nicht gehalten war, sonst 0. Gespeichert
  wird nichts.
- **Vertrag:** Jeder andere Patch der ESX-1, der einhakt, teilt das Wort mit `kill-switch` (`shares`, im Builder
  `kill_switch.kill_share`) und fragt es am Eingang jedes Hakens zuerst (`kill_switch.kill_test`): Nur wenn es scharf ist,
  läuft sein Code, sonst nur der Original-Code. `src/hooks.mjs` lehnt einen solchen Patch ohne diesen Eintrag ab
  (`KILL_SWITCH` in `data/hooks-esx.mjs`). Ohne den Notschalter in der Kopie hält das Wort Korgs Bytes, die nicht scharf
  sind (der Builder prüft es): Die Haken bleiben aus, ein Satz ohne den Notschalter läuft wie Korgs OS. Das Wort gilt ab
  der Stufe `key-init`; ein Haken, der früher läuft, sieht es nicht scharf und bleibt aus.
- **Prüfung:** Jede Kopie startet in `check.py` auch mit STOP/CANCEL gehalten (`kill_switch` in `check.CORE`, auch mit
  `--quick`), mit dem Notschalter in der Kopie muss sein Wort dann 0 sein; der Bericht nennt nur, was das Wort sagt, nie
  seinen Wert (ohne den Notschalter sind es Korgs Bytes). Seine Fälle (`kill_switch_cases.py`)
  prüfen dazu: ohne Taste scharf, Loslassen ändert nichts, der nächste Start ist wieder scharf
  ([Startphase und Prüfung vor dem Export](esx-emulator.md#startphase-und-prüfung-vor-dem-export)). Die Seite Patcher
  nennt die Prüfung "Notschalter (STOP/CANCEL beim Einschalten)" und die Fälle "Notschalter ohne Taste scharf",
  "Notschalter mit STOP/CANCEL ausgelöst", "STOP/CANCEL loslassen ändert nichts" und "Nächster Start wieder scharf"
  ([Die Seite Patcher](#die-seite-patcher)).
- **Grenzen:** wie bei der Electribe 2; dazu hilft er nicht gegen einen Patch, der vor der Stufe `key-init` etwas ändert
  (die [Startphase](glossary.md#startphase) prüft `check.py`).

## Die Seite Patcher

Gebaut in `site/app/patcher-esx.mjs`, die Logik ohne Seite in `src/patcher.mjs`, in der Form der Seite der Electribe 2
([Die Seite Patcher](patcher.md#die-seite-patcher)); hier steht, was anders ist. Die
drei Dateien kommen direkt von Korg oder vom Benutzer; ausgeliefert wird nie eine Firmware. Gepatcht und gespeichert wird nur das OS, die `.BSS`.

### Ablauf

- **Start:** Die Frage "Welche Electribe hast du?" hat unter den vier Karten der Electribe 2 eine fünfte, die ESX-1, in
  einer Zeile für sich und im Ton ihres Gehäuses. Sie führt auf den Weg der ESX-1 mit zwei Zielen: "BLECH-ESX" (ein
  Arbeitsname, [Offen](#offen)) und "Zurück zum Original". Zurück auf der Zielseite führt wieder zu den Karten. Eine
  Datei der ESX-1 auf dem Weg der Electribe 2 lehnt die Seite ab und sagt, dass die ESX-1 ihren eigenen Weg hat.
- **Schritt 1, die Dateien:** Vorgewählt ist "Original Firmware". "Weiter" nimmt Korgs Lizenz an und lädt in der App
  Korgs Zip `ESX_V102.zip` von Korgs Server (`korg_firmware` mit `esx`, `src-tauri/src/korg.rs`); die drei Dateien
  bekommt auch der Emulator, wenn er noch keine der ESX-1 hat (`keepEsx` in `site/app/emulator.mjs`). Im Browser lädt
  "Weiter" das Zip nur herunter, man zieht es dann ins Feld. Mit "Eigene Firmware" ist das Feld gleich da.
  Das Feld nimmt `.BFS`, `.BSS` und `.BDS` zusammen oder ein Zip mit ihnen, in jeder Reihenfolge, mit den Prüfungen
  der Seite Emulator: jede Datei an ihrem Kopf, das Modell der ESX-1, die Wortsumme von `.BFS` und `.BDS`, jede Art
  einmal; fehlt eine, nennt die Meldung sie. Korgs unverändertes OS 1.02 erkennt `classify` an der SHA-256 der `.BSS`
  (`68fab1b9...`, `ESX_SHA256`). Eine andere `.BSS` von OS 1.02 trägt entweder alle Patches des Satzes ("Schon
  gepatcht"), einige ("Teils gepatcht", das Wort der Electribe 2; beides wird nicht noch einmal gepatcht) oder keinen:
  Dann ist sie eine geänderte Datei und wird abgelehnt, mit der SHA-256, die Korgs Datei hat. Ohne Satz für die ESX-1
  ist jede andere `.BSS` eine geänderte. Eine `.BSS`, die nicht `0x200000` Byte hat, lehnt die Seite mit beiden Größen
  ab (`test/patcher.test.mjs`).
- **Schritt 2, der Patch:** "Neuste Version" ist der Satz `data/patches/blech-esx.json` (`ESX_SET_URL`, gelesen mit
  `loadBlechSet` wie `blech.json`). Den Satz gibt es noch nicht ([Offen](#offen)): Die Seite fragt einmal danach, zeigt
  die Karte "Neuste Version" dann nicht und sagt, dass es noch keinen Satz gibt. "Eigener Patch" nimmt einen
  `gelumpe-patch` in JSON mit dem Build `esx`, IPS oder bsdiff (`src/anypatch.mjs`, [Patch-Datei und
  bsdiff](#patch-datei-und-bsdiff)). Ein Patch in JSON bekommt das Ausgleichswort von `applyPatches`; ein IPS- oder
  bsdiff-Patch, nach dem die Wortsumme nicht 0 ist, wird vor der Prüfung abgelehnt (`patcher.any.sum`), es läuft
  nichts im Emulator. Die Liste unter dem Feld nennt die Patches der Datei.
- **Schritt 3, die Prüfung:** Die drei Stufen der Electribe 2 ([Prüfumfang](patcher.md#prüfumfang)):
  [Kurzprüfung](glossary.md#kurzpruefung) (Vorgabe), Voller Test und Kein Test (nur mit dem Häkchen). Die Prüfung läuft
  im Dienst der ESX-1 (`POST /check`, der Fortschritt über `GET /check/progress`,
  [Der Dienst](esx-emulator.md#der-dienst)), nie in dem der Electribe 2. Der Dienst bekommt zwei Uploads hintereinander,
  beide in der Form von `POST /firmware` (`.BFS`, `.BSS`, `.BDS`, `esxUpload` in `src/firmware.mjs`): die eigenen
  Dateien und dieselben mit der Kopie als `.BSS`. `allow` und `allowCode` sind Spans der `.BSS` als Offsets der Datei,
  wie `--allow` und `--allow-code` von `check.py` ([Patch-Datei und bsdiff](#patch-datei-und-bsdiff)); `allow` ist leer,
  weil eine `.BSS` keine Felder hat, `allowCode` sind die `startPhase`-Einträge der Patches; ein IPS- oder bsdiff-Patch
  geht mit `foreign` und ohne sie, wie bei der Electribe 2. Mit der Kurzprüfung fragt die Seite den Dienst nach
  `check.py --quick`, mit dem Dienst aus dem Quelltext (15 Arbeitsprozesse) auf einem Ryzen 7 3800X mit dem
  Notschalter in der Kopie 12 s, der volle Test 15 s ([Tempo der Prüfungen](esx-emulator.md#tempo-der-prüfungen)); im
  Sidecar der App ist das **offen** (dort lief die Prüfung noch nicht, ohne PyInstaller nicht gebaut); steht das Paar
  der zwei Uploads in `data/patches/verified.json`, entfällt der Lauf (`verifiedReport`). Eine Kopie,
  die bestanden hat, prüft die Seite wie die der Electribe 2 nicht noch einmal
  (`allowed` in `src/patcher.mjs`): Den vollen Test gibt es erst wieder, wenn die Dateien oder der Patch neu gewählt
  sind.
- **Schritt 4, Speichern:** Die Datei heißt `SYSTEM.BSS` (`ESX_SYSTEM`) und hat `0x200000` Byte. Sie gehört in den
  Hauptordner der [SmartMedia](glossary.md#smartmedia)-Karte, als einzige `.BSS` dort. In der App der Speichern-Dialog,
  im Browser der Speichern-Dialog, wo es ihn gibt, sonst der Download. Eine Suche nach der Karte wie bei der Electribe 2
  hat die Seite nicht: Eine Karte der ESX-1 hat keinen Ordner, an dem sie zu erkennen wäre wie `KORG/` auf der SD-Karte
  der Electribe 2 (das OS schreibt `USER.ESX` in den Hauptordner, gemessen im Emulator,
  [SmartMedia-Karte](esx-emulator.md#smartmedia-karte)); wer sie in einen Kartenleser steckt, wählt den Ort im Dialog.

### Das OS auf die ESX-1

Nach dem Speichern sagt die Anleitung den Weg über ND VerUp, das Update des internen NAND vom Bootloader aus:

1. Die Karte sichern.
2. Die gespeicherte `SYSTEM.BSS` in den Hauptordner der Karte kopieren, in keinen Unterordner; dort liegt keine andere
   `.BSS`. Den Namen `SYSTEM.BSS` lassen.
3. Die Karte in die ESX-1 stecken, PATTERN und STEP EDIT halten und einschalten.
4. Das Display zeigt "ND VerUp" mit 1/3, 2/3 und 3/3, dann im Wechsel "Complete UpDate" und "Turn OFF Please". Erst
   dann aus- und wieder einschalten.

Die Texte des Displays und die Fehler sind im Emulator gemessen
([ND VerUp](messungen/2026-12-06-esx-ausgleichswort.md#nd-verup-nimmt-eine-kopie-die-im-letzten-wort-ausgeglichen-ist),
[Tasten und Startmodi](messungen/2026-11-29-esx-start.md#tasten-und-startmodi)): Mit Korgs Datei als einziger `.BSS`
schreibt ND VerUp das NAND (4224 Programmier- und Löschbefehle), unter dem Namen `SYSTEM.BSS` wie unter `FOO.BSS`. Mit
einer zweiten Kopie von Korgs Datei oder ohne `.BSS` auf der Karte steht "FileLdEr IPLMod" da und es schreibt nichts,
ohne Karte "SMInitEr IPLMod"; das nennt die Anleitung. Eine zweite `.BSS` von 4 KiB stört nicht, auch nicht das
`._SYSTEM.BSS`, das macOS neben eine Datei legt; andere Größen sind nicht gemessen, darum bleibt die Anleitung bei
"keine andere `.BSS`" und beim Namen `SYSTEM.BSS`, den die Seite speichert. Weil ND VerUp im Bootloader liegt, geht es
auch, wenn das OS im NAND nicht startet (hergeleitet). Am Gerät ist der Weg **offen**.

Trägt die Kopie den Notschalter, nennt die Anleitung zuletzt STOP/CANCEL beim Einschalten ([Notschalter](#notschalter)).
Die Seite sieht das an den Bytes der Kopie, wie `check.py` auch: Sie sucht dort die Bytes von
`data/patches/kill-switch-esx.json` (`patchesPresent`), gleich welche Patch-Datei sie geschrieben hat, auch eine IPS-
oder bsdiff-Datei.

### Probe im Emulator

"Ich hab Angst, dass mein Gerät kaputt geht" probt das Update im Emulator der ESX-1
(`rehearseEsxUpdate` in `site/app/emulator.mjs`): Die Seite hält die ESX-1 an (`POST /stop`), lädt die eigenen
Dateien (`POST /firmware`) und legt die Kopie als `SYSTEM.BSS` auf ihre Karte (`POST /sd/system`), dann zeigt sie
den Emulator mit dem Hinweis. Die ESX-1 bleibt aus: Auf der Zeichnung PATTERN und STEP EDIT anklicken, sie bleiben für
den nächsten Start gedrückt, und Ein/Aus schickt sie mit `POST /start` (`held`, die Tasten als Zeile und Spalte)
mit; dann zeigt das Display ND VerUp wie oben. Für "Zurück zum Original" gibt es die Probe nicht.

### Zurück zum Original

Das Ziel nimmt Korgs `.BSS` von OS 1.02, an der SHA-256 erkannt, und speichert sie unverändert als `SYSTEM.BSS`; ohne
Patch und Prüfung, wie der Weg der Electribe 2 ([Zurück zu Korgs Original](original-zurueck.md#esx-1)). Eine geänderte
`.BSS` lehnt es ab. Der Weg auf die ESX-1 ist derselbe ND VerUp.

### Namen der Prüfungen

Die Seite nennt die Prüfungen der ESX-1 mit eigenen Namen (`checkName(id, "esx")`), wo sie andere sind als die der
Electribe 2: `header` "Kopf und Wortsumme der .BSS", `boot:normal` "Start bis zur Hauptschleife",
`boot:normal_blank` "Start mit neuem NAND", `kill_switch` "Notschalter (STOP/CANCEL beim Einschalten)",
`dsp:start_reaches_the_dsp` und die Fälle `killswitch:*` des Notschalters ([Notschalter](#notschalter)). Die übrigen
(`start_mode:*`, `start_phase`, `start_phase_exceptions`, `dsp_boot_once`, `dsp:transfers_are_well_formed`, `quick`
und `verified` aus `data/patches/verified.json`) heißen wie bei der Electribe 2. `partial` nennt keine der beiden
Seiten: Sie fragen den Dienst nie nach einzelnen Modulen von Fällen (`--cases`), also kommt es dort nicht vor.

### Tests

`test/patcher.test.mjs` (Erkennung, Ziele, Ablauf, Namen, `verifiedReport` mit erfundenen Dateien),
`test/e2e/patcher-esx.e2e.mjs` gegen die nachgestellten Dienste (`test/e2e/support/fake-emu.mjs`): die Karte, Zurück
links in der Leiste, die drei Dateien, ein eigener Patch mit der Wortsumme 0 (die Pfeiltasten wählen ohne Satz nur ihn),
die zwei Uploads mit `allowCode` und dem Fortschritt, die drei Stufen, eine Prüfung, die nicht besteht, ein Satz mit
"Neuste Version" und eine `.BSS`, die ihn ganz oder teils trägt, eine Kopie aus `verified.json`, ein IPS-Patch, der die
Wortsumme hält (`foreign`), und einer, der sie bricht, `SYSTEM.BSS`, die Anleitung mit STOP/CANCEL, die Probe mit den
gehaltenen Tasten und mit einer anderen `.BSS` auf der Karte des Emulators, ein Satz, der spät antwortet und doch nur
einmal geholt wird, und der Weg zurück. Ohne Satz bekommt die Seite dort für `blech-esx.json` immer ein 404, was auch
im Repository liegt. Die Dateien dort sind erfunden (`test/helpers.mjs`); die Seite hält sie für Korgs, wie die Tests
der Electribe 2 `STOCK_SHA256` tauschen. In der App starten beide Dienste ([Installation](esx-emulator.md#installation));
im Browser braucht der Patcher der ESX-1 ihren Link (`esx=`).

## Offen

- Der freie Platz auf den Wegen, die nicht liefen: Ausschalten, Resampling, Sampling mit einem echten Signal, SHIFT mit
  einem DSP-Programm von der Karte, USRVerUp mit einer `.BUS`, SysVerUp mit einer anderen Version, Samples von der Karte;
  welche Byte das OS in seinem Code und seinen Daten sonst schreibt
  ([Offen](messungen/2026-12-06-esx-ram-frei.md#offen)).
- Der Notschalter am Gerät: ob STOP/CANCEL dort dieselbe Taste der Matrix ist, wie lange sie gehalten werden muss
  ([Offen](messungen/2026-12-06-esx-notschalter.md#offen)).
- Der Weg über ND VerUp am Gerät, mit einer `SYSTEM.BSS` von der Seite.
- Der Name der eigenen Firmware für die ESX-1. Bis dahin gibt es keinen Patch-Satz, `BLECH-ESX` ist nur ein
  Arbeitsname (auch auf der Seite, die darum nur einen eigenen Patch anbietet), und die Werkzeuge bauen keine
  [Release-Dateien](#release-dateien) und schreiben keine [geprüfte Kopie](#geprüfte-kopien); sie sagen es.
- Am Gerät ist nichts davon geprüft.
