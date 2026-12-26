/** The animations the app brings, drawn here; Blechy's own come from the firmware's files (site/app/animations.mjs). */
import { Display, popupDisplay } from "./script/display.mjs";
import { frameToPixels } from "./loading-anim.mjs";

const drawn = (count, draw) => Array.from({ length: count }, (_, i) => {
  const d = new Display();
  draw(d, i);
  return frameToPixels(d.bytes);
});

function loadingBar(d, i) {
  d.text("LOADING", 43, 18);
  d.rect(13, 32, 102, 14);
  d.clearRect(14, 33, 100, 12);
  d.rect(16, 35, 4 * i, 8);
}

/** The sixteen pads in two rows of eight; the first `i` are lit. */
function pads(d, i) {
  for (let p = 0; p < 16; p++) {
    const x = 2 + 16 * (p % 8), y = p < 8 ? 16 : 36;
    d.rect(x, y, 12, 12);
    if (p >= i) d.clearRect(x + 1, y + 1, 10, 10);
  }
}

const TURN = 2 * Math.PI;
function levels(d, i) {
  for (let bar = 0; bar < 16; bar++) {
    const swing = Math.sin(TURN * (i / 16 + bar / 7)) + Math.sin(TURN * (2 * i / 16 + bar / 3));
    const steps = 2 + Math.round(3 * (swing + 2));
    for (let s = 0; s < steps; s++) d.rect(1 + 8 * bar, 59 - 4 * s, 6, 3);
  }
}

function wave(d, i) {
  const y = x => Math.round(31 + 22 * Math.sin(TURN * (x + 8 * i) / 64) * Math.sin(Math.PI * (x + 0.5) / 128));
  for (let x = 0; x < 128; x++) {
    const [a, b] = [y(x), y(Math.max(0, x - 1))];
    d.rect(x, Math.min(a, b), 1, Math.abs(a - b) + 2);
  }
}

/** The picture of an old television: it falls into a line, the line into a dot. */
function tube(d, i) {
  const flat = [64, 48, 34, 22, 14, 8, 4, 2];
  const height = flat[i] ?? 2;
  const width = i < flat.length ? 128 : [96, 64, 36, 16, 6, 2, 2, 0][i - flat.length];
  d.rect((128 - width) / 2, (64 - height) / 2, width, height);
}

/** The firmware's window with `text`, its look redrawn. */
export function windowPicture(text, x) {
  const content = new Display();
  content.text(text, x, 27);
  return frameToPixels(popupDisplay(content).bytes);
}

export const ANIM_PRESETS = [
  { id: "bar", when: "load", run: "once", pictures: () => drawn(25, loadingBar) },
  { id: "pads", when: "load", run: "once", pictures: () => drawn(17, pads) },
  { id: "levels", when: "load", run: "circle", pictures: () => drawn(16, levels) },
  { id: "wave", when: "load", run: "circle", pictures: () => drawn(8, wave) },
  { id: "tube", when: "off", run: "once", seconds: 1, pictures: () => drawn(16, tube) },
];
