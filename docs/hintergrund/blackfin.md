# Blackfin: was der Emulator-Worker über den DSP weiß

Deutsche Version | [English version](blackfin.en.md)

Befunde zum [DSP](../glossary.md#dsp) der Electribe, die beim Bau des Blackfin-Workers im [Emulator](../emulator.md)
herauskamen: Start, Speicherzugriffe, DMA, Systemsteuerung, RTOS-ROM, Bindung der Sample-Bibliothek und die beiden Simulatoren.
Alles lief im Simulator oder im Emulator mit erzeugten Programmen, nichts am Gerät. Die ursprünglichen Messnotizen stehen in
der Git-Historie (`git show 03c7827adc7b:docs/messungen/<datei>`); die Seite nennt sie unter jedem Befund als Quelle.

Markierungen: **gemessen** (im Simulator oder Emulator beobachtet), **hergeleitet** (aus Handbuch, Header oder Befehlssatz),
**offen**.

Die Peripherie-Modelle selbst stehen in den Messungen
[HOSTDP-FIFO und DMA1](../messungen/2026-11-14-blackfin-host-fifo.md),
[SPORT0 und der native Audiotakt](../messungen/2026-11-14-blackfin-sport0.md) und
[gemeinsame Modellzeit](../messungen/2026-11-14-blackfin-modellzeit.md); der Aufbau des Kerns in
[QEMU als DSP-Kern](../messungen/2026-11-16-qemu-dsp-kern.md).

## Start des DSP

**Native Systemsteuerung (gemessen).** Mit einem Stummel für den ROM-Aufruf läuft der originale DSP-Start durch beide
`bfrom_SysControl`-Aufrufe der Funktion bei `0xFFA04E24`. Die Argumente kommen vom originalen DSP-Code:

| Register | Erster Aufruf | Zweiter Aufruf |
|---|---|---|
| `VR_CTL` | `0x30B0` | `0x30B0` |
| `PLL_CTL` | `0x2A00` | `0x2A00` |
| `PLL_DIV` | 5 | 4 |
| `PLL_LOCKCNT` | `0x0200` | `0x0200` |

`PLL_CTL = 0x2A00` heißt MSEL 21. Mit dem Quarz von 24,576 MHz (am geöffneten Gerät abgelesen) sind das rund 516 MHz Kern und
129 MHz Bus (hergeleitet). Quelle: Messung 2026-11-14/blackfin-syscontrol.

**ROM-Aufruf `0xEF000038` (hergeleitet).** Der von Analog Devices veröffentlichte ROM-API-Header (Linux-Kern 4.16,
`arch/blackfin/include/asm/bfrom.h`) ordnet `0xEF000038` der Funktion `bfrom_SysControl` zu. `R0 = 0x711` fordert einen
Schreibzugriff auf `VR_CTL`, `PLL_CTL`, `PLL_DIV` und `PLL_LOCKCNT` an. `R1` zeigt auf eine Struktur mit fünf 16-Bit-Feldern,
`R2` ist reserviert (null). Die Registersteuerung steht im Kapitel 18 des BF52x-Hardwarehandbuchs. Rückgabewert und
vorübergehende Registerwirkungen sind nicht belegt; ein Aufruf in das ROM ohne bekannte Antwort bleibt ein sichtbarer Startfehler,
keine Nullantwort. Quelle: Messung 2026-11-14/blackfin-rtos-rom.

**Upload und Initialisierung sind getrennte Zustände (Entscheidung).** Die ARM-Funktion `0xC0011AB8` bestätigt den Abschluss
ihrer SPI-Übertragung und prüft nicht den Zeiger, den der DSP-Code später bei `0xFF9031D8` ablegt (nach der Initialisierung steht
dort `0x01C722A0`, vorher null). Darum gilt im Emulator: ein korrekter Strom darf den Upload abschließen, ohne einen
initialisierten DSP zu behaupten. Ein kaputter Strom oder ein Workerfehler darf keinen Upload-Erfolg veröffentlichen. Die
Bereitschaftsprüfung bleibt eine getrennte, begrenzte Diagnose. Die Host-Port-Statusantwort `0x85` bedeutet nur
Transportbereitschaft. Quelle: Messung 2026-11-14/blackfin-boot-ruecklesen.

**Direktes Laden (gemessen).** Wird das DSP-Programm direkt in den Speicher gelegt (Adresse `file = ram - 0xC0000000 + 0x100`),
laufen die Boot-ROM-Initialisierungsblöcke nicht. Sechs Initialisierungsfunktionen laufen dann bis zu ihrem echten Rücksprung
(7732 Einzelschritte). Der direkte Start bei `0xFFA00000` bleibt im virtuellen Modus bei `0xFFA00090` (Interrupt-Rückkehr) ohne
Bereitschaftsantwort. Quelle: Messung 2026-11-14/blackfin-boot-ruecklesen.

## Speicherzugriffe und DMA

**Speicher-DMA (hergeleitet).** Beim BF52x-Modell liegt der Datenpfad der Speicher-DMA (MDMA) unter `0xFFC00F00` und
`0xFFC00F40`. Die gleich aussehenden `0xFFC00E00` und `0xFFC00E40` sind normale DMA-Kanäle. Quelle: Messung
2026-11-14/blackfin-speicherzugriffe.

**Daten-Cache (am Gerät gelesen).** Der DSP führt die Seite `0x01F00000` in seiner CPLB-Tabelle (`0xFF803794`) als write-through
gecacht. Ein Wort, das der ARM über den Host-Port dorthin schreibt, sieht DSP-Code, der die Zeile laufend liest, erst nach
`FLUSHINV`. Der QEMU-Worker bildet keinen Daten-Cache nach, ein grüner Emulatorfall belegt so einen Austausch also nicht.
Quelle: Messung [2026-11-24/ifx-dsp-last](../messungen/2026-11-24-ifx-dsp-last.md).

**Beobachter für Datenzugriffe (gemessen).** Der Worker kann ein Adressfenster beobachten und zählt Lesen und Schreiben von
Kern und DMA getrennt (erfolgreiche Zugriffe und Bytes im Fenster, dazu Adresse, Breite und Ursprung des letzten Treffers; beim
Kern der PC, bei DMA Registerbasis und aktueller Deskriptor). Er liefert Summen und den letzten Treffer, keine zeitlich geordnete
Spur. Befehlsholen, Deskriptorabrufe, Zugriffe der Prüfschnittstelle, L1-Testzugriffe über MMU-Register und direkte Schreibzugriffe
der nachgebildeten ROM-Funktionen zählen nicht. Null Treffer heißt deshalb nicht Speicherstille. Quelle: Messung
2026-11-14/blackfin-speicherzugriffe.

**Schreibzugriff über die Grenze zum ersten User-Sample (gemessen im Emulator).** Mit dem vollständig korrigierten Worker zeigt die
originale rote Firmware nach 800 ms Modellzeit einen 4 Byte breiten MDMA-Schreibzugriff ab `0x00365EBE`. Zwei Bytes überlappen
das erste User-Sample bei `0x00365EC0`. Es gibt keine ARM-Assertion und keine DSP-Ausnahme. Vollständige PCM-Vergleiche müssen
deshalb auch das erste Halbwort behalten. Die Ursache ist **offen**; die erste PCM-Abweichung im gekoppelten roten Originalstart
bleibt eine eigene Untersuchung und wird nicht durch angepasste Testdaten verdeckt. Der Ring davor (`0x003082C0`, 384000 Byte) rückt je Frame um
2 Byte, die Grenze trifft er also alle 4 s (hergeleitet). Liegt am Anfang des Sample-Speichers eine Aufnahme mit RESAMPLING, wird ihr erstes Halbwort
dabei zu 0, auch mit Korgs roter Originalfirmware (gemessen im Emulator 2026-12-26, drei Aufnahmen über 2,1 s). Quelle: Messung
2026-11-14/blackfin-dma-grenzen und 2026-11-14/blackfin-speicherzugriffe. Verwandt:
[SDRAM-Freiraum](../messungen/2026-11-20-dsp-sdram-freiraum.md).

## HOSTDP-Register

Hergeleitet aus dem BF52x-Hardwarehandbuch (Seiten 8-26 bis 8-32) und den veröffentlichten Registerdefinitionen
(`defBF522.h`, Linux-Kern 4.16):

| Adresse | Register | Rücksetzwert |
|---|---|---|
| `0xFFC03400` | `HOST_CONTROL` | `0x0400` |
| `0xFFC03404` | `HOST_STATUS` | `0x000C` |
| `0xFFC03408` | `HOST_TIMEOUT` | `0` |

- Die MMRs sind 16 Bit breit; das Timeoutfeld hat 11 Bit. Das Modell erlaubt zusätzlich nullerweiterte 32-Bit-Lesungen wie die
  übrigen GNU-MMR-Modelle und weist 32-Bit-Schreibzugriffe ab.
- `HOST_STATUS`: `DMA_CMPLT` wird durch eine geschriebene Eins gesetzt, `HSHK` ist beschreibbar, `HIRQ`, `HOSTDP_TOUT` und
  `HOSTRD_DONE` werden durch eine geschriebene Eins quittiert. Nur-Lese-Bits ändern sich dadurch nicht.
- `BTE` folgt der Timeoutfreigabe in `HOST_CONTROL`. Das Resetbit liest sich als null. Ein Softreset setzt den Status zurück,
  erhält Steuerung und Timeout und nimmt anstehende Interruptsignale zurück.
- Der Konfigurationsstatus ist als atomarer, untätiger Zustand nachgebildet: Einschalten erlaubt Konfiguration, HRDY-Override sperrt
  sie. Eine zeitgenaue Rücksetzsequenz während eines laufenden Transfers ist **nicht geprüft**.

Die Statuswerte `0x018C` und `0x008C` und die Quittierung durch die Handler stehen in
[HOSTDP-FIFO und DMA1](../messungen/2026-11-14-blackfin-host-fifo.md). Quelle: Messung 2026-11-14/blackfin-hostdp.

## RTOS und ROM

**Fehler im GNU-Simulator bei parallelen Instruktionen (gemessen, behoben).** Bei einer Addition oder Subtraktion schrieb der
GNU-Kern das Zielregister sofort, ein paralleler Speicherzugriff las deshalb den neuen statt den alten Wert. In der
Stackeinrichtung bei `0xFFA0AFAA` landete so die untere Stackadresse statt des Stackendes im Register. Der spätere Stackrahmen
überschrieb die virtuelle Funktionstabelle des Task-Objekts, die Folge war der ungültige Aufruf bei `0xFFA0BE6C`. Der Builder
stellt Additions- und Subtraktionsergebnisse in dieselbe verzögerte Schreibwarteschlange wie die anderen parallelen
Ergebnisse. Sechs erzeugte Gegenproben (Add und Sub, mit und ohne Sättigung, an beiden Überlaufgrenzen): vier schlagen mit dem
alten Kern fehl, alle sechs bestehen mit dem korrigierten. Der native Start erreicht danach den ROM-Aufruf `0xEF000038`.
Quelle: Messung 2026-11-14/blackfin-rtos-rom.

**ROM-Fenster (gemessen).** Die mitgelieferten ROM-Tabellen für den BF527, das Modell des Simulators (im Gerät sitzt ein BF523), sind leer. Der Builder bildet leere Tabellen nicht
ab. Vor jeder Instruktion im Fenster `0xEF000000` bis `0xEFFFFFFF` hält der Prozess an und meldet PC, letzte Instruktion,
`RETS` und alle 54 lesbaren Register. Ein unbekanntes Ziel beendet die Sitzung mit Fehler, auch wenn dort ein Haltepunkt gesetzt
ist. Quelle: Messung 2026-11-14/blackfin-rtos-rom.

## Bindung der Sample-Bibliothek an native DSP-Aufträge

Regel für native DSP-Aufträge des Sample-Swap (gemessen im Emulator und mit erzeugten Daten):

- DSP-Registeraufträge (Schreiben nach `0xFF900018`, 64 Halbwörter über `0xC00142D8`) bleiben gültig, wenn ein unabhängiger
  Dateileser seine Epoche ändert. Beobachteter Fehlalarm: im Stock-Dauerwechsel wechselte nur die Epoche eines fremden Lesers von
  328 auf 329, Task, Bibliotheksgeneration, Modus und Sitzung blieben gleich, Zeitgrenze und Pollbudget waren nicht erschöpft.
- Sample-Daten und der eigene Swap-Schritt brechen bei fremden Epochen weiterhin ab. Die Bindung gilt für jede native Spanne, die
  `[0x00365EC0, 0x01C65EC0)` überschneidet, und für den Swap-Schritt. Überlaufende Bereiche und andere Aufrufer bleiben streng.
- Nur die beiden bekannten nativen Sample-Funktionen dürfen bei einer Spanne vollständig außerhalb dieses Bereichs unabhängig von
  Datei- und Cache-Epochen arbeiten. Task, IRQ-Zustand, Ressourcenbesitz, terminaler Fehlerzustand, Zeitgrenze und Pollbudget
  bleiben geschützt.
- Der Ressourcenerwerb reicht die Bindung an den Transaktionskontext weiter. Die Entscheidung liegt im bereits reservierten
  Stackbereich bei Kontextoffset 120, es wird kein zusätzlicher RAM belegt. Wartefristen sind nicht erhöht, ein gesetzter
  DSP-Fehler wird nicht zurückgesetzt.
- Hergeleitet: die nativen Sample-Funktionen halten die DSP-Adresse bei `FP-16` und die Halbwortzahl bei `FP-22`; die
  Ressourcenaufrufe liegen bei `0xC0014248` und `0xC00142D4`. Eine bestehende Prüfung der Originalbytes sichert die Frames beider
  roten Firmwarefassungen.
- Gegenproben (49 gezielte ARM-Prüfungen): beide Richtungen an den Bereichsgrenzen, Adressüberlauf, Taskwechsel, fremde
  Schrittbesitzerschaft, gesperrte IRQs, bestehende Zeitgrenze. Der Stock-Dauerwechsel besteht mit acht Wechseln und
  identischen PCM-Daten.
- **Offen:** Gerätetests mit genau dieser kombinierten Firmware (Start, Auswahl bisher ungeladener Samples, wiederholte Pattern-
  und Chain-Wechsel, ausklingende Stimmen, Import, Bearbeiten, WRITE). Aus der Emulatorprüfung folgt keine Freigabe der
  RAM- und DMA-Nutzung.

Quelle: Messung 2026-11-12/native-dsp-bibliotheksbindung.

## Die beiden Simulatoren

**Der GNU-Simulator ist die Referenz (hergeleitet).** Der QEMU-Port (github vapier/qemu, Zweig `bfin`, Commit `ae8fe9a`) rechnete
ohne Patch nur 17 von 76 Vergleichen gleich zum GNU-Simulator. An jeder abweichenden Stelle lag QEMU falsch, nachgeprüft über
Einzelschritt und Befehlssatz. Damit ist die Frage beantwortet, welcher Simulator beim Filterkern richtig liegt: der
GNU-Simulator. Mit `tools/dsp/qemu-bfin.patch` rechnen alle 38 prüfbaren Funktionen bit-gleich. Die Fehlerklassen von QEMU:

- `SIGNEXTEND` für 16-Bit-Konstanten (auf arm64 falsch, wie im GNU-Simulator).
- `Rx = ASHIFT Ry BY Rz.L (S)`: Befehl fehlt, sättigendes Schieben (Hilfsfunktion `ashift32_sat`).
- Mehrfachbefehl mit Registerkonflikt (`R0 = [P0++] || [I1++] = R0`): spätere Spalten sahen das neue R0.
- MAC und MULT: Produkt ins Akku (`A0 = R1.H * R0.H`) nicht vorzeichenerweitert ab Bit 31, Runden und Sättigung auf 16, 32 und
  40 Bit fehlten.
- Akku schieben: `A1 >>> 15` ohne Vorzeichenerweiterung auf 40 Bit.
- `Rx = Ry << imm (S)` schob um `-imm`.
- 32-Bit-Add und Sub mit `(S)` ohne Sättigung.

Quelle: Messung 2026-11-16/qemu-bfin-vergleich.

**Bau des GNU-Simulators auf macOS (gemessen).** Die Erzeugung von `sim_modules_detected` benutzt eine `sed`-Anweisung ohne
abschließendes Semikolon. Das macOS-`sed` lehnt sie ab, die Pipeline meldet wegen der folgenden Sortierung trotzdem Erfolg, die
Modulliste bleibt leer, und der Hardware-Modus stürzt in `sim_hw_parse` ab. Mit der portablen Schreibweise enthält die Liste
`sim_install_hw`. Die mitgelieferte alte zlib baut mit dem verwendeten macOS-SDK nicht, der Builder nimmt die System-zlib. Quellstand
ist GNU GDB 15.2, der Builder prüft die SHA-256 des Archivs vor dem Entpacken. Quelle: Messung 2026-11-14/blackfin-boot-ruecklesen.

**Der DSP schläft nie (gemessen).** Jeder Sync läuft 1,5 bis 2,5 Zyklen je Befehl, keiner endet in `IDLE`. Echtzeit bräuchte bei
rund 2 Zyklen je Befehl etwa 200 Mio. Befehle je Sekunde, also das 25-fache des GNU-Workers. Die heißen Stellen sind der
RTOS-Kern (Queues, Sperren mit `CLI`/`STI`, Taskwechsel um `0xFFA0AAA8`, `0xFFA0B6F8`, `0xFFA0B94C`). Korg lässt den Leerlauf als
Dauerschleife laufen, nicht mit `IDLE`. Quelle: Messung 2026-11-16/dsp-sim-tempo. Welche Schleife das ist und wie viel Zeit sie
nimmt, steht unter [Last des DSP und Leerlauf-Sprung](#last-des-dsp-und-leerlauf-sprung). Die Schleife `0xFFA05104` bis
`0xFFA0516E` gehört zum Warten beim Start (`0xFFA050FC`,
[Emulator](../emulator.md#tempo-des-emulators)) und läuft im Betrieb nicht: in 15542 Befehlen Leerlauf kam sie nicht vor.
Quelle: Messung 2026-12-03/dsp-worker-last.

**Poll-Vorlauf im Emulator (gemessen).** Die Firmware wartet in `0xC001462C` auf den DSP und liest dabei `DSP_CTRL` zweimal je
Durchlauf, mit Schreibzugriffen auf den Stack. Der Poll-Vorlauf (`tools/emu/machine.py`, `POLL_READS = 4096`, mit `0` aus) rechnet
einen Durchlauf in einem zweiten Unicorn aus einer Kopie nach, wenn der gleiche Status wiederkehrt. Er zählt nur, wenn Register,
Flags und alle geschriebenen Stellen dem Ausgangszustand gleichen. Dann rechnet der Worker die DSP-Schritte bis zu jedem künftigen
Lesezugriff am Stück, und ganze Durchläufe entfallen. Zahlen stehen im [Emulator](../emulator.md#tempo-des-emulators).
Quelle: Messung 2026-11-16/dsp-sim-tempo.

## Last des DSP und Leerlauf-Sprung

Gemessen am Worker allein mit `tools/dsp/worker_load.py`: der Emulator nimmt eine Szene auf (alle Anfragen an den Worker ab
Reset), danach spielt das Werkzeug die Aufnahme ohne ARM-Emulator ab und vergleicht jede Antwort. Das Messfenster sind 2 s
Modellzeit nach dem Boot (96000 Frames, 1032 Mio. Zyklen). Szenen: **leer** (Sequencer steht) und **voll** (16 Parts spielen,
IFX an und MFX-Send auf allen Parts), je Hacktribe und Stock 2.02. Der SPORT-Eingang ist `lcg`, mit Stille bootet die Kopplung
nicht. Alle Zahlen sind Emulatorwerte auf einem Mac M5 unter Last 6 bis 26, keine Gerätewerte.

**Wo die DSP-Zeit bleibt (gemessen).** Stichprobe alle 4001 Zyklen im Fenster, zugeordnet nach `IPEND` und Stack-Seite:

| Szene | Interrupts | Abfrage-Tasks | Audio-Task | Zyklen je Befehl |
|---|---:|---:|---:|---:|
| Hacktribe leer | 1,65 % | 79,81 % | 18,54 % | 1,78 |
| Stock leer | 1,65 % | 79,82 % | 18,53 % | 1,78 |
| Hacktribe voll | 5,79 % | 15,69 % | 78,52 % | 1,39 |
| Stock voll | 5,78 % | 13,31 % | 80,91 % | 1,41 |

Die Abfrage-Tasks sind der Leerlauf. Zwei Tasks (Stacks um `0x01E013xx` und `0x01E01Cxx`) fragen den RTOS-Kern nach einem
Ereignis (`0xFFA0B6F8`) und geben die CPU ab (`0xFFA0B94C`): Task 1 in `0x01F0E8D2` bis `0x01F0E8F0` über `0x01F0E7F4`, Task 2 in
`0x01F0E6D2` bis `0x01F0E75E`. Eine Runde durch beide hat 497 Befehle, 982 Zyklen und 215 Speicherzugriffe, kein
Geräteregister; 27 Runden in Folge liefen denselben Weg. Die Audio-Arbeit läuft in einer eigenen Task (Stack `0xFF905000`, Code
`0xFFA01300` bis `0xFFA04Axx`), die je Block geweckt wird; die SPORT-ISR (IVG9) ist kurz. Das DSP-Programm ist in Stock und
Hacktribe 2.02 dasselbe.

**Leerlauf-Sprung im QEMU-Worker (Stand im Code, `tools/dsp/blackfin_hybrid.c.inc`).** Der Worker hält an der Ankeradresse
`0x01F0E7F4` und lässt den GNU-Simulator eine Runde rechnen. Dabei schreibt er mit: die ausgeführten Codebytes, jeden Lesezugriff
mit Wert und jeden Schreibzugriff. Kommt die Runde mit demselben CPU-Zustand am Anker an, hat sie nur RAM berührt, hat kein
Ereignis PC oder Interrupt-Zustand geändert und stehen Code und gelesene Werte noch so da, dann ist sie ein Fixpunkt: jede weitere
Runde täte dasselbe, bis ein Ereignis oder der Host etwas ändert. Bei späteren Halten am Anker mit demselben Zustand, denselben
gelesenen Werten und demselben Code schreibt der Worker die Endwerte der Runde und rückt Takt, `CYCLES`, Ereignisse und
Befehlszähler um ganze Runden vor, höchstens bis zum nächsten Ereignis oder zum Ende der Anfrage. Danach rechnet QEMU weiter.
Der GNU-Worker ist unverändert und bleibt die Referenz.

- Zum verglichenen Zustand zählen Daten- und Zeigerregister, die Adressregister (I, M, B, L), beide Akkus, die Schleifenregister,
  `ASTAT`, beide Stackzeiger, `SEQSTAT`, `SYSCFG`, `RETS`, PC und der Zustand des Interrupt-Controllers.
- Nicht dazu zählen `CYCLES`/`CYCLES2` und die Rücksprungregister `RETI`, `RETX`, `RETN`, `RETE`: sie ändern sich mit jedem
  Audio-Block, die Runde benutzt sie nicht. Benutzt eine Runde sie doch (Registertransfer, `RTI`, `RTX`, `RTN`, `RTE`, `EXCPT`),
  gilt der Beweis nicht.
- Der Beweis endet auch bei einem Geräteregister, einem DMA-Zugriff, mehr als 2048 Befehlen oder 512 Zugriffen. Scheitern drei
  Beweise, ohne dass ein Ereignis dazwischenkam, hält der Worker für eine wachsende Zahl Zyklen nicht mehr am Anker.
- `BLECH_IDLE_ANCHOR=ADRESSE` verlegt den Anker, `0` schaltet den Sprung ab. Ohne Gerätemodell (Funktionsvergleich) und mit
  gesetztem Speicher-Beobachtungsfenster ist er aus.
- `BLECH_HYBRID_STATS=PRÄFIX` schreibt Sprünge, übersprungene Zyklen, begonnene und gehaltene Beweise und die Abbruchgründe.

**Ergebnis (gemessen).** Jede Antwort der Wiedergabe ist mit und ohne Sprung gleich, der GNU-Worker liefert dieselben Antworten.
Faktor = Laufzeit der Zeitschritt-Anfragen im Fenster gegen 2 s Echtzeit, kleinster Wert aus den Läufen:

| Szene | übersprungene Zyklen | QEMU ohne Sprung | QEMU mit Sprung | GNU |
|---|---:|---:|---:|---:|
| Hacktribe leer | 49,73 % | 2,29 | 2,00 | 21,46 |
| Stock leer | 49,73 % | 2,34 | 2,04 | 22,13 |
| Hacktribe voll | 1,98 % | 10,02 | 11,25 | 50,69 |
| Stock voll | 0,40 % | 9,89 | 12,56 | nicht gemessen |

Im leeren Pattern spart der Sprung rund 13 % Laufzeit, obwohl er die Hälfte der Zyklen überspringt. Im vollen Pattern greift
er kaum: der ARM schiebt den DSP dort in Schritten von im Schnitt 327 Zyklen vor, ein Beweis beginnt aber erst, wenn in der
Anfrage mehr als 1024 Zyklen übrig sind. Die Laufzeiten im vollen Pattern streuen stark: derselbe Worker mit derselben Aufnahme
brauchte bei ähnlicher Last 9,9 bis 23,4. In abwechselnden Paaren (alt, neu, neu, alt) lagen die Mittel bei 19,9 ohne und 21,4
mit Sprung (Hacktribe) und 21,3 und 21,1 (Stock). Ein Unterschied zwischen alt und neu ist damit nicht messbar. Woher die
Streuung kommt, ist ungeprüft (Vermutung: auf welchen Kernen Host und Worker landen).

**Was den Worker Zeit kostet (gemessen, Folgerungen hergeleitet).**

- Den Leerlauf rechnet QEMU schon billig. Darum sinkt die Laufzeit viel weniger als die Zahl der Zyklen.
- Im vollen Pattern stellt der ARM im Fenster 3,16 Mio. Zeitschritt-Anfragen statt 48.000, im Schnitt 327 statt 21.500 Zyklen
  lang. Ein Prozessprofil (`sample`) zeigt den Worker dort rund die Hälfte der Laufzeit beim Warten auf die nächste Anfrage
  (54 % ohne Sprung, 47 % mit), nur der Rest ist Rechnen. Hergeleitet: der Faktor im vollen Pattern hängt zuerst an der Zahl der
  Anfragen und ihrem Hin und Her, erst danach am Rechnen.
- Im Leerlauf gibt QEMU 2,31 Mio. Befehle an den GNU-Simulator ab (Start und Fenster, Hacktribe). 1,66 Mio. davon sind
  Gerätezugriffe: Start der Speicher-DMA (`0xFFA01864` bis `0xFFA01890`, 1 Lesen und 6 Schreiben ab `0xFFC00F00`), Warten auf
  deren Status (`0xFFA0169E`, `0xFFC00F28`), DMA-Kanäle und der Host-Port-Status. Dazu 180.000 Lesezugriffe auf `CYCLES` und
  `CYCLES2` in der ISR, der Rest sind Befehle am Interrupt-Controller (`RAISE`, `EXCPT`, `RTI`, `STI` mit wartendem Interrupt).
  Laut Prozessprofil kosten die Abgaben rund 9 % der Laufzeit, Ereignisse (vor allem DMA) rund 23 %.

**Gerätezugriffe in QEMU (Stand im Code).** DMA-Register (lesen und schreiben), Host-Port-Register (lesen) und `Rn = CYCLES`
oder `CYCLES2` macht QEMU selbst. Der GNU-Simulator rückt vorher die Zeit bis zum Beginn des Befehls vor, ruft dieselbe
Geräteroutine auf wie bei einer Abgabe und nennt QEMU das neue Zyklenbudget, denn ein DMA-Start plant ein Ereignis ein. Ein
Zugriff, der einen Interrupt auslöst, bricht den Worker ab. `BLECH_QEMU_MMR=0` schaltet das ab. Ergebnis (gemessen): Abgaben im
Leerlauf 2,31 auf 0,46 Mio., alle Antworten der vier Wiedergaben gleich der Aufnahme. Bei Last 4 bis 16 war die Laufzeit nicht
messbar besser (Paare alt, neu, neu, alt; voll kleinster Wert 11,2 alt gegen 10,8 neu, im Rauschen).

Prüfungen: `tools/emu/test_blackfin_clock.py` (`IdleSkip`, erzeugte Schleife mit und ohne Sprung im Vergleich;
`DeviceFastPath`, Speicher-DMA und `CYCLES` mit und ohne Schnellpfad),
`tools/dsp/qemu_worker_tests.sh alle`, `qemu_compare.py` (Funktionen, Fuzz, 10000 Blöcke je Firmware).
Quelle: Messung 2026-12-03/dsp-worker-last.
