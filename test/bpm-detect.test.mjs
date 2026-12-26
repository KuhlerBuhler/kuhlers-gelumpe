import { test } from "node:test";
import assert from "node:assert/strict";
import { detectBpm, fftInPlace, runChunked, detectBpmSteps } from "../src/bpm-detect.mjs";
import { RATE, clickTrack, rng } from "./loop-audio.mjs";

for (const bpm of [120, 87, 174, 60, 200]) {
  test(`a click track of ${bpm} BPM is found within 0.5`, () => {
    const r = detectBpm(clickTrack(bpm, 30), RATE);
    assert.ok(Math.abs(r.bpm - bpm) <= 0.5, `${bpm}: got ${r.bpm}`);
    assert.ok(r.beats.length >= 30 * bpm / 60 - 2);
  });
}

test("the beat grid sits on the clicks to a few milliseconds, also with an offset", () => {
  const r = detectBpm(clickTrack(100, 30, 0.23), RATE);
  const d = r.beats[3] - (0.23 + 3 * 0.6);
  assert.ok(Math.abs(d) < 0.006, `grid is ${d * 1000} ms off`);
});

test("a known tempo is kept, and the grid still finds the first beat", () => {
  const played = clickTrack(160, 30, 0.1);
  assert.ok(Math.abs(detectBpm(played, RATE).bpm - 120) > 1);
  const r = detectBpm(played, RATE, { known: 120 });
  assert.equal(r.bpm, 120);
  assert.ok(Math.abs(r.beats[3] - r.beats[0] - 1.5) < 1e-9);
  // Every third beat of 120 meets a click of 160.
  const step = 60 / 160;
  const off = Math.min(...r.beats.slice(0, 3).map(at => Math.abs((at - 0.1) / step - Math.round((at - 0.1) / step)) * step));
  assert.ok(off < 0.006, `grid is ${off * 1000} ms off`);
});

test("noise without a pulse has a low confidence", () => {
  const rand = rng(3);
  const x = Float32Array.from({ length: RATE * 20 }, () => rand() * 0.3);
  assert.ok(detectBpm(x, RATE).confidence < 0.6);
});

test("silence and a very short signal give no tempo", () => {
  assert.equal(detectBpm(new Float32Array(RATE * 10), RATE).bpm, null);
  assert.equal(detectBpm(new Float32Array(1000), RATE).bpm, null);
});

test("the FFT puts a sine into its bin", () => {
  const n = 1024;
  const re = Float64Array.from({ length: n }, (_, i) => Math.sin((2 * Math.PI * 16 * i) / n));
  const im = new Float64Array(n);
  fftInPlace(re, im);
  const mag = re.map((v, i) => Math.hypot(v, im[i]));
  assert.equal(mag.indexOf(Math.max(...mag.subarray(0, n / 2))), 16);
});

test("the sliced run gives the same result and reports progress", async () => {
  const x = clickTrack(120, 20);
  const seen = [];
  const sliced = await runChunked(detectBpmSteps(x, RATE), { onProgress: p => seen.push(p), budgetMs: 0 });
  assert.equal(sliced.bpm, detectBpm(x, RATE).bpm);
  assert.ok(seen.length > 3 && seen.every((p, i) => i === 0 || p >= seen[i - 1]));
});

test("4 minutes of audio are analysed in under 10 s", () => {
  const x = clickTrack(128, 240);
  const t0 = performance.now();
  const r = detectBpm(x, RATE);
  const ms = performance.now() - t0;
  console.log(`bpm analysis of 4 min: ${Math.round(ms)} ms (bpm ${r.bpm})`);
  assert.ok(ms < 10000);
  assert.ok(Math.abs(r.bpm - 128) <= 0.5);
});
