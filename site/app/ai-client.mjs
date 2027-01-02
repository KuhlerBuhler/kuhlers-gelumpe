/**
 * The desktop app's side of the Stem Extractor and Sample Generator (src-tauri/src/ai.rs): the computer, the models, the load
 * and the job that run. Both pages share one client, for the app does one load and one job at a time.
 */
import { t } from "./i18n.mjs";

const POLL_MS = 400;
const ERRORS = {
  space: "ai.error.space", network: "ai.error.network", checksum: "ai.error.checksum", unpack: "ai.error.write", write: "ai.error.write",
  busy: "ai.error.busy", unsupported: "ai.fit.system", missing: "ai.error.missing", long: "loop.tooLong", memory: "ai.error.memory",
};

/** A code of the app in the page's language. */
export const aiError = code => t(ERRORS[code] ?? "ai.error.failed");

/**
 * @param {(command: string, args?: object, options?: object) => Promise<any>} [invoke]
 * @returns the last status (null before the first) and what the pages do with it
 */
export function aiClient(invoke = (...args) => globalThis.__TAURI__.core.invoke(...args)) {
  let status = null;
  let timer = 0;
  let asked = 0;
  const listeners = new Set();
  const loading = () => !!status?.install && !status.install.error;
  const working = () => !!status?.job && !status.job.error && !status.job.result;

  async function refresh() {
    clearTimeout(timer);
    const mine = ++asked;
    const next = await invoke("ai_status").catch(() => null);
    if (mine !== asked) return;
    if (next) status = next;
    for (const listener of listeners) listener(status);
    if (loading() || working()) timer = setTimeout(refresh, POLL_MS);
  }

  return {
    get status() { return status; },
    working,
    refresh,
    /** Calls `listener` with every new status. */
    listen(listener) { listeners.add(listener); },
    /** A command that changes something; throws the app's error code. */
    async run(command, args, options) {
      try { return await invoke(command, args, options); } finally { await refresh(); }
    },
    /** A command that only reads, or one step of many. */
    read: (command, args, options) => invoke(command, args, options),
  };
}

/**
 * The results of one tool on its page. `show` draws the list; `done(id)` runs once for a result that just came out.
 * Returns the list and what reloads it.
 */
export function aiResults(client, tool, { show, done, failed }) {
  let list = [];
  const seen = new Set();
  /** Deleted here; a list the app read before that may still name them. */
  const removed = new Set();
  async function load() {
    const all = await client.read("ai_results", { tool }).catch(() => []);
    list = all.filter(result => !removed.has(result.id));
    show(list);
  }
  client.listen(status => {
    const job = status?.job;
    if (job?.tool !== tool || (!job.result && !job.error)) return;
    const key = `${job.started}`;
    if (seen.has(key)) return;
    seen.add(key);
    void (async () => {
      await client.run("ai_stop").catch(() => {});
      if (job.error) { failed(job); return; }
      await load();
      done(job.result);
    })();
  });
  return {
    load,
    get list() { return list; },
    /** Takes the result off the page at once; it comes back when the app could not delete it. */
    async remove(id) {
      removed.add(id);
      list = list.filter(result => result.id !== id);
      show(list);
      try { await client.read("ai_result_remove", { tool, id }); }
      catch (code) {
        removed.delete(id);
        await load();
        throw code;
      }
    },
  };
}
