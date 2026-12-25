/** The catalogs: sample files with a name, kept in this browser or app on this computer (IndexedDB). Nothing is sent anywhere. */
import { giveSlots, joinSampleFile, splitSampleFile, tempoAndKey } from "../../src/sample-catalog.mjs";
import { SampleFileError, applyPlan, cleanSampleName, editEntry, emptySampleFile, entryFromWav, parseSampleFile, planChange, recordFields } from "../../src/sample-file.mjs";
import { pcmOf } from "./sample-audio.mjs";

const DB = "cee.catalogs";
/** Where sounds lay one by one before there were catalogs. */
const OLD_DB = "cee.sounds";
/** The catalogs with their samples, what is left of each file without its audio, their pattern files; the audio and what is known of it, by its name. */
const STORES = ["catalogs", "frames", "patterns", "audio", "facts"];
const PEAKS = 120;

/**
 * What is known of audio, the same in every catalog.
 * @typedef {{ id: string, key: string, seconds: number, channels: number, rate: number, bpm: number|null, tone: { key: string, mode: string }|null, peaks: Float32Array }} AudioFacts
 * `patterns.used` are the slots its patterns play, each with the numbers of the patterns.
 * @typedef {{ id: number, name: string, created: number, changed: number, bytes: number, samples: import("../../src/sample-catalog.mjs").CatalogSample[],
 *   pieces: import("../../src/sample-catalog.mjs").Piece[], patterns: { name: string, blue: boolean, used: Map<number, number[]> }|null }} Catalog
 */

const done = request => new Promise((resolve, reject) => { request.onsuccess = () => resolve(request.result); request.onerror = () => reject(request.error); });

function database() {
  const request = indexedDB.open(DB, 1);
  request.onupgradeneeded = () => { for (const name of STORES) request.result.createObjectStore(name, name === "catalogs" ? { keyPath: "id", autoIncrement: true } : name === "facts" ? { keyPath: "id" } : undefined); };
  return done(request);
}

/** The sounds of the old store as [name, WAV], and none once they were taken over. */
async function looseSounds() {
  const request = indexedDB.open(OLD_DB);
  let fresh = false;
  request.onupgradeneeded = () => { fresh = true; request.transaction.abort(); };
  let db;
  try { db = await done(request); } catch (e) { if (fresh) return []; throw e; }
  try {
    if (!db.objectStoreNames.contains("audio")) return [];
    const tx = db.transaction(["sounds", "audio"]);
    const sounds = await done(tx.objectStore("sounds").getAll());
    const wavs = await Promise.all(sounds.map(({ id }) => done(tx.objectStore("audio").get(id))));
    return sounds.map(({ name }, i) => ({ name, wav: wavs[i] })).filter(s => s.wav);
  } finally { db.close(); }
}

const nextTask = () => new Promise(next => setTimeout(next));
/** `entry` as a sample on `slot`: a WAV with the name it has here, or with its own one. */
export const entryOn = ({ wav, name, values }, slot) => {
  const entry = entryFromWav(wav, slot, cleanSampleName(name) || `Sample${slot + 1}`);
  return values ? editEntry(entry, values) : entry;
};

/** @param {{ loose: () => string }} options loose: the name of the catalog that takes the sounds of the old store */
export function catalogStore({ loose }) {
  const listeners = new Set();
  /** One change after the other: a change ends by dropping audio no catalog holds, which another one may just have put there. */
  let last = Promise.resolve();
  const inTurn = work => { const turn = last.then(work); last = turn.catch(() => {}); return turn; };
  /** A sound is put into the file that is read for it, so the next one waits. */
  let lastPut = Promise.resolve();
  const oneByOne = work => { const turn = lastPut.then(work); lastPut = turn.catch(() => {}); return turn; };
  async function run(mode, work) {
    const db = await database();
    try {
      const tx = db.transaction(STORES, mode);
      const finished = new Promise((resolve, reject) => { tx.oncomplete = resolve; tx.onabort = tx.onerror = () => reject(tx.error); });
      const result = await work(Object.fromEntries(STORES.map(name => [name, tx.objectStore(name)])));
      await finished;
      return result;
    } finally { db.close(); }
  }
  const change = work => inTurn(async () => {
    const result = await run("readwrite", work);
    for (const listener of listeners) listener();
    return result;
  });
  const dropUnused = async ({ catalogs, audio, facts }) => {
    const used = new Set((await done(catalogs.getAll())).flatMap(c => c.pieces.map(p => p.audio)));
    for (const id of await done(audio.getAllKeys())) if (!used.has(id)) { audio.delete(id); facts.delete(id); }
  };

  /** Keeps the audio that is not there yet, sound by sound, so the page stays alive and the memory small. */
  async function keepAudio(audio, { step, signal, bpm }) {
    const there = new Set(await run("readonly", stores => done(stores.audio.getAllKeys())));
    const fresh = [...audio].filter(([id]) => !there.has(id));
    for (const [i, [id, { sample, raw, key, entry }]] of fresh.entries()) {
      signal?.throwIfAborted();
      step(sample.name, i, fresh.length);
      const { channels, frames, rate } = pcmOf(entry());
      const peaks = window.ui.peaksFromBuffer({ numberOfChannels: channels.length, length: frames, getChannelData: c => channels[c] }, PEAKS);
      const facts = { id, key, seconds: frames / rate, channels: channels.length, rate, ...tempoAndKey(channels, rate), ...(bpm.has(sample.slot) ? { bpm: bpm.get(sample.slot) } : {}), peaks };
      await run("readwrite", stores => { stores.audio.put(raw.slice(), id); stores.facts.put(facts); });
      await nextTask();
    }
  }

  /**
   * Keeps a sample file as a catalog, a new one or in place of the one with `id`.
   * @param {{ id?: number, name?: string, patterns?: { name: string, blue: boolean, used: Map<number, number[]>, bytes: Uint8Array }|null }} what a name or patterns that are not given stay
   * @param {Uint8Array} bytes
   * @param {{ step?: (name: string, done: number, total: number) => void, signal?: AbortSignal, bpm?: Map<number, number> }} [options] bpm: tempos that are known already, by slot
   * @returns {Promise<number>} its id
   */
  function store({ id, name, patterns }, bytes, { step = () => {}, signal, bpm = new Map() } = {}) {
    // Asked once there is something to lose: the browser then does not clear the catalogs when the disk fills up.
    void navigator.storage?.persist?.().catch(() => {});
    const { frame, pieces, samples, audio } = splitSampleFile(bytes);
    for (const one of audio.values()) one.entry = () => bytes.subarray(one.sample.offset, one.sample.offset + one.sample.length);
    return inTurn(async () => {
      await keepAudio(audio, { step, signal, bpm });
      const kept = await run("readwrite", async stores => {
        const old = id === undefined ? { created: Date.now(), patterns: null } : await done(stores.catalogs.get(id));
        const { bytes: file, ...about } = patterns ?? {};
        const now = { ...old, name: name ?? old.name, changed: Date.now(), bytes: bytes.length, samples, pieces, ...(patterns ? { patterns: about } : {}) };
        const at = await done(stores.catalogs.put(now));
        stores.frames.put(frame, at);
        if (file) stores.patterns.put(file, at);
        await dropUnused(stores);
        return at;
      });
      for (const listener of listeners) listener();
      return kept;
    });
  }

  let taken = null;
  /** The sounds of the old store become a catalog, once. */
  const takeLoose = () => (taken ??= (async () => {
    const sounds = await looseSounds();
    if (sounds.length) {
      const { placed } = giveSlots(sounds, new Set());
      const add = placed.flatMap(({ sound, slot }) => { try { return [{ slot, bytes: entryOn(sound, slot) }]; } catch (e) { if (e instanceof SampleFileError) return []; throw e; } });
      const empty = emptySampleFile();
      await store({ name: loose() }, applyPlan(empty, planChange(empty, parseSampleFile(empty), { add })));
    }
    indexedDB.deleteDatabase(OLD_DB);
  })());

  /** The bytes of a catalog as a sample file, or a part of them. */
  async function read(id, part) {
    const { catalog, frame, audio } = await run("readonly", async stores => {
      const catalog = await done(stores.catalogs.get(id));
      const wanted = catalog.pieces.filter(p => !part || (p.at < part.offset + part.length && p.at + p.size > part.offset));
      const names = [...new Set(wanted.map(p => p.audio))];
      const [frame, ...audio] = await Promise.all([done(stores.frames.get(id)), ...names.map(name => done(stores.audio.get(name)))]);
      return { catalog, frame, audio: new Map(names.map((name, i) => [name, audio[i]])) };
    });
    return joinSampleFile(frame, catalog.pieces, name => audio.get(name), part);
  }

  return {
    /** Runs `tell` whenever a catalog changed. */
    listen(listener) { listeners.add(listener); },
    /** @returns {Promise<Catalog[]>} the one changed last first */
    async list() {
      await takeLoose();
      return (await run("readonly", stores => done(stores.catalogs.getAll()))).sort((a, b) => b.changed - a.changed);
    },
    /** @returns {Promise<Map<string, AudioFacts>>} what is known of the audio of all catalogs, by its name */
    facts: async () => new Map((await run("readonly", stores => done(stores.facts.getAll()))).map(f => [f.id, f])),
    /** The 16-bit audio that is here already: `has(key)` tells whether some of this length and format is, `get(key)` gives it or null (audioKey). */
    async knownAudio() {
      const shapes = new Set((await run("readonly", stores => done(stores.audio.getAllKeys()))).map(key => key.slice(8)));
      return { has: key => shapes.has(key.slice(8)), get: async key => (await run("readonly", stores => done(stores.audio.get(key)))) ?? null };
    },
    read,
    /** One sample as a WAV with its values. */
    entry: (id, { offset, length }) => read(id, { offset, length }),
    /** @returns {Promise<Uint8Array>} the pattern file of a catalog */
    patternsOf: id => run("readonly", stores => done(stores.patterns.get(id))),
    store,
    rename: (id, name) => change(async ({ catalogs }) => done(catalogs.put({ ...await done(catalogs.get(id)), name }))),
    /** @param {{ name: string, used: Map<number, number[]>, bytes: Uint8Array }|null} file null takes the pattern file away */
    setPatterns: (id, file) => change(async ({ catalogs, patterns }) => {
      const { bytes, ...about } = file ?? {};
      if (file) patterns.put(bytes, id); else patterns.delete(id);
      return done(catalogs.put({ ...await done(catalogs.get(id)), patterns: file ? about : null }));
    }),
    duplicate: (id, name) => change(async ({ catalogs, frames, patterns }) => {
      const { id: _, ...old } = await done(catalogs.get(id));
      const copy = await done(catalogs.add({ ...old, name, created: Date.now(), changed: Date.now() }));
      frames.put(await done(frames.get(id)), copy);
      if (old.patterns) patterns.put(await done(patterns.get(id)), copy);
      return copy;
    }),
    remove: id => change(async stores => {
      stores.catalogs.delete(id);
      stores.frames.delete(id);
      stores.patterns.delete(id);
      await dropUnused(stores);
    }),
    /**
     * Puts one sound into a catalog: on the next free slot, or in place of the sample on `slot`, whose name and values it takes.
     * @param {{ name: string, wav: Uint8Array, bpm?: number|null, slot?: number }} sound
     * @returns {Promise<number|null>} its slot, null when all are taken
     */
    put: (id, { name, wav, bpm = null, slot: over }) => oneByOne(async () => {
      const bytes = await read(id);
      const parsed = parseSampleFile(bytes);
      const old = over === undefined ? null : parsed.samples.find(s => s.slot === over);
      const slot = old ? over : giveSlots([{}], new Set(parsed.samples.map(s => s.slot))).placed[0]?.slot;
      if (slot === undefined) return null;
      const entry = entryOn({ wav, name: old?.name || name, values: old?.record ? recordFields(old.record.bytes) : null }, slot);
      await store({ id }, applyPlan(bytes, planChange(bytes, parsed, { remove: old ? [slot] : [], add: [{ slot, bytes: entry }], anySlot: true })), { bpm: new Map(bpm ? [[slot, bpm]] : []) });
      return slot;
    }),
  };
}
