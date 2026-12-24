/** The page Zubehör: what one needs around the Electribe 2, a card per thing. The entries are in data/accessories.mjs. */
import { ACCESSORIES, PARTNER_LINKS } from "../../data/accessories.mjs";
import { el } from "./fields.mjs";
import { icon } from "./icons.mjs";
import { t } from "./i18n.mjs";

function offer(entry, partner) {
  const label = t(partner ? "accessories.adLink" : "accessories.shopLink");
  const link = el("a", { className: "btn cee-accessory-link", href: entry.link, target: "_blank", rel: `${partner ? "sponsored " : ""}noopener noreferrer`, textContent: label });
  link.setAttribute("aria-label", `${label}: ${entry.product}`);
  return [el("p", {}, [t("accessories.example"), entry.product]), link];
}

function card(entry, partner) {
  return el("li", { className: "ui-card ui-card--static", id: `cee-accessory-${entry.id}` }, [
    el("div", { className: "ui-card-head" }, [icon(entry.icon), el("h3", { textContent: t(entry.title) })]),
    el("p", { textContent: t(entry.text) }),
    el("p", { className: "cee-accessory-care" }, [el("strong", { textContent: t("accessories.care") }), t(entry.care)]),
    ...(entry.link ? offer(entry, partner) : []),
  ]);
}

export function accessoriesPage(root, entries = ACCESSORIES, partner = PARTNER_LINKS) {
  const groups = [...new Set(entries.map(e => e.group))];
  root.replaceChildren(
    el("div", { className: "cee-sec" }, [
      el("h1", { className: "cee-home-title", textContent: t("accessories.title") }),
      el("p", { textContent: t("accessories.lead") }),
      partner ? el("p", { className: "cee-note", id: "cee-accessories-ad", textContent: t("accessories.ad") }) : null,
    ]),
    ...groups.map(group => el("section", { className: "cee-sec" }, [
      el("h2", { textContent: t(group) }),
      el("ul", { className: "ui-card-grid" }, entries.filter(e => e.group === group).map(e => card(e, partner))),
    ])),
  );
}
