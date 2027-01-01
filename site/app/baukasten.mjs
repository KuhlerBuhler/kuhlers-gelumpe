/**
 * The Studio: its home leads to everything one makes for the Electribe. Insert effects, master effects and modulation
 * types are built here from blocks, without knowing the firmware: each has a creator page (start empty, take a preset,
 * import a file, the own ones), its presets and the editor. The export puts them on places of the Electribe in the
 * collection e2sFx.all for the card (src/fx-collection.mjs). Single ones go out as .e2fx v2 files (src/fx-v2.mjs).
 * Needs no firmware until the export.
 */
import { el, fileAccept } from "./fields.mjs";
import { text as messageText } from "../../src/text.mjs";
import { toastFor } from "./toast.mjs";
import { saveFile } from "./save-file.mjs";
import { track } from "./analytics.mjs";
import { beginTransfer } from "./analytics-transfer.mjs";
import { icon } from "./icons.mjs";
import { inApp } from "./open-file.mjs";
import { nameField, startCard, trashButton } from "./controls.mjs";
import { dropzoneClear } from "./dropzone-clear.mjs";
import { knob } from "./fx-knob.mjs";
import { catalogBrowse, plain } from "./catalog-browse.mjs";
import { creatorLine, creatorName, metaFields, metaProblem } from "./creator.mjs";
import { clamp } from "./dials.mjs";
import { parseUnits } from "../../src/units.mjs";
import { fxText, readFx, fxFileName, fxToRecord } from "../../src/fx-v2.mjs";
import { parseCollection, collectionFor, targetFirmware, targetHardware, firmwarePresets, TARGETS as FIRMWARES, COLLECTION_FILE, COLLECTION_FOLDER, MOD_COUNT } from "../../src/fx-collection.mjs";
import { HACKTRIBE_PATCH_RAW, KORG_DOWNLOADS } from "../../src/patcher.mjs";
import { FX_CATALOG, MOD_CATALOG } from "../../data/fx/catalog.mjs";
import { GROUPS, unitLabel, paramLabel } from "../../data/fx/labels.mjs";
import { GROUPS as PARAM_GROUPS, labelFor } from "../../data/map/fx-labels.mjs";
import FINDINGS from "../../data/findings.mjs";
import { BLOCKS, field } from "../../src/map/index.mjs";
import { takenElsewhere } from "../../src/fx-collection.mjs";
import { readDeviceEffects, deviceFxNames, canWriteCollection, writeCollectionFile } from "../../src/device-fx.mjs";
import { REC } from "../../src/layout.mjs";
import { t, tNodes, localize } from "./i18n.mjs";
/** An error of this page opens Blechy at its topic (data/rescue.mjs). */
const toast = toastFor("h:effects");

const OWN = "cee.baukasten";
const SLOTS = "cee.baukasten.slots";
const STAGES = { mfx: ["mfx"], ifx: ["ifx1", "ifx2"] };
const SOURCES = [[1, "bk.source.lfo"], [0, "bk.source.eg"], [2, "bk.source.off"]];
const TARGETS = [[3, "bk.target.filter"], [1, "bk.target.pitch"], [2, "bk.target.osc"], [8, "bk.target.level"], [9, "bk.target.pan"], [10, "bk.target.ifx"], [0, "bk.target.none"]];
const CURVES = [[6, "bk.curve.sine", "M2 12c3-8 7-8 10 0s7 8 10 0"], [2, "bk.curve.triangle", "M2 18 7 6l5 12 5-12 5 12"], [1, "bk.curve.square", "M2 18V6h5v12h5V6h5v12h5"],
  [0, "bk.curve.saw", "M2 6l10 12V6l10 12"], [3, "bk.curve.sh", "M2 14h4V8h4v8h4v-6h4v4h4"], [4, "bk.curve.random", "M2 12l3-5 3 9 3-7 3 6 3-8 3 5"]];
const NS = "http://www.w3.org/2000/svg";

const RISKY = "cee.baukasten.risky";
const readRisky = () => { try { return localStorage.getItem(RISKY) === "1"; } catch { return false; } };
const writeRisky = on => { try { if (on) localStorage.setItem(RISKY, "1"); else localStorage.removeItem(RISKY); } catch {} };
// The firmware on the device the collection is for, as the user picked it on the export page; not the emulator's.
const DEVICE_FIRMWARE = "cee.baukasten.firmware";
const readDeviceFirmware = () => { try { const v = localStorage.getItem(DEVICE_FIRMWARE); return FIRMWARES.includes(v) ? v : null; } catch { return null; } };
const writeDeviceFirmware = v => { try { localStorage.setItem(DEVICE_FIRMWARE, v); } catch {} };
/** The names of the firmwares and why a file does not fit, as keys the i18n check can see. */
const DEVICE_NAME = { hacktribe: "bk.device.hacktribe", stock: "bk.device.stock", synth: "bk.device.synth" };
const DEVICE_ERROR = { zip: "bk.device.err.zip", device: "bk.device.err.device", build: "bk.device.err.build" };
const readOwn = () => { try { return JSON.parse(localStorage.getItem(OWN) ?? "[]"); } catch { return []; } };
const writeOwn = list => { try { localStorage.setItem(OWN, JSON.stringify(list)); return true; } catch { return false; } };

function wave(path) {
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("class", "cee-icon cee-bk-wave");
  svg.setAttribute("aria-hidden", "true");
  const p = document.createElementNS(NS, "path");
  p.setAttribute("d", path);
  svg.append(p);
  return svg;
}

/** A row of buttons that belong together, one pressed; `pick(value)` runs on a choice. */
function choices(id, label, options, pick) {
  const group = el("div", { className: "cee-bk-choices", id, role: "radiogroup" });
  group.setAttribute("aria-label", label);
  const buttons = options.map(([value, text, extra]) => {
    const b = el("button", { type: "button", className: "btn cee-bk-choice", role: "radio" }, [extra ?? null, el("span", { textContent: t(text) })]);
    b.dataset.value = String(value);
    b.addEventListener("click", () => pick(value));
    return b;
  });
  group.append(...buttons);
  return { node: group, set(value) { for (const b of buttons) b.setAttribute("aria-checked", String(b.dataset.value === String(value))); } };
}

/** The values a parameter takes on the device (data/map/fx-params.mjs); 0 to 127 where the map does not know. */
function rangeOf(kind, unit, name) {
  try {
    return field(`fx.${kind}.0x${unit.toString(16).padStart(2, "0")}.${name}`).range ?? [0, 127];
  } catch {
    return [0, 127];
  }
}

// Findings the stage2-memory patch removes are left out: the built effects are for current blechtribe firmware.
const OPEN = FINDINGS.filter(f => !f.fixedBy);
/** What a building block does behind another one in an insert effect, as measured (data/findings.mjs). */
const STAGE2 = new Map(FINDINGS.filter(f => f.kind === "stage2").map(f => [f.unit, f.fixedBy ? { ...f, verdict: "ok" } : f]));
const SOLO = new Map(OPEN.filter(f => f.kind === "stage1NeedsSolo").map(f => [f.unit, f]));
const STAGE2_WORD = { fatal: "bk.stage2.fatal", silent: "bk.stage2.silent" };
/** Pairs that failed in the DSP simulation (data/findings.mjs), by "first.unit"; the word when choosing stage 2, then stage 1. */
const PAIR = new Map(OPEN.filter(f => f.kind === "stage2Pair").map(f => [`${f.first}.${f.unit}`, f]));
const PAIR_WORD = { fatal: ["bk.pair2.fatal", "bk.pair1.fatal"], silent: ["bk.pair2.silent", "bk.pair1.silent"] };
const MAP_META = BLOCKS.get("fxRecord").meta;

const PARAM_ORDER = ["mix", "filter", "delay", "mod", "dyn", "room", "tone", "eq", "other"];
const KIND_WORD = { mfx: "bk.kind.mfx", ifx: "bk.kind.ifx", mod: "bk.kind.mod" };
const SLOT_COUNT_FX = 100;
/** The creators, one per kind: the page's title, what the kind is for, its icon, and the names of its presets and own pieces. */
const CREATORS = {
  ifx: { title: "bk.page.ifx", text: "studio.ifx.text", icon: "sliders", presets: "bk.plural.ifx", mine: "bk.mine.fx" },
  mfx: { title: "bk.page.mfx", text: "studio.mfx.text", icon: "layers", presets: "bk.plural.mfx", mine: "bk.mine.fx" },
  mod: { title: "bk.page.editorMod", text: "studio.mod.text", icon: "wave", presets: "bk.plural.mod", mine: "bk.mine.mod" },
};
/** The sub-items in the sidebar. The home opens with the entry itself; splash and anim are pages of the app. */
const PAGES = [["splash", "nav.splash", "image"], ["anim", "nav.anim", "film"], ...Object.entries(CREATORS).map(([id, c]) => [id, c.title, c.icon]), ["export", "bk.page.export", "download"]];
/** The home, section by section: a card opens a page of the app (`area`) or a creator (`creator`); without either the page is still to come. `app`: only in the app, `desktop`: only in the one for a computer. */
const HOME = [
  { id: "design", title: "nav.groupDesign", cards: [
    { id: "splash", title: "nav.splash", text: "studio.splash.text", icon: "image", area: "splash" },
    { id: "anim", title: "nav.anim", text: "studio.anim.text", icon: "film", area: "anim" },
    { id: "theme", title: "nav.theme", text: "studio.theme.text", icon: "palette" },
  ] },
  { id: "sound", title: "studio.sound", cards: [
    { id: "ifx", title: "studio.ifx", text: "studio.ifx.text", icon: "sliders", creator: "ifx" },
    { id: "mfx", title: "studio.mfx", text: "studio.mfx.text", icon: "layers", creator: "mfx" },
    { id: "mod", title: "bk.kind.mod", text: "studio.mod.text", icon: "wave", creator: "mod" },
  ] },
  { id: "workflow", title: "studio.workflow", cards: [
    { id: "plugins", title: "nav.scripts", text: "studio.plugins.text", icon: "code", area: "scripts" },
    { id: "editor", title: "plugins.page.editor", text: "studio.editor.text", icon: "scissors", area: "sample-editor" },
    { id: "stems", title: "nav.stems", text: "studio.stems.text", icon: "layers", area: "stems", app: true },
    { id: "sample-ai", title: "nav.sampleAi", text: "studio.sampleAi.text", icon: "sparkles", area: "sample-ai", app: true },
    { id: "samples", title: "nav.samples", text: "start.card.samples.hint", icon: "speaker", area: "sampleset" },
  ] },
];

/** The groups of the blocks (data/fx/labels.mjs) in the page's language, as keys the i18n check can see. */
const GROUP_WORD = { Hall: "bk.group.reverb", Echo: "bk.group.echo", Filter: "bk.group.filter", Bewegung: "bk.group.movement", Distortion: "bk.group.distortion", Dynamik: "bk.group.dynamics", Klang: "bk.group.tone", Spezial: "bk.group.special" };
const groupLabel = group => t(GROUP_WORD[group]);

/** The category of a piece, the word on its card under the title: the group of the first block, or what a modulation moves first. */
function categoryOf(preset) {
  if (preset.kind === "mod") {
    const slot = preset.slots.find(s => s.source !== 2 && s.target !== 0);
    const key = (slot ? TARGETS.find(([v]) => v === slot.target)?.[1] : null) ?? "bk.movement";
    return { key, label: t(key) };
  }
  const s = preset.stages.find(x => x.unit);
  if (!s) return { key: "", label: "" };
  const key = unitLabel(s.stage === "mfx" ? "mfx" : "ifx", s.unit, s.unitName)[1];
  return { key, label: groupLabel(key) };
}

/** Which slot holds which own effect in the export, per kind: {ifx: {"42": id}, mfx: {...}, mod: {...}}. */
const readSlots = () => { try { return { ifx: {}, mfx: {}, mod: {}, ...JSON.parse(localStorage.getItem(SLOTS) ?? "{}") }; } catch { return { ifx: {}, mfx: {}, mod: {} }; } };
const writeSlots = slots => { try { localStorage.setItem(SLOTS, JSON.stringify(slots)); return true; } catch { return false; } };
const newId = () => `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;

/** The own list as {id, kind, text}; an entry from before the sub-pages carried its slot, which moves to the export. */
function ownList() {
  const list = readOwn();
  if (!list.some(o => !o.id)) return list;
  const slots = readSlots();
  for (const o of list) {
    if (o.id) continue;
    o.id = newId();
    if (o.slot) slots[o.kind][o.slot] = o.id;
    delete o.slot;
  }
  writeOwn(list);
  writeSlots(slots);
  return list;
}

/**
 * @param {HTMLElement} root
 * @param {{presets?: object, sub?: object, trail?: (parts: string[]) => void, navbar?: (nodes: Node[]) => void, openArea?: (id: string) => void}} [options]
 *   presets: the panel of the Presets page (fx.mjs), which knows the slots and writes a record live
 *   device: the device panel (device.mjs); with a BLECHTRIBE session the export reads the effects from the device
 */
export function baukastenPage(root, { presets = null, device = null, sub = null, trail: setTrail = () => {}, navbar = () => {}, openArea = id => { location.hash = id; } } = {}) {
  // The title in the breadcrumb leads to the home.
  const trail = parts => setTrail(parts, () => page("home"));
  let raw = null;            // data/units.json as it is, for the defaults of a block
  let units = null;
  let kind = "ifx";          // what the open creator, presets, editor or detail page is about: ifx, mfx or mod
  let shown = null;
  let fx = null;             // the effect in the editor, .e2fx v2 values
  let fxId = null;           // the own entry it came from, null for a new one or a copy of the catalog
  let mod = null;
  let modId = null;
  let fxTarget = null;       // the slot this effect was loaded to on the device; the next load goes there without asking
  const snap = { fx: null, mod: null }; // the open piece as last opened or saved, so Abbrechen knows whether it loses anything

  async function loadUnits() {
    if (units) return units;
    const res = await fetch(new URL("../../data/units.json", import.meta.url));
    raw = await res.json();
    units = parseUnits(raw);
    return units;
  }
  const defaultsOf = (kind, id) => Object.fromEntries((raw[kind === "mfx" ? "mfx_device" : "ifx_device"][`0x${id.toString(16).padStart(2, "0")}`]?.params ?? [])
    .map(p => [p.name, parseInt(p.default, 16)]));
  const unitKind = stage => (stage === "mfx" ? "mfx" : "ifx");
  const parse = o => { const read = units ? readFx(o.text, units) : null; return read?.ok ? read.preset : JSON.parse(o.text); };

  /** The plugin catalog's card (scripts.mjs catalogCard): the whole card opens it; `extra` sits on top of the card (the trash can). */
  function card(preset, { creator = preset.creator, onOpen, extra = null, id = null }) {
    return el("li", { className: "ui-card", id }, [
      el("h3", {}, el("button", { type: "button", className: "ui-card-link", textContent: preset.name, onclick: onOpen })),
      el("p", { className: "cee-catalog-category", textContent: categoryOf(preset).label }),
      preset.description ? el("p", { className: "muted", textContent: localize(preset.description) }) : null,
      creatorLine(creator, preset.creatorUrl),
      extra,
    ]);
  }

  // ---- Home ---------------------------------------------------------------------------
  function homeCard({ id, title, text, icon: symbol, area, creator }) {
    const go = area ? () => openArea(area) : creator ? () => create(creator) : null;
    const name = go ? el("button", { type: "button", className: "ui-card-link", textContent: t(title), onclick: go }) : t(title);
    return el("li", { className: `ui-card${go ? "" : " ui-card--dashed"}`, id: `cee-studio-card-${id}` }, [
      el("div", { className: "ui-card-head" }, [icon(symbol), el("h3", {}, name)]),
      el("p", { textContent: t(text) }),
      go ? null : el("p", { className: "muted", textContent: t("nav.soon") }),
    ]);
  }
  const homePage = el("div", { className: "cee-home", id: "cee-bk-page-home" }, HOME.map(({ id, title, cards }) => el("section", { className: "cee-sec", id: `cee-studio-${id}` }, [
    el("h2", { textContent: t(title) }), el("ul", { className: "ui-card-grid cee-grid-three" }, cards.filter(card => !card.app || inApp()).map(homeCard)),
  ])));

  // ---- Presets ------------------------------------------------------------------------
  const browse = (id, items, order, words) => catalogBrowse({
    id, items, categoryOf, order, words,
    textOf: item => [item.name, localize(item.description), creatorName(item.creator)],
    card: item => card(item, { creator: item.creator, onOpen: () => openDetail(item) }),
  });
  const fxWords = { searchLabel: t("bk.catalog.searchLabel.fx"), all: t("bk.catalog.all.fx"), none: t("bk.catalog.none.fx") };
  const catalogs = {
    ifx: browse("cee-bk-ifx-catalog", FX_CATALOG.filter(item => item.kind === "ifx"), GROUPS, fxWords),
    mfx: browse("cee-bk-mfx-catalog", FX_CATALOG.filter(item => item.kind === "mfx"), GROUPS, fxWords),
    mod: browse("cee-bk-mod-catalog", MOD_CATALOG, TARGETS.map(([, key]) => key), { searchLabel: t("bk.catalog.searchLabel.mod"), all: t("bk.catalog.all.mod"), none: t("bk.catalog.none.mod") }),
  };
  const presetsTitle = el("h1", { className: "cee-home-title" });
  const presetsPage = el("div", { className: "cee-home", id: "cee-bk-page-presets" }, [el("div", { className: "cee-sec" }, [presetsTitle, ...Object.values(catalogs)])]);

  // ---- Editor: effect ---------------------------------------------------------------
  const blocks = el("div", { className: "cee-bk-blocks", id: "cee-bk-blocks" });
  const fxName = el("input", { className: "cee-bk-name", id: "cee-bk-fx-name", type: "text", maxLength: 15, spellcheck: false, autocomplete: "off", placeholder: t("bk.fx.name") });
  fxName.setAttribute("aria-label", t("bk.fx.nameLabel"));
  fxName.addEventListener("input", () => { if (fx) fx.name = fxName.value; });
  const fxKind = el("p", { className: "cee-bk-kind muted", id: "cee-bk-fx-kind" });
  const fxSave = el("button", { type: "button", className: "btn cee-primary", id: "cee-bk-fx-save", textContent: t("common.save") });
  const fxDownload = el("button", { type: "button", className: "btn", id: "cee-bk-fx-download", textContent: t("bk.downloadFile") });
  const fxLoad = el("button", { type: "button", className: "btn", id: "cee-bk-fx-load", textContent: t("bk.load") });
  const fxRetarget = el("button", { type: "button", className: "btn", id: "cee-bk-fx-retarget", textContent: t("bk.retarget"), hidden: true });
  let fxHelp = null;
  const fxMeta = metaFields("cee-bk-fx", () => fx);
  const fxEditor = el("div", { className: "cee-bk-builder", id: "cee-bk-fx-builder", hidden: true }, [
    el("div", { className: "cee-bk-head" }, [nameField(fxName), fxKind]),
    fxMeta.node,
    fxHelp = el("p", { className: "muted", id: "cee-bk-fx-help", textContent: t("bk.fx.help") }),
    blocks,
    el("div", { className: "actions" }, [fxSave, fxDownload, fxLoad, fxRetarget, el("button", { type: "button", className: "btn", id: "cee-bk-fx-cancel", textContent: t("common.cancel"), onclick: () => leave("fx") })]),
  ]);
  /** An empty piece of the kind in the editor. */
  function startNew() {
    if (kind === "mod") openMod({ name: "", depth: 64, speed: 64, curve: 6, slots: Array.from({ length: 5 }, () => ({ source: 2, target: 0, lo: 0, hi: 0, follow: 0 })) }, null);
    else openFx({ kind, name: "", stages: STAGES[kind].map(stage => ({ stage, unit: 0, unitName: "nofx_thru", params: {} })), map: [] }, null);
  }

  // The building blocks to choose from, by group; a dialog over the page.
  const palette = el("dialog", { className: "ui-dialog cee-bk-palette", id: "cee-bk-palette" });
  palette.setAttribute("aria-labelledby", "cee-bk-palette-title");
  const paletteBody = el("div", { className: "ui-dialog-body" });
  palette.append(el("form", { method: "dialog", className: "ui-dialog-box" }, [
    el("header", { className: "ui-dialog-head" }, el("h2", { className: "ui-dialog-title", id: "cee-bk-palette-title", textContent: t("bk.palette.title") })),
    paletteBody,
    el("footer", { className: "ui-dialog-foot" }, el("button", { type: "submit", className: "btn", value: "cancel", textContent: t("common.cancel") })),
  ]));
  document.body.append(palette);
  function choose(stage) {
    const kind = unitKind(stage);
    const all = [...units[kind].values()].filter(u => u.id !== 0 && u.unit !== "nofx_mute" && u.params.length);
    const other = fx.stages.find(x => x.stage === (stage === "ifx1" ? "ifx2" : "ifx1"));
    /** Why this block cannot go here, or null. */
    const barred = u => {
      if (stage === "ifx2" && STAGE2_WORD[STAGE2.get(u.id)?.verdict]) return t(STAGE2_WORD[STAGE2.get(u.id).verdict]);
      if (stage === "ifx2" && SOLO.has(other?.unit)) return t("bk.solo1");
      if (stage === "ifx1" && other?.unit && SOLO.has(u.id)) return t("bk.solo");
      const pair = other?.unit ? PAIR.get(stage === "ifx2" ? `${other.unit}.${u.id}` : `${u.id}.${other.unit}`) : null;
      if (pair) return t(PAIR_WORD[pair.verdict][stage === "ifx2" ? 0 : 1], { unit: localize(unitLabel(kind, other.unit, other.unitName)[0]) });
      return null;
    };
    // The user may lift the bar for a test on purpose; it stays on in this browser until switched off.
    const risk = el("input", { type: "checkbox", id: "cee-bk-risky", role: "switch", checked: readRisky() });
    risk.addEventListener("change", () => { writeRisky(risk.checked); choose(stage); });
    const riskRow = stage === "ifx2" || (stage === "ifx1" && other?.unit) ? el("div", { className: "cee-bk-risky" }, [
      el("label", { className: "ui-switch" }, [risk, el("span", { className: "ui-switch-track", ariaHidden: "true" }), t("bk.risky")]),
      el("p", { className: "ui-field-help", textContent: t("bk.risky.help") }),
    ]) : null;
    paletteBody.replaceChildren(riskRow, ...GROUPS.map(group => {
      const here = all.filter(u => unitLabel(kind, u.id, u.unit)[1] === group);
      if (!here.length) return null;
      return el("section", { className: "cee-bk-group" }, [
        el("h3", { textContent: groupLabel(group) }),
        el("div", { className: "cee-bk-units" }, here.map(u => el("button", { type: "button", className: `btn cee-bk-unit${barred(u) ? " cee-bk-unit-risky" : ""}`, disabled: !!barred(u) && !risk.checked, title: barred(u) ?? "", onclick: () => {
          const s = fx.stages.find(x => x.stage === stage);
          Object.assign(s, { unit: u.id, unitName: u.unit, params: defaultsOf(kind, u.id) });
          palette.close();
          renderFx();
        } }, [el("strong", { textContent: localize(unitLabel(kind, u.id, u.unit)[0]) }), el("span", { className: "muted", textContent: barred(u) ?? (stage === "ifx2" && STAGE2.get(u.id)?.verdict !== "ok" ? t("bk.untested2", { unit: u.unit }) : u.unit) })]))),
      ]);
    }).filter(Boolean));
    if (window.ui?.openDialog) window.ui.openDialog(palette); else palette.showModal?.();
  }

  function renderFx() {
    if (!fx) return;
    fxName.value = fx.name;
    fxMeta.set(fx);
    fxKind.textContent = t(KIND_WORD[fx.kind]);
    const knobs = new Map();
    blocks.replaceChildren(...blockCards(fx, { knobs }), mapSection(fx, { knobs }));
    // The explanation is for an effect built from scratch; one that already has its blocks needs none.
    fxHelp.hidden = fx.stages.some(s => s.unit);
  }

  /**
   * Steuerung: which control moves which parameter between two values, as on the device's own presets. A new row
   * copies a used one when the record is written (src/fx-v2.mjs), so it never comes from zeros. The knob a row moves
   * shows the stretch as a ring.
   */
  function mapSection(piece, { readOnly = false, pre = "cee-bk", knobs = new Map() } = {}) {
    const kind = piece.kind === "mfx" ? "mfx" : "ifx";
    const sources = MAP_META.sources.filter(x => x[kind]);
    const chains = MAP_META.chains.filter(c => !c.stage || (kind === "mfx" ? c.stage === "mfx" : c.stage !== "mfx"));
    const rows = el("div", { className: "cee-fxmap", id: `${pre}-map` });
    const rings = () => {
      for (const k of knobs.values()) k.span(null);
      for (const row of piece.map) knobs.get(targetOf(row))?.span(row.low, row.high);
    };
    const draw = () => {
      rows.replaceChildren(...piece.map.map((row, n) => {
        const select = (key, options, word) => {
          const box = el("select", { className: "select", disabled: readOnly });
          box.setAttribute("aria-label", t("presets.map.row", { label: word, row: n + 1 }));
          for (const o of options) box.append(el("option", { value: String(o.raw), textContent: localize(o.label) }));
          if (!options.some(o => o.raw === row[key])) box.append(el("option", { value: String(row[key]), textContent: t("presets.map.unknownValue", { value: row[key] }) }));
          box.value = String(row[key]);
          box.addEventListener("change", () => { row[key] = Number(box.value); if (key === "chain") row.param = 0; if (key === "chain" || key === "source") draw(); else rings(); });
          return box;
        };
        const chain = chains.find(c => c.raw === row.chain);
        const stage = chain?.stage ? piece.stages.find(x => x.stage === chain.stage) : null;
        const params = stage?.unit ? (units[unitKind(stage.stage)].get(stage.unit)?.params ?? []).map(x => ({ raw: x.index, label: paramLabel(x.name) })) : [];
        const number = (key, word) => {
          const box = el("input", { type: "number", className: "input cee-num", min: 0, max: 127, step: 1, value: String(row[key]), readOnly });
          box.setAttribute("aria-label", t("presets.map.row", { label: word, row: n + 1 }));
          box.addEventListener("change", () => { row[key] = Math.max(0, Math.min(127, Math.round(Number(box.value) || 0))); box.value = String(row[key]); rings(); });
          return box;
        };
        // A control with two states (the touchpad held or not, the FX switch, play) sets one value per state.
        const states = sources.find(x => x.raw === row.source)?.states?.[kind];
        const [off, on] = states ? states.map(s => localize(s)) : [t("presets.map.from"), t("presets.map.to")];
        return el("div", { className: "cee-fxmap-row" }, [
          el("div", { className: "cee-sentence" }, [
            select("source", sources.map(x => ({ raw: x.raw, label: x.who?.[kind] ?? x.label })), t("mod.slot.source")),
            el("span", { textContent: t("presets.map.steers") }),
            select("chain", chains.map(c => ({ raw: c.raw, label: chainLabel(piece, c) })), t("mod.slot.target")),
            ...(params.length ? [el("span", { textContent: ">" }), select("param", params, t("presets.map.parameter"))] : []),
            el("span", { textContent: off }), number("low", states ? t("bk.map.value", { state: off }) : t("presets.map.low")),
            el("span", { textContent: on }), number("high", states ? t("bk.map.value", { state: on }) : t("presets.map.high")),
            readOnly ? null : el("button", { type: "button", className: "btn sm", textContent: t("common.remove"), onclick: () => { piece.map.splice(n, 1); draw(); } }),
          ]),
        ]);
      }));
      if (!piece.map.length) rows.append(el("p", { className: "muted", textContent: t("bk.map.none") }));
      if (!readOnly && piece.map.length < REC.mapEntries) {
        rows.append(el("div", { className: "actions" }, el("button", { type: "button", className: "btn sm", id: `${pre}-map-add`, textContent: t("presets.map.add"), onclick: () => {
          piece.map.push({ source: sources[0].raw, chain: chains[0].raw, param: 0, low: 0, high: 127 });
          draw();
        } })));
      }
      rings();
    };
    draw();
    const look = el("button", { type: "button", className: "btn sm", id: `${pre}-map-preview`, onclick: () => previewMap(piece, knobs) }, [icon("eye"), t("plugins.preview")]);
    return el("section", { className: "cee-bk-map" }, [
      el("div", { className: "cee-bk-map-head" }, [el("h3", { className: "cee-bk-stage-title", textContent: t("presets.map") }), look]),
      rows,
    ]);
  }

  /** What a row drives in the words of the editor: the block as its card names it, or the level around the effect. */
  function chainLabel(piece, chain) {
    if (!chain?.stage) return localize(chain?.label ?? "?");
    const stage = piece.stages.find(x => x.stage === chain.stage);
    const name = stage?.unit ? unitLabel(unitKind(stage.stage), stage.unit, stage.unitName)[0] : t("bk.empty");
    return piece.stages.length > 1 ? t("bk.chain.n", { n: piece.stages.indexOf(stage) + 1, name: localize(name) }) : t("bk.chain", { name: localize(name) });
  }

  /** The key of the knob a map row moves: its stage and parameter, or the level it drives. */
  function targetOf(row) {
    const chain = MAP_META.chains.find(c => c.raw === row.chain);
    return chain?.stage ? `${chain.stage}:${row.param}` : `level:${row.chain}`;
  }

  // The preview of the controls: the device's controls on the right, the knobs they move on the left. Nothing is
  // heard, it only shows what moves where.
  const previewDialog = el("dialog", { className: "ui-dialog ui-dialog-wide cee-bk-preview", id: "cee-bk-preview" });
  previewDialog.setAttribute("aria-labelledby", "cee-bk-preview-title");
  const previewBody = el("div", { className: "ui-dialog-body" });
  previewDialog.append(el("form", { method: "dialog", className: "ui-dialog-box" }, [
    el("header", { className: "ui-dialog-head" }, el("h2", { className: "ui-dialog-title", id: "cee-bk-preview-title", textContent: t("bk.preview.title") })),
    previewBody,
    el("footer", { className: "ui-dialog-foot" }, el("button", { type: "submit", className: "btn", value: "cancel", textContent: t("common.close") })),
  ]));
  document.body.append(previewDialog);

  /**
   * How far a source is turned, 0 to 127, from the state of the controls. The halves are a reading of Korg's names
   * (data/map/fx.mjs), not measured: the upper half moves only above the middle, the lower only below it.
   */
  function sourceValue(raw, c) {
    const upper = v => clamp((v - 64) * 127 / 63, 0, 127);
    const lower = v => clamp(v * 127 / 63, 0, 127);
    switch (raw) {
      case 0x41: return c.on ? 127 : 0;
      case 0x42: return c.x;
      case 0x43: return c.y;
      case 0x44: return upper(c.x);
      case 0x45: return lower(c.x);
      case 0x46: return upper(c.y);
      case 0x47: return lower(c.y);
      case 0x4a: return c.play ? 127 : 0;
      default: return null;
    }
  }

  function previewMap(piece, knobs) {
    const kind = piece.kind === "mfx" ? "mfx" : "ifx";
    // The touchpad only moves anything while it is touched; the insert effect's knob always sits somewhere.
    // On a master effect the switch is the touch itself, so it starts released.
    const c = { x: kind === "ifx" ? 0 : null, y: null, on: kind === "ifx", play: false };
    const shown = new Map();
    for (const row of piece.map) {
      const key = targetOf(row);
      if (shown.has(key)) continue;
      const mirror = knobs.get(key);
      const chain = MAP_META.chains.find(x => x.raw === row.chain);
      const stage = chain?.stage ? piece.stages.find(x => x.stage === chain.stage) : null;
      const p = stage?.unit ? units[unitKind(stage.stage)].get(stage.unit)?.params.find(x => x.index === row.param) : null;
      const [min, max] = p ? rangeOf(unitKind(stage.stage), stage.unit, p.name) : [0, 127];
      const start = p ? (stage.params[p.name] ?? 0) : 127;
      const k = knob(`cee-bk-preview-${key.replace(":", "-")}`, p ? paramLabel(p.name) : chainLabel(piece, chain), p ? chainLabel(piece, chain) : null, min, max, start, () => {}, { readOnly: true });
      k.span(row.low, row.high);
      shown.set(key, { k, mirror, start });
    }
    const apply = () => {
      const moved = new Map();
      for (const row of piece.map) {
        const s = sourceValue(row.source, c);
        if (s === null || !shown.has(targetOf(row))) continue;
        moved.set(targetOf(row), row.low + (row.high - row.low) * s / 127);
      }
      for (const [key, { k, mirror }] of shown) {
        const v = moved.has(key) ? moved.get(key) : null;
        k.show(v);
        mirror?.show(v);
      }
    };

    const controls = [];
    if (kind === "mfx") {
      const dot = el("span", { className: "cee-bk-pad-dot", hidden: true });
      const pad = el("div", { className: "cee-bk-pad", id: "cee-bk-preview-pad", tabIndex: 0, role: "application" }, [dot]);
      pad.setAttribute("aria-label", t("bk.preview.touch"));
      const touch = e => {
        const r = pad.getBoundingClientRect();
        c.x = Math.round(clamp((e.clientX - r.left) / r.width, 0, 1) * 127);
        c.y = Math.round(clamp(1 - (e.clientY - r.top) / r.height, 0, 1) * 127);
        c.on = true;
        dot.hidden = false;
        dot.style.left = `${(c.x / 127) * 100}%`;
        dot.style.top = `${(1 - c.y / 127) * 100}%`;
        apply();
      };
      const release = () => { c.x = null; c.y = null; c.on = false; dot.hidden = true; apply(); };
      pad.addEventListener("pointerdown", e => { e.preventDefault(); try { pad.setPointerCapture(e.pointerId); } catch {} touch(e); });
      pad.addEventListener("pointermove", e => { if (c.x !== null) touch(e); });
      for (const ev of ["pointerup", "pointercancel"]) pad.addEventListener(ev, release);
      controls.push(el("div", { className: "ui-field" }, [el("span", { className: "ui-field-label", textContent: t("bk.preview.touchpad") }), pad]));
    } else {
      controls.push(knob("cee-bk-preview-knob", t("bk.preview.knob"), null, 0, 127, 0, v => { c.x = v; apply(); }).node);
    }
    const toggle = (id, label, key) => {
      const box = el("input", { type: "checkbox", id, role: "switch", checked: c[key] });
      box.addEventListener("change", () => { c[key] = box.checked; apply(); });
      return el("label", { className: "ui-switch" }, [box, el("span", { className: "ui-switch-track", ariaHidden: "true" }), label]);
    };
    if (kind === "ifx") controls.push(toggle("cee-bk-preview-on", t("bk.preview.ifxOn"), "on"));
    controls.push(toggle("cee-bk-preview-play", t("bk.preview.play"), "play"));

    previewBody.replaceChildren(
      el("p", { className: "muted", textContent: t("bk.preview.help") }),
      shown.size ? el("div", { className: "cee-bk-preview-grid" }, [
        el("div", { className: "cee-bk-params cee-bk-preview-knobs" }, [...shown.values()].map(x => x.k.node)),
        el("div", { className: "cee-bk-preview-controls" }, controls),
      ]) : el("p", { textContent: t("bk.preview.none") }),
    );
    const close = () => { for (const { mirror } of shown.values()) mirror?.show(null); previewDialog.removeEventListener("close", close); };
    previewDialog.addEventListener("close", close);
    if (window.ui?.openDialog) window.ui.openDialog(previewDialog); else previewDialog.showModal?.();
    apply();
  }

  /** The cards of a piece's blocks; read only on a catalog effect's page, where the empty block is left out. */
  function blockCards(piece, { readOnly = false, pre = "cee-bk", knobs = null } = {}) {
    const stages = readOnly ? piece.stages.filter(s => s.unit) : piece.stages;
    return stages.map((s, i) => {
      const kind = unitKind(s.stage);
      const [label, group] = s.unit ? unitLabel(kind, s.unit, s.unitName) : [t("bk.block.empty"), ""];
      const params = s.unit ? (units[kind].get(s.unit)?.params ?? []) : [];
      const one = p => {
        const value = s.params[p.name] ?? 0;
        const [min, max] = rangeOf(kind, s.unit, p.name);
        const k = knob(`${pre}-p-${i}-${p.name}`, paramLabel(p.name), p.name, min, max, value, v => { s.params[p.name] = v; }, { readOnly });
        knobs?.set(`${s.stage}:${p.index}`, k);
        return k.node;
      };
      // Knobs that belong together stand together, like the sections of a plugin: the group comes from the name
      // (data/map/fx-labels.mjs), the order puts what shapes the sound before EQ and the rest.
      const sections = PARAM_ORDER.map(id => [id, params.filter(p => labelFor(p.name).group === id)]).filter(([, list]) => list.length);
      const pick = el("button", { type: "button", className: `btn sm${s.unit ? "" : " cee-primary"}`, onclick: () => choose(s.stage) }, s.unit ? [icon("swap"), t("bk.block.other")] : [t("bk.block.pick")]);
      const card = el("div", { className: `ui-card ui-card--static${s.unit ? "" : " cee-bk-block-empty"}`, id: `${pre}-block-${i + 1}` }, s.unit ? [
        el("div", { className: "cee-bk-block-head" }, [
          el("h4", { textContent: localize(label) }),
          group ? el("span", { className: "cee-bk-group-name", textContent: groupLabel(group) }) : null,
          readOnly ? null : el("div", { className: "actions" }, [
            pick,
            fx.stages.length > 1 ? el("button", { type: "button", className: "btn sm", textContent: t("common.remove"), onclick: () => { Object.assign(s, { unit: 0, unitName: "nofx_thru", params: {} }); renderFx(); } }) : null,
          ]),
        ]),
        el("div", { className: "cee-bk-knob-groups" }, sections.map(([id, list]) => el("section", { className: "cee-bk-knob-group" }, [
          el("h5", { className: "cee-bk-more", textContent: localize(PARAM_GROUPS.find(g => g.id === id).label) }),
          el("div", { className: "cee-bk-knob-row" }, list.map(one)),
        ]))),
      ] : [el("p", { className: "muted", textContent: t("bk.block.empty") }), pick]);
      return stages.length > 1 ? el("section", { className: "cee-bk-stage" }, [el("h3", { className: "cee-bk-stage-title", textContent: t("bk.block", { n: i + 1 }) }), card]) : card;
    });
  }

  function openFx(preset, id) {
    fx = { kind: preset.kind, name: preset.name, description: preset.description ?? "", creator: preset.creator ?? "", creatorUrl: preset.creatorUrl ?? "", stages: preset.stages.map(s => ({ ...s, params: { ...s.params } })), map: (preset.map ?? []).map(m => ({ ...m })) };
    fxId = id;
    snap.fx = JSON.stringify(fx);
    fxTarget = null;
    showTarget();
    setKind(fx.kind);
    page("editor");
    loadUnits().then(() => { renderFx(); updateTrail(); });
  }

  /** The effect as it stands, or why it is not ready. */
  function readyFx(piece = fx) {
    const fx = piece;
    if (!fx) return { ok: false, reason: t("bk.ready.noFx") };
    if (!fx.stages.some(s => s.unit)) return { ok: false, reason: t("bk.ready.noBlock") };
    if (!fx.name.trim()) return { ok: false, reason: t("bk.ready.noName") };
    if (!/^[\x20-\x7e]+$/.test(fx.name)) return { ok: false, reason: t("bk.ready.ascii") };
    if (metaProblem(fx)) return { ok: false, reason: metaProblem(fx) };
    return { ok: true, preset: { ...fx, name: fx.name.trim() } };
  }
  fxSave.addEventListener("click", () => { const id = keep(readyFx(), fxId); if (id) { fxId = id; snap.fx = JSON.stringify(fx); } });
  fxDownload.addEventListener("click", () => {
    const r = readyFx();
    if (!r.ok) { toast(r.reason, "error"); return; }
    saveFile(fxText(r.preset), fxFileName(r.preset), { type: "application/json", analytics: { feature: r.preset.kind === "mod" ? "modulations" : "effects", item_id: "custom" } });
  });

  // To try it on the device: the first load asks for a slot of the menu and overwrites that preset live in the RAM,
  // every later load of the same effect goes to the same slot at once. Switching it off brings the preset back.
  const slotDialog = el("dialog", { className: "ui-dialog cee-bk-palette", id: "cee-bk-slots-dialog" });
  slotDialog.setAttribute("aria-labelledby", "cee-bk-slots-title");
  const slotTitle = el("h2", { className: "ui-dialog-title", id: "cee-bk-slots-title" });
  const slotBody = el("div", { className: "ui-dialog-body" });
  slotDialog.append(el("form", { method: "dialog", className: "ui-dialog-box" }, [
    el("header", { className: "ui-dialog-head" }, slotTitle),
    slotBody,
    el("footer", { className: "ui-dialog-foot" }, el("button", { type: "submit", className: "btn", value: "cancel", textContent: t("common.cancel") })),
  ]));
  document.body.append(slotDialog);
  // Without a device or a running emulator there is nothing to load onto: the buttons wait, and say why.
  let loading = false;
  let detailLoad = null;     // the catalog page's load button, with whether its effect can go live at all
  function showSend() {
    const send = !!presets?.canSend;
    const why = send ? "" : t("presets.noSessionDevice");
    fxLoad.disabled = loading || !send;
    fxLoad.title = why;
    fxRetarget.disabled = !send;
    if (detailLoad && !detailLoad.isMod) { detailLoad.button.disabled = !send; detailLoad.button.title = why; }
  }
  function showTarget() {
    fxLoad.textContent = fxTarget ? t("bk.loadAt", { kind: t(KIND_WORD[fxTarget.kind]), slot: fxTarget.slot }) : t("bk.load");
    fxRetarget.hidden = !fxTarget;
  }
  async function pickSlot(piece = fx) {
    const list = presets?.presets()?.list(piece.kind);
    if (!list?.length) { toast(messageText("bk.needFirmware"), "error"); return; }
    if (!presets.canSend) { toast(messageText("presets.noSessionDevice"), "error"); return; }
    slotTitle.textContent = t("bk.slot.title", { kind: t(KIND_WORD[piece.kind]) });
    // The places past the menu the Electribe makes room for when asked, up to 100 (FX SLOT).
    const free = (await presets.freeSlots?.(piece.kind)) ?? [];
    const slotButton = slot => el("button", { type: "button", className: "btn cee-bk-unit", onclick: () => { slotDialog.close(); loadTo({ kind: piece.kind, slot }, piece); } }, [
      el("strong", { textContent: `${slot}` }), el("span", { className: "muted", textContent: list.find(x => x.slot === slot)?.name ?? t("bk.slot.free") }),
    ]);
    slotBody.replaceChildren(
      el("p", { className: "muted", textContent: t("bk.slot.help") }),
      ...(free.length ? [el("p", { className: "muted", textContent: t("bk.slot.freeHelp") })] : []),
      el("div", { className: "cee-bk-units" }, [...list.map(x => x.slot), ...free].map(slotButton)),
    );
    if (window.ui?.openDialog) window.ui.openDialog(slotDialog); else slotDialog.showModal?.();
  }
  async function loadTo(target, piece = fx) {
    const r = readyFx(piece);
    if (!r.ok) { toast(r.reason, "error"); return; }
    await loadUnits();
    loading = true;
    showSend();
    const finish = beginTransfer({ feature: "effects", route: "usb", effect_kind: target.kind, slot: target.slot, item_id: FX_CATALOG.some(item => item.id === piece.id) ? piece.id : "custom" });
    try {
      const res = await presets.writeRecord(target.kind, target.slot, (before, records) => fxToRecord(r.preset, before, records, units));
      finish(res.ok ? "success" : res.cancelled ? "cancelled" : "error");
      if (!res.ok) { if (res.reason) toast(res.reason, "error"); return; }
      if (piece !== fx) { toast(t("bk.loaded", { name: r.preset.name, kind: t(KIND_WORD[target.kind]), slot: target.slot }), "ok"); return; }
      fxTarget = target;
      showTarget();
      toast(t("bk.loaded", { name: r.preset.name, kind: t(KIND_WORD[target.kind]), slot: target.slot }), "ok");
    } catch (e) {
      finish("error", { error_code: "failed" });
      throw e;
    } finally {
      loading = false;
      showSend();
    }
  }
  fxLoad.addEventListener("click", () => {
    if (!presets) return;
    if (fxTarget?.kind === fx?.kind) loadTo(fxTarget); else pickSlot();
  });
  fxRetarget.addEventListener("click", () => { if (presets) pickSlot(); });

  // ---- A catalog effect: its own page, like a plugin's ---------------------------------
  // Its values are read only; to change them it becomes an own effect, which then may take its place.
  let view = null;
  const detailHead = el("div", { className: "cee-detail-text", id: "cee-bk-detail-head" });
  const detailBlocks = el("div", { className: "cee-bk-blocks", id: "cee-bk-detail-blocks" });
  const detailPage = el("div", { className: "cee-bk-page cee-detail", id: "cee-bk-page-detail" }, [
    el("button", { type: "button", className: "cee-text-link cee-detail-back", id: "cee-bk-detail-back", textContent: t("plugins.back"), onclick: () => page("presets") }),
    detailHead,
    detailBlocks,
  ]);
  function openDetail(item) {
    setKind(item.kind);
    track("catalog_item_viewed", { feature: item.kind === "mod" ? "modulations" : "effects", item_id: item.id });
    view = structuredClone(item);
    const download = el("button", { type: "button", className: "btn", id: "cee-bk-detail-download", onclick: () => saveFile(fxText(view), fxFileName(view), { type: "application/json", analytics: { feature: view.kind === "mod" ? "modulations" : "effects", item_id: item.id } }) }, [icon("download"), t("plugins.download")]);
    const isMod = view.kind === "mod";
    // A modulation cannot be loaded live yet: where it goes in the RAM of a running device is not measured.
    const usb = el("button", { type: "button", className: "btn", id: "cee-bk-detail-load", disabled: isMod, title: isMod ? t("bk.mod.notMeasured") : "", onclick: () => { if (presets) pickSlot(view); } }, [icon("usb"), t("plugins.toDevice")]);
    detailLoad = { button: usb, isMod };
    showSend();
    const own = el("button", { type: "button", className: "btn", id: "cee-bk-detail-own", textContent: isMod ? t("bk.editOwn.mod") : t("bk.editOwn.fx"), onclick: async () => {
      if (!await mayReplace(isMod ? "mod" : "fx")) return;
      const id = keep({ ok: true, preset: structuredClone(view) }, null);
      if (!id) return;
      if (isMod) openMod(view, id); else openFx(view, id);
    } });
    detailHead.replaceChildren(...[
      el("h2", { className: "cee-detail-title", id: "cee-bk-detail-title", textContent: view.name }),
      view.description ? el("p", { textContent: localize(view.description) }) : null,
      el("dl", { className: "cee-detail-facts" }, [
        el("dt", { textContent: t("levels.kind") }), el("dd", { textContent: t(KIND_WORD[view.kind]) }),
        el("dt", { textContent: t("samples.fact.category") }), el("dd", { textContent: categoryOf(view).label }),
        el("dt", { textContent: t("plugins.by") }), el("dd", {}, creatorName(view.creator, view.creatorUrl) ?? "?"),
      ]),
      el("div", { className: "actions" }, [download, usb, own]),
      isMod ? el("p", { className: "muted", textContent: t("bk.mod.noLive", { page: t("bk.page.export") }) }) : null,
    ].filter(Boolean));
    detailBlocks.replaceChildren();
    page("detail");
    if (isMod) { detailBlocks.replaceChildren(modView(view)); return; }
    loadUnits().then(() => {
      if (view?.name !== item.name) return;
      const knobs = new Map();
      detailBlocks.replaceChildren(...blockCards(view, { readOnly: true, pre: "cee-bk-detail", knobs }), mapSection(view, { readOnly: true, pre: "cee-bk-detail", knobs }));
    });
  }

  /** A catalog modulation, read only: the wave, depth and tempo, and what each used slot moves. */
  function modView(m) {
    const word = (list, v) => { const key = list.find(([x]) => x === v)?.[1]; return key ? t(key) : String(v); };
    const used = m.slots.map((s, k) => [s, k]).filter(([s]) => s.source !== 2 && s.target !== 0);
    const curveOf = CURVES.find(([v]) => v === m.curve);
    return el("div", { className: "ui-card ui-card--static", id: "cee-bk-detail-mod" }, [
      el("p", { className: "ui-field-label", textContent: t("bk.wave") }),
      el("p", { className: "cee-bk-wave-name" }, curveOf ? [wave(curveOf[2]), t(curveOf[1])] : [String(m.curve)]),
      el("div", { className: "cee-bk-params" }, [
        knob("cee-bk-detail-depth", t("bk.depth"), null, 0, 127, m.depth, () => {}, { readOnly: true }).node,
        knob("cee-bk-detail-speed", t("ptools.t.tempo"), null, 0, 127, m.speed, () => {}, { readOnly: true }).node,
      ]),
      el("h3", { className: "cee-bk-stage-title", textContent: t("bk.slots") }),
      used.length ? el("ul", { className: "cee-bk-explain" }, used.map(([s, k]) => el("li", { textContent:
        t(s.follow ? "bk.slotLine.follow" : "bk.slotLine", { n: k + 1, source: word(SOURCES, s.source), target: word(TARGETS, s.target), lo: s.lo, hi: s.hi }) }))) : el("p", { className: "muted", textContent: t("bk.noSlot") }),
    ]);
  }

  // ---- Editor: modulation -----------------------------------------------------------
  const modMeta = metaFields("cee-bk-mod", () => mod);
  const modName = el("input", { className: "cee-bk-name", id: "cee-bk-mod-name", type: "text", maxLength: 16, spellcheck: false, autocomplete: "off", placeholder: t("bk.mod.name") });
  modName.setAttribute("aria-label", t("bk.mod.nameLabel"));
  modName.addEventListener("input", () => { if (mod) mod.name = modName.value; });
  const curve = choices("cee-bk-curve", t("bk.wave.short"), CURVES.map(([v, label, path]) => [v, label, wave(path)]), v => { mod.curve = v; curve.set(v); });
  const modBody = el("div", { className: "cee-bk-mod-body", id: "cee-bk-mod-body" });
  const modSave = el("button", { type: "button", className: "btn cee-primary", id: "cee-bk-mod-save", textContent: t("common.save") });
  const modDownload = el("button", { type: "button", className: "btn", id: "cee-bk-mod-download", textContent: t("bk.downloadFile") });
  const modEditor = el("div", { className: "cee-bk-builder", id: "cee-bk-mod-builder", hidden: true }, [
    el("div", { className: "cee-bk-head" }, [nameField(modName), el("p", { className: "cee-bk-kind muted", textContent: t(KIND_WORD.mod) })]),
    modMeta.node,
    modBody,
    el("div", { className: "actions" }, [modSave, modDownload, el("button", { type: "button", className: "btn", id: "cee-bk-mod-cancel", textContent: t("common.cancel"), onclick: () => leave("mod") })]),
  ]);
  function renderMod() {
    if (!mod) return;
    modName.value = mod.name;
    modMeta.set(mod);
    curve.set(mod.curve);
    const slots = mod.slots.map((s, k) => {
      const source = choices(`cee-bk-source-${k}`, t("bk.slot.source", { n: k + 1 }), SOURCES, v => { s.source = v; source.set(v); });
      const target = choices(`cee-bk-target-${k}`, t("bk.slot.target", { n: k + 1 }), TARGETS, v => { s.target = v; target.set(v); });
      source.set(s.source);
      target.set(s.target);
      const follow = el("input", { type: "checkbox", id: `cee-bk-follow-${k}`, checked: !!s.follow });
      follow.addEventListener("change", () => { s.follow = follow.checked ? 1 : 0; });
      return el("div", { className: "ui-card ui-card--static", id: `cee-bk-slot-${k + 1}` }, [
        el("h3", { textContent: t("mod.slot.title", { n: k + 1 }) }),
        el("p", { className: "ui-field-label", textContent: t("bk.slot.what") }), source.node,
        el("p", { className: "ui-field-label", textContent: t("bk.slot.moved") }), target.node,
        el("div", { className: "cee-bk-params" }, [
          knob(`cee-bk-lo-${k}`, t("bk.slot.lo"), null, -128, 127, s.lo, v => { s.lo = v; }).node,
          knob(`cee-bk-hi-${k}`, t("bk.slot.hi"), null, -128, 127, s.hi, v => { s.hi = v; }).node,
        ]),
        el("label", { className: "cee-bk-check" }, [follow, ` ${t("bk.slot.follow")}`]),
        el("p", { className: "ui-field-help", textContent: t("bk.slot.follow.help") }),
      ]);
    });
    modBody.replaceChildren(
      el("p", { className: "ui-field-label", textContent: t("bk.wave") }), curve.node,
      el("div", { className: "cee-bk-params" }, [
        knob("cee-bk-depth", t("bk.depth"), t("bk.depth.help"), 0, 127, mod.depth, v => { mod.depth = v; }).node,
        knob("cee-bk-speed", t("ptools.t.tempo"), t("bk.speed.help"), 0, 127, mod.speed, v => { mod.speed = v; }).node,
      ]),
      el("p", { className: "muted", textContent: t("bk.mod.help.off") }),
      ...slots,
    );
  }
  function openMod(preset, id) {
    mod = { kind: "mod", name: preset.name, description: preset.description ?? "", creator: preset.creator ?? "", creatorUrl: preset.creatorUrl ?? "", depth: preset.depth, speed: preset.speed, curve: preset.curve, slots: preset.slots.map(s => ({ ...s })) };
    modId = id;
    snap.mod = JSON.stringify(mod);
    setKind("mod");
    renderMod();
    page("editor");
  }
  function readyMod() {
    if (!mod) return { ok: false, reason: t("bk.ready.noMod") };
    if (!mod.name.trim() || !/^[\x20-\x7e]+$/.test(mod.name)) return { ok: false, reason: t("bk.ready.modName") };
    if (metaProblem(mod)) return { ok: false, reason: metaProblem(mod) };
    return { ok: true, preset: { ...mod, name: mod.name.trim() } };
  }
  modSave.addEventListener("click", () => { const id = keep(readyMod(), modId); if (id) { modId = id; snap.mod = JSON.stringify(mod); } });

  const pieceOf = editor => (editor === "fx" ? fx : mod);
  const editorOf = () => (kind === "mod" ? "mod" : "fx");
  const unsaved = editor => !!pieceOf(editor) && JSON.stringify(pieceOf(editor)) !== snap[editor];
  /** Whether the piece in the editor may go: unsaved changes ask first. */
  async function mayReplace(editor) {
    if (!unsaved(editor)) return true;
    return window.ui?.confirm ? window.ui.confirm({ title: t("bk.discard.title"), text: t("bk.discard.text"), confirmLabel: t("bk.discard"), danger: true }) : true;
  }
  /** Abbrechen: closes the open effect or modulation and goes back to its creator. */
  async function leave(editor) {
    if (!await mayReplace(editor)) return;
    if (editor === "fx") { fx = null; fxId = null; fxTarget = null; } else { mod = null; modId = null; }
    page("creator");
  }
  modDownload.addEventListener("click", () => {
    const r = readyMod();
    if (!r.ok) { toast(r.reason, "error"); return; }
    saveFile(fxText(r.preset), fxFileName(r.preset), { type: "application/json", analytics: { feature: r.preset.kind === "mod" ? "modulations" : "effects", item_id: "custom" } });
  });
  const editorPage = el("div", { className: "cee-bk-page", id: "cee-bk-page-editor" }, [fxEditor, modEditor]);

  /** Saves into this browser: over the own entry it came from, or as a new one. Returns its id. */
  function keep(ready, id) {
    if (!ready.ok) { toast(ready.reason, "error"); return null; }
    const list = ownList();
    const at = list.findIndex(o => o.id === id);
    const entry = { id: at >= 0 ? id : newId(), kind: ready.preset.kind, text: fxText(ready.preset) };
    if (at >= 0) list[at] = entry; else list.push(entry);
    if (!writeOwn(list)) { toast(messageText("bk.noStorage"), "error"); return null; }
    renderMine();
    renderExport();
    toast(t(ready.preset.kind === "mod" ? "bk.saved.mod" : "bk.saved.fx", { name: ready.preset.name, page: t("bk.page.export") }), "ok");
    return entry.id;
  }

  // ---- Meine Effekte / Modulationen ---------------------------------------------------
  const mine = el("ul", { className: "ui-card-grid cee-bk-catalog", id: "cee-bk-mine" });
  const mineTitle = el("h2", { className: "cee-catalog-group-title" });
  const mineEmpty = el("p", { className: "muted", id: "cee-bk-mine-empty" });
  function renderMine() {
    renderFirmware();
    const list = ownList().filter(o => o.kind === kind);
    mine.hidden = !list.length;
    mineEmpty.hidden = !mine.hidden;
    mineEmpty.textContent = t(kind === "mod" ? "bk.mine.empty.mod" : "bk.mine.empty.fx");
    mine.replaceChildren(...list.map(o => {
      const p = parse(o);
      const trash = trashButton(t("bk.remove", { name: p.name }), () => remove(o.id, p.name));
      return card(p, { onOpen: () => openPiece(p, o.id), extra: trash, id: `cee-bk-own-${o.id}` });
    }));
  }
  async function remove(id, name) {
    const yes = window.ui?.confirm ? await window.ui.confirm({ title: t("bk.remove.title", { name }), text: t("bk.remove.text"), confirmLabel: t("plugins.remove"), danger: true }) : true;
    if (!yes) return;
    writeOwn(ownList().filter(o => o.id !== id));
    const slots = readSlots();
    for (const kind of Object.keys(slots)) for (const [slot, own] of Object.entries(slots[kind])) if (own === id) delete slots[kind][slot];
    writeSlots(slots);
    if (fxId === id) fxId = null;
    if (modId === id) modId = null;
    renderMine();
    renderExport();
  }
  /** An own or imported piece in the editor. */
  async function openPiece(preset, id = null) {
    if (!await mayReplace(preset.kind === "mod" ? "mod" : "fx")) return false;
    if (preset.kind === "mod") openMod(preset, id); else openFx(preset, id);
    return true;
  }
  const importInput = el("input", { type: "file", className: "cee-visually-hidden", id: "cee-bk-open", accept: fileAccept(".e2fx,.VSB,.vsb", ".json"), tabIndex: -1 });
  importInput.setAttribute("aria-label", t("bk.create.import"));
  importInput.addEventListener("change", async () => {
    const file = importInput.files?.[0];
    importInput.value = "";
    if (!file) return;
    if (/\.vsb$/i.test(file.name)) { await takeFirmware(file); return; }
    const read = readFx(await file.text(), await loadUnits());
    if (!read.ok) { toast(messageText("bk.fileError", { file: file.name, reason: read.reason }), "error"); return; }
    await openPiece(read.preset);
  });

  // Presets out of a firmware file: who has Korg's original (free at Korg) or Hacktribe takes its presets over as own pieces.
  // The file stays in the browser; only what is taken over is kept, as .e2fx text like every own piece.
  let fromFirmware = null;   // {file, pieces} of the last SYSTEM.VSB read here
  const fwTitle = el("h2", { className: "cee-catalog-group-title", id: "cee-bk-fw-title" });
  const fwList = el("ul", { className: "ui-card-grid cee-bk-catalog", id: "cee-bk-fw-list" });
  const fwAll = el("button", { type: "button", className: "btn", id: "cee-bk-fw-all", textContent: t("bk.takeAll") });
  const fwSection = el("section", { className: "cee-catalog-group", id: "cee-bk-fw", hidden: true }, [fwTitle, el("div", { className: "actions" }, [fwAll]), fwList]);
  const fwPieces = () => (fromFirmware?.pieces ?? []).filter(p => p.kind === kind);
  /** Takes pieces over into the own list; one that is there already (the same text) is not added twice. Returns how many are new. */
  function takeOver(pieces) {
    const list = ownList();
    let added = 0;
    for (const p of pieces) {
      if (list.some(o => o.text === p.text)) continue;
      list.push({ id: newId(), kind: p.kind, text: p.text });
      added++;
    }
    if (added && !writeOwn(list)) { toast(messageText("splash.noStorage"), "error"); return 0; }
    renderMine();
    renderExport();
    return added;
  }
  function renderFirmware() {
    const pieces = fwPieces();
    fwSection.hidden = !fromFirmware;
    if (!fromFirmware) return;
    fwTitle.textContent = t(kind === "mod" ? "bk.fw.title.mod" : "bk.fw.title.fx", { file: fromFirmware.file, count: pieces.length });
    const own = new Set(ownList().map(o => o.text));
    fwAll.disabled = pieces.every(p => own.has(p.text));
    fwList.replaceChildren(...pieces.map(p => {
      const preset = parse(p);
      const taken = own.has(p.text);
      const take = el("button", { type: "button", className: "btn sm cee-bk-take", textContent: taken ? t("bk.taken") : t("bk.take"), disabled: taken, onclick: () => {
        if (takeOver([p])) toast(t(p.kind === "mod" ? "bk.takenOne.mod" : "bk.takenOne.fx", { name: p.name }), "ok");
      } });
      return card({ ...preset, description: t("bk.place", { slot: p.slot }) }, { creator: null, onOpen: () => openPiece(preset), extra: take, id: `cee-bk-fw-${p.kind}-${p.slot}` });
    }));
  }
  fwAll.addEventListener("click", () => {
    const added = takeOver(fwPieces());
    toast(t(kind === "mod" ? "bk.takenAll.mod" : "bk.takenAll.fx", { count: added, page: t("bk.page.export") }), "ok");
  });
  async function takeFirmware(file) {
    const got = firmwarePresets(new Uint8Array(await file.arrayBuffer()), await loadUnits());
    if (!got.ok) { toast(messageText("bk.fileError", { file: file.name, reason: got.reason }), "error"); return; }
    fromFirmware = { file: file.name, pieces: got.pieces };
    renderMine();
    fwSection.scrollIntoView?.({ block: "nearest" });
  }

  // ---- Creator: how to begin, and the own pieces --------------------------------------
  const creatorTitle = el("h1", { className: "cee-home-title", id: "cee-bk-creator-title" });
  const creatorText = el("p", { id: "cee-bk-creator-text" });
  const creatorPage = el("div", { className: "cee-home", id: "cee-bk-page-creator" }, [
    el("div", { className: "cee-sec" }, [
      creatorTitle, creatorText,
      el("ul", { className: "ui-card-grid cee-grid-three", id: "cee-bk-start" }, [
        startCard("cee-bk-new", "plus", t("bk.create.new"), t("bk.create.new.text"), async () => { if (await mayReplace(editorOf())) startNew(); }),
        startCard("cee-bk-from-presets", "grid", t("bk.create.preset"), t("bk.create.preset.text"), () => page("presets")),
        startCard("cee-bk-import", "folder", t("bk.create.import"), t("bk.create.import.text"), () => importInput.click()),
      ]),
      importInput,
    ]),
    fwSection,
    el("section", { className: "cee-catalog-group", id: "cee-bk-own" }, [mineTitle, mineEmpty, mine]),
  ]);

  // ---- Export ------------------------------------------------------------------------
  // The collection for the card needs the firmware it is for: the records are made from that firmware's own, and the
  // device refuses a file of the other build. So the user names the firmware on the device; the app loads that one
  // itself (Korg's zip, made Hacktribe with hacktribe-2.patch, as the patcher does) or takes the file dropped here.
  // The emulator's firmware plays no part.
  let deviceFirmware = readDeviceFirmware();
  let firmwareFile = null;     // {name, bytes} dropped on the export page, kept for this visit only
  const firmwareCache = new Map();   // target -> bytes the app loaded or made
  const native = () => globalThis.__TAURI__?.core?.invoke;
  const firmwareSelect = el("select", { className: "select", id: "cee-bk-firmware" }, [
    deviceFirmware ? null : el("option", { value: "", textContent: t("bk.device.choose"), disabled: true, selected: true }),
    ...FIRMWARES.map(id => el("option", { value: id, textContent: t(DEVICE_NAME[id]), selected: id === deviceFirmware })),
  ]);
  firmwareSelect.addEventListener("change", () => {
    deviceFirmware = firmwareSelect.value;
    writeDeviceFirmware(deviceFirmware);
    licenceLink.href = licenceOf(deviceFirmware);
  });
  const firmwareField = el("label", { className: "ui-field" }, [el("span", { className: "ui-field-label", textContent: t("bk.device") }), firmwareSelect]);
  const firmwareInput = el("input", { type: "file", className: "ui-dropzone-input", id: "cee-bk-firmware-file", accept: fileAccept(".VSB,.vsb") });
  const firmwareFiles = el("span", { className: "ui-dropzone-files" });
  const firmwareDrop = el("label", { className: "ui-dropzone" }, [
    firmwareInput,
    el("span", { className: "ui-dropzone-title" }, [el("span", { className: "ui-dropzone-drag", textContent: t("bk.device.drop") }), t("common.pick")]),
    el("span", { className: "ui-dropzone-hint", textContent: t("bk.device.hint") }),
    firmwareFiles,
  ]);
  firmwareInput.addEventListener("change", async () => {
    const file = firmwareInput.files?.[0];
    firmwareInput.value = "";
    if (!file) return;
    firmwareFile = { name: file.name, bytes: new Uint8Array(await file.arrayBuffer()) };
    firmwareCache.clear();
    firmwareFiles.textContent = file.name;
  });
  const firmwareZone = dropzoneClear(firmwareInput, () => { firmwareFile = null; firmwareCache.clear(); }).node;
  firmwareZone.hidden = !!native();    // the app loads the firmware itself
  // The licence is that of the Korg firmware the target is made from: the blue's for its synth, the red's for the rest.
  const licenceOf = id => KORG_DOWNLOADS[targetHardware(id)]?.page ?? KORG_DOWNLOADS.red.page;
  const licenceLink = el("a", { className: "cee-text-link", id: "cee-bk-firmware-licence", href: licenceOf(deviceFirmware), target: window.__GELUMPE_APP ? "_self" : "_blank", rel: "noopener noreferrer", textContent: t("patcher.korg.licence.link") });
  const firmwareHelp = el("p", { className: "muted", id: "cee-bk-firmware-help", hidden: !native() }, tNodes("bk.device.help", { link: licenceLink }));
  const hacktribePatch = async () => {
    const res = await fetch(HACKTRIBE_PATCH_RAW);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return new Uint8Array(await res.arrayBuffer());
  };
  /** The firmware for `target`: the dropped file, else Korg's zip the app loads; null after a toast that says why. */
  async function firmwareFor(target) {
    if (firmwareCache.has(target)) return firmwareCache.get(target);
    const device = t(DEVICE_NAME[target]);
    if (!firmwareFile && !native()) { toast(messageText("bk.device.needFile", { device }), "error"); return null; }
    const close = firmwareFile ? () => {} : toast(t("patcher.korg.loading"), "info", { stay: true });
    try {
      const bytes = firmwareFile?.bytes ?? new Uint8Array(await native()("korg_firmware", { device: targetHardware(target) }));
      const got = await targetFirmware(target, bytes, { hacktribePatch });
      close();
      if (!got.ok) { toast(messageText("bk.device.failed", { device, reason: got.code ? t(DEVICE_ERROR[got.code], { device }) : got.reason }), "error"); return null; }
      firmwareCache.set(target, got.bytes);
      return got.bytes;
    } catch (e) {
      close();
      toast(messageText("bk.device.failed", { device, reason: e?.message ?? e }), "error");
      return null;
    }
  }
  // What the connected red Electribe has in RAM right now (src/device-fx.mjs): its build, its presets, the menus as long
  // as the card loader grew them, and e2sFx.all from the card where the firmware can read it. The export then builds on
  // that instead of a firmware file, and the list shows the names the device shows.
  let live = null;           // readDeviceEffects' result with the session it came from
  let reading = false;
  const liveOf = () => (live && device?.session === live.session ? live : null);
  const liveFor = target => (liveOf()?.build === target ? live : null);
  const canRead = () => !reading && device?.session?.device?.ram === "blech";
  const liveRead = el("button", { type: "button", className: "btn", id: "cee-bk-device-read", disabled: !canRead() }, [icon("usb"), t("bk.live.read")]);
  const liveHelp = el("p", { className: "muted", id: "cee-bk-device-read-help", hidden: true });
  const liveRow = el("div", { className: "actions", hidden: device?.session?.device?.ram !== "blech" }, [liveRead]);
  const LIVE_ERROR = { noBlech: "bk.live.noBlech", build: "bk.live.build", presets: "bk.live.presets", modTable: "bk.live.modTable" };
  const CARD_TEXT = { ok: "bk.live.card.ok", none: "bk.live.card.none", skipped: "bk.live.card.skipped", build: "bk.live.card.build", bad: "bk.live.card.bad" };
  let autoRead = null;       // the session whose effects were read on connect
  async function readLive(auto) {
    const session = device?.session;
    if (!session || reading) return;
    reading = true;
    liveRead.disabled = true;
    try {
      const got = await readDeviceEffects(session);
      if (!got.ok) { if (!auto) toast(messageText("bk.live.failed", { reason: t(LIVE_ERROR[got.reason]) }), "error"); return; }
      live = { ...got, session };
      deviceFirmware = got.build;
      writeDeviceFirmware(got.build);
      firmwareSelect.value = got.build;
      licenceLink.href = licenceOf(got.build);
      const lines = [t("bk.live.state", { build: t(DEVICE_NAME[got.build]), ifx: got.counts.ifx, mfx: got.counts.mfx })];
      if (got.card) lines.push(t(CARD_TEXT[got.card.status], { count: got.card.loaded }));
      if (got.file && !got.file.present) lines.push(t("bk.live.file.none"));
      else if (got.file?.read && !got.file.read.ok) lines.push(t("bk.live.file.bad", { reason: got.file.read.reason }));
      else if (got.file?.read) {
        await takeCollection(got.file.read, { onlyEmpty: auto });
        lines.push(t("bk.live.file.taken", { count: got.file.read.entries.length }));
      }
      liveHelp.textContent = lines.join(" ");
      liveHelp.hidden = false;
      renderExport();
      if (!auto) toast(lines[0], "ok");
    } catch (e) {
      if (!auto) toast(messageText("bk.live.failed", { reason: e?.message ?? String(e) }), "error");
    } finally {
      reading = false;
      liveRead.disabled = !canRead();
    }
  }
  liveRead.addEventListener("click", () => readLive(false));
  const allInput = el("input", { type: "file", className: "ui-dropzone-input", id: "cee-bk-all", accept: ".all" });
  const allFiles = el("span", { className: "ui-dropzone-files" });
  const allDrop = el("label", { className: "ui-dropzone" }, [
    allInput,
    el("span", { className: "ui-dropzone-title" }, [el("span", { className: "ui-dropzone-drag", textContent: t("bk.all.drop", { file: COLLECTION_FILE }) }), t("common.pick")]),
    el("span", { className: "ui-dropzone-hint", textContent: t("bk.all.hint", { file: COLLECTION_FILE }) }),
    allFiles,
  ]);
  const allZone = dropzoneClear(allInput).node;
  allInput.addEventListener("change", async () => {
    const file = allInput.files?.[0];
    allInput.value = "";
    if (!file) return;
    const read = parseCollection(new Uint8Array(await file.arrayBuffer()));
    if (!read.ok) { toast(messageText("bk.fileError", { file: file.name, reason: read.reason }), "error"); return; }
    const added = await takeCollection(read);
    allFiles.textContent = t("bk.all.entries", { file: file.name, count: read.entries.length });
    toast(t("bk.all.loaded", { file: file.name, count: read.entries.length, added }), "ok");
  });
  /** A read e2sFx.all onto the places: the catalog's pieces as the catalog's, the rest as own ones; how many are new. */
  async function takeCollection(read, { onlyEmpty = false } = {}) {
    await loadUnits();
    const list = ownList();
    const slots = readSlots();
    let added = 0;
    for (const entry of read.entries) {
      if (onlyEmpty && slots[entry.kind][entry.index + 1]) continue;
      const fxRead = readFx(entry.text, units);
      if (!fxRead.ok) continue;
      const text = fxText(fxRead.preset);
      // A piece of the catalog stays the catalog's, it does not turn into an own one.
      const item = catalogOf(entry.kind).find(x => readFx(fxText(x), units).ok && fxText(readFx(fxText(x), units).preset) === text);
      if (item) { slots[entry.kind][entry.index + 1] = catalogId(item); continue; }
      let own = list.find(o => o.text === text);
      if (!own) { own = { id: newId(), kind: entry.kind, text }; list.push(own); added++; }
      slots[entry.kind][entry.index + 1] = own.id;
    }
    writeOwn(list);
    writeSlots(slots);
    renderMine();
    renderExport();
    return added;
  }
  const exportLists = el("div", { className: "cee-bk-export", id: "cee-bk-export" });
  /** The catalog's pieces go on a place like own ones; the slot keeps "catalog:<name>" instead of an own id. */
  const catalogId = item => `catalog:${item.name}`;
  const catalogOf = kind => (kind === "mod" ? MOD_CATALOG : FX_CATALOG.filter(item => item.kind === kind));
  /** A factory preset dragged to another place: the slot keeps "factory:<its own place>". */
  const factoryFrom = id => (/^factory:\d+$/.test(id ?? "") ? Number(id.slice(8)) : null);
  /** The .e2fx text of what a place holds, an own piece or one from the catalog; null when it is gone. */
  function textOf(id) {
    const item = [...FX_CATALOG, ...MOD_CATALOG].find(x => catalogId(x) === id);
    if (item) return fxText(item);
    return ownList().find(x => x.id === id)?.text ?? null;
  }

  /** The names of the firmware's own presets by slot, so a place is not overwritten by mistake; empty without a firmware. */
  let factoryShown = false;
  /** Where the names in the list come from: the device read, the emulator's firmware, or nowhere. */
  const shownFrom = () => (liveFor(deviceFirmware) ? "device" : !!presets?.presets());
  function factoryNames(kind) {
    const now = liveFor(deviceFirmware);
    if (now) return deviceFxNames(now, kind);
    try {
      return new Map((presets?.presets()?.list(kind) ?? []).map(x => [x.slot, x.name]));
    } catch {
      return new Map();
    }
  }
  /** What the place holds, in the page's words. */
  function nameOf(id, factory) {
    const from = factoryFrom(id);
    if (from) return factory.has(from) ? t("bk.factory.fromNamed", { slot: from, name: factory.get(from) }) : t("bk.factory.from", { slot: from });
    const item = [...FX_CATALOG, ...MOD_CATALOG].find(x => catalogId(x) === id);
    const own = item ? null : ownList().find(x => x.id === id);
    return item?.name ?? (own ? parse(own).name : t("bk.export.anEntry"));
  }
  const placesOf = kind => Array.from({ length: kind === "mod" ? MOD_COUNT : SLOT_COUNT_FX }, (_, i) => i + 1);
  /** The first place behind the firmware's own presets. Without their names: Korg's 38 insert and 32 master effects,
   * then the catalog that BLECHTRIBE appends (docs/effekt-katalog.md). With none left the last empty one. */
  function nextPlace(kind) {
    const slots = readSlots()[kind];
    const factory = factoryNames(kind);
    const behind = Math.max(0, ...factory.keys()) || { ifx: 38, mfx: 32, mod: MOD_COUNT }[kind] + catalogOf(kind).length;
    const empty = placesOf(kind).filter(slot => !slots[slot]);
    return empty.find(slot => slot > behind) ?? empty.at(-1) ?? null;
  }
  function put(kind, slot, id) {
    const slots = readSlots();
    if (!id || id === `factory:${slot}`) delete slots[kind][slot]; else slots[kind][slot] = id;
    writeSlots(slots);
    renderExport();
  }
  function slotRow(kind, slot, id, factory, alone) {
    const stock = factory.get(slot);
    const clear = el("button", { type: "button", className: "btn icon sm", title: t("bk.slot.clear", { slot }), onclick: () => put(kind, slot, null) }, [icon("trash")]);
    clear.setAttribute("aria-label", t("bk.slot.clearLabel", { kind: t(KIND_WORD[kind]), slot }));
    const grip = el("span", { className: "cee-bk-grip", title: t("bk.grip"), hidden: alone }, [icon("grip")]);
    const row = el("li", { className: "ui-row cee-bk-slot" }, [
      grip,
      el("button", { type: "button", className: "cee-row-button ui-row-link", onclick: () => openPicker(kind, slot) }, el("span", { className: "ui-row-text" }, [
        el("span", { className: "ui-row-title", textContent: nameOf(id, factory) }),
        el("span", { className: "ui-row-meta", textContent: stock ? t("bk.place.replaces", { slot, name: stock }) : t("bk.place", { slot }) }),
      ])),
      clear,
    ]);
    row.dataset.kind = kind;
    row.dataset.slot = String(slot);
    // Dragged by the grip with pointer events (mouse, pen and touch alike); a drop swaps two places: A takes the
    // place of B and B the place of A.
    grip.addEventListener("pointerdown", e => {
      e.preventDefault();
      grip.setPointerCapture?.(e.pointerId);
      row.classList.add("cee-bk-dragging");
      let over = null;
      const under = ev => document.elementFromPoint(ev.clientX, ev.clientY)?.closest(`.cee-bk-slot[data-kind="${kind}"]`);
      const move = ev => {
        const next = under(ev);
        if (next === over) return;
        over?.classList.remove("cee-bk-drop");
        over = next && next !== row ? next : null;
        over?.classList.add("cee-bk-drop");
      };
      const up = ev => {
        grip.removeEventListener("pointermove", move);
        grip.removeEventListener("pointerup", up);
        grip.removeEventListener("pointercancel", up);
        row.classList.remove("cee-bk-dragging");
        over?.classList.remove("cee-bk-drop");
        const target = ev.type === "pointerup" ? under(ev) : null;
        if (target && target !== row) movePlace(kind, slot, Number(target.dataset.slot));
      };
      grip.addEventListener("pointermove", move);
      grip.addEventListener("pointerup", up);
      grip.addEventListener("pointercancel", up);
    });
    return row;
  }
  /** A goes onto the place of B; what was set there takes the place of A. */
  function movePlace(kind, a, b) {
    const slots = readSlots();
    const [x, y] = [slots[kind][a], slots[kind][b]];
    put(kind, b, x);
    put(kind, a, y);
  }

  // ---- What goes on a place: a dialog over the page ------------------------------------
  // Opened by a row it changes that place and closes; opened by Hinzufügen it stays open and takes one after the other.
  const picker = el("dialog", { className: "ui-dialog cee-bk-picker", id: "cee-bk-picker" });
  picker.setAttribute("aria-labelledby", "cee-bk-picker-title");
  const pickerTitle = el("h2", { className: "ui-dialog-title", id: "cee-bk-picker-title" });
  const pickerPlace = el("select", { className: "select", id: "cee-bk-picker-place" });
  const pickerSearch = el("input", { className: "input", id: "cee-bk-picker-search", type: "search", placeholder: t("plugins.catalog.search"), spellcheck: false, autocomplete: "off" });
  const pickerBody = el("div", { className: "ui-dialog-body", id: "cee-bk-picker-list" });
  picker.append(el("form", { method: "dialog", className: "ui-dialog-box" }, [
    el("header", { className: "ui-dialog-head" }, pickerTitle),
    el("div", { className: "cee-bk-picker-tools" }, [
      el("label", { className: "ui-field" }, [el("span", { className: "ui-field-label", textContent: t("bk.picker.place") }), pickerPlace]),
      pickerSearch,
    ]),
    pickerBody,
    el("footer", { className: "ui-dialog-foot" }, el("button", { type: "submit", className: "btn", value: "close", textContent: t("draw.done") })),
  ]));
  document.body.append(picker);
  let picking = null;   // {kind, slot, edit}: the place the next tap fills, and whether it belongs to a row
  function openPicker(kind, slot = null) {
    picking = { kind, slot: slot ?? nextPlace(kind), edit: slot !== null };
    pickerSearch.value = "";
    pickerSearch.setAttribute("aria-label", t(kind === "mod" ? "bk.catalog.searchLabel.mod" : "bk.catalog.searchLabel.fx"));
    renderPicker();
    if (window.ui?.openDialog) window.ui.openDialog(picker); else picker.showModal?.();
    pickerBody.scrollTop = 0;
  }
  pickerSearch.addEventListener("input", () => { renderPicker(); pickerBody.scrollTop = 0; });
  // Enter in the search would submit the form and close the dialog.
  pickerSearch.addEventListener("keydown", e => { if (e.key === "Enter") e.preventDefault(); });
  pickerPlace.addEventListener("change", () => {
    const slot = Number(pickerPlace.value);
    if (picking.edit) movePlace(picking.kind, picking.slot, slot);
    picking.slot = slot;
    renderPicker();
  });
  function renderPicker() {
    const { kind, slot, edit } = picking;
    const slots = readSlots()[kind];
    const factory = factoryNames(kind);
    pickerTitle.textContent = edit ? t("bk.slotLabel", { kind: t(KIND_WORD[kind]), slot }) : t("bk.add.title", { kind: t(KIND_WORD[kind]) });
    pickerPlace.replaceChildren(...placesOf(kind).filter(n => edit || !slots[n]).map(n => {
      const name = slots[n] ? nameOf(slots[n], factory) : factory.get(n);
      return el("option", { value: String(n), textContent: name ? `${n} · ${name}` : String(n), selected: n === slot });
    }));
    const placeOf = new Map(Object.entries(slots).map(([n, id]) => [id, Number(n)]));
    const taken = edit ? takenElsewhere(slots, slot) : new Set();   // a row's place is not offered what another one holds
    const terms = plain(pickerSearch.value).split(/\s+/).filter(Boolean);
    const described = (id, preset) => {
      const { label } = categoryOf(preset);
      return { id, name: preset.name, meta: label, words: [preset.name, label, localize(preset.description ?? ""), preset.creator ? creatorName(preset.creator) : ""] };
    };
    const groups = [
      [t(CREATORS[kind].mine), ownList().filter(o => o.kind === kind).map(o => described(o.id, parse(o)))],
      [t("plugins.page.catalog"), catalogOf(kind).map(item => described(catalogId(item), item))],
      [t("bk.factory.plural"), [...factory].map(([n, name]) => ({ id: `factory:${n}`, name, meta: t("bk.place", { slot: n }), words: [name] }))],
    ];
    const shown = groups.map(([title, list]) => [title, list.filter(x => !taken.has(x.id) && terms.every(w => plain(x.words.join(" ")).includes(w)))]).filter(([, list]) => list.length);
    pickerBody.replaceChildren(...(shown.length ? shown.map(([title, list]) => el("section", { className: "cee-bk-group" }, [
      el("h3", { textContent: title }),
      el("ul", { className: "ui-list ui-list-plain" }, list.map(x => {
        const at = placeOf.get(x.id);
        const button = el("button", { type: "button", className: "ui-row", disabled: slot === null && !at, onclick: () => pick(x.id, at) }, [
          el("span", { className: "ui-row-text" }, [el("span", { className: "ui-row-title", textContent: x.name }), x.meta ? el("span", { className: "ui-row-meta", textContent: x.meta }) : null]),
          at ? el("span", { className: "ui-row-end cee-bk-picked" }, [icon("check"), t("bk.place", { slot: at })]) : null,
        ]);
        button.setAttribute("aria-pressed", String(!!at));
        button.dataset.id = x.id;
        return el("li", {}, button);
      })),
    ])) : [el("p", { className: "muted", textContent: t(kind === "mod" ? "bk.catalog.none.mod" : "bk.catalog.none.fx") })]));
  }
  function pick(id, at) {
    const { kind, slot, edit } = picking;
    if (edit) { put(kind, slot, id); picker.close(); return; }
    put(kind, at ?? slot, at ? null : id);
    picking.slot = nextPlace(kind);
    renderPicker();
    // The rows are new nodes; the keyboard stays on the one that was pressed.
    pickerBody.querySelector(`[data-id="${CSS.escape(id)}"]`)?.focus({ preventScroll: true });
  }
  // One file holds all three, so the export switches between them on its own page, not by Effekte/Modulationen.
  let exportKind = "ifx";
  const pickExport = id => { exportKind = id; for (const tab of exportTabs) { const input = tab.querySelector("input"); input.checked = input.value === id; } renderExport(); };
  const exportCounts = {};
  const exportTabs = [["ifx", t("bk.plural.ifx")], ["mfx", t("bk.plural.mfx")], ["mod", t("bk.plural.mod")]].map(([id, text]) => {
    const input = el("input", { type: "radio", name: "cee-bk-export-kind", value: id, checked: id === exportKind, onchange: () => { exportKind = id; renderExport(); } });
    exportCounts[id] = el("span", { className: "ui-tab-count" });
    return el("label", { className: "ui-segmented-option", id: `cee-bk-export-tab-${id}` }, [input, el("span", {}, [text, exportCounts[id]])]);
  });
  const exportSwitch = el("div", { className: "ui-segmented cee-bk-export-switch", role: "radiogroup" }, exportTabs);
  exportSwitch.setAttribute("aria-label", t("bk.export.which"));
  const addButton = el("button", { type: "button", className: "btn", id: "cee-bk-add", onclick: () => openPicker(exportKind) }, [icon("plus"), t("bk.add")]);
  function renderExport() {
    // Remembered here, so the tick in update() does not draw the rows again under a drag that has already started.
    factoryShown = shownFrom();
    const slots = readSlots();
    const kind = exportKind;
    const factory = factoryNames(kind);
    for (const [id, node] of Object.entries(exportCounts)) node.textContent = Object.keys(slots[id]).length || "";
    const set = Object.entries(slots[kind]).map(([slot, id]) => [Number(slot), id]).sort(([a], [b]) => a - b);
    if (!set.length) { exportLists.replaceChildren(el("p", { className: "muted", id: "cee-bk-export-empty", textContent: t("bk.export.empty") })); return; }
    const places = el("ol", { className: "ui-list", id: `cee-bk-slots-${kind}` }, set.map(([slot, id]) => slotRow(kind, slot, id, factory, set.length < 2)));
    places.setAttribute("aria-label", t(kind === "mod" ? "bk.plural.mod" : kind === "mfx" ? "bk.plural.mfx" : "bk.plural.ifx"));
    exportLists.replaceChildren(places);
  }
  /** The collection for the chosen firmware as bytes, or null after a toast that says why not. */
  async function buildExport() {
    const slots = readSlots();
    const wanted = Object.entries(slots).flatMap(([kind, map]) => Object.entries(map).map(([slot, id]) => ({ kind, slot: Number(slot), id })));
    if (!wanted.length) { toast(messageText("bk.export.none"), "error"); return null; }
    const target = deviceFirmware;
    if (!target) { toast(messageText("bk.device.none"), "error"); return null; }
    await loadUnits();
    const items = [];
    for (const w of wanted) {
      const from = factoryFrom(w.id);
      if (from) { items.push({ kind: w.kind, slot: w.slot, from }); continue; }
      const text = textOf(w.id);
      if (!text) continue;
      const read = readFx(text, units);
      if (!read.ok) { toast(messageText("bk.export.entry", { name: t("bk.export.anEntry"), reason: read.reason }), "error"); return null; }
      items.push({ kind: w.kind, slot: w.slot, preset: read.preset });
    }
    const now = liveFor(target);
    const vsb = now?.image ?? await firmwareFor(target);
    if (!vsb) return null;
    const made = collectionFor(target, vsb, items, units, { risky: readRisky(), modTable: now?.modTable });
    if (!made.ok) {
      const reason = made.code ? t(DEVICE_ERROR[made.code], { device: t(DEVICE_NAME[target]) }) : made.reason;
      toast(made.from ? messageText("bk.export.factory", { slot: made.from, reason }) : messageText("bk.export.entry", { name: made.name ?? t("bk.export.anEntry"), reason }), "error");
      return null;
    }
    return made.bytes;
  }
  async function exportAll() {
    const bytes = await buildExport();
    if (bytes) saveFile(bytes, COLLECTION_FILE, { analytics: { feature: "effects", item_id: "all" }, note: t("bk.export.note", { folder: COLLECTION_FOLDER }) });
  }
  // Straight onto the card of the connected Electribe, where its BLECHTRIBE writes e2sFx.all over the cable (src/device-fx.mjs).
  let writing = false;
  const writeTarget = () => device?.session?.device;
  const canWrite = () => !writing && canWriteCollection(writeTarget()) && writeTarget().build === deviceFirmware;
  const writeButton = el("button", { type: "button", className: "btn", id: "cee-bk-collection-write", hidden: !canWriteCollection(writeTarget()), disabled: !canWrite() }, [icon("usb"), t("bk.export.write")]);
  async function writeAll() {
    const session = device?.session;
    if (!session || !canWrite()) return;
    const bytes = await buildExport();
    if (!bytes) return;
    const ok = await (window.ui?.confirm ? window.ui.confirm({ title: t("bk.export.write.title", { file: COLLECTION_FILE }), text: t("bk.export.write.text", { folder: COLLECTION_FOLDER }), confirmLabel: t("bk.export.write") }) : false);
    if (!ok) return;
    writing = true;
    writeButton.disabled = true;
    const finish = beginTransfer({ feature: "effects", route: "usb", item_id: "all" });
    const close = toast(t("bk.export.write.busy", { file: COLLECTION_FILE }), "info", { stay: true });
    try {
      const done = await writeCollectionFile(session, bytes);
      close();
      finish(done.ok ? "success" : "error");
      if (!done.ok) { toast(messageText("bk.export.write.failed", { reason: t(done.reason === "size" ? "bk.export.write.size" : "bk.export.write.noWrite") }), "error"); return; }
      toast(t("bk.export.write.done", { file: COLLECTION_FILE, folder: COLLECTION_FOLDER }), "ok", { long: true });
    } catch (e) {
      finish("error", { error_code: "failed" });
      close();
      toast(messageText("bk.export.write.failed", { reason: e?.message ?? String(e) }), "error");
    } finally {
      writing = false;
      writeButton.disabled = !canWrite();
    }
  }
  writeButton.addEventListener("click", writeAll);
  const exportButton = el("button", { type: "button", className: "btn cee-primary", id: "cee-bk-collection" }, [icon("download"), t("bk.export")]);
  exportButton.addEventListener("click", exportAll);
  const exportPage = el("div", { className: "cee-bk-page", id: "cee-bk-page-export" }, [
    el("h2", { className: "cee-subtitle", textContent: t("bk.export.title", { file: COLLECTION_FILE }) }),
    el("p", { className: "muted", textContent: t("bk.export.lead") }),
    firmwareField,
    firmwareHelp,
    liveRow,
    liveHelp,
    firmwareZone,
    allZone,
    el("div", { className: "cee-bk-export-bar" }, [exportSwitch, addButton]),
    exportLists,
  ]);

  // ---- pages ------------------------------------------------------------------------
  const PAGE_NODES = { home: homePage, creator: creatorPage, presets: presetsPage, editor: editorPage, export: exportPage, detail: detailPage };
  const subPages = sub?.pages("baukasten", { id: "cee-baukasten-pages", label: t("bk.pages"), items: PAGES.map(([id, title, ic]) => ({ id, title: t(title), icon: ic })), pick: id => create(id) });
  /** Everything that shows one kind follows it. */
  function setKind(id) {
    kind = id;
    const { title, text, presets: plural, mine: own } = CREATORS[id];
    for (const [k, node] of Object.entries(catalogs)) node.hidden = k !== id;
    presetsTitle.textContent = t(plural);
    creatorTitle.textContent = t(title);
    creatorText.textContent = t(text);
    mineTitle.textContent = t(own);
    fxEditor.hidden = id === "mod";
    modEditor.hidden = id !== "mod";
    renderMine();
  }
  /** A page out of the sidebar or the home. A creator with unsaved changes in its editor goes on there. */
  function create(id) {
    if (id === "splash" || id === "anim") { openArea(id); return; }
    if (id === "export") {
      if (["creator", "presets", "editor", "detail"].includes(shown)) pickExport(kind);   // the places of the kind one comes from
      page(id);
      return;
    }
    setKind(id);
    page(unsaved(editorOf()) && pieceOf(editorOf()).kind === id ? "editor" : "creator");
  }
  function updateTrail() {
    if (!shown || shown === "home") { trail([]); return; }
    if (shown === "export") { trail([t("bk.page.export")]); return; }
    const creator = { text: t(CREATORS[kind].title), go: () => (shown === "editor" ? leave(editorOf()) : page("creator")) };
    const catalog = { text: t("plugins.page.catalog"), go: () => page("presets") };
    if (shown === "creator") trail([creator.text]);
    else if (shown === "presets") trail([creator, catalog.text]);
    else if (shown === "detail") trail([creator, catalog, view.name]);
    else trail([creator, pieceOf(editorOf())?.name || t(kind === "mod" ? "bk.mod.new" : "bk.fx.new")]);
  }
  function page(id) {
    if (!PAGE_NODES[id] || (id === "editor" && !pieceOf(editorOf()))) id = "home";
    shown = id;
    for (const [k, node] of Object.entries(PAGE_NODES)) node.hidden = k !== id;
    subPages?.select(id === "export" ? id : id === "home" ? null : kind);
    navbar(id === "export" ? [writeButton, exportButton] : []);
    updateTrail();
    if (root.getClientRects().length) window.scrollTo?.({ top: 0, behavior: "instant" });
  }

  root.replaceChildren(el("div", { className: "cee-bk" }, [
    el("h1", { className: "ui-sr-only", textContent: t("nav.baukasten") }),
    homePage, creatorPage, presetsPage, detailPage, editorPage, exportPage,
  ]));
  setKind("ifx");
  page("home");
  loadUnits().then(() => { renderMine(); renderExport(); }).catch(() => renderMine());
  return {
    /** The factory names on the export page follow the device read, else the firmware in the emulator. */
    update() {
      showSend();
      liveRead.disabled = !canRead();
      liveRow.hidden = device?.session?.device?.ram !== "blech";
      writeButton.hidden = !canWriteCollection(writeTarget());
      writeButton.disabled = !canWrite();
      if (live && !liveOf()) { live = null; liveHelp.hidden = true; }
      // Once per connection the device's own effects fill the places that are still empty.
      if (units && canRead() && autoRead !== device.session) { autoRead = device.session; readLive(true); }
      // Runs every second (main.mjs): the slots are drawn again only when where the names come from changes.
      if (units && shownFrom() !== factoryShown) renderExport();
    },
    page,
    /** Opens the page of a catalog effect. */
    open(id) { const item = FX_CATALOG.find(x => x.id === id); if (item) openDetail(item); },
  };
}
