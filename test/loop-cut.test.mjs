import { test } from "node:test";
import assert from "node:assert/strict";
import { findDownbeat, loopCandidates, snapZero, renderLoop, toWav16 } from "../src/loop-cut.mjs";
import { detectBpm } from "../src/bpm-detect.mjs";
import { entryFromWav, parseSampleFile } from "../src/sample-file.mjs";
import { RATE, drumTrack, rng } from "./loop-audio.mjs";

for (const lead of [0, 1, 2, 3]) {
  test(`the first beat of the bar is found with ${lead} beats of lead-in`, () => {
    const x = drumTrack(120, 40, lead);
    const { beats } = detectBpm(x, RATE);
    assert.equal(findDownbeat(x, RATE, beats), lead);
  });
}

/** A signal that repeats every `period` samples. */
const periodic = (period, length) => {
  const rand = rng(11);
  const cell = Float32Array.from({ length: period }, () => rand() * 0.5);
  return Float32Array.from({ length }, (_, i) => cell[i % period]);
};

test("a perfectly periodic signal has a best candidate above 0.95, white noise one below 0.5", () => {
  const beat = 24000;
  const beats = Array.from({ length: 40 }, (_, i) => (i * beat) / RATE);
  const loop = loopCandidates(periodic(beat * 4, beat * 40), RATE, beats, 0, 4);
  assert.ok(loop.length > 0 && loop[0].score > 0.95, `score ${loop[0]?.score}`);
  const rand = rng(5);
  const noise = Float32Array.from({ length: beat * 40 }, () => rand());
  const worst = loopCandidates(noise, RATE, beats, 0, 4);
  assert.ok(worst[0].score < 0.5, `noise score ${worst[0].score}`);
  assert.ok(worst.length <= 5 && worst.every((c, i) => i === 0 || c.score <= worst[i - 1].score));
});

test("candidates start on the first beat of a bar and span 4 or 8 bars", () => {
  const beats = Array.from({ length: 70 }, (_, i) => i * 0.5);
  const x = new Float32Array(35 * RATE);
  for (const [bars, beatsLong] of [[4, 16], [8, 32]]) {
    for (const c of loopCandidates(x, RATE, beats, 2, bars)) {
      assert.equal((c.end - c.start) / RATE, beatsLong * 0.5);
      assert.equal(Math.round((c.start / RATE / 0.5 - 2) % 4), 0);
    }
  }
});

test("snapZero lands on a sign change at most 2 ms away", () => {
  const x = Float32Array.from({ length: 4800 }, (_, i) => Math.sin((2 * Math.PI * 440 * i) / RATE));
  for (const pos of [1000, 1500, 2345]) {
    const p = snapZero(x, pos, RATE);
    assert.ok(Math.abs(p - pos) <= 96);
    assert.ok(x[p - 1] * x[p] <= 0);
  }
  assert.equal(snapZero(new Float32Array(10).fill(1), 5, RATE), 5);
});

test("renderLoop keeps the length, peaks at -1 dBFS and has a smaller jump at the seam with the fade", () => {
  const x = Float32Array.from({ length: RATE * 3 }, (_, i) => 0.3 * Math.sin((2 * Math.PI * 330 * i) / RATE) + 0.1 * Math.sin((2 * Math.PI * 97 * i) / RATE));
  const start = 48000;
  const end = start + 40123;
  const plain = renderLoop(x, RATE, start, end, { fadeMs: 0, normalize: false });
  const faded = renderLoop(x, RATE, start, end, { fadeMs: 10, normalize: false });
  const jump = l => Math.abs(l[0] - l[l.length - 1]);
  assert.equal(faded.length, end - start);
  assert.ok(jump(faded) < jump(plain));
  const loud = renderLoop(x, RATE, start, end);
  assert.ok(Math.max(...loud.map(Math.abs)) <= 0.8913);
  assert.ok(Math.max(...loud.map(Math.abs)) > 0.89);
  assert.ok(Math.max(...renderLoop(x, RATE, start, end, { normalize: false }).map(Math.abs)) < 0.5);
});

test("toWav16 writes a WAV that the sample file reader takes", () => {
  const x = Float32Array.from({ length: 4800 }, (_, i) => 0.5 * Math.sin(i / 10));
  const wav = toWav16(x);
  assert.equal(String.fromCharCode(...wav.subarray(0, 4)), "RIFF");
  assert.equal(String.fromCharCode(...wav.subarray(8, 12)), "WAVE");
  assert.equal(wav.length, 44 + 9600);
  const entry = entryFromWav(wav, 500, "Loop");
  const file = new Uint8Array(4096 + entry.length);
  file.set(new TextEncoder().encode("e2s sample all"), 0);
  file[14] = 0x1a;
  file[16 + 4 * 500] = 4096 & 255; file[16 + 4 * 500 + 1] = 4096 >> 8;
  file.set(entry, 4096);
  const s = parseSampleFile(file).samples[0];
  assert.deepEqual([s.rate, s.bits, s.channels, s.frames], [48000, 16, 1, 4800]);
});

test("the analysis of 4 minutes (tempo, first beat, candidates) takes under 10 s", () => {
  const x = drumTrack(128, 240);
  const t0 = performance.now();
  const { beats } = detectBpm(x, RATE);
  const down = findDownbeat(x, RATE, beats);
  const list = loopCandidates(x, RATE, beats, down, 4);
  const ms = performance.now() - t0;
  console.log(`loop analysis of 4 min: ${Math.round(ms)} ms, ${list.length} candidates`);
  assert.ok(ms < 10000);
  assert.ok(list.length > 0);
});
