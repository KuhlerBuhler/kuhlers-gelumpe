import { test } from "node:test";
import assert from "node:assert/strict";
import { parseRemote, parseSampleFile, planChange, applyPlan, entryFromWav, cleanSampleName, SampleFileError, HEADER, ESLI, to16Bit, blueLoad, blueCost, BLUE_MAX, BLUE_ROOM, SAMPLE_MAX, wavChunks } from "../src/sample-file.mjs";
import { wav, file, put32 } from "./support/sample-file.mjs";

test("a 48 MiB library accepts another WAV and reads names without reading its audio", async () => {
  const empty = file({});
  const source = wav({ frames: 1024 * 1024 });
  const entries = Array.from({ length: 24 }, (_, i) => ({
    slot: 500 + i, bytes: entryFromWav(source, 500 + i, `Own${i}`),
  }));
  const before = applyPlan(empty, planChange(empty, parseSampleFile(empty), { add: entries }));
  assert.ok(before.length > 48 * 1024 * 1024);
  const plan = planChange(before, parseSampleFile(before), {
    add: [{ slot: 524, bytes: entryFromWav(source, 524, "Added") }],
  });
  assert.deepEqual(plan.moves, []);
  assert.equal(plan.appends[0].at, before.length);
  const after = applyPlan(before, plan);
  assert.ok(after.length > 50 * 1024 * 1024);
  assert.deepEqual(after.subarray(HEADER, before.length), before.subarray(HEADER));
  let readBytes = 0;
  const parsed = await parseRemote(async (offset, length) => {
    readBytes += length;
    return after.slice(offset, offset + length);
  }, after.length);
  assert.equal(parsed.samples.length, 25);
  assert.deepEqual(parsed.samples.map(s => s.name), [...entries.map((_, i) => `Own${i}`), "Added"]);
  assert.ok(parsed.samples.every(s => s.problem === null && s.frames === 1024 * 1024));
  assert.ok(readBytes < 16 * 1024, `metadata read ${readBytes} bytes`);
});

test("parses the slots, names and formats of a file", () => {
  const parsed = parseSampleFile(file({ 500: "Kick", 502: "Snare", 900: "Hat" }));
  assert.deepEqual(parsed.samples.map(s => [s.slot, s.name, s.rate, s.channels, s.bits, s.problem]), [[500, "Kick", 48000, 1, 16, null], [502, "Snare", 48000, 1, 16, null], [900, "Hat", 48000, 1, 16, null]]);
  assert.equal(parsed.samples[0].frames, 50 + 500 % 7);
});

test("a file without the header, or cut off, is reported and not parsed into nonsense", () => {
  assert.throws(() => parseSampleFile(new Uint8Array(100)), SampleFileError);
  assert.throws(() => parseSampleFile(new Uint8Array(HEADER)), /e2s sample all/);
  const cut = file({ 500: "Kick", 501: "Snare" });
  const parsed = parseSampleFile(cut.subarray(0, cut.length - 20));
  assert.equal(parsed.samples[1].problem, "Der Eintrag ist abgeschnitten.");
  assert.equal(parsed.samples[0].problem, null);
});

test("adding keeps what is there and appends the new entry; only the header and the new bytes are in the plan", () => {
  const old = file({ 500: "Kick", 501: "Snare" });
  const parsed = parseSampleFile(old);
  const bytes = entryFromWav(wav({ frames: 80 }), 700, "Hat");
  const plan = planChange(old, parsed, { add: [{ slot: 700, bytes }] });
  assert.deepEqual(plan.moves, []);
  assert.equal(plan.appends.length, 1);
  assert.equal(plan.appends[0].at, old.length);
  const next = parseSampleFile(applyPlan(old, plan));
  assert.deepEqual(next.samples.map(s => [s.slot, s.name]), [[500, "Kick"], [501, "Snare"], [700, "Hat"]]);
});

test("removing compacts: later entries move down in order, the file ends where the last one does, no gap is left", () => {
  const old = file({ 500: "A", 501: "B", 502: "C", 503: "D" });
  const parsed = parseSampleFile(old);
  const plan = planChange(old, parsed, { remove: [501] });
  assert.deepEqual(plan.moves.map(m => m.from > m.to), [true, true]);
  assert.deepEqual(plan.moves.map(m => m.from), [parsed.samples[2].offset, parsed.samples[3].offset], "ascending, so a straight copy never overwrites unread data");
  const out = applyPlan(old, plan);
  assert.equal(out.length, old.length - parsed.samples[1].length);
  const next = parseSampleFile(out);
  assert.deepEqual(next.samples.map(s => s.name), ["A", "C", "D"]);
  assert.ok(next.samples.every(s => s.problem === null));
  assert.equal(next.samples.at(-1).offset + next.samples.at(-1).length, out.length);
});

test("removing and adding in one change gives one plan with both", () => {
  const old = file({ 500: "A", 501: "B", 502: "C" });
  const plan = planChange(old, parseSampleFile(old), { remove: [500], add: [{ slot: 500, bytes: entryFromWav(wav(), 500, "New") }] });
  const next = parseSampleFile(applyPlan(old, plan));
  assert.deepEqual(next.samples.map(s => [s.slot, s.name]), [[500, "New"], [501, "B"], [502, "C"]]);
});

test("moving a sample to another slot changes the header and its record, the audio and the other samples stay", async () => {
  const old = file({ 11: "Alt", 500: "Kick", 502: "Snare" });
  const parsed = parseSampleFile(old);
  const remote = await parseRemote(async (at, n) => old.slice(at, at + n), old.length);
  const plan = planChange(old, parsed, { edit: [[11, { slot: 501 }]] });
  assert.deepEqual(planChange(old, remote, { edit: [[11, { slot: 501 }]] }), plan, "the same plan from the card");
  assert.deepEqual([plan.moves, plan.appends, plan.size], [[], [], old.length]);
  const out = applyPlan(old, plan);
  const next = parseSampleFile(out);
  assert.deepEqual(next.samples.map(s => [s.slot, s.name, s.offset]), [[500, "Kick", parsed.samples[1].offset], [501, "Alt", parsed.samples[0].offset], [502, "Snare", parsed.samples[2].offset]]);
  const record = next.samples[1].record.bytes;
  assert.deepEqual([record[0] | record[1] << 8, record[78] | record[79] << 8, record[20] | record[21] << 8], [501, 501, 551], "slot, slot, import number");
  const changed = [...out.keys()].filter(i => i >= HEADER && out[i] !== old[i]);
  const at = parsed.samples[0].offset + parsed.samples[0].record.at;
  assert.ok(changed.every(i => [0, 1, 20, 21, 78, 79].includes(i - at)), "nothing else in the entries");
});

test("a move goes to a free user slot only; two samples can trade slots, a removed one frees its slot", () => {
  const old = file({ 11: "Alt", 500: "Kick", 502: "Snare" });
  const parsed = parseSampleFile(old);
  assert.throws(() => planChange(old, parsed, { edit: [[11, { slot: 500 }]] }), /Platz 501 ist belegt/);
  assert.throws(() => planChange(old, parsed, { edit: [[500, { slot: 12 }]] }), /501 bis 999/);
  const slots = change => parseSampleFile(applyPlan(old, planChange(old, parsed, change))).samples.map(s => [s.slot, s.name]);
  assert.deepEqual(slots({ edit: [[500, { slot: 502 }], [502, { slot: 500 }]] }), [[11, "Alt"], [500, "Snare"], [502, "Kick"]]);
  assert.deepEqual(slots({ remove: [500], edit: [[11, { slot: 500 }]] }), [[500, "Alt"], [502, "Snare"]]);
});

test("an occupied or a factory slot is refused", () => {
  const old = file({ 500: "A" });
  const bytes = entryFromWav(wav(), 500, "X");
  assert.throws(() => planChange(old, parseSampleFile(old), { add: [{ slot: 500, bytes }] }), /Platz 501 ist belegt/);
  assert.throws(() => planChange(old, parseSampleFile(old), { add: [{ slot: 10, bytes }] }), /501 bis 999/);
});

test("new stereo records reserve both channels and end on the final complete DSP frame", () => {
  for (const bits of [16, 24]) {
    const entry = entryFromWav(wav({ frames: 100, channels: 2, bits }), 612, "Stereo");
    const record = wavChunks(entry).korg.at + 8;
    const view = new DataView(entry.buffer);
    assert.equal(entry[record + 65], 1);
    assert.equal(view.getUint32(record + 60, true), 400);
    assert.equal(view.getUint32(record + 44, true), 396);
    assert.equal(view.getUint32(record + 48, true), 396);
  }
});

test("a WAV becomes an entry the loader takes: PCM 16 or 24 bit in, 16 bit out, 1 or 2 channels, the slot and the name in the record", () => {
  for (const o of [{ bits: 16 }, { bits: 24 }, { channels: 2 }, { rate: 44100 }, { list: true }]) {
    const entry = entryFromWav(wav(o), 612, "Dose");
    const parsed = parseSampleFile((() => { const f = file({}); const out = new Uint8Array(HEADER + entry.length); out.set(f.subarray(0, HEADER)); put32(out, 16 + 4 * 612, HEADER); out.set(entry, HEADER); return out; })());
    assert.deepEqual([parsed.samples[0].name, parsed.samples[0].bits, parsed.samples[0].channels, parsed.samples[0].rate], ["Dose", 16, o.channels ?? 1, o.rate ?? 48000]);
  }
  assert.throws(() => entryFromWav(wav({ bits: 8 }), 600, "x"), /8 Bit geht nicht/);
  assert.throws(() => entryFromWav(wav({ bits: 32 }), 600, "x"), /32 Bit/);
  assert.throws(() => entryFromWav(wav({ tagNo: 3, bits: 32 }), 600, "x"), /kein PCM/);
  assert.throws(() => entryFromWav(wav({ channels: 3 }), 600, "x"), /3 Kanäle/);
  assert.throws(() => entryFromWav(new Uint8Array(40), 600, "x"), /keine WAV-Datei/);
});

test("an esli record the WAV brings is kept, only the slot, its import number and the name change", () => {
  const esli = new Uint8Array(ESLI); esli[52] = 0; esli[60] = 77; esli[100] = 9;
  const entry = entryFromWav(wav({ esli }), 650, "Mine");
  const at = entry.length - ESLI;
  assert.equal(entry[at + 100], 9);
  assert.equal(entry[at + 60], 77);
  assert.equal(entry[at + 52], 0);
  assert.equal(entry[at] | (entry[at + 1] << 8), 650);
  assert.equal(entry[at + 78] | (entry[at + 79] << 8), 650);
});

const importNumbers = bytes => parseSampleFile(bytes).samples.map(s => [s.slot, s.record.bytes[20] | s.record.bytes[21] << 8]);

test("samples 100 slots apart get import numbers of their own, also from a WAV that brings a record", () => {
  const old = file({ 530: "Bouncy" });
  const add = [
    { slot: 630, bytes: entryFromWav(wav(), 630, "Synth") },
    { slot: 730, bytes: entryFromWav(old.subarray(HEADER), 730, "Copy") },
  ];
  const out = applyPlan(old, planChange(old, parseSampleFile(old), { add }));
  assert.deepEqual(importNumbers(out), [[530, 580], [630, 680], [730, 780]]);
});

test("a user sample with another slot's import number gets its own with the next change, a factory slot keeps its number", () => {
  const old = file({ 329: "Factory", 530: "Bouncy", 630: "Synth" });
  const [factory, , synth] = parseSampleFile(old).samples;
  put32(old, factory.offset + factory.record.at + 20, 370);
  put32(old, synth.offset + synth.record.at + 20, 580);
  const damaged = Uint8Array.from(old);
  for (const change of [{ remove: [530] }, { edit: [[329, { name: "Renamed" }], [630, { name: "Pad" }]] }]) {
    const out = applyPlan(damaged, planChange(damaged, parseSampleFile(damaged), change));
    const numbers = new Map(importNumbers(out));
    assert.equal(numbers.get(630), 680);
    assert.equal(numbers.get(329), 370);
  }
});

test("names keep to what the device can show", () => {
  assert.equal(cleanSampleName("  Kick Drum Ünï mit sehr langem Namen "), "Kick Drum n mit");
});

test("a file read in pieces lists the same samples as the file in memory, from the header and a few bytes of each sample", async () => {
  const bytes = file({ 500: "Kick", 501: "Snare", 700: "Hat" });
  const asked = [];
  const read = async (at, n) => { asked.push(n); return bytes.slice(at, at + n); };
  const remote = await parseRemote(read, bytes.length);
  const local = parseSampleFile(bytes);
  assert.deepEqual(remote.samples.map(s => [s.slot, s.offset, s.length, s.name, s.rate, s.channels, s.bits, s.frames, s.problem]), local.samples.map(s => [s.slot, s.offset, s.length, s.name, s.rate, s.channels, s.bits, s.frames, s.problem]));
  assert.deepEqual(asked.slice(0, 1), [HEADER]);
  assert.ok(Math.max(...asked.slice(1)) <= 96, "no read of audio");
  assert.equal(remote.header.length, HEADER);
});

test("an entry laid out in another order is listed with a problem and its length, and can be removed", async () => {
  const bytes = file({ 500: "Kick" });
  const entry = wav({ frames: 20, list: true, esli: new Uint8Array(1172) });
  const odd = new Uint8Array(HEADER + entry.length);
  odd.set(bytes.subarray(0, HEADER));
  put32(odd, 16 + 4 * 500, HEADER);
  odd.set(entry, HEADER);
  const remote = await parseRemote(async (at, n) => odd.slice(at, at + n), odd.length);
  assert.equal(remote.samples[0].length, entry.length);
  assert.equal(remote.samples[0].problem, "Aufbau nicht erkannt");
  const plan = planChange(odd, remote, { remove: [500] });
  assert.equal(plan.size, HEADER);
});

test("a remote file that is no sample file or shorter than a header is refused", async () => {
  await assert.rejects(parseRemote(async () => new Uint8Array(HEADER), HEADER), /e2s sample all/);
  await assert.rejects(parseRemote(async () => new Uint8Array(10), 10), /kürzer als ein Kopf/);
});

test("a 24-bit WAV becomes 16 bit: the top 16 bits of each value, the channels and the rate stay", () => {
  assert.deepEqual([...to16Bit(Uint8Array.from([0x12, 0x34, 0x56, 0xff, 0xff, 0xff]))], [0x34, 0x56, 0xff, 0xff]);
  for (const o of [{ bits: 24, channels: 2, frames: 30 }, { bits: 16, channels: 2, frames: 31 }, { bits: 24, channels: 1, frames: 7 }, { bits: 16, channels: 1, frames: 9 }]) {
    const entry = entryFromWav(wav({ ...o, rate: 32000 }), 600, "Tief");
    const all = new Uint8Array(HEADER + entry.length);
    all.set(file({}));
    put32(all, 16 + 4 * 600, HEADER);
    all.set(entry, HEADER);
    const s = parseSampleFile(all).samples[0];
    assert.deepEqual([s.channels, s.bits, s.rate, s.frames, s.layout, s.problem], [o.channels, 16, 32000, o.frames, true, null], JSON.stringify(o));
    assert.equal(s.dataSize, o.frames * o.channels * 2);
    const fmt = new DataView(entry.buffer, entry.byteOffset + 20, 16);
    assert.deepEqual([fmt.getUint32(8, true), fmt.getUint16(12, true)], [32000 * o.channels * 2, o.channels * 2], "bytes a second and a frame");
  }
});

test("the settings SAMPLE EDIT of the blue keeps in the esli (REVERSE, PLAY LEVEL, TUNE) stay when the app moves the sample", () => {
  const esli = new Uint8Array(ESLI);
  esli[54] = 1; esli[66] = 1; esli[77] = 0xc1;                     // REVERSE on, PLAY LEVEL +12dB, TUNE -63
  const entry = entryFromWav(wav({ esli }), 520, "Rev");
  const at = entry.length - ESLI;
  assert.deepEqual([entry[at + 54], entry[at + 66], entry[at + 77]], [1, 1, 0xc1]);
});

test("what the blue loads: slot order, 16 bit only, as many as fit, at most 64", () => {
  const s = (slot, o = {}) => ({ slot, problem: null, tagNo: 1, layout: true, bits: 16, channels: 1, rate: 48000, frames: 1000, dataSize: 2000, ...o });
  const r = blueLoad([s(502), s(500, { bits: 24, dataSize: 3000 }), s(501, { channels: 2, dataSize: 4000 }), s(503, { layout: false }), s(504, { problem: "kaputt" })]);
  assert.equal(r.loaded, 2);
  assert.equal(r.used, 2 * blueCost(2000));
  assert.deepEqual([...r.skip], [[500, "format"], [503, "format"], [504, "format"]]);
  const big = blueLoad([s(500, { dataSize: 6000 }), s(501, { dataSize: 9000 }), s(502, { dataSize: 2000 })], blueCost(6000) + blueCost(2000));
  assert.deepEqual([...big.skip], [[501, "room"]], "one that does not fit is skipped, the next still loads");
  const many = blueLoad(Array.from({ length: BLUE_MAX + 2 }, (_, i) => s(500 + i)));
  assert.equal(many.loaded, BLUE_MAX);
  assert.deepEqual([...many.skip.values()], ["max", "max"]);
  const below = blueLoad([s(499), s(500), s(999)]);
  assert.deepEqual([below.loaded, ...below.skip], [1, [499, "slot"], [999, "slot"]], "only the slots 501 to 999 load");
  assert.equal(blueCost(2), 96);
  assert.equal(blueCost(32), 96);
  assert.equal(blueCost(33), 128);
  assert.equal(BLUE_ROOM, 5643392);
});

test("a WAV with more PCM than the DSP's user bank is refused, one that fits is taken", () => {
  assert.throws(() => entryFromWav(wav({ frames: (SAMPLE_MAX >> 1) + 1 }), 500, "Song"), /höchstens 25 MB/);
  assert.ok(entryFromWav(wav({ frames: SAMPLE_MAX >> 1 }), 500, "Song").length > SAMPLE_MAX);
});
