/**
 * The samples of one sample file as a table, one row per slot: of a catalog, of the connected Electribe over USB (src/usb-sample-file.mjs) or
 * of a copy on the card. Changes are staged (src/sample-edits.mjs) and written in one go.
 */
import { beginOperation, beginTransfer } from "./analytics-transfer.mjs";
import { el } from "./fields.mjs";
import { icon } from "./icons.mjs";
import { stateText } from "./state.mjs";
import { toastFor } from "./toast.mjs";
import { saveFile } from "./save-file.mjs";
import { parseSampleFile, applyPlan, cleanSampleName, blueLoad, SampleFileError, playedPart, FIRST_USER, LAST_USER, BLUE_MAX, SAMPLE_MAX, TUNE_MAX, NAME_MAX } from "../../src/sample-file.mjs";
import { sampleEdits, itemFromWav } from "../../src/sample-edits.mjs";
import { audioKey, giveSlots, lastAdded, soundFacts } from "../../src/sample-catalog.mjs";
import { toWav16 } from "../../src/loop-cut.mjs";
import { atTempo } from "../../src/time-stretch.mjs";
import { deviceSampleCrc, readDeviceEntry, downloadDeviceSamples, needsCompaction, SwapInterrupted, SamplesChanged } from "../../src/usb-sample-file.mjs";
import { CATEGORIES } from "../../src/samples.mjs";
import { zipFiles } from "../../src/zip.mjs";
import { t } from "./i18n.mjs";
import { number, text as messageText } from "../../src/text.mjs";
import { pcmOf, peaksOf, samplePlayer } from "./sample-audio.mjs";
import { openMenu } from "./menu.mjs";
import { pressable } from "./row-press.mjs";
import { BLUE_MODEL, ENTRY_HEAD, openDeviceSamples, writeDeviceSamples } from "./sample-places.mjs";
import { movedPatterns, readFiles } from "./sound-files.mjs";
import { keyName } from "./key-name.mjs";
import { searched } from "./sound-rows.mjs";
import { changeTempo } from "./tempo-change.mjs";
import { soundEditor, soundJob } from "./sound-editor.mjs";
/** An error of this page opens Blechy at its topic (data/rescue.mjs). */
const toast = toastFor("h:wavs");

const restart = () => t("sampleset.restart");

const size = bytes => (bytes >= 1048576 ? `${number(Number((bytes / 1048576).toFixed(1)), { useGrouping: false, minimumFractionDigits: 1, maximumFractionDigits: 1 })} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`);
const seconds = s => `${s.frames && s.rate ? number(Number((s.frames / s.rate).toFixed(2)), { useGrouping: false, minimumFractionDigits: 2, maximumFractionDigits: 2 }) : "0"} s`;
/** Why, in a few words. */
const SKIP = { slot: "sampleset.blue.skip.slot", format: "sampleset.blue.skip.format", room: "sampleset.blue.skip.room", max: "sampleset.blue.skip.max" };
const format = s => t("sampleset.format", { rate: number(s.rate / 1000, { useGrouping: false }), bits: s.bits, channels: s.channels === 2 ? t("sampleset.stereo") : t("sampleset.mono") });
/** What a sample takes in the red's memory: its loader keeps 16 bit. */
const memory = s => (s.frames ?? 0) * (s.channels ?? 1) * 2;
/** Analog and Audio In are the device's own oscillators, no category of a sample. */
const FIRST_CATEGORY = 2;
/** Rows of samples shown at once. */
const PAGE = 100;
/** Free slots in a row up to this many are all shown; of a longer run only the first two, until it is opened. */
const SHORT_GAP = 4;
/** The sample rates every browser plays. */
const RATES = { min: 8000, max: 96000 };
const SORTS = {
  slot: (a, b) => a.slot - b.slot,
  name: (a, b) => a.name.localeCompare(b.name) || a.slot - b.slot,
  category: (a, b) => a.category - b.category || a.slot - b.slot,
  size: (a, b) => b.length - a.length || a.slot - b.slot,
};
const title = s => s.name || t("sampleset.noName");
const fileName = s => `${s.slot + 1} ${title(s)}.wav`.replace(/[\\/:*?"<>|]/g, "_");

const iconButton = (name, label, props = {}) => {
  const button = el("button", { type: "button", className: "btn icon", title: label, ...props }, icon(name));
  button.setAttribute("aria-label", label);
  return button;
};
/** A checkbox with the area around it as its target. */
const touchable = input => el("label", { className: "cee-sf-check" }, input);
const labelled = (node, label) => { node.setAttribute("aria-label", label); return node; };

/**
 * @param {HTMLElement} root
 * @param {{ toStems?: (file: File) => void, device: object, catalogs: ReturnType<import("./catalogs.mjs").catalogStore>, add: ReturnType<import("./catalog-add.mjs").catalogAdd>, write: (catalog: import("./catalogs.mjs").Catalog) => Promise<void> }} options toStems: opens a sound in the Stem Extractor, where there is one; write: the window that writes a catalog to a device
 */
export function samplesFilePage(root, { device, catalogs, add, write, toStems }) {
  /** "catalog", "device" for the file the Electribe reads, "card" for a copy of it on the card, null while nothing is open. */
  let source = null;
  /** The open catalog. */
  let catalog = null;
  let copy = null;                   // the copy on the card: { path, read, write }
  /** Told the name of what is open, or null. */
  let watch = () => {};
  let busy = false;
  let base = null;
  let parsed = null;
  /** The staged changes to `parsed`. */
  let edits = null;
  /** The slots the samples had that came into the open catalog last. */
  let newest = new Set();
  /** A blue Electribe is connected: the list says what it will not load. */
  let blue = false;
  let selected = new Set();
  let shown = PAGE;
  /** The first slots of the runs of free slots that are shown whole. */
  let openGaps = new Set();
  /** The open window of one sample: its id and the parts that follow its values. */
  let detail = null;
  /** The id of the sample that plays. */
  let playing = null;
  const player = samplePlayer();
  /** Entries loaded from the Electribe to hear or save them, and the peaks of drawn ones, by the item's entry. */
  const loaded = new WeakMap();
  const peaks = new WeakMap();
  /** What the catalogs know of the audio of a sample: tempo, key and its name (audioKey), by the item's entry. */
  const known = new WeakMap();
  const audioKeys = new WeakMap();
  const bpmOf = item => item.bpm ?? known.get(item.entry)?.bpm ?? null;
  const aboutOf = item => ({ name: item.name, seconds: item.frames && item.rate ? item.frames / item.rate : 0, bpm: bpmOf(item), tone: known.get(item.entry)?.tone ?? null });
  /** The slots the patterns of the open catalog play, each with the numbers of the patterns. */
  const played = () => (source === "catalog" && catalog.patterns?.used) || new Map();
  /** The patterns of the open catalog that play the sample on a slot. */
  const patternsOn = slot => { const item = edits.at(slot); return (item && played().get(edits.playedSlot(item))) || []; };
  /** The slots the patterns play that have no sample. */
  const gaps = () => [...played().keys()].filter(slot => !edits.heard(slot) && !edits.at(slot)).sort((a, b) => a - b);
  const isNew = item => (edits.state(item) === "new" && !item.successor) || newest.has(item.first.slot);

  const addButton = el("button", { type: "button", className: "btn", id: "cee-sf-add", textContent: t("sounds.add"), onclick: () => void addMore() });
  const writeButton = el("button", { type: "button", className: "btn", id: "cee-sf-write", textContent: t("catalogs.write"), onclick: () => void writeCatalog() });
  const download = el("button", { type: "button", className: "btn", id: "cee-sf-download", textContent: t("sampleset.device.download"), onclick: () => void saveAsFile() });
  const orderButton = el("button", { type: "button", className: "btn", id: "cee-sf-order", textContent: t("sampleset.order"), onclick: () => orderByCategory() });
  const entryOf = b => [b.textContent, () => b.click(), { disabled: b.disabled }];
  // On a phone the page's rarer actions are in this menu, the stylesheet hides their buttons.
  const pageMenu = iconButton("more", t("sampleset.actions"), { id: "cee-sf-page-menu", onclick: () => {
    const box = pageMenu.getBoundingClientRect();
    openMenu(box.right, box.bottom, [
      entryOf(download),
      ...(orderButton.hidden ? [] : [entryOf(orderButton)]),
      [t("sampleset.select.all"), () => all.click(), { disabled: busy }],
      entryOf(reset),
    ], pageMenu);
  } });
  pageMenu.setAttribute("aria-haspopup", "menu");
  const job = el("div", { className: "ui-job", id: "cee-sf-job", hidden: true });

  const summary = el("span", { id: "cee-sf-summary", role: "status" });
  const roomText = el("span", { id: "cee-sf-room" });
  const meter = el("div", { className: "ui-meter" });
  meter.dataset.size = "lg";
  const blueSummary = el("p", { className: "muted", id: "cee-sf-blue-summary" });
  /** What a blue Electribe leaves out, a line per reason, with the button that puts it right. */
  const skips = el("div", { className: "cee-sf-skips", id: "cee-sf-skips" });
  const room = el("div", { className: "cee-sf-room" }, [el("div", { className: "cee-sf-room-text" }, [summary, roomText]), meter, blueSummary, skips]);

  const wavs = el("input", { type: "file", id: "cee-sf-wav", accept: ".wav,.WAV", multiple: true, disabled: true, hidden: true });
  /** Where the next picked WAVs go: a slot, and whether they replace what is there. */
  let wavTarget = null;
  const pickWavs = async target => {
    if (target.replace && !await sureOf([target.slot], t("card.replace.confirm"))) return;
    wavTarget = target;
    wavs.multiple = !target.replace;
    wavs.click();
  };
  const undo = iconButton("undo", t("sampleset.undo"), { id: "cee-sf-undo", onclick: () => { edits.undo(); render(); } });
  const redo = iconButton("redo", t("sampleset.redo"), { id: "cee-sf-redo", onclick: () => { edits.redo(); render(); } });
  const reset = el("button", { type: "button", className: "btn", id: "cee-sf-reset", textContent: t("sampleset.reset"), disabled: true, onclick: () => { edits.reset(); render(); } });
  const save = el("button", { type: "button", className: "btn cee-primary", id: "cee-sf-save", textContent: t("common.save"), disabled: true });
  const showFirst = () => { shown = PAGE; render(); };
  const search = labelled(el("input", { type: "search", className: "input", id: "cee-sf-search", placeholder: t("sampleset.search"), spellcheck: false, autocomplete: "off", oninput: showFirst }), t("sampleset.search"));
  const categoryFilter = labelled(el("select", { className: "select", id: "cee-sf-category", onchange: showFirst }, [
    el("option", { value: "", textContent: t("sampleset.category.all") }),
    ...CATEGORIES.map((name, i) => el("option", { value: String(i), textContent: name })).slice(FIRST_CATEGORY),
  ]), t("sampleset.category"));
  const usedFilter = labelled(el("select", { className: "select", id: "cee-sf-used", onchange: showFirst }), t("catalogs.used"));
  const sort = labelled(el("select", { className: "select", id: "cee-sf-sort", onchange: showFirst }, [
    el("option", { value: "slot", textContent: t("sampleset.sort.slot") }),
    el("option", { value: "name", textContent: t("sampleset.sort.name") }),
    el("option", { value: "category", textContent: t("sampleset.sort.category") }),
    el("option", { value: "size", textContent: t("sampleset.sort.size") }),
  ]), t("sampleset.sort"));
  const batchCount = el("span", { role: "status" });
  const batchCategory = labelled(el("select", { className: "select", onchange: () => { edits.edit([...selected], { category: Number(batchCategory.value) }); batchCategory.value = ""; render(); } }, [
    el("option", { value: "", textContent: t("sampleset.category.set") }),
    ...CATEGORIES.map((name, i) => el("option", { value: String(i), textContent: name })).slice(FIRST_CATEGORY),
  ]), t("sampleset.category.set"));
  const batchOptimize = el("button", { type: "button", className: "btn sm", textContent: t("sampleset.optimize"), onclick: () => optimize([...selected]) });
  const batchTempo = el("button", { type: "button", className: "btn sm", textContent: t("tempo.change"), onclick: () => void otherTempo([...selected]) });
  const batch = el("div", { className: "cee-sf-batch", id: "cee-sf-batch", hidden: true }, [
    batchCount, batchCategory, batchTempo, batchOptimize,
    el("button", { type: "button", className: "btn sm", textContent: t("sampleset.saveWav"), onclick: () => saveWavs([...selected]) }),
    el("button", { type: "button", className: "btn sm danger", textContent: t("common.remove"), onclick: () => void drop([...selected]) }),
    iconButton("x", t("sampleset.select.none"), { onclick: () => { selected.clear(); render(); } }),
  ]);
  const filters = iconButton("slidersHorizontal", t("sampleset.filters"), { id: "cee-sf-filters", onclick: () => { filters.setAttribute("aria-expanded", String(filters.getAttribute("aria-expanded") !== "true")); } });
  filters.setAttribute("aria-expanded", "false");
  const changes = el("div", { className: "cee-sf-tool-row cee-sf-changes" }, [el("span", { className: "cee-sf-undo" }, [undo, redo]), el("span", { className: "cee-sf-push" }), reset, save]);
  const tools = el("div", { className: "cee-sf-tools" }, [
    changes,
    el("div", { className: "cee-sf-tool-row" }, [search, filters, categoryFilter, usedFilter, sort]),
    batch,
  ]);

  const all = labelled(el("input", { type: "checkbox", id: "cee-sf-all" }), t("sampleset.select.all"));
  all.addEventListener("change", () => { selected = new Set(all.checked ? visible().filter(s => s.editable).map(s => s.id) : []); render(); });
  /** The columns: class and heading. The rows are laid out as a grid, which takes the table's meaning away, so the roles say it. */
  const COLUMNS = [["pick"], ["hear"], ["wave", "sampleset.col.wave"], ["nr", "sampleset.col.slot"], ["name", "sampleset.col.name"], ["category", "sampleset.category"], ["tune", "sampleset.col.tune"], ["level", "sampleset.col.level"], ["shot", "sampleset.col.oneShot"], ["format", "sampleset.col.format"]];
  const withRole = (node, role) => { node.setAttribute("role", role); return node; };
  const cell = (column, children, label) => {
    const td = withRole(el("td", { className: `cee-sf-${column}` }, children), "cell");
    if (label) td.dataset.label = t(label);
    return td;
  };
  const line = (className, cells) => withRole(el("tr", { className }, cells), "row");
  const body = withRole(el("tbody"), "rowgroup");
  const table = withRole(el("table", { className: "cee-sf-table", id: "cee-sf-list", hidden: true }, [
    withRole(el("thead", {}, line("", COLUMNS.map(([name, key]) => (key ? withRole(el("th", { scope: "col", className: `cee-sf-${name}`, textContent: t(key) }), "columnheader") : cell(name, name === "pick" ? all : null))))), "rowgroup"),
    body,
  ]), "table");
  const more = el("button", { type: "button", className: "btn sm", id: "cee-sf-more", onclick: () => { shown += PAGE; render(); } });
  const none = el("p", { className: "muted", id: "cee-sf-none", textContent: t("sampleset.none"), hidden: true });

  root.replaceChildren(el("div", { className: "actions" }, [addButton, writeButton, download, orderButton, pageMenu]), job, room, tools, wavs, table, none);

  /**
   * Adds sounds: each on the slot it had while that is free, the others on the next free ones from `slot` on; `replace` puts the first
   * one on `slot` whatever is there. Returns the ids of those that went in.
   * @param {import("./sound-files.mjs").Sound[]} sounds
   */
  function addSounds(sounds, { slot = FIRST_USER, replace = false } = {}) {
    const taken = edits.taken();
    if (replace) taken.delete(slot);
    const { placed, left } = giveSlots(replace ? [{ ...sounds[0], slot }] : sounds, taken, slot);
    const items = [];
    for (const { sound: { wav, name, values, bpm }, slot: to } of placed) {
      try {
        const item = itemFromWav(wav, to, cleanSampleName(name) || `Sample${to + 1}`);
        items.push({ ...item, ...values, ...(bpm ? { bpm } : {}) });
      } catch (e) { toast(messageText("sampleset.rejected", { name, error: e.message }), "error"); }
    }
    if (left.length) toast(messageText("sampleset.full", { first: slot + 1, last: LAST_USER + 1 }), "error");
    if (items.length) edits.put(items);
    return items.map(item => item.id);
  }

  /** Adds sounds and brings the first of them into view; a single one opens in its window. */
  function addAndShow(sounds, options) {
    const clean = !edits.dirty();
    const ids = addSounds(sounds, options);
    if (!ids.length) return;
    render();
    if (options?.replace) return;
    if (visible().filter(s => ids.includes(s.id)).length < ids.length) clearFilters();
    shown = Math.max(shown, visible().findLastIndex(s => ids.includes(s.id)) + 1);
    render();
    rowOf(ids[0]).scrollIntoView({ block: "center", behavior: "instant" });
    if (ids.length === 1) openDetail(ids[0], "cut", clean);
    // On a phone the filters are folded away, and one of them shows only the new ones.
    else filters.setAttribute("aria-expanded", "true");
  }
  function clearFilters() { for (const filter of [search, categoryFilter, usedFilter]) filter.value = ""; }

  async function addFiles(files, target) {
    const { groups, broken } = await readFiles(files);
    for (const { name, problem } of broken) toast(messageText("sampleset.rejected", { name, error: problem }), "error");
    const sounds = groups.flatMap(group => group.sounds);
    if (sounds.length) addAndShow(sounds, target ?? {});
  }

  /** More sounds from files or other catalogs; `options` as in catalog-add.mjs. */
  async function addMore(options = {}) {
    player.stop();
    try {
      const sounds = await add.more({ id: catalog?.id, present, ...options });
      if (sounds.length) addAndShow(sounds);
    } catch (e) { toast(e?.message ?? String(e), "error"); }
  }

  /** Which of the audio named by `wanted` (audioKey) the list has. Audio on the Electribe is asked for its checksum only where length and format fit. */
  async function present(wanted) {
    const shapes = new Set([...wanted].map(key => key.slice(8)));
    const here = new Set();
    const release = source === "device" ? session()?.reserve({ wait: true }) : null;
    try {
      for (const item of edits.items) {
        if (item.problem) continue;
        const key = known.get(item.entry)?.key ?? await keyOf(item, shapes);
        if (wanted.has(key)) here.add(key);
      }
    } finally { release?.(); }
    return here;
  }
  async function keyOf(item, shapes) {
    const from = item.entry ?? item.bytes;
    if (audioKeys.has(from)) return audioKeys.get(from);
    const bytes = bytesHere(item);
    if (bytes) audioKeys.set(from, soundFacts(bytes).key);
    else {
      const shape = { size: item.dataSize, channels: item.channels, rate: item.rate };
      if (item.bits !== 16 || !shapes.has(audioKey({ crc: 0, ...shape }).slice(8))) return null;
      audioKeys.set(from, audioKey({ crc: await deviceSampleCrc(session(), { offset: item.entry.offset + ENTRY_HEAD, length: item.dataSize }), ...shape }));
    }
    return audioKeys.get(from);
  }

  /** Asks before samples on these slots change that patterns of the catalog play. */
  async function sureOf(slots, confirmLabel) {
    const inUse = slots.filter(slot => patternsOn(slot).length);
    if (!inUse.length) return true;
    return !!await window.ui?.confirm({
      title: t("catalogs.used.title"),
      text: t("catalogs.used.text", { slots: slotList(inUse), count: new Set(inUse.flatMap(patternsOn)).size }),
      confirmLabel, danger: true,
    });
  }
  /** Slots by their numbers, a long list shortened. */
  const slotList = slots => `${slots.slice(0, 8).map(slot => slot + 1).join(", ")}${slots.length > 8 ? ", …" : ""}`;

  async function drop(ids) {
    if (!await sureOf(ids.map(id => edits.get(id).slot), t("common.remove"))) return;
    edits.remove(ids);
    for (const id of ids) selected.delete(id);
    render();
  }

  /** Runs `show` once the pointer is up: leaving a field for a button stages the field between press and release, and a redraw then moves the button away. */
  let pressed = false;
  root.addEventListener("pointerdown", () => { pressed = true; }, true);
  for (const type of ["pointerup", "pointercancel"]) window.addEventListener(type, () => { pressed = false; }, true);
  const afterPress = show => (pressed ? window.addEventListener("pointerup", () => setTimeout(show), { once: true }) : show());

  /** Puts a sample on another slot, or swaps two; says why when the slot does not take it. */
  async function moveTo(id, slot) {
    const from = edits.get(id).slot;
    if (slot !== from && slot >= FIRST_USER && slot <= LAST_USER && !await sureOf([from, slot], t("sampleset.move"))) { showDetail(); render(); return; }
    const result = Number.isInteger(slot) ? edits.move(id, slot) : "range";
    if (result === "range") toast(messageText("sampleset.move.slot", { first: FIRST_USER + 1, last: LAST_USER + 1 }), "error");
    if (result === "taken") toast(messageText("samplefile.slotTaken", { slot: slot + 1 }), "error");
    if (result === "moved") toast(t("sampleset.moved.patterns", { from: from + 1, to: slot + 1 }), "info");
    if (result === "swapped") toast(t("sampleset.swapped.patterns", { a: from + 1, b: slot + 1 }), "info");
    showDetail();
    afterPress(render);
  }

  /** Puts samples from below the user slots on the first free ones. */
  function moveUp(ids) {
    const from = edits.get(ids[0]).slot;
    const moved = edits.moveToFree(ids);
    if (moved < ids.length) toast(messageText("sampleset.full", { first: FIRST_USER + 1, last: LAST_USER + 1 }), "error");
    else if (moved === 1) toast(t("sampleset.moved.patterns", { from: from + 1, to: edits.get(ids[0]).slot + 1 }), "info");
    else toast(t("sampleset.moved.many"), "info");
    render();
  }

  const inOrder = () => edits.inOrder(SORTS.category, new Set(gaps()));
  /** Gives the samples of the catalog new slots, one category after the other. */
  async function orderByCategory() {
    if (!catalog.patterns && !await window.ui?.confirm({
      title: t("sampleset.order.alone"),
      text: t("sampleset.order.alone.text", { add: t("catalogs.patterns.add") }),
      confirmLabel: t("sampleset.order.alone.go"),
    })) return;
    edits.order(inOrder());
    if (catalog.patterns) toast(t("sampleset.ordered"), "info");
    showFirst();
  }

  /** The bytes of the entries of `ids` by id, read from the card where they are not here yet; null when that was stopped or failed. */
  async function entriesOf(ids) {
    const items = ids.map(edits.get);
    const missing = source === "device" ? items.filter(i => i.entry && !loaded.has(i.entry)) : [];
    if (missing.length) {
      const s = session();
      if (!s) { toast(messageText("sampleset.device.gone"), "error"); return null; }
      const total = missing.reduce((sum, i) => sum + i.entry.length, 0);
      const stop = new AbortController();
      const ok = await busyWith(t("sampleset.device.loading"), async p => {
        let before = 0;
        for (const i of missing) {
          loaded.set(i.entry, await readDeviceEntry(s, i.entry, done => p.step(t("sampleset.device.downloadStep", { done: size(before + done), total: size(total) }), before + done, total), stop.signal));
          before += i.entry.length;
        }
        return true;
      }, stop);
      if (!ok) return null;
    }
    return new Map(items.map(i => [i.id, bytesHere(i)]));
  }
  /** The entry's bytes when they are on this computer, else null. */
  const bytesHere = i => i.bytes ?? (source === "device" ? loaded.get(i.entry) ?? null : base.subarray(i.entry.offset, i.entry.offset + i.entry.length));

  async function play(id) {
    if (playing === id) { player.stop(); return; }
    try {
      player.unlock();
      const raw = (await entriesOf([id]))?.get(id);
      const item = edits.get(id);
      if (!raw || !item) return;
      player.play(raw, {
        tune: item.tune,
        onProgress: progress => drawWave(item, progress),
        onEnd: () => { playing = null; showPlaying(id); drawWave(item); },
      });
      playing = id;
      showPlaying(id);
    } catch (e) { toast(messageText("sampleset.playFailed", { error: e.message }), "error"); }
  }

  async function saveWavs(ids) {
    const raw = await entriesOf(ids);
    if (!raw) return;
    const files = ids.map(edits.get).map(i => ({ name: fileName(i), bytes: edits.entryBytes(i, raw.get(i.id)) }));
    const analytics = { feature: "sample_set" };
    if (files.length === 1) saveFile(files[0].bytes, files[0].name, { type: "audio/wav", analytics });
    else saveFile(zipFiles(files), "e2s-samples.zip", { type: "application/zip", analytics });
  }

  /** Copies of the picked loops at another tempo; those whose tempo is not known stay out. */
  async function otherTempo(ids) {
    player.stop();
    const loops = ids.map(edits.get).filter(bpmOf);
    const raw = await entriesOf(loops.map(i => i.id));
    if (!raw) return;
    const pcm = i => pcmOf(raw.get(i.id));
    await changeTempo({ tempos: loops.map(bpmOf), hear: async () => pcm(loops[0]) }, async ({ to, samePitch }, step) => {
      const ending = `_${Math.round(to)}`;
      const made = [];
      for (const [i, item] of loops.entries()) {
        step(title(item), i, loops.length);
        await new Promise(next => setTimeout(next));
        const { channels, rate } = pcm(item);
        const { category, tune, level, oneShot } = item;
        const head = soundFacts(edits.entryBytes(item, raw.get(item.id))).record;
        const { from, loop } = head ? playedPart(head, { frames: channels[0].length, channels: channels.length }) : { from: 0, loop: null };
        const name = item.name.replace(new RegExp(`[ _-]?${Math.round(bpmOf(item))}$`), "").slice(0, NAME_MAX - ending.length);
        made.push({ name: `${name}${ending}`, wav: toWav16(atTempo(channels, rate, { from: bpmOf(item), to, samePitch }), rate), values: { ...(category === null ? {} : { category }), tune, level, oneShot, ...(loop === null ? {} : { loop: Math.round(((from + loop) * bpmOf(item)) / to) * 2 * channels.length }) }, bpm: to });
      }
      selected.clear();
      if (made.length) addAndShow(made);
    });
  }

  /** Makes samples again from their own audio: at half the length, or as they are in the format every Electribe loads. */
  async function remake(picked, options) {
    const ids = picked.filter(id => edits.get(id).slot >= FIRST_USER);
    const raw = await entriesOf(ids);
    if (!raw) return;
    const made = [];
    for (const i of ids.map(edits.get)) {
      try {
        const item = itemFromWav(edits.entryBytes(i, raw.get(i.id)), i.slot, i.name, options);
        if (item.skip) toast(t(item.skip === "tune" ? "optimizer.skipTune" : "optimizer.skipBits", { name: title(i) }), "info");
        else made.push(item);
      } catch (e) { toast(messageText("sampleset.rejected", { name: title(i), error: e.message }), "error"); }
    }
    selected.clear();
    if (made.length) edits.put(made);
    render();
  }
  const optimize = ids => remake(ids, { optimize: true });
  const convert = ids => remake(ids, {});

  const session = () => (device?.session && !device.session.sender.disconnected ? device.session : null);
  const rowOf = id => body.querySelector(`[data-id="${id}"]`);

  function drawWave(item, progress) {
    const canvases = [rowOf(item.id)?.querySelector("canvas"), detail?.id === item.id ? detail.canvas : null].filter(c => c?.offsetParent);
    if (!canvases.length) return;
    const key = item.entry ?? item.bytes;
    if (!peaks.has(key)) {
      const bytes = known.has(item.entry) ? null : bytesHere(item);
      if (known.has(item.entry)) peaks.set(key, known.get(item.entry).peaks);
      else if (bytes) peaks.set(key, peaksOf(bytes));
    }
    for (const canvas of canvases) window.ui?.drawWave(canvas, peaks.get(key) ?? null, { progress });
  }
  /** Draws the waveforms a few at a time, so a long list is there at once; a newer list ends the older run. */
  let drawing = 0;
  function drawWaves(items) {
    const run = ++drawing;
    const next = from => {
      if (run !== drawing) return;
      const until = performance.now() + 8;
      while (from < items.length && performance.now() < until) drawWave(items[from++]);
      if (from < items.length) requestAnimationFrame(() => next(from));
    };
    next(0);
  }
  /** The samples in the list; a canvas is only drawn while it is visible, and in the size it has then. */
  let listed = [];
  let width = 0;
  new ResizeObserver(() => {
    if (table.clientWidth === width) return;
    width = table.clientWidth;
    drawWaves(listed);
  }).observe(table);

  function showPlaying(id) {
    const label = t(playing === id ? "sampleset.stop" : "sampleset.play", { name: title(edits.get(id)) });
    for (const button of [rowOf(id)?.querySelector(".cee-sf-play"), detail?.id === id ? detail.play : null]) {
      if (!button) continue;
      button.replaceChildren(icon(playing === id ? "stop" : "play"));
      button.title = label;
      labelled(button, label);
    }
  }

  /** The samples the search and the category leave, in the chosen order. */
  function visible() {
    const query = search.value.trim();
    const wanted = searched(query);
    const category = categoryFilter.value;
    const use = usedFilter.value;
    const uses = { "": () => true, new: isNew, 1: s => patternsOn(s.slot).length > 0, 0: s => !patternsOn(s.slot).length };
    return edits.items.filter(s => (wanted(aboutOf(s)) || String(s.slot + 1).includes(query)) && (category === "" || s.category === Number(category)) && uses[use](s)).sort(SORTS[sort.value]);
  }

  /** Offers what the samples can be narrowed down to, and lets go of a choice that is none any more. */
  function renderUses() {
    const fresh = edits.items.filter(isNew).length;
    const options = [["", "catalogs.used.all"], ...(fresh && fresh < edits.items.length ? [["new", "sampleset.newOnes"]] : []), ...(played().size ? [["1", "catalogs.used.yes"], ["0", "catalogs.used.no"]] : [])];
    usedFilter.hidden = options.length === 1;
    if (options.map(([value]) => value).join() === [...usedFilter.options].map(option => option.value).join()) return;
    const { value: before } = usedFilter;
    usedFilter.replaceChildren(...options.map(([value, key]) => el("option", { value, textContent: t(key) })));
    usedFilter.value = options.some(([value]) => value === before) ? before : "";
  }

  /** The summary, the memory bar and the buttons. */
  function renderHead() {
    pageMenu.hidden = addButton.hidden = download.hidden = !parsed;
    writeButton.hidden = orderButton.hidden = !parsed || source !== "catalog";
    pageMenu.disabled = addButton.disabled = writeButton.disabled = download.disabled = busy;
    room.hidden = tools.hidden = !parsed;
    wavs.disabled = !parsed || busy;
    if (!parsed) { batch.hidden = true; return null; }
    renderUses();
    const dirty = edits.dirty();
    orderButton.disabled = busy || source !== "catalog" || !inOrder().size;
    save.textContent = source === "catalog" ? t("common.save") : t("sampleset.device.write");
    save.disabled = reset.disabled = !dirty || busy;
    undo.disabled = !edits.canUndo || busy;
    redo.disabled = !edits.canRedo || busy;
    changes.toggleAttribute("data-idle", !edits.canUndo && !edits.canRedo);
    const items = edits.items;
    const load = blue ? blueLoad(items) : null;
    const used = load ? load.used : items.reduce((sum, s) => sum + memory(s), 0);
    const total = load ? load.room : SAMPLE_MAX;
    summary.textContent = `${copy ? `${copy.path}: ` : ""}${t("sampleset.summary", { count: items.length })}`;
    roomText.textContent = t(used > total ? "sampleset.room.swap" : "sampleset.room", { used: size(used), total: size(total) });
    window.ui?.setMeter(meter, Math.min(100, (used / total) * 100), { label: t("sampleset.room.label"), valueText: roomText.textContent, warnAt: 90 });
    blueSummary.hidden = !blue;
    if (load) blueSummary.textContent = t("sampleset.blue.summary", { loaded: load.loaded, count: items.length, free: size(Math.max(0, load.room - load.used)) });
    renderSkips(load);
    batch.hidden = !selected.size;
    table.toggleAttribute("data-selecting", selected.size > 0);
    batchCount.textContent = t("sampleset.selected", { count: selected.size });
    for (const control of batch.querySelectorAll("button, select")) control.disabled = busy;
    batchOptimize.hidden = blue;
    batchTempo.hidden = !items.some(i => selected.has(i.id) && bpmOf(i));
    return load;
  }

  const reason = skip => t(SKIP[skip], { max: BLUE_MAX, first: FIRST_USER + 1 });
  function renderSkips(load) {
    const by = new Map(Object.keys(SKIP).map(skip => [skip, []]));
    for (const s of edits.items) if (!s.problem && load?.skip.has(s.slot)) by.get(load.skip.get(s.slot)).push(s);
    const fix = { slot: ["sampleset.move", "sampleset.blue.move", moveUp], format: ["sampleset.blue.convert", "sampleset.blue.convert", convert] };
    skips.replaceChildren(...[...by].filter(([, list]) => list.length).map(([skip, list]) => {
      const [label, title, act] = fix[skip] ?? [];
      return el("div", { className: "cee-sf-skip" }, [
        stateText("warn", t("sampleset.blue.skipped", { reason: reason(skip), count: list.length })),
        act ? labelled(el("button", { type: "button", className: "btn sm", textContent: t(label), title: t(title), disabled: busy, onclick: () => act(list.map(s => s.id)) }), t(title)) : null,
      ]);
    }));
    const missing = gaps();
    if (missing.length) {
      const fill = el("button", { type: "button", className: "btn sm", id: "cee-sf-fill", textContent: t("sounds.gaps.fill"), disabled: busy, onclick: () => void addMore({ only: new Set(missing) }) });
      skips.append(el("div", { className: "cee-sf-skip", id: "cee-sf-gaps" }, [stateText("warn", t("catalogs.gaps", { slots: slotList(missing) })), fill]));
    }
    skips.hidden = !skips.childElementCount;
  }

  /** What there is to say about a sample, under its name: a problem with an icon, a staged change as quiet text. */
  function noteOf(s, skip) {
    if (s.problem) return stateText("error", s.problem);
    if (skip) return stateText("warn", reason(skip));
    const state = edits.state(s);
    if (state === "new") return t("sampleset.new");
    if (state === "edited") return t("sampleset.edited");
    if (state === "moved") return t("sampleset.moved", { from: s.first.slot + 1 });
    return null;
  }

  /** Stages new values of one row and shows them, without building the list again under the pointer. */
  function editRow(id, values, skip) {
    edits.edit([id], values);
    showDetail();
    afterPress(() => {
      const row = rowOf(id);
      const s = edits.get(id);
      if (row && s) {
        row.dataset.state = edits.state(s);
        row.querySelector(".cee-sf-title-name").textContent = title(s);
        row.querySelector(".cee-sf-brief").textContent = brief(s);
        row.querySelector(".cee-sf-note").replaceChildren(...[noteOf(s, skip)].filter(Boolean));
      }
      renderHead();
    });
  }

  /** A sample in one line, for a phone's row. */
  const brief = s => (s.problem ? "" : [CATEGORIES[s.category], seconds(s), ...extras(s)].filter(Boolean).join(", "));
  /** Tempo, key and patterns of a sample, as far as they are known. */
  function extras(s) {
    const { bpm, tone } = aboutOf(s);
    const patterns = patternsOn(s.slot).length;
    return [bpm && `${Math.round(bpm)} BPM`, tone && keyName(tone), patterns && t("sounds.usedBy", { count: patterns })].filter(Boolean);
  }

  /** Picks a sample or drops it; the bar that comes with the first one must not push the row away from the finger. */
  function setSelected(id, on) {
    const row = rowOf(id);
    const top = row.getBoundingClientRect().top;
    if (on) selected.add(id); else selected.delete(id);
    row.toggleAttribute("data-selected", on);
    row.querySelector(".cee-sf-pick input").checked = on;
    renderHead();
    window.scrollBy({ top: row.getBoundingClientRect().top - top, behavior: "instant" });
  }

  /** Brings the open window up to date with its sample. */
  function showDetail() {
    const s = detail && edits.get(detail.id);
    if (!s) return;
    detail.title.textContent = title(s);
    detail.slot.value = String(s.slot + 1);
    detail.note.replaceChildren(...[noteOf(s, blue && !s.problem ? blueLoad(edits.items).skip.get(s.slot) : undefined)].filter(Boolean));
  }

  /** The rate a sample plays at, TUNE included, where the browser can take a sound at it. */
  function playedRate(rate, tune) {
    const played = Math.round(rate * 2 ** (tune / 12));
    return played >= RATES.min && played <= RATES.max ? played : rate;
  }

  /**
   * One sample in a window: its sound with everything to cut and change it, and its values, which are staged at once like in the table.
   * `justAdded`: nothing but this new sample waits to be saved.
   */
  function openDetail(id, tab = "cut", justAdded = false) {
    const s = edits.get(id);
    const fields = fieldsOf(s);
    /** Whether saving here saves the catalog: only when nothing else was open in it. */
    const alone = source === "catalog" && (justAdded || !edits.dirty());
    const cuttable = !s.problem && s.slot >= FIRST_USER;
    let editor = null;
    /** Whether there is something to save without a change of the sound. */
    let typed = alone && justAdded;
    /** The rate in the file, which TUNE does not change. */
    let fileRate = 0;
    const field = (key, control, className = "") => el("div", { className: `ui-field ${className}` }, [el("span", { className: "ui-field-label", textContent: t(key), ariaHidden: "true" }), control]);
    const heading = el("h2", { className: "ui-dialog-title", id: "cee-sf-detail-title" });
    const dialog = el("dialog", { className: "ui-dialog cee-sample-window", id: "cee-sf-detail" });
    dialog.setAttribute("aria-labelledby", heading.id);
    const hear = playButton(s);
    // Reading a sample from the Electribe takes a moment, a second press must not start it again.
    hear.onclick = async () => {
      hear.disabled = true;
      try { if (cuttable) await showSound(await entriesOf([id]), true); else await play(id); } finally { hear.disabled = false; }
    };
    detail = { id, title: heading, canvas: el("canvas", { ariaHidden: "true" }), play: hear, slot: fields.slot, note: el("div", { className: "cee-sf-note" }) };
    const sound = el("div", { className: "cee-sec" }, el("div", { className: "cee-sf-listen" }, [hear, detail.canvas]));
    const saveButton = el("button", { type: "button", className: "btn cee-primary", id: "cee-sf-detail-save", textContent: t("common.save"), disabled: !typed, onclick: () => void saveSound() });

    /** Brings the sound into the window, from `raw` as entriesOf() gives it. */
    async function showSound(raw, heard = false) {
      if (!raw || !dialog.isConnected) return;
      const { channels: all, rate, frames } = pcmOf(raw.get(id));
      const now = edits.get(id);
      const head = soundFacts(edits.entryBytes(now, raw.get(id))).record;
      const { from, to, loop } = head ? playedPart(head, { frames, channels: all.length }) : { from: 0, to: frames, loop: null };
      const channels = all.map(data => data.subarray(from, to));
      const shownRate = playedRate(rate, edits.get(id).tune);
      const job = soundJob("cee-cut-job");
      const last = () => [...document.querySelectorAll("dialog[open]")].at(-1) === dialog;
      editor = soundEditor({
        id: "cee-cut", job, values, active: last, speed: () => (rate * 2 ** (edits.get(id).tune / 12)) / shownRate,
        // A press beside the window must not throw a change away.
        onChange: () => { saveButton.disabled = !editor.dirty && !typed; dialog.toggleAttribute("data-ui-static", editor.dirty); },
      });
      fileRate = rate;
      // The loop switch beside the waveform is the other side of ONE SHOT.
      fields.shot.hidden = true;
      sound.replaceChildren(editor.node, job.node);
      menuButton.before(editor.snapButton);
      editor.show(tab);
      const finish = beginOperation("sample_editor", "open");
      const ready = await editor.load(channels, { rate: shownRate, bpm: bpmOf(edits.get(id)), loop });
      finish(ready ? "success" : "cancelled");
      if (ready && heard) editor.play();
    }
    const wav = () => toWav16(editor.channels, fileRate);
    /** Puts the changed sound in place of the old one, with the values of the sample. Returns its item. */
    function stageSound() {
      const { slot, name, category, tune, level } = edits.get(id);
      const loop = editor.loopPoint;
      const values = { oneShot: loop === null, ...(loop === null ? {} : { loop: loop * 2 * editor.channels.length }) };
      if (!editor.changed) { editRow(id, values); editor.saved(); return edits.get(id); }
      if (!addSounds([{ name, wav: wav(), bpm: editor.bpm, values: { ...(category === null ? {} : { category }), tune, level, ...values } }], { slot, replace: true }).length) return null;
      editor.saved();
      return edits.at(slot);
    }
    async function saveSound() {
      if (editor?.dirty && !stageSound()) return;
      dialog.close();
      if (alone) await saveToCatalog();
    }
    /** Closes the window; asks before a changed sound is lost. */
    async function leave() {
      if (editor?.dirty && !await window.ui?.confirm({ title: t("card.discard.title"), text: t("editor.discard"), confirmLabel: t("card.discard.confirm"), danger: true })) return false;
      dialog.close();
      return true;
    }
    const menuButton = iconButton("more", t("sampleset.menu", { name: title(s) }), { onclick: () => {
      const box = menuButton.getBoundingClientRect();
      openMenu(box.right, box.bottom, [
        [t("sampleset.replace"), async () => { const { slot } = edits.get(id); if (await leave()) await pickWavs({ slot, replace: true }); }, { disabled: s.slot < FIRST_USER }],
        [t("sampleset.saveWav"), () => (editor?.dirty ? saveFile(wav(), fileName(edits.get(id)), { type: "audio/wav", analytics: { feature: "sample_set" } }) : void saveWavs([id])), { disabled: !!s.problem }],
        ...(toStems ? [[t("stems.open"), openInStems, { disabled: !!s.problem }]] : []),
        [t("sampleset.optimize"), () => { const item = editor?.dirty ? stageSound() : edits.get(id); if (!item) return; dialog.close(); void optimize([item.id]); }, { disabled: blue || !s.editable || s.slot < FIRST_USER }],
        [t("common.remove"), () => { dialog.close(); void drop([id]); }],
      ], menuButton);
    } });
    async function openInStems() {
      const bytes = editor?.dirty ? wav() : (await entriesOf([id]))?.get(id);
      const name = `${title(edits.get(id))}.wav`;
      if (bytes && await leave()) toStems(new File([bytes], name, { type: "audio/wav" }));
    }
    menuButton.setAttribute("aria-haspopup", "menu");
    const values = el("div", { className: "cee-sec", oninput: () => { typed = true; saveButton.disabled = false; } }, [
      el("div", { className: "cee-sf-fields" }, [
        field("sampleset.col.name", fields.name, "cee-sf-field-wide"),
        field("sampleset.category", fields.category, "cee-sf-field-wide"),
        field("sampleset.col.slot", fields.slot),
        field("sampleset.col.tune", fields.tune),
        ...[["level", "sampleset.col.level"], ["shot", "sampleset.col.oneShot"]].map(([name, key]) => { fields[name].append(t(key)); return fields[name]; }),
      ]),
      s.problem ? null : el("p", { className: "muted", textContent: [format(s), seconds(s), size(s.length), ...extras(s)].join(", ") }),
    ]);
    dialog.append(el("div", { className: "ui-dialog-box" }, [
      el("header", { className: "ui-dialog-head" }, [heading, menuButton, iconButton("x", t("common.close"), { className: "btn icon ui-dialog-close", onclick: () => void leave() })]),
      el("div", { className: "ui-dialog-body" }, [
        s.problem ? null : sound,
        detail.note,
        values,
      ]),
      el("footer", { className: "ui-dialog-foot" }, [
        saveButton,
      ]),
    ]));
    dialog.addEventListener("cancel", event => {
      // Escape closes without leaving the field, so what was typed would be lost.
      document.activeElement?.blur();
      if (editor?.dirty) { event.preventDefault(); void leave(); }
    });
    dialog.addEventListener("close", () => { detail = null; editor?.end(); dialog.remove(); render(); }, { once: true });
    player.stop();
    document.body.append(dialog);
    if (window.ui?.openDialog) window.ui.openDialog(dialog); else dialog.showModal();
    showDetail();
    if (cuttable && bytesHere(s)) void showSound(new Map([[id, bytesHere(s)]]));
    else if (!s.problem) drawWave(s);
  }

  function rowMenu(s, x, y, opener) {
    openMenu(x, y, [
      [t("common.edit"), () => openDetail(s.id)],
      [t("sampleset.replace"), () => pickWavs({ slot: s.slot, replace: true }), { disabled: s.slot < FIRST_USER }],
      [t("sampleset.saveWav"), () => saveWavs([s.id]), { disabled: !!s.problem }],
      [t("sampleset.optimize"), () => optimize([s.id]), { disabled: blue || !s.editable || s.slot < FIRST_USER }],
      [t("sampleset.move"), () => { if (!rowOf(s.id).querySelector(".cee-sf-nr input").offsetParent) openDetail(s.id, "values"); (detail?.slot ?? rowOf(s.id).querySelector(".cee-sf-nr input")).select(); }, { disabled: !s.editable }],
      [t("common.remove"), () => void drop([s.id])],
    ], opener);
  }

  /** The grip of a row, dragged with mouse, pen or finger onto another slot; near the edge of the window the page scrolls along. */
  function gripOf(id) {
    const grip = el("span", { className: "cee-sf-grip", title: t("sampleset.drag") }, icon("grip"));
    grip.addEventListener("pointerdown", e => {
      if (busy || e.button) return;
      e.preventDefault();
      grip.setPointerCapture?.(e.pointerId);
      const row = grip.closest("tr");
      row.classList.add("cee-sf-dragging");
      let over = null;
      let point = e;
      let frame = 0;
      const mark = () => {
        const next = document.elementFromPoint(point.clientX, point.clientY)?.closest(".cee-sf-table tbody tr[data-slot]");
        if (next === over) return;
        over?.classList.remove("cee-sf-drop");
        over = next && next !== row ? next : null;
        over?.classList.add("cee-sf-drop");
      };
      const scroll = () => {
        const edge = innerHeight / 8;
        const by = point.clientY < edge ? point.clientY - edge : Math.max(0, point.clientY - innerHeight + edge);
        if (by) { window.scrollBy(0, by / 4); mark(); }
        frame = requestAnimationFrame(scroll);
      };
      const move = ev => { point = ev; mark(); };
      const end = ev => {
        cancelAnimationFrame(frame);
        for (const type of ["pointermove", "pointerup", "pointercancel"]) grip.removeEventListener(type, type === "pointermove" ? move : end);
        row.classList.remove("cee-sf-dragging");
        over?.classList.remove("cee-sf-drop");
        if (ev.type === "pointerup" && over) moveTo(id, Number(over.dataset.slot));
      };
      grip.addEventListener("pointermove", move);
      grip.addEventListener("pointerup", end);
      grip.addEventListener("pointercancel", end);
      frame = requestAnimationFrame(scroll);
    });
    return grip;
  }

  /** The controls for the values of a sample, for its row and its window. */
  function fieldsOf(s, skip) {
    const { id } = s;
    const off = busy || !s.editable;
    const name = title(s);
        const check = (key, field) => touchable(labelled(el("input", { type: "checkbox", checked: s[field], disabled: off, onchange: e => editRow(id, { [field]: e.target.checked }, skip) }), `${t(key)}, ${name}`));
    const slot = labelled(el("input", { type: "number", className: "input", min: FIRST_USER + 1, max: LAST_USER + 1, step: 1, value: String(s.slot + 1), disabled: off, onchange: e => moveTo(id, e.target.valueAsNumber - 1) }), `${t("sampleset.col.slot")}, ${name}`);
    const nameField = labelled(el("input", { type: "text", className: "input", maxLength: NAME_MAX, value: s.name, placeholder: t("sampleset.noName"), spellcheck: false, autocomplete: "off", disabled: off, onchange: e => { e.target.value = cleanSampleName(e.target.value) || edits.get(id).name; editRow(id, { name: e.target.value }, skip); } }), `${t("sampleset.col.name")}, ${name}`);
    const known = s.category >= FIRST_CATEGORY && s.category < CATEGORIES.length;
    const category = labelled(el("select", { className: "select", disabled: off, onchange: e => editRow(id, { category: Number(e.target.value) }, skip) }, [
      known ? null : el("option", { value: String(s.category), textContent: CATEGORIES[s.category] ?? String(s.category ?? "") }),
      ...CATEGORIES.map((text, i) => el("option", { value: String(i), textContent: text })).slice(FIRST_CATEGORY),
    ]), `${t("sampleset.category")}, ${name}`);
    category.value = String(s.category);
    const tune = labelled(el("input", { type: "number", className: "input", min: -TUNE_MAX, max: TUNE_MAX, step: 1, value: String(s.tune), disabled: off, onchange: e => {
      const value = Math.max(-TUNE_MAX, Math.min(TUNE_MAX, Math.round(e.target.valueAsNumber) || 0));
      e.target.value = String(value);
      editRow(id, { tune: value }, skip);
    } }), `${t("sampleset.col.tune")}, ${name}`);
    return { slot, name: nameField, category, tune, level: check("sampleset.col.level", "level"), shot: check("sampleset.col.oneShot", "oneShot") };
  }

  function playButton(s) {
    const button = iconButton(playing === s.id ? "stop" : "play", t(playing === s.id ? "sampleset.stop" : "sampleset.play", { name: title(s) }), { disabled: busy || !!s.problem, onclick: () => play(s.id) });
    button.classList.add("cee-sf-play");
    return button;
  }

  function sampleRow(s, skip) {
    const { id } = s;
    const off = busy || !s.editable;
    const name = title(s);
    const fields = fieldsOf(s, skip);
    const select = labelled(el("input", { type: "checkbox", checked: selected.has(id), disabled: off, onchange: e => setSelected(id, e.target.checked) }), t("sampleset.select", { name }));
    const menuButton = iconButton("more", t("sampleset.menu", { name }), { disabled: busy });
    menuButton.setAttribute("aria-haspopup", "menu");
    menuButton.addEventListener("click", () => { const box = menuButton.getBoundingClientRect(); rowMenu(s, box.right, box.bottom, menuButton); });
    const open = el("button", { type: "button", className: "cee-sf-title" }, [
      el("span", { className: "cee-sf-title-name", textContent: name }),
      el("span", { className: "cee-sf-brief", textContent: brief(s) }),
    ]);
    open.setAttribute("aria-haspopup", "dialog");
    const canvas = el("canvas", { onclick: () => { if (!busy) openDetail(id); } });
    canvas.setAttribute("aria-hidden", "true");
    const row = line("cee-sf-row", [
      cell("pick", [off ? null : gripOf(id), touchable(select)]),
      cell("hear", playButton(s)),
      cell("wave", canvas),
      cell("nr", [fields.slot, el("span", { className: "cee-sf-nr-text", textContent: String(s.slot + 1) })]),
      cell("name", [fields.name, open, el("div", { className: "cee-sf-note" }, noteOf(s, skip))]),
      cell("category", fields.category, "sampleset.category"),
      cell("tune", fields.tune, "sampleset.col.tune"),
      cell("level", fields.level, "sampleset.col.level"),
      cell("shot", fields.shot, "sampleset.col.oneShot"),
      cell("format", s.problem ? null : [el("span", { textContent: format(s) }), el("span", { textContent: `${seconds(s)}, ${size(s.length)}` }), extras(s).length ? el("span", { textContent: extras(s).join(", ") }) : null]),
      cell("menu-cell", menuButton),
    ]);
    pressable(row, {
      busy: () => busy, picking: () => selected.size > 0, open: () => openDetail(id),
      toggle: () => { if (!busy && s.editable) setSelected(id, !selected.has(id)); },
      menu: (x, y) => rowMenu(s, x, y, menuButton),
    });
    row.dataset.id = String(id);
    row.dataset.slot = String(s.slot);
    row.dataset.state = s.problem ? "problem" : edits.state(s);
    row.toggleAttribute("data-selected", selected.has(id));
    return row;
  }

  /** A free slot: a drop target for samples and WAVs, its button picks WAVs for it. */
  function freeRow(slot) {
    const row = line("cee-sf-free", [
      cell("hear", iconButton("plus", t("sampleset.free.add", { slot: slot + 1 }), { disabled: busy, onclick: () => pickWavs({ slot }) })),
      cell("nr", String(slot + 1)),
      cell("name", t("sampleset.free")),
    ]);
    row.dataset.slot = String(slot);
    row.addEventListener("click", e => { if (!busy && !e.target.closest("button")) pickWavs({ slot }); });
    return row;
  }

  function freeRows(from, to) {
    const count = to - from + 1;
    if (count <= SHORT_GAP || openGaps.has(from)) return Array.from({ length: count }, (_, i) => freeRow(from + i));
    const gap = line("cee-sf-gap", cell("gap-cell", el("button", { type: "button", className: "btn sm", textContent: t("sampleset.free.more", { from: from + 3, to: to + 1 }), onclick: () => { openGaps.add(from); render(); } })));
    return [freeRow(from), freeRow(from + 1), gap];
  }

  function render() {
    const load = renderHead();
    table.hidden = !parsed;
    none.hidden = true;
    watch(titleHere());
    if (!parsed) { body.replaceChildren(); return; }
    selected = new Set([...selected].filter(edits.get));
    const matches = visible();
    const list = matches.slice(0, shown);
    const plain = sort.value === "slot" && !search.value.trim() && categoryFilter.value === "" && (usedFilter.hidden || usedFilter.value === "");
    const focus = body.contains(document.activeElement) ? { id: document.activeElement.closest("tr").dataset.id, cell: document.activeElement.closest("td").cellIndex } : null;
    const rows = [];
    let next = FIRST_USER;
    for (const s of list) {
      if (plain && s.slot > next) rows.push(...freeRows(next, s.slot - 1));
      rows.push(sampleRow(s, s.problem ? undefined : load?.skip.get(s.slot)));
      next = Math.max(next, s.slot + 1);
    }
    if (list.length < matches.length) {
      more.textContent = t("sampleset.more", { count: matches.length - list.length });
      rows.push(line("cee-sf-gap", cell("gap-cell", more)));
      next = Math.max(next, matches.at(-1).slot + 1);
    }
    if (plain && next <= LAST_USER) rows.push(...freeRows(next, LAST_USER));
    body.replaceChildren(...rows);
    if (focus?.id) rowOf(focus.id)?.cells[focus.cell] && [...rowOf(focus.id).cells[focus.cell].querySelectorAll("input, select, button")].find(n => n.offsetParent)?.focus({ preventScroll: true });
    none.hidden = plain || matches.length > 0;
    table.hidden = !rows.length;
    all.checked = selected.size > 0 && selected.size === matches.filter(s => s.editable).length;
    listed = list.filter(s => !s.problem);
    drawWaves(listed);
  }

  function show(header, file) {
    player.stop();
    base = header;
    parsed = file;
    edits = sampleEdits(header, file);
    newest = source === "catalog" ? lastAdded(catalog.samples) : new Set();
    selected = new Set();
    openGaps = new Set();
    shown = PAGE;
    render();
  }

  const titleHere = () => (source === "catalog" ? catalog.name : source === "card" ? copy.path.split("/").at(-1) : source === "device" ? "Electribe" : null);
  /** Whether the open list can go; asks before staged changes are lost. */
  const canGo = async () => !busy && (!edits?.dirty() || !!await window.ui?.confirm({ title: t("card.discard.title"), text: t(source === "catalog" ? "editor.discard" : "card.discard.text"), confirmLabel: t("card.discard.confirm"), danger: true }));
  function close() {
    player.stop();
    source = catalog = copy = base = parsed = edits = null;
    selected = new Set();
    clearFilters();
    render();
  }

  async function openCatalog(id) {
    try {
      const [list, facts, bytes] = await Promise.all([catalogs.list(), catalogs.facts(), catalogs.read(id)]);
      const next = list.find(c => c.id === id);
      const file = parseSampleFile(bytes);
      const names = new Map(next.samples.map(s => [s.slot, s.audio]));
      for (const sample of file.samples) if (!sample.problem && facts.has(names.get(sample.slot))) known.set(sample, facts.get(names.get(sample.slot)));
      source = "catalog";
      catalog = next;
      copy = null;
      show(bytes, file);
    } catch (e) { toast(e?.message ?? String(e), "error"); }
  }
  catalogs.listen(async () => {
    if (source !== "catalog" || busy || edits.dirty()) return;
    if ((await catalogs.list()).some(c => c.id === catalog?.id)) await openCatalog(catalog.id);
    else if (source === "catalog") close();
  });

  /** A sound of the editor, into the open list. */
  function addSound({ name, wav, bpm }) {
    if (addSounds([{ name, wav, bpm }]).length) render();
  }

  /** The progress of a running job in the page: its phase and how far it is; `cancel` adds a button that stops it. */
  function progress(name, cancel) {
    job.hidden = false;
    const bar = el("div", { className: "ui-progress", role: "progressbar" }, [el("span", { className: "ui-progress-bar" })]);
    bar.setAttribute("aria-valuemin", "0");
    bar.setAttribute("aria-valuemax", "100");
    const meta = el("span", { className: "ui-job-meta" });
    const stop = cancel ? el("div", { className: "ui-job-actions" }, el("button", { type: "button", className: "btn", id: "cee-sf-cancel", textContent: t("common.cancel"), onclick: cancel })) : null;
    job.replaceChildren(el("div", { className: "ui-job-head" }, [el("span", { className: "ui-job-name", textContent: name }), stop]), bar, meta);
    return {
      step(phase, done, total) { window.ui?.setProgress(bar, total ? Math.round((done / total) * 100) : 0, name); meta.textContent = phase; },
      end() { job.hidden = true; job.replaceChildren(); },
    };
  }

  /**
   * Runs `work` with the buttons held; a thrown error becomes a toast, a cancel through `stop` a short note. The session is
   * reserved meanwhile: the sidebar's LED and display reads keep away, and one that is running is waited for instead of refusing.
   */
  async function busyWith(name, work, stop) {
    busy = true;
    render();
    const release = source === "catalog" ? () => {} : session()?.reserve({ wait: true }) ?? (() => {});
    const p = progress(name, stop && (() => stop.abort()));
    try { return await work(p); }
    catch (e) {
      if (stop?.signal.aborted) return undefined;
      toast(e instanceof SampleFileError || e instanceof SwapInterrupted ? e.message : `${name}: ${e.message}`, "error");
      return undefined;
    } finally {
      release();
      p.end();
      busy = false;
      render();
    }
  }

  /** Reads the list from the Electribe. A temp file of an interrupted swap is dealt with first. */
  async function loadFromDevice() {
    const s = session();
    if (!s) return;
    await busyWith(t("sampleset.device.reading"), async p => {
      const got = await openDeviceSamples(s, p.step, toast);
      show(got.header, got.parsed);
      toast(t("sampleset.device.read.done", { count: parsed.samples.length }), "ok");
    });
    if (!parsed) close();
  }

  async function openDevice() {
    if (!session() || !await canGo()) return;
    close();
    source = "device";
    await loadFromDevice();
  }

  async function saveToCatalog() {
    const { id } = catalog;
    const bpm = new Map(edits.items.filter(i => i.bpm).map(i => [i.slot, i.bpm]));
    const ok = await busyWith(t("catalogs.saving"), async p => {
      const moves = edits.patternMoves(played().keys());
      const patterns = moves.size ? movedPatterns(catalog.patterns.name, await catalogs.patternsOf(id), moves) : undefined;
      await catalogs.store({ id, patterns }, applyPlan(base, edits.plan()), { step: p.step, bpm });
      return true;
    });
    if (ok) await openCatalog(id);
    return !!ok;
  }
  /** What is in the list is what is written, so open changes are saved first. */
  async function writeCatalog() {
    player.stop();
    if (edits.dirty() && !await saveToCatalog()) return;
    await write(catalog);
  }
  async function saveAsFile() {
    if (source === "device") { await downloadFromDevice(); return; }
    saveFile(edits.dirty() ? applyPlan(base, edits.plan()) : base, "e2sSample.all", { analytics: { feature: "sample_set" }, note: restart() });
  }

  /** The whole sample file of the card as a file on the computer, checked block by block and as a whole before it is saved. */
  async function downloadFromDevice() {
    const s = session();
    if (!s) return;
    const stop = new AbortController();
    const got = await busyWith(t("sampleset.device.downloading"), p => downloadDeviceSamples(s, (done, total) => p.step(t("sampleset.device.downloadStep", { done: size(done), total: size(total) }), done, total), stop.signal), stop);
    if (got === null) { toast(t("sampleset.device.downloadNone"), "info"); return; }
    if (!got) return;
    const broken = got.parsed.samples.filter(x => x.problem).length;
    if (broken) toast(t("sampleset.device.downloadProblems", { count: broken }), "warn");
    saveFile(got.bytes, "e2sSample.all", { analytics: { feature: "sample_set" } });
  }

  async function saveToDevice() {
    const s = session();
    if (!s) { toast(messageText("sampleset.device.gone"), "error"); return; }
    const plan = edits.plan();
    const rebuild = needsCompaction(parsed, plan);
    const finish = beginTransfer({ feature: "sample_set", route: "usb" });
    const yes = await window.ui?.confirm({
      title: t("sampleset.device.confirm.title"),
      text: t("sampleset.device.confirm.text", { ...edits.counts(), rebuild: rebuild ? t("sampleset.device.confirm.rebuild") : "", restart: restart() }),
      confirmLabel: t("sampleset.device.confirm.label"),
    });
    if (!yes) { finish("cancelled"); return; }
    let outdated = false;
    const ok = await busyWith(t("sampleset.device.write"), async p => {
      try { await writeDeviceSamples(s, parsed, plan, p.step); }
      catch (e) { outdated = e instanceof SamplesChanged; throw e; }
      return true;
    });
    finish(ok ? "success" : "error");
    if (ok) {
      toast(t("sampleset.device.written", { restart: restart() }), "ok");
      await loadFromDevice();
    } else if (session() && !outdated) await loadFromDevice();
  }

  /** Writes the changed copy back to its place on the card. */
  async function saveToCard() {
    const to = copy;
    if (!to.mounted && !session()) { toast(messageText("sampleset.device.gone"), "error"); return; }
    const out = applyPlan(base, edits.plan());
    if (!(await window.ui?.confirm({ title: t("card.changed.title", { name: to.path }), text: t("card.replace.text"), confirmLabel: t("sampleset.device.confirm.label") }))) return;
    const stop = new AbortController();
    const ok = await busyWith(t("sampleset.device.write"), async p => {
      await to.write(session(), out, (done, total) => p.step(t("card.step", { done: size(done), total: size(total) }), done, total), stop.signal);
      return true;
    }, stop);
    if (!ok) return;
    showCopy(out, to);
    toast(t("card.written", { name: to.path }), "ok");
  }

  function showCopy(bytes, from) {
    const file = parseSampleFile(bytes);
    source = "card";
    catalog = null;
    copy = from;
    show(bytes, file);
  }

  /**
   * Shows a sample file of the card: `from` is a copy, null the file the device reads. Asks before changes to another file are lost.
   * @returns {Promise<boolean>} whether this page has something to show for it
   */
  async function openFromCard(from) {
    if (busy) return true;
    if (edits?.dirty() && (from ? copy?.path === from.path : source === "device")) return true;
    if (!from) { await openDevice(); return source === "device"; }
    if (!await canGo()) return false;
    const bytes = await from.read();
    if (!bytes) return false;
    try { showCopy(bytes, from); }
    catch (e) { toast(e instanceof SampleFileError ? e.message : messageText("sampleset.unreadable", { error: e.message }), "error"); return false; }
    return true;
  }

  wavs.addEventListener("change", () => {
    const files = [...(wavs.files ?? [])];
    wavs.value = "";
    addFiles(files, wavTarget);
    wavTarget = null;
  });

  // Files dropped on the list: on a free slot from there on, on a sample or beside the rows on the first free slots.
  const dropRow = e => e.target.closest?.(".cee-sf-free");
  let dropping = null;
  const markDrop = row => { dropping?.classList.remove("cee-sf-drop"); dropping = row; row?.classList.add("cee-sf-drop"); };
  table.addEventListener("dragover", e => {
    if (busy || !e.dataTransfer?.types.includes("Files")) return;
    e.preventDefault();
    markDrop(dropRow(e));
  });
  table.addEventListener("dragleave", e => { if (!table.contains(e.relatedTarget)) markDrop(null); });
  table.addEventListener("drop", e => {
    if (busy || !e.dataTransfer?.files.length) return;
    e.preventDefault();
    const slot = dropRow(e)?.dataset.slot;
    markDrop(null);
    const files = [...e.dataTransfer.files];
    if (files.every(file => /\.wav$/i.test(file.name))) void addFiles(files, slot && { slot: Number(slot) });
    else void addMore({ files });
  });

  save.addEventListener("click", () => {
    if (source === "device") void saveToDevice();
    else if (source === "card") void saveToCard();
    else void saveToCatalog();
  });
  /** A connected Electribe says which one it is: the blue's search reply carries model 0x23. */
  let attached = null;
  const sessionChanged = () => {
    const connected = session()?.device?.model === BLUE_MODEL;
    if (attached === !!session() && connected === blue) return;
    attached = !!session();
    if (connected !== blue) {
      blue = connected;
      edits?.setOptimizing(!blue);
    }
    render();
  };
  sessionChanged();
  const shows = at => (at === null ? source === "device" : source === "card" && copy.root === at);
  return {
    sessionChanged, openCatalog, openDevice, openFromCard, addSound,
    /** `watcher` is told the name of what is open after every change, null when nothing is. */
    watch(watcher) { watch = watcher; },
    /** Closes the list, after a question when changes are open. */
    async leave() { if (await canGo()) close(); },
    /** Whether this catalog is open with changes, so that a new sound belongs into the list. */
    holds: id => source === "catalog" && catalog.id === id && (busy || edits.dirty()),
    /** Whether changes to the sample file of this card (`root`, null for the connected Electribe) wait here to be written. */
    pending: at => shows(at) && !!edits?.dirty(),
    /** The file of this card was written by another page; `state` is what it holds now. */
    written(at, { header, parsed: now }) { if (shows(at)) show(header, now); },
  };
}
