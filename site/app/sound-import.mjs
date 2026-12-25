/** The window that takes sounds into the catalog: sample files of an Electribe 2, an ESX-1 or EMX-1, WAVs and folders from the computer, and the sample file of the Electribe, a card or the emulator. */
import { crc32 } from "../../src/protocol.mjs";
import { parseEsxFile } from "../../src/esx-file.mjs";
import { HEADER, parseSampleFile } from "../../src/sample-file.mjs";
import { soundFacts } from "../../src/sample-catalog.mjs";
import { toWav16 } from "../../src/loop-cut.mjs";
import { el } from "./fields.mjs";
import { t } from "./i18n.mjs";
import { PLACE_SYMBOL, jobDialog, wayButtons } from "./job-dialog.mjs";
import { decodeFile, RATE } from "./sample-editor-page.mjs";
import { toastFor } from "./toast.mjs";

const toast = toastFor("h:wavs");
const isAll = name => /\.all$/i.test(name);
const isEsx = name => /\.esx$/i.test(name);
const isWav = name => /\.wav$/i.test(name);
const bytesOf = async file => new Uint8Array(await file.arrayBuffer());

/** Tells a sample file again from what its list says: the offsets in the header, and the names and values of the samples. */
function markOf(header, { samples }) {
  const parts = [header.subarray(0, HEADER), ...samples.map(s => s.record?.bytes).filter(Boolean)];
  const all = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
  parts.reduce((at, p) => { all.set(p, at); return at + p.length; }, 0);
  return crc32(all);
}

/** The samples of an opened sample file as the catalog takes them. */
function incomingOf(place, state, signal, only) {
  return state.parsed.samples.filter(s => !only || only.has(s.slot)).map(s => ({
    slot: s.slot, name: s.name, problem: s.problem, size: s.dataSize, channels: s.channels, rate: s.rate, bits: s.bits,
    load: () => place.entry(state, s, signal),
    ...(place.crc ? { crc: () => place.crc(state, s), record: () => place.record(state, s, signal) } : {}),
  }));
}
const here = { entry: async ({ header }, { offset, length }) => header.slice(offset, offset + length) };

/** A WAV of another kind than an Electribe plays goes through the browser's own reader. */
async function loadWav(file) {
  const wav = await bytesOf(file);
  try { soundFacts(wav); } catch {
    const channels = await decodeFile(file).catch(() => null);
    if (channels) return toWav16(channels, RATE);
  }
  return wav;
}

/**
 * @param {{ sounds: ReturnType<import("./my-sounds.mjs").mySounds>, places: () => Promise<import("./sample-places.mjs").SamplePlace[]> }} options
 * @returns {{ open: (options?: { only?: Set<number> }) => Promise<number|null>, files: (files: File[]) => Promise<void> }}
 *   open: gives the sample file the sounds came from; with `only` it takes just these slots of one. files: takes files in without asking where from
 */
export function soundImport({ sounds, places }) {
  const newJob = () => jobDialog({ id: "cee-add", title: t("sounds.add"), toast });

  /** Says what came in; a sample that could not be read is named in the window. */
  function report(job, { added, known, broken }) {
    const text = [added || !known ? t("sounds.added", { count: added }) : null, known ? t("sounds.known", { count: known }) : null].filter(Boolean).join(" ");
    if (!broken.length) { job.dialog.close(); toast(text, "ok"); return; }
    job.page([
      el("p", { className: "ui-dialog-text", textContent: text }),
      el("p", { className: "ui-dialog-text", textContent: t("sounds.broken", { count: broken.length }) }),
      el("ul", { className: "cee-cat-broken", id: "cee-add-broken" }, broken.map(b => el("li", {}, [el("strong", { textContent: [b.slot === undefined ? null : b.slot + 1, b.name || t("sampleset.noName")].filter(Boolean).join(" ") }), ` ${b.problem}`]))),
    ], [el("button", { type: "button", className: "btn cee-primary", textContent: t("common.close"), onclick: () => job.dialog.close() })]);
  }

  const taker = (step, signal) => (incoming, set) => sounds.take(incoming, { set, signal, step: (item, done, total) => step(item.name, done, total) });

  async function fromFiles(job, files, only) {
    const wanted = files.filter(f => isAll(f.name) || (!only && (isEsx(f.name) || isWav(f.name))));
    if (!wanted.length) { toast(t("sounds.noSounds"), "error"); return false; }
    const stop = new AbortController();
    const result = await job.run(t("sounds.adding"), async step => {
      const take = taker(step, stop.signal);
      const sum = { added: 0, known: 0, broken: [], set: null };
      const add = got => { sum.added += got.added; sum.known += got.known; sum.broken.push(...got.broken); sum.set = got.set ?? sum.set; };
      const folders = new Map();
      for (const file of wanted) {
        if (isAll(file.name)) {
          const header = await bytesOf(file);
          let parsed;
          try { parsed = parseSampleFile(header); } catch (e) { sum.broken.push({ name: file.name, problem: e.message }); continue; }
          add(await take(incomingOf(here, { header, parsed }, stop.signal, only), { name: file.name, mark: markOf(header, parsed), slots: true }));
          continue;
        }
        if (isEsx(file.name)) {
          const bytes = await bytesOf(file);
          let samples;
          try { samples = parseEsxFile(bytes); } catch (e) { sum.broken.push({ name: file.name, problem: e.message }); continue; }
          add(await take(samples.map(({ entry, tune, ...s }) => ({ ...s, load: async () => entry(), ...(tune ? { values: { tune } } : {}) })), { name: file.name, mark: crc32(bytes), slots: false }));
          continue;
        }
        const folder = file.webkitRelativePath.split("/").at(-2) ?? "";
        folders.set(folder, [...(folders.get(folder) ?? []), { name: file.name.replace(/\.wav$/i, ""), load: () => loadWav(file) }]);
      }
      for (const [folder, incoming] of folders) add(await take(incoming, folder ? { name: folder, mark: crc32(new TextEncoder().encode(folder)), slots: false } : null));
      return sum;
    }, stop);
    if (result) report(job, result);
    return result;
  }

  async function fromPlace(job, place, only) {
    const release = place.reserve();
    const stop = new AbortController();
    try {
      const result = await job.run(t("editor.reading", { place: place.name }), async step => {
        const state = await place.open(step);
        return taker(step, stop.signal)(incomingOf(place, state, stop.signal, only), { name: place.name, mark: markOf(state.header, state.parsed), slots: true });
      }, stop);
      if (result) report(job, result);
      return result;
    } finally { release(); }
  }

  return {
    async open({ only } = {}) {
      const job = newJob();
      let set = null;
      const attempt = async work => { const result = await work; if (result) set = result.set; else show(); };
      const input = props => el("input", { type: "file", hidden: true, multiple: true, ...props, onchange: e => { const files = [...e.target.files]; e.target.value = ""; if (files.length) void attempt(fromFiles(job, files, only)); } });
      const files = input({ id: "cee-add-files", accept: only ? ".all,.ALL" : ".all,.ALL,.esx,.ESX,.wav,.WAV" });
      const folder = input({ id: "cee-add-folder", webkitdirectory: true });
      let there = [];
      function show() {
        job.page([wayButtons([
          ["files", "file", only ? t("sounds.add.all") : t("sounds.add.files"), () => files.click()],
          ...(only ? [] : [["folder", "folder", t("sounds.add.folder"), () => folder.click()]]),
          ...there.map(place => [place.kind, PLACE_SYMBOL[place.kind], place.name, () => void attempt(fromPlace(job, place, only))]),
        ])]);
      }
      job.dialog.append(files, folder);
      show();
      const closed = job.open();
      void places().then(found => { there = found; if (job.dialog.querySelector("[data-way]")) show(); });
      await closed;
      return set;
    },
    async files(files) {
      const job = newJob();
      void job.open();
      if (!await fromFiles(job, files)) job.dialog.close();
    },
  };
}
