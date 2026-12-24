/**
 * The loading animation on the Design page: 100 slots, slot n for n percent, filled from a GIF, several pictures or one
 * picture per slot, edited pixel by pixel, to the BLLA file the firmware reads from the card's Media folder
 * (loading.blla). The power-off animation (poweroff.blla) is made with the same editor: it plays once in the seconds it
 * names, so it has a duration and no loop. Logic: src/loading-anim.mjs.
 */
import { beginTransfer } from "./analytics-transfer.mjs";
import { el } from "./fields.mjs";
import { toastFor } from "./toast.mjs";
import { t, tNodes } from "./i18n.mjs";
import { icon } from "./icons.mjs";
import { dropzoneClear } from "./dropzone-clear.mjs";
import { pixelsOf, paint, switchOf } from "./splash.mjs";
import { drawDisplay } from "./emulator.mjs";
import { writeMedia, MEDIA_FOLDER } from "./card-access.mjs";
import { mediaUsbButton } from "./media-usb.mjs";
import { saveFile } from "./save-file.mjs";
import { number } from "../../src/text.mjs";
import { decodeGif } from "../../src/gif.mjs";
import {
  encodeAnimation, decodeAnimation, validateAnimation, costPerFrame, progressIndex, loopPicture, pixelsToFrame, frameToPixels,
  slotSource, slotsToAnimation, animationToSlots, animationFlags, animationTenths, SLOTS, MAX_BYTES, HEADER_BYTES, SPLASH_W, SPLASH_H,
  FLAG_OFF, FLAG_BLECHY,
} from "../../src/loading-anim.mjs";
import { Display, popupDisplay } from "../../src/script/display.mjs";
import { BLECHY_OFF } from "../../data/blechy-off.mjs";
/** An error of this page opens Blechy at its topic (data/rescue.mjs). */
const toast = toastFor("h:splash");

/**
 * The two animations: `id` the prefix of the page's ids, `key` the browser's store, `file` the name in the Media folder
 * (tools/patch/load_bar.py, tools/patch/script_poweroff.s), `item` its id in the usage data, the rest are text keys.
 */
export const LOADING = {
  id: "cee-anim", key: "cee.loading.anim", file: "loading.blla", item: "custom",
  title: "splash.anim.title", lead: "splash.anim.lead", preview: "splash.anim.preview", start: "splash.anim.start", startHelp: "splash.anim.start.help",
  written: "splash.anim.written", usbWritten: "splash.anim.usbWritten", thinHelp: "splash.anim.thin.help",
};
export const POWER_OFF = {
  id: "cee-off", key: "cee.poweroff.anim", file: "poweroff.blla", item: "custom-power-off",
  title: "splash.off.title", lead: "splash.off.lead", preview: "splash.off.preview", start: "splash.off.start", startHelp: "splash.off.start.help",
  written: "splash.off.written", usbWritten: "splash.off.usbWritten", thinHelp: "splash.off.thin.help",
  seconds: [1, 2, 3],   // the firmware plays at most 3 s (tools/patch/power_off.py PLAY_MAX_MS)
};
/** What plays, byte 14 of the file; the BLECH menu changes the same byte of the loading animation. */
const START = { card: 0, blechy: FLAG_BLECHY, off: FLAG_OFF };
const LOOP_MS = 96;     // the firmware's loop picture time (tools/patch/load_bar.py)
const FRAME_MS = 50;    // load_bar.FRAME_MS: at most one new picture every 50 ms, so one slot per 50 ms
const HOLD_MS = 2000;   // the preview stands this long at 100 % before it starts again, the loop playing
const LOOP_FROM = 95;   // the loop's start percent when it is switched on

const DARK_MS = 1000;   // the preview of the power-off animation stays dark this long before it starts again
const WAIT_MS = 1000;   // how long Blechy waves, and the firmware's own box stands (tools/patch/power_off.py)

const readStored = key => { try { return localStorage.getItem(key) || ""; } catch { return ""; } };
const toBase64 = bytes => btoa(String.fromCharCode(...bytes));

/** The animation last written or downloaded in this browser, as the file the firmware reads, or null. */
export function storedAnimation(key = LOADING.key) {
  try {
    const text = readStored(key);
    if (!text) return null;
    const bytes = Uint8Array.from(atob(text), c => c.charCodeAt(0));
    return validateAnimation(bytes) ? null : bytes;
  } catch {
    return null;
  }
}

/** What the display shows at power-off without an own animation: Blechy's pictures, or the firmware's box as one picture. */
const atPowerOff = {
  blechy: () => decodeAnimation(Uint8Array.from(atob(BLECHY_OFF), c => c.charCodeAt(0))).progress,
  off: () => {
    const text = new Display();
    text.text("Power Off", 37, 27);
    return [popupDisplay(text).bytes];
  },
};

const kb = bytes => number(bytes / 1024, { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const MAX_KB = number(MAX_BYTES / 1024);
const baseName = name => name.replace(/\.[^.]+$/, "");
const byName = (a, b) => a.name.localeCompare(b.name, undefined, { numeric: true });
const reducedMotion = () => document.documentElement.dataset.motion === "reduce" || !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
const later = () => new Promise(resolve => setTimeout(resolve));

const loadImage = file => new Promise((resolve, reject) => {
  const url = URL.createObjectURL(file);
  const img = new Image();
  img.onload = () => { URL.revokeObjectURL(url); resolve(img); };
  img.onerror = () => { URL.revokeObjectURL(url); reject(new Error(file.name)); };
  img.src = url;
});

/** Every frame of a GIF as a canvas the size of the GIF, composed as a browser shows it. */
function gifPictures(bytes) {
  const gif = decodeGif(bytes);
  return gif.frames.map(f => {
    const c = el("canvas", { width: gif.width, height: gif.height });
    c.getContext("2d").putImageData(new ImageData(f.rgba, gif.width, gif.height), 0, 0);
    return c;
  });
}

/** The pictures of a file as { name, picture }: every frame of a GIF, else the one picture. Throws on anything else. */
async function picturesOf(file) {
  const bytes = new Uint8Array(await file.arrayBuffer());
  if (String.fromCharCode(...bytes.subarray(0, 3)) === "GIF") {
    const pictures = gifPictures(bytes);
    return pictures.map((picture, i) => ({ name: pictures.length > 1 ? `${baseName(file.name)} ${i + 1}` : baseName(file.name), picture }));
  }
  return [{ name: baseName(file.name), picture: await loadImage(file) }];
}

/** A labelled block of the flow: label, content, optional help below. */
const field = (label, nodes, attrs = {}) => el("div", { className: "ui-field", ...attrs }, [label, ...nodes]);

function segmented(name, options, label) {
  const inputs = options.map(([value], i) => el("input", { type: "radio", name, value, id: `${name}-${value}`, checked: i === 0 }));
  const node = el("div", { className: "ui-segmented", id: name }, options.map(([, text, glyph], i) => el("label", { className: "ui-segmented-option" }, [inputs[i], el("span", {}, [glyph ? icon(glyph) : null, text])])));
  node.setAttribute("role", "radiogroup");
  node.setAttribute("aria-label", label);
  return { node, inputs, value: () => inputs.find(i => i.checked)?.value };
}

const iconButton = (id, glyph, label) => {
  const b = el("button", { type: "button", className: "btn icon", id }, [icon(glyph)]);
  b.setAttribute("aria-label", label);
  return b;
};

/** The section of the Ladeanimation or Ausschaltanimation page (splash.mjs), by `target`; `session()` the connected Electribe or null. Its `sessionChanged()` shows or hides the USB button. */
export function loadingAnimSection({ session = () => null, target = LOADING } = {}) {
  const id = name => `${target.id}-${name}`;
  // The gallery: the imported pictures, spread over the slots by the mode, and what a slot got of its own (a picture,
  // an edit, or null for emptied). An item is { name, picture } from a file or { name, pixels } drawn or kept.
  let source = [];
  const own = new Map();
  let current = 0;
  let anim = null;
  let frames = [];          // the frame per slot, before invert, null for an empty slot; built by update()
  let dirty = false;
  let tooBig = false;

  // (a) Laden: a GIF or several pictures replace the gallery
  const fileInput = el("input", { type: "file", className: "ui-dropzone-input", id: id("file"), accept: "image/*", multiple: true });
  const files = el("span", { className: "ui-dropzone-files" });
  const drop = el("label", { className: "ui-dropzone" }, [
    fileInput,
    icon("film"),
    el("span", { className: "ui-dropzone-title" }, [el("span", { className: "ui-dropzone-drag", textContent: t("splash.anim.drop.drag") }), t("common.pick")]),
    el("span", { className: "ui-dropzone-hint", textContent: t("splash.anim.drop.hint") }),
    files,
  ]);
  const loading = el("div", { className: "ui-progress", id: id("loading"), hidden: true }, [el("span", { className: "ui-progress-bar" })]);
  loading.setAttribute("role", "progressbar");
  loading.setAttribute("aria-valuemin", "0");
  loading.setAttribute("aria-valuemax", "100");
  loading.setAttribute("aria-label", t("splash.anim.loading"));

  const mode = segmented(id("mode"), [["stretch", t("splash.anim.mode.stretch")], ["repeat", t("splash.anim.mode.repeat")]], t("splash.anim.mode"));
  const modeHelp = el("p", { className: "ui-field-help", id: id("mode-help") });
  mode.node.setAttribute("aria-describedby", modeHelp.id);
  const modeField = field(el("span", { className: "ui-field-label", textContent: t("splash.anim.mode") }), [mode.node, modeHelp], { id: id("mode-field"), hidden: true });
  for (const input of mode.inputs) input.addEventListener("change", () => update());

  // (b) Galerie: one slot at a time, arrows, slider and play
  const slotCanvas = el("canvas", { className: "cee-splash-preview cee-anim-slot-picture", id: id("slot-picture"), width: SPLASH_W, height: SPLASH_H });
  slotCanvas.setAttribute("role", "img");
  const slotInput = el("input", { type: "file", className: "ui-dropzone-input", id: id("slot-file"), accept: "image/*" });
  const slotHint = el("span", { className: "ui-dropzone-hint" });
  const slotDrop = el("label", { className: "ui-dropzone cee-anim-slot-drop", id: id("slot-drop") }, [
    slotInput,
    icon("plus"),
    el("span", { className: "ui-dropzone-title" }, [el("span", { className: "ui-dropzone-drag", textContent: t("splash.drop.drag") }), t("common.pick")]),
    slotHint,
  ]);
  const edit = iconButton(id("edit"), "pencil", "");
  const remove = iconButton(id("remove"), "trash", "");
  const prev = iconButton(id("prev"), "chevronLeft", t("splash.anim.prev"));
  const next = iconButton(id("next"), "chevronRight", t("splash.anim.next"));
  const slotText = el("p", { className: "ui-field-help", id: id("slot-text") });
  slotText.setAttribute("aria-live", "polite");
  const stage = el("div", { className: "cee-anim-stage" }, [
    prev,
    el("div", { className: "cee-anim-slot", id: id("slot") }, [slotCanvas, slotDrop, el("div", { className: "cee-anim-slot-tools" }, [edit, remove])]),
    next,
  ]);
  const play = el("button", { type: "button", className: "btn icon", id: id("play") });
  const progress = el("input", { type: "range", className: "ui-range", id: id("progress"), min: 0, max: SLOTS - 1, value: 0 });
  const progressOut = el("output", { className: "ui-range-value", id: id("progress-value"), htmlFor: id("progress"), textContent: "0 %" });
  progressOut.dataset.unit = " %";
  const gallery = el("div", { className: "cee-anim-gallery", id: id("gallery") }, [
    stage,
    slotText,
    el("div", { className: "cee-anim-player" }, [
      play,
      field(el("label", { className: "ui-field-label", htmlFor: id("progress") }, [t("splash.anim.progress"), " ", progressOut]), [progress]),
    ]),
  ]);
  gallery.setAttribute("role", "group");
  gallery.setAttribute("aria-label", t("splash.anim.frames"));

  // (c) Vorschau: the animation as the display shows it, always running
  const lcd = el("canvas", { className: "cee-lcd cee-catalog-thumb", id: id("preview"), width: SPLASH_W, height: SPLASH_H });
  lcd.setAttribute("role", "img");
  lcd.setAttribute("aria-label", t(target.preview));
  const lcdAt = el("span", { className: "muted", id: id("preview-at") });
  // the running preview can be stopped (WCAG 2.2.2); stopped, it follows the gallery as with reduced motion
  const previewToggle = el("button", { type: "button", className: "btn icon", id: id("preview-toggle") });
  const invert = switchOf(id("invert"), t("splash.invert"));
  invert.input.addEventListener("change", () => update());
  const preview = field(el("span", { className: "ui-field-label", textContent: t("splash.anim.preview.title") }), [
    el("div", { className: "cee-lcd-frame cee-anim-lcd" }, [lcd]),
    el("div", { className: "cee-anim-preview-row" }, [previewToggle, el("p", { className: "ui-field-help" }, [lcdAt])]),
    invert.node,
  ], { id: id("preview-field") });

  // (d) Warte-Schleife: the slots from a percent on play in a circle while the loading stands
  const loopSwitch = switchOf(id("loop"), t("splash.anim.loop"));
  loopSwitch.input.addEventListener("change", () => update());
  const percent = el("input", { type: "number", id: id("loop-percent"), min: 1, max: SLOTS - 1, value: LOOP_FROM });
  percent.setAttribute("aria-describedby", id("loop-help"));
  percent.addEventListener("change", () => update());
  const percentBox = el("div", { className: "ui-input cee-anim-percent" }, [percent, el("span", { className: "ui-input-suffix", textContent: "%" })]);
  const loopMode = field(el("label", { className: "ui-field-label", htmlFor: id("loop-percent"), textContent: t("splash.anim.loop.percent") }), [percentBox], { id: id("loop-mode"), hidden: true });
  const loopFrom = () => Math.min(SLOTS - 1, Math.max(1, Math.round(Number(percent.value)) || LOOP_FROM));
  const loopCut = () => (loopSwitch.input.checked ? loopFrom() : SLOTS);
  const loop = el("div", { className: "cee-anim-loop" }, [
    loopSwitch.node,
    loopMode,
    el("p", { className: "ui-field-help", id: id("loop-help"), textContent: t("splash.anim.loop.help") }),
  ]);

  // the power-off animation instead: how long it plays
  const duration = target.seconds && segmented(id("duration"), target.seconds.map(s => [String(s), t("splash.off.seconds", { n: s })]), t("splash.off.duration"));
  const durationHelp = el("p", { className: "ui-field-help", id: id("duration-help"), textContent: t("splash.off.duration.help") });
  duration?.node.setAttribute("aria-describedby", durationHelp.id);
  for (const input of duration?.inputs ?? []) { input.checked = Number(input.value) === target.seconds.at(-1); input.addEventListener("change", () => update()); }
  const durationField = duration && field(el("span", { className: "ui-field-label", textContent: t("splash.off.duration") }), [duration.node, durationHelp], { id: id("duration-field") });
  /** How long one run from the first to the last slot takes. */
  const runMs = () => (instead() ? WAIT_MS : duration ? 1000 * Number(duration.value()) : SLOTS * FRAME_MS);

  // (e) Umwandlung
  const threshold = el("input", { type: "range", className: "ui-range", id: id("threshold"), min: 1, max: 254, value: 128 });
  const thresholdOut = el("output", { className: "ui-range-value", htmlFor: id("threshold"), textContent: "128" });
  threshold.addEventListener("input", () => { thresholdOut.textContent = threshold.value; update(); });
  const dither = switchOf(id("dither"), t("splash.dither"));
  dither.input.addEventListener("change", () => update());
  const convert = el("details", { className: "ui-details", id: id("convert") }, [
    el("summary", { textContent: t("splash.anim.convert") }),
    el("div", { className: "ui-details-body" }, [
      field(el("label", { className: "ui-field-label", htmlFor: id("threshold") }, tNodes("splash.threshold", { value: thresholdOut })), [threshold]),
      dither.node,
    ]),
  ]);

  // (f) Größe und Speichern
  const meter = el("div", { className: "ui-meter", id: id("size") });
  const sizeText = el("p", { className: "ui-field-help", id: id("size-text") });
  const tooBigText = el("p", { className: "ui-field-error", id: id("too-big"), hidden: true });
  const thin = el("button", { type: "button", className: "btn sm", id: id("thin"), textContent: t("splash.anim.thin"), hidden: true });
  thin.setAttribute("aria-describedby", id("too-big"));
  const size = field(el("span", { className: "ui-field-label", textContent: t("splash.anim.size.label") }), [
    el("div", { className: "cee-anim-meter-row" }, [meter, thin]),
    sizeText,
    tooBigText,
  ], { id: id("size-field") });

  // what plays at the start: this animation, Blechy, or nothing
  const startMode = segmented(id("start"), [["card", t("splash.anim.start.card")], ["blechy", t("splash.anim.start.blechy")], ["off", t("splash.anim.start.off")]], t(target.start));
  const startHelp = el("p", { className: "ui-field-help", id: id("start-help"), textContent: t(target.startHelp) });
  startMode.node.setAttribute("aria-describedby", startHelp.id);
  for (const input of startMode.inputs) input.addEventListener("change", () => { runStart = performance.now(); update(); });
  const startField = field(el("span", { className: "ui-field-label", textContent: t(target.start) }), [startMode.node, startHelp], { id: id("start-field") });
  // At power-off the choice comes first: Blechy and Off need no pictures, so the page then shows only the preview and the
  // buttons. The loading animation's choice is also in the BLECH menu and stays with the file.
  /** "blechy" or "off" when the power-off page shows one of them in place of the own animation, else null. */
  const instead = () => (duration && startMode.value() !== "card" ? startMode.value() : null);
  const insteadFrames = {};
  const offFrames = () => (instead() ? insteadFrames[instead()] ??= atPowerOff[instead()]() : anim.progress);
  /** The toast after a write: the choice on the card, or that the own animation is there. */
  const writtenText = key => (instead() ? t("splash.off.set", { choice: t(`splash.anim.start.${instead()}`) }) : t(key, { folder: MEDIA_FOLDER, file: target.file }));

  const write = el("button", { type: "button", className: "btn cee-primary", id: id("write") }, [icon("folder"), t("splash.anim.write")]);
  const download = el("button", { type: "button", className: "btn", id: id("download") }, [icon("download"), t("splash.anim.download")]);
  const reset = el("button", { type: "button", className: "btn", id: id("reset"), textContent: t("splash.anim.reset"), hidden: true });
  const state = el("p", { className: "ui-field-help", id: id("state"), textContent: t("splash.anim.where", { folder: MEDIA_FOLDER, file: target.file }) });
  const usb = mediaUsbButton({ id: id("usb"), file: target.file, bytes: () => fileBytes(), session, enabled: () => !tooBig, toast, done: () => writtenText(target.usbWritten) });
  const save = el("div", { className: "cee-anim-save", hidden: true }, [duration ? null : startField, el("div", { className: "cee-anim-actions" }, [write, usb.node, download, reset]), state]);

  // (g) Der Editor: pen and eraser on the 128 x 64 pixels of one slot
  const tool = segmented(id("tool"), [["pen", t("splash.anim.tool.pen"), "pencil"], ["eraser", t("splash.anim.tool.eraser"), "eraser"]], t("splash.anim.tool"));
  const board = el("canvas", { className: "cee-splash-preview cee-anim-board", id: id("board"), width: SPLASH_W, height: SPLASH_H });
  board.setAttribute("role", "img");
  const editorTitle = el("h2", { className: "ui-dialog-title", id: id("editor-title") });
  const editorClose = iconButton(id("editor-close"), "x", t("common.close"));
  editorClose.classList.add("ui-dialog-close");
  editorClose.setAttribute("data-ui-dialog-close", "");
  const editor = el("dialog", { className: "ui-dialog ui-dialog-wide cee-anim-editor", id: id("editor") });
  editor.setAttribute("aria-labelledby", editorTitle.id);
  editor.setAttribute("data-ui-static", "");
  editor.append(el("form", { method: "dialog", className: "ui-dialog-box" }, [
    el("header", { className: "ui-dialog-head" }, [editorTitle, editorClose]),
    el("div", { className: "ui-dialog-body" }, [
      tool.node,
      board,
      el("p", { className: "ui-field-help", textContent: t("splash.anim.editor.help") }),
    ]),
    el("footer", { className: "ui-dialog-foot" }, [
      el("button", { type: "submit", className: "btn", value: "cancel", textContent: t("common.cancel") }),
      el("button", { type: "submit", className: "btn cee-primary", id: id("editor-apply"), value: "ok", textContent: t("splash.anim.editor.apply") }),
    ]),
  ]));

  // --- the model ---
  const key = () => `${threshold.value}|${dither.input.checked}`;
  /** The item a slot shows: its own, else the imported picture the mode gives it, else null. */
  const itemAt = s => (own.has(s) ? own.get(s) : source[slotSource(s, source.length, mode.value())] ?? null);
  /** A slot's pixels before invert: drawn, kept, or the picture with the page's conversion. */
  const basePixels = item => item.pixels ?? (item.cache ??= new Map()).get(key())
    ?? item.cache.set(key(), pixelsOf(item.picture, { threshold: Number(threshold.value), dither: dither.input.checked })).get(key());
  const shownPixels = px => (invert.input.checked ? px.map(p => p ^ 1) : px);
  const filledCount = () => Array.from({ length: SLOTS }, (_, s) => itemAt(s)).filter(Boolean).length;
  /** The last filled slot before `s`, or -1. */
  const before = s => { for (let p = s - 1; p >= 0; p--) if (itemAt(p)) return p; return -1; };

  function build() {
    const cache = new Map();
    frames = Array.from({ length: SLOTS }, (_, s) => {
      const item = itemAt(s);
      if (!item) return null;
      if (!cache.has(item)) cache.set(item, pixelsToFrame(basePixels(item)));
      return cache.get(item);
    });
    anim = slotsToAnimation(frames, { loopFrom: loopSwitch.input.checked ? loopFrom() : 0, invert: invert.input.checked });
    anim.flags = START[startMode.value()] ?? 0;
    anim.tenths = duration ? 10 * Number(duration.value()) : 0;
  }

  /** The slider's fill and value after a value set by code, which fires no input event. */
  const sync = () => (window.ui?.syncRange ? window.ui.syncRange(progress) : (progressOut.textContent = `${progress.value}${progressOut.dataset.unit}`));

  function showSlot() {
    const s = current;
    const item = itemAt(s);
    slotCanvas.hidden = !item;
    slotDrop.hidden = !!item;
    remove.hidden = !item;
    const n = s + 1;
    edit.setAttribute("aria-label", t("splash.anim.edit", { n }));
    remove.setAttribute("aria-label", t("splash.anim.remove", { n }));
    slotHint.textContent = t("splash.anim.slot.hint", { n });
    prev.disabled = s === 0;
    next.disabled = s === SLOTS - 1;
    const head = t("splash.anim.slot", { n, total: SLOTS, pct: s });
    const p = before(s);
    const inLoop = s >= loopCut();
    const what = item ? item.name : inLoop ? t("splash.anim.slot.skip") : p >= 0 ? t("splash.anim.slot.carry", { n: p + 1 }) : t("splash.anim.slot.blank");
    slotText.textContent = `${head}. ${what}${inLoop ? ` ${t("splash.anim.slot.loop")}` : ""}`;
    if (item) {
      slotCanvas.setAttribute("aria-label", t("splash.anim.thumb", { n, name: item.name }));
      paint(slotCanvas, shownPixels(basePixels(item)));
    }
    if (String(progress.value) !== String(s)) { progress.value = String(s); sync(); }
    if (previewMoving()) return;
    if (duration) drawOff(instead() ? 0 : s * runMs() / SLOTS);
    else drawPreview(Math.min(1000, Math.ceil(s * 1000 / (SLOTS - 1))), null);
  }

  function go(s) {
    current = Math.min(SLOTS - 1, Math.max(0, s));
    showSlot();
  }
  prev.addEventListener("click", () => { pause(); go(current - 1); });
  next.addEventListener("click", () => { pause(); go(current + 1); });
  progress.addEventListener("input", () => { pause(); go(Number(progress.value)); });

  // --- gallery play: one slot per FRAME_MS, as fast as the firmware may change the picture ---
  let playing = false;
  let playTimer = 0;
  function showPlay() {
    play.replaceChildren(icon(playing ? "pause" : "play"));
    play.setAttribute("aria-label", t(playing ? "splash.anim.pause" : "splash.anim.play"));
  }
  function start() {
    if (current >= SLOTS - 1) go(0);
    playing = true;
    showPlay();
    playTimer = setInterval(() => {
      if (!gallery.isConnected || current >= SLOTS - 1) { pause(); return; }
      go(current + 1);
    }, runMs() / SLOTS);
  }
  function pause() {
    playing = false;
    clearInterval(playTimer);
    playTimer = 0;
    showPlay();
  }
  play.addEventListener("click", () => (playing ? pause() : start()));

  // --- preview: the run from 0 to 100 % at FRAME_MS a slot, a pause at 100 % with the loop, and again ---
  let previewOn = true;
  const previewMoving = () => previewOn && !reducedMotion();
  let raf = 0;
  let runStart = 0;
  let loopSince = null;
  let drawnKey = "";
  /** The picture at power-off `ms` after the key, null once it is over and the display dark. */
  function drawOff(ms) {
    if (!anim) return;
    const run = runMs();
    const pictures = offFrames();
    const i = ms < run ? Math.floor(ms * pictures.length / run) : null;
    lcdAt.textContent = t("splash.off.seconds", { n: number(Math.min(ms, run) / 1000, { minimumFractionDigits: 1, maximumFractionDigits: 1 }) });
    if (drawnKey === String(i)) return;
    drawnKey = String(i);
    drawDisplay(lcd, i === null ? new Uint8Array(pictures[0].length) : pictures[i]);
  }
  /** What the device shows at `permille`, with loop picture `j` over it once the loop plays. */
  function drawPreview(permille, j) {
    if (!anim) return;
    const i = progressIndex(anim.progress.length, permille);
    const looping = anim.loop.length > 0 && anim.loopFrom > 0 && permille >= 10 * anim.loopFrom;
    const k = looping ? (j ?? 0) % anim.loop.length : null;
    lcdAt.textContent = `${Math.floor(permille / 10)} %`;
    const drawn = `${i}|${k}`;
    if (drawn === drawnKey) return;
    drawnKey = drawn;
    const frame = k === null ? anim.progress[i] : loopPicture(anim.progress[i], anim.progress[progressIndex(anim.progress.length, 10 * anim.loopFrom)], anim.loop[k]);
    drawDisplay(lcd, frame);
  }
  function tick(now) {
    raf = 0;
    if (!lcd.isConnected || !(lcd.checkVisibility?.() ?? true) || !previewMoving()) return;
    const run = runMs();
    if (duration) {
      drawOff(Math.max(0, now - runStart) % (run + DARK_MS));
      raf = requestAnimationFrame(tick);
      return;
    }
    // a frame's time can lie just before the start taken with performance.now()
    const at = Math.max(0, now - runStart) % (run + HOLD_MS);
    const permille = at >= run ? 1000 : Math.floor(at * 1000 / run);
    const looping = anim && anim.loop.length && anim.loopFrom && permille >= 10 * anim.loopFrom;
    if (!looping) loopSince = null; else loopSince ??= now;
    drawPreview(permille, looping ? Math.floor((now - loopSince) / LOOP_MS) : null);
    raf = requestAnimationFrame(tick);
  }
  const runPreview = () => {
    if (raf || !previewMoving()) return;
    runStart = performance.now();
    raf = requestAnimationFrame(tick);
  };
  function showPreviewToggle() {
    previewToggle.hidden = reducedMotion();
    previewToggle.replaceChildren(icon(previewOn ? "pause" : "play"));
    previewToggle.setAttribute("aria-label", t(previewOn ? "splash.anim.preview.pause" : "splash.anim.preview.play"));
  }
  previewToggle.addEventListener("click", () => {
    previewOn = !previewOn;
    showPreviewToggle();
    if (previewOn) { runPreview(); return; }
    cancelAnimationFrame(raf);
    raf = 0;
    loopSince = null;
    drawnKey = "";
    showSlot();
  });
  // the preview runs while it is on screen and starts again when it comes back (the tab, a scroll)
  const seen = typeof IntersectionObserver === "function" ? new IntersectionObserver(entries => {
    if (entries.some(e => e.isIntersecting)) runPreview();
  }) : null;
  seen?.observe(lcd);

  // --- the editor ---
  let pixels = null;
  let editing = 0;
  let last = null;
  function openEditor() {
    pause();
    editing = current;
    const item = itemAt(editing);
    const p = before(editing);
    const startWith = item ?? (p >= 0 ? itemAt(p) : null);
    pixels = startWith ? Uint8Array.from(shownPixels(basePixels(startWith))) : new Uint8Array(SPLASH_W * SPLASH_H).fill(invert.input.checked ? 1 : 0);
    editorTitle.textContent = t("splash.anim.edit", { n: editing + 1 });
    board.setAttribute("aria-label", t("splash.anim.editor.canvas", { n: editing + 1 }));
    tool.inputs[0].checked = true;
    if (window.ui?.openDialog) window.ui.openDialog(editor); else editor.showModal();
    paint(board, pixels);
  }
  edit.addEventListener("click", openEditor);
  const at = e => {
    const r = board.getBoundingClientRect();
    return [Math.floor((e.clientX - r.left) * SPLASH_W / r.width), Math.floor((e.clientY - r.top) * SPLASH_H / r.height)];
  };
  function dot([x, y]) {
    if (x < 0 || y < 0 || x >= SPLASH_W || y >= SPLASH_H) return;
    pixels[y * SPLASH_W + x] = tool.value() === "pen" ? 1 : 0;
  }
  /** A line from the last point, so a fast stroke leaves no gaps. */
  function stroke(to) {
    const from = last ?? to;
    const steps = Math.max(Math.abs(to[0] - from[0]), Math.abs(to[1] - from[1]), 1);
    for (let i = 0; i <= steps; i++) dot([Math.round(from[0] + (to[0] - from[0]) * i / steps), Math.round(from[1] + (to[1] - from[1]) * i / steps)]);
    last = to;
    paint(board, pixels);
  }
  board.addEventListener("pointerdown", e => {
    e.preventDefault();
    board.setPointerCapture?.(e.pointerId);
    last = null;
    stroke(at(e));
  });
  board.addEventListener("pointermove", e => { if (last && e.buttons) stroke(at(e)); });
  const lift = () => { last = null; };
  board.addEventListener("pointerup", lift);
  board.addEventListener("pointercancel", lift);
  editor.addEventListener("close", () => {
    if (editor.returnValue !== "ok" || !pixels) return;
    const name = itemAt(editing)?.name ?? t("splash.anim.frame", { n: editing + 1 });
    own.set(editing, { name, pixels: invert.input.checked ? pixels.map(p => p ^ 1) : pixels });
    pixels = null;
    update();
  });

  /** Size, buttons, slot and preview after any change. */
  function update() {
    const k = source.length;
    if (instead()) pause();
    for (const node of duration ? [dropZone, gallery, durationField, convert, invert.node] : []) node.hidden = !!instead();
    modeField.hidden = !!instead() || !(k > 1 && k < SLOTS);
    if (!modeField.hidden) modeHelp.textContent = t("splash.anim.mode.help", { k });
    loopMode.hidden = !loopSwitch.input.checked;
    build();
    drawnKey = "";
    const filled = frames.some(Boolean);
    write.setAttribute("aria-describedby", id("state"));
    download.setAttribute("aria-describedby", id("state"));
    if (!filled) {
      dirty = false;
      tooBig = false;
    } else {
      const costs = costPerFrame(anim);
      const bytes = HEADER_BYTES + costs.reduce((s, c) => s + c.bytes, 0);
      tooBig = bytes > MAX_BYTES;
      sizeText.textContent = t("splash.anim.size", { size: kb(bytes), max: MAX_KB });
      window.ui?.setMeter?.(meter, Math.min(100, bytes * 100 / MAX_BYTES), { label: t("splash.anim.size.label"), valueText: sizeText.textContent, tone: tooBig ? "error" : undefined, warnAt: 90 });
      if (tooBig) for (const b of [write, download]) b.setAttribute("aria-describedby", `${id("too-big")} ${id("state")}`);
      thin.hidden = !tooBig || progressSlots().length < 3;
      tooBigText.hidden = !tooBig;
      if (tooBig) {
        const loopSlots = Array.from({ length: SLOTS }, (_, s) => s).filter(s => s >= loopCut() && frames[s]);
        const slotOf = c => (c.kind === "progress" ? c.index : loopSlots[c.index]);
        const named = c => itemAt(slotOf(c))?.name ?? t("splash.anim.frame", { n: slotOf(c) + 1 });
        const worst = costs.slice(1).sort((a, b) => b.bytes - a.bytes).slice(0, 3).map(c => t("splash.anim.cost", { name: named(c), size: kb(c.bytes) }));
        tooBigText.textContent = t("splash.anim.tooBig", { size: kb(bytes), max: MAX_KB, frames: worst.join(", ") }) + (thin.hidden ? "" : ` ${t(target.thinHelp)}`);
      }
      dirty = tooBig || toBase64(encodeAnimation(anim).bytes) !== readStored(target.key);
    }
    size.hidden = !filled || (!!instead() && !tooBig);
    showSave();
    showPreviewToggle();
    showSlot();
    runPreview();
  }

  /** The filled slots before the loop, the ones thinning may empty. */
  const progressSlots = () => Array.from({ length: loopCut() }, (_, s) => s).filter(s => frames[s]);

  function showSave() {
    const filled = frames.some(Boolean);
    save.hidden = !filled && !instead();
    reset.hidden = !filled && !storedAnimation(target.key);
    // a file that does not fit cannot go to the card
    write.disabled = download.disabled = tooBig;
    usb.render();
  }

  thin.addEventListener("click", () => {
    const slots = progressSlots();
    slots.forEach((s, i) => { if (i % 2 && i !== slots.length - 1) own.set(s, null); });
    update();
  });

  /** The file to write, kept in this browser too so the page comes back with it; null after telling what is wrong. */
  function fileBytes() {
    const { bytes } = encodeAnimation(anim);
    const bad = validateAnimation(bytes);
    if (bad) { toast(t("splash.anim.invalid", { reason: bad }), "error"); return null; }
    try { localStorage.setItem(target.key, toBase64(bytes)); } catch { /* the file still goes out, only the page forgets it */ }
    dirty = false;
    showSave();
    return bytes;
  }
  const downloadFile = bytes => saveFile(bytes, target.file, { analytics: { feature: "loading_animation", item_id: target.item }, note: t("splash.anim.downloadNote", { folder: MEDIA_FOLDER }) });

  write.addEventListener("click", async () => {
    const bytes = fileBytes();
    if (!bytes) return;
    const finish = beginTransfer({ feature: "loading_animation", route: "sd" });
    try {
      const done = await writeMedia(target.file, bytes);
      finish(done === "written" ? "success" : done === "cancelled" ? "cancelled" : "unavailable");
      if (done === "written") toast(writtenText(target.written), "ok");
      else if (done === "readonly") { toast(t("splash.anim.readonly", { folder: MEDIA_FOLDER }), "info"); downloadFile(bytes); }
    } catch (e) {
      finish("error", { error_code: "failed" });
      toast(t("splash.anim.writeFailed", { error: e?.message ?? String(e) }), "error");
    }
  });
  download.addEventListener("click", () => {
    const bytes = fileBytes();
    if (bytes) downloadFile(bytes);
  });

  reset.addEventListener("click", async () => {
    const ok = dirty
      ? await (window.ui?.confirm?.({ title: t("splash.anim.reset.title"), text: t("splash.anim.reset.text"), danger: true, confirmLabel: t("splash.anim.reset"), cancelLabel: t("common.cancel") }) ?? true)
      : true;
    if (!ok) return;
    try { localStorage.removeItem(target.key); } catch { /* nothing kept */ }
    source = [];
    own.clear();
    loopSwitch.input.checked = false;
    invert.input.checked = false;
    startMode.inputs[0].checked = true;
    if (duration) duration.inputs.at(-1).checked = true;
    files.textContent = "";
    pause();
    go(0);
    update();
    toast(t("splash.anim.resetDone"), "ok");
  });

  /** The pictures of the files in the order of their names, or null after telling which file failed. */
  async function readAll(picked) {
    const out = [];
    loading.hidden = false;
    window.ui?.setProgress?.(loading, 0, t("splash.anim.loading"));
    try {
      for (const [k, file] of picked.entries()) {
        try {
          out.push(...await picturesOf(file));
        } catch {
          toast(t("splash.notImage", { name: file.name }), "error");
          return null;
        }
        window.ui?.setProgress?.(loading, (k + 1) * 100 / picked.length, t("splash.anim.loading"));
        await later();
      }
    } finally {
      loading.hidden = true;
    }
    if (!out.length) { toast(t("splash.notImage", { name: picked[0].name }), "error"); return null; }
    return out;
  }

  const dropZone = dropzoneClear(fileInput, () => {
    source = [];
    own.clear();
    pause();
    go(0);
    update();
  }).node;
  fileInput.addEventListener("change", async () => {
    const picked = [...(fileInput.files ?? [])].sort(byName);
    fileInput.value = "";
    if (!picked.length) return;
    const n = filledCount();
    if (n && !(await (window.ui?.confirm?.({ title: t("splash.anim.replace.title"), text: t("splash.anim.replace.text", { n }), confirmLabel: t("splash.anim.replace.ok"), cancelLabel: t("common.cancel") }) ?? true))) {
      files.textContent = "";
      drop.removeAttribute("data-filled");
      return;
    }
    const next = await readAll(picked);
    if (!next) return;
    source = next;
    own.clear();
    files.textContent = picked.length > 3 ? t("splash.anim.files", { n: picked.length, first: picked[0].name, last: picked.at(-1).name }) : picked.map(f => f.name).join(", ");
    pause();
    current = 0;
    update();
  });

  slotInput.addEventListener("change", async () => {
    const file = slotInput.files?.[0];
    slotInput.value = "";
    slotDrop.removeAttribute("data-filled");
    if (!file) return;
    const s = current;
    const got = await readAll([file]);
    if (!got) return;
    own.set(s, got[0]);
    update();
  });

  remove.addEventListener("click", () => { own.set(current, null); update(); });

  // the kept animation comes back as it is in the file: its slots and the loop start
  const kept = storedAnimation(target.key);
  if (kept) {
    const back = animationToSlots(decodeAnimation(kept));
    source = back.slots.map((f, s) => (f ? { name: t("splash.anim.frame", { n: s + 1 }), pixels: frameToPixels(f) } : null));
    if (back.loopFrom) { loopSwitch.input.checked = true; percent.value = String(back.loopFrom); }
    const flags = animationFlags(kept);
    const mode = Object.entries(START).find(([, f]) => f && flags & f)?.[0] ?? "card";
    for (const input of startMode.inputs) input.checked = input.value === mode;
    for (const input of duration?.inputs ?? []) if (10 * Number(input.value) === animationTenths(kept)) input.checked = true;
  }
  showPlay();
  // the page builds the section before it is in the document: the first drawing waits for the colours of the display
  queueMicrotask(() => { update(); sync(); });

  const section = el("section", { className: "ui-section cee-anim", id: target.id }, [
    el("div", { className: "ui-section-head" }, [el("h2", { className: "ui-section-title", id: id("title"), textContent: t(target.title) })]),
    el("p", { className: "cee-splash-lead", textContent: t(target.lead) }),
    duration ? startField : null,
    dropZone,
    loading,
    modeField,
    gallery,
    preview,
    durationField ?? loop,
    convert,
    size,
    save,
    editor,
  ]);
  section.sessionChanged = usb.render;
  return section;
}
