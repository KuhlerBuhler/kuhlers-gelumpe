/**
 * The key of a mono signal: a chroma vector (energy per pitch class) from an FFT of 4096 samples at a hop of 2048, correlated
 * with the Krumhansl-Kessler profiles in all 12 rotations of major and minor. The root note is the octave in which the key's note
 * sounds most.
 */
import { fftInPlace, runSync } from "./bpm-detect.mjs";

const SIZE = 4096;
const HOP = 2048;
const LOW_HZ = 27.5;
const HIGH_HZ = 4200;
/** The root note is looked for from C3 up, where melodies are; below it only when it hardly sounds there. */
const MELODY_FROM = 48;
const MELODY_SHARE = 0.2;
/** Semitones from a note up to its 2nd, 3rd, 4th and 8th partial, and that partial: it is about 1/n as loud as the note. */
const OVERTONES = [[12, 2], [19, 3], [24, 4], [36, 8]];
const OVERTONE_ROOM = 1.5;
export const NOTES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];
const MAJOR = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88];
const MINOR = [6.33, 2.68, 3.52, 5.38, 2.6, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17];

/** The note of pitch class `root` that sounds most, null when it never does. */
function rootNote(heard, root) {
  const loudest = from => {
    let best = null;
    for (let note = root; note < heard.length; note += 12) if (note >= from && heard[note] > (best === null ? 0 : heard[best])) best = note;
    return best;
  };
  const any = loudest(0);
  const melody = loudest(MELODY_FROM);
  return melody !== null && heard[melody] >= heard[any] * MELODY_SHARE ? melody : any;
}

function correlation(a, b) {
  const n = a.length;
  const ma = a.reduce((x, y) => x + y, 0) / n;
  const mb = b.reduce((x, y) => x + y, 0) / n;
  let ab = 0;
  let aa = 0;
  let bb = 0;
  for (let i = 0; i < n; i++) { const p = a[i] - ma; const q = b[i] - mb; ab += p * q; aa += p * p; bb += q * q; }
  return aa > 0 && bb > 0 ? ab / Math.sqrt(aa * bb) : 0;
}

/**
 * @param {Float32Array} mono
 * @param {number} rate
 * @returns {Generator<number, { key: string, mode: "major"|"minor", note: number|null, confidence: number } | null>} null for silence; note: the root note as a MIDI number
 */
export function* detectKeySteps(mono, rate) {
  const first = Math.max(2, Math.floor((LOW_HZ * SIZE) / rate));
  const last = Math.min(SIZE / 2 - 2, Math.ceil((HIGH_HZ * SIZE) / rate));
  const mag = new Float64Array(SIZE / 2);
  const win = new Float64Array(SIZE);
  for (let i = 0; i < SIZE; i++) win[i] = 0.5 - 0.5 * Math.cos((2 * Math.PI * i) / (SIZE - 1));
  const re = new Float64Array(SIZE);
  const im = new Float64Array(SIZE);
  const chroma = new Float64Array(12);
  const heard = new Float64Array(128);
  const level = new Float64Array(128);
  const frames = Math.floor((mono.length - SIZE) / HOP) + 1;
  for (let f = 0; f < frames; f++) {
    const pos = f * HOP;
    for (let i = 0; i < SIZE; i++) { re[i] = mono[pos + i] * win[i]; im[i] = 0; }
    fftInPlace(re, im);
    for (let k = first - 1; k <= last + 1; k++) mag[k] = Math.sqrt(re[k] * re[k] + im[k] * im[k]);
    level.fill(0);
    // Each spectral peak counts once, at its interpolated frequency: a bin is wider than a semitone below 200 Hz.
    for (let k = first; k <= last; k++) {
      const m = mag[k];
      if (!(m > mag[k - 1] && m >= mag[k + 1])) continue;
      const l = Math.log(mag[k - 1] + 1e-12);
      const c = Math.log(m + 1e-12);
      const r = Math.log(mag[k + 1] + 1e-12);
      const delta = 0.5 * (l - r) / (l - 2 * c + r);
      const midi = Math.round(69 + 12 * Math.log2(((k + delta) * rate) / SIZE / 440));
      chroma[((midi % 12) + 12) % 12] += Math.sqrt(m);
      if (midi >= 0 && midi < 128) level[midi] = Math.max(level[midi], m);
    }
    for (let note = 0; note < 128; note++) {
      if (level[note] > 0 && !OVERTONES.some(([up, n]) => level[note - up] * OVERTONE_ROOM >= level[note] * n)) heard[note] += Math.sqrt(level[note]);
    }
    if ((f & 63) === 63) yield f / frames;
  }
  if (!chroma.some(v => v > 0)) return null;
  let best = { score: -2, root: 0, mode: "major" };
  let second = -2;
  for (const [mode, profile] of [["major", MAJOR], ["minor", MINOR]]) {
    for (let root = 0; root < 12; root++) {
      const rotated = profile.map((_, i) => profile[(i - root + 12) % 12]);
      const score = correlation(chroma, rotated);
      if (score > best.score) { second = best.score; best = { score, root, mode }; } else if (score > second) second = score;
    }
  }
  yield 1;
  return { key: NOTES[best.root], mode: best.mode, note: rootNote(heard, best.root), confidence: Math.max(0, Math.min(1, (best.score - second) * 5)) };
}

/** Same as detectKeySteps, in one go. */
export const detectKey = (mono, rate) => runSync(detectKeySteps(mono, rate));

/** The same key `by` semitones higher. */
export const transposed = ({ note = null, ...key }, by) => ({ ...key, key: NOTES[(((NOTES.indexOf(key.key) + by) % 12) + 12) % 12], note: note === null ? null : note + by });
