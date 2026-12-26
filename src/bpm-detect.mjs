/**
 * Tempo and beat grid of a mono signal: spectral flux, autocorrelation with a tempo preference, then a fine search of the
 * grid and a millisecond correction of its phase. Based on bpmDetect from hardtekkhub (same author).
 * Runs in a browser and in node: the heavy functions are generators that yield their progress (0 to 1), so the page can
 * run them in slices (runChunked) and the tests in one go (runSync).
 */

const FFT_SIZE = 1024;
const HOP = 256;
const BPM_MIN = 60;
const BPM_MAX = 200;

const twiddles = new Map();
function tables(n) {
  let t = twiddles.get(n);
  if (!t) {
    const cos = new Float64Array(n / 2);
    const sin = new Float64Array(n / 2);
    for (let i = 0; i < n / 2; i++) { cos[i] = Math.cos((2 * Math.PI * i) / n); sin[i] = -Math.sin((2 * Math.PI * i) / n); }
    const rev = new Uint32Array(n);
    const bits = Math.log2(n);
    for (let i = 0; i < n; i++) { let r = 0; for (let b = 0; b < bits; b++) r |= ((i >> b) & 1) << (bits - 1 - b); rev[i] = r; }
    t = { cos, sin, rev };
    twiddles.set(n, t);
  }
  return t;
}

/** In-place radix-2 FFT of re/im (length a power of two). */
export function fftInPlace(re, im) {
  const n = re.length;
  const { cos, sin, rev } = tables(n);
  for (let i = 0; i < n; i++) {
    const j = rev[i];
    if (j > i) { let x = re[i]; re[i] = re[j]; re[j] = x; x = im[i]; im[i] = im[j]; im[j] = x; }
  }
  for (let size = 2; size <= n; size <<= 1) {
    const half = size >> 1;
    const step = n / size;
    for (let start = 0; start < n; start += size) {
      for (let k = 0, w = 0; k < half; k++, w += step) {
        const a = start + k;
        const b = a + half;
        const tr = re[b] * cos[w] - im[b] * sin[w];
        const ti = re[b] * sin[w] + im[b] * cos[w];
        re[b] = re[a] - tr; im[b] = im[a] - ti;
        re[a] += tr; im[a] += ti;
      }
    }
  }
}

/** Runs a progress generator to its end at once and returns its result. */
export function runSync(gen) {
  for (;;) { const r = gen.next(); if (r.done) return r.value; }
}

/** Runs a progress generator and hands the thread back to the page every `budgetMs`, so the UI stays usable. */
export async function runChunked(gen, { onProgress, budgetMs = 30 } = {}) {
  let last = Date.now();
  for (;;) {
    const r = gen.next();
    if (r.done) return r.value;
    onProgress?.(r.value);
    if (Date.now() - last >= budgetMs) {
      await new Promise(resolve => setTimeout(resolve, 0));
      last = Date.now();
    }
  }
}

function hann(n) {
  const w = new Float64Array(n);
  for (let i = 0; i < n; i++) w[i] = 0.5 - 0.5 * Math.cos((2 * Math.PI * i) / (n - 1));
  return w;
}

/** Half-wave rectified spectral flux per frame of FFT_SIZE samples at HOP. */
function* onsetEnvelope(mono, share) {
  const half = FFT_SIZE >> 1;
  const win = hann(FFT_SIZE);
  const re = new Float64Array(FFT_SIZE);
  const im = new Float64Array(FFT_SIZE);
  let prev = new Float64Array(half);
  let mag = new Float64Array(half);
  const frames = Math.max(0, Math.floor((mono.length - FFT_SIZE) / HOP) + 1);
  const env = new Float64Array(frames);
  for (let f = 0; f < frames; f++) {
    const pos = f * HOP;
    for (let i = 0; i < FFT_SIZE; i++) { re[i] = mono[pos + i] * win[i]; im[i] = 0; }
    fftInPlace(re, im);
    let flux = 0;
    for (let k = 0; k < half; k++) {
      const m = Math.sqrt(re[k] * re[k] + im[k] * im[k]);
      mag[k] = m;
      const d = m - prev[k];
      if (d > 0) flux += d;
    }
    env[f] = flux;
    [prev, mag] = [mag, prev];
    if ((f & 511) === 511) yield (f / frames) * share;
  }
  return env;
}

/** The envelope minus its moving average of `win` frames, negatives clipped: only the rises are left. */
function detrend(env, win) {
  const out = new Float64Array(env.length);
  let sum = 0;
  const w = Math.max(1, win);
  for (let i = 0; i < env.length; i++) {
    sum += env[i];
    if (i >= w) sum -= env[i - w];
    out[i] = Math.max(0, env[i] - sum / Math.min(i + 1, w));
  }
  return out;
}

/** Folds the envelope at a period of `period` frames and returns the strongest phase (frames) and its share of the energy. */
function foldPeak(env, period, hist) {
  const bins = Math.max(8, Math.round(period));
  const h = hist.subarray(0, bins);
  h.fill(0);
  const scale = bins / period;
  let total = 0;
  for (let i = 0; i < env.length; i++) {
    const v = env[i];
    if (!v) continue;
    const ph = i - period * Math.floor(i / period);
    h[Math.min(bins - 1, Math.floor(ph * scale))] += v;
    total += v;
  }
  let best = -1;
  let at = 0;
  for (let b = 0; b < bins; b++) {
    const s = h[(b + bins - 1) % bins] + h[b] + h[(b + 1) % bins];
    if (s > best) { best = s; at = b; }
  }
  const l = h[(at + bins - 1) % bins];
  const c = h[at];
  const r = h[(at + 1) % bins];
  const centre = l + c + r > 0 ? at + (r - l) / (l + c + r) : at;
  return { score: total > 0 ? best / total : 0, phase: ((centre + 0.5) / bins) * period };
}

/** Per millisecond rise of the RMS: the onsets with their time to a millisecond. */
function fineOnsets(mono, rate) {
  const block = Math.max(1, Math.round(rate / 1000));
  const blocks = Math.floor(mono.length / block);
  const rms = new Float64Array(blocks);
  for (let b = 0; b < blocks; b++) {
    let s = 0;
    for (let i = b * block, e = i + block; i < e; i++) s += mono[i] * mono[i];
    rms[b] = Math.sqrt(s / block);
  }
  const out = new Float64Array(blocks);
  for (let b = 1; b < blocks; b++) out[b] = Math.max(0, rms[b] - rms[b - 1]);
  return { onsets: out, block };
}

/**
 * Tempo and beat grid. `beats` are the times (seconds) of every beat of the grid from the first one in the track; `phase` is
 * the first. The tempo is folded into 60 to 200 BPM, the result has one decimal. bpm is null when there is no pulse.
 * With `known`, the tempo is that one and only the place of the beats is searched.
 * @param {Float32Array} mono
 * @param {number} rate
 * @returns {Generator<number, { bpm: number|null, confidence: number, beats: number[], phase: number }>}
 */
export function* detectBpmSteps(mono, rate, { min = BPM_MIN, max = BPM_MAX, known = null } = {}) {
  const none = { bpm: null, confidence: 0, beats: [], phase: 0 };
  if (!mono?.length) return none;
  const fps = rate / HOP;
  const raw = yield* onsetEnvelope(mono, 0.6);
  const env = detrend(raw, Math.round(fps));
  if (env.length < 2 * fps) return none;
  const energy = env.reduce((a, b) => a + b, 0);
  if (!(energy > 0)) return none;

  const lagMin = Math.max(2, Math.floor((60 / max) * fps));
  const lagMax = Math.min(env.length - 2, Math.ceil((60 / min) * fps));
  if (lagMax <= lagMin) return none;
  const acf = new Float64Array(lagMax + 2);
  for (let lag = lagMin - 1; lag <= lagMax + 1; lag++) {
    let s = 0;
    for (let i = lag; i < env.length; i++) s += env[i] * env[i - lag];
    acf[lag] = s / (env.length - lag);
    if ((lag & 15) === 0) yield 0.6 + 0.2 * ((lag - lagMin) / (lagMax - lagMin));
  }
  const win3 = lag => (acf[lag - 1] || 0) + (acf[lag] || 0) + (acf[lag + 1] || 0);
  const weight = bpm => Math.exp(-0.5 * Math.pow(Math.log2(bpm / 120) / 0.9, 2));
  const scores = [];
  let best = { score: -Infinity, lag: 0 };
  for (let lag = lagMin; lag <= lagMax; lag++) {
    const score = win3(lag) * weight((60 * fps) / lag);
    scores.push(score);
    if (score > best.score) best = { score, lag };
  }
  if (best.lag === 0 || !(best.score > 0)) return none;
  // The preference for 120 can pick half the pulse of a fast track: when the half lag is nearly as strong, the pulse is there.
  for (;;) {
    const half = Math.round(best.lag / 2);
    if (half < lagMin || (60 * fps) / half > max * 1.02) break;
    if (win3(half) >= 0.8 * win3(best.lag)) best = { score: best.score, lag: half }; else break;
  }
  const L = best.lag;
  const y0 = acf[L - 1] || 0;
  const y1 = acf[L] || 0;
  const y2 = acf[L + 1] || 0;
  const denom = y0 - 2 * y1 + y2;
  const delta = denom < 0 ? Math.max(-0.5, Math.min(0.5, (0.5 * (y0 - y2)) / denom)) : 0;
  const coarse = known ?? (60 * fps) / (L + delta);
  const mean = scores.reduce((a, b) => a + b, 0) / scores.length;
  const confidence = mean > 0 ? Math.min(1, best.score / (mean * 4)) : 0;

  // Fine search: the tempo near the estimate at which the onsets fold most sharply onto one phase.
  const hist = new Float64Array(Math.ceil(fps * 60 / min) + 16);
  let top = { score: -1, bpm: coarse, phase: 0 };
  const span = known ? 0 : coarse * 0.02;
  const steps = Math.round((2 * span) / 0.05);
  for (let s = 0; s <= steps; s++) {
    const bpm = coarse - span + s * 0.05;
    const peak = foldPeak(env, (60 * fps) / bpm, hist);
    if (peak.score > top.score + 1e-12) top = { score: peak.score, bpm, phase: peak.phase };
    if ((s & 7) === 0) yield 0.8 + 0.15 * (s / steps);
  }
  const bpm = Math.min(max, Math.max(min, Math.round(top.bpm * 10) / 10));
  const period = 60 / top.bpm;
  // A frame's window starts at i * HOP: its centre is the time the flux belongs to.
  let phase = (top.phase * HOP + FFT_SIZE / 2) / rate;
  phase -= period * Math.floor(phase / period);

  // Correct the phase to the millisecond with the onsets of the signal itself: the median distance of the strongest onset near each beat.
  const { onsets, block } = fineOnsets(mono, rate);
  const reach = Math.round(0.04 * 1000);
  const offsets = [];
  const seen = Math.min(200, Math.floor((mono.length / rate - phase) / period));
  for (let k = 0; k < seen; k++) {
    const centre = Math.round(((phase + k * period) * rate) / block);
    let peak = 0;
    let at = 0;
    for (let j = Math.max(1, centre - reach); j <= Math.min(onsets.length - 1, centre + reach); j++) if (onsets[j] > peak) { peak = onsets[j]; at = j - centre; }
    if (peak > 0) offsets.push(at);
  }
  if (offsets.length) {
    offsets.sort((a, b) => a - b);
    phase += (offsets[offsets.length >> 1] * block) / rate;
  }
  phase -= period * Math.floor(phase / period);
  const duration = mono.length / rate;
  const beats = [];
  for (let t = phase; t < duration - 1e-9; t += period) beats.push(t);
  yield 1;
  return { bpm, confidence, beats, phase };
}

/** Same as detectBpmSteps, in one go. */
export const detectBpm = (mono, rate, options) => runSync(detectBpmSteps(mono, rate, options));
