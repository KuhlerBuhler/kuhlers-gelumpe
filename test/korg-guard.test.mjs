import { test } from "node:test";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { check, fingerprints } from "../tools/korg-guard.mjs";

// No Korg data here: the headers are typed out, the "known" data is random bytes made up in the test.
const random = (n, seed) => {
  const parts = [];
  for (let i = 0; parts.length * 32 < n; i++) parts.push(createHash("sha256").update(`${seed}:${i}`).digest());
  return Buffer.concat(parts).subarray(0, n);
};

test("Korg file headers and names are refused", () => {
  const vsb = Buffer.concat([Buffer.from("KORG SYSTEM FILE"), Buffer.alloc(64)]);
  assert.ok(check("x.bin", vsb, new Set()).some(r => /system file/.test(r)));
  const pat = Buffer.alloc(64); pat.write("KORG", 0); pat.write("e2sampler", 16);
  assert.ok(check("a.dat", pat, new Set()).some(r => /pattern/.test(r)));
  assert.ok(check("b", Buffer.from("e2s sample all\x1a\0"), new Set()).length);
  assert.ok(check("SYSTEM.VSB", Buffer.from("hello"), new Set()).length);
  assert.deepEqual(check("README.md", Buffer.from("# hello"), new Set()), []);
});

test("ESX-1 firmware files are refused by header and by name", () => {
  const head = (type, version) => {
    const b = Buffer.alloc(64);
    b.write("KORG", 0);
    b.writeUInt32BE(0x71, 4);
    b.write(type, 8, "latin1");
    b.write(version, 12);
    return b;
  };
  for (const type of ["BFS ", "BSS ", "BDS\0"]) {
    assert.ok(check("x.bin", head(type, "01020000"), new Set()).some(r => /ESX-1 system file/.test(r)), JSON.stringify(type));
  }
  assert.deepEqual(check("x.bin", head("BSS ", "1.02"), new Set()), [], "no version digits, no header");
  assert.deepEqual(check("x.bin", head("ABC ", "01020000"), new Set()), [], "another type");
  assert.deepEqual(check("notes.md", Buffer.from("KORG BSS 01020000 in a sentence"), new Set()), []);
  for (const name of ["ESX0101F.BFS", "ESX0102N.BSS", "ESX0102D.BDS", "esx0102n.bss", "FACTORY.BUS", "own.bus"]) {
    assert.ok(check(name, Buffer.from("hello"), new Set()).some(r => /file name/.test(r)), name);
  }
});

test("a raw SmartMedia image, the NAND file of the ESX-1 emulator, is refused by its CIS and by name", () => {
  const image = Buffer.alloc(528 * 32 * 4, 0xff);
  Buffer.from("0103d901ff1802df0120", "hex").copy(image, 0);
  assert.ok(check("x.bin", image, new Set()).some(r => /SmartMedia/.test(r)));
  assert.deepEqual(check("x.bin", image.subarray(0, 1000), new Set()), [], "not a whole number of blocks");
  assert.ok(check("intern.nand", Buffer.from("hello"), new Set()).some(r => /file name/.test(r)));
  assert.ok(check("esx.nand", Buffer.from("hello"), new Set()).some(r => /file name/.test(r)), "the file of the NAND folder");
});

test("a slice of known data is found at any offset, also as hex text, and unrelated data is not", () => {
  const data = random(200_000, "known");
  const known = fingerprints(data);
  assert.ok(known.size > 50);
  const slice = Buffer.concat([Buffer.from("abc"), data.subarray(12_345, 12_345 + 20_000)]);
  assert.ok(check("slice.bin", slice, known).length, "binary slice");
  const hex = Buffer.from(`{"x":"${data.subarray(50_001, 50_001 + 20_000).toString("hex")}"}`);
  assert.ok(check("x.json", hex, known).some(r => /hex/.test(r)), "hex run");
  assert.deepEqual(check("other.bin", random(300_000, "other"), known), []);
  assert.deepEqual(check("ff.bin", Buffer.alloc(100_000, 0xff), known), [], "erased flash is no fingerprint");
});

test("--merge keeps every fingerprint of the file and adds the new ones, once", () => {
  const dir = mkdtempSync(join(tmpdir(), "gelumpe-korg-guard-"));
  try {
    const file = name => join(dir, name);
    writeFileSync(file("a.bin"), random(200_000, "first"));
    writeFileSync(file("b.bin"), random(200_000, "second"));
    const out = file("fingerprints.bin");
    const build = (...args) => execFileSync(process.execPath, ["tools/korg-guard.mjs", "--build", out, ...args], { stdio: "pipe" });
    const keys = () => {
      const raw = readFileSync(out);
      return Array.from({ length: raw.length / 8 }, (_, i) => raw.subarray(i * 8, i * 8 + 8).toString("hex"));
    };
    build(file("a.bin"));
    const old = keys();
    build("--merge", file("b.bin"));
    const merged = keys();
    assert.ok(old.every(k => merged.includes(k)), "the old keys are kept");
    assert.deepEqual(merged, [...new Set([...fingerprints(random(200_000, "first")), ...fingerprints(random(200_000, "second"))])].sort());
    assert.ok(merged.length > old.length);
    const before = readFileSync(out);
    build("--merge", file("b.bin"));
    assert.deepEqual(readFileSync(out), before, "a second merge of the same source changes nothing");
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test("the tracked files of this repository pass the guard", () => {
  const files = execFileSync("git", ["ls-files"], { encoding: "utf8" }).split("\n").filter(Boolean);
  // In batches: all paths on one command line are longer than Windows allows (32767 characters).
  for (let i = 0; i < files.length; i += 200) {
    execFileSync(process.execPath, ["tools/korg-guard.mjs", ...files.slice(i, i + 200)], { stdio: "pipe" });
  }
});
