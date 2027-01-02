BLECHTRIBE 1.5.0 und die App 1.5.0.

**Neu**
- Eigene Samples auf der blauen Electribe
  - Was: die blaue Electribe lädt beim Einschalten die `Sample/e2sSample.all` von der Karte in freien DSP-Speicher. Die Samples erscheinen als neue Oszillatorgruppe `[User]` hinter Audio In. Jedes Sample hat dieselbe Nummer wie auf der roten, ab 501, ein Pattern spielt also immer dasselbe Sample. Leere Plätze überspringt der OSC-Regler. Bis zu 64 Samples, zusammen etwa 100 Sekunden, jedes bis zu 10 Sekunden lang. Du legst sie in der App auf der Seite Samples auf die Karte, die App rechnet WAV-Dateien passend um. Ein Sample auf einem Platz unter 501 verschiebst du dort auf einen passenden. Ist die blaue verbunden, zeigt die Seite, was sie lädt. Neue Samples brauchen einen Neustart.
  - Gut zu wissen: ein Sample, das zu groß ist oder ein falsches Format hat, wird übersprungen, die übrigen laden weiter und behalten ihre Nummer. Ein längeres Sample spielt seine ersten 10 Sekunden. Viele Samples verlängern den Start um einige Sekunden. Mit EXIT beim Einschalten wird nichts geladen. Nur im Emulator geprüft, ohne Gerätetest an einer blauen. Danke an das Omnitribe-Projekt von GeorgDub für den Hinweis, dass der blaue DSP freien Speicher für Samples hat; Code und Zahlen sind eigene Messungen.

## English

**New**
- Your own samples on the blue Electribe
  - What: at power-on the blue Electribe loads `Sample/e2sSample.all` from the card into free DSP memory. The samples show up as a new oscillator group `[User]` behind Audio In. Every sample has the same number as on the red, from 501 up, so a pattern always plays the same sample. The OSC knob skips empty slots. Up to 64 samples, about 100 seconds in total, each up to 10 seconds long. Add them on the Samples page of the app, it converts WAV files to fit. A sample on a slot below 501 can be moved to one that works there. With the blue connected the page shows what it loads. New samples need a restart.
  - Good to know: a sample that is too big or in a wrong format is skipped, the others still load and keep their number. A longer sample plays its first 10 seconds. Many samples make the start a few seconds longer. With EXIT held at power-on nothing is loaded. Checked in the emulator only, no device test on a blue. Thanks to GeorgDub's Omnitribe project for the hint that the blue DSP has spare memory for samples; code and figures are our own measurements.
