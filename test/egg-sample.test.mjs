import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { PATCH_FORMAT, fromHex } from "../src/patch.mjs";
import { CHAINS } from "../data/hooks.mjs";
import { freeRunsOf } from "../data/patch-ram.mjs";

// The egg's sample on slot 500 (tools/patch/egg_sample.py, docs/hintergrund/firmware-extras.md, Sample 500): loader and
// decoder at EGG_CODE, BLECH as 16,000 bytes of ADPCM in pieces over free runs of the image.
const read = path => JSON.parse(readFileSync(new URL(`../${path}`, import.meta.url), "utf8"));
const HACK = read("data/patches/egg-sample.json");
const STOCK = read("data/patches/egg-sample-stock.json");
const EGG_CODE = 0xc01ad200;
const VOICE_SITE = 0xc00997a4;
const LANG = [0xc016c000, 0xc0170000];
const ram = file => file - 0x100 + 0xc0000000;

test("both variants have the v1 format, start with the entry at EGG_CODE and declare no RAM", () => {
  for (const [patch, build] of [[HACK, "hacktribe"], [STOCK, "stock"]]) {
    assert.equal(patch.format, PATCH_FORMAT);
    assert.equal(patch.id, "egg-sample");
    assert.deepEqual(patch.builds, [build]);
    assert.deepEqual(patch.ram, []);
    const code = Buffer.from(fromHex(patch.changes[0].bytes));
    assert.equal(ram(patch.changes[0].file), EGG_CODE);
    assert.equal(code.readUInt32LE(4), 0x53474745, "the magic word the runtime looks for");
    for (const i of [0, 2, 3]) assert.equal(code[4 * i + 3], 0xea, `entry word ${i} is a branch`);
  }
});

test("the pieces hold 16,000 bytes, lie in free runs of their build and stay out of lang-de's area", () => {
  for (const [patch, build] of [[HACK, "hacktribe"], [STOCK, "stock"]]) {
    const runs = freeRunsOf(build);
    const data = patch.changes.filter(c => /piece \d+ of/.test(c.note));
    assert.equal(data.reduce((n, c) => n + c.bytes.length / 2, 0), 16000, build);
    for (const c of patch.changes.filter(c => ram(c.file) !== VOICE_SITE)) {
      const start = ram(c.file), end = start + c.bytes.length / 2;
      assert.ok(runs.some(r => r.start <= start && end <= r.end), `${build} ${start.toString(16)} in no free run`);
      assert.ok(end <= LANG[0] || start >= LANG[1], `${build} ${start.toString(16)} in lang-de's area`);
      assert.match(c.expect, /^[0-9a-f]{64}$/);
    }
  }
});

test("only Hacktribe hooks the voice's slot lookup; Korg's build lets 499 through in ht-osc", () => {
  assert.deepEqual(HACK.hooks.map(h => [Number(h.site), h.chain]), [[VOICE_SITE, "egg-sample"]]);
  assert.ok(CHAINS["egg-sample"].some(stage => stage.sites.includes(VOICE_SITE)));
  assert.deepEqual(HACK.startPhase.map(s => ram(s.file)), [VOICE_SITE, EGG_CODE]);
  assert.deepEqual(STOCK.hooks, []);
  assert.equal(STOCK.startPhase, undefined);
  const osc = read("data/patches/ht-osc.json");
  assert.ok(osc.hooks.some(h => Number(h.site) === VOICE_SITE && /499/.test(h.note)));
});

test("the BLECH set carries both variants", () => {
  const set = read("data/patches/blech.json").patches;
  assert.ok(set.includes("data/patches/egg-sample.json") && set.includes("data/patches/egg-sample-stock.json"));
});
