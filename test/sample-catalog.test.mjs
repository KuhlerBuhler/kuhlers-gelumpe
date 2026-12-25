import { test } from "node:test";
import assert from "node:assert/strict";
import { assignSlots, entryFor, soundFacts, takeApart, usedSlots } from "../src/sample-catalog.mjs";
import { applyPlan, editEntry, emptySampleFile, entryFromWav, parseSampleFile, planChange, to16Bit, wavChunks } from "../src/sample-file.mjs";
import { Pattern } from "../src/pattern.mjs";
import { NO_SAMPLE, PARTS } from "../src/pattern-set.mjs";
import { makePattern } from "./helpers.mjs";
import { wav } from "./support/sample-file.mjs";

const fileOf = entries => { const empty = emptySampleFile(); return applyPlan(empty, planChange(empty, parseSampleFile(empty), { add: entries.map(([slot, bytes]) => ({ slot, bytes })) })); };
/** A catalog in memory with the sounds of sample files, each given as [set, bytes], the same audio once. */
function collect(...files) {
  const sounds = [];
  const audio = new Map();
  for (const [set, bytes] of files) for (const { slot, name, wav: one } of takeApart(bytes).sounds) {
    const { record, ...facts } = soundFacts(one);
    let sound = sounds.find(s => s.key === facts.key);
    if (!sound) { sound = { id: sounds.length + 1, name, origins: [], ...facts }; sounds.push(sound); audio.set(sound.id, one); }
    sound.origins.push({ set, slot, name, record });
  }
  return { sounds, audio, build: ({ places }) => fileOf(places.map(p => [p.slot, entryFor(p, audio.get(p.sound.id))])) };
}
const slots = places => places.map(p => [p.slot, p.sound.name]);
/** A pattern whose parts play these zero-based slots, the rest no sample. */
function pattern(...samples) {
  const p = new Pattern(makePattern());
  for (let part = 0; part < PARTS; part++) {
    const slot = samples[part] ?? NO_SAMPLE;
    p.bytes.set([slot & 255, slot >> 8], Pattern.offset("part.sample", [part]));
  }
  return p;
}

test("a sample file taken apart and put together on the same slots is the same file, byte for byte", () => {
  const kick = entryFromWav(wav({ frames: 60 }), 500, "Kick");
  const file = fileOf([
    [500, editEntry(kick, { category: 2, tune: -5, level: true, oneShot: false })],
    [517, entryFromWav(wav({ frames: 81, channels: 2, rate: 44100 }), 517, "Loop")],
    // the audio of slot 501 again, with another name and tune
    [640, editEntry(kick, { slot: 640, name: "Kick low", tune: 7 })],
    [998, entryFromWav(wav({ frames: 33 }), 998, "Last")],
  ]);
  const { sounds, build } = collect([1, file]);
  assert.deepEqual(sounds.map(s => s.origins.map(o => o.slot)), [[500, 640], [517], [998]], "the same audio is one sound with two origins");
  const plan = assignSlots(sounds, sounds.map(s => s.id), { sets: [1] });
  assert.deepEqual([plan.moved, plan.gaps, plan.left], [[], [], []]);
  assert.deepEqual(build(plan), file);
});

test("a broken entry is named and the rest is taken", () => {
  const file = fileOf([[500, entryFromWav(wav(), 500, "Good")], [501, entryFromWav(wav({ frames: 40 }), 501, "Cut")]]);
  const { sounds, broken } = takeApart(file.subarray(0, file.length - 30));
  assert.deepEqual([sounds.map(s => s.slot), broken.map(b => b.slot)], [[500], [501]]);
  assert.ok(broken[0].problem);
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
});

test("samples the patterns play keep their numbers, an unknown one leaves a gap nobody else gets", () => {
  const a = fileOf([[500, entryFromWav(wav({ frames: 50 }), 500, "A Kick")], [503, entryFromWav(wav({ frames: 51 }), 503, "A Hat")]]);
  const b = fileOf([[500, entryFromWav(wav({ frames: 52 }), 500, "B Kick")], [501, entryFromWav(wav({ frames: 53 }), 501, "B Clap")]]);
  const { sounds } = collect([1, a], [2, b]);
  const [, , kick, clap] = sounds;
  const used = usedSlots([pattern(500, 501), pattern(503)]);
  const plan = assignSlots(sounds, [kick.id, clap.id], { sets: [1], used });
  assert.deepEqual(slots(plan.places), [[500, "A Kick"], [502, "B Clap"], [503, "A Hat"], [504, "B Kick"]], "A comes along unpicked, 501 stays free");
  assert.deepEqual(plan.gaps, [501]);
  assert.deepEqual(plan.moved.map(m => [m.sound.name, m.from, m.to]), [["B Clap", 501, 502], ["B Kick", 500, 504]]);
});

test("without their old slots the sounds lie by category and name; more than 499 do not fit", () => {
  const sound = (id, name, category, slot) => ({ id, name, category, origins: slot === undefined ? [] : [{ set: 1, slot, name, record: null }] });
  const sounds = [sound(1, "Zap", 3, 700), sound(2, "Bell", null), sound(3, "Kick", 2, 600), sound(4, "Clap", 3)];
  assert.deepEqual(slots(assignSlots(sounds, [1, 2, 3, 4], { keep: false }).places), [[500, "Kick"], [501, "Clap"], [502, "Zap"], [503, "Bell"]]);
  const many = Array.from({ length: 501 }, (_, i) => sound(i + 1, `S${String(i).padStart(3, "0")}`, 2));
  const { places, left } = assignSlots(many, many.map(s => s.id));
  assert.deepEqual([places.length, places.at(-1).slot, left.map(s => s.name)], [499, 998, ["S499", "S500"]]);
});

test("name and category changed in the catalog go into the file, a moved sound carries its new slot", () => {
  const { sounds, audio } = collect([1, fileOf([[500, editEntry(entryFromWav(wav(), 500, "Old"), { tune: 4 })]])]);
  const sound = { ...sounds[0], name: "Näher dran", changed: { name: "Näher dran", category: 9 } };
  const entry = entryFor({ sound, origin: sound.origins[0], slot: 777 }, audio.get(1));
  const [got] = parseSampleFile(fileOf([[777, entry]])).samples;
  const facts = soundFacts(entry);
  assert.deepEqual([got.name, facts.category, facts.tune, facts.record[0] | (facts.record[1] << 8)], ["Nher dran", 9, 4, 777]);
});
