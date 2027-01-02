import { test } from "node:test";
import assert from "node:assert/strict";
import { sampleEdits, itemFromWav } from "../src/sample-edits.mjs";
import { parseSampleFile, applyPlan, playedPart } from "../src/sample-file.mjs";
import { wav, file } from "./support/sample-file.mjs";

const open = slots => { const bytes = file(slots); return { bytes, edits: sampleEdits(bytes, parseSampleFile(bytes)) }; };
const slots = edits => edits.items.map(i => [i.slot, i.name]).sort((a, b) => a[0] - b[0]);
const written = ({ bytes, edits }) => { const out = applyPlan(bytes, edits.plan()); return sampleEdits(out, parseSampleFile(out)); };

test("moving takes a free slot, swaps two user slots and says why it cannot", () => {
  const { bytes, edits } = open({ 11: "Alt", 500: "Kick", 501: "Snare" });
  const id = slot => edits.at(slot).id;
  assert.equal(edits.move(id(500), 501), "swapped");
  assert.equal(edits.move(id(11), 500), "taken", "nothing can go down to slot 12");
  assert.equal(edits.move(id(500), 11), "range");
  assert.equal(edits.move(id(11), 600), "moved");
  assert.equal(edits.move(id(600), 600), "same");
  assert.deepEqual(slots(written({ bytes, edits })), [[500, "Snare"], [501, "Kick"], [600, "Alt"]]);
  assert.deepEqual(edits.counts(), { added: 0, moved: 3, edited: 0, removed: 0 });
});

test("samples from below 501 go on the first free slots in one step", () => {
  const { edits } = open({ 10: "A", 11: "B", 500: "Kick", 502: "Hat" });
  assert.equal(edits.moveToFree([edits.at(10).id, edits.at(11).id]), 2);
  assert.deepEqual(slots(edits), [[500, "Kick"], [501, "A"], [502, "Hat"], [503, "B"]]);
  edits.undo();
  assert.equal(edits.dirty(), false);
});

test("the values of a sample land in its record; loop off starts again at the front", () => {
  const { bytes, edits } = open({ 500: "Kick", 501: "Snare" });
  edits.edit([edits.at(500).id], { name: "Tom", category: 12, tune: -12, level: true, oneShot: false });
  const now = written({ bytes, edits });
  const { name, category, tune, level, oneShot, entry } = now.at(500);
  assert.deepEqual({ name, category, tune, level, oneShot }, { name: "Tom", category: 12, tune: -12, level: true, oneShot: false });
  const record = new DataView(entry.record.bytes.buffer);
  assert.equal(record.getUint32(44, true), 0);
  assert.ok(record.getUint32(48, true) > 0);
  assert.deepEqual(now.at(501).entry.record.bytes, edits.at(501).entry.record.bytes, "the other sample is untouched");
});

test("undo and redo walk the steps, and a value set back leaves nothing to write", () => {
  const { edits } = open({ 500: "Kick", 501: "Snare" });
  const { id } = edits.at(500);
  edits.edit([id], { tune: 3 });
  edits.remove([edits.at(501).id]);
  edits.undo();
  assert.deepEqual(slots(edits), [[500, "Kick"], [501, "Snare"]]);
  edits.redo();
  assert.equal(edits.at(501), undefined);
  edits.undo();
  edits.edit([id], { tune: 0 });
  assert.equal(edits.dirty(), false);
  edits.edit([id], { tune: 1 });
  edits.reset();
  assert.equal(edits.dirty(), false);
  edits.undo();
  assert.equal(edits.at(500).tune, 1, "discarding can be undone too");
});

test("an optimized WAV goes back to its full length for a blue, the values set since stay", () => {
  const { edits } = open({ 500: "Kick" });
  edits.put([itemFromWav(wav({ frames: 100 }), 501, "Dose", { optimize: true })]);
  assert.deepEqual([edits.at(501).frames, edits.at(501).tune], [50, -12]);
  edits.edit([edits.at(501).id], { tune: -10, category: 9 });
  edits.setOptimizing(false);
  assert.deepEqual([edits.at(501).frames, edits.at(501).tune, edits.at(501).category], [100, 2, 9]);
  edits.setOptimizing(true);
  assert.deepEqual([edits.at(501).frames, edits.at(501).tune], [50, -10]);
});

test("the loop start lands in the record, at most on the end; a one-shot has none", () => {
  const { bytes, edits } = open({ 500: "Kick" });
  const { id, frames } = edits.at(500);
  const part = list => playedPart(list.at(500).entry.record.bytes, { frames, channels: 1 });
  assert.deepEqual(part(edits), { from: 0, to: frames, loop: null });
  edits.edit([id], { oneShot: false, loop: 40 });
  const now = written({ bytes, edits });
  assert.equal(now.at(500).loop, 40);
  assert.deepEqual(part(now), { from: 0, to: frames, loop: 20 });
  edits.edit([id], { loop: 9999 });
  assert.equal(written({ bytes, edits }).at(500).loop, (frames - 1) * 2);
  edits.edit([id], { oneShot: true, loop: 40 });
  assert.equal(part(written({ bytes, edits })).loop, null);
});

test("a sample plays from START to END, its loop counts from START", () => {
  const head = new Uint8Array(80);
  const view = new DataView(head.buffer);
  const points = (start, loop, end) => [start, loop, end].forEach((n, i) => view.setUint32(40 + 4 * i, n * 4, true));
  points(100, 50, 299);
  assert.deepEqual(playedPart(head, { frames: 1000, channels: 2 }), { from: 100, to: 400, loop: 50 });
  points(1200, 50, 299);
  assert.deepEqual(playedPart(head, { frames: 1000, channels: 2 }), { from: 0, to: 1000, loop: 50 }, "points beyond the audio");
});

test("samples ordered by category follow each other from 501 on; what the patterns play moves along", () => {
  const { bytes, edits } = open({ 11: "Alt", 500: "Hat", 501: "Kick", 503: "Snare", 505: "Kick 2" });
  for (const [slot, category] of [[500, 6], [501, 2], [503, 4], [505, 2]]) edits.edit([edits.at(slot).id], { category });
  const byCategory = (a, b) => a.category - b.category || a.slot - b.slot;
  const order = () => edits.order(edits.inOrder(byCategory, new Set([502])));
  order();
  assert.deepEqual(slots(written({ bytes, edits })), [[11, "Alt"], [500, "Kick"], [501, "Kick 2"], [503, "Snare"], [504, "Hat"]], "slot 503 stays free: a pattern waits for its sample there");
  assert.deepEqual([...edits.patternMoves([500, 501, 502, 503, 505])], [[500, 504], [501, 500], [505, 501]]);
  assert.equal(edits.inOrder(byCategory, new Set([502])).size, 0, "in order already");

  edits.edit([edits.at(504).id], { category: 3 });
  order();
  assert.deepEqual([...edits.patternMoves([500, 503])], [[500, 503], [503, 504]], "ordered again the patterns still mean the same samples");
  edits.remove([edits.at(500).id]);
  assert.deepEqual([...edits.patternMoves([501, 998])], [[501, 997]], "the sample is gone: the pattern gets a free slot, not the sample that lies there now");
  edits.put([itemFromWav(wav({ frames: 30 }), 501, "Tom")]);
  assert.deepEqual([...edits.patternMoves([505])], [[505, 501]], "what takes the place of a sample is played instead of it");
  while (edits.canUndo) edits.undo();
  assert.equal(edits.patternMoves([500, 501, 503, 505]).size, 0);
});

test("a sample put by hand on a slot that order() made free is not taken for the one the patterns know from there", () => {
  const { edits } = open({ 500: "Hat", 501: "Kick", 502: "Snare" });
  edits.order(new Map([[edits.at(500).id, 600]]));
  edits.move(edits.at(501).id, 500);
  assert.equal(edits.heard(500).name, "Hat");
  assert.equal(edits.playedSlot(edits.at(500)), null);
  edits.remove([edits.at(600).id]);
  assert.deepEqual([...edits.patternMoves([500])], [], "once that one is gone the slot is what lies on it");
});
