/**
 * The optimizer of the import: a 16-bit WAV is resampled to half its length (one octave up) and its TUNE is set to -12, so the
 * device plays it back at the original pitch with half the memory. Based on optimizeEs2Sample and resamplePcm16 from
 * hardtekkhub (same author), fixed to 12 semitones.
 */
import { wavChunks, ESLI, ESLI_TUNE } from "./sample-file.mjs";

export const OPTIMIZE_SEMITONES = 12;
const RATIO = 2 ** (OPTIMIZE_SEMITONES / 12);
const LOBES = 8;
const SLICES_AT = 0x50;
const SLICE_COUNT = 64;
const SLICE_SIZE = 16;

/** The WAV cannot be optimized; `reason` is "bits" (not 16-bit PCM) or "tune" (the sample has a TUNE already). */
export class OptimizeSkip extends Error {
  constructor(reason) { super(`not optimized: ${reason}`); this.reason = reason; }
}

/** Windowed-sinc (Lanczos) resampler for 16-bit little-endian PCM; going down, the cutoff drops to the new Nyquist. */
export function resamplePcm16(pcm, channels, ratio, lobes = LOBES) {
  const frameBytes = channels * 2;
  const total = Math.floor(pcm.length / frameBytes);
  const frames = Math.max(1, Math.floor(total / ratio));
  const out = new Uint8Array(frames * frameBytes);
  if (total === 0) return out;
  const input = new DataView(pcm.buffer, pcm.byteOffset, pcm.length);
  const output = new DataView(out.buffer);
  const cutoff = ratio > 1 ? 1 / ratio : 1;
  const support = Math.max(1, Math.ceil(lobes / cutoff));
  const RES = 1024;
  const table = new Float64Array(lobes * RES + 2);
  for (let j = 0; j < table.length; j++) {
    const u = j / RES;
    if (u >= lobes) continue;
    table[j] = u === 0 ? 1 : (Math.sin(Math.PI * u) / (Math.PI * u)) * (Math.sin((Math.PI * u) / lobes) / ((Math.PI * u) / lobes));
  }
  const kernel = u => {
    if (u >= lobes) return 0;
    const at = u * RES;
    const i = at | 0;
    return table[i] * (1 - (at - i)) + table[i + 1] * (at - i);
  };
  for (let i = 0; i < frames; i++) {
    const centre = i * ratio;
    const c0 = Math.floor(centre);
    for (let ch = 0; ch < channels; ch++) {
      let acc = 0;
      let weights = 0;
      for (let k = c0 - support + 1; k <= c0 + support; k++) {
        const w = kernel(cutoff * Math.abs(centre - k));
        if (w === 0) continue;
        const kk = k < 0 ? 0 : k >= total ? total - 1 : k;
        acc += input.getInt16((kk * channels + ch) * 2, true) * w;
        weights += w;
      }
      const v = weights > 0 ? Math.round(acc / weights) : 0;
      output.setInt16((i * channels + ch) * 2, v > 32767 ? 32767 : v < -32768 ? -32768 : v, true);
    }
  }
  return out;
}

/**
 * The WAV at half the length, with the points of its own "korg" record (start, loop, end, slices) scaled along, and the TUNE
 * to write into the entry. Throws OptimizeSkip when the WAV is not 16-bit PCM or has a TUNE already.
 * @returns {{ wav: Uint8Array, tune: number }}
 */
export function optimizeWav(wav) {
  const c = wavChunks(wav);
  if (!c.fmt || c.fmt.size < 16 || !c.data) throw new OptimizeSkip("bits");
  const view = new DataView(wav.buffer, wav.byteOffset, wav.length);
  const format = view.getUint16(c.fmt.at, true);
  const channels = view.getUint16(c.fmt.at + 2, true);
  if (format !== 1 || view.getUint16(c.fmt.at + 14, true) !== 16 || channels < 1 || channels > 2) throw new OptimizeSkip("bits");
  const own = c.korg && c.korg.size >= 8 + ESLI && String.fromCharCode(...wav.subarray(c.korg.at, c.korg.at + 4)) === "esli" ? c.korg.at + 8 : null;
  if (own !== null && view.getInt8(own + ESLI_TUNE) !== 0) throw new OptimizeSkip("tune");
  const old = wav.subarray(c.data.at, c.data.at + c.data.size);
  const pcm = resamplePcm16(old, channels, RATIO);
  const scale = old.length ? pcm.length / old.length : 0;
  const frameBytes = channels * 2;
  const record = own === null ? null : wav.slice(own, own + ESLI);
  if (record) {
    const r = new DataView(record.buffer);
    for (const at of [0x28, 0x2c, 0x30]) r.setUint32(at, Math.min(pcm.length, Math.round((r.getUint32(at, true) * scale) / frameBytes) * frameBytes), true);
    r.setUint32(0x3c, pcm.length, true);
    for (let i = 0; i < SLICE_COUNT; i++) {
      for (let field = 0; field < 3; field++) {
        const at = SLICES_AT + i * SLICE_SIZE + field * 4;
        r.setUint32(at, Math.min(Math.floor(pcm.length / frameBytes), Math.round(r.getUint32(at, true) * scale)), true);
      }
    }
  }
  const korg = record ? 8 + ESLI : 0;
  const body = 4 + 8 + 16 + 8 + pcm.length + (pcm.length & 1) + (record ? 8 + korg : 0);
  const out = new Uint8Array(8 + body);
  const w = new DataView(out.buffer);
  const tag = (at, s) => { for (let i = 0; i < 4; i++) out[at + i] = s.charCodeAt(i); };
  tag(0, "RIFF"); w.setUint32(4, body, true); tag(8, "WAVE");
  tag(12, "fmt "); w.setUint32(16, 16, true); out.set(wav.subarray(c.fmt.at, c.fmt.at + 16), 20);
  tag(36, "data"); w.setUint32(40, pcm.length, true); out.set(pcm, 44);
  if (record) {
    const at = 44 + pcm.length + (pcm.length & 1);
    tag(at, "korg"); w.setUint32(at + 4, korg, true); tag(at + 8, "esli"); w.setUint32(at + 12, ESLI, true); out.set(record, at + 16);
  }
  return { wav: out, tune: -OPTIMIZE_SEMITONES };
}
