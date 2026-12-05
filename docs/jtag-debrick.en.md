# Rescue a device over JTAG

[Deutsch](jtag-debrick.md). The last way back when the electribe shows only a white screen or "00" after a broken
update and no update prompt comes. A Raspberry Pi 4 loads a [firmware](glossary.en.md#firmware) into [RAM](glossary.en.md#ram) through the [JTAG](glossary.en.md#jtag) header J9 and starts
it; then SOFTWARE UPDATE on the device copies the firmware from the card back into [flash](glossary.en.md#flash). Done this way on a red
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
5. **Start.** `cd ~/kuhlers-gelumpe/tools/jtag/rescue && ./debrick.sh`, pick the firmware and say whether the
   electribe is red or blue. The script checks the file is Korg's original for that model. Then do what it says:
   switch the device on (it looks for the wire order), off and on again, wait 45 s. It loads the firmware into RAM,
   reads it back and compares. If anything differs it says "Kabel prüfen (Wackelkontakt?)" (check the wires, loose
   contact?) and starts nothing.
6. **SOFTWARE UPDATE on the device.** Once the firmware runs, press the keys yourself: MENU, EDIT to DATA UTILITY,
   MENU, EDIT to SOFTWARE UPDATE (FACTORY RESET comes just before it), MENU three times. On the last one the device
   asks "Are You Sure ?". Only then does it write flash.

## Easier: from your own computer

Instead of steps 2, 5 and copying to the Pi, everything works from your own computer on the same network. Do step 1,
the card part of step 3 and step 4 first, then run a start script. It asks whether you are on the Pi or on another computer, finds the Pi on the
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
- Never call firmware functions from the debugger with IRQs on, that crashed the device.
- `jt.py disp` and `press2.py` (read the display, keys over JTAG) only know addresses from the Hacktribe build.
  `debrick.sh` therefore does not run them; with Korg's original press the keys on the device.
- If `find-pins.py` finds nothing: check GND, power, J9 not J10. It stops if OpenOCD still runs.
- About ten quick SSH connections to the Pi block port 22 for some minutes. Keep one session open.
