import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { PATCH_FORMAT, fromHex } from "../src/patch.mjs";
import { emuPython } from "./support/emu.mjs";

// Korg's DSP sender goes on in ds_send after its push {fp, lr} (tools/patch/dsp_sender.py, docs/messungen/2026-11-29-dsp-sender.md).
const read = path => JSON.parse(readFileSync(new URL(`../${path}`, import.meta.url), "utf8"));
const file = addr => addr - 0xc0000000 + 0x100;
const CODE = 0xc01dc000;
const CODE_END = 0xc01dc300;

for (const [name, path, builds, site] of [
  ["red", "data/patches/dsp-sender.json", ["hacktribe", "stock"], 0xc00146b8],
  ["blue", "data/patches/dsp-sender-synth.json", ["synth"], 0xc000ff74],
]) {
  const patch = read(path);

  test(`the ${name} patch branches from Korg's sender to ds_send`, () => {
    assert.equal(patch.format, PATCH_FORMAT);
    assert.equal(patch.id, "dsp-sender");
    assert.deepEqual(patch.builds, builds);
    assert.deepEqual(patch.ram, []);
    assert.equal(patch.changes[0].file, file(CODE));
    assert.ok(CODE + fromHex(patch.changes[0].bytes).length <= CODE_END, "in its room behind the runtime's third code area");
    assert.equal(patch.changes[1].file, file(site));
    const bytes = fromHex(patch.changes[1].bytes);
    const word = new DataView(bytes.buffer, bytes.byteOffset, 4).getUint32(0, true);
    assert.equal(word >>> 24, 0xea, "b");
    const target = (site + 8 + (((word & 0xffffff) << 8) >> 6)) >>> 0;
    assert.ok(target >= CODE && target < CODE_END);
    assert.deepEqual(patch.hooks.map(h => [Number(h.site), h.chain, h.position]), [[site, "dsp-send", "replace"]]);
    assert.deepEqual(patch.startPhase.map(s => s.file).sort((a, b) => a - b), [file(site), file(CODE)].sort((a, b) => a - b));
  });
}

test("both BLECH sets carry the patch", () => {
  assert.ok(read("data/patches/blech.json").patches.includes("data/patches/dsp-sender.json"));
  assert.ok(read("data/patches/blech-synth.json").patches.includes("data/patches/dsp-sender-synth.json"));
});

test("ds_send makes Korg's reads and writes, and the patch files are what the builder makes", () => {
  const cwd = fileURLToPath(new URL("../tools/patch/", import.meta.url));
  const result = spawnSync(emuPython(), ["-m", "unittest", "test_dsp_sender"], { cwd, encoding: "utf8", timeout: 60000 });
  assert.ifError(result.error);
  assert.equal(result.status, 0, result.stdout + result.stderr);
});
