#!/usr/bin/env node
/**
 * A picture of the free room in the firmware image: every area where the BLECH set puts code or keeps RAM, per build,
 * as a treemap. Box size is the area's size, the fill runs from white (empty) to red (full).
 *
 *   node tools/code-space-map.mjs [--out code-space.png] [--lang de|en] [--json areas.json]
 *
 * The areas are the free runs of data/patch-ram.mjs, cut at the code areas of tools/patch/script_hooks.py. "Used" is
 * what the patches of the set write there or declare as RAM of their own; room a patch declares only to keep it free
 * counts as free (claimsOf in tools/patch-space-report.mjs). Needs playwright with Chrome for the PNG; --json alone
 * does not.
 */
import { readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { freeRunsOf } from "../data/patch-ram.mjs";
import { builderConstants, chosenSet, claimsOf, union } from "./patch-space-report.mjs";
import { ensureRuntimePatches } from "./patch/ensure-runtime.mjs";
import { langPatchPath } from "./lang/lang_patch.mjs";

const ROOT = fileURLToPath(new URL("../", import.meta.url));
const BASE = 0xC0000000;
const PAYLOAD = 0x200000;

const TEXT = {
  de: {
    title: "Freier Platz in der Firmware",
    sub: "Jedes Feld ist ein Bereich, seine Fläche seine Größe. Weiß ist frei, rot ist voll.",
    builds: { hacktribe: "Hacktribe", stock: "Korg rot", synth: "Korg blau" },
    free: "frei", total: "gesamt", used: "belegt",
    names: {
      code: "Laufzeit-Code", code2: "Laufzeit-Code 2", code3: "Laufzeit-Code 3 (Ton über USB)", lang: "Deutsche Menütexte", reserve1: "Reserve 1",
      reserve2: "Reserve 2", reserve3: "Reserve 3", runtime: "Laufzeit-RAM und Rest", grooves: "Platz der Grooves (nur rot)",
      block: "Freier Block",
    },
  },
  en: {
    title: "Free room in the firmware",
    sub: "Each box is one area, its size the area's size. White is free, red is full.",
    builds: { hacktribe: "Hacktribe", stock: "Korg red", synth: "Korg blue" },
    free: "free", total: "total", used: "used",
    names: {
      code: "Runtime code", code2: "Runtime code 2", code3: "Runtime code 3 (sound over USB)", lang: "German menu texts", reserve1: "Reserve 1",
      reserve2: "Reserve 2", reserve3: "Reserve 3", runtime: "Runtime RAM and rest", grooves: "Groove room (red only)",
      block: "Free block",
    },
  },
};

/** The named areas, from the builder's constants so a moved area moves here too. Checked in order, first match wins. */
function namedAreas() {
  const c = builderConstants(readFileSync(join(ROOT, "tools/patch/script_hooks.py"), "utf8"));
  const get = key => {
    const v = c.get(key);
    if (!Number.isInteger(v)) throw new Error(`tools/patch/script_hooks.py: ${key} not found`);
    return v;
  };
  return [
    { key: "code2", tag: "MORE4", start: get("MORE4_START"), end: get("MORE4_END") },
    { key: "code3", tag: "USB", start: get("USB_CODE"), end: get("USB_CODE_END") },
    { key: "code", tag: "MORE3", start: get("MORE3_START"), end: get("LANG") },
    { key: "lang", tag: "MORE3", start: get("LANG"), end: get("MORE3_END") },
    { key: "reserve1", tag: "CODE", start: get("CODE_START"), end: get("CODE_END") },
    { key: "reserve2", tag: "MORE", start: get("MORE_START"), end: get("MORE_END") },
    { key: "reserve3", tag: "MORE2", start: get("MORE2_START"), end: get("MORE2_END") },
    { key: "runtime", tag: "RUNTIME", start: get("RUNTIME"), end: BASE + PAYLOAD },
  ];
}

/** The free runs of a build inside the image, cut at the named areas. */
export function areasOf(build, named = namedAreas()) {
  const runs = union(freeRunsOf(build).filter(r => r.start >= BASE && r.end <= BASE + PAYLOAD));
  const cuts = new Set(named.flatMap(n => [n.start, n.end]));
  const pieces = [];
  for (const run of runs) {
    const inner = [...cuts].filter(x => x > run.start && x < run.end).sort((a, b) => a - b);
    let at = run.start;
    for (const x of [...inner, run.end]) {
      pieces.push({ start: at, end: x });
      at = x;
    }
  }
  // lang-de counts as in: its 16 KiB stay reserved for it whether or not a user picks German.
  const lang = JSON.parse(readFileSync(langPatchPath(build), "utf8"));
  const claims = claimsOf([...chosenSet(build), lang], runs).filter(c => c.kind !== "reserve");
  const taken = union(claims);
  return pieces.filter(p => p.end - p.start >= 16).map(p => {
    const name = named.find(n => n.start <= p.start && p.end <= n.end);
    const groove = build === "stock" && !name && p.start < named[0].start - 0x100;
    const used = taken.reduce((sum, t) => sum + Math.max(0, Math.min(t.end, p.end) - Math.max(t.start, p.start)), 0);
    return { key: name?.key ?? (groove ? "grooves" : "block"), tag: name?.tag ?? null, start: p.start, end: p.end, size: p.end - p.start, used };
  });
}

// ---- squarified treemap (Bruls, Huizing, van Wijk), half open boxes in pixels

function squarify(items, box) {
  const out = [];
  const total = items.reduce((s, i) => s + i.value, 0);
  const scale = (box.w * box.h) / total;
  let rest = items.map(i => ({ ...i, area: i.value * scale })).sort((a, b) => b.area - a.area);
  let { x, y, w, h } = box;
  const worst = (row, side) => {
    const sum = row.reduce((s, r) => s + r.area, 0);
    const max = Math.max(...row.map(r => r.area)), min = Math.min(...row.map(r => r.area));
    return Math.max((side * side * max) / (sum * sum), (sum * sum) / (side * side * min));
  };
  while (rest.length) {
    const side = Math.min(w, h);
    const row = [rest[0]];
    let i = 1;
    while (i < rest.length && worst([...row, rest[i]], side) <= worst(row, side)) row.push(rest[i++]);
    rest = rest.slice(i);
    const sum = row.reduce((s, r) => s + r.area, 0);
    if (w >= h) {
      const rw = sum / h;
      let ry = y;
      for (const r of row) { const rh = r.area / rw; out.push({ ...r, x, y: ry, w: rw, h: rh }); ry += rh; }
      x += rw; w -= rw;
    } else {
      const rh = sum / w;
      let rx = x;
      for (const r of row) { const rw = r.area / rh; out.push({ ...r, x: rx, y, w: rw, h: rh }); rx += rw; }
      y += rh; h -= rh;
    }
  }
  return out;
}

// ---- drawing

const esc = s => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;");
const size = n => n >= 1024 * 10 ? `${Math.round(n / 1024)} KiB` : n >= 1024 ? `${(n / 1024).toFixed(1)} KiB` : `${n} B`;
const hex = n => `0x${n.toString(16).toUpperCase()}`;
/** White at 0, the app's warning red at 1. */
const fill = f => {
  const t = Math.min(1, Math.max(0, f));
  const mix = (a, b) => Math.round(a + (b - a) * t);
  return `rgb(${mix(255, 0xef)}, ${mix(255, 0x44)}, ${mix(255, 0x44)})`;
};

function panel(build, areas, t, width, mapH) {
  const items = areas.map(a => ({ ...a, value: a.size }));
  const boxes = squarify(items, { x: 0, y: 0, w: width, h: mapH });
  const cells = boxes.map(b => {
    const f = b.used / b.size;
    const dark = f > 0.55;
    const label = b.w > 110 && b.h > 44
      ? `<div class="l${dark ? " d" : ""}"><b>${esc(t.names[b.key])}</b><span>${size(b.size - b.used)} ${t.free}</span></div>` : "";
    return `<div class="c" style="left:${b.x}px;top:${b.y}px;width:${b.w}px;height:${b.h}px;background:${fill(f)}">${label}</div>`;
  }).join("");
  const rows = [...areas].sort((a, b) => a.start - b.start).map(a =>
    `<tr><td><i style="background:${fill(a.used / a.size)}"></i>${esc(t.names[a.key])}${a.tag ? ` <small>${a.tag}</small>` : ""}</td>` +
    `<td>${hex(a.start)}</td><td>${size(a.size)}</td><td>${size(a.size - a.used)}</td><td>${Math.round((100 * a.used) / a.size)} %</td></tr>`).join("");
  const sum = areas.reduce((s, a) => s + a.size, 0), used = areas.reduce((s, a) => s + a.used, 0);
  return `<section><h2>${esc(t.builds[build])}<span>${size(sum - used)} ${t.free} / ${size(sum)} ${t.total}</span></h2>
<div class="map" style="width:${width}px;height:${mapH}px">${cells}</div>
<table><tr><th></th><th></th><th>${t.total}</th><th>${t.free}</th><th>${t.used}</th></tr>${rows}</table></section>`;
}

export function page(data, lang = "de") {
  const t = TEXT[lang];
  const width = 520, mapH = 360;
  const font = `data:font/woff2;base64,${readFileSync(join(ROOT, "site/design/fonts/sora-latin.woff2")).toString("base64")}`;
  return `<!doctype html><meta charset="utf-8"><style>
@font-face { font-family: Sora; src: url("${font}"); font-weight: 100 800; }
body { margin: 0; padding: 32px; background: #0a0a0b; color: #fff; font-family: Sora, sans-serif; display: inline-block; }
h1 { margin: 0; font-size: 26px; font-weight: 700; letter-spacing: -0.5px; }
p { margin: 6px 0 24px; color: rgba(255,255,255,.65); font-size: 14px; }
.row { display: flex; gap: 24px; align-items: flex-start; }
section { background: rgba(255,255,255,.06); border: 1px solid rgba(255,255,255,.12); border-radius: 14px; padding: 18px; }
h2 { margin: 0 0 12px; font-size: 18px; display: flex; justify-content: space-between; align-items: baseline; }
h2 span { font-size: 12px; font-weight: 400; color: rgba(255,255,255,.6); }
.map { position: relative; background: #2a2a2d; }
.c { position: absolute; box-sizing: border-box; border: 1px solid #0a0a0b; overflow: hidden; }
.l { padding: 5px 7px; color: #1a1a1c; font-size: 11px; line-height: 1.3; display: flex; flex-direction: column; }
.l.d { color: #fff; }
.l b { font-weight: 600; }
table { margin-top: 12px; border-collapse: collapse; font-size: 11px; width: 100%; color: rgba(255,255,255,.85); }
th { text-align: right; font-weight: 400; color: rgba(255,255,255,.5); padding: 2px 0 4px 10px; }
td { padding: 2px 0 2px 10px; text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
td:first-child { text-align: left; padding-left: 0; }
td:nth-child(2) { color: rgba(255,255,255,.45); }
td i { display: inline-block; width: 9px; height: 9px; border: 1px solid rgba(255,255,255,.4); margin-right: 6px; vertical-align: -1px; }
small { color: rgba(255,255,255,.45); font-size: 10px; }
</style><h1>${esc(t.title)}</h1><p>${esc(t.sub)}</p>
<div class="row">${data.map(d => panel(d.build, d.areas, t, width, mapH)).join("")}</div>`;
}

async function main(argv) {
  const arg = (name, fallback) => { const i = argv.indexOf(name); return i >= 0 ? argv[i + 1] : fallback; };
  const lang = arg("--lang", "de");
  if (!TEXT[lang]) throw new Error(`--lang: de or en, not ${lang}`);
  await ensureRuntimePatches();
  const data = ["hacktribe", "stock", "synth"].map(build => ({ build, areas: areasOf(build) }));
  const json = arg("--json");
  if (json) writeFileSync(json, JSON.stringify(data, null, 2) + "\n");
  if (json && !argv.includes("--out")) return;
  const out = arg("--out", "code-space.png");
  const { chromium } = await import("playwright");
  const browser = await chromium.launch({ channel: "chrome" });
  try {
    const tab = await browser.newPage({ viewport: { width: 1800, height: 900 }, deviceScaleFactor: 2 });
    await tab.setContent(page(data, lang));
    await tab.evaluate(() => document.fonts.ready);
    writeFileSync(out, await tab.locator("body").screenshot());
  } finally {
    await browser.close();
  }
  console.log(`wrote ${out}`);
}

if (process.argv[1] === fileURLToPath(import.meta.url)) await main(process.argv.slice(2));
