/** The windows that fill catalogs: a new one, more sounds for the open list, and the catalog a single sound goes to. */
import { FIRST_USER, LAST_USER, emptySampleFile } from "../../src/sample-file.mjs";
import { soundFacts } from "../../src/sample-catalog.mjs";
import { beginOperation } from "./analytics-transfer.mjs";
import { el, fileAccept } from "./fields.mjs";
import { t } from "./i18n.mjs";
import { PLACE_SYMBOL, dialogField, jobDialog, wayButtons } from "./job-dialog.mjs";
import { ACCEPT, ACCEPT_PATTERNS, ACCEPT_WAV, buildFile, readFiles } from "./sound-files.mjs";
import { pickSounds } from "./sound-picker.mjs";
import { toastFor } from "./toast.mjs";

const toast = toastFor("h:wavs");
/** The catalog a sound went to last, offered first the next time. */
const LAST = "cee.catalog";
const NEW = "";

const filePicker = (props, use) => el("input", { type: "file", hidden: true, multiple: true, ...props, onchange: e => { const files = [...e.target.files]; e.target.value = ""; if (files.length) use(files); } });

/** Says what could not be taken, by name; the window stays until it is closed. */
function report(job, text, broken) {
  job.page([
    text && el("p", { className: "ui-dialog-text", textContent: text }),
    broken.length ? el("p", { className: "ui-dialog-text", textContent: t("sounds.broken", { count: broken.length }) }) : null,
    broken.length ? el("ul", { className: "cee-cat-broken", id: "cee-add-broken" }, broken.map(b => el("li", {}, [el("strong", { textContent: b.name || t("sampleset.noName") }), ` ${b.problem}`]))) : null,
  ], [el("button", { type: "button", className: "btn cee-primary", textContent: t("common.close"), onclick: () => job.dialog.close() })]);
}
const leftText = count => (count ? t("sounds.left", { count, max: LAST_USER - FIRST_USER + 1 }) : null);

/** A name no catalog has yet: `name`, then with a number. */
export function freeName(list, name) {
  const taken = new Set(list.map(c => c.name));
  let free = name;
  for (let n = 2; taken.has(free); n++) free = `${name} ${n}`;
  return free;
}

/**
 * @param {{ catalogs: ReturnType<import("./catalogs.mjs").catalogStore>, places: () => Promise<import("./sample-places.mjs").SamplePlace[]>,
 *   made: () => Promise<import("./ai-sounds.mjs").MadeSounds[]>, toEditor: (file: File, bpm?: number|null) => void }} options made: the sounds of the Sample Generator and the Stem Extractor
 */
export function catalogAdd({ catalogs, places, made: madeSounds, toEditor }) {
  const unnamed = async () => freeName(await catalogs.list(), t("catalogs.unnamed"));

  /**
   * Makes catalogs: one per sample file, one per folder of WAVs. With `files` it does not ask where from.
   * @returns {Promise<number|null>} the catalog to open, null when there is none or more than one
   */
  async function create(files = null) {
    const job = jobDialog({ id: "cee-add", title: t("catalogs.new"), toast });
    const finish = beginOperation("sample_set", "create");
    let made = null;
    let stored = 0;
    let there = [];
    async function fromFiles(list) {
      const stop = new AbortController();
      const got = await job.run(t("catalogs.reading"), async step => {
        const { groups, patterns, broken } = await readFiles(list, { step, signal: stop.signal });
        const ids = [];
        let left = 0;
        for (const group of groups) {
          const file = group.bytes ? { bytes: group.bytes, left: [], broken: [] } : buildFile(group.sounds);
          broken.push(...file.broken);
          left += file.left.length;
          ids.push(await catalogs.store({ name: group.name ?? await unnamed(), patterns: groups.length === 1 ? patterns : null }, file.bytes, { step, signal: stop.signal }));
        }
        return { ids, broken, left };
      }, stop);
      stored += got?.ids.length ?? 0;
      if (got?.ids.length === 1) [made] = got.ids;
      if (got?.broken.length || got?.left) { report(job, leftText(got.left), got.broken); return; }
      if (got?.ids.length) { job.dialog.close(); return; }
      if (got) toast(t("sounds.noSounds"), "error");
      if (files) job.dialog.close(); else show();
    }
    async function fromPlace(place) {
      const release = place.reserve();
      const stop = new AbortController();
      try {
        const id = await job.run(t("editor.reading", { place: place.name }), async step => {
          const bytes = await place.whole(await place.open(step), { step, signal: stop.signal, audio: await catalogs.knownAudio() });
          return catalogs.store({ name: freeName(await catalogs.list(), place.name) }, bytes, { step, signal: stop.signal });
        }, stop);
        if (id === undefined) { show(); return; }
        made = id;
        stored++;
        job.dialog.close();
      } finally { release(); }
    }
    async function empty() {
      job.dialog.close();
      const name = (await window.ui?.prompt({ title: t("catalogs.new"), label: t("sampleset.col.name"), value: await unnamed(), confirmLabel: t("card.create") }))?.trim();
      return name ? catalogs.store({ name }, emptySampleFile()) : null;
    }
    let blank = null;
    const pick = filePicker({ id: "cee-add-files", accept: fileAccept(`${ACCEPT},${ACCEPT_PATTERNS}`, ACCEPT_WAV) }, list => void fromFiles(list));
    const folder = filePicker({ id: "cee-add-folder", webkitdirectory: true }, list => void fromFiles(list));
    const show = () => job.page([wayButtons([
      ["files", "file", t("sounds.add.files"), () => pick.click()],
      ["folder", "folder", t("sounds.add.folder"), () => folder.click()],
      ...there.map(place => [place.kind, PLACE_SYMBOL[place.kind], place.name, () => void fromPlace(place)]),
      ["empty", "plus", t("catalogs.empty"), () => { blank = empty(); }],
    ])]);
    job.dialog.append(pick, folder);
    if (!files) show();
    const closed = job.open();
    if (files) void fromFiles(files);
    else void places().then(found => { there = found; if (job.dialog.querySelector("[data-way]")) show(); });
    await closed;
    if (blank) {
      made = await blank;
      if (made !== null) stored++;
    }
    finish(stored ? "success" : "cancelled", stored);
    return made;
  }

  /**
   * More sounds for the open list, from files, from other catalogs or from what the Sample Generator and the Stem Extractor made.
   * @param {{ present: (keys: Set<string>) => Promise<Set<string>>, id?: number, only?: Set<number>, files?: File[]|null }} options present: which of these audio keys the list
   *   has; id: the open catalog; only: the slots that are wanted, for the gaps of the patterns; files: takes these without asking where from
   * @returns {Promise<import("./sound-files.mjs").Sound[]>}
   */
  async function more({ present, id, only = null, files = null }) {
    const others = (await catalogs.list()).filter(c => c.id !== id && c.samples.some(s => s.audio && (!only || only.has(s.slot))));
    const made = only ? [] : await madeSounds();
    const job = jobDialog({ id: "cee-add", title: only ? t("sounds.gaps.fill") : t("sounds.add"), toast });
    let sounds = [];
    async function fromFiles(list) {
      const got = await job.run(t("catalogs.reading"), async step => {
        const { groups, broken } = await readFiles(list, { step });
        const known = new Set();
        const found = [];
        for (const { sounds: all, bytes, unread } of groups) {
          broken.push(...(only ? [] : unread));
          const wanted = only ? all.filter(s => only.has(s.slot)) : all;
          const keys = new Map(only || !bytes ? [] : wanted.map(s => [s, soundFacts(s.wav).key]));
          const here = keys.size ? await present(new Set(keys.values())) : new Set();
          for (const sound of wanted) if (here.has(keys.get(sound))) known.add(sound); else found.push(sound);
        }
        return { found, broken, known: known.size };
      });
      if (!got) { if (files) job.dialog.close(); else show(); return; }
      sounds = got.found;
      const text = got.known ? t("sounds.known", { count: got.known }) : null;
      if (got.broken.length) { report(job, text, got.broken); return; }
      if (text) toast(text, "info");
      if (!sounds.length && !got.known) toast(t("sounds.noSounds"), "error");
      job.dialog.close();
    }
    async function fromCatalog(catalog) {
      sounds = await Promise.all(catalog.samples.filter(s => s.audio && only.has(s.slot)).map(async s => ({ slot: s.slot, name: s.name, wav: await catalogs.entry(catalog.id, s) })));
      job.dialog.close();
    }
    let picked = null;
    const pick = filePicker({ id: "cee-add-files", accept: only ? ".all,.ALL" : fileAccept(ACCEPT, ACCEPT_WAV) }, list => void fromFiles(list));
    const folder = filePicker({ id: "cee-add-folder", webkitdirectory: true }, list => void fromFiles(list));
    const show = () => job.page([wayButtons([
      ["files", "file", only ? t("sounds.add.all") : t("sounds.add.files"), () => pick.click()],
      ...(only ? [] : [["folder", "folder", t("sounds.add.folder"), () => folder.click()]]),
      ...(only ? others.map(c => ["catalog", "archive", t("catalogs.gaps.from", { name: c.name, count: c.samples.filter(s => s.audio && only.has(s.slot)).length, total: only.size }), () => void fromCatalog(c)])
        : others.length || made.length ? [["catalogs", "archive", t("catalogs.others"), () => { picked = pickSounds({ catalogs, others, made, present, toEditor, onError: e => toast(e?.message ?? String(e), "error") }); job.dialog.close(); }]] : []),
    ])]);
    job.dialog.append(pick, folder);
    if (!files) show();
    const closed = job.open();
    if (files) void fromFiles(files);
    await closed;
    return picked ?? sounds;
  }
  return { create, more };
}

/** The fields that name the catalog a sound goes to: the last one used is picked, any other can be, or a new one with a name. */
export async function catalogChoice(catalogs) {
  const list = await catalogs.list();
  const kept = Number(localStorage.getItem(LAST));
  const first = list.find(c => c.id === kept) ?? list.find(c => c.name === t("catalogs.mine"));
  const select = el("select", { className: "select", id: "cee-to-catalog", onchange: () => { named.hidden = select.value !== NEW; } }, [
    ...list.map(c => el("option", { value: String(c.id), textContent: c.name })),
    el("option", { value: NEW, textContent: t("catalogs.new") }),
  ]);
  select.value = first ? String(first.id) : NEW;
  const name = el("input", { className: "input", id: "cee-to-name", value: freeName(list, t("catalogs.mine")), spellcheck: false, autocomplete: "off" });
  const named = dialogField(t("catalogs.name"), name, name.id);
  named.hidden = select.value !== NEW;
  return {
    nodes: [list.length ? dialogField(t("plugins.page.catalog"), select, select.id) : null, named],
    /** The chosen catalog, made now when it is a new one. @returns {Promise<{ id: number, name: string }>} */
    async chosen() {
      const old = list.find(c => String(c.id) === select.value);
      const to = old ?? { name: name.value.trim() || t("catalogs.unnamed"), id: null };
      const id = to.id ?? await catalogs.store({ name: to.name }, emptySampleFile());
      localStorage.setItem(LAST, String(id));
      return { id, name: to.name };
    },
  };
}
