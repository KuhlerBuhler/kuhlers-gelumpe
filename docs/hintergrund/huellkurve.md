# Hüllkurve: ATTACK, DECAY/RELEASE und AMP EG

Wie der Sampler (2.02, Stock und Hacktribe) die Regler ATTACK und DECAY/RELEASE und die Taste AMP EG umsetzt. Die
Hüllkurve rechnet der ARM, nicht der DSP: der ARM schickt dem DSP je Part nur den fertigen Pegel (Part-Wert `+0x23`,
siehe `tools/emu/dsp_model.py`).

## Aufbau

Jeder Part hat zwei Hüllkurven im Klangobjekt des Parts, je eine Einheit zu `0x18` Byte:

| Einheit | Lage | Attack | Decay |
|---|---|---|---|
| Filter-EG | `+0x40` | immer ATTACK | immer DECAY |
| Amp-EG | `+0x58` | ATTACK nur mit AMP EG an | siehe unten |

Eine Einheit hat einen Phasenzähler (`+0x00`, 0 bis `0xFFFFFF`), eine Rate (`+0x08`) und eine Stufe (`+0x14`). Die
Stufe läuft, bis der Zähler voll ist, dann folgt die nächste. Stufen der Amp-EG: 0 Attack, 1 Decay, 2 Halten, 3 Release,
6 schnelles Ausblenden. Der Reglerwert kommt aus dem Part-Byte 20 (ATTACK) oder 21 (DECAY/RELEASE) plus dem Versatz der
Motion Sequence, begrenzt auf 0 bis 127 (Getter `0xC0095F80`, `0xC0095FA8`). Beim Notenanfang übernimmt die Amp-EG
die Taste AMP EG (Part-Byte 26) in ihr Feld `+0x8A` (`0xC0096EB8`). Quelle: Firmware gelesen, Stufen im Emulator gemessen
2026-12-04.

## AMP EG an

- Attack von 0 auf voll mit der Attack-Rate, dann Decay gegen 0 mit der Decay-Rate. Das Decay läuft auch, wenn die Taste
  gehalten wird: es gibt keinen Sustain.
- Beim Loslassen wechselt die Amp-EG in die Release-Stufe. Deren Rate holt ein eigener Getter (`0xC0095FD0`), der aber
  dasselbe Part-Byte 21 liest wie der Decay-Getter; beide Funktionen sind Befehl für Befehl gleich. Deshalb heißt der
  Regler DECAY/RELEASE.

## AMP EG aus

- Attack mit festem Wert 2 (etwa 4 ms), der Regler ATTACK wirkt dann nur auf die Filter-EG (`0xC009664C`).
- **Loop-Sample:** die Amp-EG hält den vollen Pegel, solange die Note an ist. Beim Loslassen blendet sie mit festem Wert 2
  aus (Stufe 6, etwa 8 ms). DECAY wirkt auf die Lautstärke nicht. Gemessen im Emulator.
- **One-Shot-Sample** (LOOP START auf END POINT, [Sample-Datei](sample-datei.md); der Merker dafür ist `+14` der Tabelle `0xC0362EE8`, der Part
  übernimmt ihn beim Wechsel des Samples): die Haltestufe läuft mit der
  Decay-Rate ab, danach folgt die Release-Stufe mit festem Wert 2. Bei DECAY 127 bleibt sie stehen und das Sample klingt ganz
  aus. DECAY stellt also die Länge des Tons ein (`0xC00968A4`, `0xC0096664`; ob One-Shot, steht in `+0x38`, gesetzt beim
  Notenanfang in `0xC0099E40`). Im Emulator gemessen: das Ende liegt höchstens 1 ms neben Attack plus Decay-Stufe
  ([Wellenform](../messungen/2026-12-24-sample-wellenform.md)).
  Die Zeit hängt nur vom Wert ab, nicht von der Länge des Samples: bei DECAY 32 endet der Ton mit Samples von 0,5, 1 und 2 s
  jedes Mal nach 0,42 s, bei 64 wird nur das von 2 s gekürzt, nach 1,6 s (gemessen im Emulator mit Korgs DSP-Programm, Note 60).

## Zeiten

Zwei Tabellen mit 128 Raten (`u32`): Attack `0xC00E8370`, Decay und Release `0xC00E89E0` (Zugriff über `0xC0096704`, die
Rate wird auf `0x8B` bis `0x5B6DB6` begrenzt). Der Zähler zählt 2000-mal je Sekunde um die Rate weiter, eine Stufe dauert
also `0xFFFFFF / (Rate * 2000)` Sekunden. Die Decay-Rate ist für jeden Wert genau halb so groß wie die Attack-Rate, Decay
dauert doppelt so lang. Gemessen im Emulator (Stufenlänge bei 32 und 64 auf 1 ms wie berechnet, 2026-12-04).

| Wert | Attack (s) | Decay/Release, ganze Stufe (s) | Decay bis -60 dB (s) |
|---|---|---|---|
| 0 | 0,001 | 0,001 | 0,001 |
| 8 | 0,036 | 0,072 | 0,047 |
| 16 | 0,076 | 0,152 | 0,10 |
| 24 | 0,128 | 0,256 | 0,17 |
| 32 | 0,200 | 0,400 | 0,26 |
| 48 | 0,444 | 0,888 | 0,58 |
| 64 | 0,796 | 1,592 | 1,04 |
| 80 | 1,148 | 2,296 | 1,50 |
| 96 | 1,920 | 3,841 | 2,52 |
| 112 | 4,903 | 9,811 | 6,43 |
| 127 | 30,07 | 60,35 | 39,5 |

Der Pegel ist das Quadrat der Kurve, die die Firmware aus ihren Tabellen liest (Attack Kurve 5, Decay 1 minus Kurve 1), er folgt der
Phase nicht gerade: im Decay fällt er exponentiell, etwa 8,5 dB je zehntel Stufe (gemessen bei 32
und 64: -20 dB nach einem Viertel, -40 dB nach 46 %, -60 dB nach 65 % der Stufe). Die letzte Spalte ist daraus
hergeleitet. Im Attack steigt der Pegel erst langsam und erreicht 90 % nach drei Viertel der Stufe.

Die frühere Messung (2026-09-17, [Hüllkurve](../messungen/2026-09-17-envelope-time.md)) fand für Attack und Decay
dieselbe Kurve und 5,3 s bei 127. Das passt nicht zum Code; wahrscheinlich war das Sample kürzer als die Hüllkurve.
Die App nutzt sie nicht mehr: `envAttack` und `envDecay` in `src/map/convert.mjs` rechnen die Zeiten aus der
Raten-Tabelle oben (ganze Stufe), der lokale Factory-Check `env-rate-table` vergleicht die Tabelle mit der Firmware.

## Decay und Release trennen

Die Firmware hat schon einen eigenen Getter für Release (`0xC0095FD0`), er liest nur dasselbe Byte wie Decay. Liest er
ein eigenes Byte, sind Decay und Release getrennt: mit AMP EG an Attack, Decay, Release; mit AMP EG aus könnte Release das
feste Ausblenden ersetzen. Offen sind der Speicherort im Pattern, die Bedienung (zum Beispiel SHIFT + DECAY wie SHIFT +
PITCH für GLIDE) und die Motion Sequence. Hergeleitet, nicht gebaut.
