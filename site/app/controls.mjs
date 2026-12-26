/** Small controls several pages build the same way. */
import { el } from "./fields.mjs";
import { icon } from "./icons.mjs";
import { t } from "./i18n.mjs";

/** A ui-segmented choice; `options` as [value, text, icon?], the first one is chosen. */
export function segmented(name, options, label) {
  const inputs = options.map(([value], i) => el("input", { type: "radio", name, value, id: `${name}-${value}`, checked: i === 0 }));
  const node = el("div", { className: "ui-segmented", id: name }, options.map(([, text, glyph], i) => el("label", { className: "ui-segmented-option", title: glyph ? text : "" }, [inputs[i], el("span", {}, glyph ? [icon(glyph), el("span", { textContent: text })] : text)])));
  node.setAttribute("role", "radiogroup");
  node.setAttribute("aria-label", label);
  return { node, inputs, value: () => inputs.find(i => i.checked)?.value };
}

/** A button with a symbol and its text; on a phone only the symbol shows. */
export const symbolButton = (id, glyph, text) => el("button", { type: "button", className: "btn cee-symbol-button", id, title: text }, [icon(glyph), el("span", { textContent: text })]);
export const iconButton = (id, glyph, label) => {
  const b = el("button", { type: "button", className: "btn icon", id, title: label }, [icon(glyph)]);
  b.setAttribute("aria-label", label);
  return b;
};

const ARMED_MS = 4000;
/**
 * A trash can for things deleted in a row, without a dialog: the first click turns it into a tick, the second one runs
 * `onDelete`. It turns back after a while, when the mouse or the focus leaves it, and on Escape.
 */
export function twoClickDelete(label, sureLabel, onDelete) {
  const b = iconButton("", "trash", label);
  let armed = false;
  let timer = 0;
  const arm = on => {
    clearTimeout(timer);
    if (on) timer = setTimeout(arm, ARMED_MS, false);
    if (on === armed) return;
    armed = on;
    b.classList.toggle("danger", on);
    b.title = on ? sureLabel : label;
    b.setAttribute("aria-label", b.title);
    b.replaceChildren(icon(on ? "check" : "trash"));
  };
  b.classList.add("cee-two-click");
  b.addEventListener("click", () => {
    const sure = armed;
    arm(!sure);
    if (sure) onDelete();
  });
  // A finger leaves the button after every tap.
  b.addEventListener("pointerleave", event => { if (event.pointerType === "mouse") arm(false); });
  b.addEventListener("blur", () => arm(false));
  b.addEventListener("keydown", event => { if (event.key === "Escape") arm(false); });
  return b;
}

/** The name of an own piece, edited in place: a pencil before it, the field as wide as the longest name. */
export function nameField(input) {
  input.style.setProperty("--cee-name-length", input.maxLength);
  return el("label", { className: "ui-input cee-bk-name-field" }, [icon("pencil"), input]);
}

/** One way to begin on a creator's page: the whole card is the button. */
export const startCard = (id, symbol, title, text, onclick) => el("li", { className: "ui-card" }, [
  el("div", { className: "ui-card-head" }, [icon(symbol), el("h3", {}, el("button", { type: "button", className: "ui-card-link", id, textContent: title, onclick }))]),
  el("p", { textContent: text }),
]);

/** The trash can of an own piece, above the button that reaches over its card. */
export function trashButton(label, onclick) {
  const b = el("button", { type: "button", className: "btn icon sm cee-bk-trash", title: label, onclick }, [icon("trash")]);
  b.setAttribute("aria-label", label);
  return b;
}

/**
 * A history in `list` that shows five at a time (site/design/COMPONENTS.md, Lange Listen). `cut` gives the rows to show,
 * `render` is called when more are asked for.
 */
export function loadMore(list, render) {
  const STEP = 5;
  let shown = STEP;
  const button = el("button", { type: "button", className: "btn sm", onclick: () => {
    const next = list.children.length;
    shown += STEP;
    render();
    // The button is gone with the last rows; the keyboard goes on in the first new one.
    if (node.hidden) list.children[next]?.querySelector("button")?.focus({ preventScroll: true });
  } });
  const node = el("div", { className: "actions", hidden: true }, button);
  return { node, cut(rows) {
    node.hidden = rows.length <= shown;
    button.textContent = t("sampleset.more", { count: rows.length - shown });
    return rows.slice(0, shown);
  } };
}
