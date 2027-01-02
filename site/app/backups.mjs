/**
 * Backups: one press saves all patterns and the samples (src/backup.mjs). What it is taken from shows by itself: the connected Electribe,
 * else a card the app finds (src-tauri/src/blech_card.rs, on a phone card_android.rs), else the files the user picks.
 */
import { el } from "./fields.mjs";
import { icon } from "./icons.mjs";
import { toastFor } from "./toast.mjs";
import { saveFile } from "./save-file.mjs";
import { sendButton } from "./nearby.mjs";
import { showJob, size } from "./job.mjs";
import { findCards } from "./target.mjs";
import { addPhoneCard, onPhone } from "./phone-card.mjs";
import { t } from "./i18n.mjs";
import { beginOperation } from "./analytics-transfer.mjs";
import { render, text, TextError } from "../../src/text.mjs";
import { backupFile, backupZip, cardExports, readPatterns, readSamples } from "../../src/backup.mjs";

const toast = toastFor("app");
const LOOK_MS = 2000;                // how often the page looks for a card in the computer

/** `session()`: the session of an Electribe on the cable, or null. */
export function backupsPage(root, { session }) {
  let shown = false;
  let busy = false;
  let cards = [];
  let looking = null;
  let result = null;                 // the last backup: { name, bytes, saved, files, notes }

  const start = el("div", { className: "actions", id: "cee-backups-start" });
  const source = el("p", { className: "muted", id: "cee-backups-source", role: "status" });
  const pick = el("input", { type: "file", className: "ui-dropzone-input", id: "cee-backups-file", multiple: true, accept: ".all,.ALL,.e2sallpat,.E2SALLPAT,.e2allpat,.E2ALLPAT" });
  // Android's file picker knows no ending of an Electribe and would show every one of its files greyed out.
  if (globalThis.__GELUMPE_MOBILE) pick.removeAttribute("accept");
  const zone = el("label", { className: "ui-dropzone", id: "cee-backups-zone" }, [
    pick,
    el("span", { className: "ui-dropzone-title" }, [el("span", { className: "ui-dropzone-drag", textContent: t("backups.drop.drag") }), t("common.pick")]),
    el("span", { className: "ui-dropzone-hint", textContent: t("backups.drop.hint") }),
    el("span", { className: "ui-dropzone-files" }),
  ]);
  const job = el("div", { className: "ui-job", id: "cee-backups-job", hidden: true });
  const stopNote = el("p", { className: "cee-note", id: "cee-backups-stop", role: "status", hidden: true });
  const done = el("section", { className: "ui-card ui-card--static", id: "cee-backups-done", hidden: true });
  root.replaceChildren(el("p", { textContent: t("backups.intro") }), source, start, zone, stopNote, job, done);

  /** Runs `work(step, signal)` with the page held; `step(name)` begins a new step and gives its progress. Its files become the backup. */
  async function run(work) {
    if (busy) return;
    busy = true;
    const finish = beginOperation("backup", "create");
    result = null;
    const stop = new AbortController();
    const cancel = () => stop.abort();
    draw();
    try {
      const { files, notes } = await work(name => showJob(job, name, { id: "cee-backups-cancel", cancel }), stop.signal);
      result = { ...backupZip(files), files: files.map(({ kind, count, bytes }) => ({ kind, count, size: bytes.length })), notes, saved: false };
      finish("success");
      await save();
    } catch (e) {
      if (!result) finish(stop.signal.aborted ? "cancelled" : "error");
      if (!stop.signal.aborted) toast(e instanceof TextError && e.text.key?.startsWith("backups.") ? e.message : t("backups.failed", { error: e.message ?? String(e) }), "error");
    } finally {
      busy = false;
      job.hidden = stopNote.hidden = true;
      job.replaceChildren();
      draw();
    }
  }

  /** On Android the system asks for a place, which can be called off: the backup stays here then, for another try. */
  async function save() {
    const { name, bytes } = result;
    const outcome = await saveFile(bytes, name, { type: "application/zip", analytics: { feature: "backup" } });
    result.saved = outcome?.saved ?? true;
    draw();
  }

  const fromDevice = () => run(async (step, signal) => {
    const s = session();
    if (!s) throw new TextError("backups.gone");
    const release = s.reserve({ wait: true });
    try {
      const show = step(t("backups.job.patterns"));
      const patterns = await readPatterns(s, {
        signal,
        onProgress: (done, total) => show(done, total, t("card.step", { done, total })),
        onWait: waiting => { stopNote.textContent = waiting ? t("backups.stop") : ""; stopNote.hidden = !waiting; },
      });
      const samples = await readSamples(s, { signal, onProgress: step(t("backups.job.samples")) });
      return { files: [patterns, samples.file].filter(Boolean), notes: samples.why ? [samples.why] : samples.exported ? [text("backups.samples.exported")] : [] };
    } finally { release(); }
  });

  /** What is missing among files that came from a card. */
  const lacking = files => ["patterns", "samples"].filter(kind => !files.some(f => f.kind === kind)).map(kind => text(kind === "patterns" ? "backups.noPatterns" : "backups.noSamples"));

  const fromCard = card => run(async (step, signal) => {
    const show = step(t("backups.job.card"));
    const { invoke } = globalThis.__TAURI__.core;
    const paths = cardExports(await invoke("blech_card_exports", { root: card.root }));
    if (!paths.length) throw new TextError("backups.cardEmpty", { name: card.volume });
    const files = [];
    for (const [i, path] of paths.entries()) {
      signal.throwIfAborted();
      const name = path.split("/").at(-1);
      show(i, paths.length, name);
      files.push(backupFile(name, new Uint8Array(await invoke("blech_card_read", { root: card.root, path }))));
    }
    signal.throwIfAborted();
    return { files, notes: lacking(files) };
  });

  const fromFiles = list => run(async step => {
    const show = step(t("backups.job.card"));
    const files = [];
    for (const [i, file] of list.entries()) {
      show(i, list.length, file.name);
      files.push(backupFile(file.name, new Uint8Array(await file.arrayBuffer())));
    }
    return { files, notes: lacking(files) };
  });

  async function addCard() {
    try { if (await addPhoneCard()) await look(); } catch (e) { toast(e?.message ?? String(e), "error"); }
  }

  const button = (id, label, onclick) => el("button", { type: "button", className: "btn cee-primary", id, disabled: busy, onclick }, [icon("archive"), el("span", { textContent: label })]);

  function draw() {
    const device = session();
    if (device) start.replaceChildren(button("cee-backups-go", t("backups.start"), fromDevice));
    else start.replaceChildren(...cards.map((card, i) => button(i ? `cee-backups-go-${i + 1}` : "cee-backups-go", cards.length > 1 ? t("backups.startCard", { name: card.volume }) : t("backups.start"), () => fromCard(card))));
    const none = !device && !cards.length;
    if (none && onPhone()) start.replaceChildren(el("button", { type: "button", className: "btn", id: "cee-backups-card", textContent: t("card.phone.pick"), disabled: busy, onclick: addCard }));
    start.hidden = none && !onPhone();
    const line = device ? t("backups.source.device") : cards.length ? t(onPhone() ? "backups.source.phoneCard" : "backups.source.card", { name: cards.map(c => c.volume).join(", ") }) : t("backups.source.none");
    if (source.textContent !== line) source.textContent = line;
    zone.hidden = !none;
    pick.disabled = busy;
    done.hidden = !result || busy;
    if (done.hidden) return;
    const lines = result.files.map(f => (f.kind === "patterns" ? t("backups.patterns", { count: f.count }) : t("backups.samples", { count: f.count, size: size(f.size) })));
    done.replaceChildren(
      el("h2", { className: "cee-subtitle", textContent: t(result.saved ? "backups.done" : "backups.unsaved") }),
      el("p", { className: "ui-break", id: "cee-backups-where", textContent: result.saved && !globalThis.__GELUMPE_MOBILE ? t("backups.where", { name: result.name }) : result.name }),
      ...lines.map(textContent => el("p", { className: "cee-backups-line", textContent })),
      ...result.notes.map(note => el("p", { className: "cee-note", textContent: render(note) })),
      el("div", { className: "actions" }, [
        ...(result.saved ? [] : [el("button", { type: "button", className: "btn", id: "cee-backups-save", textContent: t("common.save"), onclick: save })]),
        sendButton("cee-backups-send", () => ({ bytes: result.bytes, name: result.name })),
      ]),
    );
  }

  async function look() {
    if (busy || session()) return;
    let found = [];
    try { found = await findCards(); } catch { /* looked for again */ }
    if (JSON.stringify(found) === JSON.stringify(cards)) return;
    cards = found;
    if (!busy) draw();
  }

  pick.addEventListener("change", () => {
    const list = [...(pick.files ?? [])];
    pick.value = "";
    zone.querySelector(".ui-dropzone-files").textContent = "";
    zone.removeAttribute("data-filled");
    if (list.length) fromFiles(list);
  });
  draw();

  return {
    /** The page is open or not: a card is looked for only while it is. */
    select(open) {
      if (open === shown) return;
      shown = open;
      clearInterval(looking);
      if (open) { draw(); look(); looking = setInterval(look, LOOK_MS); }
    },
    sessionChanged() { if (!busy) draw(); },
  };
}
