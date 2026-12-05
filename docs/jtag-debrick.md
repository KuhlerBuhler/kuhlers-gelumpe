# Gerät per JTAG retten

[English](jtag-debrick.en.md). Der letzte Weg, wenn die Electribe nach einem kaputten Update nur noch einen weißen
Bildschirm oder "00" zeigt und keine Update-Abfrage mehr kommt. Ein Raspberry Pi 4 lädt eine Firmware über den
JTAG-Stecker J9 in den RAM und startet sie; danach holt SOFTWARE UPDATE am Gerät die Firmware von der Karte zurück in
den Flash. So am 13.11.2026 an einer roten Electribe gemacht (**gemessen**). Die Skripte liegen in
`tools/jtag/rescue/`, Einzelheiten in deren [README](../tools/jtag/rescue/README.md).

Die Skripte schreiben nie in den Flash. Aus- und Einschalten macht alles rückgängig. Nur SOFTWARE UPDATE am Ende
schreibt, und das fragt das Gerät selbst nach.

## Was du brauchst

- Raspberry Pi 4 mit Raspberry Pi OS, OpenOCD 0.12 (`sudo apt install openocd`), `pinctrl`
- 6 Jumperkabel (Buchse), besser mit je einem 330-Ohm-Widerstand in den 5 Signalkabeln
- eine Firmware: die `SYSTEM.VSB`, die vor dem Fehler lief, oder ein neuer Build auf der `ORIGINAL.BIN` des
  Geräts; dazu eine SD-Karte mit einer guten `SYSTEM.VSB` im richtigen Ordner ([Rettung](rettung.md))
- statt des Pi geht ein CH347-Adapter mit `tools/jtag/e2-xpack.cfg` (ohne die Automatik unten)

## Schritte

1. Gerät aus, Netzteil ab, Gehäuse aufschrauben.
2. J9 suchen: Fotos in `tools/jtag/photos/` (`j9-markiert.jpg`). Aufdruck GND TMS TCK TRST TDI TDO.
   **J10 ist der DSP, nicht nehmen.**
3. GND von J9 an einen Masse-Pin des Pi (Pin 39). Das ist das einzige Kabel, das stimmen muss.
4. Die 5 anderen Kabel in **beliebiger Reihenfolge** auf die Pi-Pins 23, 29, 31, 33 und 37. Stecken reicht,
   löten hält besser.
5. Firmware nach `~/debrick/firmware/` auf dem Pi legen (`.bin` oder `SYSTEM.VSB`), die Skripte nach `~/debrick`.
6. `./debrick.sh` starten, Firmware wählen.
7. Gerät einschalten, wenn das Skript es sagt. Es probiert alle 120 Kabelreihenfolgen durch, bis der Chip antwortet,
   und schreibt `found.cfg`.
8. Gerät aus- und wieder einschalten, wenn das Skript es sagt. 45 s warten, dann lädt die Firmware.
9. Das Skript zeigt den Bildschirm. Dann die Tasten eingeben, die es nennt, bis SOFTWARE UPDATE fragt. Das
   letzte MENU schreibt den Flash.

## Fallstricke

- Bildschirm zeigt "00": die Firmware wartet auf das Bedienfeld. Kabel C272 zum Bedienfeld prüfen (saß am 13.11.
  schief).
- BLECH 1.4.6 schaltet aus, wenn beim Start 5 s lang die Taste gehalten wird. Dafür braucht es einen RAM-Patch über
  `PATCH=...` (README). Andere Builds haben das woanders oder gar nicht.
- Nie Firmware-Funktionen aus dem Debugger mit IRQs an aufrufen, das hat das Gerät abstürzen lassen. `press2.py`
  geht deshalb über einen Stub.
- Adressen in `jt.py` und `press2.py` stammen vom Hacktribe-Build. Auf Korgs Original erst prüfen.
- Findet `find-pins.py` nichts: GND, Strom, J9 statt J10 prüfen. Läuft noch OpenOCD, bricht es ab.
- Etwa zehn schnelle SSH-Verbindungen zum Pi sperren Port 22 einige Minuten. Eine Sitzung offen lassen.
