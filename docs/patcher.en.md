# Patcher: how it works and its rules

[Deutsche Version](patcher.md) | English version

This page is the English edition of [patcher.md](patcher.md). The German page is the
reference and carries the developer detail: the full patch table, the hook registry, the start sequence and
the measurements. This page covers what a user needs and links to the German page for the rest. The
editor is in German, so button labels appear here in German with a translation. Evidence lives in
[`docs/messungen/`](messungen/README.md) (German); what is only derived is marked as such. Patches for the OS of the
[ESX-1](glossary.en.md#esx-1) are in [esx-patcher.md](esx-patcher.md) (German).

## What the patcher does

The patcher puts changes to your own firmware on a copy of your `SYSTEM.VSB`, checks the copy in the
emulator and hands you a file to put on the SD card. **Only the patch is ever distributed, never firmware.**
Everyone applies it to their own VSB, as with Hacktribe. Extra features for the Electribe come as plugins
on the card ([plugins](plugins.en.md)), not as part of the firmware file.

The "Patcher" page in the editor does all of it in the browser. You drop your own `SYSTEM.VSB` on it, choose
what to patch, wait for the check and download the result.

### What is built, and where it was tested

Built means: the code is in the repository and was checked in the emulator or in tests.

For 1.6, native recording is implemented on both sampler builds and the blue synth: source RECORD in SHIFT+REC, a private DSP tap excluding
the metronome, stereo WAV on the sampler and mono WAV on the synth, visible failures and continuation at the WAV limit.
On the blue synth, SHIFT+REC has the page "Sampling Source", where the dial picks Resampling or RECORD. Recording needs no setting: it is always there once
the set carries its DSP tap. Device timing, the final ring choice and long-set acceptance remain open;
a blue-device tester is available, with the hardware report still pending. The [recording guide](native-aufnahme.md) and
[measurement record](messungen/2026-11-17-native-aufnahme.md) are in German. In the blue set,
`blue-resampling-dsp` carries the tap for resampling and recording in one block.

On the red, PLAY WAV in the BLECH menu plays a WAV from `Recordings` next to the pattern (48 kHz, 16 bit, mono or stereo). It is added
behind the master effect and the tube, and a recording that runs at the same time contains it. The mixer in the DSP belongs to
`native-recording-dsp`, the rest is code of the `script-runtime`. Not tested on the device.

- The patch format (version 1) with field, raw and copy changes, the hook registry, and the start-phase
  exceptions (see below).
- The **BLECHTRIBE set** of many patches (next section) and the page "Patcher" with check, download, the choice
  "BLECHTRIBE direct" or "with Hacktribe", and the conversion from Korg's original 2.02 to Hacktribe.
- The patch file `BLECH.patch` and a bsdiff file for the release.
- The check in the emulator before the export.
- The write rule for the card, and the customization pages of the BLECH menu.

**What was tested on a real device:** two things. First, the way there with a data patch (a start image) and
back with the normal update ([way back rehearsed](messungen/2026-10-10-rueckweg-geuebt.md), German).
Second, the MFX 2 patch, the first code patch on the device, together with the emergency switch
([MFX 2 on the device](messungen/2026-10-13-mfx-umschalter-geraet.md), German). **The start image editor,
the plugin runtime, the BLECH menu and the card access are tested only in the emulator.** Everything listed
under "Not built yet and still open" is planned or unmeasured.

## What is inside a VSB

The Electribe has two processors:

- **ARM** (TI AM180x): panel controller, display, sequencer, menus, MIDI, SD card, flash.
- **DSP** (an Analog Devices Blackfin, exact model open): computes the sound, that is samples, filters,
  inserts and the master effect.

`SYSTEM.VSB` is `0x200100` bytes: a 256 byte header plus the 2 MiB image of the ARM, with code, data
(presets, texts, start image, tables) and the embedded DSP program (about 270 KB), which the ARM loads into
the DSP at start. At run time the ARM only sends the DSP commands and values. The VSB is not encrypted.

Patches build on Korg's 2.02 with Hacktribe. FX presets, menu lengths and the start image inside it may
differ from the original. The editor recognises the file by fingerprints (`data/devices.mjs`,
`src/firmware.mjs`).

There are three kinds of patch:

| Kind | Examples | Checkable in the emulator | Difficulty |
|---|---|---|---|
| Data | presets, menu lengths, the start image, texts and themes | yes | low, partly built |
| ARM code | keys, menu entries, LEDs, touchpad routing, bug fixes, games | yes, the emulator runs the ARM | medium |
| DSP code | `tube-curve`, `stage2-memory`; new effects or algorithms | only through the DSP model of the check, not as sound | high |

## The BLECHTRIBE set and its patches

The set is `data/patches/blech.json` (for Korg's blue 2.02: `blech-synth.json`). It holds a patch per feature, some in one variant per firmware build. The full table with every patch, its builds and its measurement is in [patcher.md](patcher.md#der-patch-satz) (German). The base ones are:

| Patch | What it does |
|---|---|
| Sample swap | On the red Sampler, `e2sSample.all` stays on the card whatever its size and samples load as needed; the start loads only the first pattern's samples. With playback stopped, WAV import adds a free slot to the file. The sample name is available before the audio is loaded. Works with the original 2.02 firmware and Hacktribe; tested in the emulator. |
| Start image editor | edit the start image and store it in the flash (the storage place is derived; whether it works on the device is open) |
| MFX 2 | a second master effect on TOUCH SCALE, switched on or off on the BLECH menu page MFX 2 (applies from the next start) |
| Plugin runtime with BLECH menu | runs plugins from the card and adds the "BLECH" screen to the EDIT ring ([plugins](plugins.en.md)); from 1.5, DATA UTILITY groups its functions into PATTERN, AUDIO, SAMPLE, BLECH and SYSTEM, with SOFTWARE UPDATE in SYSTEM (3/3); also carries Blechy, the app built into BLECHTRIBE, as the last page of the ring: his block lies in the image at `0xC0184000` and is loaded at start before the card, with or without a card, and with EXIT held at power-on he is absent |
| Power-off picture | instead of the firmware's "Power Off" box Blechy waves next to a line, then the picture goes out like an old tube; before the power hold is released the LEDs and the display light go off (the firmware does this only after releasing it, so a device kept alive through its audio cables stayed lit); while a card command hangs, holding the power key 8 s switches off without the save, never during a flash write |
| IDLE SAVE | BLECH menu CUSTOMIZATION > POWER SAVE > IDLE SAVE dims the display light and the LEDs after 2, 3 and 4 minutes without a touch, after 5 they go dark. OFF, ON or BATTERY ONLY (the default): with BATTERY ONLY the device stays awake on the adapter and plugging it in wakes it at once. BATTERY ONLY writes the settings as version 6, which BLECHTRIBE before 1.5 refuses (1.4.10 too); from 1.5 |
| Sample category | DATA UTILITY > SAMPLE EDIT gets a CATEGORY page (category 0 to 17), WRITE saves the sample to the card, without WRITE the old category is back after a restart. Red only, checked in the emulator; from 1.5 |
| DECLICK | DATA UTILITY > SAMPLE EDIT gets a DECLICK page after ONE SHOT: ON plays START, LOOP and END from the nearest zero crossing of all channels (for stereo without a shared one the smallest \|L\| + \|R\|, window 128 frames), the sample and its stored points stay. Red, checked in the emulator; from 1.5 |
| TURN MONO | DATA UTILITY > SAMPLE EDIT gets a TURN MONO page for stereo samples: after Korg's `Are You Sure ?` the sample becomes (L + R) / 2, the points stay, the confirmation saves it to the card. Red, checked in the emulator; from 1.5 |
| ONE SHOT | DATA UTILITY > SAMPLE EDIT gets a ONE SHOT page after PLAY LEVEL: ON puts LOOP START on END POINT, WRITE keeps it, EXIT without WRITE drops it. Red, checked in the emulator; from 1.5 |
| Import onto factory slots | the target selector of IMPORT SAMPLE starts at the first slot the firmware accepts (19 on Korg's red, 275 with Hacktribe) and runs to 999, so a factory sample can be replaced. Red only; from 1.5 |
| User samples on the blue | the card's `Sample/e2sSample.all` is loaded at power-on as oscillators in the group `[User]` on the blue, up to 64 samples, plus DATA UTILITY > SAMPLE > IMPORT SAMPLE (folders like Korg's browser) and SAMPLE EDIT with ONE SHOT and REVERSE. From 1.5, no device test |
| KNOB LEDS | BLECH menu CUSTOMIZATION > LED > KNOB LEDS turns off the LEDs behind the knobs. |
| Patterns folder | EXPORT/IMPORT PATTERN and ALL PATTERN work in `KORG/blechtribe/Patterns/`; IMPORT SAMPLE keeps its own [WAV folder](messungen/2026-12-09-import-browser-pfad.md) (German); the start loads no pattern file, a backup comes back only through IMPORT ALL PATTERN. Red, from 1.5, no device test |
| Media folder | the loading animation `Media/loading.blla` is read from `KORG/blechtribe/Media/` at start, so changing it no longer needs a new `SYSTEM.VSB`. With the Electribe on USB the app writes start images (`<name>.bmp`, picked on the device with SPLASH IMPORT) and `loading.blla` there without a card reader (INFO flag `0x8000`; the blue takes `loading.blla` when its firmware has the loading animation). Red and blue; from 1.5, USB checked in the emulator only |
| Power-off animation | the device plays `KORG/blechtribe/Media/poweroff.blla` once when it is switched off, at most 3 seconds; without the file or without a card Blechy waves for 1 second. The app makes it under Design ([format, German](hintergrund/ladeanimation.md#ausschaltanimation)). Red and blue; from 1.5, no device test |
| Card folder `blechtribe` | the device reads `KORG/blechtribe/` instead of `KORG/hacktribe/` (or `KORG/electribe sampler/` on Korg's original) |
| BLECHTRIBE start image | the BLECHTRIBE splash screen |
| Theme | own fonts and symbols for the display ([background, German](hintergrund/blech-theme.md)); a data-only patch |

All of them apply together. The page applies them in the browser, and the result is byte for byte the one that
`tools/patch/apply.mjs --set data/patches/blech.json` produces (measured on our own files).

### Which firmware you can start from

The page starts with three questions before the four steps: "Which Electribe do you have?" (blue, red, grey, black; a fifth card below, the ESX-1, leads to its own way, see
[esx-patcher.md](esx-patcher.md#die-seite-patcher), German),
"Which firmware runs on it?" (Original, Hacktribe, BLECHTRIBE, BLECHTRIBE + Hacktribe) and "What do you want?" with the
goals that can be reached from there (`goalsFor` in `src/patcher.mjs`). From the original: BLECHTRIBE or BLECHTRIBE +
Hacktribe. From Hacktribe: also back to the original. With BLECHTRIBE already on it, the same BLECHTRIBE (with or
without Hacktribe) comes first, with the line "The app loads Korg's firmware and builds BLECHTRIBE again", then the other
BLECHTRIBE and back to the original. On the blue with Hacktribe, BLECHTRIBE without Hacktribe goes only through the
original. Every goal builds on Korg's firmware, which the app loads itself; the patcher never asks for the file from the
card. The finished file goes into the folder the running firmware reads (`runningFolder`, `KORG/blechtribe/System/` under
BLECHTRIBE). Step 1 shows Korg's file for the right Electribe (always the red one for Hacktribe); "Eigene Firmware" (own
firmware) opens the field for a file of your own. The choice sets the route on Korg's original and the Electribe for the head; an Electribe on the cable wins.
Dropping a file right away skips the questions and shows everything as before. Every step has a back button.

- **Hacktribe 2.02** (the file from Hacktribe's package, sha256 `7cb4825c...`): optional, for those who already use Hacktribe.
- **Korg's original 2.02** (sha256 `1d0f0689...`, the value Hacktribe's own patch script checks): the page
  offers two ways.
  - **"BLECHTRIBE direkt (kein Hacktribe-Patch nötig)"**, BLECHTRIBE direct, the default: the patches go straight onto
    Korg's file. Built and checked in the emulator, **open on the device**
    ([measurement](messungen/2026-10-14-stock-blech.md), German).
  - **"BLECHTRIBE mit Hacktribe (hacktribe-2.patch selbst mitbringen)"**, BLECHTRIBE with Hacktribe: the page first
    turns Korg's file into Hacktribe's file and then adds BLECHTRIBE. You bring Hacktribe's `hacktribe-2.patch`
    yourself.
- **Hacktribe on the blue Electribe 2.** Hacktribe is the Sampler's code and runs on both. For every copy with
  Hacktribe, step 2 asks which Electribe it is for (preset from the file's head, or from an Electribe connected over
  USB). Only the file head differs, and it follows the firmware that runs during the update: a Hacktribe file
  (red or blue head) gets the Sampler head and goes to `KORG/hacktribe/System/`; Korg's red 2.02 with
  `hacktribe-2.patch` for the blue gets the blue head (as Hacktribe's `-e`) and goes to `KORG/electribe/System/`, where
  Korg's blue firmware takes it. The check runs on the blue's flash. Built and checked in the emulator, **open on the
  device** ([measurement](messungen/2026-10-26-blech-hacktribe-blau.md), German).
- Korg's blue 2.02 gets the synth set. Hacktribe cannot be made from it (`hacktribe-2.patch` only builds from Korg's red
  file); the page says so and points to the red file.
- **No file at hand:** step 1 asks "Which base do you want to use?" (for BLECH and the way back): "Original firmware" is
  preselected, "Your own firmware" shows only the field for your own `SYSTEM.VSB` or a zip with it. With "Original
  firmware" "Next" loads Korg's file right away, with no box to tick first: the sentence under the cards says that
  "Next" accepts Korg's licence agreement (the link in it opens Korg's page with the agreement). A file of your own is
  never replaced: the app loads Korg's zip from Korg's server itself; the browser only starts the download of the zip
  and stays on step 1, where the field for it appears (Korg's server sends no CORS header). The two Korg cards only
  show which file comes, they are no link. The drop field takes Korg's zip as it is (`.zip` is accepted) and takes
  SYSTEM.VSB out of it. The licence box stays only where the app is to load Korg's file for a file of your own (a changed
  Korg file or one with BLECHTRIBE on it, app only).
- Any other file is rejected.

### Your own patch in step 2

Step 2 asks "Which patch do you want to apply?": "Latest version" is preselected and is the set of this app, "Your own
blech.patch" shows the field for a patch file (any extension, the format is at the start of the file). `src/anypatch.mjs`
reads a GELUMPE `.patch` (`src/patchfile.mjs`), a patch in the JSON format `gelumpe-patch` (alone or as a list), IPS and
IPS32, and bsdiff (`BSDIFF40`). It recognises BPS, UPS and xdelta and refuses them by name, anything else with the list
of formats. The result has to be the length of a `SYSTEM.VSB` (`0x200100` bytes). IPS and bsdiff carry no checksums, so the
patcher does not know which firmware they fit: the check is the test in the emulator. Tested with patches built for the
test (`test/anypatch.test.mjs`), open: patches from the scene.

### Menus in German

Step 2 asks for the language of the menus on the device: English (chosen at first) or Deutsch. German adds the patch
`lang-de` for the file's build, so the BLECH menu and Korg's main menus show German; English leaves it out. An update
keeps the file's language and locks the choice when the file is German already.
German is only available through the app; the files on the release page are English
([firmware language](firmware-sprache.md), German).

### A file that already has BLECHTRIBE

A file with BLECHTRIBE of release 1.3.3 or later (dropped under "Eigene Firmware") gets the current set straight over it, no original
needed, for Korg red, Korg blue and Hacktribe (red and blue head). `data/known-releases.json` (made by
`tools/known-releases.mjs`, hashes and offsets only) lists every region those releases wrote. Each region must hold
the original bytes or what a release wrote there, otherwise the file counts as unknown and nothing is patched. Free
areas the current set no longer uses go back to FF, hook sites stay and are rewritten, effect presets of the catalog
are written again (a preset of your own with the same name stays). Features whose hook sites are in the file cannot be
removed this way (the device name and language options are locked). Run `tools/known-releases.mjs` with the tag of every release so
its files can be updated later.

Only when that refuses the file: on Korg's build the app rebuilds the original from Korg's System Updater (the bytes
the patches write are copied from Korg's file, used only on a hash match). Hacktribe has no such fallback, its own
changes overlap BLECHTRIBE's places, so the unchanged file is needed. A partly patched Hacktribe file of no known release
therefore names the two ways to it: the backup of your own Hacktribe file (SHA-256 `7cb4825c...`) or Korg's 2.02 with
`hacktribe-2.patch`. Releases before 1.3.3 are left out of `known-releases.json` on purpose: with their regions a 1.3.7
file would no longer be unambiguous (measured on Hacktribe 2.02 with the sets of 1.2.0 to 1.3.7).

**Why you bring `hacktribe-2.patch` yourself.** Hacktribe's README says that the contents of its `patch`
directory are not open source and not covered by the GPL (checked 2026-10-14). The file is therefore neither
in this repository nor on the page. Below the licence box a second box, "Also download hacktribe-2.patch straight from Hacktribe",
is ticked when the target needs Hacktribe; it loads the file straight from Hacktribe's repository
(`HACKTRIBE_PATCH_RAW`, raw.githubusercontent.com, which allows CORS) onto your computer, and `convertStock` checks the
result as for a dropped file. Without network a notice says so and the field for your own file stays. Without the box
the page fetches nothing: you download the file from Hacktribe (the page links it) and drop it on the page. Everything happens in the browser, nothing is uploaded. The page checks
that the file starts with `BSDIFF40`, is at most 1 MiB and builds a file of the right size, and then that the
result has the sha256 `7cb4825c...`. Honest limit: the real `hacktribe-2.patch` is not in the repository, so
this path was tested only with a self-made bsdiff (same tool, random data, nothing from Korg or Hacktribe).
You can test it with your own file through `E2_STOCK_VSB` and `E2_HACKTRIBE_PATCH` in
`test/patcher.test.mjs`.

**What you miss on Korg's original without Hacktribe.** Whatever Hacktribe adds that BLECHTRIBE does not bring
itself: filters for the synth, extra effects, and the SysEx commands `0x52` to `0x57` for reading and writing
RAM. The editor's live mode needs those SysEx commands, and the effect editor needs the preset tables on the
card. Korg's build has neither ([original in the emulator](messungen/2026-10-14-stock-emulator.md), German).
The BLECH menu, plugins, MFX 2 and the start image editor run on it in the emulator.

## The rules a patch must follow

These rules exist because a firmware that hangs before its rescue paths is only recoverable with a JTAG
probe, even if nobody touched the bootloader.

1. **No patches in the start phase.** Patches set themselves up on first use (first MENU, first key
   combination), not at start. The exceptions are data whose format the card knows and checks (the start
   image) and the few spans a patch lists under `startPhase` with a reason; the check allows exactly those
   and reports them. The theme uses this for the bitmaps of the fonts, and the boot menu for its check of
   the held MENU key behind the rescue paths.
2. **Locked areas** that the patcher never changes: the boot program, the firmware's start phase, the panel
   exchange, the key query at start, the update routine, and the DSP program. They were measured as every
   code block that runs on one of the 17 start paths before screen 1, plus every byte read there (about
   153 KiB of code and 47 KiB of data).
3. **Hooking only by jump or pointer**, with an emergency switch at the entry. A patch never overwrites
   original code for good, it hooks in: at the start of a function, at a call site, or by swapping a
   function pointer in a table.
4. **Patches call existing firmware functions** and never write to hardware registers themselves. LEDs go
   through the firmware's LED manager. The one exception is the boot menu's stub, which silences interrupts,
   timers, UARTs, SPI, SD, GPIO, USB and EDMA itself before it copies a firmware from the card into RAM:
   after it no line of the old firmware runs ([boot menu](hintergrund/boot-menue.md), German).
5. **Patches do not write to the flash**, except through the firmware's normal storage paths.
6. **DSP patches** are a class of their own without a safety net: the DSP program is loaded at start, the
   emergency switch cannot reach it and the emulator plays no sound. Two exist, `tube-curve` and `stage2-memory`.

### The emergency switch

Hold **EXIT while powering on**. The firmware then runs without patches: every hooked-in patch asks one flag
first and runs only the original code if it is set. The device behaves like the firmware without patches,
and DATA UTILITY, SOFTWARE UPDATE lets you install a different firmware. It applies **for this start only**,
nothing is stored. Measured on the device for MFX 2 (the switch turns the code patch off), and measured in
the emulator for the rest.

**Limits:** it does not help against broken start data, DSP patches, broken stored data, or patches that
disturb the panel exchange (that is what rule 2 is for). Against hardware damage rule 4 helps, not the
switch.

### How the card is written

Code from a patch touches the card only through the firmware's file functions, never through the SD
controller. FatFs has no lock, so everything the runtime writes follows these rules:

1. Read only at start, after `e2sSample.all` has loaded and with EXIT not held. Write only in the frame hook
   with the main screen open, so never during DATA UTILITY or sample loading. The BLECH menu is the exception:
   it writes only on the user's WRITE and reads the file list when the list of MANAGE PLUGINS opens and the description of a plugin when its page DESCRIPTION opens, always with
   the menu screen open. The BLECHTRIBE pages that sit in DATA UTILITY (EXPORT ALL PLUGINS) are that menu screen; the firmware's
   function list is closed then.
2. Write only on an explicit request (`korg.store.save()`), with at least 50 frames (2 seconds) between two
   writes.
3. A file is written whole in one go and never replaced in place: two files take turns with a generation
   number and a CRC-32, so after an abort (power loss, card pulled) the previous generation stays readable.
4. A failure is counted and not repeated, and the firmware keeps running.
5. No file is deleted or renamed. Only the start creates folders: `KORG/blechtribe` and the subfolders BLECHTRIBE needs in it, where they are missing.

Writing through FatFs is **not yet tested on the device**.

### Code areas of the plugin runtime

The runtime's code sits in two sections that `tools/patch/script_hooks.py` builds from one source (`.org`; calls between the sections are ordinary branches). State of 2026-12-14, measured on the built set (Hacktribe, Korg's red and blue original 2.02):

| Area | Addresses | Content | free (Hacktribe, red) | free (blue) |
|---|---|---|---:|---:|
| MORE3, section 1 | `0xC0150300` to `LANG` (`0xC016DC00`) | VM, hooks, card, menu, display, store, hardware, sample edit and everything not in section 2 | 10,316 bytes | 19,076 bytes |
| MORE4, section 2 | `0xC014B400` to `0xC014EE00` | the rarely run files: `script_hsv`, `script_seq`, `script_init`, `script_objects`, `script_led`, `script_audio` and the spectrum code (`code2_files` in `build()`) | 500 bytes | 5,452 bytes |
| MORE5, section 3 | `0xC01E0000` to `0xC01E4000` | the native recording: `recording_card`, `recording_format`, `recording_capture_apps`, `recording_command`, `recording_ui` (blue `recording_ui_synth`) and the recording hook (`code3_files` in `build()`) | 6,612 bytes | 6,948 bytes |
| Language window `LANG` | `0xC016DC00` to `0xC0170000` | `lang-de`, 9 KiB, 7,760 bytes used (Hacktribe) | | |

New code goes into the source that needs it; the file list `files` in `build()` fills section 1, `code2_files` section 2, `code3_files` section 3. When one runs over, the build stops with "the code area runs over", "the second code area runs over" or "the third code area runs over". `0xC0148880` to `0xC014EE00` is `FF` in all three originals (runs in `data/patch-ram.mjs`); the update guard's code starts at `0xC014EE00`. The start of the run is not free, though: on Hacktribe it holds the groove table (file `0x143C00`, 96 slots of `0x140`, up to `0xC014B300`), whose empty slots are only `FF` and which users fill (`userDataRanges()`), and on red `grooves-scales` and `egg-sample` fill the run up to `0xC0149398`. So section 2 starts at `0xC014B400`; `test/patch-file.test.mjs` checks that no patch writes into user data. The same neighbourhood already runs code on the device (`ht-osc`, `beat-eighth`, `last-pattern` from `0xC014F000`). Not touched: `CODE_START` (`0xC01A6000`, owned by the loading animation) and the 19 KiB `0xC019A400` to `0xC019F000` (sample swap and SysEx).

RAM state behind DECLICK (state only, no code), one slot per feature so no two take the same address: `DUG_STATE` (64 bytes, DATA UTILITY groups) and `PREVIEW` (256 bytes, IMPORT SAMPLE preview), then the rest up to `0xC018FE54` as a reserve (`ram_areas()`), then the state of IFX sleep (`IFX_QUIET`, 160 bytes, `script_ifx_quiet.s`), then one word for the firmware write time of a frame that does not count against a plugin's time budget (`WRITE_CLOCK`, `script_media.s`); the last 8 bytes up to `0xC018FF00` hold the card driver lock (`CARD_LOCK`, `script_card_lock.s`). A feature replaces its slot in `ram_areas()` with its own `area()` entry at the same address and the same end or shorter; it only grows by moving the reserve behind it, never over the neighbouring slot.

### RAM of the patches

The patcher checks changes to the file: two patches that write the same bytes are refused. What a patch keeps in RAM
at run time on top of that (state words, buffers, file buffers, a pool, the menu state) is not in the file, so every
patch names it next to `changes` (fields in `src/patch.mjs`):

- `ram`: memory of the patch itself, each entry `at`, `length`, `what` and `source`. `source` says where the size comes
  from, `<file>:<SYMBOL>` in the tool that builds the patch; the tools write the entries from their own constants.
  A patch without RAM of its own says `"ram": []`.
- `shares`: a word inside another patch's area that this one reads or writes (`with` is the owner's id). It has to lie
  wholly in an area the owner lists in `ram`; without the owner (the patch is applied alone) it only has to stay clear of
  other areas and written bytes. Today `mfx-switch` and `load-bar` share words of the plugin runtime's menu state.
- `dspRam`: memory of the patch in the DSP address space, also with `at`, `length`, `what` and `source`. It is checked
  apart from the ARM RAM. An area has to lie wholly in a measured free run from `data/dsp-ram.mjs` and must not overlap
  another DSP owner. The fixed state of the tube curve and of stage 2 is listed there with its owner; the gaps between
  them are not reserved by that.

RAM above the image is used by two patches, both in `0xC274F000` to `0xC4000000` (`HIGH_RUNS` in
`data/patch-ram.mjs`): the sample swap (buffers up to `0xC276F000`, upper cache from `0xC278F000`) and, between them,
the plugin pool of the `script-runtime`, `0xC276F000` to `0xC278F000` (128 KiB). On the blue the same area is free: its
firmware keeps its stacks lower (SP `0xC177FDFC`), and in the emulator the blue 2.02 reads and writes no byte above
`0xC274F000` over start, PLAY and STOP (source: measured in the emulator, not checked on a blue device). The pool needs
no start value: the runtime fills every entry and all variables with zero when it loads a plugin.

`0xC01D7000` to `0xC01F7000` (128 KiB in the FF block of the image) is meant for code. `voice-refresh` uses its start: code up to `0xC01D7240`, behind it its state (`0xC01D7240`, 64 bytes) and its table (`0xC01D7400`, `0x700` bytes), both listed in `ram`. From `0xC01D8800` sits the DSP program of IFX sleep (1228 bytes, bytes the `script-runtime` writes and uploads to the DSP at start). From `0xC01DC000` lies the DSP sender (`0xC01DC000` to `0xC01DC300`, `tools/patch/dsp_sender.py`). In front of `BOOT_AT` sits the code with which the SysEx commands read the recordings (`REC_AT`, `0xC01F5800` to `0xC01F5C00`). From `0xC01E0000` lies the third code section of the runtime, the native recording (up to `0xC01E4000`). The sample swap takes its end, `0xC01F6000` to `0xC01F7000` (`SEEK_CODE`), and lists the unused rest of that piece in `ram`. Right before it sits the fourth section of the SysEx commands (`BOOT_AT`, `0xC01F5C00` to `0xC01F6000`): name and path of the extra firmware and of the Media files, and FOLDER LIST (`tools/patch/blech_sysex.py`). Between them lies the loading animation's section for every build (`0xC01D8000` to `0xC01D8800`, `BAR_CODE` in `tools/patch/load_bar.py`) and the player of the power-off animation (`0xC01DE000` to `0xC01DE200`, `tools/patch/power_off.py`), the rest is free.

The block of Blechy at `0xC0184000` is not in `ram`: it is among the bytes the file writes (`changes`), and the runtime only reads it.
What a patch writes into firmware objects it does not own (the display buffer, the ring to the panel) is not
declared. Flash locations are not RAM either.

`test/patch-ram.test.mjs` fails when two patches of the set overlap in written bytes or declared RAM on either build
(Hacktribe, Korg's own), when an area reaches into the bytes another patch writes, when a `shares` lies in no area of
its owner, or when an area does not lie wholly in a free `FF` run of the image (`data/patch-ram.mjs`); outside the
image the message names the protected region of `data/protected.mjs` it hits. `applyPatches` refuses such a set too.
With `E2_VSB` (and `E2_STOCK_VSB`) another test checks that every declared area in the image is `FF` in your firmware.

## The check in the emulator

The page releases the download only after the emulator has checked your patched copy. The check takes a few
minutes. It requires that

1. the patched firmware boots to the main screen,
2. without the marker at flash `0x220000` the update prompt appears,
3. the start modes with held keys are reachable, the emergency switch included,
4. with a wrong panel version the panel update path appears,
5. the patched functions run through fixed operating sequences without an assertion,
6. no change lies in a locked area,
7. the interface to the DSP holds: the start loads an effect into every part and the master, no field stays silent.

Points 1 to 4 and 6 are `tools/emu/check.py` on the page Patcher; point 7 is `tools/emu/dsp_cases.py` and runs for every copy. Point 5 is built for
most patches (their cases in `tools/emu/*_cases.py` run when the copy carries the matching hook). The
plugin runtime has its own cases in `tools/emu/script_cases.py`, which `check.py` does not call. The check
also passes with an empty flash, which is what most users have, and with a full flash image of your own
device. A copy whose input and output SHA-256 are in `data/patches/verified.json` needs no run; otherwise the quick check
(start and rescue paths only) is the default and the full test is optional. Korg's original needs a few allowances (it shows a loading bar over the start image and takes longer
to start), which the check handles without weakening it for Hacktribe's file
([details, German](patcher.md#prüfung-gegen-korgs-build)).

The emulator runs ARM code but does not play sound, and it does not run the DSP. Whether something sounds
good, only your ears can say.

## Putting the file on the card, and the way back

**Back up first:** the SD card (samples, patterns, the original `SYSTEM.VSB`) and the global settings.

After the download the page shows a guide with the card folder of your running system:

- Hacktribe reads `KORG/hacktribe/System/SYSTEM.VSB` (measured, [firmware way back](messungen/2026-10-08-firmware-rueckweg.md), German).
- Korg's original reads `KORG/electribe sampler/System/SYSTEM.VSB` (Korg's release note for 2.02, page 2).
- **Card folder:** the `blechtribe` patch changes the folder the firmware uses. After the update the device
  reads `KORG/blechtribe/` instead of `KORG/hacktribe/`, so your samples and patterns are not there on their
  own. Before the update, **copy** `KORG/hacktribe/` (on Korg's original `KORG/electribe sampler/`) to
  `KORG/blechtribe/`, **do not rename it**. Then put the `SYSTEM.VSB` into the folder of the firmware that is
  running now. When BLECH with the changed folder is already running, the
  update path is `KORG/blechtribe/System/SYSTEM.VSB`. Reading the path strings
  and checking the unchanged native update code on the Hacktribe device
  confirmed this ([measurement](messungen/2026-11-06-sample-ram-vorpruefung.md), German).

Then update through DATA UTILITY > SYSTEM > SOFTWARE UPDATE (3/3). With Korg’s original, older BLECHTRIBE or EXIT held at power-on, use SOFTWARE UPDATE directly in the flat DATA UTILITY list. If something goes wrong, the emergency switch (EXIT at
power-on) is your first resort.

**Over USB.** With an Electribe running BLECHTRIBE on the cable, step 4 offers "Über USB aufs Gerät schreiben" (write to
the device over USB) next to saving and the download, for every goal, back to the original too. `storeUpdateFile` in
`src/usb-update.mjs` puts the copy as `SYSTEM.VSB` into the running firmware's folder, reads it back and checks size
and SHA-256. Nothing else goes onto the card: every build starts from the original firmware the patcher downloads or
you pick. The message then names the way to
SOFTWARE UPDATE on the device. When the wizard says Korg's firmware or Hacktribe runs, the button is not there: that
firmware takes no file over USB.

**As an extra firmware for the boot menu.** With a red Electribe running BLECHTRIBE on the cable, step 4 can also put the checked copy on the card under a name, as `KORG/blechtribe/System/<NAME>.VSB` next to `SYSTEM.VSB`. The name has 1 to 16 letters, digits, `-` or `_`, and is never `SYSTEM`. The list below shows the firmware files on the card with their size, and deletes them; `SYSTEM.VSB` always stays. Every block is read back from the card, then the app compares the size and deletes the file again on any error. Hold MENU at power-on and the [boot menu](hintergrund/boot-menue.md) (German) starts it in RAM, the installed firmware stays. The red also starts a blue firmware there when the sounds of the blue are on the card as `KORG/blechtribe/PCM/PCM.VSB`. The name rule holds only for writing and deleting over USB: the boot menu starts every `.VSB` in the folder whatever its name, also one copied with a card reader. The blue has no boot menu, so the section stays hidden there. Measured in the emulator (`sysex_cases.py`, group `boot_file_cases`), open on the device. Without the app and without a card reader the same works from the command line: `python3 tools/device/usbfile.py boot put NAME FILE.VSB` puts the file there as `<NAME>.VSB`, `boot list` shows the VSB files of the folder, `boot delete NAME` deletes one. Like the app it checks the name, the size (exactly 0x200100 bytes) and the INFO flag, and deletes the file again on any error (test: `tools/device/test_usbfile.py`).

**Trying it first in the emulator.** The button "Ich hab angst dass mein Gerät kaputt geht" ("I am afraid my device will break") puts your copy on the
virtual card as the update file and inserts the card; your own file (Hacktribe) runs in the emulator. In
the emulator, DATA UTILITY, SOFTWARE UPDATE shows "Next Version 2.02", so the file is found. The service
never touches the other card folders: whoever wants the files of `KORG/hacktribe/` in `KORG/blechtribe/` on the
virtual card copies the folder in the file manager ("Öffnen" in the card field), like on a real card.

**The way back.** Put your saved original `SYSTEM.VSB` back and update again through the normal update path.
This was rehearsed on a device: a firmware from the patcher on, the original back
([way back rehearsed](messungen/2026-10-10-rueckweg-geuebt.md), German).

What can break, and what helps:

1. The firmware crashes or hangs while running: restart.
2. A flashed firmware does not start and the device asks for an update: the original VSB from the SD card
   (per Hacktribe's documentation; not played through ourselves).
3. The firmware hangs before the update prompt: only a JTAG probe helps. Rules 1 to 3 and the checks before the
   export exist for this.
4. The boot program is overwritten: only JTAG. The patcher never touches it.
5. User data in the flash is damaged: restore from a flash dump and the SD backup.
6. Hardware damage caused by software: no case is known, but it is not ruled out; rule 4 guards against it.

**Open:** the rescue when the running firmware no longer starts, and whether the file under
`KORG/electribe sampler/System/` is good for that. The "Rettung" page in the editor walks through the
documented recovery and marks each step as measured on the device or not ([rettung.md](rettung.md), German).
If you want to repeat BLECHTRIBE on your own device, the [device tests](geraetetests/README.md) (German) give a
warning, prerequisites, a backup and the way back.

## Patch file formats

### The JSON patch (format version 1)

Built in `src/patch.mjs`:

```json
{ "format": "gelumpe-patch", "version": 1, "id": "splash", "name": "Startbild",
  "changes": [
    { "field": "splash", "bytes": "<hex>" },
    { "file": 1712384, "bytes": "<hex>", "expect": "<SHA-256 der ersetzten Bytes>" } ] }
```

- **Field change:** a field of the device map that lies in the firmware and is writable, in exactly its width.
  The check before the export allows it to be read at start, because the map knows its format. First example:
  the start image.
- **Raw change:** a file offset, the new bytes and the checksum of the bytes it replaces. Without a checksum,
  or with a wrong one, nothing is applied. The original bytes are never in the patch.
- **Copy change** (`copy`, optionally with `over`): takes its bytes from your own VSB when it is applied, the
  source with a checksum, and writes `over` on top. This lets a patch reuse firmware tables without carrying
  one.
- Also rejected: changes in the header of the VSB or outside it, two changes at the same place, a base that is
  not the measured firmware, and a copy that fails the firmware check afterwards.

A code patch also lists its hook sites in an optional `hooks` list (site, kind, chain, position, whether it can
swallow the event). `applyPatches` checks the hooks of all patches before writing. Two patches on the same site,
two patches on the same stage of a chain where one replaces, an unknown site or chain, and known incompatible
pairs are rejected. A hook that can swallow an event and lies in front of another patch's hook on the same
chain is applied and reported as a dependency. Detail: [German page](patcher.md#haken-register).

### `BLECH.patch` and the bsdiff files (release files)

The release carries two kinds of file, built from `data/patches/blech.json` and a VSB. They go to
`dist-release/` (gitignored) and are never checked in. The input is the `SYSTEM.VSB` from Hacktribe's package
(`hacktribe-es2-sd-package.zip`, sha256 `7cb4825c...`), because only that file fits the bsdiff:

```bash
E2_VSB="<SYSTEM.VSB from the package>" npm run build:blech-patch
npm run build:blech-patch -- --vsb <SYSTEM.VSB> --version 1.0.1
```

| File | What for | How to apply |
|---|---|---|
| `BLECH.patch` | the whole set in our format: all patches with hooks, checksums and start-phase exceptions. Fits with `--stock` Korg's red 2.02 and with `--synth` Korg's blue 2.02 (fingerprints of their own, the blue with its own set), and without a switch any Hacktribe 2.02 whose code and fixed data match, also with the blue Electribe's head. The release builds it with all three files | `node tools/patch/apply.mjs --vsb SYSTEM.VSB --patch BLECH.patch --out BLECH.VSB`, or `applyPatchFile` in `src/patchfile.mjs` |
| `BLECH-for-7cb4825c.bsdiff`, `BLECH-for-2b2e1c2f.bsdiff` (Hacktribe with the blue head, gives the Sampler head its updater takes), with `--stock` `BLECH-for-1d0f0689.bsdiff`, with `--synth` `BLECH-for-41fc5f1c.bsdiff` | exactly this file to BLECHTRIBE as a bsdiff 4 (`BSDIFF40`, like Hacktribe's patch). The name carries the start of the sha256 of the input | `bspatch SYSTEM.VSB BLECH.VSB BLECH-for-7cb4825c.bsdiff`, without our app, only with the file that has this hash |

**Which VSB fits.** Hacktribe's file and an edited VSB differ only in data that users change. Measured on one
of our own `SYSTEM.VSB` files against the one from the package: 2317 bytes in 1331 runs, namely FX presets,
the menu lengths (14 single bytes in code literals) and the start image (641 bytes). No code, no DSP
program. `BLECH.patch` therefore does not check the whole file but a **fingerprint**: the sha256 over all
bytes except the `userData` areas (FX tables, groove and modulation table, start image, menu lengths).
Both VSBs pass it. Each change of a patch also still checks the bytes it replaces (`expect`). The
fingerprint of the output leaves out only the `userData` bytes that the patch does not write, so it checks
what the patch wrote too.

**Layout of `BLECH.patch`** (version 2, numbers little endian): a 128 byte header, then the content as JSON.

| Offset | Size | Content |
|---|---|---|
| 0 | 8 | tag `GLMPPAT\0` |
| 8 | 2 | format version, 2 |
| 10 | 2 | features, 0 |
| 12 | 4 | length of the content |
| 16 | 16 | BLECH version as text, padded with 0 (the one from `package.json`, so the release's) |
| 32 | 32 | fingerprint of the expected input (sha256 without `userData`) |
| 64 | 32 | fingerprint of the expected output (sha256 without the `userData` bytes the patch does not write) |
| 96 | 32 | sha256 of the content |
| 128 | n | `{ "format": "gelumpe-patch-file", id, name, userData: [[file, length], ...], patches: [...] }` |

The `patches` are the same objects that `applyPatches` gets from the JSON files, in the same order. Applying
the file therefore means: check the input fingerprint, run `applyPatches`, check the output fingerprint. If
either differs, nothing is written; the result is byte for byte that of the set
(`test/patch-file.test.mjs`). `--patch BLECH.patch` stands alone, not together with JSON patches. The other
firmwares' fingerprints stand in the payload under `alternates` (the format stays 2): `stock` (Korg's red),
`hacktribe-blue` (Hacktribe with the blue head) and `synth` (Korg's blue, with its own patch list); a file without
the matching key rejects that firmware with a note of its own, and an unknown key is refused. Version 1 (one hash over the whole
file) was never published and is not read.

**No firmware in the file.** `BLECH.patch` carries only what the JSON patches already carry: our code and
our data, the hashes of the bytes they replace (a hash names bytes, it does not contain them), source
addresses of `copy` changes (addresses, not bytes), and at single hooks the displaced instruction word
(4 bytes) that our code replays.

**No firmware in the bsdiff either.** `tools/patch/bsdiff.mjs` does not search for matches, it knows the
changes. What the patches do not touch is a match at the same place, a `copy` change is a match at its
source address, and everything else is a literal in the extra block. Classic bsdiff would store a copied
piece as a difference to its target, and that would be firmware. Here the diff block is only zeros. Measured
on the package VSB: diff block 2,073,917 bytes, all zero; extra block 23,491 bytes, all of them bytes of the
patches. The longest run in the extra block that also occurs in the original VSB and has more than three
different byte values is 18 bytes (9 runs, 151 bytes in total, coincidentally equal instruction words); all
longer runs are zeros and ones (tables). `bspatch` on macOS gives the same bytes as the set. The control
block reveals source addresses of copies, not bytes. The build uses the `bzip2` program.

## Not built yet and still open

Planned and not built:

- Code as source text, to which the patcher assigns a place so that two patches cannot overwrite each other.
  Today every patch fixes its own addresses.
- The jump and the emergency-switch query generated by the patcher instead of by each patch.
- A sound check of DSP patches in the emulator (the DSP model only checks the interface).
- A boot menu and a fallback firmware (a small menu of our own before Korg's first instruction, with an
  unchanged firmware in free flash). Not built, and no code for it exists in the repository.
- Point 5 of the checks before the export for all patches.

Open measurements:

- The calculated addresses in the `FF` blocks: on the device only the code of MFX 2 is checked, not the rest
  of the block and not more operating sequences.
- Reading and writing the card through FatFs on the device, and the start image editor, the plugin runtime
  and the BLECH menu on the device.
- Whether the start image editor can save to flash `0x7F0000` on the device (the place is derived).
- Free RAM for code loaded later.
- The real `hacktribe-2.patch` in the patcher: so far tested only with a self-made bsdiff.
- The rescue for a firmware that no longer starts.
- DSP: the exact model and the layout of the master path (the load format is measured, see
  [DSP, first look](hintergrund/dsp-erster-blick.md), German).

For the full patch table, the start sequence and the memory rules, see [patcher.md](patcher.md); the memory map is in [speicherbereiche.md](speicherbereiche.md) (German).
