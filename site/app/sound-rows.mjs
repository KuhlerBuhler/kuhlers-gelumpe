/** What the rows of the catalog and of a new sample file share: hearing a sound, its waveform, and its facts in words. */
import { CATEGORIES } from "../../src/samples.mjs";
import { iconButton } from "./controls.mjs";
import { el } from "./fields.mjs";
import { icon } from "./icons.mjs";
import { t } from "./i18n.mjs";
import { samplePlayer } from "./sample-audio.mjs";
import { secondsText } from "./sound-save.mjs";

/** Analog and Audio In are the device's own oscillators, no category of a sample. */
export const SAMPLE_CATEGORIES = CATEGORIES.map((name, i) => [i, name]).slice(2);
export const titleOf = sound => sound.name || t("sampleset.noName");
/** "a-Moll" in German, "A minor" in English: the table says how the note of a minor key is written. */
export const keyName = ({ key, mode }) => t(mode === "minor" ? "key.minor" : "key.major", { note: mode === "minor" && t("key.noteCase") === "lower" ? key.toLowerCase() : key });
/** A loop with its length and, when they are known, tempo and key. */
export const factsOf = sound => [secondsText(sound.seconds), sound.bpm ? `${Math.round(sound.bpm)} BPM` : null, sound.tone ? keyName(sound.tone) : null].filter(Boolean);

/** Whether a sound has every word of the search in its name or its facts. */
export function searched(query) {
  const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  return sound => {
    if (!words.length) return true;
    const text = [sound.name, ...factsOf(sound)].join(" ").toLowerCase();
    return words.every(word => text.includes(word));
  };
}

const withRole = (node, role) => { node.setAttribute("role", role); return node; };
/** The rows are laid out as a grid, which takes the table's meaning away, so the roles say it. */
export const cell = (column, children) => withRole(el("td", { className: `cee-sf-${column}` }, children), "cell");
export const line = (className, cells) => withRole(el("tr", { className }, cells), "row");
export function soundTable(id, columns) {
  const body = withRole(el("tbody"), "rowgroup");
  const head = withRole(el("thead", {}, line("", columns.map(([name, content]) => (typeof content === "string" ? withRole(el("th", { scope: "col", className: `cee-sf-${name}`, textContent: content }), "columnheader") : cell(name, content))))), "rowgroup");
  return { body, table: withRole(el("table", { className: `cee-sf-table ${id}`, id }, [head, body]), "table") };
}

/**
 * One voice for a list of sounds. The arrow keys go from play button to play button and play.
 * @param {{ read: (id: number) => Promise<Uint8Array>, onError: (error: Error) => void }} options
 */
export function soundVoice({ read, onError }) {
  const player = samplePlayer();
  const parts = new Map();
  let playing = null;
  const draw = (sound, progress) => { const canvas = parts.get(sound.id)?.canvas; if (canvas?.offsetParent && sound.peaks) window.ui?.drawWave(canvas, sound.peaks, { progress }); };
  function show(sound) {
    const button = parts.get(sound.id)?.button;
    if (!button) return;
    const label = t(playing === sound.id ? "sampleset.stop" : "sampleset.play", { name: titleOf(sound) });
    button.replaceChildren(icon(playing === sound.id ? "stop" : "play"));
    button.title = label;
    button.setAttribute("aria-label", label);
  }
  async function play(sound) {
    if (playing === sound.id) { player.stop(); return; }
    player.stop();
    playing = sound.id;
    player.unlock();
    try {
      const wav = await read(sound.id);
      if (playing !== sound.id) return;
      player.play(wav, { tune: sound.tune, onProgress: progress => draw(sound, progress), onEnd: () => { playing = null; show(sound); draw(sound); } });
      show(sound);
    } catch (e) { playing = null; onError(e); }
  }
  return {
    stop: player.stop,
    /** The play button and the waveform of a sound. */
    controls(sound) {
      const button = iconButton("", "play", "");
      button.classList.add("cee-sf-play");
      button.addEventListener("click", () => void play(sound));
      button.addEventListener("keydown", e => {
        const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
        if (!step) return;
        e.preventDefault();
        const all = [...button.closest("tbody").querySelectorAll(".cee-sf-play")];
        const next = all[all.indexOf(button) + step];
        if (next) { next.focus(); next.click(); }
      });
      const canvas = el("canvas", { ariaHidden: "true", onclick: () => void play(sound) });
      parts.set(sound.id, { button, canvas });
      show(sound);
      return { button, canvas };
    },
    draw(sounds) { for (const sound of sounds) draw(sound); },
    clear() { parts.clear(); },
  };
}
