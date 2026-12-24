import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { PATCH_FORMAT, fromHex } from "../src/patch.mjs";

// Build Mode (docs/hintergrund/build-mode.md): this patch only holds its state and the mark that it is there; the code is
// in the runtime and in the sample swap.
const text = path => readFileSync(new URL(`../${path}`, import.meta.url), "utf8");
const PATCH = JSON.parse(text("data/patches/build-mode.json"));
const SET = JSON.parse(text("data/patches/blech.json"));
const BLOCK = 0xc018fcd0;
const FILE = address => address - 0xc0000000 + 0x100;

test("the build-mode patch writes its mark and nothing else, on both red builds", () => {
  assert.equal(PATCH.format, PATCH_FORMAT);
  assert.equal(PATCH.id, "build-mode");
  assert.deepEqual(PATCH.builds, ["hacktribe", "stock"]);
  assert.equal(PATCH.changes.length, 1);
  assert.equal(PATCH.changes[0].file, FILE(BLOCK + 0xfc));
  assert.equal(Buffer.from(fromHex(PATCH.changes[0].bytes)).readUInt32LE(0), 0x424d3136);
});

test("its state block ends where the mark starts", () => {
  assert.deepEqual(PATCH.ram.map(r => [Number(r.at), r.length]), [[BLOCK, 0xfc]]);
});

test("the BLECH set has it behind the runtime, the blue's set has it not", () => {
  assert.equal(SET.patches[SET.patches.indexOf("data/patches/script-runtime-stock.json") + 1], "data/patches/build-mode.json");
  assert.ok(!text("data/patches/blech-synth.json").includes("build-mode"));
});

test("the marks bld_present reads are the first words of the sample swap and the pattern switch", () => {
  const spec = text("tools/patch/build_mode.py");
  for (const [name, path] of [["SWAP_MARK", "data/patches/sample-swap.json"], ["SWITCH_MARK", "data/patches/pattern-switch.json"]]) {
    const address = Number(spec.match(new RegExp(`^${name} = (0x[0-9A-F]+)`, "m"))[1]);
    const change = JSON.parse(text(path)).changes.find(c => c.file === FILE(address));
    assert.ok(change && !change.bytes.startsWith("ffffffff"), name);
  }
});
