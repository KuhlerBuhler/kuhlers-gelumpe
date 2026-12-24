/** Drawing on the 128 x 64 pixels of the display: the start image (splash.mjs) and the pictures of an animation (animations.mjs). */
import { el } from "./fields.mjs";
import { t, tNodes } from "./i18n.mjs";
import { icon } from "./icons.mjs";
import { segmented, iconButton } from "./controls.mjs";
import { paint, piecePixels, loadImage, switchOf } from "./splash.mjs";
import { linePixels, rectPixels, fillPixels, scalePixels, cutPixels, flatten } from "../../src/pixel-draw.mjs";
import { SPLASH_W, SPLASH_H } from "../../src/splash-bmp.mjs";

const AREA = { width: SPLASH_W, height: SPLASH_H };
const SIZE = SPLASH_W * SPLASH_H;
const UNDO_STEPS = 100;
/** How far from a corner of the frame the pointer still takes it, in pixels of the screen. */
const GRIP = 20;
const LONGEST = 8 * SPLASH_W;

/** The picture files as images; one the browser cannot read is named in a toast and left out. */
export async function readPictures(files, toast) {
  const list = await Promise.all(files.map(async file => {
    const url = URL.createObjectURL(file);
    try {
      return await loadImage(url);
    } catch {
      toast(t("splash.notImage", { name: file.name }), "error");
      return null;
    } finally {
      URL.revokeObjectURL(url);
    }
  }));
  return list.filter(Boolean);
}

/** The size of `ratio` (width by height) that just fits into the board, or with `cover` just covers it. */
function fitted(ratio, cover = false) {
  const byWidth = ratio > SPLASH_W / SPLASH_H !== cover;
  return sized(byWidth ? SPLASH_W : SPLASH_H * ratio, ratio);
}
function sized(width, ratio) {
  const w = Math.min(width, LONGEST, LONGEST * ratio);
  return { width: Math.max(1, Math.round(w)), height: Math.max(1, Math.round(w / ratio)) };
}

/**
 * `node` holds the tools, the board and the settings of what is selected; their ids begin with `id`. The picture is a pile
 * of layers (flatten in src/pixel-draw.mjs): strokes, and pieces that can be taken again later, each an inserted picture or a
 * part cut out of the picture. A piece keeps its original, so making it small and large again loses nothing. `changed` runs
 * whenever the picture may be another one.
 */
export function pixelEditor({ id, toast, changed: onChange = () => {} }) {
  // Layers and pieces are never changed in place, so undo keeps the old lists; only the strokes on top grow within a step.
  let layers = [];
  let undone = [], done = [];
  let selected = null;   // { x, y, width, height } of a frame, or with `piece` the id of one
  let drag = null;
  let last = null;
  let settingOpen = false;
  let pieceIds = 0;

  const tool = segmented(`${id}-tool`, [
    ["pen", t("splash.anim.tool.pen"), "pencil"], ["eraser", t("splash.anim.tool.eraser"), "eraser"],
    ["line", t("draw.line"), "line"], ["rect", t("draw.rect"), "square"], ["fill", t("draw.fill"), "bucket"],
    ["select", t("draw.select"), "select"],
  ], t("splash.anim.tool"));
  const size = segmented(`${id}-brush`, ["1", "2", "4", "8"].map(n => [n, n]), t("draw.size"));
  const undo = iconButton(`${id}-undo`, "undo", t("draw.undo"));
  const redo = iconButton(`${id}-redo`, "redo", t("draw.redo"));
  const button = (name, text, onclick, glyph = null) => el("button", { type: "button", className: "btn", id: `${id}-${name}`, onclick }, [glyph ? icon(glyph) : null, text]);
  const files = el("input", { type: "file", id: `${id}-insert-file`, accept: "image/*", multiple: true, hidden: true });
  const board = el("canvas", { className: "cee-splash-preview cee-draw-board", id: `${id}-board`, width: SPLASH_W, height: SPLASH_H, tabIndex: 0 });
  board.setAttribute("role", "img");
  const frame = el("div", { className: "cee-draw-frame", id: `${id}-frame`, hidden: true }, Array.from({ length: 4 }, () => el("span")));

  const range = (name, key, min, max) => {
    const input = el("input", { type: "range", className: "ui-range", id: `${id}-${name}`, min, max });
    const out = el("output", { className: "ui-range-value", htmlFor: input.id });
    return {
      input,
      node: el("div", { className: "ui-field" }, [el("label", { className: "ui-field-label", htmlFor: input.id }, tNodes(key, { value: out })), input]),
      set(value) { input.value = value; window.ui?.syncRange?.(input); out.textContent = value; },
    };
  };
  const scale = range("piece-size", "draw.pieceSize", 5, 300);
  const threshold = range("piece-threshold", "splash.threshold", 1, 254);
  const dither = switchOf(`${id}-piece-dither`, t("splash.dither"));
  const see = switchOf(`${id}-piece-see`, t("draw.see"));
  const settings = el("div", { className: "cee-draw-piece", id: `${id}-piece`, hidden: true }, [
    scale.node, threshold.node, dither.node, see.node,
    el("div", { className: "actions" }, [
      button("piece-contain", t("splash.fit.contain"), () => fit(false)),
      button("piece-cover", t("splash.fit.cover"), () => fit(true)),
      button("piece-remove", t("common.remove"), removeSelected),
      button("piece-done", t("draw.done"), () => select(null)),
    ]),
  ]);
  const help = el("p", { className: "ui-field-help", id: `${id}-select-help`, textContent: t("draw.select.help"), hidden: true });

  // ---- layers and undo -------------------------------------------------------------------
  const pixels = () => flatten(layers, AREA);
  const pieceOf = s => (s?.piece ? layers.find(l => l.id === s.piece) : null) ?? null;
  function render() {
    paint(board, pixels());
    onChange();
    undo.disabled = !done.length;
    redo.disabled = !undone.length;
    const piece = pieceOf(selected);
    const box = piece ?? selected;
    frame.hidden = !box;
    if (box) {
      const place = { left: box.x / SPLASH_W, top: box.y / SPLASH_H, width: box.width / SPLASH_W, height: box.height / SPLASH_H };
      for (const [k, v] of Object.entries(place)) frame.style[k] = `${v * 100}%`;
    }
    settings.hidden = !box || drag?.kind === "frame";
    help.hidden = tool.value() !== "select" || !!box;
    if (!box) return;
    scale.set(piece ? Math.round(piece.width * 100 / piece.natural) : 100);
    threshold.node.hidden = dither.node.hidden = !piece?.picture;
    if (piece?.picture) { threshold.set(piece.threshold); dither.input.checked = piece.dither; }
    see.input.checked = !!piece?.see;
  }
  /** Keeps the state before a change, for undo. */
  function step() {
    done.push(layers);
    if (done.length > UNDO_STEPS) done.shift();
    undone = [];
  }
  function travel(from, to) {
    if (!from.length || drag) return;
    to.push(layers);
    layers = from.pop();
    if (!pieceOf(selected)) selected = null;
    settingOpen = false;
    render();
  }
  /** The strokes on top, as a copy of its own for the step that has just begun. */
  function strokes() {
    const top = layers.at(-1);
    const drawn = top?.drawn ? Int8Array.from(top.drawn) : new Int8Array(SIZE).fill(-1);
    layers = [...(top?.drawn ? layers.slice(0, -1) : layers), { drawn }];
    return drawn;
  }
  const put = (drawn, list, on) => { for (const i of list) drawn[i] = on; };

  // ---- pieces ----------------------------------------------------------------------------
  const cut = piece => ({
    ...piece,
    pixels: piece.picture ? piecePixels(piece.picture, piece) : scalePixels(piece.bits, piece.from, piece),
  });
  /** Puts `change` into the selected piece; its pixels are cut anew when their number or a setting of them changes. */
  function change(changed) {
    const now = pieceOf(selected);
    const next = { ...now, ...changed };
    const same = ["width", "height", "threshold", "dither"].every(k => next[k] === now[k]);
    layers = layers.map(l => (l === now ? (same ? next : cut(next)) : l));
  }
  /** The selected piece; a frame is cut out of the picture first and leaves the board empty there. The step must have begun. */
  function lift() {
    if (selected.piece) return;
    const all = pixels();
    const { x, y, width, height } = selected;
    const drawn = Int8Array.from(all);
    for (let row = y; row < y + height; row++) drawn.fill(0, row * SPLASH_W + x, row * SPLASH_W + x + width);
    const bits = cutPixels(all, selected, AREA);
    const piece = cut({ id: ++pieceIds, x, y, width, height, natural: width, bits, from: { width, height }, invert: false, see: false });
    layers = [{ drawn }, piece];
    selected = { piece: piece.id };
  }
  function edit(changed) {
    if (!selected) return;
    step();
    lift();
    change(typeof changed === "function" ? changed(pieceOf(selected)) : changed);
    render();
  }
  function select(next) { selected = next; render(); }
  function removeSelected() {
    if (!selected) return;
    step();
    lift();
    layers = layers.filter(l => l !== pieceOf(selected));
    select(null);
  }
  const ratioOf = piece => (piece.picture ? piece.picture.width / piece.picture.height : piece.from.width / piece.from.height);
  const centered = (piece, to) => ({ ...to, x: Math.round(piece.x + (piece.width - to.width) / 2), y: Math.round(piece.y + (piece.height - to.height) / 2) });
  const fit = cover => edit(piece => {
    const to = fitted(ratioOf(piece), cover);
    return { ...to, x: Math.round((SPLASH_W - to.width) / 2), y: Math.round((SPLASH_H - to.height) / 2) };
  });
  /** Lays pictures on the board, the last one selected. The first on an empty board fills it, others come at half that size. */
  function insert(pictures) {
    if (!pictures.length) return;
    step();
    pictures.forEach((picture, i) => {
      const ratio = picture.width / picture.height;
      const full = fitted(ratio);
      const to = pixels().includes(1) ? sized(full.width / 2, ratio) : full;
      const piece = cut({
        id: ++pieceIds, picture, natural: full.width, threshold: 128, dither: false, invert: false, see: false,
        ...to, x: Math.round((SPLASH_W - to.width) / 2) + 4 * i, y: Math.round((SPLASH_H - to.height) / 2) + 4 * i,
      });
      layers = [...layers, piece];
      selected = { piece: piece.id };
    });
    pick("select");
    render();
    board.focus({ preventScroll: true });
  }
  const pick = value => { tool.inputs.find(i => i.value === value).checked = true; };

  // A slider or its arrow keys make one step until the value is settled.
  const slide = (input, changed) => {
    input.addEventListener("input", () => {
      if (!selected) return;
      if (!settingOpen) { step(); settingOpen = true; }
      lift();
      change(changed(pieceOf(selected), Number(input.value)));
      render();
    });
    input.addEventListener("change", () => { settingOpen = false; });
  };
  slide(scale.input, (piece, value) => centered(piece, sized(piece.natural * value / 100, ratioOf(piece))));
  slide(threshold.input, (_, value) => ({ threshold: value }));
  dither.input.addEventListener("change", () => edit({ dither: dither.input.checked }));
  see.input.addEventListener("change", () => edit({ see: see.input.checked }));

  // ---- the pointer -----------------------------------------------------------------------
  const inner = () => {
    const r = board.getBoundingClientRect();
    const edge = parseFloat(getComputedStyle(board).borderLeftWidth) || 0;
    return { left: r.left + edge, top: r.top + edge, width: r.width - 2 * edge, height: r.height - 2 * edge };
  };
  const exact = e => { const r = inner(); return [(e.clientX - r.left) * SPLASH_W / r.width, (e.clientY - r.top) * SPLASH_H / r.height]; };
  const at = e => exact(e).map(Math.floor);

  /** The corner of the frame under the pointer as [right, bottom], or null. A small frame keeps its middle for moving. */
  function corner(e, box) {
    const [x, y] = exact(e);
    const grip = GRIP * SPLASH_W / inner().width;
    const near = (value, from, length) => {
      const reach = Math.min(grip, length / 3);
      if (value > from - grip && value < from + reach) return 0;
      return value > from + length - reach && value < from + length + grip ? 1 : null;
    };
    const hit = [near(x, box.x, box.width), near(y, box.y, box.height)];
    return hit.includes(null) ? null : hit;
  }
  const inside = ([x, y], box) => x >= box.x && y >= box.y && x < box.x + box.width && y < box.y + box.height;

  function take(e) {
    const from = at(e);
    const box = pieceOf(selected) ?? selected;
    const grabbed = box && corner(e, box);
    if (grabbed || (box && inside(from, box))) drag = { kind: grabbed ? "resize" : "move", from, grabbed, box, moved: false };
    else { drag = { kind: "frame", from }; selected = null; }
    render();
  }
  function pull(e) {
    const to = at(e);
    if (drag.kind === "frame") {
      const clamp = (v, max) => Math.max(0, Math.min(max - 1, v));
      const [ax, ay, bx, by] = [clamp(drag.from[0], SPLASH_W), clamp(drag.from[1], SPLASH_H), clamp(to[0], SPLASH_W), clamp(to[1], SPLASH_H)];
      selected = ax === bx && ay === by ? null : { x: Math.min(ax, bx), y: Math.min(ay, by), width: Math.abs(ax - bx) + 1, height: Math.abs(ay - by) + 1 };
      render();
      return;
    }
    if (!drag.moved) {
      if (to[0] === drag.from[0] && to[1] === drag.from[1]) return;
      drag.moved = true;
      step();
      lift();
    }
    const { box, from, grabbed } = drag;
    if (drag.kind === "move") change({ x: box.x + to[0] - from[0], y: box.y + to[1] - from[1] });
    else {
      // The opposite corner stays, the shape too.
      const grow = Math.max((to[0] - from[0]) * (grabbed[0] ? 1 : -1) / box.width, (to[1] - from[1]) * (grabbed[1] ? 1 : -1) / box.height);
      const next = sized(Math.max(2, box.width * (1 + grow)), ratioOf(pieceOf(selected)));
      change({ ...next, x: grabbed[0] ? box.x : box.x + box.width - next.width, y: grabbed[1] ? box.y : box.y + box.height - next.height });
    }
    render();
  }
  /** A click with the selection tool: the inserted picture there, the topmost first, else everything. */
  function choose(point) {
    const piece = layers.findLast(l => l.id && inside(point, l));
    select(piece ? { piece: piece.id } : { x: 0, y: 0, ...AREA });
  }

  /** A click into what is selected: another piece on top of it, or it lets go of a frame. */
  function again(point) {
    const piece = layers.findLast(l => l.id && inside(point, l));
    select(piece ? { piece: piece.id } : null);
  }

  function draw(to) {
    const kind = tool.value();
    const thick = Number(size.value());
    if (kind === "pen" || kind === "eraser") put(drag.drawn, linePixels(last ?? to, to, thick, AREA), kind === "pen" ? 1 : 0);
    else {
      // A shape follows the pointer: it is drawn anew over the strokes before it.
      drag.drawn.set(drag.before);
      put(drag.drawn, (kind === "line" ? linePixels : rectPixels)(drag.from, to, thick, AREA), 1);
    }
    last = to;
    render();
  }
  board.addEventListener("pointerdown", e => {
    if (drag || e.button) return;
    e.preventDefault();
    board.focus({ preventScroll: true });
    const to = at(e);
    if (tool.value() === "fill") {
      const now = pixels();
      const list = fillPixels(now, to, AREA);
      if (!list.size) return;
      step();
      put(strokes(), list, now[list.values().next().value] ^ 1);
      render();
      return;
    }
    board.setPointerCapture?.(e.pointerId);
    if (tool.value() === "select") { take(e); return; }
    step();
    const drawn = strokes();
    drag = { kind: "draw", from: to, drawn, before: Int8Array.from(drawn) };
    last = null;
    draw(to);
  });
  board.addEventListener("pointermove", e => {
    if (!drag) {
      const box = tool.value() === "select" ? pieceOf(selected) ?? selected : null;
      const grabbed = box && corner(e, box);
      board.style.cursor = grabbed ? (grabbed[0] === grabbed[1] ? "nwse-resize" : "nesw-resize") : box && inside(at(e), box) ? "move" : "";
      return;
    }
    if (!e.buttons) return;
    if (drag.kind === "draw") draw(at(e)); else pull(e);
  });
  function letGo() {
    const was = drag;
    drag = null;
    last = null;
    if (was?.kind === "frame" && !selected) choose(was.from);
    else if (was?.kind === "move" && !was.moved && selected) again(was.from);
    else if (was) render();
  }
  for (const end of ["pointerup", "pointercancel", "lostpointercapture"]) board.addEventListener(end, letGo);

  // ---- buttons, files --------------------------------------------------------------------
  undo.addEventListener("click", () => travel(done, undone));
  redo.addEventListener("click", () => travel(undone, done));
  for (const input of tool.inputs) input.addEventListener("change", () => select(null));
  const invert = button("flip", t("splash.invert"), () => {
    if (selected) { edit(piece => ({ invert: !piece.invert })); return; }
    step();
    layers = [{ drawn: Int8Array.from(pixels(), v => v ^ 1) }];
    render();
  });
  const clear = button("clear", t("splash.anim.reset"), () => { step(); layers = []; select(null); });
  const insertFiles = async list => insert(await readPictures(list, toast));
  files.addEventListener("change", () => { void insertFiles([...files.files]).finally(() => { files.value = ""; }); });
  const stage = el("div", { className: "cee-draw-stage" }, [board, frame]);
  stage.addEventListener("dragover", e => e.preventDefault());
  stage.addEventListener("drop", e => { e.preventDefault(); void insertFiles([...e.dataTransfer?.files ?? []]); });
  document.addEventListener("paste", e => {
    const list = [...e.clipboardData?.files ?? []].filter(f => f.type.startsWith("image/"));
    if (!list.length || !node.getClientRects().length) return;
    e.preventDefault();
    void insertFiles(list);
  });

  const node = el("div", { className: "cee-draw", id: `${id}-draw` }, [
    el("div", { className: "cee-draw-tools" }, [
      tool.node, size.node, el("div", { className: "cee-draw-undo" }, [undo, redo]),
      el("div", { className: "actions" }, [button("insert", t("draw.picture"), () => files.click(), "image"), invert, clear]),
      files,
    ]),
    stage,
    help,
    settings,
  ]);

  const ARROWS = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
  return {
    node,
    /** The box the board lies in. */
    stage,
    pixels,
    insert,
    /** Begins anew with `picture` (0 or 1 per pixel, none: an empty board), the pen chosen, nothing to undo. */
    open(picture = null, label = "") {
      layers = picture ? [{ drawn: Int8Array.from(picture) }] : [];
      done = [];
      undone = [];
      drag = null;
      selected = null;
      pick("pen");
      size.inputs[0].checked = true;
      if (label) board.setAttribute("aria-label", label);
      render();
    },
    /** Ctrl+Z or Cmd+Z, with Shift the way back; on the board the arrows move what is selected, Delete takes it away, Escape and Enter let go of it. */
    key(e) {
      if (e.altKey) return;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
        if (e.shiftKey) travel(undone, done); else travel(done, undone);
      } else if (e.target !== board || !selected || e.ctrlKey || e.metaKey) return;
      else if (ARROWS[e.key]) edit(piece => ({ x: piece.x + ARROWS[e.key][0], y: piece.y + ARROWS[e.key][1] }));
      else if (e.key === "Delete" || e.key === "Backspace") removeSelected();
      else if (e.key === "Escape" || e.key === "Enter") select(null);
      else return;
      e.preventDefault();
    },
  };
}
