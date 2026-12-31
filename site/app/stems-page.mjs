/**
 * The page Stem Extractor: a song goes in, its voices and instruments come out as single tracks to hear, mix and save,
 * or to cut a loop from. A model on this computer splits it (src-tauri/src/ai.rs), so nothing is sent anywhere.
 */
import { el } from "./fields.mjs";
import { locale, t } from "./i18n.mjs";
import { iconButton } from "./controls.mjs";
import { icon } from "./icons.mjs";
import { toastFor } from "./toast.mjs";
import { saveFile } from "./save-file.mjs";
import { showJob, size } from "./job.mjs";
import { aiError, aiResults } from "./ai-client.mjs";
import { modelPanel } from "./ai-models.mjs";
import { clock, decodeSound, dragPosition, playback, showPlaying } from "./playback.mjs";
import { keyName } from "./key-name.mjs";
import { modelFor } from "../../src/ai-fit.mjs";
import { detectBpmSteps, runChunked } from "../../src/bpm-detect.mjs";
import { detectKeySteps } from "../../src/key-detect.mjs";
import { toWav16 } from "../../src/loop-cut.mjs";

const toast = toastFor("h:wavs");
/** What the models work with. */
const RATE = 44100;
const MAX_SECONDS = 600;
/** The song goes to the app in pieces of this many seconds. */
const PIECE = 20;
const JUMP = 5;
const PICKED = "cee.ai.stems";
const STEMS = { vocals: "stems.vocals", drums: "stems.drums", bass: "stems.bass", other: "stems.other", piano: "stems.piano", accompaniment: "stems.accompaniment" };
const MODELS = {
  "stems-2": { title: "stems.model2", text: "stems.model2.text" },
  "stems-4": { title: "stems.model4", text: "stems.model4.text" },
  "stems-5": { title: "stems.model5", text: "stems.model5.text" },
};

const day = when => new Intl.DateTimeFormat(locale(), { dateStyle: "medium" }).format(when);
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
 * @param {{ client: ReturnType<import("./ai-client.mjs").aiClient>, toLoop: (file: File, bpm?: number) => void }} options toLoop: opens a track on the page BPM & Loops
 */
export function stemsPage(root, { client, toLoop }) {
  let shown = false;
  /** The song that is being read; a newer one or a stop makes the older run end. */
  let reading = null;
  let step = null;
  /** The song on the mixer: its entry and its tracks. */
  let open = null;
  let picked = null;
  try { picked = localStorage.getItem(PICKED); } catch {}

  // ---- Songs ----------------------------------------------------------------------------
  const pick = el("input", { type: "file", className: "ui-dropzone-input", id: "cee-stems-file", accept: "audio/*,video/*" });
  const zone = el("label", { className: "ui-dropzone" }, [
    pick,
    el("span", { className: "ui-dropzone-title" }, [el("span", { className: "ui-dropzone-drag", textContent: t("stems.drop.drag") }), t("common.pick")]),
    el("span", { className: "ui-dropzone-hint", textContent: t("stems.drop.hint") }),
    el("span", { className: "ui-dropzone-files" }),
  ]);
  const kinds = el("div", { className: "ui-segmented", role: "radiogroup", id: "cee-stems-kind", ariaLabel: t("stems.kind") });
  const kindField = el("div", { className: "ui-field" }, [el("span", { className: "ui-field-label", textContent: t("stems.kind") }), kinds]);
  const job = el("div", { className: "ui-job", id: "cee-stems-job", hidden: true });
  const work = el("div", { className: "cee-sec", id: "cee-stems-work", hidden: true }, [kindField, zone, job]);
  const panel = modelPanel(client, { tool: "stems", toast, words: Object.fromEntries(Object.entries(MODELS).map(([id, { title, text }]) => [id, { title: t(title), text: t(text) }])) });
  const used = el("span", { className: "ui-section-meta" });
  const list = el("ul", { className: "ui-list", id: "cee-stems-list" });
  const past = el("div", { className: "cee-sec", id: "cee-stems-past", hidden: true }, [el("div", { className: "ui-section-head" }, [el("h2", { className: "ui-section-title", textContent: t("ai.past") }), used]), list]);
  const home = el("div", { className: "cee-sec" }, [
    el("h1", { className: "cee-home-title", textContent: t("nav.stems") }),
    el("p", { textContent: t("stems.intro") }),
    work, panel.node, past,
  ]);

  const songMeta = song => [clock(song.seconds), song.bpm ? `${Math.round(song.bpm)} BPM` : null].filter(Boolean).join(" · ");
  function row(song) {
    const link = el("button", { type: "button", className: "ui-row-link cee-stems-open", onclick: () => void show(song) }, [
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

  const results = aiResults(client, "stems", {
    show(songs) {
      past.hidden = !songs.length;
      used.textContent = size(songs.reduce((all, song) => all + song.bytes, 0));
      list.replaceChildren(...songs.map(row));
    },
    done(id) {
      const song = results.list.find(entry => entry.id === id);
      if (!song) return;
      toast(t("stems.done", { name: song.title }), "ok");
      if (shown && !open) void show(song);
    },
    failed: ({ error }) => toast(aiError(error), "error"),
  });

  function choose(models) {
    const there = models.filter(m => m.installed);
    kindField.hidden = there.length < 2;
    const now = modelFor("stems", client.status, picked);
    const key = there.map(m => m.id).join();
    if (kinds.dataset.of !== key) {
      kinds.dataset.of = key;
      kinds.replaceChildren(...there.map(({ id, stems }) => el("label", { className: "ui-segmented-option" }, [
        el("input", { type: "radio", name: "cee-stems-kind", value: id, onchange: () => { picked = id; try { localStorage.setItem(PICKED, id); } catch {} } }),
        el("span", { textContent: String(stems.length) }),
      ])));
    }
    for (const input of kinds.querySelectorAll("input")) input.checked = input.value === now;
  }

  client.listen(status => {
    if (!status) return;
    choose(status.models.filter(m => m.tool === "stems"));
    work.hidden = !status.models.some(m => m.tool === "stems" && m.installed);
    const running = client.working() && status.job.tool === "stems" ? status.job : null;
    zone.hidden = !!running || !!reading;
    if (running) {
      step ??= showJob(job, running.title, { id: "cee-stems-stop", cancel: () => void client.run("ai_stop") });
      step(running.progress, 1, t("stems.splitting", { percent: Math.round(running.progress * 100), time: clock((Date.now() - running.started) / 1000) }));
    } else if (!reading) { step = null; job.hidden = true; }
  });

  /** Reads the song, hands it to the app and starts the job. */
  async function split(file) {
    if (client.working()) { toast(aiError("busy"), "error"); return; }
    const mine = (reading = {});
    const title = plainName(file.name);
    const say = showJob(job, title, { id: "cee-stems-stop", cancel: () => { reading = null; void client.refresh(); } });
    zone.hidden = true;
    say(0, 1, t("stems.reading"));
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
      const model = modelFor("stems", client.status, picked);
      await client.read("ai_start", { order: { model, title, notes: tempo.bpm ? { bpm: tempo.bpm } : {} } });
    } catch (error) {
      if (reading === mine) toast(error instanceof Error ? error.message : aiError(error), "error");
    } finally {
      if (reading === mine) { reading = null; step = null; await client.refresh(); }
    }
  }
  pick.addEventListener("change", () => {
    const file = pick.files?.[0];
    pick.value = "";
    if (file) void split(file);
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
    const save = iconButton("", "download", t("stems.save", { name: label }));
    save.addEventListener("click", () => void attempt(async () => saveFile(new Uint8Array(await bytesOf(name)), fileOf(name), { type: "audio/wav", analytics: { feature: "samples" } })));
    const cut = iconButton("", "scissors", t("stems.cut", { name: label }));
    cut.addEventListener("click", () => void attempt(async () => { const file = new File([await bytesOf(name)], fileOf(name), { type: "audio/wav" }); player.stop(); toLoop(file, open.song.bpm); }));
    const node = el("div", { className: "cee-stems-track", role: "group", ariaLabel: label }, [
      el("span", { className: "cee-stems-name", textContent: label }),
      el("div", { className: "cee-stems-channel" }, [fader, mute]), wave,
      el("div", { className: "cee-stems-acts" }, [save, cut]),
    ]);
    node.dataset.stem = name;
    const track = { node, canvas, head, loading, range, gain: 1, muted: false, buffer: null, raw: null, peaks: null };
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

  /** The tracks as loud as the faders have them, as one WAV. */
  function mixdown() {
    const heard = open.tracks.map(({ buffer, gain, muted }) => ({ buffer, gain: muted ? 0 : gain })).filter(({ gain }) => gain > 0);
    if (!heard.length) { toast(t("stems.silent"), "error"); return; }
    const { length, sampleRate } = heard[0].buffer;
    const mix = [0, 1].map(channel => {
      const sum = new Float32Array(length);
      for (const { buffer, gain } of heard) {
        const data = buffer.getChannelData(Math.min(channel, buffer.numberOfChannels - 1));
        for (let i = 0; i < length; i++) sum[i] += data[i] * gain;
      }
      return sum;
    });
    saveFile(toWav16(mix, sampleRate), `${open.song.title} ${t("stems.mix")}.wav`, { type: "audio/wav", analytics: { feature: "samples" } });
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
    select(on) {
      if (on === shown) return;
      shown = on;
      if (!on) { player.stop(); return; }
      void client.refresh();
      void results.load();
    },
  };
}
