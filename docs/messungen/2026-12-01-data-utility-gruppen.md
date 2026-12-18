# DATA UTILITY: Gruppen und Korgs Rückwege

Stand 01.12.2026, BLECHTRIBE 1.5 auf Korgs 2.02 für Sampler und Synth sowie Hacktribe 2.02.

Markierungen: **im Emulator gemessen** (ausgeführte Firmware mit eigener leerer FAT32-Testkarte), **hergeleitet**
(ARM-Code und erzeugte Speicherbelegung gelesen), **offen** (nicht am Gerät geprüft). Es gab keinen Gerätezugriff.
Die folgenden Basismessungen stammen vom Stand vor dem Einbau der Gruppen. Sie legen fest, welches native Verhalten
[DATA UTILITY](../glossary.md#data-utility) beibehält.

## Funktionsliste und eigene Seiten

**Im Emulator gemessen:** rot und Hacktribe haben 14 Korg-Funktionen, danach vier BLECH-Seiten; die flache Liste zählt
bis 18. Blau hat weiterhin elf Korg-Funktionen und danach sechs BLECH-Seiten; die Liste zählt bis 17. Alle drei Listen
laufen mit EDIT wieder zum Ausgangspunkt zurück, ohne Firmware-Assertion.

| Gruppe | Rot und Hacktribe | Blau |
|---|---|---|
| PATTERN | Korg-Zustände 0 bis 4, SET INIT PATTERN | gleich |
| AUDIO | Korg-Zustände 5 bis 7 | gleich |
| SAMPLE | Zustände 8 bis 10: IMPORT SAMPLE, EXPORT SAMPLE, EXPORT ALL SAMPLE | BLECH-Seiten IMPORT SAMPLE und SAMPLE EDIT |
| BLECH | EXPORT ALL CUSTOM, EXPORT ALL PLUGINS, EXPORT ALL EFFECTS | gleich |
| SYSTEM | Zustände 11 bis 13: CARD FORMAT, FACTORY RESET, SOFTWARE UPDATE | Zustände 8 bis 10, gleiche Funktionen |

**Hergeleitet:** `menu_du_mask` in `tools/patch/script_menu.s` verwendet die Arten 42, 3, 43, 40, 68 und 69.
Die ersten drei Exporte gibt es auf allen Builds, auch EXPORT ALL EFFECTS auf blau. SET INIT PATTERN ist nur vorhanden,
wenn der Satz `init-pattern` enthält. IMPORT SAMPLE und SAMPLE EDIT auf blau kommen von der Laufzeit `user-samples`
und sind keine neuen Zustände in Korgs Funktionsliste. Der Displaytitel der Anpassung lautet gekürzt EXPORT ALL CUSTOM.

## Vollständige oder eingeschränkte Liste

**Im Emulator gemessen:** ohne Karte ist das BLECH-Menü auf allen drei Builds aktiv (`M_ON = 1`). Korg öffnet dennoch
die eingeschränkte DATA-UTILITY-Liste auf IMPORT PATTERN, mit Zähler 1/3 und Objektbyte `+0x25 = 0`. Die drei Funktionen
sind IMPORT PATTERN, INITIALIZE PATTERN und FACTORY RESET. Diese Liste bleibt flach, ohne Gruppen.

**Hergeleitet:** der Konstruktor der Funktionsliste liest das Objekt des Modus-Getters, prüft dessen Wort `+0x308`
und schreibt den booleschen Wert in sein Byte `+0x25`. Das Byte `+0x25` der Ringseite DATA UTILITY hat eine andere
Bedeutung: es ist die Bestätigung für `Stop Sequencer. OK?`, kein Merkmal der vollständigen Funktionsliste.

| Stelle | Rot und Hacktribe | Blau |
|---|---|---|
| Konstruktor der Funktionsliste | `0xC0062DA0` | `0xC00593F8` |
| Store des Vollmodus in Listenbyte `+0x25` | `0xC0062DB0` | `0xC0059408` |
| Modus-Getter | `0xC00626F0` | `0xC0058E68` |
| Zeiger auf das Modusobjekt | `0xC0345EC0` | `0xC0345BD4` |
| Konstruktor des Modusobjekts | `0xC00822E4` | `0xC0072B6C` |
| Getter des Startobjekts | `0xC001CF0C` | `0xC0018834` |

Der Modusobjekt-Konstruktor übernimmt den Wert aus Byte `+0x19` des Startobjekts (**hergeleitet**).

## MENU und sichere Haken

**Hergeleitet:** MENU auf Bildschirm 14 prüft zuerst den Transportzustand. Beim laufenden Sequencer fragt es
`Stop Sequencer. OK?` und fordert Bildschirm 15 erst nach der Bestätigung an. Die beiden Haken sitzen deshalb an den
abschließenden Anforderungen für Bildschirm 15. Die native Abfrage bleibt davor erhalten.

| Zweck | Rot und Hacktribe | Blau |
|---|---|---|
| Bildschirm 14, MENU-Slot | `0xC00624D0` | `0xC0058C78` |
| Anforderung nach Transportbestätigung | `0xC00624F4` | `0xC0058C9C` |
| Anforderung bei gestopptem Transport | `0xC0062518` | `0xC0058CC0` |
| Bildschirm 15, EXIT-Slot | `0xC0061F2C` | `0xC0058788` |
| Bildschirm 15, Destruktor | `0xC0062528` | `0xC0058CD0` |
| Zuletzt gespeicherte Korg-Funktion (`DU_LAST_AT`) | `0xC0691228` | `0xC056B508` |
| Vtable der Funktionsliste | `0xC00E31F8` | `0xC00C99A8` |
| Vtable der Ringseite DATA UTILITY | `0xC00E3240` | `0xC00C99F0` |
| Bildschirm 15, EDIT links / rechts | `0xC00623C0` / `0xC0062448` | `0xC0058B78` / `0xC0058BF8` |
| Prüfung, ob EDIT die Liste bewegen darf | `0xC00623A8` | `0xC0058B60` |
| Neuzeichnen der nativen Funktionsseite | `0xC0061988` | `0xC0058308` |

**Hergeleitet und im Emulator an der Ausgangsfirmware gemessen:** das Stoppen nach bestätigtem MENU steckt im
Konstruktor der Funktionsliste. Er ruft auf rot/Hacktribe `0xC0030D28` (Transportobjekt) und danach `0xC0082FE8`
(Transport stoppen) auf; die blauen Stellen sind `0xC002DBC8` und `0xC00733A0`. Ein direkter Wechsel zur Gruppenliste
würde diesen Konstruktor überspringen. `dug_prepare` führt deshalb dieselben nativen Aufrufe nach der vorhandenen
Bestätigung und nach den Aktivierungs- und Vollmodusprüfungen aus. Der gestoppte Transport bleibt gestoppt; beim
Abbrechen der Bestätigung läuft er weiter. Ein dafür vorbereiteter Fall prüft beide Wege. Das ersetzt keine Prüfung
des Sequencers am Gerät.

Die drei neuen Hook-Stellen und ihre Fortsetzungen sind in `data/synth-map/script-runtime.json` abgebildet.
Die Originaldateien wurden gegen die dort erwarteten Befehle geprüft (**hergeleitet und automatisiert geprüft**).

## Unterseiten, Fenster und EXIT

**Im Emulator gemessen, rote Firmware:** jede Korg-Funktion wurde auf einem frischen Emulator geöffnet und ein EXIT
beobachtet. Die Versuche sind begrenzt; daraus folgt kein Nachweis, dass lange Exportaufträge vollständig beendet sind.

| Funktion | ENTER | EXIT |
|---|---|---|
| EXPORT PATTERN | Abschlusszustand 28, OK | zurück zu Zustand 0 |
| EXPORT ALL PATTERN | nativer Dialog, Auftrag noch ausstehend | im begrenzten Lauf noch ausstehend |
| IMPORT PATTERN | Zustand 14, SELECT SOURCE | Zustand 2 |
| IMPORT ALL PATTERN | Unterbildschirm 43 | Bildschirm 15, Zustand 3 |
| INITIALIZE PATTERN | Zustand 20 | Zustand 4 |
| EXPORT AUDIO | Zustand 17, SELECT TYPE | Ringseite 14 |
| EXPORT P.SET AUDIO | Zustand 21, SELECT START | Zustand 6 |
| EXPORT CHAIN AUDIO | Zustand 26, SELECT TYPE | Zustand 7 |
| IMPORT SAMPLE | Unterbildschirm 39 | Bildschirm 15, Zustand 8 |
| EXPORT SAMPLE | ohne geeignetes Testsample kein Einstieg in den Export | Ringseite 14 |
| EXPORT ALL SAMPLE | Zustand 39 | Zustand 10 |
| CARD FORMAT | Zustand 18 | Zustand 11 |
| FACTORY RESET | Zustand 19 | Zustand 12 |
| SOFTWARE UPDATE | natives Fragefenster | Fenster geschlossen, Zustand 13 |

Korgs EXIT führt somit nicht immer direkt zur eigenen Funktion zurück. Verschachtelte Audio-Optionen gehen erst einen
Unterzustand zurück; EXPORT AUDIO verlässt mit EXIT aus SELECT TYPE die Funktionsliste. Auch der Destruktor normalisiert
nicht jeden Unterzustand vollständig (**hergeleitet**). Der Zähler benötigt eine eigene Zuordnung vom Unterzustand zu
seiner Funktion; die Navigation verändert diese nativen Rückwege nicht.

**Hergeleitet:** zu Bildschirm 15 gehören auf rot die direkten Unterbildschirme 17 (IMPORT PATTERN), 30 (SOFTWARE UPDATE),
39 (IMPORT SAMPLE) und 43 (IMPORT ALL PATTERN); auf blau 17, 29 und 35. Dateiauswahl und Fenster brauchen den Gruppenkontext,
solange sie zurück zur Funktion führen. Ein nativer Rückweg zur Ringseite oder zum Hauptbildschirm beendet ihn.
IMPORT SAMPLE auf rot kann nach erfolgreichem Import in SAMPLE EDIT wechseln; dort ist DATA UTILITY ebenfalls verlassen.
Der eigentliche Update-Unterbildschirm kann mit EXIT zur Ringseite zurückkehren; der begrenzte Fensterfall oben ist
kein Nachweis für jeden Updatezustand.

Die ersten Hacktribe- und Blau-Durchgänge öffneten alle nativen Funktionen nacheinander. Ein noch offenes Fenster von
EXPORT ALL PATTERN beeinflusste spätere Schritte. Diese Schritte sind Diagnose, kein Nachweis für jede Unterseite.

## Shortcuts und Grenzen der Basismessung

- **Im Emulator gemessen:** SHIFT + EDIT rechts aus GLOBAL PARAMETERS (Bildschirm 9) änderte auf allen drei Builds
  die Global-Seite auf 1 und blieb auf Bildschirm 9. Daraus folgt kein allgemeiner Shortcut-Einstieg in Bildschirm 15.
- **Im Emulator gemessen:** LPF + HPF hängt vom Kartenzustand ab. Ohne Karte öffnet der rote Build nach sechs
  Sekunden Bildschirm 15 auf Zustand 2 (IMPORT PATTERN), Zähler 1/3, Listenbyte `+0x25 = 0`, Startmodus 8,
  Modusobjekt `+0x308 = 0`; das BLECH-Menü ist aus (`M_ON = 0xFFFFFFFF`). Es gab keine Firmware-Assertion.
  Mit Karte öffnen sowohl Ausgangsfirmware als auch Gruppen-Build nativ SOFTWARE UPDATE (Zustand 13, Zähler 14/14)
  bei ausgeschaltetem BLECH-Menü. Die Dreierliste erscheint bei diesem Startweg ohne Karte; der Kartenzustand
  erklärt die früher unterschiedliche Beobachtung, nicht ein zu kurzer Lauf oder ein Modellfehler.
  Ein normaler Start ohne Karte unterscheidet sich davon: dort ist `M_ON = 1`, die Liste bleibt dennoch eingeschränkt.
- **Offen:** alle Gerätebedienungen, lange native Exporte, alle Abschlusszustände mit gefüllter Karte und der
  LPF-+HPF-Rückweg am Gerät. Schritte und Erwartungen stehen in [Gerätetest](../geraetetests/data-utility-gruppen.md).

## Speicher

**Hergeleitet aus erzeugter Belegung vor den Gruppen:** der rote und der Hacktribe-Code endeten bei `0xC016B4BC`,
der blaue bei `0xC0168A70`. Bis zur Sprachreserve `0xC016C000` blieben 2884 bzw. 13712 Byte. Eine ältere Schätzung
von etwa 80 KiB freiem Codebereich gilt damit nicht.

`0xC018D1FC` gehört bereits zum Datendatei-Arbeitsbereich. Der gemeinsame freie RAM-Bereich begann bei
`DECLICK_END = 0xC018F5F0`, nicht dort. Die Gruppen belegen ab dieser Adresse 32 Byte für aktiven Kontext,
letzten Eintrag, fünf Gruppencursor und die verfügbaren Einträge; der restliche Reservebereich bleibt bis
`0xC018FF00` frei. Die Belegung ist in `tools/patch/script_hooks.py` deklariert und durch
`test/patch-ram.test.mjs` getrennt von den Sample-Edit-Bereichen geprüft.

## Quellen im Repository

- `tools/patch/script_du_groups.s`: Gruppen und Rückwege
- `tools/patch/script_menu.s`: native Menüeinbindung und eigene DATA-UTILITY-Seiten
- `tools/patch/script_hooks.py`: Hook-Stellen und Speicherbelegung
- `data/synth-map/script-runtime.json`: blaue Adressen
- `test/data-util-groups.test.mjs`: Originalbefehle und Abbildungen
- `tools/emu/du_groups_cases.py`: begrenzte Gruppen- und Rückwegfälle
- [Menü-Anordnung](2026-10-29-menue-anordnung.md) und [Fensterzähler](2026-11-23-data-utility-zaehler.md)

## Blauer IMPORT-PATTERN-Dateibrowser

**Hergeleitet und im Emulator gemessen:** der native Dateibrowser von IMPORT PATTERN auf Bildschirm 17 baut seinen
Zähler auf Blau mit Index 1 statt 2 auf. Die Stelle ist `0xC005E0D8`, vor dem Aufruf des Zähler-Konstruktors
`0xC007A110` bei `0xC005E0E0`. Rot verwendet am entsprechenden Ort `0xC0067F08` bereits Index 2.
Das Wort im blauen Runtime-Profil setzt den Index auf 2. Der Browser zählt damit IMPORT PATTERN als dritten
PATTERN-Eintrag, auch in der Gruppe. Dateiauswahl und Rückweg bleiben nativ.

Die SAMPLE-EDIT-Unterseiten benötigen geladene User-Samples. Der Emulatorfall verwendet dafür den vorhandenen
synthetischen PCM-Flash aus den User-Sample-Prüfungen. Ein leerer Flash ohne PCM-Bank liefert keine geladenen
User-Samples; die Seite bleibt dann nativ auf ihrer Meldung ohne Sample.
