import { test } from "node:test";
import assert from "node:assert/strict";
import { giveSlots, joinSampleFile, lastAdded, movePlayedSlots, planReplace, soundFacts, splitSampleFile, usedSlots, withTimes } from "../src/sample-catalog.mjs";
import { applyPlan, editEntry, emptySampleFile, entryFromWav, parseSampleFile, planChange, to16Bit, wavChunks } from "../src/sample-file.mjs";
import { Pattern, PatternFile } from "../src/pattern.mjs";
import { PATTERN_FILE } from "../src/map/address.mjs";
import { NO_SAMPLE, PARTS } from "../src/pattern-set.mjs";
import { crc32 } from "../src/protocol.mjs";
import { makePattern, makePatternFile } from "./helpers.mjs";
import { wav } from "./support/sample-file.mjs";

const fileOf = entries => { const empty = emptySampleFile(); return applyPlan(empty, planChange(empty, parseSampleFile(empty), { add: entries.map(([slot, bytes]) => ({ slot, bytes })), anySlot: true })); };
const join = ({ frame, pieces, audio }, part) => joinSampleFile(frame, pieces, id => audio.get(id).raw, part);
const one = (slot, name, frames, fields = {}) => [slot, editEntry(entryFromWav(wav({ frames }), slot, name), fields)];
const names = bytes => parseSampleFile(bytes).samples.map(s => [s.slot, s.name]);
/** A pattern whose parts play these zero-based slots, the rest no sample. */
function pattern(...samples) {
  const p = new Pattern(makePattern());
  for (let part = 0; part < PARTS; part++) {
    const slot = samples[part] ?? NO_SAMPLE;
    p.bytes.set([slot & 255, slot >> 8], Pattern.offset("part.sample", [part]));
  }
  return p;
}

test("a sample file without its audio and with it again is the same file, byte for byte", () => {
  const kick = entryFromWav(wav({ frames: 61 }), 500, "Kick");
  const file = fileOf([
    [11, entryFromWav(wav({ frames: 20 }), 11, "Factory")],
    [500, editEntry(kick, { category: 2, tune: -5, level: true, oneShot: false })],
    [517, entryFromWav(wav({ frames: 81, channels: 2, rate: 44100 }), 517, "Loop")],
    // the audio of slot 501 again, with another name and tune
    [640, editEntry(kick, { slot: 640, name: "Kick low", tune: 7 })],
    [998, wav({ frames: 33, bits: 24, list: true })],
  ]);
  const parts = splitSampleFile(file);
  assert.deepEqual(join(parts), file);
  assert.deepEqual([parts.audio.size, parts.pieces.length], [4, 5], "the same audio is kept once");
  assert.deepEqual(parts.samples.map(s => [s.slot, s.name, s.category, s.tune]).slice(1, 4), [[500, "Kick", 2, -5], [517, "Loop", 2, 0], [640, "Kick low", 2, 7]]);
  for (const { offset, length } of [...parts.samples, { offset: 4000, length: 5000 }]) assert.deepEqual(join(parts, { offset, length }), file.slice(offset, offset + length));
});

test("a broken entry and two slots on one entry come out as they went in", () => {
  const whole = fileOf([one(500, "Good", 100), one(501, "Cut", 40)]);
  const cut = whole.slice(0, whole.length - 30);
  assert.deepEqual(join(splitSampleFile(cut)), cut);
  assert.deepEqual(splitSampleFile(cut).samples.map(s => s.audio === null), [false, true]);
  const twice = fileOf([one(500, "Good", 100)]);
  twice.copyWithin(16 + 4 * 700, 16 + 4 * 500, 20 + 4 * 500);
  assert.deepEqual(join(splitSampleFile(twice)), twice);
});

test("a 24-bit WAV and its 16-bit copy on a card are the same audio, another rate is not", () => {
  const deep = wav({ frames: 90, bits: 24 });
  assert.equal(soundFacts(deep).key, soundFacts(entryFromWav(deep, 500, "Deep")).key);
  assert.notEqual(soundFacts(wav({ rate: 44100 })).key, soundFacts(wav({ rate: 48000 })).key);
  const { data } = wavChunks(deep);
  assert.equal(soundFacts(deep).frames, to16Bit(deep.subarray(data.at, data.at + data.size)).length / 2);
});

test("the used slots of the patterns: user samples only, each pattern once", () => {
  assert.deepEqual([...usedSlots([pattern(500, 500, 17), pattern(), pattern(998, 500, 999)])], [[500, [1, 3]], [998, [3]]]);
  assert.deepEqual([...usedSlots([pattern(408, 409, 500), pattern(907, 908)], { blue: true })], [[500, [1]], [591, [1]], [998, [2]]], "the blue counts them behind its 409 oscillators");
});

test("a sound keeps its slot while that is free, the others follow on the free ones; more than 499 do not fit", () => {
  const { placed } = giveSlots([{ slot: 500 }, { slot: 600 }, {}, { slot: 11 }, { slot: 600 }], new Set([500, 502]));
  assert.deepEqual(placed.map(p => p.slot), [501, 600, 503, 504, 505]);
  const { placed: all, left } = giveSlots(Array.from({ length: 500 }, () => ({})), new Set([700]));
  assert.deepEqual([all.length, all.at(-1).slot, left.length], [498, 998, 2]);
});

test("a catalog takes the place of a sample file; what is the same is not written, factory samples it lacks stay", async () => {
  const there = fileOf([one(11, "Factory", 20), one(12, "Tom", 21), one(500, "Kick", 60), one(501, "Old", 70), one(502, "Hat", 80, { tune: 3 })]);
  const catalog = fileOf([one(12, "Tom 2", 22), one(500, "Kick", 60), one(502, "Hat", 80, { tune: 4 }), one(700, "New", 90)]);
  const plan = await planReplace(there, parseSampleFile(there), catalog, async ({ offset, length }) => crc32(there.subarray(offset, offset + length)));
  assert.deepEqual(plan.appends.length, 3);
  const now = applyPlan(there, plan);
  assert.deepEqual(names(now), [[11, "Factory"], [12, "Tom 2"], [500, "Kick"], [502, "Hat"], [700, "New"]]);
  const entries = bytes => new Map(parseSampleFile(bytes).samples.map(s => [s.slot, bytes.slice(s.offset, s.offset + s.length)]));
  for (const [slot, entry] of entries(catalog)) assert.deepEqual(entries(now).get(slot), entry);
});

test("every user sample of a written catalog has the import number of its slot, and one that is there already is not sent again", async () => {
  const number = (file, slot, value) => {
    const { offset, record } = parseSampleFile(file).samples.find(s => s.slot === slot);
    if (value !== undefined) file.set([value & 255, value >> 8], offset + record.at + 20);
    return record.bytes[20] | (record.bytes[21] << 8);
  };
  const catalog = fileOf([one(11, "Factory", 20), one(500, "Kick", 60), one(600, "Hat", 80)]);
  number(catalog, 11, 370);
  number(catalog, 600, 550);
  const write = there => planReplace(there, parseSampleFile(there), catalog, async ({ offset, length }) => crc32(there.subarray(offset, offset + length)));
  const fresh = applyPlan(emptySampleFile(), await write(emptySampleFile()));
  assert.deepEqual([11, 500, 600].map(slot => number(fresh, slot)), [370, 550, 650]);
  for (const there of [fresh, catalog]) {
    const plan = await write(there);
    assert.equal(plan.appends.length, 0);
    assert.equal(number(applyPlan(there, plan), 600), 650);
  }
});

test("patterns play their samples on other slots, two of them swapped; the blue keeps its own numbers", () => {
  for (const blue of [false, true]) {
    const bytes = makePatternFile();
    if (blue) bytes.set(Buffer.from(PATTERN_FILE.blueDevice), 0x10);
    const file = PatternFile.parse(bytes, { blue: true });
    const number = slot => (blue ? slot - 91 : slot);
    file.replace(1, pattern(number(500), number(501), 17, number(502), number(503)));
    file.replace(2, pattern());
    const before = file.toBytes();
    movePlayedSlots(file, new Map([[500, 501], [501, 500], [503, 998]]));
    const now = PatternFile.parse(file.toBytes(), { blue: true });
    assert.deepEqual([0, 1, 2, 3, 4, 5].map(part => now.pattern(1).raw("part.sample", [part])), [number(501), number(500), 17, number(502), number(998), NO_SAMPLE]);
    assert.equal(now.toBytes().filter((b, i) => b !== before[i]).length <= 6, true, "nothing else changes");
  }
});

test("a catalog knows what came in last; moved and changed samples are not new", () => {
  const at = (slot, audio, added) => ({ slot, audio, ...(added === undefined ? {} : { added }) });
  const first = withTimes([at(500, "a"), at(501, "b")], null, 1000);
  assert.equal(lastAdded(first).size, 0, "what a catalog begins with is not new");
  const hour = 60 * 60 * 1000;
  const second = withTimes([at(500, "b"), at(501, "a"), at(502, "c")], first, hour * 2);
  assert.deepEqual([...lastAdded(second)], [502]);
  const third = withTimes([at(500, "b"), at(501, "a2"), at(502, "c"), at(503, "d")], second, hour * 2 + 5000);
  assert.deepEqual([...lastAdded(third)], [502, 503], "two imports in a row count as one");
  assert.deepEqual([...lastAdded(withTimes([...third, at(504, "e")], third, hour * 9))], [504]);
  assert.deepEqual([...lastAdded(withTimes([at(500, "a"), at(501, "x")], [at(500, "a")], 7))], [501], "a catalog kept before the times were");
});
