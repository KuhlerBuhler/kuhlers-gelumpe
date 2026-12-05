# Rescue a device over JTAG

[Deutsch](jtag-debrick.md). The last way back when the electribe shows only a white screen or "00" after a broken
update and no update prompt comes. A Raspberry Pi 4 loads a firmware into RAM through the JTAG header J9 and starts
it; then SOFTWARE UPDATE on the device copies the firmware from the card back into flash. Done this way on a red
electribe on 13.11.2026 (**measured**). The scripts are in `tools/jtag/rescue/`, details in their
[README](../tools/jtag/rescue/README.md).

The scripts never write flash. Power off and on undoes everything. Only SOFTWARE UPDATE at the end writes, and the
device asks first.

## What you need

- Raspberry Pi 4 with Raspberry Pi OS, OpenOCD 0.12 (`sudo apt install openocd`), `pinctrl`
- 6 jumper wires (female), better with a 330 ohm resistor in each of the 5 signal wires
- a firmware: the `SYSTEM.VSB` that ran before the fault, or a fresh build on the device's `ORIGINAL.BIN`; plus an
  SD card with a good `SYSTEM.VSB` in the right folder ([rescue](rettung.md))
- instead of the Pi, a CH347 adapter works with `tools/jtag/e2-xpack.cfg` (without the automatic part below)

## Steps

1. Device off, power supply out, open the case.
2. Find J9: photos in `tools/jtag/photos/` (`j9-markiert.jpg`). Silk print GND TMS TCK TRST TDI TDO.
   **J10 is the DSP, do not use it.**
3. GND of J9 to a ground pin of the Pi (pin 39). This is the only wire that has to be right.
4. The other 5 wires onto Pi pins 23, 29, 31, 33 and 37 in **any order**. Plugged is enough, soldered holds better.
5. Put the firmware into `~/debrick/firmware/` on the Pi (`.bin` or `SYSTEM.VSB`), the scripts into `~/debrick`.
6. Run `./debrick.sh`, pick the firmware.
7. Switch the device on when the script says so. It tries all 120 wire orders until the chip answers and writes
   `found.cfg`.
8. Switch the device off and on again when the script says so. Wait 45 s, then the firmware loads.
9. The script shows the display. Type the keys it names until SOFTWARE UPDATE asks. The last MENU writes flash.

## Pitfalls

- Display shows "00": the firmware waits for the panel. Check cable C272 to the panel board (it sat crooked on 13.11.).
- BLECH 1.4.6 switches off when the key is held 5 s at start. That needs a RAM patch through `PATCH=...` (README).
  Other builds have it elsewhere or not at all.
- Never call firmware functions from the debugger with IRQs on, that crashed the device. `press2.py` goes through a
  stub for this reason.
- Addresses in `jt.py` and `press2.py` come from the Hacktribe build. Check them first on Korg's original.
- If `find-pins.py` finds nothing: check GND, power, J9 not J10. It stops if OpenOCD still runs.
- About ten quick SSH connections to the Pi block port 22 for some minutes. Keep one session open.
