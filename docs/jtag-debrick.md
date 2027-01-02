# Gerät per JTAG retten

[English](jtag-debrick.en.md). Der letzte Weg, wenn die Electribe nach einem kaputten Update nur noch einen weißen
Bildschirm oder "00" zeigt und keine Update-Abfrage mehr kommt. Ein Raspberry Pi 4 lädt eine [Firmware](glossary.md#firmware) über den
[JTAG](glossary.md#jtag)-Stecker J9 in den [RAM](glossary.md#ram) und startet sie; danach holt SOFTWARE UPDATE die Firmware von der Karte zurück in
den [Flash](glossary.md#flash). Die Tasten dafür drückst du am Gerät, der Pi sagt dir, welche. So am 13.11.2026 an einer roten Electribe gemacht (**gemessen**). Die Skripte liegen in
`tools/jtag/rescue/`, Einzelheiten in deren [README](../tools/jtag/rescue/README.md).

Die Rettung nimmt immer **Korgs Original-Firmware 2.02** für dein Modell, auch wenn vorher Hacktribe oder
BLECHTRIBE drauf war: danach läuft das Gerät wieder normal und du kannst neu patchen. Am 13.11. lief die Rettung mit
einem Hacktribe-Build; der Weg mit Korgs Original ist am Gerät noch nicht gegangen (**offen**).

Die Skripte schreiben nie in den Flash. Aus- und Einschalten macht alles rückgängig. Nur SOFTWARE UPDATE am Ende
schreibt, und das fragt das Gerät selbst nach.

## Was du brauchst

- Raspberry Pi 4 mit Netzteil und SD-Karte
- 6 Jumperkabel (Buchse), besser mit je einem 330-Ohm-Widerstand in den 5 Signalkabeln
- Korgs Original-`SYSTEM.VSB` 2.02 für **dein** Modell, von Korgs Download-Seite: rot = Electribe Sampler (e2s),
  blau = Electribe 2 (e2). Die beiden Dateien sind verschieden, die Skripte prüfen das.
- einen Kartenleser für die SD-Karte der Electribe
- statt des Pi geht ein CH347-Adapter mit `tools/jtag/e2-xpack.cfg` (ohne die Automatik unten)

## Schritte

1. **Pi vorbereiten.** Mit dem Raspberry Pi Imager Raspberry Pi OS auf eine SD-Karte schreiben. In den
   Einstellungen des Imagers SSH einschalten, Benutzername und Passwort setzen. Pi starten und vom Computer aus
   verbinden: `ssh <name>@raspberrypi.local`.
2. **Skripte holen.** Auf dem Pi diese eine Zeile eingeben:

   ```bash
   curl -fsSL https://raw.githubusercontent.com/KuhlerBuhler/kuhlers-gelumpe/main/tools/jtag/rescue/setup-pi.sh | bash
   ```

   Sie installiert OpenOCD und legt die Skripte nach `~/kuhlers-gelumpe`. Man kann sie beliebig oft starten.
   Solange dieser Stand noch nicht auf `main` ist: `curl -fsSL https://raw.githubusercontent.com/KuhlerBuhler/kuhlers-gelumpe/develop/tools/jtag/rescue/setup-pi.sh | GELUMPE_BRANCH=develop bash`.
3. **Firmware auf Karte und Pi.** Noch vor dem Aufschrauben die SD-Karte der Electribe in den Kartenleser stecken
   und Korgs `SYSTEM.VSB` in den Ordner legen, aus dem SOFTWARE UPDATE liest: rot
   `KORG/electribe sampler/System/SYSTEM.VSB`, blau `KORG/electribe/System/SYSTEM.VSB` (Pfade laut
   Hacktribe-Doku, siehe [Rettung](rettung.md)). Karte zurück ins Gerät. Dieselbe Datei auch nach
   `~/kuhlers-gelumpe/tools/jtag/rescue/firmware/` auf dem Pi kopieren, zum Beispiel vom Computer aus mit
   `scp SYSTEM.VSB <name>@raspberrypi.local:kuhlers-gelumpe/tools/jtag/rescue/firmware/`.
4. **Kabel stecken.** Gerät aus, Netzteil ab, Gehäuse aufschrauben. J9 suchen: Fotos in `tools/jtag/photos/`
   (`j9-markiert.jpg`), Aufdruck GND TMS TCK TRST TDI TDO. **J10 ist der DSP, nie anschließen.**
   GND von J9 an Pin 39 des Pi, das ist das einzige Kabel, das stimmen muss. Die 5 anderen Kabel in
   **beliebiger Reihenfolge** auf die Pi-Pins 23, 29, 31, 33 und 37. Stecken reicht, löten hält besser.
   Plan als Bild: [verkabelung-j9-pi4.png](../tools/jtag/photos/verkabelung-j9-pi4.png). Die Pin-Nummern zählen die
   Stiftleiste ab Pin 1 (eckiges Lötauge), nicht die GPIO-Nummern.
5. **Starten.** `cd ~/kuhlers-gelumpe/tools/jtag/rescue && ./debrick.sh`, Firmware wählen und sagen, ob die
   Electribe rot oder blau ist. Das Skript prüft, ob die Datei Korgs Original für dieses Modell ist. Dann tun, was
   es sagt: Gerät einschalten (es sucht die Kabelreihenfolge), aus- und wieder einschalten und den Einschaltknopf gedrückt halten, bis unten am Gerät die LEDs leuchten (sonst
   geht es wieder aus). Ab 10 s prüft es, ob der Bootloader fertig ist, und versucht es bis zu sechsmal; hängt die
   CPU im Boot-ROM, startet es sie neu. Läuft auf dem Pi ein anderes Programm auf denselben Pins (etwa ein
   Display-Skript), sagt es das vorher. Es lädt die
   Firmware in den RAM, liest sie zurück und vergleicht. Stimmt etwas nicht, steht da "Kabel prüfen
   (Wackelkontakt?)" und es startet nichts.
6. **SOFTWARE UPDATE.** Läuft die Firmware, sagt `debrick.sh` die Tasten an, du drückst sie am Gerät: MENU, EDIT <
   bis DATA UTILITY (Seite 28/29 an der roten, 27/28 an der blauen), MENU, einmal EDIT < auf SOFTWARE UPDATE (der letzte Eintrag, davor FACTORY
   RESET), dann dreimal MENU (Versionsanzeige, "Are You Sure ?", Ja). Das Gerät schreibt die Firmware von der Karte
   in den Flash. Steck dafür das Netzteil an, das ist der sichere Weg; mit vollen Batterien läuft das Update im Emulator auch. Nicht ausschalten, bis das Display
   "Please Reboot" zeigt, dann Netzteil und Batterien kurz ziehen und wieder einschalten: Die Rettung hat Korgs
   Abschalten per Knopf im RAM abgeschaltet, damit langes Halten das Gerät nicht ausschaltet (rot `0xc0038a54`, blau
   `0xc0034b34`, im Emulator geprüft). Von Hand klappte das am roten Gerät (**gemessen**). Die Tasten über JTAG
   (`press2.py update`) finden DATA UTILITY im [Emulator](glossary.md#emulator) mit Korgs 2.02 rot und blau
   (`tools/emu/jtag_keys_probe.py`, **gemessen**), am roten Gerät blätterten sie daran vorbei (**offen**, Grund
   unbekannt).

## Einfacher: vom eigenen Computer aus

Statt Schritt 2, 5 und dem Kopieren auf den Pi geht alles vom eigenen Computer im selben Netz. Erst Schritt 1, die Karte aus Schritt 3 und Schritt 4 erledigen,
dann ein Startskript aufrufen. Es fragt, ob du gerade auf dem Pi oder auf einem anderen Computer bist, sucht den Pi
im Netz, fragt nach Benutzername und `SYSTEM.VSB`, kopiert sie hin, richtet den Pi ein und startet die Rettung.
Alles, was der Pi ausgibt, siehst du direkt.

- **Windows 10/11**: PowerShell öffnen und eingeben:

  ```powershell
  irm https://raw.githubusercontent.com/KuhlerBuhler/kuhlers-gelumpe/main/tools/jtag/rescue/start.ps1 | iex
  ```

  Solange dieser Stand noch nicht auf `main` ist:

  ```powershell
  $env:GELUMPE_BRANCH = "develop"; irm https://raw.githubusercontent.com/KuhlerBuhler/kuhlers-gelumpe/develop/tools/jtag/rescue/start.ps1 | iex
  ```

  Oder, sobald er auf `main` ist, `start.bat` herunterladen und doppelt anklicken. Die Firmware wählst du in einem Dateifenster. Das
  Pi-Passwort wird zweimal gefragt.
- **Mac und Linux**: Terminal öffnen und eingeben:

  ```bash
  curl -fsSL https://raw.githubusercontent.com/KuhlerBuhler/kuhlers-gelumpe/main/tools/jtag/rescue/start.sh -o start.sh && bash start.sh
  ```

  Solange dieser Stand noch nicht auf `main` ist:

  ```bash
  curl -fsSL https://raw.githubusercontent.com/KuhlerBuhler/kuhlers-gelumpe/develop/tools/jtag/rescue/start.sh -o start.sh && GELUMPE_BRANCH=develop bash start.sh
  ```

  Die `SYSTEM.VSB` einfach ins Fenster ziehen, wenn nach dem Pfad gefragt wird. Das Pi-Passwort wird einmal gefragt.

Findet das Skript keinen Pi, fragt es nach seiner Adresse (steht im Router). `--dry-run` (Mac/Linux) bzw.
`$env:GELUMPE_DRY = "1"` (Windows) richtet nur ein und hört vor dem Gerät auf.

## Fallstricke

- Bildschirm zeigt "00": die Firmware wartet auf das Bedienfeld. Kabel C272 zum Bedienfeld prüfen (saß am 13.11.
  schief).
- Display bleibt nach dem Einschalten dunkel: die CPU hängt im Boot-ROM (**gemessen** an der roten, PC `0xFFFD45E0`).
  Ausschalten, 5 s warten, wieder einschalten.
- BLECH 1.4.6 schaltet aus, wenn beim Start 5 s lang die Taste gehalten wird. Dafür braucht es einen RAM-Patch über
  `PATCH=...` (README). Andere Builds haben das woanders oder gar nicht.
- Nie Firmware-Funktionen aus dem Debugger mit IRQs an aufrufen, das hat das Gerät abstürzen lassen.
- `press2.py --model red|blue` kennt die Adressen von Korgs 2.02 für beide Farben (die roten gleichen denen von
  Hacktribe). Eine andere Firmware im RAM braucht eigene Adressen. `jt.py disp` liest das Display nur für die rote,
  `press2.py show` für beide.
- Findet `find-pins.py` nichts: GND, Strom, J9 statt J10 prüfen. Läuft noch OpenOCD, bricht es ab.
- Etwa zehn schnelle SSH-Verbindungen zum Pi sperren Port 22 einige Minuten. Eine Sitzung offen lassen.
