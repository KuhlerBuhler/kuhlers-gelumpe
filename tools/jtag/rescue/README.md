# Debrick with a Raspberry Pi 4 (13.11.2026)

The scripts that brought back a red electribe after a partial SYSTEM.VSB went into flash. Symptom: white screen at
power on, later "00". They run on the Pi from this folder (`sudo`, OpenOCD 0.12 with `bcm2835gpio`, `pinctrl`), with
`../am1802.cfg` found through `openocd -s ..`. No firmware image is included.

Like the scripts one level up, nothing here writes to flash. Power off and on undoes everything; the flash only changes
when SOFTWARE UPDATE runs, and you press the keys for that on the device; `debrick.sh` only tells you which.

## Files

| File | What |
|---|---|
| `debrick.sh [SYSTEM.VSB]` | Does it all with Korg's original 2.02: `check-vsb.py`, `find-pins.py`, `late.sh` with `found.cfg`; then it tells you the keys to SOFTWARE UPDATE on the device (the JTAG key walk missed DATA UTILITY on the red). Guide: [docs/jtag-debrick.en.md](../../../docs/jtag-debrick.en.md) |
| `start.sh`, `start.ps1`, `start.bat` | Launcher for Mac/Linux and Windows: finds the Pi on the network (raspberrypi.local, then port 22 plus Raspberry Pi MAC prefixes), copies the SYSTEM.VSB, runs setup and `debrick.sh` over ssh. `--dry-run` / `GELUMPE_DRY=1` stops before the device |
| `setup-pi.sh` | One-time Pi setup: OpenOCD, clone to `~/kuhlers-gelumpe`, wiring. Runs as a curl one-liner, see the guide |
| `check-vsb.py <SYSTEM.VSB> [red\|blue]` | Accepts only Korg's original 2.02 (SHA-256 as `src/patcher.mjs`) and warns when it is for the other model |
| `find-pins.py` | Finds the wire order on Pi pins 23/29/31/33/37 by reading the ICEPick IDCODE for all 120 orders (plus a pass without TRST); a pattern sent through TDI must come back, and TRST held low must silence the TAP. Writes `found.cfg`. Read only. Tested against a software TAP in `test_find_pins.py` |
| `pi4.cfg` | Adapter: Pi 4, pins TCK 11, TMS 5, TDI 6, TDO 13, TRST 26 (jumper wires plugged onto J9, not soldered) |
| `late.sh <image.bin>` | `CFG=found.cfg` picks another adapter file. Holds TRST low, waits for a power cycle, then from 10 s on runs `rescue.sh` (1000 kHz) up to six times until the boot loader is done (exit 2) or after a boot ROM hang reset (exit 5) |
| `rescue.sh <image.bin> [kHz]` | Halts the running firmware, checks the boot loader set up the MMU (TTB `0x8001C000`), loads the image to `0xC0000000` reads it back with `dump_image` and compares (exit 3 on a mismatch, nothing started), then jumps in with the MMU state the boot loader leaves. Boot loader not done: resume, exit 2. Still in the boot ROM (TTB 0, PC from `0xFFFD0000`): readings to `rom-hang/`, chip reset by Timer64P1 as watchdog (from the TRM, not yet seen on a device), exit 5. Any failure stops OpenOCD |
| `catch.sh <image.bin>` + `catch.tcl` | Tries to catch the CPU in the boot loader at power on and start the image at the entry. Did not work on 13.11. |
| `pins-free.sh <gpio>...` | Stops when `gpioinfo` shows a JTAG pin taken; lists programs holding `/dev/gpiomem` as a warning (RPi.GPIO does not say which pins it uses). Run by `debrick.sh` and `late.sh` |
| `oc.py` | Sends commands to OpenOCD's TCL port 6666 |
| `jt.py` | Memory read/write over that port; `python3 jt.py disp` prints the LCD buffer as text |
| `press2.py` | Presses panel keys from JTAG: `python3 press2.py [--model red\|blue] install menu left show`; `update` walks to SOFTWARE UPDATE "Are You Sure ?" checking the screen number after each step, `confirm` is the yes. Writes a stub at `0xC1000100` that queues a key message in a task context and returns to the interrupted PC. Checked in the emulator by `tools/emu/jtag_keys_probe.py` |

`image.bin` is SYSTEM.VSB without its first 0x100 bytes (exactly 0x200000 bytes). Use Korg's original 2.02 for the
model, as `debrick.sh` does.

## Steps

`debrick.sh` does steps 2 and 3. By hand:

1. Wires onto J9 (silk print GND TMS TCK TRST TDI TDO, see `../photos/`), device off. Wiring plan:
   [verkabelung-j9-pi4.png](../photos/verkabelung-j9-pi4.png): GND to Pi pin 39, the other five to pins 23, 29, 31,
   33, 37 in any order.
2. `sudo python3 find-pins.py --out found.cfg --wait 120`, then switch the device on: it finds the order of the wires.
   `pi4.cfg` fits only its own order.
3. `CFG=found.cfg PATCH=0xc0038a54=0xe12fff1e ./late.sh image.bin` (blue: `PATCH=0xc0034b34=0xe12fff1e`; the patch keeps
   the power key from switching off, see Pitfalls), then switch the device off and on and hold the power key until the LEDs
   at the bottom light up. Expect `TTB 0x8001c000` and the image's first words.
4. Read the display: `python3 jt.py disp`. If it shows "00", the firmware waits for the panel MCU: check the
   C272 cable to the panel board (on 13.11. it sat crooked).
5. On the device: MENU, EDIT < to DATA UTILITY, MENU, EDIT < once to SOFTWARE UPDATE, the last entry, then MENU three
   times. The SD card needs a good SYSTEM.VSB; without a card the list has no SOFTWARE UPDATE. Over JTAG
   `python3 press2.py --model red update`, then `python3 press2.py --model red confirm` do the same in the emulator; on
   the red device `update` paged past DATA UTILITY (cause unknown).

## Pitfalls

- BLECH 1.4.6 switches the device off when power is held 5 s at start. For that image the rescue patched it in RAM:
  `PATCH="0xc0181338=0xe12fff1e 0xc01539f4=0xea0000af" ./late.sh SYSTEM-146c.bin`. Other builds have these
  places elsewhere or not at all; leave `PATCH` empty for a firmware without BLECH.
- The device stays on only while the power key is held, until the firmware runs (the LEDs at the bottom light up).
  Korg's 2.02 then turns it off when the key is held about 2 s longer. `debrick.sh` therefore patches Korg's power-off
  handler to `bx lr` in RAM (red `0xc0038a54`, blue `0xc0034b34`, emulator-checked on both originals); after that
  the key does not switch off any more, only pulling mains and batteries does.
- Never call firmware functions from the debugger with IRQs on (that crashed the device). `press2.py` goes through the
  stub for this reason.
- The addresses in `press2.py` are those of Korg's 2.02, red and blue (found by matching the code; the red's equal the
  Hacktribe build of 13.11.). LCD buffer `0xC031B310` and panel queue `0xC033E57C` are the same on both; the queue and
  event functions, the in-interrupt flag and the screen manager differ. `jt.py` knows only the red.
- About ten quick SSH connections to the Pi block port 22 for some minutes; keep one session open.
- The read-back uses `dump_image` and a compare, not `verify_image`: `verify_image` would run a checksum routine on the
  device CPU.
- `start.sh` keeps only hosts with port 22 open; a Pi that answers `raspberrypi.local` without SSH is skipped.
  `GELUMPE_SSH_KEY` makes `start.sh` use a key file instead of the password.
- Windows ssh has no connection sharing, so `start.ps1` asks for the Pi password twice (copy, then setup and rescue).
- Keep `start.ps1` UTF-8 without BOM: a BOM breaks `irm | iex`. `start.bat` reads the local copy with `-Encoding UTF8`.
