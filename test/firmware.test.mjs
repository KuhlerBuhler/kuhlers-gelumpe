import { describe, test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";
import { identify, identifyBase, firmwareAdvice, buildOf, hardwareOf, lackOf, firmwareName, esxPart, FEATURES, STOCK_REASON, SYNTH_REASON, ESX_REASON, ESX_MODEL, sha256 } from "../src/firmware.mjs";
import { classify } from "../src/patcher.mjs";
import { withHacktribeRun, makeFirmware, makeEsxPart } from "./helpers.mjs";

// Korg's own build leaves the run Hacktribe puts its code in erased; the stand-in image has it zeroed.
const HACKTRIBE_CODE = 0x170100;
const asStock = bytes => {
  const out = Uint8Array.from(bytes);
  out.fill(0xff, HACKTRIBE_CODE, HACKTRIBE_CODE + 0x40);
  return out;
};

describe("which build a firmware file is", () => {
  test("a file with Hacktribe's code in it is Hacktribe's build and the measured one", async () => {
    const bytes = await makeFirmware();
    assert.equal(buildOf(bytes), "hacktribe");
    const id = await identify(bytes);
    assert.equal(id.known, true, id.reasons.join(" "));
    assert.equal(id.build, "hacktribe");
  });

  test("a file whose presets and menus were edited is still Hacktribe's build", async () => {
    const bytes = await makeFirmware();
    bytes.fill(0x5a, 0xb5030, 0xb5030 + 0x20c);
    assert.equal(buildOf(bytes), "hacktribe");
  });

  test("Korg's own build is told apart, is not the measured one, and the reason says what it lacks", async () => {
    const id = await identify(asStock(await makeFirmware()));
    assert.equal(id.build, "stock");
    assert.equal(id.known, false);
    assert.deepEqual(id.reasons, [STOCK_REASON]);
    assert.match(id.reasons[0], /Original-Firmware/);
    assert.match(id.reasons[0], /0x52 bis 0x57/);
    assert.match(id.reasons[0], /BLECH/);
  });

  test("something that is not a Sampler image has no build", async () => {
    assert.equal((await identify(new Uint8Array(100))).build, null);
    const noPattern = asStock(await makeFirmware());
    noPattern.fill(0, 0xd0058, 0xd0058 + 4);
    const id = await identify(noPattern);
    assert.equal(id.known, false);
    assert.match(id.reasons.join(" "), /Init-Pattern/, "a stock-looking file without the Sampler's own marker is not called Korg's build");
  });

  test("Hacktribe's functions are offered for its build and refused, with the reason, for Korg's", () => {
    assert.deepEqual(FEATURES.hacktribe, { sysex: true, presets: true, patches: true });
    assert.deepEqual(FEATURES.stock, { sysex: false, presets: false, patches: true });
    assert.equal(lackOf("hacktribe"), null);
    assert.equal(lackOf("stock"), STOCK_REASON);
    assert.match(lackOf(null), /nicht erkannt/);
  });
});

describe("the blue Electribe 2 (synth)", () => {
  // The head of a synth file ends its file type in "E2" where the Sampler's has "E2S"; the stand-in has neither.
  const asSynth = async () => {
    const out = Uint8Array.from(await makeFirmware());
    out.set([0x45, 0x32, 0x00], 0x10);
    out.fill(0xff, HACKTRIBE_CODE, HACKTRIBE_CODE + 0x40);
    return out;
  };

  test("a file head of the synth makes it that build, not Korg's Sampler", async () => {
    assert.equal(buildOf(await asSynth()), "synth");
    const hacktribeOnBlue = withHacktribeRun(await makeFirmware());
    hacktribeOnBlue.set([0x45, 0x32, 0x00], 0x10);
    assert.equal(buildOf(hacktribeOnBlue), "hacktribe", "Hacktribe's code with the synth head is Hacktribe, not Korg's blue");
    assert.equal(hardwareOf(hacktribeOnBlue), "blue");
    const alteredBlue = Uint8Array.from(hacktribeOnBlue);
    alteredBlue[0x170100 + 5] ^= 1;
    assert.equal(buildOf(alteredBlue), "synth", "a blue file whose run is neither erased nor Hacktribe's is the blue's, not Hacktribe");
    const sampler = Uint8Array.from(await makeFirmware());
    sampler.set([0x45, 0x32, 0x53], 0x10);
    assert.equal(buildOf(sampler), "hacktribe");
  });

  test("it is not the measured build, and the reason is one line", async () => {
    const id = await identify(await asSynth());
    assert.equal(id.build, "synth");
    assert.equal(id.known, false);
    assert.deepEqual(id.reasons, [SYNTH_REASON]);
    assert.equal(lackOf("synth", "patches"), null);
    assert.equal(lackOf("synth", "sysex"), SYNTH_REASON);
    assert.equal(lackOf("synth", "sysex", { blech: true }), null, "with BLECH the emulator session reads and writes its effect records");
    assert.deepEqual(FEATURES.synth, { sysex: false, presets: false, patches: true });
  });
});

describe("the ESX-1's files", () => {
  test("each of the three files is known by its head and its word sum, in any order", () => {
    for (const kind of ["BFS", "BSS", "BDS"]) {
      assert.deepEqual(esxPart(makeEsxPart(kind)), { kind, model: ESX_MODEL, version: "1.02", sumOk: true }, kind);
    }
    assert.equal(esxPart(makeEsxPart("BSS", { sum: false })).sumOk, false, "a damaged file");
    assert.equal(esxPart(makeEsxPart("BSS", { model: 0x70 })).model, 0x70, "another Electribe's file is told by its model");
    assert.equal(esxPart(new Uint8Array(0x200100)), null, "a VSB is none of them");
    assert.equal(esxPart(makeEsxPart("BSS").subarray(0, 30)), null, "shorter than the head");
    const other = makeEsxPart("BSS");
    other[8] = 0x56;                                         // "VSS ": a type the ESX-1 has not
    assert.equal(esxPart(other), null);
  });

  test("ESX-1 files never reach the editor: lack() refuses them for every function but the patches, whatever lies in them", async () => {
    const bss = makeEsxPart("BSS", { size: 0x200000 });
    assert.equal(buildOf(bss), "esx", "no Electribe 2 build, even with bytes at the Hacktribe run's offset");
    assert.deepEqual(FEATURES.esx, { sysex: false, presets: false, patches: true });
    for (const what of Object.keys(FEATURES.hacktribe)) {
      const lack = what === "patches" ? null : ESX_REASON;  // the Patcher patches its OS (site/app/patcher-esx.mjs)
      assert.equal(lackOf("esx", what), lack, what);
      assert.equal(lackOf("esx", what, { blech: true }), lack, `${what} with BLECH's hooks`);
    }
    assert.match(ESX_REASON, /ESX-1/);
    assert.equal((await identify(bss)).known, false, "not a firmware the map was measured on");
    // An editor page that reads a file itself (Presets, the patcher) names the ESX-1, as the blue Electribe 2 is named.
    for (const kind of ["BFS", "BSS", "BDS"]) {
      const part = makeEsxPart(kind);
      const id = await identify(part);
      assert.deepEqual([id.build, id.reasons], ["esx", [ESX_REASON]], kind);
      assert.equal(firmwareAdvice(id), ESX_REASON, kind);
    }
    assert.equal(firmwareName(bss), "ESX-1");
  });

  test("Korg's OS 1.02 of the ESX-1 (.BSS) is a base of the patches made for it, build esx", async () => {
    assert.deepEqual(await identifyBase(makeEsxPart("BSS", { size: 0x200000 })), { ok: true, build: "esx", reasons: [] });
  });

  test("any other file of the ESX-1 is no base, each with its own reason", async () => {
    const no = async (part, reason) => assert.deepEqual(await identifyBase(part), { ok: false, build: "esx", reasons: [reason] });
    await no(makeEsxPart("BFS", { size: 0x200000 }), "Das ist die .BFS-Datei der ESX-1. Die Patches gehen auf ihr OS, die .BSS-Datei.");
    await no(makeEsxPart("BDS"), "Das ist die .BDS-Datei der ESX-1. Die Patches gehen auf ihr OS, die .BSS-Datei.");
    await no(makeEsxPart("BSS"), "Die .BSS ist 1024 Byte groß; das OS der ESX-1 hat 2097152.");
    await no(makeEsxPart("BSS", { size: 0x200100 }), "Die .BSS ist 2097408 Byte groß; das OS der ESX-1 hat 2097152.");
    await no(makeEsxPart("BSS", { size: 0x200000, sum: false }), "Die .BSS ist beschädigt.");
    await no(makeEsxPart("BSS", { size: 0x200000, model: 0x70 }), "Diese .BSS ist nicht für die ESX-1 (Modell 0x70 statt 0x71).");
    await no(makeEsxPart("BSS", { size: 0x200000, version: "01010000" }), "Diese .BSS ist das OS 1.01; die Patches sind für Korgs OS 1.02 der ESX-1.");
    const blank = await identifyBase(new Uint8Array(0x200000));
    assert.deepEqual([blank.build, blank.ok], [null, false], "2 MiB without the head of the ESX-1 is nobody's file");
  });

  test("the patcher takes a .BSS of the ESX-1 as its OS: Korg's 1.02 by its hash, any other one is changed (test/patcher.test.mjs)", async () => {
    const bss = makeEsxPart("BSS", { size: 0x200000 });
    const res = await classify(bss, []);
    assert.deepEqual([res.kind, res.changed], ["unknown", "esx"], "a fabricated head is not Korg's file");
    assert.equal((await classify(makeEsxPart("BSS"), [])).kind, "wrong-size");
  });
});

const own = process.env.E2_VSB;
const stock = process.env.E2_STOCK_VSB;
const blue = process.env.E2_BLUE_VSB;

describe("the user's own files", () => {
  test("Hacktribe's file is recognised as that build", { skip: !own && "E2_VSB not set" }, async () => {
    const id = await identify(new Uint8Array(readFileSync(own)));
    assert.equal(id.build, "hacktribe");
    assert.equal(id.known, true, id.reasons.join(" "));
  });

  test("Korg's original file is recognised as that build", { skip: !stock && "E2_STOCK_VSB not set" }, async () => {
    const id = await identify(new Uint8Array(readFileSync(stock)));
    assert.equal(id.build, "stock");
    assert.equal(id.known, false);
  });

  test("the blue Electribe's file is recognised as the synth", { skip: !blue && "E2_BLUE_VSB not set" }, async () => {
    const id = await identify(new Uint8Array(readFileSync(blue)));
    assert.equal(id.build, "synth");
    assert.equal(id.known, false);
  });
});

test("the checksum is the same where the browser has no crypto.subtle", async () => {
  const own = Object.getOwnPropertyDescriptor(globalThis, "crypto");
  const inputs = [0, 1, 55, 56, 63, 64, 65, 119, 120, 0x200100].map(size => Uint8Array.from({ length: size }, (_, i) => (i * 31 + (i >> 8)) & 0xff));
  Object.defineProperty(globalThis, "crypto", { value: {}, configurable: true });
  try {
    for (const bytes of inputs) assert.equal(await sha256(bytes), createHash("sha256").update(bytes).digest("hex"), `${bytes.length} bytes`);
  } finally {
    Object.defineProperty(globalThis, "crypto", own);
  }
});
