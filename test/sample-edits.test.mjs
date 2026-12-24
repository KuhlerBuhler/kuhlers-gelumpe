import { test } from "node:test";
import assert from "node:assert/strict";
import { sampleEdits, itemFromWav } from "../src/sample-edits.mjs";
import { parseSampleFile, applyPlan } from "../src/sample-file.mjs";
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
