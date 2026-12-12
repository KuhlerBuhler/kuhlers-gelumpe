#!/bin/bash
# Halt the running (broken) firmware after the factory boot loader is done, load <image.bin> into RAM and start it
# with the boot loader's MMU state. Usage: ./rescue.sh <image.bin> [kHz]
# PATCH="addr=word addr=word" writes words into the loaded image before the start (see README).
cd "$(dirname "$0")" || exit 1
IMAGE=$(realpath "${1:?usage: rescue.sh <image.bin> [kHz]}")
sudo pkill openocd; sleep 1
trap '[ $? = 0 ] || sudo pkill openocd' EXIT  # a failed run must not leave OpenOCD on the pins: find-pins.py refuses then
# shellcheck disable=SC2024 # the log belongs to the user on purpose
(sudo nohup openocd -s .. -f "${CFG:-pi4.cfg}" -c "adapter speed ${2:-1000}; init" > oocd.log 2>&1 &); sleep 3
grep -q "Examination succeed" oocd.log || { echo "Keine Verbindung zur CPU: sitzt das GND-Kabel auf J9? Ist das Gerät eingeschaltet? J9, nicht J10."; tail -3 oocd.log; exit 1; }
python3 oc.py "capture halt" > h.txt
ttb=$(python3 oc.py "capture {arm mrc 15 0 2 0 0}" | grep -o "0x[0-9a-f]*"); echo TTB $ttb
if [ "$ttb" != 0x8001c000 ]; then
  pc=$(python3 oc.py "capture {reg pc}" | grep -o "0x[0-9a-f]*" | tail -1); echo "PC $pc"
  if [ "$ttb" = 0x00000000 ] && [ $((pc)) -ge $((0xfffd0000)) ]; then
    # Still in the boot ROM long after power on: it hangs. Keep one set of readings for the bug report, then reset the
    # chip with Timer64P1 as watchdog (stop, count 0, short period, run on halt, watchdog mode, arm with the two keys).
    # least-code: written from the AM1808 TRM, not yet seen on a device; late.sh retries after it.
    if [ ! -d rom-hang ]; then
      mkdir rom-hang
      python3 oc.py "capture {reg}" > rom-hang/regs.txt
      python3 oc.py "capture {dump_image $(pwd)/rom-hang/rom.bin 0xfffd0000 0x10000}" > /dev/null
      echo "Messwerte für einen Fehlerbericht liegen in $(pwd)/rom-hang"
    fi
    python3 oc.py "capture {mww 0x01c21024 0}" "capture {mww 0x01c21010 0}" "capture {mww 0x01c21014 0}" \
      "capture {mww 0x01c21018 0x100000}" "capture {mww 0x01c2101c 0}" "capture {mww 0x01c21004 1}" \
      "capture {mww 0x01c21024 0xb}" "capture {mww 0x01c21028 0xa5c64000}" "capture {mww 0x01c21028 0xda7e4000}" \
      "capture resume" > /dev/null
    echo "Die CPU hängt im Boot-ROM. Ich habe sie neu gestartet."
    exit 5
  fi
  echo "Der Bootloader ist noch nicht fertig."; python3 oc.py "capture resume"; exit 2
fi
python3 oc.py "capture {arm mcr 15 0 1 0 0 0x50078}" | grep -v "^$"
# Load and read back in 64 KiB pieces, so the user sees how far it is: 2 MiB take minutes.
size=$(wc -c < "$IMAGE" | tr -d " ")
CHUNK=65536
steps=$(( (size + CHUNK - 1) / CHUNK ))
progress() {  # <label> <done>: one line, rewritten in place, with the time left
  local el=$((SECONDS - t0)) left=""
  [ "$2" -gt 0 ] && left=", noch ca. $(( (el * (steps - $2) / $2 + 59) / 60 )) min"
  printf '\r%s: %d von %d (%d %%)%s   ' "$1" "$2" "$steps" $((100 * $2 / steps)) "$left"
}
t0=$SECONDS
progress "Lade Firmware" 0
for ((i = 0; i < steps; i++)); do
  addr=$(printf '0x%x' $((0xc0000000 + i * CHUNK)))
  out=$(python3 oc.py "capture {load_image $IMAGE 0xc0000000 bin $addr $CHUNK}")
  if grep -qi "error" <<< "$out" || ! grep -q "downloaded" <<< "$out"; then
    echo; echo "$out" | grep -v "^$" | tail -3
    echo "Verbindung beim Laden verloren. Gerät aus? Kabel? Gerät aus und nochmal starten."
    exit 4
  fi
  progress "Lade Firmware" $((i + 1))
done
echo
# Read the image back before starting it: a loose wire corrupts bits without any other error. dump_image only reads
# memory; verify_image would run a checksum routine on the CPU.
t0=$SECONDS
progress "Prüfe Firmware" 0
for ((i = 0; i < steps; i++)); do
  off=$((i * CHUNK)); len=$((size - off < CHUNK ? size - off : CHUNK))
  rm -f readback.bin
  python3 oc.py "capture {dump_image $(pwd)/readback.bin $(printf '0x%x' $((0xc0000000 + off))) $len}" > /dev/null
  if ! cmp -s readback.bin <(tail -c +$((off + 1)) "$IMAGE" | head -c "$len"); then
    echo; echo "Die Firmware kam nicht fehlerfrei im Speicher an. Kabel prüfen (Wackelkontakt?), Gerät aus und nochmal starten."
    exit 3
  fi
  progress "Prüfe Firmware" $((i + 1))
done
echo
echo "Firmware im Speicher geprüft: fehlerfrei."
cmds=()
for p in $PATCH; do cmds+=("capture {mww ${p%=*} ${p#*=}}" "capture {mdw ${p%=*} 1}"); done
cmds+=("capture {mdw 0xc0000000 2}" "capture {arm mcr 15 0 7 7 0 0}" "capture {arm mcr 15 0 8 7 0 0}"
  "capture {arm mcr 15 0 1 0 0 0x5107d}" "capture {reg cpsr 0x1d3}" "capture {reg pc 0xc0000000}" "capture resume")
python3 oc.py "${cmds[@]}" | grep -v "^$"
echo "Die Firmware startet. Sobald unten am Gerät die LEDs leuchten, kannst du den Einschaltknopf loslassen."
