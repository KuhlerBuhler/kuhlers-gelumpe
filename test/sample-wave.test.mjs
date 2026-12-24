import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { PATCH_FORMAT, fromHex } from "../src/patch.mjs";
import { CHAINS } from "../data/hooks.mjs";

// The waveform while a sample is cut (docs/messungen/2026-12-24-sample-wellenform.md).
const read = path => JSON.parse(readFileSync(new URL(`../${path}`, import.meta.url), "utf8"));
const PATCH = read("data/patches/sample-wave.json");
const SET = read("data/patches/blech.json");
const HEADER = 0x100;
const IMAGE = 0xc0000000;
const CODE = 0xc01d9000;
const CODE_END = 0xc01da000;
const STATE = 0xc01e4000;
const HOOK = 0xc0083708;             // the frame function's last instruction before it sends the display
const BORROWED = 0xc2780000;         // from here on Build Mode borrows the RAM
const at = change => change.file - HEADER + IMAGE;

test("the sample-wave patch has the v1 format, is for both red builds and copies nothing of the firmware", () => {
  assert.equal(PATCH.format, PATCH_FORMAT);
  assert.equal(PATCH.id, "sample-wave");
  assert.deepEqual(PATCH.builds, ["hacktribe", "stock"]);
  for (const change of PATCH.changes) assert.equal(change.copy, undefined);
});

test("one jump at the end of the frame function goes into its code", () => {
  const [code, hook, ...rest] = PATCH.changes;
  assert.equal(rest.length, 0);
  assert.equal(at(code), CODE);
  const end = CODE + fromHex(code.bytes).length;
  assert.ok(end <= CODE_END);
  assert.equal(at(hook), HOOK);
  const word = Buffer.from(fromHex(hook.bytes)).readUInt32LE(0);
  const target = HOOK + 8 + (((word & 0xffffff) << 8) >> 8) * 4;
  assert.equal(word >>> 24, 0xea);
  assert.ok(target >= CODE && target < end);
});

test("every change lies in a start phase span with a reason, and its memory is declared", () => {
  for (const change of PATCH.changes) {
    const length = fromHex(change.bytes).length;
    const span = PATCH.startPhase.find(s => s.file <= change.file && change.file + length <= s.file + s.length);
    assert.ok(span?.why, change.note);
  }
  assert.deepEqual(PATCH.ram.map(area => [Number(area.at), area.length]), [[STATE, 0x4000]]);
  assert.ok(STATE + 0x4000 <= BORROWED);
});

test("its hook is in the register, before the display is sent, and the BLECH set carries it", () => {
  const stages = CHAINS.frame.map(stage => stage.id);
  assert.deepEqual(PATCH.hooks.map(h => [h.chain, Number(h.site)]), [["frame", HOOK]]);
  assert.ok(CHAINS.frame.find(stage => stage.id === "picture").sites.includes(HOOK));
  assert.ok(stages.indexOf("picture") < stages.indexOf("display-flush"));
  assert.ok(SET.patches.includes("data/patches/sample-wave.json"));
});
