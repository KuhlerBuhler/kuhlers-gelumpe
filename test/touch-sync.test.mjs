import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { PATCH_FORMAT, fromHex } from "../src/patch.mjs";
import { checkHooks } from "../src/hooks.mjs";

// TOUCH BPM SYNC (docs/hintergrund/effekte.md#touch-im-takt). What it does on the firmware: tools/emu/touch_sync_cases.py.
const read = path => JSON.parse(readFileSync(new URL(path, import.meta.url), "utf8"));
const CODE = 0xC01E0900, CODE_END = 0xC01E0C00;
const fileOf = address => address - 0xC0000000 + 0x100;
const BUILDS = [
  ["touch-sync", ["hacktribe", "stock"], 0xC0097F8C, [0xC005F354, 0xC005F518]],
  ["touch-sync-synth", ["synth"], 0xC0085584, [0xC0055E18, 0xC0055FDC]],
];

for (const [name, builds, jump, calls] of BUILDS) {
  test(`${name}: our code, one jump and two calls into it, every hook declared`, () => {
    const patch = read(`../data/patches/${name}.json`);
    assert.equal(patch.format, PATCH_FORMAT);
    assert.equal(patch.id, "touch-sync");
    assert.deepEqual(patch.builds, builds);
    const [code, ...words] = patch.changes;
    const size = fromHex(code.bytes).length;
    assert.equal(code.file, fileOf(CODE));
    assert.ok(CODE + size <= CODE_END, `${size} bytes`);
    assert.deepEqual(words.map(w => w.file), [jump, ...calls].map(fileOf));
    for (const [i, address] of [jump, ...calls].entries()) {
      const word = Buffer.from(fromHex(words[i].bytes)).readUInt32LE(0);
      assert.equal(word >>> 24, address === jump ? 0xea : 0xeb, `0x${address.toString(16)}: a jump stays a jump, a call a call`);
      const target = address + 8 + (((word & 0xffffff) << 8) >> 8) * 4;
      assert.ok(target >= CODE && target < CODE + size, `0x${address.toString(16)} goes into our code`);
    }
    for (const change of patch.changes) assert.match(change.expect, /^[0-9a-f]{64}$/, change.note);
    const res = checkHooks([patch]);
    assert.equal(res.ok, true, res.reasons.join(" "));
  });
}

test("the menu and the patch name the same word for the setting", () => {
  const patch = read("../data/patches/touch-sync.json");
  const menu = readFileSync(new URL("../tools/patch/script_menu.s", import.meta.url), "utf8");
  const setting = Number(menu.match(/\.equ TS_SETTING,\s*(0x[0-9A-Fa-f]+)/)[1]);
  const [{ at, length }] = patch.ram;
  assert.equal(setting, Number(at) + 12);
  assert.ok(setting + 4 <= Number(at) + length);
});
