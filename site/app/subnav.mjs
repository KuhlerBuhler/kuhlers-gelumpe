/**
 * The sidebar's order: its groups with their headings, and the options of a page as sub-items of its entry, shown only
 * while that page is open. A page without options adds nothing and its entry stays a single line.
 */
import { el } from "./fields.mjs";
import { icon } from "./icons.mjs";
import { t } from "./i18n.mjs";

/**
 * The groups from top to bottom. A string is the id of a tab in index.html (the tabs stand there in this order, for the
 * keyboard; a hidden one, splash and anim, opens from the Studio's home); an entry with `soon` is a page that is not built yet, listed but not to be opened.
 */
export const GROUPS = [
  { title: "nav.groupWelcome", items: ["start", "features", "rescue"] },
  { title: "nav.groupDevice", items: ["patcher", "emu", "scripts", "baukasten", "splash", "anim", { soon: "recordings", title: "nav.recordings", icon: "rec" }, { soon: "backups", title: "nav.backups", icon: "archive" }, "accessories"] },
  { title: "nav.groupSamples", items: [
    { soon: "sample-catalog", title: "plugins.page.catalog", icon: "grid" }, "sampleset", { soon: "stems", title: "nav.stems", icon: "layers" },
    { soon: "bpm", title: "nav.bpm", icon: "gauge" }, { soon: "sample-editor", title: "plugins.page.editor", icon: "scissors" }, { soon: "sample-ai", title: "nav.sampleAi", icon: "sparkles" },
  ] },
  { title: "nav.groupSocial", items: ["discord", { soon: "blech2gether", title: "nav.blech2gether", icon: "users" }, { soon: "onlyblech", title: "nav.onlyblech", icon: "star" }, "support"] },
];

export function subnav() {
  let current = null;
  const hosts = new Map();
  // Pages without an entry of their own that open under another entry's sub-items (Changelogs under Firmware Patcher).
  const owners = new Map();
  // A tablist holds tabs only: the headings, the entries to come and the options sit beside it in the same flex column
  // and take their place by order, the options right after their entry.
  const areas = document.getElementById("cee-areas");
  const nav = areas.closest(".cee-nav");
  let next = 0;
  const place = node => { node.style.order = String(next += 2); return node; };
  for (const group of GROUPS) {
    const heading = el("span", { className: "cee-nav-group", textContent: t(group.title) });
    heading.setAttribute("aria-hidden", "true");
    nav.append(place(heading));
    for (const item of group.items) {
      if (typeof item === "string") { place(document.getElementById(`cee-tab-${item}`)); continue; }
      nav.append(place(el("button", { type: "button", className: "cee-nav-item", id: `cee-soon-${item.soon}`, disabled: true, title: t("nav.soon") }, [icon(item.icon), el("span", { textContent: t(item.title) })])));
    }
  }
  for (const tab of areas.querySelectorAll("[role=tab]")) if (!tab.style.order) place(tab);

  const host = tab => {
    if (hosts.has(tab)) return hosts.get(tab);
    const entry = document.getElementById(`cee-tab-${tab}`);
    const node = el("div", { className: "cee-nav-sub", id: `cee-sub-${tab}`, role: "group", hidden: true });
    node.setAttribute("aria-label", t("nav.options", { area: entry.textContent }));
    node.style.order = String(Number(entry.style.order) + 1);
    nav.append(node);
    hosts.set(tab, node);
    return node;
  };

  const show = () => {
    const open = owners.get(current) ?? current;
    // A page without an entry of its own that has sub-items (Splash Screen under Studio) shows those, else its entry's.
    const shown = hosts.has(current) ? current : open;
    for (const [tab, node] of hosts) node.hidden = tab !== shown;
    for (const tab of new Set(owners.values())) document.getElementById(`cee-tab-${tab}`).toggleAttribute("data-active", tab === open && tab !== current);
    // ui.tabs leaves only the open page's tab in the Tab order; when that one is hidden, its entry stands in for it.
    if (!document.getElementById(`cee-tab-${current}`)?.hidden) return;
    const entry = document.getElementById(`cee-tab-${open}`);
    (entry.hidden ? areas.querySelector("[role=tab]:not([hidden])") : entry).tabIndex = 0;
  };

  return {
    /** Adds a block under the entry of `tab`; its content goes into `body`. */
    add(tab, { id, title, open = false }) {
      const body = el("div", { className: "ui-details-body" });
      // Open or closed is kept per block (by its id, never by the address: the emulator port changes each start).
      const key = `cee.sub.${id}`;
      let saved = null;
      try { saved = localStorage.getItem(key); } catch {}
      const details = el("details", { className: "ui-details", id, open: saved === null ? open : saved === "1" }, [el("summary", { textContent: title }), body]);
      details.addEventListener("toggle", () => { try { localStorage.setItem(key, details.open ? "1" : "0"); } catch {} });
      host(tab).append(details);
      show();
      return { details, body };
    },
    /**
     * Sub-pages of the entry of `tab`: one button each under the entry, shown while that page is open. `pick(id)` runs
     * on a click, `select(id)` marks the page that is open. Ids in `owns` are pages of their own that keep these
     * sub-items in view while they are open.
     */
    pages(tab, { id, label, items, pick, owns = [] }) {
      for (const page of owns) owners.set(page, tab);
      const list = el("div", { className: "cee-nav-pages", id, role: "group" });
      list.setAttribute("aria-label", label);
      const buttons = items.map(item => {
        const button = el("button", { type: "button", className: "cee-nav-subitem", id: `cee-${tab}-page-${item.id}` }, [item.icon ? icon(item.icon) : null, el("span", { textContent: item.title })]);
        button.dataset.page = item.id;
        button.addEventListener("click", () => pick(item.id));
        return button;
      });
      list.append(...buttons);
      host(tab).append(list);
      show();
      return {
        select(open) { for (const b of buttons) b.toggleAttribute("aria-current", b.dataset.page === open); },
      };
    },
    /** Pages reached by a link only (Über das Projekt): `tab` stays marked while one of them is open. */
    owns(tab, pages) { for (const page of pages) owners.set(page, tab); },
    /** The entry a page belongs to: its own, or the one it opens under. */
    entry: id => owners.get(id) ?? id,
    /** The page that is open now. */
    page(id) { current = id; show(); },
  };
}
