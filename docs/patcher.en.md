# Patcher: how it works and its rules

[Deutsche Version](patcher.md) | English version

This page is the English edition of [patcher.md](patcher.md). The German page carries more developer detail
on the hook registry and the check against Korg's build; this page links to it there. Evidence lives in
[`docs/messungen/`](messungen/README.md) (German); what is only derived is marked as such. Patches for the OS of the
[ESX-1](glossary.en.md#esx-1) are in [esx-patcher.md](esx-patcher.md) (German).

## What the patcher does

The patcher puts changes to your own firmware on a copy of your `SYSTEM.VSB`, checks the copy in the
emulator and hands you a file to put on the SD card. **Only the patch is ever distributed, never firmware.**
Everyone applies it to their own VSB, as with Hacktribe. Extra features for the Electribe come as plugins
on the card ([plugins](plugins.en.md)), not as part of the firmware file.

The page "Firmware Patcher" in the app does all of it on your computer. It loads Korg's firmware or takes your own
`SYSTEM.VSB`; you choose what to patch, wait for the check and save the result.

### What is built, and where it was tested

Built means: the code is in the repository and was checked in the emulator or in tests.

- The patch format (version 1) with field, raw and copy changes, the hook registry, and the start-phase
  exceptions (see below).
- The **BLECHTRIBE set** of many patches ([below](#the-blechtribe-set-and-its-patches)) and the page "Firmware Patcher"
  with check, download, the choice "BLECHTRIBE" or "BLECHTRIBE + Hacktribe", and the conversion from Korg's original 2.02
  to Hacktribe.
- The patch file `BLECH.patch` and a bsdiff file for the release.
- The check in the emulator before the export.
- The write rule for the card, and the customization pages of the BLECH menu.

**What was tested on a real device with a measurement of its own:** two things. First, the way there with a data patch (a start image) and
back with the normal update ([way back rehearsed](messungen/2026-10-10-rueckweg-geuebt.md), German).
Second, the MFX 2 patch, the first code patch on the device, together with the emergency switch
([MFX 2 on the device](messungen/2026-10-13-mfx-umschalter-geraet.md), German). What else ran on a device is noted at the
patch in the tables below. Everything else was checked in the emulator or in tests. What is listed under
"Not built yet and still open" is planned or unmeasured.

## What is inside a VSB

The Electribe has two processors:

- **ARM** (TI AM180x): panel controller, display, sequencer, menus, MIDI, SD card, flash.
- **DSP** (an Analog Devices Blackfin, exact model open): computes the sound, that is samples, filters,
  inserts and the master effect.

`SYSTEM.VSB` is `0x200100` bytes: a 256 byte header plus the 2 MiB image of the ARM, with code, data
(presets, texts, start image, tables) and the embedded DSP program (about 270 KB), which the ARM loads into
the DSP at start. At run time the ARM only sends the DSP commands and values. The VSB is not encrypted.

The build `hacktribe` is Korg's 2.02 with Hacktribe on top. FX presets, menu lengths and the start image inside it may
differ from the original. The editor recognises the file by fingerprints (`data/devices.mjs`,
`src/firmware.mjs`).

There are three kinds of patch:

| Kind | Examples | Checkable in the emulator | Difficulty |
|---|---|---|---|
| Data | presets, menu lengths, the start image, texts and themes | yes | low |
| ARM code | keys, menu entries, LEDs, touchpad routing, bug fixes, games | yes, the emulator runs the ARM | medium |
| DSP code | `tube-curve`, `stage2-memory`, `ifx-quiet`, `blue-resampling-dsp`; new effects or algorithms | only through the DSP model of the check, not as sound | high |

## The BLECHTRIBE set and its patches

"Built" means: the code is in the repository and was checked in the emulator or in tests. The set for the red Electribe is `data/patches/blech.json`, the one for Korg's blue synth firmware 2.02 is `data/patches/blech-synth.json`. A set lists patches, and every patch carries `builds` (see [Which patches fit](#which-patches-fit)). In the tables "red" stands for the builds `hacktribe` and `stock` (Hacktribe and Korg's red 2.02), "blue" for `synth` (Korg's blue 2.02). Hacktribe on the blue Electribe is red firmware with a blue head, so the red set applies. The pages under "Evidence" are in German unless marked otherwise.

### Patches with a file of their own in `data/patches/`

| Patch (`id`) | What it does | Build | Evidence |
|---|---|---|---|
| `splash-editor`, `splash` | start image editor (SPLASH IMPORT, DRAW, RESET in the BLECH menu); the image lies in the flash sector `0x7F0000` and shows from the first picture of the start; without a valid record, or with EXIT at power-on, the image of the VSB shows. `splash` is the BLECHTRIBE start image. No device test on the blue (1.5) | red, blue | [start image editor](hintergrund/startbild-editor.md), [measurement blue](messungen/2026-11-13-startbild-editor-blau.md) |
| `mfx-switch` | MFX 2: a second master effect on TOUCH SCALE, page MFX 2 in the BLECH menu; SHIFT + TOUCH SCALE opens MFX TYPE for MFX 2, GATE ARP pressed once more gives Touch Scale alone | red, blue | [measurement](messungen/2026-10-13-mfx-umschalter-geraet.md) |
| `pattern-switch` | pattern change only after confirmation: while playing the dial only browses, MENU confirms, EXIT takes it back; sync groups; a recording goes on over a chain in a sync group; page PATTERN CONFIRM | red, blue | [pattern change](hintergrund/patternwechsel.md), [measurement](messungen/2026-10-15-patternwechsel.md) |
| `tap-motion` | TAP switches the recorded motion sequence of the part off and on, MASTER FX held plus TAP the one of the master FX gestures; tap tempo is gone | red, blue | [measurement](messungen/2026-10-15-tap-motion-patch.md) |
| `touch-sync` | TOUCH BPM SYNC: the master effect starts on the next division of the bar when you touch the pad (1/1 to 1/16, OFF by default); the effect Reverse always runs on the beat | red, blue | [description](hintergrund/effekte.md#touch-im-takt) |
| `note-assistant` | in KEYBOARD mode the pads of the notes that fit light up pink after a note, in CHORD mode the next chords that fit | red, blue | [measurement](messungen/2026-10-15-note-assistant.md) |
| `dice` | SHIFT + PART ERASE writes a new melody into the selected part (key and scale of the pattern); only in RAM, unsaved until WRITE | red, blue | [measurement](messungen/2026-10-16-wuerfeln.md) |
| `pad-colors` | pad colours (part and selection in red, blue or pink), power save with dimmed LEDs (LED DIMMING), KNOB LEDS OFF, poly steps in pink | red, blue | [measurement](messungen/2026-10-17-pad-farben.md) |
| `load-bar` | loading animation (Blechy pulls a line, percent, "FERTIG") while the samples load, with a card and without one (then over the loading from the flash), and the look: with DISPLAY INVERT ON every picture of the firmware gets the style of the start image | red | [loading animation](hintergrund/ladeanimation.md), [measurement](messungen/2026-10-15-ladebalken.md) |
| `load-bar-synth` | the same loading animation on the blue, over the loading of the waves from the flash and of your own samples, with a card and without one; without the look; 1.5, no device test | blue | [loading animation](hintergrund/ladeanimation.md#ohne-karte-und-auf-der-blauen) |
| `sample-errors` | the loader of [`e2sSample.all`](glossary.en.md#e2ssampleall) skips a sample it cannot take, and the window names the first one (`Sample 371`, reason) instead of "Unknown Error." | red | [measurement](messungen/2026-10-15-sample-fehler.md) |
| `sample-swap` | [sample swap](glossary.en.md#sample-swap): whatever the size of `e2sSample.all`, the start loads only the samples of the first pattern, more follow from the card or from the RAM cache; WAV import with playback stopped appends the new slot on the card; EXPORT ALL SAMPLE saves an `.all` loaded with IMPORT SAMPLE as `e2sSample.all`; EXIT at power-on starts without the swap | red | [measurement](messungen/2026-10-26-sample-swap-bau.md), [protection of the data](messungen/2026-10-30-sample-swap-schutz.md), [background](hintergrund/sample-swap.md) |
| `build-mode` | Build Mode: `BLECH > FEATURES > BUILD MODE` opens a workspace beside the patterns in which a sound grows layer by layer through recording; what is saved is one single sample; needs `sample-swap` and `pattern-switch` | red | [background, English](hintergrund/build-mode.en.md) |
| `script-runtime` (generated, not in the repository) | the [plugin runtime](glossary.en.md#plugin-laufzeit) with the BLECH menu, DATA UTILITY in the five groups PATTERN, AUDIO, SAMPLE, BLECH and SYSTEM (1.5) and the built-in app [Blechy](glossary.en.md#blechy), see [Functions of the runtime](#functions-of-the-runtime-in-the-blech-menu) | red, blue | [plugins, English](plugins.en.md), [script runtime](hintergrund/skript-laufzeit.md) |
| `blechtribe` | card folder `KORG/blechtribe/` instead of `KORG/hacktribe/` (Hacktribe), `KORG/electribe sampler/` (Korg's red) or `KORG/electribe/` (Korg's blue) | red, blue | [measurement](messungen/2026-10-14-stock-blech.md) |
| `blech-theme` | own fonts and symbols for the display, a data-only patch, allowed in the start phase | red, blue | [theme](hintergrund/blech-theme.md) |
| `preset-tables` | room for 128 insert and 128 master presets instead of 100; the editor adds presets as a copy | red, blue | [measurement](messungen/2026-10-15-preset-tabellen.md) |
| `fx-catalog` (format `gelumpe-fx-append`) | effects from the catalog are appended to the presets | red, blue | [effect catalog](effekt-katalog.md) |
| `synth-filters` | LPF, HPF, BPF run through MS20, MG, P5, OB and Acid as on Hacktribe; only Korg's red build (`notNeededOn` Hacktribe) | red (stock) | [measurement](messungen/2026-10-15-synth-filter.md) |
| `power-off` | instead of "Power Off" your own [power-off animation](hintergrund/ladeanimation.md#ausschaltanimation) plays from the card (`Media/poweroff.blla`, at most 3 s, 1.5, played on a red device, no device test on the blue); without it Blechy waves next to a line, then the picture goes out like an old tube; before the power hold is released the LEDs and the display light go off (the firmware does this only afterwards); while a card command hangs, holding the power key 8 s switches off without saving, never during a flash write | red, blue | [measurement](messungen/2026-10-15-blechy-power-off.md), [switching off](hintergrund/skript-laufzeit.md) |
| `last-pattern` | the start loads the pattern that was selected last; BLECH > FEATURES > LAST PATTERN OFF | red, blue | [measurement](messungen/2026-10-28-letztes-pattern.md) |
| `init-pattern` | DATA UTILITY > PATTERN > SET INIT PATTERN sets what INITIALIZE PATTERN copies | red, blue | [measurement](messungen/2026-10-28-init-pattern.md) |
| `stereo-pad` | a stereo sample takes only its own part; BLECH > FEATURES > STEREO 1 PAD | red | [measurement](messungen/2026-10-29-stereo-ein-pad.md) |
| `tube-curve` (blue `tube-curve-synth`) | a tube curve instead of Korg's soft clipper at the output (DSP boot stream); BLECH > FEATURES > TUBE, TUBE DRIVE and TUBE ASYM | red, blue | [measurement](messungen/2026-11-20-roehrenkurve.md) |
| `ht-osc` | 76 Hacktribe oscillators (DUAL, OCT, CHIP, RING, X-SAW to VPM-SINE) on the free slots 421 to 496 (shown as 422 to 497); only Korg's red build (`notNeededOn` Hacktribe) | red (stock) | [measurement](messungen/2026-11-08-ht-osc-freie-plaetze.md) |
| `grooves-scales` | 62 grooves instead of 25 and 70 scales instead of 35 with chord tables of their own; Korg's own code builds Korg's factory grooves into the new table, Korg's 35 scale entries are copied from the user's file (`copy`); only Korg's red build (`notNeededOn` Hacktribe) | red (stock) | [measurement](messungen/2026-11-28-grooves-skalen-rot.md) |
| `beat-eighth` | the page BEAT in the pattern menu gets a fifth value `8` (eighths) | red, blue | [measurement](messungen/2026-10-29-beat-achtel.md) |
| `touch-scale-zero` | TOUCH SCALE RANGE goes down to 0: X plays the root note everywhere | red, blue | [measurement](messungen/2026-10-30-touch-scale-null.md) |
| `value-popup` | a key pressed while the value window stands after a knob turn closes the window and does what it does without the window (Korg's firmware swallows the first press, MENU, WRITE and SHIFT + key need a second one there); LPF, HPF, BPF leave the window up; the main dial closes the window too and takes effect, also in the menu, EXIT leaves the menu at once; PART MUTE takes effect once | red, blue | [value window](hintergrund/display.md#werte-fenster-nach-einem-regler) |
| `import-slots` | the target selector of DATA UTILITY > SAMPLE > IMPORT SAMPLE runs from the first slot the firmware accepts (19 on Korg's red, 275 with Hacktribe) to 999, so a factory sample can be replaced | red | [measurement](messungen/2026-11-16-import-werks-slots.md) |
| `egg-sample` | the easter egg loads the sample BLECH onto slot 500 (4-bit ADPCM in the image, spread over free areas); without room in the DSP memory a message shows instead of the show. Also for DRAW WAVE on 499: the voice finds 499, EXPORT ALL SAMPLE leaves it out, IMPORT SAMPLE skips 499 and 500 ([DRAW WAVE](hintergrund/firmware-extras.md#draw-wave-sample-499)) | red | [sample 500](hintergrund/firmware-extras.md#sample-500) |
| `stage2-memory` | memory of its own for stage 2 of the insert effects in the DSP program (Korg's stages overwrite each other otherwise) | red | [measurement](messungen/2026-11-13-stufe2-speicher.md) |
| `voice-refresh` | rest rate: the voice service refreshes a sounding part whose values stand still only on every 8th visit instead of every one; that lowers the load when many parts sound (measured in the emulator, open on the device) | red | [measurement](messungen/2026-12-03-voice-refresh.md) |
| `sample-wave` | waveform while cutting: SAMPLE EDIT shows the sample with markers on START POINT, END POINT and LOOP START POINT, and the picture zooms with START and END; on the main screen OSC EDIT shows in the window SAMPLE START where the sample starts, DECAY/RELEASE how the note fades or where it ends; on a wave OSC EDIT shows how the wave changes; on the blue OSC EDIT and DECAY/RELEASE work for oscillators (measured in the emulator, open on the device) | red, blue | [measurement](messungen/2026-12-24-sample-wellenform.md) |
| `update-guard` | SOFTWARE UPDATE refuses a `SYSTEM.VSB` that is not whole (a copy that was cut off would otherwise erase the flash) | red, blue | [measurement](messungen/2026-11-13-update-schutz.md) |
| `usb-interrupts` | the USB handler clears only the interrupts it has read. Korg's handler clears all; if one arrives exactly in between, the USB connection stands still until the cable is plugged in again (measured in the emulator, open on the device) | red, blue | [USB](hintergrund/usb.md#verlorene-interrupts) |
| `event-queue` | an event (key, clock, step of the start) goes into Korg's event queue in one go. Korg's code locks nothing there; when two tasks queue at the same time an event is lost, and the start can stop on the start image (measured in the emulator, open on the device) | red, blue | [input path](hintergrund/skript-laufzeit.md) |
| `blech-version` | BLECH > VERSION shows the version and the firmware the menu is built for; `node tools/set-version.mjs` rebuilds the files | red, blue | |
| `blech-sysex` | [BLECHTRIBE SysEx](glossary.en.md#blechtribe-sysex): [SysEx](glossary.en.md#sysex) commands of its own from `0x60` for reading RAM and flash and for writing RAM and files on the card (on the blue only the effect records and the stub buffer in RAM; no command writes the flash), plus [DEV MODE](glossary.en.md#dev-mode) (not on the blue) | red, blue | [measurement](messungen/2026-10-15-blech-sysex.md), [DEV MODE](messungen/2026-11-14-dev-mode-sperrbereiche.md) |
| `ifx-quiet` (blue `ifx-quiet-synth`) | the DSP does not compute silent parts and switched-off insert effects: a muted part rests after 5 seconds without a note and 5 seconds of full silence, the next note wakes it; with IFX ON off the insert effect is skipped and starts empty when switched on again; two-stage effects, the limiter and effects with their own LFO (chorus, flanger, phaser, tremolo, level mod such as Pumper and Slicer, ring mod) keep computing and stay on the beat, and a part with such an LFO does not rest while muted; 1.5, heard on a red device, no device test on the blue | red, blue | [measurement](messungen/2026-11-24-ifx-dsp-last.md) |
| `blue-resampling-dsp` | resampling on the blue: SHIFT + REC records the master output in mono, the DSP writes the recording into the sample memory itself, WRITE stores it as a `[User]` sample in `Sample/e2sSample.all`; the operation sits in the runtime code of `user-samples`; 1.5, no device test | blue | [resampling on the blue, English](hintergrund/blau-resampling.en.md) |
| `user-samples` | your own samples (`Sample/e2sSample.all`) as oscillators in the group `[User]` on the blue, slot 501 is always `[User]` 1, plus DATA UTILITY > SAMPLE > IMPORT SAMPLE (folders like Korg's browser) and SAMPLE EDIT with ONE SHOT, REVERSE, DECLICK and DELETE SAMPLE (empties only this slot); 1.5, no device test | blue | [measurement](messungen/2026-11-12-blau-sample-import.md) |

### Patches that are in no set

| Patch | What it does | Build | Evidence |
|---|---|---|---|
| `usb-name` | USB device name "Electribe 3" for the name and the two ports; a checkbox in the patcher, off by default (DAW mappings hang on the port name); open on the device | red, blue | `tools/patch/usb_name.py`, `test/usb-name.test.mjs` |
| `ifx-idle` | a part that is silent for 5 s gets the insert effect Punch; it does not bring the part's own effect back reliably, so it is in no set | red, blue | [measurement](messungen/2026-10-18-ifx-ruht.md) |
| `lang-de` (generated) | BLECH menu and Korg's main menus in German, choice English/Deutsch in the patcher | red, blue | [firmware language](firmware-sprache.md) |

### Functions of the runtime in the BLECH menu

These functions have no patch of their own, they are code of the `script-runtime` (`tools/patch/script_*.s`), and many can be switched in the BLECH menu. With EXIT held at power-on ([emergency switch](#the-emergency-switch)) they are off. What every menu entry does is on the page [BLECH menu](plugins/blech-menu.en.md).

| Function | What it does | Evidence |
|---|---|---|
| EXIT shortcuts | EXIT held + WRITE saves the pattern, EXIT held + pad sets the sound of a part back to the values of the bank | [measurement](messungen/2026-10-19-exit-shortcuts.md) |
| Hold STOP | STOP held for half a second silences every part at once, the tail of the master effect stays; measured in the emulator, open on the device | [measurement](messungen/2026-11-22-stop-halten.md) |
| KEY PADS | KEYBOARD held + pad sets the KEY of the pattern (chromatic, pads 13 to 16 shift the octave) | [measurement](messungen/2026-11-07-key-pads-eingebaut.md) |
| FILTER TOGGLE | SHIFT + LPF, HPF or BPF switches the part's filter off, and on again with the last type | [measurement](messungen/2026-11-08-filter-toggle-eingebaut.md) |
| AUTO SAVE | saves the global values and the BLECH settings when you leave the page or the menu | [measurement](messungen/2026-11-09-auto-save.md) |
| BPM GLIDE | two pages (GLIDE CHAIN, GLIDE SWITCH): the tempo glides to the next pattern; 1.5 | [measurement](messungen/2026-11-15-bpm-glide.md) |
| CUT, CUT BY | two pages behind the part menu, per part OFF or 1 to 16 (bytes 46 and 47 of the part block in the pattern): a note of a part with CUT n ends every other part with CUT BY n; red and blue, 1.5 | `tools/emu/cut_groups_cases.py`, [measurement](messungen/2026-12-07-cut-gruppen.md) |
| USB AUDIO | FEATURES > USB AUDIO (OFF by default): the sound of the Electribe goes over the USB cable to the app, from the next start on; 1.5, checked by ear on a red device, no device test on the blue | `tools/patch/script_usb_audio.s`, [USB](hintergrund/usb.md#usb-audio) |
| LOAD METER, BATTERY % | CUSTOMIZATION > DISPLAY: the load of the main processor and the charge of the battery in percent on the main screen | [load](messungen/2026-11-14-energie-befunde.md), [battery](messungen/2026-11-16-batterie-prozent.md) |
| IDLE SAVE | CUSTOMIZATION > POWER SAVE > IDLE SAVE: without a touch the display light and the LEDs dim after 2, 3 and 4 minutes, after 5 they go dark. OFF, ON or BATTERY ONLY (the default): with BATTERY ONLY the device stays awake on the adapter and plugging it in wakes it at once. BATTERY ONLY writes the settings as version 6, which BLECHTRIBE before 1.5 refuses (1.4.10 too); 1.5 | `tools/emu/idle_save_cases.py`, [measurement](messungen/2026-11-14-energie-befunde.md) |
| ORIG | the little sign ORIG on every page whose setting differs from the saved state | [measurement](messungen/2026-11-11-orig-und-karte-spaeter.md) |
| Customization | bottom LEDs (METER, COLOR, OFF), display light, colour before the start image already | [measurement](messungen/2026-10-14-blech-anpassung.md) |
| Settings in the flash | the flash is the main store of the BLECH settings (two sectors `0x7FD000`, `0x7FE000` in turn); a card with a valid file wins unless it is only stale; after a card change the display asks `SAVE TO FLASH?` | [measurement](messungen/2026-11-13-einstellungen-flash.md) |
| Card after the start | the guard of the playing aids (`tools/patch/card_gate.py`) reads the card contact; a card put in or changed later brings its settings file | [measurement](messungen/2026-11-11-orig-und-karte-spaeter.md), [settings](messungen/2026-11-12-karte-spaeter-einstellungen.md) |
| Folder takeover | when `Sample/e2sSample.all` or the pattern backup is missing in `KORG/blechtribe`, the display asks at the start whether the old folder (`KORG/hacktribe`, `KORG/electribe sampler`, on the blue `KORG/electribe`) should be copied; nothing is deleted or overwritten | [measurement](messungen/2026-10-19-ordner-uebernehmen.md), [blue](messungen/2026-10-29-blau-ordner-uebernehmen.md), [folder and backup](messungen/2026-11-09-blechtribe-ordner.md) |
| Patterns folder (red, 1.5, no device test) | EXPORT/IMPORT PATTERN and ALL PATTERN work in `KORG/blechtribe/Patterns/`; IMPORT SAMPLE keeps its own [WAV folder](messungen/2026-12-09-import-browser-pfad.md); the start loads no pattern file, a backup comes back only through IMPORT ALL PATTERN | `tools/patch/script_patterns.s` |
| Sample category (red) | page CATEGORY in SAMPLE EDIT (category 0 to 17, WRITE saves the sample on the card, without WRITE the old one is back after a restart) | [measurement](messungen/2026-11-21-sample-kategorie.md) |
| DECLICK (red) | page DECLICK in SAMPLE EDIT after ONE SHOT: ON plays START, LOOP and END from the nearest zero crossing of all channels (for stereo without a shared one the smallest \|L\| + \|R\|, window 128 frames), the sample and its stored points stay; 1.5, no device test | [sample file](hintergrund/sample-datei.md#declick-in-sample-edit-rot-und-hacktribe-ab-15) |
| TURN MONO (red) | page TURN MONO in SAMPLE EDIT, only for stereo samples: after Korg's `Are You Sure ?` the sample becomes (L + R) / 2, the points stay, the confirmation writes it to the card; 1.5, no device test | [sample file](hintergrund/sample-datei.md#turn-mono-in-sample-edit-rot-und-hacktribe-ab-15) |
| ONE SHOT (red) | page ONE SHOT in SAMPLE EDIT after PLAY LEVEL: ON puts LOOP START on END POINT, WRITE keeps it, EXIT without WRITE drops it; 1.5, no device test | [sample file](hintergrund/sample-datei.md#one-shot-in-sample-edit-rot-und-hacktribe-ab-15) |
| REVERSE (red) | page REVERSE in SAMPLE EDIT after ONE SHOT: ON turns the sample around, OFF turns it back; 1.5, no device test | [sample file](hintergrund/sample-datei.md#reverse-in-sample-edit-rot-und-hacktribe-ab-15) |
| Boot menu (red and blue) | MENU alone at power-on lists the VSB files in `KORG/blechtribe/System`; MENU or WRITE after `Are You Sure ?` loads the chosen one only into RAM and starts it, the flash stays untouched, every error starts as always; the red also starts a blue firmware, with its sounds from `KORG/blechtribe/PCM/PCM.VSB`; 1.5, no device test | [boot menu](hintergrund/boot-menue.md) |
| Presets from the card | `KORG/blechtribe/Presets/e2sFx.all` is checked at the start and loaded into the preset and modulation tables, never into the flash | [measurement](messungen/2026-10-22-sammeldatei-karte.md) |
| Media folder | `KORG/blechtribe/Media/`: the start reads the loading animation `loading.blla` from it; the app puts start images (`<name>.bmp`, picked on the device with SPLASH IMPORT) and `loading.blla` there over USB (INFO flag `0x8000`); 1.5, USB checked in the emulator only | [loading animation](hintergrund/ladeanimation.md#von-der-karte) |
| Effect slot on request | SysEx FX SLOT extends the insert or master menu in RAM up to the requested slot (at most 100), never shorter; after switching off the firmware's length counts again; 1.5, no device test | [effects](hintergrund/effekte.md#freier-effektplatz-hinter-dem-menü-fx-slot) |
| Display while writing over USB | the box TRANSFER over the whole display with file name, bar and percent while the computer writes a file to the card; a running pattern stops first and does not start again by itself; keys, pads and knobs are locked meanwhile, POWER works; 1.5, bar seen on a red device, no device test on the blue | [USB](hintergrund/usb.md#anzeige-transfer-beim-schreiben) |
| Display while reading over USB | the same box with READING while the computer reads a whole file from the card; a running pattern plays on in time; PLAY, STOP and POWER work, everything else is locked meanwhile; no device test | [USB](hintergrund/usb.md#anzeige-reading-beim-lesen) |
| SD card in the app | the page `Device -> SD card` shows all folders and files of the card over USB and can download, upload, edit, rename, delete and create them; a file gets its name only once it is whole on the card; only in the app, 1.5, no device test | [USB](hintergrund/usb.md#ganze-karte) |
| The device from the computer | the frame hook takes commands that `KORG.exec` leaves; keys, knobs, pads and touchpad go to the device that way, also from the drawing of the device in the app, plus the [test mode](test-modus.md) | [measurement](messungen/2026-10-29-test-modus-fernsteuerung.md) |

Pattern change, TAP motion, note assistant and dice need a card that was there once since power-on ([measurement](messungen/2026-10-18-karte-gezogen-tap-blinkt.md)).

All of them apply together. The page applies them in the browser, and the result is byte for byte the one that
`tools/patch/apply.mjs --set data/patches/blech.json` produces (measured on our own files).

### Which firmware you can start from

The page starts with four questions before the four steps; a click on a card leads straight to the next one: "Which Electribe do you have?" (Electribe 2 or ESX-1; the ESX-1 leads to its own way, see
[esx-patcher.md](esx-patcher.md#die-seite-patcher), German), "What color is your Electribe 2?" (blue, red, grey, black),
"Which firmware runs on it?" (Original, Hacktribe, BLECHTRIBE, BLECHTRIBE + Hacktribe) and "What do you want?" with the
goals that can be reached from there (`goalsFor` in `src/patcher.mjs`). From the original: BLECHTRIBE or BLECHTRIBE +
Hacktribe. From Hacktribe: also back to the original. With BLECHTRIBE already on it, the same BLECHTRIBE (with or
without Hacktribe) comes first, with the line "The app loads Korg's firmware and builds BLECHTRIBE again", then the other
BLECHTRIBE and back to the original. On the blue with Hacktribe, BLECHTRIBE without Hacktribe goes only through the
original. Every goal builds on Korg's firmware, which the app loads itself; the patcher never asks for the file from the
card. The finished file goes into the folder the running firmware reads (`runningFolder`, `KORG/blechtribe/System/` under
BLECHTRIBE). Step 1 shows Korg's file for the right Electribe (always the red one for Hacktribe); "Your own
firmware" opens the field for a file of your own. The choice sets the route on Korg's original and the Electribe for the head; an Electribe on the cable wins.
Dropping a file right away skips the questions. Every step has a back button.

- **Hacktribe 2.02** (the file from Hacktribe's package, sha256 `7cb4825c...`): optional, for those who already use Hacktribe.
- **Korg's original 2.02** (sha256 `1d0f0689...`, the value Hacktribe's own patch script checks): the page
  offers two ways.
  - **"BLECHTRIBE"**: the patches go straight onto
    Korg's file. Built and checked in the emulator, **open on the device**
    ([measurement](messungen/2026-10-14-stock-blech.md), German).
  - **"BLECHTRIBE + Hacktribe"**: the page first
    turns Korg's file into Hacktribe's file and then adds BLECHTRIBE. It needs Hacktribe's `hacktribe-2.patch`, see
    [below](#a-file-that-already-has-blechtribe). If you dropped your file without the four questions, the checkbox
    "Patch Hacktribe too" chooses this way.
- **Hacktribe on the blue Electribe 2.** Hacktribe is the Sampler's code and runs on both. If you dropped your file without the four questions, or if the file
  or the cable names another Electribe than the one you chose, step 2 asks which Electribe it is for (preset from the
  file's head, or from an Electribe connected over USB). Only the file head differs, and it follows the firmware that runs during the update: a Hacktribe file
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

Step 2 also asks for the language of the menus on the device: English (chosen at first) or Deutsch. German adds the patch
`lang-de` for the file's build, so the BLECH menu and Korg's main menus show German; English leaves it out.
German is only available through the app; the files on the release page are English
([firmware language](firmware-sprache.md), German).

### A file that already has BLECHTRIBE

Only an original file gets patched. A file that has all or part of BLECHTRIBE on it (dropped under "Your own firmware") is
no base for the patcher:

- **Korg red and blue:** the app loads Korg's original and takes it in place of the file once Korg's licence is
  accepted. In the browser the message names Korg's unchanged `SYSTEM.VSB` 2.02 from Korg's zip.
- **Hacktribe:** the message names the two ways to the original: your own Hacktribe file without BLECHTRIBE, or Korg's
  2.02, which the app turns into Hacktribe with `hacktribe-2.patch`.

A new version therefore always goes onto the original. You choose the device name and the language anew.

**Why `hacktribe-2.patch` comes straight from Hacktribe.** Hacktribe's README says that the contents of its `patch`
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
itself: filters for the synth and extra effects. Korg's build lacks Hacktribe's SysEx commands `0x52` to `0x57`
([original in the emulator](messungen/2026-10-14-stock-emulator.md), German); BLECHTRIBE replaces them with commands of
its own, so the editor's live mode works and the effect editor reads and writes Korg's presets live
([effect editor on Korg's original](messungen/2026-10-15-effekt-editor-original.md), German).
On Korg's blue firmware BLECHTRIBE SysEx reads RAM and flash and writes only the 200 effect records and the stub buffer
in RAM, and files on the card.
The BLECH menu, plugins, MFX 2 and the start image editor run on Korg's build in the emulator.

## The start sequence

At power-on:

1. The ROM boot loader in the chip (fixed) loads the boot program from the flash.
2. The boot program `0x000000` to `0x005E74` loads the firmware.
3. The firmware starts at `0xC0000070`. The first instruction of the file (`0xC0000000`) jumps there; the emulator runs
   it too, so a broken one fails the check. Whether the boot program goes through it is **open**.

The rescue paths lie in the firmware itself ([measurement](messungen/2026-10-08-emulator-boot.md), German):

- the panel exchange at the start, `0xC0028940`; with a wrong or missing answer a panel update with the display "00".
- keys held at the start, `0x91`, start modes at `0xC002882C`.
- the update prompt "SOFTWARE UPDATE / press ENTER" when the marker at flash `0x220000` is missing, `0xC0029D78`.

Before all three the firmware already draws the start image ([measurement](messungen/2026-10-10-startphase.md), German).

## The rules a patch must follow

These rules exist because a firmware that hangs before its rescue paths is only recoverable with a JTAG
probe, even if nobody touched the bootloader.

1. **No patches in the start phase.** Patches set themselves up on first use (first MENU, first key
   combination), not at start. The exceptions are data whose format the card knows and checks (the start
   image) and the few spans a patch lists under `startPhase` with a reason; the check allows exactly those
   and reports them. Many patches of the set carry such spans, with the reason in their JSON file: the theme for the
   bitmaps of the fonts, the boot menu for its check of the held MENU key behind the rescue paths.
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
5. **Patches do not write to the flash**, except through the firmware's normal storage paths. Only the start image
   editor, the table of MFX 2 (`0x7E8000`) and the BLECH settings (two sectors in turn) have sectors of their own; they
   too write with the firmware's flash function.
6. **DSP patches** are a class of their own without a safety net: the DSP program is loaded at start, the
   emergency switch cannot reach it and the emulator plays no sound. They are `tube-curve`, `stage2-memory`, `ifx-quiet`
   and, on the blue, `blue-resampling-dsp`.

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
   it writes on the user's WRITE and with AUTO SAVE when you leave the menu, and reads the file list when the list of MANAGE PLUGINS opens and the description of a plugin when its page DESCRIPTION opens, always with
   the menu screen open. The BLECHTRIBE pages that sit in DATA UTILITY (EXPORT ALL PLUGINS) are that menu screen; the firmware's
   function list is closed then.
2. Write only on an explicit request (`korg.store.save()`), with at least 50 frames (2 seconds) between two
   writes.
3. A file is written whole in one go and never replaced in place: two files take turns with a generation
   number and a CRC-32, so after an abort (power loss, card pulled) the previous generation stays readable.
4. A failure is counted and not repeated, and the firmware keeps running.
5. No file is deleted or renamed. Only the start creates folders: `KORG/blechtribe` and the subfolders BLECHTRIBE needs in it, where they are missing.

A measurement of writing through FatFs on the device is missing (**open**).

### Code areas of the plugin runtime

The runtime's code sits in two sections that `tools/patch/script_hooks.py` builds from one source (`.org`; calls between the sections are ordinary branches). State of 2027-01-02, measured on the built set (Hacktribe, Korg's red and blue original 2.02):

| Area | Addresses | Content | free (Hacktribe, red) | free (blue) |
|---|---|---|---:|---:|
| MORE3, section 1 | `0xC0150300` to `LANG` (`0xC016DC00`) | VM, hooks, card, menu, display, store, hardware, sample edit and everything not in section 2 | 4,396 bytes | 13,092 bytes |
| MORE4, section 2 | `0xC014B400` to `0xC014EE00` | the rarely run files: `script_hsv`, `script_seq`, `script_init`, `script_objects`, `script_led`, `script_audio`, `script_card_gate` and the spectrum code (`code2_files` in `build()`) | 868 bytes | 5,796 bytes |
| Language window `LANG` | `0xC016DC00` to `0xC0170000` | `lang-de`, 9 KiB, 7,448 bytes used (Hacktribe) | | |

New code goes into the source that needs it; the file list `files` in `build()` fills section 1, `code2_files` section 2. When one runs over, the build stops with "the code area runs over" or "the second code area runs over". `0xC0148880` to `0xC014EE00` is `FF` in all three originals (runs in `data/patch-ram.mjs`); the update guard's code starts at `0xC014EE00`. The start of the run is not free, though: on Hacktribe it holds the groove table (file `0x143C00`, 96 slots of `0x140`, up to `0xC014B300`), whose empty slots are only `FF` and which users fill (`userDataRanges()`), and on red `grooves-scales` and `egg-sample` fill the run up to `0xC0149398`. So section 2 starts at `0xC014B400`; `test/patch-file.test.mjs` checks that no patch writes into user data. The same neighbourhood already runs code on the device (`ht-osc`, `beat-eighth`, `last-pattern` from `0xC014F000`). Not touched: `CODE_START` (`0xC01A6000`, owned by the loading animation) and the 19 KiB `0xC019A400` to `0xC019F000` (sample swap and SysEx).

RAM state behind DECLICK (state only, no code), one slot per feature so no two take the same address: `DUG_STATE` (64 bytes, DATA UTILITY groups) and `PREVIEW` (256 bytes, IMPORT SAMPLE preview), then the rest up to `0xC018FD4C` as a reserve (`ram_areas()`), then the queue for short MIDI messages during an answer over USB (`USB_REPLY`, 264 bytes, `script_usb_reply.s`), then the state of IFX sleep (`IFX_QUIET`, 160 bytes, `script_ifx_quiet.s`), then one word for the firmware write time of a frame that does not count against a plugin's time budget (`WRITE_CLOCK`, `script_media.s`); the last 8 bytes up to `0xC018FF00` hold the card driver lock (`CARD_LOCK`, `script_card_lock.s`). A feature replaces its slot in `ram_areas()` with its own `area()` entry at the same address and the same end or shorter; it only grows by moving the reserve behind it, never over the neighbouring slot.

### RAM of the patches

The patcher checks changes to the file: two patches that write the same bytes are refused. What a patch keeps in RAM
at run time on top of that (state words, buffers, file buffers, a pool, the menu state) is not in the file, so every
patch names it next to `changes` (fields in `src/patch.mjs`):

- `ram`: memory of the patch itself, each entry `at`, `length`, `what` and `source`. `source` says where the size comes
  from, `<file>:<SYMBOL>` in the tool that builds the patch; the tools write the entries from their own constants.
  A patch without RAM of its own says `"ram": []`.
- `shares`: a word inside another patch's area that this one reads or writes (`with` is the owner's id). It has to lie
  wholly in an area the owner lists in `ram`; without the owner (the patch is applied alone) it only has to stay clear of
  other areas and written bytes. Examples: `mfx-switch` and `load-bar` read words of the
  plugin runtime's menu state; the other way round the `script-runtime` writes the setting words of `pattern-switch`,
  `tap-motion`, `note-assistant` and `touch-sync`.
- `dspRam`: memory of the patch in the DSP address space, also with `at`, `length`, `what` and `source`. It is checked
  apart from the ARM RAM. An area has to lie wholly in a measured free run from `data/dsp-ram.mjs` and must not overlap
  another DSP owner. The fixed state of the tube curve and of stage 2 is listed there with its owner; the gaps between
  them are not reserved by that.

RAM above the image is used by two patches on the red, both in `0xC274F000` to `0xC4000000` (`HIGH_RUNS` in
`data/patch-ram.mjs`): the sample swap (buffers up to `0xC276F000`, upper cache from `0xC2797000`) and, between them,
the `script-runtime` with the plugin pool, `0xC276F000` to `0xC278F000` (128 KiB), and the sound buffer of USB AUDIO, `0xC278F000` to `0xC2797000` (32 KiB). The blue has no sample swap; besides the pool and the sound buffer the boot menu of the
`script-runtime` uses `0xC27FF000` to `0xC3000000` and `0xC3BF0000` to `0xC3E20000` there. Korg's blue firmware does not use the area: it
keeps its stacks lower (SP `0xC177FDFC`), and in the emulator the blue 2.02 reads and writes no byte above
`0xC274F000` over start, PLAY and STOP (source: measured in the emulator, not checked on a blue device). The pool needs
no start value: the runtime fills every entry and all variables with zero when it loads a plugin.

`0xC01D7000` to `0xC01F7000` (128 KiB in the FF block of the image) is meant for code. `voice-refresh` uses its start: code up to `0xC01D7240`, behind it its state (`0xC01D7240`, 64 bytes) and its table (`0xC01D7400`, `0x700` bytes), both listed in `ram`. From `0xC01D8800` sits the DSP program of IFX sleep (1196 bytes, bytes the `script-runtime` writes and uploads to the DSP at start). The sample swap takes its end, `0xC01F6000` to `0xC01F7000` (`SEEK_CODE`), and lists the unused rest of that piece in `ram`. Right before it sits the fourth section of the SysEx commands (`BOOT_AT`, `0xC01F5C00` to `0xC01F6000`): name and path of the extra firmware and of the Media files, and FOLDER LIST (`tools/patch/blech_sysex.py`). Between them lies the loading animation's section for every build (`0xC01D8000` to `0xC01D8800`, `BAR_CODE` in `tools/patch/load_bar.py`) and the player of the power-off animation (`0xC01DE000` to `0xC01DE200`, `tools/patch/power_off.py`), and the section of the command for the whole card (`0xC01F3000` to `0xC01F4000`, its memory up to `0xC01F4C00`, `tools/patch/card_files.py`), USB AUDIO (code `0xC01DE200` to `0xC01DFC00`, `USB_CODE` in `tools/patch/script_hooks.py`, state `0xC01DFC00` to `0xC01E0000` in `ram`, its ring of 32 KiB in `ram` from `0xC278F000`), behind it recording over a chain (`0xC01E0000` to `0xC01E0800`, `tools/patch/rec_chain.py`) with its state (`0xC01E0800`, 112 bytes, listed in `ram`), the touchpad on the beat (code `0xC01E0900` to `0xC01E0C00`, state of 16 bytes behind it in `ram`, `tools/patch/touch_sync.py`) and on the red Build Mode (`0xC01E9000` to `0xC01F3000`, `tools/patch/build_mode.py`), plus the waveform while cutting (code `0xC01D9000` to `0xC01DB000`, state `0xC01E4000` to `0xC01E8000`, listed in `ram`, `tools/patch/sample_wave.py`), the rest is free. On the blue `user-samples` uses `0xC01E8000` to `0xC01F2B30` there: the A/B table per part for all oscillators including `[User]` 1 to 499.

The block of Blechy at `0xC0184000` is not in `ram`: it is among the bytes the file writes (`changes`), and the runtime only reads it.
What a patch writes into firmware objects it does not own (the display buffer, the ring to the panel) is not
declared. Flash locations are not RAM either.

`test/patch-ram.test.mjs` fails when two patches of the set overlap in written bytes or declared RAM on either build
(Hacktribe, Korg's own), when an area reaches into the bytes another patch writes, when a `shares` lies in no area of
its owner, or when an area does not lie wholly in a free `FF` run of the image (`data/patch-ram.mjs`); outside the
image the message names the protected region of `data/protected.mjs` it hits. `applyPatches` refuses such a set too.
With `E2_VSB` (and `E2_STOCK_VSB`) another test checks that every declared area in the image is `FF` in your firmware.

## The check in the emulator

Step 3, "Test", offers "Quick test" (the default: start and rescue paths only), "Full test" (also the cases of every
patch) and "No test" (only with a checkbox that you know the consequences). With one of the two tests the page releases the
download only after the emulator has checked your patched copy. The check requires that

1. the patched firmware boots to the main screen,
2. without the marker at flash `0x220000` the update prompt appears,
3. the start modes with held keys are reachable, the emergency switch included,
4. with a wrong panel version the panel update path appears,
5. the patched functions run through fixed operating sequences without an assertion,
6. no change lies in a locked area,
7. the interface to the DSP holds: the start loads an effect into every part and the master, no field stays silent, no
   part is off, pad 1 and the pattern open and close voices, and every transfer to the DSP is complete.

Points 1 to 4 and 6 are `tools/emu/check.py` on the page Patcher; point 7 is `tools/emu/dsp_cases.py` and runs for every copy. Point 5 is built for
most patches (their cases in `tools/emu/*_cases.py` run when the copy carries the matching hook). The
plugin runtime has its own cases in `tools/emu/script_cases.py`, which `check.py` does not call. The check
also passes with an empty flash, which is what most users have, and with a full flash image of your own
device. A copy whose input and output SHA-256 are in `data/patches/verified.json` needs no run with the quick test. Korg's original needs a few allowances (it shows a loading bar over the start image and takes longer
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

**Over USB.** With an Electribe running BLECHTRIBE on the cable, step 4 offers "Write to the device over USB"
next to saving and the download, for every goal, back to the original too. `storeUpdateFile` in
`src/usb-update.mjs` puts the copy as `SYSTEM.VSB` into the running firmware's folder, reads it back and checks size
and SHA-256. Nothing else goes onto the card: every build starts from the original firmware the patcher downloads or
you pick. The message then names the way to
SOFTWARE UPDATE on the device. When the wizard says Korg's firmware or Hacktribe runs, the button is not there: that
firmware takes no file over USB.

**As an extra firmware for the boot menu.** With a red Electribe running BLECHTRIBE on the cable, step 4 can also put the checked copy on the card under a name, as `KORG/blechtribe/System/<NAME>.VSB` next to `SYSTEM.VSB`. The name has 1 to 16 letters, digits, `-` or `_`, and is never `SYSTEM`. The list below shows the firmware files on the card with their size, and deletes them; `SYSTEM.VSB` always stays. Every block is read back from the card, then the app compares the size and deletes the file again on any error. Hold MENU at power-on and the [boot menu](hintergrund/boot-menue.md) (German) starts it in RAM, the installed firmware stays. The red also starts a blue firmware there when the sounds of the blue are on the card as `KORG/blechtribe/PCM/PCM.VSB`. The name rule holds only for writing and deleting over USB: the boot menu starts every `.VSB` in the folder whatever its name, also one copied with a card reader. The blue's firmware takes no extra VSB files over USB, so the section stays hidden there; its boot menu starts files that came into the folder with a card reader. Measured in the emulator (`sysex_cases.py`, group `boot_file_cases`), open on the device. Without the app and without a card reader the same works from the command line: `python3 tools/device/usbfile.py boot put NAME FILE.VSB` puts the file there as `<NAME>.VSB`, `boot list` shows the VSB files of the folder, `boot delete NAME` deletes one. Like the app it checks the name, the size (exactly 0x200100 bytes) and the INFO flag, and deletes the file again on any error (test: `tools/device/test_usbfile.py`).

**Trying it first in the emulator.** The button "I'm afraid my device will break" puts your copy on the
virtual card as the update file and inserts the card; your own file (Hacktribe) runs in the emulator. In
the emulator, DATA UTILITY, SOFTWARE UPDATE shows "Next Version 2.02", so the file is found. The service
never touches the other card folders: whoever wants the files of `KORG/hacktribe/` in `KORG/blechtribe/` on the
virtual card copies the folder in the file manager ("Open" in the card field), like on a real card.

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
`KORG/electribe sampler/System/` is good for that. The page "Blechy" in the app walks through the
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

### Which patches fit

Every patch carries `builds`, the list of firmware builds it is made for (`hacktribe`, `stock`, `synth`; without it only
`hacktribe`). Patches with the same `id` are variants of one change, one per build; the build of the base picks the
variant (`selectFor` in `src/patch.mjs`). When a patch has no variant for the build, the whole set is refused and nothing
is applied by half, unless the patch names the build in `notNeededOn`: it is skipped there because the build already has
the change, as `synth-filters`, `ht-osc` and `grooves-scales` on Hacktribe.

`identifyBase` in `src/firmware.mjs` recognises the base. The real check are the hashes of the bytes that every patch
replaces.

### Hooks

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
the matching key rejects that firmware with a note of its own, and an unknown key is refused.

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
- A fallback firmware (a small menu of our own before Korg's first instruction that starts an unchanged firmware from
  free flash). No code for it exists in the repository; the built [boot menu](hintergrund/boot-menue.md) (German) runs
  later and starts from the card.
- Point 5 of the checks before the export for all patches.

Open measurements:

- The calculated addresses in the `FF` blocks: on the device the code of MFX 2 is measured and the code of USB AUDIO
  ran, the rest of the blocks is open.
- On the device, with a measurement of its own: writing the card through FatFs, the start image editor, the plugin
  runtime and the BLECH menu.
- Whether the start image editor can save to flash `0x7F0000` on the device (the place is derived).
- Free RAM for code loaded later.
- The real `hacktribe-2.patch` in the patcher: so far tested only with a self-made bsdiff.
- The rescue for a firmware that no longer starts.
- DSP: the exact model and the layout of the master path (the load format is measured, see
  [DSP, first look](hintergrund/dsp-erster-blick.md), German).

The memory map is in [speicherbereiche.md](speicherbereiche.md) (German).
