# Sample-Swap: wie Samples in den DSP und wieder heraus kommen

Hintergrund zum Patch `sample-swap` ([Sample-Swap](../glossary.md#sample-swap)): welche Regeln für Stimmen, Verdrängung, Warten, Namen und Speichern gelten und wie sie bekannt sind. Der Aufbau des Patches steht in [Sample-Swap: der Bau](../messungen/2026-10-26-sample-swap-bau.md), die Zeitgrenzen des Transports in [Sample-Swap: RAM-Besitz und Zeitgrenze](../messungen/2026-10-25-sample-swap-timeout.md), die Schutzfälle in [Sample-Swap: Schutz der Daten](../messungen/2026-10-30-sample-swap-schutz.md), das Speichern eines Slots in [Sample-Sammlung](../messungen/2026-10-27-sample-store.md).

Die Rohmessungen hinter diesen Fakten sind aus dem Baum gelöscht. Sie bleiben in der Git-Historie lesbar: `git show 03c7827adc7b:docs/messungen/<datei>`. Jeder Abschnitt nennt seine Quelle.

Beleg-Wörter: **gemessen am Gerät**, **gemessen im Emulator** (ARM-Emulator mit eigenen Firmwaredateien und selbst erzeugten Samples, der DSP ist dort eine Attrappe), **hergeleitet** (aus gelesenem ARM-Code), **offen** (nicht versucht).

## Inhalt

- [Wann der Swap an ist](#wann-der-swap-an-ist)
- [Werks-Plätze aus der Datei](#werks-plätze-aus-der-datei)
- [Stimmen und Belegung](#stimmen-und-belegung)
- [Platz im DSP: der Allocator der Firmware](#platz-im-dsp-der-allocator-der-firmware)
- [Verdrängen und Veröffentlichen](#verdrängen-und-veröffentlichen)
- [Kein Platz: Not Enough Space](#kein-platz-not-enough-space)
- [Wann geladen wird: Bereitschaft, Pausen, Rennen](#wann-geladen-wird-bereitschaft-pausen-rennen)
- [Karte zwischen Swap und Runtime](#karte-zwischen-swap-und-runtime)
- [Verlorene Benachrichtigung und neue Zielwahl](#verlorene-benachrichtigung-und-neue-zielwahl)
- [Start: EXIT, Journal, Kartenfehler](#start-exit-journal-kartenfehler)
- [Part-Auswahl und OSC-Drehgeber](#part-auswahl-und-osc-drehgeber)
- [Namen vor dem Laden](#namen-vor-dem-laden)
- [Der DSP-Anfragepfad und das Warten](#der-dsp-anfragepfad-und-das-warten)
- [Aufnahme und Einzelexport nach einem DSP-Fehler](#aufnahme-und-einzelexport-nach-einem-dsp-fehler)
- [Einzelnes Sample dauerhaft speichern (Snapshot)](#einzelnes-sample-dauerhaft-speichern-snapshot)
- [Import: auf die Karte, geladen bei Bedarf](#import-auf-die-karte-geladen-bei-bedarf)
- [Festgelegt für das Speichern auf der Karte](#festgelegt-für-das-speichern-auf-der-karte)
- [DSP-Befund: Ring und Speicher-DMA](#dsp-befund-ring-und-speicher-dma)
- [Fallen der Gerätemessung](#fallen-der-gerätemessung)
- [Offene Schutzlücken](#offene-schutzlücken)
- [Randthema: Vorschau, Part holen](#randthema-vorschau-part-holen)
- [Vorhören im IMPORT SAMPLE: Messung vor dem Bau](#vorhören-im-import-sample-messung-vor-dem-bau)
- [Vorhören im IMPORT SAMPLE: wie es gebaut ist](#vorhören-im-import-sample-wie-es-gebaut-ist)

## Wann der Swap an ist

Auf der roten ist der Swap immer an, für jede Dateigröße. Aus ist er nur, wenn EXIT beim Einschalten gehalten wird; dann lädt die Firmware wie ohne Patch und speichert nicht selbst. Der Start liest den Index und lädt nur die Samples, die das erste Pattern benutzt. Den Rest lädt der Swap, wenn ein Pattern, ein Part oder der OSC-Drehgeber ihn braucht. Auch eine Datei, die ganz in den DSP passen würde, lädt der Start nicht ganz. Ein Speichern über den Kartenschreiber lässt den Swap an (Modus 1), auch bei einer kleinen Datei.

Gemessen im Emulator, rot und Hacktribe, echtes DSP-Budget:

- Fall `swap:on_and_only_the_pattern_for_a_file_the_dsp_holds`: eine Datei mit 4 Samples, das Startpattern benutzt 500. Modus 1, im DSP nur 500.
- Fälle `swap:a_small_library_*`: fünf Samples 500 bis 504, Startpattern 500, Pattern 1 benutzt 503 und 504. Nach dem Start liegt nur 500 im DSP. OSC +1 auf dem ersten Part wählt 501, der Part übernimmt 501 erst mit geladener PCM, die PCM gleicht der Datei. Der Wechsel auf Pattern 1 kommt und lädt 503 und 504, danach liegen 500, 501, 503 und 504 im DSP.
- Fall `swap:exit_at_power_on_keeps_the_firmware_load`: mit gehaltenem EXIT Modus 0, alle 10 Samples im DSP.
- Tabellen und PCM eines nachgeladenen Samples sind dieselben wie beim Laden mit gehaltenem EXIT (`swap:the_swap_loads_like_the_firmware`).

Startzeit, gemessen im Emulator (Emulatorzeit bis zum Hauptbildschirm, 12 Samples zu je 200 KB, Datei 2.418.880 Byte, das Startpattern benutzt 500 und 501): rot 8,35 s mit ganzem Laden, 3,73 s mit Laden nur des Startpatterns; Hacktribe 6,40 s und 1,75 s. Die Karte des Emulators ist rund 20 mal langsamer als die am Gerät (siehe [Fallen der Gerätemessung](#fallen-der-gerätemessung)), am Gerät ist der Gewinn in Sekunden deshalb kleiner. Am Gerät nicht gemessen.

Quelle: Messung 2026-11-09/sample-swap-pruefung

Die Dateiverarbeitung `src/sample-file.mjs` hat keine Grenze bei 25 MiB: Ein Eintrag lässt sich an eine über 48 MiB große `.all` anhängen, vorhandene Daten bleiben unverändert, 25 Namen und Formate lesen mit weniger als 16 KiB Daten. Die native Probe `case_long_set` (über 50 Millionen Byte, echtes DSP-Budget, beide roten Builds) lädt beim Start nur den Slot des ersten Patterns und danach beim Patternwechsel die neu benötigten Slots. Gemessen im Emulator.

Quelle: Messung 2026-11-09/sample-swap-develop

Die Besitzer im oberen RAM im vollen Build (gemessen im Emulator): Dateipuffer ab `0xC274F000`, Index `0xC2768000`, Cache-Verzeichnis `0xC2769000`, Schutzdaten `0xC276CE80`, oberer Cache ab `0xC2797000`, Cluster je Slot `0xC3FFD000`, Signaturen `0xC3FFF000`. Dazwischen, `0xC276F000` bis `0xC278F000`, liegt der Plugin-Pool der Laufzeit, dahinter bis `0xC2797000` der Tonpuffer von USB AUDIO. Der Schutzcode bei `0xC019C520` liest Wörter bei `0xC276CEBC`. Ein erfolgreiches Modusergebnis gibt diese Bereiche nicht zur Wiederverwendung frei, und echtes DMA ist dort nicht geprüft.

Quelle: Messung 2026-11-09/sample-swap-pruefung

## Werks-Plätze aus der Datei

Eine `e2sSample.all` kann auch Samples auf Werks-Plätzen unter 500 (am Gerät 1 bis 500) enthalten. Mit Karte lädt Korgs rote 2.02 keine Werksbank aus dem Flash, nur die Einträge der Datei, alle im selben Nutzerfenster ab `0x365EC0`; Hacktribe hat gar keine Werks-PCM. Gemessen im Emulator. In zwei Sicherungen einer roten Electribe (289 und 246 Einträge) hat ein Werks-Platz die Importnummer, die die Firmware für ihn kennt (330 hat 370, 26 hat 58), ein Nutzerplatz s hat s + 50; alle Nummern sind eindeutig. Gemessen an den Dateien.

Der Swap behandelt einen Werks-Platz wie einen Nutzerplatz (`swap_slot`), wenn:

- die Datei einen Index-Eintrag für ihn hat,
- er nicht Platz 499 ist (am Gerät 500, das Ei-Sample, das die Firmware bei jedem Start neu lädt),
- seine Importnummer 50 oder größer ist; kleinere Nummern sind Oszillatoren (Korgs eigener Import trennt dort genauso). Damit bleiben Korgs Plätze 0 bis 17 und die Hacktribe-Oszillatoren außen vor.

Verdrängt wird er nur, wenn seine Metadatenzeile ihm gehört (Feld `+22` der Zeile ist der Platz; bei den Werkszeilen der Datei gemessen im Emulator). Ein Nutzeralias auf eine Werkszeile bleibt dadurch geschützt. Eine Werkszeile, die seit dem Start bearbeitet wurde, ist wie eine Nutzerzeile schmutzig und bleibt im DSP. Speichern und Snapshot schreiben auch einen bearbeiteten Werks-Platz in die Datei, Platz 499 nie; Löschen bleibt bei 500 bis 998, ein Import auf einen Werks-Platz geht weiter an Korgs Import allein. Gemessen im Emulator: `swap:native_sample_factory_write`.

Gemessen im Emulator, Korg rot und Hacktribe, Fall `swap:a_factory_sample_in_the_file_is_loaded_evicted_and_reloaded`: Werks-Plätze 330 und 331 in der Datei, das Startpattern nutzt sie nicht. Der Wechsel auf ihr Pattern lädt sie, zwei Patterns später sind sie verdrängt, beim nächsten Wechsel wieder geladen, PCM jedes Mal gleich, keine Asserts.

Offen: Zeigen zwei Plätze mit derselben Importnummer auf eine Werkszeile, verliert der Alias beim Verdrängen des Besitzers sein Sample bis zum nächsten Start. `src/sample-file.mjs` gibt jedem Nutzerplatz seine eigene Nummer (Platz + 50) und stellt eine abweichende beim nächsten Schreiben der Datei richtig. Am Gerät gesehen: 531 und 631 mit derselben Nummer 580, 631 spielte nicht und der OSC-Drehgeber übersprang den Platz.

## Stimmen und Belegung

Ein Sample darf nur verdrängt werden, wenn keine Stimme es mehr liest. Die Belegung kommt aus der nativen Stimmenliste.

| Teil | Wert | Beleg |
|---|---|---|
| Stimmenliste | ab `0xC06916A0`, 24 Einträge, Abstand `0x48` | hergeleitet |
| Part-Zeiger bei `+4` | **kein** Belegt-Merkmal: die native Freigabe `0xC0091AD0` lässt ihn stehen | hergeleitet, am Gerät bestätigt (neun freie Einträge behalten ihn) |
| Belegtabfrage | `0xC009115C` | hergeleitet |
| Importnummer einer belegten Stimme | `+0x40` | hergeleitet |
| logische Slotnummer | `+0x3A`, kann nach einer Namensumbindung schon auf andere PCM zeigen | hergeleitet |
| Part-Zugriff | `0xC009AF20` liefert die 16 tatsächlichen Parts, ihr Sample liegt bei `+0x34` | hergeleitet |

Eine freigegebene Stimmenadresse wird wiederverwendet: derselbe Zeiger heißt nicht dieselbe Stimme. Beim Wechsel von Mono auf Stereo kann die native Part-Aktualisierung Stimmen des betroffenen Part-Paars freigeben.

Quelle: Messung 2026-10-28/sample-swap-stimmen

### Gemessen am Gerät: Stimmen nur lesen

Passive Ausgangslage am 28.10.: zehn Sekunden, zwei Leseproben je Sekunde. Alle 20 Beobachtungen stabil, alle 24 Stimmen frei, keine geänderte Bindung. Eine doppelte Leseprobe dauert 21,96 bis 28,12 ms.

PLAY, STOP und Einzelanschlag am 29.10. (rotes Gerät, nur Suche, INFO und CRC-geprüftes RAM-Lesen):

| Lauf | Ergebnis |
|---|---|
| 2 Minuten Ausgangslauf, 5 Hz | 600 stabile Doppelproben, alle Stimmen frei |
| PLAY, 90 s | 450 Beobachtungen, 294 mit identischen Doppelproben, in 416 Beobachtungen Stimmen belegt, höchstens sieben gleichzeitig, die Part-Slotwerte betreffen acht User-Slots |
| nach STOP | die letzten zehn Beobachtungen ohne belegte Stimme, neun freie Einträge behalten einen Part-Zeiger |
| ein Pad-Anschlag, nicht geloopt, 60 s | 300 stabile Doppelproben, eine Stimme zu internem Slot 743 (angezeigt 744) in 33 aufeinanderfolgenden Beobachtungen belegt, etwa 9,41 bis 15,85 s des Laufs, also rund 6,4 s, danach frei |

Das Ende des hörbaren Ausklangs wurde am Gerät bestätigt. Die Bestätigung ist kein genauer Zeitstempel. Unterschiedliche Doppelproben im laufenden Pattern bleiben instabil, sie sind keine atomare Momentaufnahme. Hergeleitet: Die native Belegtabfrage ist für diese Abläufe brauchbar. Offen: ob bei Release, Loop, geänderter Tonhöhe und Stereo-Wechsel die letzte DSP-Nutzung der PCM genau mit der Freigabe zusammenfällt.

Quelle: Messung 2026-10-28/sample-swap-stimmen

### Geräteprobe wiederholen (nur lesen)

Werkzeug: `tools/device/sample_voice_watch.py`. Es beobachtet beide Flag-Arrays, Part-Zeiger, logischen Slot und Importnummer aller 24 Stimmen. Es sendet nur Suche, INFO und CRC-geprüftes RAM-Lesen: keine Taste, kein Transportstart, kein EXEC, kein Schreiben in DSP, Karte oder Flash. Ohne `--observe` bleibt es offline. Vor der Beobachtung vergleicht es drei Code-Fingerabdrücke mit der eigenen Original-VSB (rotes Gerät, Korg 2.02).

```sh
python3 tools/device/sample_voice_watch.py --observe \
  --vsb ../eigene/SYSTEM.VSB --json ../berichte/stimmen.json --seconds 60 --hz 5
```

1. Den MIDI-Port für die Beobachtung freihalten. Ein Pattern mit bekanntem Sample benutzen, die Beobachtung verändert dessen Daten nicht.
2. Mit STOP beginnen, nach einigen Sekunden PLAY drücken, später STOP. Bis zum Ende weiter beobachten, damit die Freigabe sichtbar wird.
3. In einem zweiten Lauf bei stehendem Sequencer ein einzelnes Sample am Pad auslösen und natürlich ausklingen lassen. Ein endloses Loop-Sample eignet sich nicht.
4. Beide Berichte außerhalb des Repos aufbewahren. Ein Berichtspfad muss neu sein, eine vorhandene Datei wird nicht überschrieben.

Jeder Zeitpunkt enthält zwei Leseproben. Unterscheiden sich Flags oder Bindungen, ist `stable` falsch. Gleiche Proben sind keine atomare Aufnahme: Eine zwischendurch freigegebene und wieder belegte Stimme mit gleichen Werten fällt nicht auf. Die tatsächliche Lesedauer steht im Bericht, die angeforderte Rate ist keine garantierte Auflösung.

Quelle: Messung 2026-10-28/sample-swap-stimmen

## Platz im DSP: der Allocator der Firmware

Acht Prüfungen im isolierten ARM-Emulator (originale Reservierungs-, Lösch- und Kapazitätsroutinen, selbst erzeugte Tabellen, beide geprüften Builds, kein Boot, kein DSP-Ersatz):

1. 1024 Byte für Index 500 beginnen bei `0x00365EC0`.
2. 2048 Byte für Index 501 folgen bei `0x003662C0`.
3. Erneutes Reservieren eines aktiven Platzes wird ohne Tabellenänderung abgewiesen.
4. Löschen von Index 500 deaktiviert ihn, lässt den Frei-Zeiger aber bei `0x00366AC0`.
5. Erneutes Laden von 512 Byte in denselben Slot beginnt bei `0x00366AC0`, nicht im Loch.
6. Löschen dieses letzten Samples setzt den Zeiger auf dessen Anfang zurück.
7. Danach das Löschen von Index 501 lässt das erste Loch von 1024 Byte verloren.
8. Eine Reservierung bis genau `0x01C65EC0` geht, weitere 32 Byte werden abgewiesen.

Hergeleitet: Nur das letzte physische Sample gibt Platz an den normalen Allocator zurück. Die Löschroutine `0xC004E558` nimmt den Schlüssel, löst ihn über `0xC004E2F0` auf, verschiebt keine PCM und löscht den DSP-Inhalt nicht. Der Swap muss einen vorhandenen DSP-Bereich selbst überschreiben und die Tabellen konsistent halten. Die normale Reservierung ist dafür keine fertige Schnittstelle.

Hilfsroutinen: `0xC004E208` liefert den nächsten freien Offset, `0xC004E218` die freien Bytes (`0x01C65EC0` minus Zeiger, ein Rest unter 4 Byte zählt 0). `0xC004F2B4` setzt beim vollen Laden die aktiven Marken und den DSP-Frei-Zeiger auf `0x00365EC0` zurück. Ein volles Laden ist also kein schrittweiser Swap.

Quelle: Messung 2026-10-25/sample-swap

Die Verdrängungen des Swaps lassen solche Lücken unter dem Frei-Zeiger zurück, `first_fit` belegt sie bei späteren Ladungen wieder.
Korgs freie Bytes (`0xC004E218`) sehen sie nicht. Für die Speicheranzeige im Sampling-Fenster zählt deshalb `ss_free`
(`tools/patch/sample_free.py`) bei eingeschaltetem Swap das Budget von `first_fit` minus der aktiven Samples darin. Im Emulator
blieben nach drei Patternwechseln (Budget 512 KiB) 40.000 Byte Lücke unter dem Zeiger, die Korgs Zahl nicht enthielt und die Anzeige
jetzt mitzählt. Quelle: Emulatorfall `swap:the_memory_line_counts_the_gaps_the_swap_left_below_the_cursor`.

Korgs Löschen (`0xC004E558`) senkt den Frei-Zeiger nur, wenn die Zeile genau an ihm endet. Der Swap rundet ihn aber auf 32 Byte auf. Wer bei
eingeschaltetem Swap eine Zeile löscht, vergleicht den Zeiger deshalb auch mit dem aufgerundeten Zeilenende (`bld_drop_row` in
`tools/patch/build_orders.py`), sonst fehlt der Platz für Aufnahmen. **im Emulator gemessen**

## Verdrängen und Veröffentlichen

Regeln (hergeleitet, im Emulator und im ARM-Modell geprüft):

- Geschützt sind die `+0x34`-Samples der 16 Parts, dazu die Samples des laufenden Patterns und des Wechselziels.
- Belegte Stimmen, die sich nicht auflösen lassen, verhindern eine Verdrängung.
- Ein Nutzeralias macht eine Werks-Zeile nicht zu einem freigebbaren Nutzerplatz.
- Die Suche nach einem Kandidaten läuft mit unverändertem Interruptzustand. Erst die letzte Wiederholung der Prüfung (Modus, Parts, Aliase, Stimmen) und das native CPU-Löschen `0xC004E558` laufen mit maskierten IRQs.
- Die ARM-Prüfung setzt einen Kandidaten ans Tabellenende und verlangt weniger als 5000 emulierte Befehle mit neu maskierten IRQs. Das ist keine Zeitgrenze am Gerät und kein Nachweis über FIQ-Zugriffe.

Quelle: Messung 2026-10-28/sample-swap-stimmen

Platzsuche (hergeleitet aus `place`, `fit`, `place_side` und `room_fit` in `tools/patch/sample_swap.py`, im Emulator geprüft):

- Das Budget wird von beiden Enden her belegt. Ein Sample des laufenden Patterns gehört an das Ende, dem dessen schon geladene
  Samples näher liegen (solange keins geladen ist, an das untere), jedes andere Sample, also eins des Wechselziels, an das andere
  Ende. `fit` nimmt vom unteren Ende den niedrigsten freien Platz, vom oberen den höchsten. So liegen die Samples eines Patterns
  beieinander, und was das alte Pattern nach dem Wechsel freigibt, schließt an den freien Platz in der Mitte an.
- Der Swap packt: Der Platz ist der äußerste an seinem Ende, der frei wäre, wenn jedes freigebbare Sample weg wäre (`room_fit`
  über die Zeilen, die bleiben), und was davon noch belegt ist, verdrängt `place` gezielt (`victim_at`).
- Ein Sample am oberen Ende hebt den DSP-Frei-Zeiger an das Ende des Budgets, und eine Aufnahme beginnt an diesem Zeiger (siehe
  unten). Solange der Zeiger unter dem Ende des Budgets steht und über dem niedrigsten freien Platz mindestens die Größe des
  Samples selbst frei bliebe, nimmt der Swap deshalb diesen niedrigsten Platz, ohne zu packen und ohne zu verdrängen. Samples
  anderer Patterns bleiben dann für einen Wechsel zurück geladen.
- Das Vorhören von IMPORT SAMPLE nimmt immer den niedrigsten Platz.
- Passt ein Sample auch dann nicht am Stück, wenn jedes freigebbare Sample weg wäre, wird nichts verdrängt (siehe
  [Kein Platz](#kein-platz-not-enough-space)). Ohne Packen fragt `room_fit` das vor der ersten Verdrängung; danach verdrängt
  `place` den ersten freigebbaren Slot in Slot-Reihenfolge und fragt erneut, höchstens 500 Mal.

Gemessen im Emulator, Korg rot und Hacktribe, Fälle `swap:a_switch_selection_leaves_the_free_space_in_one_piece` und
`swap:a_switch_chain_leaves_the_free_space_in_one_piece`: Pattern 0 mit 500 und 501 (je 80000 Byte) spielt am unteren Ende,
Pattern 1 braucht 502 und 503 (je 600000 Byte), Budget 1245184 Byte. 502 lädt, solange Pattern 0 noch spielt, an das obere Ende,
503 nach dem Wechsel direkt darunter, beide mit der PCM der Datei. Mit der Belegung nur von unten lag 502 hinter 501, davor blieben
160000 Byte und dahinter 485184, und 503 lud nie, solange Pattern 1 lief.

Zufälliger Sturm (gemessen im Emulator, Hacktribe, je Lauf 5 Patterns mit 2 bis 3 Samples aus 40000, 120000, 250000 und 500000
Byte, Budget 1,08 mal das größte Pattern-Paar, PLAY und Wechsel auf ein zufälliges Pattern). Gezählt sind Läufe, in denen ein
Sample mit A_ROOM abgewiesen wurde, obwohl das Budget ohne die Zeilen, die bleiben müssen, genug Bytes hätte:

| Sturm | Läufe | mit solcher Abweisung, Belegung nur von unten | mit beiden Enden | Abweisungen vorher / nachher |
|---|---|---|---|---|
| 25 Wechsel, 0,1 bis 3 s Abstand | 20 | 16 | 10 | 967 / 344 |
| 15 Wechsel, 2 bis 5 s Abstand | 12 | 10 | 5 | 1254 / 319 |

In keinem Lauf überlappten Zeilen oder schlug eine Prüfung an. Am Ende lud jedes Pattern; vorher blieb in einem Lauf ein Pattern
unvollständig.

Wo trotzdem eine Lücke bleiben kann (hergeleitet, nicht gemessen):

- Solange der Frei-Zeiger unter dem Ende des Budgets steht und Platz ist, kommt ein Sample an den niedrigsten freien Platz, auch
  zwischen Samples anderer Patterns. Wird es knapp, packt erst das nächste Sample; was schon geladen ist, bleibt, wo es liegt.
- Wechselt das Ziel schneller, als seine Samples laden, liegen Samples eines Patterns aus früheren Rollen verstreut.
- Ein Sample, das beide Patterns nutzen, bleibt, wo es geladen wurde. Liegt es nicht am Ende seines neuen Patterns, teilt es den
  freien Platz.
- Was nicht verdrängt werden darf, liegt, wo es liegt: bearbeitete Zeilen, Samples, die eine Stimme noch liest, und die
  `+0x34`-Samples der Parts.
- Liegen geladene Samples des laufenden Patterns an beiden Enden, wählt `place_side` das Ende, dem sie zusammen näher sind.

Aufnahmen: Gemessen im Emulator, Hacktribe, Budget ganzer DSP, Pattern 0 mit 500 und 501 spielt, Wechsel auf Pattern 1 mit 502
und 503 (alle 80000 Byte): 502 und 503 liegen am niedrigsten Platz hinter 501, Korgs freie Bytes (`0xC004E218`) sind danach
25.893.344 wie mit der Belegung nur von unten. Mit dem oberen Ende auch bei genug Platz waren es 0: der Frei-Zeiger stand am Ende
des DSP, eine Aufnahme hatte keinen Platz mehr. Hergeleitet: Ist der DSP knapp, steht der Zeiger nach einem Sample am oberen Ende
am Ende des Budgets; mit der Belegung nur von unten stand er bei knappem DSP ebenfalls nahe daran. Steht er einmal dort, packt
der Swap jedes weitere Sample, weil der niedrigste Platz für Aufnahmen dann nichts mehr bringt.

Der Swap hebt den DSP-Frei-Zeiger (`0xC00F9C80`) nur an: `start_install` setzt ihn auf das Ende der neuen Zeile, wenn das höher
liegt, `boot_pool` beim Start mindestens auf den Anfang des Nutzerbereichs, und `publish` stellt nach der nativen Reservierung den
höheren alten Wert wieder her. Senken kann ihn nur Korgs Löschroutine `0xC004E558`, auch beim Verdrängen, und nur beim letzten
physischen Sample (Abschnitt [Platz im DSP](#platz-im-dsp-der-allocator-der-firmware)). Verdrängt wird nur in `place`, also beim
Laden. Eine Aufnahme löst keine Verdrängung aus und beginnt am Frei-Zeiger. Der Platz für Aufnahmen wird bei eingeschaltetem Swap
deshalb mit der Zeit kleiner (hergeleitet, nicht gemessen).

Veröffentlichen eines geladenen Samples (hergeleitet, im Emulator geprüft): Die letzte Generationsprüfung, die Kontextprüfung, das vorübergehende Setzen des DSP-Frei-Zeigers und die native CPU-Reservierung liegen in einem kurzen IRQ-geschützten Abschnitt. Danach wird der IRQ-Zustand wiederhergestellt. DSP-Übertragung und Part-Aktualisierung bleiben außerhalb. Ein veralteter Auftrag erreicht die native Reservierung nicht, ein verbotener Kontext wird davor abgefangen. Bei nativer Verweigerung bleiben Stack, IRQ-Maske und Frei-Zeiger erhalten. 1215 emulierte Befehle laufen dabei mit maskierten IRQs, die native Funktion gibt zwischendurch nichts frei.

Cache-Integrität: Die Prüfsumme beim Vorausladen beginnt mit dem ursprünglichen Deskriptor, danach kommen die normalisierten PCM-Wörter. Beim Laden aus dem Cache wird der Deskriptor zuerst in das getrennte Ziel kopiert, die Summe läuft über diese kopierten Metadaten plus PCM. Bei Abweichung wird die Cache-Generation verworfen, der Slot bleibt von der Karte ladbar und gilt nicht als dauerhaft fehlerhaft. Das Format der vier Wörter je Verzeichniseintrag bleibt.

Quelle: Messung 2026-10-29/sample-swap-korrektur

Kopieren nach einer Pufferübergabe: Gibt eine andere Task den unteren Cache-Bereich (Geber `0xC00369F0`) an sich, überschrieb ein alter Auftrag 24 Wörter PCM und 296 Wörter Deskriptorkopie, obwohl die Metadatentabelle unverändert war. Eine gesperrte Veröffentlichung schützt davor also nicht. `copy32` prüft deshalb vor jedem 32-Byte-Schritt die Auftragsgeneration bei kurz gesperrten IRQs und stellt den IRQ-Zustand zwischen den Schritten wieder her. Eine 64-KiB-Kopie läuft nie am Stück mit gesperrten IRQs, der Test erlaubt höchstens 16 aufeinanderfolgende maskierte Befehle (keine Zeitmessung am Gerät). Gemessen im Emulator.

Quelle: Messung 2026-10-29/sample-swap-puffer

Codebereich: Der Splash-Editor belegt `0xC01A2500` bis `0xC01A2FD4`. Ein Swap-Code ab `0xC01A2FD0` überlappt ihn um 4 Byte, der Patcher verweigert den Satz. Der Swap-Code beginnt deshalb ausgerichtet bei `0xC01A2FE0`, die Reservierung endet weiter bei `0xC01A3C00`, der Code ist 2.896 Byte groß, 208 Byte bleiben frei. Gemessen im Emulator.

Quelle: Messung 2026-11-09/sample-swap-develop

## Kein Platz: Not Enough Space

Passt ein Sample auch dann nicht in den DSP, wenn jedes freigebbare Sample verdrängt wäre (`room_fit`, siehe
[Verdrängen und Veröffentlichen](#verdrängen-und-veröffentlichen)), wird nichts verdrängt.

- **Auswahl am Part** (OSC-Regler, ein Plugin, das den Part schreibt): Der Part behält sein altes Sample, auch der Wert im Pattern
  geht darauf zurück, über dieselbe Part-Bearbeitung wie der SAMPLE-Regler (`0xC0048460`, Feld 8, Merker 1). Danach öffnet der
  Swap das Fehlerfenster der Firmware (Fenster `0x1B`, Fenster-Öffner `0xC0083DB0`) mit "Error" und "Not Enough Space". Die Zeilen
  kommen über den Code des Patches `sample-errors`, ohne ihn steht dort "Unknown Error.". Das Fenster bleibt wie jedes
  Fehlerfenster der Firmware bis EXIT. Das Sample wird nicht als gescheitert markiert, der Regler bietet es weiter an.
- **Patternladen im Stand:** Die native Bindung ersetzt die alten Part-Samples sofort. Ein noch fehlendes Sample macht
  seinen Part stumm. Damit dürfen die alten Samples weichen, sofern keine belegte Stimme sie liest. Nach dem Laden
  aktualisiert der Swap die Parts erneut, damit sie das neue Sample spielen.
- **Patternwechsel beim Spielen:** Die Samples aller aktuellen Parts bleiben bis zum Wechselpunkt geschützt, auch bei
  stummgeschalteten Parts. Meldet der Allocator bei einem Pattern-Ladeauftrag unter diesem Schutz Platzmangel, kommt der Wechsel
  trotzdem am normalen Sequenzende. Das gilt auch für die Chain. Die fehlenden Samples laden danach, ihre Parts bleiben
  bis dahin kurz stumm. Ein Platzmangel hält den Wechsel nicht dauerhaft auf.

Welcher Fall vorliegt, merkt sich der Swap je Part in `AUX + A_ASKED`: der Part-Aktualisierer (`0xC0099FFC`, SAMPLE-Regler) setzt
das Bit, wenn er auf ein ungeladenes Sample warten muss, die direkte Bindung (`0xC0099D88`, jedes Patternladen) löscht es.
Gemessen im Emulator: der OSC-Regler ruft nur den Aktualisierer, ein Patternladen im Stand nur die Bindung, für alle 16 Parts.

Gemessen im Emulator, Hacktribe rot, Budget für drei Samples zu 80000 Byte:

- Fall `swap:a_selection_without_room_says_not_enough_space_and_keeps_the_old_sample`: 500, 501 und 502 liegen hintereinander, das
  Pattern nutzt nur 500 und 502. OSC auf Part 1 von 502 nach 503 mit 100000 Byte: ohne 501 wären 102144 Byte frei, aber in zwei
  Stücken. 501 bleibt, der Part spielt 502, Pattern und Part-Kopie stehen auf 502, das Fehlerfenster sagt "Not Enough Space". Vorher
  wurde 501 umsonst verdrängt und der Part verlangte weiter 503, ohne Meldung.
- Fall `swap:a_selection_with_room_moves_out_an_unused_sample_and_loads`: dasselbe mit 60000 Byte, 501 geht, 503 kommt in seine
  Lücke, kein Fenster.

Offen: Das alte Sample des Parts, an dem gerade gewählt wird, bleibt bis zum Ende des Ladens geschützt, er spielt es ja weiter. Ein
neues Sample, das nur an seiner Stelle passen würde, wird deshalb abgelehnt. Am Gerät ist nichts davon geprüft.

Quelle: Messung (Emulator) 2026-12-09, Fälle oben

Gemessen im Emulator auf Korg rot und Hacktribe, Budget für zwei Samples zu 80000 Byte, vier Samples in der Datei:

- `swap:a_full_dsp_selection_switches_then_loads` und `swap:a_full_dsp_chain_switches_then_loads`: 500 und 501 bleiben bis
  zum ersten Sequenzende geladen, auch wenn einer der Parts stummgeschaltet ist. Erst nach dem Wechsel auf Pattern 1
  weichen sie für 502 und 503. Beide neuen Samples sind anschließend resident, die PCM stimmt und beide Parts sind spielbar.
- `swap:a_full_dsp_loads_a_stopped_pattern`: Das neue Pattern lädt im Stand 502 und 503 und bindet beide Parts neu.
- `swap:an_incomplete_live_pattern_does_not_starve_a_full_dsp_switch`: Dem laufenden Pattern fehlt bereits ein Sample,
  das neben seinen beiden geladenen Samples nicht passt. Dieser offene Auftrag hält den Wechsel zu einem anderen
  Pattern nicht auf. Nach dem Wechsel laden dessen zwei Samples mit richtiger PCM.
- `swap:a_full_dsp_keeps_a_voice_sample_until_native_cleanup_then_loads`: Eine native Stimme liest weiter 500, obwohl die
  Parts schon neue Samples anfordern. 500 bleibt mit unveränderter PCM geladen, bis die native Stimmenfreigabe gelaufen
  ist. Danach laden beide neuen Samples. Der Fall prüft die Bindung einzeln, weil der vollständige native Patternlader
  beim Wechsel selbst die Stimmen freigibt.

Vor der Korrektur blieben im Stand die tatsächlichen Parts auf 500 und 501 gebunden, obwohl die Live-Liste in `PROT`
bereits 502 und 503 enthielt. `ce_part` schützte damit die alten Samples unbegrenzt. Beim Spielen hielt schon
`ce_pattern` die alten Samples fest; `REQ` blieb auf dem Ziel und der Wechsel kam nicht. Jeweils nach sechs Sekunden
Emulatorzeit waren nur 500 und 501 resident. Die native Bindung eines fehlenden Samples setzt die Part-Art auf 254,
also stumm; die Veröffentlichung und erneute Part-Aktualisierung machen es anschließend spielbar.

`AUX + A_BLOCKED` merkt das Wechselziel, dessen Vorbereitung ein Platzmangel beim Patternladen blockiert. Das gilt auch,
wenn schon ein Sample des laufenden Patterns fehlt.
Nur das gemerkte Ziel darf die Bereitschaftsprüfung
mit fehlenden Samples verlassen. Eine neue bestätigte Auswahl und jede Patternbindung löschen den Merker. Die Prüfung
auf belegte Stimmen in `can_evict_prepared` gilt unverändert. Ein DSP-Transportfehler und ein fremder Kartenbesitzer
werden weiterhin vor der Prüfung dieses Merkers abgefangen. Am Gerät ist dieses Verhalten noch nicht geprüft.

Ein Sample ohne Platz hält die anderen nicht auf (gemessen im Emulator, Korg rot und Hacktribe): Findet `place` für einen
Slot keinen Platz am Stück, auch wenn alles Verdrängbare ginge (`AUX + A_ROOM` = 1), geht `pick` zum nächsten benötigten Slot
in `PROT` weiter (`pick_install` in `SEEK_CODE`). Die übrigen Samples des laufenden Patterns und die des Wechselziels laden
also weiter. Fall `swap:a_sample_without_room_does_not_hold_back_the_others`: Pattern 0 mit 500 und 501 (je 80000 Byte),
Pattern 1 mit 502 (600000 Byte), 503 (700000 Byte) und 512, Budget 1245184 Byte. 503 passt neben 502 nie. 512 und 513 des
gewählten Patterns 2 laden, während Pattern 1 seine vier Takte spielt. Vorher versuchte jeder Schritt wieder 503, und nichts
dahinter lud, solange Pattern 1 lief.

Mit 503 bei 700000 Byte passt 503 neben 502 nie ins Budget, auch ohne 500 und 501; der Fall prüft so weiter das Überspringen.
Bei 600000 Byte lädt 503 nach dem Wechsel (siehe [Verdrängen und Veröffentlichen](#verdrängen-und-veröffentlichen), Platzsuche).

Quelle: Messung (Emulator) 2026-12-14, Fall oben

## Wann geladen wird: Bereitschaft, Pausen, Rennen

Bereitschaft gegen Planung (gemessen im ARM-Modell und im Emulator):

- Ein Ziel ist bereit, wenn jeder benötigte Nutzerslot, den der Swap laden kann, als aktiv im DSP gefunden wird oder der Allocator den Platzmangel vor dem Wechsel gemeldet hat. Ein Slot, der in der Datei fehlt (gelöscht oder nie auf der Karte) oder dessen Ladeauftrag gescheitert ist, hält den Wechsel nicht auf: der Wechsel kommt, der Part behält die Nummer und bleibt stumm, wie bei der Firmware ohne Swap. Eingebaute Klänge und leere Part-Einträge sind keine Ladeaufträge.
- Ohne gültigen Dateikopf hält jeder nicht residente Nutzerslot den Wechsel auf, weil dann nicht feststeht, was fehlt.
- Nach einem Kartenfehler (`MODE = 2`) lädt nichts mehr, Wechsel kommen sofort, nicht residente Slots bleiben stumm.
- Ein Seek- oder Lesefehler auf der Swap-Datei schaltet nicht sofort auf `MODE = 2`. FatFs behält einen Plattenfehler im Handle (`FIL + 7`), danach scheitert jeder weitere Aufruf darauf, auch wenn die Karte wieder liest. Der Swap schließt das Handle deshalb, verwirft den Auftrag ohne `FAILED`-Marke und öffnet die Datei beim nächsten Auftrag neu. Erst nach drei Fehlern ohne einen fertigen Auftrag dazwischen (`CARD_RETRIES`, Zähler `AUX + A_RETRY`) oder wenn das Neuöffnen scheitert, gilt die Karte als fehlerhaft.
- Ein gelatchter Transportfehler stoppt weitere Ladeaufträge, die Kette behält ihren letzten Wiederholungszähler. Ein gescheiterter Ladeversuch macht einen Slot nie spielbar.
- Mit einem DSP-Fehler verweigert die Bereitschaft auch residente, leere und nur mit Werkssamples belegte andere Patterns, das laufende bleibt. Gemessen im Emulator: Ohne diese Regel wechselt die Nummer von 0 auf 5 trotz DSP-Fehler. Vorhandene PCM beweist nicht, dass die Stimmen- und Parameterkommandos des neuen Patterns laufen können. Ein reiner Kartenfehler bleibt davon getrennt.

Quelle: Messung 2026-10-27/sample-swap-1-4, Messung 2026-10-29/sample-swap-wartepfade

Pausenregeln (hergeleitet, mit erzeugten ARM-Tabellen gemessen):

- Ladeabschnitte laufen auf jeder Seite ohne offenes Fenster in einem der Sequencer-Zustände 0 bis 5, auch in GLOBAL, DATA UTILITY und im BLECH-Menü. Der Cache bleibt dabei erhalten, ein Pattern-Wechsel aus einem Menü heraus kommt wie auf der Hauptseite.
- Das Wertefenster, das ein Regler öffnet, zählt nicht als Fenster: das OSC-Fenster mit dem Sample-Namen (erstes Wort `0xC00E34F0`) und das eines Parameters (`0xC00E3538`) lassen den Swap weiterladen. Gemessen im Emulator, Hacktribe und Korgs Original rot: OSC-Regler bei gestopptem Sequencer auf ein Sample mit 200 KB, das Part spielt es nach 0,68 bis 0,75 s, das Fenster ist dann noch offen. Pausiert das Wertefenster den Swap, sind es 2,5 bis 3,2 s, weil der Auftrag erst nach dem Schließen etwa 2 s nach der letzten Drehung weiterläuft. Jedes andere Fenster pausiert weiter, etwa das Sampling-Fenster (`0xC00E3AA8`) und jede Abfrage. Fall `swap:the_osc_value_window_does_not_pause_the_load` in `tools/emu/swap_cases.py`.
- Die Sample-Seiten (SAMPLE EDIT 37 und 38, Import-Browser 39, das aus ihnen geöffnete BLECH-Menü), Fenster (Sampling, jede Abfrage), die Seite, die sich den Arbeitspuffer der Firmware geholt hat, Aufnahmezustand 11 und das Transportmerkmal `+0x312` pausieren Aufträge und verwerfen den Cache. Ausnahme: SAMPLE EDIT lädt das Sample, das seine Sample-Wahl zeigt (siehe [SAMPLE EDIT](#sample-edit-zeigt-jedes-sample-der-datei)). Geprüft wird vor jedem Abschnitt und nach Kartenlesen, DSP-Transfer und Deskriptorkopie. Ein verworfener Auftrag bekommt keine fertige Cache- oder DSP-Belegung, seine Generation ändert sich beim Pausieren einmal.
- Das Pausieren behält den zuletzt beobachteten PLAY-Zustand. Sonst würde die Rückkehr von einer Sample-Seite einen neuen Füllstart auslösen.

Abspielen vor Laden (gemessen im Emulator, Hacktribe rot, develop `bd6819e5`):

- Ein Patternwechsel, am Sequenzende (`0xC0079AA8`) wie in der Kette (`0xC0079A98`), schickt "Pattern laden" (Befehl 0, `0xC004A8E4`) über `0xC002D5D8` an den CommandTask. Derselbe Task führt auch den Ladeschritt des Swaps aus. Solange der Schritt läuft, wartet das neue Pattern.
- Vorher lief ein Schritt bis zum Budget von 15 ms weiter und ein Stück war 64 KiB groß; beim Vorauslesen der Nachbar-Patterns dauerten einzelne Schritte bis 175 ms. Gemessen: "Pattern laden" kam 117 und 178 ms nach dem Wechsel, ohne laufenden Schritt nach 0,2 bis 3,6 ms. Das ist der Hänger beim Wechsel, auch wenn alle Samples der Kette schon im DSP liegen.
- Jetzt prüft der Schritt vor jedem Arbeitsteil, ob im Ring des CommandTask (`[[0xC034057C] + 8]`, Kopf `+8`, Ende `+0xC`, 64 Einträge) eine andere Nachricht wartet, und hört dann sofort auf. Der Rahmen schickt den nächsten Schritt wie bisher. Während der Sequencer spielt (Transport 1), ist ein Stück 16 KiB statt 64 KiB groß, ein Arbeitsteil hält den Task also nur kurz. Im Stand bleibt alles wie vorher.
- Prioritäten der Tasks (`docs/hintergrund/skript-laufzeit.md`): CommandTask 6, Kartentreiber 5, VoiceTask 7. Der Ladeschritt verdrängt also weiter die VoiceTask, solange er rechnet. Ein Absenken unter die VoiceTask ist nicht gebaut.
- Preis: das Vorauslesen beim Abspielen wird langsamer, im Fall unten 5,6 MB statt 8,9 MB in derselben Zeit. Für ein
  Absenken unter die VoiceTask fehlt Code-Platz: die Bereiche des Swaps sind fast voll (siehe "Code-Platz danach").

Fall: `swap:a_switch_load_does_not_wait_behind_the_read_ahead` (Kette 0 und 1, Nachbarn 2 und 249 mit zwölf Samples zu 1 MB, Kartenmodell nahe dem Gerät).

Anzeige beim Laden (Emulator): Solange ein gewähltes Pattern auf Samples wartet, zeigt die untere Zeile der Hauptseite statt des Pattern-Namens, wie viele seiner Samples schon im DSP liegen, zum Beispiel `NEXT:002 1/3`. Gezählt werden nur Samples, die der Swap laden kann. Sind alle da, steht wieder der Name. Dieselbe Zahl steht als Zähler oben links auf der Hauptseite (`1/3`, in der Schrift der unteren Zeile, links neben dem Tempo, wo die Hauptseite sonst nichts zeigt): bei einem gewählten Pattern für dieses, sonst für das Pattern, das läuft, solange dessen Samples noch laden, etwa nach einem Wechsel bei STOP. Er wird nur auf der Hauptseite ohne Fenster gezeichnet, nie in einem Menü, und verschwindet, wenn alles geladen ist. Aus dem Rahmen der Firmware gezeichnet kostet er im Emulator rund 16 000 Befehle je Sekunde, solange er zählt, und rund 360 je Frame sonst (gemessen, `tools/emu/swap_cases.py`).
- Ein vorübergehend voller DSP markiert den Zielslot nicht als fehlerhaft, das Pattern bleibt aktiv und der Auftrag kann später erneut laufen. Ein Protokollfehler bleibt gesperrt.

Quelle: Messung 2026-10-28/sample-swap-stimmen

Takt der Ladeschritte (im Code gelesen, im ARM-Modell und im Emulator gemessen):

- Der Bildschritt der UI-Task (25 Hz) schickt je Bild höchstens eine Nachricht, `ss_step` arbeitet sie in der Command-Task ab. Ein Schritt lädt Stücke von 64 KiB, bis sein Zeitbudget verbraucht ist; das laufende Stück macht er fertig.
- Im Transportzustand 0 (Stop) ist das Budget ein Bild, 40 ms (`BUDGET_STOPPED`). Der Schritt reicht dann über das nächste Bild, dessen Nachricht wartet schon, und die Schritte eines Ladevorgangs schließen ohne Pause an. Andere Kommandos der Command-Task kommen zwischen zwei Schritten an die Reihe.
- In jedem anderen Zustand (Play, Pause, Aufnahme) ist das Budget 15 ms (`BUDGET`). Ein Stück von der Karte zum DSP dauert länger, also geht ein Stück je Bild, der Rest des Bildes bleibt frei. Die Schutzsuche (`protection_scan`) rechnet in jedem Zustand mit 15 ms je Schritt.
- Gemessen im Emulator, Sequencer steht, Kartenmodell nahe dem Gerätedurchsatz (`mmc_irq_ns` 10000, rund 5 MiB/s), Dauer eines Ladevorgangs vom Beginn der Vorbereitung bis zum Ende des letzten Stücks, Sample von 1 MiB: 610,5 ms mit 15 ms Budget, 372,0 ms mit einem Bild (Cluster 32 KiB); 655,8 und 472,3 ms bei Clustern von 4 KiB. Die Pausen zwischen den 16 Stücken waren zusammen 242,4 und 193,2 ms, mit einem Bild 0. Ein Sample von 293 KiB: 161,5 bis 163,0 auf 113,2 bis 118,6 ms (32 KiB), 166,7 bis 204,3 auf 138,3 bis 156,2 ms (4 KiB). Samples bis 64 KiB (ein Stück) bleiben gleich (34,0 und 34,5 ms), 24-Bit-Samples fast (113,8 und 111,0 ms): ihr Lesestück von 96 KiB füllt das Bild schon.
- Mit dem Standard-Kartenmodell des Emulators (rund 640 KiB/s) ist der Unterschied nicht zu sehen: dort dauert ein Stück länger als ein Bild.
- Nicht am Gerät gemessen: die Ladezeit, und ob die dichtere Folge der 64-KiB-Blöcke zu hören ist, wenn bei stehendem Sequencer Pads gespielt werden (ein einzelner Block: siehe [Fallen der Gerätemessung](#fallen-der-gerätemessung)).

Quelle: Messung (Emulator) 2026-12-03, je Kartenaufbau ein Lauf vorher und nachher; ARM-Modell: `StepContext` in `tools/patch/test_sample_swap.py`

Sprung zum Slot (im Code gelesen, im ARM-Modell und im Emulator gemessen):

- FatFs in 2.02 hat keinen Schnellsprung. `f_lseek` (`0xC009E404`) läuft die Clusterkette ab, vom Dateianfang, wenn das Ziel vor der aktuellen Stelle liegt: ein Aufruf von `get_fat` (`0xC009C5E4`) je Cluster, bei Bedarf mit einem FAT-Sektor von der Karte.
- Der Swap merkt sich je Slot den Offset und den Cluster, auf dem ein Sprung endete (`ANCHOR`, 8 Byte je Slot, `0xC3FFD000`). Der Namensdurchgang beim Start (`names_read`) springt jeden indizierten, nicht geladenen Slot ohnehin an und trägt ihn dabei ein, jeder Sprung des Swaps ebenso. Liegt der Slot noch am gemerkten Offset, setzt `slot_seek` Dateizeiger und Cluster vor dem Aufruf von `f_lseek`: Der läuft dann keine Kette ab.
- Die Tabelle gilt für eine Datei, so wie ein Mount der Karte sie sieht. Geprüft werden drei Werte: der erste Cluster der Datei (Dateiobjekt `+0x10`), der zuletzt vom Mount vergebene Cluster (`last_clust`, FATFS-Objekt `+0xC`, jede neue oder gewachsene Datei verschiebt ihn) und die Mount-Nummer (Dateiobjekt `+4`). Weicht einer beim Öffnen oder beim Namensdurchgang ab, beginnt die Tabelle leer (`anchor_for`). Ein Bibliotheksstart gibt sie frei.
- Folgen: Ein Speichervorgang, der die Datei verlängert, leert die Tabelle, der Namensdurchgang am Ende der Transaktion füllt sie neu. Schreibt die App über USB an der Besitzprüfung vorbei (siehe [Offene Schutzlücken](#offene-schutzlücken)), gilt die alte Tabelle ab dem nächsten Öffnen nicht mehr. Auch eine fremde Datei, die Cluster bekommt, leert sie: Das kostet nur Zeit, die Sprünge laufen dann wie ohne Tabelle und tragen sich neu ein.
- Gemessen im Emulator (`case_slot_anchor` in `tools/emu/swap_cases.py`, zerstückelte Datei, Cluster 512 Byte, 10 Samples): erster Ladevorgang von vier Slots mit 0 Aufrufen von `get_fat` im Sprung, PCM im DSP gleich der Datei. Ohne Eintrag waren es für dieselben Slots 1270, 166, 1113 und 325 Aufrufe.
- Gemessen im Emulator: Beim ersten Start auf einer frischen Karte legt die Firmware Ordner an (5 Cluster-Vergaben nach dem Namensdurchgang). Die Tabelle ist danach leer, die ersten Ladevorgänge laufen wie ohne sie. Ab dem zweiten Start derselben Karte gilt sie.
- Hergeleitet, nicht ausgeschlossen: Alle drei Werte bleiben gleich, obwohl die Kette anders ist. Dafür muss die Datei im selben Mount neu angelegt werden, wieder am selben ersten Cluster beginnen, und die letzte Vergabe muss am selben Cluster enden wie vorher. Der Sprung läse dann an falscher Stelle; `parse` lädt nur einen Datensatz, der die Nummer des Slots trägt.
- Nicht am Gerät gemessen: die gesparte Zeit je Ladevorgang, und ob auf einer eingerichteten Karte nach dem Start noch etwas Cluster vergibt. Die Ladezeit wurde auch im Emulator nicht neu gemessen (die Messläufe starten auf einer frischen Karte).
- Code-Platz danach: In den alten Bereichen des Swaps sind zwischen 4 und 64 Byte frei. Die Routinen der Tabelle (`slot_seek`, `anchor_for`, `anchor_empty`) liegen deshalb in einem eigenen Bereich `SEEK_CODE`, `0xC01F6000` bis `0xC01F7000`, am Ende der 128 KiB, die im Abbild für Code frei sind (in Korgs rotem 2.02 und in Hacktribe `FF` geprüft); dort sind nach der Kartensperre (siehe [Karte zwischen Swap und Runtime](#karte-zwischen-swap-und-runtime)), der Platzprüfung (siehe [Kein Platz](#kein-platz-not-enough-space)) und der Platzsuche (`place`, `fit`, `place_side`, `victim_at`, siehe
[Verdrängen und Veröffentlichen](#verdrängen-und-veröffentlichen)) noch 1316 Byte frei. Zwischen dem Transportcode und `NO_SAVE_CODE` (`0xC0189C80` bis `0xC0189D00`) liegen 128 Byte ungenutzt.

Quelle: Messung (Emulator) 2026-12-03, `case_slot_anchor`; ARM-Modell: `test_a_seek_to_a_slot_starts_at_the_cluster_its_last_seek_ended_on`, `test_the_kept_clusters_hold_for_one_file_as_one_mount_laid_it_out` und `test_the_pass_over_the_names_keeps_each_slots_cluster` in `tools/patch/test_sample_swap.py`

Rennen beim Start (gemessen im ARM-Modell, alle Fälle schlugen vor der Korrektur fehl):

- Beide Auftragsstarter nehmen ihre Generation vor der Cache-Suche und vor dem Parseraufruf. Nach einem Generationswechsel brechen sie ab, bevor sie einen Slot als gescheitert markieren oder etwas veröffentlichen. Ohne diese Reihenfolge gilt ein alter Cache-Zeiger nach einer Invalidierung während der Platzsuche als Auftrag der neuen Generation.
- Das Datei-Handle behält die Generation seines Öffnens. Die nächste Generation schließt und öffnet es neu. Sonst würde ein älteres Handle als neues markiert.
- Die Datei-Routine liegt im zweiten statt im dritten reservierten Codebereich, kein zusätzlicher RAM.
- Ältere schreibende Messwerkzeuge verweigern ihren Arbeitsbereich auch bei `MODE = 2`. Der Fall lief nicht am Gerät.
- Generationsprüfungen vor dem Schreiben aus dem Zwischenpuffer, nach einem Block und nach der Deskriptorkopie. Das erlaubt keine Aussage über DMA oder beliebige Unterbrechungen im Block.

Quelle: Messung 2026-10-27/sample-swap-1-4

## Karte zwischen Swap und Runtime

FatFs und Korgs Kartentreiber haben keine Sperre. Der Swap liest und schreibt `e2sSample.all` im CommandTask (Priorität 6), die Kartennutzer der Runtime laufen im UI-Task (Priorität 4): Speicher der Plugins (`script_store.s`), `korg.file` (`script_data.s`, `script_file.s`), Bildbetrachter (`script_media.s`), BLECH-Menü (`script_menu.s`, Einstellungsdatei, Plugin-Liste, Export, Startbild) und die FX-Sammlung (`fx_card.s`). Ruft der UI-Task FatFs, während ein Swap-Lesen auf die Karte wartet, setzt die Plattenfunktion `0xC003FC64` den Anfragezeiger des Treibers (`0xC031BEC0` +8) neu, und der `SDCardDriverTask` hält mit der Assertion `SDCardDriver.cpp` Zeile 465 an.

- Jeder FatFs-Aufruf der Runtime geht über `card_call` (`tools/patch/script_card_gate.s`). Zwei Marken in den Bildschirmwörtern des Swaps erlauben einen Aufruf zur Zeit, wie FatFs in seiner reentranten Fassung je Aufruf sperrt: `AUX + 172` hält `"SWPC"`, solange der CommandTask die Karte hat, `AUX + 176` hält `"CARD"`, solange ein anderer Task in einem Aufruf ist.
- Ein anderer Task setzt `"CARD"` und sieht dann `AUX + 172` an. Hält der CommandTask die Karte, nimmt er die Marke zurück, schläft 1 ms (Schlafroutine des Systems) und versucht es neu. Beim Warten hält er also nie seine Marke.
- Eine Swap-Runde (`ss_round` in `SEEK_CODE`: erst das Speichern aus SAMPLE EDIT, dann der Schritt) setzt `"SWPC"` für die ganze Runde und sieht dann `AUX + 176` an. Hat sie den UI-Task mitten in einem Aufruf unterbrochen, lässt sie die Runde aus und löscht `POSTED`, der nächste Rahmen schickt sie wieder. Die Runden schickt der Rahmenhaken des UI-Tasks (`ss_frame`); wartet der UI-Task in `card_call`, kommt nach der laufenden Runde keine neue.
- Ruft die Runtime FatFs aus dem CommandTask außerhalb einer Swap-Runde, setzt der Aufruf `"SWPC"` nur für sich und wartet, solange `"CARD"` steht. Innerhalb einer Swap-Runde laufen sie durch. Vor dem Start des Schedulers (`0xC06A2928` = 0) läuft jeder Aufruf durch: dort kehrt die Schlafroutine nie zurück.
- Hält `"SWPC"` länger als 2 s (Rest eines Neustarts mitten in einer Runde), gilt es als übrig, wird gelöscht und der Aufruf läuft.
- Die blaue hat keinen Swap: dort springt `card_call` direkt in die Funktion (`script_card_gate_none.s`).
- Die Ordner von `KORG/blechtribe` nach dem Start (`mg_frame_later`, UI-Task) gehen ebenso über `card_call`, siehe [Unterordner und rote Sicherung](../messungen/2026-11-09-unterordner-rote-sicherung.md).
- Verworfen: die Ordner in den CommandTask verlegen. Das verschiebt das Rennen nur: Plugins rufen FatFs aus dem UI-Task,
  und `plugin_api38_cases` stand dann auf rot, Hacktribe und Hacktribe blau an `SDCardDriver.cpp` Zeile 465 (CI und
  lokal, PR #892). Darum bleiben alle Aufrufer in ihrem Task, und die Sperre sitzt an jedem FatFs-Aufruf.
- `card_call` hält nur ganze FatFs-Aufrufe der Runtime auseinander, nicht Korgs eigenen Code, etwa den Dateibrowser von IMPORT SAMPLE im UI-Task (dort wartet der Swap ohnehin, Bildschirme 37 und 39) und Korgs Import, den das Vorhören im CommandTask ruft (`preview_command`).
- Darunter sitzt die Treibersperre (`tools/patch/script_card_lock.s`), auf allen Firmwares, auch auf der blauen: die beiden Einstiege, die dem Treiber eine Anfrage geben (Lesen und Schreiben `0xC003FC64`, Karteninit `0xC003FD38`, blau `0xC003A89C` und `0xC003A970`), verzweigen in sie. Ein Task zur Zeit stellt seine Anfrage, weckt den `SDCardDriverTask` und wartet auf ihn; ein anderer schläft 1 ms und versucht es neu. Das deckt jeden Kartennutzer, Korgs eigene in jedem Task eingeschlossen. Zwei Wörter bei `CARD_LOCK` (`0xC018FEF8`): `"LOCK"`, solange gehalten, dann der Task. Derselbe Task kommt ohne neue Sperre durch, vor dem Scheduler und mit gesperrten Interrupts läuft ein Aufruf durch.
- Die Treibersperre ist die innerste: wer sie hält, wartet nur auf den `SDCardDriverTask`, nie auf eine andere Sperre. `card_call` nimmt seine Marken vor dem FatFs-Aufruf, also vor ihr. Eine Verklemmung zwischen beiden gibt es darum nicht. `card_call` bleibt trotzdem nötig, weil ein FatFs-Aufruf aus mehreren Anfragen besteht und das Fenster des Volumes teilt.

Quelle der Treibersperre: Messung im Emulator, `card_error_cases.py` Fälle `two_card_users_read` und `two_card_users_init` (der UI-Task liest 256 Blöcke, der nächste Task, der schlafen geht, wird stattdessen in den Treiber geschickt). Ohne Sperre auf Hacktribe, rot und blau `SDCardDriver.cpp` Zeile 465, mit ihr keine Assertion und beide Lesungen richtig. Am Gerät nicht gemessen.

Quelle: Messung im Emulator, `swap_cases.py` Fall `ui_card_call_not_alongside_a_swap_read` (langsame Karte, ein Part auf einem Sample, das der DSP nicht hat, das Schreiben einer `korg.file`-Datei genau dann, wenn der Schritt beginnt). Ohne die Sperre auf rot und Hacktribe die Assertion `SDCardDriver.cpp` Zeile 465, mit ihr steht die Datei auf der Karte und das Sample ist geladen. Am Gerät nicht gemessen.

## Verlorene Benachrichtigung und neue Zielwahl

Gemessen im Emulator: Ging die Swap-Benachrichtigung absichtlich verloren, bleibt ein einfacher `POSTED`-Merker für immer stehen und der Ladeauftrag läuft nie wieder an. Deshalb zählt ein Ablaufzähler, der Bildschritt benachrichtigt nach 50 Aufrufen erneut (25 Hz, rund 2 s, gemessen 1,99 s Emulatorzeit). Solange kein Platzmangel vorliegt, bleibt bis zum Laden das alte Pattern. Erst der Beginn von `ss_step` bestätigt, dass eine Nachricht angenommen wurde, nicht der Rückgabewert des nativen Nachrichtenaufrufs.

Ein gescheitertes Ziel blieb nach einer neuen, bestätigten Patternwahl als alter Auftrag eingetragen. Der Haken bei `0xC008205C` läuft, nachdem der native Wähler die Auswahl angenommen und seine Felder gesetzt hat. Nur im aktiven Swap-Modus löst er einen alten Auftrag samt Fehlermarker. Das Auswählen des laufenden Patterns verwirft damit das alte Ziel, eine neue Wahl geht wieder über den normalen Lade- und Bereitschaftsweg. Cache-Generation und vorhandene PCM bleiben. Abgelehnte native Auswahlen und der Karten- oder DSP-Fehlermodus benutzen den Haken nicht.

Quelle: Messung 2026-10-29/sample-swap-wartepfade

Eine Auswahl, die das Sequenzende abgelehnt hat, wartet in `REQ` und gewinnt gegen die Chain: `ss_gate_chain` hält den Chain-Schritt, solange `REQ` ein anderes Pattern nennt. So verhält sich auch die Firmware ohne Swap (gemessen im Emulator, Modus 0: das laufende Pattern 1 kam vor dem Chain-Ziel 2). Ohne den Halt startete die Chain ihr Ziel und überschrieb die Auswahl.

Quelle: Messung (Emulator), Fall `swap:a_pending_selection_wins_over_the_chain`

## Start: EXIT, Journal, Kartenfehler

EXIT beim Einschalten muss vor der Journal-Wiederherstellung entschieden werden. Gehaltenes EXIT führt zum nativen Öffnen und bleibt bis zur Rückgabe in Modus 0, auch wenn die Taste beim Öffnen der Sammlung losgelassen wird. Eine frühe EXIT-Prüfung ohne festgehaltene Entscheidung erreichte Modus 1, übersprang die Wiederherstellung und ließ das beschädigte Journal liegen (ARM-Fall und native Probe reproduzieren das). Der Lader schließt weiter einen offenen Swap-Leser und beachtet einen gespeicherten DSP-Fehler. Gemessen im Emulator. Der Test braucht eine Sammlung über dem verkleinerten Swap-Schwellwert, eine kleine Datei zeigt den Fehler nicht.

Der Kartenfehlermodus (Modus 1 und 2) gilt in beiden Part-Haken gleich:

- Ein gesetzter DSP-Fehler verweigert die native Aktualisierung vor jeder Auswahl und schreibt nichts an den DSP-Port.
- Bei intaktem DSP bleiben Werkssamples, leere Plätze und bereits geladene Samples nutzbar.
- Ein indizierter, nicht geladener Platz bleibt gesperrt, auch ein Werks-Platz aus der Datei.

Gemessen im Emulator: Werksplatz 400 und geladener Platz 500 gehen, nicht geladener Platz 501 wird verweigert. Mit DSP-Fehler werden alle drei verweigert.

Der native Namensvergleich liest das gemessene Namensfeld, nicht die festen Kopfdaten am Anfang des Namensrecords.

Quelle: Messung 2026-10-29/sample-swap-exit-parts

Nach einem Kartenlesefehler bleibt das Merkmal "unsicher" im Dateibesitz (`FILE_OWNER + 8`) bis zum nächsten Abschluss stehen. `ready` sperrt deshalb nur, solange zugleich ein Besitz gehalten wird. Patterns, deren Samples geladen sind, bleiben danach wechselbar (gemessen im Emulator, Fall `swap:a_card_error_still_lets_loaded_patterns_switch`, vorher wurde jeder Wechsel verweigert).

Karte gezogen und wieder gesteckt: FatFs' `f_close` auf ein Handle von vor dem Ziehen liefert für immer 9 (`FR_INVALID_OBJECT`). `close_reader` nimmt 9 als geschlossen. Vorher scheiterten danach Speichern, Import und Löschen mit Fehler 4 bis zum Neustart (gemessen im Emulator, Fall `swap:a_card_put_back_still_saves`).

`parse` verlangt, dass der Deskriptor des Datensatzes den angefragten Slot nennt. Zeigt der Index von 501 auf den Datensatz von 503, wird 501 als gescheitert markiert und nicht geladen (gemessen im Emulator, Fall `swap:a_record_of_another_slot_is_not_loaded`).

Ein kaputter Eintrag kostet nur seinen eigenen Slot. Der Start prüft vom Index nur den Dateinamen am Anfang; ein Datensatz, den das Dateiende abschneidet, oder ein Indexeintrag hinter dem Dateiende lässt beim Namensdurchlauf nur diesen Slot aus, die übrigen bekommen ihre Namen und laden bei Bedarf, so wie Korgs eigener Lader an so einem Eintrag vorbei weiterlädt. Vorher brach der Durchlauf die ganze Datei ab und der Swap ging in Modus 2: außer den Samples des ersten Patterns lud keines mehr, der OSC-Drehgeber übersprang sie alle. Ein Lesefehler mitten in der Datei bricht weiter ab. Gemessen im Emulator, Fälle `swap:a_cut_entry_fails_only_its_slot` und `swap:a_behind_entry_fails_only_its_slot`.

## Part-Auswahl und OSC-Drehgeber

Mit Swap (Modus 1) zeigt der OSC-Drehgeber jedes Sample, das einen Indexeintrag in der Datei hat, ob es im DSP liegt oder nicht. Ausgenommen sind nur Slots, deren Laden gescheitert ist (`FAILED`). Wählt der Regler ein ungeladenes Sample, lädt der Swap es nach, und der Part spielt das alte Sample weiter, bis die PCM vollständig übertragen und veröffentlicht ist (siehe unten, "Part-Auswahl wartet auf PCM"). Gemessen im Emulator:

- Fall `swap:osc_selects_indexed_unloaded_samples_and_skips_empty_slots` (fünf Einträge 500, 501, 503, 504, 505, Lücke bei 502, kleines Budget, nur 500 geladen): der Regler wählt 501, 503 und zurück 501, jedes Mal mit der PCM aus der Datei und dem Dateinamen. Der leere Slot 502 wird übersprungen, die Datei bleibt unverändert.
- Fall `swap:osc_keeps_the_previous_part_until_pcm_is_ready`: der Part übernimmt 501 und 503 erst, wenn sie geladen sind.
- Fall `swap:osc_skips_a_failed_slot` (Slots 500, 501, 503, 504, 501 als gescheitert markiert): OSC +1 von 500 landet auf 503.
- Fall `swap:osc_reaches_unloaded_samples_after_a_disk_error_on_the_swap_file` (wie oben, beim ersten Seek steht ein Plattenfehler im Handle): der Regler wählt 501, 503 und zurück 501, Modus bleibt 1, kein Slot gescheitert. Ohne das Neuöffnen ging der Swap auf Modus 2, 501 war gescheitert und OSC +1 von 501 sprang auf Slot 0, an allen ungeladenen Samples vorbei.

Am Gerät gemessen (rot, Hacktribe-Basis, Test-VSB von develop 741ccf71, Bibliothek über 25 MiB mit 255 Einträgen): Modus 2, nur 10 der 255 Einträge im DSP, Slot 554 gescheitert, Dateibesitz "unsicher". Das Datei-Handle des Swaps hatte Fehler 1 (`FR_DISK_ERR`) gespeichert, Dateizeiger 0 und Cluster gleich Startcluster: der Rückwärts-Seek für 554 war beim ersten FAT-Lesen gescheitert. Danach übersprang der OSC-Drehgeber jedes ungeladene Sample. Warum die Karte dieses eine Mal nicht las, ist nicht geklärt.

So geht es: Der Haken `ss_choice` umschließt den Auswahlaufruf des nativen Iterators und behält dessen Ergebnis. Nur wenn der native Weg einen Slot ablehnt, darf im Swap-Modus 1 ein Swap-Platz (`swap_slot`, siehe [Werks-Plätze aus der Datei](#werks-plätze-aus-der-datei)) mit vorhandenem Indexeintrag gewählt werden, der nicht als gescheitert markiert ist. Der Haken liest nur den Index. Andere Modi, Werkssamples ohne Indexeintrag, leere und ungültige Slots behalten den nativen Weg. Die Part-Sperre verweigert die Übernahme, bis die PCM vollständig übertragen und veröffentlicht ist.

Ohne Swap (Korgs Original, oder Modus 0 nach gehaltenem EXIT) überspringt der OSC-Drehgeber ungeladene Slots. Gemessen im Emulator mit dem nativen Iterator ohne Haken (sechs indizierte Slots 500 bis 505, kleines Budget, nur 500 geladen): Der Iterator `0xC0040D50` sucht ab `r0` einschließlich in Richtung `r1` (plus oder minus eins) mit Umlauf über die logischen Nummern 0 bis 998. Der Aufruf bei `0xC0040DB4` übergibt den nativen Importschlüssel an `0xC004E3CC`. Die Funktion löst die Zuordnungstabellen auf und liest bei `0xC004E3E0` das Geladen-Flag `META + 11`. Null führt über `0xC0040DBC` zum nächsten Kandidaten. Im normalen OSC-Pfad folgt kein Kategoriefilter, die getrennte Kategorie-Navigation ist nicht geprüft. Der Namenscache zeigt beim übersprungenen Slot weiter `Sample502` statt des Dateinamens.

Part-Auswahl wartet auf PCM (gemessen im Emulator): Verlangt ein Part, der Slot 500 spielt, den ungeladenen Slot 505, übernimmt der native Aktualisierer die neue Nummer vorzeitig und die Spielart bleibt nach dem Nachladen ungültig. Der Patch erzwingt diesen Ablauf: gewünschte Auswahl 505 setzen, Aktualisierer aufrufen, tatsächliche Auswahl 500 während des Ladens behalten, PCM übertragen und Tabellen eintragen, genau die wartenden Parts nachziehen, tatsächliche Auswahl 505 mit gültiger Spielart prüfen. Die Haken bei `0xC0099FFC` und `0xC0099D88` sichern den äußeren Aktualisierer und direkte Aufrufe der Bindung. Leere und nicht indizierte Auswahlen behalten ihr natives Verhalten. Ein gesperrter DSP-Transport veröffentlicht keine neue Part-Bindung.

Quelle: Messung 2026-10-30/sample-swap-oszillator, Messung 2026-10-28/sample-swap-stimmen

## SAMPLE EDIT zeigt jedes Sample der Datei

Die Sample-Wahl auf der ersten Seite von SAMPLE EDIT (Bildschirm 38) blättert mit dem Rad nur über Plätze, für die der Firmwaretest `0xC007DEAC` "belegt" meldet. Der Test liest das Geladen-Flag `META + 11`. Seit der Start nur die Samples des laufenden Patterns lädt, blieb das Rad deshalb auf diesen wenigen Samples stehen, alle anderen der Datei waren in SAMPLE EDIT nicht zu erreichen, auch nicht zum Löschen (Meldung aus der Beta: ein kaputtes Sample 504 war nicht wählbar).

Aufbau (im Code gelesen, im Emulator gemessen, gleiche Bytes in Korgs rotem 2.02 und Hacktribe 2.02):

- Die Wahl fragt den Test an neun Stellen: in der Suche nach dem nächsten (`0xC007DF24`) und dem vorigen belegten Platz (`0xC007DFA8`, je zwei Aufrufe), in den drei Rad-Handlern (`0xC007E4E4`, `0xC007E778`, `0xC007EC74`; die erste Seite von SAMPLE EDIT ist `0xC007EC74`), beim Einstieg (`0xC007F208`) und beim Zeichnen des Platzes (`0xC007E024`, der sonst statt eines leeren Platzes den nächsten belegten zeichnet).
- Der Haken `ss_pick_used` ersetzt diese neun Aufrufe: erst der native Test, sagt der nein, zählt im Swap-Modus 1 jeder Platz mit Eintrag im Dateikopf (`indexed`) als belegt, auch ein gescheiterter. DRAWN WAVE auf 498 und das Ei auf 499 behalten die Antwort der Firmware.
- Die Sample-Seiten pausieren den Swap (siehe Pausenregeln). Ausnahme: auf Bildschirm 38, und im BLECH-Menü, das von dort geöffnet ist, darf er arbeiten, solange der gezeigte Platz (`[0xC0345A08] + 0x3FC`) ein Sample ist, das er noch laden muss (`needs`: im Kopf, nicht gescheitert, nicht im DSP). SAMPLE EDIT setzt alle 16 Parts des laufenden Patterns auf diesen Platz, `pick` findet ihn dort. Auch das Transportmerkmal `+0x312`, das Bildschirm 38 setzt, hält ihn dann nicht auf (`so_flag`). Von diesem Sample liegt noch keine Zeile im DSP, die bearbeitet sein könnte; früher bearbeitete Zeilen behalten ihre Signatur und bleiben.
- Ein Platz, dessen Datensatz kaputt ist, steht in der Liste, sein Laden scheitert (`FAILED`), der Swap bleibt in Modus 1. DELETE SAMPLE löscht ihn aus der Datei. Ein Kopfeintrag, der hinter das Dateiende zeigt, lässt die Kopfprüfung beim Schreiben scheitern: dann lehnt die Datei jedes Schreiben ab, auch das Löschen (nicht in diesem Haken gelöst).

Fall `swap:sample_edit_lists_and_loads_every_slot_of_the_file` (Slots 500 bis 507, Datensatz von 504 zerstört, kleines Budget, nur 500 geladen): das Rad läuft über 501 bis 507 und 500, jedes Sample außer 504 wird geladen, die PCM gleicht der Datei; 504 steht in der Liste und ist gescheitert, Modus bleibt 1, die Datei bleibt beim Blättern gleich. DELETE SAMPLE auf 504 setzt seinen Kopfeintrag auf 0, sonst ändert sich nichts. Zurück auf der Hauptseite lädt 500 wieder. Ohne die Haken blieb das Rad auf 500 (gemessen auf beiden roten Builds).

Quelle: Messung (Emulator) 2026-12-12

## Namen vor dem Laden

Gemessen im Emulator (Slots 501, 502, 504 und 999, intern 500, 501, 503, 998, nur 501 im Startpattern): Mit der Namenserweiterung liefert die native Namensabfrage die Namen der nicht residenten Samples, ohne deren Audio vorzuladen. Die 27 beobachteten Datei-Leseanforderungen überlappen keinen PCM-Bereich.

Aufbau (hergeleitet aus beiden Originalen und dem Patch):

- Katalog ist die vorhandene RAM-Namenstabelle `0xC047B080 + Slot * 0x20 + 12`, je 16 Byte. Importnummer, Kategorie und Belegung bleiben unverändert. Es gibt keinen zweiten RAM-Katalog.
- Reihenfolge beim Start: Kopf, PCM des aktiven Patterns, danach die Metadaten der übrigen indizierten Slots, vor dem Schließen der Startbibliothek. Der 4-KiB-Index wird vor dem Namensdurchlauf erneut gelesen und geprüft. Der Parser läuft mit der Probe `PREP=1` und endet vor dem Eintragen oder Übertragen von PCM.
- Die Veröffentlichung eines Namens prüft Generation und Residenz unter kurzer IRQ-Sperre, Dateioperationen laufen außerhalb dieser Sperre.
- Die native Namensabfrage `0xC0099788` verwirft Namen, wenn `0xC0099634` keine residente physische Zeile findet. Nur der Aufruf an `0xC00997CC` bekommt im Swap-Modus eine zusätzliche Prüfung des indizierten, nicht gescheiterten Slots.
- Die native Löschung `0xC004E558` lässt die Namenszeile stehen, ein Sicherungspuffer für Namen ist nicht nötig.
- Nach einer geprüften Dateiänderung werden die Namen nicht residenter Einträge neu gelesen, geladene und womöglich bearbeitete Namen bleiben.

Falle Phantomname: Bei leerem Index (große Datei, alte PCM-Blöcke, älterer nicht leerer Index im RAM) kopierte der alte Durchlauf den Index erst beim ersten belegten Slot. Die Namensabfrage zeigte dann einen Phantomnamen aus dem alten RAM-Katalog. Die native Probe reproduziert das. Der erneute Header-Read behebt es. Seek-, Read-, Kurzlese- oder Headerfehler schließen die Datei und sperren den Katalog. Ein gültiger leerer Index bleibt leer.

Falle Kurzlese: Der Originalparser lässt eine zu kurze Leseantwort mit Erfolgsstatus als gültigen Metadateninhalt weiterlaufen. Die Prüfung sitzt an den sieben Lesestellen des Metadatenteils: `0xC0035B3C`, `0xC0035BA4`, `0xC0035C08`, `0xC0035CF8`, `0xC0035DA8`, `0xC0035DE8`, `0xC0035E18`. Bei `PREP=1` muss die tatsächliche Länge der angeforderten entsprechen, sonst geht ein I/O-Fehler an den Parser. Ein schon gemeldeter nativer Fehler bleibt. Die zwei späteren PCM-Lesestellen gehören zum Ladebalken und bleiben unverändert.

Probe bei großer Bibliothek: Eine feste Wartezeit nach dem Start ist keine gültige Fertigmeldung mehr (Metadatenlesungen laufen, die Bedienseite ist nicht frei, PLAY wird ignoriert). Die Probe wartet begrenzt auf die freie Bibliotheksleihe und ein geschlossenes Fenster, dann PLAY. Bei gehaltener Dateileihe fragt die UI nach OSC-Rad-Drehen bereits den richtigen Namen von Slot 501 ab, der tatsächliche Slot bleibt 500, bis 501 geladen ist (Emulator, kein Displaytest).

Offen: Installation am Gerät, physischer Displaytest, zusätzliche Startzeit durch viele kleine SD-Lesungen.

Quelle: Messung 2026-11-06/sample-swap-namen

Zielwahl von IMPORT SAMPLE: Der Wähler (`0xC006A224`) zeigt neben der Nummer den Namen nur, wenn der Firmwaretest `0xC007DEAC` den Platz belegt meldet. Der Test liest das Geladen-Flag `META + 11`, also ob die PCM im DSP liegt. Im Swap-Modus 1 sah deshalb jeder Platz, dessen Sample nur auf der Karte liegt, leer aus, auch ein gerade auf die Karte importierter. Die Haken `ss_dest_used` (Aufruf bei `0xC006A2A4`) und `ss_dest_name` (Aufruf von `0xC007E2F0` bei `0xC006A2C4`, Code in `tools/patch/sample_names.py`) zählen einen Platz mit Indexeintrag, der nicht gescheitert ist (`loadable`), als belegt und nehmen seinen Namen aus der Namenstabelle. Geladene Plätze und die übrigen Aufrufer von `0xC007DEAC` bleiben beim nativen Weg; die Sample-Wahl von SAMPLE EDIT hat eigene Haken (siehe [SAMPLE EDIT](#sample-edit-zeigt-jedes-sample-der-datei)). Gemessen im Emulator auf beiden roten Builds: Werks-Platz 300 aus der Datei, die geladene 501 und die nicht geladenen 502 bis 504 zeigen ihren Namen, ein frisch importierter Platz zeigt den Namen der WAV (Fall `swap:import_destination_shows_the_names_of_used_slots`). Ohne die Haken zeigte nur 501 einen Namen. Werks-Samples aus dem Flash ohne Datei laufen weiter über den nativen Test, im Emulator ohne Flash-Abzug nicht geprüft.

## Der DSP-Anfragepfad und das Warten

### Port, Sperre, Status (hergeleitet, im Emulator geprüft)

- Die native Part-Aktualisierung schreibt selbst an den DSP-Port: Mono 48 Datenwörter und 7 Steuerwörter, Stereo 240 und 77. Sie ist kein reiner CPU-Tabellenzugriff und lässt sich nicht ungeprüft in den IRQ-Abschnitt der Namensregistrierung ziehen.
- Der Steuernachrichtensender nimmt die DSP-Sperre mit Index 1 bei `0xC00137FC` und gibt sie bei `0xC0013948` frei.
- Die Statusroutine `0xC001462C` wartet unbegrenzt auf Bit `0x80` und liefert danach die Bits `0x50`. Ihr Aufrufer bei `0xC00138F0` wiederholt, solange sie gesetzt sind. `0x50` als Fehlerrückgabe hängt dort erneut, null täuscht Bereitschaft vor.
- Lesen `0xC00141F8` und Schreiben `0xC0014284`: Leser bekommt DSP-Adresse, ARM-Ziel, Anzahl 16-Bit-Wörter und Speicherbereich in `r0` bis `r3`. Schreiber bekommt DSP-Adresse, ARM-Quelle und Anzahl in `r0` bis `r2`, Bereich 2.
- Im Bereich `0xC0011000` bis `0xC001462C` liegen 35 Paare aus Anforderung und Freigabe der DSP-Sperre 1. Alle haben denselben FP-basierten Prolog, vor der Anforderung verändert keiner `r4` bis `r10`.
- Die Sperrfreigabe funktioniert nur mit eingeschalteten IRQs. Mit maskierten IRQs liefert die Anforderung `0xFFFFFFE7`, ein erster Abbruch mit maskierten IRQs ließ die Sperre belegt.
- Drei Funktionen (`0xC0012758`, `0xC001430C`, `0xC00143E4`) geben ihren Frame ohne vorheriges Zurücksetzen von SP frei. Der Abschluss muss das Besitzmerkmal, den ursprünglichen SP und alle Rückkehrregister lesen, bevor SP den Frame freigibt, sonst liegt der gesicherte Kontext unterhalb des freigegebenen Stacks. Eine Unterbrechung kann dort Daten ablegen und den Kontextzeiger auf null setzen.

Quelle: Messung 2026-10-28/sample-swap-stimmen

### Der Baustein `native_dsp_scope`

`tools/patch/native_dsp_scope.py` verlässt bei Zeitüberschreitung den ganzen betroffenen nativen Auftrag, setzt einen bleibenden DSP-Fehler, sperrt den Swap und entwertet die Generation einmal. Stack, erhaltene Register und IRQ-Steuerung des Aufrufers werden wiederhergestellt. Eine selbst erworbene Sperre wird genau einmal freigegeben, eine nur geliehene bleibt beim äußeren Besitzer. Eine verweigerte Anforderung schreibt nicht an den Port und gibt nichts frei. Bei verweigerter Sperre veröffentlicht der Baustein keinen eigenen Rückkehrpunkt und löscht nur den eigenen.

Grenzen: 100 ms bei gültiger Timer-Konfiguration plus unabhängig eine Million Warteprüfungen (Emulatorversuche 128). Das ist keine gemessene Abbruchzeit am Gerät. Die Fälle in `tools/emu/native_dsp_scope_cases.py` setzen ihre Haken nur im Emulator-RAM. Sie decken die Steuernachricht der Part-Aktualisierung (`0xC00137A8`, nach Anforderung `0xC0013800`, vor Freigabe `0xC0013948`), DSP lesen (`0xC00141F8`, `0xC001424C`, `0xC0014274`) und DSP schreiben (`0xC0014284`, `0xC00142D8`, `0xC00142F8`). Die erweiterte Matrix hat 72 Fälle in beiden roten Builds. Ein Mono-auf-Stereo-Wechsel führt elf DSP-Aufträge aus, alle elf werden erfasst (317 Port-Schreibzugriffe). Die vollständige Stock-Ablauffolge erfasst 29.629 native DSP-Aufträge ohne abgelehnte Sperre, die Hacktribe-Folge 28.605 mit 45.328 Byte Gesamtexport. Gemessen im Emulator, kein DMA, kein Bootvorgang mit den neuen Haken.

Der Baustein ist im Swap-Patch eingebunden: 35 native Paare aus Erwerb und Freigabe, fünf gemeinsame Statuslesestellen und sechs GPIO-Aufrufe benutzen die Timeout-Helfer. Der Zeiger auf den aktiven Aufruf liegt im freien Wort `STATE + 0x1E0`, kein zusätzlicher Sample-Puffer. Der kalte Bibliothekseinstieg initialisiert ihn atomar, gehaltenes EXIT lässt ihn bei `0xFFFFFFFF`. Ohne Sampledatei kann der Einstieg entfallen, dann ist der Schutz nicht aktiv. Ein Aufruf aus ungeeignetem, maskiertem Kontext beginnt keinen Transfer.

Wann die Frist von 100 ms gilt, hängt vom Aufruf ab:

- **Sample lesen (`0xC00141F8`) und Sample schreiben (`0xC0014284`):** immer, sobald der Swap initialisiert ist, auch außerhalb eines Swap-Schritts. Gelesen in `GATED_TAKE`. Gemessen im Emulator an einer Lesung der [Wellenform](../messungen/2026-12-24-sample-wellenform.md) in SAMPLE EDIT: Ist der Anschluss 50 ms beschäftigt, passiert nichts. Nach 150 ms ist der bleibende DSP-Fehler gesetzt und der Swap steht auf MODE 2, das Display läuft mit 25 Bildern je Sekunde weiter.
- **Alle anderen DSP-Befehle:** nur solange MODE 1 ist und der Befehlsschritt des Swaps läuft (Statuswort `INSTEP`). Außerhalb läuft ein langer Status ohne Fehler durch. Gemessen im Emulator (`native_dsp_scope_cases.py`): Der Statusport meldet 1.200.000 Abfragen "beschäftigt", das dauert dort rund 123 ms.

Quelle: Messung 2026-10-28/sample-swap-stimmen, Messung 2026-10-29/sample-swap-wartepfade

### Das Wortzähler-Limit

Die Funktionen `0xC00141F8` und `0xC0014284` speichern die Wortzahl als 16 Bit. Ein einzelner "2-MiB-Aufruf" läuft auf 0 über und ist kein Durchsatztest. 2 MiB gehen in 17 Aufrufen mit höchstens 65520 Halbwörtern, die PCM stimmt überein, kein Timeout (Emulatorzeit rund 200 ms, keine Übertragungszeit am Gerät). Gemessen im Emulator.

Quelle: Messung 2026-10-29/sample-swap-wartepfade

### Der Erwerb von Ressource 1 mit Frist

Die unveränderte Firmware hat: Zähler von Ressource 1 bei `0xC06A2480`, aktueller Task `0xC06A289C`, Erwerb `0xC0000D80` (wartet unbegrenzt), Freigabe `0xC0000CA8` (bedient wartende Schlangen), Verzögerung `0xC0000B78`, OS-Zähler in Millisekunden `0xC06A292C`. Die Funktionen haben in beiden Originalen dieselben Prüfsummen. Datei-Adressen: `file = ram - 0xC0000000 + 0x100`.

Warum ein eigener Erwerb nötig ist: Ein Wartender könnte weiterlaufen, nachdem Bibliothek oder Generation sich geändert haben, und ein neuer Aufruf könnte einen aktiven Wiederherstellungsrahmen ersetzen. `tools/patch/native_dsp_acquire.py` (hergeleitet, im Emulator geprüft):

- Vor dem Warten wird der Task festgehalten. Bibliotheksgebundene Aufträge halten Betriebsart, Generation, Sitzung, Schrittfreigabe, Schrittbesitzer und die vier Wörter des Dateibesitzers fest. Vor jedem Versuch und nach dem Erwerb müssen sie noch passen. Ein unabhängiger nativer Steuerauftrag bindet nur Task, gültigen Aufrufkontext und Fehlerzustand.
- Bei belegter Ressource wartet der Task je eine Millisekunde über die native Verzögerung. Nach 1000 OS-Ticks oder spätestens 1000 Versuchen endet das Warten (981 Verzögerungsaufrufe in den zwei Läufen). Das setzt einen laufenden Scheduler voraus.
- Nur der freie Zählerwert 1 wird unter gesperrten IRQs auf 0 gesetzt. Der Aufrufer prüft danach den globalen Rahmen erneut, veröffentlicht den eigenen Stapelrahmen und stellt den IRQ-Zustand wieder her. Ein vorhandener Rahmen wird nicht ersetzt. Die Freigabe läuft über die native Funktion.
- `INSTEP_TASK` nutzt das letzte freie Wort vor der Fehlertabelle bei `0xA0`. Eine gesetzte globale Schrittfreigabe gilt für einen fremden Task nicht als Freigabe.
- Drei Abbruchklassen: Vor dem DSP-Zugriff nur den eigenen Aufruf abbrechen, ein nativer Sample-Aufruf liefert Fehler 4. Erworben, aber nicht veröffentlichbar: die eigene Belegung einmal bei freigegebenen IRQs zurückgeben. Echter Fehler nach Protokollbeginn: den eigenen Rahmen abwickeln, den bisherigen verriegelten Fehler erhalten, nur die eigene Belegung freigeben.
- Der Fehlerzustand 1 nach 0 ist kein verriegelter Fehler, erst Werte ab 2 sperren weitere Zugriffe.
- Die Erwerbsgrenze von einer Sekunde ist getrennt von den 100 ms des DSP-Protokolls. Der Ersatz gilt nach der Initialisierung, vorher bleibt der native Startpfad.

Quelle: Messung 2026-11-09/native-dsp-besitz

### BUSY unter Wiedergabe

Gemessen am Gerät: Beim ersten Wiedergabeversuch kam Status 2 mit 0 übertragenen Wörtern (BUSY auf dem DSP-Port). Der Host wiederholt nur bestätigtes BUSY mit 0 Wörtern, höchstens 8 Aufrufe im Abstand von 10 ms. TIMEOUT, FAULT, Teilübertragung oder unbestätigte EXEC-Rückgabe werden nie wiederholt. Zwei 32-KiB-Läufe bei 25 MHz brachen nach acht belegten Portzugriffen ab, ein vollständiger 25-MHz-Zeitvergleich unter Wiedergabe liegt daher nicht vor. Ein späterer Ladeweg muss den Portzugriff einplanen und den Patternwechsel auslassen, wenn er nicht bereit ist. BUSY rechtfertigt keine lockereren Zeitgrenzen.

Quelle: Messung 2026-10-27/sample-swap-transfer

### Importnummer 49 und kleiner sind eingebaute Oszillatoren

Gemessen am Abbild, am Gerät gegengeprüft: Die Routine `0xC004EBD4` liest die Importnummer, vergleicht sie bei `0xC004EBF4` mit 49 und kehrt für Werte bis 49 ohne Sample-Zuordnung zurück. Erst Importnummern ab 50 betreten die drei Sampletabellen. Die Live-Prüfung des Werkzeugs umfasst `0xC004EBD4` bis `0xC004EDDC` einschließlich der ausgelagerten Zeiger im Literalpool.

Quelle: Messung 2026-10-27/sample-swap-transfer

Offen laut dieser Messung: Native FatFs-Aufrufe haben keine eigene Zeitgrenze. Offen sind auch 25 MHz unter Wiedergabe, längere Transfers, die Stimmenlebensdauer, die Slot-Neubindung, die echte DSP-Speichergrenze und der RAM-Besitz bei Sampling und Resampling. Die Rohmessung hat den Swap-Modus nicht mitgeschrieben, dem Werkzeug fehlte damals die MODE-Wache (`0xC0188530`).

## Aufnahme und Einzelexport nach einem DSP-Fehler

Gemessen im Emulator (beide roten Builds):

- Nach einem DSP-Fehler beim Stop-Kommando liest `0xC004E23C` unveränderte Stackdaten als Audio-Endzeiger. Der Finalisierer `0xC004F128` veröffentlicht daraus eine Länge von 3218685176 Byte, setzt den DSP-Frei-Zeiger auf eine CPU-Adresse und den CPU-Zustand auf 12 (Aufnahme fertig). Normale 2050 PCM-Bytes werden richtig finalisiert.
- `tools/patch/capture_fault.py` prüft den gemeinsamen Fehler vor dem Aufnahme-Start, vor Statusabfragen und um die kritischen Abschlussstellen. Ein Fehler nach dem Endzeiger-Lesen nimmt den ursprünglichen Stack-Abschluss des Finalisierers, weil der `r11` als Metadatenzeiger benutzt. Bei Fehler bleiben Sample-Tabellen und Frei-Zeiger unverändert, der alte Slot bleibt, Zustand 12 wird nicht veröffentlicht, ein neuer Aufnahme-Start wird abgelehnt.
- Der native Einzelexport `0xC0039CC4` ruft den RIFF-Schreiber `0xC0039B2C`. Dessen PCM-Schleife (`0xC0039C2C` über `0xC004EDDC`) wertete einen DSP-Fehler nicht aus und meldete Erfolg mit falscher PCM. Ein erzeugtes Mono-Sample mit 2001 Frames (4002 Byte PCM) ergibt normal eine WAV mit 5234 Byte.
- `tools/patch/sample_export_fault.py` verweigert den Export vor dem Öffnen bei gesetztem Fehler. Der Schreiber prüft vor dem ersten Schreiben und nach jedem PCM-Lesen. Ein Fehler läuft über den vorhandenen Aufräumpfad und gibt Fehlerwert 4 statt 0 zurück. Bei einem Fehler im ersten Lesen bleiben nur die 44 Kopfbytes stehen (keine PCM, kein Sample-Datensatz). Puffer einmal freigegeben, Dateiobjekt geschlossen, DSP-Sperre frei, Kontextzeiger null. Der Export ist nicht transaktional, eine zuvor neu angelegte WAV kann unvollständig stehen bleiben und gilt nicht als Export.
- Der Gesamtexport und die dauerhafte Speicherung sind damit nicht ersetzt.

Stereo-Aufnahme: Der native Parser macht aus 100 Stereo-Frames mit 16 Bit eine PCM-Länge von 400 Byte, Stereo-Flag 1, Loop-Ende und Sample-Ende bei Byte 396, der native Import belegt 400 Byte im DSP. Der Erzeuger `tools/emu/sampleset.py` muss Stereo-Flag und volle PCM-Länge setzen (bei 5000 Stereo-Frames laden beide Lader 20000 Byte, mit nur einem Kanal wären es 10000). `entryFromWav` zählt beide Kanäle und setzt Loop und Ende auf den letzten vollständigen 16-Bit-Frame, für neu erzeugte Datensätze. Ein Klangvergleich am Gerät fehlt.

Quelle: Messung 2026-10-28/sample-swap-stimmen, Messung 2026-10-29/sample-swap-wartepfade

## Einzelnes Sample dauerhaft speichern (Snapshot)

Gemessen im Emulator und hergeleitet, mit erzeugten Samples, ohne Klang oder Aufnahme-DMA:

- Der native Snapshot `0xC004EBD4` liefert mit fünftem Stackargument 0 die volle physische PCM-Belegung aus Basis und Länge der Metadatenzeile. Ein bearbeiteter Wiedergabestart verkürzt sie nicht. Argument 1 (normaler Einzelexport) kann einen Wiedergabe- oder Slice-Ausschnitt speichern.
- Deskriptor: `+56` wird 0, `+40` relativ zur PCM-Basis, `+60` ist eine Byteanzahl, `+65 == 1` heißt Stereo, `+72` ist die Samplerate.
- Der WAV-Schreiber `0xC0039B2C` setzt 16 Bit und liest über `0xC004EDDC` höchstens 32768 Halbwörter je Block, ohne Kanalumordnung. Ein Frame hat 2 Byte (Mono) oder 4 Byte (Stereo).
- Acht Fälle mit unterschiedlichen linken und rechten Kanalwerten über 64 KiB bestehen auf beiden roten Builds (Import und erzeugte Aufnahmeabschlüsse, Mono und Stereo).
- Der gebaute Rückleser `tools/patch/sample_snapshot.py` baut blockweise RIFF, fmt, data und den vollständigen korg/esli-Datensatz. Slot und Metadatenindex werden auf den logischen Zielslot normalisiert, die Importnummer ist Slot plus 50. Der Aufrufer muss den Dateibesitz halten und `0x10600` Byte getrennten Arbeitsspeicher geben, überlappungsfrei zum Schreibpuffer und zur Zustandsfläche des Kartenschreibers. Nicht 32-Byte-ausgerichtete Belegungsgrenzen bleiben erhalten (ausgerichteter Zwischenpuffer). Ein Teilfehler veröffentlicht keinen neuen Index, ein geschriebener Teilblock bleibt höchstens unerreichbar am Ende.
- Unveränderter Inhalt wird nicht erneut angehängt: Der gemeinsame ARM-Schreiber und der Browser-Schreiber vergleichen den bestehenden Eintrag blockweise (gleiche Länge, alle Bytes inklusive PCM und Metadaten) und schreiben dann weder Daten noch Journal noch Index. Schon ein anderer letzter PCM-Wert oder ein anderer Name reicht für eine neue Version. Ein fehlgeschlagenes Vergleichslesen ist ein Fehler ohne Anhang. Der Vergleich liegt vor der Kapazitätsprüfung, ein unveränderter Eintrag lässt sich also auch in einer Datei mit `0xFFFFFFFF` Byte bestätigen.
- Verschobene Belegung nach Neustart: Liegt logisch 500 im RAM über Import 651 in Zeile 601, zeigt der Slot nach dem Neustart bei unverändertem Dateiwert 651 auf die ungeladene Zeile. Nur das Dateifeld `+20` auf 550 geändert stellt Name und PCM wieder her. Der Adapter normalisiert dieses Feld. Die nativen Fälle prüfen die identische Zuordnung und logisch 500 über Import 651 in Zeile 601, jeweils Mono und Stereo. Nach Speichern und Neustart stimmen Name und PCM, der andere Slot bleibt unverändert, die alte PCM-Belegung bleibt.
- Das gleiche Speichern direkt danach lässt die Datei bytegleich und ruft `f_write` keinmal auf.

Offen: Der Adapter ist nicht an die Sample-Menüs angeschlossen. Ein Adapterversuch belegt kein Sample-WRITE über die normale Bedienung. Reale Aufnahme, Resampling, Stimmenausklang und DMA fehlen.

Quelle: Messung 2026-10-30/sample-snapshot

## Import: auf die Karte, geladen bei Bedarf

Gebaut auf beiden roten Builds, im Emulator geprüft (`tools/emu/sample_import_menu_cases.py`), am Gerät nichts. Code: `native_wav_import` in `tools/patch/native_sample_import.py`.

- Ablauf: im Dateibrowser von IMPORT SAMPLE öffnet MENU Korgs Platzwahl, ein zweites MENU importiert. Auf einen Nutzerplatz (501 bis 999) schreibt `store_import_new` das Sample nur in die Bibliothek auf der Karte, Korgs Import `0xC003644C` läuft dafür nicht.
- Laden: spielt das aktuelle Pattern den Platz, lädt der Swap ihn über seinen normalen Auftrag (`pick`, erst was das laufende Pattern braucht). Sonst bleibt das Sample nur auf der Karte und kommt, wenn ein Part es wählt. Für ein frisch importiertes Sample wird kein anderes aus dem DSP verdrängt (gemessen im Emulator: alle vorher geladenen Samples bleiben geladen).
- Werks-Slots (unter 500) gehen wie bisher an Korgs Import allein, ohne Karte.
- Größe: Hat die WAV mehr PCM-Bytes als die Nutzerbank des DSP fasst (25 MiB abzüglich 32 Byte Schutzrand, `PCM_MAX` in `tools/patch/sample_import.py`, derselbe Wert wie `SAMPLE_MAX` in `src/sample-file.mjs`), bricht `store_import_new` nach dem Lesen des Kopfes ab, bevor etwas auf die Karte oder in die Liste kommt, und gibt Korgs Code `0x21` zurück. Korgs Fensterklasse zeigt dazu "Memory Full" (Tabelle `0xC00E327C`, Eintrag Code minus 1), der Dateibrowser bleibt stehen. Vorher nahm der Import auch eine WAV mit 25 MiB plus 2 Byte PCM an (Status 0, 26,2 MB in der Bibliothek); ein Tester meldete eine 30-MB-WAV, die in der Liste stand und nach einigen Sekunden verschwand (am Gerät, nicht nachgestellt). Quelle: Messung im Emulator (`size_limit_case` in `tools/emu/sample_import_menu_cases.py`). Die blaue hat ihren eigenen Import mit der Grenze "too big for memory" und braucht es nicht.
- Blau: das IMPORT SAMPLE der blauen (`tools/patch/user_samples.py`) ist ein eigener Weg und bleibt unverändert.

Test am Gerät, noch nicht gelaufen:

1. IMPORT SAMPLE eines kurzen WAV, MENU, freien Platz ab 501 wählen, MENU: das Sample ist auf der Karte, der OSC-Drehgeber findet den Platz, beim Wählen klingt es.
2. Dasselbe auf einen Platz, den ein Part des laufenden Patterns benutzt: das Sample klingt dort kurz nach dem Import, die anderen Parts klingen weiter.
3. Neu starten: das Sample ist da.
4. Import auf einen Werks-Slot: wie bisher.

## Festgelegt für das Speichern auf der Karte

Entschieden vor dem Bau (Plan, der Stand der Umsetzung steht in [Sample-Sammlung](../messungen/2026-10-27-sample-store.md)):

- Die Karte ist der dauerhafte Sample-Speicher, der DSP hält nur den gerade nötigen Satz. Ein voller DSP verhindert keinen Kartenimport. Es gibt keine zusätzliche Grenze aus DSP-Größe oder Dateigröße. Die Nutzerplätze bleiben 501 bis 999. Die einzelne Datei bleibt durch 32-Bit-Offsets auf 4294967295 Byte begrenzt. Für eine spätere gemeinsame Projektdatei gibt es kein vorweggenommenes Containerformat.
- Auslöser: Sample-WRITE speichert den geänderten Slot (Name, Loop, Slice und destruktive Bearbeitung zusammen). Import, bestätigtes Löschen und fertige Aufnahme oder fertiges Resampling sind direkte Speicheraufträge ([Import](#import-auf-die-karte-geladen-bei-bedarf)). Abspielen, Sample-Auswahl, Patternwechsel und Swap schreiben nie. WRITE ohne Änderung hängt nichts an. Ein einzelner Drehgeberschritt oder das bloße Verlassen der Bearbeitung speichert nicht. Das normale Pattern-WRITE schreibt keine Sample-Bibliothek.
- Erfolg melden Sample-WRITE, Import und Löschen erst, wenn der gemeinsame Schreibweg den neuen Kartenstand geprüft hat. Bei Fehler bleibt der Zustand als ungesichert erkennbar, ein nur im DSP geänderter Slot gilt nicht als gespeichert.
- `EXPORT ALL SAMPLE` und die Liste aus IMPORT SAMPLE: wählt man im Import eine ganze `.all` ("Import All Samples"), ist diese Datei bis zum Ausschalten die Bibliothek des Swaps (ihr Pfad steht bei `STATE + PATH`), Änderungen an Samples gehen in sie. `e2sSample.all` bleibt unberührt, der nächste Start lädt wieder sie, wie bei Korg. `EXPORT ALL SAMPLE` kopiert die importierte Datei Byte für Byte über `e2sSample.all` (`export_list`, am Aufruf `F_OPEN` des Exports, Haken `0xC0039FB0`), also auch die Samples, die der DSP gerade nicht hält; danach ist `e2sSample.all` die Bibliothek. Korgs Ablauf bleibt: ein ENTER, Prozentanzeige, OK. Vorher prüft er den freien Platz der Karte, die Datei muss zusätzlich zur alten passen. Ein Abbruch oder Fehler löscht die halbe Datei, wie Korgs Abbruch; die importierte Liste bleibt geladen.
- Ist die Bibliothek schon `e2sSample.all`, schreibt der Export nicht, weil jede Änderung schon darin steht: der Haken liefert einen eigenen Fehlercode, die Fehlerzuordnung (`0xC0039FBC`) macht daraus das Fenster "Warning / Samples Auto-Saved". Ob es dieselbe Datei ist, entscheidet der erste Cluster, denn der Browser schreibt denselben Pfad anders als der Start. Ebenso gesperrt ist er nach einem Fehler des Swaps (Modus 2). Ohne den Patch `sample-errors` zeigt das Fenster "Unknown Error.". Mit EXIT beim Einschalten ist der Swap aus und der Export schreibt wie bei Korg. Gemessen im Emulator: `swap:export_all_sample_saves_an_imported_list`, `swap:export_all_sample_never_copies_a_list_onto_itself`, `swap:a_canceled_export_keeps_the_imported_list_playing`. Ohne Gerätetest.
- Automatisches Speichern: WRITE auf den BLECH-Seiten von SAMPLE EDIT (CATEGORY, ONE SHOT, REVERSE, DECLICK) und das bestätigte TURN MONO setzen ein Bit in der Bitmap bei `SAVE_REQUESTS` (`0xC2767E20`, 1024 Bit). EXIT ohne WRITE setzt keins, dann bleibt die Karte wie sie war. Sobald Korgs Sicherung von SAMPLE EDIT zu ist, im Stand (Transport 0 oder 12), speichert der Befehlstask den niedrigsten Platz mit dem gemeinsamen Schreibweg und löscht erst danach das Bit. Ein Fehlschlag (Karte gezogen) lässt das Bit stehen, der Swap geht auf Modus 2 und versucht es weiter, bis es klappt. WRITE, Aufnahme, Resampling, Import und Löschen speichern wie bisher sofort. Gespeichert wird die ganze PCM mit den Punkten, nicht ab START POINT wie Korgs Export. Gemessen im Emulator, rot und Hacktribe: `samplecat:category_saved_by_write_and_kept_at_start`, `samplecat:exit_without_write_gives_the_old_category_back`, `samplecat:category_save_retried_after_the_card_was_pulled` (Karte beim zweiten Schreibzugriff gezogen, nach dem Stecken gespeichert, nach Neustart da), `samplecat:turn_mono_saved_mono`, `samplecat:reverse_saved_pcm_and_bit`, `samplecat:declick_saved_byte_53`.
- Sperre gegen automatisches Speichern: die Bitmap bei `NO_SAVE` (`0xC2767EC0`, 1024 Bit, Bit n = Platz n) ist für Funktionen, die Plätze nur vorübergehend belegen und nie auf der Karte haben wollen (z. B. Arbeitsaufnahme, Take, Vorschau). Die Bitmap gilt nur mit `0x4E534156` im Wort `0xC2767EA4`; ein FF-Abbild gilt damit nie als gesperrt. Beim Start löscht `aux_init_all` alle Bits und setzt dieses Kennwort. Jede Funktion setzt und löscht ihre Bits im Befehlstask selbst; der Swap kennt keine Build-Zustände. Ist das Bit eines angeforderten Platzes gesetzt, verwirft das automatische Speichern die Anforderung, ohne zu schreiben. Nach erfolgreichem nativen Entladen entfernt der Swap die Sperren aller Plätze, die auf die geleerte physische Zeile zeigen, auch über indirekte Zuordnungen. Nach bestätigtem Löschen entfernt er die Sperre auch für einen schon ausgelagerten Platz. Eine nach einem Abbruch stehengebliebene Sperre hält bis zum Leeren des Platzes oder zum Neustart. Der explizite Einzelplatzaufruf `persist_save(slot)` ignoriert die Sperre, ebenso WRITE, Aufnahme, Resampling und Import. Automatisches Speichern läuft im Befehlstask über denselben Schreibweg. Gemessen im Emulator, rot und Hacktribe: `samplecat:no_save_mark_keeps_the_slot_off_the_card`.
- Werks-Plätze unter 500 speichert der gemeinsame Schreibweg auch, wenn ihr Sample bearbeitet wurde; Platz 499 (am Gerät 500, das Ei-Sample) nie.
- Beim künftigen Projektladen wird Cache-RAM dynamisch und exklusiv ausgeliehen. Übergabe und Rückgabe müssen vor der Projektanbindung gebaut sein, der Cache wird nicht dauerhaft verkleinert.
- Anbindung geladener Zeilen an den Dateioffset: Nur Status 0 bei `0xC0036700` (nach dem Parseraufruf) darf eine Bindung veröffentlichen. Nach einem Parserfehler kann der Deskriptor noch den vorherigen Slot enthalten. Deskriptor-Slot und Header-Slot dürfen nicht ungeprüft gleichgesetzt werden.
- Der Boot-Aufruf `0xC002AE58` erzeugt den nativen Standardpfad unabhängig von der Datei. Die frühe EXIT-Entscheidung muss erhalten bleiben.
- Alte Clients müssen über klar erkennbare Fähigkeiten begrenzt sein, damit kein alter Volllese- oder Vollschreibweg eine aktive Bibliothek kürzt.

Quelle: Plan 2026-10-27/sample-store

## DSP-Befund: Ring und Speicher-DMA

Gemessen im DSP-Simulator mit dem Hacktribe-Kandidaten, auch mit unveränderter roter Originalfirmware und ohne Swap:

- Ein Speicher-DMA auf Kanal `0x100` (Konfiguration `0x7607`, Wortbreite 2 Byte, Anzahl 2, Schrittweite 2) schreibt 4 Null-Bytes ab `0x00365EBE` und überschreibt das erste User-Halbwort. Der ARM hat bei `0xC0014848` das richtige Halbwort `0xECDA` übertragen, der DSP-Kern schreibt es in der Gegenprobe nicht selbst. Das erzeugt ohne Swap die ersten zwei Bytes von Slot 500 als null.
- Die Überlappung bleibt mit richtigen Deskriptorzeigern, Kanalabschaltung und begrenzten Quellzeilen bestehen (nach 800 ms Modellzeit).
- Der Ring endet exakt bei `0x00365EC0`: nach echtem Reset und RTOS-Start liest die Diagnose `B2 = 0x003082C0` und `L2 = 0x0005DC00`. Die DSP-Funktion `0xFFA04A94` schreibt den Auftragsstart.
- Die Platzsuche des Prototyps beginnt einen ausgerichteten 32-Byte-Block darüber (`0x00365EE0`). Bestehende Bereiche werden ab der physischen Untergrenze eingesammelt, ein alter Bereich über dem neuen Anfang bleibt belegt, leere alte Einträge setzen keinen Kandidaten unter die Grenze. Beim Öffnen der Bibliothek im Swap-Modus wird der Frei-Zeiger nach oben geklemmt. Das Budget zählt Datenbytes und wird vor der Adressaddition begrenzt.

Nach dem korrigierten Simulator liest der DSP nach dem Pad-Anschlag das verschobene Sample 502 per DMA bis zum letzten Wort (`dsp_reads_relocated_sample`, `dsp_reaches_sample_end`). Ein Gerätevergleich dieser Lesezugriffe fehlt. Offen: Ursache und Gerätevergleich des überlappenden DMA-Auftrags, natürliche Stimmenenden, große reale Bibliotheken am Gerät. Weitere Simulatorfakten stehen in [DSP im Simulator](../messungen/2026-11-12-dsp-im-simulator.md).

Quelle: Messung 2026-11-14/sample-swap-nativer-dsp

## Fallen der Gerätemessung

Gemessen am Gerät (rotes Gerät, BLECH, USB am Linux-Laptop mit ALSA und `mido`, Messung am 25.10.):

- Timer 3: Die Periode steht auf `149999999` (Zähler 0 bis PRD, 150 MHz). Die Probe muss gegen `TIMER_HZ - 1` prüfen, ein Test auf 150000000 bricht vor jedem DSP-Zugriff ab.
- Nicht beschriebenes RAM nach dem Einschalten ist nicht null, sondern zeigt vereinzelte gesetzte Bits (in beiden Puffern fast gleich). Die Puffer `0xC274F000` und `0xC275F000` müssen vor dem Test per BLECH WRITE in 2-KiB-Blöcken genullt werden.
- ALSA am Linux-Laptop verschickt keine SysEx-Nachricht mit 32 KiB (`MidiOutAlsa::sendMessage`). Die abgebrochene Nachricht lässt das Gerät mit "MIDI receive error" zurück. 2 KiB gehen.
- Dreimal kam auf EXEC keine Antwort mehr und das Gerät musste neu starten: einmal direkt nach der abgebrochenen 32-KiB-Nachricht, zweimal mit dem vollen Testcode, jeweils in einer anderen Sitzung nach dem Einschalten. Danach liefen Testcode und alle Teilschritte in über 20 Läufen ohne Hänger. Ursache offen. Der Host-Port-Pfad wartet ohne Zeitgrenze, ein Swap-Patch braucht dort eine Zeitgrenze oder einen Weg, der nicht aus EXEC kommt.
- Die Zeit eines 64-KiB-Blocks beim Abspielen (5,451 bis 6,276 ms) war nach Aussage am Gerät nur bei gezieltem Hinhören als kurze Verzögerung hörbar. Der Ziel-Slot war 645 (115346 Byte PCM, DSP-Offset `0x8E4F40`, Pattern 020 spielte), alle 499 Nutzerplätze waren belegt, ein synthetisches Sample ließ sich nicht importieren.
- Rechnung aus der Messung: Die 157 KB/s des Emulators gelten nicht für das Gerät, die Karte ist rund 20 mal schneller. 10 MB von der Karte brauchen etwa 3 s, aus dem RAM-Cache in den DSP etwa 1 s (hergeleitet).
- Gemessen am Gerät (32 KiB RAM zu DSP 13,2 bis 14,5 MiB/s, Karte zu DSP 2,19 bis 2,80 MiB/s, bei 12,5 und 25 MHz, ruhend und spielend): RAM ist 5 bis 6 mal schneller als die Karte. Ein RAM-Cache vermeidet Kartenlatenz, beweist aber keinen freien Dauer-Cache. Die Zeiten enthalten kein Öffnen, Seek und Schließen und laufen mit warmen Karten-Caches.
- Ein MMCCLK-Direktlesen über SysEx bei `0x01C40004` gab RANGE 3 und wurde zunächst als CRC-Problem gelesen. Der eigene Kartentreiber meldet ein erfolgreiches Öffnen mit `R_OPEN=1`, Lesen und Schließen mit 0.
- Unbenutzte geladene Kandidaten begannen nicht auf einer 32-Byte-Grenze, der Transport verlangt sie. Das Werkzeug nimmt einen ausgerichteten Ausschnitt innerhalb des geprüften Bereichs.

Sicherheitsregeln der Probe `tools/device/sample_swap_probe.py` (Ablauf 25.10. ausgeführt): Ohne `--execute` entsteht nur ein Offline-Plan. Der Zielslot muss ein selbst erzeugtes, entbehrliches Sample sein, in keinem Part und von keiner ausklingenden Stimme benutzt. Gestoppt beginnen, mit 1 KiB anfangen, 4, 16 und 64 KiB einzeln mit eigenen Ergebnisdateien. Beim Beobachtungswerkzeug und bei der Probe gilt: Bei fehlender Antwort abbrechen und das Gerät neu starten, nicht erneut starten und nichts manuell weiterschreiben, solange die Wiederherstellung ungeklärt ist (Sicherung ab `0xC274F000`). Die Probe prüft per XOR `0x01010101` und vergleicht die Bereiche `0xC00141F8` plus `0xD10`, `0xC004EDDC` plus `0x14` und `0xC004EF28` plus `0x6C` gegen die Originaldatei. Die Karte wird nicht angefasst.

Quelle: Messung 2026-10-25/sample-swap, Messung 2026-10-27/sample-swap-transfer

Ein Gerätetest mit dem minimalen Messbuild (nur BLECH-SysEx) am 9.11. bestätigt am Gerät: Der EXEC-Kontext ist SVC, IRQ frei, FIQ gesperrt, IRQ-Tiefe 0, Task 3, Eintrittsstack `0xC0208F60`. Beim nativen Start wandert der IRQ-Vektor von `0xC000007C` nach `0xC0001560`, das ist erwartet. Der Ablauf Sample Edit auf Slot 540 (angezeigt 541, Sample `import`, 100.000 PCM-Byte, DSP-Bereich 27.563.200 bis 27.663.200): Sechs bestätigte EXEC-Aufrufe liefen (Sample Edit öffnen, Startpunkt 0 auf 1, erstes EXIT verlässt die Feinbearbeitung). Das zweite EXIT, das die native Rücknahme auslösen soll, bekam keine EXEC-Rückkehr, das Werkzeug beendete alle Kommunikation, WRITE wurde nicht gedrückt, ein Neustart war nötig, das RAM-Prüfmuster ist ungültig. Die Ursache ist offen, ein DSP-Hänger ist nicht bewiesen.

Quelle: Messung 2026-11-09/sample-swap-pruefung

## Offene Schutzlücken

Stand der Messung 9.11., Emulator, nur dort belegt:

- Reine PCM-Änderungen ohne Metadatenänderung müssen vor der Signaturprüfung markiert werden, sonst bleibt die physische Zeile verdrängbar (`tools/emu/sample_protection_cases.py --pcm-write`, Stock und Hacktribe, am Gerät kein Datenverlust gesehen). Der gemeinsame native Schreiber beginnt bei `0xC00146B4`, ein Haken dort markiert überlappende aktive Nutzerzeilen vor dem Schreiben, die Probe besteht damit (Commit `207c3df5`).
- Gemessen im Emulator: `native_dsp_scope.py` allein prüft den Modus vor dem Erwerb der Ressource 1, nicht Bibliothek, Generation und Aufrufzuordnung nach der möglichen Wartephase (isolierter Lauf: Generation 7 auf 8, Modus 1 auf 2, Schrittsperre 1 auf 0, der native Aufruf läuft weiter). Frist und Nachprüfung liefert der [Erwerb mit Frist](#der-erwerb-von-ressource-1-mit-frist).
- Die Veröffentlichung einer neuen Aufnahme bei `0xC004F128` macht die inaktive physische Zeile 600 aktiv, ohne die Schutzrevision zu ändern: Eine vorher vorbereitete Verdrängungsprüfung lässt die Zeile zu, eine neu aufgebaute sperrt sie. Ersatzfunktionen der Probe: DSP-Endzeiger `0xC004E23C`, native Initialisierung `0xC004DF90`. Ob das später geschlossen wurde, ist hier nicht geprüft.
- Hergeleitet, nicht nachgestellt: `place` ruft nur `protection_scan`, nie `protection_refresh` (`tools/patch/sample_protection.py`).
  Ist eine Suche fertig und sind Schutzrevision und Generation unverändert, gilt die alte Suche weiter, ohne neu zu prüfen. Eine
  Änderung an Metadaten, PCM oder Namen, die an keinem der Haken (`MUTATIONS`, `STORES`) vorbeikommt, bleibt so bis zur nächsten
  Revisions- oder Generationsänderung unbemerkt, die Zeile bleibt bis dahin verdrängbar. Welcher Weg am Gerät das auslöst, ist offen.
- Die App schreibt `e2sSample.all` über USB mit eigenen FILE-Befehlen und eigenem Dateiobjekt (`tools/patch/blech_sysex.py`,
  `src/usb-sample-file.mjs`). Dieser Weg fragt weder den Dateibesitz des Swaps noch dessen Index ab.
  - Gemessen im Emulator (rot, Stand a1465f4f, Sequencer gestoppt, zwei kleine Samples): Nach dem Anhängen von Platz 503 und nach dem
    Neuaufbau der Datei mit einem längeren Sample auf Platz 501 lädt der Swap Platz 502 am OSC-Regler mit dem richtigen PCM. Ein WRITE in
    SAMPLE EDIT danach behält, was die App geschrieben hat; nur der Platz, den WRITE selbst speichert, trägt den Stand des Geräts.
  - Ein über USB ersetztes Sample klingt bis zum Neustart wie vorher, wenn es schon geladen war (hergeleitet).
  - Gemessen im Emulator (wie oben, Pattern läuft): Nach dem Anhängen und nach dem Neuaufbau lädt der Swap Platz 502 richtig, Modus 1.
  - Gemessen im Emulator (wie oben, Pattern läuft): Beim Neuaufbau löscht die App die Datei und kopiert die neue an ihre Stelle. Wählt
    der OSC-Regler in dieser Zeit ein ungeladenes Sample, geht der Swap in Modus 2 und lädt bis zum Neustart nichts mehr nach. Die neue
    Datei ist trotzdem vollständig.
- Offen sind außerdem der gesamte obere RAM für jeden Besitzer und jede DMA-Lebensdauer, der vollständige Swap-Build am Gerät (dynamisches Startpattern, Namen ungeladener Samples, Slotwechsel, fortlaufende Stimmen, Karten- und DSP-Fehler), das dauerhafte Speichern nativer Sample-Änderungen und der Ersatz des Gesamtexports, der eine große Bibliothek nicht auf den DSP-Ausschnitt kürzen darf.

Quelle: Messung 2026-11-09/sample-swap-pruefung, Messung (Emulator) 2026-12-25 für das Schreiben über USB

## Randthema: Vorschau, Part holen

Entscheidung vom 02.11. zur Vorschau (Rad auf B, PART MUTE, ein Pad holt den Part nach A, siehe [Vorschau: Part reinholen](../messungen/2026-10-30-vorschau-part-reinholen.md)). Gebaut, im Emulator geprüft (Hacktribe, blau), am Gerät nichts:

- Geholte Parts bleiben über SHIFT + PART MUTE gemerkt (`V_BACK`-Logik in `tools/patch/pattern_switch.py`). Sie werden erst vergessen, wenn die Vorschau endet oder das Rad ein anderes Pattern zeigt.
- Auf der Seite von A blinken die Pads der geholten Parts, die an sind. Der erste Druck holt A seinen eigenen Part zurück, aus dem Bank-Block von A, ungemutet. Das Pad leuchtet dann fest, danach schalten die Drücke wie ohne Vorschau.
- Zurück auf B blinkt ein so zurückgegebener Part wieder wie jeder Part, der in B an und nicht geholt ist. Ein Druck holt ihn neu. Ohne Druck hin und her bleibt der Part geholt, sein Pad leuchtet fest, der Druck schaltet ihn aus.
- Beim Umschalten mit SHIFT bleibt `V_COPY` erhalten, nur `V_PEND` und `V_BACK` werden geleert (`vn_end`).

Test am Gerät, noch nicht gelaufen:

1. Pattern spielt, ein anderes am Rad ansehen, PART MUTE, ein Pad drücken (stumm oder leuchtend in B): Spielt der Part sofort mit dem Klang aus B, und bleibt das Pad an?
2. Hört man beim Kopieren einen Knacks oder eine Lücke, in diesem Part oder in anderen?
3. Zweiter Druck: stumm, dritter: wieder an.
4. EXIT: Der Part bleibt. Danach MENU auf B: B lädt, mit den Mutes der Pads.
5. Dasselbe mit Sync Group, mit einem Stereo-Sample, mit Motion im Quell-Part.
6. Blaue Electribe: dasselbe.
7. In der Vorschau SHIFT + PART MUTE: normale Farben, die Pads schalten A, nichts wird kopiert. Noch einmal: Vorschaufarbe, der erste Druck holt den Part. Rad weiter: Die Seite bleibt. EXIT, neu ansehen: wieder B.
8. 7a: Part auf B holen, SHIFT + PART MUTE: sein Pad blinkt. Druck: A spielt seinen eigenen Part wieder, das Pad leuchtet. Zurück auf B: Das Pad blinkt wieder. Ohne Druck zweimal umschalten: Das Pad leuchtet fest.
9. Ohne Vorschau hebt SHIFT + PART MUTE weiter alle Mutes auf.
10. Blinken: In der Vorschau blinken die Pads der Parts, die in B an sind, im Takt von MENU, auch nach MENU (`NEXT:`). Ein Druck: Das Pad leuchtet fest, der Part spielt. Noch ein Druck: dunkel. Die Pads der in B stummen Parts bleiben dunkel bis zum Druck.
11. Blinken: Flackert ein Pad kurz auf, wenn man ein anderes drückt? Wie sieht es mit eigenen Pad-Farben aus (nur die rote LED blinkt)?
12. Blinken: Nach EXIT, nach dem Wechsel und mit SHIFT + PART MUTE leuchten alle Pads wieder normal, keins bleibt dunkel.

Quelle: Idee 82

## Vorhören im IMPORT SAMPLE: Messung vor dem Bau

Für das Vorhören einer WAV im Dateibrowser von IMPORT SAMPLE (Plan für 1.5). Gemessen im Emulator auf Hacktribe und Korgs rotem 2.02, beide mit dem BLECH-Satz, Swap aus und an. Am Gerät nichts.

- **Wo der Cursor steht.** Bildschirm 39 ist Browser und Platzwahl zugleich. Das Objekt des Bildschirms hält bei `+0x3C` den Schritt: 0 Browser, 1 Platzwahl (MENU auf einer WAV, geschrieben bei `0xC006A3C4`), 2 nach dem Import. Die Dateiliste liegt bei `0xC0345ECC`: `+0x308` bis `+0x30C` die Einträge, `+8` die Ansicht (0 außerhalb des Browsers), der Cursor ist `[Ansicht + 0x364]`. Ein Eintrag hat bei `+4` den Typ (0 Ordner, 1 Datei, 2 eine Ebene hoch), bei `+8` den Namen. `0xC003CA08(Liste, Index)` gibt den Pfad als `SD:/name.wav`.
- **Was ein Pad dort heute tut.** In TRIGGER spielt es den Part des Pads und wählt ihn aus (Pad 4: Part 4 klingt, Auswahl wechselt, die Pad-LEDs folgen).
- **Laden ohne Karte zu schreiben.** Korgs eigener Import `0xC003644C(Pfad, Platz)` direkt aufgerufen (nicht über die Stelle `0xC0038DE0`, die der Swap auf die Karte umleitet) lädt die WAV in einen freien Nutzerplatz im DSP und schreibt nichts auf die Karte. Mit Swap aus und an gleich: Platz 998 geladen, 20000 Frames in 0,25 s Host-Zeit. `DELETE 0xC004E558(Platz)` gibt den Platz danach wieder frei, der freie DSP-Speicher ist wieder genau wie vorher.
- **Höchstens 5 Sekunden.** Im Parser an der Stelle des Swap-Hakens `0xC003621C` hält `r6` die PCM-Bytes im DSP, der Deskriptor (`r8`) bei `+0x2C` das Ende, `+0x30` den Loop-Start, `+0x3C` die Länge, `+0x48` die Rate, `[sp + 0x20]` die Bytes der Datei. Diese fünf Werte auf 5 s gekürzt: eine WAV mit 10 s lädt mit 480000 Bytes, Ende in der Wiedergabetabelle `0x752FE`. Der Platz-Test des Parsers (`0xC0036234`, sonst Code `0x21` "Memory Full") kommt erst danach, er sieht also schon die gekürzte Länge.
- **Alle Pads gleich wie in SAMPLE EDIT.** SAMPLE EDIT ruft `0xC007F2B4(Modell, Platz)`: sichert das Pattern nach Modell `+0x70C`, setzt alle 16 Parts auf den Platz und markiert `+0x470C`. `0xC007F130(Modell)` stellt das Pattern zurück. Den Pad-Modus setzt `0xC0060A70(0xC0044C00(), Modus)`, SAMPLE EDIT nimmt 13. Im Browser so gesetzt und dann immer Pad 0 an `0xC0044874` gegeben: in jedem Pad-Modus (TRIGGER, SEQUENCER, KEYBOARD, CHORD, STEP JUMP, PART MUTE, PART ERASE, PATTERN SET) spielt Part 0 die Note 60, das Pattern ist danach Byte für Byte gleich, der alte Modus ist zurück.
- **Auswahl.** Ein Pad an `0xC0044874` wählt seinen Part aus (`0xC0044E14`, Auswahl-Objekt `[0xC0348880]`, `+0x14`). Das Vorhören muss die Auswahl danach zurücksetzen.
- **STOP.** Der Sequencer steht, wenn `[0xC0030D28() + 0x308]` 0 ist.

Quelle: Messung

## Vorhören im IMPORT SAMPLE: wie es gebaut ist

Gebaut auf beiden roten Builds (Hacktribe und Korgs rotes 2.02), im Emulator geprüft (`tools/emu/import_preview_cases.py`), am Gerät nichts. Code: `tools/patch/script_preview.s` in der Laufzeit, `ss_preview_place` und der Schnitt auf 5 s in `tools/patch/sample_swap.py`. Die blaue hört über einen eigenen Weg vor (`us_preview` in `tools/patch/user_samples.py`, `rs_ip_frame` in `tools/patch/script_resample.s`, siehe [sample-datei.md](sample-datei.md)); `script_preview_none.s` bleibt dort leer.

- **Wann.** Bildschirm 39, kein Fenster offen, Schritt 0 (Browser), der Sequencer steht und der Cursor steht auf einer WAV. Dann gehören alle 16 Pads dem Vorhören, in jedem Pad-Modus. Sonst gehen die Pads wie immer an die Firmware. Korgs Tasten im Browser (MENU, EXIT, Drehgeber) bleiben unverändert.
- **Eingabe.** `preview_input` sitzt im Eingabe-Haken nach der Schutzprüfung und nimmt die Pad-Meldungen weg. Eine Maske der gedrückten Pads filtert die Druckwiederholungen. Ist die Datei schon gebunden, startet ein Druck den Ton neu, sonst setzt er nur einen Wunsch (`TAP`).
- **Laden.** Der Rahmen-Haken (`preview_frame`) macht aus dem Wunsch einen Auftrag mit dem Pfad, der CommandTask (`preview_command`, nach dem Audiodienst) lädt: der höchste freie Nutzerplatz von 998 abwärts, Korgs Import `0xC003644C` direkt, also nichts auf die Karte. Das Wort `PREVIEW` des Swaps (`STATE + 0x1FC`) auf 1 kürzt die Datei im Parser-Haken auf 5 s, Ende, Loop-Start und Länge mit.
- **Voll.** Kommt `0x21` (Memory Full), ruft das Vorhören `ss_preview_place` über den Zeiger bei `CODE1 + 4`. Schläft der Swap (`MODE` 0, die Bibliothek passte beim Start ins Budget), weckt ihn das: `MODE` 1 und `boot_pool`, außer EXIT war beim Einschalten gedrückt (`[PANEL] + 0x18`, `KILL`). Dann schützt es die Samples des laufenden Patterns, erlaubt `swap_ok` das Verdrängen, und `place` sucht Platz im Budget des Swaps. An diese Stelle setzt das Vorhören den Allocator-Cursor `0xC00F9C80` und importiert noch einmal. Danach steht der Cursor wieder auf dem größeren der beiden Werte. Was verdrängt wurde, lädt der Swap wieder, wenn ein Pattern es braucht. Nur wenn alles Geladene zum laufenden Pattern gehört, zeigt das Laufzeit-Popup zwei Sekunden "Error" und "DSP FULL". Mit EXIT beim Einschalten ist die ganze Laufzeit aus, also auch das Vorhören.
- **Erst beim Druck.** Der Cursor allein lädt nie, erst ein Pad-Druck auf der WAV. Geht der Cursor während des Ladens weiter, setzt der Rahmen jedes Bild Bit 30 im Wort `PREVIEW` (nicht bei 0 und nicht bei 2, solange `place` läuft). Die Parser-Haken `protect_pcm_parser_write` und `protect_pcm_parser_tail` (`tools/patch/sample_pcm.py`) prüfen es nach jedem 64-KiB-Stück und brechen wie bei einem Schreibfehler ab (Code 4, Bit 29 frei, damit das Ruhewort `0xFFFFFFFF` nicht zählt). Der CommandTask setzt dann `FREE`, der Platz wird gelöscht.
- **Spielen.** Gebunden wie SAMPLE EDIT: Auswahl und Pad-Modus gesichert, `0xC007F2B4(Modell, Platz)`, Pad-Modus 13, Note an Pad 0. Loslassen des letzten Pads schickt Note aus.
- **Aufräumen.** Cursor weg von der Datei, eine Taste, EXIT: Note aus, Auswahl zurück, `0xC007F130` stellt das Pattern zurück, alter Pad-Modus, dann löscht der CommandTask den Platz (`DELETE 0xC004E558`).
- **LEDs.** Im Browser auf einer WAV alle 16 Pads rot, nach dem Laden alle blau, beide Tabellen des LED-Managers, gesendet nur bei Änderung. Verlässt der Cursor die WAV, holt `0xC00892D4` die normalen LEDs einmal zurück.
- **Speicher.** RAM ab `0xC018F630`, der eigene Platz `PREVIEW` hinter `DUG_STATE` (256 Bytes, davon 192 belegt, FF beim Einschalten zählt als Ruhe). Code: 1764 Bytes in MORE3, danach bleiben dort 11.920 Bytes vor den Sprachtexten. Im MORE-Bereich bleiben 2000 Bytes Reserve. CODE1 des Swaps: 36 Bytes frei, PROTECTION_CODE: 32 Bytes frei (Stand 2026-12-03).

Gemessen im Emulator auf beiden roten Builds, jeweils grün:

- Pad lädt Platz 998, Part 0 klingt, Pads blau, Pad-Modus 13 solange gebunden. Zweiter Druck spielt die Note neu.
- Cursor auf eine andere Datei: Platz 998 wieder frei, Pads rot, Auswahl (Part 5) und Pad-Modus zurück.
- Eine WAV mit 300000 Frames (6,25 s) lädt mit 480000 Bytes, 24 Bit genauso, Stereo mit 960000 Bytes.
- Eine kaputte WAV, schnelles Drehen und Drücken, eine gezogene Karte: nichts bleibt geladen, Auswahl und Pad-Modus zurück, keine Assertion.
- Pad-Modi 3, 4, 5, 6, 7, 0, 2, 9: jedes Mal gebunden und danach der alte Modus.
- Pattern Byte für Byte gleich, die geladenen Samples bleiben, das Kartenabbild Byte für Byte gleich.
- Swap an, DSP voll: die zwei Samples, die kein Part mehr nutzt, gehen raus, das des laufenden Patterns bleibt, die Datei lädt. Zurück auf Pattern 0 lädt der Swap die zwei wieder.
- Swap schlafend (`MODE` 0), DSP voll: das Vorhören weckt ihn (`MODE` 1), 500 und 501 gehen raus, die Datei lädt. Zurück auf Pattern 0 sind 500 und 501 wieder da.
- Alles Geladene gehört zum laufenden Pattern: der Text DSP FULL wird gezeichnet, nichts geladen. EXIT beim Einschalten: Swap bleibt aus, das Vorhören startet nicht.
- Cursor über vier WAVs ohne Druck: nichts lädt. Pad auf einer 6,25-s-WAV, 0,2 s später Cursor weiter: das Laden endet 0,04 s danach (vorher lief es noch 0,78 s bis zum Ende), Platz frei, DSP und Allocator-Cursor wie vorher, Pads rot.
- Der Sequencer läuft im Browser nicht: DATA UTILITY öffnet nicht, solange er spielt, PLAY im Browser startet ihn nicht. Das Transport-Wort von Hand auf 1 gesetzt: die Pads gehen an die Firmware.

Bekannt: Ist beim Binden kein Pad mehr gedrückt, kommt kein Note aus, das Sample spielt bis zu seinem Ende (höchstens 5 s).

Quelle: Messung
