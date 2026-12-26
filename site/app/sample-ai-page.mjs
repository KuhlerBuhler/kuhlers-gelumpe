/**
 * The page Sample AI: a description becomes a sound, made by a model on this computer (src-tauri/src/ai.rs), to hear,
 * save or hand to the Samples page.
 */
import { el } from "./fields.mjs";
import { locale, t } from "./i18n.mjs";
import { iconButton, twoClickDelete } from "./controls.mjs";
import { icon } from "./icons.mjs";
import { toastFor } from "./toast.mjs";
import { saveFile } from "./save-file.mjs";
import { showJob, size } from "./job.mjs";
import { aiError, aiResults } from "./ai-client.mjs";
import { modelPanel, stabilityLine } from "./ai-models.mjs";
import { clock, soundPlayer } from "./playback.mjs";
import { modelFor } from "../../src/ai-fit.mjs";
import { number } from "../../src/text.mjs";

const toast = toastFor("h:wavs");
const PICKED = "cee.ai.samples";
const LONGEST = 30;
const PROMPT_MAX = 600;
/** File systems take 255 bytes; this leaves room for any script. */
const NAME_LENGTH = 50;
const MODELS = {
  "sound-sfx": { title: "soundai.sfx", text: "soundai.sfx.text" },
  "sound-music": { title: "soundai.music", text: "soundai.music.text" },
  "sound-medium": { title: "soundai.medium", text: "soundai.medium.text" },
};

const when = time => new Intl.DateTimeFormat(locale(), { dateStyle: "medium", timeStyle: "short" }).format(time);
const seconds = value => `${number(value, { maximumFractionDigits: 1 })} s`;
const fileName = text => `${text.replace(/[\\/:*?"<>|\n\r\t]+/g, " ").trim().slice(0, NAME_LENGTH).trim()}.wav`;

/**
 * @param {HTMLElement} root
 * @param {{ client: ReturnType<import("./ai-client.mjs").aiClient>, toSamples: (file: { wav: Uint8Array, name: string }) => void, toEditor: (file: File) => void }} options toSamples: hands a sound to the Samples page and opens it; toEditor: opens it in the editor
 */
export function sampleAiPage(root, { client, toSamples, toEditor }) {
  let shown = false;
  let step = null;
  let sending = false;
  /** The sound made last on this visit; it stands above the others. */
  let fresh = null;
  let picked = null;
  try { picked = localStorage.getItem(PICKED); } catch {}
  const cards = new Map();

  const prompt = el("textarea", { className: "textarea", id: "cee-sample-ai-prompt", rows: 4, maxLength: PROMPT_MAX, placeholder: t("soundai.prompt.example") });
  const length = el("input", { type: "range", className: "ui-range", id: "cee-sample-ai-seconds", min: "1", max: String(LONGEST), step: "1", value: "5" });
  const lengthOut = el("output", { className: "ui-range-value", ariaHidden: "true" });
  lengthOut.htmlFor = length.id;
  lengthOut.dataset.unit = " s";
  const kind = el("select", { className: "select", id: "cee-sample-ai-model", onchange: () => { picked = kind.value; try { localStorage.setItem(PICKED, picked); } catch {} } });
  const field = (text, control, extra) => el("div", { className: "ui-field" }, [el("label", { className: "ui-field-label", htmlFor: control.id }, [text, extra]), control]);
  const kindField = field(t("soundai.model"), kind);
  const go = el("button", { type: "submit", className: "btn cee-primary", id: "cee-sample-ai-go" }, [icon("sparkles"), el("span", { textContent: t("soundai.go") })]);
  const promptField = field(t("soundai.prompt"), prompt);
  promptField.append(el("p", { className: "ui-field-help", textContent: t("soundai.prompt.hint") }));
  const form = el("form", { className: "cee-sec", noValidate: true, autocomplete: "off" }, [promptField, el("div", { className: "cee-sample-ai-row" }, [field(t("soundai.length"), length, lengthOut), kindField]), el("div", { className: "actions" }, go)]);
  const job = el("div", { className: "ui-job", id: "cee-sample-ai-job", hidden: true });
  const work = el("div", { className: "cee-sec", id: "cee-sample-ai-work", hidden: true }, [form, job]);
  const panel = modelPanel(client, { tool: "samples", toast, stability: true, words: Object.fromEntries(Object.entries(MODELS).map(([id, { title, text }]) => [id, { title: t(title), text: t(text) }])) });
  const newest = el("ul", { className: "ui-card-grid cee-sample-ai-new", id: "cee-sample-ai-new" });
  const newPart = el("div", { className: "cee-sec", hidden: true }, [el("h2", { className: "ui-section-title", textContent: t("soundai.new") }), newest]);
  const used = el("span", { className: "ui-section-meta" });
  const list = el("ul", { className: "ui-card-grid cee-sample-ai-list", id: "cee-sample-ai-list" });
  const past = el("div", { className: "cee-sec", hidden: true }, [el("div", { className: "ui-section-head" }, [el("h2", { className: "ui-section-title", textContent: t("ai.past") }), used]), list]);
  const page = el("div", { className: "cee-sec" }, [
    el("h1", { className: "cee-home-title", textContent: t("nav.sampleAi") }),
    el("p", { textContent: t("soundai.intro") }),
    work, panel.node, newPart, past, stabilityLine(),
  ]);
  page.addEventListener("pointermove", event => { if (!event.target.closest(".ui-card-grid")) page.style.minHeight = ""; });
  root.replaceChildren(page);
  window.ui?.syncRange(length);

  function card(sound) {
    const read = () => client.read("ai_result_read", { tool: "samples", id: sound.id, name: "sound" });
    const player = soundPlayer({ name: sound.title, seconds: sound.seconds, load: read, onError: code => toast(aiError(code), "error") });
    const attempt = work => async () => { try { await work(); } catch (code) { toast(aiError(code), "error"); } };
    const cut = iconButton("", "scissors", t("editor.open"));
    cut.addEventListener("click", attempt(async () => { const file = new File([await read()], fileName(sound.title), { type: "audio/wav" }); player.stop(); toEditor(file); }));
    const save = iconButton("", "download", t("loop.save"));
    save.addEventListener("click", attempt(async () => saveFile(new Uint8Array(await read()), fileName(sound.title), { type: "audio/wav", analytics: { feature: "samples" } })));
    const again = iconButton("", "pencil", t("soundai.again"));
    again.addEventListener("click", () => { prompt.value = sound.title; window.ui?.setFieldError(prompt, null); prompt.scrollIntoView({ block: "center" }); prompt.focus(); });
    const name = t("soundai.sound");
    const drop = twoClickDelete(t("ai.delete", { name }), t("ai.delete.sure", { name }), attempt(async () => {
      const order = () => [...newest.children, ...list.children];
      const at = order().indexOf(node);
      // The page keeps its height, so it does not scroll and the next trash can comes to lie under the mouse.
      page.style.minHeight = `${page.offsetHeight}px`;
      const removal = results.remove(sound.id);
      const next = order()[at] ?? order().at(-1);
      const target = [...cards.values()].find(entry => entry.node === next)?.drop ?? prompt;
      target.focus({ preventScroll: true });
      await removal;
    }));
    const pass = el("button", { type: "button", className: "btn", textContent: t("loop.toSamples"), onclick: attempt(async () => { const wav = new Uint8Array(await read()); player.stop(); toSamples({ wav, name: sound.title }); }) });
    const node = el("li", { className: "ui-card cee-sample-ai-card" }, [
      el("p", { className: "cee-sample-ai-text", title: sound.title, textContent: sound.title }),
      player.node,
      el("p", { className: "muted", textContent: `${when(sound.created)} · ${t("soundai.took", { time: seconds(sound.took / 1000) })}` }),
      el("div", { className: "actions" }, [pass, cut, save, again, drop]),
    ]);
    return { node, drop, stop: player.stop };
  }

  /** Cards that are there stay as they are, so a sound that plays goes on. */
  function show(sounds) {
    for (const [id, { node, stop }] of cards) if (!sounds.some(sound => sound.id === id)) { stop(); node.remove(); cards.delete(id); }
    for (const sound of sounds) if (!cards.has(sound.id)) cards.set(sound.id, card(sound));
    const others = sounds.filter(sound => sound.id !== fresh);
    const place = (host, wanted) => { if (host.children.length !== wanted.length || wanted.some((node, i) => host.children[i] !== node)) host.replaceChildren(...wanted); };
    place(newest, sounds.filter(sound => sound.id === fresh).map(sound => cards.get(sound.id).node));
    place(list, others.map(sound => cards.get(sound.id).node));
    newPart.hidden = !newest.children.length;
    past.hidden = !others.length;
    used.textContent = size(others.reduce((all, sound) => all + sound.bytes, 0));
  }
  const results = aiResults(client, "samples", {
    show,
    done(id) {
      fresh = id;
      show(results.list);
      if (!shown) toast(t("soundai.done"), "ok");
    },
    failed: ({ error }) => toast(aiError(error), "error"),
  });

  client.listen(status => {
    if (!status) return;
    const there = status.models.filter(m => m.tool === "samples" && m.installed);
    work.hidden = !there.length;
    kindField.hidden = there.length < 2;
    const key = there.map(m => m.id).join();
    if (kind.dataset.of !== key) {
      kind.dataset.of = key;
      kind.replaceChildren(...there.map(({ id }) => el("option", { value: id, textContent: t(MODELS[id].title) })));
    }
    kind.value = modelFor("samples", status, picked) ?? "";
    const running = client.working() && status.job.tool === "samples" ? status.job : null;
    go.disabled = sending || !!running;
    if (running) {
      step ??= showJob(job, running.title, { id: "cee-sample-ai-stop", cancel: () => void client.run("ai_stop") });
      step(running.progress, 1, t("soundai.working", { time: clock((Date.now() - running.started) / 1000) }));
    } else { step = null; job.hidden = true; }
  });

  form.addEventListener("submit", async event => {
    event.preventDefault();
    const title = prompt.value.trim();
    window.ui?.setFieldError(prompt, title ? null : t("soundai.prompt.missing"));
    if (!title) { prompt.focus(); return; }
    sending = true;
    go.disabled = true;
    try {
      const seed = crypto.getRandomValues(new Uint32Array(1))[0] >>> 1;
      await client.read("ai_start", { order: { model: modelFor("samples", client.status, picked), title, seconds: Number(length.value), seed } });
      // The sound of before takes its place among the others.
      fresh = null;
      show(results.list);
    } catch (code) {
      toast(aiError(code), "error");
    } finally {
      sending = false;
      await client.refresh();
    }
  });

  return {
    select(on) {
      if (on === shown) return;
      shown = on;
      if (!on) { for (const { stop } of cards.values()) stop(); page.style.minHeight = ""; return; }
      void client.refresh();
      void results.load();
    },
  };
}
