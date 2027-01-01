/**
 * Playing sounds the page has decoded: several that belong together start at the same moment (the stems of a song), a
 * single one gets a small player with its waveform. Both take the position from the same clock.
 */
import { el } from "./fields.mjs";
import { iconButton } from "./controls.mjs";
import { icon } from "./icons.mjs";
import { t } from "./i18n.mjs";

/** A finger moves this far sideways before it drags the position; less is a tap or the page scrolling. */
const DRAG_PX = 6;
/** The sources get this long to start together. */
const LEAD = 0.05;
/** The output closes this long after the last sound, so stepping through a list does not reopen it for each one. */
const IDLE_MS = 1000;
/** The sounds of both AI tools have this rate. */
const RATE = 44100;

let context = null;
let idle = 0;
const audio = () => (context ??= new (globalThis.AudioContext ?? globalThis.webkitAudioContext)());

/** A running context holds the sound output of the computer open even in silence, which keeps macOS from going to sleep. */
export const openOutput = () => { clearTimeout(idle); void audio().resume(); return context; };
export const closeOutput = () => { clearTimeout(idle); idle = setTimeout(() => void context.suspend(), IDLE_MS); };

export const decodeSound = bytes => new (globalThis.OfflineAudioContext ?? globalThis.webkitOfflineAudioContext)(1, 1, RATE).decodeAudioData(bytes);

export const clock = seconds => `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, "0")}`;

/** Several sounds on one clock. `onChange` runs on every frame while they play, and whenever the position or the state changes. */
export function playback(onChange) {
  let tracks = [];
  let offset = 0;
  let begun = 0;
  let playing = false;
  let frame = 0;
  const duration = () => tracks.reduce((longest, { buffer }) => Math.max(longest, buffer.duration), 0);
  const position = () => (playing ? Math.min(duration(), Math.max(offset, offset + audio().currentTime - begun)) : offset);

  function stop() {
    if (!playing) return;
    offset = position();
    playing = false;
    cancelAnimationFrame(frame);
    for (const track of tracks) {
      track.source.stop();
      track.source.disconnect();
      track.source = null;
    }
    window.ui?.releaseAudio(stop);
    closeOutput();
    onChange();
  }

  function step() {
    if (!playing) return;
    if (position() >= duration()) { stop(); offset = 0; onChange(); return; }
    onChange();
    frame = requestAnimationFrame(step);
  }

  function play() {
    if (playing || !tracks.length) return;
    const ctx = audio();
    window.ui?.claimAudio(stop);
    openOutput();
    begun = ctx.currentTime + LEAD;
    for (const track of tracks) {
      if (!track.node) { track.node = ctx.createGain(); track.node.connect(ctx.destination); }
      track.node.gain.value = track.gain;
      track.source = ctx.createBufferSource();
      track.source.buffer = track.buffer;
      track.source.connect(track.node);
      track.source.start(begun, offset);
    }
    playing = true;
    step();
  }

  return {
    get playing() { return playing; },
    get duration() { return duration(); },
    get position() { return position(); },
    play,
    stop,
    toggle: () => (playing ? stop() : play()),
    seek(seconds) {
      const on = playing;
      stop();
      offset = Math.max(0, Math.min(duration(), seconds));
      if (on) play(); else onChange();
    },
    /** Takes the decoded sounds, each at full volume. */
    load(buffers) { stop(); offset = 0; tracks = buffers.map(buffer => ({ buffer, gain: 1, node: null, source: null })); },
    gain(index, value) {
      const track = tracks[index];
      if (!track) return;
      track.gain = value;
      if (track.node) track.node.gain.value = value;
    },
    clear() { stop(); for (const { node } of tracks) node?.disconnect(); tracks = []; offset = 0; },
  };
}

/** A press or a drag on the waveform `node` moves the position. */
export function dragPosition(node, player) {
  let drag = null;
  const at = event => {
    const box = node.getBoundingClientRect();
    return Math.max(0, Math.min(1, (event.clientX - box.left) / box.width)) * player.duration;
  };
  const begin = () => { drag.active = true; drag.resume = player.playing; player.stop(); };
  node.addEventListener("pointerdown", event => {
    if (!player.duration || event.button > 0) return;
    drag = { id: event.pointerId, x: event.clientX, y: event.clientY, active: false, resume: false };
    node.setPointerCapture(event.pointerId);
    if (event.pointerType !== "touch") { begin(); player.seek(at(event)); }
  });
  node.addEventListener("pointermove", event => {
    if (drag?.id !== event.pointerId) return;
    const across = Math.abs(event.clientX - drag.x);
    if (!drag.active && (across < DRAG_PX || across < Math.abs(event.clientY - drag.y))) return;
    if (!drag.active) begin();
    player.seek(at(event));
  });
  const end = tap => event => {
    if (drag?.id !== event.pointerId) return;
    const { active, resume } = drag;
    drag = null;
    if (!active && tap) player.seek(at(event));
    if (resume) player.play();
  };
  node.addEventListener("pointerup", end(true));
  node.addEventListener("pointercancel", end(false));
}

export const showPlaying = (button, playing) => {
  button.replaceChildren(icon(playing ? "pause" : "play"));
  button.title = t(playing ? "ai.pause" : "loop.play");
  button.ariaLabel = button.title;
};

/**
 * One sound with its button, waveform and time (ui-player). `load` gives the bytes; they are read when the player comes
 * into view. `seconds` is shown until then. With `title` the name stands above it, with `meta` below the name and
 * `actions` beside it; the time goes below the waveform.
 */
export function soundPlayer({ name, title, meta, actions = [], seconds, load, onError }) {
  const button = iconButton("", "play", t("loop.play"));
  button.classList.add("ui-player-toggle");
  const canvas = el("canvas", { className: "ui-player-canvas" });
  const head = el("span", { className: "ui-player-head", hidden: true });
  const wave = el("div", { className: "ui-player-wave", tabIndex: 0, role: "slider", ariaLabel: t("ai.position", { name }) }, [canvas, head]);
  const time = el("span", { className: "ui-player-time" });
  const node = title
    ? el("div", { className: "ui-player ui-player-titled ui-player-stacked" }, [
      el("div", { className: "ui-player-top" }, [
        el("div", { className: "ui-player-heading" }, [el("span", { className: "ui-player-title", title, textContent: title }), el("span", { className: "ui-player-meta", textContent: meta })]),
        el("div", { className: "ui-player-top-end" }, actions),
      ]),
      button, wave, time,
    ])
    : el("div", { className: "ui-player" }, [button, wave, time]);
  let peaks = null;
  let pending = null;
  let was = null;

  const player = playback(draw);
  function draw() {
    const all = player.duration || seconds;
    const at = player.position;
    const moved = at > 0 || player.playing;
    head.hidden = !moved;
    head.style.left = `${(at / all) * 100}%`;
    time.textContent = `${clock(at)} / ${clock(all)}`;
    window.ui?.drawWave(canvas, peaks, { progress: moved ? at / all : -1 });
    wave.ariaValueMin = "0";
    wave.ariaValueMax = String(Math.round(all * 10) / 10);
    wave.ariaValueNow = String(Math.round(at * 10) / 10);
    wave.ariaValueText = time.textContent;
    if (was !== player.playing) { was = player.playing; showPlaying(button, was); }
  }
  const ready = () => (pending ??= (async () => {
    try {
      const buffer = await decodeSound(await load());
      peaks = window.ui?.peaksFromBuffer(buffer);
      player.load([buffer]);
      draw();
    } catch (error) {
      pending = null;
      onError(error);
    }
  })());
  button.addEventListener("click", async () => { await ready(); player.toggle(); });
  wave.addEventListener("keydown", event => {
    const step = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1 }[event.key];
    if (!step) return;
    event.preventDefault();
    player.seek(player.position + step * (player.duration / 20));
  });
  dragPosition(wave, player);
  new ResizeObserver(draw).observe(wave);
  const watch = new IntersectionObserver(entries => {
    if (!entries.some(entry => entry.isIntersecting)) return;
    watch.disconnect();
    void ready();
  });
  watch.observe(node);
  return { node, stop: player.stop };
}
