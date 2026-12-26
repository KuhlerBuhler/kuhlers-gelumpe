/** The page Katalog: the catalogs, each a sample file with its name, to make, open, pass on and write. An open one is the list of sampleset.mjs. */
import { iconButton } from "./controls.mjs";
import { el } from "./fields.mjs";
import { locale, t } from "./i18n.mjs";
import { size } from "./job.mjs";
import { openMenu } from "./menu.mjs";
import { saveFile } from "./save-file.mjs";
import { freeName } from "./catalog-add.mjs";
import { ACCEPT_PATTERNS, readPatterns } from "./sound-files.mjs";
import { cell, line, soundTable } from "./sound-rows.mjs";
import { toastFor } from "./toast.mjs";

const toast = toastFor("h:wavs");

/**
 * @param {HTMLElement} root
 * @param {{ list: HTMLElement, samples: ReturnType<import("./sampleset.mjs").samplesFilePage>, catalogs: ReturnType<import("./catalogs.mjs").catalogStore>, add: ReturnType<import("./catalog-add.mjs").catalogAdd>,
 *   write: (catalog: import("./catalogs.mjs").Catalog) => Promise<void>, connected: () => boolean, trail: (parts: string[], home: () => void) => void }} options list: the section of the open catalog, which takes the place of this one
 */
export function catalogPage(root, { list, samples, catalogs, add, write, connected, trail }) {
  let shown = false;
  let all = [];
  const attempt = async work => { try { await work(); } catch (e) { toast(e?.message ?? String(e), "error"); } };

  const create = el("button", { type: "button", className: "btn cee-primary", id: "cee-cat-new", textContent: t("catalogs.new"), onclick: () => void attempt(() => make()) });
  const fromDevice = el("button", { type: "button", className: "btn", id: "cee-sf-device", textContent: t("sampleset.device.read"), onclick: () => void samples.openDevice() });
  const { table, body } = soundTable("cee-catalogs", [["name", t("sampleset.col.name")], ["facts", t("catalogs.col.content")], ["origin", t("catalogs.col.changed")]]);
  const empty = el("div", { id: "cee-cat-empty", hidden: true });
  root.replaceChildren(el("div", { className: "cee-sec" }, [
    el("h1", { className: "cee-home-title", textContent: t("plugins.page.catalog") }),
    el("div", { className: "actions" }, [create, fromDevice]), empty, table,
  ]));

  async function make(files) {
    const id = await add.create(files);
    if (id !== null) await samples.openCatalog(id);
  }
  async function rename({ id, name }) {
    const next = (await window.ui.prompt({ title: t("card.rename.title", { name }), label: t("sampleset.col.name"), value: name, confirmLabel: t("card.rename.confirm") }))?.trim();
    if (next && next !== name) await catalogs.rename(id, next);
  }
  async function remove({ id, name }) {
    if (await window.ui.confirm({ title: t("ai.remove.title", { name }), text: t("catalogs.remove.text"), danger: true, confirmLabel: t("ai.remove") })) await catalogs.remove(id);
  }
  const save = async ({ id }) => saveFile(await catalogs.read(id), "e2sSample.all", { analytics: { feature: "sample_set" }, note: t("sampleset.restart") });
  /** A press on the button that picks a pattern file for a catalog. */
  function pickPatterns({ id }) {
    const pick = el("input", { type: "file", id: "cee-cat-patterns", accept: ACCEPT_PATTERNS, hidden: true, onchange: () => {
      const [file] = pick.files;
      pick.remove();
      if (file) void attempt(async () => catalogs.setPatterns(id, await readPatterns(file)));
    }, oncancel: () => pick.remove() });
    root.append(pick);
    pick.click();
  }
  const actions = catalog => [
    [t("common.open"), () => void samples.openCatalog(catalog.id)],
    [t("catalogs.write"), () => void attempt(() => write(catalog))],
    [t("card.rename.confirm"), () => void attempt(() => rename(catalog))],
    [t("catalogs.duplicate"), () => void attempt(() => catalogs.duplicate(catalog.id, freeName(all, catalog.name)))],
    [t("sampleset.device.download"), () => void attempt(() => save(catalog))],
    [t(catalog.patterns ? "catalogs.patterns.replace" : "catalogs.patterns.add"), () => pickPatterns(catalog)],
    ...(catalog.patterns ? [
      [t("catalogs.patterns.save"), () => void attempt(async () => saveFile(await catalogs.patternsOf(catalog.id), catalog.patterns.name, { analytics: { feature: "patterns" } }))],
      [t("catalogs.patterns.remove"), () => void attempt(() => catalogs.setPatterns(catalog.id, null))],
    ] : []),
    [t("ai.remove"), () => void attempt(() => remove(catalog))],
  ];

  function rowOf(catalog) {
    const { id, name, patterns } = catalog;
    const content = [t("sounds.summary", { count: catalog.samples.length, size: size(catalog.bytes) }), patterns?.name].filter(Boolean).join(", ");
    const changed = new Intl.DateTimeFormat(locale(), { dateStyle: "medium" }).format(catalog.changed);
    const open = el("button", { type: "button", className: "cee-catalogs-open", onclick: () => void samples.openCatalog(id) }, [
      el("span", { className: "cee-sf-title-name", textContent: name }), el("span", { className: "cee-sf-brief", textContent: content }),
    ]);
    const menu = iconButton("", "more", t("sampleset.menu", { name }));
    menu.setAttribute("aria-haspopup", "menu");
    const openAt = (x, y) => openMenu(x, y, actions(catalog), menu);
    menu.addEventListener("click", () => { const box = menu.getBoundingClientRect(); openAt(box.right, box.bottom); });
    const row = line("cee-sf-row", [cell("name", open), cell("facts", content), cell("origin", changed), cell("menu-cell", menu)]);
    row.dataset.id = String(id);
    row.addEventListener("click", e => { if (!e.target.closest("button")) void samples.openCatalog(id); });
    row.addEventListener("contextmenu", e => { e.preventDefault(); openAt(e.clientX, e.clientY); });
    return row;
  }

  async function show() {
    try { all = await catalogs.list(); } catch (e) { toast(e?.message ?? String(e), "error"); return; }
    body.replaceChildren(...all.map(rowOf));
    table.hidden = !all.length;
    empty.hidden = all.length > 0;
    if (!all.length) window.ui?.state(empty, { text: t("catalog.none") });
  }
  catalogs.listen(() => { if (shown) void show(); });

  let open = null;
  samples.watch(name => {
    if (name === open) return;
    const other = !name !== !open;
    open = name;
    root.hidden = !!name;
    list.hidden = !name;
    trail(name ? [name] : [], () => void samples.leave());
    if (other) window.scrollTo({ top: 0, behavior: "instant" });
  });
  root.addEventListener("dragover", e => { if ([...e.dataTransfer.types].includes("Files")) e.preventDefault(); });
  root.addEventListener("drop", e => { if (!e.dataTransfer.files.length) return; e.preventDefault(); void attempt(() => make([...e.dataTransfer.files])); });
  const sessionChanged = () => { fromDevice.hidden = !connected(); };
  sessionChanged();

  return {
    sessionChanged,
    select(on) {
      if (on === shown) return;
      shown = on;
      if (on) void show();
    },
  };
}
