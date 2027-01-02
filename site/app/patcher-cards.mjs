/**
 * The choices of the Patcher as cards, for both its ways: the Electribe 2's (patcher.mjs) and the ESX-1's
 * (patcher-esx.mjs). Cards are ui-card (site/design): the chosen one is framed with a tick on its corner (patcher.css).
 */
import { el } from "./fields.mjs";
import { icon } from "./icons.mjs";
import { t } from "./i18n.mjs";

/** The tick on the corner of a chosen card, drawn by patcher.css only while the card is chosen. */
export function mark() {
  const m = el("span", { className: "ui-card-mark" }, [icon("check")]);
  m.setAttribute("aria-hidden", "true");
  return m;
}

/** A list item inside a radiogroup is only layout: role none, so the group holds its radios directly. */
export function choiceItem(children) {
  const li = el("li", {}, children);
  li.setAttribute("role", "none");
  return li;
}

/**
 * A group of cards to choose one from (role radiogroup): the arrow keys move the choice, Space and Enter take it. With
 * `leads` a choice opens the next page, so the arrow keys only move the focus.
 */
export function choiceGroup(id, label, { leads = false } = {}) {
  const ul = el("ul", { className: "ui-card-grid", id });
  ul.setAttribute("role", "radiogroup");
  ul.setAttribute("aria-label", label);
  ul.addEventListener("keydown", e => {
    const step = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[e.key];
    if (!step) return;
    const cards = [...ul.querySelectorAll("[role=radio]:not([aria-disabled=true])")];
    const at = cards.indexOf(document.activeElement);
    if (at < 0) return;
    e.preventDefault();
    const to = cards[(at + step + cards.length) % cards.length];
    to.focus();
    if (!leads) to.click();
  });
  return ul;
}

/** One card of a group: chooses `value` with `onPick`; a `locked` one says why it cannot be chosen and takes no click. */
export function choiceCard(id, value, children, onPick, { device, locked } = {}) {
  const b = el("button", { type: "button", className: `ui-card ui-card--selected${device ? " ui-card--media" : ""}`, id }, [...children, mark()]);
  b.setAttribute("role", "radio");
  b.setAttribute("aria-checked", "false");
  b.dataset.value = value;
  if (device) { b.dataset.media = "side"; b.dataset.device = device; }
  if (locked) b.setAttribute("aria-disabled", "true");
  b.addEventListener("click", () => { if (!locked) onPick(value); });
  return choiceItem([b]);
}

/** The chosen card of a group checked, and the one the Tab key lands on: the chosen one, else the first that can be chosen. */
export function markChoices(ul, chosen) {
  const cards = [...ul.querySelectorAll("[role=radio]")];
  const first = cards.find(c => c.dataset.value === chosen) ?? cards.find(c => c.getAttribute("aria-disabled") !== "true");
  for (const c of cards) {
    c.setAttribute("aria-checked", String(c.dataset.value === chosen));
    c.tabIndex = c === first ? 0 : -1;
  }
}

/** The name and the line under it of a card. */
export function cardText(name, sub) {
  return [el("strong", { className: "ui-card-title", textContent: t(name) }), el("span", { textContent: t(sub) })];
}

/**
 * Draws the steps of a way into the list `way`; a click on one with `open` runs it.
 * @param {{ label: string, state: "current"|"done"|"error"|"todo", open: (() => void)|null }[]} steps
 */
export function drawWay(way, steps) {
  way.replaceChildren(...steps.map(({ label, state, open }, i) => {
    const step = el(open ? "button" : "div", { className: "cee-patch-way-step", ...(open ? { type: "button", onclick: open } : {}) }, [
      el("span", { className: "cee-patch-way-n", textContent: state === "done" ? "✓" : String(i + 1) }), el("span", { textContent: t(label) }),
    ]);
    step.dataset.state = state;
    if (state === "current") step.setAttribute("aria-current", "step");
    return el("li", {}, step);
  }));
}
