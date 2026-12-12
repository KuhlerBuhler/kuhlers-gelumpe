#!/bin/bash
# Hold TRST low, wait for a power cycle, then run rescue.sh from 10 s on until the boot loader is done (up to 6 tries).
# Usage: ./late.sh <image.bin>   (PATCH and CFG are passed on; CFG defaults to pi4.cfg)
cd "$(dirname "$0")" || exit 1
IMAGE=$(realpath "${1:?usage: late.sh <image.bin>}")
export CFG=${CFG:-pi4.cfg}
pin() { awk -v n="$1" '$1=="adapter" && $2=="gpio" && $3==n {print $4}' "$CFG"; }
TMS=$(pin tms); TRST=$(pin trst)
./pins-free.sh "$(pin tck)" "$TMS" "$(pin tdi)" "$(pin tdo)" ${TRST:+"$TRST"} || exit 1
sudo pkill openocd; sleep 0.3
sudo pinctrl set "$(pin tms),$(pin tdi),$(pin tck)" ip pn; [ -n "$TRST" ] && sudo pinctrl set "$TRST" op dl
echo "Warte, bis das Gerät aus ist..."; while pinctrl lev "$TMS" | grep -q 1; do sleep 0.05; done
echo "Aus. Jetzt wieder einschalten."; while ! pinctrl lev "$TMS" | grep -q 1; do sleep 0.01; done
echo "Ein ($(date +%T)). Einschaltknopf weiter gedrückt halten, bis unten die LEDs leuchten. Erst 10 Sekunden warten..."
sleep 10
for try in 1 2 3 4 5 6; do
  ./rescue.sh "$IMAGE"
  rc=$?
  case $rc in
    2) wait=5 ;;   # boot loader still running
    5) wait=10 ;;  # hung in the boot ROM, rescue.sh reset the chip
    *) break ;;
  esac
  [ $try = 6 ] && break
  echo "Ich versuche es in $wait Sekunden nochmal ($((try + 1)) von 6)."; sleep $wait
done
case $rc in
  0) ;;
  2|5) echo "Das Gerät kam nicht bis zum Bootloader. Gerät aus- und einschalten, dann nochmal starten." ;;
  *) echo "Rettung abgebrochen (Code $rc)." ;;
esac
exit $rc
