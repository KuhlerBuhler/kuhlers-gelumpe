/**
 * The Samples page: the samples of KORG/<folder>/Sample/e2sSample.all as a table, one row per slot. The file comes from a card reader or
 * from the connected Electribe over USB (src/usb-sample-file.mjs). Changes are staged (src/sample-edits.mjs) and written in one go.
 */
import { beginTransfer } from "./analytics-transfer.mjs";
import { el } from "./fields.mjs";
import { icon } from "./icons.mjs";
import { stateText } from "./state.mjs";
import { toastFor } from "./toast.mjs";
import { saveFile } from "./save-file.mjs";
import { parseSampleFile, applyPlan, cleanSampleName, blueLoad, SampleFileError, FIRST_USER, LAST_USER, BLUE_MAX, SAMPLE_MAX, TUNE_MAX, NAME_MAX } from "../../src/sample-file.mjs";
import { sampleEdits, itemFromWav } from "../../src/sample-edits.mjs";
import { readDeviceSamples, readDeviceEntry, downloadDeviceSamples, writeDeviceChange, needsCompaction, inspectTemp, finishTemp, discardTemp, SwapInterrupted, SamplesChanged } from "../../src/usb-sample-file.mjs";
import { CATEGORIES } from "../../src/samples.mjs";
import { zipFiles } from "../../src/zip.mjs";
import { t, tNodes } from "./i18n.mjs";
import { dropzoneClear } from "./dropzone-clear.mjs";
import { number } from "../../src/text.mjs";
import { peaksOf, samplePlayer } from "./sample-audio.mjs";
/** An error of this page opens Blechy at its topic (data/rescue.mjs). */
const toast = toastFor("h:wavs");

const restart = () => t("sampleset.restart");

const size = bytes => (bytes >= 1048576 ? `${number(Number((bytes / 1048576).toFixed(1)), { useGrouping: false, minimumFractionDigits: 1, maximumFractionDigits: 1 })} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`);
const seconds = s => `${s.frames && s.rate ? number(Number((s.frames / s.rate).toFixed(2)), { useGrouping: false, minimumFractionDigits: 2, maximumFractionDigits: 2 }) : "0"} s`;
/** The blue Electribe 2 (model byte 0x23 in the search reply) loads less of the same file than the red (blueLoad). */
const BLUE_MODEL = 0x23;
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
/** How long a press on a row has to stay, and how far it may move meanwhile, to pick the sample. */
const HOLD_MS = 450;
const HOLD_SLOP = 10;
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

/** The menu of a row, at the button or the pointer; it closes on a choice, a press elsewhere, Escape and scrolling. */
function openMenu(x, y, entries, opener) {
  document.querySelector(".cee-sf-menu")?.dispatchEvent(new Event("close"));
  const own = new AbortController();
  const menu = el("div", { className: "cee-sf-menu", role: "menu", popover: "manual" }, entries.map(([label, act, props]) => el("button", { type: "button", role: "menuitem", textContent: label, onclick: () => { close(true); act(); }, ...props })));
  const close = refocus => { own.abort(); menu.remove(); if (refocus) opener.focus({ preventScroll: true }); };
  const buttons = [...menu.children];
  menu.addEventListener("close", () => close(false));
  menu.addEventListener("keydown", e => {
    const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (step) {
      e.preventDefault();
      const active = buttons.filter(b => !b.disabled);
      active[(active.indexOf(document.activeElement) + step + active.length) % active.length].focus();
    } else if (e.key === "Escape" || e.key === "Tab") { e.preventDefault(); close(true); }
  });
  document.addEventListener("pointerdown", e => { if (!menu.contains(e.target)) close(false); }, { capture: true, signal: own.signal });
  // The event of a scroll that was over before the menu opened can come after it.
  const top = opener.getBoundingClientRect().top;
  window.addEventListener("scroll", () => { if (opener.getBoundingClientRect().top !== top) close(false); }, { capture: true, signal: own.signal });
  document.body.append(menu);
  // In the top layer, above the toasts.
  menu.showPopover();
  menu.style.left = `${Math.max(0, Math.min(x, innerWidth - menu.offsetWidth))}px`;
  menu.style.top = `${y + menu.offsetHeight > innerHeight ? Math.max(0, y - menu.offsetHeight) : y}px`;
  buttons.find(b => !b.disabled)?.focus({ preventScroll: true });
}

export function samplesFilePage(root, { device = null } = {}) {
  let source = "file";               // "file" on the computer, "device" the one the Electribe reads, "card" a copy of it on the card
  let copy = null;                   // that copy: { path, read, write }
  let busy = false;
  let base = null;
  let parsed = null;
  /** Loops that came while no file was open. */
  const waiting = [];
  /** The staged changes to `parsed`. */
  let edits = null;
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

  const pick = el("input", { type: "file", className: "ui-dropzone-input", id: "cee-sf-file", accept: ".all,.ALL" });
  const zone = el("label", { className: "ui-dropzone" }, [
    pick,
    el("span", { className: "ui-dropzone-title" }, [el("span", { className: "ui-dropzone-drag", textContent: t("sampleset.drop.drag") }), t("common.pick")]),
    el("span", { className: "ui-dropzone-hint", textContent: t("sampleset.drop.hint") }),
    el("span", { className: "ui-dropzone-files" }),
  ]);
  const pickZone = el("div", {}, zone);
  dropzoneClear(pick);
  const intro = el("p", { className: "cee-sf-intro" }, [
    ...tNodes("sampleset.intro", { path: el("code", { textContent: "KORG/…/Sample/e2sSample.all" }), restart: restart() }),
  ]);
  const fromDevice = el("button", { type: "button", className: "btn cee-primary", id: "cee-sf-device", textContent: t("sampleset.device.read"), disabled: true, onclick: () => loadFromDevice() });
  const openFile = el("button", { type: "button", className: "btn", id: "cee-sf-open", textContent: t("sampleset.open"), onclick: () => pick.click() });
  const download = el("button", { type: "button", className: "btn", id: "cee-sf-download", textContent: t("sampleset.device.download"), disabled: true, onclick: () => downloadFromDevice() });
  const entryOf = b => [b.textContent, () => b.click(), { disabled: b.disabled }];
  // On a phone the page's rarer actions are in this menu, the stylesheet hides their buttons.
  const pageMenu = iconButton("more", t("sampleset.actions"), { id: "cee-sf-page-menu", onclick: () => {
    const box = pageMenu.getBoundingClientRect();
    openMenu(box.right, box.bottom, [
      ...[openFile, ...(session() ? [download] : [])].map(entryOf),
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
  const pickWavs = target => { wavTarget = target; wavs.multiple = !target.replace; wavs.click(); };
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
  const batch = el("div", { className: "cee-sf-batch", id: "cee-sf-batch", hidden: true }, [
    batchCount, batchCategory, batchOptimize,
    el("button", { type: "button", className: "btn sm", textContent: t("sampleset.saveWav"), onclick: () => saveWavs([...selected]) }),
    el("button", { type: "button", className: "btn sm danger", textContent: t("common.remove"), onclick: () => { edits.remove([...selected]); selected.clear(); render(); } }),
    iconButton("x", t("sampleset.select.none"), { onclick: () => { selected.clear(); render(); } }),
  ]);
  const filters = iconButton("slidersHorizontal", t("sampleset.filters"), { id: "cee-sf-filters", onclick: () => { filters.setAttribute("aria-expanded", String(filters.getAttribute("aria-expanded") !== "true")); } });
  filters.setAttribute("aria-expanded", "false");
  const changes = el("div", { className: "cee-sf-tool-row cee-sf-changes" }, [el("span", { className: "cee-sf-undo" }, [undo, redo]), el("span", { className: "cee-sf-push" }), reset, save]);
  const tools = el("div", { className: "cee-sf-tools" }, [
    changes,
    el("div", { className: "cee-sf-tool-row" }, [search, filters, categoryFilter, sort]),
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

  root.replaceChildren(el("div", { className: "actions" }, [fromDevice, openFile, download, pageMenu]), pickZone, intro, job, room, tools, wavs, table, none);

  /**
   * Adds WAVs from `slot` on (the first free user slot without one), each on the next free slot; `replace` puts the first one on `slot`
   * whatever is there. True when at least one went in.
   */
  function addWavs(files, { slot = FIRST_USER, replace = false } = {}) {
    const taken = edits.taken();
    if (replace) taken.delete(slot);
    const items = [];
    for (const { wav, name } of files) {
      let to = slot;
      while (taken.has(to)) to++;
      if (to > LAST_USER) { toast(t("sampleset.full", { first: slot + 1, last: LAST_USER + 1 }), "error"); break; }
      try {
        const item = itemFromWav(wav, to, cleanSampleName(name.replace(/\.wav$/i, "")) || `Sample${to + 1}`);
        items.push(item);
        taken.add(to);
      } catch (e) {
        toast(t("sampleset.rejected", { name, error: e.message }), "error");
      }
    }
    if (items.length) edits.put(items);
    return items.length > 0;
  }

  async function addFiles(files, target) {
    const read = [];
    for (const file of files) read.push({ wav: new Uint8Array(await file.arrayBuffer()), name: file.name });
    if (addWavs(read, target ?? {})) render();
  }

  /** Runs `show` once the pointer is up: leaving a field for a button stages the field between press and release, and a redraw then moves the button away. */
  let pressed = false;
  root.addEventListener("pointerdown", () => { pressed = true; }, true);
  for (const type of ["pointerup", "pointercancel"]) window.addEventListener(type, () => { pressed = false; }, true);
  const afterPress = show => (pressed ? window.addEventListener("pointerup", () => setTimeout(show), { once: true }) : show());

  /** Puts a sample on another slot, or swaps two; says why when the slot does not take it. */
  function moveTo(id, slot) {
    const from = edits.get(id).slot;
    const result = Number.isInteger(slot) ? edits.move(id, slot) : "range";
    if (result === "range") toast(t("sampleset.move.slot", { first: FIRST_USER + 1, last: LAST_USER + 1 }), "error");
    if (result === "taken") toast(t("samplefile.slotTaken", { slot: slot + 1 }), "error");
    if (result === "moved") toast(t("sampleset.moved.patterns", { from: from + 1, to: slot + 1 }), "info");
    if (result === "swapped") toast(t("sampleset.swapped.patterns", { a: from + 1, b: slot + 1 }), "info");
    showDetail();
    afterPress(render);
  }

  /** Puts samples from below the user slots on the first free ones. */
  function moveUp(ids) {
    const from = edits.get(ids[0]).slot;
    const moved = edits.moveToFree(ids);
    if (moved < ids.length) toast(t("sampleset.full", { first: FIRST_USER + 1, last: LAST_USER + 1 }), "error");
    else if (moved === 1) toast(t("sampleset.moved.patterns", { from: from + 1, to: edits.get(ids[0]).slot + 1 }), "info");
    else toast(t("sampleset.moved.many"), "info");
    render();
  }

  /** The bytes of the entries of `ids` by id, read from the card where they are not here yet; null when that was stopped or failed. */
  async function entriesOf(ids) {
    const items = ids.map(edits.get);
    const missing = source === "device" ? items.filter(i => i.entry && !loaded.has(i.entry)) : [];
    if (missing.length) {
      const s = session();
      if (!s) { toast(t("sampleset.device.gone"), "error"); return null; }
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
    } catch (e) { toast(t("sampleset.playFailed", { error: e.message }), "error"); }
  }

  async function saveWavs(ids) {
    const raw = await entriesOf(ids);
    if (!raw) return;
    const files = ids.map(edits.get).map(i => ({ name: fileName(i), bytes: edits.entryBytes(i, raw.get(i.id)) }));
    const analytics = { feature: "sample_set" };
    if (files.length === 1) saveFile(files[0].bytes, files[0].name, { type: "audio/wav", analytics });
    else saveFile(zipFiles(files), "e2s-samples.zip", { type: "application/zip", analytics });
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
      } catch (e) { toast(t("sampleset.rejected", { name: title(i), error: e.message }), "error"); }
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
      const bytes = bytesHere(item);
      if (bytes) peaks.set(key, peaksOf(bytes));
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
    const query = search.value.trim().toLowerCase();
    const category = categoryFilter.value;
    return edits.items.filter(s => (!query || s.name.toLowerCase().includes(query) || String(s.slot + 1).includes(query)) && (category === "" || s.category === Number(category))).sort(SORTS[sort.value]);
  }

  /** The summary, the memory bar and the buttons. */
  function renderHead() {
    openFile.hidden = pageMenu.hidden = !parsed;
    pageMenu.disabled = busy;
    root.toggleAttribute("data-attached", !!session());
    pickZone.hidden = intro.hidden = !!parsed;
    room.hidden = tools.hidden = !parsed;
    fromDevice.disabled = busy || !session();
    download.hidden = !session();
    download.disabled = busy;
    pick.disabled = openFile.disabled = busy;
    wavs.disabled = !parsed || busy;
    if (!parsed) { batch.hidden = true; return null; }
    const dirty = edits.dirty();
    save.textContent = source === "file" ? t("common.save") : t("sampleset.device.write");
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
  const brief = s => (s.problem ? "" : [CATEGORIES[s.category], seconds(s), size(s.length)].filter(Boolean).join(", "));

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

  /** A press that stays on a row picks it; while samples are picked a tap picks too, else it opens the sample. */
  function pressable(row, s) {
    const control = "input, select, label, canvas, .cee-sf-grip, button:not(.cee-sf-title)";
    let timer = 0;
    let held = false;
    let touch = false;
    let start = null;
    const cancel = () => { clearTimeout(timer); timer = 0; };
    const toggle = () => { if (!busy && s.editable) setSelected(s.id, !selected.has(s.id)); };
    const hold = () => { cancel(); held = true; toggle(); navigator.vibrate?.(10); };
    row.addEventListener("pointerdown", e => {
      cancel();
      held = false;
      touch = e.pointerType !== "mouse";
      if (e.button || !e.isPrimary || e.target.closest(control)) return;
      start = e;
      timer = setTimeout(hold, HOLD_MS);
    });
    row.addEventListener("pointermove", e => { if (timer && Math.hypot(e.clientX - start.clientX, e.clientY - start.clientY) > HOLD_SLOP) cancel(); });
    for (const type of ["pointerup", "pointercancel", "pointerleave"]) row.addEventListener(type, cancel);
    row.addEventListener("click", e => {
      // The path, not the target: the play button has already swapped its icon, so the target may be out of the page.
      if (busy || held || e.composedPath().some(n => n.matches?.(control))) return;
      if (selected.size) toggle(); else openDetail(s.id);
    });
    row.addEventListener("contextmenu", e => {
      if (busy || e.target.closest("input, select")) return;
      e.preventDefault();
      // Android reports a long touch as a context menu, sometimes before the timer ends.
      if (touch) { if (timer) hold(); return; }
      rowMenu(s, e.clientX, e.clientY, row.querySelector(".cee-sf-menu-cell button"));
    });
  }

  /** Brings the open window up to date with its sample. */
  function showDetail() {
    const s = detail && edits.get(detail.id);
    if (!s) return;
    detail.title.textContent = title(s);
    detail.slot.value = String(s.slot + 1);
    detail.note.replaceChildren(...[noteOf(s, blue && !s.problem ? blueLoad(edits.items).skip.get(s.slot) : undefined)].filter(Boolean));
  }

  /** All values of one sample in a window; they are staged at once like in the table. */
  function openDetail(id) {
    const s = edits.get(id);
    const fields = fieldsOf(s);
    const field = (key, control, className = "") => el("div", { className: `ui-field ${className}` }, [el("span", { className: "ui-field-label", textContent: t(key), ariaHidden: "true" }), control]);
    const heading = el("h2", { className: "ui-dialog-title", id: "cee-sf-detail-title" });
    const dialog = el("dialog", { className: "ui-dialog", id: "cee-sf-detail" });
    dialog.setAttribute("aria-labelledby", heading.id);
    const leave = act => () => { dialog.close(); act(); };
    const action = (key, act, props) => el("button", { type: "button", className: "btn", textContent: t(key), onclick: leave(act), ...props });
    const hear = playButton(s);
    // Reading a sample from the Electribe takes a moment, a second press must not start it again.
    hear.onclick = async () => { hear.disabled = true; try { await play(id); } finally { hear.disabled = false; } };
    detail = { id, title: heading, canvas: el("canvas", { ariaHidden: "true" }), play: hear, slot: fields.slot, note: el("div", { className: "cee-sf-note" }) };
    dialog.append(el("div", { className: "ui-dialog-box" }, [
      el("header", { className: "ui-dialog-head" }, heading),
      el("div", { className: "ui-dialog-body" }, [
        s.problem ? null : el("div", { className: "cee-sf-listen" }, [hear, detail.canvas]),
        detail.note,
        el("div", { className: "cee-sf-fields" }, [
          field("sampleset.col.name", fields.name, "cee-sf-field-wide"),
          field("sampleset.category", fields.category, "cee-sf-field-wide"),
          field("sampleset.col.slot", fields.slot),
          field("sampleset.col.tune", fields.tune),
          ...[["level", "sampleset.col.level"], ["shot", "sampleset.col.oneShot"]].map(([name, key]) => { fields[name].append(t(key)); return fields[name]; }),
        ]),
        s.problem ? null : el("p", { className: "muted", textContent: [format(s), seconds(s), size(s.length)].join(", ") }),
        el("div", { className: "actions" }, [
          action("sampleset.replace", () => pickWavs({ slot: edits.get(id).slot, replace: true }), { disabled: s.slot < FIRST_USER }),
          action("sampleset.saveWav", () => saveWavs([id]), { disabled: !!s.problem }),
          blue ? null : action("sampleset.optimize", () => optimize([id]), { disabled: !s.editable || s.slot < FIRST_USER }),
        ]),
      ]),
      el("footer", { className: "ui-dialog-foot" }, [
        action("common.remove", () => { edits.remove([id]); render(); }, { className: "btn danger" }),
        action("common.close", () => {}, { className: "btn cee-primary" }),
      ]),
    ]));
    // Escape closes without leaving the field, so what was typed would be lost.
    dialog.addEventListener("cancel", () => document.activeElement?.blur());
    dialog.addEventListener("close", () => { detail = null; dialog.remove(); render(); }, { once: true });
    document.body.append(dialog);
    if (window.ui?.openDialog) window.ui.openDialog(dialog); else dialog.showModal();
    showDetail();
    if (!s.problem) drawWave(s);
  }

  function rowMenu(s, x, y, opener) {
    openMenu(x, y, [
      [t("common.edit"), () => openDetail(s.id)],
      [t("sampleset.replace"), () => pickWavs({ slot: s.slot, replace: true }), { disabled: s.slot < FIRST_USER }],
      [t("sampleset.saveWav"), () => saveWavs([s.id]), { disabled: !!s.problem }],
      [t("sampleset.optimize"), () => optimize([s.id]), { disabled: blue || !s.editable || s.slot < FIRST_USER }],
      [t("sampleset.move"), () => { if (!rowOf(s.id).querySelector(".cee-sf-nr input").offsetParent) openDetail(s.id); (detail?.slot ?? rowOf(s.id).querySelector(".cee-sf-nr input")).select(); }, { disabled: !s.editable }],
      [t("common.remove"), () => { edits.remove([s.id]); selected.delete(s.id); render(); }],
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
    const open = labelled(el("button", { type: "button", className: "cee-sf-title" }, [
      el("span", { className: "cee-sf-title-name", textContent: name }),
      el("span", { className: "cee-sf-brief", textContent: brief(s) }),
    ]), t("sampleset.edit", { name }));
    open.setAttribute("aria-haspopup", "dialog");
    const canvas = el("canvas", { onclick: () => { if (!busy && !s.problem) play(id); } });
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
      cell("format", s.problem ? null : [el("span", { textContent: format(s) }), el("span", { textContent: `${seconds(s)}, ${size(s.length)}` })]),
      cell("menu-cell", menuButton),
    ]);
    pressable(row, s);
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
    if (!parsed) { body.replaceChildren(); return; }
    selected = new Set([...selected].filter(edits.get));
    const matches = visible();
    const list = matches.slice(0, shown);
    const plain = sort.value === "slot" && !search.value.trim() && categoryFilter.value === "";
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
    selected = new Set();
    openGaps = new Set();
    shown = PAGE;
    if (waiting.length) addWavs(waiting.splice(0));
    render();
  }

  /** A loop of the page BPM & Loops: into the open file, or into the next one that is opened. */
  function addFromLoop(file) {
    if (!parsed || busy) {
      waiting.push(file);
      toast(t("sampleset.loop.pending", { name: file.name }), "info");
    } else if (addWavs([file])) {
      render();
      toast(t("sampleset.loop.added", { name: file.name }), "ok");
    }
  }

  function load(bytes, from = null) {
    const file = parseSampleFile(bytes);
    source = from ? "card" : "file";
    copy = from;
    show(bytes, file);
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
    const release = session()?.reserve({ wait: true }) ?? (() => {});
    const p = progress(name, stop && (() => stop.abort()));
    try { return await work(p); }
    catch (e) {
      if (stop?.signal.aborted) { toast(t("common.aborted"), "info"); return undefined; }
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
      let got = await readDeviceSamples(s, (done, total) => p.step(t("sampleset.device.readStep", { done, total }), done, total));
      if (got.temp) {
        const state = await inspectTemp(s);
        if (state === "finished") {
          const yes = await window.ui?.confirm({ title: t("sampleset.temp.finished.title"), text: t("sampleset.temp.finished.text"), confirmLabel: t("sampleset.temp.finished.confirm") });
          if (yes) {
            await finishTemp(s, q => p.step(q.phase, q.done, q.total));
            toast(t("sampleset.temp.finishedDone", { restart: restart() }), "ok");
            got = await readDeviceSamples(s);
          } else toast(t("sampleset.temp.kept"), "info");
        } else if (state === "broken") {
          const yes = await window.ui?.confirm({ title: t("sampleset.temp.broken.title"), text: t("sampleset.temp.broken.text"), confirmLabel: t("sampleset.temp.broken.confirm"), danger: true });
          if (yes) await discardTemp(s);
        }
      }
      source = "device";
      copy = null;
      show(got.header, got.parsed);
      toast(t("sampleset.device.read.done", { count: parsed.samples.length }), "ok");
    });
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
    if (broken) toast(t("sampleset.device.downloadProblems", { count: broken }), "info", { stay: true });
    saveFile(got.bytes, "e2sSample.all", { analytics: { feature: "sample_set" } });
  }

  async function saveToDevice() {
    const s = session();
    if (!s) { toast(t("sampleset.device.gone"), "error"); return; }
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
      try { await writeDeviceChange(s, parsed, plan, q => p.step(q.phase, q.done, q.total)); }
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
    if (!to.mounted && !session()) { toast(t("sampleset.device.gone"), "error"); return; }
    const out = applyPlan(base, edits.plan());
    if (!(await window.ui?.confirm({ title: t("card.changed.title", { name: to.path }), text: t("card.replace.text"), confirmLabel: t("sampleset.device.confirm.label") }))) return;
    const stop = new AbortController();
    const ok = await busyWith(t("sampleset.device.write"), async p => {
      await to.write(session(), out, (done, total) => p.step(t("card.step", { done: size(done), total: size(total) }), done, total), stop.signal);
      return true;
    }, stop);
    if (!ok) return;
    load(out, to);
    toast(t("card.written", { name: to.path }), "ok");
  }

  /**
   * Shows a sample file of the card: `from` is a copy, null the file the device reads. Asks before changes to another file are lost.
   * @returns {Promise<boolean>} whether this page has something to show for it
   */
  async function openFromCard(from) {
    if (busy) return true;
    if (edits?.dirty()) {
      if (from ? copy?.path === from.path : source === "device") return true;
      if (!(await window.ui?.confirm({ title: t("card.discard.title"), text: t("card.discard.text"), confirmLabel: t("card.discard.confirm"), danger: true }))) return false;
    }
    if (!from) { void loadFromDevice(); return true; }
    const bytes = await from.read();
    if (!bytes) return false;
    try { load(bytes, from); }
    catch (e) { toast(e instanceof SampleFileError ? e.message : t("sampleset.unreadable", { error: e.message }), "error"); return false; }
    toast(t("sampleset.read", { name: from.path, count: parsed.samples.length }), "ok");
    return true;
  }

  async function openPicked(file) {
    try {
      load(new Uint8Array(await file.arrayBuffer()));
      toast(t("sampleset.read", { name: file.name, count: parsed.samples.length }), "ok");
    } catch (e) {
      toast(e instanceof SampleFileError ? e.message : t("sampleset.unreadable", { error: e.message }), "error");
    }
  }
  pick.addEventListener("change", () => {
    const file = pick.files?.[0];
    pick.value = "";
    if (file) openPicked(file);
  });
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
    addFiles([...e.dataTransfer.files], slot && { slot: Number(slot) });
  });

  save.addEventListener("click", () => {
    if (source === "device") { saveToDevice(); return; }
    if (source === "card") { saveToCard(); return; }
    const out = applyPlan(base, edits.plan());
    saveFile(out, "e2sSample.all", { analytics: { feature: "sample_set" }, note: restart() });
    load(out);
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
  return { sessionChanged, openFromCard, addFromLoop };
}
