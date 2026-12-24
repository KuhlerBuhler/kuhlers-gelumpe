import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { applyPatches } from "../src/patch.mjs";
import { recogniseBlech } from "../src/blech-update.mjs";
import { loadBlechSet } from "../src/patcher.mjs";
import { APPEND_FORMAT } from "../src/fx-append.mjs";
import { locatePresets, menuLength, recordOf, RECORD } from "../src/presets.mjs";
import { FxRecord } from "../src/record.mjs";

const root = fileURLToPath(new URL("../", import.meta.url));
const read = (path, dir = root) => JSON.parse(readFileSync(resolve(dir, path), "utf8"));
const fixture = read("test/fixtures/fx-slot-layout.json");
const known = read("data/known-releases.json");
const originals = { hacktribe: process.env.E2_VSB, stock: process.env.E2_STOCK_VSB, synth: process.env.E2_BLUE_VSB };
const releaseDir = process.env.E2_RELEASE_DIR;

function slots(bytes, patches) {
  assert.ok(locatePresets(bytes), "preset tables recognised");
  const result = {};
  for (const kind of ["ifx", "mfx"]) {
    const count = menuLength(bytes, kind);
    assert.ok(count.agreed, `${kind}: menu lengths agree`);
    const names = Array.from({ length: count.value }, (_, i) => {
      const at = recordOf(bytes, kind, i + 1);
      return new FxRecord(bytes.slice(at.file, at.file + RECORD), kind).name;
    });
    result[kind] = patches.filter(p => p.format === APPEND_FORMAT).flatMap(patch => patch.presets.flatMap((preset, index) => {
      if (preset.kind !== kind) return [];
      const shown = new FxRecord(new Uint8Array(RECORD), kind);
      shown.name = preset.name;
      const found = names.flatMap((name, i) => name === shown.name ? [i + 1] : []);
      assert.equal(found.length, 1, `${kind}: ${patch.id}:${index} appears once`);
      return [[found[0], `${patch.id}:${index}`]];
    })).sort((a, b) => a[0] - b[0]);
  }
  return result;
}

for (const [build, original] of Object.entries(originals)) {
  test(`${build}: fresh build and latest known release update keep effect slots`, {
    skip: !original ? `firmware for ${build} not set` : !releaseDir ? "E2_RELEASE_DIR not set (latest known release checkout)" : false,
  }, async () => {
    const path = build === "synth" ? "data/patches/blech-synth.json" : "data/patches/blech.json";
    const current = (await loadBlechSet(async p => read(p), path)).patches;
    const previous = (await loadBlechSet(async p => read(p, releaseDir), path)).patches;
    const release = read("package.json", releaseDir).version;
    assert.equal(release, known.releases.filter(r => r !== "develop").at(-1), "checkout is the latest known release");
    const base = new Uint8Array(readFileSync(original));
    const direct = await applyPatches(base, current);
    assert.equal(direct.ok, true, direct.reasons?.join(" "));
    // The release's own patcher: today's refuses a hook of a patch that has left the set since.
    const released = await import(pathToFileURL(resolve(releaseDir, "src/patch.mjs")));
    const old = await released.applyPatches(base, previous);
    assert.equal(old.ok, true, old.reasons?.join(" "));
    const recognised = await recogniseBlech(old.bytes, known);
    assert.equal(recognised.ok, true, recognised.why);
    const updated = await applyPatches(recognised.bytes, current, recognised.options);
    assert.equal(updated.ok, true, updated.reasons?.join(" "));
    const freshSlots = slots(direct.bytes, current);
    const updatedSlots = slots(updated.bytes, current);
    assert.deepEqual(freshSlots, fixture[build], `${build}: committed slot snapshot`);
    assert.deepEqual(updatedSlots, freshSlots, `${build}: update preserves slots`);
  });
}
