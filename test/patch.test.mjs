import { test } from "node:test";
import assert from "node:assert/strict";
import { applyPatches, buildsOf, selectFor, splashPatch, splashToPixels, pixelsToSplash, patchesPresent, imageOf, IMAGES, BUILD_NAMES, PATCH_FORMAT, toHex, SPLASH_W, SPLASH_H } from "../src/patch.mjs";
import { esxPart, identifyBase, sha256 } from "../src/firmware.mjs";
import { field } from "../src/map/index.mjs";
import { asStock, makeEsxPart, makeFirmware } from "./helpers.mjs";
import { OS_RAM, SUM_WORD } from "../data/patch-ram-esx.mjs";

const SPLASH = field("splash").where.offset;
const FREE = 0x1a2100;              // no map field there; in the measured image a run of 0xFF

function checker() {
  const px = new Uint8Array(SPLASH_W * SPLASH_H);
  for (let y = 0; y < SPLASH_H; y++) for (let x = 0; x < SPLASH_W; x++) px[y * SPLASH_W + x] = (x + y) & 1;
  return px;
}

test("a start image round-trips through the bitmap format, bit 7 the top row of a page", () => {
  const px = new Uint8Array(SPLASH_W * SPLASH_H);
  px[0] = 1;                       // top left
  px[9 * SPLASH_W + 3] = 1;        // row 9 is page 1, second row
  const bytes = pixelsToSplash(px);
  assert.equal(bytes.length, 1024);
  assert.equal(bytes[0], 0x80);
  assert.equal(bytes[SPLASH_W + 3], 0x40);
  assert.deepEqual(splashToPixels(bytes), px);
  assert.throws(() => pixelsToSplash(new Uint8Array(10)), RangeError);
});

test("the start-image patch writes only the splash field and reports it as allowed data", async () => {
  const vsb = await makeFirmware();
  const res = await applyPatches(vsb, [splashPatch(checker())]);
  assert.equal(res.ok, true, res.reasons.join(" "));
  const diff = [];
  for (let i = 0; i < vsb.length; i++) if (vsb[i] !== res.bytes[i]) diff.push(i);
  assert.ok(diff.length > 0 && diff.every(i => i >= SPLASH && i < SPLASH + 1024));
  assert.deepEqual(res.allow, [[SPLASH, 1024]]);
  assert.deepEqual(splashToPixels(res.bytes.subarray(SPLASH, SPLASH + 1024)), checker());
});

test("a raw change applies only over the bytes it expects", async () => {
  const vsb = await makeFirmware();
  const patch = expect => ({ format: PATCH_FORMAT, version: 1, id: "raw", changes: [{ file: FREE, bytes: "e12fff1e", expect }] });
  const good = await applyPatches(vsb, [patch(await sha256(vsb.subarray(FREE, FREE + 4)))]);
  assert.equal(good.ok, true, good.reasons.join(" "));
  assert.equal(toHex(good.bytes.subarray(FREE, FREE + 4)), "e12fff1e");
  assert.deepEqual(good.allow, [], "raw changes are never allowed at start");
  const bad = await applyPatches(vsb, [patch("00".repeat(32))]);
  assert.equal(bad.ok, false);
  assert.match(bad.reasons[0], /andere Bytes/);
  assert.equal((await applyPatches(vsb, [{ format: PATCH_FORMAT, version: 1, id: "raw", changes: [{ file: FREE, bytes: "00" }] }])).ok, false,
    "no expect, no change");
});

test("patches are refused when they overlap, leave the image or touch the header", async () => {
  const vsb = await makeFirmware();
  const one = splashPatch(checker());
  const two = { ...splashPatch(checker()), id: "splash2" };
  const res = await applyPatches(vsb, [one, two]);
  assert.equal(res.ok, false);
  assert.match(res.reasons.join(" "), /überschneidet sich mit splash/);
  const raw = file => ({ format: PATCH_FORMAT, version: 1, id: "raw", changes: [{ file, bytes: "00", expect: "00" }] });
  for (const file of [0x10, 0x200100]) assert.match((await applyPatches(vsb, [raw(file)])).reasons[0], /außerhalb/);
});

test("only writable firmware fields can be patched, with exactly their width", async () => {
  const vsb = await makeFirmware();
  const fieldPatch = (id, bytes) => ({ format: PATCH_FORMAT, version: 1, id: "f", changes: [{ field: id, bytes }] });
  assert.match((await applyPatches(vsb, [fieldPatch("crc16", "00".repeat(512))])).reasons[0], /not a firmware field/);
  assert.match((await applyPatches(vsb, [fieldPatch("splash", "00")])).reasons[0], /takes 1024 bytes/);
  assert.match((await applyPatches(vsb, [{ id: "x" }])).reasons[0], /kein Patch/);
});

test("a base that is not the measured firmware is refused before anything is written", async () => {
  const res = await applyPatches(new Uint8Array(100), [splashPatch(checker())]);
  assert.equal(res.ok, false);
  assert.equal(res.bytes, undefined);
});

// ---- builds: Hacktribe's 2.02 and Korg's own ------------------------------------------------------------------------
const rawAt = (id, bytes, expect, builds) => ({ format: PATCH_FORMAT, version: 1, id, ...(builds ? { builds } : {}), changes: [{ file: FREE, bytes, expect }] });

test("a patch is for Hacktribe's 2.02 unless it says builds, and Korg's own 2.02 is refused for it", async () => {
  const hack = await makeFirmware();
  const stock = asStock(hack);
  const was = await sha256(hack.subarray(FREE, FREE + 4));
  assert.deepEqual(buildsOf(rawAt("a", "e12fff1e", was)), ["hacktribe"]);
  assert.equal((await applyPatches(hack, [rawAt("a", "e12fff1e", was)])).ok, true);
  const refused = await applyPatches(stock, [rawAt("a", "e12fff1e", was)]);
  assert.equal(refused.ok, false);
  assert.match(refused.reasons[0], /a: ist nicht für Korgs Original 2\.02 gemacht/);
  const marked = rawAt("a", "e12fff1e", was, ["hacktribe", "stock"]);
  const done = await applyPatches(stock, [marked]);
  assert.equal(done.ok, true, done.reasons.join(" "));
  assert.equal(toHex(done.bytes.subarray(FREE, FREE + 4)), "e12fff1e");
});

test("variants of one id are chosen by the base firmware, and a base without a variant refuses the whole set", async () => {
  const hack = await makeFirmware();
  const stock = asStock(hack);
  const was = await sha256(hack.subarray(FREE, FREE + 4));
  const forHack = rawAt("folder", "11111111", was, ["hacktribe"]);
  const forStock = rawAt("folder", "22222222", was, ["stock"]);
  const both = rawAt("both", "33333333", await sha256(hack.subarray(FREE + 8, FREE + 12)), ["hacktribe", "stock"]);
  both.changes[0].file = FREE + 8;
  const set = [forHack, forStock, both];
  const onHack = await applyPatches(hack, set);
  assert.equal(onHack.ok, true, onHack.reasons.join(" "));
  assert.deepEqual([toHex(onHack.bytes.subarray(FREE, FREE + 4)), toHex(onHack.bytes.subarray(FREE + 8, FREE + 12))], ["11111111", "33333333"]);
  assert.deepEqual(onHack.spans.map(s => s.patch), ["folder", "both"]);
  const onStock = await applyPatches(stock, set);
  assert.equal(onStock.ok, true, onStock.reasons.join(" "));
  assert.equal(toHex(onStock.bytes.subarray(FREE, FREE + 4)), "22222222");
  assert.deepEqual(selectFor(set, "stock").patches, [forStock, both]);
  const alone = await applyPatches(stock, [forHack, both]);
  assert.equal(alone.ok, false);
  assert.match(alone.reasons.join(" "), /folder: ist nicht für Korgs Original 2\.02 gemacht/);
  assert.equal(alone.bytes, undefined);
});

test("Korg's own 2.02 is a base only with its init pattern, and its size has to fit", async () => {
  const stock = asStock(await makeFirmware());
  assert.deepEqual((await identifyBase(stock)).build, "stock");
  assert.equal((await identifyBase(stock)).ok, true);
  const noPattern = Uint8Array.from(stock);
  noPattern.fill(0, 0xd0058, 0xd0058 + 4);
  assert.equal((await identifyBase(noPattern)).ok, false);
  assert.equal((await identifyBase(new Uint8Array(10))).build, null);
  assert.equal((await applyPatches(noPattern, [rawAt("a", "00", "00", ["stock"])])).ok, false);
});

// ---- the ESX-1's OS (.BSS): a second image, its word sum kept by the compensation word ----------------------------------
// A made-up .BSS (test/helpers.mjs): the head of Korg's OS 1.02 for the ESX-1, a pattern of its own, the words adding up to 0.
const bss = () => makeEsxPart("BSS", { size: 0x200000 });
const CODE = 0x150000;                          // file offset, RAM 0x0C1CFFE0: behind the OS's RAM in the image
const SUM = 0x1FFFFC;                           // the last word of the file
const esxRaw = async (base, file, bytes, extra = {}) => ({
  format: PATCH_FORMAT, version: 1, id: "esx-raw", builds: ["esx"],
  changes: [{ file, bytes, expect: await sha256(base.subarray(file, file + bytes.length / 2)) }], ...extra,
});

test("the .BSS is its own image: a 32-byte head, 2 MiB, no fields, the last word for the sum and the OS's RAM", () => {
  assert.equal(imageOf(bss()), IMAGES.bss);
  assert.equal(imageOf(new Uint8Array(0x200100)), IMAGES.vsb);
  assert.equal(imageOf(makeEsxPart("BFS")), IMAGES.vsb, "only the OS is an image the patches write");
  assert.deepEqual(IMAGES.bss, { header: 0x20, size: 0x200000, fields: false, sum: SUM, osRam: [0x6DA10, 0x12A3D0] });
  assert.equal(IMAGES.bss.sum, SUM_WORD.start - 0x0C080000 + 0x20, "the same word as data/patch-ram-esx.mjs");
  assert.deepEqual(IMAGES.bss.osRam, [OS_RAM[0].start - 0x0C080000 + 0x20, OS_RAM.at(-1).end - 0x0C080000 + 0x20]);
  assert.equal(BUILD_NAMES.esx, "Korgs OS 1.02 der ESX-1");
});

test("a raw change on the .BSS applies, and the compensation word keeps the word sum at 0", async () => {
  const base = bss();
  const res = await applyPatches(base, [await esxRaw(base, CODE, "0009000b")]);
  assert.equal(res.ok, true, res.reasons.join(" "));
  assert.equal(toHex(res.bytes.subarray(CODE, CODE + 4)), "0009000b");
  assert.equal(esxPart(res.bytes).sumOk, true);
  assert.deepEqual(res.spans, [
    { patch: "esx-raw", file: CODE, length: 4, field: null },
    { patch: "word-sum", file: SUM, length: 4, field: null },
  ], "the word-sum span is the last: the bsdiff builder pairs spans with changes by index");
  const differ = [];
  for (let i = 0; i < base.length; i++) if (base[i] !== res.bytes[i]) differ.push(i);
  assert.ok(differ.every(i => (i >= CODE && i < CODE + 4) || (i >= SUM && i < SUM + 4)), "no other byte differs");
  assert.deepEqual([res.allow, res.allowCode], [[], []]);
  const again = await applyPatches(base, [await esxRaw(base, CODE, "0009000b")]);
  assert.deepEqual(again.bytes, res.bytes, "the same input twice gives the same bytes");
  assert.equal((await applyPatches(res.bytes, [await esxRaw(base, CODE, "0009000b")])).ok, false,
    "on its own result the change is refused: the bytes it expects are gone");
});

test("a copy change on the .BSS takes its source from the content, never from the head", async () => {
  const base = bss();
  const from = 0x1000;
  const copy = async source => ({
    format: PATCH_FORMAT, version: 1, id: "esx-copy", builds: ["esx"],
    changes: [{ file: CODE, copy: { file: source, length: 8, expect: await sha256(base.subarray(source, source + 8)) },
      over: [{ at: 0, bytes: "ff" }], expect: await sha256(base.subarray(CODE, CODE + 8)) }],
  });
  const res = await applyPatches(base, [await copy(from)]);
  assert.equal(res.ok, true, res.reasons.join(" "));
  assert.deepEqual([...res.bytes.subarray(CODE, CODE + 8)], [0xff, ...base.subarray(from + 1, from + 8)]);
  assert.equal(esxPart(res.bytes).sumOk, true);
  const head = await applyPatches(base, [await copy(0x10)]);
  assert.equal(head.ok, false);
  assert.match(head.reasons[0], /esx-copy: a copy reads from inside the image/);
});

test("on the .BSS a change into the head, the compensation word, past the end or into the OS's RAM is refused", async () => {
  const base = bss();
  const refused = async (file, bytes, pattern) => {
    const res = await applyPatches(base, [await esxRaw(base, file, bytes)]);
    assert.equal(res.ok, false, `0x${file.toString(16)}`);
    assert.equal(res.bytes, undefined);
    assert.match(res.reasons.join(" "), pattern, `0x${file.toString(16)}`);
  };
  await refused(0x10, "00", /0x10 liegt außerhalb des Abbilds/);
  await refused(0x1c, "00000000000000", /0x1c liegt außerhalb des Abbilds/);
  await refused(SUM, "00000000", /trifft das Ausgleichswort der Wortsumme an 0x1ffffc/);
  await refused(0x1FFFF8, "0000000000", /trifft das Ausgleichswort/);
  await refused(0x1FFFFF, "00", /trifft das Ausgleichswort/);
  await refused(0x200000, "00", /0x200000 liegt außerhalb des Abbilds/);
  await refused(0x6DA10, "00", /0x6da10 liegt im RAM des OS \(Datei 0x6da10 bis 0x12a3d0\), das das OS beim Start löscht oder im Betrieb vergibt: ein Patch kann sich dort auf kein Byte verlassen$/);
  await refused(0x6DA0E, "00000000", /liegt im RAM des OS/);
  await refused(0x12A3CF, "00", /liegt im RAM des OS/);
  for (const file of [0x6DA0C, 0x12A3D0, 0x1FFFF8]) {
    const res = await applyPatches(base, [await esxRaw(base, file, "00000000")]);
    assert.equal(res.ok, true, `0x${file.toString(16)}: ${res.reasons.join(" ")}`);
  }
});

test("a field change is refused on the .BSS: the ESX-1 has no device map", async () => {
  const res = await applyPatches(bss(), [{ format: PATCH_FORMAT, version: 1, id: "f", builds: ["esx"], changes: [{ field: "splash", bytes: "00".repeat(1024) }] }]);
  assert.equal(res.ok, false);
  assert.match(res.reasons[0], /^f: splash: the ESX-1 has no device map/);
});

test("a patch of the Electribe 2 is not for the .BSS, one of the ESX-1 not for a VSB, and builds that mix both are refused", async () => {
  const base = bss();
  const e2 = { ...(await esxRaw(base, CODE, "00")), builds: undefined, id: "e2" };
  delete e2.builds;
  assert.match((await applyPatches(base, [e2])).reasons[0], /^e2: ist nicht für Korgs OS 1\.02 der ESX-1 gemacht/);
  const vsb = await makeFirmware();
  const onVsb = { format: PATCH_FORMAT, version: 1, id: "esx", builds: ["esx"], changes: [{ file: FREE, bytes: "00", expect: await sha256(vsb.subarray(FREE, FREE + 1)) }] };
  assert.match((await applyPatches(vsb, [onVsb])).reasons[0], /^esx: ist nicht für Hacktribe 2\.02 gemacht/);
  for (const [base_, builds] of [[base, ["esx", "stock"]], [asStock(vsb), ["stock", "esx"]]]) {
    const res = await applyPatches(base_, [{ ...(await esxRaw(base, CODE, "00")), id: "both", builds }]);
    assert.equal(res.ok, false);
    assert.deepEqual(res.reasons, ["both: builds nennt die ESX-1 und die Electribe 2 zugleich, ein Patch ist für ein Gerät gemacht"]);
  }
});

test("no patch leaves the .BSS as it is, and an applied patch of the ESX-1 is found in it again", async () => {
  const base = bss();
  const none = await applyPatches(base, []);
  assert.equal(none.ok, true, none.reasons.join(" "));
  assert.deepEqual(none.bytes, base, "no compensation word without a change");
  assert.deepEqual(none.spans, []);
  const patch = await esxRaw(base, CODE, "0009000b");
  const res = await applyPatches(base, [patch]);
  assert.deepEqual(await patchesPresent(res.bytes, [patch]), [{ id: "esx-raw", present: true }]);
  assert.deepEqual(await patchesPresent(base, [patch]), [{ id: "esx-raw", present: false }]);
  assert.deepEqual(await patchesPresent(base, [{ ...patch, changes: [{ file: 0x10, bytes: "00", expect: "00" }] }]), [{ id: "esx-raw", present: false }],
    "a change into the head is never present");
});

test("a .BSS that is not Korg's OS 1.02 of the ESX-1, whole and summing to 0, is no base", async () => {
  for (const part of [makeEsxPart("BSS"), makeEsxPart("BSS", { size: 0x200000, sum: false }), makeEsxPart("BSS", { size: 0x200000, version: "01010000" }),
    makeEsxPart("BSS", { size: 0x200000, model: 0x70 }), makeEsxPart("BFS", { size: 0x200000 })]) {
    const res = await applyPatches(part, []);
    assert.equal(res.ok, false);
    assert.equal(res.bytes, undefined);
    assert.equal(res.reasons.length, 1);
  }
});
