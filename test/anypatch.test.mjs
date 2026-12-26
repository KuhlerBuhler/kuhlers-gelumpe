import { test } from "node:test";
import { spawnSync } from "node:child_process";
import assert from "node:assert/strict";
import { readAnyPatch, applyAnyPatch, itemsOf, isForeign, OWN_ID } from "../src/anypatch.mjs";
import { VSB_SIZE } from "../src/patcher.mjs";
import { esxPart, sha256 } from "../src/firmware.mjs";
import { render } from "../src/text.mjs";
import { buildBsdiff } from "../tools/patch/bsdiff.mjs";
import { makeEsxPart, makeFirmware } from "./helpers.mjs";
import { expected, fixture, oldFile } from "./fixtures/bsdiff/data.mjs";

const FREE = 0x1a2100;
const ascii = text => Uint8Array.from(text, c => c.charCodeAt(0));
const be = (n, width) => Array.from({ length: width }, (_, i) => (n >>> (8 * (width - 1 - i))) & 0xff);
/** An IPS file: a record is [offset, bytes] or [offset, length, fill] for a run. */
const ips = (records, { wide = false, cut = null, end = wide ? "EEOF" : "EOF" } = {}) => Uint8Array.from([
  ...ascii(wide ? "IPS32" : "PATCH"),
  ...records.flatMap(([offset, a, fill]) => [...be(offset, wide ? 4 : 3), ...(typeof a === "number" ? [0, 0, ...be(a, 2), fill] : [...be(a.length, 2), ...a])]),
  ...ascii(end),
  ...(cut === null ? [] : be(cut, wide ? 4 : 3)),
]);
const rejects = (bytes, key) => assert.rejects(readAnyPatch(bytes), e => e.text?.key === key);

test("an IPS patch is read and laid over a firmware: data records and runs, only those bytes change", async () => {
  const vsb = await makeFirmware();
  const patch = ips([[FREE, [1, 2, 3, 4]], [FREE + 0x100, 16, 0xab]]);
  const own = await readAnyPatch(patch);
  assert.equal(own.kind, "ips");
  assert.equal(render(own.label), "IPS-Patch, 2 Änderungen");
  const res = await applyAnyPatch(vsb, own);
  assert.equal(res.ok, true, res.reasons.join(" "));
  assert.equal(res.bytes.length, VSB_SIZE);
  assert.deepEqual([...res.bytes.subarray(FREE, FREE + 4)], [1, 2, 3, 4]);
  assert.deepEqual([...res.bytes.subarray(FREE + 0x100, FREE + 0x110)], Array(16).fill(0xab));
  assert.deepEqual(res.spans.map(s => [s.patch, s.file, s.length]), [[OWN_ID, FREE, 4], [OWN_ID, FREE + 0x100, 16]]);
  assert.deepEqual(res.bytes.subarray(0, FREE), vsb.subarray(0, FREE), "nothing before the records moved");
  assert.deepEqual(itemsOf(own, vsb, () => "x").map(i => i.id), [OWN_ID]);
});

test("an IPS32 patch with 4-byte offsets works the same", async () => {
  const vsb = await makeFirmware();
  const own = await readAnyPatch(ips([[FREE, [9, 8, 7]]], { wide: true }));
  const res = await applyAnyPatch(vsb, own);
  assert.equal(res.ok, true, res.reasons.join(" "));
  assert.deepEqual([...res.bytes.subarray(FREE, FREE + 3)], [9, 8, 7]);
});

test("an IPS patch that writes past the end, or leaves the file at another size, is refused with its reason", async () => {
  const vsb = await makeFirmware();
  const past = await applyAnyPatch(vsb, await readAnyPatch(ips([[VSB_SIZE - 2, [1, 2, 3, 4]]])));
  assert.equal(past.ok, false);
  assert.match(past.reasons[0], /hinter das Ende der Firmware/);
  const cut = await applyAnyPatch(vsb, await readAnyPatch(ips([[FREE, [1]]], { cut: 0x1000 })));
  assert.equal(cut.ok, false);
  assert.match(cut.reasons[0], /keine SYSTEM\.VSB/);
});

test("a gelumpe-patch in JSON, alone or in a list, goes through applyPatches", async () => {
  const vsb = await makeFirmware();
  const patch = { format: "gelumpe-patch", version: 1, id: "raw", name: "Raw", changes: [{ file: FREE, bytes: "e12fff1e", expect: await sha256(vsb.subarray(FREE, FREE + 4)) }] };
  for (const body of [patch, [patch]]) {
    const own = await readAnyPatch(new TextEncoder().encode(JSON.stringify(body)));
    assert.equal(own.kind, "json");
    assert.deepEqual(itemsOf(own, vsb, p => p.name), [{ id: "raw", label: "Raw" }]);
    const res = await applyAnyPatch(vsb, own);
    assert.equal(res.ok, true, res.reasons.join(" "));
    assert.deepEqual([...res.bytes.subarray(FREE, FREE + 4)], [0xe1, 0x2f, 0xff, 0x1e]);
  }
});

test("a bsdiff patch is applied to a firmware-sized file, and the changed runs come back as spans", async () => {
  const own = await readAnyPatch(fixture("./patch/edit.patch"));
  assert.equal(own.kind, "bsdiff");
  assert.equal(render(own.label), "bsdiff-Patch");
  const res = await applyAnyPatch(oldFile(), own);
  assert.equal(res.ok, true, res.reasons.join(" "));
  assert.equal(await sha256(res.bytes), expected.patch.new);
  assert.ok(res.spans.length > 0 && res.spans.every(s => s.patch === OWN_ID));
});

test("what is no patch gets a clear error: empty, unknown, a format that is named but not applied, a cut-off IPS", async () => {
  await rejects(new Uint8Array(0), "patcher.any.empty");
  await rejects(ascii("this is a text file, not a patch"), "patcher.any.unknown");
  await rejects(ascii("{\"hello\": 1}"), "patcher.any.json");
  await rejects(ascii("not { json"), "patcher.any.unknown");
  await rejects(ips([[FREE, [1, 2, 3]]]).subarray(0, 12), "patcher.any.ips.bad");
  await rejects(ips([[FREE, [1]]], { end: "EOX" }), "patcher.any.ips.bad");
  await assert.rejects(readAnyPatch(ascii("BPS1....")), e => e.text.key === "patcher.any.unsupported" && e.text.vars.format === "BPS");
  await assert.rejects(readAnyPatch(Uint8Array.of(0xd6, 0xc3, 0xc4, 0, 0)), e => e.text.vars.format === "xdelta");
  assert.match((await readAnyPatch(ascii("PATCH")).catch(e => e)).message, /IPS-Patch ist abgeschnitten/);
});

test("IPS and bsdiff are foreign patches, our own patch files and JSON are not, so only ours keep the start phase check", async () => {
  assert.equal(isForeign(await readAnyPatch(ips([[FREE, [1]]]))), true);
  assert.equal(isForeign(await readAnyPatch(ips([[FREE, [1]]], { wide: true }))), true);
  assert.equal(isForeign(await readAnyPatch(fixture("./patch/edit.patch"))), true);
  const json = { format: "gelumpe-patch", version: 1, id: "raw", name: "Raw", changes: [] };
  assert.equal(isForeign(await readAnyPatch(new TextEncoder().encode(JSON.stringify(json)))), false);
  assert.equal(isForeign({ kind: "gelumpe" }), false);
  assert.equal(isForeign(null), false, "the set of this version is ours");
});

// ---- the ESX-1's OS (.BSS): a patch that is not ours has to keep the word sum ---------------------------------------------
// A made-up .BSS (test/helpers.mjs); nothing of it is Korg's.
const bss = () => makeEsxPart("BSS", { size: 0x200000 });
const AT = 0x150000;
const word = (bytes, at) => new DataView(bytes.buffer, bytes.byteOffset).getUint32(at);
const be32 = n => be(n >>> 0, 4);

test("an IPS patch that breaks the word sum of a .BSS is refused, one that keeps it goes on with the changed runs as spans", async () => {
  const base = bss();
  const one = await applyAnyPatch(base, await readAnyPatch(ips([[AT, be32(word(base, AT) + 1)]])));
  assert.equal(one.ok, false);
  assert.equal(one.bytes, undefined);
  assert.match(one.reasons[0], /ergeben die 32-Bit-Wörter der \.BSS nicht 0: ND VerUp nähme die Datei nicht an/);
  const two = await applyAnyPatch(base, await readAnyPatch(ips([[AT, be32(word(base, AT) + 0x01010101)], [AT + 0x10, be32(word(base, AT + 0x10) - 0x01010101)]])));
  assert.equal(two.ok, true, two.reasons.join(" "));
  assert.equal(two.bytes.length, 0x200000);
  assert.equal(esxPart(two.bytes).sumOk, true);
  assert.deepEqual(two.spans.map(s => [s.patch, s.file, s.length]), [[OWN_ID, AT, 4], [OWN_ID, AT + 0x10, 4]]);
  assert.deepEqual(two.bytes.subarray(0, AT), base.subarray(0, AT), "nothing before the records moved");
  const cut = await applyAnyPatch(base, await readAnyPatch(ips([[AT, [1]]], { cut: 0x1000 })));
  assert.equal(cut.ok, false);
  assert.match(cut.reasons[0], /keine \.BSS der ESX-1/);
});

test("an IPS patch that changes the head of a .BSS is refused for its head, also when it keeps the word sum", async () => {
  const base = bss();
  const head = reasons => assert.match(reasons[0], /ändert den 32-Byte-Kopf der \.BSS/);
  // "BSS " becomes "BDS ", another version, another model: each with the word sum kept by a second record
  for (const at of [8, 12, 4]) {
    const changed = word(base, at) + 0x00010000;
    const res = await applyAnyPatch(base, await readAnyPatch(ips([[at, be32(changed)], [AT, be32(word(base, AT) - 0x00010000)]])));
    assert.equal(res.ok, false, `head word at ${at}`);
    head(res.reasons);
  }
  const korg = await applyAnyPatch(base, await readAnyPatch(ips([[0, ascii("GROK")]])));
  head(korg.reasons);
  assert.doesNotMatch(korg.reasons[0], /Wörter/, "a broken head is no sum error");
});

test("a gelumpe-patch in JSON on a .BSS goes through applyPatches and gets the compensation word", async () => {
  const base = bss();
  const patch = { format: "gelumpe-patch", version: 1, id: "esx", name: "ESX", builds: ["esx"],
    changes: [{ file: AT, bytes: "0009000b", expect: await sha256(base.subarray(AT, AT + 4)) }] };
  const res = await applyAnyPatch(base, await readAnyPatch(new TextEncoder().encode(JSON.stringify(patch))));
  assert.equal(res.ok, true, res.reasons.join(" "));
  assert.equal(esxPart(res.bytes).sumOk, true);
  assert.deepEqual(res.spans.map(s => s.patch), ["esx", "word-sum"]);
});

test("a bsdiff patch on a .BSS that builds a file of a VSB's size, or breaks the word sum, is refused", { skip: spawnSync("bzip2", ["--help"]).error ? "no bzip2 program" : false }, async () => {
  const base = bss();
  const longer = new Uint8Array(VSB_SIZE);
  longer.set(base);
  const big = await applyAnyPatch(base, await readAnyPatch(buildBsdiff(base, longer)));
  assert.equal(big.ok, false);
  assert.match(big.reasons[0], /2097408 statt 2097152 Byte, das ist keine \.BSS der ESX-1/);
  const broken = Uint8Array.from(base);
  broken[AT] ^= 0x40;
  const sum = await applyAnyPatch(base, await readAnyPatch(buildBsdiff(base, broken)));
  assert.match(sum.reasons[0], /ergeben die 32-Bit-Wörter der \.BSS nicht 0/);
});
