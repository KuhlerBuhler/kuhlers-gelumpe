#!/bin/bash
# Prepares a Raspberry Pi 4 for the electribe JTAG rescue. Safe to run again. Touches no device.
#   curl -fsSL https://raw.githubusercontent.com/KuhlerBuhler/kuhlers-gelumpe/main/tools/jtag/rescue/setup-pi.sh | bash
set -euo pipefail
REPO=https://github.com/KuhlerBuhler/kuhlers-gelumpe.git
DIR=${GELUMPE_DIR:-$HOME/kuhlers-gelumpe}
BRANCH=${GELUMPE_BRANCH:-main}

model=$(tr -d '\0' < /proc/device-tree/model 2>/dev/null || true)
case "$model" in
  *"Raspberry Pi 4"*) echo "Gefunden: $model" ;;
  *"Raspberry Pi"*) echo "Achtung: $model. Die Skripte sind für einen Raspberry Pi 4 gemacht, hier gehen sie vielleicht nicht." ;;
  *) echo "Das ist kein Raspberry Pi. Starte dieses Skript auf dem Pi." >&2; exit 1 ;;
esac

echo "Installiere OpenOCD, git und Python (fragt einmal nach deinem Passwort)..."
sudo apt-get update -qq
sudo apt-get install -y -qq openocd git python3
command -v pinctrl >/dev/null || sudo apt-get install -y -qq raspi-utils || true
command -v pinctrl >/dev/null || { echo "pinctrl fehlt. Raspberry Pi OS aktualisieren (Bookworm oder neuer)." >&2; exit 1; }

if [ -d "$DIR/.git" ]; then
  echo "Aktualisiere $DIR"
  git -C "$DIR" pull --ff-only -q
else
  echo "Lade die Skripte nach $DIR"
  git clone -q --depth 1 --branch "$BRANCH" "$REPO" "$DIR"
fi

adapters=$(openocd -c "adapter list" -c shutdown 2>&1 || true)  # no grep -q in a pipe: pipefail would see SIGPIPE
if [[ $adapters != *bcm2835gpio* ]]; then
  echo "Dieses OpenOCD hat keinen bcm2835gpio-Treiber und kann die Pi-Pins nicht nutzen." >&2; exit 1
fi
mkdir -p "$DIR/tools/jtag/rescue/firmware"

cat <<MSG

Fertig. Weiter:
  1. Korgs Original-SYSTEM.VSB für dein Modell nach $DIR/tools/jtag/rescue/firmware/ kopieren
     (dieselbe Datei muss auch auf der SD-Karte der Electribe liegen)
  2. Kabel, Gerät aus:
       J9 GND  ->  Pi-Pin 39 (Masse)           dieses Kabel muss stimmen
       die anderen 5 Kabel von J9 (TMS TCK TRST TDI TDO)
               ->  Pi-Pins 23, 29, 31, 33, 37  in beliebiger Reihenfolge
     Nur J9 nehmen. J10 ist der DSP, nie anschließen.
  3. Starten:
       cd $DIR/tools/jtag/rescue && ./debrick.sh
MSG
