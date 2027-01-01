/**
 * An equalizer of five bands and the loudness of a sound. The filters are the ones of the "Audio EQ Cookbook" by Robert
 * Bristow-Johnson, which Web Audio uses too, so a sound comes out the way it was heard. No DOM.
 */

/** @typedef {{ type: "highpass"|"peaking"|"highshelf"|"lowpass", freq: number, gain?: number, q: number }} Band gain in dB */

export const LOWEST = 20;
export const GAIN_MAX = 18;
const FLAT_Q = Math.SQRT1_2;
/** A cut that stands at the rim of the picture and a bell without gain do nothing. */
const rests = (band, highest) => (band.type === "highpass" ? band.freq <= LOWEST : band.type === "lowpass" ? band.freq >= highest : Math.abs(band.gain) < 0.05);
/** The highest frequency there is a band for, at this rate. */
export const highestOf = rate => Math.min(20000, Math.floor(rate / 2));
export const activeBands = (bands, rate) => bands.filter(band => !rests(band, highestOf(rate)));

/** Numerator and denominator of a band, the first of the denominator being 1. */
function coefficients({ type, freq, gain = 0, q }, rate) {
  const w = (2 * Math.PI * Math.min(freq, rate * 0.499)) / rate;
  const cos = Math.cos(w);
  const alpha = Math.sin(w) / (2 * q);
  const A = 10 ** (gain / 40);
  const root = 2 * Math.sqrt(A) * alpha;
  const [b, a] = {
    highpass: () => [[(1 + cos) / 2, -(1 + cos), (1 + cos) / 2], [1 + alpha, -2 * cos, 1 - alpha]],
    lowpass: () => [[(1 - cos) / 2, 1 - cos, (1 - cos) / 2], [1 + alpha, -2 * cos, 1 - alpha]],
    peaking: () => [[1 + alpha * A, -2 * cos, 1 - alpha * A], [1 + alpha / A, -2 * cos, 1 - alpha / A]],
    highshelf: () => [
      [A * (A + 1 + (A - 1) * cos + root), -2 * A * (A - 1 + (A + 1) * cos), A * (A + 1 + (A - 1) * cos - root)],
      [A + 1 - (A - 1) * cos + root, 2 * (A - 1 - (A + 1) * cos), A + 1 - (A - 1) * cos - root],
    ],
  }[type]();
  return { b: b.map(x => x / a[0]), a: a.map(x => x / a[0]) };
}

/** @param {Band[]} bands */
function filtered(data, rate, bands) {
  const out = Float64Array.from(data);
  for (const band of bands) {
    const { b, a } = coefficients(band, rate);
    let [x1, x2, y1, y2] = [0, 0, 0, 0];
    for (let i = 0; i < out.length; i++) {
      const x = out[i];
      const y = b[0] * x + b[1] * x1 + b[2] * x2 - a[1] * y1 - a[2] * y2;
      out[i] = y;
      x2 = x1; x1 = x;
      y2 = y1; y1 = y;
    }
  }
  return out;
}

/** The sound through the bands; when that gets louder than full scale, all of it is turned down so nothing is cut off. */
export function equalize(channels, rate, bands) {
  const active = activeBands(bands, rate);
  const out = channels.map(data => filtered(data, rate, active));
  let peak = 1;
  for (const data of out) for (const x of data) peak = Math.max(peak, Math.abs(x));
  return out.map(data => Float32Array.from(data, x => x / peak));
}

/** What the bands do to a frequency, in dB. */
export function responseAt(bands, rate, freq) {
  const w = (2 * Math.PI * freq) / rate;
  const size = ([c0, c1, c2]) => Math.hypot(c0 + c1 * Math.cos(w) + c2 * Math.cos(2 * w), c1 * Math.sin(w) + c2 * Math.sin(2 * w));
  return activeBands(bands, rate).reduce((sum, band) => {
    const { b, a } = coefficients(band, rate);
    return sum + 20 * Math.log10(size(b) / size(a) || 1e-9);
  }, 0);
}

/**
 * How the ear weighs a sound (ITU-R BS.1770): a little more of the highs, less of the lowest. The standard names the shelf by
 * the frequency of its poles, 1681.97 Hz; the cookbook takes the middle of the slope, which lies lower by the fourth root of the gain.
 */
const EAR = [{ type: "highshelf", freq: 1681.97 / 10 ** (4 / 80), gain: 4, q: FLAT_Q }, { type: "highpass", freq: 38.14, q: 0.5 }];
const lufs = power => -0.691 + 10 * Math.log10(power);
/** The loudness of a sound in LUFS after ITU-R BS.1770, null for silence. A sound shorter than one block is measured as a whole. */
export function loudness(channels, rate) {
  const lines = channels.map(data => filtered(data, rate, EAR));
  const n = lines[0].length;
  const block = Math.min(n, Math.round(0.4 * rate));
  const powers = [];
  for (let at = 0; block && at + block <= n; at += Math.max(1, block >> 2)) {
    let sum = 0;
    for (const data of lines) for (let i = at; i < at + block; i++) sum += data[i] ** 2;
    powers.push(sum / block);
  }
  const mean = list => list.reduce((sum, x) => sum + x, 0) / list.length;
  const heard = powers.filter(x => lufs(x) > -70);
  if (!heard.length) return null;
  const gate = lufs(mean(heard)) - 10;
  return lufs(mean(heard.filter(x => lufs(x) > gate)));
}
