/** The page Katalog: the person's own sounds to find, hear, name, edit and pass on, and to build a new sample file from. */
import { toWav16 } from "../../src/loop-cut.mjs";
import { cleanSampleName, NAME_MAX } from "../../src/sample-file.mjs";
import { atTempo } from "../../src/time-stretch.mjs";
import { zipFiles } from "../../src/zip.mjs";
import { iconButton } from "./controls.mjs";
import { el } from "./fields.mjs";
import { locale, t } from "./i18n.mjs";
import { size } from "./job.mjs";
import { openMenu } from "./menu.mjs";
import { pressable } from "./row-press.mjs";
import { decodeFile, RATE } from "./sample-editor-page.mjs";
import { pcmOf } from "./sample-audio.mjs";
import { saveFile } from "./save-file.mjs";
import { soundBuild } from "./sound-build.mjs";
import { SAMPLE_CATEGORIES, cell, factsOf, line, searched, soundTable, soundVoice, titleOf } from "./sound-rows.mjs";
import { changeTempo } from "./tempo-change.mjs";
import { toastFor } from "./toast.mjs";

const toast = toastFor("h:wavs");
/** Rows shown at once. */
const PAGE = 100;
const SORTS = {
  newest: (a, b) => b.created - a.created || a.id - b.id,
  name: (a, b) => a.name.localeCompare(b.name) || b.id - a.id,
  length: (a, b) => b.seconds - a.seconds || b.id - a.id,
  tempo: (a, b) => (a.bpm ?? Infinity) - (b.bpm ?? Infinity) || b.id - a.id,
};
const fileName = sound => `${titleOf(sound)}.wav`.replace(/[\\/:*?"<>|]/g, "_");
const labelled = (node, label) => { node.setAttribute("aria-label", label); return node; };
const choice = (options, props) => el("select", { className: "select", ...props }, options.map(([value, textContent]) => el("option", { value: String(value), textContent })));
const setName = set => t("sounds.set", { name: set.name, day: new Intl.DateTimeFormat(locale(), { dateStyle: "short" }).format(set.created) });

/**
 * @param {HTMLElement} root
 * @param {{ sounds: ReturnType<import("./my-sounds.mjs").mySounds>, save: ReturnType<import("./sound-save.mjs").soundSaver>, add: ReturnType<import("./sound-import.mjs").soundImport>,
 *   edit: (file: File, bpm?: number|null, over?: { id: number, name: string }) => void }} options edit: opens a sound in the editor
 */
export function soundCatalogPage(root, { sounds, save, add, edit, ...build }) {
  let shown = false;
  let all = [];
  let sets = [];
  let rows = PAGE;
  let selected = new Set();
  const voice = soundVoice({ read: sounds.read, onError: e => toast(e.message, "error") });
  const attempt = async work => { try { await work(); } catch (e) { toast(e?.message ?? String(e), "error"); } };

  const used = el("span", { className: "ui-section-meta", id: "cee-cat-size" });
  const more = el("button", { type: "button", className: "btn sm", id: "cee-cat-more", onclick: () => { rows += PAGE; render(); } });
  const addButton = el("button", { type: "button", className: "btn cee-primary", id: "cee-cat-add", textContent: t("sounds.add"), onclick: () => add.open() });
  const buildButton = el("button", { type: "button", className: "btn", id: "cee-cat-build", textContent: t("sounds.build"), onclick: () => { voice.stop(); builder.open({ sounds: all, sets, picked: selected.size ? selected : new Set(visible().map(s => s.id)) }); } });
  const first = () => { rows = PAGE; render(); };
  const search = labelled(el("input", { type: "search", className: "input", id: "cee-cat-search", placeholder: t("sounds.search"), spellcheck: false, autocomplete: "off", oninput: first }), t("sounds.search"));
  const filters = iconButton("cee-cat-filters", "slidersHorizontal", t("sampleset.filters"));
  filters.setAttribute("aria-expanded", "false");
  filters.addEventListener("click", () => filters.setAttribute("aria-expanded", String(filters.getAttribute("aria-expanded") !== "true")));
  const category = labelled(choice([["", t("sampleset.category.all")], ...SAMPLE_CATEGORIES], { id: "cee-cat-category", onchange: first }), t("sampleset.category"));
  const origin = labelled(choice([["", t("sounds.origin.all")]], { id: "cee-cat-origin", onchange: first }), t("sounds.origin"));
  const sort = labelled(choice([["newest", t("sounds.sort.newest")], ["name", t("sampleset.sort.name")], ["length", t("sounds.sort.length")], ["tempo", t("sounds.sort.tempo")]], { id: "cee-cat-sort", onchange: first }), t("sampleset.sort"));
  const count = el("span", { role: "status" });
  const batchCategory = labelled(choice([["", t("sampleset.category.set")], ...SAMPLE_CATEGORIES], { onchange: () => { const value = Number(batchCategory.value); batchCategory.value = ""; void attempt(() => sounds.change([...selected], { category: value })); } }), t("sampleset.category.set"));
  const batchTempo = el("button", { type: "button", className: "btn sm", textContent: t("tempo.change"), onclick: () => void attempt(() => otherTempo([...selected])) });
  const none = iconButton("", "x", t("sampleset.select.none"));
  none.addEventListener("click", () => { selected.clear(); render(); });
  const batch = el("div", { className: "cee-sf-batch", id: "cee-cat-batch", hidden: true }, [
    count, batchCategory, batchTempo,
    el("button", { type: "button", className: "btn sm", textContent: t("sampleset.saveWav"), onclick: () => void attempt(() => saveWavs([...selected])) }),
    el("button", { type: "button", className: "btn sm danger", textContent: t("ai.remove"), onclick: () => void attempt(() => drop([...selected])) }),
    none,
  ]);
  const every = labelled(el("input", { type: "checkbox", id: "cee-cat-all", onchange: () => { selected = new Set(every.checked ? visible().map(s => s.id) : []); render(); } }), t("sampleset.select.all"));
  const { table, body } = soundTable("cee-cat-list", [["pick", el("label", { className: "cee-sf-check" }, every)], ["hear", null], ["wave", t("sampleset.col.wave")], ["name", t("sampleset.col.name")], ["category", t("sampleset.category")], ["facts", t("sounds.col.facts")], ["origin", t("sounds.origin")]]);
  const tools = el("div", { className: "cee-sf-tools" }, [el("div", { className: "cee-sf-tool-row" }, [search, filters, category, origin, sort]), batch]);
  const nothing = el("p", { className: "muted", id: "cee-cat-nothing", textContent: t("sampleset.none"), hidden: true });
  const empty = el("div", { id: "cee-cat-empty", hidden: true });
  const page = el("div", { className: "cee-sec" }, [
    el("div", { className: "ui-section-head" }, [el("h1", { className: "cee-home-title", textContent: t("plugins.page.catalog") }), used]),
    el("div", { className: "actions" }, [addButton, buildButton]), empty, tools, table, nothing,
  ]);
  const builder = soundBuild({ root, sounds, add, setName, ...build, close: () => { root.replaceChildren(page); render(); } });
  root.replaceChildren(page);

  const wavOf = async sound => new File([await sounds.read(sound.id)], fileName(sound), { type: "audio/wav" });
  async function saveWavs(ids) {
    const picked = all.filter(s => ids.includes(s.id));
    const names = new Map();
    const files = [];
    for (const sound of picked) {
      const name = fileName(sound);
      const again = names.get(name) ?? 0;
      names.set(name, again + 1);
      files.push({ name: again ? name.replace(/\.wav$/, ` ${again + 1}.wav`) : name, bytes: await sounds.read(sound.id) });
    }
    if (files.length === 1) saveFile(files[0].bytes, files[0].name, { type: "audio/wav", analytics: { feature: "samples" } });
    else saveFile(zipFiles(files), "samples.zip", { type: "application/zip", analytics: { feature: "samples" } });
  }
  async function drop(ids) {
    const title = ids.length === 1 ? t("ai.remove.title", { name: titleOf(all.find(s => s.id === ids[0])) }) : t("sounds.remove.title", { count: ids.length });
    if (!await window.ui.confirm({ title, danger: true, confirmLabel: t("ai.remove") })) return;
    voice.stop();
    for (const id of ids) selected.delete(id);
    await sounds.remove(ids);
  }
  async function pass(sound) {
    voice.stop();
    const channels = await decodeFile(await wavOf(sound));
    await save({ rate: RATE, own: false, parts: [{ id: "all", label: "", name: sound.name, frames: channels[0].length, channels: channels.length, sound: () => channels }] });
  }
  const openInEditor = async sound => { voice.stop(); edit(await wavOf(sound), sound.bpm, { id: sound.id, name: titleOf(sound) }); };
  /** Copies of the picked loops at another tempo; those whose tempo is not known stay out. */
  async function otherTempo(ids) {
    voice.stop();
    const loops = all.filter(s => ids.includes(s.id) && s.bpm);
    const pcm = async sound => pcmOf(await sounds.read(sound.id));
    await changeTempo({ tempos: loops.map(s => s.bpm), hear: () => pcm(loops[0]) }, async ({ to, samePitch }, step) => {
      const ending = `_${Math.round(to)}`;
      const { added, known } = await sounds.take(loops.map(sound => ({
        name: `${sound.name.replace(new RegExp(`[ _-]?${Math.round(sound.bpm)}$`), "").slice(0, NAME_MAX - ending.length)}${ending}`,
        load: async () => { const { channels, rate } = await pcm(sound); return toWav16(atTempo(channels, rate, { from: sound.bpm, to, samePitch }), rate); },
        about: { bpm: to }, values: { ...(sound.category === null ? {} : { category: sound.category }), tune: sound.tune, level: sound.level, oneShot: sound.oneShot },
      })), { step: (item, done, total) => step(item.name, done, total) });
      toast([added && t("sounds.added", { count: added }), known && t("sounds.known", { count: known })].filter(Boolean).join(" "), "ok");
    });
  }
  const actions = sound => [
    [t("editor.open"), () => void attempt(() => openInEditor(sound))],
    ...(sound.bpm ? [[t("tempo.change"), () => void attempt(() => otherTempo([sound.id]))]] : []),
    [t("catalog.pass"), () => void attempt(() => pass(sound))],
    [t("sampleset.saveWav"), () => void attempt(() => saveWavs([sound.id]))],
    [t("ai.remove"), () => void attempt(() => drop([sound.id]))],
  ];

  const setOf = id => sets.find(set => set.id === id);
  const originText = sound => sound.origins.map(o => (o.slot === null ? setOf(o.set)?.name : t("sounds.from", { name: setOf(o.set)?.name, slot: o.slot + 1 }))).join(", ");
  function visible() {
    const wanted = searched(search.value);
    return all.filter(s => wanted(s)
      && (category.value === "" || s.category === Number(category.value))
      && (origin.value === "" || s.origins.some(o => o.set === Number(origin.value)))).sort(SORTS[sort.value]);
  }

  /** The name and the category of a sound, for its row and its window. */
  function fieldsOf(sound) {
    const name = labelled(el("input", { type: "text", className: "input", maxLength: NAME_MAX, value: sound.name, placeholder: t("sampleset.noName"), spellcheck: false, autocomplete: "off", onchange: () => {
      name.value = cleanSampleName(name.value) || sound.name;
      if (name.value !== sound.name) void attempt(() => sounds.change([sound.id], { name: name.value }));
    } }), `${t("sampleset.col.name")}, ${titleOf(sound)}`);
    const kind = labelled(choice([...(sound.category === null ? [["", ""]] : []), ...SAMPLE_CATEGORIES], { onchange: () => void attempt(() => sounds.change([sound.id], { category: Number(kind.value) })) }), `${t("sampleset.category")}, ${titleOf(sound)}`);
    kind.value = String(sound.category ?? "");
    return { name, category: kind };
  }

  function openDetail(sound) {
    const fields = fieldsOf(sound);
    const heading = el("h2", { className: "ui-dialog-title", id: "cee-cat-detail-title", textContent: titleOf(sound) });
    const field = (label, control) => el("div", { className: "ui-field" }, [el("span", { className: "ui-field-label", textContent: label, ariaHidden: "true" }), control]);
    const button = (textContent, act, props) => el("button", { type: "button", className: "btn", textContent, onclick: () => { dialog.close(); act(); }, ...props });
    const ways = actions(sound);
    const remove = ways.pop();
    const dialog = el("dialog", { className: "ui-dialog", id: "cee-cat-detail" }, [el("div", { className: "ui-dialog-box" }, [
      el("header", { className: "ui-dialog-head" }, heading),
      el("div", { className: "ui-dialog-body" }, [
        field(t("sampleset.col.name"), fields.name), field(t("sampleset.category"), fields.category),
        el("p", { className: "muted", textContent: [...factsOf(sound), size(sound.bytes)].join(", ") }),
        sound.origins.length ? el("p", { className: "muted", textContent: originText(sound) }) : null,
        el("div", { className: "actions" }, ways.map(way => button(...way))),
      ]),
      el("footer", { className: "ui-dialog-foot" }, [button(...remove, { className: "btn danger" }), button(t("common.close"), () => {}, { className: "btn cee-primary" })]),
    ])]);
    dialog.setAttribute("aria-labelledby", heading.id);
    dialog.addEventListener("cancel", () => document.activeElement?.blur());
    dialog.addEventListener("close", () => dialog.remove(), { once: true });
    document.body.append(dialog);
    if (window.ui?.openDialog) window.ui.openDialog(dialog); else dialog.showModal();
  }

  function rowOf(sound) {
    const { button, canvas } = voice.controls(sound);
    const fields = fieldsOf(sound);
    const pick = labelled(el("input", { type: "checkbox", checked: selected.has(sound.id), onchange: () => mark(pick.checked) }), t("sampleset.select", { name: titleOf(sound) }));
    const mark = on => { if (on) selected.add(sound.id); else selected.delete(sound.id); pick.checked = on; row.toggleAttribute("data-selected", on); renderHead(); };
    const menu = iconButton("", "more", t("sampleset.menu", { name: titleOf(sound) }));
    menu.setAttribute("aria-haspopup", "menu");
    const openAt = (x, y) => openMenu(x, y, actions(sound), menu);
    menu.addEventListener("click", () => { const box = menu.getBoundingClientRect(); openAt(box.right, box.bottom); });
    const title = el("button", { type: "button", className: "cee-sf-title", ariaHasPopup: "dialog" }, [
      el("span", { className: "cee-sf-title-name", textContent: titleOf(sound) }),
      el("span", { className: "cee-sf-brief", textContent: factsOf(sound).join(", ") }),
    ]);
    const from = originText(sound);
    const row = line("cee-sf-row", [
      cell("pick", el("label", { className: "cee-sf-check" }, pick)), cell("hear", button), cell("wave", canvas),
      cell("name", [fields.name, title]), cell("category", fields.category), cell("facts", factsOf(sound).join(", ")),
      cell("origin", el("span", { textContent: from, title: from })), cell("menu-cell", menu),
    ]);
    row.dataset.id = String(sound.id);
    row.toggleAttribute("data-selected", selected.has(sound.id));
    pressable(row, { picking: () => selected.size > 0, toggle: () => mark(!selected.has(sound.id)), open: () => openDetail(sound), menu: openAt });
    return row;
  }

  function renderHead() {
    const here = visible();
    batch.hidden = !selected.size;
    batchTempo.hidden = !all.some(s => s.bpm && selected.has(s.id));
    table.toggleAttribute("data-selecting", selected.size > 0);
    count.textContent = t("sampleset.selected", { count: selected.size });
    every.checked = selected.size > 0 && selected.size === here.length;
    buildButton.hidden = !all.length;
    used.textContent = all.length ? t("sounds.summary", { count: all.length, size: size(all.reduce((sum, s) => sum + s.bytes, 0)) }) : "";
  }

  function render() {
    voice.stop();
    voice.clear();
    selected = new Set(all.map(s => s.id).filter(id => selected.has(id)));
    const matches = visible();
    const list = matches.slice(0, rows);
    // A field that was left with the tab key rebuilds the list while the next one has the focus.
    const focus = body.contains(document.activeElement) ? { id: document.activeElement.closest("tr").dataset.id, cell: document.activeElement.closest("td").cellIndex } : null;
    body.replaceChildren(...list.map(rowOf));
    if (focus?.id) [...body.querySelectorAll(`[data-id="${focus.id}"] td:nth-child(${focus.cell + 1}) :is(input, select, button)`)].find(n => n.offsetParent)?.focus({ preventScroll: true });
    if (list.length < matches.length) { more.textContent = t("sampleset.more", { count: matches.length - list.length }); body.append(line("cee-sf-gap", cell("gap-cell", more))); }
    table.hidden = !matches.length;
    tools.hidden = !all.length;
    nothing.hidden = !all.length || matches.length > 0;
    empty.hidden = all.length > 0;
    if (!all.length) window.ui?.state(empty, { text: t("catalog.none") });
    renderHead();
    voice.draw(list);
  }

  async function show() {
    try { [all, sets] = await Promise.all([sounds.list(), sounds.sets()]); } catch (e) { toast(e?.message ?? String(e), "error"); return; }
    const known = sets.filter(set => all.some(s => s.origins.some(o => o.set === set.id)));
    const chosen = origin.value;
    origin.replaceChildren(...[["", t("sounds.origin.all")], ...known.map(set => [set.id, setName(set)])].map(([value, textContent]) => el("option", { value: String(value), textContent })));
    origin.value = known.some(set => String(set.id) === chosen) ? chosen : "";
    origin.hidden = !known.length;
    render();
  }
  sounds.listen(() => { if (shown) void show(); });
  let width = 0;
  new ResizeObserver(() => { if (table.clientWidth !== width) { width = table.clientWidth; voice.draw(visible().slice(0, rows)); } }).observe(table);
  root.addEventListener("dragover", e => { if ([...e.dataTransfer.types].includes("Files")) e.preventDefault(); });
  root.addEventListener("drop", e => { if (!e.dataTransfer.files.length) return; e.preventDefault(); void add.files([...e.dataTransfer.files]); });

  return {
    select(on) {
      if (on === shown) return;
      shown = on;
      if (on) void show(); else { voice.stop(); builder.stop(); }
    },
  };
}
