/**
 * The person's own collection of samples: taking a sample file apart into sounds, telling the same audio again, and putting picked
 * sounds into a new sample file. Works on bytes only, the store is site/app/my-sounds.mjs.
 */
import { crc32 } from "./protocol.mjs";
import { ESLI, FIRST_USER, LAST_USER, cleanSampleName, editEntry, entryFromWav, parseSampleFile, SampleFileError, recordFields, to16Bit, wavChunks } from "./sample-file.mjs";
import { detectBpm } from "./bpm-detect.mjs";
import { detectKey } from "./key-detect.mjs";
import { NO_SAMPLE, PARTS } from "./pattern-set.mjs";

/**
 * Where a sound came from: the slot in the sample file `set`, with the name and the whole esli record it had there. The same audio can
 * lie on several slots with other names and loops. A folder has no slots; the record is null once the audio was edited, whose length
 * and loop it would no longer tell.
 * @typedef {{ set: number, slot: number|null, name: string, record: Uint8Array|null }} Origin
 * @typedef {{ id: number, name: string, category: number|null, origins: Origin[], changed?: { name?: string, category?: number, tune?: number, level?: boolean, oneShot?: boolean } }} CatalogSound
 *   changed: what the person changed in the catalog; it goes over the values of every origin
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

/** The samples of a sample file, each as a WAV of its own, and the broken ones with the reason. */
export function takeApart(bytes) {
  const sounds = [];
  const broken = [];
  for (const { slot, name, offset, length, problem } of parseSampleFile(bytes).samples) {
    if (problem) { broken.push({ slot, name, problem }); continue; }
    sounds.push({ slot, name, wav: bytes.slice(offset, offset + length) });
  }
  return { sounds, broken };
}

/** The user slots the patterns play, each with the numbers of its patterns, from 1. A pattern keeps only the number of a sample. */
export function usedSlots(patterns) {
  const used = new Map();
  patterns.forEach((pattern, i) => {
    for (let part = 0; part < PARTS; part++) {
      const slot = pattern.raw("part.sample", [part]);
      if (slot === NO_SAMPLE || slot < FIRST_USER || slot > LAST_USER) continue;
      const list = used.get(slot) ?? [];
      if (list.at(-1) !== i + 1) used.set(slot, [...list, i + 1]);
    }
  });
  return used;
}

/**
 * Gives every sound its slot in a new sample file. A slot the patterns play belongs to the sound that lay there in one of the files
 * `sets`, the first of them that has one; that sound comes along even when it was not picked, and without one the slot stays free for
 * the person to fill. The others keep their slot when `keep` is on
 * and it is free, else they follow on the free slots by category and name.
 * @param {CatalogSound[]} sounds the whole catalog
 * @param {Iterable<number>} picked the ids of the picked sounds
 * @param {{ keep?: boolean, sets?: number[], used?: Map<number, number[]> }} [options]
 * @returns {{ places: { sound: CatalogSound, origin: Origin|null, slot: number }[], moved: { sound: CatalogSound, from: number, to: number }[], gaps: number[], left: CatalogSound[] }}
 *   moved: sounds whose own slot was taken; left: sounds without a slot
 */
export function assignSlots(sounds, picked, { keep = true, sets = [], used = new Map() } = {}) {
  const taken = new Map();
  const gaps = [];
  const placed = new Set();
  const place = (sound, origin, slot) => { taken.set(slot, { sound, origin, slot }); placed.add(sound.id); };
  const inSets = new Map();
  for (const set of sets) for (const sound of sounds) for (const origin of sound.origins) if (origin.set === set && origin.slot !== null && !inSets.has(origin.slot)) inSets.set(origin.slot, { sound, origin });
  for (const slot of [...used.keys()].sort((a, b) => a - b)) {
    const there = inSets.get(slot);
    if (there) place(there.sound, there.origin, slot); else gaps.push(slot);
  }
  const closed = new Set(gaps);
  const free = slot => slot >= FIRST_USER && slot <= LAST_USER && !taken.has(slot) && !closed.has(slot);
  const wanted = new Set(picked);
  const rest = [];
  const displaced = new Map();
  for (const sound of sounds) {
    if (!wanted.has(sound.id)) continue;
    // Several slots of one file with the same audio are several samples there, and stay that.
    const slots = sound.origins.filter(o => o.slot !== null);
    const own = sets.map(set => slots.filter(o => o.set === set)).find(list => list.length) ?? [];
    const origins = own.length ? own : slots.slice(-1);
    const fits = keep ? origins.filter(o => free(o.slot)) : [];
    for (const origin of fits) place(sound, origin, origin.slot);
    if (placed.has(sound.id)) continue;
    rest.push({ sound, origin: origins[0] ?? null });
    if (keep && origins.length) displaced.set(sound.id, origins[0].slot);
  }
  const category = ({ sound }) => sound.changed?.category ?? sound.category ?? Infinity;
  rest.sort((a, b) => category(a) - category(b) || a.sound.name.localeCompare(b.sound.name) || a.sound.id - b.sound.id);
  const moved = [];
  const left = [];
  let slot = FIRST_USER;
  for (const { sound, origin } of rest) {
    while (slot <= LAST_USER && !free(slot)) slot++;
    if (slot > LAST_USER) { left.push(sound); continue; }
    place(sound, origin, slot);
    if (displaced.has(sound.id)) moved.push({ sound, from: displaced.get(sound.id), to: slot });
  }
  return { places: [...taken.values()].sort((a, b) => a.slot - b.slot), moved, gaps, left };
}

/** The places with the sound of slot `from` on slot `to`; a sound that lies there goes to `from`. Null when `to` is no user slot. */
export function movePlace(places, from, to) {
  if (!Number.isInteger(to) || to < FIRST_USER || to > LAST_USER) return null;
  return places.map(p => (p.slot === from ? { ...p, slot: to } : p.slot === to ? { ...p, slot: from } : p)).sort((a, b) => a.slot - b.slot);
}

/** The entry of a placed sound: its audio with the record it had where it came from. On its old slot it is the old entry byte for byte. */
export function entryFor({ sound, origin, slot }, wav) {
  const { name, ...fields } = sound.changed ?? {};
  const entry = entryFromWav(wav, origin?.slot ?? slot, origin?.name ?? (cleanSampleName(sound.name) || `Sample${slot + 1}`), { record: origin?.record });
  const changes = {
    ...fields,
    ...(origin && origin.slot !== slot ? { slot } : {}),
    ...(origin && name !== undefined ? { name: cleanSampleName(name) } : {}),
  };
  return Object.keys(changes).length ? editEntry(entry, changes) : entry;
}
