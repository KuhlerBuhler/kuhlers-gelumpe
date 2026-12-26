/**
 * The models of a tool on its page: what computer this is, which model fits it, and the load of each one. The sound
 * models ask for the licence of Stability AI first.
 */
import { el } from "./fields.mjs";
import { t } from "./i18n.mjs";
import { showJob, size } from "./job.mjs";
import { aiError } from "./ai-client.mjs";
import { fitOf, memoryGb, recommended } from "../../src/ai-fit.mjs";

const AGREED = "cee.ai.stability";
const PAPERS = "https://huggingface.co/stabilityai/stable-audio-3-optimized/blob/main";
const NOTICE = "This Stability AI Model is licensed under the Stability AI Community License, Copyright © Stability AI Ltd. All Rights Reserved";

const link = (text, href) => el("a", { className: "cee-text-link", href, target: "_blank", rel: "noopener noreferrer", textContent: text });

/** "Powered by Stability AI" and the licence: the licence asks for both on the page. */
export const stabilityLine = () => el("p", { className: "muted cee-ai-credit", id: "cee-ai-credit" }, ["Powered by Stability AI. ", link(t("ai.licence"), `${PAPERS}/LICENSE.md`)]);

/** The licence before the first load of a sound model; resolves to whether the user agrees. */
function agree() {
  let known = false;
  try { known = localStorage.getItem(AGREED) === "1"; } catch {}
  if (known) return Promise.resolve(true);
  return new Promise(resolve => {
    const no = el("button", { type: "button", className: "btn", textContent: t("common.cancel"), onclick: () => dialog.close() });
    const yes = el("button", { type: "button", className: "btn cee-primary", id: "cee-ai-agree", textContent: t("ai.licence.agree"), onclick: () => dialog.close("yes") });
    const dialog = el("dialog", { className: "ui-dialog", id: "cee-ai-licence", ariaLabel: t("ai.licence.title") }, el("div", { className: "ui-dialog-box" }, [
      el("header", { className: "ui-dialog-head" }, el("h2", { className: "ui-dialog-title", textContent: t("ai.licence.title") })),
      el("div", { className: "ui-dialog-body cee-sec" }, [
        el("p", { className: "ui-dialog-text", textContent: t("ai.licence.text") }),
        el("ul", { className: "cee-ai-papers" }, [
          el("li", {}, link("Stability AI Community License", `${PAPERS}/LICENSE.md`)),
          el("li", {}, link("Stability AI Acceptable Use Policy", "https://stability.ai/use-policy")),
          el("li", {}, link("Gemma Terms of Use", "https://ai.google.dev/gemma/terms")),
          el("li", {}, link(t("ai.licence.register"), "https://stability.ai/community-license")),
        ]),
        el("p", { className: "muted cee-ai-credit", lang: "en", textContent: NOTICE }),
      ]),
      el("footer", { className: "ui-dialog-foot" }, el("div", { className: "actions" }, [no, yes])),
    ]));
    dialog.addEventListener("close", () => {
      const agreed = dialog.returnValue === "yes";
      if (agreed) try { localStorage.setItem(AGREED, "1"); } catch {}
      dialog.remove();
      resolve(agreed);
    }, { once: true });
    document.body.append(dialog);
    dialog.showModal();
  });
}

function computer({ hardware, free }) {
  const card = hardware.graphics?.memory ? t("ai.computer.graphics", { name: hardware.graphics.name, size: size(hardware.graphics.memory) }) : null;
  return [t("ai.computer", { chip: hardware.chip, ram: memoryGb(hardware.memory), system: hardware.system, free: size(free) }), card].filter(Boolean).join(" ");
}

/**
 * @param {ReturnType<import("./ai-client.mjs").aiClient>} client
 * @param {{ tool: string, words: Record<string, { title: string, text: string }>, toast: Function, stability?: boolean }} options words: each model's name and what it gives
 */
export function modelPanel(client, { tool, words, toast, stability = false }) {
  const about = el("p", { id: `cee-${tool}-computer` });
  const list = el("ul", { className: "ui-list ui-list-plain", id: `cee-${tool}-models` });
  const body = el("div", { className: "cee-sec" }, [about, list]);
  const title = el("h2", { className: "ui-section-title", textContent: t("ai.models") });
  const folded = el("details", { className: "ui-details", id: `cee-${tool}-model-panel` }, el("summary", { textContent: t("ai.models") }));
  const node = el("div", { className: "cee-sec", hidden: true });
  const rows = new Map();
  let ready = null;
  /** The model whose load was started here and has not ended yet. */
  let asked = null;

  const attempt = work => work.catch(code => { toast(aiError(code), "error"); });
  async function install(id) {
    if (stability && !await agree()) return;
    asked = id;
    await attempt(client.run("ai_install", { model: id }));
  }
  async function remove(id) {
    const { title } = words[id];
    if (!await window.ui.confirm({ title: t("ai.remove.title", { name: title }), text: t("ai.remove.text"), danger: true, confirmLabel: t("ai.remove") })) return;
    await attempt(client.run("ai_remove", { model: id }));
  }

  /** Why a model does or does not fit, in one line. */
  function verdict(model, fit, best) {
    if (fit === "system") return t("ai.fit.system");
    if (fit === "memory") return t("ai.fit.memory", { need: model.ram, have: memoryGb(client.status.hardware.memory) });
    if (fit === "space") return t("ai.fit.space", { need: size(model.missing), free: size(client.status.free) });
    if (fit === "installed") return t("ai.fit.installed", { size: size(model.size) });
    return t(best ? "ai.fit.best" : "ai.fit.ok");
  }

  function row(model) {
    const facts = el("span", { className: "cee-ai-facts" });
    const job = el("div", { className: "ui-job", hidden: true });
    const get = el("button", { type: "button", className: "btn", id: `cee-ai-get-${model.id}`, onclick: () => void install(model.id) });
    const drop = el("button", { type: "button", className: "btn", id: `cee-ai-drop-${model.id}`, textContent: t("ai.remove"), onclick: () => void remove(model.id) });
    const actions = el("div", { className: "ui-row-actions" }, [get, drop]);
    const item = el("li", { className: "ui-row cee-ai-model", id: `cee-ai-model-${model.id}` }, [
      el("div", { className: "ui-row-text" }, [el("span", { className: "ui-row-title", textContent: words[model.id].title }), el("span", { textContent: words[model.id].text }), facts]),
      actions, job,
    ]);
    let step = null;
    return { item, update(now, best) {
      const verdictOf = fitOf(now, client.status);
      const load = client.status.install?.model === now.id ? client.status.install : null;
      const loading = !!load && !load.error;
      facts.textContent = [now.engine && verdictOf !== "memory" ? t("ai.facts", { ram: now.ram }) : null, verdict(now, verdictOf, best)].filter(Boolean).join(" · ");
      const begun = now.missing < now.size;
      get.hidden = loading || now.installed || verdictOf === "system";
      get.disabled = verdictOf !== "ok" || (!!client.status.install && !client.status.install.error);
      get.textContent = t(load?.error && begun ? "ai.resume" : "ai.get", { size: size(now.missing) });
      get.classList.toggle("cee-primary", best);
      drop.hidden = !now.installed;
      actions.hidden = get.hidden && drop.hidden;
      if (loading) {
        step ??= showJob(job, t("ai.loading"), { id: `cee-ai-stop-${now.id}`, cancel: () => void attempt(client.run("ai_install_stop")) });
        if (load.unpacking) step(1, 1, t("ai.unpacking")); else step(load.done, load.total);
      } else {
        if (asked === now.id && (now.installed || load?.error)) {
          asked = null;
          if (now.installed) toast(t("ai.ready", { name: words[now.id].title }), "ok");
          else if (load.error !== "cancelled") toast(aiError(load.error), "error");
        }
        step = null;
        job.hidden = true;
      }
    } };
  }

  client.listen(status => {
    if (!status) return;
    const models = status.models.filter(m => m.tool === tool);
    if (!rows.size) {
      for (const model of models) rows.set(model.id, row(model));
      list.append(...[...rows.values()].map(r => r.item));
    }
    about.textContent = computer(status);
    const best = recommended(tool, status);
    for (const model of models) rows.get(model.id).update(model, model.id === best && !model.installed);
    // A section of the page until the first model is there, then one line that opens on demand.
    const there = models.some(m => m.installed);
    if (there !== ready) {
      folded.open = false;
      body.classList.toggle("ui-details-body", there);
      if (there) { folded.append(body); node.replaceChildren(folded); } else node.replaceChildren(title, body);
    }
    ready = there;
    node.hidden = false;
  });
  return { node };
}
