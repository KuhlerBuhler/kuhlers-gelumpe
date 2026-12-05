#!/bin/bash
# One-stop debrick on a Raspberry Pi 4: find the wire order, load a firmware into RAM, show the display,
# then walk to SOFTWARE UPDATE with the panel keys.
# Usage: ./debrick.sh [image.bin | SYSTEM.VSB]     without an argument it offers the files in ./firmware/
# Nothing here writes flash. Only SOFTWARE UPDATE on the device does, and that step asks first.
set -u
cd "$(dirname "$0")" || exit 1

pick_firmware() {
  local files=() f i
  for f in firmware/*.bin firmware/*.VSB firmware/*.vsb *.bin; do [ -f "$f" ] && files+=("$f"); done
  [ ${#files[@]} -gt 0 ] || { echo "no firmware: put a .bin or SYSTEM.VSB into $(pwd)/firmware/" >&2; exit 1; }
  echo "Firmware:" >&2
  for i in "${!files[@]}"; do echo "  $((i + 1))) ${files[$i]}" >&2; done
  read -rp "number: " i
  echo "${files[$((i - 1))]:?invalid choice}"
}

FW=${1:-$(pick_firmware)}
[ -f "$FW" ] || { echo "not found: $FW"; exit 1; }
size=$(stat -c %s "$FW")
if [ "$size" = 2097408 ]; then  # SYSTEM.VSB: 0x100 byte header in front of the 0x200000 byte image
  tail -c +257 "$FW" > /tmp/debrick-image.bin; FW=/tmp/debrick-image.bin; size=2097152
fi
[ "$size" = 2097152 ] || { echo "image must be 0x200000 bytes, $FW has $size"; exit 1; }

echo "1/4 Switch the electribe ON now. Looking for the wire order..."
sudo python3 find-pins.py --out found.cfg --wait 120 || exit 1
export CFG=found.cfg

echo "2/4 Now switch the electribe OFF and ON again. The firmware loads 45 s after power on."
./late.sh "$FW" || exit 1

echo "3/4 Display:"
sleep 8
python3 jt.py disp

cat <<'EOF'
4/4 SOFTWARE UPDATE. The SD card needs a good SYSTEM.VSB in the right folder.
Path on the device: MENU, LEFT until DATA UTILITY, MENU, RIGHT until SOFTWARE UPDATE
(FACTORY RESET comes just before it), then MENU, MENU, MENU.
Type keys one by one (menu, left, right, exit, write), Enter shows the display, q quits.
The last MENU on "Are You Sure ?" starts the flash write; that is your call.
EOF
python3 press2.py install show
while read -rp "key: " k; do
  case "$k" in
    q) break ;;
    "") python3 press2.py show ;;
    menu|left|right|exit|write) python3 press2.py "$k" ;;
    *) echo "unknown key" ;;
  esac
done
