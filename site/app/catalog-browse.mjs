/**
 * Browsing a catalog, the same for plugins (scripts.mjs) and effects (baukasten.mjs): search and category chips on top;
 * below, the items by category with the first few of each, or flat when a search or one category is chosen.
 */
import { el } from "./fields.mjs";
import { t, locale } from "./i18n.mjs";

const GROUP_SIZE = 5;
export const plain = text => String(text ?? "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLocaleLowerCase(locale());

/**
 * @param {object} options
 *   id: the id of the node; search, chips, list and the rest get theirs from it
 *   items: the catalog in its order
 *   categoryOf: item => {key, label}
 *   order: category keys in the order of the page, else as they come up in the items
 *   textOf: item => the texts the search looks through, beside the category
 *   card: item => its card, built once and only when it is shown
 *   words: {searchLabel, all, none} for what the catalog holds
 *   onShow: runs with the list node after every change
 * @returns {HTMLElement}
 */
export function catalogBrowse({ id, items, categoryOf, order = null, textOf, card: build, words, onShow = () => {} }) {
  const found = new Map(items.map(item => categoryOf(item)).map(c => [c.key, c]));
  const categories = order ? order.filter(key => found.has(key)).map(key => found.get(key)) : [...found.values()];
  let query = "";
  let chosen = null;
  const expanded = new Set();
  const cards = new Map();
  const card = item => {
    if (!cards.has(item)) cards.set(item, build(item));
    return cards.get(item);
  };
  const haystacks = new Map();
  const hay = item => {
    if (!haystacks.has(item)) haystacks.set(item, plain([...textOf(item), categoryOf(item).label].join(" ")));
    return haystacks.get(item);
  };

  const search = el("input", { className: "input", id: `${id}-search`, type: "search", placeholder: t("plugins.catalog.search"), spellcheck: false, autocomplete: "off", oninput: () => { query = search.value; show(); } });
  search.setAttribute("aria-label", words.searchLabel);
  const chips = [{ key: null, label: words.all }, ...categories].map(c => {
    const chip = el("button", { type: "button", className: "ui-chip cee-catalog-chip", textContent: c.label, onclick: () => {
      chosen = c.key;
      show();
      chip.scrollIntoView({ block: "nearest", inline: "center" });
    } });
    chip.dataset.category = c.key ?? "";
    return { key: c.key, node: chip };
  });
  const filter = el("div", { className: "ui-chipgroup cee-catalog-filter", id: `${id}-filter`, role: "group" }, chips.map(c => c.node));
  // The design script toggles chips on click; with one required chip it leaves the state set by show() alone.
  filter.dataset.uiSingle = "";
  filter.dataset.uiRequired = "";
  filter.setAttribute("aria-label", t("plugins.catalog.filterLabel"));
  const none = el("p", { className: "muted", id: `${id}-none`, textContent: words.none, hidden: true });
  const list = el("div", { className: "cee-catalog-groups", id: `${id}-list` });

  function show() {
    const terms = plain(query).split(/\s+/).filter(Boolean);
    const matches = items.filter(item => (chosen === null || categoryOf(item).key === chosen) && terms.every(w => hay(item).includes(w)));
    const flat = terms.length > 0 || chosen !== null;
    for (const c of chips) c.node.setAttribute("aria-pressed", String(c.key === chosen));
    none.hidden = matches.length > 0;
    const grid = shown => el("ul", { className: "ui-card-grid" }, shown.map(card));
    const sections = flat ? (matches.length ? [grid(matches)] : []) : categories.map(c => {
      const all = matches.filter(item => categoryOf(item).key === c.key);
      const open = expanded.has(c.key) || all.length <= GROUP_SIZE;
      const shown = open ? all : all.slice(0, GROUP_SIZE);
      const heading = el("h2", { className: "cee-catalog-group-title", id: `${id}-group-${c.key.split(".").pop()}`, textContent: c.label });
      const more = open ? null : el("button", { type: "button", className: "btn cee-catalog-more", textContent: t("plugins.catalog.more", { count: all.length - shown.length }), onclick: () => {
        expanded.add(c.key);
        show();
        card(all[GROUP_SIZE]).querySelector(".ui-card-link").focus();
      } });
      if (more) { more.setAttribute("aria-expanded", "false"); more.setAttribute("aria-label", t("plugins.catalog.moreLabel", { category: c.label, count: all.length - shown.length })); }
      return el("section", { className: "cee-catalog-group" }, [heading, grid(shown), more]);
    });
    list.replaceChildren(...sections);
    onShow(list);
  }
  show();
  return el("div", { className: "cee-catalog-browse", id }, [el("div", { className: "cee-catalog-tools" }, [search, filter]), none, list]);
}
