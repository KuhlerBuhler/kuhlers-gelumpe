# What a plugin reaches

[Deutsche Version](coverage.md) | English version | [All pages](../plugins.en.md)

The table shows, for every control and every state of the Electribe, how a plugin reads it, sets it and hears about it. The example uses all three
columns for the touchpad mode:

```js
korg.onEvent("ready", () => { korg.led.TAP = korg.touchpad.mode == 2 ? 255 : 0; });
korg.onEvent("play", () => { korg.touchpad.mode = 2; });
korg.onEvent("touchpadMode", (mode) => { korg.led.TAP = mode == 2 ? 255 : 0; });
```

"no" means it is not possible. A key that a plugin cannot set as a value is pressed with `korg.keyDown`, like a finger. Where the table names an
[old way of writing](old-calls.en.md), the property works too.

## Table

<!-- coverage -->
| Part | Read | Set | Event |
|---|---|---|---|
| **Panel** | | | |
| Keys (REC to IFX ON) | no | `korg.pressKey`, `korg.keyDown`, `korg.keyUp`, `korg.remapKey`, `korg.keyHold`, `korg.keyMask`, `korg.passKeys` | `buttonPress`, `buttonRelease` |
| Knobs | `korg.read.knob` | `korg.knob`, `korg.knobHold` | `knob` |
| Encoders | no | `korg.encoder` | `encoder` |
| Pads | no | `korg.padDown`, `korg.padUp`, `korg.padHold` | `pad` |
| Touchpad | no | `korg.touch`, `korg.touchLockX`, `korg.touchLockY` | `touch` |
| Touchpad mode (Gate Arp, Touch Scale, Master FX, MFX 2) | `korg.touchpad.mode` | `korg.touchpad.mode` | `touchpadMode` |
| Pad mode (TRIGGER, SEQUENCER, KEYBOARD and the others) | `korg.pads.mode` | no | `padMode` |
| Bar on the pads (1 to 4) | `korg.pads.bar` | no | no |
| LEDs | `korg.read.led` | `korg.led`, `korg.ledHold` | no |
| Display (own picture, the firmware's windows) | `korg.read.popups` | `korg.display.*`, `korg.file.frame` | `open`, `close` |
| Display light | no | `korg.backlight` | no |
| Which screen or menu is open | `korg.screen` | no | `screen` |
| **Sequencer, pattern, part, step** | | | |
| Transport (PLAY, STOP, REC) | `korg.read.transport` | `korg.play`, `korg.stop` | `play`, `stop`, `rec` |
| Tempo | `korg.read.tempo` | `korg.tempo` | `tempo` |
| Selected, viewed and next pattern | `korg.read.pattern`, `korg.read.viewedPattern`, `korg.read.nextPattern` | `korg.pattern` | `patternChange` |
| Selected part, mute | `korg.read.part`, `korg.read.mute` | `korg.part`, `korg.mute` | `partChange`, `mute` |
| Step counter | `korg.read.step` | no | `step`, `beat` |
| Values of the pattern (tempo to MFX pad, chain, sync group) | `korg.read.patternValue`, `korg.read.chainMode` | `korg.seq.setPatternValue` | no |
| Values of a part (sample to groove, with motion seq on or off) | `korg.read.patternValue` | `korg.seq.setPartValue`, `korg.part.copy` | no |
| Steps (on, gate, velocity, notes) | `korg.seq.getOn`, `korg.seq.getGate`, `korg.seq.getNote`, `korg.seq.getVelocity`, `korg.read.patternBytes` | `korg.seq.setStep`, `korg.seq.setGate`, `korg.seq.clearPart`, `korg.seq.writeSteps` | no |
| Saving the pattern (WRITE) | no | `korg.pattern.write` | `write` |
| Name of the pattern | `korg.read.patternName` | no | no |
| Motion lanes and their playback | `korg.motion.lane`, `korg.motion.destination`, `korg.motion.value`, `korg.motion.output` | `korg.motion.setValue`, `korg.motion.clearLane`, `korg.motion.clearPart`, `korg.motion.clearMfx` | no |
| Motion of the selected part on or off (TAP with the patch tap-motion) | `korg.motion.enabled` | `korg.motion.enabled` | no |
| **Effects** | | | |
| MFX: type, pad, HOLD, MFX SEND | `korg.read.patternValue` | `korg.seq.setPatternValue`, `korg.seq.setPartValue` | no |
| MFX 2 type of the pattern | `korg.read.patternValue` | `korg.seq.setPatternValue` | no |
| IFX: on, type, edit | `korg.read.patternValue` | `korg.seq.setPartValue` | no |
| **Sound, MIDI, samples** | | | |
| Output level as the level meter | `korg.audio.level` | no | no |
| Spectrum, waveform | `korg.audio.capture`, `korg.audio.spectrum`, `korg.audio.frequency`, `korg.audio.wave` | no | no |
| Sending own MIDI messages, receiving MIDI | no | `korg.midi.cc`, `korg.midi.noteOn`, `korg.midi.noteOff`, `korg.midi.program`, `korg.midi.hold` | `midiIn` |
| Name and data of a sample | `korg.read.sampleName`, `korg.read.sampleInfo` | no | no |
| **System and settings** | | | |
| Device, version, number of effects and sample slots | `korg.system.device`, `korg.system.version`, `korg.system.limits.*` | no | no |
| Repairs, test mode, Auto Power Off | `korg.system.repairs`, `korg.system.testMode` | `korg.system.keepAwake` | no |
| GLOBAL PARAMETERS | `korg.global.*` | `korg.global.*` | no |
| Menu BLECH (CUSTOMIZATION, FEATURES) | `korg.menu.blech.*` | `korg.menu.blech.*` | no |
| Adapter or battery, charge | `korg.system.power`, `korg.system.battery` | no | no |
| Power saving (the firmware's POWER SAVE, IDLE SAVE) | `korg.system.powerSave`, `korg.system.idle` | no | `idle` |
| **Services for plugins** | | | |
| Own entries in the menu BLECH | no | `korg.menu.add` | `menu` |
| Apps | no | `korg.app` | `open`, `close` |
| Stored values | `korg.store.get` | `korg.store.set`, `korg.store.save` | `save` |
| Own files on the card (16 per plugin) | `korg.file.read` | `korg.file.write` | no |
| Start images and loading animations on the card (Media) | `korg.file.count`, `korg.file.name`, `korg.file.picture` | no | no |
| Time and timers | `korg.millis` | `korg.after`, `korg.every`, `korg.afterSteps`, `korg.cancel` | `ready`, `frame` |
<!-- /coverage -->
