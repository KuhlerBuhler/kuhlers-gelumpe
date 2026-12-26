/**
 * What of the Electribe 2 a plugin reaches: one row per control or state, with the calls, paths and events that read it,
 * set it and report it. tools/plugin-coverage.mjs writes the table of docs/plugins/coverage.md and coverage.en.md from
 * it; test/plugin-coverage.test.mjs fails when a call, an event or a leaf of the object tree is in no row, or when a doc
 * does not show the current table. A name ending in `.*` stands for every name below it. A row with three empty lists is a
 * part of the device no plugin reaches yet.
 */
const row = (area, de, en, read = [], write = [], events = []) =>
  Object.freeze({ area, label: Object.freeze({ de, en }), read: Object.freeze(read), write: Object.freeze(write), events: Object.freeze(events) });

export const AREAS = Object.freeze({
  panel: Object.freeze({ de: "Bedienfeld", en: "Panel" }),
  seq: Object.freeze({ de: "Sequencer, Pattern, Part, Step", en: "Sequencer, pattern, part, step" }),
  fx: Object.freeze({ de: "Effekte", en: "Effects" }),
  sound: Object.freeze({ de: "Klang, MIDI, Samples", en: "Sound, MIDI, samples" }),
  system: Object.freeze({ de: "System und Einstellungen", en: "System and settings" }),
  plugin: Object.freeze({ de: "Dienste für Plugins", en: "Services for plugins" }),
});

export const COVERAGE = Object.freeze([
  row("panel", "Tasten (REC bis IFX ON)", "Keys (REC to IFX ON)", [],
    ["korg.pressKey", "korg.keyDown", "korg.keyUp", "korg.remapKey", "korg.keyHold", "korg.keyMask", "korg.passKeys"], ["buttonPress", "buttonRelease"]),
  row("panel", "Regler", "Knobs", ["korg.read.knob"], ["korg.knob", "korg.knobHold"], ["knob"]),
  row("panel", "Encoder", "Encoders", [], ["korg.encoder"], ["encoder"]),
  row("panel", "Pads", "Pads", [], ["korg.padDown", "korg.padUp", "korg.padHold"], ["pad"]),
  row("panel", "Touchpad", "Touchpad", [], ["korg.touch", "korg.touchLockX", "korg.touchLockY"], ["touch"]),
  row("panel", "Touchpad-Modus (Gate Arp, Touch Scale, Master FX, MFX 2)", "Touchpad mode (Gate Arp, Touch Scale, Master FX, MFX 2)", ["korg.touchpad.mode"], ["korg.touchpad.mode"], ["touchpadMode"]),
  row("panel", "Pad-Modus (TRIGGER, SEQUENCER, KEYBOARD und die anderen)", "Pad mode (TRIGGER, SEQUENCER, KEYBOARD and the others)", ["korg.pads.mode"], [], ["padMode"]),
  row("panel", "Takt auf den Pads (1 bis 4)", "Bar on the pads (1 to 4)", ["korg.pads.bar"]),
  row("panel", "LEDs", "LEDs", ["korg.read.led"], ["korg.led", "korg.ledHold"]),
  row("panel", "Display (eigenes Bild, Fenster der Firmware)", "Display (own picture, the firmware's windows)",
    ["korg.read.popups"], ["korg.display.*", "korg.file.frame"], ["open", "close"]),
  row("panel", "Displaylicht", "Display light", [], ["korg.backlight"]),
  row("panel", "Welcher Bildschirm oder welches Menü offen ist", "Which screen or menu is open", ["korg.screen"], [], ["screen"]),
  row("seq", "Transport (PLAY, STOP, REC)", "Transport (PLAY, STOP, REC)", ["korg.read.transport"],
    ["korg.play", "korg.stop"], ["play", "stop", "rec"]),
  row("seq", "Tempo", "Tempo", ["korg.read.tempo"], ["korg.tempo"], ["tempo"]),
  row("seq", "Gewähltes, angezeigtes und nächstes Pattern", "Selected, viewed and next pattern",
    ["korg.read.pattern", "korg.read.viewedPattern", "korg.read.nextPattern"], ["korg.pattern"], ["patternChange"]),
  row("seq", "Gewählter Part, Mute", "Selected part, mute", ["korg.read.part", "korg.read.mute"], ["korg.part", "korg.mute"],
    ["partChange", "mute"]),
  row("seq", "Step-Zähler", "Step counter", ["korg.read.step"], [], ["step", "beat"]),
  row("seq", "Werte des Patterns (Tempo bis MFX-Pad, Chain, Sync Group)", "Values of the pattern (tempo to MFX pad, chain, sync group)", ["korg.read.patternValue", "korg.read.chainMode"], ["korg.seq.setPatternValue"]),
  row("seq", "Werte eines Parts (Sample bis Groove, mit Motion Seq an oder aus)", "Values of a part (sample to groove, with motion seq on or off)", ["korg.read.patternValue"], ["korg.seq.setPartValue", "korg.part.copy"]),
  row("seq", "Steps (an, Gate, Velocity, Noten)", "Steps (on, gate, velocity, notes)",
    ["korg.seq.getOn", "korg.seq.getGate", "korg.seq.getNote", "korg.seq.getVelocity", "korg.read.patternBytes"],
    ["korg.seq.setStep", "korg.seq.setGate", "korg.seq.clearPart", "korg.seq.writeSteps"]),
  row("seq", "Pattern speichern (WRITE)", "Saving the pattern (WRITE)", [], ["korg.pattern.write"], ["write"]),
  row("seq", "Name des Patterns", "Name of the pattern", ["korg.read.patternName"]),
  row("seq", "Motion-Spuren und ihre Wiedergabe", "Motion lanes and their playback",
    ["korg.motion.lane", "korg.motion.destination", "korg.motion.value", "korg.motion.output"],
    ["korg.motion.setValue", "korg.motion.clearLane", "korg.motion.clearPart", "korg.motion.clearMfx"]),
  row("seq", "Motion des gewählten Parts an oder aus (TAP mit dem Patch tap-motion)", "Motion of the selected part on or off (TAP with the patch tap-motion)", ["korg.motion.enabled"], ["korg.motion.enabled"]),
  row("fx", "MFX: Typ, Pad, HOLD, MFX SEND", "MFX: type, pad, HOLD, MFX SEND", ["korg.read.patternValue"],
    ["korg.seq.setPatternValue", "korg.seq.setPartValue"]),
  row("fx", "MFX-2-Typ des Patterns", "MFX 2 type of the pattern", ["korg.read.patternValue"], ["korg.seq.setPatternValue"]),
  row("fx", "IFX: an, Typ, Edit", "IFX: on, type, edit", ["korg.read.patternValue"], ["korg.seq.setPartValue"]),
  row("sound", "Ausgangspegel wie die Pegelanzeige", "Output level as the level meter", ["korg.audio.level"]),
  row("sound", "Spektrum, Wellenform", "Spectrum, waveform",
    ["korg.audio.capture", "korg.audio.spectrum", "korg.audio.frequency", "korg.audio.wave"]),
  row("sound", "Eigene MIDI-Nachrichten senden, MIDI empfangen", "Sending own MIDI messages, receiving MIDI",
    [], ["korg.midi.cc", "korg.midi.noteOn", "korg.midi.noteOff", "korg.midi.program", "korg.midi.hold"], ["midiIn"]),
  row("sound", "Name und Daten eines Samples", "Name and data of a sample", ["korg.read.sampleName", "korg.read.sampleInfo"]),
  row("system", "Gerät, Version, Anzahl Effekte und Sample-Slots", "Device, version, number of effects and sample slots", ["korg.system.device", "korg.system.version", "korg.system.limits.*"]),
  row("system", "Reparaturen, Test-Modus, Auto Power Off", "Repairs, test mode, Auto Power Off",
    ["korg.system.repairs", "korg.system.testMode"], ["korg.system.keepAwake"]),
  row("system", "GLOBAL PARAMETERS", "GLOBAL PARAMETERS", ["korg.global.*"], ["korg.global.*"]),
  row("system", "Menü BLECH (CUSTOMIZATION, FEATURES)", "Menu BLECH (CUSTOMIZATION, FEATURES)",
    ["korg.menu.blech.*"], ["korg.menu.blech.*"]),
  row("system", "Netzteil oder Batterie, Ladestand", "Adapter or battery, charge",
    ["korg.system.power", "korg.system.battery"]),
  row("system", "Energiesparen (POWER SAVE der Firmware, IDLE SAVE)", "Power saving (the firmware's POWER SAVE, IDLE SAVE)", ["korg.system.powerSave", "korg.system.idle"], [], ["idle"]),
  row("plugin", "Eigene Einträge im Menü BLECH", "Own entries in the menu BLECH", [], ["korg.menu.add"], ["menu"]),
  row("plugin", "Apps", "Apps", [], ["korg.app"], ["open", "close"]),
  row("plugin", "Gespeicherte Werte", "Stored values", ["korg.store.get"], ["korg.store.set", "korg.store.save"], ["save"]),
  row("plugin", "Eigene Dateien auf der Karte (16 je Plugin)", "Own files on the card (16 per plugin)", ["korg.file.read"], ["korg.file.write"]),
  row("plugin", "Startbilder und Ladeanimationen auf der Karte (Media)", "Start images and loading animations on the card (Media)", ["korg.file.count", "korg.file.name", "korg.file.picture"]),
  row("plugin", "Zeit und Timer", "Time and timers", ["korg.millis"], ["korg.after", "korg.every", "korg.afterSteps", "korg.cancel"],
    ["ready", "frame"]),
]);

/**
 * Names that are in no row on purpose: korg.get and korg.set are the calls the compiler makes for a path of the object tree,
 * `start` is the body of the plugin and `timer` the event the runtime sends to the function of a timer.
 */
export const COVERAGE_OUTSIDE = Object.freeze(["korg.get", "korg.set", "start", "timer"]);
