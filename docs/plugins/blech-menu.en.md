# The BLECH menu

[Deutsche Version](blech-menu.md) | English version | [All pages](../plugins.en.md)

With BLECHTRIBE the Electribe has a menu of its own. There you switch plugins and functions, open apps and set colours. A plugin reaches the same
settings through `korg.menu.blech`, see [Settings and menu pages](settings.en.md).

## Getting there and using it

1. Press MENU and page with EDIT until BLECH appears. It comes after the Event pages.
2. MENU opens the list of groups, EDIT pages through it, MENU opens a group. MENU acts as ENTER here.
3. The big dial changes the value. Almost everything works at once.
4. WRITE saves. With AUTO SAVE on, leaving the menu is enough.
5. EXIT goes back one level. MENU on the main screen returns to where you left off.

| Group | What is in it |
|---|---|
| FEATURES | Functions of BLECHTRIBE on and off |
| PLUGINS | The plugins on the card |
| CUSTOMIZATION | Display, LEDs, pad colours, power saving, start image |
| GAMES, TOOLS | The [apps](display.en.md), once there is one |
| VERSION | Version of BLECHTRIBE, the firmware below it |

While the menu is open, plugins get no input. So none of them can lock the menu. Holding EXIT at power-on starts without the menu, without plugins and
with the firmware's settings.

When something takes longer, the display shows "Working...". Messages such as "saved" or "no card" stand in place of the value until you turn or
page.

The Electribe keeps the settings in itself and, with a card in, on the card as well. Without a card it then says "saved in flash". At power-on the
card counts. Swap it afterwards for one with other settings and these count at once, and the display asks "SAVE TO FLASH?": MENU keeps them, EXIT
takes them only for now ([measurement](../messungen/2026-11-13-einstellungen-flash.md) in the emulator, German).

## PLUGINS

PLUGINS opens the list of all plugins. A sheet with two lines means on, an empty sheet off. Dial and EDIT page through it, MENU opens the plugin with
its pages:

| Page | What it does |
|---|---|
| ACTIVE | The dial switches the plugin on and off, for the next start too |
| DESCRIPTION | Shows its description, the dial scrolls |
| Pages of its own | What the plugin creates with `korg.menu.add` |
| REMOVE | MENU twice deletes it from the card |

- **WRITE=ALLOW** stands at a plugin the editor has not test run. It starts only once you agree with WRITE.
- **`DIV_ZERO L3`** or the like means the plugin made an error in that line and is off. The errors are under
  [Language and structure](language.en.md#when-something-goes-wrong).
- **"LIST FULL"** appears when more than 64 plugin files are on the card. The list shows 64.
- **On the blue Electribe** the file stays on the card with REMOVE ("file stays on card").
- **A plugin without a `.blech` file** is only in `e2sPlugin.all`. When you switch it off, it stays off at the next start after WRITE.
- **All plugins at once** are switched off from the next start by PLUGIN RUNTIME, the last page of GLOBAL PARAMETERS.

## FEATURES

| Page | Values | Effect |
|---|---|---|
| MFX 2 | ON, OFF | Second master effect on TOUCH SCALE, from the next start |
| PATTERN CONFIRM | ON, OFF | A new pattern waits for MENU, see below |
| TAP MOTION | OFF, ON, ONCE | TAP switches the motion sequence of the selected part, see below |
| NOTE ASSIST | ON, OFF | The pads show which notes and chords fit |
| LAST PATTERN | ON, OFF | Starts with the pattern that was selected last |
| STEREO 1 PAD | ON, OFF | A stereo sample takes only its own pad (red only) |
| GLIDE CHAIN | ON, OFF | In a chain the tempo glides to the tempo of the next pattern |
| GLIDE SWITCH | ON, OFF | The tempo glides to the pattern you confirmed with MENU |
| TOUCH BPM SYNC | OFF, 1/1 to 1/16 | The master effect starts on the next part of the bar, see below |
| TUBE | ON, OFF | Tube sound at the output, also in the recording |
| TUBE DRIVE | 1 to 7 | How hard the tube is driven, the highs get softer with it |
| TUBE ASYM | 0 to 7 | How unevenly the tube distorts, 0 is symmetric |
| KEY PADS | ON, OFF | Holding KEYBOARD and pressing a pad sets the key, see below |
| FILTER TOGGLE | ON, OFF | SHIFT + LPF, HPF or BPF switches the filter of the part off and on again |
| AUTO SAVE | ON, OFF | Changed settings are saved when you leave the menu |
| USB AUDIO | ON, OFF | Sends the sound to the app over USB, from the next start, see [USB AUDIO](../hintergrund/usb.md#usb-audio) (German) |
| BUILD MODE | MENU opens it | Builds a sound layer by layer by recording (red only), see [Build Mode](../hintergrund/build-mode.en.md) |

A page is missing when your firmware does not contain the function. TUBE, KEY PADS and FILTER TOGGLE are checked in the emulator, not on the
device.

### MFX 2

With MFX 2, TOUCH SCALE plays the second master effect. SHIFT + TOUCH SCALE switches to it and opens MFX TYPE, where the big dial picks the
effect. GATE ARP gives Gate Arp with Touch Scale, pressed again Touch Scale alone. Measured in the emulator
([measurement](../messungen/2026-10-10-mfx-umschalter.md), German).

### PATTERN CONFIRM

While playing, the dial first only shows another pattern: `VIEW:` stands at the bottom, the MENU key blinks. MENU confirms, then it says `NEXT:`, and the
Electribe switches at the end of the pattern.

- **Preview:** pads and info texts already show the other pattern. PART MUTE sets its mutes before it plays.
- **Fetching a part:** pressing a pad copies that part into the playing pattern at once, without switching. After that the pad mutes and unmutes
  it.
- **Stopped with unsaved changes** the dial waits for MENU as well. EXIT takes you back to your pattern, the changes stay. STOP and PLAY end the browsing
  without loading. The pads and MIDI program change still switch directly.
- **OFF** behaves like the firmware without BLECHTRIBE.

### TAP MOTION

- **ON:** TAP toggles the motion sequence of the selected part. When you hold TAP longer than 0.3 seconds, it lasts only while you hold.
- **ONCE:** the movement plays to the end of the pattern and then goes off.
- **OFF:** TAP is tap tempo.

### NOTE ASSIST

In KEYBOARD mode the pads of the fitting notes light up pink after a note, the better they fit the brighter. While playing they fade out, when stopped
they stay. In CHORD mode the pads show in the same way which chords follow well, for scales with seven notes.

### TOUCH BPM SYNC

Touch the pad while the pattern plays and the master effect waits for the next part of the bar and starts exactly there. It sits in time even
when you press a little early.

| Value | The effect starts |
|---|---|
| OFF | at once, the default |
| 1/1, 1/2, 1/4 | every 16, 8 or 4 steps |
| 1/8, 1/16 | every 2 steps or on every step |
| 1/12 | on eighth triplets, three a beat |

Letting go always acts at once. With the pattern stopped or paused the effect starts without waiting. The effect Reverse from the effect
catalog runs in time with OFF as well. Checked in the emulator, not on a device.

### KEY PADS

Holding KEYBOARD and pressing pad 1 to 12 sets the key from C to B. Pads 13 to 16 shift the octave by -1, 0, +1 or +2, for the keyboard and for parts
with SCALE MODE ON.

## CUSTOMIZATION

You see every change on the device at once. STOCK means the colour of the firmware.

### DISPLAY

| Page | Values | Effect |
|---|---|---|
| BACKLIGHT HUE, SAT, BRIGHT | 0 to 95, 0 to 15, 0 to 15 | Hue, saturation and brightness of the display colour, after WRITE at power-on too |
| INTENSITY | 0 to 15 | Brightness of the light, 0 is off |
| DISPLAY INVERT | ON, OFF | Swaps light and dark dots, ON is the default |
| LOAD METER | ON, OFF | Processor load in percent on the main screen, `OL` means overloaded |
| BATTERY % | ON, OFF | Charge in percent next to the battery symbol, only with alkaline batteries |

BATTERY % needs BATTERY TYPE Alkali in GLOBAL PARAMETERS. On mains power the number does not appear. At power-on the display shows a coarse version of
the colour until the menu is loaded ([measurement](../messungen/2026-10-29-hintergrundlicht-beim-start.md), German).

### LED

| Page | Values | Effect |
|---|---|---|
| BOTTOM LEDS | METER, COLOR, OFF | The four LEDs at the bottom: level meter, fixed colour or dark |
| LED HUE, SAT, BRIGHT | 0 to 95, 0 to 15, 0 to 15 | Their colour |
| METER STILL, LOW, MID, LOUD | STOCK, seven colours | Colour of the level meter by loudness |
| KNOB LEDS | ON, OFF | The LEDs behind VALUE, SAMPLE/OSC, CUTOFF, MOD TYPE and IFX TYPE |

METER STILL (no level) and METER LOUD can also be RAINBOW. With LOUD the rainbow runs through once per bar. METER STILL can be OFF as well.

### PAD COLOR

- **PAD COLOR** is the colour of lit pads, **SELECT COLOR** that of the selected part: RED, BLUE or PINK. They are never the same.
- **OVERLAP** is the colour of a pad that is lit and selected. AUTO takes the third colour.

In SEQUENCER mode the selected part shows its steps like this: empty in SELECT COLOR, a note in OVERLAP, a chord in PAD COLOR.

### POWER SAVE

| Page | Values | Effect |
|---|---|---|
| DISPLAY LIGHT | STOCK, 1 to 15 | Light in the firmware's power save mode |
| LED DIMMING | 0 to 5 | Brightness of the LEDs in power save mode, 5 is full, 0 off |
| IDLE SAVE | BATTERY ONLY, ON, OFF | Without use it dims after 2, 3 and 4 minutes and switches light and LEDs off after 5 minutes |

DISPLAY LIGHT and LED DIMMING work only on battery. When dimmed, the first key, pad or touch of the touchpad only wakes the device and does nothing else. A
knob works at once. MIDI notes, controllers, PLAY and recording keep the Electribe awake, the MIDI clock does not.

### SPLASH

- **SPLASH IMPORT** takes a `.bmp` from `KORG/blechtribe/Media/` as the start image: 128 by 64 pixels, 1 bit, uncompressed.
- **SPLASH DRAW** opens a small drawing screen. The dial moves the cursor sideways, with SHIFT up and down. MENU flips the dot, held down it paints. WRITE
  saves, EXIT leaves.
- **SPLASH RESET** brings back the firmware's start image.
- **LOADING ANIM** picks what you see while loading: CARD the animation on the card, BLECHY or OFF.
- **ANIM LOOP** with ON repeats the loop at the end of the animation until everything is loaded.

LOADING ANIM and ANIM LOOP are kept in `KORG/blechtribe/Media/loading.blla` and count without WRITE. Without the file it says "no file". More under
[loading animation](../hintergrund/ladeanimation.md) (German).

## Pages in other menus

### SYNC GROUP

The page comes after CHAIN REPEAT in the pattern menu: OFF or 1 to 999. Patterns of the same group play like one: the dial starts the next at the end of
the sequence without MENU. Mutes, the sound of the parts, tempo, swing, level and the MFX pad carry over. Steps, motion, length, beat, key, scale, chord set and the effect types stay those of the new
pattern. The group is saved with the pattern ([measurement](../messungen/2026-10-19-sync-groups.md), German).

### CUT and CUT BY

Two pages after the part menu, OFF or 1 to 16 per part. When a part with CUT 3 plays, all others with CUT BY 3 fall silent. That way a closed hi-hat cuts
off the open one. The note can come from the sequencer, the pad, Gate Arp or MIDI, and a part never cuts itself. Both values are saved with the pattern
([measurement](../messungen/2026-12-07-cut-gruppen.md), German).

### BEAT 8

BEAT in the pattern menu has the additional value 8: every step is an eighth, the pattern runs twice as long. MIDI clock and TAP LED stay at the real
tempo. On firmware without BLECHTRIBE such a pattern runs far too fast ([measurement](../messungen/2026-10-29-beat-achtel.md), German).

### DATA UTILITY

DATA UTILITY is sorted into groups: PATTERN, AUDIO, SAMPLE, BLECH and SYSTEM. MENU opens a group, EXIT goes back. Without a card the firmware shows its short
list. BLECHTRIBE brings these pages:

| Page | Effect |
|---|---|
| PATTERN, SET INIT PATTERN | Which pattern INITIALIZE PATTERN takes as its template, stays without WRITE |
| BLECH, EXPORT ALL CUSTOM | Writes the customization to `KORG/blechtribe/e2sCustom.all` |
| BLECH, EXPORT ALL PLUGINS | Writes all loaded plugins to `e2sPlugin.all` and saves the settings |
| BLECH, EXPORT ALL EFFECTS | Writes the effects in the device to `KORG/blechtribe/Presets/e2sFx.all` |
| SAMPLE, EXPORT PCM | Writes the sounds of the blue Electribe to `KORG/blechtribe/PCM/PCM.VSB` (blue only) |
| SAMPLE, IMPORT SAMPLE | Loads a `.wav` as a sample of your own (the red one has Korg's page for it) |
| SAMPLE, SAMPLE EDIT | Cuts a sample of your own (the red one has Korg's page for it) |

The Electribe does not read `e2sCustom.all` at the start. Copy it over `KORG/blechtribe/settings.a.bin` and the customization is back. The
[boot menu](../glossary.en.md#boot-menu) of the red one needs `PCM.VSB` to start blue firmware.

## Blechy

On the last page, even behind BLECH, lives Blechy. He belongs to BLECHTRIBE and is not a plugin on the card.

- He waves when you arrive, walks across the display and says something now and then, for example your favourite tempo.
- Tap him on the touchpad and he gets angry. Stroking makes him happy.
- At PLAY he listens for a moment and then dances until you press STOP.
- EDIT and EXIT lead away as on any other page.

## For the curious

How the settings file is built, how the menu sits in the firmware and how Blechy is made is in
[the technology of the BLECH menu](../hintergrund/blech-menue.md) (German).
