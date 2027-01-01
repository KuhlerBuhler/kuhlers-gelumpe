/**
 * The model of a tool: a line on what is chosen and still to load, the dialog to change it, and the question before a
 * load. The sound models ask for the licence of Stability AI in that question.
 */
import { el } from "./fields.mjs";
import { t } from "./i18n.mjs";
import { twoClickDelete } from "./controls.mjs";
import { icon } from "./icons.mjs";
import { showJob, size } from "./job.mjs";
import { aiError } from "./ai-client.mjs";
import { beginOperation } from "./analytics-transfer.mjs";
import { fitOf, memoryGb, modelFor, recommended } from "../../src/ai-fit.mjs";

const AGREED = "cee.ai.stability";
const PAPERS = "https://huggingface.co/stabilityai/stable-audio-3-optimized/blob/main";
const NOTICE = "This Stability AI Model is licensed under the Stability AI Community License, Copyright © Stability AI Ltd. All Rights Reserved";

const kept = key => { try { return localStorage.getItem(key); } catch { return null; } };
const keep = (key, value) => { try { if (value === null) localStorage.removeItem(key); else localStorage.setItem(key, value); } catch {} };
const link = (text, href) => el("a", { className: "cee-text-link", href, target: "_blank", rel: "noopener noreferrer", textContent: text });

/** "Powered by Stability AI" and the licence: the licence asks for both on the page. */
export const stabilityLine = more => el("p", { className: "muted cee-ai-credit", id: "cee-ai-credit" }, ["Powered by Stability AI. ", link(t("ai.licence"), `${PAPERS}/LICENSE.md`), more]);

function openDialog(id, title, body, foot = null) {
  const close = el("button", { type: "button", className: "btn icon ui-dialog-close", title: t("common.close"), ariaLabel: t("common.close") }, icon("x"));
  close.setAttribute("data-ui-dialog-close", "");
  const dialog = el("dialog", { className: "ui-dialog", id }, el("form", { method: "dialog", className: "ui-dialog-box" }, [
    el("header", { className: "ui-dialog-head" }, [el("h2", { className: "ui-dialog-title", id: `${id}-title`, textContent: title }), close]),
    el("div", { className: "ui-dialog-body" }, body),
    foot ? el("footer", { className: "ui-dialog-foot" }, foot) : null,
  ]));
  dialog.setAttribute("aria-labelledby", `${id}-title`);
  dialog.addEventListener("close", () => dialog.remove(), { once: true });
  document.body.append(dialog);
  window.ui.openDialog(dialog);
  return dialog;
}

/** The question before the load of a model; resolves to whether it may start. */
function askLoad(model, stability) {
  const licence = stability && kept(AGREED) !== "1";
  const text = value => el("p", { className: "ui-dialog-text", textContent: value });
  const bytes = { size: size(model.missing) };
  const label = licence ? t("ai.licence.agree", bytes) : t(model.missing < model.size ? "ai.resume" : "ai.get", bytes);
  return new Promise(resolve => {
    const dialog = openDialog("cee-ai-load", t("ai.load.title"), [
      text(t("ai.load.text")),
      ...(licence ? [
        text(t("ai.licence.text")),
        el("ul", { className: "cee-ai-papers" }, [
          el("li", {}, link("Stability AI Community License", `${PAPERS}/LICENSE.md`)),
          el("li", {}, link("Stability AI Acceptable Use Policy", "https://stability.ai/use-policy")),
          el("li", {}, link("Gemma Terms of Use", "https://ai.google.dev/gemma/terms")),
          el("li", {}, link(t("ai.licence.register"), "https://stability.ai/community-license")),
        ]),
        el("p", { className: "muted cee-ai-credit", lang: "en", textContent: NOTICE }),
      ] : []),
    ], [
      el("button", { type: "submit", className: "btn", value: "cancel", textContent: t("common.cancel") }),
      el("button", { type: "submit", className: "btn cee-primary", id: "cee-ai-load-go", value: "yes", textContent: label }),
    ]);
    dialog.addEventListener("close", () => {
      const yes = dialog.returnValue === "yes";
      if (yes && licence) keep(AGREED, "1");
      resolve(yes);
    }, { once: true });
  });
}

/**
 * What runs for a tool, in the place of its buttons. The function it returns takes `{ key, name, done, total, line, cancel }`
 * (see showJob), or null when nothing runs and the buttons come back.
 */
export function progressSlot(tool, job, actions) {
  let shown = null;
  let step = null;
  return what => {
    const from = actions.hidden ? job : actions;
    const focused = !from.hidden && from.contains(document.activeElement);
    if (what && shown !== what.key) step = showJob(job, what.name, { id: `cee-${tool}-stop`, cancel: what.cancel });
    shown = what?.key ?? null;
    job.hidden = !what;
    actions.hidden = !!what;
    if (what) step(what.done, what.total, what.line);
    // The button that was pressed is gone; the keyboard goes on in what stands in its place.
    if (focused && (from.hidden || !from.contains(document.activeElement))) (what ? job : actions).querySelector("button:not([hidden], :disabled)")?.focus({ preventScroll: true });
  };
}

/**
 * @param {ReturnType<import("./ai-client.mjs").aiClient>} client
 * @param {{ tool: string, words: Record<string, { title: string, text: string }>, toast: Function, stability?: boolean, suits?: (id: string) => boolean, onChange: () => void }} options words: the keys of each model's name and what it gives; suits: which models can do what the page is set to; onChange runs with every new status and choice
 */
export function toolModel(client, { tool, words, toast, stability = false, suits = () => true, onChange }) {
  const PICKED = `cee.ai.${tool}`;
  let picked = kept(PICKED);
  /** The one shown last: it stays when the page is set to something else it can do as well. */
  let last = null;
  /** What goes on once the model it asked for is there. */
  let waiting = null;
  /** Draws the open dialog again. */
  let redraw = null;

  const all = () => client.status?.models.filter(m => m.tool === tool) ?? [];
  const mine = () => all().filter(m => suits(m.id));
  /** The status with only the models that suit. */
  const suited = () => ({ ...client.status, models: mine() });
  const now = () => mine().find(m => m.id === modelFor(tool, suited(), suits(picked) ? picked : last)) ?? null;
  const usable = model => ["ok", "installed"].includes(fitOf(model, client.status));

  /** Why a model cannot run here, or what is still to load; empty for one that is ready. */
  function state(model) {
    const fit = fitOf(model, client.status);
    if (fit === "system") return t("ai.fit.system");
    if (fit === "memory") return t("ai.fit.memory", { need: model.ram, have: memoryGb(client.status.hardware.memory) });
    if (fit === "space") return t("ai.fit.space", { need: size(model.missing), free: size(client.status.free) });
    return fit === "installed" ? "" : t("ai.missing", { size: size(model.missing) });
  }
  function pick(id) { picked = id; keep(PICKED, id); update(); }
  async function remove(id) {
    if (last === id) last = null;
    if (picked === id) pick(null);
    await client.run("ai_remove", { model: id }).catch(code => toast(aiError(code), "error"));
  }

  const note = el("p", { className: "ui-field-help", id: `cee-${tool}-model`, hidden: true });
  const change = el("button", { type: "button", className: "btn", id: `cee-${tool}-change`, hidden: true, textContent: t("ai.change"), onclick: () => choose() });
  const erase = el("button", { type: "button", className: "cee-text-link cee-link-button", id: `cee-${tool}-drop`, textContent: t("ai.drop"), onclick: async () => {
    const { id } = now();
    if (await window.ui.confirm({ title: t("ai.drop.title"), text: t("ai.remove.text"), danger: true, confirmLabel: t("ai.remove") })) await remove(id);
  } });
  const drop = el("span", { hidden: true }, [" · ", erase]);

  function choose() {
    const list = el("ul", { className: "ui-list ui-list-plain", id: `cee-${tool}-models` });
    const dialog = openDialog("cee-ai-change", t("ai.change"), list);
    redraw = () => {
      const chosen = now()?.id;
      const best = recommended(tool, suited());
      const held = document.activeElement.closest("li");
      const at = [...list.children].indexOf(held);
      list.replaceChildren(...mine().map(model => {
        const name = t(words[model.id].title);
        const fit = fitOf(model, client.status);
        const facts = [model.id === best ? t("ai.fit.best") : null, fit === "ok" ? size(model.missing) : state(model) || t("ai.fit.installed", { size: size(model.size) })].filter(Boolean).join(" ");
        const row = el("button", { type: "button", className: "ui-row-link cee-row-button", id: `cee-ai-pick-${model.id}`, disabled: !usable(model), onclick: () => { pick(model.id); dialog.close(); } }, [
          el("span", { className: "ui-row-text" }, [el("span", { className: "ui-row-title", textContent: name }), el("span", { textContent: t(words[model.id].text) }), el("span", { className: "cee-ai-facts", textContent: facts })]),
          model.id === chosen ? icon("check") : null,
        ]);
        row.ariaPressed = String(model.id === chosen);
        return el("li", { className: "ui-row" }, [row, model.installed ? twoClickDelete(t("ai.delete", { name }), t("ai.delete.sure", { name }), () => void remove(model.id)) : null]);
      }));
      list.children[at]?.querySelector("button").focus({ preventScroll: true });
    };
    dialog.addEventListener("close", () => { redraw = null; }, { once: true });
    redraw();
  }

  function update() {
    const model = now();
    if (!model) return;
    last = model.id;
    const several = mine().filter(m => m.engine).length > 1;
    const { title, text } = words[model.id];
    const loading = client.status.install?.model === model.id && !client.status.install.error;
    note.textContent = [several ? `${t(title)}: ${t(text)}.` : null, loading ? null : state(model)].filter(Boolean).join(" ");
    note.hidden = !note.textContent;
    change.hidden = !several;
    drop.hidden = several || !model.installed;
    redraw?.();
    onChange();
  }

  client.listen(status => {
    if (!status) return;
    if (waiting) {
      const { id, run, finish } = waiting;
      const error = status.install?.model === id ? status.install.error : null;
      if (all().find(m => m.id === id)?.installed) { waiting = null; finish("success"); run(id); }
      else if (error) { waiting = null; finish(error === "cancelled" ? "cancelled" : "error"); if (error !== "cancelled") toast(aiError(error), "error"); }
    }
    update();
  });

  return {
    note, change, drop,
    /** Chooses again, after what `suits` tells has changed. */
    refresh: () => { if (client.status) update(); },
    /** Whether the chosen model can run here. */
    get fits() { const model = now(); return !!model && usable(model); },
    /** The load that runs for this tool as progressSlot takes it, null when none does. */
    get load() {
      const load = client.status?.install;
      if (!load || load.error || !all().some(m => m.id === load.model)) return null;
      const ready = load.unpacking;
      return { key: "load", name: t("ai.loading"), done: ready ? 1 : load.done, total: ready ? 1 : load.total, line: ready ? t("ai.unpacking") : undefined, cancel: () => void client.run("ai_install_stop").catch(code => toast(aiError(code), "error")) };
    },
    /** Runs `run(id)` with the chosen model; one that is not here yet is asked for and loaded first. */
    async use(run) {
      const model = now();
      if (!model) return;
      if (model.installed) { run(model.id); return; }
      if (!await askLoad(model, stability)) return;
      const finish = beginOperation(tool === "stems" ? "stems" : "sample_generator", "download", model.id);
      try {
        await client.read("ai_install", { model: model.id });
        // Only now: before this the status still tells how the load before ended.
        waiting = { id: model.id, run, finish };
      } catch (code) { finish(code === "cancelled" ? "cancelled" : "error"); toast(aiError(code), "error"); }
      await client.refresh();
    },
  };
}
