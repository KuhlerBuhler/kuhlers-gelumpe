# Die Sample-Datei über SysEx, 2026-10-26

Stand 2026-10-26. Alles im Emulator, mit [Hacktribe](../glossary.md#hacktribe) 2.02, Korgs Original 2.02 und der blauen Electribe 2 (Synth), jeweils mit dem [BLECH](../glossary.md#blech)-Satz.
Die Dateien der Karte sind aus einer Formel gebaut, nichts ist von Korg. **Am Gerät ist nichts gemessen.** Markierungen: **gemessen**
(im Emulator ausgeführt), **offline** (Code gelesen), **offen**.

Frage: Kann der Editor `KORG/<Ordner>/Sample/e2sSample.all` über BLECHs [SysEx](../glossary.md#sysex)-Befehle lesen, ändern, kürzen und Samples hinzufügen, ohne
mehr als den Kopf und die neuen Samples zu übertragen, und ohne die Karte zu gefährden?

## Befund

- **offline:** Die FILE-Befehle erreichten nur `SYSTEM.VSB` und `ORIGINAL.BIN`, mit Grenze `0x200100`. Die Sample-Datei war nicht
  erreichbar, in keinem der drei Ordner.
- **offline:** Das FatFs der Firmware (Hacktribe und Korgs Original, 2.02) hat `f_open` `0xC009DB60`, `f_read` `0xC009DD74`, `f_write`
  `0xC009DFB8`, `f_close` `0xC009E3DC`, `f_lseek` `0xC009E404`, `f_opendir` `0xC009E660`, `f_stat` `0xC009E7DC`, `f_getfree`
  `0xC009E85C`, `f_unlink` `0xC009E9B8`, `f_mkdir` `0xC009EB00`. Kein `f_truncate`, kein `f_rename`. Die blaue Electribe 2 hat auch
  `f_unlink` nicht (zwischen `f_getfree` `0xC008B3B4` und `f_mkdir` `0xC008B510` liegt keine Funktion dieser Größe).
- **gemessen:** Nach der Erweiterung ([sample-datei.md](../hintergrund/sample-datei.md)) bestehen die Fälle `sample_*` in
  `tools/emu/sysex_cases.py` auf allen drei Builds:

| Fall | Ergebnis |
|---|---|
| `sample_read` | die Datei in `KORG/blechtribe/Sample/` (Synth: `KORG/electribe/Sample/`) wird über Bit 30 gelesen: Größe und Bytes stimmen |
| `sample_read_limits` | über 256 MiB: Status 3; innerhalb, aber hinter dem Dateiende: 0 Byte |
| `sample_header_in_place` | ein Block bei Offset 0 schreibt den Kopf, der Rest der 40000 Byte bleibt |
| `sample_append` | ein Block am Ende hängt an (45000 Byte auf der Karte) |
| `sample_temp_anew` | die Tauschdatei entsteht bei Offset 0 und wird vom nächsten Block bei 0 neu gemacht |
| `sample_copy` | zwei Stücke auf der Karte kopiert, je mit dem CRC-32 ihrer Bytes, die Tauschdatei ist gleich den Stücken |
| `sample_crc` | FILE CRC liefert den CRC-32 von 25441 Byte, ohne sie zu senden |
| `sample_swap` | alte Datei gelöscht, Tauschdatei zurückkopiert und gelöscht: die Datei ist die verdichtete, `SYSTEM.VSB` unberührt, keine Assertion (nicht auf dem Synth) |
| `sample_refusals` | DELETE von SYSTEM.VSB und ORIGINAL.BIN abgelehnt (2), COPY in einer Datei, von oder in eine andere Datei abgelehnt (2), Länge 0, über 256 KiB, hinter dem Limit, Quelle zu kurz (3), DELETE einer fehlenden Datei (6), schlechte CRC-Bereiche (2, 3); nichts verändert |
| `sample_no_card` | ohne Karte sagen READ, COPY und DELETE 6 |
| `sample_kill_switch_silent` | mit EXIT beim Einschalten antworten alle vier nicht, die Datei bleibt |
| `sample_synth_no_delete` | blaue Electribe 2: DELETE sagt 6, die Dateien bleiben, INFO meldet Bit 7 nicht |

- **gemessen:** Der Weg des Editors (`src/usb-sample-file.mjs`) gegen die Simulation des Geräts (`src/device.mjs`): Liste, Hinzufügen,
  Entfernen mit Verdichten, ein auf der Karte beschädigtes Stück der Tauschdatei (die CRC-Prüfung findet es, die alte Datei bleibt, die
  Tauschdatei geht), ein beschädigtes Zurückkopieren (die fertige Tauschdatei bleibt, `finishTemp` schließt es ab) und eine kaputte
  Tauschdatei (wird erkannt und gelöscht): `test/usb-sample-file.test.mjs`, `test/e2e/sampleset-device.e2e.mjs`.

## Am Gerät: Lesegeschwindigkeit

Rote Electribe 2 am Linux-Laptop, USB 2.0 High Speed, Python mit `mido`, nur gelesen, nichts geschrieben.

- **gemessen:** Auf der Karte lag noch ein BLECH-Satz ohne die Sample-Befehle: INFO meldet die Flags `0x7f` (Bit 7 fehlt), FILE READ mit
  Bit 30 antwortet mit Status 3. Die Sample-Datei selbst ließ sich darum am Gerät noch nicht lesen.
- **gemessen:** Derselbe Weg der Firmware (FILE READ, `f_lseek` und `f_read` von der Karte, CRC-32 je Block) auf `SYSTEM.VSB`,
  2.097.408 Byte: mit Blöcken von 32 KiB 8,68 s und 8,69 s, also **236 KiB/s**; mit 16 KiB 9,54 s (215 KiB/s).
- **hergeleitet:** Die Sample-Datei geht über denselben Befehl, nur mit Bit 30 im Offset. Bei 236 KiB/s braucht eine volle Datei
  (25 MiB Audio, 26,8 MB, [Speicher voll](2026-10-14-sample-speicher-voll.md)) rund 111 s, 5 MB rund 21 s. Mehr Audio als
  25 MiB lädt die Electribe nicht; eine größere Datei auf der Karte bräuchte bei 100 MB rund 7 min. Die App liest in Blöcken der Größe, die INFO meldet
  (32 KiB); ob Web MIDI oder das native MIDI der App gleich schnell sind, ist **offen**.

## Am Gerät: Schreibgeschwindigkeit

Stand 2026-11-30. Rote Electribe 2 mit dem Test-Build `test-swap-3168e2c8` (develop auf Hacktribe, INFO-Flags `0x1bff`), Pascals
Karte, Linux-Laptop, Python mit `mido`. Geschrieben wurde nur die Tauschdatei `Sample/e2sSample.tmp`. Vor dem Test gab es sie nicht,
danach wurde sie mit FILE DELETE gelöscht. Größen von `SYSTEM.VSB`, `ORIGINAL.BIN` und `e2sSample.all` (26.641.158 Byte) vorher und
nachher gleich, CRC der ersten 1 MiB der `e2sSample.all` gleich. Quelle: Messung (`cardcopy_probe.py`, `cardwrite_probe.py`, lagen
nur auf dem Linux-Rechner).

- **gemessen:** Karte ohne USB, mit FILE COPY von `e2sSample.all` nach `e2sSample.tmp`. 32 Stücke zu je 256 KiB, die Firmware kopiert
  in 16-KiB-Stücken mit `f_read` und `f_write`. Kopieren (Lesen und Schreiben) **772 KiB/s**. FILE CRC über dieselben Stücke (nur Lesen,
  ohne Senden) 2383 KiB/s. Je Stück dauerte das Kopieren 316 bis 374 ms, es gab keinen Ausreißer.
- **hergeleitet:** Kopieren minus Lesen ergibt rund **1,1 MiB/s Schreiben** auf diese Karte über Korgs FatFs. Die geschätzten 3 MB/s
  stimmen also nicht. Für die Aufnahme (0,19 MB/s) bleibt etwa das 6-Fache Luft.
- **gemessen:** Schreiben über USB (FILE BEGIN und FILE DATA, 1 MiB): mit Blöcken von 1 KiB 20,8 KiB/s, mit 2 KiB 35,6 KiB/s. FILE
  DATA braucht im Mittel 42 bzw. 50 ms, ganz gleich wie groß der Block ist. Ein Block öffnet die Datei, sucht die Stelle, schreibt,
  schließt, öffnet sie wieder und liest den Block zum Prüfen zurück. Diese feste Arbeit kostet die Zeit, nicht die Bytes
  (hergeleitet aus dem Code in `tools/patch/blech_sysex.py`, `data_file`). Längste Antwortzeit 0,6 s (1 KiB) und 1,3 s (2 KiB),
  54 bzw. 58 Blöcke über 50 ms.
- **gemessen:** Ein FILE-DATA-Block von 4 KiB kam am Linux-Laptop zweimal ohne Antwort zurück (6 s Wartezeit). Das Gerät lief danach
  normal weiter, es wurde nichts geschrieben. Lesen schafft 32 KiB je Antwort, Schreiben über diesen Weg aber nur bis 2 KiB je
  Nachricht. Ob es am Linux-MIDI-Treiber oder an der Eingangswarteschlange der Firmware liegt, ist **offen**.
- **offen:** Schreibpausen beim dauernden Schreiben in eine offene Datei, so wie die Aufnahme schreibt. Die Antwortzeiten oben
  enthalten jedes Mal das Öffnen und Schließen der Datei.

## Offen

- Am Gerät (Karte, echter Kartenleser, Zeiten bei 20 MB) ist nichts gemessen. Die Zeit der Kopierschritte ist nur im Emulator gesehen.
- Ob ein Abbruch mitten im Kopieren (Strom aus) eine FAT hinterlässt, die der Emulator nicht nachbildet, ist **offen**. Die Befehle benutzen
  nur `f_open`, `f_read`, `f_write`, `f_lseek`, `f_close` und `f_unlink` der Firmware, wie es ihre eigenen Datei-Funktionen tun.
- Eine Wiederherstellung einer unterbrochenen Tauschung beim Einschalten ohne die App gibt es nicht.
