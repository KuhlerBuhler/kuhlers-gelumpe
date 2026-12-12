# USB schneller: wo die Zeit eines FILE READ hingeht, 2026-11-30

Stand 2026-11-30. Der Emulator-Teil ist mit [Hacktribe](../glossary.md#hacktribe) 2.02, Korgs rotem Original 2.02 und der blauen Electribe 2 gemessen, jeweils mit dem [BLECH](../glossary.md#blech)-Satz. Die Karte im Emulator ist eine Formel, nichts ist von Korg.
Markierungen: **gemessen** (im Emulator ausgeführt), **gemessen am Gerät**, **hergeleitet** (gerechnet aus gemessenen Zahlen), **geschätzt**, **offen**.

Frage: Was kostet ein Block der [SysEx](../glossary.md#sysex)-Dateiübertragung (FILE READ, 32 KiB) die ARM, was nimmt die Firmware an, während sie einen Block beantwortet, und was davon lässt sich beschleunigen, ohne die USB-Deskriptoren anzufassen? Ausgangspunkt sind die 236 KiB/s aus [Die Sample-Datei über SysEx](2026-10-26-sample-datei-sysex.md). Messwerkzeug: `tools/emu/sysex_profile.py` (`profile`, `queue`).

## Wo die Zeit eines Blocks hingeht

- **gemessen am Gerät** (2026-10-26, aus der Seite zur Sample-Datei): `SYSTEM.VSB`, 2.097.408 Byte, 32-KiB-Blöcke 8,68 s, 16-KiB-Blöcke 9,54 s.
- **hergeleitet:** Das sind 135,6 ms je 32-KiB-Block und 74,5 ms je 16-KiB-Block. Durch beide Punkte läuft eine Gerade: 3,82 ms je KiB und 13,4 ms je Block, unabhängig von der Blockgröße. Selbst wenn die 13,4 ms ganz verschwänden, blieben 262 KiB/s. Der Rest, 3,8 ms je KiB, ist das, was an den Bytes hängt.
- **gemessen** (Emulator, Befehle gezählt, Hacktribe, ein FILE READ von 32768 Byte, Stand vor dieser Änderung):

| Posten | Befehle | je Byte | Zeit (hergeleitet) |
|---|---|---|---|
| CRC-32 (Nibble-Tabelle) | 393.346 | 12,0 | 2,19 ms |
| 7-Bit-Packen | 388.913 | 11,9 | 2,17 ms |
| FatFs (open, seek, read, close, ohne das Warten auf die Karte) | 18.870 | 0,6 | 0,09 ms |
| Schleife der Firmware, die die Antwort in den Ausgangsring schreibt | 2.156.292 | 66 | höchstens 10,8 ms |

Die Zeit ist Befehle mal 5 ns plus der Zuschlag des Kostenmodells für die gelesenen Bytes ([Emulator-Zeit gegen Gerätezeit](2026-10-16-emulator-timing.md)). Die Schleife am Ring zählt auch die Runden, in denen sie auf das Leeren des Rings wartet; sie ist eine obere Schranke und liegt in der Zeit des Sendens, nicht zusätzlich dazu. Die Karte (im Emulator auf einem festen Raster beantwortet) und USB (nicht emuliert, die Antwort geht über die emulierte DIN-Leitung) stehen nicht darin.

- **hergeleitet:** Packen, CRC und FatFs zusammen sind 4,45 ms von 135,6 ms, also gut 3 %. Mit der Karte (nicht gemessen, der Eigentümer nennt rund 3 MB/s, 11 ms je 32 KiB) sind es unter 12 %. Rund 110 ms je Block, über 80 %, liegen im Senden der Antwort über USB und in der Antwort des Rechners. Das trennt nur die Messung am Gerät (Anfrage raus, erstes Byte, letztes Byte), sie steht noch aus.
- **gemessen:** Der Ausgangsring, in den die Firmware die Antwort Byte für Byte schreibt, fasst 1 KiB (der der DIN-Leitung, `0xC033E5FC`, Maske `0x3FF`) und 2 KiB (der zweite, `0xC034040C`, dessen Hinweis-Funktionen nichts tun, **hergeleitet:** der von USB). Die Befehlsaufgabe schreibt eine Antwort von 37 KiB also in einem Zug und wartet im Schleifenkopf, bis der Ring Platz hat. **hergeleitet:** Während des Sendens kann sie nichts anderes rechnen. Ein zweiter Antwortpuffer brächte beim Lesen darum nichts: Karte lesen, CRC, Packen und Senden folgen in dieser einen Aufgabe aufeinander, ein Puffer mehr ändert die Reihenfolge nicht.

## Was die Firmware mit einer zweiten Anfrage tut

**gemessen** (Emulator über die DIN-Leitung, zwei FILE READ hintereinander, die erste Anfrage beginnt bei 0 ms; die USB-Eingangsstrecke ist nicht emuliert, der Parser dahinter ist derselbe):

| Fall | Ergebnis vorher | Ergebnis jetzt |
|---|---|---|
| B unmittelbar hinter A, gleiche Länge | beide Antworten richtig, in Reihenfolge | wie vorher |
| B während die Karte für A gelesen wird | beide Antworten richtig | wie vorher |
| B während die Antwort auf A hinausgeht | B geht verloren, keine zweite Antwort | wie vorher |
| B hinter A, A 2048 Byte, B 1024 Byte | A wird mit der Länge von B gebaut: die CRC läuft 1024 Byte über das Ende des Puffers hinaus, die Antwort ist falsch | beide Antworten richtig |

- **gemessen:** Der Parser schreibt jede Anfrage sofort in `S_REQ`, auch wenn die Aufgabe noch die vorige bearbeitet. FILE READ las die Länge nach dem Lesen der Karte noch einmal aus `S_REQ`. FILE READ hält die Länge in einem Register, die Anfrage in `S_REQ` zählt danach nicht mehr.
- **gemessen:** Solange die Firmware eine Antwort sendet, hält sie den Parser an (`TX_BEGIN` bis `TX_END`); was dann ankommt, geht auf der DIN-Leitung verloren. **offen:** Ob USB in dieser Zeit die Pakete anhält (NAK) oder verliert, ist nicht gemessen.
- **hergeleitet:** Eine Anfrage, die erst nach dem Ende der vorigen Antwort abgeschickt wird, trifft die Firmware schon in der Antwort auf die nächste, also im Zeitfenster zwischen dem Ende einer Antwort und dem Beginn der nächsten Antwort, rund 25 ms. Ein Rechner, der später kommt, verliert die Anfrage. Darum sendet der Rechner nur Anfragen, die unmittelbar hinter der vorigen herlaufen, und liest mehrere Blöcke mit einer Anfrage.

## Was gebaut ist

- **FILE READ STREAM** (`0x74`: Offset, Länge, Anzahl 1 bis 8). Eine Anfrage, bis zu acht Antworten (Funktion `0x6D`, je Block wie FILE READ). Die Firmware liest, rechnet und sendet Block für Block ohne den Rechner dazwischen; sie hört beim Block auf, der zu kurz ausfällt (Dateiende) oder fehlschlägt. Der Rechner schickt während des Stroms nichts.
- **INFO-Flag** Bit 12 (`0x1000`). Es sagt: FILE READ STREAM ist da, und eine Anfrage, die unmittelbar hinter der laufenden herkommt, wird eingereiht und stört sie nicht. Die INFO-Antwort bleibt bei 24 Byte; die Höchstzahl (8) steht im Protokoll.
- **Schreiben:** Der Rechner schickt das BEGIN des nächsten Blocks unmittelbar hinter das DATA des laufenden. **gemessen:** Das BEGIN trifft die Aufgabe, während sie das DATA verarbeitet, wird danach beantwortet und gilt für das nächste DATA. Bricht der Rechner nach einem BEGIN ab, steht auf der Karte genau, was geschrieben wurde; ein neues BEGIN ersetzt die offene Erklärung (Fälle `pipeline_write_*`).
- **Schneller packen und prüfen:** Das Packen läuft für ganze Siebenergruppen ausgerollt, die CRC-32 byteweise aus einer Tabelle von 256 Wörtern, die beim ersten Gebrauch in der Dateiarbeitsfläche entsteht. Das Ergebnis ist bitgleich (Test gegen `zlib.crc32` und das Packen aus `src/bytes.mjs` für jede Länge von 0 bis 79 und weitere bis 32768, alle Ausrichtungen). **gemessen**, derselbe FILE READ, Hacktribe und Korgs Rot:

| Posten | Befehle vorher | Befehle jetzt | je Byte jetzt | Zeit jetzt (hergeleitet) |
|---|---|---|---|---|
| CRC-32 | 393.346 | 190.099 | 5,8 | 1,17 ms |
| 7-Bit-Packen | 388.913 | 197.025 | 6,0 | 1,21 ms |

- **Platz:** Der neue Code liegt im Ende des Raums der Schutztabelle (`0xC0173E90` bis `0xC0174000`, 0x164 Byte). Die Tabelle (1584 Byte auf Hacktribe) darf nur noch bis `0xC0173E90` reichen, das sind 96 Byte Luft statt 464. Die beiden anderen Abschnitte des SysEx-Codes behalten 76 und 28 Byte frei. Die CRC-Tabelle (1 KiB) liegt in der Dateiarbeitsfläche `0xC019F800` bis `0xC019FC00`, die der Patch schon erklärt.

## Was das bringt (hergeleitet, geschätzt)

- Packen und CRC sparen rund 2 ms je 32-KiB-Block, also etwa 1,5 %.
- Der Strom spart den Weg des Rechners und der Anfrage zwischen zwei Blöcken. Die 13,4 ms je Block aus der Geraden enthalten außer diesem Weg auch das Öffnen und Schließen der Datei; wie viel davon der Rechner ist, ist **offen**. Als obere Schranke bleiben 262 KiB/s statt 236, **geschätzt** also zwischen 236 und 262 KiB/s.
- Mehr als das gibt Weg 1 nicht her: Der größte Posten ist das Senden über USB, und das ist die Firmware-Funktion, in die dieser Patch nicht eingreift.

## Am Gerät gemessen (Schreiben, rote Electribe, Linux-Rechner, 30.11.)

- **gemessen am Gerät:** Ein DATA von 4 KiB bekam zweimal keine Antwort (6 s), 1 und 2 KiB gingen. FILE BEGIN/DATA schreibt 20,8 KiB/s bei 1 KiB und 35,6 KiB/s bei 2 KiB, rund 40 bis 50 ms je Block unabhängig von der Größe, die längste Antwort kam nach 1,3 s. Die Karte selbst schreibt rund 1,1 MiB/s (FILE COPY 772 KiB/s abzüglich FILE CRC mit 2383 KiB/s).
- **hergeleitet:** Beim Schreiben begrenzen die feste Arbeit je Block (`data_file` öffnet, setzt, schreibt, schließt, öffnet noch einmal und liest zurück) und die Größe der Nachricht zum Gerät, nicht die Karte. Das BEGIN voraus spart davon nur den Weg des Rechners.
- **offen:** Warum 4 KiB nicht ankommen (Linux, ALSA, USB-Treiber oder der Empfang in der Firmware), und ob das Zurücklesen über die geöffnete Datei statt über ein zweites Öffnen die 40 bis 50 ms spürbar kürzt. Das Zurücklesen über dieselbe Datei prüfte den letzten, noch im Puffer der Datei liegenden Sektor nicht von der Karte; ob das hinnehmbar ist, ist eine Entscheidung.

## Offen

- Zeit je Block am Gerät, getrennt (Anfrage raus, erstes Byte, letztes Byte) bei 4, 8, 16 und 32 KiB: `python3 tools/device/usbfile.py bench` misst Anfrage bis ganze Antwort, das erste Byte liefert Web MIDI und mido nicht.
- Lesen am Gerät mit dem Strom, Zeiten vorher und nachher.
- Ob USB eine Anfrage hält oder verliert, die während einer Antwort kommt.
- Ob Korgs Treiber (Windows) und Web MIDI die Reihe von Antworten eines Stroms ohne Lücke durchreichen.
