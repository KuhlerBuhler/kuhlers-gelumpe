BLECHTRIBE 1.5.0 und die App 1.5.0.

**Neu**
- Sample Swap: große Sample-Sammlungen und ein schnellerer Start auf der roten Electribe
  - Was: der Start lädt nur die Samples des ersten Patterns, egal wie groß die `e2sSample.all` ist, auch über 25 MiB. Die Samples weiterer Patterns kommen von der Karte oder aus einem Zwischenspeicher im RAM, wenn ein Pattern sie braucht. Das gilt auch für Samples der Datei auf Werks-Nummern unter 500. Der OSC-Regler und die Sample-Wahl in SAMPLE EDIT zeigen alle Samples der Datei, ein gewähltes wird nachgeladen. Ein mit dem OSC-Regler gewähltes Sample lädt sofort, während das Display noch seinen Namen zeigt. Auch ein kaputtes Sample bleibt in SAMPLE EDIT wählbar und lässt sich löschen. Ein Patternwechsel wartet, bis seine Samples da sind. Bei gestopptem Gerät hängt der WAV-Import ein neues Sample hinten an die Datei auf der Karte.
  - Gut zu wissen: nur die rote Electribe (Korgs Original und Hacktribe). Im Emulator geprüft, am Gerät erst teilweise: der ganze Swap-Build am echten Gerät ist offen. Mit aktivem Swap bleibt EXPORT ALL SAMPLE gesperrt. EXIT beim Einschalten startet ohne Swap, dann lädt die Firmware wie bei Korg.

## English

**New**
- Sample swap: large sample libraries and a faster start on the red Electribe
  - What: the start loads only the samples of the first pattern, whatever the size of `e2sSample.all`, also above 25 MiB. The samples of other patterns come from the card or from a cache in RAM when a pattern needs them. This includes samples of the file on factory numbers below 500. The OSC knob and the sample choice in SAMPLE EDIT show every sample of the file and load the one you choose. A sample chosen with the OSC knob loads right away, while the display still shows its name. A broken sample stays selectable in SAMPLE EDIT and can be deleted. A pattern switch waits until its samples are there. With the device stopped, WAV import appends a new sample to the file on the card.
  - Good to know: red Electribe only (Korg's original and Hacktribe). Checked in the emulator, on a real device only in part: the whole swap build on a device is still open. With swap active, EXPORT ALL SAMPLE stays locked. Holding EXIT at power-on starts without the swap, and the firmware loads as in Korg's firmware.
