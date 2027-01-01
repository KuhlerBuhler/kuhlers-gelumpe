/**
 * The form of the Sample Generator, one question after the other: a one-shot, a loop or a description of one's own, then what it is,
 * its style, how it sounds, and last the length and the button that makes it.
 */
import { el } from "./fields.mjs";
import { t } from "./i18n.mjs";
import { chipPick } from "./chip-pick.mjs";
import { choiceCard, choiceGroup, markChoices } from "./patcher-cards.mjs";
import { BPM, LOOPS, MODELS_FOR, SHOTS, STYLES, WORDS, describeSound, kindOf, nameSound, usualSeconds, wordsFor } from "../../src/sound-words.mjs";

const LONGEST = 30;
const PROMPT_MAX = 600;
const MODES = [
  ["shot", "soundai.mode.shot", "soundai.mode.shot.note"],
  ["loop", "soundai.mode.loop", "soundai.mode.loop.note"],
  ["text", "soundai.mode.text", "soundai.mode.text.note"],
];
/** The pages of each way after the first question, with their names on the way. */
const WAYS = {
  shot: [["shot", "soundai.what"], ["style", "soundai.style"], ["sound", "soundai.sounds"], ["make", "soundai.go"]],
  loop: [["loop", "soundai.what"], ["style", "soundai.style"], ["sound", "soundai.sounds"], ["make", "soundai.go"]],
  text: [["text", "soundai.text"], ["make", "soundai.go"]],
};
const label = entry => entry.name ?? t(entry.label);
const chips = table => table.map(entry => ({ value: entry.id, text: label(entry), not: entry.not }));
const question = key => el("h2", { className: "ui-section-title", textContent: t(key) });
const empty = picked => !picked.ids.length && !picked.own.length;

/**
 * @param {{ note: HTMLElement, tools: HTMLElement[], onPage: () => void }} options note: the line on the model; tools: the buttons of the last page; onPage runs when another page or another kind of sound shows
 */
export function soundForm({ note, tools, onPage }) {
  let mode = null;
  /** 0 is the first question, then the pages of WAYS[mode]. */
  let step = 0;

  const modes = choiceGroup("cee-sample-ai-mode", t("soundai.ask.mode"), { leads: true });
  modes.classList.add("cee-grid-three");
  modes.append(...MODES.map(([id, name, text]) => choiceCard(`cee-sample-ai-${id}-card`, id, [
    el("span", { className: "ui-card-body" }, [el("strong", { className: "ui-card-title", textContent: t(name) }), el("span", { textContent: t(text) })]),
  ], value => { choose(value); go(1); })));

  // One answer is enough here, so a click goes on by itself.
  const answered = () => { kindChanged(); if (empty(kind().value())) draw(); else go(step + 1); };
  const shot = chipPick("cee-sample-ai-shot", question("soundai.ask.what"), { options: chips(SHOTS), one: true, onChange: answered });
  const loop = chipPick("cee-sample-ai-loop", question("soundai.ask.what"), { options: chips(LOOPS), one: true, onChange: answered });
  const styles = chipPick("cee-sample-ai-styles", question("soundai.ask.style"), { options: chips(STYLES), onChange: styleChanged });
  const words = chipPick("cee-sample-ai-words", question("soundai.ask.sound"), { options: chips(WORDS) });
  const field = (text, control, extra) => el("div", { className: "ui-field" }, [el("label", { className: "ui-field-label", htmlFor: control.id }, [text, extra]), control]);
  const prompt = el("textarea", { className: "textarea", id: "cee-sample-ai-prompt", rows: 4, maxLength: PROMPT_MAX, placeholder: t("soundai.prompt.example") });
  const name = el("h2", { className: "ui-section-title", id: "cee-sample-ai-name" });
  const bpm = el("input", { className: "input", type: "number", id: "cee-sample-ai-bpm", min: String(BPM.min), max: String(BPM.max), step: "1", value: String(BPM.usual), onchange: () => { bpm.value = String(tempo()); usual(); draw(); } });
  const bpmField = el("div", { className: "cee-loop-row" }, field(t("soundai.bpm"), bpm));
  const length = el("input", { type: "range", className: "ui-range", id: "cee-sample-ai-seconds", min: "1", max: String(LONGEST), step: "1", value: "5" });
  const lengthOut = el("output", { className: "ui-range-value", ariaHidden: "true" });
  lengthOut.htmlFor = length.id;
  lengthOut.dataset.unit = " s";

  const panel = (id, children) => el("div", { className: "cee-patch-panel", id: `cee-sample-ai-page-${id}`, tabIndex: -1, hidden: true }, children);
  const pages = {
    mode: panel("mode", [question("soundai.ask.mode"), modes]),
    shot: panel("shot", [shot.title, shot.group]), loop: panel("loop", [loop.title, loop.group]), text: panel("text", field(t("soundai.prompt"), prompt)),
    style: panel("style", [styles.title, styles.group]), sound: panel("sound", [words.title, words.group]),
    make: panel("make", [name, bpmField, field(t("soundai.length"), length, lengthOut), note]),
  };
  const way = el("ol", { className: "cee-patch-way", id: "cee-sample-ai-way", ariaLabel: t("nav.sampleAi") });
  const back = el("button", { type: "button", className: "btn", id: "cee-sample-ai-back", textContent: t("patcher.back"), onclick: () => go(step - 1) });
  const next = el("button", { type: "button", className: "btn cee-primary", id: "cee-sample-ai-next", textContent: t("patcher.next"), onclick: forward });
  const last = el("div", { className: "actions" }, tools);
  const nav = el("div", { className: "cee-patch-nav" }, [back, next, last]);
  // What runs takes the place of the buttons (progressSlot), whether they show or not.
  const buttons = el("div", {}, nav);
  const node = el("form", { className: "cee-sec", noValidate: true, autocomplete: "off" }, [way, ...Object.values(pages), buttons]);

  const kind = () => (mode === "loop" ? loop : shot);
  const tempo = () => Math.min(BPM.max, Math.max(BPM.min, Math.round(Number(bpm.value)) || BPM.usual));
  /** What is picked, as a plain object that goes with the sound and comes back with it. */
  const choice = () => ({ mode, kind: kind().value(), styles: styles.value(), words: words.value(), bpm: tempo() });
  const atLast = () => step > 0 && step === WAYS[mode].length;
  function seconds(value) { length.value = String(value); window.ui?.syncRange(length); }
  function usual() { if (mode !== "text") seconds(usualSeconds(choice(), LONGEST)); }
  const offerWords = () => words.offer(chips(wordsFor(kindOf(choice()))));
  function kindChanged() { offerWords(); usual(); }
  function styleChanged() {
    const style = STYLES.find(({ id }) => id === styles.value().ids[0]);
    if (style) bpm.value = String(style.bpm);
    if (mode === "loop") usual();
  }
  /** What the description starts out from: what was picked before, and the text that came of that, which the next one may replace. */
  let offered = "";
  function choose(to) {
    if (to === "text") {
      const own = prompt.value !== offered;
      offered = mode && mode !== "text" && !empty(kind().value()) ? describeSound(choice()) : offered;
      if (!own) prompt.value = offered;
    }
    mode = to;
    if (to !== "text" && !empty(kind().value())) kindChanged();
  }

  function draw() {
    const now = step ? WAYS[mode][step - 1][0] : "mode";
    for (const [id, page] of Object.entries(pages)) page.hidden = id !== now;
    markChoices(modes, mode);
    way.hidden = !step;
    way.replaceChildren(...(WAYS[mode] ?? []).map(([, key], i) => {
      const at = i + 1;
      const state = at === step ? "current" : at < step ? "done" : "todo";
      const li = el("li", { className: "cee-patch-way-step" }, [el("span", { className: "cee-patch-way-n", textContent: state === "done" ? "✓" : String(at) }), el("span", { textContent: t(key) })]);
      li.dataset.state = state;
      if (state === "current") li.setAttribute("aria-current", "step");
      return li;
    }));
    name.textContent = mode && mode !== "text" ? nameSound(choice(), t) : prompt.value.trim();
    bpmField.hidden = mode !== "loop";
    back.hidden = !step;
    next.hidden = !step || atLast() || (["shot", "loop"].includes(now) && empty(kind().value()) && !kind().typing());
    last.hidden = !atLast();
    nav.hidden = !step;
  }
  function go(to) {
    step = to;
    draw();
    if (atLast()) window.ui?.syncRange(length);
    onPage();
    const page = Object.values(pages).find(p => !p.hidden);
    page.scrollIntoView({ block: "nearest" });
    page.focus({ preventScroll: true });
  }
  function forward() {
    const now = WAYS[mode][step - 1][0];
    if (now === "text") {
      const text = prompt.value.trim();
      window.ui?.setFieldError(prompt, text ? null : t("soundai.prompt.missing"));
      if (!text) { prompt.focus(); return; }
    }
    // A word that still stands in the field of a page with one answer goes on by itself.
    if (now === mode && mode !== "text" && kind().typing()) { kind().finish(); return; }
    if (now === "style") styles.finish();
    if (now === "sound") words.finish();
    go(step + 1);
  }
  node.addEventListener("input", draw);
  // Enter goes on, and makes the sound only on the last page.
  node.addEventListener("submit", event => { if (!atLast()) { event.preventDefault(); event.stopImmediatePropagation(); if (step && !next.hidden) forward(); } });
  draw();

  return {
    node, buttons,
    get mode() { return mode ?? "shot"; },
    /** Whether the page with the button that makes the sound shows. */
    get ready() { return atLast(); },
    /** Hides the modes no model of this device can do. */
    offer(status) {
      if (!status) return;
      for (const item of modes.children) {
        const id = item.firstChild.dataset.value;
        item.hidden = id !== "shot" && !status.models.some(m => m.engine && MODELS_FOR[id].includes(m.id));
      }
    },
    /** What to make. */
    order() {
      const asked = Number(length.value);
      if (mode === "text") return { title: prompt.value.trim(), seconds: asked, notes: { asked } };
      const picked = choice();
      return { title: describeSound(picked).slice(0, PROMPT_MAX), seconds: asked, notes: { name: nameSound(picked, t), choice: picked, asked } };
    },
    /** Sets the form to what a sound was made from; `last` shows the last page, else the first one on what it is. */
    take(sound, last) {
      const { choice: picked } = sound;
      mode = picked?.mode ?? "text";
      if (picked) {
        kind().set(picked.kind);
        offerWords();
        styles.set(picked.styles);
        words.set(picked.words);
        bpm.value = String(picked.bpm);
      } else prompt.value = sound.title;
      window.ui?.setFieldError(prompt, null);
      seconds(Math.min(LONGEST, sound.asked ?? Math.ceil(sound.seconds)));
      go(last ? WAYS[mode].length : 1);
    },
  };
}
