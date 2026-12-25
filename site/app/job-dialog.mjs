/** A narrow window whose pages follow each other, and that shows the progress of work it waits for. */
import { el } from "./fields.mjs";
import { icon } from "./icons.mjs";
import { t } from "./i18n.mjs";

/**
 * @param {{ id: string, title: string, toast: (text: string, tone: string) => void }} options
 * @returns {{ dialog: HTMLDialogElement, page: (body: Node[], foot?: Node[]) => void, run: Function, open: () => Promise<void> }}
 *   page: shows a page; open: opens the window and settles once it is closed
 */
export function jobDialog({ id, title, toast }) {
  let busy = false;
  const body = el("div", { className: "ui-dialog-body" });
  const foot = el("footer", { className: "ui-dialog-foot", hidden: true });
  const close = el("button", { type: "button", className: "btn icon ui-dialog-close", title: t("common.close"), ariaLabel: t("common.close"), onclick: () => dialog.close() }, [icon("x")]);
  const heading = el("h2", { className: "ui-dialog-title", id: `${id}-title`, textContent: title });
  const dialog = el("dialog", { className: "ui-dialog ui-dialog-narrow", id }, [el("div", { className: "ui-dialog-box" }, [el("header", { className: "ui-dialog-head" }, [heading, close]), body, foot])]);
  dialog.setAttribute("aria-labelledby", heading.id);
  dialog.addEventListener("cancel", e => { if (busy) e.preventDefault(); });

  function page(content, actions = []) {
    body.replaceChildren(...content.filter(Boolean));
    foot.replaceChildren(...actions.filter(Boolean));
    foot.hidden = !foot.childElementCount;
  }
  return {
    dialog, page,
    /** Runs `work(step)` with its progress in the window, which stays open meanwhile; `stop` (an AbortController) adds a button. Undefined when it failed. */
    async run(text, work, stop) {
      busy = true;
      dialog.dataset.uiStatic = "";
      close.hidden = true;
      const bar = el("div", { className: "ui-progress", role: "progressbar" }, [el("span", { className: "ui-progress-bar" })]);
      const line = el("span", { className: "ui-job-meta" });
      page([el("div", { className: "ui-job" }, [el("div", { className: "ui-job-head" }, el("span", { className: "ui-job-name", textContent: text })), bar, line])],
        [stop && el("button", { type: "button", className: "btn", textContent: t("common.cancel"), onclick: () => stop.abort() })]);
      window.ui?.setProgress(bar, null, text);
      try { return await work((phase, done, total) => { line.textContent = phase; window.ui?.setProgress(bar, total ? Math.round((done / total) * 100) : null, text); }); }
      catch (e) { toast(stop?.signal.aborted ? t("common.aborted") : e?.message ?? String(e), stop?.signal.aborted ? "info" : "error"); return undefined; }
      finally { busy = false; delete dialog.dataset.uiStatic; close.hidden = false; }
    },
    open() {
      document.body.append(dialog);
      if (window.ui?.openDialog) window.ui.openDialog(dialog); else dialog.showModal();
      return new Promise(done => dialog.addEventListener("close", () => { dialog.remove(); done(); }, { once: true }));
    },
  };
}

/** The buttons of the ways a window offers, one below the other: [id, symbol, text, act, disabled]. */
export const wayButtons = ways => el("div", { className: "cee-card-acts" }, ways.map(([id, symbol, text, act, disabled = false]) => {
  const button = el("button", { type: "button", className: "btn", disabled, onclick: act }, [icon(symbol), el("span", { textContent: text })]);
  button.dataset.way = id;
  return button;
}));
/** A field of such a window: its label over the control; with `id` the label belongs to it. */
export const dialogField = (text, control, id) => el("div", { className: "ui-field" }, [el(id ? "label" : "span", { className: "ui-field-label", textContent: text, ...(id ? { htmlFor: id } : {}) }), control]);
/** The symbols of the places samples lie, by the kind of a SamplePlace. */
export const PLACE_SYMBOL = { device: "usb", card: "sdCard", emulator: "chip" };
