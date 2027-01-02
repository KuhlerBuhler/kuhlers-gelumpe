/**
 * Where everything sits on the drawn front of the ESX-1, in a space of 1280 x 900: the emulator's front
 * (site/app/panel-esx.mjs) and the small outline (site/app/esx-art.mjs) both draw from it. Places and proportions follow
 * the figure of the top panel in the owner's manual, p. 9 (docs/messungen/2026-12-02-esx-front.md).
 */
export const SPACE = { width: 1280, height: 900 };

/** The part keys and the step keys share one pitch, 16 across. */
export const PARTS = ["drum1", "drum2", "drum3", "drum4", "drum5", "drum6a", "drum6b", "drum7a", "drum7b", "accent", "keyboard1", "keyboard2", "stretch1", "stretch2", "slice", "audioInPart"];
const PITCH = 60.5;
export const column = n => 292 + PITCH * n;
const KEY_W = 54;
/** ACCENT and the part AUDIO IN are half as tall as the other part keys. */
const SHORT_PARTS = new Set(["accent", "audioInPart"]);

/** A round control by its centre and radius, as the box around it. */
const round = (cx, cy, r) => [cx - r, cy - r, 2 * r, 2 * r];
const KNOB_R = 28;

/** Keys: x, y, width, height. */
export const KEY_PLACES = {
  audioInThru: [352, 174, 88, 26], tempoLock: [352, 218, 88, 26], bpmScan: [352, 262, 88, 26], write: [352, 322, 88, 28],
  cursorUp: [40, 384, 60, 28], cursorDown: [40, 424, 60, 28],
  ...Object.fromEntries(["pattern", "partEdit", "stepEdit", "song", "sample", "global"].map((id, n) => [id, [116 + n * 86, 470, 78, 28]])),
  reset: [44, 532, 64, 56], rec: [118, 532, 64, 56], stop: [192, 532, 64, 56], play: [266, 532, 118, 56],
  tap: [402, 532, 64, 56], partMute: [476, 532, 64, 56], solo: [550, 532, 64, 56],
  editSelect: [744, 523, 84, 26], fxChain: [648, 570, 84, 26], fxMotionSeq: [744, 570, 84, 26],
  motionSeq: [956, 298, 80, 26],
  ampEg: [852, 418, 88, 28], fxSelect: [950, 418, 88, 28], roll: [852, 478, 88, 28], fxSend: [950, 478, 88, 28], reverse: [852, 538, 88, 28],
  modType: [1062, 252, 88, 28], bpmSync: [1062, 306, 88, 28], modDest: [1160, 306, 88, 28],
  filterType: [1062, 568, 84, 26],
  ...Object.fromEntries(PARTS.map((id, n) => [id, SHORT_PARTS.has(id) ? [column(n), 668, KEY_W, 42] : [column(n), 634, KEY_W, 76]])),
  shift: round(319, 747, 22), patternSet: [352, 733, 88, 28], keyboard: [448, 733, 80, 28], left: [540, 733, 46, 28], right: [594, 733, 46, 28],
  ...Object.fromEntries(Array.from({ length: 16 }, (_, n) => [`step${n + 1}`, [column(n), 776, KEY_W, 62]])),
};

/** Knobs, the endless dial, the Effect switch, the slider and the ribbon. */
export const KNOB_PLACES = {
  masterVolume: round(100, 92, KNOB_R), tubeGain: round(212, 92, KNOB_R), audioInLevel: round(362, 92, KNOB_R),
  dial: round(556, 270, 52),
  effect: round(738, 324, 40), fxEdit1: round(690, 448, KNOB_R), fxEdit2: round(786, 448, KNOB_R),
  pitch: round(896, 100, KNOB_R), pan: round(994, 100, KNOB_R), egTime: round(896, 188, KNOB_R), level: round(994, 188, KNOB_R),
  startPoint: round(896, 276, KNOB_R),
  speed: round(1106, 100, KNOB_R), depth: round(1204, 100, KNOB_R),
  cutoff: round(1106, 440, KNOB_R), resonance: round(1204, 440, KNOB_R), egInt: round(1106, 526, KNOB_R),
  slider: [196, 660, 40, 200], ribbon: [56, 660, 88, 200],
};

/** The power switch on the back stands out over the upper edge of the case; its print lies below that edge. */
export const POWER_PLACE = [1020, -24, 104, 40];
export const POWER_PRINT_PLACE = [1046, 19, 52, 20];
export const SCREEN_PLACE = [68, 180, 232, 160];
/** The pages of a mode, printed above its key. */
export const pagesPlace = id => [KEY_PLACES[id][0], 380, 84, 72];
/** The bracket under the step keys `first` to `last`. */
export const stepGroupPlace = (first, last) => [column(first - 1), 842, PITCH * (last - first) + KEY_W, 9];

/** The outlined groups with their printed names; one without a height is a line above its keys. */
export const SECTIONS = [
  ["EFFECT", [640, 240, 196, 364]],
  ["PART COMMON", [844, 44, 202, 560]],
  ["MODULATION", [1054, 44, 202, 306]],
  ["FILTER", [1054, 376, 202, 228]],
  ["ARPEGGIATOR", [28, 627, 244, 249]],
  ["DRUM PART", [column(0), 627, PITCH * 9 + KEY_W, 0]],
  ["KEYBOARD PART", [column(10), 627, PITCH + KEY_W, 0]],
  ["STRETCH PART", [column(12), 627, PITCH + KEY_W, 0]],
];

/** The window with the two tubes: centre and half axes of the ellipse, the middle of each tube. */
export const WINDOW = { cx: 640, cy: 104, rx: 100, ry: 82, tubes: [602, 678] };
/** The edge of the face plate: it runs under the window of the tubes. */
export const PLATE = "M36 16H440C520 16 520 212 640 212S760 16 840 16H1244A20 20 0 0 1 1264 36V864A20 20 0 0 1 1244 884H36A20 20 0 0 1 16 864V36A20 20 0 0 1 36 16Z";
/** The plate around the display, its keys and the dial; its corner is cut off under the window of the tubes. */
export const DISPLAY_PLATE = "M40 146H486Q492 146 497 150L621 232Q630 238 630 248V360Q630 372 618 372H40Q28 372 28 360V158Q28 146 40 146Z";
/** The dark plate of the transport keys. */
export const TRANSPORT = [28, 506, 602, 98];
