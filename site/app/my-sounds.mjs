/** The catalog: the person's own sounds, kept in this browser or app on this computer (IndexedDB). Nothing is sent anywhere. */
const DB = "cee.sounds";
const STORE = "sounds";

/** @typedef {{ id: number, name: string, created: number, seconds: number, channels: number, bpm: number|null, bytes: number }} Sound */

const done = request => new Promise((resolve, reject) => { request.onsuccess = () => resolve(request.result); request.onerror = () => reject(request.error); });

async function database() {
  const request = indexedDB.open(DB, 1);
  // The audio lies beside the list, so the list opens without it.
  request.onupgradeneeded = () => { request.result.createObjectStore(STORE, { keyPath: "id", autoIncrement: true }); request.result.createObjectStore("audio"); };
  return done(request);
}

export function mySounds() {
  const listeners = new Set();
  async function run(mode, work) {
    const db = await database();
    try {
      const tx = db.transaction([STORE, "audio"], mode);
      const finished = new Promise((resolve, reject) => { tx.oncomplete = resolve; tx.onabort = tx.onerror = () => reject(tx.error); });
      const result = await work(tx.objectStore(STORE), tx.objectStore("audio"));
      await finished;
      return result;
    } finally { db.close(); }
  }
  const changed = async work => { const result = await work; for (const tell of listeners) tell(); return result; };

  return {
    /** Runs `tell` whenever a sound comes, goes or gets another name. */
    listen(tell) { listeners.add(tell); },
    /** @returns {Promise<Sound[]>} the newest first */
    list: async () => (await run("readonly", sounds => done(sounds.getAll()))).reverse(),
    /** @returns {Promise<Uint8Array>} the sound as a WAV file */
    read: id => run("readonly", (_, audio) => done(audio.get(id))),
    /** @param {Omit<Sound, "id"|"created"|"bytes">} about */
    async add(wav, about) {
      // Asked once there is something to lose: the browser then does not clear the sounds when the disk fills up.
      void navigator.storage?.persist?.().catch(() => {});
      return changed(run("readwrite", async (sounds, audio) => {
        const id = await done(sounds.add({ ...about, created: Date.now(), bytes: wav.length }));
        await done(audio.put(wav, id));
        return id;
      }));
    },
    rename: (id, name) => changed(run("readwrite", async sounds => { await done(sounds.put({ ...await done(sounds.get(id)), name })); })),
    remove: id => changed(run("readwrite", async (sounds, audio) => { await done(sounds.delete(id)); await done(audio.delete(id)); })),
  };
}
