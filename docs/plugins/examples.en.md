# The plugins in the catalog

[Deutsche Version](examples.md) | English version | [All pages](../plugins.en.md)

The fastest way to learn is a finished plugin. Open it in the app under Plugins, Catalog, and use "Open as own plugin" to make a copy you can
change.

## Where to start

| You want | Look at |
|---|---|
| LEDs in time | STOP-Takt, Lauflicht |
| A simple game | BLECH Clicker, Snake |
| To store a number for good | BLECH Clicker, Blechy Run |
| To change a sound | LIVE RELOAD, Better Accent |
| To write steps | EUCLID FLOW, Step Copy |
| To keep keys from the firmware | RANDOM SLOT, Better Accent |
| To send MIDI | MIDI Echo |
| Level and spectrum | VU Meter, Spettro |
| Pictures from the card | Image Viewer, GIF Player |
| The touchpad | Pad Finger, Pong |

The shortest start is a few lines long:

```js
korg.onEvent("beat", () => {
  korg.led.TAP = 255;
  korg.afterSteps(1, () => { korg.led.TAP = 0; });
});
```

## All plugins

<!-- catalog -->

### Games

- **BLECH Clicker**: App in GAMES: a crystal in the middle, every pad press counts one up, the score survives power-off.
  - Pad: counts one up
- **Snake**: App in GAMES: the game on the display. Tap the touchpad at the top, bottom, left or right, that's where the snake goes; PART < and > turn it left and right. It gets faster with every fourth piece of food.
  - Touchpad top, bottom, left, right: the snake goes there
  - ◄ PART and PART ►: turns left and right
- **Tetris**: App in GAMES: falling blocks on a field of 10 by 16. [◄ PART] and [PART ►] move, [EDIT ►] rotates, holding [◄ EDIT] makes them fall faster.
  - ◄ PART and PART ►: move
  - EDIT ►: rotate
  - Hold ◄ EDIT: fall faster
- **Game of Life**: App in GAMES: the touchpad draws cells. [1] start and pause, [2] one step, [3] clear, [4] fill randomly.
  - Touchpad: draw cells
  - [1]: start and pause
  - [2]: one step
  - [3]: clear
  - [4]: fill randomly
- **Pong**: App in GAMES: Pong against the bot up to 9. The paddle follows your finger on the touchpad, or [◄ PART] up and [PART ►] down.
  - Touchpad: the paddle follows your finger
  - ◄ PART up, PART ► down
- **Simon**: App in GAMES: the 16 pads light up a sequence, you play it back, it gets longer every round. [TAP] restarts.
  - Pads: play back the sequence
  - TAP: restart
- **Mandelbrot**: App in GAMES: calculates the Mandelbrot set piece by piece. Touchpad pans, [PART ►] zooms in, [◄ PART] zooms out, [1] and [2] set the iterations, [TAP] resets.
  - Touchpad: pan
  - PART ►: zoom in, ◄ PART: zoom out
  - [1] and [2]: iterations
  - TAP: reset
- **Blechy Run**: Endless runner with Blechy, the BLECH mascot: blocks come in from the right, jump over them. It gets faster over time; a hit ends the run with GAME OVER and the score, the best score stays on the card.
  - Any key (not PLAY, STOP, REC), a pad or the touchpad: jump, and start the next run
  - EXIT: leave the game

### Tools

- **Set-Timer**: App in TOOLS: a big clock for the length of the set. Starts with the first PLAY or [1], keeps counting even when the app is closed, [4] twice resets.
  - PLAY or [1]: starts the clock
  - [4] twice: resets
- **GIF Player**: App in TOOLS: plays image files GIF00.E2G to GIF99.E2G from the card, the encoder chooses the file, Part left and right set the speed, TAP pauses.
  - Encoder: choose file
  - ◄ PART and PART ►: speed
  - TAP: pause
- **Image Viewer**: App in TOOLS: shows the start images (.bmp) and loading animations (.blla) in the folder Media/ on the card. It starts with IMAGES and ANIMATIONS and how many there are, MENU opens one, an animation can be stepped through picture by picture or played.
  - Encoder: choose IMAGES or ANIMATIONS, inside them the file
  - ◄ PART and PART ►: file (IMAGES), picture back and on (ANIMATIONS), slower and faster while playing
  - TAP: show or hide name and place (IMAGES), play and pause (ANIMATIONS)
  - MENU: open the submenu, back to the list
- **BPM Glide** (by KrImZoR): Glides the tempo to the stored tempo of the next pattern, so the change does not jump. CHAIN: over the playing time of a chained pattern (Chain To, CHAIN MODE on, length times Chain Repeat). SWITCH: after MENU on a pattern picked while playing (NEXT:), over the steps left until the switch, so confirmed halfway it takes half the time. STOP brings back its own tempo. Built in from blechtribe 1.5 (BLECH > FEATURES > GLIDE CHAIN/GLIDE SWITCH), so do not load the plugin on top there; it stays for older firmware.
  - Menu -> BLECH -> GLIDE CHAIN: 1 on, 0 off
  - Menu -> BLECH -> GLIDE SWITCH: 1 on, 0 off
- **Momentary Mute**: Mutes change only while PART MUTE is held: then a pad switches its part off or on, and the pads show the mutes. Released, the pads play as in TRIGGER mode.
  - Hold PART MUTE and press a pad: part off or on
  - Menu -> BLECH -> MOMENT MUTE: 1 on, 0 off
- **Gate Hold**: In Gate Arp mode the note stays where the finger first touched, moving along X picks the Gate Arp rhythm. Letting go brings back the pattern's rhythm.
  - GATE ARP, then touch and slide: X picks the rhythm
  - Menu -> BLECH -> GATE HOLD: 1 on, 0 off
- **Step Copy**: Copies the steps of one bar into another bar of the pattern, so you do not have to play the same steps in again. The pages in the menu pick the source bar, the target bar and the selected part or all parts.
  - Menu -> BLECH -> STEP COPY FROM and STEP COPY TO: the bars (TO 0 = every bar after it)
  - Menu -> BLECH -> STEP COPY: 1 selected part, 2 all parts, copies after a short rest, 0 nothing
- **303Pattern** (by Crank): Generates a 16 step pattern from one of 14 scales with accent, slide and tie steps (the algorithm of the Pattern303 VST), lights the pads of the steps with a note and writes it into the sequencer. Steps can be locked, the knob sets the gate length, an in-app menu holds scale, root, density, slide, tie and accent.
  - TAP: new pattern. 1 and 2: density -10 and +10. 3: write into the sequencer. 4: new notes, same rhythm
  - Part left and right: scale. Edit left and right: root. Menu: in-app menu, tap a lit pad to lock a step
- **EUCLID FLOW** (by SLTK023): Euclidean rhythm generator: spreads a number of hits as evenly as possible over the steps of the pattern (16 to 64, from its length), turns them by the rotation and writes them into a part, on the pattern's key with velocity 100 and gate 96.
  - Part left and right: part. Edit left and right: hits. GATE ARP and MASTER FX: rotation
  - TAP: write the rhythm into the part (switches its steps off first)
- **LIVE RELOAD** (by handst0n3): Brings the sound values of all 16 parts back to how the pattern is saved, without stopping playback: at once or as a short morph. Sample, IFX on and type and the newer part values stay as they are.
  - SHIFT + 1: reload at once
  - SHIFT + 2: morph to the saved values
- **RANDOM SLOT** (by handst0n3): Slot machine randomizer for one part: the reels spin, then it rolls new sound values, a new melody or small changes to the sound or the steps. Nothing is saved, WRITE keeps what you like.
  - Pads: pick the part. 1: random sound. 2: random melody. 3: small sound change. 4: small step change
  - PART MUTE: solo the part, again: the mutes as before
- **Better Accent** (by alarykko): Accents like a 303: a step with velocity above 96 plays with its own EG INT, DECAY and LEVEL, so the filter opens further. Works on all 16 parts, STOP puts the normal values back.
  - SHIFT + EG INT, DECAY or LEVEL: accent value of the selected part
  - EG INT, DECAY and LEVEL without SHIFT: the normal value, as before
- **Easy Slides** (by alarykko): Makes TIE steps slide: a TIE step and the step after it get more glide, so the two notes slide into each other. Works on parts 1 to 8, STOP puts the glide back.
  - TIE on a step (gate above 96): the note slides into the next one
  - SHIFT + PITCH/GLIDE: base glide of the selected part
- **Pad Finger** (by nic0crank): Shows where the finger is on the touchpad: X and Y as numbers (0 to 1023) and a crosshair. With LOCK the firmware keeps the X where the finger landed, Y follows the finger; FREE lets go.
  - Touchpad: X, Y and crosshair
  - TAP: LOCK (the firmware keeps the first X) or FREE
- **System Info**: App in TOOLS: shows which Electribe the plugin runs on, the BLECHTRIBE version, how many insert and master effects and sample slots the firmware has, and whether the device runs on the adapter or on battery, with the battery level.
  - Open the app: the values are on the display, adapter and battery are read again every second
- **VU Meter**: App in TOOLS: two bars show the output level like the level meter LEDs, with a mark that holds the peak for a second.
  - Open the app: bars 1 and 2 are the two sides of the level meter
- **Spettro** (by Luigi (reflectiveboi)): App in TOOLS: the spectrum of the selected part or of everything together as 64 bars, with the Hz of the loudest peaks. From the firmware's capture service by Luigi (Spettro, PR #429). Sampler only.
  - Open the app: the bars follow the selected part, MENU switches between PART and ALL (everything together)
  - EDIT< holds the picture, EDIT> switches between 20 kHz and 2 kHz
  - Pads, knobs and all other keys go on working
- **MIDI Echo**: Every pad press also goes out as a MIDI note on a channel of its own, pad 1 as note 36 up to pad 16 as note 51, with the pad's velocity. A drum machine or a DAW track can so follow the pads.
  - Menu -> BLECH -> MIDI ECHO CH: channel 1 to 16, 0 off
  - Pads: note on when pressed, note off when released
- **Motion Clear**: Clears the motion sequence of the selected part from the BLECH menu, like Part Util CLEAR MOTION. With all parts selected, that of every part. Only the pattern in RAM changes, WRITE saves it.
  - Menu -> BLECH -> CLEAR MOTION: turning to 3 clears, below 3 and back to 3 clears again

### Light

- **Lauflicht**: A light runs across the pads.
- **Pulsieren**: All red pad LEDs get brighter and darker.
- **STOP-Takt**: While the sequencer plays, the STOP LED blinks briefly in the tempo of the pattern; on STOP and in pause it is off. The PLAY LED is left to the firmware. An example of the timers.

<!-- /catalog -->

## Good to know

- **Checked** are the plugins in the simulator, only a few on the device. What runs on the device is under [Test status](status.en.md).
- **BPM Glide** is for older firmware. From BLECHTRIBE 1.5 the firmware does it itself: FEATURES, GLIDE CHAIN and GLIDE SWITCH. Do not run both at the
  same time.
- **LIVE RELOAD, RANDOM SLOT, Better Accent and EUCLID FLOW** change the playing pattern. It stays only when you press WRITE.

Computing time, size and details are in the
[technology of the plugins](../hintergrund/plugin-technik.md#katalog-plugins-im-einzelnen) (German).
