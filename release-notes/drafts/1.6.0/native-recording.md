BLECHTRIBE 1.6.0 und die App 1.6.0.

Entwurf: Geräteabnahme und endgültige Ringwahl stehen noch aus. Noch keine Freigabe für lange Aufnahmen.

**Neu**
- Native Aufnahme auf die SD-Karte für die beiden Sampler-Builds und Korgs blauen Synth: SHIFT+REC, Quelle RECORD, dann startet PLAY Pattern und Aufnahme und STOP beendet beide. Auf blau wählt das Drehrad auf der Seite "Sampling Source" zwischen Resampling und RECORD.
- Der Mastermix nach MFX und dem vorhandenen Soft-Clipper einschließlich AUDIO IN/THRU landet als Stereo-WAV beim Sampler und Mono-WAV auf blau mit 48 kHz und 16 Bit in `Recordings/REC0001.WAV`. Das Metronom bleibt hörbar, wird aber nicht aufgenommen.
- Dateinamen steigen, vorhandene Dateien bleiben erhalten. Kurz vor 4 GiB beginnt die nächste Datei. Anzeige und Dauer gehören zur aktuellen Datei.
- Zwischenstände sichern zuerst Audio und Dateigröße, dann die WAV-Längen. Karte voll und Kartenentnahme enden mit sichtbarem Fehler. Geht Ton verloren, füllt die Aufnahme die Lücke mit Stille, zählt sie und läuft weiter.
- Neue Seite `GERÄT -> Aufnahmen` in der App: Aufnahmen direkt von der angeschlossenen Electribe oder von der SD-Karte anhören und auf dem Rechner speichern. Steckt die Karte im Rechner, kannst du sie dort auch löschen.
- PLAY WAV im BLECH-Menü (rot, auch mit Hacktribe) spielt eine WAV aus `Recordings` neben dem Pattern ab, mit Zeit, Restzeit und eigener Lautstärke. Sie braucht 48 kHz und 16 Bit, mono oder stereo. Eine Aufnahme, die gleichzeitig läuft, nimmt sie mit auf.
- Plugin-Daten und Einstellungen warten während der Aufnahme. SAMPLING, RESAMPLING und Audioerfassungs-Apps wie Spettro bleiben bis zum Abschluss gesperrt.

Sample-Swap-Integration, Geräteabnahme und der Bericht des blauen Testers bleiben offen.

## English

BLECHTRIBE 1.6.0 and the app 1.6.0.

Draft: device acceptance and the final ring choice are pending. Long recordings are not yet approved.

**New**
- Native SD recording for both sampler builds and the blue synth: SHIFT+REC, source RECORD, then PLAY starts the pattern and the recording and STOP ends both. On the synth, the dial picks Resampling or RECORD on the page "Sampling Source".
- The master mix after MFX and the existing soft clipper, including AUDIO IN/THRU, becomes a stereo WAV on the sampler or a mono WAV on the synth, at 48 kHz and 16 bits in `Recordings/REC0001.WAV`. The metronome stays audible but is excluded.
- Filenames increase and existing files stay intact. A following file starts just before 4 GiB. The display and duration refer to the current file.
- Checkpoints persist audio and file size before updating WAV lengths. Full cards and card removal end with a visible error. When sound is lost, the recording fills the gap with silence, counts it and goes on.
- New page `DEVICE -> Recordings` in the app: play recordings straight from the connected Electribe or from the SD card and save them on the computer. With the card in the computer you can delete them there too.
- PLAY WAV in the BLECH menu (red, also with Hacktribe) plays a WAV from `Recordings` next to the pattern, with the played and remaining time and its own level. It needs 48 kHz and 16 bits, mono or stereo. A recording that runs at the same time includes it.
- Plugin data and settings wait during recording. SAMPLING, RESAMPLING and capture apps such as Spettro remain unavailable until finalization.

Sample Swap integration, device acceptance and the blue tester report remain pending.
