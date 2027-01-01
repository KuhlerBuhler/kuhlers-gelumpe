/**
 * The page Editor: a sound goes in, is cut and shaped on its waveform and saved wherever it is needed. Tempo, key and loops of
 * whole bars are part of it. src/sound-edit.mjs does the work on the sound, src/loop-cut.mjs and src/bpm-detect.mjs find the loops.
 */
import { el } from "./fields.mjs";
import { t } from "./i18n.mjs";
import { iconButton, symbolButton } from "./controls.mjs";
import { icon } from "./icons.mjs";
import { openMenu } from "./menu.mjs";
import { closeOutput, openOutput } from "./playback.mjs";
import { toastFor } from "./toast.mjs";
import { dropzoneClear } from "./dropzone-clear.mjs";
import { keyName } from "./key-name.mjs";
import { secondsText } from "./sound-save.mjs";
import { BPM_MAX, BPM_MIN, NEW_BPM_MAX } from "./tempo-change.mjs";
import { stamp, waveView } from "./wave-view.mjs";
import { detectBpmSteps, runChunked } from "../../src/bpm-detect.mjs";
import { detectKeySteps } from "../../src/key-detect.mjs";
import { beginOperation } from "./analytics-transfer.mjs";
import { findDownbeat, snapZero } from "../../src/loop-cut.mjs";
import { beatCandidates, snapBeat, soundEdit } from "../../src/sound-edit.mjs";
import { stretchSteps } from "../../src/time-stretch.mjs";
import { NAME_MAX } from "../../src/sample-file.mjs";

const toast = toastFor("h:wavs");
export const RATE = 48000;
const MAX_SECONDS = 600;
const BARS = [1, 2, 4, 8];
/** What fits in one row on a phone. */
const MAX_CANDS = 4;
const MS = RATE / 1000;
/** What is heard on each side of a stretch that is left out. */
const AROUND = 2 * RATE;
const LOUDER = 10 ** (3 / 20);

const clock = seconds => `${Math.floor(seconds / 60)}:${(seconds % 60).toFixed(1).padStart(4, "0")}`;
const plainName = file => file.replace(/\.[^.]*$/, "");

/** The file as one or two channels at 48 kHz, null when it is too long. */
export async function decodeFile(file) {
  const Offline = globalThis.OfflineAudioContext ?? globalThis.webkitOfflineAudioContext;
  const sound = await new Offline(2, 1, RATE).decodeAudioData(await file.arrayBuffer());
  if (sound.duration > MAX_SECONDS) return null;
  return Array.from({ length: Math.min(2, sound.numberOfChannels) }, (_, c) => sound.getChannelData(c));
}

/**
 * @param {HTMLElement} root
 * @param {{ save: ReturnType<import("./sound-save.mjs").soundSaver> }} options
 * @returns {{ select: (on: boolean) => void, open: (file: File, options?: { bpm?: number|null, over?: { catalog: number, title: string, slot: number, name: string }|null }) => Promise<void> }}
 *   select: whether the page is the open one; open: takes a sound of another page
 */
export function sampleEditorPage(root, { save }) {
  let shown = false;
  let edit = null;
  let fileName = "";
  /** The sound of the catalog that was opened, null for any other. */
  let over = null;
  /** The file that is being looked at; a newer one makes the older run end without a result. */
  let token = null;
  /** Samples from beat to beat, null while no tempo is known. */
  let period = null;
  /** The key of the sound, null while none is known. */
  let bars = null;
  let cands = [];
  let clip = null;
  /** What was picked before each step, so undo brings that back too. */
  let trail = [];
  /**
   * The tempo at each step. track: the tempo of the track it was, null while the sound still has it; speed: how much faster than
   * the step before, only where the step is that change.
   * @type {{ period: number|null, track: number|null, speed: number|null }[]}
   */
  let tempos = [];
  let step = 0;
  let savedStep = 0;

  // ---- The parts of the page ---------------------------------------------------------------
  const pick = el("input", { type: "file", className: "ui-dropzone-input", id: "cee-edit-file", accept: "audio/*" });
  const zone = el("label", { className: "ui-dropzone" }, [
    pick,
    el("span", { className: "ui-dropzone-title" }, [el("span", { className: "ui-dropzone-drag", textContent: t("loop.drop.drag") }), t("common.pick")]),
    el("span", { className: "ui-dropzone-hint", textContent: t("loop.drop.hint") }),
    el("span", { className: "ui-dropzone-files" }),
  ]);
  const pickZone = el("div", {}, zone);
  dropzoneClear(pick);

  const jobMeta = el("span", { className: "ui-job-meta" });
  const jobBar = el("div", { className: "ui-progress", role: "progressbar" }, [el("span", { className: "ui-progress-bar" })]);
  const jobName = el("span", { className: "ui-job-name" });
  const job = el("div", { className: "ui-job", id: "cee-edit-job", hidden: true }, [el("div", { className: "ui-job-head" }, jobName), jobBar, jobMeta]);
  const showJob = (name, text, percent = null) => { jobName.textContent = name; jobMeta.textContent = text; window.ui?.setProgress(jobBar, percent, name); };

  const button = (id, text, onclick, className = "btn") => el("button", { type: "button", className, id, textContent: text, onclick });
  const field = (label, control, props = {}) => el("div", { className: "ui-field" }, [el(props.htmlFor ? "label" : "span", { className: "ui-field-label", textContent: label, ...props }), control]);
  const option = (name, value, text, checked, onchange) => el("label", { className: "ui-segmented-option" }, [el("input", { type: "radio", name, value: String(value), checked, onchange }), el("span", { textContent: text })]);
  const switchOf = (id, text, checked, onchange = () => {}) => {
    const input = el("input", { type: "checkbox", role: "switch", id, checked, onchange });
    return { input, node: el("label", { className: "ui-switch" }, [input, el("span", { className: "ui-switch-track" }), text]) };
  };
  const tool = (id, glyph, key, act) => { const b = symbolButton(id, glyph, t(key)); b.addEventListener("click", act); return b; };
  const small = (id, glyph, key, act) => { const b = iconButton(id, glyph, t(key)); b.addEventListener("click", act); return b; };

  const title = el("h1", { className: "cee-home-title cee-loop-name", id: "cee-edit-name" });
  const other = small("cee-edit-other", "swap", "backup.other", () => pick.click());
  const head = el("div", {}, [title, other]);
  // Without a sound the title would repeat the page name of the navbar.
  const showName = name => { title.textContent = name || t("plugins.page.editor"); head.className = name ? "cee-loop-head" : "ui-sr-only"; other.hidden = !name; };

  const wave = waveView({ rate: RATE, snap, onSelect: picked });
  const times = el("output", { className: "cee-edit-times", id: "cee-edit-times" });

  const play = el("button", { type: "button", className: "btn cee-edit-play", id: "cee-edit-play", onclick: () => toggle() });
  const loop = small("cee-edit-loop", "repeat", "editor.loop", () => setLoop(loop.ariaPressed !== "true"));
  const without = tool("cee-edit-without", "headphones", "editor.without", () => (player?.kind === "without" ? stop() : start("without")));
  const closer = small("cee-edit-closer", "zoomIn", "draw.zoomIn", () => { wave.zoom(0.5); looks(); });
  const wider = small("cee-edit-wider", "zoomOut", "editor.zoomOut", () => { wave.zoom(2); looks(); });
  const transport = el("div", { className: "cee-edit-bar" }, [play, loop, without, times, el("span", { className: "cee-edit-zoom" }, [wider, closer])]);

  const undo = small("cee-edit-undo", "undo", "sampleset.undo", () => back());
  const redo = small("cee-edit-redo", "redo", "sampleset.redo", () => again());
  const cut = tool("cee-edit-cut", "scissors", "editor.cut", () => { copyPick(); cutPick(); });
  const keep = tool("cee-edit-keep", "crop", "editor.keep", () => keepPick());
  const copy = tool("cee-edit-copy", "copy", "draw.copy", () => copyPick());
  const paste = tool("cee-edit-paste", "clipboard", "draw.paste", () => pasteClip());
  const more = small("cee-edit-more", "more", "editor.more", () => {
    const box = more.getBoundingClientRect();
    openMenu(box.left, box.bottom, [
      ...(wave.stretch ? [[t("editor.silence"), () => change((a, b) => edit.silence(a, b))]] : []),
      [t("editor.louder"), () => change((a, b) => edit.amplify(a, b, LOUDER))],
      [t("editor.quieter"), () => change((a, b) => edit.amplify(a, b, 1 / LOUDER))],
      [t("loop.normalize"), () => change((a, b) => edit.normalize(a, b))],
      [t("editor.fadeIn"), () => change((a, b) => edit.fadeIn(a, b))],
      [t("editor.fadeOut"), () => change((a, b) => edit.fadeOut(a, b))],
      [t("editor.reverse"), () => change((a, b) => edit.reverse(a, b))],
    ], more);
  });
  more.setAttribute("aria-haspopup", "menu");
  const tools = el("div", { className: "cee-edit-bar", id: "cee-edit-tools" }, [undo, redo, cut, keep, copy, paste, more]);

  const bpmInput = el("input", { className: "input", type: "number", id: "cee-edit-bpm", min: String(BPM_MIN), max: String(BPM_MAX), step: "0.1", onchange: () => setBpm(Number(bpmInput.value)) });
  const newBpmInput = el("input", { className: "input", type: "number", id: "cee-edit-new-bpm", min: String(BPM_MIN), max: String(NEW_BPM_MAX), step: "0.1", onchange: () => void setNewBpm(Number(newBpmInput.value)) });
  const keyOut = el("output", { className: "cee-loop-key", id: "cee-edit-key" });
  const keyField = field(t("loop.key"), keyOut);
  const barsSwitch = el("div", { className: "ui-segmented", role: "radiogroup", id: "cee-edit-bars", ariaLabel: t("loop.bars") }, BARS.map(n => option("cee-edit-bars", n, String(n), false, () => findLoops(n))));
  const barsField = field(t("loop.bars"), barsSwitch);
  const candBox = el("div", { className: "ui-segmented", role: "radiogroup", id: "cee-edit-cands", ariaLabel: t("loop.cands") });
  const candField = field(t("loop.cands"), candBox);
  const beatSnap = switchOf("cee-edit-snap", t("editor.snap"), true);
  const metro = switchOf("cee-edit-metro", t("loop.metronome"), false);
  const beatRow = el("div", { className: "cee-loop-row" }, [beatSnap.node, metro.node]);
  const shifts = [-10, -1, 1, 10].map(ms => button(`cee-edit-shift-${ms}`, `${ms > 0 ? "+" : ""}${ms} ms`, () => shift(ms * MS), "btn sm"));
  const shiftRow = field(t("loop.shift"), el("div", { className: "toolbar", id: "cee-edit-shifts" }, shifts));
  const beat = el("div", { className: "cee-sec", id: "cee-edit-beat" }, [
    el("h2", { className: "ui-section-title", textContent: t("nav.bpm") }),
    el("div", { className: "cee-loop-row" }, [field(t("loop.bpm"), bpmInput, { htmlFor: bpmInput.id }), field(t("loop.newBpm"), newBpmInput, { htmlFor: newBpmInput.id }), keyField, barsField, candField, shiftRow]),
    beatRow,
  ]);
  const saveButton = el("button", { type: "button", className: "btn cee-primary", id: "cee-edit-save", textContent: t("common.save"), onclick: () => void saveSound() });
  const result = el("div", { className: "cee-sec", id: "cee-edit-result", hidden: true }, [
    el("div", { className: "cee-edit-board" }, [wave.node, transport, tools]),
    beat,
    el("div", { className: "actions" }, saveButton),
  ]);
  showName("");
  root.replaceChildren(el("div", { className: "cee-sec" }, [head, pickZone, job, result]));

  // ---- What is picked ----------------------------------------------------------------------
  const bpm = () => (60 * RATE) / period;
  const looping = () => loop.ariaPressed === "true";
  /** The picked stretch, or the whole sound. */
  const reach = () => wave.stretch ?? { from: 0, to: edit.length };

  /** A place set by hand goes to a beat close by, else to where the signal crosses zero. */
  function snap(pos, near) {
    if (!edit) return pos;
    if (beatSnap.input.checked && edit.beats.length) {
      const bar = snapBeat(edit.beats, pos, near, { bars: true });
      const at = bar === pos ? snapBeat(edit.beats, pos, near) : bar;
      if (at !== pos) return at;
    }
    return snapZero(edit.mono, pos, RATE);
  }

  function picked() {
    looks();
    if (player?.kind === "without") { if (!wave.stretch) stop(); } else restart();
  }

  /** Shows what can be done now. */
  function looks() {
    const { stretch } = wave;
    times.textContent = stretch
      ? t("editor.times", { from: stamp(stretch.from / RATE), to: stamp(stretch.to / RATE), length: secondsText((stretch.to - stretch.from) / RATE) })
      : `${stamp(wave.cursor / RATE)} / ${stamp(edit.length / RATE)}`;
    const all = !stretch || stretch.to - stretch.from >= edit.length;
    cut.hidden = keep.hidden = without.hidden = all;
    copy.hidden = shiftRow.hidden = !stretch;
    paste.hidden = !clip;
    undo.disabled = !edit.canUndo;
    redo.disabled = !edit.canRedo;
    wider.disabled = !wave.zoomed;
  }

  function setLoop(on) {
    loop.ariaPressed = String(on);
    restart();
  }

  // ---- Changing the sound ------------------------------------------------------------------
  /** Shows the sound as it is after a step. */
  function refresh() {
    wave.show(edit.channels, edit.beats);
    bars = null;
    cands = [];
    showLoops();
    looks();
  }

  /** Runs a step on the picked stretch or on everything; `work` may give the stretch to pick afterwards. before: what undo picks. */
  function change(work, { tempo = { ...tempos[step], speed: null }, before = { stretch: wave.stretch, cursor: wave.cursor } } = {}) {
    if (!edit) return;
    const was = edit.length;
    const could = edit.canRedo;
    const { from, to } = reach();
    stop();
    const mark = edit.channels;
    const next = work(from, to);
    if (edit.channels === mark && edit.length === was && edit.canRedo === could) return;
    trail = [...trail.slice(0, step), before];
    step++;
    tempos = [...tempos.slice(0, step), tempo];
    recall();
    if (savedStep >= step) savedStep = -1;
    refresh();
    if (next) wave.select(next.from, next.to);
  }
  const cutPick = () => { if (wave.stretch) change((from, to) => { edit.cutOut(from, to); return { from: Math.min(from, edit.length), to: Math.min(from, edit.length) }; }); };
  const keepPick = () => { if (wave.stretch) change((from, to) => { edit.keep(from, to, { loop: looping() }); return looping() ? { from: 0, to: edit.length } : { from: 0, to: 0 }; }); };
  function copyPick() {
    if (!wave.stretch) return;
    clip = edit.copy(wave.stretch.from, wave.stretch.to);
    looks();
  }
  const pasteClip = () => { if (clip) change(() => { const at = wave.cursor; edit.paste(clip, at); return { from: at, to: at + clip.length }; }); };
  function back() {
    if (!edit?.canUndo) return;
    stop();
    edit.undo();
    step--;
    recall();
    refresh();
    const { stretch, cursor } = trail[step];
    wave.select(stretch?.from ?? cursor, stretch?.to ?? cursor);
    wave.reveal();
  }
  function again() {
    if (!edit?.canRedo) return;
    stop();
    edit.redo();
    step++;
    recall();
    refresh();
    wave.select(Math.min(wave.cursor, edit.length), Math.min(wave.cursor, edit.length));
  }

  // ---- Tempo and loops ---------------------------------------------------------------------
  const same = (a, b) => a.toFixed(1) === b.toFixed(1);
  /** The tempo of the track the sound comes from. */
  const trackBpm = () => tempos[step].track ?? bpm();
  function setBpm(value) {
    if (value >= BPM_MIN && value <= BPM_MAX) {
      const first = edit.beats[0]?.at ?? 0;
      const { track } = tempos[step];
      period = (60 * RATE) / (track === null ? value : (value * bpm()) / track);
      tempos[step] = { ...tempos[step], period, track: track && value };
      const beats = [];
      for (let at = first % period; at < edit.length; at += period) beats.push(at);
      markBeats(beats);
      bars = null;
      cands = [];
      showLoops();
    }
    showBpm();
  }
  /** Makes the whole sound faster or slower. A tempo after a tempo starts from the sound as it was before, so it does not wear out. */
  async function setNewBpm(value) {
    if (!period || !(value >= BPM_MIN && value <= NEW_BPM_MAX) || same(value, bpm())) { showBpm(); return; }
    stop();
    const mine = token;
    const { speed } = tempos[step];
    const from = bpm() / (speed ?? 1);
    const back = speed !== null && same(value, from);
    let source = edit.channels;
    if (speed !== null) { edit.undo(); source = edit.channels; edit.redo(); }
    let sound = null;
    if (!back) {
      const typing = document.activeElement === newBpmInput;
      const name = t("editor.tempo.working");
      const slow = setTimeout(() => { job.hidden = false; }, 300);
      result.inert = true;
      showJob(name, "", 0);
      sound = await runChunked(stretchSteps(source, RATE, from / value), { onProgress: p => { if (token === mine) showJob(name, "", Math.round(p * 100)); } });
      clearTimeout(slow);
      result.inert = false;
      // Another sound is being opened, the bar is its own now.
      if (token !== mine) return;
      job.hidden = true;
      if (typing) newBpmInput.focus();
    }
    const ratio = bpm() / value;
    const track = trackBpm();
    const places = ({ from: a, to: b }) => ({ from: Math.round(a * ratio), to: Math.round(b * ratio) });
    const pickedNow = places(wave.stretch ?? { from: wave.cursor, to: wave.cursor });
    const loops = { bars, cands: cands.map(c => ({ ...c, start: Math.round(c.start * ratio), end: Math.round(c.end * ratio) })), at: [...candBox.querySelectorAll("input")].findIndex(input => input.checked) };
    let before;
    if (speed !== null) {
      edit.undo();
      step--;
      recall();
      before = trail[step];
      if (!same(bpm(), from)) setBpm((trackBpm() * from) / bpm());
    }
    if (back) refresh();
    else change(() => edit.retime(sound, from / value), { before, tempo: { period: (60 * RATE) / value, track, speed: value / from } });
    ({ bars, cands } = loops);
    showLoops(loops.at);
    wave.select(Math.min(pickedNow.from, edit.length), Math.min(pickedNow.to, edit.length));
  }
  function markBeats(places) {
    const down = findDownbeat(edit.mono, RATE, places.map(at => at / RATE));
    edit.beats = places.map((at, i) => ({ at: Math.round(at), bar: (i - down) % 4 === 0 }));
    wave.beats = edit.beats;
  }
  /** The tempo as it is at this step. */
  function recall() {
    ({ period } = tempos[step]);
    showBpm();
  }
  function showBpm() {
    bpmInput.value = period ? trackBpm().toFixed(1) : "";
    newBpmInput.value = period ? bpm().toFixed(1) : "";
    newBpmInput.disabled = !period;
  }

  function findLoops(count) {
    bars = count;
    cands = beatCandidates(edit.mono, RATE, edit.beats, period, bars).slice(0, MAX_CANDS);
    showLoops();
    if (!cands.length) { toast(t("editor.noLoop"), "info"); return; }
    loop.ariaPressed = "true";
    pickLoop(0);
  }
  function pickLoop(i) {
    wave.select(snapZero(edit.mono, cands[i].start, RATE), snapZero(edit.mono, cands[i].end, RATE));
    wave.reveal();
  }
  function showLoops(at = 0) {
    const beats = edit.beats.length;
    for (const input of barsSwitch.querySelectorAll("input")) { input.checked = Number(input.value) === bars; input.disabled = Number(input.value) * 4 >= beats; }
    barsField.hidden = beats <= BARS[0] * 4;
    beatRow.hidden = !beats;
    candField.hidden = cands.length < 2;
    candBox.replaceChildren(...cands.map((c, i) => option("cee-edit-cand", i, clock(c.start / RATE), i === at, () => pickLoop(i))));
  }
  function shift(samples) {
    const { from, to } = wave.stretch;
    const by = Math.max(-from, Math.min(edit.length - to, Math.round(samples)));
    wave.select(from + by, to + by);
  }

  // ---- Hearing -----------------------------------------------------------------------------
  let audio = null;
  let player = null;
  let later = 0;
  /** The whole sound as a buffer, made once per state. */
  let whole = null;
  const bufferOf = sound => {
    const buffer = audio.createBuffer(sound.length, sound[0].length, RATE);
    sound.forEach((data, c) => buffer.copyToChannel(data, c));
    return buffer;
  };
  function click(time, strong) {
    const osc = audio.createOscillator();
    const gain = audio.createGain();
    osc.frequency.value = strong ? 1500 : 1000;
    gain.gain.setValueAtTime(strong ? 0.6 : 0.3, time);
    gain.gain.exponentialRampToValueAtTime(0.001, time + 0.01);
    osc.connect(gain).connect(audio.destination);
    osc.start(time);
    osc.stop(time + 0.012);
  }

  /** Plays from the cursor, the picked stretch, that stretch as a loop, or with "without" how it sounds when it is cut out. */
  function start(kind = "play") {
    stop();
    audio = openOutput();
    const { stretch } = wave;
    const cycle = kind === "play" && looping();
    const { from, to } = stretch ?? { from: cycle || wave.cursor >= edit.length - MS ? 0 : wave.cursor, to: edit.length };
    const source = audio.createBufferSource();
    let offset = 0;
    let seconds = (to - from) / RATE;
    /** Where in the sound the playback is after so many samples. */
    let place = at => from + at;
    let beats = edit.beats.filter(b => b.at >= from && b.at < to).map(b => ({ time: (b.at - from) / RATE, bar: b.bar }));
    if (kind === "without") {
      const sound = edit.gap(from, to, AROUND);
      const lead = Math.min(AROUND, from);
      source.buffer = bufferOf(sound);
      seconds = sound[0].length / RATE;
      place = at => (at < lead ? from - lead + at : to + at - lead);
      beats = [];
    } else if (cycle) {
      source.buffer = bufferOf(edit.stretch(from, to, { loop: true }));
      source.loop = true;
    } else {
      if (whole?.of !== edit.channels) whole = { of: edit.channels, buffer: bufferOf(edit.channels) };
      source.buffer = whole.buffer;
      offset = from / RATE;
    }
    source.connect(audio.destination);
    const begun = audio.currentTime + 0.05;
    if (cycle) source.start(begun); else source.start(begun, offset, seconds);
    let next = 0;
    const timer = setInterval(() => {
      for (; beats.length && (cycle || next < beats.length); next++) {
        const { time, bar } = beats[next % beats.length];
        const at = begun + Math.floor(next / beats.length) * seconds + time;
        if (at > audio.currentTime + 0.12) break;
        if (metro.input.checked && at >= audio.currentTime) click(at, bar);
      }
    }, 25);
    player = { kind, frame: 0, halt() { clearInterval(timer); source.onended = null; source.stop(); source.disconnect(); } };
    source.onended = stop;
    window.ui?.claimAudio?.(stop);
    showPlay();
    const run = () => {
      const passed = Math.max(0, audio.currentTime - begun);
      wave.play(place((cycle ? passed % seconds : Math.min(passed, seconds)) * RATE));
      player.frame = requestAnimationFrame(run);
    };
    run();
  }
  function stop() {
    clearTimeout(later);
    if (!player) return;
    cancelAnimationFrame(player.frame);
    player.halt();
    player = null;
    window.ui?.releaseAudio?.(stop);
    closeOutput();
    wave.play(null);
    showPlay();
  }
  const toggle = () => (player?.kind === "play" ? stop() : start());
  const restart = () => { if (player?.kind === "play") { clearTimeout(later); later = setTimeout(start, 150); } };
  function showPlay() {
    const on = player?.kind === "play";
    play.replaceChildren(icon(on ? "stop" : "play"), el("span", { textContent: t(on ? "loop.stop" : "loop.play") }));
    without.ariaPressed = String(player?.kind === "without");
  }
  showPlay();

  // ---- Files -------------------------------------------------------------------------------
  const dirty = () => edit !== null && step !== savedStep;
  async function mayDrop() {
    return !dirty() || !!await window.ui?.confirm({ title: t("card.discard.title"), text: t("editor.discard"), confirmLabel: t("card.discard.confirm"), danger: true });
  }

  /** bpm: the tempo of the song a track comes from; a bass or a voice alone does not tell it reliably. over: the sample of a catalog it is. */
  async function open(file, { bpm: known = null, over: from = null } = {}) {
    if (!await mayDrop()) return;
    stop();
    const finish = beginOperation("sample_editor", "open");
    const mine = token = {};
    const say = (text, percent) => showJob(t("loop.analysing"), text, percent);
    const run = (steps, text) => runChunked(steps, { onProgress: p => { if (token === mine) say(text, Math.round(p * 100)); } });
    const fail = text => { job.hidden = true; pickZone.hidden = !!edit; result.hidden = !edit; showName(fileName); finish("error"); toast(text, "error"); };
    pickZone.hidden = result.hidden = true;
    job.hidden = false;
    showName(file.name);
    say(t("loop.step.read"));
    let sound;
    try { sound = await decodeFile(file); } catch { sound = undefined; }
    if (token !== mine) { finish("cancelled"); return; }
    if (!sound?.[0]?.length && sound !== null) { fail(t("loop.unreadable", { name: file.name })); return; }
    if (sound === null) { fail(t("loop.tooLong")); return; }
    const next = soundEdit(sound, RATE);
    const tempo = await run(detectBpmSteps(next.mono, RATE, { min: BPM_MIN, max: BPM_MAX, known }), t("loop.step.tempo"));
    if (token !== mine) { finish("cancelled"); return; }
    const key = await run(detectKeySteps(next.mono, RATE), t("loop.step.key"));
    if (token !== mine) { finish("cancelled"); return; }
    finish("success");
    edit = next;
    fileName = file.name;
    over = from;
    trail = [];
    step = savedStep = 0;
    bars = null;
    cands = [];
    period = tempo.bpm ? (60 * RATE) / tempo.bpm : null;
    tempos = [{ period, track: null, speed: null }];
    keyField.hidden = !key;
    keyOut.textContent = key ? keyName(key) : "";
    job.hidden = true;
    result.hidden = false;
    loop.ariaPressed = "false";
    wave.show(edit.channels, [], { fresh: true });
    wave.select(0, 0, { quiet: true });
    if (period) markBeats(tempo.beats.map(at => at * RATE));
    showLoops();
    showBpm();
    looks();
  }
  pick.addEventListener("change", () => {
    const file = pick.files?.[0];
    pick.value = "";
    if (file) void open(file);
  });

  async function saveSound() {
    stop();
    const name = plainName(fileName);
    const parts = [{ id: "all", label: t("editor.save.all", { length: secondsText(edit.length / RATE) }), name: name.slice(0, NAME_MAX), frames: edit.length, channels: edit.channels.length, sound: () => edit.channels }];
    const { stretch } = wave;
    if (stretch && stretch.to - stretch.from < edit.length) {
      const ending = looping() && period ? `_${Math.round(bpm())}` : "";
      const part = {
        id: "pick", label: t("editor.save.pick", { length: secondsText((stretch.to - stretch.from) / RATE) }), name: `${name.slice(0, NAME_MAX - ending.length)}${ending}`,
        frames: stretch.to - stretch.from, channels: edit.channels.length, sound: () => edit.stretch(stretch.from, stretch.to, { loop: looping() }),
      };
      if (looping()) parts.unshift(part); else parts.push(part);
    }
    if (await save({ rate: RATE, parts, bpm: period && bpm(), over })) savedStep = step;
  }

  // ---- Keys --------------------------------------------------------------------------------
  document.addEventListener("keydown", event => {
    if (!shown || result.hidden || result.inert || event.defaultPrevented || document.querySelector("dialog[open], .cee-sf-menu")) return;
    if (event.target.closest?.("input:not([type=checkbox], [type=radio]), textarea, select, [contenteditable]")) return;
    const command = event.metaKey || event.ctrlKey;
    const key = event.key.toLowerCase();
    if (key === " " && event.target.closest?.("button, input, a, summary")) return;
    const act = command
      ? { z: event.shiftKey ? again : back, y: again, c: copyPick, x: () => { copyPick(); cutPick(); }, v: pasteClip, a: () => wave.select(0, edit.length) }[key]
      : { " ": toggle, delete: cutPick, backspace: cutPick, escape: () => wave.select(wave.cursor, wave.cursor) }[key];
    if (!act || event.altKey) return;
    // Text picked on the page is copied as text.
    if (command && key === "c" && String(getSelection())) return;
    event.preventDefault();
    act();
  });

  return {
    open,
    select(on) {
      shown = on;
      if (!on) stop();
    },
  };
}
