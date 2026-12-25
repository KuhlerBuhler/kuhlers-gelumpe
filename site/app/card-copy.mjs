/**
 * The person's own card in the emulator. The emulator gets a copy of the card's folder KORG, which its service keeps beside its own card
 * (tools/emu/cardstore.py), and never writes to the card itself. Once the copy is out again, what changed in it goes back to the card,
 * after a question and only while the card is there.
 */
import { MAX_FILE, CardPath } from "../../src/card-files.mjs";
import { SendError } from "../../src/sender.mjs";
import { askWhich } from "./choose.mjs";
import { el } from "./fields.mjs";
import { t } from "./i18n.mjs";
import { showJob, size } from "./job.mjs";
import { MountedCard } from "./mounted-card.mjs";
import { findCards } from "./target.mjs";
import { toast } from "./toast.mjs";

const KORG = CardPath.of("KORG");
const SHOWN = 5;                     // how many names of a kind the question lists
const depth = path => path.split("/").length;
const lower = path => path.toLowerCase();
/** A path as the card or the service gave it; its names are there already, so they are not checked again. */
const pathOf = text => text.split("/").reduce((path, name) => path.entry({ name, raw: [] }), new CardPath());
const send = (api, step, body) => api("POST", `/sd/copy/${step}`, body);
const at = (step, path) => `${step}?${new URLSearchParams({ path })}`;

/** What lies in the card's folder KORG, path -> { folder, size, modified }. Hidden files are the computer's, not the Electribe's. */
export async function survey(card, signal) {
  const found = new Map();
  const walk = async folder => {
    signal?.throwIfAborted();
    for (const row of await card.list(folder)) {
      if (row.name.startsWith(".")) continue;
      const path = folder.entry(row);
      found.set(path.text, { folder: row.folder, size: row.size, modified: row.when?.getTime() ?? 0 });
      if (row.folder) await walk(path);
    }
  };
  await walk(KORG);
  return found;
}

const stamps = found => Object.fromEntries([...found].map(([path, { folder, size: bytes, modified }]) => [path, folder ? null : [bytes, modified]]));
/**
 * Whether two lists of stamps name the same files with the same sizes and dates. A card keeps dates in steps of 2 s, and Android
 * gives the exact one of a file until it reads the card anew.
 */
export const sameCard = (a, b) => {
  const paths = Object.keys(a);
  const same = (x, y) => (x && y ? x[0] === y[0] && Math.abs(x[1] - y[1]) <= 2000 : x === y);
  return paths.length === Object.keys(b).length && paths.every(path => path in b && same(a[path], b[path]));
};

/** Throws when KORG does not fit into the emulator; `state` is what GET /sd says. The service counts the same way (folder_size). */
function mustFit(found, volume, state) {
  let bytes = 0;
  let room = 4 * state.cluster;
  for (const [path, entry] of found) {
    if (entry.size > MAX_FILE) throw new Error(t("sd.copy.fileTooBig", { name: path, volume, size: size(entry.size), max: size(MAX_FILE) }));
    bytes += entry.size;
    room += entry.folder ? 2 * state.cluster : (Math.ceil(entry.size / state.cluster) + 1) * state.cluster;
  }
  if (room > state.size) throw new Error(t("sd.copy.tooBig", { volume, size: size(bytes), max: size(state.size) }));
  return bytes;
}

/** Copies KORG of `card` into the emulator, where it takes the place of the emulator's own card. */
async function bring(api, card, state, step, signal) {
  const found = await survey(card, signal);
  const total = mustFit(found, card.volume, state);
  let done = 0;
  await send(api, "begin");
  try {
    for (const [path, entry] of found) {
      signal.throwIfAborted();
      if (entry.folder) { await send(api, at("folder", path)); continue; }
      const bytes = new Uint8Array(await card.call("card_file_read", { root: card.root, path }));
      if (bytes.length !== entry.size) throw new Error(t("sd.copy.unread", { name: path }));
      await send(api, at("file", path), bytes);
      step(done += entry.size, total);
    }
    signal.throwIfAborted();
    await send(api, "use", JSON.stringify({ root: card.root, volume: card.volume, files: stamps(found) }));
  } catch (e) {
    await send(api, "drop").catch(() => {});        // half a copy is of no use; the next one starts anew
    throw e;
  }
}

/** Writes the changes onto the card: folders, files, and last what goes. `there` is what the card holds now. */
async function writeBack(api, card, { added, changed, deleted }, there, step, signal) {
  const taken = new Set([...there.keys()].map(lower));
  const gone = deleted.filter(e => taken.has(lower(e.path))).sort((a, b) => a.folder - b.folder || depth(b.path) - depth(a.path));
  const folders = added.filter(e => e.folder && !taken.has(lower(e.path))).sort((a, b) => depth(a.path) - depth(b.path));
  const files = [...added, ...changed].filter(e => !e.folder);
  const total = folders.length + files.length + gone.length;
  let done = 0;
  const next = path => { signal.throwIfAborted(); step(done++, total, path); };
  for (const { path } of folders) { next(path); await card.call("card_folder_make", { root: card.root, path }); }
  for (const { path } of files) {
    next(path);
    await card.write(pathOf(path), await api("GET", `/sd/file?${new URLSearchParams({ path })}`), { replace: taken.has(lower(path)) });
  }
  for (const { path, folder } of gone) {
    next(path);
    // A folder with a hidden file of the computer in it stays.
    try { await card.delete(pathOf(path), folder); } catch (e) { if (!(folder && e instanceof SendError)) throw e; }
  }
}

/** Runs `work(step, signal)` with its progress in a dialog; resolves to false when the person stopped it. */
async function inDialog(title, work) {
  const stop = new AbortController();
  const job = el("div", { className: "ui-job", id: "cee-sd-copy-job" });
  const dialog = el("dialog", { className: "ui-dialog ui-dialog-narrow", id: "cee-sd-copying" }, el("div", { className: "ui-dialog-box" }, el("div", { className: "ui-dialog-body" }, job)));
  dialog.setAttribute("aria-label", title);
  dialog.setAttribute("data-ui-static", "");
  dialog.addEventListener("cancel", e => { e.preventDefault(); stop.abort(); });
  dialog.addEventListener("close", () => dialog.remove(), { once: true });
  const step = showJob(job, title, { id: "cee-sd-copy-cancel", cancel: () => stop.abort() });
  document.body.append(dialog);
  if (window.ui?.openDialog) window.ui.openDialog(dialog); else dialog.showModal();
  try { await work(step, stop.signal); return true; }
  catch (e) { if (stop.signal.aborted) return false; throw e; }
  finally { dialog.close(); }
}

/**
 * Before a card goes in: with a card of the person's in the computer or the phone they choose between it and the emulator's own.
 * Resolves to false when nothing is to go in. The ESX-1's service takes no copy and names no `size`.
 */
export async function chooseCard(api, state) {
  if (state.copy || !state.size) return true;
  const cards = await findCards().catch(() => []);
  if (!cards.length) return true;
  const which = await askWhich("cee-sd-choose", t("sd.choose.title"), t("sd.choose.text"), [
    ["own", "chip", t("sd.choose.own")],
    ...cards.map((card, i) => [String(i), "sdCard", card.volume]),
  ]);
  if (which === null) return false;
  if (which === "own") return true;
  const card = new MountedCard(cards[Number(which)]);
  return inDialog(t("sd.copy.reading", { volume: card.volume }), (step, signal) => bring(api, card, state, step, signal));
}

const names = entries => {
  const shown = entries.filter(e => !(e.folder && entries.some(o => o.path.startsWith(`${e.path}/`)))).map(e => e.path);
  const list = shown.slice(0, SHOWN).join(", ");
  return shown.length > SHOWN ? t("sd.copy.more", { names: list, count: shown.length - SHOWN }) : list;
};

/** With the copy out of the emulator: puts what changed onto the card after a question, and gives the emulator its own card back. */
export async function settleCopy(api) {
  for (;;) {
    const changes = await api("GET", "/sd/copy");
    if (!changes.added) return;
    const { volume, files, added, changed, state } = changes;
    // The card does not tell upper from lower case: a name that only changed its letters is written over, not deleted.
    const now = new Set(added.map(e => lower(e.path)));
    const deleted = changes.deleted.filter(e => !now.has(lower(e.path)));
    // The file manager can change the copy while the question stands: then it stays, and the question comes again.
    const asBefore = async () => (await api("GET", "/sd/copy")).state === state;
    const drop = () => send(api, `drop?${new URLSearchParams({ state })}`);
    if (!added.length && !changed.length && !deleted.length) { await drop(); return; }
    const found = (await findCards().catch(() => [])).find(c => c.root === changes.root);
    const card = found && new MountedCard(found);
    const there = card && await survey(card).catch(() => null);
    const which = await askWhich("cee-sd-save", t("sd.copy.title", { volume }), [
      !there && t("sd.copy.gone", { volume }),
      there && !sameCard(stamps(there), files) && t("sd.copy.altered", { volume }),
      changed.length && t("sd.copy.changed", { names: names(changed) }),
      added.length && t("sd.copy.added", { names: names(added) }),
      deleted.length && t("sd.copy.deleted", { names: names(deleted) }),
    ], [
      there ? ["save", "sdCard", t("sd.copy.save", { volume })] : ["again", "refresh", t("sd.copy.again")],
      ["drop", "trash", t("sd.copy.discard"), true],
    ]);
    if (which === "drop") { if (!await asBefore()) continue; await drop(); return; }
    if (which === null) { toast(t("sd.copy.later", { volume }), "info"); return; }
    if (which === "again") continue;
    // The question can stand for a while: only a card that is still as it was asked about is written to.
    const current = await survey(card).catch(() => null);
    if (!current || !sameCard(stamps(current), stamps(there)) || !await asBefore()) continue;
    try {
      if (!await inDialog(t("sd.copy.writing", { volume }), (step, signal) => writeBack(api, card, { added, changed, deleted }, current, step, signal))) continue;
    } catch (e) { toast(e?.message ?? String(e), "error"); continue; }
    if (!await asBefore()) continue;
    await drop();
    toast(t("sd.copy.saved", { volume }), "ok");
    return;
  }
}
