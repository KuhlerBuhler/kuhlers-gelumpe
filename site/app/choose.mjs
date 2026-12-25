/** A small dialog of things to do. */
import { el } from "./fields.mjs";
import { icon } from "./icons.mjs";
import { t } from "./i18n.mjs";

/**
 * One worded button per entry: [name, icon, label, run, danger]. The dialog closes before one of them runs. `meta` is the text above
 * them, a list of texts makes a paragraph each. Returns the dialog.
 */
export function choose(id, title, meta, entries) {
  const close = el("button", { type: "button", className: "btn icon ui-dialog-close", title: t("common.close") }, [icon("x")]);
  close.setAttribute("aria-label", t("common.close"));
  close.setAttribute("data-ui-dialog-close", "");
  const dialog = el("dialog", { className: "ui-dialog ui-dialog-narrow", id });
  dialog.setAttribute("aria-labelledby", `${id}-title`);
  const buttons = entries.filter(Boolean).map(([name, symbol, label, act, danger]) => {
    const b = el("button", { type: "button", className: danger ? "btn danger" : "btn", onclick: () => { dialog.close(); void act(); } }, [icon(symbol), el("span", { textContent: label })]);
    b.dataset.act = name;
    return b;
  });
  dialog.append(el("div", { className: "ui-dialog-box" }, [
    el("header", { className: "ui-dialog-head" }, [el("h2", { className: "ui-dialog-title cee-card-title", id: `${id}-title`, textContent: title }), close]),
    el("div", { className: "ui-dialog-body" }, [...[meta].flat().filter(Boolean).map(text => el("p", { className: "ui-dialog-text", textContent: text })), el("div", { className: "cee-card-acts" }, buttons)]),
  ]));
  dialog.addEventListener("close", () => dialog.remove(), { once: true });
  document.body.append(dialog);
  if (window.ui?.openDialog) window.ui.openDialog(dialog); else dialog.showModal();
  return dialog;
}

/**
 * The same as a question: `entries` without `run`; resolves to the name of the button pressed, null when the dialog is closed. The
 * answer comes once the dialog is out of the page, so a question that follows never stands beside the last one.
 */
export const askWhich = (id, title, meta, entries) => new Promise(done => {
  let which = null;
  choose(id, title, meta, entries.filter(Boolean).map(([name, symbol, label, danger]) => [name, symbol, label, () => { which = name; }, danger]))
    .addEventListener("close", () => done(which), { once: true });
});
