import { test } from "node:test";
import assert from "node:assert/strict";
import { deflateRawSync, constants } from "node:zlib";
import { inflateRaw, isZip, unzipEntry, unzipEntries, zipFiles } from "../src/zip.mjs";
import { makeZip as zip } from "./helpers.mjs";

const vsb = Uint8Array.from({ length: 70000 }, (_, i) => (i * 7) & 0xff);

test("SYSTEM.VSB comes out of a zip as Korg ships it, deflated or stored, the macOS copies left aside", async () => {
  for (const method of [0, 8]) {
    const archive = zip([
      { name: "__MACOSX/electribe_sampler_system_v202/._SYSTEM.VSB", bytes: Uint8Array.of(1, 2, 3) },
      { name: "electribe_sampler_system_v202/Release Note.pdf", bytes: Uint8Array.of(9, 9) },
      { name: "electribe_sampler_system_v202/SYSTEM.VSB", bytes: vsb, method },
    ]);
    assert.equal(isZip(archive), true);
    const got = await unzipEntry(archive);
    assert.equal(got.name, "electribe_sampler_system_v202/SYSTEM.VSB");
    assert.deepEqual(got.bytes, vsb);
  }
});

test("a zip without SYSTEM.VSB gives null, a broken one says so, a VSB is no zip", async () => {
  assert.equal(await unzipEntry(zip([{ name: "readme.txt", bytes: Uint8Array.of(1) }])), null);
  await assert.rejects(unzipEntry(Uint8Array.of(0x50, 0x4b, 3, 4, 0, 0)), /kein lesbares Zip-Archiv/);
  const cut = zip([{ name: "SYSTEM.VSB", bytes: vsb }]);
  cut[cut.length - 22 + 16] ^= 0x40;
  await assert.rejects(unzipEntry(cut), /beschädigt/);
  assert.equal(isZip(vsb), false);
});

test("inflateRaw unpacks what zlib packs, for web views without DecompressionStream", () => {
  const text = new TextEncoder().encode("SYSTEM.VSB ".repeat(5000));
  for (const data of [new Uint8Array(0), vsb, text]) {
    for (const strategy of [constants.Z_DEFAULT_STRATEGY, constants.Z_FIXED, constants.Z_HUFFMAN_ONLY]) {
      for (const level of [0, 9]) assert.deepEqual(inflateRaw(deflateRawSync(data, { level, strategy })), data);
    }
  }
  assert.throws(() => inflateRaw(deflateRawSync(vsb).subarray(0, 100)), /unvollständig/);
});

test("unzipEntries gives every wanted file in the archive's order, none for an archive without one", async () => {
  const archive = zip([{ name: "a/1.BFS", bytes: Uint8Array.of(1) }, { name: "a/readme.pdf", bytes: Uint8Array.of(2) }, { name: "a/2.BSS", bytes: vsb, method: 8 }]);
  assert.deepEqual(await unzipEntries(archive, name => /\.B.S$/.test(name)), [{ name: "a/1.BFS", bytes: Uint8Array.of(1) }, { name: "a/2.BSS", bytes: vsb }]);
  assert.deepEqual(await unzipEntries(archive, name => name === "x"), []);
});

test("zipFiles writes an archive that reads back, names in UTF-8", async () => {
  const files = [{ name: "501 Kick.wav", bytes: Uint8Array.from([1, 2, 3]) }, { name: "502 Tür.wav", bytes: new Uint8Array(300).fill(7) }];
  const back = await unzipEntries(zipFiles(files), () => true);
  assert.deepEqual(back.map(f => [f.name, [...f.bytes]]), files.map(f => [f.name, [...f.bytes]]));
});
