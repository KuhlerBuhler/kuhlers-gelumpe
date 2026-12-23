/**
 * A small ESX-1 drawn from above as lines (SVG), for the device choice of the Patcher: the same places as the emulator's
 * front (esx-layout.mjs).
 */
import { outlineSvg, rect } from "./e2-art.mjs";
import { SPACE, KEY_PLACES, KNOB_PLACES, SCREEN_PLACE, PLATE, WINDOW } from "./esx-layout.mjs";

const RECTANGULAR = new Set(["slider", "ribbon"]);
const round = ([x, y, w]) => `<circle cx="${x + w / 2}" cy="${y + w / 2}" r="${w / 2}"/>`;

/** The ESX-1 as lines only, in the colour of the element (`currentColor`). */
export function esxOutline(label) {
  const { cx, cy, rx, ry } = WINDOW;
  return outlineSvg("cee-esx-outline", label, SPACE.width, SPACE.height, `<g fill="none" stroke="currentColor" stroke-width="7">`
    + `<path d="${PLATE}" stroke-width="12"/><ellipse cx="${cx}" cy="${cy}" rx="${rx}" ry="${ry}"/>`
    + rect(SCREEN_PLACE, 8)
    + Object.entries(KNOB_PLACES).map(([id, place]) => (RECTANGULAR.has(id) ? rect(place, 8) : round(place))).join("")
    + Object.entries(KEY_PLACES).map(([id, place]) => (id === "shift" ? round(place) : rect(place, 6))).join("")
    + `</g>`);
}
