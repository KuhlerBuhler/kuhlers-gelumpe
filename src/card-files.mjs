/**
 * Every folder and file of the card in the connected Electribe, over USB (CARD, tools/patch/card_files.py; BLECH.FLAG_CARD). The
 * device's names are Shift JIS (code page 932): what a folder holds keeps the bytes it was listed with, so a path always comes back as
 * the device wrote it, and a new name is translated here.
 *
 * A file never arrives under its own name: its bytes go into one upload file on the card, each block read back by the device, and the
 * last step gives it the name. Until then a file that is replaced stays as it is.
 */
import { BLECH } from "./protocol.mjs";
import { prepare } from "./usb-update.mjs";
import { SendError } from "./sender.mjs";
import { TextError } from "./text.mjs";

const { LIST, SPACE, COMMIT, RENAME, DELETE, MKDIR } = BLECH.CARD_OP;
/** The file an upload is written to (tools/patch/card_files.py UPLOAD). */
export const UPLOAD = "KORG/blechtribe/upload.tmp";
/** The largest file CARD writes. */
export const MAX_FILE = BLECH.SAMPLE_LIMIT;
const SLASH = 0x2f;
const NO_ENTRY = [4, 5];             // FatFs FR_NO_FILE, FR_NO_PATH

let table = null;
/** Character -> its bytes in code page 932. The code points two rows share are written as the first of them, except NEC's copy of IBM's row. */
function cp932() {
  if (table) return table;
  table = new Map();
  const decoder = new TextDecoder("shift_jis");
  const add = (...bytes) => {
    const char = decoder.decode(Uint8Array.from(bytes));
    if ([...char].length === 1 && char !== "\ufffd" && !table.has(char)) table.set(char, bytes);
  };
  for (let b = 0x20; b < 0x7f; b++) add(b);
  for (let b = 0xa1; b <= 0xdf; b++) add(b);
  for (let lead = 0x81; lead <= 0xfc; lead++) {
    if ((lead > 0x9f && lead < 0xe0) || lead === 0xed || lead === 0xee || (lead >= 0xf0 && lead <= 0xf9)) continue;
    for (let trail = 0x40; trail <= 0xfc; trail++) if (trail !== 0x7f) add(lead, trail);
  }
  return table;
}

/** What a name on the card must not hold, FAT's rule and the firmware's. */
const BAD = /["*:<>?|\\/\u0000-\u001f\u007f]/u;

/** Why `name` cannot be a file or folder name on the card, as an error, or null when it can. */
export function nameProblem(name) {
  if (!name || /^[. ]+$/.test(name)) return new TextError("card.name.empty");
  const bad = [...name].find(c => BAD.test(c));
  if (bad) return new TextError("card.name.sign", { sign: bad });
  const foreign = [...name].find(c => !cp932().has(c));
  if (foreign) return new TextError("card.name.foreign", { sign: foreign, name: plainName(name) });
  if (/[. ]$/.test(name) || name.startsWith(" ")) return new TextError("card.name.edge");
  return nameBytes(name).length > 200 ? new TextError("card.name.long") : null;
}

const nameBytes = name => [...name].flatMap(c => cp932().get(c));

/** The nearest name the card can hold: umlauts written out, accents dropped, the rest "_". */
export function plainName(name) {
  const out = [...name.normalize("NFC")].map(c => ({ ä: "ae", ö: "oe", ü: "ue", Ä: "Ae", Ö: "Oe", Ü: "Ue", ß: "ss" }[c]
    ?? (cp932().has(c) && !BAD.test(c) ? c : [...c.normalize("NFD")].filter(d => d.length === 1 && d >= " " && d <= "~" && !BAD.test(d)).join("") || "_"))).join("");
  return out.replace(/^ +|[. ]+$/g, "") || "_";
}

/** A folder or file of the card: `parts` its names from the root, `raw` the bytes of each. The root has none. */
export class CardPath {
  constructor(parts = [], raw = []) { this.parts = parts; this.raw = raw; }
  /** The entry `row` of readFolder inside this folder. */
  entry(row) { return new CardPath([...this.parts, row.name], [...this.raw, row.raw]); }
  /** A new name inside this folder; throws what nameProblem says. */
  named(name) {
    const problem = nameProblem(name);
    if (problem) throw problem;
    return new CardPath([...this.parts, name], [...this.raw, nameBytes(name)]);
  }
  /** The folder `depth` names from the root. */
  up(depth = this.parts.length - 1) { return new CardPath(this.parts.slice(0, depth), this.raw.slice(0, depth)); }
  get name() { return this.parts.at(-1) ?? ""; }
  get text() { return this.parts.join("/"); }
  get bytes() {
    const out = this.raw.flatMap((r, i) => (i ? [SLASH, ...r] : [...r]));
    if (out.length > BLECH.CARD_TEXT - 2) throw new TextError("card.name.long");
    return out;
  }
  static of(path) { return path.split("/").filter(Boolean).reduce((p, n) => p.named(n), new CardPath()); }
}

/** What a path is to the device: "firmware" and "samples" are the two files a wrong byte does the most harm in, "device" the rest the device reads itself. */
export function cardRole(path) {
  if (/^KORG\/[^/]+\/System\/SYSTEM\.VSB$/i.test(path)) return "firmware";
  if (/^KORG\/blechtribe\/Sample\/e2sSample\.all$/i.test(path)) return "samples";
  if (/^KORG(\/[^/]+)?$|^KORG\/[^/]+\/(System|Sample|Pattern|Plugin|Presets|Media|PCM)$|^KORG\/blechtribe\/[^/]+$/i.test(path)) return "device";
  return null;
}

/** A FAT date and time as a Date, null when the entry has none. */
export function fatDate(when) {
  const date = when & 0xffff;
  const time = when >>> 16;
  if (!(date & 0x1f) || !((date >> 5) & 15)) return null;
  return new Date(1980 + (date >> 9), ((date >> 5) & 15) - 1, date & 0x1f, time >> 11, (time >> 5) & 0x3f, (time & 0x1f) * 2);
}

const fatStamp = d => ((Math.max(d.getFullYear() - 1980, 0) << 9 | (d.getMonth() + 1) << 5 | d.getDate()) | (d.getHours() << 11 | d.getMinutes() << 5 | d.getSeconds() >> 1) << 16) >>> 0;

/** The entries in one LIST answer: size, date, attribute, name with a closing zero, filled up to a word. */
export function parseEntries(bytes) {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const decoder = new TextDecoder("shift_jis");
  const rows = [];
  for (let at = 0; at + 9 < bytes.length;) {
    const end = bytes.indexOf(0, at + 9);
    if (end < 0) throw new TextError("card.badList");
    const raw = [...bytes.subarray(at + 9, end)];
    rows.push({ name: decoder.decode(Uint8Array.from(raw)), raw, size: view.getUint32(at, true), folder: !!(bytes[at + 8] & 0x10), when: fatDate(view.getUint32(at + 4, true)) });
    at = (end + 4) & ~3;
  }
  return rows;
}

/** True while the connected firmware knows the command for the whole card. */
export const cardUsable = session => !!(session?.device?.blech && session.device.blech.flags & BLECH.FLAG_CARD);

async function withCard(session, work) {
  return session.exclusive(async () => {
    const model = await prepare(session);
    const info = await session.sender.blechInfo(model);
    if (!info || !(info.flags & BLECH.FLAG_CARD)) throw new TextError("card.tooOld");
    return work(session.sender, model);
  });
}

async function listFolder(sender, model, path) {
  const rows = [];
  for (let first = 0; first !== BLECH.CARD_LIST_END;) {
    const { words, bytes } = await sender.card(LIST, path.bytes, { a: first }, model);
    if (words[1] <= first) throw new TextError("card.badList");
    rows.push(...parseEntries(bytes.subarray(0, words[2])));
    first = words[1];
  }
  return rows;
}

/** Folders first, then by name. */
export const inOrder = rows => rows.sort((a, b) => b.folder - a.folder || a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: "base" }));

/** The entries of a folder in order. `{ name, raw, size, folder, when }`. */
export async function readFolder(session, path) {
  return inOrder(await withCard(session, (sender, model) => listFolder(sender, model, path)));
}

/** Free and all bytes of the card; `free` is null when the card does not say it (it is counted only by a full search). */
export function readSpace(session) {
  return withCard(session, async (sender, model) => {
    const { words: [, , free, sectors, clusters] } = await sender.card(SPACE, [], {}, model);
    return { free: free === 0xffffffff ? null : free * sectors * 512, total: clusters * sectors * 512 };
  });
}

/** The whole file. `onProgress(done, total)`, `signal` stops between two requests. */
export function readCardFile(session, path, { onProgress, signal } = {}) {
  return withCard(session, (sender, model) => sender.cardRead(path.bytes, model, onProgress, signal));
}

const same = (a, b) => a.length === b.length && a.every((v, i) => v === b[i]);
const missing = e => e instanceof SendError && e.status === BLECH.STATUS.FILE && NO_ENTRY.includes(e.code);

/**
 * `bytes` as the file `path`. `replace`: an existing file may go, only for the finished new one. A firmware file is read back whole
 * from the card and compared before it gets its name, because an update from a wrong one leaves the device without a firmware.
 * After a failure the upload file is removed again; what was on the card before is unchanged.
 */
export function writeCardFile(session, path, bytes, { replace = false, when = new Date(), onProgress, signal } = {}) {
  const role = cardRole(path.text);
  if (bytes.length > MAX_FILE) throw new TextError("card.tooLarge");
  if (role === "firmware" && bytes.length !== BLECH.FILE_LIMIT) throw new TextError("card.wrongFirmwareSize");
  const target = path.bytes;
  return withCard(session, async (sender, model) => {
    const upload = CardPath.of(UPLOAD).bytes;
    try {
      await sender.cardUpload(bytes, path.raw.at(-1), model, onProgress, signal);
      if (/\.(vsb|bin)$/i.test(path.name) && !same(await sender.cardRead(upload, model, undefined, signal), bytes)) throw new TextError("card.verify");
      signal?.throwIfAborted();
      await sender.card(COMMIT, target, { a: bytes.length, b: fatStamp(when), c: replace ? 1 : 0 }, model);
    } catch (e) {
      try { await sender.card(DELETE, upload, {}, model); }
      catch { /* there was none, or the line is gone: the next upload starts it anew */ }
      throw e;
    }
    const row = (await listFolder(sender, model, path.up())).find(r => same(r.raw, path.raw.at(-1)) || r.name.toLowerCase() === path.name.toLowerCase());
    if (row?.size !== bytes.length) throw new TextError("card.verify");
  });
}

/** Another name in the same folder. */
export function renameCard(session, path, name) {
  const target = path.up().named(name);
  return withCard(session, (sender, model) => sender.card(RENAME, path.bytes, { more: target.raw.at(-1) }, model)).then(() => target);
}

/** Deletes a file or an empty folder. One that is gone already is not an error. */
export function deleteCard(session, path) {
  if (!path.parts.length) throw new RangeError("the card's root");
  return withCard(session, async (sender, model) => {
    try { await sender.card(DELETE, path.bytes, {}, model); }
    catch (e) { if (!missing(e)) throw e; }
  });
}

/** A new folder `name` in the folder `path`. */
export function makeCardFolder(session, path, name) {
  const target = path.named(name);
  return withCard(session, (sender, model) => sender.card(MKDIR, target.bytes, {}, model)).then(() => target);
}
