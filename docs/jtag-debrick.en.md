# Rescue a device over JTAG

[Deutsch](jtag-debrick.md). The last way back when the electribe shows only a white screen or "00" after a broken
update and no update prompt comes. A Raspberry Pi 4 loads a [firmware](glossary.en.md#firmware) into [RAM](glossary.en.md#ram) through the [JTAG](glossary.en.md#jtag) header J9 and starts
it; then SOFTWARE UPDATE on the device copies the firmware from the card back into [flash](glossary.en.md#flash). Done this way on a red
electribe on 13.11.2026 (**measured**). The scripts are in `tools/jtag/rescue/`, details in their
[README](../tools/jtag/rescue/README.md).

The scripts never write flash. Power off and on undoes everything. Only SOFTWARE UPDATE at the end writes, and the
device asks first.

## What you need

- Raspberry Pi 4 with power supply and SD card
- 6 jumper wires (female), better with a 330 ohm resistor in each of the 5 signal wires
- a firmware: the `SYSTEM.VSB` that ran before the fault, or a fresh build on the device's `ORIGINAL.BIN`; plus an
  SD card with a good `SYSTEM.VSB` in the right folder ([rescue](rettung.md))
- instead of the Pi, a CH347 adapter works with `tools/jtag/e2-xpack.cfg` (without the automatic part below)

## Steps

1. **Prepare the Pi.** Write Raspberry Pi OS to an SD card with Raspberry Pi Imager. In the Imager settings switch
   on SSH and set a user name and password. Start the Pi and connect from your computer:
   `ssh <name>@raspberrypi.local`.
2. **Get the scripts.** On the Pi, type this one line:

   ```bash
   curl -fsSL https://raw.githubusercontent.com/KuhlerBuhler/kuhlers-gelumpe/main/tools/jtag/rescue/setup-pi.sh | bash
   ```

   It installs OpenOCD and puts the scripts into `~/kuhlers-gelumpe`. Running it again does no harm.
   Until this is on `main`: `curl -fsSL https://raw.githubusercontent.com/KuhlerBuhler/kuhlers-gelumpe/feat/jtag-auto-pins/tools/jtag/rescue/setup-pi.sh | GELUMPE_BRANCH=feat/jtag-auto-pins bash`.
3. **Copy the firmware.** Copy the `SYSTEM.VSB` into `~/kuhlers-gelumpe/tools/jtag/rescue/firmware/` on the Pi,
   for example from your computer with `scp SYSTEM.VSB <name>@raspberrypi.local:kuhlers-gelumpe/tools/jtag/rescue/firmware/`.
4. **Connect the wires.** Device off, power supply out, open the case. Find J9: photos in `tools/jtag/photos/`
   (`j9-markiert.jpg`), silk print GND TMS TCK TRST TDI TDO. **J10 is the DSP, never connect it.**
   GND of J9 to pin 39 of the Pi, the only wire that has to be right. The other 5 wires onto Pi pins 23, 29, 31,
   33 and 37 in **any order**. Plugged is enough, soldered holds better.
5. **Start.** `cd ~/kuhlers-gelumpe/tools/jtag/rescue && ./debrick.sh`, pick the firmware, then do what the
   script says: switch the device on (it looks for the wire order), off and on again, wait 45 s. Then it shows the
   display and asks for keys up to SOFTWARE UPDATE. The last MENU writes flash.

## Easier: from your own computer

Instead of steps 2, 3 and 5 on the Pi, everything works from your own computer on the same network. Do steps 1 and
4 first, then run a start script. It asks whether you are on the Pi or on another computer, finds the Pi on the
network, asks for the user name and the `SYSTEM.VSB`, copies it over, sets up the Pi and starts the rescue. You see
everything the Pi prints right away.

- **Windows 10/11**: open PowerShell and type:

  ```powershell
  irm https://raw.githubusercontent.com/KuhlerBuhler/kuhlers-gelumpe/main/tools/jtag/rescue/start.ps1 | iex
  ```

  Or download `start.bat` and double-click it. You pick the firmware in a file window. The Pi password is asked
  twice.
- **Mac and Linux**: open Terminal and type:

  ```bash
  curl -fsSL https://raw.githubusercontent.com/KuhlerBuhler/kuhlers-gelumpe/main/tools/jtag/rescue/start.sh -o start.sh && bash start.sh
  ```

  Drag the `SYSTEM.VSB` into the window when it asks for the path. The Pi password is asked once.

If the script finds no Pi, it asks for its address (your router shows it). `--dry-run` (Mac/Linux) or
`$env:GELUMPE_DRY = "1"` (Windows) only sets up and stops before the device.

## Pitfalls

- Display shows "00": the firmware waits for the panel. Check cable C272 to the panel board (it sat crooked on 13.11.).
- BLECH 1.4.6 switches off when the key is held 5 s at start. That needs a RAM patch through `PATCH=...` (README).
  Other builds have it elsewhere or not at all.
- Never call firmware functions from the debugger with IRQs on, that crashed the device. `press2.py` goes through a
  stub for this reason.
- Addresses in `jt.py` and `press2.py` come from the Hacktribe build. Check them first on Korg's original.
- If `find-pins.py` finds nothing: check GND, power, J9 not J10. It stops if OpenOCD still runs.
- About ten quick SSH connections to the Pi block port 22 for some minutes. Keep one session open.
