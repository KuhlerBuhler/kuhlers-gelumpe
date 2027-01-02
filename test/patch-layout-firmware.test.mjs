import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { BUILDS, codeSurface, hex } from "../tools/patch-space-report.mjs";
import { classifiedWrites, readLayout, selectedPatches } from "../tools/patch-layout.mjs";
import "./support/runtime.mjs";

const env = { stock: "E2_STOCK_VSB", hacktribe: "E2_VSB", synth: "E2_BLUE_VSB" };
const fileAt = at => at - 0xC0000000 + 0x100;
// A value of the firmware that is zero, like a colour byte or the version text, is no free area.
const VALUE_MAX = 16;
const filler = bytes => bytes.length > 0 && bytes.every(b => b === 0 || b === 255);

for (const build of BUILDS) {
  test(`${build}: code surface is original filling and excluded changes are firmware sites`, { skip: process.env[env[build]] ? false : `set ${env[build]} to the original firmware` }, () => {
    const original = new Uint8Array(readFileSync(process.env[env[build]]));
    for (const area of codeSurface(build, readLayout())) {
      const bytes = original.subarray(fileAt(area.start), fileAt(area.end));
      assert.equal(bytes.length, area.end - area.start, `${build}: truncated original at ${hex(area.start)}`);
      assert.ok(filler(bytes), `${build}: code surface ${hex(area.start)}..${hex(area.end)} contains original code or data`);
    }
    for (const { path, patch } of selectedPatches(build)) {
      for (const area of classifiedWrites(patch, build).firmwareSites.filter(a => a.end - a.start > VALUE_MAX)) assert.ok(!filler(original.subarray(fileAt(area.start), fileAt(area.end))), `${path}: unclassified filling at ${hex(area.start)} must have an allocated place`);
    }
  });
}
