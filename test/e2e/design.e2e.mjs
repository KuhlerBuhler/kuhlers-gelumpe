import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { setUp, go } from "./harness.mjs";
import { fakeService, TOKEN } from "./support/fake-emu.mjs";
import { LEVELS, COMPONENTS, ELEMENTS, STRUCTURES, MOBILE, designTokens, resolve } from "./support/design-map.mjs";
import { matchComponentTree, serializeSubtree } from "./support/structure.mjs";
import { aiApp } from "./support/ai-app.mjs";
import { aiStatus } from "../support/ai-status.mjs";
import { wav } from "../support/sample-file.mjs";
import { makeFirmware, makeRecord } from "../helpers.mjs";
import { drumTrack } from "../loop-audio.mjs";
import { toWav16 } from "../../src/loop-cut.mjs";

// Every page against DESIGN.md: the gap of each spacing level, no margins that add to a gap,
// nothing in the flow overlapping, no horizontal scroll, and each component as the frontmatter
// describes it, the same on every page. At 1280, 860 and 390px.
const VIEWPORTS = [{ width: 1280, height: 900 }, { width: 860, height: 900 }, { width: 390, height: 844 }];

/** How a person reaches each page; the scripts entry has five pages of its own. */
const PAGES = [
  // a firmware is in the emulator, so the start page is the hub
  ["start", async page => { await page.click("#cee-tab-start"); await page.waitForFunction(() => document.querySelector("#cee-start-page").dataset.view === "hub"); }],
  ["start guide", page => page.click("#cee-start-guide > summary")],
  // the welcome as a first visit sees it, its install steps back in place
  ["start welcome", page => page.evaluate(() => {
    document.querySelector("#cee-start-hub").hidden = true;
    document.querySelector("#cee-start-welcome").hidden = false;
    document.querySelector("#cee-start-trouble").before(document.querySelector("#cee-start-entry"));
  })],
  ["emu", page => page.click("#cee-tab-emu")],
  ["device", page => go(page, "device")],
  ["console", page => go(page, "console")],
  ["features", page => page.click("#cee-tab-features")],
  ["card", page => page.click("#cee-tab-card")],
  ["backups", page => page.click("#cee-tab-backups")],
  ["accessories", page => page.click("#cee-tab-accessories")],
  ["rescue", page => page.click("#cee-tab-rescue")],
  ["patcher", page => page.click("#cee-tab-patcher")],
  ["splash", page => go(page, "splash")],
  ["studio", page => page.click("#cee-tab-baukasten")],
  ["creator", page => go(page, "own-ifx")],
  ["baukasten", async page => { await go(page, "ifx-presets"); await page.locator("#cee-bk-ifx-catalog .ui-card-link").first().click(); await page.locator("#cee-bk-detail-blocks .cee-knob").first().waitFor(); await page.click("#cee-bk-detail-own"); await page.locator("#cee-bk-blocks .cee-knob").first().waitFor(); }],
  ["fx", async page => { await page.evaluate(() => { location.hash = "fx"; }); await page.locator("#cee-fx-slot").waitFor({ timeout: 15_000 }); }],
  ["mod", page => page.evaluate(() => { location.hash = "mod"; })],
  ["ptools", page => page.click("#cee-tab-ptools")],
  ["samples", page => page.click("#cee-tab-samples")],
  ["scripts catalog", async page => { await page.click("#cee-tab-scripts"); await page.click("#cee-scripts-page-catalog"); }],
  ["scripts editor", page => page.click("#cee-scripts-page-editor")],
  ["plugin page", async page => { await page.click("#cee-scripts-page-catalog"); await page.click("#cee-catalog-snake .ui-card-link"); }],
  ["scripts docs", page => go(page, "plugin-docs")],
  ["changelog", page => go(page, "changelog")],
  ["settings", page => go(page, "settings")],
  ["support", async page => { await page.click("#cee-tab-start"); await page.click("#cee-tab-support"); }],
  ["about", page => page.evaluate(() => { location.hash = "about"; })],
];

const track = () => h.file("Mein Track.wav", toWav16(drumTrack(125, 8, 1)));
/** The pages around samples, empty and with something in them; the app's side is played by support/ai-app.mjs. */
const SAMPLE_PAGES = [
  ["catalogs", page => page.click("#cee-tab-sample-catalog")],
  ["catalog", async page => { await page.click("#cee-cat-new"); await page.setInputFiles("#cee-add-files", [h.file("Kick.wav", wav({ frames: 9000 }))]); await page.locator("#cee-sampleset .cee-sf-row").first().waitFor(); }],
  ["editor", page => page.click("#cee-tab-sample-editor")],
  ["editor with a track", async page => { await page.setInputFiles("#cee-edit-file", track()); await page.locator("#cee-edit-result").waitFor(); }],
  ["stems", page => page.click("#cee-tab-stems")],
  ["stems of a song", async page => { await page.setInputFiles("#cee-stems-file", track()); await page.click("#cee-stems-go"); await page.locator("#cee-stems-play:enabled").waitFor(); }],
  ["generator", page => page.click("#cee-tab-sample-ai")],
  ["generator, what", page => page.click("#cee-sample-ai-shot-card")],
  ["generator, style", page => page.locator("#cee-sample-ai-shot .ui-chip").first().click()],
  ["generator, sound", page => page.click("#cee-sample-ai-next")],
  ["generator, made", async page => { await page.click("#cee-sample-ai-next"); await page.click("#cee-sample-ai-go"); await page.locator("#cee-sample-ai-new .cee-sound").first().waitFor(); }],
  ["generated", page => page.click("#cee-sample-ai-all")],
];

let h;
let fake;
let firmware;
const tokens = designTokens();
before(async () => {
  h = await setUp();
  fake = await fakeService(new URL(h.url).origin, { sdDir: h.dir });
  const gate = makeRecord("ifx", { name: "Gate Filter", devices: { ifx1: 0x0a }, params: { ifx1: [0, 64, 64, 64, 64] } });
  gate.setDevice("mfx", 0x27);
  firmware = await makeFirmware([{ kind: "ifx", slot: 50, record: gate }]);
});
after(async () => {
  fake.server.closeAllConnections?.();
  fake.server.close();
  await h.tearDown();
});

/** The page with the emulator running, so Presets and Modulationen are open, and ?labs for the hidden pages. */
async function open() {
  for (const context of h.browser.contexts()) await context.close();
  const page = await h.page();
  await page.setViewportSize(VIEWPORTS[0]);
  await page.goto(`${h.url}?labs#emu=${fake.port}:${TOKEN}`);
  await page.locator("#cee-e2-power").waitFor();
  await page.setInputFiles("#cee-emu-vsb", h.file("system.vsb", firmware));
  await page.locator("#cee-emu-vsb ~ .ui-dropzone-files", { hasText: "erkannt" }).waitFor();
  await page.click("#cee-e2-power");
  await page.locator("#cee-emu-status", { hasText: "läuft" }).waitFor();
  return page;
}

/** What the page breaks of DESIGN.md at its current width, one line per finding. Runs in the page. */
function measure({ levels, components, mobile }) {
  const found = [];
  const wide = window.innerWidth > mobile;
  const scope = document.querySelector(".cee-main");
  const name = el => {
    const id = el.id ? `#${el.id}` : "";
    const cls = [...el.classList].slice(0, 2).map(c => `.${c}`).join("");
    return `${el.tagName.toLowerCase()}${id}${cls}`;
  };
  const shown = el => {
    const r = el.getBoundingClientRect();
    const cs = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && cs.visibility !== "hidden" && cs.display !== "contents";
  };

  const overflow = document.documentElement.scrollWidth - document.documentElement.clientWidth;
  if (overflow > 1) found.push(`scrolls sideways by ${overflow}px`);

  // Levels: the gap, a column, and children that add no margin of their own (rules 1 and 2).
  for (const { selector, px, column } of levels) {
    for (const el of [...scope.querySelectorAll(selector)].filter(shown)) {
      const cs = getComputedStyle(el);
      const gap = cs.rowGap === "normal" ? "0px" : cs.rowGap;
      const along = column ? gap : (cs.columnGap === "normal" ? "0px" : cs.columnGap);
      if (along !== px) found.push(`${name(el)}: gap ${along}, level says ${px}`);
      if (!column) continue;
      for (const child of [...el.children].filter(shown)) {
        const c = getComputedStyle(child);
        if (c.position === "absolute" || c.position === "fixed") continue;
        if (parseFloat(c.marginTop) || parseFloat(c.marginBottom)) {
          found.push(`${name(el)} > ${name(child)}: margin ${c.marginTop} / ${c.marginBottom} on top of the gap`);
        }
      }
    }
  }

  // Rule 6: siblings in the flow never cover each other.
  const flow = el => {
    const cs = getComputedStyle(el);
    return shown(el) && !["absolute", "fixed", "sticky"].includes(cs.position) && cs.display !== "inline" && !el.closest("svg, canvas");
  };
  let overlaps = 0;
  for (const parent of scope.querySelectorAll("*")) {
    if (overlaps >= 15 || !flow(parent)) continue;
    const kids = [...parent.children].filter(flow);
    for (let i = 0; i < kids.length; i++) {
      const a = kids[i].getBoundingClientRect();
      for (let j = i + 1; j < kids.length; j++) {
        const b = kids[j].getBoundingClientRect();
        const w = Math.min(a.right, b.right) - Math.max(a.left, b.left);
        const hgt = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
        if (w > 1 && hgt > 1) {
          overlaps++;
          found.push(`${name(parent)}: ${name(kids[i])} and ${name(kids[j])} overlap by ${Math.round(w)}x${Math.round(hgt)}px`);
        }
      }
    }
  }

  // Inline styles carry no raw colours.
  for (const el of scope.querySelectorAll("[style]")) {
    const style = el.getAttribute("style").replace(/--[\w-]+\s*:[^;]*;?/g, "");
    if (/#[0-9a-f]{3,8}\b|rgba?\(|hsla?\(/i.test(style)) found.push(`${name(el)}: inline colour in style="${style.trim().slice(0, 60)}"`);
  }

  // Components: the computed style of each shown instance, for the frontmatter and the cross-page check.
  const seen = {};
  for (const [component, { selector }] of Object.entries(components)) {
    const el = [...scope.querySelectorAll(selector)].find(shown);
    if (!el) continue;
    const cs = getComputedStyle(el);
    seen[component] = {
      element: name(el),
      padding: [cs.paddingTop, cs.paddingRight, cs.paddingBottom, cs.paddingLeft].join(" "),
      borderRadius: cs.borderTopLeftRadius,
      backgroundColor: cs.backgroundColor,
      color: cs.color,
      fontSize: cs.fontSize,
      fontFamily: cs.fontFamily.split(",")[0].replace(/["']/g, "").trim(),
      fontWeight: cs.fontWeight,
    };
  }
  return { found, seen, wide };
}

/** Classes on the wrong element and components built out of their order. */
async function structure(page) {
  const out = [];
  for (const { selector, tags } of ELEMENTS) {
    const wrong = await page.$$eval(`.cee-main ${selector}`, (els, allowed) =>
      els.filter(el => el.getClientRects().length && !allowed.includes(el.tagName.toLowerCase())).map(el => `<${el.tagName.toLowerCase()} class="${el.className}">`), tags);
    for (const w of wrong.slice(0, 3)) out.push(`${selector} must be <${tags.join("|")}>, is ${w}`);
  }
  for (const { id, root, tree } of STRUCTURES) {
    const trees = await page.$$eval(`.cee-main ${root}`, (els, source) => {
      const serialize = new Function(`return (${source})`)();
      return els.filter(el => el.getClientRects().length).slice(0, 5).map(el => serialize(el, 6));
    }, serializeSubtree.toString());
    for (const subtree of trees) {
      const result = matchComponentTree(subtree, tree, id);
      if (!result.ok) out.push(result.reason);
    }
  }
  return out;
}

/** [r, g, b, a] of "#rrggbbaa" or "rgba(…)". */
function rgba(value) {
  const hex = String(value).match(/^#([0-9a-f]{6})([0-9a-f]{2})?$/i);
  if (hex) return [0, 2, 4].map(i => parseInt(hex[1].slice(i, i + 2), 16)).concat(hex[2] ? parseInt(hex[2], 16) / 255 : 1);
  const m = String(value).match(/rgba?\(([\d.]+),\s*([\d.]+),\s*([\d.]+)(?:,\s*([\d.]+))?/);
  return m ? [+m[1], +m[2], +m[3], m[4] === undefined ? 1 : +m[4]] : null;
}
const sameColor = (a, b) => {
  const [x, y] = [rgba(a), rgba(b)];
  return !!x && !!y && x.slice(0, 3).every((v, i) => Math.abs(v - y[i]) <= 1) && Math.abs(x[3] - y[3]) < 0.01;
};
/** "12px 16px" to the four sides as computed. */
const sides = value => {
  const p = String(value).split(/\s+/);
  const [t, r = t, b = t, l = r] = p;
  return [t, r, b, l].join(" ");
};

/** Findings of a component against its frontmatter entry. */
function againstSpec(component, style, wide) {
  const spec = tokens.components[component];
  const out = [];
  if (spec.padding && style.padding !== sides(resolve(tokens, spec.padding))) out.push(`padding ${style.padding}, DESIGN.md says ${sides(resolve(tokens, spec.padding))}`);
  if (spec.rounded && style.borderRadius !== resolve(tokens, spec.rounded)) out.push(`radius ${style.borderRadius}, DESIGN.md says ${resolve(tokens, spec.rounded)}`);
  if (spec.backgroundColor && !sameColor(style.backgroundColor, resolve(tokens, spec.backgroundColor))) out.push(`background ${style.backgroundColor}, DESIGN.md says ${resolve(tokens, spec.backgroundColor)}`);
  if (spec.textColor && !sameColor(style.color, resolve(tokens, spec.textColor))) out.push(`colour ${style.color}, DESIGN.md says ${resolve(tokens, spec.textColor)}`);
  if (spec.typography) {
    const key = spec.typography.replace(/^\{typography\.|\}$/g, "");
    const type = (!wide && tokens.typography[`${key}-mobile`]) || tokens.typography[key];
    if (style.fontSize !== type.fontSize) out.push(`font size ${style.fontSize}, DESIGN.md says ${type.fontSize}`);
    if (style.fontFamily !== type.fontFamily) out.push(`font ${style.fontFamily}, DESIGN.md says ${type.fontFamily}`);
    if (style.fontWeight !== String(type.fontWeight)) out.push(`weight ${style.fontWeight}, DESIGN.md says ${type.fontWeight}`);
  }
  return out.map(f => `${component} (${style.element}): ${f}`);
}

/** Shows the pages one after the other and fails with what they break of DESIGN.md. */
async function keepsDesign(page, pages) {
  const findings = [];
  const looks = {};
  for (const [id, show] of pages) {
    await page.setViewportSize(VIEWPORTS[0]);
    await show(page);
    // An intro still moving (the welcome's title) would count as an overlap: measure once it has settled. One that is
    // cancelled meanwhile (its element redrawn) rejects with an AbortError, and it has stopped moving all the same.
    await page.evaluate(() => Promise.all(document.getAnimations().filter(a => a.timeline instanceof DocumentTimeline && a.effect?.getComputedTiming().iterations !== Infinity).map(a => a.finished.catch(() => {}))));
    for (const f of await structure(page)) findings.push(`${id}: ${f}`);
    // A card under the pointer is lifted and lighter: measure every card at rest.
    await page.mouse.move(0, 0);
    for (const viewport of VIEWPORTS) {
      await page.setViewportSize(viewport);
      await page.evaluate(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))));
      const wide = viewport.width > MOBILE;
      const levels = LEVELS.map(({ selector, gap, mobile }) => ({
        selector,
        px: tokens.spacing[wide ? gap : mobile],
        column: !selector.includes("actions") && !selector.includes("nav") && !selector.includes("cards"),
      }));
      const components = Object.fromEntries(Object.entries(COMPONENTS).map(([k, selector]) => [k, { selector }]));
      const result = await page.evaluate(measure, { levels, components, mobile: MOBILE });
      const where = `${id} @${viewport.width}`;
      for (const f of result.found) findings.push(`${where}: ${f}`);
      for (const [component, style] of Object.entries(result.seen)) {
        for (const f of againstSpec(component, style, result.wide)) findings.push(`${where}: ${f}`);
        const key = `${component}@${wide ? "wide" : "narrow"}`;
        const first = looks[key] ??= { where, style };
        for (const prop of ["padding", "borderRadius", "backgroundColor", "fontSize", "fontFamily"]) {
          if (style[prop] !== first.style[prop]) findings.push(`${where}: ${component} ${prop} ${style[prop]}, on ${first.where} ${first.style[prop]}`);
        }
      }
    }
  }
  const unique = [...new Set(findings)];
  assert.deepEqual(unique, [], `${unique.length} findings against DESIGN.md:\n${unique.join("\n")}`);
  assert.deepEqual(page.errors, []);
}

test("every page keeps DESIGN.md: spacing levels, no overlap, components as specified and alike on every page", async () => {
  await keepsDesign(await open(), PAGES);
});

test("the sample pages of the app keep DESIGN.md too", async () => {
  const page = await h.page();
  await aiApp(page, aiStatus({ ram: 32, installed: ["stems-4", "sound-sfx"] }));
  await page.goto(`${h.url}#sample-catalog`);
  await page.locator("#cee-cat-new").waitFor();
  await keepsDesign(page, SAMPLE_PAGES);
});

test("two buttons of a row share a line on a phone", async () => {
  const page = await open();
  await page.setViewportSize({ width: 390, height: 844 });
  const [a, b] = await page.evaluate(() => {
    const row = Object.assign(document.createElement("div"), { className: "actions" });
    row.innerHTML = '<button class="btn">Auf die Karte legen</button><button class="btn">Firmware auf der Karte zeigen</button>';
    document.querySelector("main").prepend(row);
    return [...row.children].map(x => { const { top, width, height } = x.getBoundingClientRect(); return { top, width, height }; });
  });
  assert.deepEqual(a, b, "same line, width and height");
});
