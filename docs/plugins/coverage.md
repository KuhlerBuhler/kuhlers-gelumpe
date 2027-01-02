# Was ein Plugin erreicht

Deutsche Version | [English version](coverage.en.md) | [Alle Seiten](../plugins.md)

Die Tabelle zeigt für jedes Bedienelement und jeden Zustand der Electribe, womit ein Plugin ihn liest, setzt und von ihm erfährt. Das Beispiel
nutzt alle drei Spalten für den Touchpad-Modus:

```js
korg.onEvent("ready", () => { korg.led.TAP = korg.touchpad.mode == 2 ? 255 : 0; });
korg.onEvent("play", () => { korg.touchpad.mode = 2; });
korg.onEvent("touchpadMode", (mode) => { korg.led.TAP = mode == 2 ? 255 : 0; });
```

„nein“ heißt: das geht nicht. Eine Taste, die ein Plugin nicht als Wert setzen kann, drückt es mit `korg.keyDown` wie ein Finger. Wo die Tabelle eine
[alte Schreibweise](old-calls.md) nennt, geht auch die Eigenschaft.

## Tabelle

<!-- coverage -->
| Bereich | Lesen | Setzen | Event |
|---|---|---|---|
| **Bedienfeld** | | | |
| Tasten (REC bis IFX ON) | nein | `korg.pressKey`, `korg.keyDown`, `korg.keyUp`, `korg.remapKey`, `korg.keyHold`, `korg.keyMask`, `korg.passKeys` | `buttonPress`, `buttonRelease` |
| Regler | `korg.read.knob` | `korg.knob`, `korg.knobHold` | `knob` |
| Encoder | nein | `korg.encoder` | `encoder` |
| Pads | nein | `korg.padDown`, `korg.padUp`, `korg.padHold` | `pad` |
| Touchpad | nein | `korg.touch`, `korg.touchLockX`, `korg.touchLockY` | `touch` |
| Touchpad-Modus (Gate Arp, Touch Scale, Master FX, MFX 2) | `korg.touchpad.mode` | `korg.touchpad.mode` | `touchpadMode` |
| Pad-Modus (TRIGGER, SEQUENCER, KEYBOARD und die anderen) | `korg.pads.mode` | nein | `padMode` |
| Takt auf den Pads (1 bis 4) | `korg.pads.bar` | nein | nein |
| LEDs | `korg.read.led` | `korg.led`, `korg.ledHold` | nein |
| Display (eigenes Bild, Fenster der Firmware) | `korg.read.popups` | `korg.display.*`, `korg.file.frame` | `open`, `close` |
| Displaylicht | nein | `korg.backlight` | nein |
| Welcher Bildschirm oder welches Menü offen ist | `korg.screen` | nein | `screen` |
| **Sequencer, Pattern, Part, Step** | | | |
| Transport (PLAY, STOP, REC) | `korg.read.transport` | `korg.play`, `korg.stop` | `play`, `stop`, `rec` |
| Tempo | `korg.read.tempo` | `korg.tempo` | `tempo` |
| Gewähltes, angezeigtes und nächstes Pattern | `korg.read.pattern`, `korg.read.viewedPattern`, `korg.read.nextPattern` | `korg.pattern` | `patternChange` |
| Gewählter Part, Mute | `korg.read.part`, `korg.read.mute` | `korg.part`, `korg.mute` | `partChange`, `mute` |
| Step-Zähler | `korg.read.step` | nein | `step`, `beat` |
| Werte des Patterns (Tempo bis MFX-Pad, Chain, Sync Group) | `korg.read.patternValue`, `korg.read.chainMode` | `korg.seq.setPatternValue` | nein |
| Werte eines Parts (Sample bis Groove, mit Motion Seq an oder aus) | `korg.read.patternValue` | `korg.seq.setPartValue`, `korg.part.copy` | nein |
| Steps (an, Gate, Velocity, Noten) | `korg.seq.getOn`, `korg.seq.getGate`, `korg.seq.getNote`, `korg.seq.getVelocity`, `korg.read.patternBytes` | `korg.seq.setStep`, `korg.seq.setGate`, `korg.seq.clearPart`, `korg.seq.writeSteps` | nein |
| Pattern speichern (WRITE) | nein | `korg.pattern.write` | `write` |
| Name des Patterns | `korg.read.patternName` | nein | nein |
| Motion-Spuren und ihre Wiedergabe | `korg.motion.lane`, `korg.motion.destination`, `korg.motion.value`, `korg.motion.output` | `korg.motion.setValue`, `korg.motion.clearLane`, `korg.motion.clearPart`, `korg.motion.clearMfx` | nein |
| Motion des gewählten Parts an oder aus (TAP mit dem Patch tap-motion) | `korg.motion.enabled` | `korg.motion.enabled` | nein |
| **Effekte** | | | |
| MFX: Typ, Pad, HOLD, MFX SEND | `korg.read.patternValue` | `korg.seq.setPatternValue`, `korg.seq.setPartValue` | nein |
| MFX-2-Typ des Patterns | `korg.read.patternValue` | `korg.seq.setPatternValue` | nein |
| IFX: an, Typ, Edit | `korg.read.patternValue` | `korg.seq.setPartValue` | nein |
| **Klang, MIDI, Samples** | | | |
| Ausgangspegel wie die Pegelanzeige | `korg.audio.level` | nein | nein |
| Spektrum, Wellenform | `korg.audio.capture`, `korg.audio.spectrum`, `korg.audio.frequency`, `korg.audio.wave` | nein | nein |
| Eigene MIDI-Nachrichten senden, MIDI empfangen | nein | `korg.midi.cc`, `korg.midi.noteOn`, `korg.midi.noteOff`, `korg.midi.program`, `korg.midi.hold` | `midiIn` |
| Name und Daten eines Samples | `korg.read.sampleName`, `korg.read.sampleInfo` | nein | nein |
| **System und Einstellungen** | | | |
| Gerät, Version, Anzahl Effekte und Sample-Slots | `korg.system.device`, `korg.system.version`, `korg.system.limits.*` | nein | nein |
| Reparaturen, Test-Modus, Auto Power Off | `korg.system.repairs`, `korg.system.testMode` | `korg.system.keepAwake` | nein |
| GLOBAL PARAMETERS | `korg.global.*` | `korg.global.*` | nein |
| Menü BLECH (CUSTOMIZATION, FEATURES) | `korg.menu.blech.*` | `korg.menu.blech.*` | nein |
| Netzteil oder Batterie, Ladestand | `korg.system.power`, `korg.system.battery` | nein | nein |
| Energiesparen (POWER SAVE der Firmware, IDLE SAVE) | `korg.system.powerSave`, `korg.system.idle` | nein | `idle` |
| **Dienste für Plugins** | | | |
| Eigene Einträge im Menü BLECH | nein | `korg.menu.add` | `menu` |
| Apps | nein | `korg.app` | `open`, `close` |
| Gespeicherte Werte | `korg.store.get` | `korg.store.set`, `korg.store.save` | `save` |
| Eigene Dateien auf der Karte (16 je Plugin) | `korg.file.read` | `korg.file.write` | nein |
| Startbilder und Ladeanimationen auf der Karte (Media) | `korg.file.count`, `korg.file.name`, `korg.file.picture` | nein | nein |
| Zeit und Timer | `korg.millis` | `korg.after`, `korg.every`, `korg.afterSteps`, `korg.cancel` | `ready`, `frame` |
<!-- /coverage -->
