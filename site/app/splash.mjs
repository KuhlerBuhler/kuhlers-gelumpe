/**
 * The Splash Screen page: draw a start image, take one of the app's or import a picture; it becomes <name>.bmp in the card's
 * Media folder, where SPLASH IMPORT on the device takes it. Logic: src/splash-bmp.mjs, the board: pixel-editor.mjs.
 */
import { beginTransfer } from "./analytics-transfer.mjs";
import { el } from "./fields.mjs";
import { saveFile } from "./save-file.mjs";
import { writeMedia } from "./card-access.mjs";
import { mediaUsbButton } from "./media-usb.mjs";
import { toastFor } from "./toast.mjs";
import { toMono, grayOf, encodeBmp, SPLASH_W, SPLASH_H, SPLASH_FOLDER } from "../../src/splash-bmp.mjs";
import { splashFileName } from "../../src/usb-update.mjs";
import { BLECH } from "../../src/protocol.mjs";
import { t, tNodes } from "./i18n.mjs";
import { loadingAnimSection, POWER_OFF } from "./loading-anim.mjs";
import { icon } from "./icons.mjs";
import { segmented, nameField, startCard, trashButton } from "./controls.mjs";
import { pixelEditor } from "./pixel-editor.mjs";
import { creatorLine, creatorName } from "./creator.mjs";
/** An error of this page opens Blechy at its topic (data/rescue.mjs). */
const toast = toastFor("h:splash");

const STYLE = new URL("./splash.css", import.meta.url).href;

const KUHLER = "Kuhler Buhler";
/** The pictures that come with the app; the first is the one BLECHTRIBE brings, to get it back after SPLASH RESET.
 * The ones after "bars" come from the #splash-screens channel on Discord, with their creator's name there. */
export const GALLERY = [
  { id: "blechtribe", title: "BLECHTRIBE", note: "splash.gallery.default", creator: KUHLER, src: "img/splash/blechtribe.png" },
  { id: "blech", title: "BLECH", creator: KUHLER, src: "img/splash/blech.png" },
  { id: "blechy", title: "Blechy", creator: KUHLER, src: "img/splash/blechy.png" },
  { id: "blechy-winkt", get title() { return t("splash.gallery.wave"); }, creator: KUHLER, src: "img/splash/blechy-winkt.png" },
  { id: "kuhler", title: "KUHLER", creator: KUHLER, src: "img/splash/kuhler.png" },
  { id: "pads", get title() { return t("splash.gallery.pads"); }, creator: KUHLER, src: "img/splash/pads.png" },
  { id: "wave", get title() { return t("splash.gallery.waveform"); }, creator: KUHLER, src: "img/splash/wave.png" },
  { id: "bars", get title() { return t("splash.gallery.bars"); }, creator: KUHLER, src: "img/splash/bars.png" },
  { id: "psytrance", title: "Psytrance", creator: "Crank", src: "img/splash/psytrance.png" },
  { id: "psychosis", title: "Psychosis", creator: "Crank", src: "img/splash/psychosis.png" },
  { id: "watch-dogs", title: "Watch Dogs", creator: "Crank", src: "img/splash/watch-dogs.png" },
  { id: "muss-blechen", title: "MUSS BLECHEN", creator: "Acey", src: "img/splash/muss-blechen.png" },
  { id: "hardtekk", title: "HARDTEKK", creator: "Acey", src: "img/splash/hardtekk.png" },
  { id: "old-electribe", title: "ELECTRIBE", creator: "luzis", src: "img/splash/old-electribe.png" },
  { id: "emx-esx-blechtribe", title: "blechtribe EMX/ESX", creator: "Josie", src: "img/splash/emx-esx-blechtribe.png" },
  { id: "rules-for-terror", title: "Rules for Terror", creator: "VenganceTerror", src: "img/splash/rules-for-terror.png" },
];
const OWN = "cee.splash.own";
const ANIM_KEY = "cee.anim.page";

/** 0/1 per pixel to base64 of 1024 bytes and back: how an own picture is kept in this browser. */
export const packBits = pixels => btoa(String.fromCharCode(...Array.from({ length: pixels.length / 8 }, (_, i) => pixels.slice(i * 8, i * 8 + 8).reduce((b, p, k) => b | (p ? 0x80 >> k : 0), 0))));
export const unpackBits = text => Uint8Array.from({ length: SPLASH_W * SPLASH_H }, (_, i) => (atob(text).charCodeAt(i >> 3) >> (7 - (i & 7))) & 1);

const readOwn = () => { try { return JSON.parse(localStorage.getItem(OWN) ?? "[]"); } catch { return []; } };
const writeOwn = list => { try { localStorage.setItem(OWN, JSON.stringify(list)); return true; } catch { return false; } };

function saveBmp(pixels, name) {
  saveFile(encodeBmp(pixels), name, { type: "image/bmp", analytics: { feature: "splash", item_id: "custom" } });
}

/** A picture drawn to 128 x 64 and cut to one bit, the way the page and the device see it. */
export function pixelsOf(picture, { cover = false, threshold = 128, dither = false, invert = false } = {}) {
  const work = document.createElement("canvas");
  work.width = SPLASH_W;
  work.height = SPLASH_H;
  const g = work.getContext("2d");
  g.fillStyle = "#fff"; // raw-ok: the paper behind the picture before it is cut to one bit
  g.fillRect(0, 0, SPLASH_W, SPLASH_H);
  const scale = (cover ? Math.max : Math.min)(SPLASH_W / picture.width, SPLASH_H / picture.height);
  const w = picture.width * scale;
  const h = picture.height * scale;
  g.drawImage(picture, (SPLASH_W - w) / 2, (SPLASH_H - h) / 2, w, h);
  return toMono(grayOf(g.getImageData(0, 0, SPLASH_W, SPLASH_H).data), { threshold, dither, invert });
}

/**
 * Draws 0/1 pixels in the colours of the emulator's display. `dark` (the gallery) draws every picture on black ground:
 * the value most pixels have is the ground, the others are drawn light.
 */
export function paint(canvas, pixels, { dark = false } = {}) {
  const style = getComputedStyle(canvas);
  const c = canvas.getContext("2d");
  const paper = style.getPropertyValue("--cee-splash-paper").trim() || "white";
  const ink = style.getPropertyValue("--cee-splash-ink").trim() || "black";
  let set = 0;
  if (dark) for (const p of pixels) if (p) set++;
  const ground = dark ? (set * 2 > pixels.length ? 1 : 0) : 0;
  c.fillStyle = dark ? ink : paper;
  c.fillRect(0, 0, SPLASH_W, SPLASH_H);
  c.fillStyle = dark ? paper : ink;
  for (let i = 0; i < pixels.length; i++) if ((pixels[i] ? 1 : 0) !== ground) c.fillRect(i % SPLASH_W, Math.floor(i / SPLASH_W), 1, 1);
}

const loadImage = src => new Promise((resolve, reject) => {
  const img = new Image();
  img.onload = () => resolve(img);
  img.onerror = () => reject(new Error(t("splash.loadFailed", { src })));
  img.src = src;
});

export function switchOf(id, text) {
  const input = el("input", { type: "checkbox", role: "switch", id });
  return { input, node: el("label", { className: "ui-switch" }, [input, el("span", { className: "ui-switch-track", ariaHidden: "true" }), text]) };
}

/** Splash Screen in `root`, Animationen in `animRoot`: two pages that share the pictures and the way to the device. */
export function splashPage(root, animRoot, { sub = null, trail: setTrail = () => {}, animTrail = () => {}, device = null } = {}) {
  const session = () => (device?.session && !device.session.sender.disconnected ? device.session : null);
  if (!document.querySelector("link[data-cee-splash]")) {
    const css = el("link", { rel: "stylesheet", href: STYLE });
    css.setAttribute("data-cee-splash", "");
    document.head.append(css);
  }

  // ---- The pictures: the app's and the own ones of this browser ------------------------
  // One is drawn once it scrolls into view.
  const later = typeof IntersectionObserver === "function" ? new IntersectionObserver(entries => {
    for (const e of entries) if (e.isIntersecting) { later.unobserve(e.target); e.target.draw(); }
  }, { rootMargin: "200px" }) : null;
  const drawn = new Map();
  const pixelsFor = async item => {
    if (item.bits) return unpackBits(item.bits);
    if (!drawn.has(item.id)) drawn.set(item.id, pixelsOf(await loadImage(item.src)));
    return drawn.get(item.id);
  };
  // The app's pictures all stand on black in the gallery; an own one and a big one look as on the device.
  function thumb(item, dark) {
    const c = el("canvas", { className: "cee-splash-thumb ui-card-media", width: SPLASH_W, height: SPLASH_H });
    c.setAttribute("role", "img");
    c.setAttribute("aria-label", t("splash.thumb", { title: item.title }));
    c.draw = () => pixelsFor(item).then(p => paint(c, p, { dark })).catch(() => {});
    return c;
  }
  /** A card like the plugin catalog's (scripts.mjs catalogCard): the whole card opens the picture; `extra` sits on top of it. */
  function card(item, onOpen, extra = null) {
    const picture = thumb(item, !item.bits);
    if (later) later.observe(picture); else picture.draw();
    return el("li", { className: "ui-card ui-card--media", id: `cee-splash-item-${item.id}` }, [
      picture,
      el("h3", {}, el("button", { type: "button", className: "ui-card-link", textContent: item.title, onclick: onOpen })),
      item.note ? el("p", { className: "cee-catalog-category", textContent: t(item.note) }) : null,
      creatorLine(item.creator),
      extra,
    ]);
  }

  /** How a picture gets onto the device, folded away: one click on the chevron opens it. */
  const howto = id => el("details", { className: "ui-details", id }, [
    el("summary", { textContent: t("splash.howto") }),
    el("div", { className: "ui-details-body" }, [el("ol", { className: "cee-splash-steps" }, [
      el("li", {}, tNodes("splash.step.copy", { folder: el("code", { textContent: SPLASH_FOLDER }) })),
      el("li", { textContent: t("splash.step.import") }),
      el("li", { textContent: t("splash.step.see") }),
      el("li", {}, tNodes("splash.step.viewer", { folder: el("code", { textContent: SPLASH_FOLDER }) })),
    ])]),
  ]);

  // ---- Start: how to begin, and the own pictures ----------------------------------------
  const fileInput = el("input", { type: "file", id: "cee-splash-file", accept: "image/*", hidden: true });
  const importCard = startCard("cee-splash-import", "folder", t("splash.create.import"), t("splash.create.import.text"), () => fileInput.click());
  importCard.addEventListener("dragover", e => e.preventDefault());
  importCard.addEventListener("drop", e => { e.preventDefault(); void importPicture(e.dataTransfer?.files?.[0]); });
  const mine = el("ul", { className: "ui-card-grid cee-grid-screens", id: "cee-splash-mine" });
  const mineEmpty = el("p", { className: "muted", id: "cee-splash-mine-empty", textContent: t("splash.mine.empty") });
  const startPage = el("div", { className: "cee-home", id: "cee-splash-page-start" }, [
    el("div", { className: "cee-sec" }, [
      el("h1", { className: "cee-home-title", textContent: t("nav.splash") }),
      el("p", { textContent: t("studio.splash.text") }),
      el("ul", { className: "ui-card-grid cee-grid-three", id: "cee-splash-start" }, [
        startCard("cee-splash-new", "plus", t("bk.create.new"), t("splash.create.new.text"), async () => { if (await mayReplace()) openEditor({}); }),
        startCard("cee-splash-from-presets", "grid", t("bk.create.preset"), t("splash.create.preset.text"), () => show("presets")),
        importCard,
      ]),
      fileInput,
    ]),
    el("section", { className: "cee-catalog-group", id: "cee-splash-own" }, [el("h2", { className: "cee-catalog-group-title", textContent: t("splash.mine") }), mineEmpty, mine]),
  ]);
  function renderMine() {
    const list = readOwn();
    mine.hidden = !list.length;
    mineEmpty.hidden = !mine.hidden;
    mine.replaceChildren(...list.map(item => card(item, async () => {
      if (await mayReplace()) openEditor({ name: item.title, bits: unpackBits(item.bits), id: item.id });
    }, trashButton(t("bk.remove", { name: item.title }), () => remove(item)))));
  }
  async function remove(item) {
    const yes = window.ui?.confirm ? await window.ui.confirm({ title: t("bk.remove.title", { name: item.title }), text: t("splash.remove.text"), confirmLabel: t("common.remove"), danger: true }) : true;
    if (!yes) return;
    writeOwn(readOwn().filter(o => o.id !== item.id));
    if (ownId === item.id) ownId = null;
    renderMine();
    toast(t("bk.removed", { name: item.title }), "ok");
  }

  // ---- Presets --------------------------------------------------------------------------
  const presetsPage = el("div", { className: "cee-home", id: "cee-splash-page-presets" }, [
    el("div", { className: "cee-sec" }, [
      el("h1", { className: "cee-home-title", textContent: t("splash.presets") }),
      el("ul", { className: "ui-card-grid cee-grid-screens", id: "cee-splash-gallery" }, GALLERY.map(item => card(item, () => openDetail(item)))),
    ]),
  ]);

  /** One picture of the app: big, with its creator, the ways to the device, and the editor to change it. */
  let detailUsb = null;
  let detailName = "";
  const detailHead = el("div", { className: "cee-detail-head", id: "cee-splash-detail-head" });
  const detailPage = el("div", { className: "cee-bk-page cee-detail", id: "cee-splash-page-detail" }, [
    el("button", { type: "button", className: "cee-text-link cee-detail-back", id: "cee-splash-detail-back", textContent: t("plugins.back"), onclick: () => show("presets") }),
    detailHead,
    howto("cee-splash-detail-howto"),
  ]);
  function openDetail(item) {
    const big = thumb(item, false);
    const file = splashFileName(item.title);
    const download = el("button", { type: "button", className: "btn", id: "cee-splash-detail-download", textContent: t("common.download", { file }), onclick: async () => saveBmp(await pixelsFor(item), file) });
    const edit = el("button", { type: "button", className: "btn cee-primary", id: "cee-splash-detail-edit", textContent: t("common.edit") });
    edit.addEventListener("click", async () => {
      const bits = await pixelsFor(item);
      if (await mayReplace()) openEditor({ name: item.title, bits });
    });
    detailUsb = mediaUsbButton({ id: "cee-splash-detail-usb", file, bytes: async () => encodeBmp(await pixelsFor(item)), session, toast, done: () => t("splash.usbWritten", { file }) });
    detailHead.replaceChildren(big, el("div", { className: "cee-detail-text" }, [
      el("h2", { className: "cee-detail-title", id: "cee-splash-detail-title", textContent: item.title }),
      el("dl", { className: "cee-detail-facts" }, [
        el("dt", { textContent: t("plugins.by") }), el("dd", {}, creatorName(item.creator)),
        ...(item.note ? [el("dt", { textContent: t("splash.fact.kind") }), el("dd", { textContent: t(item.note) })] : []),
        el("dt", { textContent: t("splash.fact.size") }), el("dd", { textContent: t("splash.fact.sizeValue", { file }) }),
      ]),
      el("div", { className: "actions" }, [edit, detailUsb.node, download]),
    ]));
    big.draw();
    detailName = item.title;
    show("detail");
  }

  // ---- Editor ---------------------------------------------------------------------------
  let photo = null;      // the imported picture, cut to one bit anew whenever one of its settings changes
  let ownId = null;      // the own picture that is open
  let kept = null;       // what was open or saved last, to tell unsaved changes
  let editing = false;
  const name = el("input", { className: "cee-bk-name", id: "cee-splash-name", type: "text", maxLength: BLECH.NAME_MAX, spellcheck: false, autocomplete: "off", placeholder: t("splash.ownPicture") });
  name.setAttribute("aria-label", t("splash.name"));
  const title = () => name.value.trim() || t("splash.ownPicture");
  const file = () => splashFileName(title());
  const board = pixelEditor({ id: "cee-splash", onChange: () => { convert.hidden = !photo || !board.showsBase(); } });

  const fit = segmented("cee-splash-fit", [["contain", t("splash.fit.contain")], ["cover", t("splash.fit.cover")]], t("splash.fit"));
  const threshold = el("input", { type: "range", className: "ui-range", id: "cee-splash-threshold", min: 1, max: 254, value: 128 });
  const thresholdOut = el("output", { className: "ui-range-value", htmlFor: "cee-splash-threshold", textContent: "128" });
  const dither = switchOf("cee-splash-dither", t("splash.dither"));
  const convert = el("div", { className: "cee-splash-convert", id: "cee-splash-convert", hidden: true }, [
    el("div", { className: "ui-field" }, [el("span", { className: "ui-field-label", textContent: t("splash.fit") }), fit.node]),
    el("div", { className: "ui-field" }, [el("label", { className: "ui-field-label", htmlFor: "cee-splash-threshold" }, tNodes("splash.threshold", { value: thresholdOut })), threshold]),
    dither.node,
  ]);
  const cut = () => pixelsOf(photo, { cover: fit.value() === "cover", threshold: Number(threshold.value), dither: dither.input.checked });
  for (const input of [...fit.inputs, dither.input]) input.addEventListener("change", () => board.setBase(cut()));
  threshold.addEventListener("input", () => { thresholdOut.textContent = threshold.value; board.setBase(cut()); });

  const bytes = () => encodeBmp(board.pixels());
  const save = el("button", { type: "button", className: "btn cee-primary", id: "cee-splash-keep", textContent: t("common.save"), onclick: keep });
  const download = el("button", { type: "button", className: "btn", id: "cee-splash-download", onclick: () => saveBmp(board.pixels(), file()) });
  const toCard = el("button", { type: "button", className: "btn", id: "cee-splash-write", onclick: writeCard }, [icon("folder"), t("splash.write")]);
  const usb = mediaUsbButton({ id: "cee-splash-usb", file, bytes, session, toast, done: written => t("splash.usbWritten", { file: written }) });
  const editorPage = el("div", { className: "cee-bk-page", id: "cee-splash-page-editor" }, [
    el("div", { className: "cee-bk-head" }, nameField(name)),
    board.node,
    convert,
    el("div", { className: "actions" }, [save, download, toCard, usb.node, el("button", { type: "button", className: "btn", id: "cee-splash-cancel", textContent: t("common.cancel"), onclick: leave })]),
    howto("cee-splash-howto"),
  ]);
  name.addEventListener("input", renderName);
  document.addEventListener("keydown", e => {
    if (!editorPage.hidden && editorPage.getClientRects().length && !e.target.closest?.("input[type=text], textarea, dialog")) board.key(e);
  });

  function renderName() {
    download.textContent = t("common.download", { file: file() });
    updateTrail();
  }
  const snapshot = () => JSON.stringify([name.value, packBits(board.pixels())]);
  const unsaved = () => editing && snapshot() !== kept;
  /** Whether the picture in the editor may go: unsaved changes ask first. */
  async function mayReplace() {
    if (!unsaved()) return true;
    return window.ui?.confirm ? window.ui.confirm({ title: t("bk.discard.title"), text: t("bk.discard.text"), confirmLabel: t("bk.discard"), danger: true }) : true;
  }
  /** Opens the editor: empty, with `bits` (one of the app's pictures or the own one `id`), or with an imported `picture`. */
  function openEditor({ name: called = "", bits = null, id = null, picture = null }) {
    photo = picture;
    ownId = id;
    name.value = called.slice(0, name.maxLength);
    fit.inputs[0].checked = true;
    threshold.value = 128;
    thresholdOut.textContent = "128";
    dither.input.checked = false;
    board.open(photo ? cut() : bits, t("draw.board"));
    // An imported picture is not kept anywhere yet, so leaving it asks.
    kept = photo ? null : snapshot();
    editing = true;
    renderName();
    show("editor");
  }
  /** Saves into this browser: over the own picture it came from, or as a new one. */
  function keep() {
    const list = readOwn();
    const at = list.findIndex(o => o.id === ownId);
    const entry = { id: at >= 0 ? ownId : `own-${Date.now()}`, title: title(), bits: packBits(board.pixels()) };
    if (at >= 0) list[at] = entry; else list.push(entry);
    if (!writeOwn(list)) { toast(t("splash.noStorage"), "error"); return; }
    ownId = entry.id;
    kept = snapshot();
    renderMine();
    toast(t("splash.saved", { name: entry.title }), "ok");
  }
  /** Abbrechen: closes the open picture and goes back to the start of the page. */
  async function leave() {
    if (!await mayReplace()) return;
    editing = false;
    show("start");
  }
  async function writeCard() {
    const target = file();
    const finish = beginTransfer({ feature: "splash", route: "sd" });
    try {
      const done = await writeMedia(target, bytes());
      finish(done === "written" ? "success" : done === "cancelled" ? "cancelled" : "unavailable");
      if (done === "written") toast(t("splash.written", { file: target, folder: SPLASH_FOLDER }), "ok");
      else if (done === "readonly") { toast(t("splash.readonly", { folder: SPLASH_FOLDER }), "info"); saveBmp(board.pixels(), target); }
    } catch (e) {
      finish("error", { error_code: "failed" });
      toast(t("splash.writeFailed", { error: e?.message ?? String(e) }), "error");
    }
  }
  async function importPicture(picked) {
    if (!picked || !await mayReplace()) return;
    const url = URL.createObjectURL(picked);
    try {
      openEditor({ name: picked.name.replace(/\.[^.]+$/, ""), picture: await loadImage(url) });
    } catch {
      toast(t("splash.notImage", { name: picked.name }), "error");
    } finally {
      URL.revokeObjectURL(url);
    }
  }
  fileInput.addEventListener("change", () => {
    const picked = fileInput.files?.[0];
    void importPicture(picked).finally(() => { fileInput.value = ""; });
  });

  // ---- pages ----------------------------------------------------------------------------
  const PAGES = { start: startPage, presets: presetsPage, detail: detailPage, editor: editorPage };
  let shown = "start";
  function updateTrail() {
    const catalog = { text: t("plugins.page.catalog"), go: () => show("presets") };
    const parts = { start: [], presets: [catalog.text], detail: [catalog, detailName], editor: [title()] }[shown];
    setTrail(parts, () => (shown === "editor" ? leave() : show("start")));
  }
  function show(id) {
    shown = id;
    for (const [k, node] of Object.entries(PAGES)) node.hidden = k !== id;
    updateTrail();
    if (root.getClientRects().length) window.scrollTo?.({ top: 0, behavior: "instant" });
  }
  root.replaceChildren(...Object.values(PAGES));
  renderMine();
  show("start");

  // ---- Animationen ------------------------------------------------------------------------
  const panels = ["anim", "off"].map(id => el("div", { className: "cee-design-panel", id: `cee-design-panel-${id}`, hidden: id === "off" }));
  const anim = loadingAnimSection({ session });
  panels[0].append(anim);
  const off = loadingAnimSection({ session, target: POWER_OFF });
  panels[1].append(off);
  animRoot.replaceChildren(el("h1", { className: "ui-sr-only", textContent: t("nav.anim") }), ...panels);

  const ANIM = [
    { id: "anim", title: t("splash.anim.page"), icon: "film" },
    { id: "off", title: t("splash.off.page"), icon: "power" },
  ];
  const animPages = sub?.pages("anim", { id: "cee-anim-pages", label: t("splash.animPages"), items: ANIM, pick: id => animPage(id) });
  function animPage(id, { scroll = true } = {}) {
    const at = ANIM.find(p => p.id === id) ?? ANIM[0];
    panels[0].hidden = at.id !== "anim";
    panels[1].hidden = at.id !== "off";
    animPages?.select(at.id);
    animTrail([at.title]);
    try { localStorage.setItem(ANIM_KEY, at.id); } catch {}
    if (scroll) window.scrollTo?.({ top: 0, behavior: "instant" });
  }
  let savedAnim = null;
  try { savedAnim = localStorage.getItem(ANIM_KEY); } catch {}
  animPage(savedAnim, { scroll: false });

  return {
    /** The start of the page; a picture with unsaved changes stays open. */
    home() { show(unsaved() ? "editor" : "start"); },
    /** The USB buttons follow the connected Electribe. */
    sessionChanged() { usb.render(); detailUsb?.render(); anim.sessionChanged(); off.sessionChanged(); },
  };
}
