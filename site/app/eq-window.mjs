/** The window with the equalizer: the curve over what the sound consists of, five points to drag, and the sound in a loop meanwhile. */
import { el } from "./fields.mjs";
import { t } from "./i18n.mjs";
import { icon } from "./icons.mjs";
import { dialogField, jobDialog } from "./job-dialog.mjs";
import { closeOutput, openOutput } from "./playback.mjs";
import { toastFor } from "./toast.mjs";
import { number } from "../../src/text.mjs";
import { fftInPlace } from "../../src/bpm-detect.mjs";
import { GAIN_MAX, LOWEST, activeBands, equalize, highestOf, responseAt } from "../../src/sound-eq.mjs";

const SIZE = 4096;
/** The spectrum is the mean of at most this many looks at the sound. */
const LOOKS = 64;
const SPECTRUM_DB = 72;
const CUT_Q = Math.SQRT1_2;
const LINES = [100, 1000, 10000];
const WIDTHS = { min: 0.3, max: 6 };
/** [low cut, [frequency, gain, q] of the three bells, high cut]; null leaves a cut at the rim. */
const FLAT = [null, [100, 0, 1], [1000, 0, 1], [6000, 0, 1], null];
const PRESETS = [
  ["none", "editor.eq.preset.none", FLAT],
  ["nobass", "editor.eq.preset.nobass", [120, [250, 0, 1], [1000, 0, 1], [6000, 0, 1], null]],
  ["kick", "editor.eq.preset.kick", [35, [80, 4, 1.2], [400, -3, 1.2], [6000, 0, 1], null]],
  ["snare", "editor.eq.preset.snare", [null, [200, -3, 1.2], [1000, 0, 1], [5000, 4, 1], null]],
  ["hat", "editor.eq.preset.hat", [500, [800, 0, 1], [3000, 0, 1], [9000, 4, 0.7], null]],
  ["voice", "editor.eq.preset.voice", [100, [350, -3, 1.2], [3500, 3, 1], [7000, -2, 2], null]],
  ["phone", "editor.eq.preset.phone", [300, [500, 0, 1], [1500, 3, 1], [2500, 0, 1], 3400]],
];
const frequency = hz => (hz >= 1000 ? `${number(Math.round(hz / 100) / 10)} kHz` : `${Math.round(hz)} Hz`);

/** How loud the sound is at each frequency, in dB below the loudest one. */
function spectrumOf(channels) {
  const n = channels[0].length;
  const power = new Float64Array(SIZE / 2);
  const hop = Math.max(SIZE / 2, Math.floor((n - SIZE) / LOOKS));
  for (let at = 0; at === 0 || at + SIZE <= n; at += hop) {
    const re = Float64Array.from({ length: SIZE }, (_, i) => (0.5 - 0.5 * Math.cos((2 * Math.PI * i) / SIZE)) * channels.reduce((sum, data) => sum + (data[at + i] ?? 0), 0));
    const im = new Float64Array(SIZE);
    fftInPlace(re, im);
    for (let k = 0; k < power.length; k++) power[k] += re[k] ** 2 + im[k] ** 2;
  }
  const top = power.reduce((a, b) => Math.max(a, b), 1e-12);
  return power.map(x => 10 * Math.log10(x / top + 1e-12));
}

/**
 * @param {{ channels: Float32Array[], rate: number }} sound
 * @returns {Promise<Float32Array[]|null>} the sound as it was set, null when nothing was changed
 */
export async function equalizer({ channels, rate }) {
  const highest = highestOf(rate);
  const wide = Math.log(highest / LOWEST);
  const share = hz => Math.log(Math.min(highest, Math.max(LOWEST, hz)) / LOWEST) / wide;
  const spectrum = spectrumOf(channels);
  const preset = ([low, a, b, c, high]) => [
    { type: "highpass", freq: low ?? LOWEST, q: CUT_Q },
    ...[a, b, c].map(([freq, gain, q]) => ({ type: "peaking", freq: Math.min(freq, highest), gain, q })),
    { type: "lowpass", freq: Math.min(high ?? highest, highest), q: CUT_Q },
  ];
  let bands = preset(FLAT);
  let chosen = 2;
  let result = null;

  const job = jobDialog({ id: "cee-eq", title: t("editor.eq"), toast: toastFor("h:wavs") });
  job.dialog.classList.replace("ui-dialog-narrow", "ui-dialog-wide");
  const canvas = el("canvas", { ariaHidden: "true" });
  const points = bands.map((band, i) => el("div", { className: "cee-eq-point", id: `cee-eq-point-${i}`, role: "slider", tabIndex: 0, ariaLabel: t(["editor.eq.low", "editor.eq.point", "editor.eq.point", "editor.eq.point", "editor.eq.high"][i], { n: i }) }, el("span", { textContent: band.type === "peaking" ? String(i) : "" })));
  const stage = el("div", { className: "cee-eq-stage" }, [canvas, ...points]);
  const says = el("output", { className: "cee-edit-times", id: "cee-eq-says" });
  const width = el("input", { type: "range", className: "ui-range", id: "cee-eq-width", min: "0", max: "100", step: "1" });
  const widthField = dialogField(t("editor.eq.width"), width, width.id);
  const presets = el("select", { className: "select", id: "cee-eq-preset" }, PRESETS.map(([name, label]) => el("option", { value: name, textContent: t(label) })));
  const play = el("button", { type: "button", className: "btn cee-edit-play", id: "cee-eq-play" });
  const go = el("button", { type: "button", className: "btn cee-primary", id: "cee-eq-go", textContent: t("editor.eq.go") });

  // ---- The picture --------------------------------------------------------------------------
  function paint() {
    const dpr = globalThis.devicePixelRatio || 1;
    const [w, h] = [canvas.clientWidth, canvas.clientHeight];
    if (!w) return;
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
    const ctx = canvas.getContext("2d");
    const style = getComputedStyle(canvas);
    const color = token => style.getPropertyValue(token).trim();
    const hzAt = x => LOWEST * Math.exp((x / w) * wide);
    const yOf = gain => (h / 2) * (1 - gain / (GAIN_MAX * 1.1));
    ctx.scale(dpr, dpr);
    ctx.fillStyle = color("--color-surface-item-strong");
    for (let x = 0; x < w; x++) {
      let loud = -SPECTRUM_DB;
      for (let k = Math.max(1, Math.floor((hzAt(x) * SIZE) / rate)), last = Math.max(k, Math.floor((hzAt(x + 1) * SIZE) / rate)); k <= last && k < spectrum.length; k++) loud = Math.max(loud, spectrum[k]);
      const high = (1 + loud / SPECTRUM_DB) * h * 0.9;
      ctx.fillRect(x, h - high, 1, high);
    }
    ctx.strokeStyle = color("--color-border-strong");
    ctx.fillStyle = color("--color-text-secondary");
    ctx.font = `12px ${style.getPropertyValue("--font-mono")}`;
    ctx.beginPath();
    ctx.moveTo(0, h / 2);
    ctx.lineTo(w, h / 2);
    for (const hz of LINES.filter(f => f < highest * 0.9)) {
      const x = Math.round(share(hz) * w) + 0.5;
      ctx.moveTo(x, 0);
      ctx.lineTo(x, h);
      const label = frequency(hz);
      const wide = ctx.measureText(label).width;
      ctx.fillText(label, x + 4 + wide > w ? x - 4 - wide : x + 4, 14);
    }
    ctx.stroke();
    ctx.strokeStyle = color("--color-accent-primary");
    ctx.lineWidth = 2;
    ctx.beginPath();
    for (let x = 0; x <= w; x++) ctx.lineTo(x, yOf(responseAt(bands, rate, hzAt(x))));
    ctx.stroke();
    bands.forEach((band, i) => {
      // A cut at the rim stays whole.
      points[i].style.left = `clamp(var(--space-4), ${share(band.freq) * 100}%, 100% - var(--space-4))`;
      points[i].style.top = `${(yOf(band.gain ?? 0) / h) * 100}%`;
    });
  }
  const tell = band => (band.type === "peaking" ? `${frequency(band.freq)}, ${number(band.gain, { signDisplay: "exceptZero", minimumFractionDigits: 1, maximumFractionDigits: 1 })} dB` : frequency(band.freq));
  function show() {
    paint();
    bands.forEach((band, i) => {
      const cut = band.type !== "peaking";
      points[i].toggleAttribute("data-chosen", i === chosen);
      points[i].ariaValueMin = String(cut ? LOWEST : -GAIN_MAX);
      points[i].ariaValueMax = String(cut ? highest : GAIN_MAX);
      points[i].ariaValueNow = String(cut ? Math.round(band.freq) : Number(band.gain.toFixed(1)));
      points[i].ariaValueText = tell(band);
    });
    const band = bands[chosen];
    says.textContent = tell(band);
    width.disabled = band.type !== "peaking";
    width.value = String(Math.round((100 * Math.log(WIDTHS.max / Math.min(WIDTHS.max, band.q))) / Math.log(WIDTHS.max / WIDTHS.min)));
    go.disabled = !activeBands(bands, rate).length;
    sound();
  }
  function put(i, freq, gain) {
    const band = bands[i];
    band.freq = Math.min(highest, Math.max(LOWEST, freq));
    if (band.type === "peaking") band.gain = Math.min(GAIN_MAX, Math.max(-GAIN_MAX, gain));
    show();
  }

  points.forEach((point, i) => {
    let held = null;
    point.addEventListener("focus", () => { chosen = i; show(); });
    point.addEventListener("pointerdown", event => {
      if (event.button > 0) return;
      point.setPointerCapture(event.pointerId);
      const box = point.getBoundingClientRect();
      held = { x: event.clientX - box.left - box.width / 2, y: event.clientY - box.top - box.height / 2 };
    });
    point.addEventListener("pointermove", event => {
      if (!held) return;
      const box = canvas.getBoundingClientRect();
      const x = (event.clientX - held.x - box.left) / box.width;
      const y = (event.clientY - held.y - box.top) / box.height;
      put(i, LOWEST * Math.exp(x * wide), (1 - 2 * y) * GAIN_MAX * 1.1);
    });
    for (const type of ["pointerup", "pointercancel"]) point.addEventListener(type, () => { held = null; });
    point.addEventListener("dblclick", () => { bands[i] = preset(FLAT)[i]; show(); });
    point.addEventListener("keydown", event => {
      const across = { ArrowLeft: -1, ArrowRight: 1 }[event.key] ?? 0;
      const up = { ArrowDown: -1, ArrowUp: 1 }[event.key] ?? 0;
      if (!across && !up) return;
      event.preventDefault();
      const much = event.shiftKey ? 4 : 1;
      const cut = bands[i].type !== "peaking";
      put(i, bands[i].freq * 2 ** (((across || (cut ? up : 0)) * much) / 12), (bands[i].gain ?? 0) + up * much * 0.5);
    });
  });
  width.addEventListener("input", () => { bands[chosen].q = WIDTHS.max * (WIDTHS.min / WIDTHS.max) ** (Number(width.value) / 100); show(); });
  presets.addEventListener("change", () => { bands = preset(PRESETS.find(([name]) => name === presets.value)[2]); show(); });

  // ---- Hearing it ---------------------------------------------------------------------------
  let player = null;
  function sound() {
    if (!player) return;
    bands.forEach((band, i) => {
      const filter = player.filters[i];
      const on = activeBands([band], rate).length > 0;
      // A band at rest lets everything through: a bell without gain.
      filter.type = on ? band.type : "peaking";
      filter.frequency.value = band.freq;
      filter.gain.value = on ? band.gain ?? 0 : 0;
      // Web Audio takes the resonance of a cut in dB, of a bell as it is.
      filter.Q.value = on && band.type !== "peaking" ? 20 * Math.log10(band.q) : band.q;
    });
  }
  function stop() {
    if (!player) return;
    player.source.stop();
    player.source.disconnect();
    player = null;
    window.ui?.releaseAudio?.(stop);
    closeOutput();
    showPlay();
  }
  function start() {
    const audio = openOutput();
    const buffer = audio.createBuffer(channels.length, channels[0].length, rate);
    channels.forEach((data, c) => buffer.copyToChannel(data, c));
    const source = new AudioBufferSourceNode(audio, { buffer, loop: true });
    const filters = bands.map(() => audio.createBiquadFilter());
    [source, ...filters, audio.destination].reduce((a, b) => a.connect(b));
    player = { source, filters };
    sound();
    source.start();
    window.ui?.claimAudio?.(stop);
    showPlay();
  }
  const showPlay = () => play.replaceChildren(icon(player ? "stop" : "play"), el("span", { textContent: t(player ? "loop.stop" : "loop.play") }));
  play.addEventListener("click", () => (player ? stop() : start()));
  showPlay();

  go.addEventListener("click", () => { result = equalize(channels, rate, bands); job.dialog.close(); });
  job.page([
    el("div", { className: "cee-edit-board" }, [stage, el("div", { className: "cee-edit-bar" }, [play, says])]),
    el("div", { className: "cee-eq-row" }, [dialogField(t("editor.eq.preset"), presets, presets.id), widthField]),
  ], [go]);
  const seen = new ResizeObserver(paint);
  seen.observe(canvas);
  const closed = job.open();
  show();
  await closed;
  seen.disconnect();
  stop();
  return result;
}
