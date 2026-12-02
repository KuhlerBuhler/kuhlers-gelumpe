import { test } from "node:test";
import assert from "node:assert/strict";
import { detectKey, NOTES } from "../src/key-detect.mjs";
import { RATE } from "./loop-audio.mjs";

/** Sine chords of a cadence (I IV V I, minor: i iv V i), 2 s each, a little decay on every chord. */
function cadence(root, mode, seconds = 8) {
  const third = mode === "major" ? 4 : 3;
  const chords = [[0, third, 7], [5, 5 + third, 12], [7, 11, 14], [0, third, 7]].map(c => c.map(s => 48 + root + s));
  const x = new Float32Array(Math.round(seconds * RATE));
  const each = Math.round((seconds / 4) * RATE);
  chords.forEach((chord, c) => {
    for (let i = 0; i < each; i++) {
      const env = Math.exp(-i / (each * 2));
      for (const midi of chord) x[c * each + i] += 0.2 * env * Math.sin((2 * Math.PI * 440 * 2 ** ((midi - 69) / 12) * i) / RATE);
    }
  });
  return x;
}

test("the key of a cadence is found for all 24 keys: at least 22 right, the rest the relative key", () => {
  let right = 0;
  const wrong = [];
  for (const mode of ["major", "minor"]) {
    for (let root = 0; root < 12; root++) {
      const r = detectKey(cadence(root, mode), RATE);
      if (r.key === NOTES[root] && r.mode === mode) right++;
      else wrong.push({ want: `${NOTES[root]} ${mode}`, got: `${r.key} ${r.mode}` });
    }
  }
  console.log(`key detection: ${right}/24`, wrong);
  assert.ok(right >= 22, `only ${right}/24`);
  for (const w of wrong) {
    const [note, mode] = w.want.split(" ");
    const rel = mode === "major" ? (NOTES.indexOf(note) + 9) % 12 : (NOTES.indexOf(note) + 3) % 12;
    assert.equal(w.got, `${NOTES[rel]} ${mode === "major" ? "minor" : "major"}`, w.want);
  }
});

test("silence has no key", () => {
  assert.equal(detectKey(new Float32Array(RATE * 5), RATE), null);
});

test("4 minutes are analysed in under 10 s", () => {
  const x = new Float32Array(RATE * 240);
  const one = cadence(9, "minor", 8);
  for (let i = 0; i < x.length; i++) x[i] = one[i % one.length];
  const t0 = performance.now();
  const r = detectKey(x, RATE);
  const ms = performance.now() - t0;
  console.log(`key analysis of 4 min: ${Math.round(ms)} ms (${r.key} ${r.mode})`);
  assert.ok(ms < 10000);
  assert.deepEqual([r.key, r.mode], ["A", "minor"]);
});
