/** Drawing on the 128 x 64 pixels of the display: the start image (splash.mjs) and one picture of an animation (loading-anim.mjs). */
import { el } from "./fields.mjs";
import { t } from "./i18n.mjs";
import { segmented, iconButton } from "./controls.mjs";
import { paint } from "./splash.mjs";
import { linePixels, rectPixels, fillPixels } from "../../src/pixel-draw.mjs";
import { SPLASH_W, SPLASH_H } from "../../src/splash-bmp.mjs";

const AREA = { width: SPLASH_W, height: SPLASH_H };
const SIZE = SPLASH_W * SPLASH_H;
const UNDO_STEPS = 100;

/**
 * `node` holds the tools and the board, their ids begin with `id`. What is drawn lies over a base picture, so the base can
 * still change (another threshold of an imported photo) without taking the strokes away. `onChange()` runs after every change.
 */
export function pixelEditor({ id, onChange = () => {} }) {
  let base = new Uint8Array(SIZE);
  // Per pixel: 0 or 1 as drawn, -1 where the base shows.
  let state = { drawn: new Int8Array(SIZE).fill(-1), inverted: false };
  let undone = [], done = [];
  let start = null;
  let last = null;

  const tool = segmented(`${id}-tool`, [
    ["pen", t("splash.anim.tool.pen"), "pencil"], ["eraser", t("splash.anim.tool.eraser"), "eraser"],
    ["line", t("draw.line"), "line"], ["rect", t("draw.rect"), "square"], ["fill", t("draw.fill"), "bucket"],
  ], t("splash.anim.tool"));
  const size = segmented(`${id}-brush`, ["1", "2", "4", "8"].map(n => [n, n]), t("draw.size"));
  const undo = iconButton(`${id}-undo`, "undo", t("draw.undo"));
  const redo = iconButton(`${id}-redo`, "redo", t("draw.redo"));
  const invert = el("button", { type: "button", className: "btn", id: `${id}-flip`, textContent: t("splash.invert") });
  const clear = el("button", { type: "button", className: "btn", id: `${id}-clear`, textContent: t("splash.anim.reset") });
  const board = el("canvas", { className: "cee-splash-preview cee-draw-board", id: `${id}-board`, width: SPLASH_W, height: SPLASH_H });
  board.setAttribute("role", "img");

  const pixels = () => Uint8Array.from(state.drawn, (v, i) => (v < 0 ? base[i] : v) ^ (state.inverted ? 1 : 0));
  function render() {
    paint(board, pixels());
    undo.disabled = !done.length;
    redo.disabled = !undone.length;
    onChange();
  }
  /** Keeps the state before a change, for undo; the change then works on a copy. */
  function step() {
    done.push(state);
    if (done.length > UNDO_STEPS) done.shift();
    undone = [];
    state = { ...state, drawn: Int8Array.from(state.drawn) };
  }
  const put = (list, on) => { for (const i of list) state.drawn[i] = on ^ (state.inverted ? 1 : 0); };
  const travel = (from, to) => { if (from.length && !start) { to.push(state); state = from.pop(); render(); } };

  const at = e => {
    const r = board.getBoundingClientRect();
    const edge = parseFloat(getComputedStyle(board).borderLeftWidth) || 0;
    return [Math.floor((e.clientX - r.left - edge) * SPLASH_W / (r.width - 2 * edge)), Math.floor((e.clientY - r.top - edge) * SPLASH_H / (r.height - 2 * edge))];
  };
  function draw(to) {
    const kind = tool.value();
    const thick = Number(size.value());
    if (kind === "pen" || kind === "eraser") put(linePixels(last ?? to, to, thick, AREA), kind === "pen" ? 1 : 0);
    else {
      // A shape follows the pointer: it is drawn anew over the state before it.
      state.drawn.set(done.at(-1).drawn);
      put((kind === "line" ? linePixels : rectPixels)(start, to, thick, AREA), 1);
    }
    last = to;
    render();
  }
  board.addEventListener("pointerdown", e => {
    if (start || e.button) return;
    e.preventDefault();
    const to = at(e);
    if (tool.value() === "fill") {
      const now = pixels();
      const list = fillPixels(now, to, AREA);
      if (!list.size) return;
      step();
      put(list, now[list.values().next().value] ^ 1);
      render();
      return;
    }
    board.setPointerCapture?.(e.pointerId);
    step();
    start = to;
    last = null;
    draw(to);
  });
  board.addEventListener("pointermove", e => { if (start && e.buttons) draw(at(e)); });
  const lift = () => { start = null; last = null; };
  for (const end of ["pointerup", "pointercancel", "lostpointercapture"]) board.addEventListener(end, lift);

  undo.addEventListener("click", () => travel(done, undone));
  redo.addEventListener("click", () => travel(undone, done));
  invert.addEventListener("click", () => { step(); state.inverted = !state.inverted; render(); });
  clear.addEventListener("click", () => { step(); state.drawn.fill(0); state.inverted = false; render(); });

  const node = el("div", { className: "cee-draw", id: `${id}-draw` }, [
    el("div", { className: "cee-draw-tools" }, [
      tool.node, size.node, el("div", { className: "cee-draw-undo" }, [undo, redo]), el("div", { className: "actions" }, [invert, clear]),
    ]),
    board,
  ]);
  return {
    node,
    pixels,
    /** True while the base picture shows somewhere, so changing it changes something. */
    showsBase: () => state.drawn.includes(-1),
    /** Begins anew with `picture` (0 or 1 per pixel, none: an empty board), first tool chosen, nothing to undo. */
    open(picture = null, label = "") {
      base = picture ?? new Uint8Array(SIZE);
      state = { drawn: new Int8Array(SIZE).fill(-1), inverted: false };
      done = [];
      undone = [];
      lift();
      tool.inputs[0].checked = true;
      size.inputs[0].checked = true;
      if (label) board.setAttribute("aria-label", label);
      render();
    },
    /** Another base picture under the same strokes. */
    setBase(picture) { base = picture; render(); },
    /** Ctrl+Z, Cmd+Z and with Shift the way back; true when the key was one of them. */
    key(e) {
      if (!(e.ctrlKey || e.metaKey) || e.altKey || e.key.toLowerCase() !== "z") return false;
      e.preventDefault();
      if (e.shiftKey) travel(undone, done); else travel(done, undone);
      return true;
    },
  };
}
