import { test } from "node:test";
import assert from "node:assert/strict";
import { beatCandidates, peakOf, snapBeat, soundEdit } from "../src/sound-edit.mjs";
import { rng } from "./loop-audio.mjs";

const RATE = 48000;
const LENGTH = 48000;
const sine = (hz, level = 0.5, length = LENGTH) => Float32Array.from({ length }, (_, i) => level * Math.sin((2 * Math.PI * hz * i) / RATE));
const stereo = () => [sine(110), sine(173, 0.4)];
const copyOf = sound => sound.map(data => data.slice());
/** The largest step from one sample to the next in a stretch. */
const jump = (data, from = 1, to = data.length) => { let top = 0; for (let i = from; i < to; i++) top = Math.max(top, Math.abs(data[i] - data[i - 1])); return top; };
const same = (a, b, message) => assert.ok(a.length === b.length && a.every((x, i) => x === b[i]), message);
const beatsEvery = (step, length) => Array.from({ length: Math.ceil(length / step) }, (_, i) => ({ at: i * step, bar: i % 4 === 0 }));

for (const [name, sound] of [["mono", [sine(110)]], ["stereo", stereo()]]) {
  test(`${name}: a stretch cut out of the middle leaves the exact rest and no step at the seam`, () => {
    const edit = soundEdit(sound, RATE);
    const from = 10109;                                   // the 110 Hz are near a top here and near a bottom at `to`
    const to = 20800;
    const bare = Math.abs(sound[0][from - 1] - sound[0][to]);
    assert.ok(bare > 0.1, `the bare cut would jump by ${bare}`);
    edit.cutOut(from, to);
    assert.equal(edit.length, LENGTH - (to - from));
    assert.equal(edit.channels.length, sound.length);
    edit.channels.forEach((data, c) => {
      assert.ok(jump(data) < 3 * jump(sound[c]), `channel ${c} jumps by ${jump(data)}`);
      same(data.subarray(0, from - 240), sound[c].subarray(0, from - 240), "what stands before the seam stays");
      same(data.subarray(from), sound[c].subarray(to), "what stands behind the cut stays");
    });
  });
}

test("the seam keeps the level, for sounds that are alike and for noise", () => {
  const rms = data => Math.sqrt(data.reduce((sum, x) => sum + x * x, 0) / data.length);
  const next = rng(3);
  for (const [name, data, within] of [["sine", sine(4800), 0.02], ["noise", Float32Array.from({ length: LENGTH }, () => next() - 0.5), 0.2]]) {
    const edit = soundEdit([data], RATE);
    edit.cutOut(10000, 20000);                            // whole periods of the sine
    const ratio = rms(edit.channels[0].subarray(9760, 10000)) / rms(data);
    assert.ok(Math.abs(ratio - 1) < within, `${name}: ${ratio}`);
  }
});

test("undo gives the same bits back after every kind of step, redo gives the result again", () => {
  const source = stereo();
  const kept = copyOf(source);
  const edit = soundEdit(source, RATE);
  const seen = [copyOf(edit.channels)];
  const clip = edit.copy(3000, 9000);
  const steps = [
    () => edit.silence(1000, 3000), () => edit.cutOut(5000, 9000), () => edit.paste(clip, 20000), () => edit.amplify(0, edit.length, 0.3),
    () => edit.reverse(4000, 12000), () => edit.fadeIn(0, 5000), () => edit.fadeOut(30000, edit.length), () => edit.normalize(0, edit.length), () => edit.keep(2000, 30000),
  ];
  for (const step of steps) { step(); seen.push(copyOf(edit.channels)); }
  for (let i = steps.length; i >= 0; i--) {
    edit.channels.forEach((data, c) => same(data, seen[i][c], `state ${i}, channel ${c}`));
    assert.equal(edit.canUndo, i > 0);
    edit.undo();
  }
  edit.channels.forEach((data, c) => same(data, kept[c], "the source itself was not changed"));
  while (edit.canRedo) edit.redo();
  edit.channels.forEach((data, c) => same(data, seen.at(-1)[c], "redo"));
  edit.undo();
  edit.silence(0, 100);
  assert.equal(edit.canRedo, false, "a new step ends what could be done again");
});

test("keep leaves the stretch alone, with a soft edge only where it was cut", () => {
  const source = [Float32Array.from({ length: LENGTH }, () => 0.5)];
  const edit = soundEdit(source, RATE);
  edit.keep(10000, 20000);
  const [data] = edit.channels;
  assert.equal(data.length, 10000);
  assert.ok(data[0] < 0.02 && data.at(-1) === 0, `edges ${data[0]} and ${data.at(-1)}`);
  same(data.subarray(48, 9760), source[0].subarray(10048, 19760), "between the edges nothing changes");
  edit.undo();
  edit.keep(0, 20000);
  assert.equal(edit.channels[0][0], 0.5, "the start of the sound is no cut");
});

test("cutting off the end fades the new end out", () => {
  const edit = soundEdit([Float32Array.from({ length: LENGTH }, () => 0.5)], RATE);
  edit.cutOut(20000, LENGTH);
  assert.equal(edit.length, 20000);
  assert.equal(edit.channels[0].at(-1), 0);
});

test("a stretch kept as a loop runs from its last sample into its first without a step", () => {
  const source = stereo();
  const edit = soundEdit(source, RATE);
  edit.keep(10109, 30000, { loop: true });
  assert.equal(edit.length, 30000 - 10109);
  edit.channels.forEach((data, c) => {
    const bare = Math.abs(source[c][29999] - source[c][10109]);
    const round = Math.abs(data.at(-1) - data[0]);
    assert.ok(round < 0.03 && round < bare, `channel ${c}: ${round} instead of ${bare}`);
  });
});

test("a copy goes in at its place: exact length, soft seams, also into a sound with other channels", () => {
  const source = stereo();
  const edit = soundEdit(source, RATE);
  const clip = edit.copy(10109, 20109);
  edit.paste(clip, 30000);
  assert.equal(edit.length, LENGTH + 10000);
  edit.channels.forEach((data, c) => {
    assert.ok(jump(data) < 3 * jump(source[c]), `channel ${c} jumps by ${jump(data)}`);
    same(data.subarray(30000, 39760), source[c].subarray(10109, 19869), "the copy");
    same(data.subarray(40000), source[c].subarray(30000), "what stood there moved behind it");
  });
  const mono = soundEdit([sine(110)], RATE);
  mono.paste(clip, LENGTH);
  assert.equal(mono.channels.length, 1);
  assert.equal(mono.channels[0][LENGTH + 500], Math.fround((source[0][10609] + source[1][10609]) / 2));
  mono.paste(clip, 0);
  assert.equal(mono.length, LENGTH + 20000);
});

test("silence and level change the stretch alone, without a step at its edges", () => {
  const source = [sine(110)];
  const edit = soundEdit(source, RATE);
  edit.silence(10109, 20109);
  const [quiet] = edit.channels;
  assert.equal(peakOf(edit.channels, 10349, 19869), 0);
  assert.ok(jump(quiet) < 3 * jump(source[0]), `silence jumps by ${jump(quiet)}`);
  same(quiet.subarray(0, 10109), source[0].subarray(0, 10109));
  same(quiet.subarray(20109), source[0].subarray(20109));
  edit.undo();
  assert.equal(edit.amplify(0, LENGTH, 0.5), 0.5);
  assert.equal(edit.channels[0][1234], Math.fround(source[0][1234] * 0.5));
});

test("louder stops at full scale, normalize sets the peak to -1 dBFS", () => {
  const edit = soundEdit(stereo(), RATE);
  const used = edit.amplify(0, LENGTH, 10);
  assert.ok(Math.abs(used - 2) < 0.01, `factor ${used}`);
  assert.ok(peakOf(edit.channels) <= 1);
  edit.normalize(0, LENGTH);
  assert.ok(Math.abs(peakOf(edit.channels) - 0.8913) < 1e-3, String(peakOf(edit.channels)));
  const steps = () => { let n = 0; while (edit.canUndo) { edit.undo(); n++; } return n; };
  edit.normalize(0, LENGTH);
  assert.equal(steps(), 2, "a step that changes nothing is none");
});

test("the fades run from nothing to full and back", () => {
  const edit = soundEdit([Float32Array.from({ length: LENGTH }, () => 0.5)], RATE);
  edit.fadeIn(0, 1000);
  edit.fadeOut(LENGTH - 1000, LENGTH);
  const [data] = edit.channels;
  assert.equal(data[0], 0);
  assert.equal(data.at(-1), 0);
  assert.ok(Math.abs(data[500] - 0.25) < 0.001 && Math.abs(data[LENGTH - 501] - 0.25) < 0.001);
  assert.equal(data[1000], 0.5);
});

test("reverse turns the stretch round, twice gives the sound again", () => {
  const next = rng(9);
  const source = [Float32Array.from({ length: LENGTH }, () => next() - 0.5)];
  const edit = soundEdit(source, RATE);
  edit.reverse(0, LENGTH);
  assert.equal(edit.channels[0][0], source[0].at(-1));
  edit.reverse(0, LENGTH);
  same(edit.channels[0], source[0]);
  const low = [sine(110)];
  const middle = soundEdit(low, RATE);
  middle.reverse(10109, 20109);
  assert.equal(middle.channels[0][12000], low[0][10109 + 20109 - 1 - 12000]);
  assert.ok(jump(middle.channels[0]) < 3 * jump(low[0]), `jumps by ${jump(middle.channels[0])}`);
});

test("the beats move with their sound, and undo brings them back", () => {
  const edit = soundEdit([sine(110)], RATE);
  const grid = edit.beats = beatsEvery(6000, LENGTH);
  edit.cutOut(12000, 18000);
  assert.deepEqual(edit.beats.map(b => b.at), [0, 6000, 12000, 18000, 24000, 30000, 36000]);
  assert.deepEqual(edit.beats.map(b => b.bar), [true, false, false, true, false, false, false]);
  const clip = edit.copy(0, 6000);
  edit.paste(clip, 6000);
  assert.deepEqual(edit.beats.map(b => b.at), [0, 6000, 12000, 18000, 24000, 30000, 36000, 42000]);
  edit.keep(18000, 30000);
  assert.deepEqual(edit.beats.map(b => b.at), [0, 6000]);
  edit.undo(); edit.undo(); edit.undo();
  assert.equal(edit.beats, grid);
});

test("another version of the whole sound takes the beats to their new places, undo gives the old one back", () => {
  const edit = soundEdit([sine(110)], RATE);
  edit.beats = beatsEvery(6000, LENGTH);
  const [was, grid] = [edit.channels, edit.beats];
  edit.retime([sine(110, 0.5, LENGTH / 2)], 0.5);
  assert.equal(edit.length, LENGTH / 2);
  assert.deepEqual(edit.beats, grid.map(b => ({ ...b, at: b.at / 2 })));
  edit.undo();
  assert.equal(edit.channels, was);
  assert.equal(edit.beats, grid);
});

test("a handle goes to the nearest beat or bar within reach, else it stays", () => {
  const beats = beatsEvery(24000, 240000);
  assert.equal(snapBeat(beats, 25000, 2000), 24000);
  assert.equal(snapBeat(beats, 28000, 2000), 28000);
  assert.equal(snapBeat(beats, 80000, 50000, { bars: true }), 96000);
  assert.equal(snapBeat([], 80000, 50000), 80000);
});

test("loops are offered on both sides of an uneven cut, none across it", () => {
  const beat = 24000;
  const at = beat * 16;
  for (const [name, from, to] of [["a piece of a beat", at + 1000, at + 6000], ["a whole beat", at + beat, at + 2 * beat]]) {
    const edit = soundEdit([sine(110, 0.5, beat * 40)], RATE);
    edit.beats = beatsEvery(beat, beat * 40);
    edit.cutOut(from, to);
    for (const bars of [1, 2, 4]) {
      const loops = beatCandidates(edit.mono, RATE, edit.beats, beat, bars);
      assert.ok(loops.length, `${name}: no loop of ${bars} bars`);
      for (const { start, end } of loops) {
        assert.equal(end - start, bars * 4 * beat, name);
        assert.ok(end <= from || start >= from, `${name}: ${start} to ${end} runs across the cut at ${from}`);
        assert.equal(edit.beats.find(b => b.at === start)?.bar, true, `${name}: ${start} is no first beat`);
      }
    }
  }
});

test("what is heard before a cut or a loop is what the step then makes, and hearing it is no step", () => {
  const edit = soundEdit(stereo(), RATE);
  const gap = edit.gap(10109, 20800, 3000);
  const loop = edit.stretch(10109, 30000, { loop: true });
  assert.equal(edit.canUndo, false);
  edit.cutOut(10109, 20800);
  gap.forEach((data, c) => same(data, edit.channels[c].subarray(7109, 13109), "around the seam"));
  edit.undo();
  edit.keep(10109, 30000, { loop: true });
  loop.forEach((data, c) => same(data, edit.channels[c], "the loop"));
});

test("the silence before and behind a sound is found, and nothing of the sound is taken for it", () => {
  const sound = new Float32Array(LENGTH);
  sound.set(sine(220, 0.5, 20000), 10000);
  sound.fill(0.001, 0, 9000);                             // a hiss of 54 dB below the sound
  const edit = soundEdit([sound, new Float32Array(LENGTH)], RATE);
  const { from, to } = edit.heard();
  assert.ok(from <= 10000 && from > 10000 - 250, `begins at ${from}`);
  assert.ok(to >= 29990 && to < 30000 + 250, `ends at ${to}`);
  const silent = soundEdit([new Float32Array(1000)], RATE);
  assert.deepEqual(silent.heard(), { from: 0, to: 1000 }, "all of a silent sound stays");
});

test("sounds of different level come out equally loud, but never above -1 dBFS", () => {
  const levels = [0.05, 0.3].map(level => { const edit = soundEdit([sine(997, level)], RATE); edit.even(0, LENGTH); return peakOf(edit.channels); });
  assert.ok(Math.abs(levels[0] - levels[1]) < 1e-3, String(levels));
  const click = new Float32Array(LENGTH);
  click.set([0.5, -0.5], 1000);
  const edit = soundEdit([click], RATE);
  edit.even(0, LENGTH);
  assert.ok(Math.abs(peakOf(edit.channels) - 10 ** (-1 / 20)) < 1e-3, "a short click is held by its peak");
});

test("a stretch put in place of another leaves the rest as it was, without a step at its edges", () => {
  const sound = [sine(110)];
  const edit = soundEdit(sound, RATE);
  const other = sine(110, 0.5).subarray(10109, 20800).map(x => -x);
  edit.replace(10109, 20800, [other]);
  const [data] = edit.channels;
  same(data.subarray(0, 10109), sound[0].subarray(0, 10109), "before");
  same(data.subarray(20800), sound[0].subarray(20800), "behind");
  same(data.subarray(11000, 20000), other.subarray(891, 9891), "the middle is the other sound");
  assert.ok(jump(data) < 3 * jump(sound[0]), `jumps by ${jump(data)}`);
});
