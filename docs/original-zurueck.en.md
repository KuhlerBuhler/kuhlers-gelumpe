# Back to Korg's original

[Deutsch](original-zurueck.md) (the German page carries the evidence table with all sources). For everyone who
wants BLECHTRIBE (or [Hacktribe](glossary.en.md#hacktribe)) off their Electribe, with the blue one in focus. Markers: **measured** (on a device or in the
emulator), **derived**, **open**. The way has not been walked on a real blue device yet, everything for the blue is measured in the emulator.

## Is it possible?

**Yes, on the blue one too.** BLECHTRIBE replaces Korg's firmware like an update from Korg, through SOFTWARE UPDATE from the SD card. Going back
is the same thing again with Korg's unchanged file.

- **Measured (emulator):** the update there and back writes only the firmware area `[0x020000, 0x220000)`. Bootloader, user area (your patterns)
  and PCM bank stay as they are, and after there and back the whole 16 MiB flash is byte for byte the same as before, as long as BLECHTRIBE saves
  no settings in between. Its settings are in two sectors of the flash (`0x7FD000`, `0x7FE000`) that Korg's firmware does not write and no update
  touches ([settings in the flash](messungen/2026-11-13-einstellungen-flash.md), German), and on the card in `KORG/blechtribe/`.
- **Measured (emulator):** after the first install BLECHTRIBE on the blue reads `KORG/blechtribe/System/SYSTEM.VSB`. Korg's unchanged blue file from there
  is written back and boots to the main screen.
- **Measured (emulator):** while Hacktribe (also with BLECHTRIBE) runs on the blue, its update takes Korg's blue file only with the Sampler head (byte `0x12`
  to `0x53`, byte `0x2E` to `0x24`). Unchanged it says "Invalid File" and writes nothing.
- **Measured (device, red):** there and back through Korg's update was practised on 10 October.
- **Open:** the same on a real blue device, a power cut in the middle of writing, an update without the power supply.

## Which firmware runs?

The page [Blechy](glossary.en.md#blechy) in the editor asks for you: `Blechy -> I want to go back to Korg's original`. The Firmware Patcher has
the goal `Back to the original` too: you tell it which firmware runs, it takes Korg's file for your colour, on the blue with Hacktribe with the
Sampler head, and names the folder. By hand:

- **Red, BLECHTRIBE:** Korg's red file in `KORG/blechtribe/System/`.
- **Blue, BLECHTRIBE without Hacktribe:** Korg's blue file, **unchanged**, in `KORG/blechtribe/System/`.
- **Blue, Hacktribe or BLECHTRIBE with Hacktribe:** Korg's blue file **with the Sampler head** in `KORG/hacktribe/System/` (Hacktribe runs) or
  `KORG/blechtribe/System/` (BLECHTRIBE runs). The Blechy page and the patcher make the file from your own one from Korg.

## Step by step (blue, BLECHTRIBE without Hacktribe)

1. **Back up the card.** Copy everything on the SD card to your computer.
2. **Get Korg's firmware.** Download the System Update 2.02 for the Electribe (blue, not Sampler) from Korg, accept the licence, unzip. You need
   the `SYSTEM.VSB` from it. Blechy shows you the link, in the patcher the app loads the file from Korg itself with the goal `Back to the original`.
3. **Put it on the card.** The name is exactly `SYSTEM.VSB` (not `SYSTEM (1).VSB`), the folder `KORG/blechtribe/System/`, create missing folders. Keep it
   the only file there: Korg's update also looks for `BOOT.VSB`, `USER.VSB` and `PCM.VSB` in that folder, and what happens then is not measured.
   A running BLECHTRIBE does not look in `KORG/electribe/System/`, there you get "Error, No File".
4. **Connect the power supply.** Without it the Electribe says "Battery Low" and writes nothing.
5. **Start the update.** Switch on, `DATA UTILITY`, MENU, `SYSTEM`, ENTER (the MENU key), `SOFTWARE UPDATE` (3/3), ENTER, confirm "Are You Sure?", wait for "Working..."
   (do not switch off), at "OK. Please Reboot." switch off and on again.
   With older BLECHTRIBE, Korg's original or EXIT held at power-on there are no groups: after MENU on
   DATA UTILITY, page directly through the flat list to SOFTWARE UPDATE.
6. **Afterwards.** Korg's firmware reads `KORG/electribe/`, not `KORG/blechtribe/`. Copy what you want to keep from `KORG/blechtribe/` to
   `KORG/electribe/` (on the red `KORG/electribe sampler/`; exported patterns are in `KORG/blechtribe/Patterns/` there). Patterns in the device stay (emulator, open on a device).

## Blue with Hacktribe

Korg's file is refused ("Invalid File"). The Blechy page takes Korg's `SYSTEM.VSB` for the blue, checks it against Korg's 2.02 (any other file
is refused), changes exactly the two head bytes and saves the result as `SYSTEM.VSB`. The file stays on your computer. Then steps 1 and 3 to 6
above, with the folder of the running firmware. Measured in the emulator, open on a device.

## ESX-1

The [ESX-1](glossary.en.md#esx-1) gets an OS of its own only through the patcher of the ESX-1
([esx-patcher.md](esx-patcher.md#die-seite-patcher), German). Korg's OS comes back the same way, through
[ND VerUp](glossary.en.md#nd-verup) in the bootloader:

1. **Back up the card.** Copy everything on the [SmartMedia](glossary.en.md#smartmedia) card to your computer.
2. **Get Korg's OS.** In the patcher choose the ESX-1, goal "Back to the original", and drop your own three files from
   Korg (`.BFS`, `.BSS` with OS 1.02, `.BDS`). The page knows Korg's `.BSS` by its SHA-256 and saves it unchanged as
   `SYSTEM.BSS`; a changed `.BSS` is refused.
3. **Put it on the card.** `SYSTEM.BSS` in the root folder of the card, not in a subfolder, the only `.BSS` there.
4. **Start the update.** Card into the ESX-1, hold PATTERN and STEP EDIT and switch on. The display shows "ND VerUp" with
   1/3, 2/3 and 3/3, then "Complete UpDate" and "Turn OFF Please" in turn. Only then switch off and on again.

- **Measured (emulator):** ND VerUp writes Korg's `.BSS` into the NAND, the next start runs to the main loop. With no
  `.BSS` in the root folder, a second copy of Korg's file there, or a word sum other than 0, it shows "FileLdEr IPLMod"
  and writes nothing; without a card "SMInitEr IPLMod".
- **Derived:** ND VerUp lives in the bootloader, which no patch changes, so it works even when the OS in the NAND no
  longer starts.
- **Open:** the same on a real ESX-1.

If it sticks, see [Rettung](rettung.md) (German) or the page Blechy in the editor.
