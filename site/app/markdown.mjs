/**
 * A small Markdown reader for the docs the page shows (docs/plugins.md, docs/plugins/): headings, paragraphs, lists, tables,
 * code blocks, quotes, and code, bold, italic and links inside text. It builds DOM nodes, never HTML text, so a doc cannot
 * inject markup; a line that is only an HTML comment or an anchor shows nothing. Links to http(s) open in a new tab, links to a
 * heading of the same doc go to `onJump(id)`, links to another doc to what `linkTo(href)` returns; without that they come out
 * as their label. With `onCopy(code)` every code block has a copy button.
 */
import { el } from "./fields.mjs";
import { icon } from "./icons.mjs";
import { t } from "./i18n.mjs";
import { highlightLines } from "../../src/script/highlight.mjs";
import { BUTTONS } from "../../data/panel.mjs";

export const slug = text => text.toLowerCase().replace(/[^\p{L}\p{N}\s-]/gu, "").trim().replace(/\s+/g, "-");

/** Plugin code as nodes, coloured like the editor: the same tokenizer, the same token classes. */
export const pluginCode = source => highlightLines(source).flatMap((pieces, i) => [
  ...(i ? ["\n"] : []),
  ...pieces.map(([text, type]) => type ? el("span", { className: type.split(".").map(tag => `tok-${tag}`).join(" "), textContent: text }) : text),
]);

const INLINE = /(`[^`]+`)|(\*\*[^*]+\*\*)|(\[[^\]]+\]\([^)]+\))|(\*[^*\s][^*]*\*)/g;

/** The keys printed on the device (EXIT, SHIFT, PART ERASE ...), longest first, so a name in running text shows as a key. */
const KEY_NAMES = BUTTONS.map(b => b.label).filter(l => /^[A-Z][A-Z ]+$/.test(l)).sort((a, b) => b.length - a.length);
const KEYS = new RegExp(`\\b(${KEY_NAMES.join("|")})\\b(?!-[A-Za-z])`, "g");

function keys(text) {
  const out = [];
  let last = 0;
  for (const m of text.matchAll(KEYS)) {
    if (m.index > last) out.push(text.slice(last, m.index));
    out.push(el("kbd", { className: "cee-key", textContent: m[0] }));
    last = m.index + m[0].length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

function inline(text, links) {
  const jump = (label, go) => el("button", { type: "button", className: "cee-text-link cee-doc-jump", onclick: go }, inline(label, links));
  const out = [];
  let last = 0;
  for (const m of text.matchAll(INLINE)) {
    if (m.index > last) out.push(...keys(text.slice(last, m.index)));
    const [token] = m;
    if (m[1]) out.push(el("code", {}, token.slice(1, -1).split(/(?<=\.)(?=[a-zA-Z])/).flatMap((part, i) => (i ? [el("wbr"), part] : [part]))));
    else if (m[2]) out.push(el("strong", {}, inline(token.slice(2, -2), links)));
    else if (m[3]) {
      const [, label, href] = /^\[([^\]]+)\]\(([^)]+)\)$/.exec(token);
      if (/^https?:/.test(href)) out.push(el("a", { className: "cee-text-link", href, target: "_blank", rel: "noopener noreferrer" }, inline(label, links)));
      else if (href.startsWith("#")) out.push(jump(label, () => links.onJump(href.slice(1))));
      else {
        const go = links.linkTo(href);
        out.push(...(go ? [jump(label, go)] : inline(label, links)));
      }
    } else out.push(el("em", {}, inline(token.slice(1, -1), links)));
    last = m.index + token.length;
  }
  if (last < text.length) out.push(...keys(text.slice(last)));
  return out;
}

/** Splits a table row at the bars that are not inside a code span. */
function cells(line) {
  const out = [];
  let cell = "";
  let code = false;
  for (const ch of line.trim().replace(/^\||\|$/g, "")) {
    if (ch === "`") code = !code;
    if (ch === "|" && !code) { out.push(cell.trim()); cell = ""; } else cell += ch;
  }
  out.push(cell.trim());
  return out;
}

const isTableStart = (line, next) => line.trim().startsWith("|") && /^\s*\|?[\s:|-]+\|[\s:|-]*$/.test(next ?? "") && next.includes("-");
const NOTHING = /^(<!--.*-->|<a id="[^"]*"><\/a>)$/;
const LIST = /^(\s*)(?:[-*]|\d+\.)\s+/;

/**
 * @returns {{ blocks: {node: HTMLElement, heading?: {level: number, text: string, id: string}}[] }}
 */
export function parseMarkdown(source, { onJump = () => {}, linkTo = () => null, onCopy = null } = {}) {
  const links = { onJump, linkTo };
  const lines = source.replace(/\r/g, "").split("\n");
  const blocks = [];
  const add = (node, heading) => blocks.push({ node, heading });
  for (let i = 0; i < lines.length;) {
    const line = lines[i];
    if (!line.trim() || NOTHING.test(line.trim())) { i++; continue; }
    const fence = /^```(\w*)/.exec(line);
    if (fence) {
      const body = [];
      for (i++; i < lines.length && !lines[i].startsWith("```"); i++) body.push(lines[i]);
      i++;
      const code = body.join("\n");
      const pre = el("pre", { className: "cee-doc-code", tabIndex: 0 }, [el("code", {}, fence[1] === "js" ? pluginCode(code) : [code])]);
      if (!onCopy) { add(pre); continue; }
      const copy = el("button", { type: "button", className: "btn icon cee-doc-copy", title: t("plugins.names.copy"), onclick: () => onCopy(code) }, [icon("copy")]);
      copy.setAttribute("aria-label", t("plugins.names.copy"));
      add(el("div", { className: "cee-doc-example" }, [pre, copy]));
      continue;
    }
    const heading = /^(#{1,4})\s+(.*)$/.exec(line);
    if (heading) {
      const text = heading[2].replace(/`/g, "");
      const level = heading[1].length;
      add(el(`h${Math.min(level + 1, 6)}`, { className: "cee-doc-heading", id: `doc-${slug(text)}` }, inline(heading[2], links)), { level, text, id: `doc-${slug(text)}` });
      i++;
      continue;
    }
    if (isTableStart(line, lines[i + 1])) {
      const head = cells(line);
      const rows = [];
      for (i += 2; i < lines.length && lines[i].trim().startsWith("|"); i++) rows.push(cells(lines[i]));
      add(el("div", { className: "cee-doc-table", tabIndex: 0 }, [el("table", { className: "cee-names" }, [
        el("thead", {}, el("tr", {}, head.map(h => el("th", { scope: "col" }, inline(h, links))))),
        el("tbody", {}, rows.map(r => el("tr", {}, r.map(c => el("td", {}, inline(c, links)))))),
      ])]));
      continue;
    }
    if (LIST.test(line)) {
      const ordered = /^\s*(\d+)\./.exec(line);
      const items = [];
      while (i < lines.length && lines[i].trim()) {
        if (LIST.test(lines[i])) items.push(lines[i].replace(LIST, "").trim());
        else items[items.length - 1] += ` ${lines[i].trim()}`;
        i++;
      }
      add(el(ordered ? "ol" : "ul", { className: "cee-doc-list", ...(ordered ? { start: Number(ordered[1]) } : {}) }, items.map(t => el("li", {}, inline(t, links)))));
      continue;
    }
    if (line.startsWith(">")) {
      const body = [];
      for (; i < lines.length && lines[i].startsWith(">"); i++) body.push(lines[i].replace(/^>\s?/, ""));
      add(el("blockquote", { className: "cee-doc-quote" }, inline(body.join(" "), links)));
      continue;
    }
    if (/^-{3,}$/.test(line.trim())) { i++; continue; }
    const body = [];
    while (i < lines.length && lines[i].trim() && !/^(```|#{1,4}\s|>)/.test(lines[i]) && !LIST.test(lines[i]) && !NOTHING.test(lines[i].trim()) && !isTableStart(lines[i], lines[i + 1])) body.push(lines[i++].trim());
    if (!body.length) body.push(lines[i++].trim());
    add(el("p", {}, inline(body.join(" "), links)));
  }
  return { blocks };
}
