/**
 * Where the knobs of a real device were turned to, read from the queue the panel's messages wait in (data/map/screen.mjs,
 * measure:2026-10-29/test-modus-fernsteuerung). The firmware takes a message out by moving an index only, so the
 * queue still holds the last 1024 of them.
 */
import { BLOCKS } from "./map/index.mjs";
import { readU32le } from "./bytes.mjs";
import { FROM_DRAWING } from "./remote.mjs";

const QUEUE = BLOCKS.get("panelQueue");
const { ram, entry, entries, mark } = QUEUE.meta;
const RING = entry * entries;
/** The most one call reads; a longer backlog comes with the next calls, so it holds up neither display nor LEDs. */
const CHUNK = 512;
const KNOB = 2;

const u16 = (bytes, at) => bytes[at] | (bytes[at + 1] << 8);

/**
 * @param {(addr: number, length: number) => Promise<Uint8Array>} readRam
 * @param {number} from the place the last call returned; 0 at first, for what the queue holds from before
 * @returns {Promise<{at: number, knobs: Object<number, number>}>} the raw value (0 to 255) per knob turned since then;
 *   what the drawing or a plugin turned is left out: the device's knob did not move, and while a person drags a knob in
 *   the drawing, its own older values would pull it back
 */
export async function readInputs(readRam, from = 0) {
  const head = await readRam(ram, QUEUE.size);
  const written = u16(head, 0x10);
  if (u16(head, 0x0c) !== entry || u16(head, 0x18) !== RING - 1 || written >= RING || written % entry) {
    throw new Error("Die Warteschlange des Bedienfelds ist am erwarteten Ort nicht zu erkennen.");
  }
  const knobs = {};
  const length = Math.min((written < from ? RING : written) - from, CHUNK);
  if (length) {
    const bytes = await readRam(readU32le(head, 4) + from, length);
    for (let i = 0; i < length; i += entry) {
      const [type, index, high, low] = bytes.subarray(i, i + 4);
      if (type === KNOB && bytes[i + 5] !== FROM_DRAWING && bytes[i + entry - 1] !== mark) knobs[index] = Math.min((high << 8) | low, 255);
    }
  }
  return { at: (from + length) % RING, knobs };
}
