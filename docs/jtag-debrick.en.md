# Rescue a device over JTAG

[Deutsch](jtag-debrick.md). The last way back when the electribe shows only a white screen or "00" after a broken
update and no update prompt comes. A Raspberry Pi 4 loads a [firmware](glossary.en.md#firmware) into [RAM](glossary.en.md#ram) through the [JTAG](glossary.en.md#jtag) header J9 and starts
it; then SOFTWARE UPDATE copies the firmware from the card back into [flash](glossary.en.md#flash). You press the keys for it on the device, the Pi tells
you which. Done this way on a red
electribe on 13.11.2026 (**measured**). The scripts are in `tools/jtag/rescue/`, details in their
[README](../tools/jtag/rescue/README.md).

The rescue always uses **Korg's original firmware 2.02** for your model, even if Hacktribe or BLECHTRIBE ran
before: afterwards the device runs normally again and you can patch anew. On 13.11. the rescue ran with a Hacktribe
build; the way with Korg's original has not been walked on a device yet (**open**).

The scripts never write flash. Power off and on undoes everything. Only SOFTWARE UPDATE at the end writes, and the
device asks first.

## What you need

- Raspberry Pi 4 with power supply and SD card
- 6 jumper wires (female), better with a 330 ohm resistor in each of the 5 signal wires
- Korg's original `SYSTEM.VSB` 2.02 for **your** model, from Korg's download page: red = Electribe Sampler (e2s),
  blue = Electribe 2 (e2). The two files differ, the scripts check it.
- a card reader for the electribe's SD card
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
   Until this is on `main`: `curl -fsSL https://raw.githubusercontent.com/KuhlerBuhler/kuhlers-gelumpe/develop/tools/jtag/rescue/setup-pi.sh | GELUMPE_BRANCH=develop bash`.
3. **Firmware onto the card and the Pi.** Before opening the case, put the electribe's SD card into the card
   reader and copy Korg's `SYSTEM.VSB` into the folder SOFTWARE UPDATE reads from: red
   `KORG/electribe sampler/System/SYSTEM.VSB`, blue `KORG/electribe/System/SYSTEM.VSB` (paths from the Hacktribe
   docs, see [rescue](rettung.md)). Card back into the device. Copy the same file into
   `~/kuhlers-gelumpe/tools/jtag/rescue/firmware/` on the Pi, for example from your computer with
   `scp SYSTEM.VSB <name>@raspberrypi.local:kuhlers-gelumpe/tools/jtag/rescue/firmware/`.
4. **Connect the wires.** Device off, power supply out, open the case. Find J9: photos in `tools/jtag/photos/`
   (`j9-markiert.jpg`), silk print GND TMS TCK TRST TDI TDO. **J10 is the DSP, never connect it.**
   GND of J9 to pin 39 of the Pi, the only wire that has to be right. The other 5 wires onto Pi pins 23, 29, 31,
   33 and 37 in **any order**. Plugged is enough, soldered holds better.
   Wiring as a picture: [verkabelung-j9-pi4.png](../tools/jtag/photos/verkabelung-j9-pi4.png). Pin numbers count the
   header from pin 1 (square pad), not GPIO numbers.
5. **Start.** `cd ~/kuhlers-gelumpe/tools/jtag/rescue && ./debrick.sh`, pick the firmware and say whether the
   electribe is red or blue. The script checks the file is Korg's original for that model. Then do what it says:
   switch the device on (it looks for the wire order), off and on again, and hold the power key until the LEDs at the bottom light up (or it goes off
   again). From 10 s on it checks whether the boot loader is done and tries up to six times; if the CPU hangs in the
   boot ROM it restarts it. If another program on the Pi uses the same pins (a display script, say), it says so
   first. It loads the firmware into RAM,
   reads it back and compares. If anything differs it says "Kabel prüfen (Wackelkontakt?)" (check the wires, loose
   contact?) and starts nothing.
6. **SOFTWARE UPDATE.** Once the firmware runs, `debrick.sh` tells you the keys and you press them on the device:
   MENU, EDIT < to DATA UTILITY (page 28/29 on the red, 27/28 on the blue), MENU, EDIT < once to SOFTWARE UPDATE (the last entry, FACTORY RESET
   comes before it), then MENU three times (the versions, "Are You Sure ?", yes). The device writes the firmware from
   the card into flash. Plug in the power supply for this, it is the safe way; in the emulator the update also runs on full batteries. Do not switch off until the display shows
   "Please Reboot", then pull mains and batteries briefly and switch on: the rescue disabled Korg's power-off by key in
   RAM, so a long hold does not switch the device off (red `0xc0038a54`, blue `0xc0034b34`, checked in the emulator).
   By hand this worked on the red device (**measured**). The keys over JTAG (`press2.py update`) find DATA UTILITY in
   the [emulator](glossary.en.md#emulator) with Korg's 2.02 red and blue (`tools/emu/jtag_keys_probe.py`,
   **measured**); on the red device they paged past it (**open**, cause unknown).

## Easier: from your own computer

Instead of steps 2, 5 and copying to the Pi, everything works from your own computer on the same network. Do step 1,
the card part of step 3 and step 4 first, then run a start script. It asks whether you are on the Pi or on another computer, finds the Pi on the
network, asks for the user name and the `SYSTEM.VSB`, copies it over, sets up the Pi and starts the rescue. You see
everything the Pi prints right away.

- **Windows 10/11**: open PowerShell and type:

  ```powershell
  irm https://raw.githubusercontent.com/KuhlerBuhler/kuhlers-gelumpe/main/tools/jtag/rescue/start.ps1 | iex
  ```

  Until this is on `main`:

  ```powershell
  $env:GELUMPE_BRANCH = "develop"; irm https://raw.githubusercontent.com/KuhlerBuhler/kuhlers-gelumpe/develop/tools/jtag/rescue/start.ps1 | iex
  ```

  Or, once it is on `main`, download `start.bat` and double-click it. You pick the firmware in a file window. The Pi password is asked
  twice.
- **Mac and Linux**: open Terminal and type:

  ```bash
  curl -fsSL https://raw.githubusercontent.com/KuhlerBuhler/kuhlers-gelumpe/main/tools/jtag/rescue/start.sh -o start.sh && bash start.sh
  ```

  Until this is on `main`:

  ```bash
  curl -fsSL https://raw.githubusercontent.com/KuhlerBuhler/kuhlers-gelumpe/develop/tools/jtag/rescue/start.sh -o start.sh && GELUMPE_BRANCH=develop bash start.sh
  ```

  Drag the `SYSTEM.VSB` into the window when it asks for the path. The Pi password is asked once.

If the script finds no Pi, it asks for its address (your router shows it). `--dry-run` (Mac/Linux) or
`$env:GELUMPE_DRY = "1"` (Windows) only sets up and stops before the device.

## Pitfalls

- Display shows "00": the firmware waits for the panel. Check cable C272 to the panel board (it sat crooked on 13.11.).
- Display stays dark after power on: the CPU hangs in the boot ROM (**measured** on the red, PC `0xFFFD45E0`).
  Switch off, wait 5 s, switch on again.
- BLECH 1.4.6 switches off when the key is held 5 s at start. That needs a RAM patch through `PATCH=...` (README).
  Other builds have it elsewhere or not at all.
- Never call firmware functions from the debugger with IRQs on, that crashed the device.
- `press2.py --model red|blue` knows the addresses of Korg's 2.02 for both colours (the red ones equal Hacktribe's).
  Another firmware in RAM needs its own addresses. `jt.py disp` reads the display only on the red, `press2.py show`
  on both.
- If `find-pins.py` finds nothing: check GND, power, J9 not J10. It stops if OpenOCD still runs.
- About ten quick SSH connections to the Pi block port 22 for some minutes. Keep one session open.
