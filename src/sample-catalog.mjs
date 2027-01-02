/**
 * The catalogs of the app: a catalog is one sample file. Its audio is cut out, so audio several catalogs hold is kept once, and the
 * rest (the frame) puts the file together again byte for byte. Works on bytes only, the store is site/app/catalogs.mjs.
 */
import { crc32 } from "./protocol.mjs";
import { ESLI, FIRST_USER, LAST_USER, numberedEntry, parseSampleFile, planChange, SampleFileError, recordFields, to16Bit, wavChunks } from "./sample-file.mjs";
import { detectBpm } from "./bpm-detect.mjs";
import { detectKey } from "./key-detect.mjs";
import { NO_SAMPLE, PARTS } from "./pattern-set.mjs";

/**
 * A sample of a catalog; `audio` names its audio, null for an entry that cannot be read, which stays in the frame.
 * @typedef {{ slot: number, name: string, category: number|null, tune: number, level: boolean, oneShot: boolean, offset: number, length: number, audio: string|null, added?: number }} CatalogSample added: when it came into its catalog (withTimes)
 * @typedef {{ at: number, size: number, audio: string }} Piece audio cut out of the file at `at`
 */

/** Below this a sound is a single hit, whose tempo and key would be guesses. */
const LOOP_SECONDS = 2;
/** Drum loops reach 1, a chord 0.46 and a falling bass note 0.83 of tempo; a chord reaches 1, drums and noise at most 0.5 of key. */
const SURE_TEMPO = 0.9;
const SURE_KEY = 0.6;

const u16 = (b, i) => b[i] | (b[i + 1] << 8);
const u32 = (b, i) => (u16(b, i) | (u16(b, i + 2) << 16)) >>> 0;

/** The key of audio as an Electribe holds it (16 bit), so a 24-bit WAV and its copy on the card have the same one. */
export const audioKey = ({ crc, size, channels, rate }) => [crc.toString(16).padStart(8, "0"), size, channels, rate].join("-");

/** What the catalog lists of a PCM WAV: its facts, its key and, when it has one, its esli record with the values in it. Throws for one no Electribe plays. */
export function soundFacts(wav) {
  const { fmt, data, korg } = wavChunks(wav);
  if (!fmt || !data) throw new SampleFileError("samplefile.chunks");
  const tagNo = u16(wav, fmt.at);
  if (tagNo !== 1) throw new SampleFileError("samplefile.notPcm", { format: tagNo });
  const channels = u16(wav, fmt.at + 2);
  const rate = u32(wav, fmt.at + 4);
  const bits = u16(wav, fmt.at + 14);
  if (bits !== 16 && bits !== 24) throw new SampleFileError("samplefile.bits", { bits });
  if (channels !== 1 && channels !== 2) throw new SampleFileError("samplefile.channels", { channels });
  const raw = wav.subarray(data.at, data.at + data.size);
  const pcm = bits === 24 ? to16Bit(raw) : raw;
  const frames = Math.floor(pcm.length / (2 * channels));
  if (!frames) throw new SampleFileError("samplefile.noAudio");
  const record = korg?.size >= 8 + ESLI ? wav.slice(korg.at + 8, korg.at + 8 + ESLI) : null;
  return {
    key: audioKey({ crc: crc32(pcm), size: pcm.length, channels, rate }),
    rate, bits, channels, frames, seconds: frames / rate, bytes: wav.length, record,
    ...(record ? recordFields(record) : { category: null, tune: 0, level: false, oneShot: true }),
  };
}

/** Tempo and key of a loop, null for what is not sure: a wrong tempo in the list is worse than none. */
export function tempoAndKey(channels, rate) {
  if (channels[0].length < LOOP_SECONDS * rate) return { bpm: null, tone: null };
  const mono = channels.length === 1 ? channels[0] : channels[0].map((x, i) => (x + channels[1][i]) / 2);
  const tempo = detectBpm(mono, rate);
  const tone = detectKey(mono, rate);
  return { bpm: tempo.confidence >= SURE_TEMPO ? tempo.bpm : null, tone: tone?.confidence >= SURE_KEY ? { key: tone.key, mode: tone.mode } : null };
}

/**
 * A sample file without its audio.
 * @returns {{ frame: Uint8Array, pieces: Piece[], samples: CatalogSample[], audio: Map<string, { sample: CatalogSample, raw: Uint8Array, key: string }> }}
 */
export function splitSampleFile(bytes) {
  const pieces = [];
  const audio = new Map();
  const samples = parseSampleFile(bytes).samples.map(({ slot, name, offset, length, problem }) => {
    const sample = { slot, name, offset, length, category: null, tune: 0, level: false, oneShot: true, audio: null };
    if (problem) return sample;
    const entry = bytes.subarray(offset, offset + length);
    try {
      const { key, bits, category, tune, level, oneShot } = soundFacts(entry);
      const { data } = wavChunks(entry);
      const raw = entry.subarray(data.at, data.at + data.size);
      const id = bits === 16 ? key : `${key}-${bits}-${crc32(raw).toString(16)}`;
      Object.assign(sample, { category, tune, level, oneShot, audio: id });
      if (!audio.has(id)) audio.set(id, { sample, raw, key });
      pieces.push({ at: offset + data.at, size: data.size, audio: id });
    } catch (e) { if (!(e instanceof SampleFileError)) throw e; }
    return sample;
  });
  // Two slots can point at one entry, whose audio is cut out once.
  const cut = [];
  let end = 0;
  for (const piece of pieces.sort((a, b) => a.at - b.at)) {
    if (piece.at < end) continue;
    cut.push(piece);
    end = piece.at + piece.size;
  }
  const frame = new Uint8Array(bytes.length - cut.reduce((sum, p) => sum + p.size, 0));
  let from = 0;
  let to = 0;
  for (const { at, size } of [...cut, { at: bytes.length, size: 0 }]) {
    frame.set(bytes.subarray(from, at), to);
    to += at - from;
    from = at + size;
  }
  return { frame, pieces: cut, samples, audio };
}

/** The file again, or only its bytes from `offset` on; `audio` gives the audio of a piece by its name. */
export function joinSampleFile(frame, pieces, audio, { offset = 0, length = frame.length + pieces.reduce((sum, p) => sum + p.size, 0) - offset } = {}) {
  const out = new Uint8Array(length);
  const put = (bytes, at) => {
    const from = Math.max(0, offset - at);
    const to = Math.min(bytes.length, offset + length - at);
    if (from < to) out.set(bytes.subarray(from, to), at + from - offset);
  };
  let at = 0;
  let used = 0;
  for (const piece of pieces) {
    put(frame.subarray(used, used + piece.at - at), at);
    used += piece.at - at;
    if (piece.at < offset + length && piece.at + piece.size > offset) put(audio(piece.audio), piece.at);
    at = piece.at + piece.size;
  }
  put(frame.subarray(used), at);
  return out;
}

/**
 * A slot for each sound: its own one while that is free, else the next free one from `first` on. `left` found none.
 * @template {{ slot?: number|null }} T
 * @param {T[]} sounds
 * @param {Set<number>} taken the slots that are not free
 * @returns {{ placed: { sound: T, slot: number }[], left: T[] }}
 */
export function giveSlots(sounds, taken, first = FIRST_USER) {
  const full = new Set(taken);
  const own = new Map();
  for (const sound of sounds) {
    if (!(sound.slot >= FIRST_USER && sound.slot <= LAST_USER) || full.has(sound.slot)) continue;
    own.set(sound, sound.slot);
    full.add(sound.slot);
  }
  const placed = [];
  const left = [];
  let next = first;
  for (const sound of sounds) {
    while (!own.has(sound) && full.has(next)) next++;
    if (own.has(sound)) placed.push({ sound, slot: own.get(sound) });
    else if (next > LAST_USER) left.push(sound);
    else placed.push({ sound, slot: next++ });
  }
  return { placed, left };
}

/**
 * The change that makes a sample file hold the samples of a catalog. What is the same already stays where it is; so do samples below
 * the user slots the catalog has none for.
 * @param {Uint8Array} header the file's header, or the whole file
 * @param {ReturnType<typeof parseSampleFile>} parsed
 * @param {Uint8Array} catalog the catalog as a sample file
 * @param {(sample: object) => Promise<number>} crcOf the checksum of an entry in the file
 */
export async function planReplace(header, parsed, catalog, crcOf) {
  const wanted = parseSampleFile(catalog).samples.filter(s => !s.problem);
  const there = new Map(parsed.samples.map(s => [s.slot, s]));
  const slots = new Set(wanted.map(s => s.slot));
  const remove = parsed.samples.filter(s => s.slot >= FIRST_USER && !slots.has(s.slot)).map(s => s.slot);
  const add = [];
  for (const { slot, offset, length, name } of wanted) {
    const bytes = catalog.subarray(offset, offset + length);
    const old = there.get(slot);
    const numbered = numberedEntry(bytes, slot);
    if (old && !old.problem && old.length === length && old.name === name) {
      const crc = await crcOf(old);
      // One with the wrong import number stays too: planChange puts the right one into its record.
      if (crc === crc32(numbered) || crc === crc32(bytes)) continue;
    }
    if (old) remove.push(slot);
    add.push({ slot, bytes: numbered });
  }
  return planChange(header, parsed, { remove, add, anySlot: true });
}

/** The number a part of the blue Electribe has for the sample of the first user slot: they follow Korg's own oscillators (OSC_COUNT in tools/patch/user_samples.py). */
const BLUE_FIRST_USER = 409;

/** The user slots the patterns play, each with the numbers of its patterns, from 1. A pattern keeps only the number of a sample. */
export function usedSlots(patterns, { blue = false } = {}) {
  const offset = blue ? FIRST_USER - BLUE_FIRST_USER : 0;
  const used = new Map();
  patterns.forEach((pattern, i) => {
    for (let part = 0; part < PARTS; part++) {
      const number = pattern.raw("part.sample", [part]);
      const slot = number + offset;
      if (number === NO_SAMPLE || slot < FIRST_USER || slot > LAST_USER) continue;
      const list = used.get(slot) ?? [];
      if (list.at(-1) !== i + 1) used.set(slot, [...list, i + 1]);
    }
  });
  return used;
}

/**
 * Lets the patterns of a file play their samples on other slots.
 * @param {import("./pattern.mjs").PatternFile} file changed in place
 * @param {Map<number, number>} moves the new slot by the one the patterns have
 */
export function movePlayedSlots(file, moves) {
  const offset = file.blue ? FIRST_USER - BLUE_FIRST_USER : 0;
  for (let n = 1; n <= file.count; n++) {
    const pattern = file.pattern(n);
    let changed = false;
    for (let part = 0; part < PARTS; part++) {
      const number = pattern.raw("part.sample", [part]);
      if (number === NO_SAMPLE || !moves.has(number + offset)) continue;
      pattern.setRaw("part.sample", [part], moves.get(number + offset) - offset);
      changed = true;
    }
    if (changed) file.replace(n, pattern);
  }
}

/** Sounds that came in within this time count as one import. */
const IMPORT_MS = 60 * 60 * 1000;
/**
 * The samples of a catalog with the time each came in (`added`), 0 for those it began with.
 * @param {CatalogSample[]} samples
 * @param {CatalogSample[]|null} before what the catalog held until now, null for a new one
 */
export function withTimes(samples, before, now) {
  if (!before) return samples.map(s => ({ ...s, added: 0 }));
  const times = new Map(before.map(s => [s.audio, s.added ?? 0]));
  const slots = new Map(before.map(s => [s.slot, s]));
  const here = new Set(samples.map(s => s.audio));
  return samples.map(s => {
    if (times.has(s.audio)) return { ...s, added: times.get(s.audio) };
    // Changed audio on its old slot is the same sample.
    const old = slots.get(s.slot);
    return { ...s, added: old && !here.has(old.audio) ? old.added ?? 0 : now };
  });
}
/** The slots of the samples that came in last. */
export function lastAdded(samples) {
  const newest = Math.max(0, ...samples.map(s => s.added ?? 0));
  return new Set(newest ? samples.filter(s => s.added && s.added > newest - IMPORT_MS).map(s => s.slot) : []);
}
