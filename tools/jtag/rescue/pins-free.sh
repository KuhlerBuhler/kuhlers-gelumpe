#!/bin/bash
# Usage: ./pins-free.sh <gpio>...  Exit 1 if gpioinfo shows a pin taken; /dev/gpiomem users hide their pins: warn only.
busy=0
if command -v gpioinfo >/dev/null; then
  for p in "$@"; do
    l=$(gpioinfo gpiochip0 2>/dev/null | grep -E "^[[:space:]]*line[[:space:]]+$p:" | grep -E '\[used\]|consumer=')
    [ -n "$l" ] && { echo "GPIO$p ist schon belegt:$(sed 's/[[:space:]]\+/ /g' <<< "$l")"; busy=1; }
  done
fi
others=$(for pid in $(sudo fuser /dev/gpiomem* 2>/dev/null); do
  [ "$pid" = $$ ] || ps -o args= -p "$pid"
done | grep -v openocd | sort -u)
if [ -n "$others" ]; then
  echo "Achtung: Diese Programme greifen auf GPIO-Pins des Pi zu:"
  sed 's/^/  /' <<< "$others"
  echo "Benutzt eins davon dieselben Pins wie die JTAG-Kabel, stört es die Rettung. Dann vorher beenden"
  echo "(läuft es unter pm2: sudo pm2 stop <name>)."
fi
[ $busy = 0 ] || echo "Erst das Programm auf diesen Pins beenden, dann nochmal starten."
exit $busy
