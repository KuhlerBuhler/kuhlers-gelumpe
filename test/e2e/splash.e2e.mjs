import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { setUp, go, connectReal } from "./harness.mjs";
import { makeFirmware } from "../helpers.mjs";
import { decodeBmp } from "../../src/splash-bmp.mjs";

let h;
before(async () => { h = await setUp(); h.file("system.vsb", await makeFirmware()); });
after(async () => { await h.tearDown(); });

// A picture made in the page itself: left half black, right half white.
async function dropPicture(page, input = "cee-splash-file") {
  await page.evaluate(async id => {
    const c = document.createElement("canvas");
    c.width = 256;
    c.height = 128;
    const g = c.getContext("2d");
    g.fillStyle = "#fff";
    g.fillRect(0, 0, 256, 128);
    g.fillStyle = "#000";
    g.fillRect(0, 0, 128, 128);
    const blob = await new Promise(r => c.toBlob(r, "image/png"));
    const dt = new DataTransfer();
    dt.items.add(new File([blob], "half.png", { type: "image/png" }));
    const input = document.getElementById(id);
    input.files = dt.files;
    input.dispatchEvent(new Event("change"));
  }, input);
  await page.locator("#cee-splash-piece:not([hidden])").waitFor();
}

/** Draws on the board from pixel `a` to pixel `b` with the mouse. */
async function drag(page, a, b) {
  await page.locator("#cee-splash-board").evaluate(n => n.scrollIntoView({ block: "center" }));   // clear of the page's head
  const box = await page.locator("#cee-splash-board").boundingBox();
  const px = ([x, y]) => [box.x + (x + 0.5) * box.width / 128, box.y + (y + 0.5) * box.height / 64];
  await page.mouse.move(...px(a));
  await page.mouse.down();
  await page.mouse.move(...px(b), { steps: 4 });
  await page.mouse.up();
}

/** The pixels of the .bmp the editor saves, 1 is drawn. */
async function savedPixels(page) {
  const download = page.waitForEvent("download");
  await page.click("#cee-splash-download");
  return decodeBmp(new Uint8Array(await (await (await download).createReadStream()).toArray().then(parts => Buffer.concat(parts))));
}

test("Startbild: drawn from nothing with pen, eraser, line, rectangle and fill, with undo and redo", async () => {
  const page = await h.page();
  await page.emulateMedia({ reducedMotion: "reduce" });   // an opened page slides into place, the board with it
  await page.goto(h.url);
  await go(page, "splash");
  await page.click("#cee-splash-new");
  assert.equal(await page.locator("#cee-splash-piece").isHidden(), true, "no settings without a selection");
  await page.fill("#cee-splash-name", "Gemalt");
  const pick = id => page.locator(`#cee-splash-${id}`).check({ force: true });
  const at = (px, x, y) => px[y * 128 + x];

  await drag(page, [10, 5], [60, 5]);
  await pick("tool-eraser");
  await drag(page, [30, 5], [40, 5]);
  let px = await savedPixels(page);
  assert.deepEqual([10, 20, 35, 60, 61].map(x => at(px, x, 5)), [1, 1, 0, 1, 0], "the pen draws, the eraser takes away");

  await pick("brush-2");
  await pick("tool-rect");
  await drag(page, [20, 20], [100, 50]);
  await pick("tool-line");
  await drag(page, [2, 60], [120, 60]);
  await pick("tool-fill");
  await drag(page, [50, 35], [50, 35]);
  px = await savedPixels(page);
  assert.equal(at(px, 50, 35), 1, "filled inside the rectangle");
  assert.equal(at(px, 10, 35), 0, "not outside");
  assert.deepEqual([at(px, 70, 60), at(px, 70, 61), at(px, 70, 62)], [1, 1, 0], "a line two pixels thick");

  await page.click("#cee-splash-undo");
  assert.equal(at(await savedPixels(page), 50, 35), 0, "the filling is gone");
  await page.click("#cee-splash-redo");
  assert.equal(await page.locator("#cee-splash-redo").isDisabled(), true);
  await page.click("#cee-splash-flip");
  px = await savedPixels(page);
  assert.deepEqual([at(px, 50, 35), at(px, 10, 35)], [0, 1], "inverted");
  await page.locator("#cee-splash-undo").focus();
  await page.keyboard.press("Control+z");
  px = await savedPixels(page);
  assert.deepEqual([at(px, 50, 35), at(px, 10, 35)], [1, 0], "Ctrl+Z works, too");

  // Saved, it stands under the own ones; saving again writes over it. Leaving with changes asks first.
  await page.click("#cee-splash-keep");
  await page.click("#cee-splash-cancel");
  const mine = page.locator("#cee-splash-mine > li");
  assert.deepEqual(await mine.locator("h3").allTextContents(), ["Gemalt"]);
  await mine.first().locator(".ui-card-link").click();
  assert.deepEqual(await savedPixels(page), px, "opens as it was saved");
  await page.click("#cee-splash-clear");
  await page.click("#cee-splash-cancel");
  const dialog = page.locator("dialog[open]");
  await dialog.waitFor();
  await dialog.getByRole("button", { name: "Abbrechen" }).click();
  assert.equal(await page.locator("#cee-splash-page-editor").isVisible(), true);
  await page.click("#cee-splash-keep");
  await page.click("#cee-splash-cancel");
  assert.equal(await mine.count(), 1, "the same picture");
  assert.deepEqual(page.errors, []);
});

test("Startbild: a part of the drawing is framed, moved and made larger", async () => {
  const page = await h.page();
  await page.emulateMedia({ reducedMotion: "reduce" });   // an opened page slides into place, the board with it
  await page.goto(h.url);
  await go(page, "splash");
  await page.click("#cee-splash-new");
  const pick = id => page.locator(`#cee-splash-${id}`).check({ force: true });
  const at = (px, x, y) => px[y * 128 + x];
  await pick("brush-8");
  await drag(page, [20, 20], [20, 20]);
  await drag(page, [100, 50], [100, 50]);
  const before = await savedPixels(page);

  await pick("tool-select");
  assert.equal(await page.locator("#cee-splash-select-help").isVisible(), true);
  await drag(page, [10, 10], [29, 29]);
  await drag(page, [20, 20], [60, 30]);
  let px = await savedPixels(page);
  assert.deepEqual([at(px, 20, 20), at(px, 60, 30), at(px, 100, 50)], [0, 1, 1], "the framed part moved, the rest stayed");
  await page.click("#cee-splash-undo");
  assert.deepEqual(await savedPixels(page), before, "one step");
  await page.click("#cee-splash-redo");

  const count = list => list.reduce((n, p) => n + p, 0);
  await drag(page, [60, 30], [60, 30]);
  await page.locator("#cee-splash-piece-size").fill("200");
  px = await savedPixels(page);
  assert.equal(count(px), 5 * 64, "one dot is four times as large");
  await page.locator("#cee-splash-board").focus();
  await page.keyboard.press("Delete");
  px = await savedPixels(page);
  assert.equal(count(px), 64, "and gone");
  await page.keyboard.press("Control+z");
  assert.equal(count(await savedPixels(page)), 5 * 64);
  assert.deepEqual(page.errors, []);
});

test("Startbild: a part is copied, cut and pasted with the buttons and the keys", async () => {
  const page = await h.page();
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto(h.url);
  await go(page, "splash");
  await page.click("#cee-splash-new");
  const pick = id => page.locator(`#cee-splash-${id}`).check({ force: true });
  const count = async () => (await savedPixels(page)).reduce((n, p) => n + p, 0);
  assert.equal(await page.locator("#cee-splash-paste").isDisabled(), true, "nothing to paste yet");
  await pick("brush-8");
  await drag(page, [20, 20], [20, 20]);
  await pick("tool-select");
  await drag(page, [10, 10], [29, 29]);
  await page.click("#cee-splash-copy-part");
  await page.click("#cee-splash-paste");
  await drag(page, [24, 24], [80, 24]);
  assert.equal(await count(), 2 * 64, "the original and the moved copy");
  await page.keyboard.press("ControlOrMeta+x");
  assert.equal(await count(), 64, "the copy is cut out");
  await page.keyboard.press("ControlOrMeta+v");
  assert.equal(await count(), 2 * 64);
  await page.click("#cee-splash-undo");
  assert.equal(await count(), 64, "pasting is one step");
  assert.deepEqual(page.errors, []);
});

test("Startbild: text is written where the board is tapped, changed later, and light on a dark picture", async () => {
  const page = await h.page();
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto(h.url);
  await go(page, "splash");
  await page.click("#cee-splash-new");
  const pick = id => page.locator(`#cee-splash-${id}`).check({ force: true });
  const text = page.locator("#cee-splash-text");
  const box = px => {
    const set = [...px.keys()].filter(i => px[i]);
    const xs = set.map(i => i % 128), ys = set.map(i => i >> 7);
    return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
  };
  await pick("tool-text");
  assert.equal(await text.evaluate(n => n === document.activeElement), true, "ready to type");
  await drag(page, [10, 20], [10, 20]);
  await page.keyboard.type("HH");
  assert.deepEqual(box(await savedPixels(page)), [10, 13, 31, 26], "two letters in whole pixels, twice the size, from the tapped place on");
  await page.click("#cee-splash-undo");
  assert.equal((await savedPixels(page)).includes(1), false, "the typing is one step");
  await page.click("#cee-splash-redo");

  await drag(page, [15, 20], [15, 20]);
  assert.equal(await text.inputValue(), "HH", "a tap takes it again");
  await text.fill("");
  await text.fill("H");
  assert.deepEqual(box(await savedPixels(page)), [10, 13, 19, 26], "rewritten in its place");
  await page.locator("#cee-splash-piece-size").fill("200");
  const [x0, y0, x1, y1] = box(await savedPixels(page));
  assert.deepEqual([x1 - x0 + 1, y1 - y0 + 1], [20, 28]);
  await pick("font-smooth");
  assert.equal((await savedPixels(page)).includes(1), true);

  await page.click("#cee-splash-clear");
  await page.click("#cee-splash-flip");
  await pick("tool-text");
  await text.fill("Ä");
  const px = await savedPixels(page);
  const light = px.filter(p => !p).length;
  assert.ok(light > 0 && light < 200, `light letters on the dark picture: ${light}`);
  await page.click("#cee-splash-piece-done");
  assert.equal(await page.locator("#cee-splash-piece").isHidden(), true);
  assert.deepEqual(page.errors, []);
});

test("Startbild: two fingers zoom and leave no stroke, one finger then draws single pixels", async () => {
  const page = await h.page();
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto(h.url);
  await go(page, "splash");
  await page.setViewportSize({ width: 412, height: 800 });
  await page.click("#cee-splash-new");
  const cdp = await page.context().newCDPSession(page);
  let only;   // the id of a single finger, else they count from 0
  const touch = (type, ...points) => cdp.send("Input.dispatchTouchEvent", { type, touchPoints: points.map(([x, y], i) => ({ x, y, id: only ?? i })) });
  const stage = await page.locator("#cee-splash-board").boundingBox();
  const at = (x, y) => [stage.x + x * stage.width, stage.y + y * stage.height];
  const width = async () => (await page.locator("#cee-splash-board").evaluate(node => node.getBoundingClientRect().width)) / stage.width;

  await drag(page, [100, 5], [100, 5]);
  await page.click("#cee-splash-undo");
  for (const tool of ["pen", "rect", "fill", "select", "text"]) {
    await page.locator(`#cee-splash-tool-${tool}`).check({ force: true });
    await touch("touchStart", at(0.4, 0.5));
    await touch("touchMove", at(0.35, 0.5));
    await touch("touchStart", at(0.35, 0.5), at(0.6, 0.5));
    await touch("touchMove", at(0.25, 0.5), at(0.75, 0.5));
    await touch("touchEnd", at(0.25, 0.5));
    only = 1;
    await touch("touchMove", at(0.9, 0.2));
    await touch("touchEnd");
    only = undefined;
    assert.ok(await width() > 1.8, `${tool}: zoomed in`);
    assert.equal(await page.locator("#cee-splash-redo").isEnabled(), true, `${tool}: the way back and forth is as before`);
    await page.click("#cee-splash-zoom");
    assert.equal(Math.round(await width()), 1, `${tool}: the whole picture again`);
  }
  assert.equal((await savedPixels(page)).includes(1), false, "nothing drawn");

  await page.locator("#cee-splash-tool-pen").check({ force: true });
  await page.click("#cee-splash-zoom");
  assert.equal(await page.locator("#cee-splash-zoom-help").isVisible(), true);
  await touch("touchStart", at(0.5 + 2.5 * 4 / 128, 0.5 + 0.5 * 4 / 64));
  await touch("touchEnd");
  const px = await savedPixels(page);
  assert.deepEqual([...px.keys()].filter(i => px[i]), [32 * 128 + 66], "the pixel under the finger");
  assert.deepEqual(page.errors, []);
});

test("Startbild: several pictures on one drawing, each can be taken again, moved, resized and cut anew", async () => {
  const page = await h.page();
  await page.emulateMedia({ reducedMotion: "reduce" });   // an opened page slides into place, the board with it
  await page.goto(h.url);
  await go(page, "splash");
  await page.click("#cee-splash-new");
  const at = (px, x, y) => px[y * 128 + x];
  await drag(page, [2, 2], [2, 60]);
  await dropPicture(page, "cee-splash-insert-file");
  let px = await savedPixels(page);
  assert.deepEqual([at(px, 2, 30), at(px, 31, 32), at(px, 33, 32), at(px, 63, 32), at(px, 65, 32)], [1, 0, 1, 1, 0], "half the board wide in its middle, the stroke stays");
  await drag(page, [60, 32], [30, 20]);
  await dropPicture(page, "cee-splash-insert-file");
  await drag(page, [60, 32], [90, 45]);
  px = await savedPixels(page);
  assert.deepEqual([at(px, 10, 20), at(px, 90, 45), at(px, 60, 5)], [1, 1, 0], "two pictures");

  // The first one again, by a click; its corner makes it smaller.
  await page.click("#cee-splash-piece-done");
  await drag(page, [10, 20], [10, 20]);
  await drag(page, [65, 35], [33, 19]);
  px = await savedPixels(page);
  assert.deepEqual([at(px, 5, 10), at(px, 5, 30), at(px, 90, 45)], [1, 0, 1], "only the first one shrank");
  await page.locator("#cee-splash-piece-size").fill("50");
  assert.deepEqual([...await savedPixels(page)].length, 128 * 64);
  await page.click("#cee-splash-piece-cover");
  await page.locator("#cee-splash-piece-threshold").fill("1");
  await page.locator("#cee-splash-piece-dither").check({ force: true });
  px = await savedPixels(page);
  assert.deepEqual([at(px, 10, 10), at(px, 70, 10)], [1, 0], "as sharp as at first");
  await page.click("#cee-splash-clear");
  assert.equal(await page.locator("#cee-splash-piece").isHidden(), true, "an emptied board has nothing selected");
  assert.deepEqual(page.errors, []);
});

test("Startbild: the pictures stand two side by side on a phone and three on the desktop", async () => {
  const page = await h.page();
  for (const [width, columns] of [[360, 2], [390, 2], [1280, 3]]) {
    await page.setViewportSize({ width, height: 800 });
    await page.goto(`${h.url}#splash`);
    await page.reload();
    await page.click("#cee-splash-from-presets");
    const tops = await page.locator("#cee-splash-gallery > li").evaluateAll(l => l.map(n => Math.round(n.offsetTop)));
    assert.equal(tops.filter(y => y === tops[0]).length, columns, `${width} px`);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${width} px: nothing wider than the page`);
  }
  assert.deepEqual(page.errors, []);
});

test("Startbild: a picture becomes <its name>.bmp, black is drawn, the guide names the menu", async () => {
  const page = await h.page();
  await page.goto(h.url);
  await go(page, "splash");
  assert.equal(await page.locator("#cee-nav-title").textContent(), "StudioSplash Screen");
  assert.deepEqual(await page.locator("#cee-splash-start h3").allTextContents(), ["Von vorn anfangen", "Preset wählen", "Bild importieren"], "it starts like the creators");
  assert.equal(await page.locator("#cee-splash-mine-empty").isVisible(), true);
  await dropPicture(page);
  const download = page.waitForEvent("download");
  await page.locator("#cee-splash-download").click();
  const file = await download;
  assert.equal(file.suggestedFilename(), "half.bmp", "named after the picture, never splash.bmp, the card's copy of the start image in use");
  assert.equal(await page.locator("#cee-splash-download").textContent(), "half.bmp herunterladen");
  const bytes = await (await file.createReadStream()).toArray().then(parts => Buffer.concat(parts));
  assert.equal(bytes.length, 1086);
  assert.equal(bytes.subarray(0, 2).toString(), "BM");
  assert.match(await page.locator("#app-toasts .cee-toast").last().textContent(), /„half\.bmp“ gespeichert/, "every download says that it happened");
  // top row, bottom-up file: the last row of pixel data; left 64 pixels drawn (bit 1), right 64 empty
  const top = bytes.subarray(62 + 63 * 16, 62 + 64 * 16);
  assert.deepEqual([...top], [...Array(8).fill(0xff), ...Array(8).fill(0)]);
  assert.match(await page.locator("#cee-splash-howto .cee-splash-steps").textContent(), /KORG\/blechtribe\/Media\//, "the file goes to the Media folder");
  assert.match(await page.locator("#cee-splash-howto .cee-splash-steps").textContent(), /Menü -> BLECH -> CUSTOMIZATION -> SPLASH -> SPLASH IMPORT/);
  assert.equal(await page.locator("#cee-splash-write").isEnabled(), true, "and can go straight to the card");
  assert.deepEqual(page.errors, []);
});

test("Startbild: with a BLECHTRIBE on USB the picture goes straight onto its card, without one there is no USB button", async () => {
  const off = await h.page();
  await off.goto(h.url);
  await go(off, "splash");
  await dropPicture(off);
  assert.equal(await off.locator("#cee-splash-usb").isHidden(), true, "nothing about USB without a device");

  const page = await h.page({ device: true });
  await page.goto(`${h.url}?card#device`);
  await page.evaluate(() => window.__ceeStubReady);
  await connectReal(page);
  await go(page, "splash");
  await dropPicture(page);
  assert.equal(await page.locator("#cee-splash-usb").isEnabled(), true);
  await page.click("#cee-splash-usb");
  const toast = page.locator("#app-toasts .cee-toast", { hasText: "ist auf der Karte der Electribe" });
  await toast.waitFor();
  assert.match(await toast.textContent(), /half\.bmp .*Menü -> BLECH -> CUSTOMIZATION -> SPLASH -> SPLASH IMPORT/, "says how it becomes the start image");
  const file = await page.evaluate(() => Array.from(window.__ceeCard.get("Media/half.bmp") ?? []));
  assert.equal(file.length, 1086);
  assert.equal(String.fromCharCode(file[0], file[1]), "BM");
  assert.deepEqual([...await page.evaluate(() => [...window.__ceeCard.keys()])], ["Media/half.bmp"], "nothing else of the card is written, splash.bmp neither");
  assert.deepEqual(page.errors, []);
});

test("Startbild: the way to the device is folded below the picture and names the Media folder for the Image Viewer", async () => {
  const page = await h.page();
  await page.goto(h.url);
  await go(page, "splash");
  await page.click("#cee-splash-new");
  const steps = page.locator("#cee-splash-howto .cee-splash-steps");
  assert.equal(await steps.isVisible(), false, "the steps start folded");
  await page.locator("#cee-splash-howto > summary").click();
  assert.equal(await steps.isVisible(), true, "a click on the row opens them");
  assert.match(await steps.textContent(), /Image Viewer \(BLECH -> PLUGINS\) zeigt jede \.bmp in KORG\/blechtribe\/Media\//);
  assert.equal(await page.locator("#cee-area-splash").locator(".ui-pill, .cee-status, .ui-chip").count(), 0, "plain text, no pill or chip");
  assert.deepEqual(page.errors, []);
});

test("Startbild: the gallery has the sixteen pictures of the app as cards with their maker, a card opens its page with <title>.bmp and Bearbeiten, an own picture stays in this browser", async () => {
  const page = await h.page();
  await page.goto(h.url);
  await go(page, "splash");
  await page.click("#cee-splash-from-presets");
  const items = page.locator("#cee-splash-gallery > li");
  assert.equal(await items.count(), 16);
  assert.match(await items.first().textContent(), /BLECHTRIBE\s*Standard\s*von Kuhler Buhler/, "the standard picture first, to get it back after SPLASH RESET");
  assert.match(await page.locator("#cee-splash-item-hardtekk").textContent(), /HARDTEKK\s*von Acey/, "a picture from Discord names its maker");
  assert.equal(await items.first().locator("button").count(), 1, "no buttons on a card: the title's button covers it, like a plugin card");
  await items.first().locator(".ui-card-link").click();
  assert.equal(await page.locator("#cee-splash-detail-title").textContent(), "BLECHTRIBE");
  assert.equal(await page.locator("#cee-splash-page-presets").isHidden(), true);
  const download = page.waitForEvent("download");
  await page.click("#cee-splash-detail-download");
  const file = await download;
  assert.equal(file.suggestedFilename(), "BLECHTRIBE.bmp");
  const bytes = await (await file.createReadStream()).toArray().then(parts => Buffer.concat(parts));
  assert.equal(bytes.length, 1086);
  assert.ok(bytes.subarray(62).some(b => b !== 0) && bytes.subarray(62).some(b => b !== 0xff), "a picture, not an empty card");
  await page.click("#cee-splash-detail-back");
  await items.nth(1).locator(".ui-card-link").click();
  await page.click("#cee-splash-detail-edit");
  assert.equal(await page.inputValue("#cee-splash-name"), "BLECH");
  assert.equal(await page.locator("#cee-splash-piece").isHidden(), true);
  await page.click("#cee-splash-keep");
  await page.click("#cee-splash-cancel");
  assert.equal(await page.locator("#cee-splash-page-start").isVisible(), true);
  const mine = page.locator("#cee-splash-mine > li");
  assert.deepEqual(await mine.locator("h3").allTextContents(), ["BLECH"]);
  await page.reload();
  await go(page, "splash");
  assert.equal(await mine.count(), 1, "kept across a reload");
  await mine.first().locator(".cee-bk-trash").click();
  await page.locator("dialog[open]").getByRole("button", { name: "Entfernen" }).click();
  await page.locator("#cee-splash-mine-empty").waitFor();
  assert.equal(await mine.count(), 0);
  assert.equal(await items.count(), 16, "the app's stay");
  assert.deepEqual(page.errors, []);
});
