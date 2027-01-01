import { test } from "node:test";
import assert from "node:assert/strict";
import { equalize, loudness, responseAt } from "../src/sound-eq.mjs";

const RATE = 48000;
const sine = (hz, level = 0.1) => Float32Array.from({ length: RATE }, (_, i) => level * Math.sin((2 * Math.PI * hz * i) / RATE));
/** The level of the second half, where the filter has settled, against `level`, in dB. */
const change = (data, level = 0.1) => { let top = 0; for (const x of data.subarray(RATE / 2)) top = Math.max(top, Math.abs(x)); return 20 * Math.log10(top / level); };
const near = (a, b, within, what) => assert.ok(Math.abs(a - b) < within, `${what}: ${a}, expected ${b}`);
const bell = { type: "peaking", freq: 1000, gain: 6, q: 1 };

test("the sound gets what the curve shows, at each kind of band", () => {
  for (const band of [bell, { ...bell, gain: -9 }, { type: "highpass", freq: 400, q: Math.SQRT1_2 }, { type: "lowpass", freq: 3000, q: Math.SQRT1_2 }]) {
    for (const hz of [200, 1000, 5000]) near(change(equalize([sine(hz)], RATE, [band])[0]), responseAt([band], RATE, hz), 0.1, `${band.type} at ${hz} Hz`);
  }
  near(responseAt([bell], RATE, 1000), 6, 1e-9, "the top of a bell is its gain");
  near(responseAt([{ type: "highpass", freq: 400, q: Math.SQRT1_2 }], RATE, 400), -3.01, 0.01, "a cut is 3 dB down at its frequency");
});

test("bands at rest leave the sound alone, a loud result is turned down instead of cut off", () => {
  const sound = sine(1000, 0.9);
  assert.deepEqual(equalize([sound], RATE, [{ type: "highpass", freq: 20, q: 1 }, { ...bell, gain: 0 }, { type: "lowpass", freq: 20000, q: 1 }])[0], sound);
  const [loud] = equalize([sound], RATE, [{ ...bell, gain: 12 }]);
  near(Math.max(...loud), 1, 1e-3, "peak");
  // Cut off at full scale the sine would stay at the top for a good part of its time.
  assert.ok(loud.filter(x => Math.abs(x) > 0.999).length < RATE * 0.05);
});

test("the loudness is the one of ITU-R BS.1770", () => {
  near(loudness([sine(997, 1)], RATE), -3.01, 0.05, "a full-scale sine on one channel");
  near(loudness([sine(997, 1), sine(997, 1)], RATE), 0, 0.05, "on both");
  near(loudness([sine(997, 1)].map(x => x.subarray(0, 4800)), RATE), -3.01, 0.3, "a sound shorter than a block");
  const half = sine(997, 1).fill(0, RATE / 2);
  // Five blocks of 0.4 s hold some of the sound: two all of it, the others 3/4, 1/2 and 1/4. The silent ones would make it -6.
  near(loudness([half], RATE), -3.01 + 10 * Math.log10(3.5 / 5), 0.1, "the silence behind a sound does not count");
  assert.equal(loudness([new Float32Array(RATE)], RATE), null);
});
