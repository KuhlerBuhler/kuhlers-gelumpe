/**
 * The page Dokumentation of the plugins: the pages of data/plugin-docs/pages.mjs, read from docs/ and shown one at a time, with
 * their list and the sections of the open one beside the text and a search over all of them. German readers get the German
 * pages, everyone else the English ones; French has a start page of its own.
 */
import { el } from "./fields.mjs";
import { t, language } from "./i18n.mjs";
import { parseMarkdown } from "./markdown.mjs";
import { DOC_GROUPS, DOC_PAGES, docPath } from "../../data/plugin-docs/pages.mjs";

const GROUP_TITLES = { start: "plugins.docs.start", reference: "plugins.docs.reference", device: "plugins.docs.device", more: "plugins.docs.more" };
const LANGUAGE_LINE = /^(Deutsche Version|Version française) \|/;
const PATHS = new Map(DOC_PAGES.flatMap(p => ["de", "en", "fr"].map(lang => [docPath(p.id, lang), p.id])));

/**
 * @param {{ names: HTMLElement, trail: (parts: any[]) => void, copy: (code: string) => void }} o the live list of names, which stands
 *   on the page `names` in place of its last section; the breadcrumb; what the copy button of an example does
 * @returns {{ node: HTMLElement, show: () => void }}
 */
export function pluginDocs({ names, trail, copy }) {
  const lang = language() === "de" ? "de" : "en";
  const pathOf = id => docPath(id, id === "start" && language() === "fr" ? "fr" : lang);

  const search = el("input", { className: "input", id: "cee-docs-search", type: "search", placeholder: t("plugins.docs.search"), spellcheck: false, autocomplete: "off" });
  search.setAttribute("aria-label", t("plugins.docs.search"));
  // The contents stand beside the text and scroll along; on a narrow window they fold above it.
  const list = el("div", { className: "ui-details-body" });
  const contents = el("details", { className: "ui-details cee-docs-toc", id: "cee-docs-toc" }, [el("summary", { textContent: t("plugins.docs.toc") }), list]);
  const wide = window.matchMedia?.("(min-width: 60rem)");
  const unfold = () => { contents.open = !!wide?.matches; };
  wide?.addEventListener?.("change", unfold);
  unfold();
  const article = el("article", { className: "cee-docs-article", id: "cee-docs-article" }, [el("p", { className: "muted", textContent: t("plugins.docs.loading") })]);
  const hits = el("ul", { className: "cee-docs-hits", id: "cee-docs-hits", hidden: true });
  const none = el("p", { className: "muted", id: "cee-docs-empty", hidden: true, textContent: t("plugins.docs.none") });
  const node = el("div", { className: "cee-plug-page cee-docs" }, [
    el("div", { className: "cee-docs-head" }, [search]),
    el("div", { className: "cee-docs-body" }, [contents, el("div", { className: "cee-docs-text" }, [hits, none, article])]),
  ]);

  /** id -> { id, title, sections: [{ title, id, level, node, text }] }, in reading order. */
  const pages = new Map();
  let open = null;
  let loading = false;

  function read(page, source) {
    const path = pathOf(page.id);
    const { blocks } = parseMarkdown(source, {
      onJump: anchor => jumpTo(`doc-${anchor}`),
      linkTo(href) {
        const url = new URL(href, `http://docs/${path}`);
        const id = PATHS.get(url.pathname.slice(1));
        return id && pages.has(id) ? () => openPage(id, url.hash ? `doc-${decodeURIComponent(url.hash.slice(1))}` : null) : null;
      },
      onCopy: copy,
    });
    const sections = [];
    for (const { node: block, heading } of blocks) {
      if (LANGUAGE_LINE.test(block.textContent)) continue;
      if (!sections.length || heading && heading.level <= 3) {
        sections.push({ title: heading?.text ?? "", id: heading?.id ?? "", level: heading?.level ?? 1, node: el("section", { className: "cee-doc-section" }) });
      }
      sections.at(-1).node.append(block);
    }
    if (page.id === "names") sections.at(-1).node.replaceChildren(sections.at(-1).node.firstElementChild, names);
    for (const s of sections) s.text = s.node.textContent.toLowerCase();
    return { id: page.id, title: sections[0]?.title || page.title[lang], sections };
  }

  function mark() {
    const top = node.getBoundingClientRect().top + 8;
    let at = null;
    for (const h of article.hidden ? [] : article.querySelectorAll(".cee-doc-heading")) if (h.getBoundingClientRect().top <= top) at = h; else break;
    for (const b of list.querySelectorAll("button[data-target]")) b.toggleAttribute("aria-current", !!at && b.dataset.target === at.id);
  }
  node.addEventListener("scroll", mark, { passive: true });

  const link = (label, go) => el("button", { type: "button", className: "cee-text-link", textContent: label, onclick: go });

  function drawContents() {
    list.replaceChildren(...DOC_GROUPS.map(group => {
      const items = DOC_PAGES.filter(p => p.group === group && pages.has(p.id)).map(p => {
        const page = pages.get(p.id);
        const button = link(page.title, () => { if (!wide?.matches) contents.open = false; openPage(p.id); });
        if (page !== open) return el("li", {}, [button]);
        button.setAttribute("aria-current", "page");
        const sections = page.sections.filter(s => s.level > 1).map(s => {
          const b = link(s.title, () => { if (!wide?.matches) contents.open = false; jumpTo(s.id); });
          b.dataset.target = s.id;
          return el("li", { className: `cee-doc-toc-${s.level}` }, [b]);
        });
        return el("li", {}, [button, sections.length ? el("ul", { className: "cee-doc-toc" }, sections) : null].filter(Boolean));
      });
      return items.length ? el("div", { className: "cee-docs-group" }, [el("p", { className: "cee-docs-group-title", textContent: t(GROUP_TITLES[group]) }), el("ul", { className: "cee-doc-toc" }, items)]) : null;
    }).filter(Boolean));
  }

  function jumpTo(id) {
    clearSearch();
    document.getElementById(id)?.scrollIntoView({ block: "start" });
  }

  function crumbs() {
    trail(open && open.id !== "start" ? [{ text: t("plugins.page.docs"), go: () => openPage("start") }, open.title] : [t("plugins.page.docs")]);
  }

  function openPage(id, anchor = null) {
    open = pages.get(id);
    clearSearch();
    article.replaceChildren(...open.sections.map(s => s.node));
    drawContents();
    crumbs();
    node.scrollTo({ top: 0 });
    if (anchor) jumpTo(anchor);
  }

  function clearSearch() {
    if (!search.value) return;
    search.value = "";
    find();
  }

  /** Sections of every page that hold all the words, those that hold them in the title first. */
  function find() {
    const words = search.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
    article.hidden = words.length > 0;
    hits.hidden = !words.length;
    none.hidden = true;
    if (!words.length) { hits.replaceChildren(); return; }
    const found = [...pages.values()].flatMap(page => page.sections.map(section => ({ page, section }))).filter(({ section }) => words.every(w => section.text.includes(w)));
    const inTitle = ({ section }) => words.every(w => section.title.toLowerCase().includes(w));
    hits.replaceChildren(...[...found.filter(inTitle), ...found.filter(f => !inTitle(f))].map(({ page, section }) => {
      const first = section.node.querySelector(":scope > p, :scope > .cee-doc-list > li");
      const where = section.title === page.title ? null : el("span", { className: "muted", textContent: page.title });
      return el("li", { className: "cee-docs-hit" }, [
        el("span", { className: "cee-docs-hit-head" }, [link(section.title, () => openPage(page.id, section.id)), where].filter(Boolean)),
        first ? el("span", { className: "cee-docs-hit-text", textContent: first.textContent }) : null,
      ].filter(Boolean));
    }));
    none.hidden = found.length > 0;
  }
  search.addEventListener("input", () => { node.scrollTo({ top: 0 }); find(); mark(); });

  async function load() {
    if (loading || pages.size) return;
    loading = true;
    try {
      const sources = await Promise.all(DOC_PAGES.map(async page => {
        const res = await fetch(new URL(`../../docs/${pathOf(page.id)}`, import.meta.url));
        if (!res.ok) throw new Error(`${pathOf(page.id)}: ${res.status}`);
        return res.text();
      }));
      // The ids are known before a page is read, so a link finds pages that come later.
      for (const page of DOC_PAGES) pages.set(page.id, null);
      DOC_PAGES.forEach((page, i) => pages.set(page.id, read(page, sources[i])));
      openPage("start");
    } catch {
      pages.clear();
      article.replaceChildren(el("p", { className: "cee-error", textContent: t("plugins.docs.failed") }));
    } finally {
      loading = false;
    }
  }

  return { node, show() { crumbs(); load(); } };
}
