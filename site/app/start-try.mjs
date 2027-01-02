/**
 * "Probier mal" on the start page: one plugin or one effect from the catalogs, another one every time the page opens,
 * plugins and effects in turn. A plugin shows its display (scripts.mjs renderThumb), an effect the picture drawn here.
 */
import { t, localize } from "./i18n.mjs";
import { drawDisplay } from "./emulator.mjs";
import { PRESETS } from "../../data/script/presets.mjs";
import { FX_CATALOG } from "../../data/fx/catalog.mjs";
import { FONT, FONT_FIRST, FONT_LAST, ADVANCE, fontByte } from "../../data/script/font.mjs";

/** The entry shown last, "plugin:<id>" or "fx:<id>", so the next visit brings another one. */
export const TRY_KEY = "cee.start.try";

export const TRIES = Object.freeze({ plugin: PRESETS.map(p => p.id), fx: FX_CATALOG.map(x => x.id) });

/** The entry after `last`: the other kind, any of it but `last`. `random` gives 0 to below 1. */
export function nextTry(last, random = Math.random, tries = TRIES) {
  const kind = last?.startsWith("plugin:") ? "fx" : last?.startsWith("fx:") ? "plugin" : random() < 0.5 ? "plugin" : "fx";
  const ids = tries[kind];
  return `${kind}:${ids[Math.floor(random() * ids.length)]}`;
}

// ---- The picture of an effect: its name, below it what its first block does to a sound -----------------------------

const LEFT = 4, RIGHT = 123, TOP = 18, BOTTOM = 59, MIDDLE = 38;
const clamp = (v, low, high) => Math.min(high, Math.max(low, v));
const bell = (x, at, width) => Math.exp(-(((x - at) / width) ** 2));

/** Which picture a block of the firmware (data/units.json) gets. */
const SHAPES = {
  echo: ["I_short_delay", "M_tape_echo", "M_mod_delay"],
  reverb: ["M_hall_reverb", "M_wet_plate_reverb", "M_dry_plate_reverb"],
  drive: ["I_distortion", "I_acid_driver", "M_tubepre"],
  crush: ["I_decimator"],
  filter: ["I_filter", "M_wah"],
  eq: ["I_eq_2_band", "I_eq_4_band"],
  comp: ["I_mkp2_comp", "I_cheap_comp", "M_sr1_comp", "I_limiter", "M_limiter"],
  pulse: ["I_level_mod", "M_level_mod"],
  tremolo: ["M_tremolo"],
  reverse: ["M_kpq_looper"],
};
export const shapeOf = unitName => Object.keys(SHAPES).find(shape => SHAPES[shape].includes(unitName)) ?? null;

/** Each shape as a line y(u) or bars height(u) over u from 0 to 1; heights are 0 to 1 of the drawing area. */
const DRAW = {
  echo: ({ on_syncnote: note = 7, fb_depth: feedback = 80 }) => ({ bars: i => (0.6 + feedback / 340) ** i, step: clamp(5 + note * 2, 7, 22), width: 4 }),
  reverb: ({ time = 80 }) => ({ bars: i => Math.exp(-i / (8 + time / 12)) * (0.6 + 0.4 * (i * 0.618 % 1)), step: 3, width: 2 }),
  drive: ({ gain, drive, tube2_gain: tube }) => ({ line: u => 0.5 + clamp((gain ?? drive ?? tube ?? 60) / 75 * Math.sin(u * Math.PI * 6), -0.42, 0.42) }),
  crush: ({ sample_freq: rate = 127, bit_depth: bits = 20 }) => {
    const steps = 8 + Math.round(rate / 4), levels = Math.max(2, Math.round(bits / 4));
    return { line: u => 0.5 + 0.42 * Math.round(levels * Math.sin(Math.floor(u * steps) / steps * Math.PI * 4)) / levels };
  },
  // output_select: 2 low pass, 4 high pass, everything else (3, the wah) a band
  filter: ({ output_select: pass, resonance = 0 }) => ({ line: u => {
    const peak = resonance / 340 * bell(u, pass === 4 ? 0.42 : 0.58, 0.06);
    if (pass === 2) return 0.62 / (1 + (u / 0.66) ** 14) + peak + 0.05;
    if (pass === 4) return 0.62 / (1 + ((1 - u) / 0.66) ** 14) + peak + 0.05;
    return 0.05 + 0.6 * bell(u, 0.5, 0.2) + resonance / 340 * bell(u, 0.5, 0.05);
  } }),
  // gain 36 is flat, as in the Tilt EQ, which only its knob moves: an EQ is drawn with the knob turned right
  eq: params => ({ line: u => 0.5 + [1, 2, 3, 4].reduce((sum, n) => sum + (params[`b${n}_gain`] === undefined ? 0 : (params[`b${n}_gain`] - 36) / 30 * bell(u, params[`b${n}_frequency`] / 60, 0.17)), 0) }),
  comp: () => ({ line: u => (u < 0.5 ? u * 1.3 : 0.65 + (u - 0.5) * 0.25), dots: u => u }),
  // lfo_sync_note: 8 sixteenths, 7 eighths, 6 quarters
  pulse: ({ lfo_sync_note: note = 7 }) => { const beat = note > 7 ? 6 : note > 6 ? 10 : 20; return { bars: i => Math.exp(-3 * (i % beat) / beat), step: 3, width: 2 }; },
  tremolo: () => ({ bars: i => 0.55 + 0.45 * Math.cos(i / 10 * Math.PI * 2), step: 3, width: 2 }),
  // four beats, every second one backwards
  reverse: () => ({ bars: i => { const at = i % 10; return Math.exp(-0.3 * (i % 20 < 10 ? at : 9 - at)); }, step: 3, width: 2 }),
};

/** The 1024 display bytes of a catalog effect's picture. */
export function effectPicture(effect) {
  const bytes = new Uint8Array(1024);
  const set = (x, y) => { if (x >= 0 && x < 128 && y >= 0 && y < 64) bytes[(y >> 3) * 128 + x] |= 1 << (y & 7); };
  const write = (text, x) => [...text].forEach((char, i) => {
    const code = fontByte(char);
    if (code >= FONT_FIRST && code <= FONT_LAST) FONT[code - FONT_FIRST].forEach((column, dx) => { for (let dy = 0; dy < 8; dy++) if (column >> dy & 1) set(x + i * ADVANCE + dx, 4 + dy); });
  });
  write(effect.name.toUpperCase(), LEFT);
  const kind = effect.kind.toUpperCase();
  if ((effect.name.length + kind.length + 1) * ADVANCE <= RIGHT - LEFT) write(kind, RIGHT + 2 - kind.length * ADVANCE);
  const stage = effect.stages.find(s => shapeOf(s.unitName));
  if (!stage) return bytes;
  const shape = shapeOf(stage.unitName);
  const params = { ...stage.params };
  if (shape === "eq") for (const m of effect.map ?? []) if (m.chain === effect.stages.indexOf(stage)) params[Object.keys(params)[m.param]] = m.high;
  const { line, dots, bars, step, width } = DRAW[shape](params);
  const row = height => Math.round(BOTTOM - clamp(height, 0, 1) * (BOTTOM - TOP));
  if (bars) {
    for (let i = 0, x = LEFT; x + width <= RIGHT + 1; i++, x += step) for (let y = row(bars(i)); y <= BOTTOM; y++) for (let dx = 0; dx < width; dx++) set(x + dx, y);
    return bytes;
  }
  for (let x = LEFT; x <= RIGHT; x += 4) set(x, dots ? row(dots((x - LEFT) / (RIGHT - LEFT))) : MIDDLE);
  let last = null;
  for (let x = LEFT; x <= RIGHT; x++) {
    const y = row(line((x - LEFT) / (RIGHT - LEFT)));
    for (let at = Math.min(y, last ?? y); at <= Math.max(y, last ?? y); at++) { set(x, at); set(x, at + 1); }
    last = y;
  }
  return bytes;
}

// ---- The card ------------------------------------------------------------------------------------------------------

/**
 * The card `card` in the hub. `drawPlugin(canvas, preset)` draws a plugin's display, `open(kind, id)` opens the page of
 * a plugin or an effect. Returns `next()`, which puts the next entry on the card.
 */
export function tryCard(card, { storage = null, drawPlugin = () => {}, open = () => {} } = {}) {
  if (!card) return { next() {} };
  let last = null;
  try { last = storage?.getItem(TRY_KEY) ?? null; } catch { /* blocked: any entry may come first */ }
  card.addEventListener("click", e => {
    e.preventDefault();
    const [kind, id] = last.split(":");
    open(kind, id);
  });
  return {
    next() {
      last = nextTry(last);
      try { storage?.setItem(TRY_KEY, last); } catch { /* blocked: the page still knows */ }
      const [kind, id] = last.split(":");
      const isPlugin = kind === "plugin";
      const item = isPlugin ? PRESETS.find(p => p.id === id) : FX_CATALOG.find(x => x.id === id);
      card.dataset.kind = kind;
      card.dataset.item = id;
      card.setAttribute("href", isPlugin ? "#scripts" : "#baukasten");
      card.querySelector("#cee-start-try-name").textContent = isPlugin ? item.title : item.name;
      card.querySelector("#cee-start-try-text").textContent = isPlugin ? t(item.description) : localize(item.description);
      card.querySelector("#cee-start-try-go").textContent = t(isPlugin ? "start.hub.try.plugin" : "start.hub.try.fx");
      const canvas = card.querySelector("canvas");
      if (isPlugin) drawPlugin(canvas, item);
      else drawDisplay(canvas, effectPicture(item), null, { ground: true });
    },
  };
}
