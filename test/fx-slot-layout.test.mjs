import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { applyPatches } from "../src/patch.mjs";
import { loadBlechSet } from "../src/patcher.mjs";
import { APPEND_FORMAT } from "../src/fx-append.mjs";
import { locatePresets, menuLength, recordOf, RECORD } from "../src/presets.mjs";
import { FxRecord } from "../src/record.mjs";

const root = fileURLToPath(new URL("../", import.meta.url));
const read = path => JSON.parse(readFileSync(resolve(root, path), "utf8"));
const fixture = read("test/fixtures/fx-slot-layout.json");
const originals = { hacktribe: process.env.E2_VSB, stock: process.env.E2_STOCK_VSB, synth: process.env.E2_BLUE_VSB };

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
  test(`${build}: the build keeps its effect slots`, { skip: original ? false : `firmware for ${build} not set` }, async () => {
    const path = build === "synth" ? "data/patches/blech-synth.json" : "data/patches/blech.json";
    const current = (await loadBlechSet(async p => read(p), path)).patches;
    const base = new Uint8Array(readFileSync(original));
    const direct = await applyPatches(base, current);
    assert.equal(direct.ok, true, direct.reasons?.join(" "));
    assert.deepEqual(slots(direct.bytes, current), fixture[build], `${build}: committed slot snapshot`);
  });
}
