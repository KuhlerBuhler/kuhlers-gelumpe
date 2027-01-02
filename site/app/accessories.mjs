/** The page Zubehör: what one needs around the Electribe 2, a card per thing. The entries are in data/accessories.mjs. */
import { ACCESSORIES, PARTNER_LINKS } from "../../data/accessories.mjs";
import { getConsent, subscribeConsent, track } from "./analytics.mjs";
import { el } from "./fields.mjs";
import { icon } from "./icons.mjs";
import { t } from "./i18n.mjs";

function offer(entry, partner) {
  const label = t(partner ? "accessories.adLink" : "accessories.shopLink");
  const link = el("a", { className: "btn cee-accessory-link", href: entry.link, target: "_blank", rel: `${partner ? "sponsored " : ""}noopener noreferrer`, textContent: label });
  const clicked = () => track("accessory_clicked", { item_id: entry.id });
  link.addEventListener("click", clicked);
  link.addEventListener("auxclick", event => { if (event.button === 1) clicked(); });
  link.setAttribute("aria-label", `${label}: ${entry.product}`);
  return [el("p", {}, [t("accessories.example"), entry.product]), link];
}

/** The picture of the product. The icon stands in its place without one, until it has loaded and when it does not load. */
function picture(entry) {
  const tile = el("div", { className: "cee-accessory-picture" }, [icon(entry.icon)]);
  if (!entry.image) return el("figure", { className: "ui-card-media cee-accessory-media" }, [tile]);
  const source = el("figcaption", { textContent: t("accessories.source") });
  tile.append(el("img", {
    alt: entry.product, loading: "lazy", referrerPolicy: "no-referrer", crossOrigin: "anonymous",
    onload() { tile.classList.add("cee-accessory-loaded"); },
    onerror() { this.remove(); source.remove(); },
    // Last: the request starts with src and takes the settings above.
    src: entry.image,
  }));
  return el("figure", { className: "ui-card-media cee-accessory-media" }, [tile, source]);
}

function card(entry, partner) {
  return el("li", { className: "ui-card ui-card--media ui-card--static", id: `cee-accessory-${entry.id}` }, [
    picture(entry),
    el("h3", { textContent: t(entry.title) }),
    el("p", { textContent: t(entry.text) }),
    el("p", { className: "cee-accessory-care" }, [el("strong", { textContent: t("accessories.care") }), t(entry.care)]),
    ...(entry.link ? offer(entry, partner) : []),
  ]);
}

function observeProducts(root) {
  if (!globalThis.IntersectionObserver) return;
  const visible = new Set();
  const view = card => track("accessory_viewed", { item_id: card.id.slice("cee-accessory-".length) });
  const observer = new IntersectionObserver(entries => {
    for (const { target, isIntersecting, intersectionRatio } of entries) {
      if (!isIntersecting || intersectionRatio < 0.5) visible.delete(target);
      else if (!visible.has(target)) {
        visible.add(target);
        view(target);
      }
    }
  }, { threshold: 0.5 });
  for (const link of root.querySelectorAll(".cee-accessory-link")) observer.observe(link.closest("li"));
  let enabled = getConsent().app;
  subscribeConsent(choice => {
    if (choice.app && !enabled) visible.forEach(view);
    enabled = choice.app;
  });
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
  observeProducts(root);
}
