/**
 * The editor page: load a pattern backup or a single pattern, edit it in
 * plain words, save it. The file never leaves the browser.
 */
import { PatternFile, Pattern, parseSinglePattern, toSinglePattern, FileError } from "../../src/pattern.mjs";
import { text as messageText } from "../../src/text.mjs";
import { getConsent, setAnalyticsContext, subscribeConsent, track } from "./analytics.mjs";
import { offerAnalyticsConsent } from "./analytics-settings.mjs";
import { beginTransfer } from "./analytics-transfer.mjs";
import { fieldsOf, field } from "../../src/map/index.mjs";
import { control, el } from "./fields.mjs";
import { icon } from "./icons.mjs";
import { stepEditor } from "./steps.mjs";
import { devicePanel } from "./device.mjs";
import { fxPanel } from "./fx.mjs";
import { levelsPanel } from "./levels.mjs";
import { modulationsPage } from "./modulations.mjs";
import { samplesPage } from "./samples.mjs";
import { samplesFilePage } from "./sampleset.mjs";
import { sampleEditorPage } from "./sample-editor-page.mjs";
import { catalogAdd } from "./catalog-add.mjs";
import { catalogPage } from "./catalog-page.mjs";
import { catalogWriter } from "./catalog-write.mjs";
import { catalogKeeper, soundSaver } from "./sound-save.mjs";
import { samplePlaces } from "./sample-places.mjs";
import { catalogStore } from "./catalogs.mjs";
import { aiClient } from "./ai-client.mjs";
import { aiSounds } from "./ai-sounds.mjs";
import { stemsPage } from "./stems-page.mjs";
import { backWay } from "./back.mjs";
import { sampleAiPage } from "./sample-ai-page.mjs";
import { inApp } from "./open-file.mjs";
import { createMidiTransport } from "./midi.mjs";
import { createUsbWatch } from "./usb-watch.mjs";
import { usbIndicator } from "./usb.mjs";
import { emulatorPanel, takeLink, findLink, served } from "./emulator.mjs";
import { followDevice } from "./follow.mjs";
import { emulatorWindow } from "./emu-window.mjs";
import { subnav } from "./subnav.mjs";
import { sdcardPanel } from "./sdcard.mjs";
import { patcherPage } from "./patcher.mjs";
import { patternToolsPage } from "./pattern-tools.mjs";
import { rescuePage } from "./rescue.mjs";
import { checkVerdict } from "../../data/rescue.mjs";
import { collectMidi, midiVerdict } from "./midi-report.mjs";
import { supportPage } from "./support.mjs";
import { seenBefore, startPage } from "./start.mjs";
import { changelogPage } from "./changelog.mjs";
import { discordPage } from "./discord.mjs";
import { accountPage } from "./account.mjs";
import { forgetProfileDraft, openProfileDraft } from "./profile.mjs";
import { splashPage } from "./splash.mjs";
import { animationsPage } from "./animations.mjs";
import { terminalPanel } from "./terminal.mjs";
import { featuresPage } from "./features.mjs";
import { accessoriesPage } from "./accessories.mjs";
import { cardFilesPage } from "./card-files.mjs";
import { backupsPage } from "./backups.mjs";
import { nearbySection, openNearby, steerControl } from "./nearby.mjs";
import { recordingsPage } from "./recordings.mjs";
import { usbSound } from "./usb-sound.mjs";
import { baukastenPage } from "./baukasten.mjs";
import { scriptsPanel, renderThumb } from "./scripts.mjs";
import { Terminal } from "../../src/terminal.mjs";
import { loadBlechSet } from "../../src/patcher.mjs";
import { hasBlechSysex, BLECH_SYSEX_HOOKS_SYNTH } from "../../src/firmware.mjs";
import { patchesPresent, selectFor } from "../../src/patch.mjs";
import { sharedProbe } from "./probe.mjs";
import { installedApp, watchForUpdate, showNews } from "./update.mjs";
import { apply as applySettings, get as setting, reducedMotion, settingsPage } from "./settings.mjs";
import { toast, toastFor } from "./toast.mjs";
import { saveFile } from "./save-file.mjs";
import { t } from "./i18n.mjs";
import { dropzoneClear } from "./dropzone-clear.mjs";

const $ = sel => document.querySelector(sel);

/** Whether Korgs build carries BLECH already; the set that says what BLECH is loads once. Unreadable counts as yes. */
let blechSet = null;
async function hasBlech(bytes) {
  try {
    blechSet ??= await loadBlechSet(async url => {
      const res = await fetch(url);
      if (!res.ok) throw new Error(url);
      return res.json();
    });
    return (await patchesPresent(bytes, selectFor(blechSet.patches, "stock").patches)).some(p => p.present);
  } catch {
    return true;
  }
}

/** The pages that read Hacktribes tables: Korgs plain build has none of them. */
const NEEDS_TABLES = ["fx", "mod"];

/** Fields a person may change in this phase: plain fields, no expert ones. */
const editable = f => f.edit !== "readonly" && f.edit !== "expert" && f.source !== "unknown";

const PART_GROUPS = [
  ["backup.group.sound", ["sample", "oscEdit", "pitch", "glide", "voiceAssign"]],
  ["backup.group.filter", ["filterType", "cutoff", "resonance", "egInt"]],
  ["backup.group.mod", ["modType", "modSpeed", "modDepth"]],
  ["backup.group.eg", ["egOn", "attack", "decay", "level", "pan"]],
  ["backup.group.fx", ["ifxOn", "ifxType", "ifxEdit", "mfxSend", "grooveType", "grooveDepth"]],
  ["backup.group.play", ["mute", "priority", "padVelocity", "scaleMode", "motionMode"]],
];

/** The open file, the pattern being edited and what can be undone. */
const doc = {
  kind: null,           // "backup" | "single"
  fileName: null,
  file: null,
  pattern: null,
  number: 1,
  history: [],
  open: null,

  get(id, ix = []) { return this.pattern.raw(id, ix); },

  set(id, ix, raw) {
    const change = this.pattern.setRaw(id, ix, raw);
    this.commit();
    if (this.open) this.open.push(change);
    else this.history.push({ number: this.number, changes: [change] });
    updateActions();
    return change;
  },

  /** Several writes that undo as one, such as switching a step on. */
  group(fn) {
    this.open = [];
    try { fn(); } finally {
      if (this.open.length) this.history.push({ number: this.number, changes: this.open });
      this.open = null;
      updateActions();
    }
  },

  commit() { if (this.kind === "backup") this.file.replace(this.number, this.pattern); },

  undo() {
    const entry = this.history.pop();
    if (!entry) return;
    if (entry.number !== this.number) selectPattern(entry.number);
    for (const change of [...entry.changes].reverse()) this.pattern.undo(change);
    this.commit();
    renderPattern();
    updateActions();
  },

  bytes() { return this.kind === "backup" ? this.file.toBytes() : toSinglePattern(this.pattern); },
};

function updateActions() {
  const loaded = !!doc.pattern;
  window.dispatchEvent(new Event("cee:pattern-loaded"));
  $("#cee-save").disabled = !loaded;
  $("#cee-undo").disabled = !doc.history.length;
  $("#cee-changes").textContent = doc.history.length ? t("backup.changes", { count: doc.history.length }) : "";
}

function section(title, children, meta = "") {
  return el("section", { className: "ui-section" }, [
    el("div", { className: "ui-section-head" }, [el("h2", { className: "ui-section-title", textContent: title }), meta ? el("span", { className: "ui-section-meta", textContent: meta }) : null]),
    ...children,
  ]);
}

const controls = [];
function fieldControl(id, ix = []) {
  const f = field(id);
  const c = control(f, () => doc.get(id, ix), raw => doc.set(id, ix, raw));
  controls.push(c);
  return c.node;
}

let steps = null;
let partTabs = null;
let currentPart = 0;

function partPanel(p) {
  const known = new Set(PART_GROUPS.flatMap(([, ids]) => ids));
  const rest = fieldsOf("pattern").filter(f => f.area === "parts" && editable(f) && !known.has(f.id.slice(5)));
  const groups = PART_GROUPS.map(([title, ids]) =>
    el("div", { className: "cee-group" }, [el("h3", { textContent: t(title) }), el("div", { className: "cee-grid" }, ids.map(id => fieldControl(`part.${id}`, [p])))]));
  if (rest.length) groups.push(el("div", { className: "cee-group" }, [el("h3", { textContent: t("backup.group.more") }), el("div", { className: "cee-grid" }, rest.map(f => fieldControl(f.id, [p])))]));
  return groups;
}

function renderPattern() {
  controls.length = 0;
  const main = $("#cee-main");
  const patternFields = fieldsOf("pattern").filter(f => editable(f) && f.area === "pattern");
  const masterFields = fieldsOf("pattern").filter(f => editable(f) && f.area === "master");

  const tabs = el("div", { className: "ui-tabs cee-part-tabs" });
  tabs.setAttribute("role", "tablist");
  tabs.setAttribute("aria-label", t("backup.parts"));
  // One panel per tab, as ui.tabs expects; only the open one holds controls.
  const panels = [];
  for (let p = 0; p < 16; p++) {
    const tab = el("button", { type: "button", className: "ui-tab", id: `cee-part-tab-${p}`, textContent: String(p + 1) });
    tab.setAttribute("role", "tab");
    tab.dataset.tab = String(p);
    tab.setAttribute("aria-controls", `cee-part-panel-${p}`);
    tab.setAttribute("aria-selected", String(p === currentPart));
    tab.setAttribute("aria-label", t("backup.part", { part: p + 1 }));
    if (p !== currentPart) tab.tabIndex = -1;
    tabs.append(tab);
    const panel = el("div", { className: "ui-tabpanel", id: `cee-part-panel-${p}`, tabIndex: 0, hidden: p !== currentPart });
    panel.setAttribute("role", "tabpanel");
    panel.setAttribute("aria-labelledby", `cee-part-tab-${p}`);
    panels.push(panel);
  }

  steps = stepEditor(doc);
  const name = doc.get("pattern.name") || t("backup.noName");
  main.replaceChildren(
    section(doc.kind === "backup" ? t("backup.patternTitle", { number: doc.number, name }) : name, [el("div", { className: "cee-grid" }, patternFields.map(f => fieldControl(f.id)))]),
    section(t("backup.master"), [el("div", { className: "cee-grid" }, masterFields.map(f => fieldControl(f.id)))]),
    section(t("backup.parts"), [tabs, ...panels]),
    section(t("steps.title"), [steps.node], t("backup.part", { part: currentPart + 1 })),
  );

  const showPart = p => {
    currentPart = p;
    controls.length = 0;
    panels.forEach((panel, i) => panel.replaceChildren(...(i === p ? partPanel(p) : [])));
    steps.show(p);
    main.querySelector(".ui-section:last-child .ui-section-meta").textContent = t("backup.part", { part: p + 1 });
  };
  if (window.ui?.tabs) {
    partTabs = window.ui.tabs(tabs, { hash: false, onChange: id => showPart(Number(id)) });
    partTabs.select(String(currentPart), { persist: false });
  }
  showPart(currentPart);
}

function selectPattern(n) {
  doc.number = n;
  doc.pattern = doc.file.pattern(n);
  for (const b of document.querySelectorAll(".cee-pattern-list button")) b.setAttribute("aria-current", String(Number(b.dataset.n) === n));
}

function renderList() {
  const list = el("ul", { className: "ui-list cee-pattern-list" });
  for (let n = 1; n <= doc.file.count; n++) {
    const b = el("button", { type: "button", className: "cee-pattern-item" }, [el("span", { className: "cee-pattern-num", textContent: String(n) }), el("span", { className: "ui-truncate", textContent: doc.file.name(n) || t("backup.noName") })]);
    b.dataset.n = String(n);
    list.append(el("li", {}, b));
  }
  list.addEventListener("click", e => {
    const b = e.target.closest("button[data-n]");
    if (!b) return;
    selectPattern(Number(b.dataset.n));
    renderPattern();
  });
  $("#cee-side").replaceChildren(el("h2", { className: "ui-section-title", textContent: t("backup.list") }), list);
}

async function load(file) {
  const input = $("#cee-file");
  const error = $("#cee-error");
  try {
    const bytes = new Uint8Array(await file.arrayBuffer());
    // Parse into locals first; the open document changes only when this worked.
    const single = bytes.length === 0x100 + 0x4000;
    const parsed = single ? parseSinglePattern(bytes) : PatternFile.parse(bytes);
    error.hidden = true;
    doc.history = [];
    doc.fileName = file.name;
    doc.kind = single ? "single" : "backup";
    if (single) {
      doc.file = null;
      doc.pattern = parsed;
      $("#cee-split").dataset.single = "true";
      $("#cee-side").replaceChildren();
    } else {
      doc.file = parsed;
      $("#cee-split").dataset.single = "false";
      renderList();
      selectPattern(1);
    }
    $("#cee-start").hidden = true;
    $("#cee-split").hidden = false;
    $("#cee-loaded").textContent = (single ? t("backup.loaded.one", { file: file.name }) : t("backup.loaded.many", { file: file.name, count: doc.file.count }));
    renderPattern();
    updateActions();
  } catch (e) {
    const message = e instanceof FileError ? e.message : t("sampleset.unreadable", { error: e.message });
    if (window.ui?.rejectFile) window.ui.rejectFile(input, message); else toast(message, "error");
  }
}

function save() {
  saveFile(doc.bytes(), doc.fileName || "patterns.e2sallpat", { analytics: { feature: "patterns", item_id: "all" } });
}

/** Fetching from and sending to the device's pattern buffer. */
function patternDevice(device) {
  const say = (text, kind = "info") => { toast(text, kind); };
  const update = () => {
    const s = device.session;
    $("#cee-pattern-device").hidden = !s;
    $("#cee-send-pattern").disabled = !s || !doc.pattern;
    $("#cee-pattern-undo").disabled = !s || !s.history.some(h => h.pattern);
  };

  $("#cee-fetch").addEventListener("click", async () => {
    if (doc.history.length && !(await window.ui.confirm({ title: t("backup.fetch.confirm"), text: t("backup.fetch.confirmText"), confirmLabel: t("backup.fetch.confirmLabel"), danger: true }))) return;
    if (device.session?.busy) return;
    try {
      const block = await device.session.fetchPattern();
      doc.kind = "single";
      doc.file = null;
      doc.fileName = "vom-geraet.e2spat";
      doc.history = [];
      doc.pattern = new Pattern(block);
      $("#cee-split").dataset.single = "true";
      $("#cee-side").replaceChildren();
      $("#cee-start").hidden = true;
      $("#cee-split").hidden = false;
      $("#cee-loaded").textContent = t("backup.fetched.buffer");
      renderPattern();
      updateActions();
      say(t("backup.fetched", { name: doc.pattern.name || t("backup.noName") }), "ok");
    } catch (e) {
      say(t("backup.fetchFailed", { error: e.message }), "error");
    }
    update();
  });

  $("#cee-send-pattern").addEventListener("click", async () => {
    const s = device.session;
    if (!s) return;
    const buttons = ["#cee-send-pattern", "#cee-pattern-undo", "#cee-fetch"].map(sel => $(sel));
    buttons.forEach(b => { b.disabled = true; });
    const release = s.reserve();
    try {
      await s.idle();
      await sendPattern(s);
    } catch (e) {
      say(t("backup.aborted", { error: e.message }), "error");
    } finally {
      release();
      buttons.forEach(b => { b.disabled = false; });
      update();
    }
  });

  async function sendPattern(s) {
    const finish = beginTransfer({ feature: "patterns", route: "usb", item_id: "custom" });
    let active = t("backup.unknown");
    try { active = new Pattern(await s.fetchPattern()).name || t("backup.noName"); } catch (e) {
      finish("error", { error_code: "failed" });
      say(t("backup.noBackup", { error: e.message }), "error");
      return;
    }
    const edit = { kind: "patternSend", block: Uint8Array.from(doc.pattern.bytes) };
    let checked;
    try { checked = await s.check(edit); }
    catch (error) { finish("error", { error_code: "failed" }); throw error; }
    if (checked.verdict === "blocked") { finish("unavailable", { error_code: "unavailable" }); say(t("backup.blocked", { reasons: checked.reasons.map(r => r.message).join(" ") }), "error"); return; }
    const warnings = checked.reasons.map(r => t("backup.warning", { message: r.message })).join("\n");
    const yes = await window.ui.confirm({
      title: t("backup.send.title"),
      text: `${t("backup.send.text", { name: active })}${warnings ? `\n\n${warnings}` : ""}`,
      confirmLabel: t("backup.send.confirm"),
    });
    if (!yes) { finish("cancelled"); return; }
    say(t("backup.sending"));
    let res;
    try { res = await s.apply(edit, { confirmed: checked.token }); }
    catch (error) { finish("error", { error_code: "failed" }); throw error; }
    finish(res.ok ? "success" : "error", res.ok ? {} : { error_code: "failed" });
    if (res.ok) say(t("backup.sent", { name: active }), "ok");
    else if (res.needsConfirmation) say(t("backup.changed"), "error");
    else if (res.gate?.verdict === "blocked") say(t("backup.blocked", { reasons: res.gate.reasons.map(r => r.message).join(" ") }), "error");
    else say(`${res.error?.message ?? t("common.aborted")}${res.pending?.now ? ` ${res.pending.now.text}` : ""}${s.blocked ? ` ${t("backup.decide")}` : ""}`, "error");
    device.log?.(res.ok ? t("backup.sentLog") : t("backup.failedLog", { error: res.error?.message ?? t("backup.locked") }), res.ok ? "ok" : "error");
    if (s.blocked) device.showDecision?.();
  }

  $("#cee-pattern-undo").addEventListener("click", async () => {
    const s = device.session;
    if (!s) return;
    const release = s.reserve();
    try {
      await s.idle();
      const res = await s.undo();
      say(res.ok ? t("backup.undone") : t("backup.undoFailed", { error: res.error.message }), res.ok ? "ok" : "error");
    } catch (e) {
      say(t("backup.undoFailed", { error: e.message }), "error");
    } finally {
      release();
      update();
    }
  });

  return { update };
}

/** The emulator cannot start while a real device is connected: ask, disconnect, then switch the emulator on. */
async function startAfterDisconnect(device, emulator) {
  if (!device.session) return;
  const yes = await window.ui?.confirm({ title: t("app.disconnect.title"), text: t("app.disconnect.text"), confirmLabel: t("app.disconnect.confirm") });
  if (!yes || !device.session) return;
  await device.disconnect();
  try { toast(await emulator().powerOn(), "info"); } catch (e) { toast(e.text ?? e.message, "error", { help: "h:emulator:fix" }); }
}

/** Pages that share one navbar title: a switch goes between the emulator and the real device. */
const MODES = { emu: true, device: true };

/** Navbar: the title of the open page, the controls the pages put into it, and the settings menu with the open page's rows. */
function navbar({ onMode }) {
  let page = "start";
  let emuAction = null;
  let resetAction = null;
  let emulated = "e2";
  let cardButton = null;
  let cardStatus = null;
  let pluginActions = [];
  let baukastenActions = [];
  const settings = {};
  const trails = {};
  const homes = {};
  const parents = {};
  // One switch: off is the emulator, on the real device and its connection. onMode answers false when the device cannot be chosen.
  const modeSwitch = $("#cee-mode-switch");
  const menu = disclosureMenu($("#cee-sd-menu-button"), $("#cee-sd-menu"));
  modeSwitch.addEventListener("change", () => {
    if (onMode(modeSwitch.checked ? "device" : "emu") === false) modeSwitch.checked = page === "device";
  });
  /** The emulator's part of the menu always holds the same rows; a row is off in the modes its data-modes leaves out. */
  function renderRows() {
    const shown = page === "device" ? "device" : emulated === "esx" ? "esx" : "emu";
    for (const row of $("#cee-menu-emu").children) {
      row.disabled = !row.dataset.modes.split(" ").includes(shown);
      // A row that goes off takes the focus with it, and Escape would no longer reach the menu.
      if (row.disabled && row.contains(document.activeElement)) $("#cee-sd-menu-button").focus({ preventScroll: true });
    }
    // The ESX-1 has no USB port, so the bar shows no USB state for it.
    $("#cee-usb").hidden = page === "emu" && emulated === "esx";
  }
  // Under the two choices: the card's switch, its folder, the emulator's own window and its reset.
  const placeRows = () => {
    $("#cee-emu-rows").replaceChildren(...[cardButton, emuAction, resetAction].filter(Boolean));
    render();
  };
  function render() {
    const mode = page in MODES;
    // The start page carries its own big title, so the bar names no page there.
    $("#cee-nav-title").hidden = mode || page === "start";
    $("#cee-mode").hidden = !mode;
    $("#cee-menu-emu").hidden = !mode;
    const own = settings[page] ?? [];
    $("#cee-menu-page").hidden = !own.length;
    $("#cee-menu-page").replaceChildren(...own);
    if (mode) {
      modeSwitch.checked = page === "device";
      const title = $("#cee-mode-title");
      title.dataset.i18n = page === "device" ? "mode.device" : "mode.emu";
      title.textContent = t(title.dataset.i18n);
    } else {
      // A page with sub-pages shows where you are as a breadcrumb: Plugins › Dokumentation › the section you read.
      // Every crumb but the last leads back: the title to the page's start sub-page, a step with `go` to that step.
      const parts = trails[page] ?? [];
      const tab = $(`#cee-tab-${page}`);
      // The label only: a badge on the tab (the "!" of a new release) is no part of the page's name.
      const name = tab?.querySelector("[data-i18n]")?.textContent ?? tab?.textContent ?? "";
      const link = (text, onclick) => el("button", { type: "button", className: "cee-crumb-link", textContent: text, onclick });
      const title = parts.length && tab ? link(name, () => (homes[page] ?? (() => tab.click()))()) : name;
      // A page that opens from another one (Splash Screen from the Studio) carries that one's title in front.
      const parent = parents[page] && $(`#cee-tab-${parents[page]}`);
      const front = parent ? [link(parent.querySelector("[data-i18n]").textContent, () => parent.click()), el("span", { className: "cee-crumb" }, [title])] : [title];
      $("#cee-nav-title").replaceChildren(...front, ...parts.map((t, i) => {
        const text = typeof t === "string" ? t : t.text;
        return t.go && i < parts.length - 1
          ? el("span", { className: "cee-crumb" }, el("button", { type: "button", className: "cee-crumb-link", textContent: text, onclick: t.go }))
          : el("span", { className: "cee-crumb", textContent: text });
      }));
    }
    renderRows();
    // The card's state line (for screen readers) stays in the bar: a live region in the shut menu would say nothing.
    cardStatus ??= cardButton?.querySelector("#cee-sd-status") ?? null;
    const state = page === "emu" ? [cardStatus].filter(Boolean) : page === "scripts" ? pluginActions : page === "baukasten" ? baukastenActions : [];
    $("#cee-nav-state").replaceChildren(...state);
  }
  return {
    page(id) {
      // Between the emulator and the real device the menu stays open: its own switch leads there.
      if (!(page in MODES && id in MODES)) menu.close();
      page = id;
      render();
    },
    /** Closes the settings menu and says whether it was open. */
    closeMenu: () => menu.close(),
    /** The rows of the page `id` in the settings menu, between the account and the link to the settings page. */
    settings(id, nodes) { settings[id] = nodes; render(); },
    /** A control the emulator page puts into the navbar (the button for its own window). */
    emu(node) { emuAction = node; placeRows(); },
    /** The emulator's reset, last in the menu. */
    reset(node) { resetAction = node; placeRows(); },
    /** The choice of the emulated device: Electribe 2 or ESX-1. */
    model(node) { $("#cee-emu-model-row").replaceChildren(node); },
    /** Which device the emulator shows, "e2" or "esx". */
    emulates(id) { emulated = id; renderRows(); },
    /** The emulator's SD card: its switch and the button that opens its folder. */
    card(node) { cardButton = node; placeRows(); },
    /** The switch for the real device's sound over USB. */
    usbSound(node) { $("#cee-sound-row").replaceChildren(node); },
    /** Öffnen and Speichern of the plugin editor while it is open. */
    plugins(nodes) { pluginActions = nodes; render(); },
    /** Exportieren of the Baukasten while its export page is open. */
    baukasten(nodes) { baukastenActions = nodes; render(); },
    /** `ids` open from the page `id`: their breadcrumb begins there. */
    under(id, ids) { for (const child of ids) parents[child] = id; },
    /** The breadcrumb after the title of `id`: the sub-page and, in the docs, the section. `home` opens the start sub-page. */
    trail(id, parts, home) { trails[id] = parts; if (home) homes[id] = home; if (id === page) render(); },
  };
}

/**
 * A navbar button with a panel under it.
 * A disclosure, not role=menu, since its rows are switches and buttons; Escape and a click outside close it, and a
 * button row closes it after it ran.
 */
function disclosureMenu(button, panel) {
  const close = (refocus = false) => {
    if (panel.hidden) return false;
    panel.hidden = true;
    button.setAttribute("aria-expanded", "false");
    if (refocus) button.focus({ preventScroll: true });
    return true;
  };
  button.addEventListener("click", () => {
    if (!panel.hidden) { close(); return; }
    panel.hidden = false;
    button.setAttribute("aria-expanded", "true");
    [...panel.querySelectorAll("input:not([type=radio]), input[type=radio]:checked, button")].find(n => n.getClientRects().length && !n.matches(":disabled"))?.focus({ preventScroll: true });
  });
  for (const part of [button, panel]) part.addEventListener("keydown", e => { if (e.key === "Escape" && !panel.hidden) { e.preventDefault(); close(true); } });
  panel.addEventListener("click", e => { if (e.target.closest("button")) close(); });
  document.addEventListener("pointerdown", e => { if (!panel.hidden && !panel.contains(e.target) && !button.contains(e.target)) close(); });
  return { close };
}

/** The emulator's SD card in the navbar: the switch that puts it in and the button that shows its folder. */
function cardBar(nav) {
  const bar = el("div", { className: "cee-sd-bar", id: "cee-emu-card" });
  nav.card(bar);
  return bar;
}

/** Below 60rem the sidebar is a drawer behind the menu button. */
function sidebarDrawer() {
  const side = $("#cee-sidebar");
  const button = $("#cee-menu");
  const set = open => {
    side.toggleAttribute("data-open", open);
    button.setAttribute("aria-expanded", String(open));
    // The drawer stands before the page in the tab order, so the focus has to go in.
    if (open) (side.querySelector("[role=tab][aria-selected=true]") ?? side.querySelector("a, button"))?.focus();
  };
  button.addEventListener("click", () => set(!side.hasAttribute("data-open")));
  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && side.hasAttribute("data-open")) { set(false); button.focus({ preventScroll: true }); }
  });
  // The drawer covers the menu button; a tap on the page beside it closes it.
  document.addEventListener("pointerdown", e => {
    if (side.hasAttribute("data-open") && !side.contains(e.target) && !button.contains(e.target)) set(false);
  });
  return { close() { const open = side.hasAttribute("data-open"); set(false); return open; } };
}

/** The sidebar folds away on wide screens; the choice is kept in this browser. */
function sidebarFold() {
  const app = $(".cee-app");
  const button = $("#cee-collapse");
  const right = $(".cee-right");
  const fading = [$("#cee-brand"), $("#cee-side-body")];
  const token = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const ms = name => parseFloat(token(name)) || 0;
  let busy = null;
  const set = fold => {
    app.toggleAttribute("data-collapsed", fold);
    button.setAttribute("aria-expanded", String(!fold));
    try { localStorage.setItem("cee.fold", fold ? "1" : "0"); } catch {}
  };
  // Page and toggle glide from where they stood to where the new layout puts them (the layout switches at once,
  // only transforms run); the title and the list fade out before folding and in after unfolding.
  const animate = async fold => {
    const easing = token("--ease-out") || "ease-out";
    const from = { page: right.getBoundingClientRect().left, toggle: button.getBoundingClientRect().left };
    if (fold) await Promise.all(fading.map(n => n.animate([{ opacity: 1 }, { opacity: 0 }], { duration: ms("--dur-fast"), easing, fill: "forwards" }).finished));
    set(fold);
    for (const n of fading) n.getAnimations().forEach(a => a.cancel());
    const glide = (node, dx) => dx && node.animate([{ transform: `translateX(${dx}px)` }, { transform: "none" }], { duration: ms("--dur-slow"), easing }).finished;
    await Promise.all([
      glide(right, from.page - right.getBoundingClientRect().left),
      // Folded, the sidebar is just the toggle's box and would clip the toggle sliding out of it: the box moves.
      glide(fold ? $("#cee-sidebar") : button, from.toggle - button.getBoundingClientRect().left),
      ...(fold ? [] : fading.map(n => n.animate([{ opacity: 0 }, { opacity: 1 }], { duration: ms("--dur-slow"), easing }).finished)),
    ]);
  };
  // A remembered fold stands from the first frame, without moving.
  try { if (localStorage.getItem("cee.fold") === "1") set(true); } catch {}
  button.addEventListener("click", () => {
    const fold = !app.hasAttribute("data-collapsed");
    if (busy) return;
    if (reducedMotion()) { set(fold); return; }
    busy = animate(fold).catch(() => set(fold)).finally(() => { busy = null; });
  });
}

function boot() {
  // Before the tabs store the open page: a 1.4.x user's last page is one sign of having used the app.
  try { seenBefore(window.localStorage); } catch { /* blocked storage: a first visit */ }
  applySettings();
  const discord = discordPage($("#cee-discord"));

  const emu = takeLink();
  let areas = null;
  let measuredPage = null;
  let accountState = "unknown";
  let analysisOn = getConsent().app;
  const recordPage = id => {
    if (id && id !== measuredPage && track("page_viewed", { page: id, account_state: accountState })) measuredPage = id;
  };
  subscribeConsent(choice => {
    const wasOn = analysisOn;
    analysisOn = choice.app;
    if (!analysisOn) measuredPage = null;
    else if (!wasOn) recordPage(areas?.current);
  });
  // Picking the mode that is open already changes nothing; ui.tabs would show the empty device panel instead of the drawing.
  // The switch "Echtes Gerät" is the connection: on while a real Electribe is connected (or the app connects to it),
  // off while none is. `want` is how it was last turned by hand, null until then: the app connects by itself whenever an
  // Electribe is there ("Automatisch verbinden"), also after a pull turned the switch off, unless it was turned off by hand.
  // Untouched, the switch leaves the Electribe alone while the emulator is in use.
  let mode = "emu";
  let want = null;
  const emulating = () => areas?.current === "emu" || !!emulator?.port.running;
  const connectsItself = () => setting("autoConnect") && (want === "device" || (want === null && !emulating()));
  const pickMode = id => {
    mode = want = id;
    if (id === "device") return device.chosen();
    // The panel shows and drives the emulator only: a real device's mirror, inputs and sound belong to "Echtes Gerät".
    void recordings?.mute();
    device.leaveReal();
  };
  /** A real Electribe connected (also by itself) or went away: the switch and the page follow, the hand choice stays. */
  let endSteering = () => {};
  const onReal = on => {
    if (on) endSteering();
    const next = on ? "device" : "emu";
    if (mode === next) return;
    mode = next;
    if (areas?.current === (on ? "emu" : "device")) areas.select(next, { focus: false });
  };
  const onMode = id => {
    // Nothing on the cable: stay on the emulator. "unknown" (MIDI not granted yet) passes, the connect button asks for it.
    if (id === "device" && usb.state === "absent") { toast(t("mode.none"), "info"); return false; }
    pickMode(id);
    if (id !== areas?.current) areas?.select(id, { focus: false });
  };
  const nav = navbar({ onMode });
  const drawer = sidebarDrawer();
  const way = backWay({ areas: () => areas, close: [() => { const menu = document.querySelector(".cee-sf-menu"); menu?.dispatchEvent(new Event("close")); return !!menu; }, nav.closeMenu, drawer.close] });
  window.__GELUMPE_BACK = way.back;
  const menuAccount = $("#cee-menu-account");
  const menuSettings = $("#cee-menu-settings");
  menuAccount.append(icon("arrowUpRight"));
  menuSettings.prepend(icon("slidersHorizontal"));
  menuSettings.append(icon("arrowUpRight"));
  let profileDialog, profileUser, loadingProfile = false;
  const account = accountPage($("#cee-account"), {
    onDelete: forgetProfileDraft,
    onProfile: openProfile,
    onSettings: () => areas?.select("settings"),
    onSignIn: () => track("account_sign_in"),
    onState({ user, accountState: state }) {
      if (state !== accountState) {
        accountState = state;
        if (measuredPage && state !== "unknown") track("account_state_observed", { account_state: state });
      }
      const avatar = $("#cee-menu-account-avatar");
      $("#cee-menu-account-name").textContent = user?.display_name ?? t("account.none");
      avatar.hidden = !user?.avatar_url;
      $("#cee-menu-account-icon").toggleAttribute("hidden", !avatar.hidden);
      if (user?.avatar_url) avatar.src = user.avatar_url;
      else avatar.removeAttribute("src");
      if (profileDialog?.open && profileUser !== user?.id) profileDialog.close();
    },
  });
  $("#cee-sd-menu-button").addEventListener("click", () => drawer.close());
  const openFromMenu = tab => { areas?.select(tab); $(`#cee-area-${tab}`).focus({ preventScroll: true }); };
  menuAccount.addEventListener("click", () => openFromMenu("account"));
  menuSettings.addEventListener("click", () => openFromMenu("settings"));
  const markMenu = id => {
    menuAccount.setAttribute("aria-current", id === "account" ? "page" : "false");
    menuSettings.setAttribute("aria-current", id === "settings" ? "page" : "false");
  };
  async function openProfile() {
    const user = account.user();
    if (!user || loadingProfile || profileDialog?.open) return;
    loadingProfile = true;
    try {
      const profile = await account.ownProfile(user.id);
      if (account.user()?.id !== user.id) return;
      profileUser = user.id;
      profileDialog = openProfileDraft(user, profile, account);
      profileDialog.addEventListener("close", () => {
        if (!profileDialog?.open) { profileDialog = null; profileUser = null; }
      }, { once: true });
    } catch {
      if (account.user()?.id === user.id) toast(messageText("profile.loadError"), "error");
    } finally {
      loadingProfile = false;
    }
  }
  const transport = createMidiTransport(window);
  const usb = createUsbWatch({ transport, permissions: navigator.permissions, hidden: () => document.hidden });
  usbIndicator($("#cee-nav-end"), usb, () => onMode("device"));
  $("#cee-nav-end").append($("#cee-sd-menu-box"));
  // The navbar wraps on narrow screens, so anchors and scrollIntoView keep clear of its real height (app.css).
  const navBox = $(".cee-navbar");
  // On a phone held sideways the bar can be folded away (app.css): the drawn Electribe then gets its height.
  const fold = $("#cee-nav-fold");
  fold.addEventListener("click", () => {
    const folded = $(".cee-app").toggleAttribute("data-bar-folded");
    fold.setAttribute("aria-expanded", String(!folded));
  });
  new ResizeObserver(() => document.documentElement.style.setProperty("--cee-navbar-real", `${navBox.offsetHeight}px`)).observe(navBox);
  settingsPage($("#cee-settings"), installedApp(), { transport, permissions: navigator.permissions, usb });
  usb.start();
  sidebarFold();
  if (!usbSound()) for (const id of ["tab", "area"]) $(`#cee-${id}-recordings`).remove();
  const options = subnav();
  options.owns("start", ["about"]);
  options.owns("emu", ["device"]);
  options.owns("baukasten", ["splash", "anim"]);
  nav.under("baukasten", ["splash", "anim"]);
  // Changelogs and the console have no entry in the list: they are sub-items of the page they belong to.
  const single = (tab, { id, title, icon }) => options.pages(tab, {
    id: `cee-${tab}-pages`,
    label: t("nav.options", { area: $(`#cee-tab-${tab} [data-i18n]`).textContent }),
    items: [{ id, title, icon }],
    pick: () => areas?.select(id),
    owns: [id],
  });
  const ownedPages = [
    single("patcher", { id: "changelog", title: t("nav.changelog"), icon: "clock" }),
    single("emu", { id: "console", title: t("nav.console"), icon: "terminal" }),
    ...(inApp() ? [single("sample-ai", { id: "generated", title: t("nav.generated"), icon: "list" })] : []),
  ];
  nav.under("sample-ai", ["generated"]);
  const changelog = changelogPage($("#cee-changelog"), [$("#cee-tab-patcher"), $("#cee-patcher-page-changelog")]);
  let fx = null;
  let patterns = null;
  let ptools = null;
  let emulator = null;
  let follow = null;
  let popout = null;
  let terminal = null;
  let sd = null;
  let sampleset = null;
  let editor = null;
  let catalog = null;
  let stems = null;
  let sampleAi = null;
  let card = null;
  let backups = null;
  let recordings = null;
  let splash = null;
  let animations = null;
  let start = null;
  let scripts = null;
  let patcher = null;
  let baukasten = null;
  // One session on the emulator's port, shared by the effect editor's probe and the terminal's rehearsal.
  const probe = sharedProbe(() => emulator?.port, () => emulator?.lack("sysex") ?? null);
  let restrictNow = () => {};
  const device = devicePanel($("#cee-device"), {
    onSession: () => {
      const info = device?.session?.device;
      setAnalyticsContext({ model: info ? info.hacktribe ? "hacktribe" : info.sampler ? "red" : "blue" : "unknown", firmware_version: info?.version?.join("."), connection: info ? device.session.port === emulator?.port ? "emulator" : "real_device" : "none" });
      start?.sessionChanged(); patcher?.update(); scripts?.sessionChanged(); sampleset?.sessionChanged(); catalog?.sessionChanged(); card?.sessionChanged(); backups?.sessionChanged(); splash?.sessionChanged(); animations?.sessionChanged(); restrictNow(); fx?.sessionChanged(); patterns?.update(); ptools?.sessionChanged(); terminal?.update(); usb.setConnected(!!device?.session && !device.session.sender.disconnected && device.session.port !== emulator?.port);
    },
    emulator: () => emulator?.port,
    view: () => emulator,
    probe,
    usb,
    auto: connectsItself,
    diagnose: () => { areas?.select("settings"); $("#cee-midi")?.scrollIntoView({ block: "start" }); $("#cee-midi-rescan")?.focus({ preventScroll: true }); },
    onReal,
  });
  // "Echtes Gerät" shows the emulator's Electribe drawing; the connection controls sit above it in that mode only.
  $("#cee-emu").before($("#cee-device"));
  $("#cee-device").hidden = true;
  patterns = patternDevice(device);
  ptools = patternToolsPage($("#cee-ptools"), { device });
  // The device page is one of the two modes of the emulator entry, so its own tab stays out of the list.
  // Pattern-Werkzeuge and Samples are built but not offered (docs/entscheidungen.md). Without ?labs their tabs
  // leave the list before ui.tabs reads it, so neither the navigation nor #ptools / #samples reaches them.
  if (!new URLSearchParams(location.search).has("labs")) for (const tab of document.querySelectorAll("#cee-areas [data-labs]")) tab.remove();
  // The app runs their models.
  if (!inApp()) for (const tab of document.querySelectorAll("#cee-areas [data-app]")) tab.remove();
  const listed = () => areas.ids.filter(id => !$(`#cee-tab-${id}`).hidden && $(`#cee-tab-${id}`).getAttribute("aria-disabled") !== "true");
  /** Korgs plain build or the synth's in the emulator and no real device: Presets and Modulationen stay shut, visibly. The synth with BLECH opens Presets, whose records BLECH writes there too. */
  let plainStock = false;
  let plainWhy = t("app.shut.stock");
  let plainOpen = [];
  const restrict = () => {
    // The ESX-1 in the emulator: nothing of the editor is for it (src/firmware.mjs lackOf), its files never reach these pages.
    const esx = emulator?.model === "esx";
    const none = !emulator?.firmware;
    let closed = false;
    for (const id of NEEDS_TABLES) {
      const shut = ((plainStock && !plainOpen.includes(id)) || none) && !device.session;
      closed ||= shut && areas?.current === id;
      const tab = $(`#cee-tab-${id}`);
      tab.setAttribute("aria-disabled", String(shut));
      if (shut) tab.title = esx ? t("app.shut.esx") : none ? t("app.shut.none") : plainWhy;
      else tab.removeAttribute("title");
    }
    if (closed) areas.select("emu", { focus: false });
  };
  // The page BPM & Loops is part of the editor; its old address leads there.
  if (location.hash === "#loop") history.replaceState(null, "", "#sample-editor");
  // The list of a sample file opens in the catalog.
  if (location.hash === "#sampleset") history.replaceState(null, "", "#sample-catalog");
  areas = window.ui?.tabs ? window.ui.tabs($("#cee-areas"), {
    persist: "cee.area",
    onChange: id => {
      recordPage(id);
      way.opened(id);
      device.wake();
      // all pages scroll the window: without this the next page opens where the last one was scrolled to
      window.scrollTo({ top: 0, behavior: "instant" });
      nav.page(id);
      options.page(id);
      markMenu(id);
      for (const pages of ownedPages) pages.select(id);
      $("#cee-device").hidden = id !== "device";
      if (id === "device") { $("#cee-area-emu").hidden = false; $("#cee-area-device").hidden = true; }
      // The Emulator tab opens the mode that is kept: with "Echtes Gerät" chosen, that is the device page (switch on), never the emulator page with a device behind it.
      if (id === "emu" && mode === "device") { queueMicrotask(() => { if (mode === "device") areas.select("device", { focus: false }); }); return; }
      // The device page shows a connected Electribe only: reached by its address without one, the emulator opens.
      if (id === "device" && mode !== "device") { queueMicrotask(() => { if (mode !== "device") areas.select("emu", { focus: false }); }); return; }
      popout?.realDevice(id === "device");
      if (id === "console") terminal?.update();
      editor?.select(id === "sample-editor");
      catalog?.select(id === "sample-catalog");
      stems?.select(id === "stems");
      sampleAi?.select(["sample-ai", "generated"].includes(id) ? id : null);
      if (id === "changelog") changelog.opened();
      if (id === "discord") discord.opened();
      if (id === "account") void account.opened();
      if (id === "start") start?.opened();
      card?.select(id === "card");
      backups?.select(id === "backups");
      recordings?.select(id === "recordings");
    },
  }) : null;
  $("#cee-sidebar").addEventListener("click", e => { if (e.target.closest("[role=tab], .cee-nav-subitem")) drawer.close(); });
  // The Studio's home has no sub-item: the entry leads to it, also while another page of the Studio is open.
  $("#cee-tab-baukasten").addEventListener("click", () => baukasten?.page("home"));
  if (areas) {
    nav.page(areas.current);
    markMenu(areas.current);
    options.page(areas.current);
    for (const pages of ownedPages) pages.select(areas.current);
    if (areas.current === "discord") discord.opened();
    if (areas.current === "account") void account.opened();
    $("#cee-device").hidden = areas.current !== "device";
    if (areas.current === "device") { $("#cee-area-emu").hidden = false; $("#cee-area-device").hidden = true; }
    // No Electribe is connected at the start: the switch is off, so the emulator opens; it turns on once one connects.
    if (areas.current === "device") areas.select("emu", { focus: false });
  }
  // The tab list stands vertically and skips the hidden tab; ui.tabs would walk into it.
  $("#cee-areas").addEventListener("keydown", e => {
    const keys = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1, Home: "first", End: "last" };
    if (!areas || !(e.key in keys) || !e.target.closest("[role=tab]") || e.altKey || e.ctrlKey || e.metaKey) return;
    e.preventDefault();
    e.stopPropagation();
    const ids = listed();
    const at = ids.indexOf(options.entry(areas.current));
    const to = keys[e.key] === "first" ? 0 : keys[e.key] === "last" ? ids.length - 1 : (at + keys[e.key] + ids.length) % ids.length;
    areas.select(ids[to], { focus: true });
  }, true);
  restrictNow = restrict;
  window.addEventListener("cee:pattern-loaded", () => patterns.update());
  let storage = null;
  try { storage = window.localStorage; } catch { /* blocked: the scripts and the follow switch stay in memory */ }
  follow = followDevice({ device, emulator: () => emulator, probe, fx: () => fx, storage });
  fx = fxPanel($("#cee-fx"), {
    device, embedded: true,
    onSent: sent => follow?.redraw(sent),
    pickerExtra: follow.node,
    idle: t("app.fxIdle"),
    live: async () => (emulator?.port.running ? probe() : null),
    emulator: () => emulator,
  });
  levelsPanel($("#cee-levels"), {
    session: async () => device.session ?? (emulator?.port.running ? probe() : null),
    presets: () => fx.presets(),
    openPreset: slot => { if (fx.open("ifx", slot)) $("#cee-fx").scrollIntoView?.({ block: "start" }); },
    device,
  });
  emulator = emulatorPanel($("#cee-emu"), emu.link, {
    deviceArea: device, onConnect: next => sd?.connect(next), onBlocked: () => startAfterDisconnect(device, () => emulator), onFirmware: () => device.firmwareChanged(),
    // The card in the navbar is the shown device's: the Electribe 2's SD card or the ESX-1's SmartMedia card.
    onModel: id => {
      nav.emulates(id);
      // A switch out of sight must not turn itself on when an Electribe 2 is plugged in again.
      if (id === "esx") want = "emu";
      if (emulator?.link) sd?.connect(emulator.link);
      restrict();
      start?.firmwareChanged();
    },
  });
  const modulations = modulationsPage($("#cee-mod"), { emulator });
  baukasten = baukastenPage($("#cee-baukasten"), { presets: fx, device, sub: options, trail: (parts, home) => nav.trail("baukasten", parts, home), navbar: nodes => nav.baukasten(nodes), openArea: id => { location.hash = id; ({ splash, anim: animations })[id]?.home(); } });
  samplesPage($("#cee-samples"), { device, emulator, probe });
  const toEditor = (file, bpm = null) => { areas?.select("sample-editor"); void editor.open(file, { bpm }); };
  const catalogs = catalogStore({ loose: () => t("catalogs.mine") });
  const inEmulator = async () => {
    const there = await sd.card();
    return there && { card: there, blue: emulator.build === "synth" };
  };
  const places = () => samplePlaces({ session: cabled(), emulator: inEmulator, toast });
  const restart = () => (emulator.port.running ? () => emulator.restart() : null);
  const openSamples = () => areas?.select("sample-catalog");
  const ai = inApp() ? aiClient() : null;
  const add = catalogAdd({ catalogs, places, made: ai ? aiSounds(ai) : async () => [], toEditor });
  const write = chosen => writer(chosen);
  const toStems = ai ? file => { areas?.select("stems"); void stems.take(file); } : undefined;
  sampleset = samplesFilePage($("#cee-sampleset"), { device, catalogs, add, write, toStems });
  const writer = catalogWriter({ catalogs, places, samples: sampleset, restart });
  const keeper = catalogKeeper({ catalogs, samples: sampleset, openSamples });
  const save = soundSaver({ places, catalogs, keeper, samples: sampleset, openSamples, restart });
  editor = sampleEditorPage($("#cee-sample-editor"), { save, toStems });
  catalog = catalogPage($("#cee-sample-catalog"), {
    list: $("#cee-sampleset"), samples: sampleset, catalogs, add, write,
    connected: () => !!device.session && !device.session.sender.disconnected, trail: (parts, home) => nav.trail("sample-catalog", parts, home),
  });
  // The tabs have opened their page already.
  editor.select(areas?.current === "sample-editor");
  catalog.select(areas?.current === "sample-catalog");
  if (ai) {
    stems = stemsPage($("#cee-stems"), { client: ai, toEditor, save });
    sampleAi = sampleAiPage($("#cee-sample-ai"), { client: ai, all: $("#cee-generated"), open: id => areas?.select(id), toEditor, toCatalog: keeper.ask });
    stems.select(areas?.current === "stems");
    sampleAi.select(["sample-ai", "generated"].includes(areas?.current) ? areas.current : null);
  }
  let fxFirmware = null;
  let modFirmware = null;
  let plainFor = null;
  let fxRunning = false;
  let noFirmware = null;
  let startFirmware = null;
  setInterval(() => {
    const running = !!emulator.port.running;
    if (running !== fxRunning) { fxRunning = running; if (running) setTimeout(() => fx.refresh(), 3000); }
    if (emulator.firmware && emulator.firmware !== fxFirmware) {
      fxFirmware = emulator.firmware;
      fx.loadBytes(fxFirmware).catch(() => {});
      terminal?.update();
    }
    if (emulator.firmware && emulator.firmware !== plainFor) {
      const bytes = plainFor = emulator.firmware;
      // the synth has none of Hacktribe's tables, with or without patches
      (emulator.build === "stock" ? hasBlech(bytes).then(yes => !yes) : Promise.resolve(emulator.build === "synth")).then(plain => {
        if (plainFor !== bytes) return;
        plainStock = plain;
        plainWhy = emulator.build === "synth" ? t("app.shut.synth") : t("app.shut.stock");
        plainOpen = emulator.build === "synth" && hasBlechSysex(bytes, BLECH_SYSEX_HOOKS_SYNTH) ? ["fx"] : [];
        restrict();
      });
    }
    if (emulator.firmware && emulator.firmware !== modFirmware) { modFirmware = emulator.firmware; modulations.loadBytes(modFirmware).catch(() => {}); }
    if (emulator.firmware !== startFirmware) { startFirmware = emulator.firmware; start?.firmwareChanged(); }
    baukasten.update();
    if (!emulator.firmware !== noFirmware) { noFirmware = !emulator.firmware; restrict(); }
  }, 1000);
  // Shut from the first frame, not a second later: before that a click still opened a page without its tables.
  noFirmware = !emulator.firmware;
  restrict();
  nav.model(emulator.modelSwitch);
  nav.emulates(emulator.model);
  nav.reset(emulator.resetButton);
  sd = sdcardPanel(cardBar(nav), emulator, { bar: true });
  popout = emulatorWindow(emulator, { place: node => nav.emu(node) });
  popout.realDevice(areas?.current === "device");
  // The folder the patcher named for its last copy, for the Rettung page; it lasts until the app closes.
  let target = null;
  // The patcher's last red test, for Blechy; it lasts until the app closes, a passed test clears it.
  let tested = null;
  patcher = patcherPage($("#cee-patcher"), { emulator, show: id => areas?.select(id), session: () => device.session ?? null, usbState: () => usb.state, connect: () => pickMode("device"), onTarget: folder => { target = folder; start?.done(); }, onTest: failure => { tested = failure; } });
  // A session on the emulator's port is no Electribe, so the Rettung page only asks one on a cable.
  const cabled = () => (device.session && device.session.port !== emulator?.port && !device.session.sender.disconnected ? device.session : null);
  start = startPage($("#cee-start-page"), {
    storage, session: cabled, emulator: () => emulator, drawPlugin: renderThumb,
    connectsItself: () => usb.state !== "unknown" && connectsItself(),
    openTry: (kind, id) => {
      areas?.select(kind === "plugin" ? "scripts" : "baukasten");
      (kind === "plugin" ? scripts : baukasten).open(id);
    },
  });
  usb.subscribe(() => { start.sessionChanged(); patcher?.update(); });
  rescuePage($("#cee-rescue"), {
    hardware: () => cabled()?.hardware?.() ?? null,
    firmware: () => (cabled()?.device?.blech ? "blech" : null),
    target: () => target,
    test: () => tested,
    read: {
      midi: async () => midiVerdict(await collectMidi({ transport, permissions: navigator.permissions, usb: usb.state, app: installedApp(), agent: navigator.userAgent }), mode),
      version: () => checkVerdict(installedApp()?.version),
    },
  });
  supportPage({ avatar: $("#cee-support-avatar"), wallpaper: $("#cee-support-wallpaper") });
  featuresPage($("#cee-features"));
  accessoriesPage($("#cee-accessories"));
  card = cardFilesPage($("#cee-card"), {
    device,
    // As on the emulator page: a page with neither the app nor `npm start` behind it is the website.
    web: async () => !window.__GELUMPE_APP && !window.__GELUMPE_MOBILE && !emu.link && !(await served()),
    go: id => areas?.select(id),
    openSamples: async copy => { if (await sampleset.openFromCard(copy)) openSamples(); },
    emulatorCard: () => sd.card(),
  });
  card.select(areas?.current === "card");
  backups = backupsPage($("#cee-backups"), { session: cabled });
  backups.select(areas?.current === "backups");
  openNearby().then(nearby => {
    if (!nearby) return;
    $("#cee-midi").before(nearbySection(nearby));
    const control = steerControl(nearby, { phone: !!window.__GELUMPE_MOBILE });
    $("#cee-steer-row").replaceChildren(control.node);
    // While this phone steers a computer the drawing stands for the device there, not for one on the phone's own cable.
    endSteering = () => nearby.leave();
    nearby.start(emulator, async now => {
      control.steering(!!now);
      if (!now) return null;
      await device.leaveReal();
      areas?.select("emu", { focus: false });
      let runs = null;
      return { power(on) {
        if (on !== runs) toast(t(on ? "nearby.steer.on" : "nearby.steer.nothing", { peer: now.peer }), "info");
        runs = on;
      } };
    });
  });
  if (usbSound()) {
    recordings = recordingsPage($("#cee-recordings"), { openPage: () => areas?.select("recordings") });
    nav.usbSound(recordings.listenSwitch);
  }
  recordings?.select(areas?.current === "recordings");
  splash = splashPage($("#cee-splash"), { trail: (parts, home) => nav.trail("splash", parts, home), device });
  animations = animationsPage($("#cee-animations"), { trail: (parts, home) => nav.trail("anim", parts, home), device });
  // A run from the console opens the Plugins page, where the run area shows it.
  scripts = scriptsPanel($("#cee-scripts"), { storage, sub: options, session: () => device.session ?? null, onRun: () => areas?.select("scripts", { focus: false }), trail: (parts, home) => nav.trail("scripts", parts, home), navbar: nodes => nav.plugins(nodes) });
  // The console always talks to the emulator; this switch in the settings menu lets a script go on to a connected Electribe.
  const forward = el("input", { type: "checkbox", role: "switch", id: "cee-term-forward" });
  nav.settings("console", [el("label", { className: "ui-switch cee-emu-row cee-term-forward" }, [forward, el("span", { className: "ui-switch-track", ariaHidden: "true" }), t("app.forward")])]);
  terminal = terminalPanel($("#cee-terminal"), {
    terminal: new Terminal({ device, emulator, probe, forward: () => forward.checked, refusal: () => t("console.direct.writes") }),
    device, scripts, forward,
    lack: () => emulator.lack("sysex"),
    power: () => emulator.powerOn(),
  });
  recordPage(areas?.current);
  queueMicrotask(() => offerAnalyticsConsent());
  // The app always starts with the link in its address and opens on the start page; a link opened in the browser goes to the emulator.
  // A link that names only one of the two services gets the other from the page server (findLink).
  if (emu.fresh) areas?.select(window.__GELUMPE_APP ? "start" : "emu");
  findLink(emu).then(found => {
    if (!found.fresh || found.link === emu.link) return;
    emulator.connect(found.link);
    sd.connect(found.link);
    if (!emu.fresh) areas?.select("emu");
  });

  dropzoneClear($("#cee-file"), () => { $("#cee-error").hidden = true; });
  $("#cee-file").addEventListener("change", e => {
    $("#cee-error").hidden = true;
    const f = e.target.files?.[0];
    if (f) load(f);
  });
  $("#cee-reload").addEventListener("change", e => {
    const f = e.target.files?.[0];
    if (f) load(f);
    e.target.value = "";
  });
  $("#cee-save").addEventListener("click", save);
  $("#cee-undo").addEventListener("click", () => doc.undo());
  document.addEventListener("keydown", e => {
    const inPatterns = !$("#cee-area-patterns").hidden;
    const typing = e.target.closest("input:not([type=range]):not([type=checkbox]):not([type=radio]), textarea, select");
    if ((e.metaKey || e.ctrlKey) && e.key === "z" && !e.shiftKey && inPatterns && !typing) {
      e.preventDefault();
      doc.undo();
    }
  });
  updateActions();
  document.documentElement.dataset.ceeReady = "1";
}

if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot, { once: true });
else boot();

watchForUpdate($("#cee-update"), undefined, toastFor("h:updates"), () => !!setting("beta"));
showNews(toast);

// Known external links use the desktop navigation handler.
if (window.__GELUMPE_APP) for (const link of document.querySelectorAll("a[href^='https://www.paypal.me/'], a[href^='https://www.korg.com/'], a[href^='https://github.com/'], a[href^='https://www.instagram.com/']")) link.target = "_self";
