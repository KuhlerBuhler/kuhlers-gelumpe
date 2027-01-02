import { test } from "node:test";
import assert from "node:assert/strict";
import { clipMs, clipToFile, DARK, evenly, fileToClip, MAX_PICTURES, pictureAt, thinned } from "../src/anim-clip.mjs";
import { ANIM_PRESETS } from "../src/anim-presets.mjs";
import { animationTenths, decodeAnimation, encodeAnimation, frameToPixels, MAX_BYTES, pixelsToFrame, progressIndex, validateAnimation } from "../src/loading-anim.mjs";

/** Picture `i` of a test: a bar `i + 1` pixels wide. */
const bar = i => Uint8Array.from({ length: 128 * 64 }, (_, p) => (p < 128 * 8 && p % 128 <= i ? 1 : 0));
const clip = (count, how = {}) => ({ when: "load", run: "once", from: 0, seconds: 3, pictures: Array.from({ length: count }, (_, i) => bar(i)), ...how });
/** Which test picture a frame is. */
const which = frame => frameToPixels(frame).slice(0, 128).reduce((a, b) => a + b, 0) - 1;

test("once while loading: every picture gets the same share of the loading, the last one too", () => {
  const { progress, loop } = decodeAnimation(clipToFile(clip(4)).bytes);
  assert.equal(loop.length, 0);
  const at = percent => which(progress[progressIndex(progress.length, 10 * percent)]);
  assert.deepEqual([0, 24, 25, 49, 50, 74, 75, 99, 100].map(at), [0, 0, 1, 1, 2, 2, 3, 3, 3]);
});

test("in a circle while loading: the pictures before the circle fill the loading up to it", () => {
  const { progress, loop, loopFrom } = decodeAnimation(clipToFile(clip(4, { run: "circle", from: 2 })).bytes);
  assert.equal(loopFrom, 50);
  assert.deepEqual(loop.map(which), [2, 3]);
  const at = percent => which(progress[progressIndex(progress.length, 10 * percent)]);
  assert.deepEqual([0, 24, 25, 50, 100].map(at), [0, 0, 1, 1, 1]);
  const whole = decodeAnimation(clipToFile(clip(3, { run: "circle" })).bytes);
  assert.equal(whole.loopFrom, 1);
  assert.deepEqual(whole.loop.map(which), [0, 1, 2]);
});

test("at power-off the file has no loop: a circle is written out over the seconds", () => {
  const once = clipToFile(clip(5, { when: "off", seconds: 2 })).bytes;
  assert.equal(animationTenths(once), 20);
  assert.deepEqual(decodeAnimation(once).progress.map(which), [0, 1, 2, 3, 4]);
  const { progress, loop } = decodeAnimation(clipToFile(clip(3, { when: "off", run: "circle", from: 1, seconds: 1 })).bytes);
  assert.equal(loop.length, 0);
  assert.deepEqual(progress.map(which), [0, 1, 2, 1, 2, 1, 2, 1, 2, 1]);
});

test("a file opens as the clip it was made from", () => {
  for (const how of [{}, { run: "circle" }, { run: "circle", from: 2 }, { when: "off", seconds: 2 }]) {
    const made = clip(5, how);
    const back = fileToClip(clipToFile(made).bytes);
    assert.deepEqual([back.when, back.run, back.from, back.pictures], [made.when, made.run, made.from, made.pictures], JSON.stringify(how));
  }
  const uneven = [0, 0, 0, 0, 1, 2].map(i => pixelsToFrame(bar(i)));
  assert.equal(fileToClip(encodeAnimation({ progress: uneven }).bytes).pictures.length, 6, "pictures that stand unevenly long keep their time");
});

test("the preview shows what the file plays", () => {
  assert.deepEqual([0, 1249, 1250, 4999, 5999].map(ms => pictureAt(clip(4), ms)), [0, 0, 1, 3, 3]);
  const circle = clip(4, { run: "circle", from: 2 });
  assert.deepEqual([0, 1250, 2499, 2500, 2596, 2692].map(ms => pictureAt(circle, ms)), [0, 1, 1, 2, 3, 2]);
  assert.equal((clipMs(circle) - 2500) % (2 * 96), 0, "it begins again after a whole round");
  const off = clip(4, { when: "off", seconds: 1 });
  assert.deepEqual([0, 250, 999, 1000].map(ms => pictureAt(off, ms)), [0, 1, 3, DARK]);
});

test("a clip that is too large has no file, and leaving out every second picture keeps its circle", () => {
  let seed = 1;
  const noise = () => Uint8Array.from({ length: 128 * 64 }, () => (seed = seed * 16807 % 2147483647) & 1);
  const big = { ...clip(0), pictures: Array.from({ length: 80 }, noise) };
  const { bytes, size } = clipToFile(big);
  assert.equal(bytes, null);
  assert.ok(size > 65535, "a size past what the file's offsets reach is still told");
  const thin = thinned(clip(9, { run: "circle", from: 4 }));
  assert.equal(thin.pictures.length, 5);
  assert.equal(thin.from, 2);
});

test("a long GIF is spread over the most pictures a clip takes", () => {
  assert.deepEqual(evenly(3), [0, 1, 2]);
  const list = evenly(500);
  assert.equal(list.length, MAX_PICTURES);
  assert.ok(list[0] === 0 && list.at(-1) > 490);
});

test("the app's animations fit onto the device, at both times and both ways to run", () => {
  for (const preset of ANIM_PRESETS) {
    const pictures = preset.pictures();
    for (const when of ["load", "off"]) for (const run of ["once", "circle"]) {
      const { bytes, size } = clipToFile({ when, run, from: 0, seconds: 3, pictures });
      assert.ok(bytes, `${preset.id} ${when} ${run}: ${size} of ${MAX_BYTES} bytes`);
      assert.equal(validateAnimation(bytes), null);
    }
  }
});
