import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { RELEASE_NOTES } from "../data/release-notes.mjs";
import { VERSION } from "../data/app-version.mjs";
import { VERSION_FILE, VERSION_PATCHES, VERSION_WIDTH, versionPatch, versionText } from "../tools/patch/blech_version.mjs";

const read = path => JSON.parse(readFileSync(new URL(`../${path}`, import.meta.url), "utf8"));
const { version } = read("package.json");
const SETS = { "data/patches/blech.json": ["hacktribe", "stock"], "data/patches/blech-synth.json": ["synth"] };

test("blech-version carries the version of package.json (node tools/set-version.mjs rebuilds it)", () => {
  for (const { path, builds } of VERSION_PATCHES) {
    assert.equal(readFileSync(new URL(`../${path}`, import.meta.url), "utf8"), versionPatch(version, builds), `rebuild with node tools/patch/blech_version.mjs (${path})`);
    const [change] = read(path).changes;
    const text = Buffer.from(change.bytes, "hex");
    assert.equal(text.length, VERSION_WIDTH);
    assert.equal(text.toString("latin1").replace(/\0+$/, ""), `BLECH ${version}`);
  }
});

test("the menu reads the version where the patch writes it", () => {
  const source = readFileSync(new URL("../tools/patch/script_menu.s", import.meta.url), "utf8");
  const at = Number(source.match(/^\.equ VERSION_TEXT, (0x[0-9A-Fa-f]+)/m)[1]);
  assert.equal(at - 0xC0000000 + 0x100, VERSION_FILE);
});

test("each set has the variant for its builds, and no other patch of it writes the 16 bytes", () => {
  for (const [setPath, builds] of Object.entries(SETS)) {
    const patches = read(setPath).patches.map(read);
    const mine = patches.filter(p => p.id === "blech-version");
    assert.deepEqual(mine.map(p => p.builds), [builds], setPath);
    for (const p of patches.filter(p => p.id !== "blech-version")) {
      for (const change of (p.changes ?? []).filter(c => c.field === undefined)) {   // a field change writes a mapped table, far from here
        const length = change.bytes ? change.bytes.length / 2 : change.copy.length;
        assert.ok(change.file + length <= VERSION_FILE || change.file >= VERSION_FILE + VERSION_WIDTH, `${p.id} writes ${change.file.toString(16)}`);
      }
    }
  }
});

test("data/app-version.mjs carries the version of package.json, so the page shows the version the build set", () => {
  assert.equal(VERSION, version, "node tools/set-version.mjs writes both");
});

test("a version that does not fit is refused", () => {
  assert.throws(() => versionPatch("10.100.1000"), /does not fit/);
  assert.throws(() => versionPatch("v1.2"), /not a version/);
});

test("the newest release notes are the version of package.json, so the patcher offers the right BLECHTRIBE", () => {
  const { version } = JSON.parse(readFileSync(new URL("../package.json", import.meta.url), "utf8"));
  assert.equal(RELEASE_NOTES[0].version, version, "write release-notes/<version>.md and run node tools/release-notes.mjs build");
});

test("a beta shows BETA behind its version and still fits", () => {
  assert.equal(versionText("1.5.0", true), "BLECH 1.5 BETA");
  assert.equal(versionText("1.5.2", true), "BLECH 1.5.2 BETA");
  const [change] = JSON.parse(versionPatch("1.5.0", ["stock"], true)).changes;
  assert.equal(Buffer.from(change.bytes, "hex").toString("latin1").replace(/\0+$/, ""), "BLECH 1.5 BETA");
  assert.throws(() => versionPatch("1.15.10", ["stock"], true), /does not fit/);
});
