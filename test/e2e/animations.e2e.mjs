import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { setUp, go, connectReal } from "./harness.mjs";
import { severeViolations } from "./support/axe.mjs";
import { makeFirmware } from "../helpers.mjs";
import { animationFlags, animationTenths, decodeAnimation, encodeAnimation, frameToPixels, validateAnimation, FLAG_BLECHY, FLAG_OFF, MAX_BYTES, pixelsToFrame } from "../../src/loading-anim.mjs";

let h;
before(async () => { h = await setUp(); h.file("system.vsb", await makeFirmware()); });
after(async () => { await h.tearDown(); });

const GIF = new URL("../fixtures/gif/ffmpeg-moving.gif", import.meta.url).pathname;

/** The page Animationen; with reduced motion nothing plays by itself. */
async function openPage({ reduce = true, init } = {}) {
  const page = await h.page();
  if (init) await page.addInitScript(init.fn, init.arg);
  if (reduce) await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto(h.url);
  await go(page, "anim");
  await page.locator("#cee-anim-page-start").waitFor();
  return page;
}

/** Pictures made in the page: a number draws a bar that wide, "noise" is a picture that does not pack. */
async function importPictures(page, list) {
  await page.evaluate(async list => {
    const dt = new DataTransfer();
    let seed = 1;
    for (const [name, what] of list) {
      const c = document.createElement("canvas");
      c.width = 128;
      c.height = 64;
      const g = c.getContext("2d");
      g.fillStyle = "#fff";
      g.fillRect(0, 0, 128, 64);
      g.fillStyle = "#000";
      if (what === "noise") {
        for (let i = 0; i < 128 * 64; i++) { seed = seed * 16807 % 2147483647; if (seed & 64) g.fillRect(i % 128, i >> 7, 1, 1); }
      } else g.fillRect(0, 24, what, 16);
      dt.items.add(new File([await new Promise(r => c.toBlob(r, "image/png"))], name, { type: "image/png" }));
    }
    const field = document.getElementById("cee-anim-file");
    field.files = dt.files;
    field.dispatchEvent(new Event("change", { bubbles: true }));
  }, list);
  await page.locator("#cee-anim-page-editor").waitFor();
}

async function download(page, button = "#cee-anim-download") {
  const [file] = await Promise.all([page.waitForEvent("download"), page.click(button)]);
  const bytes = new Uint8Array(readFileSync(await file.path()));
  assert.equal(validateAnimation(bytes), null, "a file the firmware takes");
  return { name: file.suggestedFilename(), bytes };
}
const dark = pixels => pixels.reduce((n, p) => n + p, 0);
const widths = frames => frames.map(f => dark(frameToPixels(f)) / 16);
const pictures = page => page.locator("#cee-anim-strip .cee-anim-picture");
const current = page => page.locator("#cee-anim-strip [aria-current]").textContent();
const choose = (page, id) => page.locator(`#${id}`).check({ force: true });

test("Animationen starts with three cards and has no sub-pages; a drawn animation is saved and opens again", async () => {
  const page = await openPage();
  assert.equal(await page.locator("#cee-anim-pages").count(), 0);
  assert.deepEqual(await page.locator("#cee-anim-start h3").allTextContents(), ["Von vorn anfangen", "Preset wählen", "GIF oder Bilder importieren"]);
  assert.equal(await page.locator("#cee-anim-mine-empty").isVisible(), true);
  assert.deepEqual(await severeViolations(page), [], "axe, the start");

  await page.click("#cee-anim-new");
  assert.equal(await pictures(page).count(), 1);
  await page.locator("#cee-anim-board").click({ position: { x: 60, y: 60 } });
  await page.click("#cee-anim-copy");
  await page.locator("#cee-anim-board").click({ position: { x: 200, y: 60 } });
  assert.equal(await current(page), "2");
  const { name, bytes } = await download(page);
  assert.equal(name, "loading.blla");
  const drawn = decodeAnimation(bytes).progress.map(f => dark(frameToPixels(f)));
  assert.ok(drawn[0] > 0 && drawn[1] > drawn[0], `the second picture has the first one's dot and its own: ${drawn}`);
  assert.deepEqual(await severeViolations(page), [], "axe, the editor");

  await page.fill("#cee-anim-name", "Punkte");
  await page.click("#cee-anim-keep");
  await page.click("#cee-anim-cancel");
  await page.locator("#cee-anim-mine h3", { hasText: "Punkte" }).waitFor();
  await page.reload();
  await page.locator("#cee-anim-mine .ui-card-link").click();
  assert.equal(await page.inputValue("#cee-anim-name"), "Punkte");
  assert.equal(await pictures(page).count(), 2);
  assert.deepEqual((await download(page)).bytes, bytes, "the same file after a reload");
  assert.deepEqual(page.errors, []);
});

test("Animationen: the presets stand by their moment; Blechy and none only set their bit, the others open as a copy", async () => {
  const page = await openPage();
  await page.click("#cee-anim-from-presets");
  assert.deepEqual(await page.locator("#cee-anim-presets-load h3").allTextContents(), ["Blechy", "Ladebalken", "Pads", "Pegel", "Welle", "Keine Animation"]);
  assert.deepEqual(await page.locator("#cee-anim-presets-off h3").allTextContents(), ["Blechy winkt", "Bildröhre", "Keine Animation"]);
  for (const [id, file, flags] of [["blechy", "loading.blla", FLAG_BLECHY], ["none", "loading.blla", FLAG_OFF], ["blechy-off", "poweroff.blla", FLAG_BLECHY], ["none-off", "poweroff.blla", FLAG_OFF]]) {
    await page.click(`#cee-anim-item-${id} .ui-card-link`);
    await page.locator("#cee-anim-page-detail").waitFor();
    const { name, bytes } = await download(page, "#cee-anim-detail-download");
    assert.deepEqual([name, animationFlags(bytes), decodeAnimation(bytes).progress.length <= 2], [file, flags, true], id);
    assert.equal(await page.locator("#cee-anim-detail-edit").count(), id.startsWith("none") ? 0 : 1);
    await page.click("#cee-anim-detail-back");
  }
  await page.click("#cee-anim-item-tube .ui-card-link");
  const tube = await download(page, "#cee-anim-detail-download");
  assert.deepEqual([tube.name, animationFlags(tube.bytes), animationTenths(tube.bytes)], ["poweroff.blla", 0, 10]);
  assert.deepEqual(await severeViolations(page), [], "axe, a preset");
  await page.click("#cee-anim-detail-edit");
  assert.equal(await page.inputValue("#cee-anim-name"), "Bildröhre");
  assert.equal(await page.locator("#cee-anim-seconds-field").isVisible(), true, "power-off has a duration");
  await page.click("#cee-anim-keep");
  await page.click("#cee-anim-cancel");
  assert.equal(await page.locator("#cee-anim-mine .ui-card").count(), 1);
  assert.deepEqual(page.errors, []);
});

test("Animationen: a GIF runs in a circle; its settings reach every picture nobody drew on", async () => {
  const page = await openPage();
  await page.setInputFiles("#cee-anim-file", GIF);
  await page.locator("#cee-anim-page-editor").waitFor();
  assert.equal(await page.inputValue("#cee-anim-name"), "ffmpeg-moving");
  assert.equal(await page.locator("#cee-anim-run-circle").isChecked(), true);
  const count = await pictures(page).count();
  const loopOf = async () => decodeAnimation((await download(page)).bytes).loop;
  const before = await loopOf();
  assert.equal(before.length, count, "every picture is in the loop");

  await page.locator("#cee-anim-board").click({ position: { x: 5, y: 5 } });
  const drawn = (await loopOf())[0];
  await page.click("#cee-anim-tune summary");
  await page.locator("#cee-anim-invert").check({ force: true });
  const turned = await loopOf();
  assert.deepEqual(turned[0], drawn, "the picture drawn on stays");
  assert.deepEqual(frameToPixels(turned[1]), frameToPixels(before[1]).map(p => 1 - p), "the others are turned");

  await page.fill("#cee-anim-from", "2");
  await page.locator("#cee-anim-from").blur();
  assert.equal((await loopOf()).length, count - 1, "the first picture plays once");
  assert.deepEqual(page.errors, []);
});

test("Animationen: several pictures come in by name; they are duplicated, moved and deleted, also by keyboard", async () => {
  const page = await openPage();
  await importPictures(page, [["10.png", 100], ["2.png", 50], ["1.png", 20]]);
  assert.equal(await page.locator("#cee-anim-run-once").isChecked(), true);
  const order = async () => widths(decodeAnimation((await download(page)).bytes).progress).slice(0, -1);
  assert.deepEqual(await order(), [20, 50, 100]);
  await page.click("#cee-anim-right");
  assert.deepEqual(await order(), [50, 20, 100]);
  assert.equal(await current(page), "2", "the moved picture stays open");
  await page.click("#cee-anim-copy");
  assert.deepEqual(await order(), [50, 20, 20, 100]);
  await page.locator("#cee-anim-strip [aria-current]").focus();
  await page.keyboard.press("End");
  assert.equal(await current(page), "4");
  await page.click("#cee-anim-delete");
  assert.deepEqual(await order(), [50, 20, 20]);
  await page.click("#cee-anim-add");
  assert.equal(await pictures(page).count(), 4);
  assert.deepEqual(page.errors, []);
});

test("Animationen: the arrows beside the number open another picture, a part goes from one picture into the next", async () => {
  const page = await openPage();
  await importPictures(page, [["1.png", 20], ["2.png", 100]]);
  const at = page.locator("#cee-anim-at");
  const saved = async () => decodeAnimation((await download(page)).bytes).progress.map(f => dark(frameToPixels(f)));
  const before = await saved();
  assert.equal(await at.textContent(), "Bild 1 von 2");
  assert.equal(await page.locator("#cee-anim-prev").isDisabled(), true);
  await page.click("#cee-anim-next");
  assert.deepEqual([await at.textContent(), await current(page), await page.locator("#cee-anim-next").isDisabled()], ["Bild 2 von 2", "2", true]);
  assert.deepEqual(await saved(), before, "the order stays");
  await page.click("#cee-anim-prev");

  // The scissors belong to the selection tool; a click on the picture takes all of it.
  assert.equal(await page.locator("#cee-anim-cut").isVisible(), false);
  await page.locator("#cee-anim-tool-select").check({ force: true });
  assert.equal(await page.locator("#cee-anim-cut").isDisabled(), true);
  assert.equal(await page.locator("#cee-anim-select-help").isVisible(), true);
  await page.locator("#cee-anim-board").click({ position: { x: 60, y: 60 } });
  await page.click("#cee-anim-cut");
  await page.click("#cee-anim-next");
  await page.click("#cee-anim-paste");
  const after = await saved();
  assert.deepEqual([after[0], after[1]], [0, before[0]], "cut out of the first, laid over the second");
  assert.deepEqual(page.errors, []);
});

test("Animationen: at power-off the file carries the duration, a circle is written out", async () => {
  const page = await openPage();
  await importPictures(page, [["1.png", 20], ["2.png", 50]]);
  assert.equal(await page.locator("#cee-anim-seconds-field").isVisible(), false);
  await choose(page, "cee-anim-when-off");
  await choose(page, "cee-anim-seconds-2");
  const once = await download(page);
  assert.deepEqual([once.name, animationTenths(once.bytes), widths(decodeAnimation(once.bytes).progress)], ["poweroff.blla", 20, [20, 50]]);
  await choose(page, "cee-anim-run-circle");
  const { progress, loop } = decodeAnimation((await download(page)).bytes);
  assert.deepEqual([widths(progress).slice(0, 4), loop.length], [[20, 50, 20, 50], 0]);
  assert.deepEqual(page.errors, []);
});

test("Animationen: an animation over 16 KB is said and refused; leaving out every second picture brings it under", async () => {
  const page = await openPage();
  await importPictures(page, Array.from({ length: 20 }, (_, i) => [`${i}.png`, "noise"]));
  await page.locator("#cee-anim-too-big:not(:empty)").waitFor();
  assert.match(await page.locator("#cee-anim-too-big").textContent(), /zu groß für die Electribe: [\d,]+ von 16 KB/);
  await page.click("#cee-anim-download");
  await page.locator("#app-toasts .cee-toast", { hasText: "zu groß für die Electribe" }).waitFor();
  await page.click("#cee-anim-thin");
  assert.equal(await pictures(page).count(), 10);
  await page.locator("#cee-anim-thin").waitFor({ state: "hidden" });
  assert.ok((await download(page)).bytes.length <= MAX_BYTES);
  assert.deepEqual(page.errors, []);
});

test("Animationen: unsaved work is asked for before it goes, and stays open behind the Studio", async () => {
  const page = await openPage();
  await page.click("#cee-anim-new");
  await page.locator("#cee-anim-board").click({ position: { x: 60, y: 60 } });
  await page.click("#cee-tab-baukasten");
  await page.click("#cee-studio-card-anim .ui-card-link");
  await page.locator("#cee-anim-page-editor").waitFor();
  await page.click("#cee-anim-cancel");
  await page.locator("dialog[open]").waitFor();
  await page.keyboard.press("Escape");
  assert.equal(await page.locator("#cee-anim-page-editor").isVisible(), true, "Escape keeps it");
  await page.click("#cee-anim-cancel");
  await page.locator("dialog[open] .btn", { hasText: "Verwerfen" }).click();
  await page.locator("#cee-anim-page-start").waitFor();
  assert.equal(await page.locator("#cee-anim-mine .ui-card").count(), 0);
  assert.deepEqual(page.errors, []);
});

test("Animationen: an opened animation plays over the board, a tap stops it", async () => {
  const page = await openPage({ reduce: false });
  await page.click("#cee-anim-from-presets");
  await page.click("#cee-anim-item-pads .ui-card-link");
  await page.click("#cee-anim-detail-edit");
  await page.locator("#cee-anim-screen").waitFor();
  const first = await current(page);
  await page.waitForFunction(t => document.querySelector("#cee-anim-strip [aria-current]").textContent !== t, first);
  await page.click("#cee-anim-screen");
  await page.locator("#cee-anim-screen").waitFor({ state: "hidden" });
  assert.equal(await current(page), "1", "the open picture is marked again");
  assert.deepEqual(page.errors, []);
});

test("Animationen: animations a browser holds under the single keys appear under Meine Animationen", async () => {
  const bar = w => pixelsToFrame(Uint8Array.from({ length: 128 * 64 }, (_, i) => +(i % 128 < w && i >> 7 < 16)));
  const kept = {
    "cee.loading.anim": Buffer.from(encodeAnimation({ progress: [bar(20), bar(50), bar(50)] }).bytes).toString("base64"),
    "cee.poweroff.anim": Buffer.from(encodeAnimation({ progress: [bar(0)], flags: FLAG_OFF, tenths: 30 }).bytes).toString("base64"),
  };
  const page = await openPage({ init: { fn: all => { if (!sessionStorage.once) { sessionStorage.once = "1"; for (const [k, v] of Object.entries(all)) localStorage.setItem(k, v); } }, arg: kept } });
  assert.deepEqual(await page.locator("#cee-anim-mine h3").allTextContents(), ["Beim Laden"], "only the one with pictures");
  assert.deepEqual(await page.evaluate(keys => keys.map(k => localStorage.getItem(k)), Object.keys(kept)), [null, null]);
  assert.deepEqual(page.errors, []);
});

test("Animationen: a .blla file opens, a broken one is told", async () => {
  const page = await openPage();
  await page.setInputFiles("#cee-anim-file", { name: "kaputt.blla", mimeType: "application/octet-stream", buffer: Buffer.from("nichts") });
  await page.locator("#app-toasts .cee-toast", { hasText: "kaputt.blla ist keine Animation" }).waitFor();
  const { bytes } = encodeAnimation({ progress: [pixelsToFrame(new Uint8Array(8192).fill(1, 0, 900))], tenths: 20 });
  await page.setInputFiles("#cee-anim-file", { name: "aus.blla", mimeType: "application/octet-stream", buffer: Buffer.from(bytes) });
  await page.locator("#cee-anim-page-editor").waitFor();
  assert.equal(await page.locator("#cee-anim-when-off").isChecked(), true);
  assert.equal(await page.locator("#cee-anim-seconds-2").isChecked(), true);
});

test("Animationen: with a BLECHTRIBE on USB the animation goes straight onto its card, without one there is no USB button", async () => {
  const off = await openPage();
  await off.click("#cee-anim-new");
  assert.equal(await off.locator("#cee-anim-usb").isHidden(), true);

  const page = await h.page({ device: true });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto(`${h.url}?card#device`);
  await page.evaluate(() => window.__ceeStubReady);
  await connectReal(page);
  await go(page, "anim");
  await importPictures(page, [["1.png", 20], ["2.png", 50]]);
  for (const [when, file, text] of [["load", "loading.blla", "Die Animation ist auf der Karte der Electribe"], ["off", "poweroff.blla", "auf der Karte der Electribe"]]) {
    await choose(page, `cee-anim-when-${when}`);
    await page.click("#cee-anim-usb");
    await page.waitForFunction(f => window.__ceeCard.get(`Media/${f}`)?.length, file);
    await page.locator("#app-toasts .cee-toast", { hasText: text }).first().waitFor();
    await page.locator("#cee-anim-usb:enabled").waitFor();
  }
  assert.deepEqual(page.errors, []);
});
