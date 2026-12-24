/**
 * The loop cutter of the Samples page: a track goes in, a loop of 4 or 8 bars that starts on the first beat comes out and is
 * handed to the page like a WAV that was dropped (src/loop-cut.mjs does the work, this file is the panel around it).
 */
import { el } from "./fields.mjs";
import { t } from "./i18n.mjs";
import { toastFor } from "./toast.mjs";
import { detectBpmSteps, runChunked } from "../../src/bpm-detect.mjs";
import { detectKeySteps } from "../../src/key-detect.mjs";
import { findDownbeat, loopCandidates, snapZero, renderLoop, toWav16 } from "../../src/loop-cut.mjs";

const toast = toastFor("h:wavs");
const RATE = 48000;
const MAX_SECONDS = 600;
const BPM_MIN = 60;
const BPM_MAX = 200;
const NAME_ROOM = 15;
const MS = RATE / 1000;

/** "a-Moll" in German, "A minor" in English: the table says how the note of a minor key is written. */
const keyName = ({ key, mode }) => t(mode === "minor" ? "key.minor" : "key.major", { note: mode === "minor" && t("key.noteCase") === "lower" ? key.toLowerCase() : key });

/** The "optimize" switch of the import and of the loop cutter: off by default, not offered for the blue, which takes no TUNE. */
export function optimizeSwitch(id) {
  const input = el("input", { type: "checkbox", role: "switch", id });
  const hint = el("span", { className: "ui-switch-hint", textContent: t("optimizer.help") });
  const node = el("label", { className: "ui-switch" }, [input, el("span", { className: "ui-switch-track" }), el("span", { className: "ui-switch-text" }, [t("optimizer.label"), hint])]);
  return {
    node,
    input,
    blue(on) {
      input.disabled = on;
      if (on) input.checked = false;
      hint.textContent = t(on ? "optimizer.blue" : "optimizer.help");
    },
  };
}

const clock = seconds => `${Math.floor(seconds / 60)}:${(seconds % 60).toFixed(1).padStart(4, "0")}`;

/** The file as 48 kHz mono samples: the browser decodes it, an offline context resamples and mixes the channels down. */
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
 * @param {{ onApply: (wav: Uint8Array, name: string, optimize: boolean) => void }} options
 * @returns {{ node: HTMLElement, open: (file: File) => Promise<void>, close: () => void }}
 */
export function loopPanel({ onApply }) {
  let mono = null;
  let fileName = "";
  let token = null;
  let grid = { phase: 0, period: 0.5 };
  let bars = 4;
  let downbeat = 0;
  let cands = [];
  let pick = 0;
  let base = null;
  let offset = 0;
  let view = null;
  let peaks = null;
  let audio = null;
  let play = null;

  const job = el("div", { className: "ui-job", hidden: true });
  const jobBar = el("div", { className: "ui-progress", role: "progressbar" }, [el("span", { className: "ui-progress-bar" })]);
  const jobMeta = el("span", { className: "ui-job-meta" });
  jobBar.setAttribute("aria-valuemin", "0");
  jobBar.setAttribute("aria-valuemax", "100");

  const canvas = el("canvas", { className: "cee-loop-wave", tabIndex: 0 });
  canvas.setAttribute("role", "img");
  canvas.setAttribute("aria-label", t("loop.wave"));
  const note = el("p", { className: "muted", role: "status" });
  const bpmInput = el("input", { className: "input", type: "number", id: "cee-loop-bpm", min: String(BPM_MIN), max: String(BPM_MAX), step: "0.1", onchange: () => setBpm(Number(bpmInput.value)) });
  const double = el("button", { type: "button", className: "btn", textContent: t("loop.bpm.double"), onclick: () => setBpm(Number(bpmInput.value) * 2) });
  const halve = el("button", { type: "button", className: "btn", textContent: t("loop.bpm.halve"), onclick: () => setBpm(Number(bpmInput.value) / 2) });
  const barsSwitch = el("div", { className: "ui-segmented", role: "radiogroup", id: "cee-loop-bars" }, [4, 8].map(n =>
    el("label", { className: "ui-segmented-option" }, [el("input", { type: "radio", name: "cee-loop-bars", value: String(n), checked: n === bars, onchange: () => { bars = n; candidates(); } }), el("span", { textContent: String(n) })])));
  barsSwitch.setAttribute("aria-label", t("loop.bars"));
  const candBox = el("div", { className: "ui-segmented", role: "radiogroup", id: "cee-loop-cands" });
  candBox.setAttribute("aria-label", t("loop.cands"));
  const keyOut = el("p", { className: "muted", id: "cee-loop-key" });
  const shiftOut = el("output", { className: "muted", id: "cee-loop-shift" });
  const shifts = [-10, -1, 1, 10].map(ms => el("button", { type: "button", className: "btn", textContent: `${ms > 0 ? "+" : ""}${ms} ms`, onclick: () => shift(ms * MS) }));
  const playBtn = el("button", { type: "button", className: "btn", id: "cee-loop-play", onclick: () => (play ? stop() : start()) });
  const switchOf = (id, key, checked, onchange) => el("label", { className: "ui-switch" }, [
    el("input", { type: "checkbox", role: "switch", id, checked, onchange }),
    el("span", { className: "ui-switch-track" }),
    t(key),
  ]);
  const metro = switchOf("cee-loop-metro", "loop.metronome", true, () => {});
  const norm = switchOf("cee-loop-norm", "loop.normalize", true, () => restart());
  const optimize = optimizeSwitch("cee-loop-optimize");
  const apply = el("button", { type: "button", className: "btn cee-primary", id: "cee-loop-apply", textContent: t("loop.apply"), onclick: () => finish() });
  const closeBtn = el("button", { type: "button", className: "btn", textContent: t("common.close"), onclick: () => close() });
  const body = el("div", { className: "stack", hidden: true }, [
    canvas,
    el("div", { className: "toolbar" }, [el("div", { className: "ui-field" }, [el("label", { className: "ui-field-label", htmlFor: "cee-loop-bpm", textContent: t("loop.bpm") }), el("div", { className: "toolbar" }, [bpmInput, halve, double])]), el("div", { className: "ui-field" }, [el("span", { className: "ui-field-label", textContent: t("loop.bars") }), barsSwitch]), keyOut]),
    el("div", { className: "ui-field" }, [el("span", { className: "ui-field-label", textContent: t("loop.cands") }), candBox]),
    el("div", { className: "ui-field" }, [el("span", { className: "ui-field-label", textContent: t("loop.shift") }), el("div", { className: "toolbar" }, [...shifts, shiftOut])]),
    el("div", { className: "toolbar" }, [playBtn, metro, norm]),
    optimize.node,
    el("p", { className: "ui-field-help", textContent: t("loop.help") }),
    el("div", { className: "actions" }, [apply]),
  ]);
  const node = el("section", { className: "ui-section", id: "cee-loop", hidden: true }, [
    el("div", { className: "ui-section-head" }, [el("h2", { className: "ui-section-title", textContent: t("loop.title") }), el("div", { className: "ui-section-actions" }, closeBtn)]),
    job, note, body,
  ]);

  const dur = () => mono.length / RATE;
  const bpm = () => 60 / grid.period;
  const beatSamples = () => Math.round(grid.period * RATE);

  /** The loop as it is now: the picked stretch moved by the offset. */
  const where = () => ({ start: base.start + offset, end: base.end + offset });
  /** Where the loop is cut: the moved stretch snapped to zero crossings again, so a manual offset does not click either. */
  const cut = () => { const span = where(); return { start: snapZero(mono, span.start, RATE), end: snapZero(mono, span.end, RATE) }; };

  function candidates({ regrid = false } = {}) {
    if (regrid) {
      const beats = [];
      for (let time = grid.phase; time < dur(); time += grid.period) beats.push(time);
      grid.beats = beats;
      downbeat = findDownbeat(mono, RATE, beats);
    }
    cands = loopCandidates(mono, RATE, grid.beats, downbeat, bars);
    pick = 0;
    candBox.replaceChildren(...cands.map((c, i) => el("label", { className: "ui-segmented-option" }, [
      el("input", { type: "radio", name: "cee-loop-cand", value: String(i), checked: i === 0, onchange: () => choose(i) }),
      el("span", { textContent: t("loop.cand", { time: clock(c.start / RATE), percent: Math.round(c.score * 100) }) }),
    ])));
    note.textContent = cands.length ? "" : t("loop.none", { bars });
    apply.disabled = playBtn.disabled = !cands.length;
    choose(0);
  }

  function choose(i) {
    pick = i;
    offset = 0;
    const c = cands[i];
    base = c ? { start: snapZero(mono, c.start, RATE), end: snapZero(mono, c.end, RATE) } : null;
    changed();
  }

  function changed() {
    if (!base) { shiftOut.textContent = ""; layout(null); return; }
    shiftOut.textContent = t("loop.offset", { ms: (offset / MS).toFixed(1) });
    if (drag) draw(); else layout(where());
    restart();
  }

  function setBpm(value) {
    if (!(value >= BPM_MIN && value <= BPM_MAX)) { bpmInput.value = bpm().toFixed(1); return; }
    grid = { phase: grid.phase, period: 60 / value };
    bpmInput.value = value.toFixed(1);
    candidates({ regrid: true });
  }

  function shift(samples) {
    if (!base) return;
    offset = Math.max(-base.start, Math.min(mono.length - base.end, offset + Math.round(samples)));
    changed();
  }

  function layout(span) {
    if (!span) { view = null; peaks = null; draw(); return; }
    const beat = beatSamples();
    const from = Math.max(0, span.start - beat);
    const to = Math.min(mono.length, span.end + beat);
    setView(from, to);
  }

  function setView(from, to) {
    const width = Math.max(1, Math.round(canvas.clientWidth * (globalThis.devicePixelRatio || 1)));
    const height = Math.max(1, Math.round(canvas.clientHeight * (globalThis.devicePixelRatio || 1)));
    canvas.width = width;
    canvas.height = height;
    const per = (to - from) / width;
    const cols = new Float32Array(width * 2);
    for (let x = 0; x < width; x++) {
      const a = Math.floor(from + x * per);
      const b = Math.max(a + 1, Math.floor(from + (x + 1) * per));
      let lo = 0;
      let hi = 0;
      const step = Math.max(1, Math.floor((b - a) / 64));
      for (let i = a; i < b && i < mono.length; i += step) { const v = mono[i]; if (v < lo) lo = v; if (v > hi) hi = v; }
      cols[2 * x] = lo;
      cols[2 * x + 1] = hi;
    }
    view = { from, to, per, width, height };
    peaks = cols;
    draw();
  }

  const color = name => getComputedStyle(canvas).getPropertyValue(name).trim();

  function draw(playPos = null) {
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    if (!view || !base) return;
    const { from, per, width, height } = view;
    const dpr = globalThis.devicePixelRatio || 1;
    const span = where();
    const x0 = (span.start - from) / per;
    const x1 = (span.end - from) / per;
    ctx.fillStyle = color("--color-surface-item-muted");
    ctx.fillRect(x0, 0, x1 - x0, height);
    const beat = grid.period * RATE;
    const first = Math.ceil((from - grid.phase * RATE) / beat);
    for (let k = first; ; k++) {
      const at = grid.phase * RATE + k * beat;
      if (at > view.to) break;
      const x = (at - from) / per;
      const onBar = (k - downbeat) % 4 === 0;
      ctx.fillStyle = color(onBar ? "--color-text-muted" : "--color-border-strong");
      ctx.fillRect(Math.round(x), 0, dpr, height);
    }
    ctx.fillStyle = color("--color-accent-primary");
    const mid = height / 2;
    for (let x = 0; x < width; x++) {
      const lo = peaks[2 * x];
      const hi = peaks[2 * x + 1];
      ctx.fillRect(x, mid - hi * mid, 1, Math.max(1, (hi - lo) * mid));
    }
    ctx.fillStyle = color("--color-text-primary");
    ctx.fillRect(Math.round(x0), 0, 2 * dpr, height);
    ctx.fillRect(Math.round(x1) - 2 * dpr, 0, 2 * dpr, height);
    if (playPos != null) ctx.fillRect(Math.round(x0 + (x1 - x0) * playPos), 0, 2 * dpr, height);
  }

  let drag = null;
  canvas.addEventListener("pointerdown", e => {
    if (!view) return;
    canvas.setPointerCapture(e.pointerId);
    drag = { x: e.clientX, offset };
  });
  canvas.addEventListener("pointermove", e => {
    if (!drag || !view) return;
    const dpr = globalThis.devicePixelRatio || 1;
    offset = drag.offset;
    shift(((e.clientX - drag.x) * dpr) * view.per);
  });
  const release = () => { if (drag) { drag = null; layout(where()); } };
  canvas.addEventListener("pointerup", release);
  canvas.addEventListener("pointercancel", release);
  canvas.addEventListener("keydown", e => {
    const step = e.shiftKey ? 10 : 1;
    if (e.key === "ArrowLeft") { shift(-step * MS); e.preventDefault(); }
    if (e.key === "ArrowRight") { shift(step * MS); e.preventDefault(); }
  });

  const audioContext = () => (audio ??= new (globalThis.AudioContext ?? globalThis.webkitAudioContext)());

  function click(ctx, time, strong) {
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.frequency.value = strong ? 1500 : 1000;
    gain.gain.setValueAtTime(strong ? 0.6 : 0.3, time);
    gain.gain.exponentialRampToValueAtTime(0.001, time + 0.01);
    osc.connect(gain).connect(ctx.destination);
    osc.start(time);
    osc.stop(time + 0.012);
  }

  function start() {
    if (!base) return;
    stop();
    const ctx = audioContext();
    ctx.resume?.();
    const span = cut();
    const samples = renderLoop(mono, RATE, span.start, span.end, { normalize: norm.querySelector("input").checked });
    const buffer = ctx.createBuffer(1, samples.length, RATE);
    buffer.copyToChannel(samples, 0);
    const source = ctx.createBufferSource();
    source.buffer = buffer;
    source.loop = true;
    source.connect(ctx.destination);
    const t0 = ctx.currentTime + 0.05;
    source.start(t0);
    const length = samples.length / RATE;
    const beats = bars * 4;
    let next = 0;
    const timer = setInterval(() => {
      for (;;) {
        const time = t0 + Math.floor(next / beats) * length + ((next % beats) * length) / beats;
        if (time > ctx.currentTime + 0.12) break;
        if (metro.querySelector("input").checked) click(ctx, time, next % beats % 4 === 0);
        next++;
      }
    }, 25);
    const frame = () => {
      if (!play) return;
      const at = ctx.currentTime - t0;
      draw(at >= 0 ? (at % length) / length : null);
      play.raf = requestAnimationFrame(frame);
    };
    const halt = () => { clearInterval(timer); try { source.stop(); } catch { /* already stopped */ } };
    play = { halt, raf: 0 };
    window.ui?.claimAudio?.(stop);
    playBtn.textContent = t("loop.stop");
    frame();
  }

  function stop() {
    if (!play) return;
    const p = play;
    play = null;
    cancelAnimationFrame(p.raf);
    p.halt();
    window.ui?.releaseAudio?.(stop);
    playBtn.textContent = t("loop.play");
    draw();
  }

  let again = 0;
  const restart = () => { if (play) { clearTimeout(again); again = setTimeout(start, 150); } };
  playBtn.textContent = t("loop.play");

  function finish() {
    if (!base) return;
    const span = cut();
    const samples = renderLoop(mono, RATE, span.start, span.end, { normalize: norm.querySelector("input").checked });
    const suffix = `_${Math.round(bpm())}`;
    const stem = fileName.replace(/\.[^.]*$/, "").slice(0, Math.max(1, NAME_ROOM - suffix.length));
    onApply(toWav16(samples, RATE), `${stem}${suffix}`, optimize.input.checked);
  }

  function close() {
    token = null;
    job.hidden = true;
    job.replaceChildren();
    stop();
    mono = null;
    base = null;
    peaks = null;
    node.hidden = true;
  }

  async function open(file) {
    close();
    const mine = token = {};
    fileName = file.name;
    node.hidden = false;
    body.hidden = true;
    note.textContent = "";
    job.hidden = false;
    job.replaceChildren(el("div", { className: "ui-job-head" }, el("span", { className: "ui-job-name", textContent: t("loop.analysing") })), jobBar, jobMeta);
    jobMeta.textContent = t("loop.step.read");
    window.ui?.setProgress(jobBar, null, t("loop.analysing"));
    let samples;
    try { samples = await decode(file); } catch { samples = undefined; }
    if (token !== mine) return;
    if (samples === undefined) { job.hidden = true; job.replaceChildren(); node.hidden = true; toast(t("loop.unreadable", { name: file.name }), "error"); return; }
    if (samples === null) { job.hidden = true; job.replaceChildren(); node.hidden = true; toast(t("loop.tooLong"), "error"); return; }
    mono = samples;
    keyOut.textContent = "";
    jobMeta.textContent = t("loop.step.tempo");
    const result = await runChunked(detectBpmSteps(mono, RATE, { min: BPM_MIN, max: BPM_MAX }), {
      onProgress: p => { if (token === mine) window.ui?.setProgress(jobBar, Math.round(p * 100), t("loop.analysing")); },
    });
    if (token !== mine) return;
    jobMeta.textContent = t("loop.step.key");
    const found = await runChunked(detectKeySteps(mono, RATE), {
      onProgress: p => { if (token === mine) window.ui?.setProgress(jobBar, Math.round(p * 100), t("loop.analysing")); },
    });
    if (token !== mine) return;
    keyOut.textContent = found ? t("loop.key", { name: keyName(found) }) : "";
    job.hidden = true; job.replaceChildren();
    body.hidden = false;
    if (result.bpm) {
      grid = { phase: result.phase, period: 60 / result.bpm, beats: result.beats };
      bpmInput.value = result.bpm.toFixed(1);
      downbeat = findDownbeat(mono, RATE, result.beats);
      candidates();
    } else {
      grid = { phase: 0, period: 0.5, beats: [] };
      bpmInput.value = "";
      note.textContent = t("loop.noTempo");
      candidates();
      note.textContent = t("loop.noTempo");
    }
    canvas.focus({ preventScroll: true });
  }

  globalThis.addEventListener?.("resize", () => { if (base) layout(where()); });
  return { node, open, close, blue: optimize.blue };
}
