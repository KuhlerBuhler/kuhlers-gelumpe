/**
 * The sample file of the card, KORG/<folder>/Sample/e2sSample.all (docs/hintergrund/sample-datei.md): a 4096-byte header
 * with one offset per slot, then one RIFF/WAVE file per sample that carries the sampler's own record, "korg" with "esli".
 * Parsing, adding and removing work on bytes only, so the page can run them on a file from a card reader and the editor
 * can run the same plan on the card through the device.
 */
import { render, text, TextError } from "./text.mjs";

export const SLOTS = 1020;
export const HEADER = 4096;
export const FIRST_USER = 500;                  // zero-based slots 500 to 998 are shown as 501 to 999
export const LAST_USER = 998;
export const ESLI = 1172;
/** The firmware finds a sample through this number: two samples with the same one, and only one of them plays. */
const importNumber = slot => slot + 50;
/** The start of the esli record: the slot twice (bytes 0 and 78), the name, the import number (byte 20) and every field the page edits. */
const RECORD_HEAD = 80;
/** TUNE in the esli record: int8, one unit per semitone (hardtekkhub reference-data.js, sampleTune 0x04D; the emulator case in
 * tools/emu/user_samples_cases.py stores tune 12 at byte 77). -12 is 0xF4. */
export const ESLI_TUNE = 0x4d;
export const TUNE_MAX = 63;
export const NAME_MAX = 15;
/** The DSP's user bank of the red (25 MiB, less the swap's guard): one sample with more PCM bytes can never be loaded. */
export const SAMPLE_MAX = 0x1900000 - 32;
const MAGIC = "e2s sample all\x1a\0";
const WAV_FORMATS = new Set([16, 24]);

/**
 * The blue Electribe 2 with the user samples patch (tools/patch/user_samples.py) loads at most 64 samples of the same file at
 * every start, slots 501 to 999 in their order, as 16-bit mono at their own rate, into the DSP's PCM window behind the factory waves. It takes
 * 16 bit only (24 is skipped), averages stereo, and skips one that does not fit and goes on with the next.
 */
export const BLUE_MAX = 64;
/** The room behind the factory waves: the window's end 0x1365AE0 minus 0xE03E60, where the waves end in the emulator's
 * rebuild (docs/messungen/2026-11-12-blau-sample-import.md). The device computes it from its own tables, so it is an estimate. */
export const BLUE_ROOM = 0x1365ae0 - 0xe03e60;
/** What one sample of `bytes` 16-bit mono bytes takes in the window: the values and 64 bytes of zeros, on 32 bytes. */
export const blueCost = bytes => (bytes + 0x5f) & ~0x1f;

/** A problem with the sample file or a WAV; `key` and `vars` are a text (src/text.mjs). */
export class SampleFileError extends TextError {}

const u16 = (b, i) => b[i] | (b[i + 1] << 8);
const u32 = (b, i) => (b[i] | (b[i + 1] << 8) | (b[i + 2] << 16) | (b[i + 3] << 24)) >>> 0;
const put32 = (b, i, n) => { b[i] = n & 255; b[i + 1] = (n >>> 8) & 255; b[i + 2] = (n >>> 16) & 255; b[i + 3] = (n >>> 24) & 255; };
const put16 = (b, i, n) => { b[i] = n & 255; b[i + 1] = (n >>> 8) & 255; };
const tag = (b, i) => String.fromCharCode(b[i], b[i + 1], b[i + 2], b[i + 3]);
const ascii = (b, i, n) => { let s = ""; for (let k = i; k < i + n && b[k]; k++) s += String.fromCharCode(b[k]); return s; };

/** Walks the chunks of one RIFF/WAVE: { fmt, data, korg } as { at, size } where `at` is the start of the chunk's body. */
export function wavChunks(bytes, start = 0, limit = bytes.length) {
  if (limit - start < 12 || tag(bytes, start) !== "RIFF" || tag(bytes, start + 8) !== "WAVE") throw new SampleFileError("samplefile.noWav");
  const found = {};
  const end = Math.min(limit, start + 8 + u32(bytes, start + 4));
  for (let at = start + 12; at + 8 <= end;) {
    const size = u32(bytes, at + 4);
    const name = tag(bytes, at).trim();
    if (!(name in found)) found[name] = { at: at + 8, size: Math.min(size, end - at - 8) };
    at += 8 + size + (size & 1);
  }
  return found;
}

function describe(bytes, start, limit) {
  const c = wavChunks(bytes, start, limit);
  if (!c.fmt || c.fmt.size < 16 || !c.data) throw new SampleFileError("samplefile.chunks");
  const tagNo = u16(bytes, c.fmt.at);
  const channels = u16(bytes, c.fmt.at + 2);
  const rate = u32(bytes, c.fmt.at + 4);
  const bits = u16(bytes, c.fmt.at + 14);
  const frames = Math.floor(c.data.size / Math.max(1, channels * (bits >> 3)));
  let name = "";
  if (c.korg && c.korg.size >= 4 + 4 + 18 && tag(bytes, c.korg.at) === "esli") name = ascii(bytes, c.korg.at + 8 + 2, 16);
  // the layout the firmware writes and the blue's loader reads: fmt of 16 bytes first, data right behind it
  const layout = tag(bytes, start + 12) === "fmt " && u32(bytes, start + 16) === 16 && tag(bytes, start + 36) === "data";
  return { tagNo, channels, rate, bits, frames, name, layout, dataSize: c.data.size, esli: c.korg && tag(bytes, c.korg.at) === "esli" ? c.korg.at + 8 : null, esliSize: c.korg ? c.korg.size - 8 : 0 };
}

/**
 * The samples of a sample file, in slot order. `problem` is finished text in the page's language; `record` is the start of the
 * sample's esli record and where it lies in the entry, null without one.
 * @returns {{ size: number, samples: { slot: number, offset: number, length: number, name: string, rate: number, channels: number, bits: number, frames: number, problem: string|null }[] }}
 */
export function parseSampleFile(bytes) {
  if (bytes.length < HEADER || ascii(bytes, 0, 14) !== "e2s sample all" || bytes[14] !== 0x1a) {
    throw new SampleFileError("samplefile.notAll");
  }
  const entries = [];
  for (let slot = 0; slot < SLOTS; slot++) {
    const offset = u32(bytes, 16 + 4 * slot);
    if (offset) entries.push({ slot, offset });
  }
  const byOffset = [...entries].sort((a, b) => a.offset - b.offset);
  const samples = entries.map(e => {
    const next = byOffset.find(o => o.offset > e.offset)?.offset ?? bytes.length;
    const base = { slot: e.slot, offset: e.offset, length: 0, name: "", rate: 0, channels: 0, bits: 0, frames: 0, problem: null };
    if (e.offset < HEADER || e.offset + 12 > bytes.length) return { ...base, problem: render(text("samplefile.outside")) };
    try {
      const length = 8 + u32(bytes, e.offset + 4);
      if (e.offset + length > bytes.length) return { ...base, length: bytes.length - e.offset, problem: render(text("samplefile.cut")) };
      const d = describe(bytes, e.offset, e.offset + length);
      return { ...base, length: Math.min(length, next - e.offset), name: d.name, rate: d.rate, channels: d.channels, bits: d.bits, frames: d.frames, tagNo: d.tagNo, layout: d.layout, dataSize: d.dataSize, record: d.esli !== null && d.esliSize >= RECORD_HEAD ? { at: d.esli - e.offset, bytes: bytes.slice(d.esli, d.esli + RECORD_HEAD) } : null, problem: null };
    } catch (error) { return { ...base, length: Math.max(0, next - e.offset), problem: error.message }; }
  });
  return { size: bytes.length, samples };
}

/** A sample file with no sample in it: the header only, as a first sample is added to a card that has none. */
export function emptySampleFile() {
  const out = new Uint8Array(HEADER);
  for (let i = 0; i < MAGIC.length; i++) out[i] = MAGIC.charCodeAt(i);
  return out;
}

/**
 * The same list as parseSampleFile, from a file that is not here: `read(offset, length)` returns the bytes (fewer at the end of the
 * file), `size` is the file's size. It reads the header and, for each sample, the first 44 bytes and the start of the record behind
 * the audio, a few bytes each, not the audio. An entry laid out otherwise than the firmware writes it (fmt, data, korg) is listed
 * with its length from the RIFF header and a problem, so it can still be removed.
 * @param {(offset: number, length: number) => Promise<Uint8Array>} read
 * @param {(done: number, total: number) => void} [onProgress]
 */
export async function parseRemote(read, size, onProgress) {
  if (size < HEADER) throw new SampleFileError("samplefile.short");
  const header = await read(0, HEADER);
  if (header.length < HEADER || ascii(header, 0, 14) !== "e2s sample all" || header[14] !== 0x1a) {
    throw new SampleFileError("samplefile.notAll");
  }
  const entries = [];
  for (let slot = 0; slot < SLOTS; slot++) {
    const offset = u32(header, 16 + 4 * slot);
    if (offset) entries.push({ slot, offset });
  }
  const samples = [];
  for (const [i, e] of entries.entries()) {
    onProgress?.(i, entries.length);
    const base = { slot: e.slot, offset: e.offset, length: 0, name: "", rate: 0, channels: 0, bits: 0, frames: 0, problem: null };
    if (e.offset < HEADER || e.offset + 12 > size) { samples.push({ ...base, problem: render(text("samplefile.outside")) }); continue; }
    const head = await read(e.offset, 44);
    if (head.length < 12 || tag(head, 0) !== "RIFF" || tag(head, 8) !== "WAVE") { samples.push({ ...base, problem: render(text("samplefile.noWav")) }); continue; }
    const length = 8 + u32(head, 4);
    if (e.offset + length > size) { samples.push({ ...base, length: size - e.offset, problem: render(text("samplefile.cut")) }); continue; }
    const layout = head.length >= 44 && tag(head, 12) === "fmt " && u32(head, 16) === 16 && tag(head, 36) === "data";
    if (!layout) { samples.push({ ...base, length, problem: render(text("samplefile.layout")) }); continue; }
    const channels = u16(head, 22);
    const bits = u16(head, 34);
    const dataSize = u32(head, 40);
    const korgAt = e.offset + 44 + dataSize + (dataSize & 1);
    let name = "";
    let record = null;
    if (korgAt + 16 + RECORD_HEAD <= e.offset + length) {
      const korg = await read(korgAt, 16 + RECORD_HEAD);
      if (tag(korg, 0) === "korg" && tag(korg, 8) === "esli") {
        name = ascii(korg, 16 + 2, 16);
        record = { at: korgAt + 16 - e.offset, bytes: korg.slice(16) };
      }
    }
    samples.push({ ...base, length, name, rate: u32(head, 24), channels, bits, frames: Math.floor(dataSize / Math.max(1, channels * (bits >> 3))), tagNo: u16(head, 20), layout, dataSize, record, problem: null });
  }
  onProgress?.(entries.length, entries.length);
  return { size, samples, header };
}

/** Name as the sampler stores it: printable ASCII, at most 15 letters. */
export const cleanSampleName = text => text.replace(/[^\x20-\x7e]/g, "").trim().slice(0, NAME_MAX);

/**
 * One sample entry out of a WAV: fmt, data and the "korg" chunk with its 1172-byte "esli" record. An esli the WAV
 * brings is kept and only gets the slot, its import number and the name; without one the record is the one tools/emu/sampleset.py builds.
 * `record` is used in place of either.
 * 24 bit becomes 16 bit: the red's loader keeps only 16 (docs/messungen/2026-10-15-sample-fehler.md), the blue's skips 24.
 */
export function entryFromWav(wav, slot, name, { tune, record: given = null } = {}) {
  const c = wavChunks(wav);
  if (!c.fmt || c.fmt.size < 16 || !c.data) throw new SampleFileError("samplefile.chunks");
  const d = describe(wav, 0, wav.length);
  if (d.tagNo !== 1) throw new SampleFileError("samplefile.notPcm", { format: d.tagNo });
  if (!WAV_FORMATS.has(d.bits)) throw new SampleFileError("samplefile.bits", { bits: d.bits });
  if (d.channels < 1 || d.channels > 2) throw new SampleFileError("samplefile.channels", { channels: d.channels });
  if (!d.frames) throw new SampleFileError("samplefile.noAudio");
  let pcm = wav.subarray(c.data.at, c.data.at + c.data.size);
  if (d.bits === 24) pcm = to16Bit(pcm);
  if (pcm.length > SAMPLE_MAX) throw new SampleFileError("samplefile.tooBig", { size: Math.round(pcm.length / 1048576), max: 25 });
  const record = new Uint8Array(ESLI);
  const kept = d.esli !== null && c.korg.size >= 8 + ESLI;
  if (given) record.set(given);
  else if (kept) record.set(wav.subarray(d.esli, d.esli + ESLI));
  else {
    const frameBytes = d.channels * 2;
    const bytesOf16 = d.frames * frameBytes;
    put16(record, 18, 2);
    record[25] = 0x7f; record[27] = 1;
    put16(record, 34, 0x42e6);
    put16(record, 36, 0xffff);
    put32(record, 44, Math.max(bytesOf16 - frameBytes, 0));
    put32(record, 48, Math.max(bytesOf16 - frameBytes, 0));
    record[52] = 1;
    put32(record, 60, bytesOf16);
    record[64] = 1; record[67] = 1;
    put16(record, 68, 0x04b0);
    put32(record, 72, d.rate);
    if (d.channels === 2) record[65] = 1;
  }
  if (tune !== undefined) record[ESLI_TUNE] = tune & 255;
  put16(record, 0, slot);
  put16(record, 20, importNumber(slot));
  put16(record, 78, slot);
  record.fill(0, 2, 18);
  for (let i = 0; i < Math.min(name.length, NAME_MAX); i++) record[2 + i] = name.charCodeAt(i);
  const fmt = new Uint8Array(16);
  fmt.set(wav.subarray(c.fmt.at, c.fmt.at + 16));
  if (d.bits === 24) { put32(fmt, 8, d.rate * d.channels * 2); put16(fmt, 12, d.channels * 2); put16(fmt, 14, 16); }
  const korgBody = 4 + 4 + ESLI;
  const body = 4 + (8 + 16) + (8 + pcm.length + (pcm.length & 1)) + (8 + korgBody);
  const out = new Uint8Array(8 + body);
  let at = 0;
  const text = s => { for (const ch of s) out[at++] = ch.charCodeAt(0); };
  text("RIFF"); put32(out, at, body); at += 4; text("WAVE");
  text("fmt "); put32(out, at, 16); at += 4; out.set(fmt, at); at += 16;
  text("data"); put32(out, at, pcm.length); at += 4; out.set(pcm, at); at += pcm.length + (pcm.length & 1);
  text("korg"); put32(out, at, korgBody); at += 4; text("esli"); put32(out, at, ESLI); at += 4; out.set(record, at);
  return out;
}

/** The fields of a record the page shows and edits: `level` is +12 dB. */
export const recordFields = head => ({ category: u16(head, 18), tune: (head[ESLI_TUNE] << 24) >> 24, level: head[66] !== 0, oneShot: head[52] !== 0 });

/**
 * What a sample plays of its audio, in frames: from START to END, and its loop start counted from there, null for a one-shot.
 * Loop and END are stored counted from START. A record whose points do not fit the audio plays all of it.
 * @param {Uint8Array} head the start of its record
 */
export function playedPart(head, { frames, channels }) {
  const [start, loop, end] = [40, 44, 48].map(at => Math.floor(u32(head, at) / (2 * channels)));
  const fits = end > 0 && start < frames;
  const from = fits ? start : 0;
  const to = fits ? Math.min(frames, start + end + 1) : frames;
  return { from, to, loop: head[52] ? null : loop < to - from - 1 ? loop : 0 };
}

/**
 * The start of a record with `fields` changed; what is not named stays. The firmware's import number of a user slot is the slot + 50.
 * One-shot is a flag and, as SAMPLE EDIT stores it, a loop start on the end point; off puts the loop start back to the start.
 * `loop` is the loop start of a sample that is no one-shot, in bytes of 16-bit audio from its start.
 * @param {{ slot?: number, name?: string, category?: number, tune?: number, level?: boolean, oneShot?: boolean, loop?: number }} fields
 */
function editRecord(head, { slot, name, category, tune, level, oneShot, loop }) {
  const out = Uint8Array.from(head);
  if (slot !== undefined) { put16(out, 0, slot); put16(out, 20, importNumber(slot)); put16(out, 78, slot); }
  if (name !== undefined) {
    out.fill(0, 2, 18);
    for (let i = 0; i < Math.min(name.length, NAME_MAX); i++) out[2 + i] = name.charCodeAt(i);
  }
  if (category !== undefined) put16(out, 18, category);
  if (tune !== undefined) out[ESLI_TUNE] = tune & 255;
  if (level !== undefined) out[66] = level ? 1 : 0;
  if (oneShot !== undefined && oneShot !== (head[52] !== 0)) {
    out[52] = oneShot ? 1 : 0;
    if (oneShot) put32(out, 44, u32(out, 48));
    else if (u32(out, 44) >= u32(out, 48)) put32(out, 44, 0);
  }
  if (loop !== undefined && !out[52]) put32(out, 44, Math.min(loop, u32(out, 48)));
  return out;
}

/** A copy of one entry (a WAV with its esli record) with `fields` changed. */
export function editEntry(entry, fields) {
  const { korg } = wavChunks(entry);
  const out = Uint8Array.from(entry);
  out.set(editRecord(entry.subarray(korg.at + 8, korg.at + 8 + RECORD_HEAD), fields), korg.at + 8);
  return out;
}

/** One entry with the import number of its slot, which a file made elsewhere may not have. */
export function numberedEntry(entry, slot) {
  const { korg } = wavChunks(entry);
  const right = slot < FIRST_USER || !korg || korg.size < 8 + RECORD_HEAD || u16(entry, korg.at + 8 + 20) === importNumber(slot);
  return right ? entry : editEntry(entry, { slot });
}

/**
 * What a change to the file comes to, as little as possible to move: the new header, the entries that stay and where they
 * go (compacted, in the order they lie in the file), and the new entries appended behind them. Removing leaves no gap. A sample
 * that gets another slot or other values keeps its place in the file: the header and the start of its record change (`patches`),
 * and so does the record of a user sample whose import number is not its slot's.
 * @param {Uint8Array} header the first 4096 bytes of the old file (or the whole file)
 * @param {{ samples: { slot: number, offset: number, length: number }[], size: number }} parsed
 * @param {{ remove?: Iterable<number>, edit?: Iterable<[number, object]>, add?: { slot: number, bytes: Uint8Array }[], anySlot?: boolean }} change `edit`: the slot in the old file and the fields of editRecord; two samples can swap their slots. `anySlot`: new entries may lie below the user slots too
 * @returns {{ header: Uint8Array, keeps: { from: number, to: number, length: number }[], moves: { from: number, to: number, length: number }[], patches: { at: number, bytes: Uint8Array }[], appends: { at: number, bytes: Uint8Array }[], size: number }}
 */
export function planChange(header, parsed, { remove = [], edit = [], add = [], anySlot = false } = {}) {
  const gone = new Set(remove);
  const edits = new Map([...edit].filter(([slot]) => !gone.has(slot)));
  const target = new Map([...edits].map(([from, { slot = from }]) => [from, slot]).filter(([from, to]) => from !== to));
  const slots = new Set(parsed.samples.map(s => s.slot).filter(s => !gone.has(s) && !target.has(s)));
  const claim = slot => {
    if (slots.has(slot)) throw new SampleFileError("samplefile.slotTaken", { slot: slot + 1 });
    if (!anySlot && (slot < FIRST_USER || slot > LAST_USER)) throw new SampleFileError("samplefile.slotRange", { slot: slot + 1 });
    slots.add(slot);
  };
  for (const to of target.values()) claim(to);
  for (const a of add) claim(a.slot);
  const out = new Uint8Array(HEADER);
  out.set(header.subarray(0, 16));
  const keeps = [];
  const moves = [];
  const patches = [];
  let end = HEADER;
  for (const s of [...parsed.samples].filter(x => !gone.has(x.slot)).sort((a, b) => a.offset - b.offset)) {
    const slot = target.get(s.slot) ?? s.slot;
    put32(out, 16 + 4 * slot, end);
    const edited = edits.get(s.slot);
    if (edited && !s.record) throw new SampleFileError("samplefile.layout");
    const user = slot >= FIRST_USER;
    if (edited || (user && s.record && u16(s.record.bytes, 20) !== importNumber(slot))) {
      patches.push({ at: end + s.record.at, bytes: editRecord(s.record.bytes, { ...(user && { slot }), ...edited }) });
    }
    keeps.push({ from: s.offset, to: end, length: s.length });
    if (s.offset !== end) moves.push({ from: s.offset, to: end, length: s.length });
    end += s.length;
  }
  const appends = [];
  for (const a of add) {
    put32(out, 16 + 4 * a.slot, end);
    appends.push({ at: end, bytes: a.bytes });
    end += a.bytes.length;
  }
  return { header: out, keeps, moves, patches, appends, size: end };
}

/** Runs a plan on the whole old file in memory (the card reader path); the device runs the same plan on the card. */
export function applyPlan(file, plan) {
  const out = new Uint8Array(plan.size);
  out.set(plan.header, 0);
  for (const k of plan.keeps) out.set(file.subarray(k.from, k.from + k.length), k.to);
  for (const p of [...plan.patches, ...plan.appends]) out.set(p.bytes, p.at);
  return out;
}

/** 16-bit PCM out of 24-bit: the top 16 bits of each value. */
export function to16Bit(pcm) {
  const values = Math.floor(pcm.length / 3);
  const out = new Uint8Array(values * 2);
  for (let i = 0; i < values; i++) {
    out[2 * i] = pcm[3 * i + 1];
    out[2 * i + 1] = pcm[3 * i + 2];
  }
  return out;
}

/**
 * What the blue Electribe 2 makes of the samples of a file at its next start: in slot order, each loaded or skipped with
 * a reason ("slot": below 501; "format": not 16-bit PCM laid out as the firmware writes it; "room": does
 * not fit; "max": 64 are loaded), and the room the loaded ones take. Mirrors the loader of tools/patch/user_samples.py.
 * @param {{ slot: number, problem: string|null, tagNo?: number, layout?: boolean, bits: number, channels: number, rate: number, dataSize?: number }[]} samples
 * @param {number} [room]
 * @returns {{ used: number, room: number, loaded: number, skip: Map<number, "slot"|"format"|"room"|"max"> }}
 */
export function blueLoad(samples, room = BLUE_ROOM) {
  const skip = new Map();
  let used = 0;
  let loaded = 0;
  for (const s of [...samples].sort((a, b) => a.slot - b.slot)) {
    if (s.slot < FIRST_USER || s.slot > LAST_USER) { skip.set(s.slot, "slot"); continue; }
    if (loaded >= BLUE_MAX) { skip.set(s.slot, "max"); continue; }
    const ok = !s.problem && (s.tagNo ?? 1) === 1 && s.layout !== false && s.bits === 16 && (s.channels === 1 || s.channels === 2) && s.rate >= 1000 && s.rate <= 192000;
    const bytes = ok ? Math.floor((s.dataSize ?? s.frames * s.channels * 2) / s.channels) & ~1 : 0;
    if (!ok || bytes < 4) { skip.set(s.slot, "format"); continue; }
    const cost = blueCost(bytes);
    if (used + cost > room) { skip.set(s.slot, "room"); continue; }
    used += cost;
    loaded++;
  }
  return { used, room, loaded, skip };
}
