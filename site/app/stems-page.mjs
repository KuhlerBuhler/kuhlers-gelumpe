/**
 * The page Stem Extractor: a song goes in, its voices and instruments come out as single tracks to hear, mix and save,
 * or to cut a loop from. A model on this computer splits it (src-tauri/src/ai.rs), so nothing is sent anywhere.
 */
import { el } from "./fields.mjs";
import { text as messageText } from "../../src/text.mjs";
import { locale, t } from "./i18n.mjs";
import { fill, growing, iconButton } from "./controls.mjs";
import { icon } from "./icons.mjs";
import { toastFor } from "./toast.mjs";
import { aiError, aiResults } from "./ai-client.mjs";
import { progressSlot, toolModel } from "./ai-models.mjs";
import { clock, decodeSound, dragPosition, playback, showPlaying } from "./playback.mjs";
import { keyName } from "./key-name.mjs";
import { beginOperation } from "./analytics-transfer.mjs";
import { detectBpmSteps, runChunked } from "../../src/bpm-detect.mjs";
import { detectKeySteps } from "../../src/key-detect.mjs";

const toast = toastFor("h:wavs");
/** What the models work with. */
export const RATE = 44100;
const MAX_SECONDS = 600;
/** The song goes to the app in pieces of this many seconds. */
const PIECE = 20;
const JUMP = 5;
export const STEMS = { vocals: "stems.vocals", drums: "stems.drums", bass: "stems.bass", other: "stems.other", piano: "stems.piano", accompaniment: "stems.accompaniment" };
const MODELS = {
  "stems-2": { title: "stems.model2", text: "stems.model2.text" },
  "stems-4": { title: "stems.model4", text: "stems.model4.text" },
  "stems-5": { title: "stems.model5", text: "stems.model5.text" },
};

const day = when => new Intl.DateTimeFormat(locale(), { dateStyle: "medium" }).format(when);
/** The name of a track as a sample: the track first, for a sample keeps only the start. */
export const stemTitle = (stem, song) => `${t(STEMS[stem])} ${song.title}`;
const plainName = name => name.replace(/\.[^.]+$/, "");

/** The file as two channels at the models' rate, null when it is too long. */
async function decode(file) {
  const Offline = globalThis.OfflineAudioContext ?? globalThis.webkitOfflineAudioContext;
  const song = await new Offline(2, 1, RATE).decodeAudioData(await file.arrayBuffer());
  if (song.duration > MAX_SECONDS) return null;
  return [song.getChannelData(0), song.getChannelData(song.numberOfChannels > 1 ? 1 : 0)];
}

/** One piece of the song as the 16 bit stereo samples the app takes. */
function piece([left, right], from, to) {
  const out = new Int16Array((to - from) * 2);
  const value = sample => Math.round(Math.max(-1, Math.min(1, sample)) * 32767);
  for (let i = from; i < to; i++) {
    out[(i - from) * 2] = value(left[i]);
    out[(i - from) * 2 + 1] = value(right[i]);
  }
  return new Uint8Array(out.buffer);
}

/** The tracks with notes as one mono signal: without the drums a key is found more surely. */
function notesOf(tracks) {
  const parts = tracks.filter(({ node }) => node.dataset.stem !== "drums").map(({ buffer }) => buffer);
  const mono = new Float32Array(parts[0].length);
  for (const part of parts) {
    for (let channel = 0; channel < part.numberOfChannels; channel++) {
      const samples = part.getChannelData(channel);
      for (let i = 0; i < mono.length; i++) mono[i] += (samples[i] ?? 0) / part.numberOfChannels;
    }
  }
  return mono;
}

/**
 * @param {HTMLElement} root
 * @param {{ client: ReturnType<import("./ai-client.mjs").aiClient>, toEditor: (file: File, bpm?: number) => void, save: ReturnType<import("./sound-save.mjs").soundSaver> }} options toEditor: opens a track in the editor; save: the window that saves a sound
 */
export function stemsPage(root, { client, toEditor, save }) {
  let shown = false;
  /** The song that is being read; a stop makes its run end. */
  let reading = null;
  /** The song on the mixer: its entry and its tracks. */
  let open = null;

  // ---- Songs ----------------------------------------------------------------------------
  const pick = el("input", { type: "file", className: "ui-dropzone-input", id: "cee-stems-file", accept: "audio/*,video/*" });
  const zone = el("label", { className: "ui-dropzone" }, [
    pick,
    el("span", { className: "ui-dropzone-title" }, [el("span", { className: "ui-dropzone-drag", textContent: t("stems.drop.drag") }), t("stems.drop.pick")]),
    el("span", { className: "ui-dropzone-hint", textContent: t("stems.drop.hint") }),
    el("span", { className: "ui-dropzone-files" }),
  ]);
  const model = toolModel(client, { tool: "stems", words: MODELS, toast, onChange: work });
  const song = el("div", { className: "ui-field" }, [zone, model.note]);
  const go = el("button", { type: "button", className: "btn cee-primary", id: "cee-stems-go" }, [icon("layers"), el("span", { textContent: t("stems.go") })]);
  const actions = el("div", { className: "actions" }, [go, model.change]);
  const job = el("div", { className: "ui-job", id: "cee-stems-job", hidden: true });
  const progress = progressSlot("stems", job, actions);
  const list = el("ul", { className: "ui-list ui-list-plain", id: "cee-stems-list" });
  const more = growing(list, () => showSongs(results.list));
  const past = el("div", { className: "cee-sec", id: "cee-stems-past", hidden: true }, [el("h2", { className: "cee-subtitle", textContent: t("stems.past") }), list]);
  const home = el("div", { className: "cee-home cee-ai" }, [
    el("div", { className: "cee-sec" }, [el("h1", { className: "ui-sr-only", textContent: t("nav.stems") }), el("p", { textContent: t("stems.intro") }), song, actions, job]),
    past,
  ]);

  const songMeta = song => [clock(song.seconds), song.bpm ? `${Math.round(song.bpm)} BPM` : null].filter(Boolean).join(" · ");
  function row(song) {
    const link = el("button", { type: "button", className: "ui-row-link cee-row-button cee-stems-open", onclick: () => void show(song) }, [
      el("span", { className: "ui-row-icon" }, icon("layers")),
      el("span", { className: "ui-row-text" }, [el("span", { className: "ui-row-title", textContent: song.title }), el("span", { className: "ui-row-meta", textContent: `${day(song.created)} · ${songMeta(song)}` })]),
    ]);
    const drop = iconButton("", "trash", t("ai.delete", { name: song.title }));
    drop.addEventListener("click", async () => {
      if (!await window.ui.confirm({ title: t("ai.remove.title", { name: song.title }), text: t("stems.delete.text"), danger: true, confirmLabel: t("ai.remove") })) return;
      await results.remove(song.id).catch(code => toast(aiError(code), "error"));
    });
    return el("li", { className: "ui-row" }, [link, drop]);
  }

  let splitting = null;
  function finishSplit(outcome) {
    splitting?.(outcome);
    splitting = null;
  }

  const rows = new Map();
  function showSongs(songs) {
    past.hidden = !songs.length;
    fill(list, more.cut(songs).map(song => rows.get(song.id) ?? rows.set(song.id, row(song)).get(song.id)));
  }
  const results = aiResults(client, "stems", {
    show: showSongs,
    done(id) {
      finishSplit("success");
      const song = results.list.find(entry => entry.id === id);
      if (!song) return;
      if (shown && !open) void show(song);
      else toast(t("stems.done", { name: song.title }), "ok");
    },
    failed({ error }) { finishSplit("error"); toast(aiError(error), "error"); },
  });

  function work() {
    const running = client.working() && client.status.job.tool === "stems" ? client.status.job : null;
    go.disabled = !model.fits;
    pick.disabled = !!running || !!reading;
    progress(model.load ?? (running ? {
      key: "job", name: running.title, done: running.progress, total: 1, cancel: () => { finishSplit("cancelled"); void client.run("ai_stop"); },
      line: t("stems.splitting", { percent: Math.round(running.progress * 100), time: clock((Date.now() - running.started) / 1000) }),
    } : reading && { key: "read", name: reading.title, done: 0, total: 1, line: t("stems.reading"), cancel: () => { finishSplit("cancelled"); reading = null; work(); } }));
  }

  /** Reads the song, hands it to the app and starts the job. */
  async function split(file, id) {
    if (reading || client.working()) { toast(aiError("busy"), "error"); return; }
    const title = plainName(file.name);
    const mine = (reading = { title });
    splitting = beginOperation("stems", "split", id);
    work();
    try {
      const song = await decode(file).catch(() => { throw new Error(t("loop.unreadable", { name: file.name })); });
      if (reading !== mine) return;
      if (!song) throw new Error(aiError("long"));
      const tempo = await runChunked(detectBpmSteps(song[0], RATE));
      const length = song[0].length;
      for (let from = 0; from < length; from += PIECE * RATE) {
        if (reading !== mine) return;
        await client.read("ai_song", piece(song, from, Math.min(length, from + PIECE * RATE)), { headers: from ? {} : { "x-first": "1" } });
      }
      if (reading !== mine) return;
      await client.read("ai_start", { order: { model: id, title, notes: tempo.bpm ? { bpm: tempo.bpm } : {} } });
      pick.value = "";
      window.ui?.dropzoneFiles(pick, []);
    } catch (error) {
      if (reading === mine) { finishSplit("error"); toast(error instanceof Error ? error.message : aiError(error), "error"); }
    } finally {
      if (reading === mine) { reading = null; await client.refresh(); }
    }
  }
  pick.addEventListener("change", () => window.ui?.setFieldError(pick, null));
  go.addEventListener("click", () => {
    const file = pick.files?.[0];
    window.ui?.setFieldError(pick, file ? null : t("stems.missing"));
    if (!file) { pick.focus(); return; }
    void model.use(id => void split(file, id));
  });

  // ---- Mixer ----------------------------------------------------------------------------
  const title = el("h1", { className: "cee-home-title cee-loop-name", id: "cee-stems-title" });
  const facts = el("p", { className: "muted" });
  const another = el("button", { type: "button", className: "btn", id: "cee-stems-new", onclick: () => close() }, [icon("plus"), el("span", { textContent: t("stems.new") })]);
  const mixer = el("div", { className: "cee-stems-mixer", id: "cee-stems-mixer" });
  const toggle = el("button", { type: "button", className: "btn cee-stems-play", id: "cee-stems-play", title: t("loop.play"), ariaLabel: t("loop.play"), onclick: () => player.toggle() }, icon("play"));
  const rewind = iconButton("cee-stems-rewind", "skipBack", t("stems.rewind"));
  rewind.addEventListener("click", () => player.seek(0));
  const time = el("span", { className: "cee-stems-time" });
  const saveMix = el("button", { type: "button", className: "btn cee-primary", id: "cee-stems-save", onclick: () => mixdown() }, [icon("download"), el("span", { textContent: t("stems.saveMix") })]);
  const view = el("div", { className: "cee-sec", id: "cee-stems-song", hidden: true }, [
    el("div", { className: "cee-stems-head" }, [el("div", { className: "cee-stems-titles" }, [title, facts]), another]),
    mixer,
    el("div", { className: "cee-stems-transport" }, [toggle, rewind, time, saveMix]),
  ]);
  root.replaceChildren(home, view);

  const player = playback(draw);
  let was = null;
  function draw() {
    if (!open) return;
    const all = player.duration || open.song.seconds;
    const share = player.position / all;
    for (const track of open.tracks) {
      if (track.peaks) window.ui?.drawWave(track.canvas, track.peaks, { progress: share, gain: Math.max(track.muted ? 0 : track.gain, 0.02), normalize: false });
      track.head.style.left = `${share * 100}%`;
    }
    time.textContent = `${clock(player.position)} / ${clock(all)}`;
    if (was !== player.playing) { was = player.playing; showPlaying(toggle, was); }
  }

  const bytesOf = name => client.read("ai_result_read", { tool: "stems", id: open.song.id, name });
  const fileOf = name => `${open.song.title} ${t(STEMS[name])}.wav`;
  const attempt = work => work().catch(code => toast(aiError(code), "error"));

  function trackRow(name, index) {
    const label = t(STEMS[name]);
    const range = el("input", { type: "range", className: "ui-range", min: "0", max: "100", value: "100", ariaLabel: t("stems.volume", { name: label }), ariaOrientation: "vertical" });
    const fader = el("div", { className: "cee-stems-fader" }, range);
    const mute = iconButton("", "mute", t("stems.mute", { name: label }));
    mute.ariaPressed = "false";
    const canvas = el("canvas");
    const head = el("span", { className: "cee-stems-playhead" });
    const loading = el("span", { className: "ui-skeleton" });
    const wave = el("div", { className: "cee-stems-wave", ariaHidden: "true" }, [canvas, head, loading]);
    const cut = iconButton("", "scissors", t("stems.cut", { name: label }));
    cut.addEventListener("click", () => void attempt(async () => { const file = new File([await bytesOf(name)], fileOf(name), { type: "audio/wav" }); player.stop(); toEditor(file, open.song.bpm); }));
    const keep = iconButton("", "download", t("stems.save", { name: label }));
    keep.disabled = true;
    keep.addEventListener("click", () => saveTrack(name, track.buffer));
    const node = el("div", { className: "cee-stems-track", role: "group", ariaLabel: label }, [
      el("span", { className: "cee-stems-name", textContent: label }),
      el("div", { className: "cee-stems-channel" }, [fader, mute]), wave,
      el("div", { className: "cee-stems-acts" }, [cut, keep]),
    ]);
    node.dataset.stem = name;
    const track = { node, canvas, head, loading, range, keep, gain: 1, muted: false, buffer: null, raw: null, peaks: null };
    // The fader is a level slider turned upright: its width follows the height it stands in.
    new ResizeObserver(() => { range.style.width = `${fader.clientHeight}px`; draw(); }).observe(wave);
    const apply = () => {
      const now = track.muted ? 0 : track.gain;
      player.gain(index, now);
      node.toggleAttribute("data-silent", now === 0);
      draw();
    };
    range.addEventListener("input", () => { track.gain = Number(range.value) / 100; apply(); });
    mute.addEventListener("click", () => { track.muted = !track.muted; mute.ariaPressed = String(track.muted); apply(); });
    dragPosition(wave, player);
    return track;
  }

  async function show(song) {
    player.clear();
    const mine = (open = { song, tracks: song.stems.map(trackRow) });
    title.textContent = song.title;
    facts.textContent = songMeta(song);
    mixer.replaceChildren(...mine.tracks.map(track => track.node));
    for (const { range } of mine.tracks) window.ui?.syncRange(range);
    for (const button of [toggle, rewind, saveMix]) button.disabled = true;
    home.hidden = true;
    view.hidden = false;
    draw();
    try {
      // One after the other: all of them at once would hold every raw file and every decoded track in memory.
      for (const [index, track] of mine.tracks.entries()) {
        const buffer = await decodeSound(await bytesOf(song.stems[index]));
        if (open !== mine) return;
        track.buffer = buffer;
        track.raw = window.ui?.peaksFromBuffer(buffer);
        track.loading.remove();
        track.keep.disabled = false;
        // One scale for all, so a quiet track looks quiet.
        const loudest = Math.max(...mine.tracks.flatMap(each => (each.raw ? [...each.raw] : [])), 1e-6);
        for (const each of mine.tracks) if (each.raw) each.peaks = each.raw.map(value => value / loudest);
        draw();
      }
    } catch (code) {
      if (open !== mine) return;
      toast(aiError(code), "error");
      close();
      return;
    }
    player.load(mine.tracks.map(track => track.buffer));
    for (const [index, track] of mine.tracks.entries()) player.gain(index, track.muted ? 0 : track.gain);
    for (const button of [toggle, rewind, saveMix]) button.disabled = false;
    draw();
    const key = await runChunked(detectKeySteps(notesOf(mine.tracks), mine.tracks[0].buffer.sampleRate));
    if (open === mine && key) facts.textContent = `${songMeta(song)} · ${keyName(key)}`;
  }

  function close() {
    player.clear();
    open = null;
    mixer.replaceChildren();
    view.hidden = true;
    home.hidden = false;
  }

  const saveSound = (name, channels, rate) => void save({ rate, bpm: open.song.bpm, parts: [{ id: "all", label: "", name, frames: channels[0].length, channels: channels.length, sound: () => channels }] });
  const saveTrack = (stem, buffer) => saveSound(stemTitle(stem, open.song), Array.from({ length: buffer.numberOfChannels }, (_, c) => buffer.getChannelData(c)), buffer.sampleRate);

  /** The tracks as loud as the faders have them, as one sound. */
  function mixdown() {
    const heard = open.tracks.map(({ buffer, gain, muted }) => ({ buffer, gain: muted ? 0 : gain })).filter(({ gain }) => gain > 0);
    if (!heard.length) { toast(messageText("stems.silent"), "error"); return; }
    const { length, sampleRate } = heard[0].buffer;
    const mix = [0, 1].map(channel => {
      const sum = new Float32Array(length);
      for (const { buffer, gain } of heard) {
        const data = buffer.getChannelData(Math.min(channel, buffer.numberOfChannels - 1));
        for (let i = 0; i < length; i++) sum[i] += data[i] * gain;
      }
      return sum;
    });
    saveSound(`${t("stems.mix")} ${open.song.title}`, mix, sampleRate);
  }

  // Space plays, the arrows jump, as long as no control has the focus.
  document.addEventListener("keydown", event => {
    if (!shown || !open || !player.duration || event.target.closest("input, select, textarea, button, a, [contenteditable], dialog")) return;
    const jump = { ArrowRight: JUMP, ArrowLeft: -JUMP }[event.key];
    if (event.code !== "Space" && !jump) return;
    event.preventDefault();
    if (jump) player.seek(player.position + jump); else player.toggle();
  });

  return {
    /** Splits a sound of another page. */
    async take(file) {
      await client.refresh();
      if (reading || client.working()) { toast(aiError("busy"), "error"); return; }
      if (open) close();
      const files = new DataTransfer();
      files.items.add(file);
      pick.files = files.files;
      pick.dispatchEvent(new Event("change", { bubbles: true }));
      if (!go.disabled) go.click();
    },
    select(on) {
      if (on === shown) return;
      shown = on;
      if (!on) { player.stop(); return; }
      void client.refresh();
      void results.load();
    },
  };
}
