# Wellenform: SAMPLE EDIT, SAMPLE START, OSC EDIT und DECAY/RELEASE zeigen den Klang

Stand 2026-12-24. Aus der Firmware gelesen und im Emulator gemessen, nicht am Gerät. Gilt für die roten Builds
([Hacktribe](../glossary.md#hacktribe) und Korg 2.02) und die blaue, dort nur OSC EDIT und DECAY/RELEASE an einem Oszillator. Patch:
`tools/patch/sample_wave.py` mit `sample_wave.s`, `wave_frame.s`, `wave_decay.s`, `wave_osc.s`, `wave_draw.s` und für die blaue `wave_synth.s`,
in beiden BLECH-Sätzen als `sample-wave`. Fälle: `tools/emu/sample_wave_cases.py`.

## Was zu sehen ist

- **SAMPLE EDIT**, Seiten START POINT, END POINT und LOOP START POINT: eine Wellenform von START bis END mit je einem
  Sechzehntel Rand. Stehen beide Punkte an den Enden, ist es das ganze Sample; rücken sie zusammen, zoomt das Bild hinein.
  Der Zoom geht in Stufen: solange START und END im Bild liegen und mindestens drei Viertel davon füllen, steht die Welle still
  und nur die Linie wandert. Der kleinste Ausschnitt hat 112 Frames, einen je Spalte.
  Der Punkt, der gerade gestellt wird, ist eine durchgezogene Linie, die anderen sind gestrichelt. Was vor START oder hinter
  END liegt, ist nur in jedem zweiten Pixel gezeichnet.
- **Hauptbildschirm**, OSC EDIT an einem Part mit Sample: im Fenster SAMPLE START derselbe Ausschnitt, die Linie steht, wo
  die Note einsetzt. Rechts der Mitte spielt das Sample rückwärts, dort ist das ganze Bild samt Linie gespiegelt. Das Bild
  bleibt so lange wie das Fenster der Firmware. Ausgefüllt ist, was zu hören ist; gepunktet, was OSC EDIT überspringt.
  Mit AMP EG an wird die Welle ab der Linie leiser wie bei DECAY/RELEASE.
- **Hauptbildschirm**, OSC EDIT an einem Part mit Welle (rot und blau): zwei Schwingungen der Welle, wie OSC EDIT sie formt. Bei Audio In
  bleibt das Fenster der Firmware. Formeln: [Wellen der Oszillatoren](../hintergrund/oszillator-wellen.md).
- **Hauptbildschirm**, DECAY/RELEASE:

  | Part | AMP EG | Bild |
  |---|---|---|
  | Sample mit ONE SHOT | aus ("Gate Time:") | die Welle bis zur Linie; die Linie steht, wo das Gate endet. Endet es hinter dem Sample und bei 127: das ganze Sample ohne Linie |
  | Sample | an | die Welle, so leise, wie sie an jeder Stelle klingt; gepunktet dahinter die Welle in voller Lautstärke |
  | Sample mit Loop | aus | die ganze Welle ohne Linie, DECAY ändert die Lautstärke nicht |
  | Oszillator (rot und blau) oder Loop unter 0,1 s | an | ein Block, der ausklingt; jede Spalte steht für einen Wert von DECAY |
  | Oszillator | aus | das Fenster der Firmware |

  Der Ausschnitt hat drei Stufen: die Hälfte von START bis END, wenn der Ton in einem Viertel davon vorbei ist, 11 Sechzehntel, wenn er
  in der Hälfte vorbei ist, sonst alles. Dazwischen steht die Welle still.
  Bei einem Sample, das rückwärts spielt, ist das ganze Bild gespiegelt: links beginnt der Ton. ATTACK, OSC PITCH, die Stimmung des
  Samples und OSC EDIT sind eingerechnet, für die Tonhöhe der Pads ohne Tonleiter (Note 60).
- Auf dem Hauptbildschirm liegt die Welle über dem Titel der Firmware. Er steht klein rechts neben dem Wert: SAMPLE START, GATE TIME,
  DECAY RELEASE oder OSC EDIT.
- Korgs Seite oder Fenster bleibt ohne Wellenform, wenn der Part einen Oszillator spielt, das Sample nicht im
  [DSP](../glossary.md#dsp) liegt oder der Part DRAW WAVE (Platz 499) spielt, wo OSC EDIT die Helligkeit ist. Auf dem Hauptbildschirm gilt das auch für ein
  Sample mit Slices: welche Slice klingt, hängt vom Step ab.

## Was die Firmware dafür hergibt

| Was | Stelle | Quelle |
|---|---|---|
| Offene Seite von SAMPLE EDIT | `0xC0691278`: 2 START POINT, 3 END POINT, 4 LOOP START POINT, plus 15 beim Stellen einzelner Ziffern | gemessen |
| Bildschirm und Fenster | Zeiger `0xC03404C0`: `+0x24` das Fenster, `+0x2C` der Bildschirm (1 Hauptbildschirm, 38 SAMPLE EDIT) | gemessen |
| Punkte | Tabelle `0xC0362EE8`, 16 Byte je Sample: START als Adresse im DSP, `+4` Loop und `+8` Ende ab START, in Byte; `+15` Bit 1 REVERSE | gelesen, gemessen |
| Größe und Lage | Tabelle `0xC036AD88`, `0x45C` je Sample: `+0` Lage im DSP, `+4` Byte, `+9` Stereo, `+11` liegt im DSP | gelesen, gemessen |
| ORIG der Seite | Bildschirmobjekt `+0x2C` (Schildchen, gezeichnet von `0xC008BA2C`), dort Byte `+0x48`: nicht 0, solange Korgs Seite ORIG zeigt. Verglichen wird mit der Tabelle der gespeicherten Werte `0xC034C7CC` (16 Byte je Platz: START, END, LOOP START, Stimmung, Pegel; Vergleich `0xC004C49C`, gefüllt von `0xC004CC50`). Die Sicherung `0xC0345A2C` taugt dafür nicht: sie bleibt beim Sample, mit dem SAMPLE EDIT aufging, auch wenn der Drehregler dort ein anderes wählt | gemessen |
| PCM lesen | `0xC004EDDC` (Puffer, Byte-Adresse, Zahl der 16-Bit-Worte), nimmt die Sperre des DSP-Anschlusses | gelesen |
| OSC EDIT bei einem Sample | 0 bis 63: vorwärts ab START + Länge × Wert / 64; 64 bis 127: rückwärts ab START + Länge × (Wert - 63) / 64 (`0xC0095418`) | gelesen, gemessen |
| Offenes Wertefenster | `KNOB_VALUE` 1 OSC EDIT, 8 DECAY/RELEASE | gemessen |
| ONE SHOT und Slices | der Part übernimmt ONE SHOT (`0xC0362EE8` `+14`) beim Wechsel des Samples; Zahl der Slices `0xC036AD88` `+0x458`, benutzt nur bei Mono-Samples (`0xC0099E08`) | gelesen, gemessen |
| Dauer und Verlauf von DECAY | Raten und Kurven der Firmware, der Pegel ist das Quadrat der Kurve ([Hüllkurve](../hintergrund/huellkurve.md)) | gelesen, gemessen |
| Hakenstelle der blauen | `0xC0073D0C`, Adressen in `data/synth-map/sample-wave.json` | gelesen, gemessen |

## Patch

Code ab `0xC01D9000`, Zustand mit Spitzenwerten, Bild und Lesepuffer ab `0xC01E4000` (`0x4000` Byte, auf der blauen `0x680`). Der Haken sitzt am Ende
der Bildfunktion (`0xC0083708`, 25 Bilder je Sekunde), nach dem Zeichnen der Firmware und vor dem Senden ans Display.

- Das Bild hat 112 Spalten, je Spalte den kleinsten und den größten Sample-Wert; jede Spalte reicht bis an die Werte der Spalte
  davor, damit eine steile Welle keine Lücken hat. Geht ein Bild auf, liest der Patch das ganze
  Sample einmal aus dem DSP und behält je Zelle den kleinsten und größten Wert, höchstens 2048 Zellen für das Sample. Gelesen
  wird in Blöcken bis 2048 Byte, höchstens 8 je Bild, erst grob über das ganze Sample verteilt, dann immer dichter. Von einem
  Sample über 4 MiB liest er je Zelle einen Block.
- Gelesen wird schon auf den Seiten SELECT SAMPLE, RENAME und CATEGORY, vor START POINT. Bei einem anderen Sample liest der Patch im
  ersten Bild 64 Frames je Spalte (112 kurze Lesungen, im Emulator 6 ms bei Mono und 10 ms bei Stereo) und zeichnet sie nach oben
  und unten gleich hoch, bis die Zellen gelesen sind.
- Jeder Ausschnitt entsteht aus diesen Zellen. Beim Drehen liest der Patch nichts aus dem DSP, das Bild stimmt sofort.
- Sind die Zellen für einen kurzen Ausschnitt zu grob (weniger als zwei je Spalte), liest der Patch ihn samt einem Achtel auf
  jeder Seite mit höchstens 512 eigenen Zellen nach. Bis sie vollständig sind, zeichnet er aus den Zellen davor.
- Jede Lesung beginnt auf einem ganzen Block von 16 Frames ab dem Anfang des Samples. Der DSP-Anschluss des Emulators nimmt jede
  gerade Adresse an (`tools/dsp/blackfin_hostdp.c`). Ob der echte Chip von einer nicht durch 4 teilbaren Adresse lesen kann, zeigt
  ein grüner Lauf also nicht.
- Das Laden der Samples, Import, REVERSE, TURN MONO, Aufnahme und [Sample Swap](../glossary.md#sample-swap) brauchen keinen
  Teil des Patches. Geht ein Bild wieder auf, liest der Patch das Sample neu. Nach den Seiten hinter LOOP START POINT gilt es als
  ein anderes Sample, weil REVERSE und TURN MONO es ändern.
- Das Senden ans Display trifft im Emulator nie ein halb gezeichnetes Bild, auch nicht mit 25 ms zusätzlicher Zeit je Bild
  (Quelle: Messung). Auf SAMPLE EDIT spielt kein Pattern: die Firmware hält den Sequencer vorher an ("Stop Sequencer. OK?").
- Neu gezeichnet wird beim Drehen und nach der 1., 2., 4., 8. Lesung und so weiter, nicht nach jeder.
- Punkte weit außerhalb des Samples (über 2^30 Frames auseinander) lassen das Bild beim ganzen Sample stehen.
- DECAY/RELEASE rechnet mit denselben Zellen und den Tabellen der Firmware und liest beim Drehen nichts aus dem DSP. Einen kurzen
  Ausschnitt liest der Patch genauer nach, sobald der Regler fünf Bilder lang (0,2 s) steht.
- Die Welle eines Oszillators rechnet der Patch aus dem Eintrag des Platzes und OSC EDIT, 896 Werte je Bild, nur wenn sich der Wert
  ändert. Ein Bild braucht je nach Welle 35 000 bis 114 000 Befehle (Quelle: Messung im Emulator).
- Die Linie bei "Gate Time:" steht im Emulator 10 Frames (0,2 ms) neben der Stelle, an der der Pegel des Parts abfällt; danach blendet die
  Firmware noch 8 ms aus. Quelle: Messung (`tools/emu/sample_wave_cases.py`, `case_decay_gate`).
- Rückwärts klingt das Stück von START bis zur Linie von SAMPLE START, vom Ende her. Quelle: Messung im Emulator mit dem Programm des
  DSP und einem Sample, dessen Tonhöhe die Stelle verrät (START 9600, END 67200): bei Wert 64 sind es 40 ms an START, bei 96 930 ms von
  der Mitte zurück bis START, bei 127 1800 ms, das ganze Sample. Mit einem Gate von 35 endet der Ton nach 480 ms, die Linie steht
  bei 464 ms.
- Der Titel kommt aus der Firmware (`0xC0078744`, blau `0xC006B404`): ihr erstes und ihr letztes Wort. Quelle: gelesen.
- Mit EXIT beim Einschalten läuft nur der Befehl der Firmware.
