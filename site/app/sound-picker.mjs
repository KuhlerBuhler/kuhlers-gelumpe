/** The window that takes samples out of other catalogs: only audio the open list lacks, each once, however many catalogs have it. */
import { el } from "./fields.mjs";
import { t } from "./i18n.mjs";
import { SAMPLE_CATEGORIES, cell, factsOf, line, searched, soundTable, soundVoice, titleOf } from "./sound-rows.mjs";

/** Rows shown at once. */
const PAGE = 100;
const labelled = (node, label) => { node.setAttribute("aria-label", label); return node; };

/**
 * @param {{ catalogs: ReturnType<import("./catalogs.mjs").catalogStore>, others: import("./catalogs.mjs").Catalog[], present: (keys: Set<string>) => Promise<Set<string>>, onError: (error: Error) => void }} options
 * @returns {Promise<import("./sound-files.mjs").Sound[]>} the picked samples, none when the window was closed
 */
export async function pickSounds({ catalogs, others, present, onError }) {
  const facts = await catalogs.facts();
  const here = await present(new Set([...facts.values()].map(f => f.key)));
  const byKey = new Map();
  for (const catalog of others) for (const sample of catalog.samples) {
    const about = facts.get(sample.audio);
    if (!about || here.has(about.key)) continue;
    const known = byKey.get(about.key);
    if (known) known.from.add(catalog);
    else byKey.set(about.key, { ...about, ...sample, id: byKey.size, catalog, from: new Set([catalog]) });
  }
  const all = [...byKey.values()].sort((a, b) => a.name.localeCompare(b.name) || a.id - b.id);
  const selected = new Set();
  let shown = PAGE;
  const read = id => { const sound = all.find(s => s.id === id); return catalogs.entry(sound.catalog.id, sound); };
  const voice = soundVoice({ read, onError });

  const first = () => { shown = PAGE; render(); };
  const choice = (id, label, options) => labelled(el("select", { className: "select", id, onchange: first }, options.map(([value, textContent]) => el("option", { value: String(value), textContent }))), label);
  const search = labelled(el("input", { type: "search", className: "input", id: "cee-pick-search", placeholder: t("sounds.search"), spellcheck: false, autocomplete: "off", oninput: first }), t("sounds.search"));
  const category = choice("cee-pick-category", t("sampleset.category"), [["", t("sampleset.category.all")], ...SAMPLE_CATEGORIES]);
  const origin = choice("cee-pick-origin", t("sounds.origin"), [["", t("catalogs.all")], ...others.map(c => [c.id, c.name])]);
  origin.hidden = others.length < 2;
  const every = labelled(el("input", { type: "checkbox", id: "cee-pick-all", onchange: () => { for (const { id } of visible()) if (every.checked) selected.add(id); else selected.delete(id); render(); } }), t("sampleset.select.all"));
  const { table, body } = soundTable("cee-pick-list", [["pick", el("label", { className: "cee-sf-check" }, every)], ["hear", null], ["wave", t("sampleset.col.wave")], ["name", t("sampleset.col.name")], ["facts", t("sounds.col.facts")], ["origin", t("sounds.origin")]]);
  const nothing = el("p", { className: "ui-dialog-text", id: "cee-pick-nothing", textContent: t(all.length ? "sampleset.none" : "catalogs.others.none"), hidden: true });
  const more = el("button", { type: "button", className: "btn sm", onclick: () => { shown += PAGE; render(); } });
  const go = el("button", { type: "button", className: "btn cee-primary", id: "cee-pick-go" });
  const heading = el("h2", { className: "ui-dialog-title", id: "cee-pick-title", textContent: t("catalogs.others") });
  const dialog = el("dialog", { className: "ui-dialog", id: "cee-pick" }, el("div", { className: "ui-dialog-box" }, [
    el("header", { className: "ui-dialog-head" }, heading),
    el("div", { className: "ui-dialog-body" }, [all.length ? el("div", { className: "cee-sf-tool-row" }, [search, category, origin]) : null, table, nothing]),
    el("footer", { className: "ui-dialog-foot" }, [el("button", { type: "button", className: "btn", textContent: t("common.cancel"), onclick: () => dialog.close() }), all.length ? go : null]),
  ]));
  dialog.setAttribute("aria-labelledby", heading.id);

  function visible() {
    const wanted = searched(search.value);
    return all.filter(s => wanted(s) && (category.value === "" || s.category === Number(category.value)) && (origin.value === "" || [...s.from].some(c => c.id === Number(origin.value))));
  }
  function renderGo(matches = visible()) {
    go.disabled = !selected.size;
    go.textContent = selected.size ? t("catalogs.take", { count: selected.size }) : t("sounds.add");
    every.checked = matches.length > 0 && matches.every(s => selected.has(s.id));
  }
  function rowOf(sound) {
    const { button, canvas } = voice.controls(sound);
    const mark = on => { if (on) selected.add(sound.id); else selected.delete(sound.id); pick.checked = on; row.toggleAttribute("data-selected", on); renderGo(); };
    const pick = labelled(el("input", { type: "checkbox", checked: selected.has(sound.id), onchange: () => mark(pick.checked) }), t("sampleset.select", { name: titleOf(sound) }));
    const from = [...sound.from].map(c => c.name).join(", ");
    const row = line("cee-sf-row", [
      cell("pick", el("label", { className: "cee-sf-check" }, pick)), cell("hear", button), cell("wave", canvas),
      cell("name", [el("span", { className: "cee-cat-name", textContent: titleOf(sound) }), el("div", { className: "cee-sf-note cee-pick-brief", textContent: [...factsOf(sound), from].join(", ") })]),
      cell("facts", factsOf(sound).join(", ")), cell("origin", el("span", { textContent: from, title: from })),
    ]);
    row.toggleAttribute("data-selected", selected.has(sound.id));
    row.addEventListener("click", e => { if (!e.target.closest("button, label, canvas")) mark(!selected.has(sound.id)); });
    return row;
  }
  function render() {
    voice.stop();
    voice.clear();
    const matches = visible();
    const list = matches.slice(0, shown);
    body.replaceChildren(...list.map(rowOf));
    if (list.length < matches.length) { more.textContent = t("sampleset.more", { count: matches.length - list.length }); body.append(line("cee-sf-gap", cell("gap-cell", more))); }
    table.hidden = !matches.length;
    nothing.hidden = matches.length > 0;
    renderGo(matches);
    voice.draw(list);
  }

  document.body.append(dialog);
  if (window.ui?.openDialog) window.ui.openDialog(dialog); else dialog.showModal();
  render();
  search.focus();
  return new Promise((resolve, reject) => {
    let taken = [];
    go.addEventListener("click", async () => {
      go.disabled = true;
      try { taken = await Promise.all(all.filter(s => selected.has(s.id)).map(async s => ({ slot: s.slot, name: s.name, wav: await read(s.id) }))); dialog.close(); } catch (e) { reject(e); dialog.close(); }
    });
    dialog.addEventListener("close", () => { voice.stop(); dialog.remove(); resolve(taken); }, { once: true });
  });
}
