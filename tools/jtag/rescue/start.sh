#!/bin/bash
# Start the electribe JTAG rescue from the Pi itself or from a Mac or Linux computer on the same network.
#   curl -fsSL https://raw.githubusercontent.com/KuhlerBuhler/kuhlers-gelumpe/main/tools/jtag/rescue/start.sh -o start.sh && bash start.sh
# --dry-run: find the Pi, copy and set up, but stop before debrick.sh touches the device.
set -euo pipefail
BRANCH=${GELUMPE_BRANCH:-main}
RAW=https://raw.githubusercontent.com/KuhlerBuhler/kuhlers-gelumpe/$BRANCH/tools/jtag/rescue
DRY=0; [ "${1:-}" = --dry-run ] && DRY=1
PI_MACS='^(b8:27:eb|dc:a6:32|e4:5f:01|28:cd:c1|d8:3a:dd|2c:cf:67)'

ask() {  # reads the terminal even when the script itself came through a pipe
  local a=""
  if [ ! -t 0 ] && { : < /dev/tty; } 2>/dev/null; then read -rp "$1 " a < /dev/tty; else read -rp "$1 " a || true; fi
  echo "${a:-$2}"
}

run_on_pi() {
  echo "Setting up this Pi..."
  curl -fsSL "$RAW/setup-pi.sh" | GELUMPE_BRANCH=$BRANCH bash
  [ $DRY = 1 ] && { echo "Dry run: stopping before debrick.sh."; exit 0; }
  cd ~/kuhlers-gelumpe/tools/jtag/rescue && exec ./debrick.sh
}

norm_mac() {  # 2c:cf:67:a:b:c -> 2c:cf:67:0a:0b:0c (macOS drops leading zeros)
  awk -F: '{for (i = 1; i <= NF; i++) printf "%s%02s", (i > 1 ? ":" : ""), $i; print ""}' <<< "$1" | tr ' ' 0
}

open22() {
  if [ "$(uname)" = Darwin ]; then nc -z -G 1 "$1" 22; else nc -z -w 1 "$1" 22; fi >/dev/null 2>&1
}

find_pis() {  # raspberrypi.local plus every host with SSH open and a Raspberry Pi MAC prefix
  local ip net
  ip=$( (getent hosts raspberrypi.local 2>/dev/null || dscacheutil -q host -a name raspberrypi.local 2>/dev/null) \
        | grep -Eo '([0-9]+\.){3}[0-9]+' | head -1 || true)
  [ -n "$ip" ] && open22 "$ip" && echo "$ip"
  net=$( (ip route get 1.1.1.1 2>/dev/null | grep -Eo 'src [0-9.]+' | cut -d' ' -f2) \
         || ipconfig getifaddr en0 2>/dev/null || true)
  [ -n "$net" ] || return 0
  net=${net%.*}
  echo "Searching the network $net.0/24 for a Raspberry Pi (a few seconds)..." >&2
  for i in $(seq 1 254); do (open22 "$net.$i" && echo "$net.$i") & done > /tmp/gelumpe-ssh-hosts
  wait
  arp -an 2>/dev/null | while read -r _ ipp _ mac _; do
    ipp=${ipp//[()]/}
    grep -qx "$ipp" /tmp/gelumpe-ssh-hosts && norm_mac "$mac" | grep -Eqi "$PI_MACS" && echo "$ipp"
  done
  return 0
}

pick_pi() {
  local hits=() h
  while read -r h; do [ -n "$h" ] && hits+=("$h"); done < <(find_pis | sort -u)  # no mapfile: macOS ships bash 3.2
  if [ ${#hits[@]} -eq 1 ]; then echo "Found a Raspberry Pi at ${hits[0]}" >&2; echo "${hits[0]}"; return; fi
  if [ ${#hits[@]} -gt 1 ]; then
    echo "Found several Raspberry Pis:" >&2
    for i in "${!hits[@]}"; do echo "  $((i + 1))) ${hits[$i]}" >&2; done
    echo "${hits[$(( $(ask "Which one? (number)" 1) - 1 ))]}"; return
  fi
  ask "No Raspberry Pi found. Type its address (for example 192.168.1.50):" ""
}

run_remote() {
  local host user vsb ctl
  host=$(pick_pi); [ -n "$host" ] || { echo "No address, stopping."; exit 1; }
  user=$(ask "User name on the Pi [pi]:" pi)
  vsb=$(ask "Path to your SYSTEM.VSB (drag the file into this window):" "")
  vsb=${vsb//\'/}; vsb=${vsb%"${vsb##*[![:space:]]}"}
  [ -f "$vsb" ] || { echo "File not found: $vsb"; exit 1; }
  ctl=$(mktemp -u /tmp/gelumpe-ssh-XXXX)
  local opts=(-o ControlMaster=auto -o ControlPath="$ctl" -o ControlPersist=10m)
  # GELUMPE_SSH_KEY: optional key file instead of the password
  [ -n "${GELUMPE_SSH_KEY:-}" ] && opts+=(-i "$GELUMPE_SSH_KEY")
  trap 'ssh "${opts[@]}" -O exit "$user@$host" 2>/dev/null || true' EXIT
  echo "Connecting to $user@$host (it may ask for the Pi password once)..."
  ssh "${opts[@]}" "$user@$host" "mkdir -p ~/gelumpe-upload"
  scp "${opts[@]}" "$vsb" "$user@$host:gelumpe-upload/SYSTEM.VSB"
  ssh "${opts[@]}" "$user@$host" "curl -fsSL $RAW/setup-pi.sh | GELUMPE_BRANCH=$BRANCH bash \
    && mv ~/gelumpe-upload/SYSTEM.VSB ~/kuhlers-gelumpe/tools/jtag/rescue/firmware/SYSTEM.VSB"
  [ $DRY = 1 ] && { echo "Dry run: stopping before debrick.sh."; exit 0; }
  ssh -t "${opts[@]}" "$user@$host" "cd ~/kuhlers-gelumpe/tools/jtag/rescue && ./debrick.sh firmware/SYSTEM.VSB"
}

if grep -qs "Raspberry Pi" /proc/device-tree/model; then
  answer=$(ask "Is this the Raspberry Pi the electribe is connected to? [Y/n]" y)
else
  answer=$(ask "Are you on the Raspberry Pi right now (y), or on another computer (n)? [y/N]" n)
fi
case "$answer" in
  [yYjJ]*) run_on_pi ;;
  *) run_remote ;;
esac
