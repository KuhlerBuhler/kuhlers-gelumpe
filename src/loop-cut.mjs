/**
 * Cutting a loop out of a track: where the first beat of a bar is, which stretches of 4 or 8 bars loop cleanly, where to cut
 * and how to render and write the result. Pure functions on mono samples, no DOM.
 */

const LOW_HZ = 150;
const PEAK = 10 ** (-1 / 20);

/** Index in `beats` (0 to 3) of the beat that starts a bar: the one with the most low-band energy, averaged over all bars. */
export function findDownbeat(mono, rate, beats) {
  if (beats.length < 4) return 0;
  const a = Math.exp((-2 * Math.PI * LOW_HZ) / rate);
  const period = beats[1] - beats[0];
  const len = Math.round(Math.min(0.2, period * 0.5) * rate);
  const from = beats.map(t => Math.round(t * rate));
  const sums = [0, 0, 0, 0];
  const counts = [0, 0, 0, 0];
  let s1 = 0;
  let s2 = 0;
  let b = 0;
  let e = 0;
  for (let i = Math.max(0, from[0]); i < mono.length && b < beats.length; i++) {
    s1 = (1 - a) * mono[i] + a * s1;
    s2 = (1 - a) * s1 + a * s2;
    if (i >= from[b] + len) { sums[b & 3] += e / len; counts[b & 3]++; e = 0; b++; if (b >= beats.length) break; }
    if (i >= from[b]) e += s2 * s2;
  }
  let best = 0;
  let top = -1;
  for (let r = 0; r < 4; r++) {
    const mean = counts[r] ? sums[r] / counts[r] : 0;
    if (mean > top) { top = mean; best = r; }
  }
  return best;
}

const rmsOf = (x, from, to) => {
  let s = 0;
  for (let i = from; i < to; i++) s += x[i] * x[i];
  return to > from ? Math.sqrt(s / (to - from)) : 0;
};

/** Correlation of the `n` samples before `a` with the `n` samples before `b`, 0 when one of them lacks the samples. */
function seamCorrelation(x, a, b, n) {
  if (a < n || b < n || b > x.length) return 0;
  let ab = 0;
  let aa = 0;
  let bb = 0;
  for (let i = 1; i <= n; i++) { const p = x[a - i]; const q = x[b - i]; ab += p * q; aa += p * p; bb += q * q; }
  return aa > 0 && bb > 0 ? ab / Math.sqrt(aa * bb) : 0;
}

/**
 * The stretches of `bars` bars (4/4) that start on a first beat, best first, at most 5: the score is 0.7 times the correlation
 * of the 20 ms before the end with the 20 ms before the start, plus 0.3 times how alike the first and last bar are in level.
 * @returns {{ start: number, end: number, score: number }[]} sample positions
 */
export function loopCandidates(mono, rate, beats, downbeat, bars) {
  const span = bars * 4;
  const seam = Math.round(0.02 * rate);
  const out = [];
  for (let i = downbeat; i + span < beats.length; i += 4) {
    const start = Math.round(beats[i] * rate);
    const end = Math.round(beats[i + span] * rate);
    if (end > mono.length || end <= start) continue;
    const bar = Math.round((end - start) / bars);
    const first = rmsOf(mono, start, start + bar);
    const last = rmsOf(mono, end - bar, end);
    const top = Math.max(first, last);
    const alike = top > 0 ? 1 - Math.abs(first - last) / top : 1;
    const corr = Math.max(0, seamCorrelation(mono, start, end, seam));
    out.push({ start, end, score: 0.7 * corr + 0.3 * alike });
  }
  return out.sort((p, q) => q.score - p.score).slice(0, 5);
}

/** The nearest sign change of the signal within `ms` of `pos`, or `pos` itself when there is none. */
export function snapZero(mono, pos, rate, ms = 2) {
  const reach = Math.round((ms * rate) / 1000);
  for (let d = 0; d <= reach; d++) {
    for (const i of d === 0 ? [pos] : [pos - d, pos + d]) {
      if (i < 1 || i >= mono.length) continue;
      if (mono[i] === 0 || (mono[i - 1] < 0) !== (mono[i] < 0)) return i;
    }
  }
  return pos;
}

/**
 * The loop as its own samples. The end is crossfaded (equal power) with the audio before the start, so the jump from the last
 * sample to the first has no step. With `normalize` the peak is set to -1 dBFS.
 */
export function renderLoop(mono, rate, start, end, { fadeMs = 10, normalize = true } = {}) {
  const length = end - start;
  const out = Float32Array.from(mono.subarray(start, end));
  const fade = Math.min(Math.round((fadeMs * rate) / 1000), start, length >> 1);
  for (let i = 0; i < fade; i++) {
    const t = ((i + 0.5) / fade) * (Math.PI / 2);
    out[length - fade + i] = mono[end - fade + i] * Math.cos(t) + mono[start - fade + i] * Math.sin(t);
  }
  if (normalize) {
    let peak = 0;
    for (let i = 0; i < out.length; i++) peak = Math.max(peak, Math.abs(out[i]));
    if (peak > 0) { const g = PEAK / peak; for (let i = 0; i < out.length; i++) out[i] *= g; }
  }
  return out;
}

/** A 16-bit PCM WAV (RIFF, fmt, data) of the samples, which are clipped to -1..1: one channel, or a list of channels of equal length. */
export function toWav16(samples, rate = 48000) {
  const channels = Array.isArray(samples) ? samples : [samples];
  const frame = channels.length * 2;
  const bytes = channels[0].length * frame;
  const out = new Uint8Array(44 + bytes);
  const view = new DataView(out.buffer);
  const tag = (at, s) => { for (let i = 0; i < 4; i++) out[at + i] = s.charCodeAt(i); };
  tag(0, "RIFF"); view.setUint32(4, 36 + bytes, true); tag(8, "WAVE");
  tag(12, "fmt "); view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, channels.length, true);
  view.setUint32(24, rate, true); view.setUint32(28, rate * frame, true); view.setUint16(32, frame, true); view.setUint16(34, 16, true);
  tag(36, "data"); view.setUint32(40, bytes, true);
  channels.forEach((data, c) => { for (let i = 0; i < data.length; i++) view.setInt16(44 + i * frame + c * 2, Math.round(Math.max(-1, Math.min(1, data[i])) * 32767), true); });
  return out;
}
