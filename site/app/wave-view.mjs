/**
 * A sound as a waveform to work on: zoom and move with wheel, trackpad or two fingers, pick a stretch with the pointer, and its two
 * handles. It draws and reports; what happens to the sound is the page's.
 */
import { el } from "./fields.mjs";
import { t } from "./i18n.mjs";
import { icon } from "./icons.mjs";

/** Samples per entry of the overview the wide views are drawn from. */
const BLOCK = 256;
/** The closest view, in samples per pixel. */
const CLOSEST = 0.05;
/** The pointer moves this far before a press becomes a stretch. */
const DRAG_PX = 4;
/** How near a handle comes to a beat before it goes there. */
const SNAP_PX = 10;
const RULER = 20;

/** "1:02.345": the time of a place in the sound. */
export const stamp = seconds => `${Math.floor(seconds / 60)}:${(Math.floor((seconds % 60) * 1000) / 1000).toFixed(3).padStart(6, "0")}`;

/** Lowest and highest sample of every BLOCK over all channels. */
function overviewOf(channels) {
  const count = Math.ceil(channels[0].length / BLOCK);
  const low = new Float32Array(count);
  const high = new Float32Array(count);
  for (const data of channels) {
    for (let b = 0, i = 0; b < count; b++) {
      let l = low[b];
      let h = high[b];
      for (const end = Math.min(data.length, i + BLOCK); i < end; i++) { const x = data[i]; if (x < l) l = x; else if (x > h) h = x; }
      low[b] = l;
      high[b] = h;
    }
  }
  return { low, high };
}

/**
 * @param {{ id: string, rate: () => number, snap: (pos: number, reach: number) => number, onSelect: () => void, onMark?: (pos: number) => void }} options
 *   id: what the ids of its parts begin with; snap: where a place that was set by hand comes to lie; onSelect: the stretch or the cursor changed;
 *   onMark: the flag of the loop start was moved
 */
export function waveView({ id, rate, snap, onSelect, onMark = () => {} }) {
  let channels = [new Float32Array(1)];
  let overview = null;
  let beats = [];
  let from = 0;
  let to = 1;
  let stretch = null;
  let cursor = 0;
  /** Where the loop starts, null while there is none. */
  let mark = null;
  let playing = null;
  let frame = 0;

  const canvas = el("canvas", { className: "cee-wave-canvas", id: `${id}-wave`, tabIndex: 0, role: "slider", ariaLabel: t("editor.wave") });
  const head = el("div", { className: "cee-wave-head", hidden: true });
  const handle = (own, text) => el("div", { className: "cee-wave-handle", id: own, role: "slider", tabIndex: 0, ariaLabel: t(text), hidden: true }, el("span"));
  const start = handle(`${id}-from`, "editor.wave.from");
  const end = handle(`${id}-to`, "editor.wave.to");
  const flag = el("div", { className: "cee-wave-flag", id: `${id}-mark`, role: "slider", tabIndex: 0, ariaLabel: t("editor.loopPoint"), title: t("editor.loopPoint"), hidden: true }, el("span", {}, icon("repeat")));
  const stage = el("div", { className: "cee-wave" }, [canvas, head, start, end, flag]);
  const mapCanvas = el("canvas", { ariaHidden: "true" });
  const mapWindow = el("div", { className: "cee-wave-window" });
  const map = el("div", { className: "cee-wave-map", id: `${id}-map`, hidden: true }, [mapCanvas, mapWindow]);
  const node = el("div", { className: "cee-wave-view" }, [stage, map]);

  const length = () => channels[0].length;
  const width = () => Math.max(1, canvas.clientWidth);
  const per = () => (to - from) / width();
  const clamp = pos => Math.max(0, Math.min(length(), Math.round(pos)));
  const xOf = pos => (pos - from) / per();
  const posAt = event => from + (event.clientX - canvas.getBoundingClientRect().left) * per();
  const placed = pos => clamp(snap(clamp(pos), SNAP_PX * per()));
  const zoomed = () => to - from < length();

  function setView(a, span) {
    const wide = Math.max(Math.min(length(), width() * CLOSEST), Math.min(length(), span));
    from = Math.max(0, Math.min(length() - wide, a));
    to = from + wide;
    draw();
  }
  /** What a zoom without a pointer keeps in place: the picked stretch or the cursor, while it is in view. */
  function middle() {
    const x = xOf(stretch ? (stretch.from + stretch.to) / 2 : cursor);
    return x >= 0 && x <= width() ? x : width() / 2;
  }
  /** Zooms by `factor`; the place under `x` stays where it is. */
  function zoom(factor, x = middle()) {
    const at = from + x * per();
    const span = (to - from) * factor;
    setView(at - (x / width()) * Math.min(length(), span), span);
  }

  function columns(target, a, b) {
    const count = target.width;
    const step = (b - a) / count;
    const ctx = target.getContext("2d");
    const mid = target.height / 2;
    const { low, high } = overview;
    for (let x = 0; x < count; x++) {
      const first = a + x * step;
      let l = 1;
      let h = -1;
      if (step >= BLOCK) {
        for (let i = Math.floor(first / BLOCK), last = Math.min(low.length - 1, Math.floor((first + step) / BLOCK)); i <= last; i++) { l = Math.min(l, low[i]); h = Math.max(h, high[i]); }
      } else {
        for (const data of channels) for (let i = Math.floor(first), last = Math.min(data.length - 1, Math.max(i, Math.ceil(first + step))); i <= last; i++) { l = Math.min(l, data[i]); h = Math.max(h, data[i]); }
      }
      if (h >= l) ctx.fillRect(x, mid - h * mid, 1, Math.max(1, (h - l) * mid));
    }
  }

  const fit = target => {
    const dpr = globalThis.devicePixelRatio || 1;
    target.width = Math.max(1, Math.round(target.clientWidth * dpr));
    target.height = Math.max(1, Math.round(target.clientHeight * dpr));
    return dpr;
  };

  function paint() {
    frame = 0;
    if (!canvas.clientWidth || !overview) return;                     // out of sight; the observer comes back to it
    const dpr = fit(canvas);
    const ctx = canvas.getContext("2d");
    const style = getComputedStyle(canvas);
    const color = token => style.getPropertyValue(token).trim();
    const bar = (token, x, wide, top = RULER) => { ctx.fillStyle = color(token); ctx.fillRect(Math.round(x * dpr), top * dpr, wide, canvas.height); };
    if (stretch) bar("--color-surface-item-strong", xOf(stretch.from), (xOf(stretch.to) - xOf(stretch.from)) * dpr, 0);
    const beat = beats.length > 1 ? (beats[1].at - beats[0].at) / per() : 0;
    for (const { at, bar: first } of beats) if (at >= from && at <= to && (first ? beat > 2 : beat > 8)) bar(first ? "--color-text-muted" : "--color-border-strong", xOf(at), Math.max(1, Math.round(dpr)));
    ctx.fillStyle = color("--color-accent-primary");
    ctx.save();
    ctx.translate(0, RULER * dpr);
    ctx.scale(1, 1 - (RULER * dpr) / canvas.height);
    columns(canvas, from, to);
    ctx.restore();
    ruler(ctx, dpr, color("--color-text-secondary"), style.getPropertyValue("--font-mono"));
    if (!stretch) bar("--color-text-primary", xOf(cursor), Math.max(1, Math.round(dpr)));
    place();
    map.hidden = !zoomed();
    if (map.hidden) return;
    fit(mapCanvas);
    mapCanvas.getContext("2d").fillStyle = color("--color-text-muted");
    columns(mapCanvas, 0, length());
    mapWindow.style.left = `${(from / length()) * 100}%`;
    mapWindow.style.width = `${((to - from) / length()) * 100}%`;
  }
  const draw = () => { frame ||= requestAnimationFrame(paint); };

  /** Times along the top, at round steps that leave room for the text. */
  function ruler(ctx, dpr, color, font) {
    const step = [0.001, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 30, 60, 120].find(s => (s * rate()) / per() >= 72) ?? 300;
    const digits = step >= 1 ? 0 : step >= 0.1 ? 1 : step >= 0.01 ? 2 : 3;
    ctx.fillStyle = color;
    ctx.font = `${12 * dpr}px ${font}`;
    ctx.textBaseline = "middle";
    for (let k = Math.ceil(from / rate() / step); k * step * rate() <= to; k++) {
      const time = k * step;
      const text = `${Math.floor(time / 60 + 1e-9)}:${(time % 60).toFixed(digits).padStart(digits ? 3 + digits : 2, "0")}`;
      const x = xOf(time * rate()) * dpr;
      if (x + ctx.measureText(text).width + 4 * dpr < canvas.width) ctx.fillText(text, x + 4 * dpr, (RULER * dpr) / 2);
    }
  }

  function place() {
    for (const [grip, pos, side] of [[start, stretch?.from, -1], [end, stretch?.to, 1]]) {
      const x = pos === undefined ? -1 : xOf(pos);
      grip.hidden = x < -0.5 || x > width() + 0.5;
      if (grip.hidden) continue;
      grip.style.left = `${x}px`;
      // Beside the stretch, so two handles that are close stay apart; at the rim of the picture inside it.
      grip.dataset.side = (side < 0 ? x < grip.offsetWidth : x > width() - grip.offsetWidth) ? String(-side) : String(side);
      describe(grip, pos);
    }
    const flagAt = mark === null ? -1 : xOf(mark);
    flag.hidden = flagAt < -0.5 || flagAt > width() + 0.5;
    if (!flag.hidden) {
      flag.style.left = `${flagAt}px`;
      flag.dataset.side = flagAt > width() - flag.offsetWidth ? "-1" : "1";
      describe(flag, mark);
    }
    describe(canvas, cursor);
    const at = playing === null ? -1 : xOf(playing);
    head.hidden = at < 0 || at > width();
    head.style.transform = `translateX(${at}px)`;
  }
  function describe(slider, pos) {
    slider.ariaValueMin = "0";
    slider.ariaValueMax = String(Math.round((length() / rate()) * 1000));
    slider.ariaValueNow = String(Math.round((pos / rate()) * 1000));
    slider.ariaValueText = stamp(pos / rate());
  }

  function select(a, b, { quiet = false } = {}) {
    const [low, high] = [clamp(Math.min(a, b)), clamp(Math.max(a, b))];
    stretch = high > low ? { from: low, to: high } : null;
    cursor = low;
    draw();
    if (!quiet) onSelect();
  }

  // ---- Pointer ---------------------------------------------------------------------------
  const fingers = new Map();
  let drag = null;
  let pinch = null;
  const spread = () => { const [a, b] = [...fingers.values()]; const left = canvas.getBoundingClientRect().left; return { x: (a + b) / 2 - left, wide: Math.max(20, Math.abs(a - b)) }; };
  canvas.addEventListener("pointerdown", event => {
    if (event.button > 0) return;
    canvas.setPointerCapture(event.pointerId);
    fingers.set(event.pointerId, event.clientX);
    if (fingers.size === 2) { drag = null; pinch = { ...spread(), from, span: to - from }; return; }
    drag = { id: event.pointerId, x: event.clientX, at: event.shiftKey ? (stretch?.from ?? cursor) : posAt(event), moved: event.shiftKey };
  });
  canvas.addEventListener("pointermove", event => {
    if (!fingers.has(event.pointerId)) return;
    fingers.set(event.pointerId, event.clientX);
    if (pinch && fingers.size === 2) {
      const now = spread();
      const span = pinch.span * (pinch.wide / now.wide);
      setView(pinch.from + (pinch.x / width()) * pinch.span - (now.x / width()) * Math.min(length(), span), span);
      return;
    }
    if (drag?.id !== event.pointerId) return;
    if (!drag.moved && Math.abs(event.clientX - drag.x) < DRAG_PX) return;
    drag.moved = true;
    select(placed(drag.at), placed(posAt(event)));
  });
  const release = tap => event => {
    if (!fingers.delete(event.pointerId)) return;
    if (pinch) { if (!fingers.size) pinch = null; return; }
    if (drag?.id !== event.pointerId) return;
    if (tap && drag.moved) select(placed(drag.at), placed(posAt(event)));
    else if (tap) { const at = placed(posAt(event)); select(at, at); }
    drag = null;
  };
  canvas.addEventListener("pointerup", release(true));
  canvas.addEventListener("pointercancel", release(false));
  canvas.addEventListener("wheel", event => {
    const across = event.shiftKey ? event.deltaY || event.deltaX : event.deltaX;
    if (event.ctrlKey || event.metaKey) {
      event.preventDefault();
      zoom(Math.exp(event.deltaY * 0.01), event.clientX - canvas.getBoundingClientRect().left);
    } else if (zoomed() && (event.shiftKey || Math.abs(across) > Math.abs(event.deltaY))) {
      event.preventDefault();
      setView(from + across * per(), to - from);
    }
  }, { passive: false });

  for (const [grip, own, other] of [[start, "from", "to"], [end, "to", "from"]]) {
    let held = null;
    grip.addEventListener("pointerdown", event => {
      if (event.button > 0 || !stretch) return;
      grip.setPointerCapture(event.pointerId);
      held = { off: posAt(event) - stretch[own], rest: stretch[other] };
    });
    grip.addEventListener("pointermove", event => {
      if (!held) return;
      // A handle stops at the other one, so it never turns the stretch round under the finger.
      const pos = placed(posAt(event) - held.off);
      select(held.rest, own === "from" ? Math.min(pos, held.rest - 1) : Math.max(pos, held.rest + 1));
    });
    const drop = () => { held = null; };
    grip.addEventListener("pointerup", drop);
    grip.addEventListener("pointercancel", drop);
    grip.addEventListener("keydown", event => {
      const way = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1 }[event.key];
      if (!way || !stretch) return;
      event.preventDefault();
      const pos = stretch[own] + way * (event.shiftKey ? 10 : 1) * (rate() / 1000);
      select(stretch[other], own === "from" ? Math.min(pos, stretch.to - 1) : Math.max(pos, stretch.from + 1));
    });
  }
  {
    let held = null;
    const put = pos => { mark = pos; onMark(pos); draw(); };
    flag.addEventListener("pointerdown", event => {
      if (event.button > 0) return;
      flag.setPointerCapture(event.pointerId);
      held = posAt(event) - mark;
    });
    flag.addEventListener("pointermove", event => { if (held !== null) put(placed(posAt(event) - held)); });
    for (const type of ["pointerup", "pointercancel"]) flag.addEventListener(type, () => { held = null; });
    flag.addEventListener("keydown", event => {
      const way = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1 }[event.key];
      if (!way) return;
      event.preventDefault();
      put(clamp(mark + way * (event.shiftKey ? 10 : 1) * (rate() / 1000)));
    });
  }
  canvas.addEventListener("keydown", event => {
    const way = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (way) {
      event.preventDefault();
      const step = (way * (to - from)) / 100;
      if (event.shiftKey) select(stretch?.from ?? cursor, (stretch?.to ?? cursor) + step);
      else select(cursor + step, cursor + step);
    } else if (event.key === "+" || event.key === "-") { event.preventDefault(); zoom(event.key === "+" ? 0.5 : 2); }
  });

  let moving = null;
  map.addEventListener("pointerdown", event => {
    map.setPointerCapture(event.pointerId);
    const box = map.getBoundingClientRect();
    const at = pointer => ((pointer.clientX - box.left) / box.width) * length();
    const pos = at(event);
    moving = { at, off: pos >= from && pos <= to ? pos - from : (to - from) / 2 };
    setView(pos - moving.off, to - from);
  });
  map.addEventListener("pointermove", event => { if (moving) setView(moving.at(event) - moving.off, to - from); });
  for (const type of ["pointerup", "pointercancel"]) map.addEventListener(type, () => { moving = null; });

  new ResizeObserver(draw).observe(canvas);

  return {
    node,
    get stretch() { return stretch; },
    get cursor() { return cursor; },
    get zoomed() { return zoomed(); },
    /** Shows a sound; the view stays where it is unless it is a new one (`fresh`). */
    show(sound, grid, { fresh = false } = {}) {
      const span = to - from;
      const all = !zoomed();
      channels = sound;
      overview = overviewOf(sound);
      beats = grid;
      if (fresh || all) { from = 0; to = length(); } else setView(from, span);
      draw();
    },
    set beats(grid) { beats = grid; draw(); },
    set mark(pos) { mark = pos; draw(); },
    select,
    zoom,
    /** Moves the view so the stretch is in it, with room on both sides. */
    reveal() {
      if (!stretch || (stretch.from >= from && stretch.to <= to)) return;
      const span = Math.max(to - from, (stretch.to - stretch.from) * 1.2);
      setView((stretch.from + stretch.to - span) / 2, span);
    },
    /** Where the playback is, null when nothing plays. */
    play(pos) { playing = pos; place(); },
  };
}
