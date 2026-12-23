/**
 * Patches on a copy of the user's SYSTEM.VSB (docs/patcher.md).
 *
 * A patch carries only what it writes, never Korg bytes it leaves alone:
 *
 *   { format: "gelumpe-patch", version: 1, id, name,
 *     changes: [ { field: "splash", bytes: "<hex>" },
 *                { file: 0x1a2100, bytes: "<hex>", expect: "<sha256 of the bytes it replaces>" },
 *                { file: 0x1b3d00, copy: { file: 0xe3f8, length: 72, expect: "<sha256 of the source>" },
 *                  over: [ { at: 8, bytes: "<hex>" } ], expect: "<sha256 of the bytes it replaces>" } ],
 *     startPhase: [ { file, length, why } ],
 *     hooks: [ { site, kind, chain, position, swallow } ],
 *     ram: [ { at, length, what, source } ], shares: [ { at, length, with, what, source } ],
 *     dspRam: [ { at, length, what, source } ] }
 *
 * A field change goes where the device map puts that field and is data whose
 * format the map knows; the emulator check lets it be read at start. A raw
 * change only applies over exactly the bytes it was made for. A copy change
 * takes its bytes from the user's own VSB when it is applied, with `over`
 * written on top, so a patch can reuse firmware tables without carrying any.
 * `startPhase` names the spans that run or are read before the main screen
 * and says why; the patch only asks, whoever runs the emulator check passes
 * them on (`allowCode`). `hooks` is optional and says where a code patch hooks
 * in; src/hooks.mjs refuses patches that collide there. `ram` and `shares` are optional and name
 * the RAM the patch keeps at run time beyond its changes; src/ramspans.mjs refuses patches whose
 * areas overlap each other or a written byte. `builds` names the
 * firmware builds a patch is made for ("hacktribe", "stock"; default only
 * "hacktribe"). Patches that share an `id` are variants of one change, one
 * per build, and the base firmware picks the variant (`selectFor`). `notNeededOn` names builds that already have
 * what the patch adds ("hacktribe"); a set skips the patch there instead of refusing.
 *
 * The ESX-1's OS (.BSS, build "esx", docs/esx-patcher.md) is a second image: raw and copy changes only, and after them
 * applyPatches writes the compensation word, so the 32-bit words of the file add up to 0 again.
 */
import { field, typeOf } from "./map/index.mjs";
import { esxPart, identifyBase, sha256 } from "./firmware.mjs";
import { checkHooks } from "./hooks.mjs";
import { checkDspRam, checkRam } from "./ramspans.mjs";
import { APPEND_FORMAT, appendPresent, appendPresets } from "./fx-append.mjs";
import { HEAD as ESX_HEAD, IMAGE as ESX_IMAGE, OS_RAM as ESX_OS_RAM, SUM_WORD as ESX_SUM_WORD } from "../data/patch-ram-esx.mjs";

export const PATCH_FORMAT = "gelumpe-patch";
export const BUILD_NAMES = {
  hacktribe: "Hacktribe 2.02", stock: "Korgs Original 2.02", synth: "der blauen Electribe 2 (Synth) 2.02", esx: "Korgs OS 1.02 der ESX-1",
};
export const buildsOf = patch => (Array.isArray(patch?.builds) ? patch.builds : ["hacktribe"]);
const HEADER = 0x100;
const SIZE = 0x200100;

/** File offset of an address of the ESX-1's OS: the .BSS has its 32-byte head first, its content at 0x0C080000. */
const ESX_HEADER = ESX_HEAD.end - ESX_HEAD.start;
const esxFile = address => address - ESX_IMAGE.start + ESX_HEADER;

/**
 * What applyPatches knows of the image it writes into, as file offsets: the head no change touches, the size, whether
 * the device map's fields exist, the word that keeps the word sum at 0 (`sum`) and the OS's RAM in the image (`osRam`,
 * [start, end)): the OS clears the one part at start and its kernel hands out the other at run time, so a patch can rely on
 * no byte there.
 */
export const IMAGES = {
  vsb: { header: HEADER, size: SIZE, fields: true, sum: null, osRam: null },
  bss: {
    header: ESX_HEADER, size: ESX_IMAGE.end - ESX_IMAGE.start, fields: false, sum: esxFile(ESX_SUM_WORD.start),
    osRam: [esxFile(ESX_OS_RAM[0].start), esxFile(ESX_OS_RAM.at(-1).end)],
  },
};

/** The image a file is: the ESX-1's OS by its head, else the Electribe 2's VSB. */
export const imageOf = bytes => (esxPart(bytes)?.kind === "BSS" ? IMAGES.bss : IMAGES.vsb);

/** The patches whose `builds` name the ESX-1 and an Electribe 2 build: offsets mean one device or the other. */
const mixed = patch => buildsOf(patch).includes("esx") && buildsOf(patch).some(b => b !== "esx");

export function fromHex(text) {
  if (typeof text !== "string" || text.length % 2 || /[^0-9a-f]/i.test(text)) throw new TypeError("bytes are an even-length hex string");
  return Uint8Array.from(text.match(/../g) ?? [], h => parseInt(h, 16));
}

export const toHex = bytes => Array.from(bytes, b => b.toString(16).padStart(2, "0")).join("");

/** Where a change goes, as [file, bytes, allowed at start]. Throws on anything malformed. */
async function locate(change, vsb, image = IMAGES.vsb) {
  if (change.copy !== undefined) return locateCopy(change, vsb, image);
  const bytes = fromHex(change.bytes);
  if (change.field !== undefined) {
    if (!image.fields) throw new Error(`${change.field}: the ESX-1 has no device map, a patch of its OS changes bytes, not fields`);
    const f = field(change.field);
    if (!f.transport.includes("firmware") || f.edit === "readonly" || f.where?.offset === undefined) {
      throw new Error(`${change.field} is not a firmware field a patch may write`);
    }
    if (bytes.length !== typeOf(f).width) throw new RangeError(`${change.field} takes ${typeOf(f).width} bytes, got ${bytes.length}`);
    return { file: f.where.offset, bytes, field: f.id };
  }
  if (!Number.isInteger(change.file) || typeof change.expect !== "string") throw new Error("a raw change needs file and expect");
  return { file: change.file, bytes, expect: change.expect.toLowerCase() };
}

async function locateCopy(change, vsb, image) {
  const { file: from, length, expect: sourceHash } = change.copy;
  if (!Number.isInteger(change.file) || typeof change.expect !== "string") throw new Error("a copy change needs file and expect");
  if (!Number.isInteger(from) || !Number.isInteger(length) || length <= 0 || from < image.header || from + length > image.size) {
    throw new RangeError("a copy reads from inside the image");
  }
  const source = vsb.subarray(from, from + length);
  if (typeof sourceHash !== "string" || await sha256(source) !== sourceHash.toLowerCase()) {
    throw new Error(`copy from 0x${from.toString(16)}: the source is not what the patch was made for`);
  }
  const bytes = Uint8Array.from(source);
  for (const part of change.over ?? []) {
    const over = fromHex(part.bytes);
    if (!Number.isInteger(part.at) || part.at < 0 || part.at + over.length > length) throw new RangeError("over lies inside the copy");
    bytes.set(over, part.at);
  }
  return { file: change.file, bytes, expect: change.expect.toLowerCase() };
}

/**
 * The patches of a list that apply to a base build: per `id` the variant whose `builds` name it.
 * A patch with no variant for the build is a reason, so a set never half-applies to firmware it was not made for,
 * unless the patch says the build does not need it (`notNeededOn`).
 */
export function selectFor(patches, build) {
  const reasons = [];
  const chosen = [];
  const ids = [...new Set(patches.map(p => p?.id))];
  for (const id of ids) {
    const variants = patches.filter(p => p?.id === id);
    const fit = variants.filter(p => buildsOf(p).includes(build));
    if (fit.length === 1) chosen.push(fit[0]);
    else if (fit.length > 1) reasons.push(`${id}: mehrere Fassungen für ${BUILD_NAMES[build] ?? build}`);
    else if (variants.some(p => Array.isArray(p.notNeededOn) && p.notNeededOn.includes(build))) continue;
    else reasons.push(`${id}: ist nicht für ${BUILD_NAMES[build] ?? build} gemacht`);
  }
  return { patches: chosen, reasons };
}

/**
 * The patches written into a copy of the VSB, or the reasons why not.
 * `allow` lists the field spans for the emulator check (check.py --allow).
 * `allowCode` is what the patches say runs at start, [file, length] spans for check.py --allow-code.
 * `dependencies` are hook dependencies between the patches, reported and not refused.
 * `refresh(kind, name, record)` says whether a preset an append patch names goes over the one of that name the file has, which an older release put there.
 * `accept(file, length, sha256)` may take a region as it is although it is not the one the patch expects (src/blech-update.mjs).
 * `held` lists [file, length, patch id] of hook sites an older release wrote into the file; one the patches leave out is a refusal.
 * On the ESX-1's OS the last span is the compensation word, `{patch: "word-sum", file, length: 4}`, when anything was written.
 * @returns {Promise<{ok: boolean, bytes?: Uint8Array, reasons: string[], dependencies: string[], spans: object[], allow: number[][], allowCode: number[][]}>}
 */
export async function applyPatches(vsb, patchList, { accept, refresh = null, held = [] } = {}) {
  const reasons = [];
  const spans = [];
  const none = (why, dependencies = []) => ({ ok: false, reasons: why, dependencies, spans, allow: [], allowCode: [] });
  const base = await identifyBase(vsb);
  if (!base.ok) return none(base.reasons);
  const image = imageOf(vsb);
  const picked = selectFor(patchList, base.build);
  if (picked.reasons.length) return none(picked.reasons);
  const both = picked.patches.filter(mixed);
  if (both.length) return none(both.map(p => `${p.id}: builds nennt die ESX-1 und die Electribe 2 zugleich, ein Patch ist für ein Gerät gemacht`));
  const appends = picked.patches.filter(p => p?.format === APPEND_FORMAT);
  const patches = picked.patches.filter(p => p?.format !== APPEND_FORMAT);
  const { dependencies, ...hooks } = checkHooks(patches);
  if (!hooks.ok) return none(hooks.reasons, dependencies);
  let bytes = Uint8Array.from(vsb);
  for (const patch of patches) {
    if (patch?.format !== PATCH_FORMAT || patch.version !== 1 || !Array.isArray(patch.changes) || !patch.changes.length) {
      reasons.push(`${patch?.id ?? "?"}: kein Patch im Format ${PATCH_FORMAT} 1`);
      continue;
    }
    for (const change of patch.changes) {
      let at;
      try { at = await locate(change, vsb, image); } catch (error) { reasons.push(`${patch.id}: ${error.message}`); continue; }
      const end = at.file + at.bytes.length;
      if (at.file < image.header || end > image.size || at.bytes.length === 0) {
        reasons.push(`${patch.id}: 0x${at.file.toString(16)} liegt außerhalb des Abbilds`);
        continue;
      }
      if (image.sum !== null && at.file < image.sum + 4 && image.sum < end) {
        reasons.push(`${patch.id}: 0x${at.file.toString(16)} trifft das Ausgleichswort der Wortsumme an 0x${image.sum.toString(16)}, das nur der Patcher schreibt`);
        continue;
      }
      if (image.osRam && at.file < image.osRam[1] && image.osRam[0] < end) {
        reasons.push(`${patch.id}: 0x${at.file.toString(16)} liegt im RAM des OS (Datei 0x${image.osRam[0].toString(16)} bis 0x${image.osRam[1].toString(16)}), das das OS beim Start löscht oder im Betrieb vergibt: ein Patch kann sich dort auf kein Byte verlassen`);
        continue;
      }
      const clash = spans.find(s => at.file < s.file + s.length && s.file < end);
      if (clash) {
        reasons.push(`${patch.id}: 0x${at.file.toString(16)} überschneidet sich mit ${clash.patch}`);
        continue;
      }
      const held = at.expect ? await sha256(vsb.subarray(at.file, end)) : null;
      if (at.expect && held !== at.expect && !accept?.(at.file, at.bytes.length, held)) {
        reasons.push(`${patch.id}: an 0x${at.file.toString(16)} stehen andere Bytes, als der Patch erwartet`);
        continue;
      }
      bytes.set(at.bytes, at.file);
      spans.push({ patch: patch.id, file: at.file, length: at.bytes.length, field: at.field ?? null });
    }
  }
  for (const [file, length, id] of held) {
    const written = new Uint8Array(length);
    for (const s of spans) for (let at = Math.max(file, s.file); at < Math.min(file + length, s.file + s.length); at++) written[at - file] = 1;
    if (!written.every(Boolean)) reasons.push(`${id}: an 0x${file.toString(16)} steht noch ein Sprung einer älteren BLECH-Version, den dieser Satz nicht überschreibt`);
  }
  reasons.push(...checkRam(patches.filter(p => p?.format === PATCH_FORMAT && Array.isArray(p.changes)), { written: false }));
  reasons.push(...checkDspRam(patches.filter(p => p?.format === PATCH_FORMAT && Array.isArray(p.changes))));
  if (reasons.length) return { ok: false, reasons, dependencies, spans, allow: [], allowCode: [] };
  const allow = spans.filter(s => s.field).map(s => [s.file, s.length]);
  const allowCode = patches.flatMap(p => (p.startPhase ?? []).map(s => [s.file, s.length]));
  for (const patch of appends) {
    const appended = appendPresets(bytes, patch, { refresh });
    if (!appended.ok) return none(appended.reasons, dependencies);
    bytes = appended.bytes;
    allow.push(...appended.allow);
    allowCode.push(...appended.allowCode);
  }
  // the word sum of the ESX-1's OS: the system's word, written last and reported as the last span (bsdiff pairs spans with changes by index)
  if (image.sum !== null && spans.length) {
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.length);
    let sum = 0;
    for (let at = 0; at < bytes.length; at += 4) sum = (sum + view.getUint32(at)) >>> 0;
    view.setUint32(image.sum, (view.getUint32(image.sum) - sum) >>> 0);
    spans.push({ patch: "word-sum", file: image.sum, length: 4, field: null });
  }
  const after = await identifyBase(bytes);
  if (!after.ok) return none(after.reasons, dependencies);
  return { ok: true, bytes, reasons, dependencies, spans, allow, allowCode };
}

/** Per patch: whether every change of it is already in the VSB byte for byte; an unreadable change counts as absent. */
export async function patchesPresent(vsb, patches) {
  const out = [];
  const image = imageOf(vsb);
  for (const patch of patches) {
    if (patch?.format === APPEND_FORMAT) {
      out.push({ id: patch.id, present: appendPresent(vsb, patch) });
      continue;
    }
    let present = patch?.format === PATCH_FORMAT && Array.isArray(patch.changes) && patch.changes.length > 0;
    for (const change of present ? patch.changes : []) {
      try {
        const at = await locate(change, vsb, image);
        const end = at.file + at.bytes.length;
        if (at.file < image.header || end > vsb.length || !at.bytes.every((b, i) => vsb[at.file + i] === b)) present = false;
      } catch {
        present = false;
      }
      if (!present) break;
    }
    out.push({ id: patch?.id, present });
  }
  return out;
}

// The start image: 8 pages of 128 columns, bit 7 the top row of a page
// (measure:2026-10-10/startphase). Pixels here are row by row, 1 = lit.
export const SPLASH_W = 128;
export const SPLASH_H = 64;

export function splashToPixels(bytes) {
  const px = new Uint8Array(SPLASH_W * SPLASH_H);
  for (let y = 0; y < SPLASH_H; y++) {
    for (let x = 0; x < SPLASH_W; x++) px[y * SPLASH_W + x] = (bytes[(y >> 3) * SPLASH_W + x] >> (7 - (y & 7))) & 1;
  }
  return px;
}

export function pixelsToSplash(px) {
  if (px.length !== SPLASH_W * SPLASH_H) throw new RangeError(`a start image has ${SPLASH_W * SPLASH_H} pixels`);
  const bytes = new Uint8Array(SPLASH_W * SPLASH_H / 8);
  for (let y = 0; y < SPLASH_H; y++) {
    for (let x = 0; x < SPLASH_W; x++) if (px[y * SPLASH_W + x]) bytes[(y >> 3) * SPLASH_W + x] |= 0x80 >> (y & 7);
  }
  return bytes;
}

export const splashPatch = (px, name = "Startbild") => ({
  format: PATCH_FORMAT, version: 1, id: "splash", name,
  changes: [{ field: "splash", bytes: toHex(pixelsToSplash(px)) }],
});
