import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { applyPatches, selectFor } from "../src/patch.mjs";
import { checkRam, checkRamPlacement, declaredAreas, writtenAreas } from "../src/ramspans.mjs";
import * as ramspans from "../src/ramspans.mjs";
import { makeFirmware } from "./helpers.mjs";
import PROTECTED from "../data/protected.mjs";
import { FREE_RUNS, HIGH_RUNS, STOCK_FREE_RUNS, SYNTH_FREE_RUNS, RESERVED, freeRunsOf } from "../data/patch-ram.mjs";
import * as ESX from "../data/patch-ram-esx.mjs";
import { CHAINS as ESX_CHAINS, KILL_SWITCH } from "../data/hooks-esx.mjs";
import { emuPython } from "./support/emu.mjs";

import "./support/runtime.mjs";

const read = path => JSON.parse(readFileSync(new URL(`../${path}`, import.meta.url), "utf8"));
const SET = read("data/patches/blech.json");
const patches = SET.patches.map(read);
const BUILDS = ["hacktribe", "stock"];
const chosen = build => selectFor(patches, build).patches;
const byId = (list, id) => list.find(p => p.id === id);
const clone = value => structuredClone(value);
const hex = n => `0x${n.toString(16).toUpperCase()}`;

const IMAGE = PROTECTED.regions.find(r => r.id === "firmware-image");
const where = { free: [...FREE_RUNS, ...HIGH_RUNS], regions: PROTECTED.regions, window: PROTECTED.ram.window, image: IMAGE };

// On the blue one DSP block serves RESAMPLING and the recording (blue-resampling-dsp-synth).
test("native recording DSP boot data fits both red patch sets, the blue set has its one block for resampling and recording", () => {
  for (const build of BUILDS) {
    const set = chosen(build);
    assert.ok(set.some(patch => patch.id === "native-recording-dsp"), build);
    assert.deepEqual(checkRam(set), [], build);
    assert.deepEqual(checkRamPlacement(set, { ...where, free: [...freeRunsOf(build), ...HIGH_RUNS] }), [], build);
  }
  const synth = read("data/patches/blech-synth.json").patches.map(read);
  assert.deepEqual(synth.filter(patch => patch.dspRam?.some(area => area.at === "0x01F12000")).map(patch => patch.id), ["blue-resampling-dsp"]);
  assert.deepEqual(checkRam(synth), []);
});

const dspArea = (at, length, extra = {}) => ({ at: hex(at), length, what: "DSP buffer", source: "test:BUFFER", ...extra });
const dspPatch = (id, areas) => ({ id, changes: [], dspRam: areas });
const checkDsp = patches => {
  assert.equal(typeof ramspans.checkDspRam, "function", "DSP RAM validation is available");
  return ramspans.checkDspRam(patches);
};

test("DSP RAM accepts measured free SDRAM and keeps the ARM namespace separate", () => {
  const dsp = dspPatch("ifx", [dspArea(0x01F12000, 0x3000)]);
  assert.deepEqual(checkDsp([dsp]), []);
  for (const id of ["__proto__", "constructor", "toString"]) assert.deepEqual(checkDsp([dspPatch(id, dsp.dspRam)]), []);
  assert.deepEqual(checkDsp([dspPatch("lower", [dspArea(0x01C82000, 0x1000)])]), []);
  assert.deepEqual(checkRam([{ ...dsp, ram: [dspArea(0x01F12000, 0x3000)] }]), []);
  assert.match(checkRamPlacement([{ ...dsp, ram: dsp.dspRam }], where).join(), /outside the RAM window/);
});

test("DSP RAM refuses overlapping owners and accepts adjacent reservations", () => {
  const a = dspPatch("a", [dspArea(0x01F12000, 16)]);
  assert.match(checkDsp([a, dspPatch("b", [dspArea(0x01F1200F, 16)])]).join(), /a:.*overlaps b:/);
  assert.deepEqual(checkDsp([a, dspPatch("b", [dspArea(0x01F12010, 16)])]), []);
  assert.match(checkDsp([dspPatch("a", [dspArea(0x01F12000, 16), dspArea(0x01F12000, 16)])]).join(), /overlaps/);
});

test("DSP RAM blocks original programs, heaps, unknown RAM and partial free-run claims", () => {
  for (const [at, length, reason] of [
    [0xFFA0141A, 4, /protected.*program/],
    [0x01F11000, 16, /protected.*program/],
    [0x01D00000, 16, /protected.*heap/],
    [0xFF904600, 16, /protected/],
    [0xC0182000, 16, /no measured DSP free run/],
    [0x02100000, 16, /no measured DSP free run/],
    [0x01C81FFF, 2, /no measured DSP free run/],
    [0x01FFFFF0, 17, /no measured DSP free run/],
  ]) assert.match(checkDsp([dspPatch("new", [dspArea(at, length)])]).join(), reason, hex(at));
});

test("DSP RAM protects existing tube and stage2 state without claiming the stage2 gaps", () => {
  for (const id of ["tube-curve", "tube-curve-synth"]) {
    assert.deepEqual(checkDsp([{ id }]), []);
    assert.match(checkDsp([{ id }, dspPatch("new", [dspArea(0xFF803FD0, 4)])]).join(), new RegExp(`${id}:.*overlaps new:|new:.*overlaps ${id}:`));
  }
  const stage2 = { id: "stage2-memory" };
  for (const at of [0xFF906320, 0xFF9074D4, 0xFF90740C]) {
    assert.match(checkDsp([stage2, dspPatch("new", [dspArea(at, 4)])]).join(), /stage2-memory:.*overlaps new:|new:.*overlaps stage2-memory:/, hex(at));
  }
  assert.doesNotMatch(checkDsp([stage2, dspPatch("new", [dspArea(0xFF9063A4, 4)])]).join(), /stage2-memory:.*overlaps new:|new:.*overlaps stage2-memory:/);
});

test("DSP RAM metadata rejects malformed collections, addresses, lengths and provenance", () => {
  for (const value of [null, {}, "area", 4]) assert.match(checkDsp([dspPatch("bad", value)]).join(), /dspRam.*array/);
  const invalid = [
    null, {}, dspArea(0x01F12000, 0), dspArea(0x01F12000, -1), dspArea(0x01F12000, 1.5),
    dspArea(0x01F12000, Number.MAX_SAFE_INTEGER), dspArea(0xFFFFFFFF, 2),
    dspArea(0x100000000, 1), dspArea(0x01F12000, 4, { at: 0x01F12000 }),
    dspArea(0x01F12000, 4, { what: "" }), dspArea(0x01F12000, 4, { source: "" }),
    dspArea(0x01F12000, 4, { source: "no symbol" }),
  ];
  for (const entry of invalid) assert.match(checkDsp([dspPatch("bad", [entry])]).join(), /bad:.*dspRam/);
});

test("applyPatches refuses invalid DSP reservations before returning a patched image", async () => {
  const vsb = await makeFirmware();
  const patch = {
    format: "gelumpe-patch", version: 1, id: "dsp-test",
    changes: [{ field: "splash", bytes: "00".repeat(1024) }],
    dspRam: [dspArea(0xFFA0141A, 4)],
  };
  const refused = await applyPatches(vsb, [patch]);
  assert.equal(refused.ok, false);
  assert.equal(refused.bytes, undefined);
  assert.match(refused.reasons.join(), /DSP.*protected|protected.*program/);
  const accepted = await applyPatches(vsb, [{ ...patch, dspRam: [dspArea(0x01F12000, 0x3000)] }]);
  assert.equal(accepted.ok, true, accepted.reasons.join());
});

test("Data Utility group state has its own area after the sample editor on every build", () => {
  for (const build of ["hacktribe", "stock", "synth"]) {
    const set = build === "synth" ? read("data/patches/blech-synth.json").patches.map(read) : chosen(build);
    const runtime = set.find(p => p.id.startsWith("script-runtime"));
    const groups = runtime.ram.filter(a => a.source === "tools/patch/script_du_groups.s:DUG_ACTIVE");
    assert.equal(groups.length, 1, build);
    assert.equal(Number(groups[0].at), 0xC018F5F0, build);
    assert.equal(groups[0].length, 64, build);   // the whole slot of the groups, the preview's slot follows
    assert.ok(Number(groups[0].at) + groups[0].length <= 0xC018FF00, build);
    assert.deepEqual(checkRam(set), [], build);
    const intruder = { id: "overlap-test", ram: [{ ...groups[0], length: 1 }] };
    assert.match(checkRam([...set, intruder]).join(), /overlaps/, build);
  }
});

test("the sample swap's code fills the room between the SysEx buffer and its file area on red, which the synth leaves free", () => {
  for (const build of ["hacktribe", "stock", "synth"]) {
    const set = build === "synth" ? read("data/patches/blech-synth.json").patches.map(read) : chosen(build);
    const claim = (at, length) => ({ id: "new-area", changes: [], ram: [{ at: hex(at), length, what: "test", source: "test:capacity" }] });
    if (build === "synth") {
      assert.deepEqual(checkRam([...set, claim(0xc019a400, 0xc019f000 - 0xc019a400)]), [], build);
      assert.deepEqual(checkRamPlacement([...set, claim(0xc019a400, 0xc019f000 - 0xc019a400)], { ...where, free: SYNTH_FREE_RUNS }), [], build);
    }
    if (build !== "synth") for (const at of [0xc019a400, 0xc019c400, 0xc019dfff, 0xc019e000, 0xc019efff])
      assert.match(checkRam([...set, claim(at, 1)]).join(), /sample-swap.*overlaps|overlaps sample-swap/, build);
    for (const at of [0xc019a3ff, 0xc019f000]) assert.match(checkRam([...set, claim(at, 1)]).join(), /blech-sysex.*overlaps|overlaps blech-sysex/, build);
  }
});

test("the runtime has 4.5 KiB of code room left, a second code section, and a RAM slot of its own for the DATA UTILITY groups and the IMPORT SAMPLE preview", () => {
  const sets = { hacktribe: chosen("hacktribe"), stock: chosen("stock"), synth: read("data/patches/blech-synth.json").patches.map(read) };
  for (const [build, set] of Object.entries(sets)) {
    const ram = byId(set, "script-runtime").ram;
    const area = source => ram.find(entry => entry.source === `tools/patch/script_hooks.py:${source}`);
    // 12 KiB when MORE4 began at 0xC0149400; Hacktribe's groove table moved it to 0xC014B400, and the import preview and the
    // DATA UTILITY groups, which the second section was made room for, take about 3 KiB of MORE3 between them (10,068 bytes
    // left on red with both); "Working..." and the plugin list read by folder entry take about 850 more (9,040 left on red); the
    // second section has only about 400 bytes left on red, so the next big feature needs a new area; the FX SLOT request
    // (fx_slot_request in fx_card.s and the vector word it fills) takes about 500 more (8,540 left on red and stock); DRAW WAVE
    // takes about 2,500 (6,020 left on Hacktribe and red with both); its OSC EDIT brightness and random wave take about 920 more
    // (5,096 left on Hacktribe and red); its touch order and random state take about 80 more (4,628 left on Hacktribe and red with the boot menu taking any VSB name)
    assert.ok(area("LANG").length >= 4.5 * 1024, `${build}: MORE3 keeps 4.5 KiB free`);
    assert.ok(area("MORE4_END").length > 0, `${build}: the second code section has room left`);
    const dug = ram.find(entry => entry.source === "tools/patch/script_du_groups.s:DUG_ACTIVE");   // the groups took their slot
    const preview = ram.find(entry => ["tools/patch/script_preview.s:PV_STATE", "tools/patch/script_resample.s:RS_STATE"].includes(entry.source));   // the preview (synth: RESAMPLING) took its slot
    assert.ok(parseInt(dug.at, 16) + dug.length <= parseInt(preview.at, 16), `${build}: the two slots do not overlap`);
  }
});

test("the synth set keeps its code and declared state inside the measured free image run", () => {
  const synth = read("data/patches/blech-synth.json").patches.map(read);
  assert.deepEqual(selectFor(synth, "synth").reasons, []);
  assert.deepEqual(checkRam(synth), []);
  assert.deepEqual(checkDsp(synth), []);
  assert.deepEqual(checkRamPlacement(synth, { ...where, free: SYNTH_FREE_RUNS }), []);
});

// The start image editor's state and buffers where they first were (tools/patch/splash_editor.py before 2026-10-15):
// 4 KiB at 0xC01A4000, over the picture and the code of the power-off patch at 0xC01A4A00. Same layout, 0x22000 higher up today.
const OLD_START_EDITOR = [
  { at: "0xC01A4000", length: 0x100, what: "STATE", source: "tools/patch/splash_editor.py:STATE" },
  { at: "0xC01A4100", length: 0x420, what: "RECBUF", source: "tools/patch/splash_editor.py:RECBUF" },
  { at: "0xC01A4520", length: 0x400, what: "ACTIVE", source: "tools/patch/splash_editor.py:ACTIVE" },
  { at: "0xC01A4920", length: 0x400, what: "EDIT", source: "tools/patch/splash_editor.py:EDIT" },
  { at: "0xC01A4D20", length: 0x2E0, what: "FIL", source: "tools/patch/splash_editor.py:FIL" },
];

/** A reserved area as a patch of its own, so the set's overlap check also guards it. */
const reservedPatch = (r, source = "data/patch-ram.mjs:RESERVED") => ({ id: `reserved:${r.id}`, ram: [{ at: hex(r.start), length: r.end - r.start, what: r.what, source }] });

test("a patch that takes RAM of Doom's loader is refused, in every part of its area", () => {
  const loader = byId(patches, "doom-loader");
  const { own } = declaredAreas(loader);
  const code = loader.changes.find(c => c.file === 0xC017CC00 - 0xC0000000 + 0x100).bytes.length / 2;
  assert.deepEqual(own.map(a => [a.start, a.end]), [[0xC017CC00 + code, 0xC017DC00], [0xC017DC00, 0xC017F000], [0xC017F000, 0xC0180000]]);
  assert.ok(checkRam([loader, { id: "intruder", ram: [{ at: "0xC017CC10", length: 16, what: "test", source: "x:Y" }] }]).join().includes("overlaps doom-loader"), "its code is held by its written bytes");
  for (const area of own) {
    const intruder = { id: "intruder", ram: [{ at: hex(area.start + 0x10), length: 0x100, what: "test", source: "data/patch-ram.mjs:RESERVED" }] };
    assert.match(checkRam([loader, intruder]).join(), /(intruder: .* overlaps doom-loader: )|(doom-loader: .* overlaps intruder: )/);
  }
  assert.deepEqual(RESERVED, [], "nothing is reserved outside the set any more");
});

function withOldStartEditor(list) {
  const copy = clone(list);
  byId(copy, "splash-editor").ram = clone(OLD_START_EDITOR);
  return copy;
}

test("every patch of the BLECH set declares its RAM, and every entry names where its size comes from", () => {
  for (const patch of patches) {
    assert.ok(Array.isArray(patch.ram), `${patch.id} has no ram list (an empty one says it needs none)`);
    const { own, shares } = declaredAreas(patch);
    for (const entry of [...(patch.ram ?? []), ...(patch.shares ?? [])]) {
      const [file, symbol] = String(entry.source).split(":");
      assert.match(entry.what ?? "", /\S/, `${patch.id}: an entry without what`);
      const text = readFileSync(new URL(`../${file}`, import.meta.url), "utf8");
      assert.match(text, new RegExp(`\\b${symbol}\\b`), `${patch.id}: ${entry.source} does not name a symbol of ${file}`);
    }
    for (const share of shares) assert.ok(patches.some(p => p.id === share.with), `${patch.id}: shares with ${share.with}, not in the set`);
    assert.equal(own.length, patch.ram.length);
  }
  assert.deepEqual(patches.filter(p => p.ram.length).map(p => p.id).sort(), ["blech-sysex", "blech-sysex", "dice", "doom-loader", "grooves-scales", "last-pattern", "load-bar", "mfx-switch", "note-assistant", "pad-colors", "pattern-switch", "power-off", "preset-tables", "preset-tables", "sample-errors", "sample-swap", "script-runtime", "script-runtime", "splash-editor", "stereo-pad", "tap-motion", "voice-refresh"]);
});

for (const build of BUILDS) {
  test(`no two patches of the BLECH set overlap in written bytes or declared RAM (${build})`, () => {
    const set = chosen(build);
    assert.deepEqual(checkDsp(set), [], "DSP reservations");
    assert.ok(set.length >= 9, "the set picks a variant of every patch");
    assert.deepEqual(checkRam(set), []);
  });

  test(`no patch of the set writes or keeps RAM in an area reserved for something outside the set (${build})`, () => {
    assert.deepEqual(checkRam([...chosen(build), ...RESERVED.map(reservedPatch)]), []);
  });

  test(`every declared area lies in a free run of the image or clear of protected RAM (${build})`, () => {
    assert.deepEqual(checkRamPlacement(chosen(build), { ...where, free: [...freeRunsOf(build), ...HIGH_RUNS] }), []);
  });
}

test("the free runs lie in the image and touch no protected region but the image itself", () => {
  for (const run of [...FREE_RUNS, ...STOCK_FREE_RUNS]) {
    assert.ok(IMAGE.start <= run.start && run.end <= IMAGE.end, `${hex(run.start)} lies in the image`);
    for (const region of PROTECTED.regions.filter(r => r.space === "ram" && r.id !== IMAGE.id)) {
      assert.ok(run.end <= region.start || region.end <= run.start, `${hex(run.start)}..${hex(run.end)} overlaps ${region.id}`);
    }
  }
});

test("the high runs lie behind the image and the stacks, in the measured RAM window, and touch no protected region", () => {
  for (const run of HIGH_RUNS) {
    assert.ok(run.start >= IMAGE.end && run.end <= PROTECTED.ram.window.start + 0x4000000, `${hex(run.start)}..${hex(run.end)}`);
    for (const region of PROTECTED.regions.filter(r => r.space === "ram")) {
      assert.ok(run.end <= region.start || region.end <= run.start, `${hex(run.start)}..${hex(run.end)} overlaps ${region.id}`);
    }
  }
});

test("the declared areas are the ones the docs name: the editor's 4 KiB, the plugin pool, the card work area", () => {
  const area = (id, at) => declaredAreas(byId(patches, id)).own.find(a => a.start === at);
  assert.equal(area("splash-editor", 0xC0182000).end, 0xC0182100);
  assert.equal(declaredAreas(byId(patches, "splash-editor")).own.at(-1).end, 0xC0183000);
  assert.equal(area("script-runtime", 0xC276F000).end - 0xC276F000, 131072, "pool above the image, between the sample swap's areas");
  assert.equal(declaredAreas(byId(patches, "script-runtime")).own.some(a => a.start < 0xC01F7000 && a.end > 0xC01D7000), false,
    "the pool's old place in the image is free for code");
  assert.equal(area("script-runtime", 0xC01F7000).end, 0xC01F8000, "card work area");
  assert.equal(area("script-runtime", 0xC01F8000).end, 0xC01FFFF0, "block buffer ends where the free run ends");
});

test("a start editor at its old address overlaps the power-off patch, and the check says so", () => {
  const set = withOldStartEditor(chosen("hacktribe"));
  const reasons = checkRam(set);
  assert.ok(reasons.length >= 3, reasons.join("\n"));
  assert.ok(reasons.some(r => /splash-editor: (EDIT|FIL|RECBUF) .* overlaps power-off: .*power-off picture/.test(r)), reasons.join("\n"));
  assert.ok(reasons.some(r => /splash-editor: FIL .* overlaps (mfx-switch|power-off): /.test(r)), reasons.join("\n"));
  // the load bar reads the editor's open flag: with the editor moved, that word lies outside its areas
  for (const r of reasons) assert.match(r, /overlaps|load-bar: .* lies in no area that splash-editor declares/);
  assert.deepEqual(checkRam(chosen("hacktribe")), [], "the set as it is passes");
});

test("applyPatches refuses the BLECH set with the start editor at its old address", { skip: process.env.E2_VSB ? false : "set E2_VSB" }, async () => {
  const vsb = new Uint8Array(readFileSync(process.env.E2_VSB));
  const good = await applyPatches(vsb, patches);
  assert.equal(good.ok, true, good.reasons.join(" "));
  const bad = await applyPatches(vsb, withOldStartEditor(patches));
  assert.equal(bad.ok, false);
  assert.ok(bad.reasons.some(r => /overlaps power-off/.test(r)), bad.reasons.join("\n"));
});

test("the rules: own areas, written bytes and shares", () => {
  const A = { format: "gelumpe-patch", version: 1, id: "a", changes: [{ file: 0x1a2100 + 0x100, bytes: "00".repeat(16), note: "code" }] };
  const B = { format: "gelumpe-patch", version: 1, id: "b", changes: [{ file: 0x1b0000, bytes: "00".repeat(16) }] };
  const area = (at, length, what = "buffer") => ({ at: hex(at), length, what, source: "x:Y" });
  assert.deepEqual(writtenAreas(A), [{ patch: "a", start: 0xC01A2100, end: 0xC01A2110, what: "code" }]);
  assert.deepEqual(checkRam([A, B]), []);
  assert.match(checkRam([{ ...A, ram: [area(0xC01A2108, 16)] }, B]).join(), /a: buffer .* overlaps a: code/, "a patch's own buffer over its own code");
  assert.match(checkRam([{ ...A, ram: [area(0xC01AFF08, 4)] }, B]).join(), /a: buffer .* overlaps b: change/, "over another patch's bytes");
  assert.match(checkRam([{ ...A, ram: [area(0xC0182000, 16)] }, { ...B, ram: [area(0xC018200F, 16)] }]).join(), /overlaps/, "two buffers share a byte");
  assert.deepEqual(checkRam([{ ...A, ram: [area(0xC0182000, 16)] }, { ...B, ram: [area(0xC0182010, 16)] }]), [], "next to each other is fine");
  const owner = { ...A, ram: [area(0xC0182000, 64)] };
  const word = (at, owner_ = "a") => ({ ...B, shares: [{ ...area(at, 4, "word"), with: owner_ }] });
  assert.deepEqual(checkRam([owner, word(0xC0182010)]), [], "a share inside the owner's area");
  assert.match(checkRam([owner, word(0xC0182040)]).join(), /lies in no area that a declares/, "a share past the area");
  assert.deepEqual(checkRam([word(0xC0182010, "c")]), [], "the owner is not applied: nobody keeps the word, a patch may go in without it");
  assert.match(checkRam([owner, word(0xC0182010, "c")]).join(), /overlaps a: buffer/, "a word of an absent owner over another patch's area");
  assert.match(checkRam([{ ...owner, shares: [{ ...area(0xC0182010, 4), with: "a" }] }]).join(), /not another patch/, "a patch cannot share with itself");
  assert.match(checkRam([{ ...A, ram: [{ at: 12, length: 4 }] }]).join(), /needs at as a hex string/, "a malformed entry is a reason, not a throw");
});

test("placement: erased runs of the image, the RAM window and protected regions", () => {
  const only = (at, length) => [{ format: "gelumpe-patch", version: 1, id: "p", changes: [], ram: [{ at: hex(at), length, what: "area", source: "x:Y" }] }];
  const reasons = (at, length) => checkRamPlacement(only(at, length), where);
  assert.deepEqual(reasons(0xC01A5C00, 0x40), [], "in the big run");
  assert.deepEqual(reasons(0xC0180F00, 0x40), [], "in the run before it");
  assert.match(reasons(0xC0100000, 16).join(), /firmware image but not in one free run/, "over firmware code");
  assert.match(reasons(0xC01A1000, 16).join(), /firmware image but not in one free run/, "Hacktribe code between the runs");
  assert.match(reasons(0xC0170800, 16).join(), /firmware image but not in one free run/, "the SysEx hook");
  assert.match(reasons(0xC01FFFE0, 0x20).join(), /firmware image but not in one free run/, "past the end of the run");
  // the block buffer when the store read 0x4000 bytes into its second image: 0xC01F8000 + 0x8000 is 16 bytes too long
  assert.match(reasons(0xC01F8000, 0x8000).join(), /firmware image but not in one free run/);
  assert.deepEqual(reasons(0xC01F8000, 0x7FF0), []);
  assert.match(reasons(0xC06A3000, 16).join(), /protected region heap/);
  assert.match(reasons(0xC0D3A940, 16).join(), /protected region work-buffer/);
  assert.match(reasons(0xC0200000, 16).join(), /protected region/, "just behind the image");
  assert.match(reasons(0xC8000000, 16).join(), /outside the RAM window/);
  assert.deepEqual(reasons(0xC2800000, 16), [], "behind the interrupt stack, measured unused");
  assert.match(reasons(0xC5000000, 16).join(), /in no free run/, "RAM nobody has explained stays blocked");
});

test("with your own firmware every declared area in the image is erased in the base", { skip: process.env.E2_VSB ? false : "set E2_VSB" }, () => {
  const bases = [["hacktribe", process.env.E2_VSB], ["stock", process.env.E2_STOCK_VSB]].filter(([, path]) => path);
  for (const [build, path] of bases) {
    const vsb = new Uint8Array(readFileSync(path));
    for (const patch of chosen(build)) {
      for (const area of declaredAreas(patch).own) {
        const at = area.start - 0xC0000000 + 0x100;
        assert.ok(vsb.subarray(at, at + area.end - area.start).every(b => b === 0xff), `${build}: ${patch.id} ${area.what} ${hex(area.start)} is not FF in your firmware`);
      }
    }
  }
});

// ---- the ESX-1's OS (builds ["esx"]): its image, its RAM and its regions in data/patch-ram-esx.mjs --------------------------
const esxWhere = { free: [...ESX.FREE_RUNS, ...ESX.HIGH_RUNS], regions: ESX.REGIONS, window: ESX.WINDOW, image: ESX.IMAGE };
const esxArea = (at, length, what = "area") => ({ format: "gelumpe-patch", version: 1, id: "p", builds: ["esx"], changes: [],
  ram: [{ at: hex(at), length, what, source: "x:Y" }] });

test("a change of a patch of the ESX-1 lands where the bootloader loads the .BSS, its head first in the file", () => {
  const P = { format: "gelumpe-patch", version: 1, id: "e", builds: ["esx"], changes: [
    { file: 0x20, bytes: "0009", note: "first" }, { file: 0x1FFFF8, bytes: "00000000" },
    { file: 0x150000, copy: { file: 0x1000, length: 8, expect: "00" }, expect: "00" }, { field: "splash", bytes: "00" }] };
  assert.deepEqual(writtenAreas(P), [
    { patch: "e", start: 0x0C080000, end: 0x0C080002, what: "first" },
    { patch: "e", start: 0x0C27FFD8, end: 0x0C27FFDC, what: "change" },
    { patch: "e", start: 0x0C1CFFE0, end: 0x0C1CFFE8, what: "change" },
  ], "a field change has no place on the ESX-1: applyPatches refuses it");
  const own = { ...esxArea(0x0C1CFFE4, 4, "buffer"), id: "q" };
  assert.match(checkRam([P, own]).join(), /q: buffer 0x0C1CFFE4\.\.0x0C1CFFE8 overlaps e: change/, "overlaps as on the Electribe 2");
  assert.deepEqual(checkRam([P, { ...esxArea(0x0C1CFFE8, 4), id: "q" }]), [], "next to it is fine");
  assert.deepEqual(writtenAreas({ ...P, builds: ["stock"] })[0], { patch: "e", start: 0xBFFFFF20, end: 0xBFFFFF22, what: "first" },
    "the same change of an Electribe 2 patch is the VSB's offset");
});

test("placement on the ESX-1: the measured runs take an area, and the message names the region an area hits", () => {
  const reasons = (at, length) => checkRamPlacement([esxArea(at, length)], esxWhere).join("\n");
  assert.deepEqual(ESX.FREE_RUNS.map(r => [r.start, r.end]), [[0x0C1AA3B0, 0x0C27FFDC]], "measured: docs/messungen/2026-12-06-esx-ram-frei.md");
  assert.deepEqual(ESX.HIGH_RUNS.map(r => [r.start, r.end]), [[0x0C280000, 0x0C2CFFE0]]);
  assert.equal(freeRunsOf("esx"), ESX.FREE_RUNS);
  assert.equal(reasons(0x0C1AA3B0, 16), "", "the first bytes behind the pool");
  assert.equal(reasons(0x0C27FFD8, 4), "", "the last word before the compensation word");
  assert.equal(reasons(0x0C280000, 0x4FFE0), "", "all of the high run");
  assert.match(reasons(0x0C27FFD8, 8), /protected region sum-word/, "one word too far");
  assert.match(reasons(0x0C2CFFE0, 4), /p: area 0x0C2CFFE0\.\.0x0C2CFFE4 is in no free run/);
  assert.match(reasons(0x0C2CFFE0, 4), /protected region update-buffer/);
  assert.match(reasons(0x0C300000, 16), /protected region os-sdram 0x0C2D0200\.\.0x0E000000/);
  assert.match(reasons(0x0C0EDA00, 16), /p: area 0x0C0EDA00\.\.0x0C0EDA10 is in the firmware image but not in one free run of it/);
  assert.match(reasons(0x0C0EDA00, 16), /overlaps the protected region os-bss 0x0C0ED9F0\.\.0x0C17A3AF/);
  assert.match(reasons(0x0C180000, 16), /protected region kernel-pool/);
  assert.match(reasons(0x0C0CB69C, 4), /protected region os-content/);
  assert.match(reasons(0x0C27FFDC, 4), /protected region sum-word 0x0C27FFDC\.\.0x0C27FFE0/);
  assert.match(reasons(0x0C27FFF0, 4), /protected region os-head/);
  assert.match(reasons(0x0C1AA3A0, 0x20), /in the firmware image but not in one free run/, "across the pool's end");
  assert.doesNotMatch(reasons(0x0C1AA3A0, 0x20), /protected region os-image/, "the image itself is not named as a region");
  assert.match(reasons(0x0C2D0000, 16), /p: area 0x0C2D0000\.\.0x0C2D0010 is in no free run, RAM nobody has explained stays blocked/);
  assert.match(reasons(0x0C2D0000, 16), /protected region global-block/);
  assert.match(reasons(0x0C01FC20, 4), /protected region bootloader-ram/);
  assert.match(reasons(0x0E000000, 16), /outside the RAM window/);
});

test("the ESX-1's RAM data: every entry has what and evidence, the parts of the image line up and keep apart", () => {
  const entries = [ESX.IMAGE, ESX.HEAD, ESX.CONTENT, ...ESX.OS_RAM, ESX.SUM_WORD, ...ESX.RESERVED, ...ESX.FREE_RUNS, ...ESX.HIGH_RUNS,
    ESX.WINDOW, ...ESX.REGIONS];
  for (const e of entries) {
    assert.ok(Number.isInteger(e.start) && Number.isInteger(e.end) && e.start < e.end, `${e.what}: half open, start before end`);
    assert.match(e.what ?? "", /\S/);
    assert.match(e.evidence ?? "", /\S/, `${e.what}: no evidence`);
    const [file] = e.evidence.split(",");
    assert.ok(existsSync(new URL(`../${file}`, import.meta.url)), `${e.what}: ${file} does not exist`);
    assert.ok(ESX.WINDOW.start <= e.start && e.end <= ESX.WINDOW.end, `${e.what} lies in the SDRAM`);
  }
  for (const r of ESX.REGIONS) {
    assert.deepEqual(Object.keys(r).filter(k => ["id", "space", "deny", "start", "end"].includes(k)).sort(), ["deny", "end", "id", "space", "start"]);
    assert.equal(r.space, "ram");
    assert.ok(["write", "any"].includes(r.deny));
  }
  assert.equal(new Set(ESX.REGIONS.map(r => r.id)).size, ESX.REGIONS.length, "region ids are unique");
  assert.deepEqual([ESX.IMAGE.start, ESX.IMAGE.end - ESX.IMAGE.start], [0x0C080000, 0x200000]);
  assert.deepEqual([ESX.CONTENT.start, ESX.CONTENT.end, ESX.OS_RAM[0].start], [ESX.IMAGE.start, 0x0C0ED9F0, ESX.CONTENT.end]);
  assert.deepEqual([ESX.SUM_WORD.end, ESX.HEAD.start, ESX.HEAD.end, ESX.HEAD.end - ESX.HEAD.start], [ESX.HEAD.start, 0x0C27FFE0, ESX.IMAGE.end, 0x20]);
  assert.deepEqual(ESX.RESERVED, [ESX.SUM_WORD]);
  const clash = (a, b) => a.start < b.end && b.start < a.end;
  const parts = [...ESX.OS_RAM, ...ESX.FREE_RUNS, ...ESX.HIGH_RUNS, ...ESX.RESERVED];
  for (const [i, a] of parts.entries()) for (const b of parts.slice(i + 1)) assert.ok(!clash(a, b), `${a.what} and ${b.what} overlap`);
  for (const run of ESX.FREE_RUNS) assert.ok(ESX.OS_RAM.every(r => !clash(r, run)) && !clash(run, ESX.CONTENT));
});

test("the ESX-1's free runs lie in its image, its high runs behind it in the SDRAM, and they touch no region but the image", () => {
  for (const run of ESX.FREE_RUNS) assert.ok(ESX.IMAGE.start <= run.start && run.end <= ESX.IMAGE.end, `${hex(run.start)} lies in the image`);
  for (const run of ESX.HIGH_RUNS) assert.ok(run.start >= ESX.IMAGE.end && run.end <= ESX.WINDOW.end, `${hex(run.start)}..${hex(run.end)}`);
  for (const run of [...ESX.FREE_RUNS, ...ESX.HIGH_RUNS]) {
    for (const region of ESX.REGIONS.filter(r => r.id !== ESX.IMAGE.id)) {
      assert.ok(run.end <= region.start || region.end <= run.start, `${hex(run.start)}..${hex(run.end)} overlaps ${region.id}`);
    }
  }
});

test("nothing of a patch of the ESX-1 may use the compensation word, as RAM or written", () => {
  const word = ESX.RESERVED.map(r => reservedPatch(r, "data/patch-ram-esx.mjs:RESERVED"));
  assert.match(checkRam([esxArea(0x0C27FFD8, 8), ...word]).join(), /p: area .* overlaps reserved:sum-word/);
  const writes = { format: "gelumpe-patch", version: 1, id: "w", builds: ["esx"], changes: [{ file: 0x1FFFFC, bytes: "00000000" }] };
  assert.match(checkRam([writes, ...word]).join(), /reserved:sum-word: .* overlaps w: change/);
});

test("the ESX-1's patches keep their RAM in its measured runs, and none on the compensation word", () => {
  const esx = readdirSync(new URL("../data/patches/", import.meta.url)).filter(f => f.endsWith("-esx.json")).map(f => read(`data/patches/${f}`));
  for (const patch of esx) assert.deepEqual(patch.builds, ["esx"], patch.id);
  assert.deepEqual(checkRamPlacement(esx, esxWhere), []);
  assert.deepEqual(checkRam([...esx, ...ESX.RESERVED.map(r => reservedPatch(r, "data/patch-ram-esx.mjs:RESERVED"))]), []);
});

test("with your own ESX-1 firmware the free runs lie behind the OS's RAM as its code says, and off the compensation word", { skip: process.env.ESX_FW_DIR ? false : "set ESX_FW_DIR" }, () => {
  const run = spawnSync(emuPython(), [fileURLToPath(new URL("../tools/esx/emu/firmware.py", import.meta.url)), process.env.ESX_FW_DIR], { encoding: "utf8" });
  assert.equal(run.status, 0, run.stderr);
  const { os_ram: ram } = JSON.parse(run.stdout);
  const n = Number;
  assert.deepEqual(ESX.OS_RAM.map(r => [r.start, r.end]), [[n(ram.bss[0][0]), n(ram.bss[1][1])], ram.pool.map(n)], "data/patch-ram-esx.mjs is what your OS clears and hands out");
  assert.equal(n(ram.bss[0][1]), n(ram.bss[1][0]), "the two cleared ranges meet");
  assert.deepEqual(ESX_CHAINS.start.find(s => s.id === "key-init").sites, [n(ram.key_init.word)], "the start hook is your OS's pool word of the key init");
  for (const r of ESX.FREE_RUNS) {
    assert.ok(r.start >= n(ram.pool[1]) && r.end <= ESX.SUM_WORD.start, `${hex(r.start)}..${hex(r.end)} lies behind your OS's RAM and off the sum word`);
  }
  for (const r of ESX.HIGH_RUNS) assert.ok(r.start >= ESX.IMAGE.end, `${hex(r.start)} lies behind the image`);
});

test("with your own ESX-1 firmware every declared area lies in a free run, and the kill word in your .BSS is not armed", { skip: process.env.ESX_FW_DIR ? false : "set ESX_FW_DIR" }, () => {
  // The ESX-1's form of the Electribe 2's "erased in your base": its free runs hold Korg's bytes, not FF, so what has to
  // hold in your .BSS is that the kill word there is not ARMED: a set without the kill switch then runs no hook.
  const dir = process.env.ESX_FW_DIR;
  const bss = new Uint8Array(readFileSync(`${dir}/${readdirSync(dir).find(f => /\.bss$/i.test(f))}`));
  const fileOf = ramAt => ramAt - ESX.IMAGE.start + 0x20;
  const free = [...ESX.FREE_RUNS, ...ESX.HIGH_RUNS];
  const esx = readdirSync(new URL("../data/patches/", import.meta.url)).filter(f => f.endsWith("-esx.json")).map(f => read(`data/patches/${f}`));
  assert.ok(esx.length);
  for (const patch of esx) {
    const { own, shares } = declaredAreas(patch);
    for (const area of [...own, ...shares]) {
      assert.ok(free.some(r => r.start <= area.start && area.end <= r.end), `${patch.id}: ${area.what} ${hex(area.start)} lies in no free run`);
      if (area.start < ESX.IMAGE.end) assert.ok(fileOf(area.end) <= bss.length, `${patch.id}: ${area.what} ${hex(area.start)} lies in your .BSS`);
    }
  }
  const at = fileOf(KILL_SWITCH.word);
  assert.notEqual(new DataView(bss.buffer, bss.byteOffset).getUint32(at), KILL_SWITCH.armed,
    `your .BSS holds ARMED at ${hex(KILL_SWITCH.word)} (file ${hex(at)}): without the kill switch the hooks would act`);
});

test("a share of a patch of the ESX-1 with the kill switch is its kill word and nothing else", () => {
  const asker = (at, length = 4) => ({ id: "h", builds: ["esx"], changes: [], ram: [],
    shares: [{ at, length, with: "kill-switch", what: "kill word", source: "tools/esx/patch/kill_switch.py:KILL_WORD" }] });
  assert.deepEqual(checkRam([asker("0x0C1AA43C")]), []);
  assert.match(checkRam([asker("0x0C1AA440")]).join(), /h: kill word 0x0C1AA440\.\.0x0C1AA444 shares with kill-switch, whose word is 0x0C1AA43C, 4 bytes/);
  assert.match(checkRam([asker("0x0C1AA43C", 8)]).join(), /whose word is 0x0C1AA43C, 4 bytes/);
  assert.deepEqual(checkRam([read("data/patches/kill-switch-esx.json"), asker("0x0C1AA43C")]), [], "with the provider: in its declared word");
  assert.deepEqual(checkRam([{ ...asker("0xC0182010"), builds: ["stock"] }]), [], "an Electribe 2 patch's share is not the ESX-1's");
});

test("writtenAreas strict rejects changes it cannot place", () => {
  const patch = { id: "unknown", changes: [{ file: 42, field: "not-a-field" }] };
  assert.deepEqual(writtenAreas(patch), []);
  assert.throws(() => writtenAreas(patch, { strict: true }), {
    message: "unknown: change at file 42 has no address",
  });
  assert.throws(() => writtenAreas({ id: "missing", changes: [{ bytes: "00" }] }, { strict: true }), /missing: change at file undefined has no address/);
  assert.deepEqual(writtenAreas({ id: "valid", changes: [{ file: 0x100, bytes: "0000" }] }, { strict: true }),
    [{ patch: "valid", start: 0xC0000000, end: 0xC0000002, what: "change" }]);
});

test("the blue resampling tap declares its DSP code and control line, and another patch on them is refused", () => {
  const synth = read("data/patches/blech-synth.json").patches.map(read);
  const tap = byId(synth, "blue-resampling-dsp");
  // CODE .. CODE + PROGRAM_SIZE in tools/patch/blue_resampling_dsp.py: 0x100 of code, then one cache line of control words
  assert.deepEqual(tap.dspRam.map(a => [a.at, a.length]), [["0x01F12000", 0x120]]);
  assert.deepEqual(checkDsp(synth), []);
  for (const [at, length] of [[0x01F12000, 0x3000], [0x01F12100, 4], [0x01F1211F, 1]]) {
    assert.match(checkDsp([...synth, dspPatch("intruder", [dspArea(at, length)])]).join(),
      /blue-resampling-dsp:.*overlaps intruder:|intruder:.*overlaps blue-resampling-dsp:/, hex(at));
  }
  assert.deepEqual(checkDsp([...synth, dspPatch("next", [dspArea(0x01F12120, 16)])]), [], "right behind the control line is free");
});
