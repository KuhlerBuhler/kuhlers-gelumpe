/**
 * Is this the firmware the map was measured on, and is it still original?
 *
 * Two builds of Sampler 2.02 exist: Korg's own ("stock") and Hacktribe's. The map was measured on
 * Hacktribe's. `identify` says which one a file is (`build`) and recognises only Hacktribe's as the
 * measured one; for Korg's own it says what it lacks instead of failing at some later place.
 *
 * Size first, then a handful of things that must sit at their measured
 * places, then the factory slots against the release fingerprints. A file
 * this editor changed before still passes as "known", but no longer as
 * "original": its menus are longer and some slots differ, and the page says
 * so instead of offering it as the way back.
 */
import { checkInstruction } from "./guards.mjs";
import { BLOCKS, field, readRaw, offsetOf, TABLES } from "./map/index.mjs";
import { tableEntry } from "./map/address.mjs";
import ORIGINALS from "../data/originals.mjs";
import { IMAGE as ESX_IMAGE } from "../data/patch-ram-esx.mjs";
import { FACTORY_SLOTS } from "./profile.mjs";
import { locateModTable } from "./modtable.mjs";
import { render, text as textOf } from "./text.mjs";

/** A reason as finished text in the current language (src/text.mjs): reasons are lists of strings everywhere they go. */
const say = (key, vars) => render(textOf(key, vars));

const text = (bytes, at, n) => String.fromCharCode(...bytes.subarray(at, at + n));

/**
 * Hacktribe adds code in a run of the image that Korg's build leaves erased (0xFF). Edits of presets, menus or the
 * start image never touch it, so it tells the two builds apart for every Hacktribe file, original or edited.
 * The same rule is tools/emu/firmware.py `build_of`. File offsets, the header is 0x100 bytes.
 */
export const HACKTRIBE_CODE = { file: 0x170100, length: 0x40 };

/** The head of the blue Electribe 2 (synth) ends its file type in "E2", the Sampler's in "E2S": derived from one file of
 * each (docs/messungen/2026-10-15-blaue-electribe.md). The service identifies by code (tools/emu/firmware.py). */
const isSynth = bytes => bytes.length > 0x12 && bytes[0x10] === 0x45 && bytes[0x11] === 0x32 && bytes[0x12] === 0;

/** The Electribe a file is made for, by its head: Hacktribe for the blue carries the blue head (tools/emu/firmware.py, hardware_of_head). */
export const hardwareOf = bytes => (isSynth(bytes) ? "blue" : "red");

/** The first word data/patches/stage2-memory.json writes, at its file offset; test/stage2-unlock.test.mjs keeps both equal. */
export const STAGE2_MEMORY_MARK = { file: 1222870, bytes: [0x22, 0xe1, 0x28, 0x5c] };
export const hasStage2Memory = bytes => STAGE2_MEMORY_MARK.bytes.every((b, i) => bytes?.[STAGE2_MEMORY_MARK.file + i] === b);

/** CRC-32 of the run in Hacktribe 2.02 (`7cb4825c`); the same in every Hacktribe file, BLECH never writes there. */
const HACKTRIBE_RUN_CRC = 0x12224d92;

function crc32(bytes) {
  let crc = ~0;
  for (const b of bytes) {
    crc ^= b;
    for (let i = 0; i < 8; i++) crc = (crc >>> 1) ^ (0xedb88320 & -(crc & 1));
  }
  return ~crc >>> 0;
}

/** @returns {"hacktribe" | "stock" | "synth" | "esx"} */
export function buildOf(bytes) {
  // A file of the ESX-1 is no Electribe 2 build at all, whatever lies at the Hacktribe run's offset of its OS.
  if (esxPart(bytes)) return "esx";
  const run = bytes.subarray(HACKTRIBE_CODE.file, HACKTRIBE_CODE.file + HACKTRIBE_CODE.length);
  const erased = run.length === HACKTRIBE_CODE.length && run.every(b => b === 0xff);
  // With the synth head only Hacktribe's own run makes it Hacktribe for the blue (docs/ideen/65-blech-hacktribe-blau.md); any
  // other blue file stays the blue's, so an altered one hears "take Korg's original", not a Hacktribe fingerprint
  if (isSynth(bytes)) return !erased && crc32(run) === HACKTRIBE_RUN_CRC ? "hacktribe" : "synth";
  return erased ? "stock" : "hacktribe";
}

/**
 * What each build has. Hacktribe adds the SysEx commands 0x52 to 0x57 (live reading and writing of the RAM,
 * effect presets) and the preset tables the map describes. Korg's own build has none of them,
 * but it takes the BLECH patches (docs/messungen/2026-10-14-stock-blech.md; the rest measure:2026-10-14/stock-emulator).
 */
export const FEATURES = {
  hacktribe: { sysex: true, presets: true, patches: true },
  stock: { sysex: false, presets: false, patches: true },
  synth: { sysex: false, presets: false, patches: true },
  // The ESX-1 runs in its own emulator; nothing of the editor is for it, the Patcher patches its OS (docs/esx-patcher.md).
  esx: { sysex: false, presets: false, patches: true },
};

/** The model id in the head of the ESX-1's files (tools/esx/emu/firmware.py, MODEL_ESX1). */
export const ESX_MODEL = 0x71;
/** The three files of the ESX-1's firmware in the order its emulator takes them (POST /firmware). */
export const ESX_KINDS = ["BFS", "BSS", "BDS"];

/** The ESX-1's three files ({BFS, BSS, BDS}, each with its `bytes`) as its emulator service takes them: one after the other, in ESX_KINDS order. */
export function esxUpload(files) {
  const body = new Uint8Array(ESX_KINDS.reduce((n, kind) => n + files[kind].bytes.length, 0));
  let at = 0;
  for (const kind of ESX_KINDS) { body.set(files[kind].bytes, at); at += files[kind].bytes.length; }
  return body;
}

/**
 * One file of the ESX-1's firmware by its head, or null when it is none: bootloader (.BFS), OS (.BSS) or DSP program
 * (.BDS). The head is 32 bytes: "KORG", the model id (32 bits, big endian), the type ("BFS ", "BSS ", "BDS" and a zero
 * byte) and the version as digits ("0102" is 1.02); the 32-bit words of the whole file, big endian, add up to 0. The
 * same rules as tools/esx/emu/firmware.py (read_part), which the emulator checks again.
 * @returns {{kind: "BFS"|"BSS"|"BDS", model: number, version: string, sumOk: boolean} | null}
 */
export function esxPart(bytes) {
  if (!bytes || bytes.length < 32 || bytes.length % 4 || text(bytes, 0, 4) !== "KORG") return null;
  const kind = text(bytes, 8, 3);
  if (!ESX_KINDS.includes(kind)) return null;
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.length);
  let sum = 0;
  for (let at = 0; at < bytes.length; at += 4) sum = (sum + view.getUint32(at)) >>> 0;
  const digits = text(bytes, 12, 4);
  return { kind, model: view.getUint32(4), version: `${Number(digits.slice(0, 2))}.${digits.slice(2, 4)}`, sumOk: sum === 0 };
}

/** The two hooks of BLECH's SysEx commands (tools/patch/blech_sysex.py): a branch into the patch's code, which lies in 0xC0172100 to 0xC0173800. */
const BLECH_SYSEX_HOOKS = [0xc0026a8c, 0xc0026418];
/** The same hooks in the blue Electribe 2's firmware (data/patches/blech-sysex-synth.json). */
export const BLECH_SYSEX_HOOKS_SYNTH = [0xc002240c, 0xc0021d70];

/** Whether a VSB carries BLECH's own SysEx commands: both hooks are branches into the patch's code. */
export function hasBlechSysex(bytes, hooks = BLECH_SYSEX_HOOKS) {
  if (bytes.length < 0x200100) return false;
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.length);
  return hooks.every(site => {
    const word = view.getUint32(site - 0xc0000000 + 0x100, true);
    if (word >>> 24 !== 0xea) return false;
    const target = site + 8 + (((word & 0xffffff) << 8) >> 8) * 4;
    return target >= 0xc0172100 && target < 0xc0173800;
  });
}

/**
 * What a VSB is, in the words the emulator's display shows: Korg's firmware of the red or the blue Electribe, Hacktribe on
 * either (Hacktribe's code on a blue one keeps the blue head), each with BLECH or without.
 */
export function firmwareName(bytes) {
  // One file of the ESX-1's firmware stands for all three: the device's name, the same in every language.
  if (esxPart(bytes)) return "ESX-1";
  const synthHead = isSynth(bytes);
  const run = bytes.subarray(HACKTRIBE_CODE.file, HACKTRIBE_CODE.file + HACKTRIBE_CODE.length);
  const hacktribe = run.length === HACKTRIBE_CODE.length && !run.every(b => b === 0xff);
  const blech = hasBlechSysex(bytes) || (synthHead && !hacktribe && hasBlechSysex(bytes, BLECH_SYSEX_HOOKS_SYNTH));
  const device = synthHead ? "Synth" : "Sampler";
  if (hacktribe) return `${blech ? "Bleched Hacktribe" : "Hacktribe"} ${device}`;
  return blech ? `Blechtribe ${device}` : device;
}

/** The one line for the blue Electribe 2: the emulator runs it, everything of the Sampler editor is not for it. */
const synthReason = () => say("vsb.synth");

/** The one line for the ESX-1: its own emulator runs it, nothing of the Electribe 2's editor is for it. */
const esxReason = () => say("vsb.esx");

/** The lines for the page, as texts: what Korg's own build does not have. */
export const STOCK_LACKS = [textOf("vsb.lack.sysex"), textOf("vsb.lack.presets"), textOf("vsb.lack.blech"), textOf("vsb.lack.filters")];

const stockReason = () => say("vsb.stock", { lacks: STOCK_LACKS.map(render).join("; ") });

/** The two reasons as Node renders them, German: for tests and tools. The page gets them through lackOf() and identify(). */
export const SYNTH_REASON = synthReason();
export const STOCK_REASON = stockReason();
export const ESX_REASON = esxReason();

/** Why a function of Hacktribe's is not offered for this build, or null when the build has it. */
export function lackOf(build, what = "sysex", { blech = false } = {}) {
  if (build === "esx") return FEATURES.esx[what] ? null : esxReason();
  // BLECH's commands on Korg's builds, red or blue: on the blue they read and write its effect records alone.
  if ((build === "stock" || build === "synth") && what === "sysex" && blech) return null;
  if (build === "stock") return stockReason();
  if (build === "synth") return FEATURES.synth[what] ? null : synthReason();
  return FEATURES[build]?.[what] ? null : say("vsb.unknown");
}

/** The size of the ESX-1's OS (.BSS): the 2 MiB the bootloader loads to 0x0C080000 (data/patch-ram-esx.mjs). */
const ESX_OS_SIZE = ESX_IMAGE.end - ESX_IMAGE.start;

/**
 * The ESX-1's OS as a base of the patches made for it (`builds: ["esx"]`), or why a file of the ESX-1 is none: the
 * patches go onto the .BSS, Korg's OS 1.02 of the ESX-1, whole and with its word sum 0.
 */
function esxBase(bytes, part) {
  const no = (key, vars) => ({ ok: false, build: "esx", reasons: [say(key, vars)] });
  if (part.kind !== "BSS") return no("vsb.esxPart", { kind: part.kind });
  if (part.model !== ESX_MODEL) return no("vsb.esxModel", { model: `0x${part.model.toString(16)}` });
  if (bytes.length !== ESX_OS_SIZE) return no("vsb.esxSize", { got: bytes.length, size: ESX_OS_SIZE });
  if (!part.sumOk) return no("vsb.esxSum");
  if (part.version !== "1.02") return no("vsb.esxVersion", { version: part.version });
  return { ok: true, build: "esx", reasons: [] };
}

/**
 * Whether a file is a base the patches can be built on, and which build it is. Korg's own has none of the tables
 * `identify` looks for; the bytes each patch replaces are its real test (patch.mjs).
 * @returns {Promise<{ok: boolean, build: "hacktribe"|"stock"|"synth"|"esx"|null, reasons: string[]}>}
 */
export async function identifyBase(bytes) {
  const size = BLOCKS.get("firmware").size;
  // A file of the ESX-1 is told as one, whatever its size: only its OS takes patches, those made for it.
  const esx = esxPart(bytes);
  if (esx) return esxBase(bytes, esx);
  if (bytes.length !== size) return { ok: false, build: null, reasons: [say("vsb.size", { got: bytes.length, size })] };
  // The synth is a base for the patches made for it (builds: ["synth"]); each patch still checks the bytes it replaces.
  if (buildOf(bytes) === "synth") return { ok: true, build: "synth", reasons: [] };
  if (buildOf(bytes) === "hacktribe") {
    const id = await identify(bytes);
    return { ok: id.known, build: "hacktribe", reasons: id.reasons };
  }
  const init = tableEntry("table.initPattern", 0).file + offsetOf(field("pattern.magic"));
  return text(bytes, init, 4) === "PTST"
    ? { ok: true, build: "stock", reasons: [] }
    : { ok: false, build: "stock", reasons: [say("vsb.initPattern")] };
}

const SHA_START = [
  0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19,
];
const SHA_ROUND = [
  0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
  0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
  0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
  0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
  0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
  0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
  0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
  0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
];

/** SHA-256 (FIPS 180-4) in plain JS: browsers offer crypto.subtle only over https and on localhost, not at http://<LAN address>. */
export function sha256Plain(bytes) {
  const padded = new Uint8Array((((bytes.length + 8) >> 6) + 1) << 6);
  padded.set(bytes);
  padded[bytes.length] = 0x80;
  const view = new DataView(padded.buffer);
  view.setUint32(padded.length - 8, Math.floor(bytes.length / 0x20000000));
  view.setUint32(padded.length - 4, bytes.length << 3);
  const hash = Uint32Array.from(SHA_START), w = new Uint32Array(64);
  const rotate = (x, n) => (x >>> n) | (x << (32 - n));
  for (let block = 0; block < padded.length; block += 64) {
    for (let i = 0; i < 16; i++) w[i] = view.getUint32(block + i * 4);
    for (let i = 16; i < 64; i++) {
      const x = w[i - 15], y = w[i - 2];
      w[i] = w[i - 16] + (rotate(x, 7) ^ rotate(x, 18) ^ (x >>> 3)) + w[i - 7] + (rotate(y, 17) ^ rotate(y, 19) ^ (y >>> 10));
    }
    let [a, b, c, d, e, f, g, h] = hash;
    for (let i = 0; i < 64; i++) {
      const t1 = (h + (rotate(e, 6) ^ rotate(e, 11) ^ rotate(e, 25)) + ((e & f) ^ (~e & g)) + SHA_ROUND[i] + w[i]) | 0;
      const t2 = ((rotate(a, 2) ^ rotate(a, 13) ^ rotate(a, 22)) + ((a & b) ^ (a & c) ^ (b & c))) | 0;
      h = g; g = f; f = e; e = (d + t1) | 0;
      d = c; c = b; b = a; a = (t1 + t2) | 0;
    }
    [a, b, c, d, e, f, g, h].forEach((v, i) => { hash[i] += v; });
  }
  const out = new Uint8Array(32);
  hash.forEach((v, i) => new DataView(out.buffer).setUint32(i * 4, v));
  return out;
}

export async function sha256(bytes) {
  const subtle = globalThis.crypto?.subtle;
  const digest = subtle ? new Uint8Array(await subtle.digest("SHA-256", bytes)) : sha256Plain(bytes);
  return [...digest].map(b => b.toString(16).padStart(2, "0")).join("");
}

export async function slotHash(bytes) {
  return (await sha256(bytes)).slice(0, 16);
}

const recordAt = (bytes, kind, slot) => {
  const { file, size } = tableEntry(`table.${kind}`, slot - 1);
  return bytes.subarray(file, file + size);
};

/**
 * @returns {Promise<{known: boolean, build: "hacktribe"|"stock"|"synth"|"esx"|null, reasons: string[], release: string|null,
 *   original: boolean, changedSlots: {mfx: number[], ifx: number[]},
 *   menus: {mfx: number, ifx: number, ifxAgreed: boolean}}>}
 */
export async function identify(bytes) {
  const reasons = [];
  const size = BLOCKS.get("firmware").size;
  // A file of the ESX-1 gets its own reason: its own emulator runs it, the editor does not.
  if (esxPart(bytes)) return { known: false, build: "esx", reasons: [esxReason()], release: null, original: false, changedSlots: null, menus: null };
  if (bytes.length !== size) {
    return { known: false, build: null, reasons: [say("vsb.size", { got: bytes.length, size })], release: null, original: false, changedSlots: null, menus: null };
  }
  const build = buildOf(bytes);
  if (build === "synth") return { known: false, build, reasons: [synthReason()], release: null, original: false, changedSlots: null, menus: null };
  const init = tableEntry("table.initPattern", 0).file + offsetOf(field("pattern.magic"));
  if (text(bytes, init, 4) !== "PTST") reasons.push(say("vsb.initPattern"));
  // Korg's own build is a Sampler 2.02 image as well, but the tables the map describes are not in it.
  if (build === "stock" && !reasons.length) return { known: false, build, reasons: [stockReason()], release: null, original: false, changedSlots: null, menus: null };
  const groove = tableEntry("table.groove", 0).file;
  if (text(bytes, groove + offsetOf(field("groove.magic")), 4) !== "GVST") reasons.push(say("vsb.groove"));
  const mod = locateModTable(bytes);
  if (!mod.ok) reasons.push(...mod.reasons);
  const ifx = readRaw(bytes, field("menu.ifxCount"));
  if (!ifx.agreed) reasons.push(say("vsb.ifxMenu", { values: ifx.values.join(", ") }));
  const mfx = readRaw(bytes, field("menu.mfxCount"));
  const ins = field("menu.mfxCount");
  try { checkInstruction(bytes.subarray(ins.where.offset, ins.where.offset + 4), ins.instruction, ins.id); }
  catch (error) { reasons.push(error.message); }
  const tables = ["mfx", "ifx"].map(k => TABLES.get(`table.${k}`));
  if (mfx < FACTORY_SLOTS.mfx || mfx > tables[0].count) reasons.push(say("vsb.mfxMenu", { mfx }));

  const menus = { mfx, ifx: ifx.value, ifxAgreed: ifx.agreed };
  if (reasons.length) return { known: false, build, reasons, release: null, original: false, changedSlots: null, menus };

  let best = null;
  for (const release of ORIGINALS) {
    const changed = { mfx: [], ifx: [] };
    for (const kind of ["mfx", "ifx"]) {
      for (let slot = 1; slot <= release[kind].length; slot++) {
        if (await slotHash(recordAt(bytes, kind, slot)) !== release[kind][slot - 1]) changed[kind].push(slot);
      }
    }
    const score = changed.mfx.length + changed.ifx.length;
    if (!best || score < best.score) best = { release: release.release, changed, score, slots: release };
  }
  const original = best.score === 0 && menus.mfx === best.slots.mfx.length && menus.ifx === best.slots.ifx.length;
  return { known: true, build, reasons, release: best.release, original, changedSlots: best.changed, menus };
}

/** What to tell a beginner when `identify` does not know the file: what it is and what to take instead; the reasons follow. */
export function firmwareAdvice(id, reasons = id.reasons) {
  if (!id.build) return say("vsb.advice.none");
  if (id.build === "synth") return say("vsb.advice.synth");
  if (id.build === "esx") return esxReason();
  if (id.build === "stock") return say("vsb.advice.stock");
  return say("vsb.advice.unknown", { reasons: reasons.join(" ") });
}

/** Whether one factory slot is byte for byte the release, for the baseline rule. */
export async function isOriginalSlot(record, kind, slot) {
  for (const release of ORIGINALS) {
    const list = release[kind];
    if (slot >= 1 && slot <= list.length && await slotHash(record) === list[slot - 1]) return true;
  }
  return false;
}
