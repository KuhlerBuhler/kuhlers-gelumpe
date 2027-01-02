/**
 * The editor of a sound: its waveform, the tools to cut and shape it, its tempo and key. The page Editor and the window of a sample
 * use it. src/sound-edit.mjs does the work on the sound, src/loop-cut.mjs and src/bpm-detect.mjs find the loops.
 */
import { el } from "./fields.mjs";
import { t } from "./i18n.mjs";
import { iconButton, symbolButton } from "./controls.mjs";
import { icon } from "./icons.mjs";
import { openMenu } from "./menu.mjs";
import { closeOutput, openOutput } from "./playback.mjs";
import { toastFor } from "./toast.mjs";
import { keyName } from "./key-name.mjs";
import { secondsText } from "./sound-save.mjs";
import { BPM_MAX, BPM_MIN, NEW_BPM_MAX, pitchChoice } from "./tempo-change.mjs";
import { equalizer } from "./eq-window.mjs";
import { stamp, waveView } from "./wave-view.mjs";
import { detectBpmSteps, runChunked } from "../../src/bpm-detect.mjs";
import { detectKeySteps, transposed } from "../../src/key-detect.mjs";
import { findDownbeat, snapZero } from "../../src/loop-cut.mjs";
import { beatCandidates, snapBeat, soundEdit } from "../../src/sound-edit.mjs";
import { repitch, stretchSteps } from "../../src/time-stretch.mjs";

const toast = toastFor("h:wavs");
const BARS = [1, 2, 4, 8];
/** What fits in one row on a phone. */
const MAX_CANDS = 4;
/** What is heard on each side of a stretch that is left out. */
const AROUND_SECONDS = 2;
const LOUDER = 10 ** (3 / 20);

const clock = seconds => `${Math.floor(seconds / 60)}:${(seconds % 60).toFixed(1).padStart(4, "0")}`;

/** The progress of work on a sound: its name, a bar and the phase it is in. */
export function soundJob(id) {
  const meta = el("span", { className: "ui-job-meta" });
  const bar = el("div", { className: "ui-progress", role: "progressbar" }, [el("span", { className: "ui-progress-bar" })]);
  const title = el("span", { className: "ui-job-name" });
  const node = el("div", { className: "ui-job", id, hidden: true }, [el("div", { className: "ui-job-head" }, title), bar, meta]);
  return { node, show(name, text, percent = null) { title.textContent = name; meta.textContent = text; window.ui?.setProgress(bar, percent, name); } };
}

/**
 * @param {{ id: string, job: ReturnType<typeof soundJob>, active: () => boolean, brief?: boolean, speed?: () => number, onChange?: () => void, actions?: [string, () => void][] }} options
 *   id: what the ids of its controls begin with; active: whether the keys are for it; values: the values of a sample, for its window: the tools then stand
 *   on tabs beside them, and the search for loops is left out;
 *   speed: how much faster than its rate the sound plays; onChange: there is another sound now; actions: more entries for the menu of the tools
 */
export function soundEditor({ id, job, active, values = null, speed = () => 1, onChange = () => {}, actions = [] }) {
  const brief = values !== null;
  let edit = null;
  /** The sound being looked at; a newer one makes the older run end without a result. */
  let token = null;
  let rate = 48000;
  /** The key the sound had when it came, null while none is known. */
  let tone = null;
  /** Samples from beat to beat, null while no tempo is known. */
  let period = null;
  let bars = null;
  let cands = [];
  let clip = null;
  /** What was picked before each step, so undo brings that back too. */
  let trail = [];
  /**
   * The tempo at each step. track: the tempo of the track it was, null while the sound still has it; speed: how much faster than
   * the step before, only where the step is that change; higher: by how many semitones the pitch has gone along so far.
   * @type {{ period: number|null, track: number|null, speed: number|null, along: boolean, higher: number }[]}
   */
  let tempos = [];
  let step = 0;
  let savedStep = 0;
  /** Whether the sample goes round on the Electribe, and where its loop starts, at each step of the sound. */
  let looped = false;
  let loopStarts = [0];
  let savedLoop = null;


  const button = (id, text, onclick, className = "btn") => el("button", { type: "button", className, id, textContent: text, onclick });
  const field = (label, control, props = {}) => el("div", { className: "ui-field" }, [el(props.htmlFor ? "label" : "span", { className: "ui-field-label", textContent: label, ...props }), control]);
  const option = (name, value, text, checked, onchange) => el("label", { className: "ui-segmented-option" }, [el("input", { type: "radio", name, value: String(value), checked, onchange }), el("span", { textContent: text })]);
  const switchOf = (id, text, checked, onchange = () => {}) => {
    const input = el("input", { type: "checkbox", role: "switch", id, checked, onchange });
    return { input, node: el("label", { className: "ui-switch" }, [input, el("span", { className: "ui-switch-track" }), text]) };
  };
  const symbolTool = (id, glyph, key, act) => { const b = symbolButton(id, glyph, t(key)); b.addEventListener("click", act); return b; };
  const small = (id, glyph, key, act) => { const b = iconButton(id, glyph, t(key)); b.addEventListener("click", act); return b; };

  const wave = waveView({ id, rate: () => rate, snap, onSelect: picked, onMark: pos => setLoopPoint(pos) });
  const times = el("output", { className: "cee-edit-times", id: `${id}-times` });

  const play = el("button", { type: "button", className: `btn cee-edit-play${brief ? " icon" : ""}`, id: `${id}-play`, onclick: () => toggle() });
  const loop = small(`${id}-loop`, "repeat", "editor.loop", () => setLoop(loop.ariaPressed !== "true"));
  loop.classList.add("cee-edit-loop");
  const without = symbolTool(`${id}-without`, "headphones", "editor.without", () => (player?.kind === "without" ? stop() : start("without")));
  const closer = small(`${id}-closer`, "zoomIn", "draw.zoomIn", () => { wave.zoom(0.5); looks(); });
  const wider = small(`${id}-wider`, "zoomOut", "editor.zoomOut", () => { wave.zoom(2); looks(); });
  const undo = small(`${id}-undo`, "undo", "sampleset.undo", () => back());
  const redo = small(`${id}-redo`, "redo", "sampleset.redo", () => again());
  const zoom = el("span", { className: "cee-edit-zoom" }, [wider, closer]);
  const transport = el("div", { className: "cee-edit-bar" }, brief ? [play, loop, zoom, undo, redo] : [play, loop, without, times, zoom]);
  const tool = brief ? (id, glyph, key, act) => button(id, t(key), act) : symbolTool;
  const cut = tool(`${id}-cut`, "scissors", "editor.cut", () => { copyPick(); cutPick(); });
  const keep = tool(`${id}-keep`, "crop", "editor.keep", () => keepPick());
  const copy = tool(`${id}-copy`, "copy", "draw.copy", () => copyPick());
  const paste = tool(`${id}-paste`, "clipboard", "draw.paste", () => pasteClip());
  const mute = [t("editor.silence"), () => change((a, b) => edit.silence(a, b))];
  const trim = [t("editor.trim"), () => trimPick()];
  const shaping = [
    [t("editor.louder"), () => change((a, b) => edit.amplify(a, b, LOUDER))],
    [t("editor.quieter"), () => change((a, b) => edit.amplify(a, b, 1 / LOUDER))],
    [t("editor.fadeIn"), () => change((a, b) => edit.fadeIn(a, b))],
    [t("editor.fadeOut"), () => change((a, b) => edit.fadeOut(a, b))],
    [t("editor.loudness"), () => change((a, b) => edit.even(a, b))],
    [t("editor.reverse"), () => change((a, b) => edit.reverse(a, b))],
  ];
  const more = small(`${id}-more`, "more", "editor.more", () => {
    const box = more.getBoundingClientRect();
    openMenu(box.left, box.bottom, [trim, ...(wave.stretch ? [mute] : []), ...shaping, [t("loop.normalize"), () => change((a, b) => edit.normalize(a, b))], ...actions], more);
  });
  more.setAttribute("aria-haspopup", "menu");
  const eq = tool(`${id}-eq`, "sliders", "editor.eq", () => void equalize());
  const tools = brief ? null : el("div", { className: "cee-edit-bar", id: `${id}-tools` }, [undo, redo, cut, keep, copy, paste, eq, more]);
  const silence = button(`${id}-silence`, ...mute);

  const bpmInput = el("input", { className: "input", type: "number", id: `${id}-bpm`, min: String(BPM_MIN), max: String(BPM_MAX), step: "0.1", onchange: () => setBpm(Number(bpmInput.value)) });
  const newBpmInput = el("input", { className: "input", type: "number", id: `${id}-new-bpm`, min: String(BPM_MIN), max: String(NEW_BPM_MAX), step: "0.1", onchange: () => void setNewBpm(Number(newBpmInput.value)) });
  const pitch = pitchChoice(`${id}-pitch`, () => { if (tempos[step].speed !== null) void setNewBpm(bpm(), true); });
  const pitchField = field(t("tempo.pitch"), pitch.node);
  const newField = field(t("loop.newBpm"), newBpmInput, { htmlFor: newBpmInput.id });
  const keyOut = el("output", { className: "cee-loop-key", id: `${id}-key` });
  const keyField = field(t("loop.key"), keyOut);
  const barsSwitch = el("div", { className: "ui-segmented", role: "radiogroup", id: `${id}-bars`, ariaLabel: t("loop.bars") }, BARS.map(n => option(`${id}-bars`, n, String(n), false, () => findLoops(n))));
  const barsField = field(t("loop.bars"), barsSwitch);
  const candBox = el("div", { className: "ui-segmented", role: "radiogroup", id: `${id}-cands`, ariaLabel: t("loop.cands") });
  const candField = field(t("loop.cands"), candBox);
  const beatSnap = brief ? null : switchOf(`${id}-snap`, t("editor.snap"), true);
  const snapButton = brief ? small(`${id}-snap`, "magnet", "editor.snap", () => { snapButton.ariaPressed = String(snapButton.ariaPressed !== "true"); }) : null;
  if (brief) snapButton.ariaPressed = "true";
  const snapping = () => (brief ? snapButton.ariaPressed === "true" : beatSnap.input.checked);
  const loopSwitch = switchOf(`${id}-loop-point`, t("editor.loopPoint"), false, () => { looped = loopSwitch.input.checked; showLoopPoint(); if (looped) setLoop(true); onChange(); });
  const metro = switchOf(`${id}-metro`, t("loop.metronome"), false);
  const beatRow = el("div", { className: "cee-loop-row" }, brief ? [] : [beatSnap.node, metro.node]);
  const shifts = [-10, -1, 1, 10].map(ms => button(`${id}-shift-${ms}`, `${ms > 0 ? "+" : ""}${ms} ms`, () => shift((ms * rate) / 1000), "btn sm"));
  const shiftRow = field(t("loop.shift"), el("div", { className: "toolbar", id: `${id}-shifts` }, shifts));
  const tempoFields = [field(t(brief ? "loop.itsBpm" : "loop.bpm"), bpmInput, { htmlFor: bpmInput.id }), newField, pitchField, keyField];
  const board = el("div", { className: "cee-edit-board" }, [wave.node, transport, tools]);
  const named = list => el("div", { className: "cee-edit-tools" }, list.map(entry => (Array.isArray(entry) ? button("", ...entry) : entry)));
  const pages = brief ? [
    ["cut", "editor.tab.cut", [times, named([cut, keep, copy, paste, silence, trim]), loopSwitch.node]],
    ["tempo", "editor.tab.tempo", [el("div", { className: "cee-loop-row" }, tempoFields)]],
    ["sound", "editor.tab.sound", [named([...shaping, eq])]],
    ["values", "editor.tab.values", [values]],
  ].map(([name, label, children]) => {
    const panel = el("div", { className: "ui-tabpanel", role: "tabpanel", id: `${id}-page-${name}`, tabIndex: 0 }, children);
    const tab = el("button", { type: "button", className: "ui-tab", role: "tab", id: `${id}-tab-${name}`, textContent: t(label) });
    tab.dataset.tab = name;
    tab.setAttribute("aria-controls", panel.id);
    panel.setAttribute("aria-labelledby", tab.id);
    return { name, panel, tab };
  }) : [];
  const node = el("div", { className: "cee-sec", id: `${id}-result` }, brief ? [
    board,
    el("div", { className: "ui-tabs cee-edit-tabs", role: "tablist", ariaLabel: t("editor.more") }, pages.map(page => page.tab)),
    el("div", { className: "cee-edit-pages" }, pages.map(page => page.panel)),
  ] : [board, el("div", { className: "cee-sec", id: `${id}-beat` }, [
    el("h2", { className: "ui-section-title", textContent: t("nav.bpm") }),
    el("div", { className: "cee-loop-row" }, [...tempoFields, barsField, candField, shiftRow]),
    beatRow,
  ])]);
  const tabs = brief ? window.ui.tabs(node.querySelector(".cee-edit-tabs"), { hash: false, onChange: open => { for (const { name, panel } of pages) panel.hidden = name !== open; } }) : null;
  /** What cannot be used while work on the sound goes on; the values of a sample stay free. */
  const parts = brief ? [board, ...pages.slice(0, -1).map(page => page.panel)] : [node];
  const lock = on => { for (const part of parts) part.inert = on; };

  // ---- What is picked ----------------------------------------------------------------------
  const bpm = () => (60 * rate) / period;
  const looping = () => loop.ariaPressed === "true";
  /** The picked stretch, or the whole sound. */
  const reach = () => wave.stretch ?? { from: 0, to: edit.length };

  /** A place set by hand goes to a beat close by, else to where the signal crosses zero. */
  function snap(pos, near) {
    if (!edit) return pos;
    if (snapping() && edit.beats.length) {
      const bar = snapBeat(edit.beats, pos, near, { bars: true });
      const at = bar === pos ? snapBeat(edit.beats, pos, near) : bar;
      if (at !== pos) return at;
    }
    return snapZero(edit.mono, pos, rate);
  }

  function picked() {
    looks();
    if (player?.kind === "without") { if (!wave.stretch) stop(); } else restart();
  }

  /** Shows what can be done now. */
  function looks() {
    const { stretch } = wave;
    times.textContent = stretch
      ? t("editor.times", { from: stamp(stretch.from / rate), to: stamp(stretch.to / rate), length: secondsText((stretch.to - stretch.from) / rate) })
      : `${stamp(wave.cursor / rate)} / ${stamp(edit.length / rate)}`;
    const all = !stretch || stretch.to - stretch.from >= edit.length;
    // On the tabs the tools keep their places, on the page only those that do something show.
    const off = brief ? "disabled" : "hidden";
    cut[off] = keep[off] = without.hidden = all;
    copy[off] = silence.disabled = shiftRow.hidden = !stretch;
    paste[off] = !clip;
    undo.disabled = !edit.canUndo;
    redo.disabled = !edit.canRedo;
    wider.disabled = !wave.zoomed;
    showSnap();
  }

  const loopPoint = () => (looped ? loopStarts[step] : null);
  /** The loop keeps at least a millisecond, and with it its start stays before the end. */
  const loopable = pos => Math.max(0, Math.min(Math.round(pos), edit.length - Math.ceil(rate / 1000)));
  const showLoopPoint = () => { wave.mark = loopPoint(); };
  function setLoopPoint(pos) {
    loopStarts[step] = loopable(pos);
    showLoopPoint();
    restart();
    onChange();
  }

  function setLoop(on) {
    loop.ariaPressed = String(on);
    restart();
  }

  // ---- Changing the sound ------------------------------------------------------------------
  /** Shows the sound as it is after a step. */
  function refresh() {
    wave.show(edit.channels, edit.beats);
    showLoopPoint();
    bars = null;
    cands = [];
    showLoops();
    looks();
  }

  /** Runs a step on the picked stretch or on everything; `work` may give the stretch to pick afterwards. before: what undo picks;
   * moved: where the loop start goes. */
  function change(work, { moved = at => at, tempo = { ...tempos[step], speed: null }, before = { stretch: wave.stretch, cursor: wave.cursor } } = {}) {
    if (!edit) return;
    const was = edit.length;
    const could = edit.canRedo;
    const { from, to } = reach();
    stop();
    const mark = edit.channels;
    const next = work(from, to);
    if (edit.channels === mark && edit.length === was && edit.canRedo === could) return;
    trail = [...trail.slice(0, step), before];
    loopStarts = [...loopStarts.slice(0, step + 1), loopable(moved(loopStarts[step], from, to))];
    step++;
    tempos = [...tempos.slice(0, step), tempo];
    recall();
    if (savedStep >= step) savedStep = -1;
    refresh();
    if (next) wave.select(next.from, next.to);
    onChange();
  }
  const cutPick = () => { if (wave.stretch) change((from, to) => { edit.cutOut(from, to); return { from: Math.min(from, edit.length), to: Math.min(from, edit.length) }; }, { moved: (at, from, to) => (at < from ? at : Math.max(from, at - (to - from))) }); };
  const keepPick = () => { if (wave.stretch) change((from, to) => { edit.keep(from, to, { loop: looping() }); return looping() ? { from: 0, to: edit.length } : { from: 0, to: 0 }; }, { moved: (at, from, to) => (at < to ? at - from : 0) }); };
  function copyPick() {
    if (!wave.stretch) return;
    clip = edit.copy(wave.stretch.from, wave.stretch.to);
    looks();
  }
  const pasteClip = () => { if (clip) change(() => { const at = wave.cursor; edit.paste(clip, at); return { from: at, to: at + clip.length }; }, { moved: at => (at < wave.cursor ? at : at + clip.length) }); };
  /** Takes the silence off both ends of the sound. */
  function trimPick() {
    const { from, to } = edit.heard();
    if (from === 0 && to === edit.length) { toast(t("editor.trim.none"), "info"); return; }
    change(() => { edit.keep(from, to); return { from: 0, to: 0 }; }, { moved: at => (at < to ? at - from : 0) });
  }
  async function equalize() {
    stop();
    const { from, to } = reach();
    const shaped = await equalizer({ channels: edit.channels.map(data => data.subarray(from, to)), rate: Math.round(rate * speed()) });
    if (shaped) change(() => { edit.replace(from, to, shaped); return wave.stretch ?? undefined; });
  }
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
    onChange();
  }
  function again() {
    if (!edit?.canRedo) return;
    stop();
    edit.redo();
    step++;
    recall();
    refresh();
    wave.select(Math.min(wave.cursor, edit.length), Math.min(wave.cursor, edit.length));
    onChange();
  }

  // ---- Tempo and loops ---------------------------------------------------------------------
  const same = (a, b) => a.toFixed(1) === b.toFixed(1);
  /** The tempo of the track the sound comes from. */
  const trackBpm = () => tempos[step].track ?? bpm();
  function setBpm(value) {
    if (value >= BPM_MIN && value <= BPM_MAX) {
      const first = edit.beats[0]?.at ?? 0;
      const { track } = tempos[step];
      period = (60 * rate) / (track === null ? value : (value * bpm()) / track);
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
  async function setNewBpm(value, again = false) {
    if (!period || !(value >= BPM_MIN && value <= NEW_BPM_MAX) || (!again && same(value, bpm()))) { showBpm(); return; }
    const along = pitch.along();
    stop();
    const mine = token;
    const { speed } = tempos[step];
    const from = bpm() / (speed ?? 1);
    const back = speed !== null && same(value, from);
    let source = edit.channels;
    if (speed !== null) { edit.undo(); source = edit.channels; edit.redo(); }
    let sound = null;
    if (!back) {
      const typing = node.contains(document.activeElement) ? document.activeElement : null;
      const name = t("editor.tempo.working");
      const slow = setTimeout(() => { job.node.hidden = false; }, 300);
      lock(true);
      job.show(name, "", 0);
      sound = along ? repitch(source, from / value) : await runChunked(stretchSteps(source, rate, from / value), { onProgress: p => { if (token === mine) job.show(name, "", Math.round(p * 100)); } });
      clearTimeout(slow);
      lock(false);
      // Another sound is being opened, the bar is its own now.
      if (token !== mine) return;
      job.node.hidden = true;
      typing?.focus();
    }
    const ratio = bpm() / value;
    const track = trackBpm();
    const loopStart = loopStarts[step] * ratio;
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
    if (back) { loopStarts[step] = loopable(loopStart); refresh(); }
    else change(() => edit.retime(sound, from / value), { before, moved: () => loopStart, tempo: { period: (60 * rate) / value, track, speed: value / from, along, higher: tempos[step].higher + (along ? 12 * Math.log2(value / from) : 0) } });
    ({ bars, cands } = loops);
    showLoops(loops.at);
    wave.select(Math.min(pickedNow.from, edit.length), Math.min(pickedNow.to, edit.length));
  }
  function markBeats(places) {
    const down = findDownbeat(edit.mono, rate, places.map(at => at / rate));
    edit.beats = places.map((at, i) => ({ at: Math.round(at), bar: (i - down) % 4 === 0 }));
    wave.beats = edit.beats;
    showSnap();
  }
  function showSnap() { if (snapButton) snapButton.disabled = !edit.beats.length; }
  /** The tempo as it is at this step. */
  function recall() {
    ({ period } = tempos[step]);
    showBpm();
  }
  function showBpm() {
    bpmInput.value = period ? trackBpm().toFixed(1) : "";
    newBpmInput.value = period ? bpm().toFixed(1) : "";
    newField.hidden = pitchField.hidden = !period;
    const { speed: faster, along, higher } = tempos[step];
    if (faster !== null) pitch.choose(along);
    // Between two notes the sound has no key that could be named.
    const named = tone && Math.abs(higher - Math.round(higher)) < 0.25;
    keyField.hidden = !named;
    if (named) keyOut.textContent = keyName(transposed(tone, Math.round(higher)));
  }

  function findLoops(count) {
    bars = count;
    cands = beatCandidates(edit.mono, rate, edit.beats, period, bars).slice(0, MAX_CANDS);
    showLoops();
    if (!cands.length) { toast(t("editor.noLoop"), "info"); return; }
    loop.ariaPressed = "true";
    pickLoop(0);
  }
  function pickLoop(i) {
    wave.select(snapZero(edit.mono, cands[i].start, rate), snapZero(edit.mono, cands[i].end, rate));
    wave.reveal();
  }
  function showLoops(at = 0) {
    const beats = edit.beats.length;
    for (const input of barsSwitch.querySelectorAll("input")) { input.checked = Number(input.value) === bars; input.disabled = Number(input.value) * 4 >= beats; }
    barsField.hidden = beats <= BARS[0] * 4;
    beatRow.hidden = !beats;
    candField.hidden = cands.length < 2;
    candBox.replaceChildren(...cands.map((c, i) => option(`${id}-cand`, i, clock(c.start / rate), i === at, () => pickLoop(i))));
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
    const buffer = audio.createBuffer(sound.length, sound[0].length, rate);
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
    const { from, to } = stretch ?? { from: cycle || wave.cursor >= edit.length - rate / 1000 ? 0 : wave.cursor, to: edit.length };
    // With a loop start the sound runs to its end once and goes on from there, as on the Electribe.
    const again = cycle && !stretch ? loopPoint() : null;
    const source = audio.createBufferSource();
    let offset = 0;
    let seconds = (to - from) / rate;
    /** Where in the sound the playback is after so many samples. */
    let place = at => from + at;
    let beats = edit.beats.filter(b => b.at >= from && b.at < to).map(b => ({ time: (b.at - from) / rate, bar: b.bar }));
    if (kind === "without") {
      const sound = edit.gap(from, to, (AROUND_SECONDS * rate));
      const lead = Math.min((AROUND_SECONDS * rate), from);
      source.buffer = bufferOf(sound);
      seconds = sound[0].length / rate;
      place = at => (at < lead ? from - lead + at : to + at - lead);
      beats = [];
    } else if (cycle && again === null) {
      source.buffer = bufferOf(edit.stretch(from, to, { loop: true }));
      source.loop = true;
    } else {
      if (whole?.of !== edit.channels) whole = { of: edit.channels, buffer: bufferOf(edit.channels) };
      source.buffer = whole.buffer;
      offset = from / rate;
      if (cycle) {
        source.loop = true;
        source.loopStart = again / rate;
        source.loopEnd = edit.length / rate;
        place = at => (from + at < edit.length ? from + at : again + ((from + at - again) % (edit.length - again)));
      }
    }
    const fast = speed();
    source.playbackRate.value = fast;
    source.connect(audio.destination);
    const begun = audio.currentTime + 0.05;
    if (cycle) source.start(begun, offset); else source.start(begun, offset, seconds);
    seconds /= fast;
    let next = 0;
    const timer = setInterval(() => {
      for (; beats.length && (cycle || next < beats.length); next++) {
        const { time, bar } = beats[next % beats.length];
        const at = begun + Math.floor(next / beats.length) * seconds + time / fast;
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
      wave.play(place((again !== null ? passed : cycle ? passed % seconds : Math.min(passed, seconds)) * fast * rate));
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
    const text = t(on ? "loop.stop" : "loop.play");
    if (brief) play.ariaLabel = play.title = text;
    play.replaceChildren(icon(on ? "stop" : "play"), ...(brief ? [] : [el("span", { textContent: text })]));
    without.ariaPressed = String(player?.kind === "without");
  }
  showPlay();

  // ---- Keys --------------------------------------------------------------------------------
  const own = new AbortController();
  document.addEventListener("keydown", event => {
    if (!edit || !node.offsetParent || parts[0].inert || event.defaultPrevented || document.querySelector(".cee-sf-menu") || !active()) return;
    if (event.target.closest?.("input:not([type=checkbox], [type=radio]), textarea, select, [contenteditable]")) return;
    const command = event.metaKey || event.ctrlKey;
    const key = event.key.toLowerCase();
    if (key === " " && event.target.closest?.("button, input, a, summary")) return;
    const act = command
      ? { z: event.shiftKey ? again : back, y: again, c: copyPick, x: () => { copyPick(); cutPick(); }, v: pasteClip, a: () => wave.select(0, edit.length) }[key]
      : { " ": toggle, delete: cutPick, backspace: cutPick, escape: wave.stretch && (() => wave.select(wave.cursor, wave.cursor)) }[key];
    if (!act || event.altKey) return;
    // Text picked on the page is copied as text.
    if (command && key === "c" && String(getSelection())) return;
    event.preventDefault();
    act();
  }, { signal: own.signal });

  return {
    node,
    /** The switch for cuts on the beat, for the head of the window. */
    snapButton,
    /** The sound as it is now and its rate. */
    get channels() { return edit.channels; },
    get rate() { return rate; },
    get bpm() { return period && bpm(); },
    /** The picked stretch where it is not the whole sound, else null, and the same as it sounds on its own. */
    get picked() { const { stretch } = wave; return stretch && stretch.to - stretch.from < edit.length ? stretch : null; },
    pickedSound: () => edit.stretch(wave.stretch.from, wave.stretch.to, { loop: looping() }),
    looping,
    /** Whether the sound is another one; `dirty` also when only its loop start is. */
    get changed() { return edit !== null && step !== savedStep; },
    get dirty() { return edit !== null && (step !== savedStep || loopPoint() !== savedLoop); },
    saved() { savedStep = step; savedLoop = loopPoint(); },
    /** Where the loop starts, null for a one-shot. */
    get loopPoint() { return loopPoint(); },
    play() { if (!player) start(); },
    /** Opens a tab: cut, tempo, sound or values. */
    show: name => tabs.select(name),
    stop,
    /** Gives up what is being worked on, since another sound comes. */
    halt() { token = null; lock(false); stop(); if (edit) wave.show(edit.channels, edit.beats); },
    /** Ends it for good: the window it was in has closed. */
    end() { token = null; stop(); own.abort(); },

    /**
     * Takes a sound and finds its tempo and key. bpm: the tempo of the song it comes from; a bass or a voice alone does not tell it
     * reliably. loop: where its loop starts, null for a one-shot. say: told what is being looked for and how far it is. False when another sound came in the meantime.
     */
    async load(sound, { rate: its, bpm: known = null, loop: loopsAt = null, say = () => {} }) {
      const mine = token = {};
      const next = soundEdit(sound, its);
      lock(true);
      wave.show(sound, [], { fresh: true });
      const run = (steps, text) => runChunked(steps, { onProgress: p => { if (token === mine) say(text, Math.round(p * 100)); } });
      const tempo = await run(detectBpmSteps(next.mono, its, { min: BPM_MIN, max: BPM_MAX, known }), t("loop.step.tempo"));
      if (token !== mine) return false;
      const key = await run(detectKeySteps(next.mono, its), t("loop.step.key"));
      if (token !== mine) return false;
      stop();
      lock(false);
      edit = next;
      rate = its;
      tone = key;
      trail = [];
      step = savedStep = 0;
      looped = loopSwitch.input.checked = loopsAt !== null;
      loopStarts = [loopable(loopsAt ?? 0)];
      savedLoop = loopPoint();
      bars = null;
      cands = [];
      period = tempo.bpm ? (60 * rate) / tempo.bpm : null;
      tempos = [{ period, track: null, speed: null, along: false, higher: 0 }];
      loop.ariaPressed = "false";
      wave.show(edit.channels, [], { fresh: true });
      wave.select(0, 0, { quiet: true });
      showLoopPoint();
      if (period) markBeats(tempo.beats.map(at => at * rate));
      showLoops();
      showBpm();
      looks();
      return true;
    },
  };
}
