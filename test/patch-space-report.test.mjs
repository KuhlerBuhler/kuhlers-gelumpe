import { test } from "node:test";
import assert from "node:assert/strict";
import {
  analyse, branchTarget, builderConstants, builderWindows, categoryOf, codeSurface, flashRecords, maskWord, packGaps, renderReport,
  repeatedRuns, subtract, union,
} from "../tools/patch-space-report.mjs";

import "./support/runtime.mjs";

const size = list => list.reduce((n, a) => n + a.end - a.start, 0);

test("intervals: union merges, subtract leaves what nothing covers", () => {
  assert.deepEqual(union([{ start: 8, end: 12 }, { start: 0, end: 4 }, { start: 4, end: 6 }]), [{ start: 0, end: 6 }, { start: 8, end: 12 }]);
  assert.deepEqual(subtract([{ start: 0, end: 100 }], [{ start: 10, end: 20 }, { start: 15, end: 30 }, { start: 90, end: 120 }]),
    [{ start: 0, end: 10 }, { start: 30, end: 90 }]);
});

test("ARM words are masked like tools/patch/fwmap.py: branch offsets, pc-relative loads, pointers", () => {
  assert.equal(maskWord(0xEB000010), maskWord(0xEB0FFFF0), "two BL");
  assert.notEqual(maskWord(0xEB000010), maskWord(0xEA000010), "BL is not B");
  assert.equal(maskWord(0xE59F0010), maskWord(0xE51F0F00), "ldr r0, [pc, #x]");
  assert.equal(maskWord(0xC0180000), maskWord(0xC276F000), "pointers");
  assert.equal(maskWord(0xE3A00001), 0xE3A00001, "anything else stays");
  assert.equal(branchTarget(0xEB000000, 0xC0180000), 0xC0180008);
  assert.equal(branchTarget(0xEAFFFFFE, 0xC0180000), 0xC0180000, "b .");
  assert.equal(branchTarget(0xE3A00001, 0xC0180000), null);
});

test("builder constants: literals, names and a sum; windows only inside the image", () => {
  const values = builderConstants("CODE_AT = 0xC018A000   # x\nCODE_END = 0xC018A800\nSTATE = CODE_END + 0x700\nA, A_END = 0xC0188800, 0xC0188A00\n");
  assert.equal(values.get("CODE_END"), 0xC018A800);
  assert.equal(values.get("STATE"), 0xC018AF00);
  assert.equal(values.get("A_END"), 0xC0188A00);
  const dice = builderWindows().find(w => w.file === "tools/patch/dice.py" && w.name === "CODE_AT");
  assert.deepEqual([dice.start, dice.end], [0xC018A000, 0xC018A800]);
});

test("a gap grows by moving the movable blocks at its edges into other gaps", () => {
  const free = [{ start: 0, end: 100 }];
  const blocks = [{ id: 1, start: 10, end: 20 }, { id: 2, start: 40, end: 48 }, { id: 3, start: 48, end: 60 }, { id: 4, start: 80, end: 84 }];
  const { room, moves } = packGaps(free, blocks, b => b.id !== 2);
  // 60..80 loses block 4 (into 0..10) and block 3 (into 20..40), then stops at block 2
  assert.deepEqual([room.start, room.end], [48, 100]);
  assert.deepEqual(moves.map(m => m.id), [4, 3]);
  const all = packGaps(free, blocks, () => true);
  assert.ok(all.room.end - all.room.start > 52, "with every block movable the gap grows past block 2");
});

test("repeated code: a run of equal masked words at two places, found once", () => {
  const code = Array.from({ length: 20 }, (_, i) => (0xE3A00000 | i) >>> 0);
  const raw = Uint32Array.from([...code, 0, ...code.slice(0, 16).map((w, i) => (i === 3 ? 0xEB000123 : w)), 0xE1A00000]);
  raw[3] = 0xEB000555;
  const regions = { raw, m: Uint32Array.from(raw, maskWord), piece: Int32Array.from(raw, (_, i) => (i <= 20 ? 0 : 1)) };
  const { runs } = repeatedRuns(regions, 8);
  assert.equal(runs.length, 1);
  assert.deepEqual([runs[0].a, runs[0].b, runs[0].n, runs[0].same], [0, 21, 16, false]);
});

test("who pins a block: the app pins, emulator cases, tests and plugin objects tie", () => {
  assert.equal(categoryOf("site/app/start.mjs").hard, true);
  assert.equal(categoryOf("src/firmware.mjs").hard, true);
  assert.equal(categoryOf("data/map/firmware.mjs").hard, true);
  for (const f of ["tools/emu/menu_cases.py", "test/dice-firmware.test.mjs", "data/script/objects.mjs", "data/dev-closed.mjs", "tools/device/doom_probe.py"]) {
    assert.equal(categoryOf(f).hard, false, f);
  }
  assert.ok(flashRecords().length >= 3);
  assert.ok(flashRecords().every(r => !r.inImage), "no flash record of a patch lies in the image");
});

test("every build: written, declared and unclaimed bytes add up to the code surface, and the report renders", () => {
  const results = ["stock", "hacktribe", "synth"].map(build => analyse(build));
  for (const r of results) {
    assert.equal(r.claimedBytes + r.gapBytes, r.freeBytes, r.build);
    assert.equal(size(r.gaps), r.gapBytes, r.build);
    const now = r.largestGap.end - r.largestGap.start;
    assert.ok(r.packing.unpinned.largest.end - r.packing.unpinned.largest.start >= now, `${r.build}: packing never shrinks the largest gap`);
    assert.equal(r.firmware, null, `${r.build}: no firmware given`);
  }
  const md = renderReport(results, { stock: "no firmware", hacktribe: "no firmware", synth: "no firmware" }, "test");
  assert.match(md, /## Hacktribe 2\.02/);
  assert.doesNotMatch(md, /\u2013|\u2014/, "no fancy dashes");
});


test("code surface includes update-guard outside the original free run", () => {
  const layout = { places: { "data/patches/update-guard.json": {
    builds: ["stock", "hacktribe"], code: { at: "0xC014EE00", length: 32, size: 256 },
  } } };
  const surface = codeSurface("stock", layout);
  assert.ok(surface.some(r => r.start <= 0xC014EE00 && 0xC014EF00 <= r.end));
  const result = analyse("stock");
  assert.ok(result.blocks.some(b => b.patch === "update-guard" && b.start === 0xC014EE00));
});

test("layout metadata does not suppress builder window fallback", () => {
  const layout = { places: { "data/patches/dice.json": {
    builds: ["stock"], state: { at: "0xC018AF00", length: 64, size: 64 },
  } } };
  const result = analyse("stock", { layout });
  const dice = result.patches.find(p => p.patch === "dice");
  assert.ok(dice.windowList.some(w => w.file === "tools/patch/dice.py" && w.name === "CODE_AT"));
});

test("irregular builder windows include multipart code and state sizes", () => {
  const windows = builderWindows();
  for (const [file, name, start, end] of [
    ["sample_swap", "TRANSPORT", 0xC01897D0, 0xC0189F00],
    ["sample_swap", "STORE_CODE", 0xC019A400, 0xC019C400],
    ["user_samples", "CODE2", 0xC013A000, 0xC013E000],
    ["user_samples", "STATE", 0xC0133000, 0xC0133100],
    ["voice_refresh", "STATE", 0xC01D7240, 0xC01D7280],
    ["blech_sysex", "CODE3_AT", 0xC0173E90, 0xC0174000],
  ]) {
    const window = windows.find(w => w.file === `tools/patch/${file}.py` && w.name === name);
    assert.deepEqual(window && [window.start, window.end], [start, end], `${file}:${name}`);
  }
});
