# Resampling auf der blauen

Korgs blaue Electribe 2 (Synth 2.02) hat kein RESAMPLING: ihr DSP kennt die Befehle `0x3A`/`0x3B` der roten nicht. BLECH
bekommt dafür eine eigene Aufnahme in den Sample-Speicher des DSP, bedient wie auf der roten. Hier stehen die Zahlen, auf
denen der Weg beruht. Englisch: [blau-resampling.en.md](blau-resampling.en.md).

## Bedienung

Gebaut für 1.5, im Emulator geprüft, noch nicht an einer blauen Electribe:

1. SHIFT + REC öffnet RESAMPLING im BLECH-Menü, die Zeile zeigt "PRESS PLAY". REC und PLAY blinken wie im Sampling-Fenster der roten. Die Tasten EDIT blättern auf die zweite Seite "Memory": belegter und ganzer Platz der `[User]`-Samples in MB, etwa `0.4/9.4 [MB]` (die Einheit der roten), vom Anfang des ersten `[User]`-Samples bis dahin, wo eine Aufnahme anhält.
2. PLAY startet das Pattern und die Aufnahme, die Anzeige zeigt "Now Sampling!", darunter die Länge und der Platz bei
   Beginn der Aufnahme, etwa `2.3s/10.8s`. Die zweite Zahl zählt nicht herunter. PLAY und REC leuchten, wie auf der roten.
3. STOP beendet Aufnahme und Pattern, REC nur die Aufnahme. Nach 10,88 s oder wenn der Speicher voll ist, hält die Aufnahme dort selbst an.
4. Das Drehrad wählt den Platz von 501 bis 999 wie auf der roten, die Zeile zeigt ihn und den Namen dort, etwa `501:RES0501`, oder
   `502:(new)` für einen freien. Vorgeschlagen ist der erste freie, ein belegter wird ersetzt.
5. WRITE speichert die Aufnahme als `RESnnnn` in `Sample/e2sSample.all`, sie ist nach dem Neustart wieder da. EXIT
   verwirft sie und gibt den Speicher frei. Danach öffnet MENU wieder das Menü, das vor SHIFT + REC offen war, nicht RESAMPLING.

Aufgenommen wird der Master-Ausgang mono, ohne Metronom. Ohne die Patches `user-samples` und `blue-resampling-dsp` macht
SHIFT + REC, was Korgs Firmware macht.

## Vorbild: Resampling der roten

Gemessen im Emulator (Hacktribe 2.02 mit BLECH), Quelle: Messung (Emulator):

- SHIFT+REC öffnet das Sampling-Fenster. Seiten: "Sampling Mode" (Mono/Stereo), "Sampling Source" (Audio In/Resampling),
  "Memory" (freier Speicher). Das Drehrad ändert den Wert.
- Mit Quelle Resampling startet PLAY Pattern und Aufnahme zugleich, die Anzeige zeigt "Now Sampling!".
- LEDs (Korgs `0xC008939C`, Zustand der Transportsteuerung): im offenen Fenster (Zustand 10) blinken REC und PLAY im
  Wechsel, etwa 120 ms an und 120 ms aus; beim Sampling (Zustand 11) leuchten beide. Die blaue hat diese Zustände nicht
  (ihre `0xC0079064` kennt 0 bis 9) und setzt beim Aufnehmen ihren Zustand 5 (PLAY an, REC blinkt); RESAMPLING schaltet REC dann ganz an.
- Das Fenster ist kein Menü, zu dem MENU zurückkehrt.
- REC vor dem Start schließt das Fenster. STOP beendet die Aufnahme und zeigt "New Sample" mit dem nächsten freien Platz.
- WRITE speichert, EXIT verwirft ("Working...") und gibt den Speicher wieder frei.
- Der DSP schreibt jedes Sample selbst linear an ein Ziel bis zu einem Ende, das die CPU setzt (gelesen, Befehl `0x3B`).

## Weg: der DSP schreibt selbst

Zwei Wege wurden gemessen, Quelle: Messung (Emulator mit Gerätekosten, Blackfin-Worker):

| Weg | DSP je Sample | ARM |
|---|---:|---:|
| Abgriff wie gebaut (Mono-Summe ins Erfassungswort) | 18 Zyklen | 0 |
| Abgriff plus 32-Bit-Ring (was `0x37` je Sample tut) | 23 Zyklen | Ring lesen und zurückschreiben: 5,1 + 1,1 ms je 100 ms, rund 6 % |
| Abgriff plus lineares 16-Bit-Schreiben bis zum Ende | 28 Zyklen | nur Position abfragen |

Budget sind 10 752 Zyklen je Sample (516 MHz, 48 kHz, hergeleitet). Lineares Schreiben kostet also 0,26 % davon. Der
Simulator rechnet nur den Kern; der Schreibzugriff ins SDRAM kommt am Gerät dazu (ein Wort je Sample über den
Schreibpuffer, nicht gemessen). Der Weg über den Ring braucht zusätzlich einen Leser, der alle 100 ms drankommt; auf der
roten riss genau diese Frist am Gerät. Darum schreibt der DSP selbst. Damit der DSP Werte sieht, die die CPU über den
Host-Port schreibt, macht der Abgriff die Zeile vorher ungültig (`FLUSHINV`), weil `0x01F00000` im DSP cachebar ist.

Werkzeug: `PYTHONPATH=tools/emu tools/emu/.venv/bin/python -m tools.dsp.tap_cycles`.

## Abgriff und Steuerzeile

Gelesen in `tools/patch/blue_resampling_dsp.py`, `blue_resampling_dsp.s` und `tools/patch/user_samples.py`:

- Zwei Umleitungen in der Audioschleife, je 10 Byte (`P1.H`, `P1.L`, `JUMP (P1)`): `0xFFA0185A` nach dem Eingang (der eigene
  Code führt `R1 = (A0 += A1)` und das Laden über `[P0++]` selbst aus) und `0xFFA018BA` nach der Ausgangsverstärkung (danach
  `R4 = 1; R5 = R0 | R4`). Der Code liegt ab `0x01F12000`, als eigener DSP-Bootblock hinter dem letzten des Stroms.
- Die Steuerzeile ist eine Cache-Zeile bei `0x01F12100`: `+8` der Monowert, `+16` die Marke `BRES` (der DSP-Code ist
  geladen), `+20` die Position, `+24` das Ende. Der DSP schreibt, solange die Position unter dem Ende liegt; Ende 0 hält
  die Aufnahme sofort an.
- Laut CPLB-Tabelle des DSP ist die Steuerzeile write-through gecacht, darum `FLUSHINV` vor dem Lesen. Die Aufnahme
  selbst liegt unter `0x01E00000`, dort cacht der DSP keine Daten: Stimmen und ARM sehen jeden Wert sofort.
- Eine Aufnahme endet spätestens bei `0x1CFFF80`, dem Fensterende minus `0x80`: so passen ihre Nullen und der 32-Byte-Anfang
  des nächsten Samples noch ins Fenster.

## Platz für eigene Samples

Eigene Samples, Importe und Aufnahmen teilen sich `0x01382000` bis `0x01D00000` im Speicher des DSP (`user_samples.py`
`USER_PCM`, `PCM_END`): 9 953 280 Byte, zusammen 103,7 s mono mit 48 kHz und 16 Bit. Höchstens 64 Samples.

| Bereich im DSP der blauen | Inhalt | Beleg |
|---|---|---|
| `0x365AE0` bis `0x1301DA0` | Korgs Werksbank | gemessen: Flash einer blauen, im Emulator gestartet |
| `0x1301DA0` bis `0x1365AE0` | Rest von Korgs 16-MiB-Fenster, 408 896 Byte oder 4,26 s | gemessen, ebenso |
| `0x1365AE0` bis `0x1381354` | Effektpuffer und Effekt-Code | gelesen: [DSP-SDRAM](../messungen/2026-11-20-dsp-sdram-freiraum.md) |
| `0x1382000` bis `0x1D00000` | eigene Samples | gemessen (Emulator): alle 74 Insert- und 45 Master-Effekte mit bis zu 24 Stimmen greifen nie darauf zu, ein Testmuster bleibt unverändert |
| ab `0x1D00000` | die zwei Heaps des DSP, dann sein Programm | gelesen, ebenda |

Die Werksbank füllt Korgs Fenster bis auf 4,26 s. Darum liegen die eigenen Samples in einem eigenen Bereich. Der DSP cacht dort keine
Daten, wie in Korgs Fenster auch (gelesen, CPLB-Tabelle), und eine Stimme nimmt jede Startadresse. `data/dsp-ram.mjs` hält den
Bereich für den Patch `user-samples` fest.

Beim Einschalten lädt die Electribe alle eigenen Samples von der Karte. Der Emulator schafft dabei rund 550 KiB je Sekunde
(gemessen), ein ganz voller Speicher braucht also rund 18 s (hergeleitet).

## Vorhören mit den Pads

Nach STOP wartet die Aufnahme auf WRITE oder EXIT. Solange der Sequencer steht, spielen in dieser Zeit alle 16 Parts die
Aufnahme: jedes Pad klingt mit ihr, durch die übrigen Einstellungen seines Parts. Vorher spielten die Pads in der Ansicht
den Oszillator ihres Parts, Quelle: Messung (Emulator).

So geht es (gelesen in Korgs Synth 2.02): Eine Note nimmt den Oszillator aus dem Part-Objekt der Klangerzeugung (`+0x34`,
Notenstart `0xC00858D4`), nicht aus dem Pattern. BLECH setzt dort die Nummer der Aufnahme so, wie Korgs Setter `0xC0086EF8`
den Oszillator des Patterns setzt (dazu der Oszillator-Block an den DSP über `0xC00828C4` und die One-Shot-Marke über
`0xC0086F20`). Das Pattern bleibt unverändert. WRITE, EXIT, das Verlassen der Ansicht und PLAY geben jedem Part seinen
Oszillator über `0xC0086EF8` zurück, der ihn aus dem Pattern liest; PLAY geht erst danach an die Firmware.

Eine PCM-Stimme der blauen klingt nur mit einer Schleife, die länger ist als ihr Schritt: Korgs DSP hält den Schritt unter der
Länge der Schleife (`0xFFA071E8`), eine Schleife von 0 Bytes gibt den Schritt -1 und beendet die Stimme sofort, stumm. Eine
One-Shot-Stimme (SMPR-Flag Bit 16) endet bei der ersten Runde der Schleife. Darum schleift ein One-Shot in [User] (Import ohne
Schleife, ONE SHOT ON, jede Aufnahme) im SMPR-Satz die letzten min_loop Bytes vor seinem Ende und spielt so einmal bis zum
Ende; die Datei behält Schleife = Ende. Mit Schleife = Ende blieben diese Samples stumm, Quelle: Messung (Emulator mit Korgs
DSP-Code im QEMU-Worker; der Fall `blueresampling:pad_sounds` hört die Aufnahme). Die synthetische Werksbank des Emulators
schreibt jede Welle mit Schleife = Ende, ihre Werkswellen bleiben dort stumm.

Wie lang die Schleife ist, kommt von der roten: Korgs Sampler 2.02 hält jede Schleife mindestens so lang wie eine Tabelle
je Taste (`0xC00E9234`, 6 Byte je Taste, das erste Halbwort; gewählt in `0xC0099738` nach dem Tonhöhenwort durch 256).
Der Wert ist der Schritt einer Stimme bei Taste 128 in ganzen Frames, `2 * aufrunden(2^((128 - Taste) / 12))` Bytes, bei
Taste 60 (48 kHz ohne TUNE) 102 Bytes. Quelle: gelesen (Firmware der roten, alle 128 Werte stimmen mit der Formel überein).
Die blaue hat diese Tabelle nicht, der Patch trägt sie selbst (`user_samples.py:min_loop`) und nimmt die Taste aus dem
Tonhöhenwort mit TUNE; TUNE schreibt den SMPR-Satz darum neu. Schritt und Schleifenlänge stehen im DSP in derselben Einheit
(Bytes mal 4096), der DSP kappt den Schritt bei der Länge minus 1. Mit 64 Bytes blieb die Tonhöhe ab Taste 120 bei 64
Bytes je Frame stehen, mit Korgs Wert stimmt sie bis Taste 127 (95,89 Bytes je Frame), mono und stereo, Quelle: Messung
(Emulator mit Korgs DSP-Code, Fälle `blueresampling:high_key_mono` und `high_key_stereo`).

## Wie lang ein Sample sein kann

Eine Stimme spielt höchstens `0xFF000` Bytes eines Samples (`user_samples.py` `VOICE_MAX`), 10,88 s bei 48 kHz mono. Ihre Stelle im
Sample ist eine 32-Bit-Zahl in 1/8192 Frames. Korgs DSP-Code liest sie mit Vorzeichen, damit endet eine Stimme nach 0x80000 Bytes
(5,46 s). Der Patch `blue-long-samples` liest sie an fünf Stellen ohne Vorzeichen, das reicht bis 0x100000 Bytes. Die 4096 Bytes
Abstand fängt der größte Schritt einer Stimme auf (3251 Bytes, hergeleitet).

Die Grenze zählt Werte, nicht Zeit: Ein Sample mit 24 kHz darf doppelt so lang sein (21,7 s) und belegt je Sekunde halb so viel
Platz. Korgs Werksklänge bleiben weit darunter. Der längste hat 265 932 Bytes, Quelle: Messung (Flash einer blauen, `SMPR`-Tabelle nach
dem Start, 522 Einträge). Länger klingen sie durch ihre Schleife oder eine tiefe Note.

- Die Stelle behält ihre 13 Bit hinter dem Komma, die Tonhöhe ist so genau wie in Korgs Code (gelesen).
- Die Befehle stehen in gleicher Länge an Korgs Platz, zusätzliche DSP-Zeit braucht es nicht (gelesen).
- Die vier Stellen im Abspielcode geben denselben Ton wie Korgs Code, Bit für Bit. Die fünfte begrenzt den Schritt einer Stimme auf
  die Länge ihrer Schleife; sie gibt für Schleifen unter 0x80000 Bytes denselben Wert wie Korgs Code (gemessen an 306 Wertepaaren, Emulator).

Ein Sample von fast 10,88 s klingt am Anfang, über 5,46 s hinweg und am Ende wie gespeichert, als One-Shot und mit Schleife, Quelle:
Messung (Emulator mit Korgs DSP-Code, Fälle `blueresampling:long_*`). Ein 8-s-Sample spielt am Stück bis zum Ende, in Originaltonhöhe, eine
Oktave tiefer, eine Quinte höher und eine Oktave höher (gemessen, Emulator). Ohne den Patch endet es in allen vier Tonhöhen nach 5,46 s des
Samples. Eine Aufnahme endet bei 10,88 s
(`blueresampling:take_ends_at_voice_max`), IMPORT SAMPLE lehnt längere WAVs mit "memory full" ab. Ein längeres Sample in
`e2sSample.all` spielt seine ersten 10,88 s (`usersamples:full_room_long_sample`).
