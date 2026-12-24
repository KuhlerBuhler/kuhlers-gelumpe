/** Small controls several pages build the same way. */
import { el } from "./fields.mjs";
import { icon } from "./icons.mjs";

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
