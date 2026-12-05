#!/bin/bash
# Prepares a Raspberry Pi 4 for the electribe JTAG rescue. Safe to run again. Touches no device.
#   curl -fsSL https://raw.githubusercontent.com/KuhlerBuhler/kuhlers-gelumpe/main/tools/jtag/rescue/setup-pi.sh | bash
set -euo pipefail
REPO=https://github.com/KuhlerBuhler/kuhlers-gelumpe.git
DIR=${GELUMPE_DIR:-$HOME/kuhlers-gelumpe}
BRANCH=${GELUMPE_BRANCH:-main}

model=$(tr -d '\0' < /proc/device-tree/model 2>/dev/null || true)
case "$model" in
  *"Raspberry Pi 4"*) echo "Found: $model" ;;
  *"Raspberry Pi"*) echo "Warning: $model. The scripts are made for a Raspberry Pi 4 and may not work here." ;;
  *) echo "This is not a Raspberry Pi. Run this script on the Pi." >&2; exit 1 ;;
esac

echo "Installing OpenOCD, git and Python (needs your password once)..."
sudo apt-get update -qq
sudo apt-get install -y -qq openocd git python3
command -v pinctrl >/dev/null || sudo apt-get install -y -qq raspi-utils || true
command -v pinctrl >/dev/null || { echo "pinctrl is missing. Update Raspberry Pi OS (Bookworm or newer)." >&2; exit 1; }

if [ -d "$DIR/.git" ]; then
  echo "Updating $DIR"
  git -C "$DIR" pull --ff-only -q
else
  echo "Downloading the scripts to $DIR"
  git clone -q --depth 1 --branch "$BRANCH" "$REPO" "$DIR"
fi

adapters=$(openocd -c "adapter list" -c shutdown 2>&1 || true)  # no grep -q in a pipe: pipefail would see SIGPIPE
if [[ $adapters != *bcm2835gpio* ]]; then
  echo "This OpenOCD has no bcm2835gpio driver, it cannot use the Pi pins." >&2; exit 1
fi
mkdir -p "$DIR/tools/jtag/rescue/firmware"

cat <<MSG

Ready. Next:
  1. Copy the SYSTEM.VSB into $DIR/tools/jtag/rescue/firmware/
  2. Wires, device switched off:
       J9 GND  ->  Pi pin 39 (ground)          this one must be right
       the other 5 J9 wires (TMS TCK TRST TDI TDO)
               ->  Pi pins 23, 29, 31, 33, 37  in any order
     Use J9 only. J10 is the DSP, never connect it.
  3. Start:
       cd $DIR/tools/jtag/rescue && ./debrick.sh
MSG
