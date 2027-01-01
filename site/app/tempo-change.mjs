/** The window that asks for another tempo, with the choice whether the pitch goes along, and lets it be heard before. */
import { atTempo } from "../../src/time-stretch.mjs";
import { toWav16 } from "../../src/loop-cut.mjs";
import { iconButton } from "./controls.mjs";
import { el } from "./fields.mjs";
import { t } from "./i18n.mjs";
import { icon } from "./icons.mjs";
import { dialogField, jobDialog } from "./job-dialog.mjs";
import { samplePlayer } from "./sample-audio.mjs";
import { toastFor } from "./toast.mjs";

const toast = toastFor("h:wavs");
/** So much of a sound is played to hear the new tempo. */
const HEAR_SECONDS = 8;
export const BPM_MIN = 60;
export const BPM_MAX = 200;
/** A sound may get as fast as the Electribe plays. */
export const NEW_BPM_MAX = 300;

/**
 * @param {{ tempos: number[], hear: () => Promise<{ channels: Float32Array[], rate: number }> }} sounds their tempos, and the audio of the first one for listening
 * @param {(tempo: { to: number, samePitch: boolean }, step: Function) => Promise<void>} work changes the sounds; the window shows its progress and closes behind it
 */
export async function changeTempo({ tempos, hear }, work) {
  const [from] = tempos;
  const job = jobDialog({ id: "cee-tempo", title: t("tempo.change"), toast });
  const player = samplePlayer();
  const bpm = el("input", { className: "input", type: "number", id: "cee-tempo-bpm", min: String(BPM_MIN), max: String(NEW_BPM_MAX), step: "0.1", value: String(Math.round(from * 10) / 10) });
  const choice = (value, text, checked) => el("label", { className: "ui-segmented-option" }, [el("input", { type: "radio", name: "cee-tempo-pitch", value, checked, onchange: () => player.stop() }), el("span", { textContent: text })]);
  const pitch = el("div", { className: "ui-segmented", role: "radiogroup", ariaLabel: t("tempo.pitch") }, [choice("same", t("tempo.pitch.same"), true), choice("along", t("tempo.pitch.along"), false)]);
  const chosen = () => ({ to: Number(bpm.value), samePitch: pitch.querySelector("input:checked").value === "same" });
  const valid = () => bpm.value !== "" && bpm.checkValidity();
  const play = iconButton("cee-tempo-play", "play", t("loop.play"));
  let playing = false;
  const showPlay = on => { playing = on; play.replaceChildren(icon(on ? "stop" : "play")); play.title = play.ariaLabel = t(on ? "loop.stop" : "loop.play"); };
  play.addEventListener("click", async () => {
    if (playing) { player.stop(); return; }
    player.unlock();
    try {
      const { channels, rate } = await hear();
      const some = channels.map(data => data.subarray(0, HEAR_SECONDS * rate));
      player.play(toWav16(atTempo(some, rate, { from, ...chosen() }), rate), { onProgress() {}, onEnd: () => showPlay(false) });
      showPlay(true);
    } catch (e) { toast(e?.message ?? String(e), "error"); }
  });
  const go = el("button", { type: "submit", className: "btn cee-primary", id: "cee-tempo-go", textContent: t("tempo.go") });
  const ready = () => { player.stop(); go.disabled = !valid() || tempos.every(tempo => Math.abs(tempo - chosen().to) < 0.05); play.disabled = !valid(); };
  bpm.addEventListener("input", ready);
  const form = el("form", { id: "cee-tempo-form", onsubmit: async e => {
    e.preventDefault();
    if (go.disabled) return;
    player.stop();
    const tempo = chosen();
    const finished = await job.run(t("tempo.change"), async step => {
      // The window shows the bar before the work takes the page.
      await new Promise(next => setTimeout(next, 50));
      await work(tempo, step);
      return true;
    });
    if (finished) job.dialog.close(); else show();
  } }, [
    dialogField(t("loop.bpm"), el("div", { className: "toolbar" }, [bpm, play]), bpm.id),
    dialogField(t("tempo.pitch"), pitch),
  ]);
  go.setAttribute("form", form.id);
  const show = () => job.page([form], [go]);
  show();
  ready();
  const closed = job.open();
  bpm.select();
  await closed;
  player.stop();
}
