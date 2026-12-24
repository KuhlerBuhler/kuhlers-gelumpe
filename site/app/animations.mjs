/**
 * The Animationen page of the Studio: draw an animation picture by picture, take one of the app's or import a GIF or pictures.
 * It runs while the Electribe loads (loading.blla) or when it is switched off (poweroff.blla), as a file in the card's Media
 * folder. What a clip is and how it becomes the file: src/anim-clip.mjs, the board: pixel-editor.mjs.
 */
import { beginTransfer } from "./analytics-transfer.mjs";
import { el } from "./fields.mjs";
import { toastFor } from "./toast.mjs";
import { t, tNodes } from "./i18n.mjs";
import { icon } from "./icons.mjs";
import { iconButton, nameField, segmented, startCard, trashButton } from "./controls.mjs";
import { pixelEditor, readPictures } from "./pixel-editor.mjs";
import { packBits, paint, pixelsOf, switchOf, unpackBits } from "./splash.mjs";
import { writeMedia, MEDIA_FOLDER } from "./card-access.mjs";
import { mediaUsbButton } from "./media-usb.mjs";
import { saveFile } from "./save-file.mjs";
import { number } from "../../src/text.mjs";
import { decodeGif } from "../../src/gif.mjs";
import { FLAG_BLECHY, FLAG_OFF, MAX_BYTES, SPLASH_H, SPLASH_W, validateAnimation } from "../../src/loading-anim.mjs";
import { blankPicture, clipMs, clipToFile, DARK, evenly, fileToClip, MAX_PICTURES, pictureAt, SECONDS, thinned } from "../../src/anim-clip.mjs";
import { ANIM_PRESETS, windowPicture } from "../../src/anim-presets.mjs";
import { BLECHY_OFF } from "../../data/blechy-off.mjs";
/** An error of this page opens Blechy at its topic (data/rescue.mjs). */
const toast = toastFor("h:splash");

const OWN = "cee.anim.own";
const NAME_MAX = 24;
/** The two moments: the file in the Media folder and the texts about it. `kept` is where a browser may still hold a single animation. */
const MOMENTS = {
  load: { file: "loading.blla", item: "custom", title: "anim.when.load", once: "anim.run.load.once", circle: "anim.run.load.circle", written: "splash.anim.written", usbWritten: "splash.anim.usbWritten", kept: "cee.loading.anim" },
  off: { file: "poweroff.blla", item: "custom-power-off", title: "anim.when.off", once: "anim.run.off.once", circle: "anim.run.off.circle", written: "splash.off.written", usbWritten: "splash.off.usbWritten", kept: "cee.poweroff.anim" },
};

const fromBase64 = text => Uint8Array.from(atob(text), c => c.charCodeAt(0));
/** Blechy's own animations as the device plays them; only the flag goes onto the card, the firmware has the pictures. */
const BLECHY_LOADING = new URL("../assets/blechy/loading.blla", import.meta.url);
const blechyLoading = async () => fileToClip(new Uint8Array(await (await fetch(BLECHY_LOADING)).arrayBuffer()));

const preset = id => ANIM_PRESETS.find(p => p.id === id);
const drawnPreset = (id, title) => {
  const p = preset(id);
  return { id, when: p.when, title, clip: async () => ({ from: 0, seconds: 3, ...p, pictures: p.pictures() }) };
};
const PRESETS = [
  { id: "blechy", when: "load", title: "Blechy", note: "splash.gallery.default", flags: FLAG_BLECHY, clip: blechyLoading },
  drawnPreset("bar", () => t("anim.preset.bar")),
  drawnPreset("pads", () => t("splash.gallery.pads")),
  drawnPreset("levels", () => t("splash.gallery.bars")),
  drawnPreset("wave", () => t("anim.preset.wave")),
  { id: "none", when: "load", title: () => t("anim.preset.none"), text: "anim.preset.none.text", flags: FLAG_OFF, still: true, clip: async () => still("load", windowPicture("Loading 42%", 31)) },
  { id: "blechy-off", when: "off", title: () => t("splash.gallery.wave"), note: "splash.gallery.default", flags: FLAG_BLECHY, clip: async () => ({ ...fileToClip(fromBase64(BLECHY_OFF), "off"), seconds: 1 }) },
  drawnPreset("tube", () => t("anim.preset.tube")),
  { id: "none-off", when: "off", title: () => t("anim.preset.none"), text: "anim.preset.none.text", flags: FLAG_OFF, still: true, clip: async () => still("off", windowPicture("Power Off", 37)) },
];
const still = (when, picture) => ({ when, run: "once", from: 0, seconds: 1, pictures: [picture] });
const titleOf = item => (typeof item.title === "function" ? item.title() : item.title);

const kb = bytes => number(bytes / 1024, { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const reducedMotion = () => document.documentElement.dataset.motion === "reduce" || !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
const visible = node => !!node.getClientRects().length;
const same = (a, b) => a.every((x, i) => x === b[i]);

const readOwn = () => { try { return JSON.parse(localStorage.getItem(OWN) ?? "[]"); } catch { return []; } };
const writeOwn = list => { try { localStorage.setItem(OWN, JSON.stringify(list)); return true; } catch { return false; } };
const packClip = clip => ({ when: clip.when, run: clip.run, from: clip.from, seconds: clip.seconds, pictures: clip.pictures.map(packBits) });
const unpackClip = item => ({ when: item.when, run: item.run, from: item.from, seconds: item.seconds, pictures: item.pictures.map(unpackBits) });

/** The animation a browser holds under one of the MOMENTS' `kept` keys joins the own ones. */
function adoptKept() {
  for (const [when, moment] of Object.entries(MOMENTS)) {
    try {
      const text = localStorage.getItem(moment.kept);
      if (!text) continue;
      const bytes = fromBase64(text);
      if (!validateAnimation(bytes)) {
        const clip = fileToClip(bytes, when);
        const drawn = clip.pictures.some(p => p.includes(1));
        if (drawn && !writeOwn([...readOwn(), { id: `own-${when}`, title: t(moment.title), ...packClip(clip) }])) continue;
      }
      localStorage.removeItem(moment.kept);
    } catch { /* not readable: it stays where it is */ }
  }
}

/** Plays a clip on a canvas. `seen(index)` gets each picture that comes on. */
function player(canvas, seen = () => {}) {
  let clip = null, began = 0, until = Infinity, frame = 0, last = null, done = () => {};
  function show(index) {
    if (index === last) return;
    last = index;
    paint(canvas, index === DARK ? blankPicture().fill(1) : clip.pictures[index]);
    seen(index);
  }
  function tick(now) {
    const ms = now - began;
    if (ms >= until || !visible(canvas)) { stop(); return; }
    show(pictureAt(clip, Math.max(0, ms) % clipMs(clip)));
    frame = requestAnimationFrame(tick);
  }
  function stop() {
    if (!frame) return;
    cancelAnimationFrame(frame);
    frame = 0;
    done();
  }
  return {
    /** A picture that says what the clip is: one from its middle. */
    rest(of) { clip = of; last = null; show(pictureAt(of, 0.6 * Math.min(clipMs(of), of.when === "off" ? 1000 * of.seconds : Infinity))); },
    /** From the start; `rounds` 1 plays it once through. */
    play(of, { rounds = Infinity, ended = () => {} } = {}) {
      stop();
      clip = of; last = null; done = ended;
      began = performance.now(); until = rounds * clipMs(of);
      frame = requestAnimationFrame(tick);
    },
    stop,
    playing: () => !!frame,
  };
}

/** Every frame of a GIF as a canvas, composed as a browser shows it. */
function gifPictures(bytes) {
  const gif = decodeGif(bytes);
  return evenly(gif.frames.length).map(i => {
    const c = el("canvas", { width: gif.width, height: gif.height });
    c.getContext("2d").putImageData(new ImageData(gif.frames[i].rgba, gif.width, gif.height), 0, 0);
    return c;
  });
}
const isGif = bytes => String.fromCharCode(...bytes.subarray(0, 3)) === "GIF";
const byName = (a, b) => a.name.localeCompare(b.name, undefined, { numeric: true });

const field = (label, control, id) => el("div", { className: "ui-field", id }, [el("span", { className: "ui-field-label", textContent: label }), control]);

export function animationsPage(root, { trail: setTrail = () => {}, device = null } = {}) {
  const session = () => (device?.session && !device.session.sender.disconnected ? device.session : null);
  adoptKept();

  // ---- Cards: a card plays its animation once when it comes into view, and again under the pointer -----------
  const inView = typeof IntersectionObserver === "function" ? new IntersectionObserver(entries => {
    for (const e of entries) if (e.isIntersecting) { inView.unobserve(e.target); void e.target.begin(); }
  }) : null;
  function thumb(item) {
    const c = el("canvas", { className: "cee-splash-thumb ui-card-media", width: SPLASH_W, height: SPLASH_H });
    c.setAttribute("role", "img");
    c.setAttribute("aria-label", t("anim.thumb", { title: titleOf(item) }));
    const plays = player(c);
    let clip = null;
    c.begin = async () => {
      try { clip ??= await item.clip(); } catch { return; }
      if (item.still || reducedMotion()) { plays.rest(clip); return; }
      if (!plays.playing()) plays.play(clip, { rounds: 1, ended: () => plays.rest(clip) });
    };
    return c;
  }
  function card(item, onOpen, extra = null) {
    const picture = thumb(item);
    if (inView) inView.observe(picture); else void picture.begin();
    const node = el("li", { className: "ui-card ui-card--media", id: `cee-anim-item-${item.id}` }, [
      picture,
      el("h3", {}, el("button", { type: "button", className: "ui-card-link", textContent: titleOf(item), onclick: onOpen })),
      item.note ? el("p", { className: "cee-catalog-category", textContent: t(item.note) }) : null,
      extra,
    ]);
    node.addEventListener("pointerenter", () => void picture.begin());
    return node;
  }

  const code = text => el("code", { textContent: text });
  const howto = id => el("details", { className: "ui-details", id }, [
    el("summary", { textContent: t("splash.howto") }),
    el("div", { className: "ui-details-body" }, [el("ol", { className: "cee-splash-steps" }, [
      el("li", {}, tNodes("anim.step.copy", { folder: code(MEDIA_FOLDER) })),
      el("li", {}, tNodes("anim.step.load", { file: code(MOMENTS.load.file) })),
      el("li", {}, tNodes("anim.step.off", { file: code(MOMENTS.off.file) })),
      el("li", { textContent: t("anim.step.menu") }),
    ])]),
  ]);

  // ---- Onto the device ------------------------------------------------------------------------------------------
  /** The file of a clip, or null with a toast when it is too large. */
  function fileOf(clip) {
    const { bytes, size } = clipToFile(clip);
    if (!bytes) toast(t("anim.tooBig", { size: kb(size), max: number(MAX_BYTES / 1024) }), "error");
    return bytes;
  }
  const download = (bytes, moment) => saveFile(bytes, moment.file, { analytics: { feature: "splash", item_id: moment.item }, note: t("splash.anim.downloadNote", { folder: MEDIA_FOLDER }) });
  async function writeCard(clip) {
    const bytes = fileOf(clip);
    if (!bytes) return;
    const moment = MOMENTS[clip.when];
    const finish = beginTransfer({ feature: "splash", route: "sd" });
    try {
      const done = await writeMedia(moment.file, bytes);
      finish(done === "written" ? "success" : done === "cancelled" ? "cancelled" : "unavailable");
      if (done === "written") toast(t(moment.written, { file: moment.file, folder: MEDIA_FOLDER }), "ok");
      else if (done === "readonly") { toast(t("splash.anim.readonly", { folder: MEDIA_FOLDER }), "info"); download(bytes, moment); }
    } catch (e) {
      finish("error", { error_code: "failed" });
      toast(t("splash.anim.writeFailed", { error: e?.message ?? String(e) }), "error");
    }
  }
  /** The three ways to the device for the clip `clipNow()` gives; `when()` tells which of the two files it is. */
  function deviceButtons(prefix, clipNow, when) {
    const usb = mediaUsbButton({
      id: `${prefix}-usb`, file: () => MOMENTS[when()].file, bytes: async () => fileOf(await clipNow()), session, toast,
      done: () => t(MOMENTS[when()].usbWritten),
    });
    const card = el("button", { type: "button", className: "btn", id: `${prefix}-write`, onclick: async () => writeCard(await clipNow()) }, [icon("folder"), t("splash.anim.write")]);
    const save = el("button", { type: "button", className: "btn", id: `${prefix}-download`, onclick: async () => {
      const clip = await clipNow();
      const bytes = fileOf(clip);
      if (bytes) download(bytes, MOMENTS[clip.when]);
    } }, [icon("download"), t("splash.anim.download")]);
    return { nodes: [usb.node, card, save], render: usb.render };
  }

  // ---- Start: how to begin, and the own animations ----------------------------------------------------------------
  const fileInput = el("input", { type: "file", id: "cee-anim-file", accept: ".gif,.GIF,.png,.PNG,.jpg,.JPG,.jpeg,.JPEG,.webp,.bmp,.BMP,.blla", multiple: true, hidden: true });
  const importCard = startCard("cee-anim-import", "folder", t("anim.create.import"), t("anim.create.import.text"), () => fileInput.click());
  importCard.addEventListener("dragover", e => e.preventDefault());
  importCard.addEventListener("drop", e => { e.preventDefault(); void importFiles([...e.dataTransfer?.files ?? []]); });
  fileInput.addEventListener("change", () => { void importFiles([...fileInput.files]).finally(() => { fileInput.value = ""; }); });
  const mine = el("ul", { className: "ui-card-grid cee-grid-screens", id: "cee-anim-mine" });
  const mineEmpty = el("p", { className: "muted", id: "cee-anim-mine-empty", textContent: t("anim.mine.empty") });
  const startPage = el("div", { className: "cee-home", id: "cee-anim-page-start" }, [
    el("div", { className: "cee-sec" }, [
      el("h1", { className: "cee-home-title", textContent: t("nav.anim") }),
      el("p", { textContent: t("studio.anim.text") }),
      el("ul", { className: "ui-card-grid cee-grid-three", id: "cee-anim-start" }, [
        startCard("cee-anim-new", "plus", t("bk.create.new"), t("anim.create.new.text"), async () => { if (await mayReplace()) openEditor({}); }),
        startCard("cee-anim-from-presets", "grid", t("bk.create.preset"), t("anim.create.preset.text"), () => show("presets")),
        importCard,
      ]),
      fileInput,
    ]),
    el("section", { className: "cee-catalog-group", id: "cee-anim-own" }, [el("h2", { className: "cee-catalog-group-title", textContent: t("anim.mine") }), mineEmpty, mine]),
  ]);
  function renderMine() {
    const list = readOwn();
    mine.hidden = !list.length;
    mineEmpty.hidden = !mine.hidden;
    mine.replaceChildren(...list.map(item => card({ id: item.id, title: item.title, note: MOMENTS[item.when].title, clip: async () => unpackClip(item) }, async () => {
      if (await mayReplace()) openEditor({ name: item.title, clip: unpackClip(item), id: item.id });
    }, trashButton(t("bk.remove", { name: item.title }), () => remove(item)))));
  }
  async function remove(item) {
    const yes = window.ui?.confirm ? await window.ui.confirm({ title: t("bk.remove.title", { name: item.title }), text: t("anim.remove.text"), confirmLabel: t("common.remove"), danger: true }) : true;
    if (!yes) return;
    writeOwn(readOwn().filter(o => o.id !== item.id));
    if (ownId === item.id) ownId = null;
    renderMine();
    toast(t("bk.removed", { name: item.title }), "ok");
  }

  // ---- Presets ------------------------------------------------------------------------------------------------------
  const presetsPage = el("div", { className: "cee-home", id: "cee-anim-page-presets" }, [
    el("h1", { className: "cee-home-title", textContent: t("anim.presets") }),
    ...Object.entries(MOMENTS).map(([when, moment]) => el("section", { className: "cee-catalog-group" }, [
      el("h2", { className: "cee-catalog-group-title", textContent: t(moment.title) }),
      el("ul", { className: "ui-card-grid cee-grid-screens", id: `cee-anim-presets-${when}` }, PRESETS.filter(p => p.when === when).map(p => card(p, () => openDetail(p)))),
    ])),
  ]);

  let detail = null;
  const detailHead = el("div", { className: "cee-detail-head", id: "cee-anim-detail-head" });
  const detailPage = el("div", { className: "cee-bk-page cee-detail", id: "cee-anim-page-detail" }, [
    el("button", { type: "button", className: "cee-text-link cee-detail-back", id: "cee-anim-detail-back", textContent: t("plugins.back"), onclick: () => show("presets") }),
    detailHead,
    howto("cee-anim-detail-howto"),
  ]);
  async function openDetail(item) {
    let clip;
    try { clip = await item.clip(); } catch { toast(t("splash.loadFailed", { src: titleOf(item) }), "error"); return; }
    const big = el("canvas", { className: "cee-splash-preview", id: "cee-anim-detail-screen", width: SPLASH_W, height: SPLASH_H });
    big.setAttribute("role", "img");
    big.setAttribute("aria-label", t("anim.thumb", { title: titleOf(item) }));
    const plays = player(big);
    const toggle = playButton("cee-anim-detail-play", plays, () => clip, () => plays.rest(clip));
    // Blechy and the empty window come from the firmware: the file only says so.
    const ways = deviceButtons("cee-anim-detail", async () => (item.flags ? { ...clip, run: "once", pictures: [blankPicture()], flags: item.flags } : clip), () => item.when);
    const edit = item.still ? null : el("button", { type: "button", className: "btn cee-primary", id: "cee-anim-detail-edit", textContent: t("common.edit"), onclick: async () => {
      if (await mayReplace()) openEditor({ name: titleOf(item), clip });
    } });
    detail = { title: titleOf(item), render: ways.render };
    detailHead.replaceChildren(big, el("div", { className: "cee-detail-text" }, [
      el("h2", { className: "cee-detail-title", id: "cee-anim-detail-title", textContent: titleOf(item) }),
      item.text ? el("p", { textContent: t(item.text) }) : null,
      el("dl", { className: "cee-detail-facts" }, [
        el("dt", { textContent: t("anim.fact.when") }), el("dd", { textContent: t(MOMENTS[item.when].title) }),
        ...(item.still ? [] : [el("dt", { textContent: t("anim.fact.pictures") }), el("dd", { textContent: String(clip.pictures.length) })]),
      ]),
      el("div", { className: "actions" }, [item.still ? null : toggle.node, edit, ...ways.nodes]),
    ]));
    show("detail");
    if (item.still || reducedMotion()) plays.rest(clip); else toggle.play();
  }

  /** Play and pause for `plays`; `rested` runs when it stops. */
  function playButton(id, plays, clipNow, rested) {
    const node = iconButton(id, "play", t("splash.anim.play"));
    const mark = on => {
      node.replaceChildren(icon(on ? "pause" : "play"));
      node.title = t(on ? "splash.anim.pause" : "splash.anim.play");
      node.setAttribute("aria-label", node.title);
    };
    const play = () => { plays.play(clipNow(), { ended: () => { mark(false); rested(); } }); mark(true); };
    node.addEventListener("click", () => { if (plays.playing()) plays.stop(); else play(); });
    return { node, play };
  }

  // ---- Editor ---------------------------------------------------------------------------------------------------------
  let ownId = null;
  let kept = null;       // what was open or saved last, to tell unsaved changes
  let editing = false;
  // A picture of the list is { pixels, node }, and { source } while it is as imported, so the settings for all can cut it anew.
  let items = [];
  let at = 0;
  let keepTool = false;

  const name = el("input", { className: "cee-bk-name", id: "cee-anim-name", type: "text", maxLength: NAME_MAX, spellcheck: false, autocomplete: "off", placeholder: t("anim.own") });
  name.setAttribute("aria-label", t("anim.name"));
  const title = () => name.value.trim() || t("anim.own");

  const board = pixelEditor({ id: "cee-anim", toast, changed: drawnOn });
  const screen = el("canvas", { className: "cee-splash-preview cee-anim-screen", id: "cee-anim-screen", width: SPLASH_W, height: SPLASH_H, hidden: true });
  screen.setAttribute("role", "img");
  screen.setAttribute("aria-label", t("anim.playing"));
  board.stage.append(screen);
  const plays = player(screen, index => mark(index));
  const play = playButton("cee-anim-play", plays, () => { screen.hidden = false; return clipNow(); }, () => { screen.hidden = true; mark(at); });
  screen.addEventListener("pointerdown", e => e.preventDefault());
  board.node.addEventListener("pointerdown", () => plays.stop());

  const strip = el("div", { className: "cee-anim-strip", id: "cee-anim-strip", role: "group" });
  strip.setAttribute("aria-label", t("splash.anim.frames"));
  const prev = iconButton("cee-anim-prev", "chevronLeft", t("anim.prev"));
  const next = iconButton("cee-anim-next", "chevronRight", t("anim.next"));
  const where = el("span", { className: "cee-anim-at", id: "cee-anim-at" });
  const act = (id, glyph, text) => el("button", { type: "button", className: "btn", id }, [icon(glyph), text]);
  const add = act("cee-anim-add", "plus", t("anim.add"));
  const copy = act("cee-anim-copy", "layers", t("anim.copy"));
  const cut = act("cee-anim-delete", "trash", t("anim.delete"));
  const left = act("cee-anim-left", "arrowLeft", t("anim.left"));
  const right = act("cee-anim-right", "arrowRight", t("anim.right"));
  for (const [button, by] of [[prev, -1], [next, 1]]) button.addEventListener("click", () => { plays.stop(); if (items[at + by]) select(at + by); });
  add.addEventListener("click", () => insertAfter(blankPicture()));
  copy.addEventListener("click", () => insertAfter(items[at].pixels));
  left.addEventListener("click", () => move(-1));
  right.addEventListener("click", () => move(1));
  cut.addEventListener("click", () => {
    items.splice(at, 1);
    if (!items.length) items.push({ pixels: blankPicture() });
    listChanged(Math.min(at, items.length - 1));
  });

  const when = segmented("cee-anim-when", Object.entries(MOMENTS).map(([value, m]) => [value, t(m.title)]), t("anim.when"));
  const run = segmented("cee-anim-run", [["once", t("anim.run.once")], ["circle", t("anim.run.circle")]], t("anim.run"));
  const seconds = segmented("cee-anim-seconds", SECONDS.map(s => [String(s), t("splash.off.seconds", { n: s })]), t("splash.off.duration"));
  const from = el("input", { type: "number", id: "cee-anim-from", min: 1, value: 1 });
  const fromField = el("div", { className: "ui-field", id: "cee-anim-from-field" }, [
    el("label", { className: "ui-field-label", htmlFor: from.id, textContent: t("anim.from") }),
    el("div", { className: "ui-input cee-anim-number" }, [from]),
  ]);
  const secondsField = field(t("splash.off.duration"), seconds.node, "cee-anim-seconds-field");
  const runHelp = el("p", { className: "ui-field-help", id: "cee-anim-run-help" });
  run.node.setAttribute("aria-describedby", runHelp.id);
  for (const input of [...when.inputs, ...run.inputs, ...seconds.inputs, from]) input.addEventListener("change", settingsChanged);

  const threshold = el("input", { type: "range", className: "ui-range", id: "cee-anim-threshold", min: 1, max: 254, value: 128 });
  const thresholdOut = el("output", { className: "ui-range-value", htmlFor: threshold.id, textContent: "128" });
  const dither = switchOf("cee-anim-dither", t("splash.dither"));
  const invert = switchOf("cee-anim-invert", t("splash.invert"));
  const tune = el("details", { className: "ui-details", id: "cee-anim-tune" }, [
    el("summary", { textContent: t("anim.tune") }),
    el("div", { className: "ui-details-body cee-anim-tune" }, [
      el("div", { className: "ui-field" }, [el("label", { className: "ui-field-label", htmlFor: threshold.id }, tNodes("splash.threshold", { value: thresholdOut })), threshold]),
      dither.node, invert.node,
    ]),
  ]);
  threshold.addEventListener("input", () => { thresholdOut.textContent = threshold.value; cutAnew(); });
  for (const s of [dither, invert]) s.input.addEventListener("change", cutAnew);

  const sizeText = el("p", { className: "ui-field-error", id: "cee-anim-too-big" });
  sizeText.setAttribute("role", "status");
  const thin = el("button", { type: "button", className: "btn", id: "cee-anim-thin", textContent: t("anim.thin"), onclick: () => {
    const clip = thinned(clipNow());
    items = items.filter((_, i) => i % 2 === 0);
    from.value = clip.from + 1;
    listChanged(Math.floor(at / 2));
  } });
  const tooBig = el("div", { className: "cee-anim-too-big", hidden: true }, [sizeText, thin]);

  const ways = deviceButtons("cee-anim", async () => clipNow(), () => when.value());
  const editorPage = el("div", { className: "cee-bk-page", id: "cee-anim-page-editor" }, [
    el("div", { className: "cee-bk-head" }, nameField(name)),
    board.node,
    el("div", { className: "cee-anim-list" }, [
      el("div", { className: "cee-anim-pager" }, [play.node, prev, where, next]),
      strip,
      el("div", { className: "cee-anim-tools" }, [add, copy, cut, left, right]),
    ]),
    el("div", { className: "cee-anim-settings" }, [field(t("anim.when"), when.node), field(t("anim.run"), run.node), fromField, secondsField, runHelp]),
    tune,
    tooBig,
    el("div", { className: "actions" }, [
      el("button", { type: "button", className: "btn cee-primary", id: "cee-anim-keep", textContent: t("common.save"), onclick: keep }),
      ...ways.nodes,
      el("button", { type: "button", className: "btn", id: "cee-anim-cancel", textContent: t("common.cancel"), onclick: leave }),
    ]),
    howto("cee-anim-howto"),
  ]);
  name.addEventListener("input", updateTrail);
  document.addEventListener("keydown", e => {
    if (!editorPage.hidden && visible(editorPage) && !plays.playing() && !e.target.closest?.("input[type=text], input[type=number], textarea, dialog")) board.key(e);
  });

  const clipNow = () => ({
    when: when.value(), run: run.value(), seconds: Number(seconds.value()),
    from: Math.max(0, Math.min(items.length - 1, (Math.round(Number(from.value)) || 1) - 1)),
    pictures: items.map(i => i.pixels),
  });

  // ---- the list of pictures
  const strips = typeof IntersectionObserver === "function" ? new IntersectionObserver(entries => {
    for (const e of entries) { e.target.shown = e.isIntersecting; e.target.draw(); }
  }, { root: strip, rootMargin: "100%" }) : null;
  /** The button of a picture in the list; it is drawn once it is in view, and anew when its pixels are others. */
  function stripNode(item) {
    const canvas = el("canvas", { className: "cee-splash-thumb", width: SPLASH_W, height: SPLASH_H });
    const node = el("button", { type: "button", className: "cee-anim-picture" }, [canvas, el("span")]);
    let drawnPixels = null;
    node.shown = !strips;
    node.draw = () => { if (node.shown && drawnPixels !== item.pixels && visible(node)) { drawnPixels = item.pixels; paint(canvas, drawnPixels); } };
    node.addEventListener("click", () => { plays.stop(); select(items.indexOf(item)); });
    strips?.observe(node);
    return node;
  }
  strip.addEventListener("keydown", e => {
    const to = { ArrowLeft: at - 1, ArrowRight: at + 1, Home: 0, End: items.length - 1 }[e.key];
    if (to === undefined || !items[to]) return;
    e.preventDefault();
    plays.stop();
    select(to);
    items[to].node.focus();
  });
  /** The picture `index` is the one on the display. */
  function mark(index) {
    items.forEach((item, i) => {
      const on = i === index;
      if (on) item.node.setAttribute("aria-current", "true"); else item.node.removeAttribute("aria-current");
      item.node.tabIndex = i === at ? 0 : -1;
    });
    const node = items[index]?.node;
    if (!node) return;
    where.textContent = t("anim.at", { n: index + 1, count: items.length });
    const over = node.offsetLeft + node.offsetWidth - strip.clientWidth - strip.scrollLeft;
    if (over > 0) strip.scrollLeft += over; else if (node.offsetLeft < strip.scrollLeft) strip.scrollLeft = node.offsetLeft;
  }
  function select(index) {
    at = index;
    board.open(items[at].pixels, t("splash.anim.editor.canvas", { n: at + 1 }), { keepTool });
    keepTool = true;
    prev.disabled = left.disabled = !at;
    next.disabled = right.disabled = at === items.length - 1;
    mark(at);
  }
  /** After pictures came, went or moved: the list, what depends on their number, and the picture that is open. */
  function listChanged(index) {
    plays.stop();
    for (const item of items) item.node ??= stripNode(item);
    strip.replaceChildren(...items.map((item, i) => {
      item.node.lastChild.textContent = String(i + 1);
      item.node.setAttribute("aria-label", t("splash.anim.frame", { n: i + 1 }));
      return item.node;
    }));
    add.disabled = copy.disabled = items.length >= MAX_PICTURES;
    from.max = items.length;
    if (Number(from.value) > items.length) from.value = items.length;
    tune.hidden = !items.some(i => i.source);
    select(index);
    settingsChanged();
  }
  function insertAfter(pixels) {
    items.splice(at + 1, 0, { pixels: Uint8Array.from(pixels) });
    listChanged(at + 1);
  }
  function move(by) {
    const [item] = items.splice(at, 1);
    items.splice(at + by, 0, item);
    listChanged(at + by);
  }
  /** The board shows something else than the open picture: it was drawn on. */
  function drawnOn() {
    const item = items[at];
    const pixels = board.pixels();
    if (!item || same(pixels, item.pixels)) return;
    item.pixels = Uint8Array.from(pixels);
    item.source = null;
    item.node.draw();
    measureSoon();
  }
  function cutAnew() {
    plays.stop();
    for (const item of items) if (item.source) {
      item.pixels = pixelsOf(item.source, { threshold: Number(threshold.value), dither: dither.input.checked, invert: invert.input.checked });
      item.node.draw();
    }
    select(at);
    measureSoon();
  }
  function settingsChanged() {
    const clip = clipNow();
    from.value = clip.from + 1;
    fromField.hidden = clip.run !== "circle" || items.length < 2;
    secondsField.hidden = clip.when !== "off";
    runHelp.textContent = t(MOMENTS[clip.when][clip.run]);
    ways.render();
    if (plays.playing()) play.play();
    measureSoon();
  }
  let measuring = 0;
  function measureSoon() {
    clearTimeout(measuring);
    measuring = setTimeout(() => {
      const { bytes, size } = clipToFile(clipNow());
      tooBig.hidden = !!bytes;
      sizeText.textContent = bytes ? "" : t("anim.tooBig", { size: kb(size), max: number(MAX_BYTES / 1024) });
    }, 200);
  }

  // ---- open, save, leave
  const snapshot = () => JSON.stringify([name.value, packClip(clipNow())]);
  const unsaved = () => editing && snapshot() !== kept;
  async function mayReplace() {
    if (!unsaved()) return true;
    return window.ui?.confirm ? window.ui.confirm({ title: t("bk.discard.title"), text: t("bk.discard.text"), confirmLabel: t("bk.discard"), danger: true }) : true;
  }
  /** Opens the editor: one empty picture, a `clip`, or `sources`, imported pictures. */
  function openEditor({ name: called = "", clip = null, id = null, sources = null, circle = false }) {
    ownId = id;
    name.value = called.slice(0, NAME_MAX);
    threshold.value = 128;
    thresholdOut.textContent = "128";
    window.ui?.syncRange?.(threshold);
    dither.input.checked = invert.input.checked = false;
    items = sources ? sources.map(source => ({ source, pixels: pixelsOf(source) })) : (clip?.pictures ?? [blankPicture()]).map(pixels => ({ pixels: Uint8Array.from(pixels) }));
    const how = clip ?? { when: "load", run: circle ? "circle" : "once", from: 0, seconds: 3 };
    for (const [choice, value] of [[when, how.when], [run, how.run], [seconds, String(how.seconds)]]) choice.inputs.find(i => i.value === value).checked = true;
    from.value = how.from + 1;
    editing = true;
    keepTool = false;
    show("editor");
    listChanged(0);
    kept = sources ? null : snapshot();
    if (items.length > 1 && !reducedMotion()) play.play();
  }
  function keep() {
    const list = readOwn();
    const index = list.findIndex(o => o.id === ownId);
    const entry = { id: index >= 0 ? ownId : `own-${Date.now()}`, title: title(), ...packClip(clipNow()) };
    if (index >= 0) list[index] = entry; else list.push(entry);
    if (!writeOwn(list)) { toast(t("splash.noStorage"), "error"); return; }
    ownId = entry.id;
    kept = snapshot();
    renderMine();
    toast(t("anim.saved", { name: entry.title }), "ok");
  }
  async function leave() {
    if (!await mayReplace()) return;
    editing = false;
    show("start");
  }
  async function importFiles(files) {
    if (!files.length || !await mayReplace()) return;
    const called = files[0].name.replace(/\.[^.]+$/, "");
    if (/\.blla$/i.test(files[0].name)) {
      try { openEditor({ name: called, clip: fileToClip(new Uint8Array(await files[0].arrayBuffer())) }); kept = null; }
      catch { toast(t("anim.badFile", { name: files[0].name }), "error"); }
      return;
    }
    const sources = [];
    for (const file of files.sort(byName)) {
      const bytes = new Uint8Array(await file.arrayBuffer());
      if (!isGif(bytes)) { sources.push(...await readPictures([file], toast)); continue; }
      try { sources.push(...gifPictures(bytes)); } catch { toast(t("splash.notImage", { name: file.name }), "error"); }
    }
    // A GIF is made to go round, pictures one by one tell how far the loading is.
    if (sources.length) openEditor({ name: called, sources: evenly(sources.length).map(i => sources[i]), circle: files.length === 1 && sources.length > 1 });
  }

  // ---- pages ------------------------------------------------------------------------------------------------------------
  const PAGES = { start: startPage, presets: presetsPage, detail: detailPage, editor: editorPage };
  let shown = "start";
  function updateTrail() {
    const catalog = { text: t("plugins.page.catalog"), go: () => show("presets") };
    setTrail({ start: [], presets: [catalog.text], detail: [catalog, detail?.title], editor: [title()] }[shown], () => (shown === "editor" ? leave() : show("start")));
  }
  function show(id) {
    shown = id;
    for (const [k, node] of Object.entries(PAGES)) node.hidden = k !== id;
    updateTrail();
    if (visible(root)) window.scrollTo?.({ top: 0, behavior: "instant" });
  }
  root.replaceChildren(...Object.values(PAGES));
  renderMine();
  show("start");

  return {
    /** The start of the page; an animation with unsaved changes stays open. */
    home() { show(unsaved() ? "editor" : "start"); },
    /** The USB buttons follow the connected Electribe. */
    sessionChanged() { ways.render(); detail?.render(); },
  };
}
