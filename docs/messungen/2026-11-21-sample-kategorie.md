# Sample-Kategorie in SAMPLE EDIT

21.11.2026, Firmware 2.02 rot (Korg) und [Hacktribe](../glossary.md#hacktribe), jeweils mit dem BLECH-Satz, **gemessen im [Emulator](../glossary.md#emulator)** und **offline** aus
dem Code gelesen. Am Gerät nicht gemessen, der Gerätetest steht in [blech-datei.md](../geraetetests/blech-datei.md) Schritt 24.
Code: `tools/patch/script_sample_edit.s`, Fälle: `tools/emu/sample_category_cases.py`.

Markierungen: **gemessen** (Emulator), **offline** (Disassembly gelesen), **hergeleitet**.

## Was gebaut ist

SAMPLE EDIT hat eine Seite mehr: CATEGORY als Seite 3 von 11, hinter RENAME. Das Rad stellt die Kategorie des Samples, das
SAMPLE EDIT gerade bearbeitet, auf eine der 18 Kategorien der Firmware, mit den Texten der Firmware. WRITE auf der Seite
speichert das Sample wie auf Korgs eigenen Seiten auf der Karte, samt Kategorie; ohne WRITE bleibt sie nur im RAM. Die Seite ist eine Ebene des BLECH-Menüs (Ebene 9), die sich wie eine
Seite von SAMPLE EDIT zeigt; Korgs Seiten bleiben, wie sie sind. Mit EXIT beim Einschalten hat SAMPLE EDIT Korgs 10 Seiten.
Die blaue Electribe hat kein SAMPLE EDIT und bekommt nichts.

## Belegtabelle

| Aussage | Status | Beleg |
|---|---|---|
| SAMPLE EDIT ist Bildschirm 37 (Auswahl) und 38 (Seiten). Die Seite steht in `0xC0691278` (0 SELECT SAMPLE, 1 RENAME, 2 START POINT bis 9), das Byte `0xC0691280` lässt Bildschirm 38 auf dieser Seite wieder aufgehen wie nach RENAME | offline + gemessen | Konstruktor von Bildschirm 38, `case_page` |
| EDIT links und rechts auf den Seiten sind die Funktionen `0xC0069BB8` und `0xC0069C88` (Fächer 4 und 5 der Seitentabelle), beide beginnen mit `push {r4, r5, r6, lr}`; dort sitzen die zwei Haken | offline | Klassentabelle von Bildschirm 38 |
| Der Zähler rechts oben kommt aus `0xC008A83C` / `0xC008A8A8` (r1 Index, r2 Anzahl); der Haken macht aus 10 Seiten 11 und zählt ab CATEGORY eins weiter | offline + gemessen | `case_page`: 1/11, 2/11, 3/11 CATEGORY, 4/11 START POINT bis 11/11, Umlauf auf 1/11 |
| Beim Zurückspringen aus CATEGORY setzt der Konstruktor den Zähler, solange der Manager noch Bildschirm 45 (BLECH-Menü) meldet; ohne Sonderfall stand dann "/10" | gemessen | `case_page` (Schritt zurück auf RENAME), Haken `menu_counter_se` |
| EXIT auf jeder Seite geht wie bei Korg auf Bildschirm 37, ein neuer Eintritt beginnt bei 1/11 | gemessen | `case_page` (`exit`, `again`) |
| Kategorie steht im Namenseintrag `0xC047B08C + Slot * 32 + 0x10` (0 bis 17), das Byte danach bleibt 0 | offline + gemessen | `case_wheel`: Rad läuft durch die Firmware-Texte, hält bei 0 und 17, Byte `+0x11` bleibt 0 |
| Die Texte der 18 Kategorien liegen auf rot und Hacktribe an denselben Adressen; 17 heißt rot "[User]", Hacktribe "[Wave]" | offline + gemessen | Texttabelle von `0xC007881C`, `case_wheel` |
| EXPORT ALL SAMPLE schreibt die Kategorie nach `esli[18:20]` der `e2sSample.all` | gemessen | `case_export`: auf 7 gestellt, 7 geschrieben |
| WRITE auf CATEGORY gibt Korgs Kommando `0x25` aus wie ONE SHOT; der Kartenschreiber nimmt den Datensatz aus Korgs Export-Beschreibung (`0xC004EBD4`), die die Kategorie aus der Namenstabelle liest: der neue Datensatz in `e2sSample.all` trägt sie, nach dem Neustart ist sie da, ein weiteres WRITE desselben Samples geht durch (Status 0) und behält sie | gemessen | `native_sample_persistence_cases.py` `category_case` (Fall `swap:native_sample_category_write`), rot und Hacktribe |
| Vorher speicherte WRITE auf CATEGORY nur die BLECH-Einstellungen: kein `0x25`, kein "Working", die Karte blieb bytegleich, nach dem Neustart war die alte Kategorie zurück | gemessen | derselbe Fall gegen den Stand davor: Status leer, Karte unverändert |
| SAMPLE EDIT lässt nur Plätze mit Sample zu (Test der Firmware `0xC007DEAC`, Schleife bei `0xC007DFA8`); ohne ein einziges Sample geht SAMPLE EDIT nicht auf | offline + gemessen | `case_no_sample`: Bildschirm bleibt 37 |
| CATEGORY nimmt denselben Test, dazu die Sperre für Oszillator-Plätze (Wave-Nummer bis 49): dort zeigt die Seite "---" und das Rad ändert nichts | gemessen | `case_no_sample` (roher Platz 0 zeigt "---", Wert unverändert) |
| Ein Werks-Platz mit eigenem Sample von der Karte ist bearbeitbar (rot Platz 101); Hacktribe lehnt Platz 100 ab, dort ist ein Oszillator | gemessen | `case_factory_slot` |
| Ein Sample mit Slice-Schritten (mono, eigenes Sample, Schrittzahl ungleich 0) springt in der Firmware von RENAME gleich auf LOOP START (Seite 5); CATEGORY folgt dem: EDIT rechts von CATEGORY geht auf LOOP START, EDIT links von LOOP START auf CATEGORY | offline + gemessen | Test `0xC007DE74` → `0xC004FF44`, `case_sliced` |
| Im Emulator haben die Werks-Samples im Flash leere META-Einträge; die Fälle nehmen deshalb Samples von der Karte | gemessen | `sample_category_cases.py` (Karte aus `tools/emu/sampleset.py`) |
| Ohne BLECH-Satz (Schalter `mc.KILL`) hat SAMPLE EDIT 10 Seiten und keinen Haken | gemessen | `case_without` |
| Code liegt im Bereich der Laufzeit (MORE3), RAM braucht die Seite keinen neuen: Ebene 9 nutzt die Felder des BLECH-Menüs | offline | `tools/patch/script_hooks.py`, `script_menu.s` |

Alle Fälle grün auf beiden Builds: `PYTHONPATH=tools/patch tools/emu/.venv/bin/python tools/emu/sample_category_cases.py --vsb <BLECH-VSB>`.

## Offen

- Am Gerät (VSB ea785ac1, ohne diesen Fix) gab nach Kategorie + WRITE ein späteres WRITE von ONE SHOT auf Platz 501 die
  Meldung "Card Error" (Code 4), andere Samples schrieben normal. Im Emulator mit derselben Firmware (develop 116cf6cf,
  rot und Hacktribe) nicht nachgestellt, jedes WRITE gab Status 0 und änderte die Karte. **gemessen** für: Kategorie
  geschrieben oder nur gedreht und offen, mit und ohne Neustart dazwischen, Swap MODE 0 und 1 (cap 4096), Datei mit Lücken
  (500, 503, 507, 520 bis 700). Ein Platz, den der DSP nicht hält, lässt sich in SAMPLE EDIT gar nicht wählen.
  Status 4 kommt in `persist_save` (`tools/patch/native_sample_persistence.py`) nur aus: `persist_enter` (Sperre belegt,
  falscher Task, Transport), `resident` (Platz nicht im DSP), `catalogue_begin_import` (Swap-Übertragung läuft, `TSTATE`
  nicht 0, Datei-Besitzer belegt, `MODE` über 2) und `store_snapshot` (Schreiben auf die Karte schlägt fehl). Welcher davon
  am Gerät griff, ist offen. Werks-Plätze aus der Datei (Platz 331, Hacktribe) geben immer Status 4, das erklärt den
  Gerätefall auf 501 aber nicht.

- Am Gerät nicht gemessen. Gerätetest: [blech-datei.md](../geraetetests/blech-datei.md) Schritt 24.
- Kategorie-Sprung am OSC-Rad (SHIFT + OSC) gruppiert nur zusammenhängende Folgen gleicher Kategorie: ein umgestelltes Sample
  bildet eine eigene Folge, es springt nicht zu den anderen Kicks. **hergeleitet** aus der Schleife bei `0xC0040E0C`.
- Ob die Kategorie ohne EXPORT ALL SAMPLE beim Ausschalten verloren geht: **hergeleitet** aus der
  [Import-Messung](2026-11-16-import-werks-slots.md) (der Namenseintrag ist RAM), im Emulator nicht mit Neustart geprüft.

## Sample 500, Pads, "saved" und ORIG (PR #830)

Am roten Gerät (develop 116cf6cf): WRITE auf Sample 500 gab "Card Error", CATEGORY und die anderen neuen Seiten
ließen die Pads dunkel, "saved" blieb stehen, und ORIG fehlte. Gemessen im Emulator auf Hacktribe (BLECH-Satz von diesem Zweig):

| Befund | Status | Beleg |
|---|---|---|
| Sample 500 (Index 499) ist nach der Freischaltung des Ostereis in SAMPLE EDIT wählbar. WRITE dort läuft in `persist_enter`, das jeden Platz unter 500 (Index) ablehnt: Status 4, "Card Error", die Karte bleibt gleich | gemessen | Haken auf `persist_enter`, `persist_enter_bad`, `persist_save_bad`: Status `[4]`, Karte unverändert |
| Fix: der Test der Firmware `0xC007DEAC` (ob ein Platz ein Sample hat) sagt für 499 "leer", solange dort das Sample des Ostereis liegt (dieselbe Prüfung wie `egg_export`). Das Rad von SELECT SAMPLE springt über 500 weg, die Seiten zeigen es nicht. Ein auf 500 importiertes eigenes Sample bleibt wählbar | gemessen | `egg_cases.py` `library_cases` (Fall `menu:egg_sample_sample_edit_skips_it`): Test 499 = 0, 500 = 1, Rad bleibt auf 500 |
| Sicherheitsnetz: WRITE auf Index 499 macht, was Korgs WRITE macht, ohne die Karte: die Änderung bleibt im RAM, Status 0, kein Kartenfehler | gemessen | `test_native_sample_persistence.py` `test_write_on_the_egg_slot_keeps_the_edit_without_card` |
| Korgs SAMPLE EDIT (Bildschirm 38) setzt im Konstruktor den Pad-Modus 13 (alle Pads an) und merkt sich den alten in `0xC0691288`, der Destruktor setzt ihn zurück. Das BLECH-Menü (Bildschirm 45) tat das nicht: nur Pad 1 an, Modus 3 | gemessen | Pad-LEDs und `[0xC0044C00()+0x308]` je Seite |
| Fix: Ebene 9 setzt beim Aufbau Modus 13 und das Flag `+0x312` wie Bildschirm 38, der löschende Destruktor des Menüs (Slot 1 der Klasse) setzt beides zurück. Beim Wechsel 45 nach 38 läuft erst der alte Destruktor, dann der neue Konstruktor, darum stimmt die Reihenfolge | gemessen | `case_look`: 16 Pads und Modus 13 auf CATEGORY, DECLICK, REVERSE, ONE SHOT; nach EXIT 1 Pad, Modus 3 |
| Korgs Seiten zeigen nach WRITE "Working..." und dann wieder den Wert mit ORIG, kein "saved". Unsere Seiten: "saved" blieb bis zum nächsten Drehen | gemessen | START POINT und CATEGORY im Emulator |
| Fix: "saved" bleibt 2 Sekunden nach dem Ende von "Working...", dann zeigt die Seite wieder den Wert mit ORIG. Die Zeit steht in `DECLICK+4` | gemessen | `case_look` (`saved_goes_after_2_s`): Fenster weg nach höchstens 1 s, Wert 2 s danach |
| ORIG auf den neuen Seiten (Art 67 in `orig_masks`): verglichen wird wie auf Korgs Seiten mit der Tabelle der gespeicherten Werte `0xC034C7CC`, 16 Byte je Platz: START, `+4` END, `+8` LOOP START, `+12` Stimmung, `+13` Pegel. `0xC004CC50` füllt den Eintrag beim Start, beim Import und bei WRITE, der Sample Swap nach jedem Nachladen. `+14` und `+15` lässt Korg frei, dort liegen Kategorie und Byte 15 der Spieltabelle (Bit 0 DECLICK) | gemessen (Tabelle, Korgs ORIG), gelesen (Aufrufer) | `case_look`: ORIG beim Öffnen, weg nach dem Drehen, wieder da nach dem Zurückdrehen |
| Korgs Schnappschuss `0xC0345A2C` taugt nicht für ORIG: er bleibt beim Sample, mit dem SAMPLE EDIT aufging, auch wenn SELECT SAMPLE ein anderes wählt | gemessen | `case_orig_other_sample` |
| REVERSE zeigt immer ORIG: es dreht das PCM sofort, ohne WRITE | gemessen | `case_look` |
| Korgs eigene Seiten bekommen kein "saved", sie bleiben wie bei Korg | Urteil | |

## Davor

Die Frage, ob Hacktribe eine `e2sSample.all` ohne Sample der Kategorie 17 ("Wave") liest, ist im Emulator
geprüft (Hacktribe und Korg rot, ohne BLECH-Patch): ja, es liest, exportiert und lädt sie wieder, darum gibt es keine Sperre für das
letzte Wave-Sample.
