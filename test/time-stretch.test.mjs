import { test } from "node:test";
import assert from "node:assert/strict";
import { attacks, repitch, stretch } from "../src/time-stretch.mjs";
import { detectBpm, fftInPlace } from "../src/bpm-detect.mjs";
import { peakOf } from "../src/sound-edit.mjs";
import { drumTrack, RATE } from "./loop-audio.mjs";

const N = 65536;
const chord = (freqs, seconds) => Float32Array.from({ length: seconds * RATE }, (_, i) => freqs.reduce((sum, f) => sum + 0.15 * Math.sin((2 * Math.PI * f * i) / RATE), 0));
/** How much of the sound lies within 4 Hz of these notes, in dB below everything else: -20 is one hundredth beside them. */
function beside(x, freqs) {
  const re = new Float32Array(N);
  const im = new Float32Array(N);
  const from = (x.length - N) >> 1;
  for (let i = 0; i < N; i++) re[i] = x[from + i] * (0.5 - 0.5 * Math.cos((2 * Math.PI * i) / N));
  fftInPlace(re, im);
  let all = 0;
  let near = 0;
  for (let k = 1; k < N / 2; k++) {
    const power = re[k] ** 2 + im[k] ** 2;
    all += power;
    if (freqs.some(f => Math.abs(f - (k * RATE) / N) < 4)) near += power;
  }
  return 10 * Math.log10((all - near) / all);
}

test("a drum loop at another tempo: every hit on its new place, as sharp as before and heard once", () => {
  const drums = drumTrack(125, 7.68);
  const peak = peakOf([drums]);
  for (const to of [100, 140, 174]) {
    const [out] = stretch([drums], RATE, 125 / to);
    assert.equal(out.length, Math.round((drums.length * 125) / to));
    const hits = attacks([out], RATE);
    const want = attacks([drums], RATE).map(at => (at * 125) / to);
    assert.equal(hits.length, want.length, `${to} BPM`);
    hits.forEach((at, i) => assert.ok(Math.abs(at - want[i]) < 0.005 * RATE, `${to} BPM, hit ${i}: ${at} for ${want[i]}`));
    assert.ok(Math.abs(peakOf([out]) - peak) < 0.02);
    assert.ok(Math.abs(detectBpm(out, RATE).bpm - to) < 0.3);
  }
});

test("a deep bass and a chord keep their pitch at another tempo", () => {
  for (const [notes, limit] of [[[41.2, 82.4, 123.6, 164.8], -40], [[220, 261.63, 329.63, 440], -20]]) {
    for (const ratio of [125 / 100, 125 / 140, 125 / 174]) {
      const off = beside(stretch([chord(notes, 4)], RATE, ratio)[0], notes);
      assert.ok(off < limit, `${notes[0]} Hz, ${ratio.toFixed(2)}: ${off.toFixed(1)} dB`);
    }
  }
});

test("a full sound whose notes never meet again stays clean at another tempo", () => {
  const notes = Array.from({ length: 12 }, (_, i) => 180 * 1.31 ** i * (1 + (i % 3) * 0.017));
  for (const to of [160, 220]) {
    const off = beside(stretch([chord(notes, 4).map(x => x / 2)], RATE, 190 / to)[0], notes);
    assert.ok(off < -40, `190 to ${to} BPM: ${off.toFixed(1)} dB`);
  }
});

test("a loop stays a loop: its end runs on into its start, in both channels", () => {
  const left = Float32Array.from({ length: 2 * RATE }, (_, i) => 0.5 * Math.sin((2 * Math.PI * 96 * i) / RATE));
  const out = stretch([left, left.map(x => -x)], RATE, 0.8);
  const step = 0.5 * ((2 * Math.PI * 96) / RATE);
  assert.ok(Math.abs(out[0][0] - out[0].at(-1)) < step * 1.5, `${out[0].at(-1)} to ${out[0][0]}`);
  assert.ok(out[1].every((x, i) => x === -out[0][i]));
  // A window of half a wave: a dip where the end meets the start cannot hide beside a full one.
  const half = Math.ceil(RATE / 96 / 2) + 2;
  for (let at = 0; at + half <= out[0].length; at += 60) assert.ok(peakOf(out, at, at + half) > 0.3, `nearly as loud as before at ${at}`);
});

test("with the pitch going along a sound gets shorter and higher by the same factor", () => {
  const [out] = repitch([chord([220], 4)], 0.8);
  assert.equal(out.length, 4 * RATE * 0.8);
  assert.ok(beside(out, [275]) < -40);
});
