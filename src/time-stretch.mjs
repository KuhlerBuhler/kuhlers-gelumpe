/**
 * Another tempo for a sound: with its pitch going along (resampling), or at the same pitch. For the second the sound is cut into
 * overlapping frames that are laid out at the new spacing; each frame may move a little to where its wave fits the one before
 * (WSOLA). Frames around an attack are laid exactly and together, so a drum hit stays one hit. The end runs on into the start, so
 * a loop stays a loop. No DOM.
 */
import { runSync } from "./bpm-detect.mjs";
import { toWav16 } from "./loop-cut.mjs";
import { resamplePcm16 } from "./sample-optimize.mjs";

const FRAME_MS = 60;
/** A frame moves this far either way: one whole wave of 40 Hz, or a few of a chord until its notes meet again. */
const SEEK_MS = 25;
const ONSET_MS = 4;
/** An attack is this many times as strong as anything in the 40 ms before it; the single pulses of a deep bass are not. */
const RISE = 2;

/** The attacks of a sound, as sample positions a little before the rise. */
export function attacks(channels, rate) {
  const hop = Math.round((ONSET_MS * rate) / 1000);
  const count = Math.floor(channels[0].length / hop);
  const level = new Float64Array(count);
  let loudest = 0;
  for (let i = 0; i < count; i++) {
    let sum = 0;
    // The difference of neighbours lifts the click of an attack over a bass that runs on under it.
    for (const data of channels) for (let k = i * hop + 1; k < (i + 1) * hop; k++) sum += (data[k] - data[k - 1]) ** 2;
    level[i] = sum;
    loudest = Math.max(loudest, sum);
  }
  const found = [];
  const back = Math.round(40 / ONSET_MS);
  for (let i = 0; i < count; i++) {
    let before = 0;
    for (let k = Math.max(0, i - back); k < i; k++) before = Math.max(before, level[k]);
    if (level[i] <= loudest / 1000 || level[i] < before * RISE) continue;
    const at = Math.max(0, i * hop - (hop >> 1));
    if (!found.length || at - found.at(-1) > 12 * hop) found.push(at);
  }
  return found;
}

/**
 * @param {Float32Array[]} channels one or two of equal length
 * @param {number} rate
 * @param {number} ratio new length by old length
 * @returns {Generator<number, Float32Array[]>} the same pitch, `Math.round(length * ratio)` samples; yields how much is done
 */
export function* stretchSteps(channels, rate, ratio) {
  const n = channels[0].length;
  const length = Math.round(n * ratio);
  const hop = Math.min(Math.round((FRAME_MS * rate) / 2000), length >> 1, n >> 1);
  if (hop < 16 || length === n) return channels.map(data => Float32Array.from({ length }, (_, i) => data[i] ?? 0));
  const seek = Math.min(Math.round((SEEK_MS * rate) / 1000), hop);
  // A copy with the end before the start and the start behind the end: a frame may reach over both.
  const pad = 4 * hop;
  const around = data => Float32Array.from({ length: n + 2 * pad }, (_, i) => data[(((i - pad) % n) + n) % n]);
  const lines = channels.map(around);
  const hits = attacks(channels, rate);
  const frames = Math.max(2, Math.round(length / hop));
  const step = length / frames;

  /** Where the frame around output position `at` is read, and whether it may move. */
  function plan(at) {
    let near = null;
    for (const hit of hits) if (near === null || Math.abs(hit * ratio - at) < Math.abs(near * ratio - at)) near = hit;
    const pos = at / ratio;
    if (near === null) return { pos, free: true };
    const away = at - near * ratio;
    // Whole samples: a frame half a sample beside its neighbour would dull the attack.
    if (Math.abs(away) <= hop * 1.1) return { pos: near + at - Math.round(near * ratio), free: false };
    // The frames beside an attack stay clear of it, else it would be heard twice.
    return { pos: away < 0 ? Math.min(pos, near - hop) : Math.max(pos, near + hop), free: true };
  }

  /** The shift within reach at which the sound at `pos` is most like it is at each of `wanted`. */
  function fit(pos, wanted) {
    const score = (d, by) => {
      let ab = 0;
      let bb = 1e-9;
      for (const line of lines) for (const at of wanted) for (let i = -hop; i < hop; i += by) { const b = line[pad + pos + d + i]; ab += line[pad + at + i] * b; bb += b * b; }
      return ab / Math.sqrt(bb);
    };
    let best = 0;
    let top = -Infinity;
    for (let d = -seek; d <= seek; d += 4) { const s = score(d, 4); if (s > top) { top = s; best = d; } }
    const about = best;
    top = -Infinity;
    for (let d = about - 4; d <= about + 4; d++) { const s = score(d, 2); if (s > top) { top = s; best = d; } }
    return best;
  }

  const clamp = pos => Math.max(-hop, Math.min(n + hop, pos));
  const reads = [];
  for (let f = 0; f < frames; f++) {
    const { pos, free } = plan(Math.round(f * step));
    let at = Math.round(clamp(pos));
    // The last frame has to fit the first one as well, which follows it in a loop.
    if (f && free) at = clamp(at + fit(at, [reads[f - 1] + step, ...(f === frames - 1 ? [reads[0] - step] : [])].map(pos => clamp(Math.round(pos)))));
    reads.push(at);
    if ((f & 7) === 7) yield f / frames;
  }
  return lines.map(from => {
    const out = new Float32Array(length);
    for (let f = 0; f < frames; f++) {
      const centre = Math.round(f * step);
      const last = Math.round((f + 1) * step);
      const next = f + 1 < frames ? reads[f + 1] : reads[0];
      for (let i = centre; i < last; i++) {
        const w = 0.5 - 0.5 * Math.cos((Math.PI * (i - centre)) / (last - centre));
        out[i] = from[pad + reads[f] + i - centre] * (1 - w) + from[pad + next + i - last] * w;
      }
    }
    return out;
  });
}

/** Same as stretchSteps, in one go. */
export const stretch = (channels, rate, ratio) => runSync(stretchSteps(channels, rate, ratio));

/** Shorter or longer by `ratio` like a tape at another speed: higher when it gets faster. */
export function repitch(channels, ratio) {
  const length = Math.round(channels[0].length * ratio);
  const pcm = toWav16(channels).subarray(44);
  // The small addition keeps the resampler, which rounds down, at `length`.
  const out = resamplePcm16(pcm, channels.length, channels[0].length / (length + 1e-3));
  const view = new DataView(out.buffer, out.byteOffset, out.length);
  return channels.map((_, c) => Float32Array.from({ length }, (_, i) => view.getInt16((i * channels.length + c) * 2, true) / 32768));
}

/**
 * The sound at another tempo.
 * @param {Float32Array[]} channels
 * @param {number} rate
 * @param {{ from: number, to: number, samePitch: boolean }} tempo in beats per minute
 */
export const atTempo = (channels, rate, { from, to, samePitch }) => (samePitch ? stretch(channels, rate, from / to) : repitch(channels, from / to));
