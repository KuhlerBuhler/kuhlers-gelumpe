import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { PATCH_FORMAT, fromHex } from "../src/patch.mjs";
import { converter } from "../src/map/convert.mjs";
import pattern from "../data/map/pattern.mjs";

// BEAT 8 (docs/messungen/2026-10-29-beat-achtel.md): a fifth entry in the divider table, the menu to 4, the export lengths.
const read = path => JSON.parse(readFileSync(new URL(`../${path}`, import.meta.url), "utf8"));
const RED = read("data/patches/beat-eighth.json");
const BLUE = read("data/patches/beat-eighth-synth.json");
const file = addr => addr - 0xc0000000 + 0x100;
const DATA = file(0xc014fc00);
const VERSION = file(0xc014fcf0);       // the version text of blech-version starts here

for (const [name, patch, builds] of [["red", RED, ["hacktribe", "stock"]], ["blue", BLUE, ["synth"]]]) {
  test(`the ${name} patch is data and instruction words only, with no hook, no start phase and no RAM`, () => {
    assert.equal(patch.format, PATCH_FORMAT);
    assert.equal(patch.id, "beat-eighth");
    assert.deepEqual(patch.builds, builds);
    assert.equal(patch.hooks, undefined);
    assert.equal(patch.startPhase, undefined);
    assert.deepEqual(patch.ram, []);
  });

  test(`the ${name} patch writes 12 behind the divider table and keeps its own data in front of the version text`, () => {
    const divider = name === "red" ? file(0xc00e2de0) : file(0xc00c95b8);
    const entry = patch.changes.find(c => c.file === divider);
    assert.equal(entry?.bytes, "0c");
    for (const c of patch.changes.filter(c => c.file >= DATA && c.file < VERSION)) {
      const length = c.copy ? c.copy.length : fromHex(c.bytes).length;
      assert.ok(c.file + length <= DATA + 0x40, `0x${c.file.toString(16)}`);
    }
    const text = patch.changes.find(c => c.file === DATA);
    assert.equal(Buffer.from(fromHex(text.bytes)).toString("latin1"), "\\\\8\0");
    assert.deepEqual(patch.changes.filter(c => c.copy).map(c => [c.file - DATA, c.over[0].bytes]), [[4, "02"], [8, "10"]]);
  });

  test(`the ${name} page BEAT steps through WHEEL: the add of the turn becomes a bl to it`, () => {
    const add = name === "red" ? file(0xc007d138) : file(0xc006f724);
    const at = 0xc014fc10;
    const call = patch.changes.find(c => c.file === add);
    const word = Buffer.from(fromHex(call.bytes)).readUInt32LE(0);
    assert.equal(word >>> 24, 0xeb);
    const offset = (word & 0xffffff) << 8 >> 8;
    assert.equal(add - 0x100 + 0xc0000000 + 8 + offset * 4, at);
    const code = patch.changes.find(c => c.file === file(at));
    assert.equal(fromHex(code.bytes).length, 40);
    assert.ok(file(at) + 40 <= DATA + 0x40);
  });
}

/** WHEEL (tools/patch/beat_eighth.py) as a function: the BEAT one turn away in the order 8, 16, 32, 8 Tri, 16 Tri. */
function wheel(beat, turn) {
  let r1 = beat === 4 ? 0 : beat + 1;
  r1 += turn;
  if (r1 > 4) r1 = 4;
  if (r1 < 0) r1 = 0;
  r1 -= 1;
  return r1 < 0 ? 4 : r1;
}

test("WHEEL walks 8, 16, 32, 8 Tri, 16 Tri and stops at both ends", () => {
  const code = Buffer.from(fromHex(RED.changes.find(c => c.file === file(0xc014fc10)).bytes));
  const words = Array.from({ length: 10 }, (_, i) => code.readUInt32LE(i * 4));
  assert.deepEqual(words, [0xe3500004, 0x03a01000, 0x12801001, 0xe0811005, 0xe3510004, 0xc3a01004, 0xe1c11fc1, 0xe2511001, 0x43a01004, 0xe12fff1e]);
  const up = [4];
  for (let i = 0; i < 5; i++) up.push(wheel(up.at(-1), 1));
  assert.deepEqual(up, [4, 0, 1, 2, 3, 3]);
  const down = [3];
  for (let i = 0; i < 5; i++) down.push(wheel(down.at(-1), -1));
  assert.deepEqual(down, [3, 2, 1, 0, 4, 4]);
  assert.equal(wheel(0, -9), 4);
  assert.equal(wheel(4, 9), 3);
});

test("both BLECH sets carry the patch", () => {
  assert.ok(read("data/patches/blech.json").patches.includes("data/patches/beat-eighth.json"));
  assert.ok(read("data/patches/blech-synth.json").patches.includes("data/patches/beat-eighth-synth.json"));
});

test("the app takes BEAT 4 and calls it 8tel", () => {
  const beat = pattern.fields.find(f => f.id === "pattern.beat");
  assert.deepEqual(beat.range, [0, 4]);
  assert.equal(converter("beat").format(4), "8tel");
  assert.equal(converter("beat").format(0), "16tel");
});

test("the app shows BEAT in the order of the page, the stored numbers stay", () => {
  const beat = converter("beat");
  assert.deepEqual(beat.choices.map(c => [c.raw, c.label]), [[4, "8tel"], [0, "16tel"], [1, "32tel"], [2, "8tel-Triolen"], [3, "16tel-Triolen"]]);
  for (const raw of [0, 1, 2, 3, 4]) assert.equal(beat.toRaw(raw), raw);
  assert.deepEqual(beat.domain, [0, 4]);
});
