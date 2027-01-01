/** Drawing on the 128 x 64 pixels of the display: the start image (splash.mjs) and the pictures of an animation (animations.mjs). */
import { el } from "./fields.mjs";
import { text as messageText } from "../../src/text.mjs";
import { t, tNodes } from "./i18n.mjs";
import { icon } from "./icons.mjs";
import { segmented, iconButton, symbolButton } from "./controls.mjs";
import { paint, piecePixels, loadImage, switchOf } from "./splash.mjs";
import { pixelText } from "../../src/pixel-text.mjs";
import { linePixels, rectPixels, fillPixels, scalePixels, cutPixels, flatten } from "../../src/pixel-draw.mjs";
import { SPLASH_W, SPLASH_H } from "../../src/splash-bmp.mjs";

const AREA = { width: SPLASH_W, height: SPLASH_H };
const SIZE = SPLASH_W * SPLASH_H;
const UNDO_STEPS = 100;
/** How far from a corner of the frame the pointer still takes it, in pixels of the screen. */
const GRIP = 20;
const LONGEST = 8 * SPLASH_W;
const ZOOM_MAX = 8, ZOOM_STEP = 4;
const TEXT_MAX = 40;
/** The smooth font for text, and its line as parts of the font size. */
const face = size => `700 ${size}px "IBM Plex Sans", sans-serif`;
const LINE = 1.3, BASELINE = 1.03;

/** What was cut or copied last, for every board of the app: `piece`, and the picture it still stands in as `home`. */
let clipboard = null;
const pasteButtons = [];

/** The picture files as images; one the browser cannot read is named in a toast and left out. */
export async function readPictures(files, toast) {
  const list = await Promise.all(files.map(async file => {
    const url = URL.createObjectURL(file);
    try {
      return await loadImage(url);
    } catch {
      toast(messageText("splash.notImage", { name: file.name }), "error");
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

/** What a text piece is made of: whole pixels in the pixel font, else `from` as the shape of the line in the smooth one. */
function lettered(text, font) {
  const drawn = font === "pixel" ? pixelText(text) : null;
  if (drawn) return { text, font, bits: drawn.bits, from: { width: drawn.width, height: drawn.height }, natural: 2 * drawn.width };
  const g = el("canvas").getContext("2d");
  g.font = face(100);
  const width = Math.max(1, g.measureText(text).width);
  return { text, font: "smooth", bits: null, from: { width, height: 100 * LINE }, natural: width * 16 / (100 * LINE) };
}
function textPicture({ text, width, height }) {
  const picture = el("canvas", { width, height });
  const g = picture.getContext("2d");
  g.fillStyle = "white";
  g.fillRect(0, 0, width, height);
  g.fillStyle = "black";
  g.font = face(height / LINE);
  g.fillText(text, 0, height * BASELINE / LINE, width);
  return picture;
}

/**
 * `node` holds the tools, the board and the settings of what is selected; their ids begin with `id`. The picture is a pile
 * of layers (flatten in src/pixel-draw.mjs): strokes, and pieces that can be taken again later, each an inserted picture, a
 * text or a part cut out of the picture. A piece keeps its original, so making it small and large again loses nothing. `changed` runs
 * whenever the picture may be another one.
 */
export function pixelEditor({ id, toast, changed: onChange = () => {} }) {
  // Layers and pieces are never changed in place, so undo keeps the old lists; only the strokes on top grow within a step.
  let layers = [];
  let undone = [], done = [];
  let selected = null;   // { x, y, width, height } of a frame, or with `piece` the id of one
  let drag = null;
  let before = null;      // what takeBack brings back
  const fingers = new Map();
  let pinch = null;
  let view = { zoom: 1, x: 0, y: 0 };   // x and y: how far the board is pushed out to the left and top, in stages
  let last = null;
  let settingOpen = false;
  let pieceIds = 0;
  let spot = null;  // where the next text begins, its middle line; none: the middle of the board
  let opened = 0;   // counts the pictures opened, to know the one a copy was made in

  const tool = segmented(`${id}-tool`, [
    ["pen", t("splash.anim.tool.pen"), "pencil"], ["eraser", t("splash.anim.tool.eraser"), "eraser"],
    ["line", t("draw.line"), "line"], ["rect", t("draw.rect"), "square"], ["fill", t("draw.fill"), "bucket"],
    ["text", t("draw.text"), "type"], ["select", t("draw.select"), "select"],
  ], t("splash.anim.tool"));
  tool.node.classList.add("cee-draw-kinds");
  const size = segmented(`${id}-brush`, ["1", "2", "4", "8"].map(n => [n, n]), t("draw.size"));
  const undo = iconButton(`${id}-undo`, "undo", t("draw.undo"));
  const redo = iconButton(`${id}-redo`, "redo", t("draw.redo"));
  const zoomer = iconButton(`${id}-zoom`, "zoomIn", t("draw.zoomIn"));
  const cutOut = iconButton(`${id}-cut`, "scissors", t("draw.cut"));
  const copy = iconButton(`${id}-copy-part`, "copy", t("draw.copy"));
  const paste = iconButton(`${id}-paste`, "clipboard", t("draw.paste"));
  paste.hidden = !clipboard;
  pasteButtons.push(paste);
  const button = (name, textContent, onclick) => el("button", { type: "button", className: "btn", id: `${id}-${name}`, textContent, onclick });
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
  const words = el("input", { type: "text", id: `${id}-text`, maxLength: TEXT_MAX, autocomplete: "off", spellcheck: false, enterKeyHint: "done" });
  const wordsNode = el("div", { className: "ui-field" }, [el("label", { className: "ui-field-label", htmlFor: words.id, textContent: t("draw.text.label") }), el("div", { className: "ui-input" }, [words])]);
  const font = segmented(`${id}-font`, [["pixel", t("draw.text.pixel")], ["smooth", t("draw.text.smooth")]], t("draw.text.font"));
  const fontNode = el("div", { className: "ui-field cee-draw-font" }, [el("span", { className: "ui-field-label", textContent: t("draw.text.font") }), font.node]);
  const fits = [button("piece-contain", t("splash.fit.contain"), () => fit(false)), button("piece-cover", t("splash.fit.cover"), () => fit(true))];
  const settings = el("div", { className: "cee-draw-piece", id: `${id}-piece`, hidden: true }, [
    wordsNode, fontNode, scale.node, threshold.node, dither.node, see.node,
    el("div", { className: "actions" }, [
      ...fits,
      button("piece-remove", t("common.remove"), removeSelected),
      button("piece-done", t("draw.done"), () => { if (tool.value() === "text") pick("select"); select(null); }),
    ]),
  ]);
  const help = el("p", { className: "ui-field-help", id: `${id}-select-help`, textContent: t("draw.select.help"), hidden: true });

  // ---- layers and undo -------------------------------------------------------------------
  const pixels = () => flatten(layers, AREA);
  const pieceOf = s => (s?.piece ? layers.find(l => l.id === s.piece) : null) ?? null;
  function render() {
    paint(board, pixels());
    // A stroke counts once the finger is up: until then a second one may take it back.
    if (!drag) onChange();
    undo.disabled = !done.length;
    redo.disabled = !undone.length;
    const piece = pieceOf(selected);
    const box = piece ?? selected;
    frame.hidden = !box;
    if (box) {
      const place = { left: box.x / SPLASH_W, top: box.y / SPLASH_H, width: box.width / SPLASH_W, height: box.height / SPLASH_H };
      for (const [k, v] of Object.entries(place)) frame.style[k] = `${v * 100}%`;
    }
    const writing = tool.value() === "text";
    settings.hidden = !(box || writing) || drag?.kind === "frame";
    const selecting = tool.value() === "select";
    help.hidden = !selecting || !!box;
    for (const b of [cutOut, copy]) { b.hidden = !selecting && !box; b.disabled = !box; }
    wordsNode.hidden = fontNode.hidden = !(writing && !box) && !piece?.text;
    if (words.value !== (piece?.text ?? "")) words.value = piece?.text ?? "";
    if (piece?.text) choice(font, piece.font);
    size.node.hidden = !["pen", "eraser", "line", "rect"].includes(tool.value());
    for (const part of [scale.node, threshold.node, dither.node, settings.lastChild]) part.hidden = !box;
    for (const part of [see.node, ...fits]) part.hidden = !box || !!piece?.text;
    if (!box) return;
    const whole = !!piece?.text && !!piece.bits;
    Object.assign(scale.input, whole ? { min: 50, max: 400, step: 50 } : { min: 5, max: 300, step: 1 });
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
    pixels: piece.picture ? piecePixels(piece.picture, piece)
      : piece.bits ? scalePixels(piece.bits, piece.from, piece)
        : piecePixels(textPicture(piece), { width: piece.width, height: piece.height, threshold: 128, dither: false }),
  });
  /** Puts `change` into the selected piece; its pixels are cut anew when their number or a setting of them changes. */
  function change(changed) {
    const now = pieceOf(selected);
    const next = { ...now, ...changed };
    const same = ["width", "height", "threshold", "dither"].every(k => next[k] === now[k]);
    layers = layers.map(l => (l === now ? (same ? next : cut(next)) : l));
  }
  /** What is in the frame, as a piece of its own. */
  function framed() {
    const { x, y, width, height } = selected;
    return cut({ id: ++pieceIds, x, y, width, height, natural: width, bits: cutPixels(pixels(), selected, AREA), from: { width, height }, invert: false, see: false });
  }
  /** The selected piece; a frame is cut out of the picture first and leaves the board empty there. The step must have begun. */
  function lift() {
    if (selected.piece) return;
    const { x, y, width, height } = selected;
    const piece = framed();
    const drawn = Int8Array.from(pixels());
    for (let row = y; row < y + height; row++) drawn.fill(0, row * SPLASH_W + x, row * SPLASH_W + x + width);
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
  /** The size of a piece `width` wide. Text in the pixel font only grows in whole steps, so that its lines stay even. */
  function shaped(piece, width, round = Math.round) {
    if (!piece.text || !piece.bits) return sized(width, ratioOf(piece));
    const times = Math.max(1, Math.min(8, round(width / piece.from.width)));
    return { width: times * piece.from.width, height: times * piece.from.height };
  }
  const centered = (piece, to) => ({ ...to, x: Math.round(piece.x + (piece.width - to.width) / 2), y: Math.round(piece.y + (piece.height - to.height) / 2) });
  const fit = cover => edit(piece => {
    const to = shaped(piece, fitted(ratioOf(piece), cover).width, cover ? Math.ceil : Math.floor);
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
  const choice = (control, value) => { control.inputs.find(i => i.value === value).checked = true; };
  const pick = value => choice(tool, value);

  // ---- cut, copy, paste ------------------------------------------------------------------
  function pickUp(out) {
    clipboard = { piece: pieceOf(selected) ?? framed(), home: out ? null : opened };
    for (const b of pasteButtons) b.hidden = false;
    if (out) removeSelected();
  }
  /** Lands where it was taken, in another picture too; beside it while the original is still there. */
  function putIn() {
    if (!clipboard) return;
    const beside = clipboard.home === opened ? 4 : 0;
    const piece = { ...clipboard.piece, id: ++pieceIds, x: clipboard.piece.x + beside, y: clipboard.piece.y + beside };
    clipboard = { piece, home: opened };
    step();
    layers = [...layers, piece];
    pick("select");
    select({ piece: piece.id });
  }

  // ---- text ------------------------------------------------------------------------------
  /** The selected text piece says `text`; without one it comes to the `spot`, light on a dark picture, and an empty one goes. */
  function letter(text) {
    const now = pieceOf(selected);
    if (!text.trim()) {
      if (now) spot = { x: now.x, y: now.y + now.height / 2 };
      pick("text");
      layers = layers.filter(l => l !== now);
      select(null);
      return;
    }
    const made = lettered(text, font.value());
    let to = shaped(made, now ? now.height * ratioOf(made) : made.natural);
    if (to.width > SPLASH_W) to = shaped(made, SPLASH_W, Math.floor);
    const from = now ?? { id: ++pieceIds, invert: pixels().reduce((n, p) => n + p, 0) * 2 > SIZE, see: false, x: 0, y: 0, ...AREA, tapped: !!spot };
    const place = centered(from, to);
    if (from.tapped) {
      if (!now) place.y = Math.round(spot.y - to.height / 2);
      place.x = Math.max(0, Math.min(SPLASH_W - to.width, now ? now.x : spot.x));
    }
    spot = null;
    const next = cut({ ...from, ...made, ...place });
    layers = now ? layers.map(l => (l === now ? next : l)) : [...layers, next];
    select({ piece: next.id });
  }
  function write() {
    if (!settingOpen) { step(); settingOpen = true; }
    const text = words.value;
    letter(text);
    // Letters outside the part of the font the page has shown so far are loaded first.
    if (font.value() === "smooth" && text.trim() && !document.fonts.check(face(16), text)) {
      document.fonts.load(face(16), text).then(() => { if (pieceOf(selected)?.text === text) letter(text); }, () => {});
    }
  }
  /** Into the text field; the page moves no further than needed, so that the board stays in view. */
  function askText() {
    words.focus({ preventScroll: true });
    wordsNode.scrollIntoView({ block: "nearest" });
  }
  words.addEventListener("input", write);
  words.addEventListener("change", () => { settingOpen = false; });
  words.addEventListener("keydown", e => { if (e.key === "Enter") words.blur(); });
  for (const input of font.inputs) input.addEventListener("change", () => { if (pieceOf(selected)?.text) { write(); settingOpen = false; } });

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
  slide(scale.input, (piece, value) => centered(piece, shaped(piece, piece.natural * value / 100)));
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
    if (tool.value() === "text" && !grabbed && !(box && inside(from, box))) {
      const line = layers.findLast(l => l.text && inside(from, l));
      selected = line ? { piece: line.id } : null;
      spot = line ? null : { x: from[0], y: from[1] };
      drag = line ? { kind: "move", from, grabbed: null, box: line, moved: false } : { kind: "tap" };
    } else if (grabbed || (box && inside(from, box))) drag = { kind: grabbed ? "resize" : "move", from, grabbed, box, moved: false };
    else { drag = { kind: "frame", from }; selected = null; }
    render();
  }
  function pull(e) {
    if (drag.kind === "tap") return;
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
      const next = shaped(pieceOf(selected), Math.max(2, box.width * (1 + grow)));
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
  function pour(at) {
    const now = pixels();
    const list = fillPixels(now, at, AREA);
    if (!list.size) return;
    step();
    put(strokes(), list, now[list.values().next().value] ^ 1);
    render();
  }
  board.addEventListener("pointerdown", e => {
    if (e.pointerType === "touch") {
      fingers.set(e.pointerId, e);
      if (fingers.size === 2) { takeBack(); beginPinch(); }
      if (pinch) { e.preventDefault(); return; }
    }
    if (drag || e.button) return;
    e.preventDefault();
    board.focus({ preventScroll: true });
    const to = at(e);
    board.setPointerCapture?.(e.pointerId);
    before = { layers, done: [...done], undone, selected, spot };
    if (tool.value() === "fill") { drag = { kind: "fill", from: to }; return; }
    if (tool.value() === "select" || tool.value() === "text") { take(e); return; }
    step();
    const drawn = strokes();
    drag = { kind: "draw", from: to, drawn, before: Int8Array.from(drawn) };
    last = null;
    draw(to);
  });
  board.addEventListener("pointermove", e => {
    if (fingers.has(e.pointerId)) fingers.set(e.pointerId, e);
    if (pinch) { spread(); return; }
    if (!drag) {
      const box = ["select", "text"].includes(tool.value()) ? pieceOf(selected) ?? selected : null;
      const grabbed = box && corner(e, box);
      board.style.cursor = grabbed ? (grabbed[0] === grabbed[1] ? "nwse-resize" : "nesw-resize") : box && inside(at(e), box) ? "move" : "";
      return;
    }
    if (!e.buttons) return;
    if (drag.kind === "draw") draw(at(e)); else if (drag.kind !== "fill") pull(e);
  });
  function letGo() {
    const was = drag;
    drag = null;
    last = null;
    if (was?.kind === "fill") pour(was.from);
    else if (was && tool.value() === "text" && !was.moved) { render(); askText(); }
    else if (was?.kind === "frame" && !selected) choose(was.from);
    else if (was?.kind === "move" && !was.moved && selected) again(was.from);
    else if (was) render();
  }
  /** What the pointer has done since it went down never happened. */
  function takeBack() {
    if (!drag) return;
    ({ layers, done, undone, selected, spot } = before);
    drag = null;
    last = null;
    render();
  }
  for (const end of ["pointerup", "pointercancel", "lostpointercapture"]) board.addEventListener(end, e => {
    fingers.delete(e.pointerId);
    // The finger that stays on the board after a zoom does not draw.
    if (!fingers.size) pinch = null;
    if (end === "pointercancel") takeBack(); else letGo();
  });

  // ---- zoom ------------------------------------------------------------------------------
  /** Shows the board `zoom` times as large, its point `on` (0 to 1 of its width and height) at the point `under` of the stage. */
  function look(zoom, on, under) {
    const z = Math.max(1, Math.min(ZOOM_MAX, zoom));
    const [x, y] = [0, 1].map(i => Math.max(0, Math.min(z - 1, on[i] * z - under[i])));
    view = { zoom: z, x, y };
    Object.assign(sheet.style, { width: `${z * 100}%`, left: `${-x * 100}%`, top: `${-y * 100}%` });
    const near = z > 1;
    zoomer.replaceChildren(icon(near ? "zoomOut" : "zoomIn"));
    zoomer.title = t(near ? "draw.zoomOut" : "draw.zoomIn");
    zoomer.setAttribute("aria-label", zoomer.title);
  }
  const onStage = (x, y) => { const r = stage.getBoundingClientRect(); return [(x - r.left) / r.width, (y - r.top) / r.height]; };
  const onBoard = ([x, y]) => [(view.x + x) / view.zoom, (view.y + y) / view.zoom];
  function twoFingers() {
    const [a, b] = fingers.values();
    return { middle: onStage((a.clientX + b.clientX) / 2, (a.clientY + b.clientY) / 2), apart: Math.max(1, Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY)) };
  }
  function beginPinch() {
    const { middle, apart } = twoFingers();
    pinch = { on: onBoard(middle), apart, zoom: view.zoom };
  }
  function spread() {
    if (fingers.size !== 2) return;
    const { middle, apart } = twoFingers();
    look(pinch.zoom * apart / pinch.apart, pinch.on, middle);
  }
  zoomer.addEventListener("click", () => {
    const box = pieceOf(selected) ?? selected ?? { x: 0, y: 0, ...AREA };
    look(view.zoom > 1 ? 1 : ZOOM_STEP, [(box.x + box.width / 2) / SPLASH_W, (box.y + box.height / 2) / SPLASH_H], [0.5, 0.5]);
  });

  // ---- buttons, files --------------------------------------------------------------------
  undo.addEventListener("click", () => travel(done, undone));
  redo.addEventListener("click", () => travel(undone, done));
  for (const input of tool.inputs) input.addEventListener("change", () => { spot = null; select(null); if (input.value === "text") askText(); });
  cutOut.addEventListener("click", () => pickUp(true));
  copy.addEventListener("click", () => pickUp(false));
  paste.addEventListener("click", putIn);
  const invert = symbolButton(`${id}-flip`, "contrast", t("splash.invert"));
  invert.addEventListener("click", () => {
    if (selected) { edit(piece => ({ invert: !piece.invert })); return; }
    step();
    layers = [{ drawn: Int8Array.from(pixels(), v => v ^ 1) }];
    render();
  });
  const clear = symbolButton(`${id}-clear`, "empty", t("splash.anim.reset"));
  clear.addEventListener("click", () => { step(); layers = []; select(null); });
  const add = symbolButton(`${id}-insert`, "image", t("draw.picture"));
  add.addEventListener("click", () => files.click());
  const insertFiles = async list => insert(await readPictures(list, toast));
  files.addEventListener("change", () => { void insertFiles([...files.files]).finally(() => { files.value = ""; }); });
  const sheet = el("div", { className: "cee-draw-sheet" }, [board, frame]);
  const stage = el("div", { className: "cee-draw-stage" }, [sheet]);
  // The browser reports the two-finger zoom of a touchpad as a wheel with Ctrl.
  stage.addEventListener("wheel", e => {
    const zooms = e.ctrlKey || e.metaKey;
    if (!zooms && view.zoom === 1) return;
    e.preventDefault();
    const unit = e.deltaMode ? 16 : 1;
    const under = onStage(e.clientX, e.clientY);
    if (zooms) { look(view.zoom * Math.exp(-Math.max(-30, Math.min(30, e.deltaY * unit)) / 100), onBoard(under), under); return; }
    const [dx, dy] = e.shiftKey && !e.deltaX ? [e.deltaY, 0] : [e.deltaX, e.deltaY];
    look(view.zoom, onBoard([dx * unit / stage.clientWidth, dy * unit / stage.clientHeight]), [0, 0]);
  }, { passive: false });
  stage.addEventListener("dragover", e => e.preventDefault());
  stage.addEventListener("drop", e => { e.preventDefault(); void insertFiles([...e.dataTransfer?.files ?? []]); });
  const elsewhere = e => !node.getClientRects().length || !!e.target.closest?.("input[type=text], input[type=number], textarea, dialog");
  document.addEventListener("paste", e => {
    const list = [...e.clipboardData?.files ?? []].filter(f => f.type.startsWith("image/"));
    if (elsewhere(e) || !(list.length || clipboard)) return;
    e.preventDefault();
    if (list.length) void insertFiles(list); else putIn();
  });
  for (const name of ["cut", "copy"]) document.addEventListener(name, e => {
    if (elsewhere(e) || !selected || String(getSelection())) return;
    e.preventDefault();
    // An older picture in the system's clipboard would win over this one at the next paste.
    e.clipboardData?.setData("text/plain", " ");
    pickUp(name === "cut");
  });

  const node = el("div", { className: "cee-draw", id: `${id}-draw` }, [
    el("div", { className: "cee-draw-bar" }, [undo, redo, cutOut, copy, paste, zoomer]),
    stage,
    tool.node,
    help,
    settings,
    el("div", { className: "cee-draw-tools" }, [size.node, add, invert, clear, files]),
  ]);

  const ARROWS = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
  return {
    node,
    /** The box the board lies in. */
    stage,
    pixels,
    insert,
    /** Begins anew with `picture` (0 or 1 per pixel, none: an empty board), nothing to undo; the pen is chosen unless `keepTool`. */
    open(picture = null, label = "", { keepTool = false } = {}) {
      opened++;
      layers = picture ? [{ drawn: Int8Array.from(picture) }] : [];
      done = [];
      undone = [];
      drag = null;
      selected = null;
      spot = null;
      settingOpen = false;
      if (!keepTool) {
        pick("pen");
        size.inputs[0].checked = true;
        look(1, [0, 0], [0, 0]);
      }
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
