# USB

Was die Electribe am USB anbietet, wo der Treiber in der Firmware liegt, was eine zweite Schnittstelle für Daten bräuchte
und wie die Treiber der Rechner sie sehen. Alles gilt für den roten Sampler 2.02 mit [Hacktribe](../glossary.md#hacktribe).
Der Weg der Daten über [SysEx](../glossary.md#sysex) steht in [Sample-Datei](sample-datei.md) und
[development.md](../development.md). Welche SysEx-Befehle Korgs eigene Firmware kennt und wo ihre Daten landen, steht in
[Korgs SysEx-Befehle](korg-sysex.md).

Die Rohmessung ist gelöscht und in der Git-Geschichte lesbar:
`git show 03c7827adc7b:docs/messungen/2026-10-24-usb.md`.

Markierungen: **gemessen am Gerät**, **offline gelesen** (Abbild `hacktribe-original.VSB` gelesen), **hergeleitet**,
**offen**.

## Was das Gerät anbietet

Gemessen am Gerät (24.10.), nur lesend an einem Linux-Rechner: `lsusb`, `/sys/bus/usb/devices`, `dmesg`, `/proc/asound`.
Kein SysEx, keine MIDI-Nachricht, kein Reset. Ohne Root meldet `lsusb -v` "Couldn't open device", die Deskriptoren kommen
dann aus dem Cache des Kernels, die Jack-Namen fehlen dort.

| Eigenschaft | Wert |
|---|---|
| VID/PID | `0944:012E`, "KORG INC." / "electribe2 sampler", keine Seriennummer, `bcdDevice` 1.00 |
| Geschwindigkeit | USB 2.0, High Speed (480 Mbit/s) |
| Geräteklasse | 0 (pro Schnittstelle), EP0 64 Byte |
| Konfiguration | eine, selbst versorgt, `MaxPower` 0 mA, `wTotalLength` 83 Byte |
| Schnittstellen | **eine**: Nummer 0, Klasse Audio (1), Unterklasse MIDI Streaming (3). Keine AudioControl-Schnittstelle, die die USB-MIDI-Norm vor MIDI Streaming verlangt |
| Jacks | zwei pro Richtung: Embedded IN 16 / External OUT 64, Embedded OUT 48 / External IN 32 (ein Kabel je Richtung) |
| Endpunkte | EP1 OUT `0x01` und EP1 IN `0x81`, beide Bulk, 512 Byte |
| Andere Klassen | keine: kein Massenspeicher, kein CDC, kein Vendor |
| Linux | bindet `snd-usb-audio` und meldet "Quirk or no altset; falling back to MIDI 1.0"; ALSA-Port `hw:2,0,0` "electribe2 sampler _ PAD/KNOB", Typ Legacy |

## In der Firmware

| Aussage | Status |
|---|---|
| Controller ist USB0 des AM180x bei `0x01E00000` (Mentor MUSBMHDRC, OTG, High Speed). Der Getter `0xC0016628` gibt die Basis zurück. USB1 (OHCI, `0x01E25000`) kommt im Abbild nicht vor | offline gelesen: die Basis steht einmal als Immediate, die Konstante `0x01E25000` gar nicht |
| Treiber in vier Quelldateien laut Assert-Strings: `MCU/Component/AM180xUSB.cpp` (rund `0xC00195D8` bis `0xC001AA7C`), `usb/cusbdc.cpp`, `usb/cusbreq.cpp`, `usbmidi/cusbmin.cpp` und `tusbmin.cpp` (`0xC002C6CC` bis `0xC002CA04`) | offline gelesen |
| Kein Code für andere Klassen: keine Quelldatei, keine Strings, keine Deskriptoren für Massenspeicher, CDC oder Vendor | hergeleitet, das Fehlen von Code ist so nur wahrscheinlich |
| Deskriptortabelle bei `0xC00A40B4`: FS-Gerät `0xC00A3FD0` (`bcdUSB` 1.10), FS-Konfiguration `0xC00A3FF8` (Bulk 64 Byte), HS-Gerät `0xC00A3FE4` (2.00), HS-Konfiguration `0xC00A404C` (Bulk 512 Byte), dahinter die Zeiger auf die Strings. 11 Verweise aus dem Treiber | offline gelesen |
| Strings in UTF-16 ab `0xC00A410E`: Hersteller, Produkt, Jack 3 "electribe2 sampler _ SOUND", Jack 4 "electribe2 sampler _ PAD/KNOB". Linux zeigt nur den zweiten | offline gelesen |
| Endpunkt-Einrichtung `0xC0019990` setzt nur Index 1 (`INDEX` `0x40E`): RX-FIFO bei FIFO-Adresse 64 Byte, TX-FIFO direkt dahinter, Größe gleich Paketgröße (64 oder 512, sonst Assert). EP2 bis EP4 werden nicht eingerichtet | offline gelesen (Schreibzugriffe auf `0x40E`, `0x462`, `0x463` und weitere Register des Index-Fensters) |
| FIFO-RAM belegt: 64 (EP0) + 512 + 512 Byte bei High Speed | hergeleitet; die Größe des FIFO-RAM im AM1802 ist nicht nachgelesen |
| Interrupt: AINTC-Kanal 58. Der Einstieg `0xC0025CCC` quittiert den Kanal und springt in den Handler `0xC00200D0`; der liest `INTMASKEDR` (`+0x38`) des TI-Rahmens (PDR-Modus, `CTRLR` Bit 3 aus), löscht alle Quellen (`INTCLRR`), schreibt `EOIR` und verteilt: Bus-Reset (Bit 18) `0xC0020248`, EP0 (Bit 0) `0xC0020384`, EP1 empfangen (Bit 9) `0xC0020960`, EP1 gesendet (Bit 1) `0xC0020BC4` | offline gelesen |
| FIFO lesen `0xC0019F54` nur mit 32-Bit-Zugriffen, schreiben `0xC0019C2C` in Worten und den Rest byteweise. `RXCSR` mit AUTOCLEAR, `TXCSR` mit AUTOSET; ein volles Paket setzt TXPKTRDY von selbst | offline gelesen |
| Asserts: ein Empfangs-Interrupt ohne wartendes Paket (`0xC001A82C`) und ein Sende-Interrupt, solange TXPKTRDY noch steht (`0xC001A958`) | offline gelesen |
| Die MIDI-Klasse nimmt Daten erst nach `SET_CONFIGURATION` (Byte `+0xA` des Gerätezustands). Während sie ein Paket verarbeitet, ist der Empfangs-Interrupt maskiert | offline gelesen, im Emulator so gelaufen |
| Ein empfangenes USB-MIDI-Ereignis (Kabel 0) geht Byte für Byte durch denselben Parser wie DIN in dieselbe Warteschlange, mit Port 4 statt 3; die Antwort geht an den Port der Anfrage | offline gelesen, im Emulator gemessen |
| Gesendet wird aus einem Ring von 16 Paketen zu 512 Byte (ab `+0x28` des MIDI-Objekts, Lesen `+0x22D0`, Schreiben `+0x22C8`). Während ein Paket unterwegs ist, steht `+0x22DE`; erst der Sende-Interrupt (`0xC0022864`) löscht es. Geht dieser Interrupt verloren, sendet die Klasse nie wieder, eine Zeitgrenze dafür gibt es auf diesem Weg nicht | offline gelesen, im Emulator gemessen |
| Sendet die Firmware über USB, ohne dass ein Rechner die Pakete abholt (Kabel draußen), gibt die Klasse nach 250 Versuchen auf (`+0x22DC` des MIDI-Objekts). Sie fängt erst wieder an, wenn sie UNDERRUN in `TXCSR` sieht, das der Controller setzt, sobald ein Rechner nach Daten fragt und keine bereitliegen (`0xC0022D28`) | offline gelesen, im Emulator gemessen |

## <a id="verlorene-interrupts"></a>Verlorene Interrupts

Korgs Handler liest `INTMASKEDR` und schreibt fünfzehn Befehle später `0xFFFFFFFF` nach `INTCLRR` (`0xC001F468`, blau `0xC001AD90`). Endet genau dazwischen ein Paket, ist sein Interrupt gelöscht, ohne dass der Handler ihn gesehen hat. **offline gelesen**

| Verlorener Interrupt | Folge |
|---|---|
| gesendet (TX1) | die Klasse wartet für immer auf ihn (`+0x22DE`) und sendet nichts mehr, das Gerät antwortet nicht |
| empfangen (RX1), nicht maskiert | das Paket bleibt im FIFO liegen, das Gerät hört nichts mehr |
| empfangen (RX1), maskiert | keine: beim Freischalten sieht die Klasse selbst in `RXCSR` nach und setzt den Interrupt von Hand (`INTSETR`, `0xC00213E4`) |

Danach steht die Verbindung, bis der Rechner das Gerät neu anmeldet (Kabel neu stecken). Alles **im Emulator gemessen**. Es trifft vor allem lange Übertragungen, bei denen das Gerät noch sendet, während der Rechner schon die nächsten Pakete schickt: `usbfile.py put` blieb im Emulator so bei Byte 362496 stehen.

Der Patch `usb-interrupts` (`tools/patch/usb_interrupts.py`) schreibt stattdessen `INTCLRR = gelesen | ~INTMSKR`. Ein freigeschalteter Interrupt, den der Handler nicht gelesen hat, bleibt stehen, und das folgende `EOIR` löst ihn neu aus. Maskierte Quellen löscht er wie Korgs Code. Der Fall `usb_interrupt_cases` in `tools/emu/sysex_cases.py` legt je ein Paket genau in die Lücke. Am Gerät **offen**: wie oft es dort vorkommt und der Patch selbst.

## <a id="usb-audio"></a>Die zweite Schnittstelle: USB AUDIO

FEATURES > USB AUDIO im BLECH-Menü (ab Werk OFF) meldet das Gerät mit einer zweiten Schnittstelle an: Klasse `0xFF`, EP2 IN Bulk, 512 Byte
(Full Speed 64). Die App findet sie über die GUID in `ua_ms_guid`. Darüber geht Stereo mit 16 Bit und 48000 Frames je Sekunde (192 KB/s)
an die GELUMPE-App, MIDI bleibt auf Schnittstelle 0. Für andere Programme ist das keine Soundkarte. Der Code liegt in
`tools/patch/script_usb_audio.s` (USB) und `tools/patch/script_usb_sound.s` (Ton). Zu hören ist die Summe hinter dem Master-Effekt, ohne AUDIO IN, auf
der blauen mono. Den Klick des Metronoms macht die App ([Metronom](#usb-audio-metronom)).

| Stelle | Haken | Aufgabe |
|---|---|---|
| Endpunkte nach einem Bus-Reset (`0xC0019970`) | `ua_ep_hook` | EP2: FIFO hinter EP1 (Adresse 1088, 2 x 512 Byte), Paketgröße, Interrupt |
| Interrupt-Handler hinter `EOIR` (`0xC0020114`) | `ua_irq_hook` | Paket gesendet: das nächste einlegen |
| Anfragen ohne Antwort (`0xC00231E8`) | `ua_setup_hook` | `SET_CONFIGURATION` startet den Ton, `SET_INTERFACE` 0, Halt von EP2 |
| Anfragen mit Antwort (`0xC00234A0`) | `ua_answer_hook` | Konfiguration mit zwei Schnittstellen, Status, Microsofts Deskriptoren (`WINUSB`) |
| 2-ms-Tick von PeriodicTask (`0xC002A824`) | `ua_tick_hook` | Frames zählen, neu anmelden |
| Klick des Metronoms (`0xC0014198`) | `ul_click_hook` | den Klick mit seinem Frame an den Rechner melden |

- **Anmeldung:** Die Firmware meldet sich rund 145 ms nach dem Einschalten am Bus, die Einstellungen liest BLECH erst rund 240 ms später.
  Mit der Einstellung nimmt `ua_start` das Gerät deshalb für 200 ms vom Bus, danach fragt der Rechner die zwei Schnittstellen ab.
  **im Emulator gemessen**
- **Aus:** Jeder Haken gibt nach dem Blick auf `UA_ON` an Korgs Code zurück, der Rechner sieht Korgs Deskriptoren unverändert. Das gilt auch
  mit EXIT beim Einschalten.
- **Kein Warten:** Holt der Rechner nichts ab, lässt der Sender die ältesten Frames aus und zählt sie (`UA_LOST`). MIDI läuft weiter.
- **Bus-Reset:** Der Chip löscht dabei alle Register der Endpunkte, auch die Paketgröße (TI SPRUFM9H, **gelesen**). Bis Korgs Treiber EP2 neu
  einrichtet, liest der Sender 0 und sendet nichts. Der Fall `bus_reset_while_sending` legt den Reset genau vor den Sender. **im Emulator gemessen**
- **Einstellung:** Sie wirkt ab dem nächsten Einschalten und steht als Version 7 in der Einstellungsdatei (`script_menu.s`).
- **Erkennen:** INFO meldet mit Bit 20, dass die Firmware USB AUDIO kennt. Ob es an ist, zeigt die zweite Schnittstelle.
- **Windows:** lädt WinUSB über die MS-OS-Deskriptoren, MIDI läuft daneben weiter. Windows fragt je VID, PID und Gerätestand (`bcdDevice`) nur
  einmal nach ihnen und merkt sich ein Nein (`usbflags\0944012E0100`, `osvc` 0). An einem PC, der die Electribe schon ohne USB AUDIO kannte, blieb
  Schnittstelle 1 deshalb ohne Treiber (Code 28), nach dem Löschen des Eintrags lud WinUSB. **gemessen** (Windows 10, Hacktribe, 30.12.2026).
  Mit USB AUDIO meldet die Firmware darum Gerätestand 1.01 statt Korgs 1.00. Damit lud WinUSB am selben PC von selbst, Hören und Aufnehmen in
  der App gehen. **gemessen** (Windows 10, Hacktribe, 31.12.2026)
- **Kabel:** Einmal bei laufendem Testton gezogen und wieder gesteckt: MIDI war nach 1,5 s zurück, der Ton kam ohne Lücke. **gemessen am Gerät**
  (Mac, Hacktribe, 26.12.2026)

Die Fälle in `tools/emu/usb_audio_cases.py` vergleichen jeden Frame, während MIDI-Clock, Noten und eine Datei über Schnittstelle 0 gehen, und
lassen SOFTWARE UPDATE von der Karte mit eingeschaltetem Ton laufen. **im Emulator gemessen** auf Hacktribe, Korg rot und blau.

Ohne die App liest `tools/device/usb_audio_read.py` die Schnittstelle (braucht libusb 1.0): `info` zeigt die Schnittstellen des Geräts, `read` misst
die Rate. Seine Zahlen zu Lücken und falschen Frames gelten nur für den Testton aus der Entwicklung, echten Ton zählt es als falsch.

**Dateien über MIDI:** Die vorhandenen Bulk-Endpunkte haben bei High Speed schon 512 Byte. Der Engpass beim SysEx-Weg
ist eher die Arbeit im Gerät (7-Bit-Packen, ein Block unterwegs) als der Bus: gemessen sind 152 bis 200 KiB/s beim
Flash-Lesen ([Ganzer Flash](../messungen/2026-10-09-flash-dump.md)). Größere Blöcke und mehrere Blöcke unterwegs im
bestehenden BLECH-Protokoll wären der kleinere Schritt, wie viel das bringt, ist nicht gemessen. **hergeleitet**

### <a id="usb-audio-ton"></a>Woher der Ton kommt

- **Abgriff:** Die Erfassung des DSP (Befehl `0x37`) schreibt in einen Ring von 4800 Frames (100 ms). `script_usb_sound.s` startet sie und setzt
  ihren Quellenzeiger auf die Summe, rot mit zwei Wörtern über den Host-Port, blau über den Abgriff von RESAMPLING in der DSP-Datei. Ein
  Durchlauf alle 20 ms holt die neuen Frames in einen Ring von 32 KiB, aus dem der USB-Teil sendet.
- **Eigener Task:** Eine Datei über USB hält CommandTask bis 120 ms und UiTask bis 151 ms an, länger als der Ring reicht. Der Ton läuft deshalb in einem
  eigenen Task. Er benutzt Platz und Stack der StartupTask, die nach dem Start beendet ist. **im Emulator gemessen**
- **Vorrang:** Korgs USB-Task (Priorität 0) rechnet beim Empfang einer Datei bis 129 ms am Stück. Solange der Ton läuft, hat er Priorität 1 und der
  Ton 0. Die Sperre des DSP kennt ihren Halter nicht: hält VoiceTask sie, leiht `ul_lock` ihr für die Wartezeit die Priorität des Tons. Ohne das
  wartete der Ton einmal 76 ms, damit höchstens 1,4 ms. **im Emulator gemessen**
- **Nur bei Bedarf:** Die Erfassung läuft, solange ein Rechner den Ton abholt, und endet 2 s nach dem letzten Paket.
- **Vorfahrt der anderen:** Holt ein Plugin Ton über `korg.audio` oder nimmt die rote mit SAMPLING, RESAMPLING oder Build Mode auf, liest der Ton nicht weiter,
  sendet so lange Stille und kommt von selbst zurück (Build Mode: `usb_sound` in `tools/emu/build_mode_cases.py`). Für ein Plugin gibt er auch die Erfassung ab. Auf der blauen laufen RESAMPLING und Ton gleichzeitig.
- **Zustand für den Rechner:** Die Herstelleranfrage `C1 22 00 00 01 00 10 00` liefert 16 Byte: Version (1), Zustand (0 wartet, 1 Ton, 2 belegt,
  3 DSP ohne Abgriff, 4 Host-Port gestört), Kanäle, 0, dann je 32 Bit zu spät gelesene Ringe, ausgelassene Frames, gesendete Frames.
- **Genauigkeit:** Der Ton gleicht der Ausgabe von Korgs DSP-Code auf 1,1 LSB, mit gedrehter Polarität. Aufnahmen mit RESAMPLING sind mit laufendem
  Ton dieselben wie ohne. **im Emulator gemessen** auf Hacktribe und blau, der Ton auch auf Korg rot. Am Gerät (rot, Hacktribe) klingt das Hören
  am Mac, am Android-Handy und unter Windows sauber, das Aufnehmen am Mac und unter Windows, geprüft nach Gehör (26. bis 31.12.2026). Offen am Gerät: blau, 10 Minuten volles
  Pattern mit LOAD, Start mit EXIT, Linux.
- **Lautstärke:** VOLUME am Gerät ist analog und wirkt nicht auf USB. In der App stellt der gezeichnete Regler Volume ein, wie laut der Rechner oder
  das Handy spielt (`site/app/usb-volume.mjs`). Aufnahme und Pegelanzeige behalten, was das Gerät sendet.
- **Pegel:** PATTERN LEVEL kommt hinter Korgs Begrenzer: 127, 90 und 64 geben Spitzen von 0,999, 0,702 und 0,499, die vom Begrenzer abgeflachten
  Stellen bleiben dieselben. **gemessen** am Ausgang des DSP-Codes auf Hacktribe, ein volles Pattern (02.01.2027). Weniger Begrenzung geben
  leisere Parts. **hergeleitet**

### <a id="usb-audio-metronom"></a>Metronom

- **Auslöser:** Der Sequencer ruft für jeden hörbaren Klick `0xC003FC60` auf (blau `0xC003A898`), r0 = 1 auf der Eins. Einstellung, Vorzähler und
  Aufnahme sind dort schon geprüft. **gelesen**
- **Klang:** Korgs DSP spielt einen Sägezahn von 962 Frames (20 ms) mit einem Viertel der vollen Lautstärke, 1753 Hz auf der Eins, sonst 877 Hz. Er
  kommt erst hinter dem Abgriff dazu. **gemessen** am DSP-Code auf Hacktribe und blau
- **Meldung im Ton:** Ein Paket mit 8 Byte zwischen den vollen Paketen: `CLK`, ein Byte mit 1 auf der Eins, dann 32 Bit mit Vorzeichen: so viele Frames
  hinter dem bisher gesendeten Ton liegt der Klick. Das Paket kommt 5 bis 27 ms vor seinem Frame an. Es beendet den Bulk-Transfer.
- **Weitere Meldungen:** Ton kommt immer in vollen Paketen (512 Byte, bei Full Speed 64). Jedes kürzere Paket ist eine Meldung. Die App überspringt
  Meldungen, die sie nicht kennt. Eine neue Meldung bleibt deshalb unter 64 Byte.
- **Genauigkeit:** Der gemeldete Frame liegt höchstens 41 Frames (0,9 ms) neben dem Aufruf, auch während eine Datei über MIDI geht. **im Emulator
  gemessen** auf Hacktribe, Korg rot und blau. In der Ausgabe des DSP-Codes beginnt Korgs Klick genau auf dem gemeldeten Frame. **im Emulator
  gemessen** auf Hacktribe; am Gerät offen.
- **App:** `player.rs` mischt den Klick nur beim Hören dazu, Aufnahmen bleiben ohne Klick.

### <a id="usb-audio-app"></a>In der App

Die Seite Recordings (`site/app/recordings.mjs`, `usb-sound.mjs`) steuert `src-tauri/src/sound.rs`, auf Windows, macOS, Linux und Android. Der Schalter
"Ton über USB" im Menü Einstellungen der Seite Emulator ist dasselbe wie Hören und nur bei "Echtes Gerät" bedienbar. Wird das
ausgeschaltet, hört auch das Hören auf, eine Aufnahme läuft weiter.

- **Lesen:** `nusb` öffnet nur Schnittstelle 1, MIDI bleibt beim System. 16 Transfers zu 2048 Byte liegen immer bereit, zusammen 170 ms. Das Gerät
  lässt aus, was niemand abholt, deshalb liest ein eigener Thread und reicht die Daten ohne Warten weiter.
- **Hören:** `cpal` gibt auf der Standardausgabe aus, mit 60 ms Vorlauf. Was sich darüber hinaus anstaut (Start der Ausgabe, Stillstand), verwirft die App. Die Uhren von Gerät und Rechner laufen nicht gleich: die App liest die
  Warteschlange um höchstens 0,4 % schneller oder langsamer aus und rechnet dabei auf die Rate der Ausgabe um.
- **Aufnehmen:** Ein weiterer Thread schreibt die Daten unverändert als WAV in `GELUMPE` im Musikordner. Der Kopf der Datei wird jede Sekunde
  erneuert, nach einem Absturz ist sie abspielbar. Eine WAV fasst 6,2 Stunden.
- **Aussetzer und Pausen:** Alle 250 ms fragt die App den Zustand ab. Zu spät gelesene Ringe, ausgelassene Frames und die Zeit im Zustand 2 stehen
  während der Aufnahme und danach bei der Datei.
- **Linux:** Das Gerät gehört dort `root`. Das deb-Paket bringt die udev-Regel `src-tauri/linux/70-gelumpe.rules` mit, beim AppImage zeigt die Seite
  den Befehl dafür.
- **Android:** `UsbSound.kt` findet die Electribe, holt die Erlaubnis und gibt `sound/android.rs` den geöffneten Zugang. Android fragt nach jedem
  Einstecken neu. `nusb` liest ihn vorher mit `GET_CONFIGURATION` aus, das Hacktribe und blau mit 1 beantworten. **im Emulator gemessen**. Den Ton gibt `AudioTrack` aus, mit 20 ms Puffer und nach jeder Lücke 10 ms mehr: `cpal`
  braucht dort AAudio, das Android 7 fehlt. Solange Ton läuft, halten ein Vordergrunddienst (`connectedDevice`) und ein Wakelock App und Prozessor wach,
  auch bei ausgeschaltetem Bildschirm. Wird das Kabel gezogen oder die App weggewischt, ist die Aufnahme gleich abgeschlossen. Aufnahmen liegen in den
  Dateien der App (`no_backup/recordings`), "Speichern" kopiert eine über den Dialog des Systems.
- **Android geprüft:** in einem virtuellen Android 15 mit einer nachgebauten Electribe über USB/IP, die die Deskriptoren der Firmware nutzt: 72 Sekunden
  Aufnahme ohne fehlenden Frame, davon 40 mit ausgeschaltetem Bildschirm. **gemessen**. An einem Samsung-Handy mit der roten Electribe geht das Hören.

## Im Emulator

`tools/emu/musb.py` bildet USB0 und den Rechner am anderen Ende nach, so dass der Treiber der Firmware selbst läuft:
Register des TI-Rahmens und des Mentor-Kerns, das INDEX-Fenster, CSR0 sowie `TXCSR`/`RXCSR` von EP1 mit AUTOSET,
AUTOCLEAR und UNDERRUN, die FIFOs. Der Rechner wartet nach SOFTCONN 100 ms, setzt den Bus zurück (High Speed, weil die
Firmware HSEN setzt) und meldet das Gerät an wie Linux: Gerätedeskriptor, Adresse, Konfiguration, Strings,
`SET_CONFIGURATION`. Danach gehen USB-MIDI-Ereignisse in Paketen bis 512 Byte über EP1. EP2 IN liest er nach
`usb.read_sound()`, mit doppelt gepuffertem FIFO; `usb.disconnect()` zieht das Kabel; `usb.faults` nennt, woran der Chip scheitern würde (kein Platz im FIFO-RAM, falsche Paketgröße). `Machine.usb_connect()`,
`usb_midi()` und `usb_midi_out()` stehen neben den DIN-Aufrufen; `tools/emu/usb_link.py` gibt `tools/device/usbfile.py`
seine Ports, die Testgruppe `usb_file_cases` in `sysex_cases.py` lässt `sizes`, `get` und `put` damit laufen.

Die Register zeigen den Bus so, wie er bei dem Befehl steht, der sie liest oder schreibt: ein Paket, das der Rechner eben fertig übertragen hat, steht schon in `INTSRCR`. Der Handler liest `INTMASKEDR` und löscht danach mit `INTCLRR` alle Quellen. Tauchte ein Paket erst dazwischen auf, wäre sein Interrupt weg und die Klasse hinge (siehe oben); so ist das Fenster wie am Gerät nur die paar Takte zwischen den beiden Zugriffen. **im Emulator gemessen**

Zeiten: jede Übertragung dauert ihre Drahtzeit bei 480 Mbit/s (Nutzdaten plus 20 Byte), ein abgewiesener Versuch (NAK)
kommt im nächsten Mikroframe (125 µs) wieder, eine Anfrage der Anmeldung folgt im Mikroframe nach dem Ende der vorigen.
Das ist **hergeleitet** aus der USB-2.0-Norm, nicht am Gerät gemessen.

Ein `usbfile.py put` eines ganzen SYSTEM.VSB (2 MiB) braucht so 77 s Gerätezeit, mit Zurücklesen und SHA-256, rot (Hacktribe mit BLECH) wie blau; `get` 12 s. Über DIN schreibt derselbe `put` die 2 MiB in rund 850 s Gerätezeit, dann bricht das Zurücklesen ab: ein Block von 32 KiB ist als SysEx-Antwort 37480 Bytes lang und braucht bei 31250 Baud 12 s, `usbfile.py` wartet wie am Gerät höchstens 6 s. Die Firmware schickt den Block ganz und mit richtiger CRC; solange sie sendet, wartet die CentralServiceTask (Priorität 3) auf Platz im DIN-Sendepuffer und hält die CommandTask an. Am Gerät öffnet `usbfile.py` nur den USB-Port. **im Emulator gemessen**, 18.12.

## Anzeige TRANSFER beim Schreiben

Schreibt der Rechner eine Datei auf die Karte, füllt ein Kasten das ganze Display: `TRANSFER:`, darunter der Dateiname,
ein rechteckiger Balken und die Prozent (`tools/patch/script_transfer.s`, rot, Hacktribe und blau). **im Emulator gemessen**, wo nichts anderes steht:

- **Name:** aus den Merkbits von FILE BEGIN (`SYSTEM.VSB`, `ORIGINAL.BIN`, `e2sFx.all`, `e2sSample.all`)
  oder aus PLUGIN BEGIN mit seiner Endung (`.blech`, `.VSB`, `.bmp`, `.blla`).
  Platz sind 122 Pixel, ein breiterer Name endet am Rand.
- **Prozent:** ein BEGIN trägt nur seinen Block. Die Gesamtgröße schickt der Rechner vorher mit TRANSFER (`0x77`, Antwort `0x7F`);
  INFO meldet den Befehl mit Bit 17. Die App und `usbfile.py` schicken ihn nur, wenn das Bit gesetzt ist. Ohne Gesamtgröße läuft
  ein kurzes Stück durch den Balken, ohne Prozent.
- **Ende:** 0,5 s nach dem letzten Byte, sofort bei TRANSFER 0 (Abbruch), sonst nach 6 s ohne ein Byte vom Rechner, ohne
  Gesamtgröße nach 2 s.
- **Danach:** der Bildschirm von vorher kommt ganz zurück, mit Kopfzeile und Symbolen.
- **Bedienung:** solange der Kasten steht, nimmt das Gerät keine neuen Tasten, Pads, Regler und Berührungen an. Eine vorher
  gehaltene Taste wird noch losgelassen, POWER schaltet aus.
- **Sequencer:** mit dem Kasten stoppt ein laufendes Pattern, eine Aufnahme oder RESAMPLING, wie mit STOP; die RESAMPLING-Aufnahme
  bis dahin bleibt. Dafür läuft Korgs eigener Stopp mit Sperre, den auch DATA UTILITY nimmt (`0xC0082FE8`, blau `0xC00733A0`, die
  Sperre ist das Byte `+0x30E` am Transportobjekt). BEGIN und FILE COPY antworten beziehungsweise schreiben erst, wenn die Sperre
  gesetzt ist, höchstens 250 ms später. PLAY und ein MIDI-Start von außen (rot und Hacktribe gemessen) wirken nicht, solange der
  Kasten steht. Danach bleibt der Sequencer gestoppt, auch wenn die MIDI-Clock weiterläuft; PLAY und der nächste MIDI-Start gehen
  wieder. Klänge klingen aus wie nach STOP, Noten über MIDI spielen weiter.
- **Task:** der CommandTask merkt sich nur Datei und Bytes, gezeichnet wird im UiTask am Ende des Rahmens, und nur Bytes, die sich
  ändern.
- **EXIT beim Einschalten:** kein Kasten, Schreiben geht wie immer; ein laufendes Pattern stoppt dann nicht.
- **Zeit:** `usbfile.py` schreibt mit Blöcken zu 2 KiB; 32 KiB über USB brauchen so gestoppt 561 bis 564 ms statt 552 bis 555 ms ohne
  den Kasten, also höchstens 2 % mehr. Lief vorher ein Pattern, sind es 566 bis 573 ms (384 KiB, rot, Hacktribe und blau).

![Der Kasten TRANSFER: Anfang, Hälfte, Ende, ohne Gesamtgröße, langer Name, über dem Menü](../images/transfer-box.png)

Quelle: Messung 2026-12-23 (`tools/emu/transfer_cases.py`, mit `--speed` für die Zeit)

## Anzeige READING beim Lesen

Liest der Rechner eine ganze Datei von der Karte, zeigt derselbe Kasten `READING:` (mit deutscher Gerätesprache `LESEN:`), den Namen,
den Balken und die Prozent. **im Emulator gemessen**, rot, Hacktribe und blau:

- **Ankündigung:** der Kasten kommt nur, wenn der Rechner das Lesen ankündigt: TRANSFER (`0x77`) mit der Dateigröße und gesetztem
  Bit 31. INFO meldet das mit Bit 21, ohne dieses Bit schickt der Rechner nichts. Die Ankündigung allein zeigt nichts, der Kasten
  kommt mit dem ersten gelesenen Block. TRANSFER 0 beendet Lesen und Schreiben gleich.
- **Wer kündigt an:** die App und `usbfile.py` bei ganzen Dateien, die größer als ein Block (32 KiB) sind: SYSTEM.VSB, `e2sFx.all`,
  die ganze Sample-Datei und jede Datei der Seite SD-Karte, auch das Zurücklesen nach dem Schreiben. Größenabfragen, Ordnerlisten,
  INFO und einzelne Blöcke zeigen keinen Kasten.
- **Name:** bei FILE READ und FILE READ STREAM aus den Merkbits, bei CARD der letzte Teil des Pfads, höchstens 23 Zeichen. Liest der
  Rechner eine hochgeladene Datei zur Prüfung zurück, bleibt ihr Name stehen, nicht `upload.tmp`.
- **Prozent:** das Ende des gelesenen Blocks in der Datei. Ein Block, der noch einmal gelesen wird, zählt nur einmal.
- **Ende:** 0,5 s nach dem letzten Byte, sofort bei TRANSFER 0 (Abbruch), sonst nach 6 s ohne ein Byte, über DIN nach 20 s, weil ein
  Block dort bis zu 12 s dauert (hergeleitet aus 31250 Baud).
- **Bedienung:** ein laufendes Pattern spielt weiter, PLAY und STOP gehen. Alle anderen Tasten, Pads, Regler und Berührungen sind
  gesperrt, POWER schaltet aus. Beginnt dabei ein Schreiben, stoppt das Pattern wie oben.
- **Pattern beim Lesen:** es bleibt im Takt, mit und ohne Kasten. Der Sequencer rechnet höchstens 7 ms am Stück nicht, keine Note
  fällt aus, und die MIDI-Clock am DIN-Ausgang läuft mit 48 Schlägen je Sekunde weiter (120 BPM). Die Einzelheiten stehen unter
  [Pattern beim Lesen](#pattern-beim-lesen).
- **Zeit:** 32 KiB über USB brauchen gestoppt 174 statt 172 ms auf Hacktribe und 186 statt 185 ms auf der blauen. Mit laufendem
  Pattern sind es mit Kasten 198 ms auf Hacktribe, 197 ms auf Korg rot und 202 ms auf der blauen, ohne Kasten 196, 195 und 197 ms.

![Der Kasten READING: ein Viertel, daneben TRANSFER zum Vergleich, langer Name, Ende](../images/transfer-box-read.png)

Quelle: Messung 2026-12-25 (`tools/emu/transfer_cases.py`, mit `--read-speed` für die Zeit und die Abstände des Sequencers)

### <a id="pattern-beim-lesen"></a>Pattern beim Lesen

Eine Antwort mit 32 KiB einer Datei ist auf der Leitung etwa 37 KiB lang und braucht über USB rund 105 ms. Der USB-Ausgangspuffer fasst
2 KiB. Drei Stellen in Korgs Code halten in dieser Zeit das Pattern auf (**im Code gelesen** und **im Emulator gemessen**):

| Stelle | Folge ohne den Eingriff |
|---|---|
| `0xC0024BF4` behält die Sperre des USB-Puffers, bis die ganze Antwort darin ist. Jede Note geht auch über USB hinaus | der SeqTask wartet auf die Sperre, und sein Takt (`0xC005E914`) holt je Aufruf höchstens 96 Einheiten nach |
| Der Sender einer SysEx schaltet die MIDI-Clock aus, bis er fertig ist (`0xC0027D54`) | auch am DIN-Ausgang kommen nur 22 von 48 Schlägen je Sekunde |
| Der Notenstart (`0xC005B434`) fragt, wie voll der vollere der beiden Ausgangspuffer ist (`0xC0027E3C`) | über 80 % wird die Note verworfen, auch im Gerät |

`tools/patch/script_usb_reply.s` ändert das nur, solange eine Antwort über USB läuft:

- Noten und andere kurze MIDI-Nachrichten für USB warten in einer Schlange (64 Plätze) und gehen in ihrer Reihenfolge direkt nach der
  Antwort hinaus. In die Antwort selbst dürfen sie nicht, das würde die SysEx zerreißen.
- Die MIDI-Clock am DIN-Ausgang läuft weiter. Über USB fehlt sie während einer Antwort.
- Beim Notenstart zählt nur der DIN-Puffer. Die Antwort gilt erst als beendet, wenn der USB-Puffer halb leer ist, spätestens nach 50 ms.

Gemessen mit einer Note auf jedem Step, 120 BPM, 256 KiB in Blöcken von 32 KiB, ohne Kasten:

| | Hacktribe ohne / mit | Korg rot ohne / mit | blau ohne / mit |
|---|---|---|---|
| ms je Block | 198,2 / 196,4 | 197,6 / 195,3 | 198,1 / 197,4 |
| längste Pause des Sequencers | 99,0 / 7,0 ms | 105,3 / 6,8 ms | 104,7 / 6,8 ms |
| längster Abstand zweier Noten (Soll 125 ms) | 253,6 / 129,7 ms | 253,0 / 130,2 ms | 376,0 / 128,6 ms |
| MIDI-Clocks je Sekunde am DIN-Ausgang (Soll 48) | 22,1 / 48,4 | 22,8 / 48,0 | 22,7 / 48,1 |

Grenzen:

- Die Pausen bis 7 ms kommen aus Korgs USB-Treiber, der den Puffer am Stück verpackt. Der Sequencer holt sie ganz nach.
- Ist die Schlange voll, wartet der Sequencer bis zum Ende der Antwort. Dafür braucht es mehr als 64 Nachrichten in rund 0,1 s.
- Beim Lesen über DIN wartet der Sequencer auf die Antwort.

Quelle: Messung 2026-12-25 (`tools/emu/transfer_cases.py`, Fälle `read_in_time` und `read_full_queue`, Zeiten mit `--read-speed`)

## <a id="ganze-karte"></a>Die ganze Karte: CARD

Die Seite `Gerät -> SD-Karte` der App zeigt alle Ordner und Dateien der Karte und kann sie herunterladen, hochladen,
bearbeiten, umbenennen, löschen und anlegen. Dafür gibt es einen SysEx-Befehl, CARD (`0x78`, Antwort `0x7C`,
`tools/patch/card_files.py`, rot, Hacktribe und blau); INFO meldet ihn mit Bit 19. Eine Anfrage ist immer 512 Byte lang: vier
Worte (Vorgang, a, b, c) und ein Pfad ab der Wurzel der Karte in Codepage 932.

| Vorgang | Was er tut |
|---|---|
| LIST (0) | Einträge eines Ordners ab Nummer a, bis 8 KiB je Antwort: Größe, Datum, Attribut, Name |
| READ (1) | bis zu acht Blöcke einer Datei je Anfrage, jeder mit CRC und der Dateigröße |
| SPACE (2) | freie und alle Cluster; -1, wenn die Karte die Zahl nicht führt |
| BEGIN (3) | ein Block für die Hilfsdatei `KORG/blechtribe/upload.tmp`, danach WRITE DATA wie bei FILE BEGIN |
| COMMIT (4) | die Hilfsdatei wird die Datei am Pfad; eine vorhandene nur mit c = 1 |
| RENAME (5) | neuer Name im selben Ordner |
| DELETE (6) | eine Datei oder ein leerer Ordner |
| MKDIR (7) | ein Ordner |

- **Keine halbe Datei:** kein Vorgang schreibt unter dem Namen, den eine Datei hat. Das Gerät liest jeden Block zurück; COMMIT
  prüft die Größe. Bricht die Übertragung ab, bleibt die alte Datei, wie sie war. Eine `.VSB` oder `.BIN` liest die App vor COMMIT
  ganz zurück und vergleicht sie, und `SYSTEM.VSB` nimmt sie nur mit der Größe einer Firmware.
- **Gesperrt:** `KORG/blechtribe/Sample/e2sSample.all` und die Ordner auf dem Weg dorthin (Status 2), weil der Sample-Swap die Datei
  offen hält. Verglichen wird der Eintrag auf der Karte, auch ein kurzer Name (`E2SSAM~1.ALL`) kommt nicht vorbei. Samples ändert die
  Seite `Sample Manager -> Katalog`.
- **Aufnahme:** solange eine Aufnahme auf die Karte läuft, antworten alle ändernden Vorgänge mit Status 7.
- **Stromausfall:** COMMIT nimmt zuerst den Eintrag der Hilfsdatei weg und schreibt dann den am Ziel, so zeigen nie zwei Einträge auf
  dieselben Cluster. Fällt der Strom dazwischen aus, fehlt die neue Datei, die alte ist ganz. RENAME legt den neuen Eintrag zuerst an.
  **hergeleitet** aus der Reihenfolge der Schreibzugriffe.
- **Gleichzeitig am Gerät:** FatFs der Firmware kennt keine Sperre zwischen Tasks. Auf rot und Hacktribe hält CARD die Sperren von
  Sample-Swap und Menü ein, auf der blauen gibt es keine. Während einer Übertragung am Gerät nichts laden oder speichern.
- **Namen:** die Codepage hat keine Umlaute; die App schlägt eine Schreibweise ohne sie vor.

Quelle: Emulator 2026-12-24 (`tools/emu/card_file_cases.py`), am Gerät offen
([Schritte](../geraetetests/offene-geraetetests.md#9-sd-karte-in-der-app)).

## Treiber am Rechner

| System und Treiber | Was der Rechner sieht | SysEx-Antworten | Stand |
|---|---|---|---|
| Linux, `snd-usb-audio` | ein Port "electribe2 sampler _ PAD/KNOB" | kommen an | gemessen am Gerät (24.10.) |
| Windows, Korgs USB-MIDI-Treiber | ein Eingang "… PAD/KNOB" (Clock kommt an), ein Ausgang "… SOUND" | kommen nicht an, die App findet die Electribe nicht | gemessen (Windows 10, Treiber 1.15.63, 28.10.) |
| Windows, Klassentreiber von Windows | ein Ein- und ein Ausgang mit dem Gerätenamen | kommen an, die App verbindet | gemessen (Windows 10, 28.10.) |
| macOS, mit und ohne Korgs Treiber | zwei Eingänge | kommen an, der Treiber blockiert sie nicht | Rückmeldung (14.11.) |

Abhilfe unter Windows: Korgs Treiber im Geräte-Manager samt Treibersoftware entfernen und neu starten. Bietet das KORG
Driver Setup Utility danach die Neuinstallation an, schließen. Die App sagt das (`settings.midi.korgDriver`), die Seite
Blechy auch ([Rettung](../rettung.md)). Korgs Windows-Treiber bindet nach VID/PID; wie er auf eine zweite Schnittstelle
reagiert, ist offen.

## Schneller über die vorhandene Schnittstelle

Die Befehlsaufgabe schreibt eine Antwort Byte für Byte in einen Ausgangsring von 1 bis 2 KiB und wartet, bis er Platz hat; sie rechnet währenddessen nichts anderes. Von 135,6 ms je 32-KiB-Block am Gerät sind Packen, CRC und FatFs gut 3 %, der Rest liegt im Senden über USB und im Rechner. Was am Protokoll bleibt, sind FILE READ STREAM (bis zu acht Blöcke je Anfrage), das BEGIN des nächsten Blocks unmittelbar hinter dem DATA (nur FILE BEGIN: ein PLUGIN BEGIN, das so wartet, verliert seinen Namen, weil die Firmware ihn über die Felder legt, die das DATA davor beschreibt, und antwortet "außerhalb des Bereichs"; Plugins, Boot-Menü- und Media-Dateien gehen deshalb Block für Block), und das schnellere Packen und Prüfen; alles andere braucht die zweite Schnittstelle von oben. Zahlen und Fälle: [USB schneller](../messungen/2026-11-30-usb-schneller.md). Quelle: Messung (Emulator) und die Messung am Gerät vom 26.10.

- Device-Qualifier und BOS am Gerät (brauchen Root für `lsusb -v`).
- Ob der Handler EP2 bis EP4 schon im Interrupt abfragt oder nur EP1.
- Größe des FIFO-RAM und ob Doppelpuffer genutzt wird.
- Verhalten von Korgs Windows-Treiber bei einer zweiten Schnittstelle.

Quelle: Messung 2026-10-24/usb
