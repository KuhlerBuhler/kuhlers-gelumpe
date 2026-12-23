#!/usr/bin/env node
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { freeRunsOf } from "../data/patch-ram.mjs";
import { selectFor } from "../src/patch.mjs";
import { declaredAreas, writtenAreas } from "../src/ramspans.mjs";
import { BUILDS, builderWindows, hex, subtract, union } from "./patch-space-report.mjs";
import { ensureRuntimePatches } from "./patch/ensure-runtime.mjs";

const ROOT = new URL("../", import.meta.url);
const BASE = 0xC0000000;
const HEADER = 0x100;
export const layoutPath = () => process.env.E2_PATCH_LAYOUT ?? fileURLToPath(new URL("data/patch-layout.json", ROOT));
const read = path => JSON.parse(readFileSync(new URL(path, ROOT), "utf8"));
const clash = (a, b) => a.start < b.end && b.start < a.end;

export function selectedPatches(build) {
  const set = read(build === "synth" ? "data/patches/blech-synth.json" : "data/patches/blech.json");
  const entries = set.patches.map(path => ({ path, patch: read(path) }));
  const selected = selectFor(entries.map(e => e.patch), build);
  if (selected.reasons.length) throw new Error(selected.reasons.join("; "));
  return entries.filter(e => selected.patches.includes(e.patch));
}

export function hookAreas(patch, build, known = read("data/known-releases.json")) {
  const hooks = (known.builds[build] ?? []).filter(r => r[3] === -1).map(r => ({ start: BASE + r[0] - HEADER, end: BASE + r[0] - HEADER + r[1] }));
  for (const hook of patch.hooks ?? []) {
    const start = Number(hook.site);
    const area = writtenAreas(patch, { strict: true }).find(a => a.start <= start && start < a.end);
    hooks.push({ start, end: area?.end ?? start + 4 });
  }
  return union(hooks);
}

const windowKey = name => name.toLowerCase().replace(/_(at|start)$/, "").replace(/_code$/, "");
const builderOf = patch => {
  const source = (patch.ram ?? []).map(r => r.source?.split(":")[0]).find(s => s?.endsWith(".py"));
  return source ?? Object.keys(patch.sources ?? {}).find(s => s.endsWith(".py")) ?? `tools/patch/${patch.id.replace(/-synth$|-stock$/, "").replaceAll("-", "_")}.py`;
};

export function classifiedWrites(patch, build, windows = builderWindows()) {
  const ownWindows = windows.filter(w => w.file === builderOf(patch));
  const known = read("data/known-releases.json");
  const surface = union([
    ...freeRunsOf(build).filter(r => r.start >= BASE && r.end <= BASE + 0x200000),
    ...ownWindows.filter(w => w.start >= BASE && w.end <= BASE + 0x200000 && !/STATE/.test(w.name)),
  ]);
  const hooks = hookAreas(patch, build);
  const firmwareSites = [];
  const code = writtenAreas(patch, { strict: true }).flatMap(a => subtract([a], hooks)).filter(a => {
    if (surface.some(r => r.start <= a.start && a.end <= r.end)) return true;
    if ((known.builds[build] ?? []).some(r => (r[3] === 0 || r[3] === 255) && BASE + r[0] - HEADER <= a.start && a.end <= BASE + r[0] - HEADER + r[1])) return true;
    if (surface.some(r => clash(a, r))) throw new Error(`${patch.id}: change crosses the code surface at ${hex(a.start)}`);
    firmwareSites.push(a);
    return false;
  });
  return { code, firmwareSites };
}

export function measuredPlaces(patch, build, windows = builderWindows()) {
  const ownWindows = windows.filter(w => w.file === builderOf(patch));
  const writes = classifiedWrites(patch, build, windows).code;
  const places = [];
  const groups = new Map();
  for (const area of writes) {
    const overflow = ownWindows.find(w => w.start <= area.start && area.start < w.end && area.end > w.end);
    if (overflow) throw new Error(`${patch.id}: code exceeds builder window ${overflow.name}`);
    const fits = ownWindows.filter(w => w.start <= area.start && area.end <= w.end).sort((a, b) => (a.start !== area.start) - (b.start !== area.start) || a.end - a.start - (b.end - b.start));
    const window = fits[0];
    const group = window && groups.get(window.name);
    if (group) {
      group.start = Math.min(group.start, area.start);
      group.end = Math.max(group.end, area.end);
    } else {
      const place = { kind: "code", key: window ? windowKey(window.name) : "code", start: area.start, end: area.end, limit: window?.end ?? area.end };
      places.push(place);
      if (window) groups.set(window.name, place);
    }
  }
  for (const area of declaredAreas(patch).own) {
    const sourceSymbol = area.source?.split(":")[1] ?? "";
    if (/^(CODE\d?|STORE_CODE|PROTECTION_CODE|PERSISTENCE_CODE|SEEK_CODE|TRANSPORT|MORE\d?|LANG)(_END)?$/.test(sourceSymbol)
      && places.some(p => p.end <= area.start && area.end <= p.limit)) continue;
    const window = ownWindows.filter(w => w.start <= area.start && area.end <= w.end).sort((a, b) => a.end - a.start - (b.end - b.start))[0];
    places.push({ kind: "state", key: window ? windowKey(window.name) : `state_${(area.source?.split(":")[1] ?? "area").toLowerCase()}`, start: area.start, end: area.end, limit: window?.end ?? area.end });
  }
  return places;
}

export function measureLayout() {
  const windows = builderWindows();
  const entries = new Map();
  for (const build of BUILDS) {
    const selected = selectedPatches(build);
    const measured = selected.map(e => ({ ...e, places: measuredPlaces(e.patch, build, windows) }));
    const occupied = measured.flatMap(e => e.places.map(p => ({ ...p, owner: e.path })));
    for (const entry of measured) {
      const places = {};
      const keys = new Set();
      for (const p of entry.places) {
        let key = p.key;
        if (p.kind === "state" && !key.startsWith("state")) key = `state_${key}`;
        if (p.kind === "code" && key.startsWith("state")) key = `code_${key}`;
        let i = 2;
        const stem = key;
        while (keys.has(key)) key = `${stem}${i++}`;
        keys.add(key);
        let end = p.limit;
        for (const other of occupied) {
          if (other.owner === entry.path && other.start === p.start && other.kind === p.kind) continue;
          if (other.start >= p.end && other.start < end) end = other.start;
          if (other.owner !== entry.path && clash(p, other)) throw new Error(`${build}: ${entry.path} overlaps ${other.owner}`);
        }
        places[key] = { at: hex(p.start), length: p.end - p.start, size: end - p.start };
      }
      if (!Object.keys(places).length) continue;
      const existing = entries.get(entry.path);
      if (existing) {
        if (Object.keys(existing.places).join() !== Object.keys(places).join()) throw new Error(`${entry.path}: measurements differ between builds`);
        for (const [key, p] of Object.entries(places)) {
          const old = existing.places[key];
          if (old.at !== p.at || old.length !== p.length) throw new Error(`${entry.path} ${key}: measurements differ between builds`);
          old.size = Math.min(old.size, p.size);
        }
        existing.builds.push(build);
      }
      else entries.set(entry.path, { builds: [build], places });
    }
  }
  const pinned = pinnedPlaces(windows);
  return { format: "gelumpe-patch-layout", version: 1, pinned,
    places: Object.fromEntries([...entries].sort(([a], [b]) => a.localeCompare(b)).map(([path, e]) => [path, { builds: e.builds, ...e.places }])) };
}

function pinnedPlaces(windows) {
  const reserved = (file, name, by, builds = BUILDS) => {
    const w = windows.find(w => w.file === `tools/patch/${file}.py` && w.name === name);
    if (!w) throw new Error(`missing pinned window ${file}:${name}`);
    return { at: hex(w.start), size: w.end - w.start, builds, by };
  };
  return [
    reserved("script_hooks", "MORE3_START", "src/remote.mjs"),
    reserved("script_hooks", "MORE_START", "src/remote.mjs"),
    reserved("blech_sysex", "CODE_AT", "src/firmware.mjs"),
    reserved("load_bar", "BAR_CODE", "src/session.mjs"),
    { at: "0xC0174000", size: 0x4000, builds: BUILDS, by: "data/map/firmware.mjs" },
    { at: "0xC0178000", size: 0x4000, builds: BUILDS, by: "data/map/firmware.mjs" },
    { at: "0xC017C000", size: 0x200, builds: BUILDS, by: "data/map/firmware.mjs" },
    { at: "0xC017C200", size: 0x200, builds: BUILDS, by: "data/map/firmware.mjs" },
    { at: "0xC01F7000", size: 0x1000, builds: BUILDS, by: "src/device-fx.mjs" },
    { at: "0xC014FCF0", size: 16, builds: ["synth"], by: "site/app/start.mjs" },
  ];
}

export function layoutDifferences(current, measured) {
  const reasons = [];
  if (current.format !== measured.format || current.version !== measured.version) reasons.push("layout format: differs");
  if (JSON.stringify(current.pinned) !== JSON.stringify(measured.pinned)) reasons.push("pinned: differs");
  for (const path of new Set([...Object.keys(current.places ?? {}), ...Object.keys(measured.places)])) {
    const old = current.places?.[path], next = measured.places[path];
    for (const key of new Set([...Object.keys(old ?? {}), ...Object.keys(next ?? {})])) {
      if (JSON.stringify(old?.[key]) !== JSON.stringify(next?.[key])) reasons.push(`${path} ${key}: ${JSON.stringify(old?.[key])} -> ${JSON.stringify(next?.[key])} (measurement differs)`);
    }
  }
  return reasons;
}

export function readLayout() { return JSON.parse(readFileSync(layoutPath(), "utf8")); }

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  try {
    if (process.argv.slice(2).some(a => a !== "--write")) throw new Error("usage: node tools/patch-layout.mjs [--write]");
    ensureRuntimePatches();
    const measured = measureLayout();
    if (process.argv.includes("--write")) writeFileSync(layoutPath(), JSON.stringify(measured, null, 2) + "\n");
    else {
      const reasons = layoutDifferences(readLayout(), measured);
      if (reasons.length) { process.stderr.write(reasons.join("\n") + "\n"); process.exitCode = 1; }
    }
  } catch (error) { process.stderr.write(error.message + "\n"); process.exitCode = 1; }
}
