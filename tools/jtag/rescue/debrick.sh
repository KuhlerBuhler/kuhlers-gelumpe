#!/bin/bash
# One-stop debrick on a Raspberry Pi 4 with Korg's original firmware: check the file, find the wire order, load the
# image into RAM, verify it, start it, then press the keys to SOFTWARE UPDATE over JTAG (press2.py) and show the display
# here, so the device may lie upside down. Then it presses the yes on its own: the device writes the flash.
# Usage: ./debrick.sh [SYSTEM.VSB]     without an argument it offers the files in ./firmware/
# Nothing here writes flash. Only SOFTWARE UPDATE on the device does, and that step asks first.
set -u
cd "$(dirname "$0")" || exit 1

pick_firmware() {
  local files=() f i
  for f in firmware/*.VSB firmware/*.vsb; do [ -f "$f" ] && files+=("$f"); done
  [ ${#files[@]} -gt 0 ] || { echo "Keine Firmware gefunden: lege Korgs SYSTEM.VSB in $(pwd)/firmware/" >&2; exit 1; }
  echo "Welche Firmware?" >&2
  for i in "${!files[@]}"; do echo "  $((i + 1))) ${files[$i]}" >&2; done
  read -rp "Nummer: " i
  echo "${files[$((i - 1))]:?Ungültige Wahl}"
}

FW=${1:-$(pick_firmware)}
[ -f "$FW" ] || { echo "Datei nicht gefunden: $FW"; exit 1; }
read -rp "Welche Electribe liegt vor dir? rot (Sampler) oder blau (Electribe 2)? [rot/blau] " color
case "$color" in b*|B*) model=blue ;; *) model=red ;; esac
# Korg's 2.02 turns the device off when the power key is held about 2 s once it runs. The rescue needs the key held
# until then, so it makes the power-off handler (message 0x18, CommandTask) return at once: "bx lr" at its first word.
# Checked in the emulator on Korg's original red and blue: stock off after 1.07 s, patched still on after 5 s.
case $model in blue) export PATCH=0xc0034b34=0xe12fff1e ;; *) export PATCH=0xc0038a54=0xe12fff1e ;; esac
python3 check-vsb.py "$FW" "$model" || exit 1
tail -c +257 "$FW" > /tmp/debrick-image.bin  # the image without the 0x100 byte VSB head

echo
./pins-free.sh 11 5 6 13 26 || exit 1  # find-pins.py PINS
echo "1/3 Schalte die Electribe jetzt EIN. Ich suche die Kabelreihenfolge..."
sudo python3 find-pins.py --out found.cfg --wait 120 || exit 1
export CFG=found.cfg

echo
echo "2/3 Schalte die Electribe AUS und wieder EIN. Sobald der Bootloader fertig ist (ab 10 Sekunden), lade ich die Firmware."
echo "    Halte den Einschaltknopf gedrückt, bis unten am Gerät die LEDs leuchten. Dann kannst du loslassen."
./late.sh /tmp/debrick-image.bin || exit 1

echo
echo "3/3 Die Firmware läuft jetzt im Arbeitsspeicher. Ich drücke die Tasten bis SOFTWARE UPDATE."
echo "    Die SD-Karte mit der SYSTEM.VSB muss im Gerät stecken."
python3 press2.py --model "$model" update; rc=$?
[ $rc = 3 ] && exit 1  # stuck on the start screen: press2.py said to check the panel cable, keys would not help
if [ $rc = 0 ]; then
  # No question here: the person may stand at the device, far from the keyboard, and wants the rescue anyway.
  # check-vsb.py allowed only Korg's original for this model, and rescue.sh read the RAM image back.
  echo
  echo "Das Display zeigt \"SOFTWARE UPDATE / Are You Sure ?\". Ich drücke jetzt Ja."
  python3 press2.py --model "$model" confirm
  cat <<'MSG'
Das Gerät schreibt jetzt die Firmware von der SD-Karte in den Flash. NICHT ausschalten, bis das Display
"Please Reboot" zeigt (etwa eine Minute). Mit "python3 press2.py show" siehst du das Display.
Danach Netzteil und Batterien kurz ziehen (der Einschaltknopf schaltet bis dahin nicht aus) und wieder einschalten:
es startet normal.
MSG
  exit 0
fi
cat <<'MSG'

Die Tasten über JTAG haben nicht geklappt. Du kannst es am Gerät selbst machen:
  MENU drücken
  mit EDIT < (links) bis DATA UTILITY blättern, MENU drücken
  einmal EDIT < : SOFTWARE UPDATE (der letzte Eintrag, davor kommt FACTORY RESET)
  dreimal MENU drücken: Versionsanzeige, "Are You Sure ?", Ja
Erst dann schreibt das Gerät die Firmware von der SD-Karte in den Flash. Danach startet es von selbst normal.
Zeigt das Display "00": das Kabel C272 zum Bedienfeld prüfen, dann nochmal starten.
MSG
exit 1
