/**
 * The page Sample AI: a description becomes a sound, made by a model on this device (src-tauri/src/ai.rs). The newest one
 * stands below, all of them on a page of their own (sample-sounds.mjs).
 */
import { el } from "./fields.mjs";
import { t } from "./i18n.mjs";
import { icon } from "./icons.mjs";
import { toastFor } from "./toast.mjs";
import { aiError, aiResults } from "./ai-client.mjs";
import { progressSlot, stabilityLine, toolModel } from "./ai-models.mjs";
import { clock } from "./playback.mjs";
import { soundCards, soundsPage } from "./sample-sounds.mjs";

const toast = toastFor("h:wavs");
const LONGEST = 30;
const PROMPT_MAX = 600;
const MODELS = {
  "sound-sfx": { title: "soundai.sfx", text: "soundai.sfx.text" },
  "sound-music": { title: "soundai.music", text: "soundai.music.text" },
  "sound-medium": { title: "soundai.medium", text: "soundai.medium.text" },
};

/**
 * @param {HTMLElement} root
 * @param {{ client: ReturnType<import("./ai-client.mjs").aiClient>, all: HTMLElement, open: (id: "sample-ai" | "generated") => void }} options all: where the page of all sounds goes; open: goes to one of the two pages
 */
export function sampleAiPage(root, { client, all, open }) {
  let shown = null;
  let sending = false;

  const prompt = el("textarea", { className: "textarea", id: "cee-sample-ai-prompt", rows: 4, maxLength: PROMPT_MAX, placeholder: t("soundai.prompt.example") });
  const length = el("input", { type: "range", className: "ui-range", id: "cee-sample-ai-seconds", min: "1", max: String(LONGEST), step: "1", value: "5" });
  const lengthOut = el("output", { className: "ui-range-value", ariaHidden: "true" });
  lengthOut.htmlFor = length.id;
  lengthOut.dataset.unit = " s";
  const model = toolModel(client, { tool: "samples", words: MODELS, toast, stability: true, onChange: draw });
  const field = (text, control, extra) => el("div", { className: "ui-field" }, [el("label", { className: "ui-field-label", htmlFor: control.id }, [text, extra]), control]);
  const promptField = field(t("soundai.prompt"), prompt);
  promptField.append(model.note);
  prompt.setAttribute("aria-describedby", model.note.id);
  const go = el("button", { type: "submit", className: "btn cee-primary", id: "cee-sample-ai-go" }, [icon("sparkles"), el("span", { textContent: t("soundai.go") })]);
  const actions = el("div", { className: "actions" }, [go, model.change]);
  const job = el("div", { className: "ui-job", id: "cee-sample-ai-job", hidden: true });
  const progress = progressSlot("samples", job, actions);
  const form = el("form", { className: "cee-sec", noValidate: true, autocomplete: "off" }, [promptField, field(t("soundai.length"), length, lengthOut), actions, job]);
  const list = el("ul", { className: "cee-sounds", id: "cee-sample-ai-new" });
  const newest = el("div", { className: "cee-sec", id: "cee-sample-ai-newest", hidden: true }, [
    el("div", { className: "ui-section-head" }, [
      el("h2", { className: "cee-subtitle", textContent: t("soundai.new") }),
      el("div", { className: "ui-section-actions" }, el("button", { type: "button", className: "btn sm", id: "cee-sample-ai-all", textContent: t("soundai.all"), onclick: () => open("generated") })),
    ]),
    list,
  ]);
  root.replaceChildren(el("div", { className: "cee-home cee-ai" }, [
    el("div", { className: "cee-sec" }, [el("h1", { className: "cee-home-title", textContent: t("nav.sampleAi") }), form]),
    newest, stabilityLine(model.drop),
  ]));
  window.ui?.syncRange(length);

  const options = {
    client, toast,
    remove: id => results.remove(id),
    again(text) {
      open("sample-ai");
      prompt.value = text;
      window.ui?.setFieldError(prompt, null);
      prompt.scrollIntoView({ block: "center" });
      prompt.focus({ preventScroll: true });
    },
  };
  const cards = soundCards(list, { ...options, rest: () => prompt });
  const page = soundsPage(all, options);
  const results = aiResults(client, "samples", {
    show(sounds) {
      cards.show(sounds.slice(0, 1));
      newest.hidden = !sounds.length;
      page.show(sounds);
    },
    done() { if (shown !== "sample-ai") toast(t("soundai.done"), "ok"); },
    failed: ({ error }) => toast(aiError(error), "error"),
  });

  function draw() {
    const running = client.working() && client.status.job.tool === "samples" ? client.status.job : null;
    go.disabled = sending || !model.fits;
    progress(model.load ?? (running && {
      key: "job", name: running.title, done: running.progress, total: 1, cancel: () => void client.run("ai_stop"),
      line: t("soundai.working", { time: clock((Date.now() - running.started) / 1000) }),
    }));
  }

  form.addEventListener("submit", event => {
    event.preventDefault();
    const title = prompt.value.trim();
    window.ui?.setFieldError(prompt, title ? null : t("soundai.prompt.missing"));
    if (!title) { prompt.focus(); return; }
    const seconds = Number(length.value);
    void model.use(async id => {
      sending = true;
      draw();
      try {
        const seed = crypto.getRandomValues(new Uint32Array(1))[0] >>> 1;
        await client.read("ai_start", { order: { model: id, title, seconds, seed } });
      } catch (code) {
        toast(aiError(code), "error");
      } finally {
        sending = false;
        await client.refresh();
      }
    });
  });

  return {
    /** Tells the two pages which one is open, null for neither. */
    select(id) {
      if (id === shown) return;
      cards.stop();
      page.leave();
      const first = shown === null;
      shown = id;
      if (!id || !first) return;
      void client.refresh();
      void results.load();
    },
  };
}
