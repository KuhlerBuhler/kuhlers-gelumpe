import { describe, test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { FX_CATALOG } from "../data/fx/catalog.mjs";
import { APPEND_FORMAT, appendPresets } from "../src/fx-append.mjs";
import { addPreset, menuLength, setMenuLength, recordOf, RECORD } from "../src/presets.mjs";
import { FxRecord } from "../src/record.mjs";
import { makeFirmwareWithArrays, makeRecord } from "./helpers.mjs";

const patch = JSON.parse(readFileSync(new URL("../data/patches/fx-catalog.json", import.meta.url), "utf8"));

test("data/patches/fx-catalog.json carries the catalog's insert and master effects as they are (node tools/fx-catalog-patch.mjs)", () => {
  assert.equal(patch.format, APPEND_FORMAT);
  const effects = FX_CATALOG.filter(p => p.kind === "ifx" || p.kind === "mfx").map(({ description, ...p }) => p);
  assert.deepEqual(patch.presets, JSON.parse(JSON.stringify(effects)));
  const used = new Set(effects.flatMap(p => p.stages.map(s => `${s.stage === "mfx" ? "mfx" : "ifx"}:${s.unit}`)));
  const carried = new Set(["ifx", "mfx"].flatMap(k => Object.keys(patch.units[`${k}_device`]).map(id => `${k}:${Number(id)}`)));
  assert.deepEqual([...carried].sort(), [...used].sort(), "the parameter lists of exactly the units the effects use");
});

test("an image whose preset tables are not known is refused, nothing is written", () => {
  const res = appendPresets(new Uint8Array(0x200100), patch);
  assert.equal(res.ok, false);
  assert.match(res.reasons[0], /Preset-Tabellen/);
});

test("the catalog starts at the slot behind Korg's 2.02 presets, Hacktribe's own inserts first", () => {
  assert.deepEqual(patch.first, { ifx: 39, mfx: 33 });
  const remakes = patch.presets.filter(p => p.hacktribe && p.kind === "ifx").map(p => p.name);
  assert.deepEqual(remakes, ["Lag", "KP2 Comp", "LP Drive", "LP Drive Res", "HP Drive", "HP Res Drive", "BP Drive", "BP Drive Res", "9/32 Delay", "3/32 Delay", "1/12 Delay"]);
  assert.deepEqual(patch.presets.filter(p => p.kind === "ifx").slice(0, 11).map(p => p.name), remakes, "on slots 39 to 49, as on Hacktribe");
});

test("Hacktribe's own master effects come first in the catalog, on 33 to 36 of Korg's 2.02", () => {
  const masters = patch.presets.filter(p => p.kind === "mfx");
  assert.deepEqual(masters.slice(0, 4).map(p => [p.name, p.hacktribe, p.stages[0].unitName]),
    [["Big Hall", true, "M_hall_reverb"], ["Plate Reverb", true, "M_wet_plate_reverb"], ["Tap Delay Sync", true, "M_tape_echo"], ["Tube Drive", true, "M_tubepre"]]);
  assert.ok(masters.slice(4).every(p => !p.hacktribe), "the catalog's own master effects behind them, from 37");
});

describe("a fixed order (`first`)", () => {
  const base = () => makeFirmwareWithArrays([{ kind: "ifx", slot: 1, record: makeRecord("ifx", { name: "Werk", devices: { ifx1: 24, ifx2: 0 } }) }], { patched: true });
  const pick = (bytes, ...names) => ({ ...patch, first: { ifx: menuLength(bytes, "ifx").value + 1, mfx: 33 }, presets: names.map(n => patch.presets.find(p => p.name === n)) });
  const name = (bytes, slot) => new FxRecord(bytes.slice(recordOf(bytes, "ifx", slot).file, recordOf(bytes, "ifx", slot).file + RECORD), "ifx").name;

  test("a file with the catalog of an older release in another order ends up as a fresh one", async () => {
    const bytes = await base();
    const at = menuLength(bytes, "ifx").value + 1;
    const fresh = appendPresets(bytes, pick(bytes, "Lag", "1/6 Delay", "1/24 Delay"));
    assert.equal(fresh.ok, true, fresh.reasons.join(" "));
    const older = appendPresets(bytes, { ...pick(bytes, "1/6 Delay", "1/24 Delay"), first: undefined });
    assert.equal(name(older.bytes, at), "1/6 Delay");
    const updated = appendPresets(older.bytes, pick(bytes, "Lag", "1/6 Delay", "1/24 Delay"));
    assert.equal(updated.ok, true, updated.reasons.join(" "));
    assert.deepEqual([at, at + 1, at + 2].map(s => name(updated.bytes, s)), ["Lag", "1/6 Delay", "1/24 Delay"]);
    assert.deepEqual(updated.bytes, fresh.bytes);
  });

  test("a slot with a preset that is not the patch's ends the fixed order, nothing of it is written over", async () => {
    const bytes = await base();
    const own = addPreset(bytes, "ifx", 1);
    assert.equal(own.ok, true, own.reasons.join(" "));
    const res = appendPresets(own.bytes, pick(bytes, "Lag", "1/6 Delay"));
    assert.equal(res.ok, true, res.reasons.join(" "));
    assert.deepEqual([own.slot, own.slot + 1, own.slot + 2].map(s => name(res.bytes, s)), [own.name, "Lag", "1/6 Delay"]);
  });
});

describe("Hacktribe's master effects on its own factory slots", () => {
  const mfx = name => makeRecord("mfx", { name, devices: { mfx: 59 } });
  const base = () => makeFirmwareWithArrays([{ kind: "ifx", slot: 1, record: makeRecord("ifx", { name: "Werk", devices: { ifx1: 24, ifx2: 0 } }) },
    { kind: "mfx", slot: 1, record: mfx("Werk") }, { kind: "mfx", slot: 2, record: mfx("Big Hall") }], { patched: true });
  const pick = (bytes, ...names) => ({ ...patch, first: { ifx: menuLength(bytes, "ifx").value + 1, mfx: menuLength(bytes, "mfx").value + 1 }, presets: names.map(n => patch.presets.find(p => p.name === n)) });
  const name = (bytes, slot) => new FxRecord(bytes.slice(recordOf(bytes, "mfx", slot).file, recordOf(bytes, "mfx", slot).file + RECORD), "mfx").name;

  test("Hacktribe keeps its own, takes no slot of the fixed order, and an update leaves the catalog where it is", async () => {
    const bytes = await base();
    const at = menuLength(bytes, "mfx").value + 1;
    const fresh = appendPresets(bytes, pick(bytes, "Big Hall", "Short Delay", "Tri Ping Pong"));
    assert.equal(fresh.ok, true, fresh.reasons.join(" "));
    assert.equal(name(fresh.bytes, 2), "Big Hall");
    assert.deepEqual([at, at + 1].map(s => name(fresh.bytes, s)), ["Short Delay", "Tri Ping Pong"], "the catalog right behind the factory slots");
    const older = appendPresets(bytes, { ...pick(bytes, "Short Delay", "Tri Ping Pong"), first: undefined });
    const updated = appendPresets(older.bytes, pick(bytes, "Big Hall", "Short Delay", "Tri Ping Pong"));
    assert.equal(updated.ok, true, updated.reasons.join(" "));
    assert.deepEqual(updated.bytes, fresh.bytes);
    assert.deepEqual(updated.added, [], "nothing is written over");
  });

  test("an update keeps the catalog and a displaced Big Hall at the end", async () => {
    const bytes = await makeFirmwareWithArrays([
      { kind: "mfx", slot: 1, record: mfx("Werk") },
      { kind: "mfx", slot: 10, record: mfx("Slicer") },
      { kind: "mfx", slot: 33, record: mfx("Short Delay") },
      { kind: "mfx", slot: 34, record: mfx("Big Hall") },
    ], { patched: true });
    setMenuLength(bytes, "mfx", 34);
    const updated = appendPresets(bytes, { ...patch, first: { mfx: 33 }, presets: ["Big Hall", "Short Delay"].map(n => patch.presets.find(p => p.name === n)) });
    assert.equal(updated.ok, true, updated.reasons.join(" "));
    assert.deepEqual(updated.bytes, bytes);
  });
});
