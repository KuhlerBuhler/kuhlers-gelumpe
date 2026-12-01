import { test } from "node:test";
import assert from "node:assert/strict";
import { optimizeWav, resamplePcm16, OptimizeSkip } from "../src/sample-optimize.mjs";
import { entryFromWav, wavChunks, ESLI, ESLI_TUNE } from "../src/sample-file.mjs";
import { toWav16 } from "../src/loop-cut.mjs";
import { fftInPlace } from "../src/bpm-detect.mjs";

const RATE = 48000;
const tone = (hz, seconds = 1, amp = 0.4) => Float32Array.from({ length: RATE * seconds }, (_, i) => amp * Math.sin((2 * Math.PI * hz * i) / RATE));
const pcmOf = wav => { const c = wavChunks(wav); return new Int16Array(wav.slice(c.data.at, c.data.at + c.data.size).buffer); };

/** dB of the strongest bin and of the strongest bin more than 4 bins away from it, relative to it. */
function peakAndAlias(samples) {
  const n = 8192;
  const re = Float64Array.from({ length: n }, (_, i) => (samples[i + 2000] / 32768) * (0.5 - 0.5 * Math.cos((2 * Math.PI * i) / (n - 1))));
  const im = new Float64Array(n);
  fftInPlace(re, im);
  const mag = Array.from({ length: n / 2 }, (_, k) => Math.hypot(re[k], im[k]));
  const top = mag.indexOf(Math.max(...mag));
  const other = Math.max(...mag.map((m, k) => (Math.abs(k - top) > 4 ? m : 0)));
  return { hz: (top * RATE) / n, alias: 20 * Math.log10(other / mag[top]) };
}

test("a 1 kHz sine comes out at 2 kHz at half the length, with no alias above -40 dB", () => {
  const { wav, tune } = optimizeWav(toWav16(tone(1000), RATE));
  assert.equal(tune, -12);
  const out = pcmOf(wav);
  assert.equal(out.length, RATE / 2);
  const r = peakAndAlias(out);
  assert.ok(Math.abs(r.hz - 2000) < 12, `peak at ${r.hz}`);
  assert.ok(r.alias < -40, `alias at ${r.alias} dB`);
});

test("content above the new Nyquist is filtered out, not folded back", () => {
  const mix = tone(1000, 1, 0.2).map((v, i) => v + 0.2 * Math.sin((2 * Math.PI * 18000 * i) / RATE));
  const r = peakAndAlias(pcmOf(optimizeWav(toWav16(mix, RATE)).wav));
  assert.ok(Math.abs(r.hz - 2000) < 12);
  assert.ok(r.alias < -40, `alias at ${r.alias} dB`);
});

test("stereo is resampled per channel", () => {
  const out = resamplePcm16(new Uint8Array(new Int16Array([1000, -1000, 1000, -1000, 1000, -1000, 1000, -1000]).buffer), 2, 2);
  assert.deepEqual([...new Int16Array(out.buffer)], [1000, -1000, 1000, -1000]);
});

const tuneOf = entry => entry[wavChunks(entry).korg.at + 8 + ESLI_TUNE];

test("entryFromWav writes TUNE only when asked: -12 is 0xF4, no option leaves the byte 0 and the rest as it was", () => {
  const wav = toWav16(tone(440, 0.5), RATE);
  const plain = entryFromWav(wav, 510, "Plain");
  const tuned = entryFromWav(wav, 510, "Plain", { tune: -12 });
  assert.equal(ESLI_TUNE, 0x4d);
  assert.equal(tuneOf(plain), 0);
  assert.equal(tuneOf(tuned), 0xf4);
  const differ = Array.from(plain, (b, i) => (b === tuned[i] ? -1 : i)).filter(i => i >= 0);
  assert.deepEqual(differ, [wavChunks(tuned).korg.at + 8 + ESLI_TUNE]);
});

test("the optimized WAV goes through entryFromWav with its length halved and TUNE -12", () => {
  const wav = toWav16(tone(440, 1), RATE);
  const { wav: small, tune } = optimizeWav(wav);
  const entry = entryFromWav(small, 501, "Small", { tune });
  assert.equal(wavChunks(entry).data.size, RATE);
  assert.equal(wavChunks(wav).data.size, 2 * RATE);
  assert.equal(tuneOf(entry), 0xf4);
});

test("a WAV with its own record gets start, loop, end, data size and slices scaled; a TUNE other than 0 is refused", () => {
  const base = entryFromWav(toWav16(tone(330, 1), RATE), 520, "Own");
  const at = wavChunks(base).korg.at + 8;
  const u32 = (b, i) => new DataView(b.buffer, b.byteOffset).getUint32(i, true);
  const big = base.slice();
  const dv = new DataView(big.buffer);
  dv.setUint32(at + 0x28, 20000, true);
  dv.setUint32(at + 0x50, 4800, true);
  dv.setUint32(at + 0x54, 2400, true);
  const { wav } = optimizeWav(big);
  const rec = wavChunks(wav).korg.at + 8;
  assert.equal(wavChunks(wav).data.size, RATE);
  assert.equal(u32(wav, rec + 0x3c), RATE);
  assert.equal(u32(wav, rec + 0x28), 10000);
  assert.equal(u32(wav, rec + 0x50), 2400);
  assert.equal(u32(wav, rec + 0x54), 1200);
  assert.ok(u32(wav, rec + 0x30) <= RATE);
  assert.equal(wavChunks(wav).korg.size, 8 + ESLI);
  assert.throws(() => optimizeWav(entryFromWav(toWav16(tone(330, 1), RATE), 520, "Own", { tune: -12 })), e => e instanceof OptimizeSkip && e.reason === "tune");
});

test("24-bit audio is refused", () => {
  const wav = toWav16(tone(440, 0.1), RATE);
  new DataView(wav.buffer).setUint16(34, 24, true);
  assert.throws(() => optimizeWav(wav), e => e instanceof OptimizeSkip && e.reason === "bits");
});

test("optimizing 60 s of stereo takes under 10 s", () => {
  const frames = RATE * 60;
  const pcm = new Int16Array(frames * 2);
  for (let i = 0; i < pcm.length; i++) pcm[i] = Math.round(8000 * Math.sin(i / 7));
  const t0 = performance.now();
  const out = resamplePcm16(new Uint8Array(pcm.buffer), 2, 2);
  const ms = performance.now() - t0;
  console.log(`optimize 60 s stereo: ${Math.round(ms)} ms`);
  assert.equal(out.length, pcm.length * 2 / 2);
  assert.ok(ms < 10000);
});
