/** The form of Sample AI: a one-shot or a loop put together from chips, or a description of one's own. */
import { el } from "./fields.mjs";
import { t } from "./i18n.mjs";
import { segmented } from "./controls.mjs";
import { chipPick } from "./chip-pick.mjs";
import { BPM, LOOPS, MODELS_FOR, MODES, SHOTS, STYLES, WORDS, describeSound, kindOf, nameSound, usualSeconds, wordsFor } from "../../src/sound-words.mjs";

const LONGEST = 30;
const PROMPT_MAX = 600;
const label = entry => entry.name ?? t(entry.label);
const chips = table => table.map(entry => ({ value: entry.id, text: label(entry), not: entry.not }));

/**
 * @param {{ note: HTMLElement, onMode: () => void }} options note: the line on the model; onMode runs when another kind of sound was chosen
 */
export function soundForm({ note, onMode }) {
  const modes = segmented("cee-sample-ai-mode", [["shot", t("soundai.mode.shot")], ["loop", t("soundai.mode.loop")], ["text", t("soundai.mode.text")]], t("nav.sampleAi"));
  const mode = () => modes.value();

  const shot = chipPick("cee-sample-ai-shot", t("soundai.what"), { options: chips(SHOTS), one: true, onChange: kindChanged });
  const loop = chipPick("cee-sample-ai-loop", t("soundai.what"), { options: chips(LOOPS), one: true, onChange: kindChanged });
  const styles = chipPick("cee-sample-ai-styles", t("soundai.style"), { options: chips(STYLES), onChange: styleChanged });
  const words = chipPick("cee-sample-ai-words", t("soundai.sounds"), { options: chips(wordsFor(SHOTS[0])) });
  const field = (text, control, extra) => el("div", { className: "ui-field" }, [el("label", { className: "ui-field-label", htmlFor: control.id }, [text, extra]), control]);
  const bpm = el("input", { className: "input", type: "number", id: "cee-sample-ai-bpm", min: String(BPM.min), max: String(BPM.max), step: "1", value: String(BPM.usual), onchange: () => { bpm.value = String(tempo()); usual(); } });
  const bpmField = el("div", { className: "cee-loop-row" }, field(t("soundai.bpm"), bpm));
  const prompt = el("textarea", { className: "textarea", id: "cee-sample-ai-prompt", rows: 4, maxLength: PROMPT_MAX, placeholder: t("soundai.prompt.example") });
  const promptField = field(t("soundai.prompt"), prompt);
  const length = el("input", { type: "range", className: "ui-range", id: "cee-sample-ai-seconds", min: "1", max: String(LONGEST), step: "1", value: "1" });
  const lengthOut = el("output", { className: "ui-range-value", ariaHidden: "true" });
  lengthOut.htmlFor = length.id;
  lengthOut.dataset.unit = " s";
  const node = el("form", { className: "cee-sec", noValidate: true, autocomplete: "off" }, [modes.node, shot.node, loop.node, styles.node, words.node, promptField, bpmField, field(t("soundai.length"), length, lengthOut), note]);

  const tempo = () => Math.min(BPM.max, Math.max(BPM.min, Math.round(Number(bpm.value)) || BPM.usual));
  /** What is picked, as a plain object that goes with the sound and comes back with it. */
  const choice = () => ({ mode: mode(), kind: (mode() === "loop" ? loop : shot).value(), styles: styles.value(), words: words.value(), bpm: tempo() });
  function seconds(value) { length.value = String(value); window.ui?.syncRange(length); }
  function usual() { if (mode() !== "text") seconds(usualSeconds(choice(), LONGEST)); }
  const offerWords = () => words.offer(chips(wordsFor(kindOf(choice()))));
  function kindChanged() { offerWords(); usual(); }
  function styleChanged() {
    const style = STYLES.find(({ id }) => id === styles.value().ids[0]);
    if (style) bpm.value = String(style.bpm);
    if (mode() === "loop") usual();
  }
  /** Shows what belongs to the mode. */
  function show() {
    const now = mode();
    shot.node.hidden = now !== "shot";
    loop.node.hidden = now !== "loop";
    for (const part of [styles.node, words.node]) part.hidden = now === "text";
    bpmField.hidden = now !== "loop";
    promptField.hidden = now !== "text";
  }
  /** What the description starts out from: the mode before it, and the text that came of that, which the next one may replace. */
  let before = mode();
  let offered = "";
  function modeChanged() {
    if (mode() === "text") {
      const own = prompt.value !== offered;
      offered = describeSound({ ...choice(), mode: before, kind: (before === "loop" ? loop : shot).value() });
      if (!own) prompt.value = offered;
    } else { before = mode(); kindChanged(); }
    window.ui?.setFieldError(prompt, null);
    show();
    onMode();
  }
  for (const input of modes.inputs) input.addEventListener("change", modeChanged);
  show();

  return {
    node,
    /** Once the form is on the page: the length shows its number. */
    start: usual,
    get mode() { return mode(); },
    /** Hides the modes no model of this device can do. */
    offer(status) {
      if (!status) return;
      for (const input of modes.inputs) {
        const able = status.models.some(m => m.engine && MODELS_FOR[input.value].includes(m.id));
        input.parentElement.hidden = !able && input.value !== MODES[0];
      }
    },
    /** What to make, null when a description is missing. */
    order() {
      if (mode() === "text") {
        const title = prompt.value.trim();
        window.ui?.setFieldError(prompt, title ? null : t("soundai.prompt.missing"));
        if (title) return { title, seconds: Number(length.value), notes: { asked: Number(length.value) } };
        prompt.focus();
        return null;
      }
      for (const part of [mode() === "loop" ? loop : shot, styles, words]) part.finish();
      const picked = choice();
      const asked = Number(length.value);
      return { title: describeSound(picked).slice(0, PROMPT_MAX), seconds: asked, notes: { name: nameSound(picked, t), choice: picked, asked } };
    },
    /** Sets the form to what a sound was made from. */
    take(sound) {
      const { choice: picked } = sound;
      const now = picked?.mode ?? "text";
      for (const input of modes.inputs) input.checked = input.value === now;
      if (picked) {
        before = now;
        (now === "loop" ? loop : shot).set(picked.kind);
        offerWords();
        styles.set(picked.styles);
        words.set(picked.words);
        bpm.value = String(picked.bpm);
      } else prompt.value = sound.title;
      window.ui?.setFieldError(prompt, null);
      seconds(Math.min(LONGEST, sound.asked ?? Math.ceil(sound.seconds)));
      show();
      onMode();
      const first = picked ? modes.inputs.find(input => input.checked) : prompt;
      first.scrollIntoView({ block: "center" });
      first.focus({ preventScroll: true });
    },
  };
}
