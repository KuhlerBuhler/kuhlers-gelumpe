# Build Mode

Building a sound layer by layer: the red Electribe records a short pattern, puts the result on part 1 of an empty pattern, and the
next layer goes on top. This happens in a workspace beside the 250 patterns. German: [build-mode.md](build-mode.md).

Built for 1.5, for Hacktribe and Korg's red 2.02. The flow is checked with a model (`tools/patch/test_script_build.py`) and in
the emulator (`tools/emu/build_mode_cases.py`); the run on the device is **open**.

## How to use it

1. `BLECH > FEATURES > BUILD MODE` opens the workspace with an empty pattern. Samples that are not playing are unloaded first.
2. EDIT◄/► turns the pages: BUILD, STEPS, LOOP START, LOOP FINE, MONO/STEREO, NORMALIZE, CUT SILENCE, FADE OUT, then Korg's pages
   for pattern and part, STEP EDIT and PART UTILITY. In the last two MENU opens the functions, EDIT◄/► turns their pages and EXIT
   leads back. Behind them are SAVE PRESET, LOAD PRESET and PLUGINS; EDIT◄ is the quickest way there from BUILD. STEPS says how many steps are recorded (1 to 64, 4 at the start).
3. WRITE records. While samples of the pattern are still missing the display shows `WORKING...` until they are loaded; EXIT calls
   that off. A sample that is not on the card holds nothing up. When loading makes no headway for ten seconds, WRITE records nothing and
   says `SAMPLES NOT LOADED`. The recording ends after the chosen steps, is raised to -0.3 dBFS and faded out, and then plays on part 1.
   While `CONTINUE?` or the name page stands, every pad plays the result.
4. `CONTINUE?` with YES opens the next step: an empty pattern in which step 1 of part 1 plays the result. NO brings the name page,
   where WRITE saves a single sample to the card and ends Build Mode. EXIT drops the recording.
5. On the page BUILD the dial goes through the steps. MENU blinks until it loads the sound of the step shown.
6. After a change to an earlier step the display shows `RESAMPLE NEEDED` and WRITE blinks. Only WRITE records it and the steps
   behind it again.
7. EXIT on the page BUILD asks `LEAVE BUILD`. After that the previous pattern is back.

At most 16 steps. When the memory runs out, `CLEAR HISTORY` asks: the last result stays, the steps before it go. `TOO LONG` means
that the recording does not fit even then.

When a recording does not work out, the display shows `RECORDING FAILED` with a number. The pattern and all steps stay, WRITE tries
again. The number says which order got stuck (`WHY` in `tools/patch/build_mode.py`).

- **SHIFT + pad 13** (COPY PART) copies a pad with its sound and steps to another one, as outside Build Mode: MENU, choose the source
  under "Select Pattern", MENU, press the pad of the source, then the pad of the target. `BUILD MODE`, the open step, comes first; the
  dial leads to all 250 patterns. Right behind `BUILD MODE` is the pattern Build Mode was opened from, with the changes not yet saved
  in it.
- **SAVE PRESET** saves the pattern of the open step and the recording settings to the card under a name. MENU opens the name, WRITE
  saves. When the name exists, `REPLACE PRESET` asks. Pads that play the result of the previous step are empty in the preset, as that
  sample exists only in Build Mode.
- **LOAD PRESET** shows the saved presets, the dial picks, MENU loads. The preset replaces the whole pattern, part 1 as well. When the
  pattern was changed, the device asks first. The result of the previous step stays loaded: it is the last entry of the OSC knob, usually
  sample 999.
- **PLUGINS** shows the plugins the BLECH menu has under GAMES and TOOLS, for example Spettro with the spectrum of the selected pad. The
  dial picks, MENU opens, EXIT leads back to Build Mode. While a plugin is open, pads, knobs, PLAY and STOP play as usual. WRITE, MENU
  and the dial go to the plugin only: they save no pattern and change to no other.

Presets are pattern files in `KORG/blechtribe/Build`. Build Mode shows up to 48.

The workspace is no pattern of the memory: CHAIN TO and a MIDI program change do not switch it.

## Structure

- **Surface:** `script_build.s`, `script_build_take.s` and `script_build_preset.s` in the runtime. `build_input` takes the keys, `build_frame` does
  everything else, once per frame.
- **Sample memory:** only the step of the [sample swap](sample-swap.md) touches it. The surface writes an order into the block at
  `0xC01F2F00`, `build_orders.py` carries it out: read, install, delete, save, unload, lend memory and give it back, find a free slot.
- **Steps in between:** `0xC27A0000..0xC3FFD000`, a part of the upper cache that the swap gives up while Build Mode is on. It holds
  the previous pattern, a pattern and a result per step, and a table of them. The card only gets the sample that is saved.
- **Hearing the result:** `bld_hear` takes Korg's way from SAMPLE EDIT, like the preview in [IMPORT SAMPLE](sample-swap.md): `0xC007F2B4`
  keeps the pattern and puts the result on all 16 parts, `0xC007F130` brings the pattern back (read).
- **Empty pattern:** Korg's template at `0xC00CFF58` has a beat on part 9 (measured: both red firmwares). `bld_blank_pattern`
  switches every step off.
- **Presets:** a file as EXPORT PATTERN writes it, 0x100 bytes of header and the pattern. From 0x24 on the header holds `BLD1` and the
  recording settings. Nothing is loaded before the whole file is read and checked.
- **Korg's menus:** the pattern menu (screen 3) and the part menu (7) show the page their own object remembers. The page in the
  message of `0xC0083D28` does not count. Build Mode sets it first with `0xC007D3C0` and `0xC007BFD0` (measured in the emulator,
  case `pages`).
- **External clock:** during the recording Build Mode notes when the first step came and how far the sequencer is. The start and the
  end of the sample follow from that.
- The patch needs `sample-swap` and `pattern-switch`.

## The end of a recording

The address where the DSP stops a recording is the DSP word `0xFF903208`
([recording in the DSP](../messungen/2026-11-17-native-aufnahme.md), German).

- **Measured in the emulator** (Korg's DSP code executed, Hacktribe and Korg's red 2.02): with start + 19,200 bytes there, the recording stops at
  exactly 19,200 bytes. The recording after it runs normally once the word has been put back.
- **Measured in the emulator:** at power-on the word is `0x1C65EBC`, which is `[0xC004E238] - 4`. It keeps its value over several
  recordings, the firmware does not set it again.
- **Read:** `0xC0014284` writes to the DSP memory but returns without writing when it gets fewer than 16 halfwords. Build Mode
  therefore reads 16 halfwords, changes the first word and writes all 16 back.

Build Mode puts Korg's end back after every recording, otherwise Korg's RESAMPLING would later stop too early.

## Start and metronome

- **Measured in the emulator** (Korg's DSP code executed, Hacktribe, 17 takes): When a computer listens over USB
  ([USB AUDIO](usb.md#usb-audio-ton)), its sound pauses during the take. The take then differs no more than two takes without
  USB do: up to frame 823 the start of the sound varies with the moment it begins, behind it all are the same.
- **Measured in the emulator** (both firmwares): the first step sounds 54 to 106 frames after the recording starts. Build Mode cuts
  48 frames off the front (`TAKE_LEAD`), so at most 58 frames of silence remain, about 1 ms.
- **Measured in the emulator** (both firmwares): the click of the metronome is heard at the output, while the recording of a silent
  pattern stays completely silent. This holds for the setting On. With Rec 0, Rec 1 and Rec 2 there is no click while recording and
  no count-in.

Source: measurement (`tools/emu/build_mode_probe.py`, `resample_bf`)

## Going on to the next step

The new step plays the result of the one before on part 1, step 1, with MIDI note 60 (the pattern holds the note plus 1, 0 means no
note). At this note a recording made at 48 kHz keeps its pitch.

- **Measured in the emulator**: a step that plays nothing but the result of the one before records it again at the same pitch
  (correlation 0.997 on Hacktribe, 0.9996 on Korg red), without an offset on Hacktribe, 53 frames later on Korg red.
- **Derived** from the start of the recording: every step moves the older layers back by 6 to 58 frames. Over 16 steps that is at
  most about 19 ms.

Source: measurement (`tools/emu/build_mode_probe.py`, `layers_bf`)
