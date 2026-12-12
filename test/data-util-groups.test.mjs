import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { checkHooks } from "../src/hooks.mjs";

import "./support/runtime.mjs";

const folder = new URL("../data/synth-map/", import.meta.url);
const entries = readdirSync(folder).filter(name => name.endsWith(".json"))
  .flatMap(name => JSON.parse(readFileSync(new URL(name, folder), "utf8")).entries);
const translated = address => {
  const matches = entries.filter(entry => !entry.rejected && Number(entry.from) === address);
  assert.ok(matches.length, `missing synth address ${address.toString(16)}`);
  assert.equal(new Set(matches.map(entry => Number(entry.to))).size, 1);
  return Number(matches[0].to);
};

test("Data Utility hook continuations preserve the native branch positions on blue", () => {
  for (const [site, blue] of [[0xC0061F2C, 0xC0058788], [0xC00624F4, 0xC0058C9C], [0xC0062518, 0xC0058CC0]]) {
    assert.equal(translated(site), blue);
    assert.equal(translated(site + 4), blue + 4);
  }
  assert.equal(translated(0xC0061988), 0xC0058308);
  assert.equal(translated(0xC00626F0), 0xC0058E68);
});

test("the hook registry accepts the three grouped-navigation hooks on every runtime build", () => {
  for (const suffix of ["", "-stock", "-synth"]) {
    const runtime = JSON.parse(readFileSync(new URL(`../data/patches/script-runtime${suffix}.json`, import.meta.url), "utf8"));
    const result = checkHooks([runtime]);
    assert.ok(result.ok, result.reasons.join("\n"));
    assert.equal(runtime.hooks.filter(hook => hook.chain === "data-util-screen").length, 5);
  }
});

test("the blue IMPORT PATTERN picker counts its parent function as the third entry", () => {
  const runtime = JSON.parse(readFileSync(new URL("../data/patches/script-runtime-synth.json", import.meta.url), "utf8"));
  const counter = runtime.changes.find(change => change.file === 0x5E1D8);
  assert.ok(counter, "the native picker counter index is corrected at its source");
  assert.equal(counter.bytes, "0210a0e3");
});

for (const [build, path, blue] of [["red", process.env.E2_STOCK_VSB, false], ["Hacktribe", process.env.E2_VSB, false], ["blue", process.env.E2_BLUE_VSB, true]]) {
  test(`Data Utility hook signatures match the ${build} original`, { skip: path ? false : "firmware original not configured" }, () => {
    const image = readFileSync(path);
    const word = address => image.readUInt32LE((blue ? translated(address) : address) - 0xC0000000 + 0x100);
    assert.equal(word(0xC0061F2C), 0xE5902020, `${build}: list EXIT loads the current state`);
    assert.equal(word(0xC00624F4), 0xE3A0000F, `${build}: confirmed screen request`);
    assert.equal(word(0xC0062518), 0xE3A0000F, `${build}: stopped screen request`);
    assert.equal(word(0xC00624F8), 0xE3A01000, `${build}: confirmed request clears the argument`);
    assert.equal(word(0xC006251C), 0xE8BD4010, `${build}: stopped request restores the caller`);
    if (blue) assert.equal(image.readUInt32LE(0x5E1D8), 0xE3A01001, "the original blue picker counts from the second entry");
  });
}
