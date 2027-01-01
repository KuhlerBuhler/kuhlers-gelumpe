/**
 * Another tempo for a sound: with its pitch going along (resampling), or at the same pitch. For the second the sound is cut into
 * overlapping frames that are laid out at the new spacing, and every note in them is turned in phase to where it goes on from the
 * frame before (a phase vocoder with the bins around a peak locked to it). Around an attack the sound runs at its own speed, so a
 * drum hit stays one hit. The end runs on into the start, so a loop stays a loop. No DOM.
 */
import { fftInPlace, runSync } from "./bpm-detect.mjs";
import { toWav16 } from "./loop-cut.mjs";
import { resamplePcm16 } from "./sample-optimize.mjs";

/**
 * The bands in hertz, each with its window in seconds: a deep bass needs a long one to keep its notes apart, an attack a short one to stay
 * sharp. `overlap` windows lie over each other. Within `hold` seconds of an attack the sound runs at its own speed.
 */
const BANDS = [
  { low: 0, high: 500, window: 0.093, overlap: 8, hold: 0.03 },
  { low: 500, high: 3000, window: 0.046, overlap: 4, hold: 0.025 },
  { low: 3000, high: Infinity, window: 0.023, overlap: 4, hold: 0.014 },
];
/** A bin starts anew with an attack when it has this many times the power after it. */
const RISE_POWER = 4;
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

/** Where the sound is read for output position `t`: at its own speed within `hold` of an attack, evenly in between. */
function reader(hits, n, ratio, hold) {
  if (!hits.length) return t => t / ratio;
  return t => {
    let i = hits.length;
    while (i && hits[i - 1] * ratio > t) i--;
    const from = i ? hits[i - 1] : hits.at(-1) - n;
    const to = i < hits.length ? hits[i] : hits[0] + n;
    const keep = Math.min(hold, (to - from) * Math.min(1, ratio) * 0.35);
    const after = t - from * ratio;
    const before = to * ratio - t;
    if (after <= keep) return from + after;
    if (before <= keep) return to - before;
    return from + keep + ((after - keep) * (to - from - 2 * keep)) / ((to - from) * ratio - 2 * keep);
  };
}

/** How much of the frequency `hz` belongs to the band from `low` to `high`: neighbours share a stretch around their border and add up to one. */
const share = (hz, low, high) => {
  const over = border => Math.max(0, Math.min(1, (hz / border - 0.85) / 0.3));
  return (low ? over(low) : 1) - (high < Infinity ? over(high) : 0);
};

/** One band of the stretched sound, added to `out`. Yields how much is done. */
function* stretchBand(channels, rate, ratio, hits, { low, high, window, overlap, hold }, out) {
  const n = channels[0].length;
  const { length } = out[0];
  const size = 2 ** Math.round(Math.log2(window * rate));
  const half = size >> 1;
  const frames = Math.max(overlap, Math.round((length * overlap) / size));
  const step = length / frames;
  const hann = Float64Array.from({ length: size }, (_, i) => 0.5 - 0.5 * Math.cos((2 * Math.PI * i) / size));
  const gains = Float64Array.from({ length: half }, (_, k) => share((k * rate) / size, low, high));
  // The bins on both sides belong to peaks of this band as well.
  const first = Math.max(0, gains.findIndex(gain => gain > 0) - 2);
  const last = Math.min(half - 1, gains.findLastIndex(gain => gain > 0) + 2);
  const read = reader(hits, n, ratio, hold * rate);
  const centre = f => Math.round(f * step);
  const re = new Float64Array(size);
  const im = new Float64Array(size);
  const bins = () => channels.map(() => ({ re: new Float64Array(half), im: new Float64Array(half) }));

  /** The spectra at two places, in one transform. */
  function spectra(data, at, atOther, into, other) {
    for (let i = 0; i < size; i++) {
      const to = (i + half) & (size - 1);
      re[to] = data[(((at - half + i) % n) + n) % n] * hann[i];
      im[to] = data[(((atOther - half + i) % n) + n) % n] * hann[i];
    }
    fftInPlace(re, im);
    for (let k = first; k <= last; k++) {
      const m = (size - k) & (size - 1);
      into.re[k] = (re[k] + re[m]) / 2;
      into.im[k] = (im[k] - im[m]) / 2;
      other.re[k] = (im[k] + im[m]) / 2;
      other.im[k] = (re[m] - re[k]) / 2;
    }
  }
  const powers = spectrum => {
    const sum = new Float64Array(half);
    for (const part of spectrum) for (let k = first; k <= last; k++) sum[k] += part.re[k] ** 2 + part.im[k] ** 2;
    return sum;
  };
  const around = (sum, k) => (sum[k - 1] ?? 0) + sum[k] + (sum[k + 1] ?? 0);

  /** The attack whose surroundings are read at their own speed in this frame, -1 for none. */
  const held = f => hits.findIndex(hit => {
    const away = Math.abs(centre(f) - hit * ratio);
    return Math.min(away, length - away) <= hold * rate + step / 2;
  });
  /** Whether a bin gets louder with an attack. */
  function risesAt(hit) {
    const after = bins();
    const before = bins();
    channels.forEach((data, c) => spectra(data, hit + Math.round(size * 0.3), hit - Math.round(size * 0.4), after[c], before[c]));
    const loud = powers(after);
    const quiet = powers(before);
    return k => around(loud, k) > RISE_POWER * around(quiet, k);
  }

  const now = bins();
  const back = bins();
  const turn = { re: new Float64Array(half), im: new Float64Array(half) };
  /**
   * The spectrum of frame f, turned in phase so that it goes on from `previous`. Every peak turns as one with the bins around it, which
   * keeps its shape. What starts with an attack keeps the phase it has in the sound.
   */
  function follow(f, previous, hit, turned) {
    const at = Math.round(read(centre(f)));
    const rises = hit < 0 ? null : risesAt(hits[hit]);
    channels.forEach((data, c) => spectra(data, at, at - (centre(f) - centre(f - 1)), now[c], back[c]));
    if (!previous) { turn.re.fill(1); turn.im.fill(0); } else {
      const sum = powers(now);
      const peaks = [];
      for (let k = first; k <= last; k++) if (sum[k] >= (sum[k - 1] ?? 0) && sum[k] > (sum[k + 1] ?? 0) && sum[k] >= (sum[k - 2] ?? 0) && sum[k] > (sum[k + 2] ?? 0)) peaks.push(k);
      if (!peaks.length) peaks.push(first);
      let from = first;
      peaks.forEach((peak, p) => {
        let to = last;
        if (p + 1 < peaks.length) {
          to = peak;
          for (let k = peak; k < peaks[p + 1]; k++) if (sum[k] < sum[to]) to = k;
          // The bin between two peaks goes with the louder side, else it would turn with the wrong note.
          if (to > peak && sum[to + 1] > sum[to - 1]) to--;
        }
        let x = 0;
        let y = 0;
        for (let c = 0; c < channels.length; c++) {
          for (let k = Math.max(first, peak - 1); k <= Math.min(last, peak + 1); k++) {
            x += previous[c].re[k] * back[c].re[k] + previous[c].im[k] * back[c].im[k];
            y += previous[c].im[k] * back[c].re[k] - previous[c].re[k] * back[c].im[k];
          }
        }
        const long = Math.hypot(x, y);
        const fresh = long < 1e-20 || rises?.(peak);
        for (let k = from; k <= to; k++) { turn.re[k] = fresh ? 1 : x / long; turn.im[k] = fresh ? 0 : y / long; }
        from = to + 1;
      });
    }
    channels.forEach((_, c) => {
      for (let k = first; k <= last; k++) {
        turned[c].re[k] = now[c].re[k] * turn.re[k] - now[c].im[k] * turn.im[k];
        turned[c].im[k] = now[c].re[k] * turn.im[k] + now[c].im[k] * turn.re[k];
      }
    });
  }

  // The squares of the windows that overlap add up to 3/8 of a window by the step.
  const scale = step / (0.375 * size * size);
  /** Adds frame f to the sound, both channels in one transform; `extra` turns a bin a little further. */
  function lay(f, turned, extra) {
    re.fill(0);
    im.fill(0);
    for (const [c, part] of turned.entries()) {
      for (let k = first; k <= last; k++) {
        const angle = extra ? extra(k) : 0;
        const cos = angle ? Math.cos(angle) : 1;
        const sin = angle ? Math.sin(angle) : 0;
        const x = (part.re[k] * cos - part.im[k] * sin) * gains[k];
        if (!k) { (c ? re : im)[0] = x; continue; }
        const y = (part.re[k] * sin + part.im[k] * cos) * gains[k];
        // Swapped parts make the transform run backwards; the second channel rides on the imaginary part.
        if (c) { im[k] -= y; re[k] += x; im[size - k] += y; re[size - k] += x; } else { im[k] += x; re[k] += y; im[size - k] += x; re[size - k] -= y; }
      }
    }
    fftInPlace(re, im);
    for (let i = 0; i < size; i++) {
      const to = (((centre(f) - half + i) % length) + length) % length;
      const from = (i + half) & (size - 1);
      out[0][to] += im[from] * hann[i] * scale;
      if (out[1]) out[1][to] += re[from] * hann[i] * scale;
    }
  }

  const holds = Array.from({ length: frames + 1 }, (_, f) => held(f % frames));
  const enters = f => (f && holds[f] !== holds[f - 1] ? holds[f] : -1);
  // The end goes on into the start: the last frames turn bit by bit to the phases the first one has.
  let tail = Math.max(0, frames - 8 * overlap);
  for (let f = tail + 1; f < frames - 3; f++) if (holds[f - 1] >= 0 && holds[f] < 0) tail = f;
  let previous = null;
  let turned = bins();
  let spare = bins();
  const advance = f => { follow(f, previous, enters(f), turned); previous = turned; [turned, spare] = [spare, turned]; };
  for (let f = 0; f < tail; f++) {
    advance(f);
    lay(f, previous);
    if ((f & 7) === 7) yield f / frames;
  }
  const start = previous?.map(part => ({ re: part.re.slice(), im: part.im.slice() })) ?? null;
  for (let f = tail; f <= frames; f++) advance(f);
  const missing = Float64Array.from({ length: half }, (_, k) => -Math.atan2(turn.im[k], turn.re[k]));
  previous = start;
  for (let f = tail; f < frames; f++) {
    advance(f);
    lay(f, previous, k => (missing[k] * (f - tail)) / (frames - tail));
  }
  yield 1;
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
  if (Math.min(length, n) < 32 || length === n) return channels.map(data => Float32Array.from({ length }, (_, i) => data[i] ?? 0));
  const hits = attacks(channels, rate);
  const out = channels.map(() => new Float32Array(length));
  const bands = BANDS.filter(({ low }) => low < rate / 2);
  for (const [i, band] of bands.entries()) for (const done of stretchBand(channels, rate, ratio, hits, band, out)) yield (i + done) / bands.length;
  return out;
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
