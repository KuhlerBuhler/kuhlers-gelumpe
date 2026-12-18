/**
 * A small ESX-1 drawn from above (SVG), laid out like the emulator's front (site/app/panel-esx.mjs): the places of its
 * controls were read off that front at a width of 200. Drawn as lines, for the emulator card of the start page.
 */
import { outlineSvg, rect, circle } from "./e2-art.mjs";

const W = 200;
const H = 116;

const SCREEN = [3.8, 17.5, 61.3, 23.4];
/** The ribbon and the slider of the arpeggiator. */
const STRIPS = [[8.1, 82.8, 11.3, 28.8], [27.2, 82.8, 6.3, 28.8]];
/** Knobs, the Effect switch and the dial: centre x, centre y, radius. The power switch is the first. */
const KNOBS = [
  [6.9, 10.3, 3.1], [19.8, 10.2, 3.6], [34.2, 10.2, 3.6], [54.2, 10.2, 3.6],
  [94.2, 25.5, 5.8], [115.8, 26.1, 5.5], [108.4, 41.9, 3.4], [123.1, 41.9, 3.4],
  [139.1, 12.5, 3.8], [158.4, 12.5, 3.8], [139.1, 24.7, 3.8], [158.4, 24.7, 3.8], [139.1, 36.9, 3.8],
  [174.7, 12.5, 3.8], [189.7, 12.5, 3.8], [174.4, 56.3, 3.1], [189.7, 56.3, 3.1], [182.2, 65.3, 3.1],
];
/** The part keys and the step keys: 16 across, one pitch. */
const PITCH = 9.53;
/** Keys: x, y, width, height. */
const KEYS = [
  // right of the display, the cursor keys, the mode keys, the transport row
  [67.2, 17.5, 15.3, 4.4], [67.2, 23.1, 15.3, 4.4], [67.2, 28.8, 15.3, 4.4], [67.2, 36.6, 15.3, 4.4],
  [3.8, 42.8, 8.8, 4.7], [3.8, 49.4, 8.8, 4.7],
  ...Array.from({ length: 6 }, (_, i) => [14.1 + i * 14.37, 55.9, 13.1, 4.1]),
  [3.8, 64.1, 11.3, 7.8], [16.3, 64.1, 11.3, 7.8], [28.8, 64.1, 11.3, 7.8], [41.3, 64.1, 17.2, 7.8],
  [59.7, 64.1, 10.9, 7.8], [71.9, 64.1, 12.5, 7.8], [85.6, 64.1, 12.5, 7.8],
  // EFFECT, PART COMMON, MODULATION and FILTER
  [116.9, 56.6, 11.9, 3.8], [103.1, 66.9, 12.2, 3.8], [116.9, 66.9, 11.9, 3.8],
  [148.8, 39.1, 15.6, 3.8], [133.1, 53.1, 14.7, 3.8], [148.8, 53.1, 15.6, 3.8], [133.1, 59.1, 14.7, 3.8], [148.8, 59.1, 15.6, 3.8],
  [133.1, 65, 14.7, 3.8],
  [169.7, 33.4, 11.6, 3.8], [169.7, 39.7, 11.6, 3.8], [183.1, 39.7, 11.6, 3.8], [169.4, 69.7, 9.4, 3.4],
  // the part keys, the row with SHIFT, the step keys
  ...Array.from({ length: 16 }, (_, i) => [43.8 + i * PITCH, 80, 8.6, 8.8]),
  [50.9, 92.8, 11.9, 4.1], [63.8, 92.8, 11.9, 4.1], [76.9, 92.8, 6.6, 4.1], [84.4, 92.8, 6.6, 4.1],
  ...Array.from({ length: 16 }, (_, i) => [43.8 + i * PITCH, 99.4, 8.6, 10]),
];
/** SHIFT, the round key. */
const SHIFT = [46.75, 94.85, 2.95];

/** The ESX-1 as lines only, in the colour of the element (`currentColor`). */
export function esxOutline(label) {
  return outlineSvg("cee-esx-outline", label, W, H, `<g fill="none" stroke="currentColor" stroke-width="1.2">`
    + `<rect x="1" y="1" width="${W - 2}" height="${H - 2}" rx="4" stroke-width="2"/>`
    + rect(SCREEN, 1.5)
    + STRIPS.map(s => rect(s, 1.5)).join("")
    + KNOBS.map(k => circle(k)).join("")
    + circle(SHIFT)
    + KEYS.map(b => rect(b, 1)).join("")
    + `</g>`);
}
