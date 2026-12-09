#!/bin/bash
# Hold TRST low, wait for a power cycle, let ROM and boot loader finish (45 s), then run rescue.sh.
# Usage: ./late.sh <image.bin>   (PATCH and CFG are passed on; CFG defaults to pi4.cfg)
cd "$(dirname "$0")" || exit 1
IMAGE=$(realpath "${1:?usage: late.sh <image.bin>}")
export CFG=${CFG:-pi4.cfg}
pin() { awk -v n="$1" '$1=="adapter" && $2=="gpio" && $3==n {print $4}' "$CFG"; }
TMS=$(pin tms); TRST=$(pin trst)
sudo pkill openocd; sleep 0.3
sudo pinctrl set "$(pin tms),$(pin tdi),$(pin tck)" ip pn; [ -n "$TRST" ] && sudo pinctrl set "$TRST" op dl
echo "Warte, bis das Gerät aus ist..."; while pinctrl lev "$TMS" | grep -q 1; do sleep 0.05; done
echo "Aus. Jetzt wieder einschalten."; while ! pinctrl lev "$TMS" | grep -q 1; do sleep 0.01; done
echo "Ein ($(date +%T)). Einschaltknopf weiter gedrückt halten, bis unten die LEDs leuchten. Erst 45 Sekunden warten..."
for s in 45 40 35 30 25 20 15 10 5; do printf '\r  noch %2d s ' "$s"; sleep 5; done; echo
./rescue.sh "$IMAGE" 500
rc=$?
[ $rc = 0 ] || echo "Rettung abgebrochen (Code $rc)."
exit $rc
