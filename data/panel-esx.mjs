/**
 * The controls of the ESX-1's front: where each key sits in the key matrix (the ESX-1 service takes
 * `{kind: "button", row, column, down}`), which LEDs the OS lights for it, which knob sits on which input of the A/D
 * converter, and which dot of the display's two hidden character cells is which symbol.
 *
 * Measured in the ESX-1 emulator against the own firmware and named after Korg's panel test table of the bootloader,
 * the owner's manual and what the owner sees at the device: docs/messungen/2026-12-02-esx-front.md.
 *
 * An LED is numbered row * 8 + bit, the LED row the OS selects on PD3-PD0 (minus 3) and the bit on PC7-PC0; the
 * service's `leds` event and the `leds_on` of machine.py count the same way.
 */
const FRONT = "measure:2026-12-02/esx-front";

/** The number of the LED in LED row `row`, bit `bit`. */
export const ledOf = (row, bit) => row * 8 + bit;

/**
 * A key of the matrix. `leds` are the LEDs inside the key (PLAY has three), `alt` what is printed above it (below a step
 * key) for SHIFT or a second function, `dark` a step key that is a black key of the keyboard, `print` what stands on the key
 * where that is more than its name (ST. and -: a stereo sample takes both parts).
 */
const key = (id, label, [row, column], leds = [], extra = {}) => ({
  id, label, row, column, leds: leds.map(([r, b]) => ledOf(r, b)), kind: "key", source: "measured", evidence: FRONT, ...extra,
});

/** Keys: scan row 0 to 13, column 0 to 5. 69 keys; the other 15 points of these rows have none. */
export const KEYS = [
  // The step keys: odd steps in column 5, even ones in column 4 of rows 0 to 7.
  key("step1", "1", [0, 5], [[5, 6]], { alt: "LAST STEP" }),
  key("step2", "2", [0, 4], [[5, 7]], { alt: "MOVE DATA", dark: true }),
  key("step3", "3", [1, 5], [[6, 6]], { alt: "COPY PART" }),
  key("step4", "4", [1, 4], [[6, 7]], { alt: "COPY SOUND" }),
  key("step5", "5", [2, 5], [[7, 6]], { alt: "CLEAR MOTION", dark: true }),
  key("step6", "6", [2, 4], [[7, 7]], { alt: "CLEAR PART" }),
  key("step7", "7", [3, 5], [[8, 6]], { alt: "CLEAR PATTERN", dark: true }),
  key("step8", "8", [3, 4], [[8, 7]], { alt: "INSERT PATTERN" }),
  key("step9", "9", [4, 5], [[9, 6]], { alt: "DELETE PATTERN" }),
  key("step10", "10", [4, 4], [[9, 7]], { alt: "CLEAR SONG", dark: true }),
  key("step11", "11", [5, 5], [[10, 6]], { alt: "NORMALIZE" }),
  key("step12", "12", [5, 4], [[10, 7]], { alt: "TRUNCATE", dark: true }),
  key("step13", "13", [6, 5], [[11, 6]], { alt: "TIME SLICE" }),
  key("step14", "14", [6, 4], [[11, 7]], { alt: "DELETE SAMPLE", dark: true }),
  key("step15", "15", [7, 5], [[12, 6]], { alt: "MIDI UTILITY" }),
  key("step16", "16", [7, 4], [[12, 7]], { alt: "CARD" }),
  // The part keys, left to right as on the front.
  key("drum1", "1", [0, 3], [[5, 0]], { print: "1/ST." }),
  key("drum2", "2", [0, 2], [[5, 1]], { print: "2/-" }),
  key("drum3", "3", [1, 3], [[6, 0]], { print: "3/ST." }),
  key("drum4", "4", [1, 2], [[6, 1]], { print: "4/-" }),
  key("drum5", "5", [2, 3], [[7, 0]]),
  key("drum6a", "6A", [2, 2], [[7, 1]]),
  key("drum6b", "6B", [3, 3], [[8, 0]]),
  key("drum7a", "7A", [3, 2], [[8, 1]]),
  key("drum7b", "7B", [4, 3], [[9, 0]]),
  key("accent", "ACCENT", [4, 2], [[9, 1]]),
  key("keyboard1", "1", [5, 3], [[10, 0]]),
  key("keyboard2", "2", [5, 2], [[10, 1]]),
  key("stretch1", "1", [6, 3], [[11, 0]], { print: "1/ST." }),
  key("stretch2", "2", [6, 2], [[11, 1]], { print: "2/-" }),
  key("slice", "SLICE", [7, 3], [[12, 0]]),
  key("audioInPart", "AUDIO IN", [7, 2], [[12, 1]]),
  // The row above the step keys; the LEDs of ◄ and ► are the two select rows (LEDS).
  key("shift", "SHIFT", [0, 1]),
  key("patternSet", "PATTERN SET", [0, 0], [[5, 5]]),
  key("keyboard", "KEYBOARD", [1, 1], [[6, 5]]),
  key("left", "◄", [2, 0], [], { alt: "◄◄" }),
  key("right", "►", [2, 1], [], { alt: "►►" }),
  // Under the display: the two cursor keys, the mode keys.
  key("cursorUp", "▲", [8, 5]),
  key("cursorDown", "▼", [8, 4]),
  key("pattern", "PATTERN", [9, 5], [[1, 0]], { alt: "COMPARE" }),
  key("partEdit", "PART EDIT", [9, 4], [[0, 0]]),
  key("stepEdit", "STEP EDIT", [10, 5], [[1, 1]]),
  key("song", "SONG", [10, 4], [[0, 1]]),
  key("sample", "SAMPLE", [11, 5], [[1, 2]]),
  key("global", "GLOBAL", [11, 4], [[0, 2]]),
  // The column of keys right of the display.
  key("audioInThru", "AUDIO IN THRU", [8, 1], [[2, 0]]),
  key("tempoLock", "TEMPO LOCK", [8, 0], [[2, 1]]),
  key("bpmScan", "AUTO BPM SCAN", [9, 1], [[2, 3]]),
  key("write", "WRITE", [9, 0], [[1, 3]], { alt: "RENAME" }),
  // The transport keys, left to right.
  key("reset", "RESET", [8, 3], [], { alt: "ERASE" }),
  key("rec", "REC", [8, 2], [[3, 0]], { alt: "SAMPLING" }),
  key("stop", "STOP/CANCEL", [9, 3]),
  key("play", "PLAY/PAUSE", [9, 2], [[5, 3], [7, 3], [6, 3]]),
  key("tap", "TAP", [10, 3]),
  key("partMute", "PART MUTE", [10, 2], [[0, 3]], { alt: "REST/TIE" }),
  key("solo", "SOLO", [11, 3], [[2, 2]], { alt: "TRANSPOSE" }),
  // PART COMMON.
  key("ampEg", "AMP EG", [13, 5]),
  key("fxSelect", "FX SELECT", [13, 4]),
  key("motionSeq", "MOTION SEQ", [13, 3]),
  key("roll", "ROLL", [12, 5], [[1, 6]]),
  key("fxSend", "FX SEND", [12, 4], [[2, 7]]),
  key("reverse", "REVERSE", [7, 1], [[1, 7]]),
  // FILTER and MODULATION.
  key("filterType", "TYPE", [7, 0]),
  key("modType", "TYPE", [13, 2]),
  key("bpmSync", "BPM SYNC", [12, 3], [[4, 7]]),
  key("modDest", "DEST", [12, 2]),
  // EFFECT.
  key("editSelect", "EDIT SELECT", [11, 1]),
  key("fxChain", "FX CHAIN", [11, 2]),
  key("fxMotionSeq", "MOTION SEQ", [11, 0], [[0, 7]]),
];

/** The pages of each mode, printed above its key in the order ▲ and ▼ step through them. */
export const MODE_PAGES = {
  pattern: ["PATTERN", "TEMPO", "SWING", "ROLL TYPE", "LENGTH", "BEAT", "ARPEGGIO SCALE"],
  partEdit: ["SAMPLE", "SLICE NO.", "OUTPUT BUS", "SWING SW", "ACCENT SW"],
  stepEdit: ["MOTION DEST", "MOTION VALUE", "GATE TIME", "NOTE NO.", "STEP REC"],
  song: ["SONG", "TEMPO", "POSITION", "PATTERN", "NOTE OFFSET", "MUTE HOLD", "NEXT SONG"],
  sample: ["SAMPLE", "START", "END", "LOOP START", "SAMPLE TUNE", "STRETCH STEP", "AUTO SAMPLING"],
  global: ["METRONOME", "AUDIO IN MODE", "ARP CONTROL", "CLOCK", "MIDI CH", "MEMORY", "PROTECT"],
};
/** The brackets under the step keys: what the SHIFT functions of these steps, first to last, are for. */
export const STEP_GROUPS = [["PATTERN", 1, 7], ["SONG", 8, 10], ["SAMPLE", 11, 14], ["GLOBAL", 15, 16]];

/** An LED outside a key: `near` is the key it shows a state of, `label` what is printed next to it. */
const lamp = (id, label, [row, bit], near) => ({ id, label, led: ledOf(row, bit), near, kind: "led", source: "measured", evidence: FRONT });

/** LEDs beside the keys; with the LEDs inside the keys these are the 97 the OS drives (7 more places it never lights). */
export const LEDS = [
  lamp("fx1", "FX1", [0, 4], "editSelect"), lamp("fx2", "FX2", [0, 5], "editSelect"), lamp("fx3", "FX3", [0, 6], "editSelect"),
  lamp("ampEgDecay", "EG", [1, 4], "ampEg"), lamp("ampEgGate", "GATE", [1, 5], "ampEg"),
  lamp("partFx1", "FX1", [2, 4], "fxSelect"), lamp("partFx2", "FX2", [2, 5], "fxSelect"), lamp("partFx3", "FX3", [2, 6], "fxSelect"),
  lamp("modSaw", "SAW", [3, 1], "modType"), lamp("modSquare", "SQU", [3, 2], "modType"), lamp("modTriangle", "TRI", [3, 3], "modType"),
  lamp("modSampleHold", "S&H", [3, 4], "modType"), lamp("modEg", "EG", [3, 5], "modType"),
  lamp("smooth", "SMOOTH", [3, 6], "motionSeq"), lamp("trigHold", "TRIG HOLD", [3, 7], "motionSeq"),
  lamp("destPitch", "PITCH", [4, 3], "modDest"), lamp("destCutoff", "CUTOFF", [4, 4], "modDest"),
  lamp("destAmp", "AMP", [4, 5], "modDest"), lamp("destPan", "PAN", [4, 6], "modDest"),
  ...Array.from({ length: 8 }, (_, n) => lamp(`green${n + 1}`, String(n + 1), [5 + n, 2], "left")),
  ...Array.from({ length: 8 }, (_, n) => lamp(`red${n + 1}`, String(n + 1), [5 + n, 4], "right")),
  lamp("chain12", "FX1-FX2", [7, 5], "fxChain"), lamp("chain23", "FX2-FX3", [8, 5], "fxChain"),
  lamp("lpf", "LPF", [9, 5], "filterType"), lamp("bpf", "BPF", [10, 5], "filterType"),
  lamp("hpf", "HPF", [11, 5], "filterType"), lamp("bpfPlus", "BPF+", [12, 5], "filterType"),
  lamp("beat", "BEAT", [12, 3], "tempoLock"),
];

/** LED places the OS never lights (no element on the front): 4,0 to 4,2 and bit 3 of rows 8 to 11. */
export const DARK_LEDS = [[4, 0], [4, 1], [4, 2], [8, 3], [9, 3], [10, 3], [11, 3]].map(([r, b]) => ledOf(r, b));

/**
 * Knobs on the A/D converter, 10 bits (0 to 1023): `index` is group * 4 + channel, the knob input of the service.
 * `center` and `signed` knobs have a centre mark, `start` is where a knob stands when the page opens, in the numbers the
 * OS shows, `ends` is printed at the left and the right stop. `glide` is `signed` too, but 0 to 127 while a keyboard
 * part is selected. The ribbon reads 1023 untouched (KNOB_RELEASED).
 */
const knob = (id, label, [group, channel], kind = "knob", extra = {}) => ({
  id, label, group, channel, index: group * 4 + channel, kind, source: "measured", evidence: FRONT, ...extra,
});
export const KNOBS = [
  knob("egTime", "EG TIME", [0, 0], "knob", { start: 127 }),
  knob("depth", "DEPTH", [0, 1], "knob", { signed: true, start: 63, ends: ["-", "+"] }),
  knob("slider", "SLIDER", [0, 2], "slider", { center: true, start: 64 }),
  knob("cutoff", "CUTOFF", [0, 3], "knob", { start: 127 }),
  knob("pitch", "PITCH/GLIDE", [1, 0], "knob", { signed: true, glide: true, start: 0 }),
  knob("speed", "SPEED", [1, 1], "knob", { start: 127 }),
  knob("ribbon", "RIBBON", [1, 2], "ribbon"),
  knob("egInt", "EG INT", [1, 3], "knob", { signed: true, start: 0 }),
  knob("pan", "PAN", [2, 0], "knob", { signed: true, start: 0, ends: ["L/3", "R/4"] }),
  knob("fxEdit1", "FX EDIT 1", [2, 1], "knob", { start: 127 }),
  knob("startPoint", "START POINT", [2, 2], "knob", { start: 0 }),
  knob("resonance", "RESONANCE", [2, 3], "knob", { start: 0 }),
  knob("level", "LEVEL", [3, 0], "knob", { start: 127 }),
  knob("fxEdit2", "FX EDIT 2", [3, 1], "knob", { start: 0 }),
];
export const KNOB_MAX = 1023;
/** A `signed` knob goes from minus this to this. */
export const SIGNED_MAX = 63;
/**
 * The converter's number at which the OS shows `shown`: 0 to 127, a `signed` knob -63 to 63 with a wide rest around its
 * middle (432 to 595 read 0). Measured with OS 1.02 on CUTOFF, EG INT and GLIDE; PITCH, PAN and DEPTH read as EG INT,
 * GLIDE as EG INT plus 64.
 */
export function knobRaw({ signed, glide }, shown) {
  if (shown <= (signed ? -SIGNED_MAX : 0)) return 0;
  if (shown >= (signed ? SIGNED_MAX : 127)) return KNOB_MAX;
  if (!signed && !glide) return Math.round(14 + 7.81 * shown);
  const n = signed ? shown : shown - 64;
  return n === 0 ? 512 : Math.round((n < 0 ? 437 : 590) + 6.62 * n);
}
/** The number the OS shows at `raw`, the other way round from knobRaw. */
export function knobShown(knob, raw) {
  const [min, max] = knob.signed ? [-SIGNED_MAX, SIGNED_MAX] : [0, 127];
  let best = min;
  for (let n = min; n <= max; n++) if (Math.abs(knobRaw(knob, n) - raw) < Math.abs(knobRaw(knob, best) - raw)) best = n;
  return best;
}
/** The ribbon untouched (machine.py KNOB_REST). */
export const KNOB_RELEASED = 0x3FF;
/** The highest value of a touched ribbon: the OS takes the top 6 bits and more than 52 of 63 as let go. */
export const RIBBON_TOUCHED_MAX = 52 * 16;

/** The Effect TYPE switch: 16 positions on key row 14; the service takes `{kind: "effect", value}`, the FX type. */
export const EFFECT_SWITCH = { id: "effect", label: "TYPE", row: 14, columns: [0, 1, 4, 5], kind: "switch", start: 11, source: "measured", evidence: FRONT };
/** The effect names printed around the switch, by FX type 0 to 15 (REVERB points down, TALKING MOD up). */
export const EFFECTS = [
  "REVERB", "BPM SYNC DELAY", "SHORT DELAY", "MOD DELAY", "GRAIN SHIFTER", "CHO/FLG", "PHASER", "RING MOD",
  "TALKING MOD", "PITCH SHIFTER", "COMPRESSOR", "DISTORTION", "DECIMATOR", "EQ", "LPF", "HPF",
];
/** Where the switch points for an FX type, in steps of 22.5 degrees clockwise from 12 o'clock: the OS adds 8 (mod 16). */
export const effectStep = type => (type + 8) % 16;

/** The endless dial: `{kind: "encoder", index: 0, delta}`. */
export const DIAL = { id: "dial", label: "DIAL", index: 0, kind: "encoder", source: "measured", evidence: FRONT };

/**
 * The power switch: `{kind: "power", down}`, measured at the service. It sits on the back of the device (derived from the
 * manual); the drawing puts it on the front.
 */
export const POWER = { id: "power", kind: "power", source: "measured", evidence: FRONT };

/**
 * Knobs no firmware reads: none of the 16 inputs of the A/D converter is theirs (measured), so they are analog only; the
 * drawing shows them and sends nothing. Names and places from the manual and the owner's device.
 */
export const ANALOG = [
  { id: "masterVolume", label: "MASTER VOLUME", kind: "analog", source: "measured", evidence: FRONT },
  { id: "tubeGain", label: "TUBE GAIN", kind: "analog", source: "measured", evidence: FRONT },
  { id: "audioInLevel", label: "AUDIO IN LEVEL", kind: "analog", source: "measured", evidence: FRONT },
];

/**
 * Where the marker of each analog knob points, in degrees: -135 is the left stop, 0 straight up. They rest at their
 * left stop, as the Electribe 2's Volume and Input Level do (data/panel.mjs KNOB_OFF_ANGLE).
 */
export const KNOB_OFF_ANGLE = { masterVolume: -135, tubeGain: -135, audioInLevel: -135 };

/**
 * The display: line 1 has 8 characters (DDRAM 0x00 to 0x07), line 2 has 6 (0x40 to 0x45). The OS puts its own
 * characters 0 and 1 into the two cells after line 2 (0x46, 0x47); their dots are the symbols of the glass. Byte `row`
 * of the 64 CGRAM bytes the service sends (0 to 7 character 0, 8 to 15 character 1), bit `bit` (bit 4 the left dot).
 */
export const LCD_WIDTH = [8, 6];
const dot = (id, label, row, bit, extra = {}) => ({ id, label, row, bit, kind: "symbol", source: "measured", evidence: FRONT, ...extra });
export const SYMBOLS = [
  dot("pattern", "PATTERN", 9, 4),
  dot("song", "SONG", 10, 4),
  dot("sample", "SAMPLE", 12, 4),
  dot("card", "SmartMedia", 14, 1),
  dot("knob", "KNOB", 11, 3),
  dot("original", "ORIG VALUE", 12, 3),
  dot("play", "PLAY", 5, 1),
  dot("swing", "SWING", 3, 1),
  dot("accent", "ACCENT", 0, 1),
  dot("output", "OUTPUT L/R", 13, 4),
];
/** The part status bars, one per part left to right, bit 0 of their CGRAM byte. */
export const PART_BARS = [
  ["drum1", 7], ["drum2", 6], ["drum3", 5], ["drum4", 4], ["drum5", 3], ["drum6a", 2], ["drum6b", 1], ["drum7a", 0],
  ["drum7b", 8], ["keyboard1", 9], ["keyboard2", 10], ["stretch1", 11], ["stretch2", 12], ["slice", 13], ["audioInPart", 14],
].map(([part, row]) => dot(`bar-${part}`, part, row, 0, { part }));
/** The brackets under the names of the bars, each for this many of them. */
export const BAR_GROUPS = [["DRUM PART", 9], ["KBD", 2], ["STR", 2]];
