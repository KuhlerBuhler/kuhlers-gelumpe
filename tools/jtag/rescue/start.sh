#!/bin/bash
# Start the electribe JTAG rescue from the Pi itself or from a Mac or Linux computer on the same network.
#   curl -fsSL https://raw.githubusercontent.com/KuhlerBuhler/kuhlers-gelumpe/main/tools/jtag/rescue/start.sh -o start.sh && bash start.sh
# --dry-run: find the Pi, copy and set up, but stop before debrick.sh touches the device.
# started with sh (dash, or bash in POSIX mode on macOS): rerun under bash
if [ -z "${BASH_VERSION:-}" ] || shopt -oq posix 2>/dev/null; then exec bash "$0" "$@"; fi
set -euo pipefail
BRANCH=${GELUMPE_BRANCH:-main}
RAW=https://raw.githubusercontent.com/KuhlerBuhler/kuhlers-gelumpe/$BRANCH/tools/jtag/rescue
DRY=0; [ "${1:-}" = --dry-run ] && DRY=1
PI_MACS='^(b8:27:eb|dc:a6:32|e4:5f:01|28:cd:c1|d8:3a:dd|2c:cf:67)'

clean_path() {  # a dragged or pasted path: spaces, quotes, backslash escapes, stray chars before a quote
  local p=$1 q
  p=${p#"${p%%[![:space:]]*}"}; p=${p%"${p##*[![:space:]]}"}
  for q in '"' "'"; do
    case $p in *"$q"*"$q"*) p=${p#*"$q"}; p=${p%"$q"*} ;; esac
  done
  case $p in *'\'*) p=$(printf '%s' "$p" | sed 's/\\\(.\)/\1/g') ;; esac
  # shellcheck disable=SC2088  # matches a typed literal ~/ on purpose
  case $p in "~/"*) p=$HOME/${p#"~/"} ;; esac
  printf '%s\n' "$p"
}
ask() {  # reads the terminal even when the script itself came through a pipe
  local a=""
  if [ ! -t 0 ] && { : < /dev/tty; } 2>/dev/null; then read -rp "$1 " a < /dev/tty; else read -rp "$1 " a || true; fi
  echo "${a:-$2}"
}

run_on_pi() {
  echo "Richte diesen Pi ein..."
  curl -fsSL "$RAW/setup-pi.sh" | GELUMPE_BRANCH=$BRANCH bash
  [ $DRY = 1 ] && { echo "Probelauf: Ich höre vor debrick.sh auf."; exit 0; }
  cd ~/kuhlers-gelumpe/tools/jtag/rescue && exec ./debrick.sh
}

norm_mac() {  # 2c:cf:67:a:b:c -> 2c:cf:67:0a:0b:0c (macOS drops leading zeros)
  awk -F: '{for (i = 1; i <= NF; i++) printf "%s%02s", (i > 1 ? ":" : ""), $i; print ""}' <<< "$1" | tr ' ' 0
}

open22() {
  if [ "$(uname)" = Darwin ]; then nc -z -G 3 "$1" 22; else nc -z -w 3 "$1" 22; fi >/dev/null 2>&1
}

find_pis() {  # raspberrypi.local, else every host with a Raspberry Pi MAC prefix; port 22 checked once per candidate
  # least-code: the Pi blocks port 22 for minutes after ~10 quick connects, so the sweep pings instead of probing SSH
  local ip net cand
  ip=$(ping -c 1 -t 2 raspberrypi.local 2>/dev/null | grep -Eo '\(([0-9]+\.){3}[0-9]+\)' | tr -d '()' | head -1 || true)
  [ -z "$ip" ] && ip=$( (getent ahostsv4 raspberrypi.local 2>/dev/null || dscacheutil -q host -a name raspberrypi.local 2>/dev/null) \
        | grep -Eo '([0-9]+\.){3}[0-9]+' | head -1 || true)
  [ -n "$ip" ] && open22 "$ip" && echo "$ip"  # no early return: two Pis can both be called raspberrypi
  net=$( (ip route get 1.1.1.1 2>/dev/null | grep -Eo 'src [0-9.]+' | cut -d' ' -f2) \
         || ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || true)
  [ -n "$net" ] || return 0
  net=${net%.*}
  echo "Suche den Raspberry Pi im Netz $net.0/24 (ein paar Sekunden)..." >&2
  for i in $(seq 1 254); do ping -c 1 -W 1 "$net.$i" >/dev/null 2>&1 & done
  wait
  cand=$( { arp -an 2>/dev/null | awk '{gsub(/[()]/, "", $2); print $2, $4}'
            ip neigh 2>/dev/null | awk '{for (i = 1; i < NF; i++) if ($i == "lladdr") print $1, $(i + 1)}'; } \
    | while read -r ipp mac; do norm_mac "$mac" | grep -Eqi "$PI_MACS" && echo "$ipp"; done | sort -u || true)
  for ip in $cand; do if open22 "$ip"; then echo "$ip"; fi; done
  return 0
}

pick_pi() {
  local hits=() h
  while read -r h; do [ -n "$h" ] && hits+=("$h"); done < <(find_pis | sort -u)  # no mapfile: macOS ships bash 3.2
  if [ ${#hits[@]} -eq 1 ]; then echo "Raspberry Pi gefunden: ${hits[0]}" >&2; echo "${hits[0]}"; return; fi
  if [ ${#hits[@]} -gt 1 ]; then
    echo "Mehrere Raspberry Pis gefunden:" >&2
    for i in "${!hits[@]}"; do echo "  $((i + 1))) ${hits[$i]}" >&2; done
    echo "${hits[$(( $(ask "Welcher? (Nummer)" 1) - 1 ))]}"; return
  fi
  ask "Kein Raspberry Pi gefunden. Gib seine Adresse ein (steht im Router, z. B. 192.168.1.50):" ""
}

run_remote() {
  local host user vsb ctl
  host=$(pick_pi); [ -n "$host" ] || { echo "Keine Adresse, ich höre auf."; exit 1; }
  user=$(ask "Benutzername auf dem Pi [pi]:" pi)
  vsb=$(ask "Korgs Original-SYSTEM.VSB für dein Modell (Datei einfach ins Fenster ziehen):" "")
  vsb=$(clean_path "$vsb")
  [ -f "$vsb" ] || { echo "Datei nicht gefunden: $vsb"; exit 1; }
  [ "$(wc -c < "$vsb" | tr -d ' ')" = 2097408 ] || {
    echo "Das ist keine SYSTEM.VSB (falsche Größe). Lade Korgs Original-Firmware für dein Modell herunter."; exit 1; }
  ctl=$(mktemp -u /tmp/gelumpe-ssh-XXXX)
  local opts=(-o ControlMaster=auto -o ControlPath="$ctl" -o ControlPersist=10m)
  # GELUMPE_SSH_KEY: optional key file instead of the password
  [ -n "${GELUMPE_SSH_KEY:-}" ] && opts+=(-i "$GELUMPE_SSH_KEY")
  trap 'ssh "${opts[@]}" -O exit "$user@$host" 2>/dev/null || true' EXIT
  echo "Verbinde mit $user@$host (fragt einmal nach dem Pi-Passwort)..."
  ssh "${opts[@]}" "$user@$host" "mkdir -p ~/gelumpe-upload"
  scp "${opts[@]}" "$vsb" "$user@$host:gelumpe-upload/SYSTEM.VSB"
  ssh "${opts[@]}" "$user@$host" "curl -fsSL $RAW/setup-pi.sh | GELUMPE_BRANCH=$BRANCH bash \
    && mv ~/gelumpe-upload/SYSTEM.VSB ~/kuhlers-gelumpe/tools/jtag/rescue/firmware/SYSTEM.VSB"
  [ $DRY = 1 ] && { echo "Probelauf: Ich höre vor debrick.sh auf."; exit 0; }
  ssh -t "${opts[@]}" "$user@$host" "cd ~/kuhlers-gelumpe/tools/jtag/rescue && ./debrick.sh firmware/SYSTEM.VSB"  # debrick.sh checks Korg 2.02 and the model
}

if grep -qs "Raspberry Pi" /proc/device-tree/model; then
  answer=$(ask "Ist das der Raspberry Pi, an dem die Electribe hängt? [J/n]" y)
else
  answer=$(ask "Bist du gerade auf dem Raspberry Pi (j) oder auf einem anderen Computer (n)? [j/N]" n)
fi
case "$answer" in
  [yYjJ]*) run_on_pi ;;
  *) run_remote ;;
esac
