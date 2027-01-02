import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { setUp, connectReal } from "./harness.mjs";
import { makeFirmware } from "../helpers.mjs";
import { RELEASE_NOTES } from "../../data/release-notes.mjs";
import { VERSION_FILE } from "../../tools/patch/blech_version.mjs";

let h;
let firmware;
before(async () => {
  h = await setUp();
  firmware = await makeFirmware();
  h.file("system.vsb", firmware);
});
after(async () => { await h.tearDown(); });

const APP = RELEASE_NOTES[0].version;
const view = page => page.locator("#cee-start-page").getAttribute("data-view");
const text = (page, selector) => page.locator(selector).evaluate(node => node.textContent.trim());
/** The page's one title, named by its first sentence whichever sentence shows. */
const FIRST = /^Wir bauen die Electribe 3\. Gemeinsam\.$/;
const titled = page => page.getByRole("heading", { level: 1, name: FIRST }).count();
const turn = page => page.locator(".cee-start-title-line").evaluateAll(lines => lines.findIndex(n => n.classList.contains("is-on")));

/** A returning visitor: the merker set, so the start page opens as the hub. */
async function returning(page) {
  await page.addInitScript(() => localStorage.setItem("cee.start.done", "1"));
  await page.goto(h.url);
  await page.locator("#cee-start-hub").waitFor();
  return page;
}

/** The firmware the simulated Electribe runs, with "BLECH <version>" where the patch blech-version puts it. */
function withVersion(version) {
  const bytes = Uint8Array.from(firmware);
  bytes.fill(0, VERSION_FILE, VERSION_FILE + 16);
  bytes.set(new TextEncoder().encode(`BLECH ${version}`), VERSION_FILE);
  return bytes;
}

/** The simulated Electribe with BLECH, connected, then the start page. */
async function connected(version) {
  h.file("system.vsb", withVersion(version));
  const page = await h.page({ device: true });
  await page.goto(`${h.url}?card#device`);
  await page.evaluate(() => window.__ceeStubReady);
  await connectReal(page);
  await page.click("#cee-tab-start");
  await page.locator("#cee-start-hub").waitFor();
  return page;
}

test("first visit: the welcome, no hub, the install guide in place", async () => {
  const page = await h.page();
  await page.goto(h.url);
  await page.locator("#cee-start-welcome").waitFor();
  assert.equal(await view(page), "welcome");
  assert.equal(await page.locator("#cee-start-hub").isHidden(), true);
  assert.equal(await page.locator("#cee-start-welcome #cee-start-entry").count(), 1, "the install steps stand in the welcome");
  assert.equal(await page.locator("#cee-start-hero").isVisible(), true, "the hero on top");
  assert.equal(await page.locator("#cee-start-what-go").isVisible(), true, "Was ist das hier? leads to the cards below");
  assert.equal(await titled(page), 1);
  assert.deepEqual(page.errors, []);
});

test("the welcome's Blechy stands by the lead, lands on a card below him, and leaves with the page; Was ist das hier? glides to the cards", async () => {
  const page = await h.page();
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto(h.url);
  const bly = page.locator(".cee-bly-fall");
  await page.waitForFunction(() => /translate/.test(document.querySelector(".cee-bly-fall")?.style.transform ?? ""));
  assert.equal(await bly.isVisible(), true);
  const lead = await page.locator(".cee-start-lead").boundingBox();
  const start = await bly.boundingBox();
  assert.ok(Math.abs(start.y + start.height - (lead.y + lead.height + 28)) <= 2, "his feet a little below the lead's last line");
  const hash = await page.evaluate(() => location.hash);
  await page.click("#cee-start-what-go");
  await page.waitForFunction(() => Math.abs(document.querySelector("#cee-start-what").getBoundingClientRect().top) < 200);
  assert.equal(await page.evaluate(() => location.hash), hash, "the page stays, only the view moves");
  await page.evaluate(() => scrollTo(0, document.scrollingElement.scrollHeight));
  await page.waitForFunction(() => document.querySelector(".cee-bly-fall").classList.contains("is-landed") && scrollY > 0);
  // The cards slide in when they scroll into view; Blechy aims at where they end up, so measure them once they are there.
  await page.waitForFunction(() => [...document.querySelectorAll("#cee-start-cards .ui-card")].every(c => c.getAnimations().every(a => a.playState !== "running")));
  const end = await bly.boundingBox();
  const cards = await page.locator("#cee-start-cards .ui-card").evaluateAll(list => list.map(c => c.getBoundingClientRect().toJSON()));
  const feet = end.y + end.height;
  assert.ok(cards.some(c => Math.abs(feet - 4 - c.top) <= 2 && end.x >= c.left && end.x + end.width <= c.right), "he stands on a card, straight below where he started");
  await page.click("#cee-tab-emu");
  await page.waitForFunction(() => document.querySelector(".cee-bly-fall").hidden);
  assert.deepEqual(page.errors, []);
});

test("a firmware in the emulator turns the start page into the hub, and it stays the hub after a reload", async () => {
  const page = await h.page();
  await page.goto(`${h.url}#emu`);
  await page.setInputFiles("#cee-emu-vsb", h.file("load.vsb", firmware));
  await page.locator("#cee-emu-vsb ~ .ui-dropzone-files", { hasText: "erkannt" }).waitFor();
  await page.click("#cee-tab-start");
  await page.waitForFunction(() => document.querySelector("#cee-start-page").dataset.view === "hub");
  assert.equal(await page.locator("#cee-start-welcome").isHidden(), true);
  // the hero stays on top, the hub below it; Was ist das hier? belongs to the welcome's cards
  assert.equal(await page.locator("#cee-start-hero").isVisible(), true);
  assert.equal(await page.locator("#cee-start-what-go").isHidden(), true);
  assert.equal(await titled(page), 1, "the hero's title is the page's one h1");
  assert.equal(await page.locator("#cee-start-hub h2").first().textContent(), "Dein Gerät");
  await page.waitForFunction(() => !document.querySelector(".cee-bly-fall").hidden);
  assert.deepEqual(await page.locator(".cee-start-pair h2").allTextContents(), ["Dein Gerät", "Probier mal"]);
  await page.locator("#cee-start-try").scrollIntoViewIfNeeded();
  assert.equal(await page.locator("#cee-start-try-go").evaluate(n => { const r = n.getBoundingClientRect(); return n.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2)); }), true, "the cards stand above the floating Electribe");
  assert.equal(await text(page, "#cee-start-device-state"), "Keine Electribe verbunden");
  assert.equal(await page.locator("#cee-start-next-update").isHidden(), true, "nothing to update without a device");
  assert.deepEqual(await page.locator("#cee-start-next a").evaluateAll(a => a.filter(n => !n.closest("[hidden]")).map(n => n.getAttribute("href"))), ["#scripts", "#baukasten", "#splash", "#sample-catalog", "#patcher"]);
  // the news come from the newest release notes
  assert.equal(await text(page, "#cee-start-news-version"), `BLECHTRIBE ${APP} bringt unter anderem:`);
  assert.ok(await page.locator("#cee-start-news-list li").count() >= 1);
  // the install steps fold into the hub's guide, the ids stay unique
  assert.equal(await page.locator("#cee-start-guide #cee-start-entry").count(), 1);
  assert.equal(await page.locator("#cee-start-entry").count(), 1);
  await page.click("#cee-start-guide > summary");
  assert.equal(await page.locator("#cee-start-guide h2").isVisible(), true);
  // every state is an icon and a word
  assert.equal(await page.locator("#cee-start-hub .cee-state:not([hidden])").evaluateAll(s => s.filter(n => !n.querySelector("svg")).length), 0);
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  await page.reload();
  await page.locator("#cee-start-hub").waitFor();
  assert.equal(await view(page), "hub", "the merker keeps the hub without the firmware");
  assert.deepEqual(page.errors, []);
});

test("Probier mal: a plugin and an effect in turn, each with a picture, and the card opens its page", async () => {
  const page = await returning(await h.page());
  const card = page.locator("#cee-start-try");
  const kinds = [];
  for (let visit = 0; visit < 2; visit++) {
    const [kind, name] = await card.evaluate(n => [n.dataset.kind, n.querySelector("#cee-start-try-name").textContent]);
    kinds.push(kind);
    assert.ok(await text(page, "#cee-start-try-text"));
    assert.equal(await text(page, "#cee-start-try-go"), kind === "plugin" ? "Plugin ansehen" : "Effekt ansehen");
    assert.ok(await card.locator("canvas").evaluate(c => c.getContext("2d").getImageData(0, 0, 128, 64).data.some(v => v)), `${name} has a picture`);
    await card.click();
    const title = page.locator(kind === "plugin" ? "#cee-detail-title" : "#cee-bk-detail-title");
    await title.waitFor();
    assert.equal(await title.textContent(), name);
    await page.click("#cee-tab-start");
    await card.waitFor();
  }
  assert.deepEqual(kinds.sort(), ["fx", "plugin"]);
  assert.deepEqual(page.errors, []);
});

test("an Electribe with an older BLECHTRIBE: the hub says the update is due and puts it first", async () => {
  const page = await connected("1.0.0");
  await page.waitForFunction(() => /fällig/.test(document.querySelector("#cee-start-device-version")?.textContent ?? ""));
  assert.equal(await text(page, "#cee-start-device-state"), "Verbunden");
  assert.equal(await text(page, "#cee-start-device-version"), `Update auf ${APP} fällig`);
  assert.match(await text(page, "#cee-start-device-facts"), /^Korg \d\.\d\d, BLECHTRIBE 1\.0\.0$/);
  assert.equal(await page.locator("#cee-start-next-update").isVisible(), true);
  assert.equal(await page.locator("#cee-start-next li:first-child a").getAttribute("href"), "#patcher");
  assert.equal(await text(page, "#cee-start-update-title"), `Update auf BLECHTRIBE ${APP}`);
  assert.deepEqual(page.errors, []);
});

test("an Electribe with this app's BLECHTRIBE is up to date, a newer one is said so, no update card", async () => {
  for (const [version, word] of [[APP, "Aktuell"], ["99.0.0", "Neuer als diese App"]]) {
    const page = await connected(version);
    await page.waitForFunction(w => document.querySelector("#cee-start-device-version")?.textContent === w, word);
    assert.equal(await page.locator("#cee-start-next-update").isHidden(), true, version);
    assert.deepEqual(page.errors, []);
  }
});

test("the device card reads red from the Electribe's flash at once, the read does not hold the session", async () => {
  const page = await connected(APP);
  // an unanswered flash read holds the session until the sender gives up after 12 s
  await page.waitForFunction(() => document.querySelector("#cee-start-device")?.dataset.device === "red", null, { timeout: 5000 });
  assert.equal(await text(page, "#cee-start-device-name"), "Electribe, rot");
  assert.deepEqual(page.errors, []);
});

/** Leaves the start page for another one and comes back, the way a person does. */
async function revisit(page) {
  await page.click("#cee-tab-patcher");
  await page.click("#cee-tab-start");
}

test("the hub's hero: the title shows the next sentence each time the page is opened, never while it stays", async () => {
  const page = await h.page();
  await page.clock.install();
  await returning(page);
  assert.equal(await view(page), "hub");
  assert.equal(await page.locator("#cee-start-title").getAttribute("aria-live"), "off");
  const lines = page.locator(".cee-start-title-line");
  assert.equal(await lines.count(), 10);
  assert.deepEqual(await lines.evaluateAll(l => l.map(n => n.getAttribute("aria-hidden"))), [null, ...Array(9).fill("true")], "only the first sentence is read out");
  // the room below the sentence shown, in whole pixels, over the whole intro: a change is a jump of what stands below
  const room = () => page.locator("#cee-start-title").evaluate(title => {
    const line = title.querySelector(".is-on");
    const intro = title.getAnimations({ subtree: true });
    intro.forEach(a => a.pause());
    const heights = [0, 300, 700, 1000, 1400, 2300].map(at => {
      intro.forEach(a => { a.currentTime = at; });
      return Math.round(title.getBoundingClientRect().height);
    });
    intro.forEach(a => a.finish());
    return { heights: [...new Set(heights)], below: Math.round(title.getBoundingClientRect().bottom - line.getBoundingClientRect().bottom) };
  });
  const tight = async name => {
    const { heights, below } = await room();
    assert.equal(heights.length, 1, `${name}: nothing below jumps during the intro (${heights})`);
    assert.equal(below, 0, `${name}: the lead follows right below the sentence`);
    return heights[0];
  };
  const first = await tight("sentence 1");
  assert.equal(await turn(page), 0);
  await page.clock.fastForward(60_000);
  assert.equal(await turn(page), 0, "the sentence stays while the page stays open");
  await revisit(page);
  await page.waitForFunction(() => document.querySelector(".cee-start-title-line:nth-child(2)").classList.contains("is-on"));
  await tight("sentence 2");
  assert.deepEqual(await lines.evaluateAll(l => l.map(n => n.checkVisibility())), [false, true, ...Array(8).fill(false)], "only the shown sentence is visible, none covers another");
  assert.equal(await titled(page), 1, "the heading keeps its name while another sentence shows");
  for (let i = 2; i <= 10; i++) {
    await revisit(page);
    await page.waitForFunction(at => document.querySelectorAll(".cee-start-title-line")[at].classList.contains("is-on"), i % 10);
    const height = await tight(`sentence ${i % 10 + 1}`);
    if (i === 2) assert.ok(height < first, "a short sentence takes less room than a long one");
  }
  assert.equal(await turn(page), 0, "round and round");
  assert.deepEqual(page.errors, []);
});

test("the app opens with the first sentence, also when it opened on another page", async () => {
  const page = await h.page();
  await page.addInitScript(() => localStorage.setItem("cee.start.done", "1"));
  await page.goto(`${h.url}#patcher`);
  await page.locator("#cee-area-patcher").waitFor();
  await page.click("#cee-tab-start");
  await page.locator("#cee-start-title").waitFor();
  assert.equal(await turn(page), 0);
  assert.deepEqual(page.errors, []);
});

test("every other sentence comes in part by part, like the first: the text rises, the blue part lights up", async () => {
  const page = await returning(await h.page());
  const parts = () => page.locator(".cee-start-title-line.is-on .cee-start-word").evaluateAll(words => words.map(n => {
    const { animationName, animationDelay } = getComputedStyle(n);
    return `${n.textContent} ${animationName.replace("cee-start-", "")} ${animationDelay}`;
  }));
  await revisit(page);
  assert.deepEqual(await parts(), ["Custom-Effekte reveal-word 0.1s", "für up 0.6s", "richtigen up 0.6s", "Fasching. up 0.6s"]);
  await revisit(page);
  await revisit(page);
  assert.deepEqual(await parts(), ["Für up 0.1s", "Plugins reveal-word 0.6s", "fällt up 1.3s", "mir up 1.3s", "nichts up 1.3s", "ein. up 1.3s"]);
  assert.equal(await text(page, ".cee-start-title-line.is-on"), "Für Plugins fällt mir nichts ein.", "the text stays whole");
  assert.deepEqual(page.errors, []);
});

test("the drawn Electribe keeps its place under every sentence, the power key shows Blechy on its display for a few seconds", async () => {
  const page = await returning(await h.page());
  const place = () => page.locator(".cee-start-dev").evaluate(n => n.offsetTop);
  const tall = () => page.locator("#cee-start-hero").evaluate(n => n.offsetHeight);
  const [at, long] = [await place(), await tall()];
  await revisit(page);
  await revisit(page);
  assert.ok(await tall() < long, "Be Unique.: the hero is only as tall as its text");
  assert.equal(await place(), at);
  const lit = () => page.locator(".cee-start-dev-display").evaluate(n => n.classList.contains("is-on"));
  assert.equal(await lit(), false, "the display is dark until the key is pressed");
  await page.locator("#cee-start-power").evaluate(n => n.click());
  assert.equal(await lit(), true);
  await page.waitForFunction(() => !document.querySelector(".cee-start-dev-display").classList.contains("is-on"), null, { timeout: 15000 });
  assert.deepEqual(page.errors, []);
});

test("every sentence of the title has a part in the accent blue, like the Electribe 3 of the first", async () => {
  const page = await returning(await h.page());
  const colors = await page.locator(".cee-start-title-line").evaluateAll(lines => lines.map(line => {
    const marked = line.querySelector(".cee-start-title-e3, .cee-start-hl");
    return marked && getComputedStyle(marked).color;
  }));
  const blue = colors[0];
  assert.ok(blue, "the first sentence marks Electribe 3");
  assert.deepEqual(colors, Array(10).fill(blue), "each sentence has a marked part in the same blue");
  const style = await page.locator(".cee-start-hl").first().evaluate(n => getComputedStyle(n).fontStyle);
  assert.equal(style, "normal", "marked, not slanted");
  assert.deepEqual(page.errors, []);
});

test("with reduced motion the title still shows one sentence at a time and the next one on the next visit, at once", async () => {
  const page = await h.page();
  await page.emulateMedia({ reducedMotion: "reduce" });
  await returning(page);
  const state = () => page.locator("#cee-start-title").evaluate(title => ({
    visible: [...title.querySelectorAll(".cee-start-title-line")].map(n => n.checkVisibility()),
    // The reduce rule shortens every animation and transition to 0.01 ms, and one that has just started still counts as running until
    // the next frame settles it. That is the instant switch, not an intro: only one that lasts longer is one.
    running: title.getAnimations({ subtree: true }).filter(a => a.playState === "running" && a.effect.getComputedTiming().endTime > 50)
      .map(a => `${a.animationName ?? a.transitionProperty} on ${a.effect.target.className || a.effect.target.tagName}, ${a.effect.getComputedTiming().endTime} ms`),
    animated: [...title.querySelectorAll(".cee-start-title-line span")].filter(n => getComputedStyle(n).animationName !== "none").length,
  }));
  const one = at => [...Array(10)].map((_, i) => i === at);
  let now = await state();
  assert.deepEqual(now.visible, one(0), "only the first sentence");
  await revisit(page);
  await page.waitForFunction(() => document.querySelector(".cee-start-title-line:nth-child(2)").classList.contains("is-on"));
  now = await state();
  assert.deepEqual(now.visible, one(1), "the next visit, the next sentence, still one at a time");
  assert.deepEqual(now.running, [], "no intro, no fade: it shows at once");
  assert.equal(now.animated, 0);
  assert.equal(await titled(page), 1);
  assert.deepEqual(page.errors, []);
});
