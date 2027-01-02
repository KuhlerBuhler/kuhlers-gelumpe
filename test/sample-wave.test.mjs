import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { PATCH_FORMAT, fromHex } from "../src/patch.mjs";
import { CHAINS } from "../data/hooks.mjs";

// The waveform while a sample is cut (docs/messungen/2026-12-24-sample-wellenform.md).
const read = path => JSON.parse(readFileSync(new URL(`../${path}`, import.meta.url), "utf8"));
const PATCH = read("data/patches/sample-wave.json");
const SYNTH = read("data/patches/sample-wave-synth.json");
const SET = read("data/patches/blech.json");
const HEADER = 0x100;
const IMAGE = 0xc0000000;
const CODE = 0xc01d9000;
const CODE_END = 0xc01db000;
const STATE = 0xc01e4000;
const HOOK = 0xc0083708;             // the frame function's last instruction before it sends the display
const SYNTH_HOOK = 0xc0073d0c;       // the same place of the blue
const SYNTH_SAMPLES = 0xc01e8000;    // the blue's sample table starts behind the state
const BORROWED = 0xc2780000;         // from here on Build Mode borrows the RAM
const at = change => change.file - HEADER + IMAGE;

test("the sample-wave patches have the v1 format, are for the red builds and the blue and copy nothing of the firmware", () => {
  assert.deepEqual(PATCH.builds, ["hacktribe", "stock"]);
  assert.deepEqual(SYNTH.builds, ["synth"]);
  for (const patch of [PATCH, SYNTH]) {
    assert.equal(patch.format, PATCH_FORMAT);
    assert.equal(patch.id, "sample-wave");
    for (const change of patch.changes) assert.equal(change.copy, undefined);
  }
});

for (const [name, patch, site] of [["red", PATCH, HOOK], ["blue", SYNTH, SYNTH_HOOK]]) {
  test(`${name}: one jump at the end of the frame function goes into its code`, () => {
    const [code, hook, ...rest] = patch.changes;
    assert.equal(rest.length, 0);
    assert.equal(at(code), CODE);
    const end = CODE + fromHex(code.bytes).length;
    assert.ok(end <= CODE_END);
    assert.equal(at(hook), site);
    const word = Buffer.from(fromHex(hook.bytes)).readUInt32LE(0);
    const target = site + 8 + (((word & 0xffffff) << 8) >> 8) * 4;
    assert.equal(word >>> 24, 0xea);
    assert.ok(target >= CODE && target < end);
  });

  test(`${name}: every change lies in a start phase span with a reason, and its memory is declared`, () => {
    for (const change of patch.changes) {
      const length = fromHex(change.bytes).length;
      const span = patch.startPhase.find(s => s.file <= change.file && change.file + length <= s.file + s.length);
      assert.ok(span?.why, change.note);
    }
    const [area, ...others] = patch.ram;
    assert.equal(others.length, 0);
    assert.equal(Number(area.at), STATE);
    assert.ok(STATE + area.length <= SYNTH_SAMPLES && SYNTH_SAMPLES < BORROWED);
  });

  test(`${name}: its hook is in the register, before the display is sent`, () => {
    const stages = CHAINS.frame.map(stage => stage.id);
    assert.deepEqual(patch.hooks.map(h => [h.chain, Number(h.site)]), [["frame", site]]);
    assert.ok(CHAINS.frame.find(stage => stage.id === "picture").sites.includes(site));
    assert.ok(stages.indexOf("picture") < stages.indexOf("display-flush"));
  });
}

test("both BLECH sets carry it", () => {
  assert.ok(SET.patches.includes("data/patches/sample-wave.json"));
  assert.ok(read("data/patches/blech-synth.json").patches.includes("data/patches/sample-wave-synth.json"));
});
