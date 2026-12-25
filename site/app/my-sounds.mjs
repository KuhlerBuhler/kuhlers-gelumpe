/** The catalog: the person's own sounds, kept in this browser or app on this computer (IndexedDB). Nothing is sent anywhere. */
import { audioKey, soundFacts, tempoAndKey } from "../../src/sample-catalog.mjs";
import { FIRST_USER, SampleFileError, entryFromWav } from "../../src/sample-file.mjs";
import { pcmOf } from "./sample-audio.mjs";

const DB = "cee.sounds";
const STORES = ["sounds", "audio", "sets"];
/** Sounds written in one go: enough to be fast, few enough to keep only some megabytes in memory. */
const BATCH = 25;
const PEAKS = 120;

/**
 * A sound of the list. The audio lies beside it, so the list opens without it.
 * @typedef {import("../../src/sample-catalog.mjs").CatalogSound & { created: number, seconds: number, channels: number, rate: number, bits: number, frames: number, bytes: number, key: string,
 *   tune: number, level: boolean, oneShot: boolean, bpm: number|null, tone: { key: string, mode: string }|null, peaks: Float32Array }} Sound
 * A file or folder sounds came from; `mark` tells the same one again.
 * @typedef {{ id: number, name: string, created: number, mark: number, slots: boolean }} SoundSet
 * What comes in: `load` gives the WAV; `crc`, where the audio is far away, only its checksum. `about` is for the list, `values` go into a sample file too.
 * @typedef {{ name: string, slot?: number, problem?: string|null, size?: number, channels?: number, rate?: number, bits?: number, load: () => Promise<Uint8Array>, crc?: () => Promise<number>, record?: () => Promise<Uint8Array|null>, about?: { bpm?: number }, values?: { category?: number, tune?: number, level?: boolean, oneShot?: boolean } }} Incoming
 */

const done = request => new Promise((resolve, reject) => { request.onsuccess = () => resolve(request.result); request.onerror = () => reject(request.error); });

async function database() {
  const request = indexedDB.open(DB, 2);
  request.onupgradeneeded = () => {
    const db = request.result;
    for (const name of STORES) if (!db.objectStoreNames.contains(name)) db.createObjectStore(name, name === "audio" ? undefined : { keyPath: "id", autoIncrement: true });
  };
  return done(request);
}

/** The list entry of a WAV without what only the catalog knows, and its record. */
function describe(wav) {
  const { record, ...facts } = soundFacts(wav);
  const { channels, frames, rate } = pcmOf(wav);
  const peaks = window.ui.peaksFromBuffer({ numberOfChannels: channels.length, length: frames, getChannelData: c => channels[c] }, PEAKS);
  return { record, about: { ...facts, ...tempoAndKey(channels, rate), peaks } };
}

export function mySounds() {
  const listeners = new Set();
  async function run(mode, work) {
    const db = await database();
    try {
      const tx = db.transaction(STORES, mode);
      const finished = new Promise((resolve, reject) => { tx.oncomplete = resolve; tx.onabort = tx.onerror = () => reject(tx.error); });
      const result = await work(...STORES.map(name => tx.objectStore(name)));
      await finished;
      return result;
    } finally { db.close(); }
  }
  const tell = () => { for (const listener of listeners) listener(); };
  const changed = async work => { const result = await work; tell(); return result; };
  async function list() {
    const all = await run("readonly", sounds => done(sounds.getAll()));
    // Sounds of the first version of this store have a name and a length only.
    for (const sound of all.filter(s => !s.key)) {
      const { about } = describe(await run("readonly", (_, audio) => done(audio.get(sound.id))));
      Object.assign(sound, { ...about, origins: [], ...sound });
      await run("readwrite", sounds => done(sounds.put(sound)));
    }
    return all.reverse();
  }
  const edit = (ids, change) => changed(run("readwrite", async sounds => { for (const id of ids) await done(sounds.put(change(await done(sounds.get(id))))); }));

  /**
   * Takes sounds in. Audio that is there already is not kept twice, it only gets the new place it came from. One that cannot be read is
   * left out and named.
   * @param {Incoming[]} incoming
   * @param {{ set?: { name: string, mark: number, slots: boolean }|null, step?: (item: Incoming, done: number, total: number) => void, signal?: AbortSignal }} [options]
   * @returns {Promise<{ added: number, known: number, broken: { name: string, slot?: number, problem: string }[], set: number|null }>} set: the id of the file or folder
   */
  async function take(incoming, { set = null, step = () => {}, signal } = {}) {
    // Asked once there is something to lose: the browser then does not clear the sounds when the disk fills up.
    void navigator.storage?.persist?.().catch(() => {});
    const byKey = new Map((await list()).map(sound => [sound.key, sound]));
    const sizes = new Set([...byKey.keys()].map(key => key.slice(key.indexOf("-"))));
    const from = set && await run("readwrite", async (_, __, sets) => (await done(sets.getAll())).find(s => s.mark === set.mark)?.id ?? done(sets.add({ ...set, created: Date.now() })));
    const result = { added: 0, known: 0, broken: [], set: from };
    const waiting = new Map();
    const created = Date.now();
    const keep = async () => {
      await run("readwrite", async (sounds, audio) => {
        for (const [sound, wav] of waiting) {
          sound.id = await done(sounds.put(sound));
          if (wav) await done(audio.put(wav, sound.id));
        }
      });
      waiting.clear();
    };
    const placed = (sound, origin) => {
      if (set) sound.origins = [...sound.origins.filter(o => o.set !== from || o.slot !== origin.slot), { set: from, ...origin }];
    };
    try {
      for (const [i, item] of incoming.entries()) {
        signal?.throwIfAborted();
        step(item, i, incoming.length);
        if (item.problem) { result.broken.push({ name: item.name, slot: item.slot, problem: item.problem }); continue; }
        const origin = { slot: item.slot ?? null, name: item.name };
        const shape = { size: item.size, channels: item.channels, rate: item.rate };
        if (item.crc && item.bits === 16 && sizes.has(audioKey({ crc: 0, ...shape }).slice(8))) {
          const there = byKey.get(audioKey({ crc: await item.crc(), ...shape }));
          if (there) { placed(there, { ...origin, record: await item.record() }); waiting.set(there, waiting.get(there)); result.known++; continue; }
        }
        const wav = await item.load();
        let got;
        try { got = describe(wav); } catch (e) {
          if (!(e instanceof SampleFileError)) throw e;
          result.broken.push({ name: item.name, slot: item.slot, problem: e.message });
          continue;
        }
        const there = byKey.get(got.about.key);
        if (there) result.known++; else result.added++;
        const sound = there ?? { name: item.name, created, origins: [], ...got.about, ...item.about, ...(item.values ? { ...item.values, changed: item.values } : {}) };
        placed(sound, { ...origin, record: got.record });
        waiting.set(sound, there ? waiting.get(there) : wav);
        byKey.set(sound.key, sound);
        if (waiting.size >= BATCH) await keep();
        // The page stays alive between two sounds.
        await new Promise(next => setTimeout(next));
      }
    } finally { if (waiting.size) await keep(); tell(); }
    return result;
  }

  return {
    /** Runs `tell` whenever something changed. */
    listen(listener) { listeners.add(listener); },
    /** @returns {Promise<Sound[]>} the newest first */
    list,
    /** @returns {Promise<SoundSet[]>} */
    sets: () => run("readonly", (_, __, sets) => done(sets.getAll())),
    /** @returns {Promise<Uint8Array>} the sound as a WAV file */
    read: id => run("readonly", (_, audio) => done(audio.get(id))),
    take,
    /** Edited audio over an old sound: it keeps its name, its values and the slots it had. */
    replace(id, wav, { bpm }) {
      const { about: { category, tune, level, oneShot, ...about } } = describe(wav);
      return changed(run("readwrite", async (sounds, audio) => {
        const old = await done(sounds.get(id));
        const changes = { name: old.name, ...(old.category === null ? {} : { category: old.category }), tune: old.tune, level: old.level, oneShot: old.oneShot };
        await done(sounds.put({ ...old, ...about, ...(bpm ? { bpm } : {}), origins: old.origins.map(o => ({ ...o, record: null })), changed: { ...changes, ...old.changed } }));
        await done(audio.put(wav, id));
      }));
    },
    /** @param {{ name?: string, category?: number }} values */
    change: (ids, values) => edit(ids, sound => ({ ...sound, ...values, changed: { ...sound.changed, ...values } })),
    remove: ids => changed(run("readwrite", async (sounds, audio) => { for (const id of ids) { await done(sounds.delete(id)); await done(audio.delete(id)); } })),
  };
}
