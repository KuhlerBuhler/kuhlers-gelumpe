/**
 * The page BPM & Loops: a track goes in, its tempo and key are shown, and a loop of whole bars that starts on the first
 * beat comes out, for the Samples page or as a WAV (src/loop-cut.mjs does the work).
 */
import { el } from "./fields.mjs";
import { t } from "./i18n.mjs";
import { iconButton } from "./controls.mjs";
import { toastFor } from "./toast.mjs";
import { saveFile } from "./save-file.mjs";
import { dropzoneClear } from "./dropzone-clear.mjs";
import { detectBpmSteps, runChunked } from "../../src/bpm-detect.mjs";
import { detectKeySteps } from "../../src/key-detect.mjs";
import { findDownbeat, loopCandidates, snapZero, renderLoop, toWav16 } from "../../src/loop-cut.mjs";
import { NAME_MAX } from "../../src/sample-file.mjs";
import { stretch } from "../../src/time-stretch.mjs";

const toast = toastFor("h:wavs");
const RATE = 48000;
const MAX_SECONDS = 600;
const BPM_MIN = 60;
const BPM_MAX = 200;
/** The loop may get as fast as the Electribe plays. */
const NEW_BPM_MAX = 300;
const BARS = [1, 2, 4, 8];
/** What fits in one row on a phone. */
const MAX_CANDS = 4;
const MS = RATE / 1000;

/** "a-Moll" in German, "A minor" in English: the table says how the note of a minor key is written. */
const keyName = ({ key, mode }) => t(mode === "minor" ? "key.minor" : "key.major", { note: mode === "minor" && t("key.noteCase") === "lower" ? key.toLowerCase() : key });

const clock = seconds => `${Math.floor(seconds / 60)}:${(seconds % 60).toFixed(1).padStart(4, "0")}`;

/** The file as 48 kHz mono samples, null when it is too long: the browser decodes it, an offline context resamples and mixes the channels down. */
async function decode(file) {
  const bytes = await file.arrayBuffer();
  const Offline = globalThis.OfflineAudioContext ?? globalThis.webkitOfflineAudioContext;
  const decoded = await new Offline(1, 1, RATE).decodeAudioData(bytes);
  if (decoded.duration > MAX_SECONDS) return null;
  const ctx = new Offline(1, Math.max(1, Math.ceil(decoded.duration * RATE)), RATE);
  const source = ctx.createBufferSource();
  source.buffer = decoded;
  source.connect(ctx.destination);
  source.start();
  return (await ctx.startRendering()).getChannelData(0);
}

/**
 * @param {HTMLElement} root
 * @param {{ toSamples: (file: { wav: Uint8Array, name: string }) => void }} options toSamples: hands the loop to the Samples page and opens it
 * @returns {{ stop: () => void, open: (file: File) => Promise<void> }} stop: ends the playback, for when the page is left; open: takes a track of another page
 */
export function loopPage(root, { toSamples }) {
  let mono = null;
  let fileName = "";
  /** The file that is being looked at; a newer one makes the older run end without a result. */
  let token = null;
  let grid = { phase: 0, period: 0.5, beats: [] };
  let bars = 4;
  let downbeat = 0;
  let cands = [];
  let base = null;
  let offset = 0;
  let newBpm = null;                 // the tempo the loop gets, null as the track has it
  let made = null;                   // the loop at the new tempo and what it was made from
  let view = null;
  let peaks = null;
  let audio = null;
  let play = null;

  const pick = el("input", { type: "file", className: "ui-dropzone-input", id: "cee-loop-file", accept: "audio/*" });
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
  const job = el("div", { className: "ui-job", id: "cee-loop-job", hidden: true }, [
    el("div", { className: "ui-job-head" }, el("span", { className: "ui-job-name", textContent: t("loop.analysing") })), jobBar, jobMeta,
  ]);

  const button = (id, text, onclick, className = "btn") => el("button", { type: "button", className, id, textContent: text, onclick });
  const field = (label, control, props = {}) => el("div", { className: "ui-field" }, [el(props.htmlFor ? "label" : "span", { className: "ui-field-label", textContent: label, ...props }), control]);
  const option = (name, value, text, checked, onchange) => el("label", { className: "ui-segmented-option" }, [el("input", { type: "radio", name, value: String(value), checked, onchange }), el("span", { textContent: text })]);
  const switchOf = (id, text, onchange = () => {}) => {
    const input = el("input", { type: "checkbox", role: "switch", id, checked: true, onchange });
    return { input, node: el("label", { className: "ui-switch" }, [input, el("span", { className: "ui-switch-track" }), text]) };
  };

  const title = el("h1", { className: "cee-home-title cee-loop-name", id: "cee-loop-name" });
  const other = iconButton("cee-loop-other", "swap", t("backup.other"));
  other.addEventListener("click", () => pick.click());
  const showName = name => { title.textContent = name || t("nav.bpm"); other.hidden = !name; };
  showName("");
  const bpmInput = el("input", { className: "input", type: "number", id: "cee-loop-bpm", min: String(BPM_MIN), max: String(BPM_MAX), step: "0.1", onchange: () => setBpm(Number(bpmInput.value)) });
  const newBpmInput = el("input", { className: "input", type: "number", id: "cee-loop-new-bpm", min: String(BPM_MIN), max: String(NEW_BPM_MAX), step: "0.1", onchange: () => setNewBpm(Number(newBpmInput.value)) });
  const halve = button("cee-loop-halve", "/2", () => setBpm(bpm() / 2));
  const double = button("cee-loop-double", "x2", () => setBpm(bpm() * 2));
  const keyOut = el("output", { className: "cee-loop-key", id: "cee-loop-key" });
  const keyField = field(t("loop.key"), keyOut);
  const barsSwitch = el("div", { className: "ui-segmented", role: "radiogroup", id: "cee-loop-bars", ariaLabel: t("loop.bars") }, BARS.map(n => option("cee-loop-bars", n, String(n), n === bars, () => { bars = n; candidates(); })));
  const candBox = el("div", { className: "ui-segmented", role: "radiogroup", id: "cee-loop-cands", ariaLabel: t("loop.cands") });
  const canvas = el("canvas", { className: "cee-loop-wave", id: "cee-loop-wave", tabIndex: 0, role: "slider", ariaLabel: t("loop.wave") });
  const playBtn = button("cee-loop-play", t("loop.play"), () => (play ? stop() : start()));
  const metro = switchOf("cee-loop-metro", t("loop.metronome"));
  const norm = switchOf("cee-loop-norm", t("loop.normalize"), () => restart());
  const shiftOut = el("output", { className: "muted", id: "cee-loop-shift" });
  const shifts = [-10, -1, 1, 10].map(ms => button(`cee-loop-shift-${ms}`, `${ms > 0 ? "+" : ""}${ms} ms`, () => shift(ms * MS), "btn sm"));
  const loop = el("div", { className: "cee-sec", id: "cee-loop-cut" }, [
    el("div", { className: "cee-loop-row" }, [field(t("loop.newBpm"), newBpmInput, { htmlFor: "cee-loop-new-bpm" }), field(t("loop.bars"), barsSwitch), field(t("loop.cands"), candBox)]),
    canvas,
    el("div", { className: "toolbar" }, [playBtn, metro.node]),
    el("details", { className: "ui-details", id: "cee-loop-fine" }, [
      el("summary", { textContent: t("loop.fine") }),
      el("div", { className: "ui-details-body cee-sec" }, [field(t("loop.shift"), el("div", { className: "cee-loop-shifts" }, [el("div", { className: "toolbar" }, shifts), shiftOut])), norm.node]),
    ]),
    el("div", { className: "actions" }, [
      button("cee-loop-to-samples", t("loop.toSamples"), () => { const file = cutFile(); stop(); toSamples(file); }, "btn cee-primary"),
      button("cee-loop-save", t("loop.save"), () => { const { wav, name } = cutFile(); saveFile(wav, `${name}.wav`, { type: "audio/wav", analytics: { feature: "samples" } }); }),
    ]),
  ]);
  const result = el("div", { className: "cee-sec", id: "cee-loop-result", hidden: true }, [
    el("div", { className: "cee-loop-row" }, [field(t("loop.bpm"), el("div", { className: "toolbar" }, [bpmInput, halve, double]), { htmlFor: "cee-loop-bpm" }), keyField]),
    loop,
  ]);
  const intro = el("p", { textContent: t("loop.intro") });
  root.replaceChildren(el("div", { className: "cee-sec" }, [el("div", { className: "cee-loop-head" }, [title, other]), intro, pickZone, job, result]));

  const bpm = () => 60 / grid.period;
  /** The loop as it is now: the picked stretch moved by the offset. */
  const where = () => ({ start: base.start + offset, end: base.end + offset });

  function candidates({ regrid = false } = {}) {
    if (regrid) {
      const beats = [];
      for (let time = grid.phase; time < mono.length / RATE; time += grid.period) beats.push(time);
      grid.beats = beats;
      downbeat = findDownbeat(mono, RATE, beats);
    }
    const fits = n => downbeat + n * 4 < grid.beats.length;
    if (!fits(bars)) bars = BARS.findLast(fits) ?? BARS[0];
    for (const input of barsSwitch.querySelectorAll("input")) { input.disabled = !fits(Number(input.value)); input.checked = Number(input.value) === bars; }
    cands = loopCandidates(mono, RATE, grid.beats, downbeat, bars).slice(0, MAX_CANDS);
    candBox.replaceChildren(...cands.map((c, i) => option("cee-loop-cand", i, clock(c.start / RATE), i === 0, () => choose(i))));
    loop.hidden = !cands.length;
    if (!cands.length) { stop(); base = null; return; }
    choose(0);
  }

  function choose(i) {
    offset = 0;
    base = { start: snapZero(mono, cands[i].start, RATE), end: snapZero(mono, cands[i].end, RATE) };
    changed();
  }

  function changed() {
    const ms = offset / MS;
    shiftOut.textContent = t("loop.offset", { ms: ms.toFixed(1) });
    canvas.ariaValueMin = String(Math.round(-base.start / MS));
    canvas.ariaValueMax = String(Math.round((mono.length - base.end) / MS));
    canvas.ariaValueNow = String(Math.round(ms));
    canvas.ariaValueText = shiftOut.textContent;
    if (drag) draw(); else layout();
    restart();
  }

  function setBpm(value) {
    if (value >= BPM_MIN && value <= BPM_MAX) {
      grid = { phase: grid.phase, period: 60 / value };
      candidates({ regrid: true });
    }
    showBpm();
  }

  function showBpm() {
    const known = grid.beats.length > 0;
    bpmInput.value = known ? bpm().toFixed(1) : "";
    halve.disabled = !known || bpm() / 2 < BPM_MIN;
    double.disabled = !known || bpm() * 2 > BPM_MAX;
    newBpmInput.value = known ? tempo().toFixed(1) : "";
  }

  /** The tempo the loop plays and is saved in. */
  const tempo = () => newBpm ?? bpm();

  function setNewBpm(value) {
    if (value >= BPM_MIN && value <= NEW_BPM_MAX) {
      newBpm = value.toFixed(1) === bpm().toFixed(1) ? null : value;
      restart();
    }
    showBpm();
  }

  function shift(samples) {
    offset = Math.max(-base.start, Math.min(mono.length - base.end, offset + Math.round(samples)));
    changed();
  }

  /** Fits the picture to the loop with a beat on both sides; out of sight the canvas has no size, the observer comes back to it. */
  function layout() {
    if (!base || !canvas.clientWidth) return;
    const dpr = globalThis.devicePixelRatio || 1;
    const beat = Math.round(grid.period * RATE);
    const span = where();
    const from = Math.max(0, span.start - beat);
    const to = Math.min(mono.length, span.end + beat);
    const width = canvas.width = Math.round(canvas.clientWidth * dpr);
    const height = canvas.height = Math.round(canvas.clientHeight * dpr);
    const per = (to - from) / width;
    peaks = new Float32Array(width * 2);
    for (let x = 0; x < width; x++) {
      const a = Math.floor(from + x * per);
      const b = Math.max(a + 1, Math.floor(from + (x + 1) * per));
      const step = Math.max(1, Math.floor((b - a) / 64));
      for (let i = a; i < b && i < mono.length; i += step) {
        peaks[2 * x] = Math.min(peaks[2 * x], mono[i]);
        peaks[2 * x + 1] = Math.max(peaks[2 * x + 1], mono[i]);
      }
    }
    view = { from, to, per, width, height, dpr };
    draw();
  }

  function draw(playPos = null) {
    if (!view || !base) return;
    const ctx = canvas.getContext("2d");
    const style = getComputedStyle(canvas);
    const fill = (token, ...rect) => { ctx.fillStyle = style.getPropertyValue(token).trim(); ctx.fillRect(...rect); };
    const { from, to, per, width, height, dpr } = view;
    const span = where();
    const x0 = (span.start - from) / per;
    const x1 = (span.end - from) / per;
    ctx.clearRect(0, 0, width, height);
    fill("--color-surface-item-muted", x0, 0, x1 - x0, height);
    const beat = grid.period * RATE;
    const phase = grid.phase * RATE;
    for (let k = Math.ceil((from - phase) / beat); phase + k * beat <= to; k++) {
      fill((k - downbeat) % 4 === 0 ? "--color-text-muted" : "--color-border-strong", Math.round((phase + k * beat - from) / per), 0, dpr, height);
    }
    ctx.fillStyle = style.getPropertyValue("--color-accent-primary").trim();
    const mid = height / 2;
    for (let x = 0; x < width; x++) ctx.fillRect(x, mid - peaks[2 * x + 1] * mid, 1, Math.max(1, (peaks[2 * x + 1] - peaks[2 * x]) * mid));
    fill("--color-text-primary", Math.round(x0), 0, 2 * dpr, height);
    fill("--color-text-primary", Math.round(x1) - 2 * dpr, 0, 2 * dpr, height);
    if (playPos != null) fill("--color-text-primary", Math.round(x0 + (x1 - x0) * playPos), 0, 2 * dpr, height);
  }
  new ResizeObserver(layout).observe(canvas);

  let drag = null;
  canvas.addEventListener("pointerdown", e => {
    canvas.setPointerCapture(e.pointerId);
    drag = { x: e.clientX, offset };
  });
  canvas.addEventListener("pointermove", e => {
    if (!drag) return;
    offset = drag.offset;
    shift((e.clientX - drag.x) * view.dpr * view.per);
  });
  const release = () => { if (drag) { drag = null; layout(); } };
  canvas.addEventListener("pointerup", release);
  canvas.addEventListener("pointercancel", release);
  canvas.addEventListener("keydown", e => {
    const way = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (!way) return;
    e.preventDefault();
    shift(way * (e.shiftKey ? 10 : 1) * MS);
  });

  /** The loop's samples, cut at zero crossings again, so a loop that was moved by hand does not click either. */
  function cut() {
    const { start: from, end: to } = where();
    const loop = () => renderLoop(mono, RATE, snapZero(mono, from, RATE), snapZero(mono, to, RATE), { normalize: norm.input.checked });
    if (newBpm === null) return loop();
    const of = [from, to, bpm(), newBpm, norm.input.checked].join();
    if (made?.of !== of || made.mono !== mono) made = { of, mono, samples: stretch([loop()], RATE, bpm() / newBpm)[0] };
    return made.samples;
  }

  function cutFile() {
    const suffix = `_${Math.round(tempo())}`;
    return { wav: toWav16(cut(), RATE), name: `${fileName.replace(/\.[^.]*$/, "").slice(0, NAME_MAX - suffix.length)}${suffix}` };
  }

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

  function start() {
    stop();
    audio ??= new (globalThis.AudioContext ?? globalThis.webkitAudioContext)();
    audio.resume();
    const samples = cut();
    const buffer = audio.createBuffer(1, samples.length, RATE);
    buffer.copyToChannel(samples, 0);
    const source = audio.createBufferSource();
    source.buffer = buffer;
    source.loop = true;
    source.connect(audio.destination);
    const t0 = audio.currentTime + 0.05;
    source.start(t0);
    const length = samples.length / RATE;
    const beats = bars * 4;
    let next = 0;
    const timer = setInterval(() => {
      for (let time; (time = t0 + (next * length) / beats) <= audio.currentTime + 0.12; next++) if (metro.input.checked) click(time, next % 4 === 0);
    }, 25);
    play = { raf: 0, halt() { clearInterval(timer); source.stop(); } };
    window.ui?.claimAudio?.(stop);
    playBtn.textContent = t("loop.stop");
    const frame = () => {
      const at = audio.currentTime - t0;
      draw(at >= 0 ? (at % length) / length : null);
      play.raf = requestAnimationFrame(frame);
    };
    frame();
  }

  let again = 0;
  function stop() {
    clearTimeout(again);
    if (!play) return;
    cancelAnimationFrame(play.raf);
    play.halt();
    play = null;
    window.ui?.releaseAudio?.(stop);
    playBtn.textContent = t("loop.play");
    draw();
  }
  const restart = () => { if (play) { clearTimeout(again); again = setTimeout(start, 150); } };

  /** bpm: the tempo of the song a track comes from; a bass or a voice alone does not tell it reliably. */
  async function open(file, { bpm: known = null } = {}) {
    stop();
    const mine = token = {};
    const step = (text, percent = null) => { jobMeta.textContent = text; window.ui?.setProgress(jobBar, percent, t("loop.analysing")); };
    const run = (steps, text) => runChunked(steps, { onProgress: p => { if (token === mine) step(text, Math.round(p * 100)); } });
    const fail = text => { job.hidden = true; pickZone.hidden = intro.hidden = Boolean(mono); result.hidden = !mono; showName(fileName); toast(text, "error"); };
    pickZone.hidden = intro.hidden = result.hidden = true;
    job.hidden = false;
    showName(file.name);
    step(t("loop.step.read"));
    let samples;
    try { samples = await decode(file); } catch { samples = undefined; }
    if (token !== mine) return;
    if (samples === undefined) { fail(t("loop.unreadable", { name: file.name })); return; }
    if (samples === null) { fail(t("loop.tooLong")); return; }
    const found = await run(detectBpmSteps(samples, RATE, { min: BPM_MIN, max: BPM_MAX, known }), t("loop.step.tempo"));
    if (token !== mine) return;
    const key = await run(detectKeySteps(samples, RATE), t("loop.step.key"));
    if (token !== mine) return;
    mono = samples;
    fileName = file.name;
    keyField.hidden = !key;
    keyOut.textContent = key ? keyName(key) : "";
    job.hidden = true;
    result.hidden = false;
    bars = 4;
    newBpm = made = null;
    grid = found.bpm ? { phase: found.phase, period: 60 / found.bpm, beats: found.beats } : { phase: 0, period: 0.5, beats: [] };
    downbeat = findDownbeat(mono, RATE, grid.beats);
    candidates();
    showBpm();
    if (!found.bpm) { toast(t("loop.noTempo"), "info"); bpmInput.focus(); }
    else if (!cands.length) toast(t("loop.none"), "info");
  }
  pick.addEventListener("change", () => {
    const file = pick.files?.[0];
    pick.value = "";
    if (file) void open(file);
  });

  return { stop, open };
}
