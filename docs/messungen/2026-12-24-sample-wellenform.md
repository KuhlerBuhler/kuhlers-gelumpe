# Wellenform beim Schneiden: SAMPLE EDIT und SAMPLE START zeigen das Sample

Stand 2026-12-24. Aus der Firmware gelesen und im Emulator gemessen, nicht am Gerät. Gilt für die roten Builds
([Hacktribe](../glossary.md#hacktribe) und Korg 2.02). Patch: `tools/patch/sample_wave.py` mit `tools/patch/sample_wave.s`,
im BLECH-Satz als `sample-wave`. Fälle: `tools/emu/sample_wave_cases.py`.

## Was zu sehen ist

- **SAMPLE EDIT**, Seiten START POINT, END POINT und LOOP START POINT: eine Wellenform von START bis END mit je einem
  Sechzehntel Rand. Stehen beide Punkte an den Enden, ist es das ganze Sample; rücken sie zusammen, zoomt das Bild hinein.
  Der Punkt, der gerade gestellt wird, ist eine durchgezogene Linie, die anderen sind gestrichelt. Was vor START oder hinter
  END liegt, ist nur in jedem zweiten Pixel gezeichnet.
- **Hauptbildschirm**, OSC EDIT an einem Part mit Sample: im Fenster SAMPLE START derselbe Ausschnitt, die Linie steht, wo
  die Note einsetzt. Das Bild bleibt so lange wie das Fenster der Firmware.
- Korgs Seite oder Fenster bleibt ohne Wellenform, wenn der Part einen Oszillator spielt, das Sample nicht im
  [DSP](../glossary.md#dsp) liegt oder der Part DRAW WAVE (Platz 499) spielt, wo OSC EDIT die Helligkeit ist.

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

## Patch

Code ab `0xC01D9000`, Zustand mit Spitzenwerten, Bild und Lesepuffer ab `0xC01DA000` (`0xB00` Byte). Der Haken sitzt am Ende
der Bildfunktion (`0xC0083708`, 25 Bilder je Sekunde), nach dem Zeichnen der Firmware und vor dem Senden ans Display.

- Das Bild hat 112 Spalten, je Spalte den kleinsten und den größten Sample-Wert. Die Werte liest der Patch erst, wenn ein
  Bild offen ist, in Stücken von 32 Byte: zuerst jede Spalte einmal, dann immer dichter, höchstens 64 Stellen je Spalte. In den
  ersten vier Bildern eines neuen Ausschnitts sind es 112 Stücke je Bild, danach höchstens 16. Das Laden der Samples bleibt
  deshalb unberührt, ebenso Import, REVERSE, TURN MONO, Aufnahme und [Sample Swap](../glossary.md#sample-swap).
- Bis ein neuer Ausschnitt viermal ganz gelesen ist (0,13 bis 0,16 s, gemessen im Emulator, Hacktribe, langes Sample), stehen die
  alten Werte an ihrer neuen Stelle, damit das Bild beim Drehen nicht leer wird.
- Last auf SAMPLE EDIT ohne laufendes Pattern, wenn sich der Ausschnitt in jedem Bild ändert: 17,3 % statt 8,3 % (gemessen im
  Emulator, Hacktribe, je zwei Abschnitte).
- Die Grenzen des Ausschnitts rücken in Schritten, die kleiner als eine Spalte sind. Langsames Drehen beginnt das Lesen so
  selten von vorn.
- Neu gezeichnet wird beim Drehen und nach dem 1., 2., 4., 8. Durchgang und so weiter, nicht nach jedem gelesenen Wert.
- Last mit offenem Bild auf dem Hauptbildschirm, während OSC EDIT dreht, 16 Parts spielen und ein langes Sample gelesen wird:
  58,0 % statt 57,3 % (gemessen im Emulator, Hacktribe, drei Abschnitte mit und vier ohne Wellenform zu je 6 s im Wechsel).
  Einzelne Abschnitte schwanken um bis zu 2 Punkte.
- Mit EXIT beim Einschalten läuft nur der Befehl der Firmware.
