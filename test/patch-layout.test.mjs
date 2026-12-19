import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import PROTECTED from "../data/protected.mjs";
import { HIGH_RUNS, freeRunsOf } from "../data/patch-ram.mjs";
import { checkRam, checkRamPlacement } from "../src/ramspans.mjs";
import { checkHooks } from "../src/hooks.mjs";
import { BUILDS, addressLiterals, categoryOf, codeSurface } from "../tools/patch-space-report.mjs";
import { layoutDifferences, measureLayout, measuredPlaces, readLayout, selectedPatches } from "../tools/patch-layout.mjs";
import "./support/runtime.mjs";

const layout = readLayout();
const entries = build => Object.entries(layout.places).filter(([, p]) => p.builds.includes(build));
const slots = build => entries(build).flatMap(([path, p]) => Object.entries(p).filter(([key]) => key !== "builds").map(([key, value]) => ({ path, key, start: Number(value.at), end: Number(value.at) + value.size, ...value })));

test("layout agrees with measured patches and the check CLI", () => {
  assert.deepEqual(layoutDifferences(layout, measureLayout()), []);
  const run = spawnSync(process.execPath, ["tools/patch-layout.mjs"], { cwd: new URL("../", import.meta.url), encoding: "utf8" });
  assert.equal(run.status, 0, run.stderr);
});

test("layout changes are reported per JSON and place", () => {
  const next = structuredClone(layout);
  next.places["data/patches/dice.json"].code.length++;
  assert.match(layoutDifferences(layout, next).join("\n"), /data\/patches\/dice.json code:.*measurement differs/);
});

test("every measured place fits, covers its writes and does not overlap another place", () => {
  for (const build of BUILDS) {
    const places = slots(build);
    for (let i = 0; i < places.length; i++) {
      const a = places[i];
      assert.ok(a.length > 0 && a.length <= a.size, `${build}: ${a.path} ${a.key}`);
      for (const b of places.slice(i + 1)) assert.ok(a.end <= b.start || b.end <= a.start, `${build}: ${a.path} ${a.key} overlaps ${b.path} ${b.key}`);
    }
    const surface = codeSurface(build, layout);
    for (const p of places.filter(p => !p.key.startsWith("state"))) assert.ok(surface.some(r => r.start <= p.start && p.end <= r.end), `${build}: ${p.path} ${p.key} outside code surface`);
    for (const { path, patch } of selectedPatches(build)) {
      for (const area of measuredPlaces(patch, build)) assert.ok(places.some(p => p.path === path && p.start <= area.start && area.end <= p.start + p.length), `${build}: ${path} uncovered ${area.kind}`);
    }
  }
  assert.equal(layout.places["data/patches/dice.json"].code.size, 0x4E0);
  assert.equal(layout.places["data/patches/note-assistant.json"].code.size, 0x7D0);
});

test("selected sets satisfy RAM placement and hook contracts", () => {
  const image = PROTECTED.regions.find(r => r.id === "firmware-image");
  for (const build of BUILDS) {
    const patches = selectedPatches(build).map(e => e.patch);
    assert.deepEqual(checkRam(patches), [], build);
    assert.deepEqual(checkRamPlacement(patches, { free: [...freeRunsOf(build), ...HIGH_RUNS], regions: PROTECTED.regions, window: PROTECTED.ram.window, image }), [], build);
    assert.deepEqual(checkHooks(patches).reasons, [], build);
  }
});

test("pinned windows cover application references into allocated places", () => {
  for (const literal of addressLiterals().filter(l => categoryOf(l.file).hard)) {
    for (const build of BUILDS) {
      if (literal.file === "site/app/start.mjs" && literal.value === 0xC014FCF0 && build !== "synth") continue;
      if (!slots(build).some(p => p.start <= literal.value && literal.value < p.end)) continue;
      assert.ok(layout.pinned.some(p => p.builds.includes(build) && Number(p.at) <= literal.value && literal.value < Number(p.at) + p.size), `${build}: ${literal.file}:${literal.line} has an unpinned app address`);
    }
  }
  const data = JSON.parse(readFileSync(new URL("../data/patch-layout.json", import.meta.url), "utf8"));
  assert.equal(data.format, "gelumpe-patch-layout");
  assert.equal(data.version, 1);
});


test("sparse writes in one builder window measure their footprint including the hole", () => {
  const patch = { id: "dice", changes: [
    { file: 0x18A100, bytes: "00000000" },
    { file: 0x18A108, bytes: "00000000" },
  ], ram: [] };
  const places = measuredPlaces(patch, "stock");
  assert.equal(places.length, 1);
  assert.equal(places[0].key, "code");
  assert.equal(places[0].end - places[0].start, 12);
});

test("unused declared code tails remain code slack", () => {
  assert.equal(layout.places["data/patches/sample-swap.json"].code1.size, 0x1000);
  assert.ok(!Object.keys(layout.places["data/patches/sample-swap.json"]).some(k => k.startsWith("state_code")));
});


test("a write crossing the known allocation surface is rejected", () => {
  const patch = { id: "unknown", changes: [{ file: 0x150378, bytes: "0000000000000000" }], ram: [] };
  assert.throws(() => measuredPlaces(patch, "stock", []), /change crosses the code surface/);
});

test("code cannot grow past its builder window into adjacent free room", () => {
  const patch = { id: "dice", changes: [{ file: 0x18A8FC, bytes: "0000000000000000" }], ram: [] };
  assert.throws(() => measuredPlaces(patch, "stock"), /exceeds builder window CODE_AT/);
});


test("all application pin bases are recorded independently of measured places", () => {
  const required = [
    [0xC0150300, "src/remote.mjs"], [0xC018D000, "src/remote.mjs"],
    [0xC0172100, "src/firmware.mjs"], [0xC0174000, "data/map/firmware.mjs"],
    [0xC0178000, "data/map/firmware.mjs"], [0xC017C000, "data/map/firmware.mjs"],
    [0xC017C200, "data/map/firmware.mjs"], [0xC01F7000, "src/device-fx.mjs"],
    [0xC014FCF0, "site/app/start.mjs"],
  ];
  for (const [at, by] of required) assert.ok(layout.pinned.some(p => Number(p.at) === at && p.by === by), `${by}: missing pin`);
});
