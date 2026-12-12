#!/usr/bin/env node
/**
 * How the BLECH sets use the free room of the firmware image: a report, no check (docs/hintergrund/patch-effizienz.md).
 *
 *   node tools/patch-space-report.mjs [--stock SYSTEM.VSB] [--hacktribe SYSTEM.VSB] [--synth SYSTEM.VSB]
 *                                     [--out report.md] [--json report.json] [--min-bytes 64]
 *
 * Per build (Korg's red, Hacktribe, the native synth) it lists what each patch writes and declares in the code surface
 * (image free runs plus windows from data/patch-layout.json), the gaps nobody claims, a packing simulation, code that appears twice in the patches and code
 * that is already in the original firmware. The firmware is optional (E2_STOCK_VSB, E2_VSB, E2_BLUE_VSB work too); without
 * it that one section says so. Nothing of the firmware is written anywhere, the report holds addresses and sizes only.
 */
import { execFileSync } from "node:child_process";
import { existsSync, readFileSync, readdirSync, statSync, writeFileSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";
import { selectFor } from "../src/patch.mjs";
import { identifyBase } from "../src/firmware.mjs";
import { declaredAreas, writtenAreas } from "../src/ramspans.mjs";
import { HIGH_RUNS, SYNTH_FREE_RUNS, freeRunsOf } from "../data/patch-ram.mjs";
import { ensureRuntimePatches } from "./patch/ensure-runtime.mjs";

const ROOT = fileURLToPath(new URL("../", import.meta.url));
const BASE = 0xC0000000;
const HEADER = 0x100;
const PAYLOAD = 0x200000;
export const BUILDS = ["stock", "hacktribe", "synth"];
const BUILD_LABEL = { stock: "Korg red 2.02 (stock)", hacktribe: "Hacktribe 2.02", synth: "native Synth (blue) 2.02" };
const ENV_VSB = { stock: "E2_STOCK_VSB", hacktribe: "E2_VSB", synth: "E2_BLUE_VSB" };
const RESERVE_WORDS = /^(the rest of|unused|the (first|second) code area)|kept free as a reserve/i;
const ALIGN = 4;
const TOP = 25;

export const hex = n => `0x${n.toString(16).toUpperCase()}`;
const span = (start, end) => `${hex(start)}..${hex(end)}`;
const kib = n => `${(n / 1024).toFixed(2)} KiB`;
const bytes = n => `${n.toLocaleString("en-US")} B`;

// ---- intervals, half open [start, end)

/** Sorted, merged copy of a list of intervals. */
export function union(list) {
  const sorted = list.filter(a => a.end > a.start).map(a => ({ start: a.start, end: a.end })).sort((a, b) => a.start - b.start);
  const out = [];
  for (const a of sorted) {
    const last = out.at(-1);
    if (last && a.start <= last.end) last.end = Math.max(last.end, a.end);
    else out.push(a);
  }
  return out;
}

/** The parts of `runs` that no interval of `taken` covers. */
export function subtract(runs, taken) {
  const cut = union(taken);
  const out = [];
  for (const run of union(runs)) {
    let at = run.start;
    for (const t of cut) {
      if (t.end <= at || t.start >= run.end) continue;
      if (t.start > at) out.push({ start: at, end: t.start });
      at = Math.max(at, t.end);
    }
    if (at < run.end) out.push({ start: at, end: run.end });
  }
  return out;
}

const size = list => list.reduce((n, a) => n + a.end - a.start, 0);
const largest = list => list.reduce((best, a) => (a.end - a.start > (best ? best.end - best.start : 0) ? a : best), null);
const clip = (a, runs) => runs.map(r => ({ ...a, start: Math.max(a.start, r.start), end: Math.min(a.end, r.end) })).filter(c => c.end > c.start);

// ---- ARM words with fwmap's masking (tools/patch/fwmap.py:_mask)

/** A word with branch offsets, pc-relative load offsets and pointers into the 128 MiB above 0xC0000000 made equal. */
export function maskWord(w) {
  if ((w & 0x0E000000) >>> 0 === 0x0A000000) return (w & 0xFF000000) >>> 0;
  if ((w & 0x0E1F0000) >>> 0 === 0x041F0000) return (w & ~0x00800FFF) >>> 0;
  if (w >>> 0 >= BASE && w >>> 0 < BASE + 0x08000000) return BASE;
  return w >>> 0;
}

/** Target of a B, BL or BLX (immediate) at `at`, or null. */
export function branchTarget(w, at) {
  if ((w & 0x0E000000) >>> 0 !== 0x0A000000) return null;
  const off = ((w & 0x00FFFFFF) << 8) >> 6;
  const h = w >>> 28 === 0xF ? ((w >>> 24) & 1) << 1 : 0;
  return (at + 8 + off + h) >>> 0;
}
const isBl = w => w >>> 28 !== 0xF && (w & 0x0F000000) >>> 0 === 0x0B000000;
const words = (u8, start) => {
  const skip = (ALIGN - (start % ALIGN)) % ALIGN;
  const n = Math.max(0, Math.floor((u8.length - skip) / 4));
  if (!n) return { at: start + skip, w: new Uint32Array(0) };
  const view = new DataView(u8.buffer, u8.byteOffset + skip, n * 4);
  return { at: start + skip, w: Uint32Array.from({ length: n }, (_, i) => view.getUint32(i * 4, true)) };
};

// ---- the sets

const readJson = path => JSON.parse(readFileSync(join(ROOT, path), "utf8"));

/** The patches of the BLECH set chosen for a build, as the patcher picks them. */
export function chosenSet(build) {
  const set = readJson(build === "synth" ? "data/patches/blech-synth.json" : "data/patches/blech.json");
  const picked = selectFor(set.patches.map(readJson), build);
  if (picked.reasons.length) throw new Error(`${build}: ${picked.reasons.join("; ")}`);
  return picked.patches;
}

/** The bytes a change writes, at its RAM address; null for a field or a copy, whose bytes come from the firmware. */
function changeBytes(change, base) {
  if (typeof change.bytes === "string" && Number.isInteger(change.file)) {
    return { start: change.file - HEADER + BASE, u8: Uint8Array.from(change.bytes.match(/../g) ?? [], h => parseInt(h, 16)) };
  }
  if (change.copy && base && Number.isInteger(change.file)) {
    const u8 = base.slice(change.copy.file, change.copy.file + change.copy.length);
    return { start: change.file - HEADER + BASE, u8, copied: change.copy.file - HEADER + BASE };
  }
  return null;
}

/**
 * Everything a set holds in the free runs: written bytes (`code`, which may be data too) and declared RAM (`ram`, or
 * `reserve` where the entry says it is room kept free). Each piece is clipped to the runs.
 */
export function claimsOf(patches, free, extra = []) {
  const out = [];
  for (const patch of patches) {
    for (const a of writtenAreas(patch)) for (const c of clip(a, free)) out.push({ patch: patch.id, kind: "code", start: c.start, end: c.end, what: a.what });
    for (const a of declaredAreas(patch).own) {
      const kind = RESERVE_WORDS.test(a.what) ? "reserve" : "ram";
      for (const c of clip(a, free)) out.push({ patch: patch.id, kind, start: c.start, end: c.end, what: a.what, source: a.source });
    }
  }
  for (const e of extra) for (const c of clip(e, free)) out.push({ ...e, start: c.start, end: c.end });
  return out.sort((a, b) => a.start - b.start);
}

// ---- the places the builders hardcode

const constRe = /^([A-Z][A-Z0-9_]*)\s*=\s*([^#\n]+)/;
const pairRe = /^([A-Z][A-Z0-9_]*),\s*([A-Z][A-Z0-9_]*)\s*=\s*([^,#]+),\s*([^#\n]+)/;

/** Constants of a builder that are a hex literal, another constant, or one of those plus a number. */
export function builderConstants(text) {
  const values = new Map();
  const value = expr => {
    const m = expr.trim().match(/^(0x[0-9A-Fa-f]+|\d+|[A-Z][A-Z0-9_]*)(?:\s*([+-])\s*(0x[0-9A-Fa-f]+|\d+))?$/);
    if (!m) return null;
    const first = /^[A-Z]/.test(m[1]) ? values.get(m[1]) : Number(m[1]);
    if (first === undefined || first === null || Number.isNaN(first)) return null;
    return m[2] ? (m[2] === "+" ? first + Number(m[3]) : first - Number(m[3])) : first;
  };
  for (const line of text.split("\n")) {
    const pair = line.match(pairRe);
    if (pair) {
      const left = value(pair[3]), right = value(pair[4]);
      if (left !== null) values.set(pair[1], left);
      if (right !== null) values.set(pair[2], right);
      continue;
    }
    const m = line.match(constRe);
    if (!m) continue;
    const v = value(m[2]);
    if (v !== null) values.set(m[1], v);
  }
  return values;
}

/** Reserved code and state windows from builder constants. Lengths are measured separately from built patches. */
export function builderWindows(dir = join(ROOT, "tools/patch")) {
  const out = [];
  for (const name of readdirSync(dir).filter(f => f.endsWith(".py") && !f.startsWith("test_")).sort()) {
    const values = builderConstants(readFileSync(join(dir, name), "utf8"));
    for (const [key, start] of values) {
      const stem = key.replace(/_(AT|START)$/, "");
      if (/(?:_END|_SIZE|_BYTES)$/.test(key)) continue;
      let end = values.get(`${stem}_END`);
      if (end === undefined && /^(STATE|CODE|TABLE)$/.test(key)) {
        const count = values.get(`${key}_SIZE`) ?? values.get(`${key}_BYTES`);
        if (count !== undefined) end = start + count;
      }
      if (name === "user_samples.py" && key === "STATE") end = values.get("PATH");
      if (!Number.isInteger(start) || !Number.isInteger(end) || end <= start) continue;
      if (start < BASE || end > BASE + PAYLOAD) continue;
      out.push({ name: key, file: `tools/patch/${name}`, start, end });
    }
  }
  return out;
}

export function readLayout() {
  const path = process.env.E2_PATCH_LAYOUT ?? join(ROOT, "data/patch-layout.json");
  return existsSync(path) ? JSON.parse(readFileSync(path, "utf8")) : null;
}

/** Image room available to code, including the reserved windows around existing patches. */
export function codeSurface(build, layout = readLayout()) {
  const free = freeRunsOf(build).filter(r => r.end <= BASE + PAYLOAD);
  const places = Object.values(layout?.places ?? {}).filter(p => p.builds.includes(build));
  const code = places.flatMap(p => Object.entries(p).filter(([key]) => !key.startsWith("state") && key !== "builds" && key !== "exports")
    .map(([, p]) => ({ start: Number(p.at), end: Number(p.at) + p.size }))
    .filter(p => p.start >= BASE && p.end <= BASE + PAYLOAD));
  return union([...free, ...code]);
}

function windowOf(block, windows) {
  const fits = windows.filter(w => w.start <= block.start && block.end <= w.end);
  const exact = fits.filter(w => w.start === block.start);
  return (exact.length ? exact : fits).sort((a, b) => a.end - a.start - (b.end - b.start))[0] ?? null;
}

// ---- who names an address of a block

const SCAN_DIRS = ["src", "site/app", "bin", "src-tauri/src", "data", "tools/emu", "tools/ci", "tools/device", "test"];
// Maps of the free room and measurement traces describe RAM, they do not use a block. data/patches is the set itself.
// data/lang holds addresses of Korg's texts in one build's firmware, not of patch blocks.
const SCAN_SKIP = /^(data\/patches\/|data\/traces\/|data\/emu\/|data\/lang\/|data\/patch-ram\.mjs$|data\/known-ram\.mjs$|tools\/emu\/\.venv\/)/;
const SCAN_EXT = /\.(mjs|js|cjs|py|rs|json)$/;

/** Category of a file that names an address: hard ones pin a block for the app or the protocol. */
export function categoryOf(file) {
  if (file === "data/dev-closed.mjs") return { id: "traces", label: "DEV MODE closed list, generated from emulator traces", hard: false };
  if (/^data\/script\//.test(file)) return { id: "plugin-api", label: "plugin API objects", hard: false };
  if (/^(src|site|bin|src-tauri)\//.test(file) || /^data\/map\//.test(file)) return { id: "app", label: "app", hard: true };
  if (/^tools\/emu\//.test(file)) return { id: "emulator", label: "emulator cases", hard: false };
  if (/^test\//.test(file)) return { id: "tests", label: "tests", hard: false };
  return { id: "tools", label: "tools and data", hard: false };
}

function stripComment(line, file) {
  if (file.endsWith(".py")) return line.replace(/#.*$/, "");
  if (/^\s*(\*|\/\*|\/\/)/.test(line)) return "";
  return line.replace(/\/\/.*$/, "");
}

/** Every hex literal 0xC0000000 to 0xC0200000 in code outside the set, with file and line. */
export function addressLiterals(root = ROOT) {
  const out = [];
  const walk = dir => {
    let entries;
    try { entries = readdirSync(join(root, dir), { withFileTypes: true }); } catch { return; }
    for (const e of entries) {
      const path = `${dir}/${e.name}`;
      if (e.name.startsWith(".") || e.name === "node_modules" || SCAN_SKIP.test(path)) continue;
      if (e.isDirectory()) walk(path);
      else if (SCAN_EXT.test(e.name) && statSync(join(root, path)).size < 2_000_000) {
        readFileSync(join(root, path), "utf8").split("\n").forEach((line, i) => {
          const code = stripComment(line, path);
          for (const m of code.matchAll(/0x([cC]0[0-9a-fA-F]{6})(?![0-9a-fA-F])/g)) {
            const before = code.slice(0, m.index);
            // an address inside a JS string is a note or evidence ("derived:vsb-table/0x..."), not a value the code uses
            if (!path.endsWith(".py") && ((before.match(/"/g) ?? []).length % 2 || (before.match(/`/g) ?? []).length % 2)) continue;
            const value = parseInt(m[1], 16);
            // the end of a range ("to:", "end:", "_END", "< 0x...") is the first byte behind it; the start names the block
            if (/(\bto|\bend|_END|<)\s*[:=]?\s*$/i.test(before)) continue;
            if (value < BASE + PAYLOAD) out.push({ value, file: path, line: i + 1 });
          }
        });
      }
    }
  };
  for (const dir of SCAN_DIRS) walk(dir);
  return out;
}

// The VSB image in the flash (docs/speicherbereiche.md, "Flash: bekannte Karte").
const IMAGE_FLASH = { start: 0x20000, end: 0x220000 };

/** The flash sectors the patches keep records in (FLASH_* constants of tools/patch), and whether one lies in the image. */
export function flashRecords(dir = join(ROOT, "tools/patch")) {
  const out = [];
  for (const name of readdirSync(dir).filter(f => /\.(py|s)$/.test(f) && !f.startsWith("test_")).sort()) {
    readFileSync(join(dir, name), "utf8").split("\n").forEach((line, i) => {
      const m = line.match(/^(?:\.equ\s+)?(FLASH_[A-Z0-9_]*)\s*[=,]\s*(0x[0-9A-Fa-f]+)/);
      if (!m || /(MAX|LIMIT|LEN)$/.test(m[1])) return;
      const at = Number(m[2]);
      if (at % 0x1000 || at < 0x10000 || at >= 0x1000000) return;
      out.push({ name: m[1], where: `tools/patch/${name}:${i + 1}`, at, inImage: IMAGE_FLASH.start <= at && at < IMAGE_FLASH.end });
    });
  }
  return out;
}

/** References from the bytes of one patch into a block of another: literal pointers and branch targets. */
function patchReferences(patches, blocks, base) {
  const refs = [];
  const owner = at => blocks.find(b => b.start <= at && at < b.end);
  for (const patch of patches) {
    for (const change of patch.changes ?? []) {
      const c = changeBytes(change, base);
      if (!c) continue;
      const { at, w } = words(c.u8, c.start);
      for (let i = 0; i < w.length; i++) {
        const here = at + i * 4;
        const code = i + 8 <= w.length ? codeLike(w, i, 8) : i >= 8 && codeLike(w, i - 8, 8);
        for (const [kind, target] of [["pointer", w[i]], ["branch", code ? branchTarget(w[i], here) : null]]) {
          if (target === null) continue;
          const b = owner(target);
          if (b && b.patch !== patch.id) refs.push({ block: b, from: patch.id, at: here, target, kind });
        }
      }
    }
  }
  return refs;
}

// ---- packing

/**
 * Grows one gap by moving the movable blocks that border it into other gaps, each into the smallest that holds it, as
 * long as one moves. Every gap is tried as the seed (the 20 largest), the one that grows most is returned with the moves.
 */
export function packGaps(free, blocks, movable, align = ALIGN) {
  let best = null;
  const seeds = subtract(free, blocks).sort((a, b) => b.end - b.start - (a.end - a.start)).slice(0, 20);
  for (const seed of seeds) {
    const pos = blocks.map(b => ({ ...b }));
    const moves = [];
    let room = seed;
    for (let progress = true; progress;) {
      progress = false;
      const holes = subtract(free, pos);
      room = holes.find(h => h.start <= seed.start && seed.start < h.end);
      const border = pos.filter(b => movable(b) && (b.end === room.start || b.start === room.end)).sort((a, b) => a.end - a.start - (b.end - b.start));
      for (const b of border) {
        const need = b.end - b.start;
        const at = h => Math.ceil(h.start / align) * align;
        const into = holes.filter(h => h !== room && at(h) + need <= h.end).sort((x, y) => x.end - x.start - (y.end - y.start))[0];
        if (!into) continue;
        moves.push({ ...b, to: at(into) });
        b.start = at(into);
        b.end = b.start + need;
        progress = true;
        break;
      }
    }
    if (!best || room.end - room.start > best.room.end - best.room.start) best = { room, moves };
  }
  return best ?? { room: null, moves: [] };
}

// ---- repeated code

// Most ARM instructions run always (condition 0xE); text, pictures and ADPCM rarely do. Jump tables and fills repeat one
// masked word and are left out by the second test.
const codeLike = (raw, i, k) => {
  let al = 0;
  const seen = new Set();
  for (let j = i; j < i + k; j++) {
    if (raw[j] >>> 28 === 0xE) al++;
    seen.add(maskWord(raw[j]));
  }
  return al * 10 >= k * 6 && seen.size * 2 >= k;
};
const hashAt = (m, i, k) => {
  let h = 0x811C9DC5;
  for (let j = i; j < i + k; j++) h = Math.imul(h ^ m[j], 0x01000193);
  return h >>> 0;
};

/** The written pieces of a set that hold words, flattened: raw and masked words, address, patch and piece of each. */
export function codeRegions(patches, free, base) {
  const pieces = [];
  for (const patch of patches) {
    for (const change of patch.changes ?? []) {
      const c = changeBytes(change, base);
      if (!c || !free.some(r => r.start <= c.start && c.start < r.end)) continue;
      const { at, w } = words(c.u8, c.start);
      if (w.length) pieces.push({ patch: patch.id, at, w, copied: c.copied ?? null });
    }
  }
  const total = pieces.reduce((n, p) => n + p.w.length, 0);
  const raw = new Uint32Array(total), m = new Uint32Array(total), addr = new Uint32Array(total), piece = new Int32Array(total);
  let i = 0;
  pieces.forEach((p, k) => p.w.forEach((w, j) => { raw[i] = w; m[i] = maskWord(w); addr[i] = p.at + j * 4; piece[i] = k; i++; }));
  return { pieces, raw, m, addr, piece };
}

/** Maximal runs of at least k equal masked words at two places of the patches, each pair once. */
export function repeatedRuns(regions, k) {
  const { raw, m, piece } = regions;
  const buckets = new Map();
  for (let i = 0; i + k <= m.length; i++) {
    if (piece[i] !== piece[i + k - 1] || !codeLike(raw, i, k)) continue;
    const h = hashAt(m, i, k);
    const list = buckets.get(h);
    if (list) list.push(i); else buckets.set(h, [i]);
  }
  const runs = [];
  let crowded = 0;
  for (const list of buckets.values()) {
    if (list.length < 2) continue;
    if (list.length > 64) { crowded++; continue; }
    for (let x = 0; x < list.length; x++) {
      for (let y = x + 1; y < list.length; y++) {
        const a = list[x], b = list[y];
        if (a > 0 && piece[a - 1] === piece[a] && piece[b - 1] === piece[b] && m[a - 1] === m[b - 1]) continue;
        let n = 0;
        while (b + n < m.length && a + n < b && piece[a + n] === piece[a] && piece[b + n] === piece[b] && m[a + n] === m[b + n]) n++;
        if (n < k) continue;
        let same = true;
        for (let j = 0; j < n && same; j++) same = raw[a + j] === raw[b + j];
        runs.push({ a, b, n, same });
      }
    }
  }
  return { runs: runs.sort((p, q) => q.n - p.n), crowded };
}

/** Function starts: the start of each piece and every BL target inside a piece. */
function functionsOf(regions) {
  const { raw, addr, piece } = regions;
  const index = new Map();
  for (let i = 0; i < addr.length; i++) index.set(addr[i], i);
  const starts = new Set();
  for (let i = 0; i < raw.length; i++) {
    if (i === 0 || piece[i] !== piece[i - 1]) starts.add(i);
    if (isBl(raw[i])) {
      const t = index.get(branchTarget(raw[i], addr[i]));
      if (t !== undefined) starts.add(t);
    }
  }
  const sorted = [...starts].sort((a, b) => a - b);
  return sorted.map((s, j) => {
    let e = j + 1 < sorted.length ? sorted[j + 1] : raw.length;
    while (e > s && piece[e - 1] !== piece[s]) e--;
    return { s, e };
  });
}

const grams = (m, s, e) => {
  const set = new Set();
  for (let i = s; i + 3 <= e; i++) set.add(`${m[i]},${m[i + 1]},${m[i + 2]}`);
  return set;
};
function lcs(m, s1, e1, s2, e2) {
  const n2 = e2 - s2;
  let prev = new Uint16Array(n2 + 1), cur = new Uint16Array(n2 + 1);
  for (let i = s1; i < e1; i++) {
    for (let j = 0; j < n2; j++) cur[j + 1] = m[i] === m[s2 + j] ? prev[j] + 1 : Math.max(prev[j + 1], cur[j]);
    [prev, cur] = [cur, prev];
  }
  return prev[n2];
}

/** Pairs of functions of at least k words whose masked words are alike (2 LCS / both lengths >= ratio) but not equal. */
export function similarFunctions(regions, k, ratio = 0.85) {
  const { m } = regions;
  const fns = functionsOf(regions).filter(f => f.e - f.s >= k && f.e - f.s <= 1024).map(f => ({ ...f, g: grams(m, f.s, f.e) }));
  fns.sort((a, b) => a.e - a.s - (b.e - b.s));
  const out = [];
  for (let x = 0; x < fns.length; x++) {
    const f = fns[x];
    for (let y = x + 1; y < fns.length; y++) {
      const g = fns[y];
      if ((f.e - f.s) / (g.e - g.s) < ratio) break;
      let common = 0;
      for (const t of f.g) if (g.g.has(t)) common++;
      if (common / (f.g.size + g.g.size - common || 1) < 0.5) continue;
      const l = lcs(m, f.s, f.e, g.s, g.e);
      const r = (2 * l) / (f.e - f.s + g.e - g.s);
      if (r >= ratio && r < 1) out.push({ a: f, b: g, lcs: l, ratio: r });
    }
  }
  return out.sort((p, q) => q.lcs - p.lcs);
}

/** Runs of at least k masked words of the patches that the original firmware holds too. */
export function firmwareRuns(regions, firmware, k) {
  const fw = words(firmware, BASE);
  const fm = Uint32Array.from(fw.w, maskWord);
  const index = new Map();
  for (let i = 0; i + k <= fm.length; i++) {
    if (!codeLike(fw.w, i, k)) continue;
    const h = hashAt(fm, i, k);
    const list = index.get(h);
    if (!list) index.set(h, [i]);
    else if (list.length < 8) list.push(i);
  }
  const { raw, m, piece } = regions;
  const runs = [];
  for (let i = 0; i + k <= m.length; i++) {
    if (piece[i] !== piece[i + k - 1] || !codeLike(raw, i, k)) continue;
    const list = index.get(hashAt(m, i, k));
    if (!list) continue;
    for (const f of list) {
      if (i > 0 && f > 0 && piece[i - 1] === piece[i] && m[i - 1] === fm[f - 1]) continue;
      let n = 0;
      while (i + n < m.length && f + n < fm.length && piece[i + n] === piece[i] && m[i + n] === fm[f + n]) n++;
      if (n >= k) runs.push({ i, f, n, fwAt: BASE + f * 4 });
    }
  }
  // one firmware place per stretch of patch code: the longest, a shorter one only where it covers words no longer one does
  const taken = new Uint8Array(m.length);
  return runs.sort((p, q) => q.n - p.n).filter(r => {
    let fresh = 0;
    for (let j = r.i; j < r.i + r.n; j++) fresh += taken[j] ? 0 : 1;
    if (fresh * 2 < r.n) return false;
    taken.fill(1, r.i, r.i + r.n);
    return true;
  });
}

// ---- one build

/** The whole report of one build as data. */
export function analyse(build, { firmware = null, minBytes = 64, literals = addressLiterals(), windows = builderWindows(), layout = readLayout() } = {}) {
  const k = Math.max(4, Math.round(minBytes / 4));
  const patches = chosenSet(build);
  const free = codeSurface(build, layout);
  const high = build === "synth" ? SYNTH_FREE_RUNS.filter(r => r.start >= BASE + PAYLOAD) : HIGH_RUNS;
  const lang = windows.find(w => w.name === "LANG" && w.file === "tools/patch/script_hooks.py");
  const extra = lang ? [{ patch: "lang-de", kind: "reserve", start: lang.start, end: lang.end, what: "slot of the optional patch lang-de (not in the set)", source: "tools/patch/script_hooks.py:LANG" }] : [];
  const claims = claimsOf(patches, free, extra);
  const claimed = union(claims);
  const gaps = subtract(free, claims);

  // blocks: one per claim; refs from outside the set and from other patches
  const blocks = claims.map((c, id) => ({ ...c, id, refs: [] }));
  for (const lit of literals) for (const b of blocks) if (b.start <= lit.value && lit.value < b.end) b.refs.push({ ...categoryOf(lit.file), where: `${lit.file}:${lit.line}`, value: lit.value });
  for (const r of patchReferences(patches, blocks, firmware)) {
    r.block.refs.push({ id: "patch", label: `patch ${r.from}`, hard: false, where: `${r.kind} at ${hex(r.at)}`, value: r.target });
  }

  // per patch
  const perPatch = new Map();
  const row = id => perPatch.get(id) ?? perPatch.set(id, { patch: id, windows: [], written: 0, ram: 0, reserve: 0, high: 0 }).get(id);
  for (const c of claims) row(c.patch)[c.kind === "code" ? "written" : c.kind] += c.end - c.start;
  for (const patch of patches) {
    for (const a of declaredAreas(patch).own) for (const c of clip(a, high)) row(patch.id).high += c.end - c.start;
  }
  const usedWindows = new Map();
  const assigned = Object.entries(layout?.places ?? {}).flatMap(([json, place]) => place.builds.includes(build)
    ? Object.entries(place).filter(([key, p]) => !key.startsWith("state") && typeof p?.at === "string")
      .map(([key, p]) => ({ file: json, name: key, start: Number(p.at), end: Number(p.at) + p.size, length: p.length })) : []);
  for (const b of blocks.filter(b => b.kind === "code")) {
    const w = windowOf(b, assigned.length ? assigned : windows);
    const key = w ? `${w.file}:${w.name}` : `derived:${b.patch}:${b.start}`;
    const after = gaps.find(g => g.start === b.end);
    const win = w ?? { name: "up to the next claimed byte", file: "derived", start: b.start, end: after ? after.end : b.end };
    if (!usedWindows.has(key)) usedWindows.set(key, { ...win, patch: b.patch });
    const entry = row(b.patch);
    if (!entry.windows.includes(key)) entry.windows.push(key);
  }
  for (const [key, w] of usedWindows) w.slack = size(subtract([w], claims)), w.key = key;
  for (const entry of perPatch.values()) {
    entry.windowList = entry.windows.map(k => usedWindows.get(k));
    entry.slack = size(subtract(union(entry.windowList), claims));
  }
  const slackTotal = size(subtract(union([...usedWindows.values()]), claims));

  // packing
  const pinned = b => b.refs.some(r => r.hard);
  const tied = b => b.refs.length > 0;
  const scenario = movable => {
    const move = blocks.filter(movable);
    const fixed = blocks.filter(b => !movable(b));
    const best = packGaps(free, blocks, movable);
    return { movable: move.length, fixed: fixed.length, largest: best.room, moves: best.moves, movedBytes: size(best.moves) };
  };
  const packing = {
    untied: scenario(b => !tied(b)),
    unpinned: scenario(b => !pinned(b)),
    all: { largest: { start: 0, end: size(gaps) } },
  };

  // repeated code and the firmware
  const regions = codeRegions(patches, free, firmware);
  const place = i => ({ patch: regions.pieces[regions.piece[i]].patch, at: regions.addr[i] });
  const rep = repeatedRuns(regions, k);
  const redundant = new Uint8Array(regions.m.length);
  for (const r of rep.runs) for (let j = 0; j < r.n; j++) redundant[r.b + j] = 1;
  const similar = similarFunctions(regions, k);
  let fwResult = null;
  if (firmware) {
    const runs = firmwareRuns(regions, firmware.subarray(HEADER, HEADER + PAYLOAD), k);
    const covered = new Uint8Array(regions.m.length);
    for (const r of runs) for (let j = 0; j < r.n; j++) covered[r.i + j] = 1;
    const fns = functionsOf(regions).filter(f => f.e - f.s >= k).map(f => {
      let c = 0;
      for (let i = f.s; i < f.e; i++) c += covered[i];
      return { ...f, covered: c };
    }).filter(f => f.covered * 2 >= f.e - f.s);
    fwResult = { runs, coveredBytes: covered.reduce((n, v) => n + v, 0) * 4, functions: fns };
  }

  return {
    build, k, minBytes: k * 4,
    free, freeBytes: size(free), claimedBytes: size(claimed), gaps, gapBytes: size(gaps), largestGap: largest(gaps),
    reserveBytes: size(union(claims.filter(c => c.kind === "reserve"))),
    patches: [...perPatch.values()].sort((a, b) => b.written + b.ram + b.reserve - (a.written + a.ram + a.reserve)),
    windows: [...usedWindows.values()], slackTotal,
    blocks, packing,
    repeated: { runs: rep.runs.map(r => ({ ...r, from: place(r.a), to: place(r.b) })), crowded: rep.crowded, savable: redundant.reduce((n, v) => n + v, 0) * 4 },
    similar: similar.map(s => ({ ...s, from: place(s.a.s), to: place(s.b.s), bytesA: (s.a.e - s.a.s) * 4, bytesB: (s.b.e - s.b.s) * 4 })),
    firmware: fwResult && {
      coveredBytes: fwResult.coveredBytes,
      runs: fwResult.runs.map(r => ({ ...r, from: place(r.i), copied: regions.pieces[regions.piece[r.i]].copied })),
      functions: fwResult.functions.map(f => ({ ...place(f.s), bytes: (f.e - f.s) * 4, covered: f.covered * 4 })),
    },
  };
}

// ---- markdown

const table = (head, rows) => [`| ${head.join(" | ")} |`, `|${head.map(() => "---").join("|")}|`, ...rows.map(r => `| ${r.join(" | ")} |`)].join("\n");

function reasonsText(block) {
  const by = new Map();
  for (const r of block.refs) {
    const list = by.get(r.label) ?? by.set(r.label, []).get(r.label);
    if (list.length < 3) list.push(r.where);
    else if (list.length === 3) list.push("...");
  }
  return [...by].map(([label, where]) => `${label} (${where.join(", ")})`).join("; ");
}

export function renderBuild(r, firmwareNote) {
  const out = [];
  out.push(`## ${BUILD_LABEL[r.build]}`, "");
  const after = r.packing.unpinned.largest, untied = r.packing.untied.largest;
  out.push(table(["Measure", "Bytes", "Kind"], [
    ["Code surface (image free runs plus patch windows)", bytes(r.freeBytes), "derived"],
    ["Written or declared by the set", bytes(r.claimedBytes), "derived"],
    ["Unclaimed, all gaps together", `${bytes(r.gapBytes)} (${kib(r.gapBytes)})`, "derived"],
    ["Largest contiguous gap now", `${bytes(r.largestGap ? r.largestGap.end - r.largestGap.start : 0)} at ${r.largestGap ? span(r.largestGap.start, r.largestGap.end) : "-"}`, "derived"],
    ["Largest after packing, moving only blocks nothing outside their builder names", `${bytes(untied ? untied.end - untied.start : 0)} at ${untied ? span(untied.start, untied.end) : "-"}`, "derived"],
    ["Largest after packing, moving every block the app does not name", `${bytes(after ? after.end - after.start : 0)} at ${after ? span(after.start, after.end) : "-"}`, "derived"],
    ["Upper bound: every block moves", bytes(r.packing.all.largest.end), "derived"],
    ["Unclaimed bytes inside the builders' windows (slack)", bytes(r.slackTotal), "derived"],
    ["Declared as kept free (reserve entries)", bytes(r.reserveBytes), "derived"],
    [`Repeated code in the patches, second copies (runs >= ${r.minBytes} B)`, bytes(r.repeated.savable), "derived, upper bound"],
    ["Patch code the original firmware holds too", r.firmware ? bytes(r.firmware.coveredBytes) : "no firmware", r.firmware ? "derived" : "open"],
  ]), "");

  out.push("### Patches", "", "Window: the reserved size in data/patch-layout.json, else the builder window or up to the next claimed byte. Lengths come from built patches. Slack: unclaimed bytes inside those windows.", "");
  out.push(table(["Patch", "Windows", "Measured layout code", "Written", "Slack", "RAM in image", "Reserve", "RAM above image"], r.patches.map(p => [
    p.patch,
    [...p.windowList.filter(w => w.file !== "derived").map(w => `${w.file.replace("tools/patch/", "")}:${w.name} ${span(w.start, w.end)}`),
      ...union(p.windowList.filter(w => w.file === "derived")).map(w => `derived ${span(w.start, w.end)}`)].join("<br>") || "-",
    p.windowList.some(w => w.length !== undefined) ? bytes(p.windowList.reduce((n, w) => n + (w.length ?? 0), 0)) : "-",
    bytes(p.written), bytes(p.slack), bytes(p.ram), bytes(p.reserve), bytes(p.high),
  ])), "");

  const gaps = [...r.gaps].sort((a, b) => b.end - b.start - (a.end - a.start));
  out.push(`### Gaps (${gaps.length}, the ${Math.min(TOP, gaps.length)} largest)`, "");
  out.push(table(["Range", "Bytes"], gaps.slice(0, TOP).map(g => [span(g.start, g.end), bytes(g.end - g.start)])), "");
  const small = gaps.filter(g => g.end - g.start < 64);
  out.push(`${small.length} gaps are below 64 bytes, ${bytes(size(small))} together.`, "");

  out.push("### Packing", "", "Each declared or written piece in the code surface is a block. A gap grows while a movable block at its edge fits into another gap (the smallest that holds it, 4-byte alignment); every one of the 20 largest gaps is tried, the best is shown.", "");
  out.push(table(["Scenario", "Movable blocks", "Blocks moved", "Bytes moved", "Largest contiguous after"], [
    ["Blocks nothing outside their builder names", r.packing.untied.movable, r.packing.untied.moves.length, bytes(r.packing.untied.movedBytes), bytes(untied ? untied.end - untied.start : 0)],
    ["Also blocks other patches, emulator cases or tests name", r.packing.unpinned.movable, r.packing.unpinned.moves.length, bytes(r.packing.unpinned.movedBytes), bytes(after ? after.end - after.start : 0)],
  ]), "");
  if (r.packing.unpinned.moves.length) {
    out.push("Moves of the second scenario:", "");
    out.push(table(["Block", "Patch", "Bytes", "To"], r.packing.unpinned.moves.slice(0, TOP).map(m => [span(m.start, m.end), m.patch, bytes(m.end - m.start), hex(m.to)])), "");
    if (r.packing.unpinned.moves.length > TOP) out.push(`and ${r.packing.unpinned.moves.length - TOP} more.`, "");
  }
  const fixedRows = r.blocks.filter(b => b.refs.length).sort((a, b) => Number(b.refs.some(x => x.hard)) - Number(a.refs.some(x => x.hard)) || a.start - b.start);
  out.push(`#### Blocks that cannot move freely (${fixedRows.length})`, "", "Pinned: the app names an address in it (src, site, data/map), so devices on an older release keep the old place the app has to know. Tied: another patch's bytes, the plugin API objects, an emulator case, a test or a tool name it, so a move changes those in the same pull request.", "");
  out.push(table(["Block", "Patch", "Bytes", "Pin", "Named by"], fixedRows.map(b => [
    span(b.start, b.end), b.patch, bytes(b.end - b.start), b.refs.some(x => x.hard) ? "pinned" : "tied", reasonsText(b),
  ])), "");

  out.push(`### Repeated code in the patches (masked like tools/patch/fwmap.py, at least ${r.minBytes} B)`, "");
  if (!r.repeated.runs.length) out.push("None found.", "");
  else out.push(table(["Bytes", "First", "Second", "Raw equal"], r.repeated.runs.slice(0, TOP).map(x => [
    bytes(x.n * 4), `${x.from.patch} ${hex(x.from.at)}`, `${x.to.patch} ${hex(x.to.at)}`, x.same ? "yes" : "masked",
  ])), "");
  if (r.repeated.crowded) out.push(`${r.repeated.crowded} window hashes occur more than 64 times (tables, fills) and are left out.`, "");
  out.push(`#### Near-identical functions (at least ${r.minBytes} B, 85 % alike by longest common subsequence, not equal)`, "");
  if (!r.similar.length) out.push("None found.", "");
  else out.push(table(["Common", "First", "Second", "Alike"], r.similar.slice(0, TOP).map(s => [
    bytes(s.lcs * 4), `${s.from.patch} ${hex(s.from.at)} (${bytes(s.bytesA)})`, `${s.to.patch} ${hex(s.to.at)} (${bytes(s.bytesB)})`, `${(s.ratio * 100).toFixed(1)} %`,
  ])), "");

  out.push(`### Code the original firmware holds too (at least ${r.minBytes} B)`, "");
  if (!r.firmware) out.push(firmwareNote, "");
  else {
    if (!r.firmware.runs.length) out.push("None found.", "");
    else out.push(table(["Bytes", "Patch", "Firmware", "Copy change"], r.firmware.runs.slice(0, TOP).map(x => [
      bytes(x.n * 4), `${x.from.patch} ${hex(x.from.at)}`, hex(x.fwAt), x.copied === null ? "no" : `copied from ${hex(x.copied)}`,
    ])), "");
    out.push(`Functions of the patches that are at least half firmware code: ${r.firmware.functions.length}.`, "");
    if (r.firmware.functions.length) out.push(table(["Patch", "Function", "Bytes", "Of it in the firmware"], r.firmware.functions.slice(0, TOP).map(f => [f.patch, hex(f.at), bytes(f.bytes), bytes(f.covered)])), "");
  }
  return out.join("\n");
}

function renderPersistent(records) {
  return [
    "## Persistent data",
    "",
    "A block is pinned by persistent data when something that outlives a power cycle holds its address. The BLECH settings file holds values and checksums, no addresses (its layout above `menu_settings_load` in tools/patch/script_menu.s). The flash records the patches keep, found as `FLASH_*` constants in tools/patch:",
    "",
    table(["Constant", "Flash offset", "In the image (flash 0x20000 to 0x220000)"], records.map(r => [`${r.name} (${r.where})`, hex(r.at), r.inImage ? "yes" : "no"])),
    "",
    records.some(r => r.inImage) ? "A record inside the image pins the block over it." : "None of them lies in the image, so none pins a block of the free runs.",
    "",
  ].join("\n");
}

export function renderReport(results, notes, head, records = flashRecords()) {
  return [
    "# Patch space report",
    "",
    head,
    "",
    "Report only, it fails nothing. Numbers are derived offline from the built patch sets; the firmware sections compare against the original the run was given. How to read it: docs/hintergrund/patch-effizienz.md.",
    "",
    table(["Build", "Gaps", "Largest now", "Largest after packing", "Slack in windows", "Repeated", "In firmware"], results.map(r => [
      BUILD_LABEL[r.build], bytes(r.gapBytes), bytes(r.largestGap ? r.largestGap.end - r.largestGap.start : 0),
      bytes(r.packing.unpinned.largest ? r.packing.unpinned.largest.end - r.packing.unpinned.largest.start : 0),
      bytes(r.slackTotal), bytes(r.repeated.savable), r.firmware ? bytes(r.firmware.coveredBytes) : "no firmware",
    ])),
    "",
    renderPersistent(records),
    ...results.map(r => renderBuild(r, notes[r.build])),
  ].join("\n");
}

// ---- command line

async function firmwareFor(build, path) {
  if (!path) return { firmware: null, note: `No firmware given (--${build} or ${ENV_VSB[build]}): this section is left out.` };
  let data;
  try { data = new Uint8Array(readFileSync(path)); } catch (error) { return { firmware: null, note: `The firmware could not be read (${error.code ?? error.message}): this section is left out.` }; }
  const base = await identifyBase(data);
  if (base.build !== build) return { firmware: null, note: `The firmware given is not ${BUILD_LABEL[build]} (${base.build ?? "unknown"}): this section is left out.` };
  return { firmware: data, note: "" };
}

async function main(argv) {
  const opt = name => { const i = argv.indexOf(name); return i >= 0 ? argv[i + 1] : undefined; };
  const minBytes = Number(opt("--min-bytes") ?? 64);
  ensureRuntimePatches({ log: message => process.stderr.write(message + "\n") });
  const literals = addressLiterals();
  const windows = builderWindows();
  const results = [], notes = {};
  for (const build of BUILDS) {
    const { firmware, note } = await firmwareFor(build, opt(`--${build}`) ?? process.env[ENV_VSB[build]]);
    notes[build] = note;
    const t = Date.now();
    results.push(analyse(build, { firmware, minBytes, literals, windows }));
    process.stderr.write(`${build}: ${((Date.now() - t) / 1000).toFixed(1)} s\n`);
  }
  let sha = process.env.GITHUB_SHA ?? "";
  if (!sha) try { sha = execFileSync("git", ["rev-parse", "HEAD"], { cwd: ROOT, encoding: "utf8" }).trim(); } catch { sha = "unknown"; }
  const head = `Source: commit ${sha}, minimum run ${minBytes} B.`;
  const md = renderReport(results, notes, head);
  const out = opt("--out");
  if (out) writeFileSync(out, md + "\n"); else process.stdout.write(md + "\n");
  const json = opt("--json");
  if (json) {
    const slim = results.map(({ blocks, ...r }) => ({ ...r, blocks: blocks.map(({ refs, ...b }) => ({ ...b, refs: refs.map(x => ({ category: x.id, label: x.label, hard: x.hard, where: x.where })) })) }));
    writeFileSync(json, JSON.stringify(slim, (key, value) => (key === "w" || key === "g" ? undefined : value), 1) + "\n");
  }
  return relative(ROOT, out ?? ".");
}

if (process.argv[1] === fileURLToPath(import.meta.url)) await main(process.argv.slice(2));
