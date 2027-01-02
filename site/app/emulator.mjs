/**
 * The emulator area: the own firmware runs in the local emulator service
 * (`npm run emu`), and its display shows here live. Files go only to that
 * service on this computer. A VSB runs on the Electribe 2's service, the three
 * files of the ESX-1 on the ESX-1's (`npm run emu:esx`); the area shows the
 * front of the device whose firmware was chosen last.
 */
import { el, fileAccept } from "./fields.mjs";
import { text as messageText } from "../../src/text.mjs";
import { stateText } from "./state.mjs";
import { toastFor } from "./toast.mjs";
import { identify, buildOf, hardwareOf, lackOf, hasBlechSysex, firmwareName, esxPart, esxUpload, BLECH_SYSEX_HOOKS_SYNTH, ESX_MODEL, ESX_KINDS } from "../../src/firmware.mjs";
import { devicePanel } from "./panel.mjs";
import { esxPanel } from "./panel-esx.mjs";
import { LCD_WIDTH } from "../../data/panel-esx.mjs";
import { FONT, FONT_FIRST } from "../../data/script/font.mjs";
import { LedPlayer } from "./led-trace.mjs";
import { appLog, emuBase, parseEmuLink, phoneEmulator, withService } from "./emu-link.mjs";
import { firmwareDialog } from "./firmware-dialog.mjs";
import { icon } from "./icons.mjs";
import { unzipFirmware } from "../../src/zip.mjs";
import { usbVolume } from "./usb-volume.mjs";
import { t } from "./i18n.mjs";
import { beginOperation } from "./analytics-transfer.mjs";
/** An error of this page opens Blechy at its topic (data/rescue.mjs). */
const toast = toastFor("h:emulator:fix");

const VSB_SIZE = 0x200100;
const STORE = "cee.emu";
const DB = "cee.emu.files";

/** The chosen VSB stays in this browser (IndexedDB), so a reload does not forget it. It never leaves this computer. */
const keep = {
  open: () => new Promise((resolve, reject) => {
    const req = indexedDB.open(DB, 1);
    req.onupgradeneeded = () => req.result.createObjectStore("files");
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  }),
  async run(mode, work) {
    const db = await this.open();
    return new Promise((resolve, reject) => {
      const tx = db.transaction("files", mode);
      const req = work(tx.objectStore("files"));
      tx.oncomplete = () => { db.close(); resolve(req.result); };
      tx.onerror = () => { db.close(); reject(tx.error); };
    });
  },
  put(key, value) { return this.run("readwrite", st => st.put(value, key)).catch(() => {}); },
  get(key) { return this.run("readonly", st => st.get(key)).catch(() => undefined); },
  delete(key) { return this.run("readwrite", st => st.delete(key)).catch(() => {}); },
};

const STATE_WORDS = {
  empty: ["muted", "emu.state.empty"],
  loaded: ["muted", "emu.state.loaded"],
  running: ["ok", "emu.state.running"],
  stopped: ["muted", "emu.state.stopped"],
  crashed: ["error", "emu.state.crashed"],
  hung: ["warn", "emu.state.hung"],
  off: ["muted", "emu.state.off"],
};

/**
 * Where and with which key from `#emu=port:key`, or `#emu=/path:key` behind a reverse proxy, kept
 * for this tab only and taken out of the address bar. Call before anything else rewrites the address.
 * A path that leaves this page's origin is no link at all: the key stays here. `esx=…` is the ESX-1's service.
 */
export function takeLink() {
  if (/(?:^#|&)(?:emu|esx)=/.test(location.hash)) {
    const link = parseEmuLink(location.hash);
    if (link) {
      try { sessionStorage.setItem(STORE, JSON.stringify(link)); } catch {}
    }
    history.replaceState(null, "", location.pathname + location.search);
    // A link that leads elsewhere is forgotten, not followed; the page then looks for its own service.
    return { link, fresh: !!link };
  }
  try { return { link: JSON.parse(sessionStorage.getItem(STORE)) || null, fresh: false }; } catch { return { link: null, fresh: false }; }
}

/** Whether `link` names both services, the Electribe 2's and the ESX-1's (`esx`). */
const whole = link => !!(link && emuBase(link) && link.esx && emuBase(link.esx));

/**
 * Without a link, ask the page server: `npm start` runs both and tells the
 * page where the emulators listen (`esx` the ESX-1's service). A static host has no /emu.json.
 * A fresh link that names only one service (each service prints its own) keeps it and gets the other from there.
 */
export async function findLink(taken) {
  if (taken.link && taken.fresh && whole(taken.link)) return taken;
  // Any host may ask: the page server answers only its own loopback names and the origin a reverse
  // proxy serves it at (tools/serve.mjs), so a rebound name gets nothing.
  try {
    const res = await fetch("./emu.json", { cache: "no-store" });
    if (res.ok) {
      const served = await res.json();
      if (Number.isInteger(served?.port) && typeof served.token === "string") {
        const link = taken.link && taken.fresh ? { ...served, ...taken.link } : served;
        try { sessionStorage.setItem(STORE, JSON.stringify(link)); } catch {}
        return { link, fresh: true };
      }
    }
  } catch {}
  return taken;
}

/** Where the app is downloaded: the newest release on GitHub. */
export const DOWNLOAD = "https://github.com/KuhlerBuhler/kuhlers-gelumpe/releases/latest";

/**
 * Whether this page has an emulator service behind it: the page server of `npm start` (and docker-compose) answers
 * /emu.json, even with no emulator running. A static host such as GitHub Pages answers 404, and no emulator can run there.
 */
export async function served(fetchImpl = fetch) {
  try {
    const res = await fetchImpl("./emu.json", { cache: "no-store" });
    return res.ok;
  } catch {
    return false;
  }
}

/**
 * A colour of the display seen through the display light: `light` is [red, green, blue], each 0 to 255, the share of the
 * time each light pin is on (tools/emu/backlight.py). White, the stock light, keeps the colour; dark makes it black.
 * Without a light (no emulator data, a real device on the drawing) the colour stays as it is.
 */
export function lit(colour, light) {
  return light ? colour.map((c, i) => Math.round(c * light[i] / 255)) : colour;
}

/**
 * The colours of a set and a clear pixel, and of the backlight, as on the glass: of the two theme colours the lighter is
 * the backlight, the darker is a cell switched on, and that cell only dims the light (DIM of the way to the darker
 * colour), read off a photo of the real display (2026-11-12). Pages that show light pixels on dark just swap the two.
 */
function glass(style, light) {
  const on = parseColor(style.getPropertyValue("--cee-lcd-on"));
  const off = parseColor(style.getPropertyValue("--cee-lcd-off"));
  const sum = c => c[0] + c[1] + c[2];
  // Light pixels on dark (the catalog, DISPLAY INVERT): the dark colour is the ground, nothing is dimmed towards a light.
  if (sum(on) > sum(off)) return [lit(on, light), lit(off, light), lit(off, light), true];
  const back = off;
  const dim = c => (c === back ? c : c.map((v, i) => Math.round(back[i] + (v - back[i]) * DIM)));
  return [lit(dim(on), light), lit(dim(off), light), lit(back, light), false];
}

/** How far a cell switched on darkens the backlight towards the theme's dark colour. */
const DIM = 0.6;

/**
 * The display bytes: 8 pages of 128 columns, bit 0 the top row of a page. `light` as in lit(). Only the set pixels are
 * drawn; a clear pixel stays transparent and the canvas's background, the off colour, shows through it, as the light
 * shows through a clear cell of the glass.
 */
export function drawDisplay(canvas, bytes, light = null, { ground = false } = {}) {
  const ctx = canvas.getContext("2d");
  const style = getComputedStyle(canvas);
  const img = ctx.createImageData(128, 64);
  const [on, off, back, dark] = glass(style, light);
  const bit = (x, y) => (bytes[(y >> 3) * 128 + x] >> (y & 7)) & 1;
  // `ground` (catalog, Features): on dark ground every picture gets the black ground, when most pixels are set they are
  // the ground. Not for previews that show the picture as it is (the invert switch must still turn it).
  let set = 0;
  if (dark && ground) for (let y = 0; y < 64; y++) for (let x = 0; x < 128; x++) set += bit(x, y);
  const flip = set * 2 > 128 * 64 ? 1 : 0;
  for (let y = 0; y < 64; y++) {
    for (let x = 0; x < 128; x++) {
      if (bit(x, y) ^ flip) img.data.set([...on, 255], (y * 128 + x) * 4);
    }
  }
  backdrop(canvas, off);
  ctx.putImageData(img, 0, 0);
  grids.get(canvas)?.colour(back);
}

/** The colour behind the display canvas, which its clear (transparent) pixels show. */
function backdrop(canvas, off) {
  canvas.style.setProperty("--cee-lcd-back", `rgb(${off.join(" ")})`); // raw-ok: the off colour the display already read from its tokens
}

/** Each cell on the glass is drawn this share of its pitch, the rest is a margin on every side that shows the backlight. */
const CELL = 0.9;

/** The glass canvases laid over a display canvas (pixelGrid), by that canvas. */
const grids = new WeakMap();

/**
 * The display built like the real glass: the backlight behind, a layer of cells in front that can only be switched on
 * (dark) or off (clear). A second canvas over the 128 x 64 one fills the backlight and draws every cell that is not
 * clear as a square of CELL of its pitch, so a margin of the backlight shows around each one. It reads its cells from the
 * display canvas, so that canvas keeps its pixels as they are (pop-out window, tests). Below 3 screen pixels per display
 * pixel there is no room for a margin: the glass stays empty and the display canvas shows through.
 */
export function pixelGrid(display) {
  const grid = el("canvas", { className: "cee-lcd-grid" });
  grid.setAttribute("aria-hidden", "true");
  let back = null;
  const draw = () => {
    const box = display.getBoundingClientRect();
    const scale = window.devicePixelRatio || 1;
    const w = Math.round(box.width * scale);
    const h = Math.round(box.height * scale);
    if (grid.width !== w) grid.width = w;
    if (grid.height !== h) grid.height = h;
    const ctx = grid.getContext("2d");
    ctx.clearRect(0, 0, w, h);
    const cw = w / 128;
    const ch = h / 64;
    if (!back || cw < 3) return;
    const src = display.getContext("2d").getImageData(0, 0, 128, 64).data;
    ctx.fillStyle = `rgb(${back.join(" ")})`; // raw-ok: the backlight colour the display already read from its tokens
    ctx.fillRect(0, 0, w, h);
    // No rounding to whole screen pixels: every cell stays as wide as the next, and a margin thinner than one screen
    // pixel is drawn as a faint line, not a full one.
    const mx = (cw * (1 - CELL)) / 2;
    const my = (ch * (1 - CELL)) / 2;
    let fill = "";
    for (let y = 0; y < 64; y++) {
      for (let x = 0; x < 128; x++) {
        const i = (y * 128 + x) * 4;
        if (!src[i + 3]) continue; // a clear cell: only the backlight
        const next = `rgb(${src[i]} ${src[i + 1]} ${src[i + 2]} / ${src[i + 3] / 255})`; // raw-ok: a cell colour read from the display canvas
        if (next !== fill) ctx.fillStyle = fill = next;
        ctx.fillRect(x * cw + mx, y * ch + my, cw * CELL, ch * CELL);
      }
    }
  };
  // A window moved to a screen of another pixel density keeps the canvas's size: the window's resize draws again then.
  new ResizeObserver(draw).observe(display);
  window.addEventListener("resize", draw);
  const api = {
    node: grid,
    /** The display canvas has a new picture; `light` the backlight colour it was drawn in. */
    colour(light) {
      back = light;
      draw();
    },
  };
  grids.set(display, api);
  return api;
}

/**
 * The display as it looks: one byte per pixel, 0 clear to 15 dark, row by row (tools/emu/lcd.py).
 * Returns RGBA for a 128 x 64 image: the on colour, as opaque as the pixel is dark. A clear pixel is fully transparent,
 * so over the off colour each pixel comes out between the off and the on colour.
 */
export function shadeImage(levels, on) {
  const out = new Uint8ClampedArray(128 * 64 * 4);
  for (let i = 0; i < 128 * 64; i++) {
    const level = Math.min(levels[i], 15);
    if (!level) continue;
    out.set([...on, Math.round(level * 255 / 15)], i * 4);
  }
  return out;
}

export function drawShade(canvas, levels, light = null) {
  const ctx = canvas.getContext("2d");
  const style = getComputedStyle(canvas);
  const [on, off, back] = glass(style, light);
  backdrop(canvas, off);
  ctx.putImageData(new ImageData(shadeImage(levels, on), 128, 64), 0, 0);
  grids.get(canvas)?.colour(back);
}

function parseColor(value) {
  const probe = document.createElement("canvas").getContext("2d");
  probe.fillStyle = value.trim() || "#000"; // raw-ok: an unset LCD colour falls back to an unlit pixel
  probe.fillRect(0, 0, 1, 1);
  return Array.from(probe.getImageData(0, 0, 1, 1).data.slice(0, 3));
}

/** The ESX-1's display: one dot of a character is this many canvas pixels, drawn as a square of ESX_DOT_FILL of it. */
const ESX_DOT = 8;
const ESX_DOT_FILL = 7;
/** A character is 5 x 8 dots, 6 dots apart across and 9 down; line 1 has 8, line 2 has 6 (data/panel-esx.mjs). */
export const ESX_LCD = { width: (LCD_WIDTH[0] * 6 - 1) * ESX_DOT, height: 17 * ESX_DOT };
/** How strongly a dot that is off still shows on the glass, as a share of the way to the on colour. */
const ESX_GHOST = 0.07;

/**
 * The eight rows of five dots (bit 4 the left dot) of one character: codes 0 to 15 are the eight own characters of the
 * HD44780 (CGRAM, `cgram` the 64 bytes the service sends), the printable codes are drawn in the page's own 5 x 7 font
 * (data/script/font.mjs), not the controller's character ROM; any other code is blank.
 */
export function charRows(code, cgram) {
  if (code < 0x10) return Array.from({ length: 8 }, (_, y) => (cgram?.[(code & 7) * 8 + y] ?? 0) & 0x1F);
  const glyph = code >= FONT_FIRST && code < 0x7E ? FONT[code - FONT_FIRST] : null;
  return Array.from({ length: 8 }, (_, y) => (glyph ? glyph.reduce((row, column, x) => row | (((column >> y) & 1) << (4 - x)), 0) : 0));
}

/** The two lines of the ESX-1's display as text, for a screen reader: own characters are left out. */
export function esxText(bytes) {
  const line = (from, n) => Array.from(bytes.subarray(from, from + n), c => (c >= 0x20 && c < 0x7E ? String.fromCharCode(c) : " ")).join("").trim();
  return [line(0, LCD_WIDTH[0]), line(LCD_WIDTH[0], LCD_WIDTH[1])];
}

/**
 * The ESX-1's display from the service's `display` event: the codes of line 1 (8) and line 2 (6), then the 64 bytes of
 * the controller's own characters. In the colours of the page's LCD tokens.
 */
export function drawCharacters(canvas, bytes) {
  const ctx = canvas.getContext("2d");
  const [on, , back] = glass(getComputedStyle(canvas), null);
  const ghost = back.map((v, i) => Math.round(v + (on[i] - v) * ESX_GHOST));
  const cgram = bytes.subarray(LCD_WIDTH[0] + LCD_WIDTH[1]);
  ctx.fillStyle = `rgb(${back.join(" ")})`; // raw-ok: the backlight colour the display read from its tokens
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  LCD_WIDTH.forEach((cells, line) => {
    for (let cell = 0; cell < cells; cell++) {
      const rows = charRows(bytes[(line ? LCD_WIDTH[0] : 0) + cell], cgram);
      for (let y = 0; y < 8; y++) {
        for (let x = 0; x < 5; x++) {
          ctx.fillStyle = `rgb(${((rows[y] >> (4 - x)) & 1 ? on : ghost).join(" ")})`; // raw-ok: a dot in the colours read from the tokens
          ctx.fillRect((cell * 6 + x) * ESX_DOT, (line * 9 + y) * ESX_DOT, ESX_DOT_FILL, ESX_DOT_FILL);
        }
      }
    }
  });
}

/** 5 x 7 pixel letters, one byte per column, bit 0 the top row; just what the no-firmware screen needs. */
const GLYPHS = {
  N: [0x7F, 0x04, 0x08, 0x10, 0x7F], O: [0x3E, 0x41, 0x41, 0x41, 0x3E], F: [0x7F, 0x09, 0x09, 0x09, 0x01],
  I: [0x00, 0x41, 0x7F, 0x41, 0x00], R: [0x7F, 0x09, 0x19, 0x29, 0x46], M: [0x7F, 0x02, 0x0C, 0x02, 0x7F],
  W: [0x3F, 0x40, 0x38, 0x40, 0x3F], A: [0x7E, 0x11, 0x11, 0x11, 0x7E], E: [0x7F, 0x49, 0x49, 0x49, 0x41],
};
const FAKE_BOOT_MS = 5000;

/** Display bytes (the layout drawDisplay reads) with centred lines of text, each pixel drawn `scale` times. */
export function textScreen(lines, scale = 2) {
  const bytes = new Uint8Array(1024);
  const pitch = 6 * scale;
  const top = Math.floor((64 - lines.length * 8 * scale + scale) / 2);
  lines.forEach((line, row) => {
    const left = Math.floor((128 - line.length * pitch + scale) / 2);
    [...line].forEach((ch, i) => (GLYPHS[ch] || []).forEach((col, c) => {
      for (let y = 0; y < 7; y++) {
        if (!((col >> y) & 1)) continue;
        for (let dy = 0; dy < scale; dy++) for (let dx = 0; dx < scale; dx++) {
          const px = left + i * pitch + c * scale + dx;
          const py = top + row * 8 * scale + y * scale + dy;
          bytes[(py >> 3) * 128 + px] |= 1 << (py & 7);
        }
      }
    }));
  });
  return bytes;
}

/** The ESX-1's display bytes (the layout drawCharacters reads) with a centred text on each line, no own characters. */
function characterScreen(lines) {
  const bytes = new Uint8Array(LCD_WIDTH[0] + LCD_WIDTH[1] + 64).fill(0x20, 0, LCD_WIDTH[0] + LCD_WIDTH[1]);
  LCD_WIDTH.forEach((cells, line) => {
    const text = lines[line] ?? "";
    const from = (line ? LCD_WIDTH[0] : 0) + Math.floor((cells - text.length) / 2);
    [...text].forEach((ch, i) => { bytes[from + i] = ch.charCodeAt(0); });
  });
  return bytes;
}

/** States the device itself shows well enough: the status line says nothing, only a screen reader hears it. */
const QUIET = new Set(["empty", "loaded", "running", "stopped", "off"]);

export function emulatorPanel(root, link = null, { deviceArea = null, onConnect = () => {}, onBlocked = () => {}, onFirmware = () => {}, onModel = () => {} } = {}) {
  let events = null;
  let vsb = null;
  let base = null;
  let pushed = null;          // the VSB the service holds. It boots from its own flash after an update, so what it runs may not be `vsb`
  let resume = false;         // the service went away while the firmware ran: once it answers again, the page boots it again
  // Which emulated device the area shows and talks to: "e2" (a VSB, the Electribe 2's service) or "esx" (the ESX-1's
  // three files, its own service, `link.esx`). The ESX-1's files never reach `firmware`, `port` or the editor.
  /** The power key was pressed, and the service has not said yet how the start ended. */
  let starting = null;
  function finishStart(outcome) {
    starting?.(outcome);
    starting = null;
  }
  let model = "e2";
  let esx = null;             // the ESX-1's files: {BFS, BSS, BDS}, each {name, bytes, version}
  let esxPushed = null;       // the files the ESX-1's service holds

  const deviceBox = el("div", { className: "cee-emu-device", id: "cee-emu-device" });
  // On a static host (the website) no emulator can run: instead of the device a sentence says where it runs.
  const webNote = el("p", { className: "cee-note cee-emu-web", id: "cee-emu-web", hidden: true }, [
    t("emu.web.text"), " ",
    el("a", { className: "cee-text-link", href: DOWNLOAD, target: "_blank", rel: "noopener noreferrer", textContent: t("emu.web.link") }),
  ]);
  let web = false;
  const status = el("p", { className: "cee-emu-status ui-sr-only", id: "cee-emu-status", role: "status" });
  const canvas = el("canvas", { className: "cee-lcd", id: "cee-emu-lcd", width: 128, height: 64 });
  canvas.setAttribute("role", "img");
  canvas.setAttribute("aria-label", t("emu.display"));
  // What the device shows, as text: only a screen reader hears it (follow.mjs fills it in).
  const where = el("p", { className: "ui-sr-only", id: "cee-emu-where" });
  canvas.setAttribute("aria-describedby", "cee-emu-where");
  // The ESX-1's display: its characters on a canvas, its two lines as text for a screen reader.
  const esxCanvas = el("canvas", { className: "cee-lcd cee-esx-lcd", id: "cee-esx-lcd", width: ESX_LCD.width, height: ESX_LCD.height });
  esxCanvas.setAttribute("role", "img");
  esxCanvas.setAttribute("aria-label", t("emu.esx.display"));
  const esxWhere = el("p", { className: "ui-sr-only", id: "cee-esx-where" });
  esxCanvas.setAttribute("aria-describedby", "cee-esx-where");

  // Inputs go out one after another, so a release never overtakes its press.
  // Knob and touch moves only send their latest value.
  let queue = Promise.resolve();
  const latest = new Map();
  let emulatorKnobs = null;   // where the drawing's knobs stood for the emulator, while it shows a real device
  let external = false;       // the drawing shows a real device; the emulator neither draws nor takes input
  let mirrored = true;        // the real device's display is drawn (it has RAM access); without, the drawing stays blank
  /** A real device holds the Electribe 2's front only; the ESX-1's stays the emulator's. */
  const real = () => external && model === "e2";
  // Status events seen. The answer to an input carries the state from before the service took it: once a status event
  // came after the input went out, that event is newer and the answer's state is not shown.
  let statusSeq = 0;
  let steer = null;           // takes the drawing's inputs to the real device (DeviceSession.panel); null when it cannot
  let why = "";               // why the drawing cannot steer the real device, said once on the first press
  let hinted = false;
  // What the Electribe 2's drawing shows, for a phone that follows it (steer.mjs).
  const shown = {};
  const followers = new Set();
  const tell = change => { for (const follower of followers) follower(change); };
  const record = change => { Object.assign(shown, change); tell(change); };
  const paintBytes = (bytes, colour) => { drawDisplay(canvas, bytes, colour); record({ picture: { bytes, light: colour ?? null } }); };
  const paintShade = (shade, colour) => { drawShade(canvas, shade, colour); record({ picture: { shade, light: colour ?? null } }); };
  const paintLeds = (leds, all = false) => { device.showLeds(leds, all); record({ leds: all ? leds : { ...shown.leds, ...leds } }); };
  const recordPower = () => {
    const power = model === "e2" && (external || lastState === "running" || lastState === "hung");
    if (power !== shown.power) record({ power });
  };
  let lastShade = null;
  let lastDisplay = null;     // the 1-bit display last drawn, before levels come
  let light = null;           // the display light from the emulator, [red, green, blue] 0 to 255; null: the theme's colours
  const send = (cmd, coalesce) => {
    if (real()) {
      if (cmd.kind === "power") { if (cmd.down) onBlocked(); return; }
      // A real device on the drawing takes the same inputs over USB, when its firmware can (src/session.mjs, panel).
      if (!steer) {
        if (!hinted && why && cmd.down !== false) { hinted = true; toast(why, "info"); tell({ why }); }
        return;
      }
      // An encoder's clicks add up while one is on its way, as knob and touch moves only send their latest value.
      if (cmd.kind === "encoder") {
        coalesce = `encoder-${cmd.index}`;
        const waiting = latest.get(coalesce);
        if (waiting) cmd = { ...cmd, delta: Math.max(-127, Math.min(127, waiting.delta + cmd.delta)) };
      }
    }
    // A switched-off Electribe does not answer: the power key boots it, everything else is ignored.
    else if (lastState !== "running" && lastState !== "hung") {
      if (cmd.kind === "power" && cmd.down) { if (fake) endFake(); else boot(); }
      return;
    }
    if (coalesce) {
      const waiting = latest.has(coalesce);
      latest.set(coalesce, cmd);
      if (waiting) return;
    }
    const to = model;
    const via = real() ? steer : null;
    let seq = 0;
    queue = queue.then(() => {
      const next = coalesce ? latest.get(coalesce) : cmd;
      if (coalesce) latest.delete(coalesce);
      if (via) return via === steer ? via(next) : undefined;     // a device unplugged meanwhile gets nothing more
      seq = statusSeq;
      return api("/input", JSON.stringify(next), "application/json", to);
    }).then(s => { if ((via || (to === model && seq === statusSeq)) && s?.state && s.state !== lastState) showStatus(s); }, e => { say("error", t("common.error"), e.message); tell({ why: e.message }); });
  };
  let lastState = "empty";
  let lastDeviceMs = 0;
  // The service says when the firmware has shown its main screen. Before that the page sends no MIDI: the device
  // cannot get any while it starts, and the firmware asserts on it (MidiHandler.cpp, line 85). A service that
  // sends no `booted` (older, or a stand-in) counts as booted.
  let booted = false;
  let generation = 0;
  const device = devicePanel(send, { volume: usbVolume() });
  const esxFront = esxPanel(send);
  /** The front of the device the area shows. */
  const front = () => (model === "esx" ? esxFront : device);
  const ledPlayer = new LedPlayer();
  let ledFrame = 0;

  // The emulated DIN MIDI as a port pair, shaped like electribePorts() output,
  // so DeviceSession, planner and gate run unchanged against the firmware.
  let midiQueue = Promise.resolve();
  const name = "electribe2 sampler (Emulator)";
  const port = {
    name,
    in: { name, onmidimessage: null },
    out: {
      name,
      send(data) {
        // The ESX-1 speaks no SysEx of the Electribe 2: nothing of the editor goes to it.
        if (model !== "e2" || (lastState === "running" && !booted)) return;
        const body = Uint8Array.from(data);
        midiQueue = midiQueue.then(() => api("/midi", body, undefined, "e2")).catch(e => say("error", t("common.error"), e.message));
      },
    },
    ondisconnect: null,
    get running() { return model === "e2" && lastState === "running" && booted; },
    /** Marks the port as the emulator's: code may run on it (src/gate.mjs). */
    emulator: true,
    /** Counts the firmware's restarts, seen as device time running backwards or a new start, so a rehearsal can tell. */
    get generation() { return generation; },
  };

  let said = "";
  const say = (tone, word, text, quiet = false, extra = null, keep = false) => {
    const key = [tone, word, text, quiet, !!extra].join("\0");
    if (key === said) return;
    said = key;
    // The line is for screen readers only; what goes wrong is said in the toast, nothing stands above the device.
    status.replaceChildren(stateText(tone, word), el("span", { textContent: ` ${text}` }), ...(extra ? [" ", extra] : []));
    // A state the emulator reports by itself goes away again; it must not lie on the page's buttons. Why the firmware
    // crashed or hangs (`keep`) stays until it is closed: the person needs it to decide on a restart.
    if (!quiet && (tone === "error" || tone === "warn")) toast(text, keep ? "error" : "info");
  };
  // In the desktop app the app starts the emulator itself (src-tauri); the page started by `npm start` finds it through
  // /emu.json. Nobody is asked to run a command: the power key looks for it, and what fails is said in a toast.
  const inApp = !!window.__GELUMPE_APP;
  // In the app each device's service writes its own log (appLog).
  const startHint = (which = model) => inApp ? t("emu.start.app", { log: appLog(which) }) : t("emu.start.page");
  // The Android app starts a device's service when its power key is pressed, not with the page: it costs battery and memory.
  const phone = phoneEmulator(window);
  function setPhoneLink(which, to) {
    link = withService(link, which, to);
    try { sessionStorage.setItem(STORE, JSON.stringify(link)); } catch {}
  }
  async function startPhone(which) {
    try {
      setPhoneLink(which, await phone.start(which));
    } catch (e) {
      throw new Error(t("emu.start.mobile", { error: e?.message ?? e }));
    }
  }
  /** Looks for the emulator service of `which` device and connects to it; throws when there is none. */
  async function attach(which = model) {
    if (phone) await startPhone(which);
    else {
      const found = await findLink({ link: null, fresh: false });
      if (!found.link) throw new Error(startHint(which));
      link = { ...link, ...found.link };
    }
    listen();
    onConnect(link);
  }
  /** The Android app's service for work that does not begin with the power key, such as the firmware check. */
  const needed = async (which = model) => { if (phone && !linkOf(which)) await attach(which); };
  /** attach() with a toast; false when there is no service. */
  async function start() {
    try {
      await attach();
      return true;
    } catch (e) {
      toast(e.text ?? e.message, "error");
      return false;
    }
  }

  // A VSB for the Electribe 2, or the three files of the ESX-1 together.
  const vsbInput = el("input", { type: "file", className: "ui-sr-only", id: "cee-emu-vsb", accept: fileAccept(".VSB,.vsb,.BFS,.bfs,.BSS,.bss,.BDS,.bds"), multiple: true, tabIndex: -1 });
  vsbInput.setAttribute("aria-hidden", "true");
  const vsbInfo = el("span", { className: "ui-dropzone-files ui-sr-only", id: "cee-emu-vsb-info" });

  // Which device the area shows: the Electribe 2 first; the ESX-1 also before its files are chosen. Choosing a device's
  // files shows that device as well (useModel), and the switch follows.
  const modelInputs = {};
  const modelNames = { e2: "emu.model.e2", esx: "emu.model.esx" };
  const modelSwitch = el("div", { className: "ui-segmented cee-emu-model", role: "radiogroup", id: "cee-emu-model" }, Object.entries(modelNames).map(([id, key]) => {
    modelInputs[id] = el("input", { type: "radio", name: "cee-emu-model", value: id, checked: id === model, onchange: () => useModel(id) });
    return el("label", { className: "ui-segmented-option", id: `cee-emu-model-${id}` }, [modelInputs[id], el("span", { textContent: t(key) })]);
  }));
  modelSwitch.setAttribute("aria-label", t("emu.model"));
  modelSwitch.dataset.fill = "";

  // Which build the loaded VSB is (src/firmware.mjs); the places that need Hacktribe's functions ask `lack()`.
  let build = null;
  let blech = false;
  function setBuild(bytes) {
    build = bytes ? buildOf(bytes) : null;
    blech = !!bytes && (build === "synth" ? hasBlechSysex(bytes, BLECH_SYSEX_HOOKS_SYNTH) : hasBlechSysex(bytes));
  }
  /** The line for the file chooser; Korg's own build is a recognised file, it only is not the measured one. */
  /** A recognised file is said by the display; the line is for screen readers, what went wrong goes to the toast. */
  const showInfo = (text, wrong = false) => {
    vsbInfo.textContent = text;
    if (wrong) toast(text, "error");
  };
  const describe = (name, id, saved) => {
    const when = saved ? t("emu.file.saved") : "";
    if (id.build === "synth") return t("emu.file.synth", { name, when });
    if (id.build === "stock") return t("emu.file.stock", { name, when });
    if (id.known) return t("emu.file.known", { name, when });
    return saved ? t("emu.file.unknown", { name, when }) : t("emu.file.unknown.why", { name, reasons: id.reasons.join(" ") });
  };
  /** A file the emulator is not built for: said in the toast as well. */
  const unknown = id => id.build !== "synth" && id.build !== "stock" && !id.known;
  /** The ESX-1's three files, as the file chooser's line says them. */
  const describeEsx = (files, saved) => t("emu.file.esx", {
    names: ESX_KINDS.map(kind => files[kind].name).join(", "), version: files.BSS.version, when: saved ? t("emu.file.saved") : "",
  });

  // A switched-off Electribe takes its firmware on the display: drop the file there or tap it.
  const offerTitle = el("strong", { textContent: "SYSTEM.VSB" });
  const offerText = el("span");
  const offer = el("button", { type: "button", className: "cee-emu-offer", id: "cee-emu-offer" }, [offerTitle, " ", offerText]);
  offer.addEventListener("click", () => (real() ? onBlocked() : vsbInput.click()));
  /** Clears what the shown device keeps inside (patterns, Globals; on the ESX-1 its samples too), for the settings menu. */
  const resetButton = el("button", { type: "button", className: "cee-mode-item", id: "cee-emu-reset" }, [icon("eraser"), t("emu.reset")]);
  let resetting = false;
  resetButton.addEventListener("click", async () => {
    const which = model;
    const yes = await window.ui?.confirm({ title: t("emu.reset.title"), text: t(which === "esx" ? "emu.reset.text.esx" : "emu.reset.text"), confirmLabel: t("emu.reset.confirm"), danger: true });
    if (!yes || model !== which) return;
    resetting = resetButton.disabled = true;
    try {
      await booting;
      await needed(which);
      // The service of a phone that has just started holds no firmware yet, so the page says which Electribe it is.
      const answer = await api("/reset", JSON.stringify(which === "esx" ? {} : { hardware: hardwareOf(vsb) }), "application/json", which);
      if (model === which) showStatus(answer);
      toast(t("emu.reset.done"), "ok");
    } catch (e) {
      toast(e.text ?? e.message, "error");
    } finally {
      resetting = false;
      renderOffer();
    }
  });
  function renderOffer() {
    resetButton.disabled = resetting || !(model === "esx" ? esx : vsb);
    const off = lastState !== "running" && lastState !== "hung" && !fake && !real();
    const held = real() && !mirrored;
    offer.hidden = !off && !held;
    if (held) {
      offerTitle.textContent = t("emu.offer.connected");
      offerText.textContent = t("emu.offer.noDisplay");
      offer.title = t("emu.offer.disconnect");
      return;
    }
    const loaded = model === "esx" ? esx?.BSS.bytes : vsb;
    offerTitle.textContent = loaded ? t("emu.offer.loaded") : model === "esx" ? ESX_KINDS.map(kind => `.${kind}`).join(" ") : "SYSTEM.VSB";
    offerText.textContent = loaded ? firmwareName(loaded) : t("emu.offer.drop");
    // Its name is what the display says; what a tap does is the title.
    offer.title = loaded ? t("emu.offer.other") : t("emu.offer.pick");
  }

  /** The service of `which` device, or null without one: the Electribe 2's is `link` itself, the ESX-1's its `esx` part. */
  const linkOf = which => {
    const to = which === "esx" ? link?.esx : link;
    return to && emuBase(to) ? to : null;
  };
  const api = async (path, body, type = "application/octet-stream", which = model) => {
    const to = linkOf(which);
    if (!to) throw new Error(phone ? t("emu.notStarted") : startHint(which));
    let res;
    try {
      res = await fetch(`${emuBase(to)}${path}`, {
        method: "POST", body, headers: { "Content-Type": type, "X-Emu-Token": to.token },
      });
    } catch {
      throw new Error(phone ? t("emu.lost.mobile") : inApp ? t("emu.api.app", { log: appLog(which) }) : t("emu.api.page", { port: to.port }));
    }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || t("emu.api.status", { status: res.status }));
    return data;
  };

  function showStatus(s) {
    const [tone, key] = STATE_WORDS[s.state] || ["muted", null];
    const word = key ? t(key) : s.state;
    const live = state => state === "running" || state === "hung";
    const stopped = live(lastState) && !live(s.state);
    if (typeof s.device_ms === "number") {
      if (s.device_ms < lastDeviceMs) generation++;
      lastDeviceMs = s.device_ms;
    }
    if (s.state === "running" && lastState !== "running") generation++;
    if (s.error || s.state === "hung") finishStart("error");
    else if (s.state === "running" && s.booted !== false) finishStart("success");
    else if (s.state === "stopped") finishStart("cancelled");
    lastState = s.state;
    booted = s.state === "running" && s.booted !== false;
    if (stopped) port.ondisconnect?.();
    if (resume) {
      resume = false;
      // A service started again holds no firmware and runs none: the power key the person pressed before counts again.
      if (!live(s.state) && (model === "esx" ? esx : vsb)) queueMicrotask(boot);
    }
    const off = model === "esx" ? t("emu.esx.off") : t("emu.off");
    say(tone, word, s.error || (s.state === "running" ? t("emu.running") : s.state === "off" ? off : ""), QUIET.has(s.state) && !s.error, null, !!s.error);
    if (s.state !== "running") { ledPlayer.table({}); paintLeds({}, true); esxFront.showLeds({}, true); }
    if (!live(s.state)) light = null;
    // A real device on the drawing is switched on; its display shows whatever the emulator does.
    if (!fake && !real()) front().setPower(live(s.state));
    recordPower();
    deviceBox.dataset.state = s.state;
    renderOffer();
  }

  function drawLedFrame(now) {
    ledFrame = 0;
    if (external) return;
    const levels = ledPlayer.frame(now);
    if (Object.keys(levels).length) paintLeds(levels);
    if (ledPlayer.busy) ledFrame = requestAnimationFrame(drawLedFrame);
  }

  const REVIVE_MS = 60000;
  let revived = -Infinity;
  /** The Android app's service of the shown device is gone and comes back on another port, if at all: what ended it decides. */
  async function lostPhone() {
    finishStart("error");
    events.close();
    const which = model;
    const before = { service: linkOf(which), pushed, esxPushed };
    const ran = lastState === "running" || lastState === "hung";
    setPhoneLink(which, null);
    if (which === "esx") esxPushed = null; else pushed = null;
    if (ran) showStatus({ state: "stopped" });
    const why = await phone.ended(which).catch(() => "crashed");
    if (linkOf(which)) return;                             // the power key has started it again meanwhile
    if (why === "running") {
      setPhoneLink(which, before.service);
      if (which === "esx") ({ esxPushed } = before); else ({ pushed } = before);
      if (model === which) listen();
      return;
    }
    onConnect(link);
    if (model !== which) return;
    if (why === "stopped") { say("muted", t("emu.state.off"), t("emu.notStarted"), true); return; }
    say("warn", t("emu.state.lost"), why === "memory" ? t("emu.lost.memory") : t("emu.lost.mobile"));
    // After a crash what ran is booted again, but not a firmware that takes the service down each time.
    if (why === "memory" || !ran || performance.now() - revived < REVIVE_MS) return;
    // boot() does nothing while an earlier one still waits for the service that is gone.
    await booting;
    // Android starts no service for an app in the background.
    if (document.hidden) await new Promise(r => document.addEventListener("visibilitychange", r, { once: true }));
    if (model !== which || linkOf(which)) return;
    revived = performance.now();
    resume = true;
    if (!await start()) resume = false;
  }

  function listen() {
    events?.close();
    events = null;
    const to = linkOf(model);
    if (!to) {
      say("muted", t("emu.state.off"), t("emu.notStarted"), true);
      return;
    }
    events = new EventSource(`${emuBase(to)}/events?token=${encodeURIComponent(to.token)}`);
    events.addEventListener("status", e => { statusSeq++; showStatus(JSON.parse(e.data)); });
    // The ESX-1's display is characters: their codes and the controller's own characters, whose two hidden cells are
    // the symbols of the glass (data/panel-esx.mjs).
    if (model === "esx") {
      events.addEventListener("display", e => {
        const bytes = Uint8Array.from(atob(JSON.parse(e.data)), c => c.charCodeAt(0));
        drawCharacters(esxCanvas, bytes);
        esxFront.showSymbols(bytes.subarray(LCD_WIDTH[0] + LCD_WIDTH[1]));
        esxWhere.textContent = esxText(bytes).filter(Boolean).join(" / ");
      });
    }
    // The service sends the on/off display and, besides it, the levels the LCD shows while it
    // follows a switched pixel; once levels come, they are what is drawn.
    let shaded = false;
    if (model === "e2") events.addEventListener("display", e => {
      if (shaded) return;
      lastDisplay = Uint8Array.from(atob(JSON.parse(e.data)), c => c.charCodeAt(0));
      if (!external) paintBytes(lastDisplay, light);
    });
    events.addEventListener("shade", e => {
      shaded = true;
      lastShade = Uint8Array.from(atob(JSON.parse(e.data)), c => c.charCodeAt(0));
      if (!external) paintShade(lastShade, light);
    });
    // The colour of the display light, as the firmware drives its three pins (BLECH BACKLIGHT, a plugin's korg.backlight).
    events.addEventListener("backlight", e => {
      light = JSON.parse(e.data);
      if (external || fake) return;
      if (shaded && lastShade) paintShade(lastShade, light);
      else if (lastDisplay) paintBytes(lastDisplay, light);
    });
    events.addEventListener("leds", e => {
      if (!(lastState === "running" || lastState === "hung")) return;
      const leds = JSON.parse(e.data);
      if (model === "esx") { esxFront.showLeds(leds, true); return; }
      ledPlayer.table(leds);
      if (!external) paintLeds(leds, true);
    });
    // Every LED change with its device time: played at the device's pace, so a short flicker shows as on the device.
    events.addEventListener("ledtrace", e => {
      if (!(lastState === "running" || lastState === "hung")) return;
      ledPlayer.trace(JSON.parse(e.data), performance.now());
      if (external) { ledPlayer.settle(); return; }
      if (!ledFrame) ledFrame = requestAnimationFrame(drawLedFrame);
    });
    events.addEventListener("midi", e => {
      const hex = JSON.parse(e.data);
      port.in.onmidimessage?.({ data: Uint8Array.from(hex.match(/../g), h => parseInt(h, 16)) });
    });
    events.addEventListener("error", () => {
      if (phone) { lostPhone(); return; }
      if (events.readyState === EventSource.CLOSED || events.readyState === EventSource.CONNECTING) {
        // The app starts its service again on the same port (src-tauri), `npm start` too: whatever answers next
        // holds no firmware, and what ran is booted again once it is back.
        pushed = null;
        esxPushed = null;
        if (lastState === "running" || lastState === "hung") {
          showStatus({ state: "stopped" });
          resume = true;
        }
        const text = inApp ? t("emu.lost.app") : t("emu.lost.page");
        say("warn", t("emu.state.lost"), text);
        // A browser that gives up instead of trying again is asked again.
        if (events.readyState === EventSource.CLOSED) setTimeout(() => { if (events?.readyState === EventSource.CLOSED) listen(); }, 2000);
      }
    });
  }

  /**
   * The area shows and talks to `next` ("e2" or "esx") from now on. The other device's service keeps what it runs; its
   * display and LEDs are not followed while its front is away.
   */
  function useModel(next) {
    if (next === model) return;
    finishStart("cancelled");
    if (fake) endFake();   // on the front that showed it
    model = next;
    modelInputs[model].checked = true;
    queue = Promise.resolve();
    latest.clear();
    paintLeds({}, true);
    esxFront.showLeds({}, true);
    esxFront.showSymbols(null);
    for (const [id, node] of Object.entries(fronts)) node.hidden = id !== model;
    frames[model].append(offer);
    root.dataset.model = model;
    lastState = "empty";
    booted = false;
    showStatus({ state: "empty" });
    listen();
    keep.put("model", model);
    onModel(model);
  }

  /** The ESX-1's three files, in any order: each checked by its head (src/firmware.mjs esxPart). True when they are taken. */
  async function takeEsx(files) {
    const parts = {};
    for (const { name, bytes } of files) {
      const part = esxPart(bytes);
      const wrong = !part ? t("emu.esx.notPart", { name })
        : part.model !== ESX_MODEL ? t("emu.esx.model", { name, model: `0x${part.model.toString(16)}` })
          : !part.sumOk ? t("emu.esx.sum", { name })
            : parts[part.kind] ? t("emu.esx.twice", { kind: part.kind }) : null;
      if (wrong) { showInfo(wrong, true); return false; }
      parts[part.kind] = { name, bytes, version: part.version };
    }
    const missing = ESX_KINDS.filter(kind => !parts[kind]);
    if (missing.length) { showInfo(t("emu.esx.missing", { missing: missing.map(kind => `.${kind}`).join(", ") }), true); return false; }
    esx = parts;
    esxPushed = null;
    keep.put("esx", parts);
    showInfo(describeEsx(parts, false));
    useModel("esx");
    if (lastState !== "running" && lastState !== "hung") showStatus({ state: "loaded" });
    renderOffer();
    onFirmware();
    return true;
  }

  /** The chosen files: a VSB, the ESX-1's three files, or Korg's zip with either. True when the shown device can start with them. */
  async function takeFiles(chosen) {
    if (fake) endFake();
    const files = [];
    for (const file of chosen) {
      try { files.push(...await unzipFirmware(file)); } catch (e) { showInfo(t("patcher.zip.error", { file: file.name, error: e.message }), true); return false; }
    }
    if (!files.length) { showInfo(t("emu.zip.none", { file: chosen[0].name }), true); return false; }
    if (files.some(f => esxPart(f.bytes))) return takeEsx(files);
    const [{ name, bytes }] = files;
    const file = { name };
    // A file that is no VSB leaves the ESX-1 shown, and both devices' files, as they are.
    if (bytes.length !== VSB_SIZE && model === "esx") {
      showInfo(t("emu.size.info", { file: file.name, size: bytes.length, expected: VSB_SIZE }), true);
      toast(messageText("emu.size.toast", { file: file.name, size: bytes.length, expected: VSB_SIZE }), "error");
      return false;
    }
    useModel("e2");
    vsb = null;
    base = null;
    setBuild(null);
    keep.delete("vsb");
    if (bytes.length !== VSB_SIZE) {
      showInfo(t("emu.size.info", { file: file.name, size: bytes.length, expected: VSB_SIZE }), true);
      toast(messageText("emu.size.toast", { file: file.name, size: bytes.length, expected: VSB_SIZE }), "error");
      showStatus({ state: "empty" });
      return false;
    }
    const id = await identify(bytes);
    showInfo(describe(file.name, id, false), unknown(id));
    vsb = bytes;
    setBuild(bytes);
    keep.put("vsb", { name: file.name, bytes });
    if (lastState !== "running" && lastState !== "hung") showStatus({ state: "loaded" });
    renderOffer();
    onFirmware();
    return true;
  }

  // What starts a device that has no firmware; the emulator's own window in the app opens no outside page (desktop.rs).
  const firmwareAsk = firmwareDialog({
    take: takeFiles, start: () => boot(), pick: () => vsbInput.click(),
    korg: document.documentElement.dataset.ceeView !== "emulator" || !window.__GELUMPE_APP,
  });
  vsbInput.addEventListener("change", async () => {
    const chosen = [...(vsbInput.files ?? [])];
    if (!chosen.length) return;
    vsbInput.value = "";
    const files = await Promise.all(chosen.map(async f => ({ name: f.name, bytes: new Uint8Array(await f.arrayBuffer()) })));
    if (firmwareAsk.open) await firmwareAsk.use(files); else await takeFiles(files);
  });

  let booting = null;         // the boot under way, a promise
  let fake = null;
  /**
   * No firmware loaded: the device lights its display for a few seconds, says so and goes off again, and the dialog in
   * front of it offers one. The ESX-1's display has 8 and 6 characters, so it names the files it lacks.
   */
  function startFake() {
    if (model === "esx") drawCharacters(esxCanvas, characterScreen(["NO", "FILES"]));
    else drawDisplay(canvas, textScreen(["NO", "FIRMWARE"]));
    front().setPower(true);
    fake = setTimeout(endFake, FAKE_BOOT_MS);
    renderOffer();
    firmwareAsk.show(model);
  }
  function endFake() {
    clearTimeout(fake);
    fake = null;
    front().setPower(false);
    renderOffer();
  }
  /** The power key of a switched-off device: the firmware goes to the service, then it starts; on the ESX-1 with the keys held on the drawing while it was off. */
  async function boot() {
    if (booting) return;
    finishStart("cancelled");
    const finish = beginOperation("emulator", "start", model);
    if (model === "esx" ? !esx : !vsb) { finish("unavailable"); startFake(); return; }
    booting = bootService(finish).finally(() => { booting = null; });
    await booting;
  }
  async function bootService(finish) {
    // the device that starts stays shown until its service answered: the switch waits
    for (const input of Object.values(modelInputs)) input.disabled = true;
    try {
      if (!linkOf(model) && !await start()) { finish("unavailable"); return; }
      if (model === "esx") {
        if (esxPushed !== esx) { await api("/firmware", esxUpload(esx)); esxPushed = esx; }
      } else if (pushed !== vsb) { await api("/firmware", vsb); pushed = vsb; }   // sent again, a restart after SOFTWARE UPDATE would start the old file
      // keys held from power on choose the bootloader's start mode (PATTERN and STEP EDIT: ND VerUp)
      const request = model === "esx" ? { held: esxFront.held(), controls: esxFront.controls() } : {};
      const asked = linkOf(model)?.port;
      starting = finish;
      const answer = await api("/start", JSON.stringify(request), "application/json");
      if (linkOf(model)?.port !== asked) finishStart("error");
      else showStatus(answer);
    } catch (e) {
      finish("error");
      if (starting === finish) starting = null;
      say("error", t("common.error"), e.message);
      toast(e.text ?? e.message, "error");
    } finally {
      for (const input of Object.values(modelInputs)) input.disabled = false;
    }
  }

  const bar = el("div", { className: "cee-emu-bar" }, [status, el("div", { className: "cee-emu-file" }, [vsbInput, vsbInfo])]);
  root.replaceChildren(bar, deviceBox, webNote, where, esxWhere);
  // A real device on the cable still shows on the drawing ("Echtes Gerät"), also on the website.
  const renderWeb = () => {
    const note = web && !external;
    webNote.hidden = !note;
    modelSwitch.hidden = note;
    if (note) root.dataset.web = ""; else delete root.dataset.web;
  };
  // The desktop app starts the emulator itself, the Android app does so with the power key, a link names the service.
  if (!window.__GELUMPE_APP && !window.__GELUMPE_MOBILE && !link) {
    served().then(ok => { if (!ok && !link) { web = true; renderWeb(); } });
  }
  /** The display takes the firmware: drop the file (or the ESX-1's three) there while the device is off. */
  const dropTarget = node => {
    node.addEventListener("dragover", e => { if (!offer.hidden) { e.preventDefault(); node.dataset.drag = ""; } });
    node.addEventListener("dragleave", () => delete node.dataset.drag);
    node.addEventListener("drop", e => {
      delete node.dataset.drag;
      if (offer.hidden || !e.dataTransfer?.files?.length) return;
      e.preventDefault();
      vsbInput.files = e.dataTransfer.files;
      vsbInput.dispatchEvent(new Event("change"));
    });
    return node;
  };
  const frame = dropTarget(el("div", { className: "cee-lcd-frame" }, [canvas, pixelGrid(canvas).node, offer]));
  const esxFrame = dropTarget(el("div", { className: "cee-lcd-frame cee-esx-frame" }, [esxCanvas]));
  const frames = { e2: frame, esx: esxFrame };
  const fronts = { e2: device.build(frame), esx: esxFront.build(esxFrame) };
  fronts.esx.hidden = true;
  deviceBox.append(fronts.e2, fronts.esx);
  root.dataset.model = model;
  showStatus({ state: "empty" });
  listen();
  // After a reload: the VSB chosen before comes back from this browser. The service reports by itself
  // whether it still runs; the status event re-attaches the display, so nothing boots here.
  keep.get("vsb").then(async saved => {
    if (!saved?.bytes || vsb) return;
    vsb = saved.bytes;
    setBuild(vsb);
    const id = await identify(vsb);
    if (model === "e2") showInfo(describe(saved.name, id, true), unknown(id));
    if (lastState === "empty") showStatus({ state: "loaded" });
    renderOffer();
    onFirmware();
  });
  // The ESX-1's files the same way, and its front again when it was the device shown last.
  Promise.all([keep.get("esx"), keep.get("model")]).then(([saved, shown]) => {
    if (esx) return;
    if (ESX_KINDS.every(kind => saved?.[kind]?.bytes)) esx = saved;
    if (shown !== "esx" || model === "esx") return;
    if (esx) showInfo(describeEsx(esx, true));
    useModel("esx");
    if (esx && lastState === "empty") showStatus({ state: "loaded" });
    renderOffer();
    onFirmware();
  });
  return {
    port, where, bar,
    /** The device front, display and controls. */
    front: deviceBox,
    get link() { return link; },
    /** The VSB of the Electribe 2 while its front is shown; never the ESX-1's files, nothing of the editor is for them. */
    get firmware() { return model === "e2" ? vsb : null; },
    /** "e2" or "esx": the device the area shows and talks to. */
    get model() { return model; },
    /** The choice between the two devices, for the settings menu in the navbar. */
    modelSwitch,
    /** Empties the shown device's memory, for the same menu; off while there is no firmware. */
    resetButton,
    /** The ESX-1's files ({BFS, BSS, BDS}, each {name, bytes, version}), or null. */
    get esx() { return esx; },
    /** Files of the ESX-1 another page took (as `esx`), kept while this area has none; true when it took them. */
    keepEsx(files) {
      if (esx) return false;
      esx = files;
      esxPushed = null;
      keep.put("esx", files);
      if (model === "esx") {
        showInfo(describeEsx(files, false));
        if (lastState === "empty") showStatus({ state: "loaded" });
        renderOffer();
      }
      return true;
    },
    /** "hacktribe" or "stock" for the loaded VSB, null while there is none; "esx" while the ESX-1 is shown. */
    get build() { return model === "esx" ? "esx" : build; },
    /** Why a function of Hacktribe's cannot be used with the loaded firmware, or null when it can (or none is loaded). */
    lack(what = "sysex") {
      if (model === "esx") return lackOf("esx", what);
      return build ? lackOf(build, what, { blech }) : null;
    },
    /** The VSB the user loaded; an export booted with bootWith() does not replace it. */
    get baseFirmware() { return base ?? vsb; },
    /**
     * Export check of the original and its patched copy (tools/emu/check.py), minutes. `hardware` "blue" for Sampler code on the blue (Hacktribe for the blue). `onProgress(snapshot)` hears the service's progress about once a second while it runs (GET /check/progress). `foreign` for a patch that is not ours: no start phase check.
     * `device` "esx" checks on the ESX-1's service (tools/esx/emu/check.py): the original and the copy are then each its three files as one upload (esxUpload).
     */
    check(original, patched, allow = [], allowCode = [], onProgress = null, { quick = false, hardware = null, foreign = false, device = "e2" } = {}) {
      const body = new Uint8Array(original.length + patched.length);
      body.set(original);
      body.set(patched, original.length);
      const spans = list => list.map(([at, n]) => `0x${at.toString(16)}:${n}`).join(",");
      const query = [["allow", spans(allow)], ["allowCode", spans(allowCode)], ["quick", quick ? "1" : ""], ["hardware", hardware ?? ""], ["foreign", foreign ? "1" : ""]].filter(([, v]) => v).map(([k, v]) => `${k}=${v}`).join("&");
      const run = needed(device).then(() => api(`/check${query ? `?${query}` : ""}`, body, undefined, device));
      if (!onProgress) return run;
      let over = false;
      (async () => {
        while (!over) {
          await new Promise(r => setTimeout(r, 1000));
          if (over) break;
          const to = linkOf(device);
          if (!to) continue;
          try {
            const res = await fetch(`${emuBase(to)}/check/progress?token=${encodeURIComponent(to.token)}`);
            if (res.ok) {
              const snapshot = await res.json();
              if (!over) onProgress(snapshot);
            }
          } catch { /* the next poll tries again; the check request itself reports a lost service */ }
        }
      })();
      return run.finally(() => { over = true; });
    },
    /** Ends the running check after the part it is at; check() then gives a report with `cancelled`. */
    cancelCheck: () => api("/check/cancel", new Uint8Array(0)),
    /**
     * Run `running` (the user's own file, as it is) with `update` on the virtual card as SYSTEM.VSB, the way a person
     * tries SOFTWARE UPDATE. Returns the folder below KORG/ the file went to, the one the running firmware reads.
     */
    async rehearseUpdate(running, update) {
      useModel("e2");
      await needed();
      showStatus(await api("/stop", "{}", "application/json"));     // the page sends no MIDI to a firmware that is about to restart
      await api("/firmware", running);
      pushed = running;
      const sd = await api("/sd/system", update);
      vsb = running;
      base = null;
      setBuild(running);
      keep.put("vsb", { name: "SYSTEM.VSB", bytes: running });
      showInfo(t("emu.rehearse"));
      showStatus(await api("/start", "{}", "application/json"));
      return sd.korg;
    },
    /**
     * The ESX-1's update test: its own files (`files`, {BFS, BSS, BDS}) in the emulator and `bss` alone as SYSTEM.BSS in
     * the root of the SmartMedia card, the ESX-1 left off. The person holds PATTERN and STEP EDIT on the drawing and
     * switches it on, as for ND VerUp on the device. Returns what the service says of the card.
     */
    async rehearseEsxUpdate(files, bss) {
      useModel("esx");
      showStatus(await api("/stop", "{}", "application/json"));
      await api("/firmware", esxUpload(files));
      esx = files;
      esxPushed = files;
      keep.put("esx", files);
      const sd = await api("/sd/system", bss);
      showInfo(t("emu.rehearseEsx"));
      renderOffer();
      onFirmware();
      return sd;
    },
    /** Switches the Electribe 2 in the emulator off and on again with the firmware it runs, so it reads its card anew. */
    async restart() {
      try { showStatus(await api("/start", "{}", "application/json")); } catch (e) { toast(e.text ?? e.message, "error"); }
    },
    /** Boot the emulator with other firmware bytes, such as an export. */
    async bootWith(bytes) {
      useModel("e2");
      await needed();
      await api("/firmware", bytes);
      pushed = bytes;
      base = base ?? vsb;
      vsb = bytes;
      setBuild(bytes);
      showInfo(t("emu.export"));
      showStatus(await api("/start", "{}", "application/json"));
    },
    /**
     * Press a front button the way a finger does: held 100 ms, then 400 ms
     * for the firmware to act. Down and up in one go reach the firmware
     * within a few milliseconds, and the second of two such presses is lost.
     */
    async button(index) {
      const wait = ms => new Promise(r => setTimeout(r, ms));
      send({ kind: "button", index, down: true });
      await wait(100);
      send({ kind: "button", index, down: false });
      await wait(400);
    },
    connect(next) { link = next; listen(); },
    /** Switch the Electribe on, as the power key does; says in words what happened (the console's start). */
    async powerOn() {
      if (model === "esx") throw new Error(lackOf("esx", "sysex"));
      if (lastState === "running" || lastState === "hung") return t("emu.power.already");
      if (!vsb) throw new Error(t("emu.power.noFirmware"));
      await boot();
      if (lastState !== "running") throw new Error(t("emu.power.failed"));
      return t("emu.power.on");
    },
    /**
     * Let the drawing show a real device (its display bytes through drawBytes) or give it back to the emulator. `steer(cmd)`
     * takes the drawing's inputs to that device; without it, `why` is said once on the first press.
     */
    external(on, mirrors = true, { steer: to = null, why: reason = "" } = {}) {
      if (on) useModel("e2");
      const was = external;
      external = on;
      mirrored = mirrors;
      steer = on ? to : null;
      why = on ? reason : "";
      hinted = false;
      latest.clear();
      renderOffer();
      renderWeb();
      if (!fake) device.setPower(on || lastState === "running" || lastState === "hung");
      if (on || was) paintLeds(on ? {} : ledPlayer.settle(), true);
      recordPower();
      delete shown.knobs;
      if (on && !was) emulatorKnobs = device.knobs();
      if (on || !was) return;
      device.putKnobs(emulatorKnobs);
      if (lastShade) paintShade(lastShade, light);
      else if (lastDisplay) paintBytes(lastDisplay, light);
    },
    drawBytes: (bytes, colour) => paintBytes(bytes, colour),
    drawShade: (levels, colour) => { if (external) paintShade(levels, colour); },
    /** Whether the device behind `external` is on: the computer a phone steers may show neither device nor emulator. */
    setPower: on => { if (external) device.setPower(on); },
    /** The lit LEDs of a real device, number to brightness; the ones not listed go dark. */
    drawLeds: leds => { if (external) paintLeds(leds, true); },
    /** The knobs turned on a real device (DeviceSession.readInputs). */
    turnKnobs: knobs => {
      if (!external) return;
      device.turnKnobs(knobs);
      if (Object.keys(knobs).length) record({ knobs: { ...shown.knobs, ...knobs } });
    },
    /** `follower(change)` gets what the Electribe 2's drawing shows, all of it at once and every change after that. Returns how to stop. */
    follow(follower) {
      hinted = false;
      followers.add(follower);
      follower({ ...shown });
      return () => followers.delete(follower);
    },
    get followed() { return followers.size > 0; },
    /** An input as if it was made on the drawing; the power key stays with whoever sits in front of it. */
    input(cmd) {
      if (model !== "e2" || cmd.kind === "power") return;
      send(cmd, cmd.kind === "knob" ? `knob-${cmd.index}` : cmd.kind === "touch" && cmd.down === undefined ? "touch" : undefined);
    },
  };
}
