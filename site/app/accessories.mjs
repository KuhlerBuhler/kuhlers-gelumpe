/** The page Zubehör: what one needs around the Electribe 2, a card per thing. The entries are in data/accessories.mjs. */
import { ACCESSORIES } from "../../data/accessories.mjs";
import { el } from "./fields.mjs";
import { icon } from "./icons.mjs";
import { t } from "./i18n.mjs";

function card(entry) {
  return el("li", { className: "ui-card ui-card--static", id: `cee-accessory-${entry.id}` }, [
    el("div", { className: "ui-card-head" }, [icon(entry.icon), el("h3", { textContent: t(entry.title) })]),
    el("p", { textContent: t(entry.text) }),
    el("p", { className: "cee-accessory-care" }, [el("strong", { textContent: t("accessories.care") }), t(entry.care)]),
    entry.link ? el("a", { className: "btn", href: entry.link, target: "_blank", rel: "sponsored noopener noreferrer", textContent: t("accessories.adLink") }) : null,
  ]);
}

export function accessoriesPage(root, entries = ACCESSORIES) {
  const groups = [...new Set(entries.map(e => e.group))];
  root.replaceChildren(
    el("div", { className: "cee-sec" }, [
      el("h1", { className: "cee-home-title", textContent: t("accessories.title") }),
      el("p", { textContent: t("accessories.lead") }),
      entries.some(e => e.link) ? el("p", { className: "cee-note", id: "cee-accessories-ad", textContent: t("accessories.ad") }) : null,
    ]),
    ...groups.map(group => el("section", { className: "cee-sec" }, [
      el("h2", { textContent: t(group) }),
      el("ul", { className: "ui-card-grid" }, entries.filter(e => e.group === group).map(card)),
    ])),
  );
}
