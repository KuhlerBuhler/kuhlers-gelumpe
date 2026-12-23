/**
 * The RAM a patch uses beyond the bytes it writes (docs/patcher.md, "RAM der Patches").
 *
 * A patch says what it keeps in RAM at run time next to `changes`:
 *
 *   ram:    [ { at: "0xC0182000", length: 256, what, source } ]
 *   shares: [ { at: "0xC0180F10", length: 4, with: "<patch id>", what, source } ]
 *
 * `ram` is memory of the patch's own: state words, buffers, a pool. `source` names where the size
 * comes from, "<file>:<SYMBOL>" in the tool that builds the patch. `shares` is a word of another
 * patch's area that this one reads or writes; with that patch in the set it has to lie inside an area it declares.
 * A patch without RAM of its own says `ram: []`. What a patch writes into firmware objects it
 * does not own (the display buffer, panel ring) is not declared here.
 *
 * Nothing in here reads firmware. A change lands at RAM `file - 0x100 + 0xC0000000`; a change of a patch of the ESX-1's
 * OS (`builds: ["esx"]`) at `file - 0x20 + 0x0C080000`, where the bootloader loads the .BSS (data/patch-ram-esx.mjs).
 * A share of a patch of the ESX-1 with its kill switch is the kill word itself (KILL_SWITCH in data/hooks-esx.mjs).
 */
import { field, typeOf } from "./map/index.mjs";
import { HEAD as ESX_HEAD, IMAGE as ESX_IMAGE } from "../data/patch-ram-esx.mjs";
import { KILL_SWITCH } from "../data/hooks-esx.mjs";
import { DSP_FREE_RUNS, DSP_PATCH_RAM, DSP_PROTECTED } from "../data/dsp-ram.mjs";

const IMAGE_BASE = 0xC0000000;
const HEADER = 0x100;
const hex = n => `0x${n.toString(16).toUpperCase().padStart(8, "0")}`;
const span = a => `${hex(a.start)}..${hex(a.end)}`;
const isEsx = patch => Array.isArray(patch.builds) && patch.builds.includes("esx");

/** The bytes of the image a patch writes, as { patch, start, end, what } in RAM addresses. */
export function writtenAreas(patch, { strict = false } = {}) {
  const out = [];
  const esx = isEsx(patch);
  for (const change of patch.changes ?? []) {
    try {
      let file = change.file;
      let length = change.copy !== undefined ? change.copy.length : change.bytes.length / 2;
      if (change.field !== undefined) {
        if (esx) continue;   // the ESX-1 has no device map: applyPatches refuses the change
        const f = field(change.field);
        file = f.where.offset;
        length = typeOf(f).width;
      }
      if (!Number.isInteger(file) || !Number.isInteger(length)) throw new Error("unresolved change");
      const start = esx ? file - (ESX_HEAD.end - ESX_HEAD.start) + ESX_IMAGE.start : file - HEADER + IMAGE_BASE;
      out.push({ patch: patch.id, start, end: start + length, what: change.note ?? change.field ?? "change" });
    } catch {
      if (strict) throw new Error(`${patch.id}: change at file ${change.file} has no address`);
      continue; // applyPatches reports a change it cannot place
    }
  }
  return out;
}

const parseAt = (entry, patch, key) => {
  const at = typeof entry.at === "string" && /^0x[0-9a-f]+$/i.test(entry.at) ? Number(entry.at) : NaN;
  if (!Number.isInteger(at) || !Number.isInteger(entry.length) || entry.length <= 0) {
    throw new TypeError(`${patch.id}: ${key} needs at as a hex string and a length above 0 (${JSON.stringify(entry)})`);
  }
  return { patch: patch.id, start: at, end: at + entry.length, what: entry.what ?? "?", with: entry.with, source: entry.source };
};

/** Own areas and shares a patch declares. Throws on an entry that is not well formed. */
export function declaredAreas(patch) {
  return {
    own: (patch.ram ?? []).map(e => parseAt(e, patch, "ram")),
    shares: (patch.shares ?? []).map(e => parseAt(e, patch, "shares")),
  };
}

const clash = (a, b) => a.start < b.end && b.start < a.end;
const label = a => `${a.patch}: ${a.what} ${span(a)}`;

/**
 * Reasons why a set of patches (one per id, already chosen for a build) does not fit together in RAM.
 * Compared are the declared areas with each other, with the bytes every patch writes, and the shares
 * with the area they name. `written: false` leaves out the pairs of two written spans, which
 * applyPatches finds on the file itself.
 * @param {object[]} patches
 * @param {{ written?: boolean }} [options]
 * @returns {string[]}
 */
export function checkRam(patches, { written = true } = {}) {
  const reasons = [];
  const ids = new Set(patches.map(p => p.id));
  const writes = [];
  const own = [];
  const shares = [];
  for (const patch of patches) {
    let declared;
    try {
      declared = declaredAreas(patch);
    } catch (error) {
      reasons.push(error.message);
      continue;
    }
    writes.push(...writtenAreas(patch));
    own.push(...declared.own);
    shares.push(...declared.shares);
    for (const s of isEsx(patch) ? declared.shares.filter(s => s.with === KILL_SWITCH.provider) : []) {
      if (s.start !== KILL_SWITCH.word || s.end !== KILL_SWITCH.word + 4) reasons.push(`${label(s)} shares with ${s.with}, whose word is ${hex(KILL_SWITCH.word)}, 4 bytes`);
    }
  }
  const pairs = (xs, ys, same) => {
    for (let i = 0; i < xs.length; i++) {
      for (let j = same ? i + 1 : 0; j < ys.length; j++) {
        if (clash(xs[i], ys[j])) reasons.push(`${label(xs[i])} overlaps ${label(ys[j])}`);
      }
    }
  };
  pairs(own, own, true);
  pairs(own, writes, false);
  if (written) pairs(writes, writes, true);
  for (const s of shares) {
    if (typeof s.with !== "string" || s.with === s.patch) {
      reasons.push(`${label(s)} shares with ${s.with ?? "nobody"}, which is not another patch`);
      continue;
    }
    // an owner that is not in this list leaves the word to nobody: a patch may be applied without it
    if (ids.has(s.with) && !own.some(o => o.patch === s.with && o.start <= s.start && s.end <= o.end)) {
      reasons.push(`${label(s)} lies in no area that ${s.with} declares`);
    }
    for (const o of own) if (o.patch !== s.with && clash(s, o)) reasons.push(`${label(s)} overlaps ${label(o)}`);
    for (const w of writes) if (clash(s, w)) reasons.push(`${label(s)} overlaps ${label(w)}`);
  }
  return reasons;
}

/**
 * Reasons why a declared area sits where it must not. It has to lie wholly in one free run
 * (data/patch-ram.mjs): RAM nobody has explained stays blocked, as in docs/speicherbereiche.md. Where it
 * misses, the reason says which protected region it hits (data/protected.mjs), and whether it is the image.
 * For the ESX-1 the same four come from data/patch-ram-esx.mjs.
 * @param {object[]} patches
 * @param {{ free: {start: number, end: number}[], regions: object[], window: {start: number, end: number}, image: {start: number, end: number} }} where
 * @returns {string[]}
 */
export function checkRamPlacement(patches, { free, regions, window, image }) {
  const reasons = [];
  for (const patch of patches) {
    let own;
    try {
      ({ own } = declaredAreas(patch));
    } catch (error) {
      reasons.push(error.message);
      continue;
    }
    for (const area of own) {
      if (free.some(run => run.start <= area.start && area.end <= run.end)) continue;
      if (area.start < window.start || area.end > window.end) reasons.push(`${label(area)} is outside the RAM window`);
      else if (clash(area, image)) reasons.push(`${label(area)} is in the firmware image but not in one free run of it`);
      else reasons.push(`${label(area)} is in no free run, RAM nobody has explained stays blocked`);
      for (const region of regions) {
        if (region.space === "ram" && region.deny && region.id !== image.id && clash(area, region)) {
          reasons.push(`${label(area)} overlaps the protected region ${region.id} ${span(region)}`);
        }
      }
    }
  }
  return reasons;
}

/** DSP reservations must fit a measured free run or the selected patch's fixed state. */
export function checkDspRam(patches) {
  const reasons = [];
  const own = [];
  for (const patch of patches) {
    const fixed = Object.hasOwn(DSP_PATCH_RAM, patch.id) ? DSP_PATCH_RAM[patch.id] : [];
    const areas = [];
    if (patch.dspRam !== undefined && !Array.isArray(patch.dspRam)) {
      reasons.push(`${patch.id}: dspRam must be an array`);
    } else for (const entry of patch.dspRam ?? []) {
      const start = typeof entry?.at === "string" && /^0x[0-9a-f]+$/i.test(entry.at) ? Number(entry.at) : NaN;
      const length = entry?.length;
      if (!Number.isSafeInteger(start) || start < 0 || !Number.isSafeInteger(length) || length <= 0 || start + length > 0x100000000
          || typeof entry.what !== "string" || !entry.what.trim()
          || typeof entry.source !== "string" || !/^[^\s:]+:[A-Za-z_]\w*$/.test(entry.source)) {
        reasons.push(`${patch.id}: dspRam needs a 32-bit hex address, a positive length, what and source file:symbol`);
        continue;
      }
      const area = { patch: patch.id, start, end: start + length, what: entry.what, source: entry.source };
      areas.push(area);
      if (DSP_FREE_RUNS.some(run => run.start <= area.start && area.end <= run.end)
          || fixed.some(run => run.start <= area.start && area.end <= run.end)) continue;
      reasons.push(`${label(area)} is in no measured DSP free run`);
      for (const region of DSP_PROTECTED) {
        if (clash(area, region)) reasons.push(`${label(area)} overlaps the protected DSP region ${region.id} ${span(region)}`);
      }
    }
    own.push(...areas);
    for (const area of fixed) {
      if (!areas.some(a => a.start === area.start && a.end === area.end)) own.push({ ...area, patch: patch.id, fixed: true });
    }
  }
  for (let i = 0; i < own.length; i++) for (let j = i + 1; j < own.length; j++) {
    const a = own[i], b = own[j];
    if (a.patch === b.patch && (a.fixed || b.fixed)) continue;
    if (clash(a, b)) reasons.push(`${label(a)} overlaps ${label(b)}`);
  }
  return reasons;
}
