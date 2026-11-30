# DSP-Sender mit weniger Befehlen: gleiche Buszugriffe, ARM-Last beim Spielen und Aufnehmen (29.11., Emulator)

Patch `dsp-sender` (`tools/patch/dsp_sender.py`), Fälle `tools/emu/dsp_sender_cases.py`, Tests
`tools/patch/test_dsp_sender.py` und `test/dsp-sender.test.mjs`.

Markierungen: **gemessen** (Emulator), **offline** (Disassembly gelesen), **hergeleitet**, **offen** (nicht am Gerät).
Alles hier ist Emulator, keine Gerätemessung.

## Korgs Sender

`0xC00146B4` (Hacktribe und rot gleich, blau `0xC000FF70`) schickt jede Nachricht an den DSP über den Host-Port
`0x60000000`. Er ist mit `-O0` gebaut: jede Variable liegt auf dem Stapel, jede Abfrage der Bereitschaftsleitung geht
durch vier Funktionen (`0xC00145F0`, darin `0xC001198C`, `0xC0016568`, `0xC001716C`), am Ende `[0x01E26098] & 2`
(offline). Ablauf (offline):

1. warten, bis die Bereitschaftsleitung hoch ist;
2. warten, bis das Statusregister (`0x60000002`) Bit `0x80` hat;
3. Kopf ins Statusregister: `0xAB`, Adresse unten, Adresse oben, Anzahl, Schrittweite, `0`, `0`;
4. warten, bis Status Bit 0 hat oder die Leitung tief ist;
5. die Halbwörter in Blöcken zu 16 (der letzte kürzer), vor jedem Block warten, bis die Leitung tief ist.

Er gibt in r0 1 zurück, wenn er Daten geschickt hat, sonst das Ergebnis der letzten Abfrage. Beim Zurückkehren steht r1
noch auf der Adresse, r2 auf der Länge des letzten Blocks (ohne Blöcke auf der `0` des Kopfes), r3 auf `0`, r12 wie beim
Aufruf (offline, gemessen).

## Was der Patch macht

Der Befehl nach Korgs `push {fp, lr}` (`0xC00146B8`, blau `0xC000FF74`) springt nach `ds_send` bei `0xC014EB00`
(`FF` in allen drei Builds, vor dem Update-Schutz bei `0xC014EE00`). Der Eingang bleibt Korgs, darum läuft der
PCM-Schutz von Sample-Swap dort weiter. `ds_send` macht dieselben Zugriffe in derselben Reihenfolge, liest die Leitung
bei W1 und W3 direkt, bei W4 über Korgs Bereitschaftstest und kopiert die Blöcke mit acht Paaren `ldrh`/`strh`.
Nach jedem Block leert `mcr p15, 0, r0, c7, c10, 4` den ARM-Schreibpuffer. Es gibt r0 bis r3, r12 und lr so zurück wie Korgs
Sender und hinterlässt unter dem Stapelzeiger dieselben Werte, weil spätere Aufrufer nicht gesetzte Felder ihrer
Nachrichten aus Register- und Stapelresten füllen (siehe unten). Ein Aufruf ohne Halbwörter läuft durch Korgs Sender
(kommt nicht vor: der Wrapper `0xC0014CE8` rundet auf 16 auf, gemessen 0 von 605 Aufrufen im Start).

- Bei jedem Aufruf prüft es die fünf Abfragestellen in Korgs Sender. Stehen dort Korgs Wörter, ruft es keinen Tick.
  Stehen dort die Haken von Sample-Swap, ruft es dessen `native_scope_tick` vor jeder Abfrage, an denselben Stellen wie
  Korgs Sender mit diesen Haken. Steht dort etwas anderes, läuft Korgs Sender.
- EXIT beim Einschalten gehalten: Korgs Sender läuft.
- Code 768 Byte (blau ohne Sample-Swap 744 Byte), kein RAM, kein Flash-Schreiben.

Stand 30.11.: Der Hänger beim Spielen eines vollen Patterns auf dem roten Gerät tritt mit dem schnellen Sender auf,
ohne ihn nicht (gemessen am Gerät). Ein zu früher W4-Zugriff nach gepufferten Schreibzugriffen ist die vermutete
Ursache (hergeleitet). Das Leeren des ARM-Schreibpuffers beweist noch nicht, dass der DSP seine Bereitschaftsleitung
aktualisiert hat. Der Aufruf von Korgs Bereitschaftstest gibt der Leitung zusätzlich dessen bekannte Abfragelatenz,
ohne weitere Buszugriffe einzuführen (offline). Ob dies den Hänger behebt und wie viel ARM-Zeit es spart, ist offen.
Die Lastmessungen unten stammen vom Stand vor dieser Absicherung.

## Gleiche Stapelreste

Korgs Rahmen, E der Stapelzeiger beim Eintritt (offline aus dem Disassembly, gemessen gegen den echten Sender):

| Stelle | Korg hinterlässt |
|---|---|
| E-0x10, Halbwort E-0xa | Größe des letzten Blocks |
| E-0x14, E-0x18 | r0 + 2 (Statusregister) |
| E-0x1c, E-0x24 | r0 |
| E-0x28 | r1 |
| E-0x2c | Ende der Quelle |
| Halbwort E-0x2e | 0 (Halbwörter übrig) |
| E-0x20, untere Hälften von E-0xc und E-0x30 | nie geschrieben, bleibt alt |
| E-0x34 | Rücksprung der letzten W4-Abfrage (`0xC0014814`) |
| E-0x38, E-0x44 | E-4, E-0x34 (fp-Werte der Abfrage) |
| E-0x3c | r0 |
| E-0x4c, E-0x54 | `0x01E26000`, `0xC031BB20` (aus `0xC0016568`, `0xC001198C`) |
| E-0x40, E-0x48 | nur mit Sample-Swap (Wrapper-`push`): Korgs r2 bei der letzten W4-Abfrage, r0 |
| E-0x50 | nur wenn `native_scope_tick` einen Transfer führt: dessen `push {r2, lr}` |
| tiefer | nie geschrieben |

`ds_send` legt seine Register nur in Stellen ab, die Korg auch schreibt, ruft den Tick mit demselben sp und r2 wie die
Wrapper und schreibt am Ende Korgs Werte; was Korg nicht schreibt, fasst es nicht an.

| Prüfung | Hacktribe | rot | blau | Marker |
|---|---|---|---|---|
| 0x80 Byte unter E nach 300 erzeugten Aufrufen, Stapel vorher mit Zufall gefüllt, gegen Korgs Sender mit den Haken von Sample-Swap derselben Kopie | gleich | gleich | gleich (gegen das Original, ohne Sample-Swap) | gemessen |
| Start bis 4 s, jede Rückkehr gegen das Modell oben | 1 von 607 abweichend | | | gemessen (rot) |
| derselbe Lauf mit Korgs Sender | 6 von 605 abweichend | | | gemessen (rot) |

Die Abweichungen in beiden Läufen sind Taskwechsel während des Senders: ihr Kontext landet unter dem Stapelzeiger
(etwa `0xC0014858` aus Korgs Kopierschleife an E-0x34). Das ist Rauschen, das es mit Korgs Sender auch gibt, und
verschiebt sich mit der Laufzeit (hergeleitet).

## Gleiche Buszugriffe

| Prüfung | Hacktribe | rot | blau | Marker |
|---|---|---|---|---|
| 300 erzeugte Aufrufe (0 bis 79 Halbwörter, jede Adresse und Schrittweite, Abfragen sehen teils "nicht bereit"), Korgs Sender des Originals gegen `ds_send` | 12103 Zugriffe gleich, r0 bis r3, r12 und sp gleich | ebenso | ebenso | gemessen |
| Ticks von Sample-Swap an denselben Stellen | 3103 Ticks gleich | 3103 | entfällt | gemessen |
| Alle Aufrufe aus dem laufenden System (unten), einzeln wiederholt: Korgs Sender gegen `ds_send` mit denselben Argumenten, Quelldaten und Antworten | 211355 von 211410 Aufrufen, 5712705 Zugriffe, 846392 Ticks gleich | 212289 von 212341, 5737261 Zugriffe | 12842 von 12846, 351428 Zugriffe | gemessen |
| Davon nicht nachstellbar | 55: im Mitschnitt stehen während des Aufrufs Lesezugriffe auf `0x01E26098`, die nicht vom Sender kommen; Korgs Sender und `ds_send` sind auch dort gleich | 52, ebenso | 4, ebenso | gemessen |
| Gerät spielt, DSP-Modell an | 5506 Aufrufe, alle in `ds_send`, keine Übergabe, keine Fehler | 5575 | 5290 | gemessen |

Das System als Ganzes macht nicht dieselbe Folge von Buszugriffen, aus zwei Gründen:

- **Zeit.** Die Zeit des Emulators zählt Befehle. Ein Sender mit weniger Befehlen verschiebt jede spätere Unterbrechung und
  jeden Taskwechsel, die Mitschnitte laufen danach auseinander (gemessen: Hacktribe 211410 gegen 211432 Aufrufe in
  derselben Laufzeit). Am Gerät gilt dasselbe mit echter Zeit (hergeleitet).
- **Reste auf dem Stapel.** Die Nachrichten an `0xFF900A34` sind immer 16 Halbwörter lang; was der Aufrufer nicht setzt,
  ist Stapelrest (offline). Korgs Sender hinterlässt unter dem Stapelzeiger seine Variablen und die Rahmen seiner
  Abfragefunktionen; die erste Fassung von `ds_send` hinterließ andere Werte, das ließ `emulator-fxcard` scheitern
  (gemessen, CI). Seit "Gleiche Stapelreste" (oben) sind es dieselben. Vorher: Im dritten Aufruf nach dem Start trägt eine Nachricht bei Korg
  `0xC031BB20` (das GPIO-Objekt, das nur `0xC0016568` auf den Stapel legt), mit `ds_send` einen anderen Wert (gemessen).
  Mit genullten Stapelresten unter dem Stapelzeiger nach jedem Sender sind die ersten 79 Aufrufe gleich, ohne das nur die
  ersten 3 (gemessen). Vor dem Angleichen der Register waren es auch mit genullten Resten nur 2: r2 wanderte als `0x10`
  in eine Nachricht (gemessen, behoben). Die Reste liegen nur in Halbwörtern, die der Aufrufer nicht setzt (hergeleitet).
  Ob der DSP sie liest, ist **offen**; ein späterer Schritt soll sie gar nicht mehr schicken (geplant, nicht gebaut).

## ARM-Last

Gemessen mit der ersten Fassung von `ds_send` (ohne gleiche Stapelreste). Die jetzige braucht pro Aufruf mehr
Befehle: auf der nackten CPU mit 16 Halbwörtern und sofort bereiter Leitung 151 statt 111 ohne Sample-Swap, 183 statt
119 mit (64 Halbwörter: 298 statt 255, 351 statt 266; gemessen, `icount.py` im Scratch). Der Anteil des Senders steigt
damit von 13 % auf etwa 17 % beim Pattern mit 6 Parts (hergeleitet, nicht neu gemessen).

Befehle pro emulierter Sekunde, BLECH-Satz ohne und mit `dsp-sender`, sonst gleich. Szenen: 2 s Leerlauf, 2 s Pattern
mit 6 Parts, 1 s Reglerdrehen beim Spielen, 2 s Aufnahme (NATIVE RECORDING, SHIFT+REC) beim Spielen (gemessen,
`sndtrace.py` im Scratch, nicht im Repo).

| Build | Szene | vorher | nachher | Änderung | Sender-Aufrufe/s | Befehle pro Aufruf vorher/nachher | Anteil Sender vorher/nachher |
|---|---|---|---|---|---|---|---|
| Hacktribe | Leerlauf | 8,15 M | 8,12 M | -0,3 % | 50 | 521 / 184 | 0,3 / 0,1 % |
| Hacktribe | 6 Parts | 63,36 M | 50,93 M | -19,6 % | 36661 | 522 / 184 | 30,2 / 13,3 % |
| Hacktribe | Regler | 79,62 M | 68,88 M | -13,5 % | 31876 | 523 / 184 | 20,9 / 8,5 % |
| Hacktribe | Aufnahme | 78,27 M | 66,10 M | -15,5 % | 36381 | 538 / 189 | 25,0 / 10,4 % |
| rot | 6 Parts | 63,39 M | 51,05 M | -19,5 % | 36632 | 522 / 184 | 30,2 / 13,2 % |
| rot | Regler | 79,58 M | 69,05 M | -13,2 % | 31665 | 523 / 185 | 20,8 / 8,5 % |
| rot | Aufnahme | 78,31 M | 66,21 M | -15,5 % | 36384 | 549 / 189 | 25,5 / 10,4 % |
| blau | Werkspattern | 14,88 M | 14,19 M | -4,7 % | 2128 | 431 / 113 | 6,2 / 1,7 % |
| blau | Regler | 33,69 M | 33,10 M | -1,8 % | 1910 | 431 / 112 | 2,4 / 0,7 % |
| blau | Aufnahme | 23,74 M | 23,04 M | -2,9 % | 2125 | 431 / 112 | 3,9 / 1,0 % |

- "Befehle pro Aufruf" zählt alles vom Eingang bis zur Rückkehr: auf Hacktribe und rot auch den PCM-Schutz von
  Sample-Swap am Eingang und die Ticks. `ds_send` selbst braucht in den wiederholten Systemaufrufen 113 Befehle pro
  Aufruf (blau 110), Korgs Sender mit allem 471 (blau 445) (gemessen).
- Auf der blauen setzt die Messung kein Pattern mit 6 Parts (das Pattern-Layout des Synth ist ein anderes), sie spielt das
  Werkspattern; darum weniger Aufrufe.
- Am Gerät kostet ein Befehl je nach Cache mehr als im Emulator; die Prozente sind ein Anteil an Emulator-Befehlen, keine
  Zeit am Gerät (hergeleitet).

## Offen

- Gerät: nicht getestet. Offen ist, ob die dichter folgenden Schreibzugriffe auf den Host-Port (EMIFA) und der FIFO des
  DSP mit dem Tempo mitkommen; Korgs Sender ließ zwischen zwei Halbwörtern 12 Befehle Zeit (Schleife `0xC0014834` bis `0xC0014864`, offline), `ds_send` 0 bis 2.
- Ob der DSP die nicht gesetzten Halbwörter am Ende der Nachrichten liest (oben).
- Der PCM-Schutz von Sample-Swap am Eingang kostet jetzt einen guten Teil der übrigen Befehle pro Aufruf
  (184 gegen 113, hergeleitet aus den zwei Zählungen).
